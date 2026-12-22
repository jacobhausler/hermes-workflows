#!/usr/bin/env python3
"""est-axg4s / hermes-workflows#829: a review lane may not end while a command it
started is still running, and nothing it started outlives it.

Field run 2026-12-06 (PR #824 review): the lane ran the full suite in the
background, hit its turn cap and committed a verdict. The suite ran on for an
hour, unread and without an owner. The turn ran in the gateway, so the suite was
the gateway's child, and none of the runner's process checks could see it.

The test plays the gateway: the fake CLI asks it to start a command, and it
starts one outside the runner's process tree with core's HERMES_SESSION_ID
stamp and a sessions row under the lane's launch title. `wf.py run` is real.

 A  answer over a live suite: not `done`, the suite and a subagent's command are
    dead, the next node never runs
 A2 same answer from a build lane: `done`, its server is left alone
 B  turn cap over a live suite: every process of the suite is dead, also the
    cases it starts while it is being stopped and their detached children
 B2 turn cap after a valid answer: the harvested answer is not released, nor
    clamped to done by harvest_policy
 C  turn cap, then a retry: the suite is dead before the second attempt starts
 D  other sessions' commands (a sibling lane, a chat) are never touched
 E  session store unreadable: the review fails closed, a build lane does not care
 F  a command already finished at judgment does not taint the verdict
 F2 served work observed live stays disqualifying through a natural drain
 F3 a served command first matched in the liveness walk still disqualifies
 K  a changing family cannot spend an unbounded freeze budget
 F4 a served command first seen by retry quarantine taints the retained cap harvest
 G  runner and CLI killed mid-lane: the next drive stops the old suite first
 H  runner killed, CLI alive: an adopted fan-out item meets the same rule as A
 I  a fan-out item's end never touches its sibling's running command
 J  a command that keeps forking while it is being stopped leaves nothing behind,
    nor does one that starts a cleanup command when it is told to stop
"""
import contextlib
import json
import os
import shutil
import signal
import sqlite3
import subprocess
import sys
import tempfile
import threading
import time
import uuid
from pathlib import Path
from unittest.mock import patch

ROOT = Path(os.environ.get("WF_TEST_BUILD") or Path(__file__).resolve().parents[1])
sys.path.insert(0, str(Path(__file__).resolve().parent))
from wf_caller_scrub import scrub_caller_identity  # noqa: E402

scrub_caller_identity()
FAILS = []
TMP = Path(tempfile.mkdtemp(prefix="axg4s-"))
HOME, REQ = TMP / "home", TMP / "req"
RUNS, DB = HOME / "workflows", HOME / "state.db"
MARK = "axg4s-" + uuid.uuid4().hex[:8]     # in the argv of everything the lanes start


def check(name, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + name + ("" if cond else f"  :: {str(detail)[:600]}"),
          flush=True)
    if not cond:
        FAILS.append(name)


FAKE = r'''#!/usr/bin/env python3
import json, os, sys, time, uuid
a = sys.argv[1:]
if "--help" in a:
    print("usage: fake chat"); sys.exit(0)
goal = open(a[a.index("--query-file") + 1]).read()
title = a[a.index("--continue") + 1]
req = os.environ["AXG_REQ"]
def words(key):
    return [w.split("=", 1)[1] for w in goal.split() if w.startswith(key + "=")]
for w in words("PROBE"):                       # who is alive when this attempt starts
    alive = os.path.exists(w) and os.path.exists("/proc/" + open(w).read())
    with open(w + ".seen", "a") as f:
        f.write("alive\n" if alive else "dead\n")
second = os.path.exists(req + "/" + title.rsplit("#a", 1)[0].rsplit(":", 1)[0].replace(":", "_"))
open(req + "/" + title.rsplit("#a", 1)[0].rsplit(":", 1)[0].replace(":", "_"), "w").close()
first_only = "FIRST_ONLY" in goal and second
if not first_only:
    for kind in words("START"):
        name = uuid.uuid4().hex
        with open(f"{req}/{name}.tmp", "w") as f:
            json.dump({"title": title, "kind": kind}, f)
        os.rename(f"{req}/{name}.tmp", f"{req}/{name}.json")
        while not os.path.exists(f"{req}/{name}.ack"):
            time.sleep(0.02)
    if "HANG" in goal:
        time.sleep(300)
    for w in words("HOLD"):                    # answer once the test creates this file
        while not os.path.exists(w):
            time.sleep(0.05)
    for w in words("LINGER"):                  # work on, then note whether the command still lives
        time.sleep(4)
        with open(w + ".late", "w") as f:
            f.write("alive" if os.path.exists("/proc/" + open(w).read()) else "dead")
if "ANSWER" in goal or first_only:
    print("```json\n" + json.dumps({"result": "ok"}) + "\n```", flush=True)
if "CAP" in goal and not first_only:
    with open(os.environ["HERMES_QUIET_TURN_REPORT_FILE"], "w") as f:
        json.dump({"pid": os.getpid(), "exit_code": 1, "error": "", "reply": "",
                   "turn_exit_reason": "max_iterations_reached(60/60)"}, f)
    print("out of turns", flush=True)
    sys.exit(1)
'''

# One case after another, session stamp stripped (scripts/suite.py does that). Each
# case holds a detached child and cleans it up when it is allowed to finish. The third
# one is long and starts while the runner is still holding the first ones.
SUITE = r'''import os, signal, subprocess, sys, time
mark, role = sys.argv[1:3]
env = {k: v for k, v in os.environ.items() if not k.startswith("HERMES_SESSION")}
if role == "suite":
    for secs in ("0.4", "0.4", "60", "60"):
        subprocess.run([sys.executable, __file__, mark, "case"], env={**env, "SECS": secs})
elif role == "case":
    p = subprocess.Popen([sys.executable, __file__, mark, "detached"], env=env, start_new_session=True)
    time.sleep(float(os.environ["SECS"]))
    p.kill()
    p.wait()
elif role == "burst":                          # a parallel suite: a new child every 10 ms
    subprocess.run([sys.executable, __file__, mark, "forks"], env=env)
elif role == "forks":
    for _ in range(350):
        if os.fork() == 0:
            os.setsid()
            time.sleep(120)
            os._exit(0)
        time.sleep(0.01)
    time.sleep(120)
elif role == "tidy":
    def tidy(*_a):
        subprocess.run([sys.executable, __file__, mark, "server"])
    signal.signal(signal.SIGTERM, tidy)
    time.sleep(120)
else:
    time.sleep(120)
'''


def session(sid, title, tool_calls=0, parent=None):
    c = sqlite3.connect(str(DB), timeout=10)
    c.execute("insert or ignore into sessions (id, title, parent_session_id, api_call_count,"
              " tool_call_count, started_at, ended_at, last_activity_at) values (?,?,?,?,?,?,?,?)",
              (sid, title, parent, 1, tool_calls, time.time(), time.time(), time.time()))
    c.commit()
    c.close()


def start(sid, argv):
    env = {k: v for k, v in os.environ.items() if not k.startswith(("HERMES_WF", "WF_"))}
    return subprocess.Popen(argv, env={**env, "HERMES_SESSION_ID": sid}, start_new_session=True,
                            stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                            stderr=subprocess.DEVNULL)


COMMANDS = {"suite": [sys.executable, str(TMP / "suite.py"), MARK, "suite"],
            "burst": [sys.executable, str(TMP / "suite.py"), MARK, "burst"],
            "tidy": [sys.executable, str(TMP / "suite.py"), MARK, "tidy"],
            "server": [sys.executable, str(TMP / "suite.py"), MARK, "server"],
            "subagent": [sys.executable, str(TMP / "suite.py"), MARK, "server"],
            "short": [sys.executable, "-c", "import time; time.sleep(0.6)", MARK]}
STARTED, STOP = [], threading.Event()


def gateway():
    while not STOP.is_set():
        for p in sorted(REQ.glob("*.json")):
            d = json.loads(p.read_text())
            sid = "local-" + d["title"]
            if DB_OK[0]:
                session(sid, d["title"], tool_calls=3)
                if d["kind"] == "subagent":
                    session("sub-" + sid, None, parent=sid)
                    sid = "sub-" + sid
            proc = start(sid, COMMANDS[d["kind"]])
            STARTED.append(proc)
            if d["kind"] == "short":
                proc.wait(timeout=5)  # finish before the fake CLI may answer
            (TMP / "last.pid").write_text(str(proc.pid))
            p.rename(p.with_suffix(".ack"))
        for proc in STARTED:
            proc.poll()
        time.sleep(0.02)


DB_OK = [True]


def marked():
    """argv role of every live process the lanes started."""
    out = []
    for d in os.listdir("/proc"):
        if d.isdigit():
            try:
                argv = Path(f"/proc/{d}/cmdline").read_bytes().split(b"\0")
                state = Path(f"/proc/{d}/stat").read_text().rsplit(")", 1)[1].split()[0]
            except OSError:
                continue
            if MARK.encode() in argv and state != "Z":
                out.append((int(d), argv[-2].decode()))
    return out


def sweep():
    for _ in range(20):
        left = marked()
        if not left:
            return
        for pid, _role in left:
            try:
                os.kill(pid, signal.SIGKILL)
            except OSError:
                pass
        time.sleep(0.05)


def prepare(name, nodes):
    shutil.rmtree(REQ, ignore_errors=True)
    REQ.mkdir()
    (TMP / "last.pid").unlink(missing_ok=True)
    (TMP / "last.pid.seen").unlink(missing_ok=True)
    run = RUNS / name
    (run / "nodes").mkdir(parents=True)
    (run / "gates").mkdir()
    (run / "graph.json").write_text(json.dumps({"name": name, "nodes": nodes}))
    (run / "run.json").write_text(json.dumps({
        "hermes_bin": str(TMP / "fake"), "concurrency": 4, "node_timeout": 60, "retry_budget": 4,
        "retry_backoff": [0.05, 0.05], "proctree_hold_s": 1.5, "proctree_kill_proof_s": 6.0}))
    return run


def launch(run):
    env = dict(os.environ, HERMES_HOME=str(HOME), WF_RUNS_ROOT=str(RUNS), AXG_REQ=str(REQ),
               WORKFLOW_CHILD_MANAGED="0", WORKFLOW_SPAWN_SPACING_S="0", WF_TEST_SCRATCH="1")
    for k in ("HERMES_WRITE_SAFE_ROOT", "TERMINAL_CWD"):
        env.pop(k, None)
    return subprocess.Popen([sys.executable, str(ROOT / "wf.py"), "run", run.name], env=env,
                            cwd=str(TMP), stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)


def drive(name, nodes):
    run = prepare(name, nodes)
    out = launch(run).communicate(timeout=150)[0]
    (run / "out.txt").write_text(out)
    return run


def node(nid, goal, **kw):
    return {"id": nid, "type": "agent", "goal": goal, "schema": SCHEMA, **kw}


def rec(run, nid):
    try:
        return json.loads((run / "nodes" / f"{nid}.json").read_text())
    except OSError:
        return {}


def events(run, *names):
    return [e for e in map(json.loads, (run / "events.jsonl").read_text().splitlines())
            if e["event"] in names]


SCHEMA = {"type": "object", "properties": {"result": {"type": "string"}}, "required": ["result"]}
RULE = "The runner kills whatever is still running when you answer"
NO_RETRY = {"transient": 0, "bounded": 0}


def brief(r):
    return {k: r.get(k) for k in ("status", "error_class", "error", "tree_proof", "tree_descendants")}


def judgment_fixtures():
    sys.path.insert(0, str(ROOT))
    import wf

    n = node("review", "ANSWER", shape="review", harvest_policy="validate")
    run = RUNS / "unit"
    run.mkdir()
    ident = {"node": n["id"], "index": None}
    meta = {"_run": run, "proctree_hold_s": 1, "proctree_kill_proof_s": 1}
    wf._spawn_tokens(meta, n, None).append(wf.SESSION_TOKEN + "fixture")
    pid = 55001
    t = [0.0]

    def census(*_, **__):
        return (set(), [pid] if not t[0] else [])

    with patch.object(wf, "_tree_attribution", census), \
         patch.object(wf, "_served_review_live", return_value=True), \
         patch.object(wf, "_proc_alive", side_effect=lambda _: not t[0]), \
         patch.object(wf, "_proc_pids_by_pgid", return_value=set()), \
         patch.object(wf, "_sidecar_live_registered", return_value={pid}), \
         patch.object(wf, "_proc_cmdline", return_value="fixture"), \
         patch.object(wf.time, "monotonic", side_effect=lambda: t[0]), \
         patch.object(wf.time, "sleep", side_effect=lambda s: t.__setitem__(0, t[0] + s)):
        over = wf._account_tree(meta, n, None, 0, pid - 1, set(), True, served_live=True)
        check("F2 clean exit over a natural drain is not done",
              over and over[0] == "partial" and over[1]["tree_proof"] == "settled", over)
        t[0] = 0
        cap = wf._final_quiesce(meta, {"status": "partial", "pid": pid - 1,
                                "error_class": "cap_exhausted", "remaining": [],
                                "harvest": {}, "output": {"result": "ok"}}, "node", ident)
        check("F2 cap keeps its class and the judgment fact after drain",
              cap.get("tree_proof") == "settled" and cap.get("review_work_live") is True
              and cap.get("error_class") == "cap_exhausted", cap)
        check("F2 neither the plain edge nor the clamp accepts the cap partial",
              not wf.wfcommon.released_partials([n], {"review": "partial"}, {"review": cap})
              and wf._harvest_clamp(n, cap).get("status") == "partial", cap)

    meta["proctree_hold_s"] = 0
    for shape in ("growing", "finite", "unreadable"):
        t[0] = 0
        calls, closed, signals = [], [], []

        def scan(*_, **__):
            calls.append(len(calls) + 1)
            t[0] += 0.6 if shape == "growing" else 0.01
            if shape == "unreadable" and len(calls) > 1:
                return None
            if shape == "finite" and len(calls) > 2:
                return set(), []
            return set(), [pid + len(calls) - 1] if shape == "growing" else [pid]

        with patch.object(wf, "_tree_attribution", scan), \
             patch.object(wf.time, "monotonic", side_effect=lambda: t[0]), \
             patch.object(wf.os, "pidfd_open", side_effect=lambda p: p), \
             patch.object(wf.os, "close", side_effect=closed.append), \
             patch.object(wf.signal, "pidfd_send_signal", side_effect=lambda p, s: signals.append((p, s))), \
             patch.object(wf, "_tree_quiesce", return_value=("dead", [])):
            got = wf._quiesce_attributed(meta, {"pid": pid - 1}, ident, {pid}, [pid])
        stopped = {p for p, s in signals if s == signal.SIGSTOP}
        expected = {"growing": "stuck", "finite": "dead", "unreadable": "unknown"}[shape]
        check(f"K {shape} census stays bounded and reports {expected}",
              got[0] == expected and len(calls) <= 3, (got, calls))
        check(f"K {shape} releases every frozen identity and closes the handles",
              bool(stopped) and set(closed) == stopped
              and stopped == {p for p, s in signals if s == signal.SIGCONT}
              and stopped == {p for p, s in signals if s == (signal.SIGTERM if shape == "finite"
                                                               else signal.SIGKILL)}, signals)


def late_served_fixtures():
    """F3 (mf-2): a served-session command first matched during the liveness
    walk — a late env read or a first-seen-late pid — is still judgment
    evidence after a natural drain, for clean and capped answers alike. An
    ordinary CLI helper (spawn-token/registry attribution, no session stamp)
    is never demoted."""
    sys.path.insert(0, str(ROOT))
    import wf

    n = node("review", "ANSWER", shape="review", harvest_policy="validate")
    run = RUNS / "unit-late"
    run.mkdir(parents=True, exist_ok=True)
    ident = {"node": n["id"], "index": None}
    own, launcher, foreign, helper = 55001, 55000, 55002, 55003
    OWN = {own: (999999, own)}
    FOREIGN = {foreign: (999999, foreign)}
    HELPER = {helper: (999999, helper)}

    def new_meta():
        return {"_run": run, "proctree_hold_s": 1, "proctree_kill_proof_s": 1,
                "_procs_lock": threading.Lock(), "_procs": {}}

    def envv_for(late_first_empty, counting):
        def envv(pid):
            ncall = counting[0] = counting[0] + 1
            if pid == own:
                if late_first_empty and ncall == 1:
                    return {}
                return {"HERMES_SESSION_ID": "fixture-lane"}
            if pid == foreign:
                return {"HERMES_SESSION_ID": "fixture-foreign"}
            if pid == helper:
                return {"HERMES_WF_PROCTREE_SPAWN": "spawn-helper"}
            return {}
        return envv

    def alive(pid):
        return pid in (own, foreign, helper)

    def witnesses(rows, late_first_empty, trusted):
        scans = iter(rows)
        current = [{}]
        t = [0.0]
        counting = [0]

        def census():
            current[0] = next(scans, {})
            return current[0]

        def trust(_run, _tokens):
            return trusted(current[0])

        return {
            "census": census, "envv": envv_for(late_first_empty, counting),
            "trust": trust, "t": t,
        }

    def final_case(rows, status, late_first_empty=False, trusted=None):
        m = new_meta()
        wf._spawn_tokens(m, n, None).append(wf.SESSION_TOKEN + "fixture-lane")
        if status == "cap":
            r = {"status": "partial", "error_class": "cap_exhausted",
                 "pid": launcher, "output": {"result": "ok"},
                 "remaining": [], "harvest": {}}
        else:
            r = {"status": "done", "pid": launcher, "output": {"result": "ok"}}
        w = witnesses(rows, late_first_empty,
                      trusted or (lambda _snap: (set(), "ok")))
        t = w["t"]
        with patch.object(wf, "_proc_snapshot", side_effect=w["census"]), \
             patch.object(wf, "_proc_envv", side_effect=w["envv"]), \
             patch.object(wf, "_proc_alive", side_effect=alive), \
             patch.object(wf, "_sidecar_trusted_pids", side_effect=w["trust"]), \
             patch.object(wf, "_quarantine_row"), \
             patch.object(wf, "log") as log, \
             patch.object(wf.os, "kill", side_effect=AssertionError("unexpected signal")), \
             patch.object(wf.os, "killpg", side_effect=AssertionError("unexpected group signal")), \
             patch.object(wf.os, "pidfd_open", side_effect=AssertionError("unexpected process handle")), \
             patch.object(wf.time, "monotonic", side_effect=lambda: t[0]), \
             patch.object(wf.time, "sleep", side_effect=lambda s: t.__setitem__(0, t[0] + s)):
            out = wf._final_quiesce(m, r, "node", ident)
        proofs = [c.kwargs.get("proof") for c in log.call_args_list]
        return out, r, proofs

    def account_case(rows, late_first_empty=False, trusted=None):
        m = new_meta()
        wf._spawn_tokens(m, n, None).append(wf.SESSION_TOKEN + "fixture-lane")
        w = witnesses(rows, late_first_empty,
                      trusted or (lambda _snap: (set(), "ok")))
        t = w["t"]
        with patch.object(wf, "_proc_snapshot", side_effect=w["census"]), \
             patch.object(wf, "_proc_envv", side_effect=w["envv"]), \
             patch.object(wf, "_proc_alive", side_effect=alive), \
             patch.object(wf, "_proc_pids_by_pgid", return_value=set()), \
             patch.object(wf, "_proc_cmdline", return_value="fixture"), \
             patch.object(wf, "_sidecar_trusted_pids", side_effect=w["trust"]), \
             patch.object(wf, "log") as log, \
             patch.object(wf.os, "kill", side_effect=AssertionError("unexpected signal")), \
             patch.object(wf.os, "killpg", side_effect=AssertionError("unexpected group signal")), \
             patch.object(wf.os, "pidfd_open", side_effect=AssertionError("unexpected process handle")), \
             patch.object(wf.time, "monotonic", side_effect=lambda: t[0]), \
             patch.object(wf.time, "sleep", side_effect=lambda s: t.__setitem__(0, t[0] + s)):
            initial = wf._served_review_live(m, n["id"], None)
            out = wf._account_tree(m, n, None, 0, launcher, set(), True,
                                   served_live=initial)
        proofs = [c.kwargs.get("proof") for c in log.call_args_list]
        return out, initial, proofs

    for label, rows, late in (("same-pid late match", [OWN, OWN, OWN, {}], True),
                              ("first seen late", [{}, OWN, OWN, {}], False)):
        out, _r, proofs = final_case(rows, "done", late)
        check(f"F3 {label}: clean answer over a natural drain is not done",
              out.get("status") == "partial"
              and out.get("error_class") == "left_live_descendants"
              and out.get("review_work_live") is True
              and out.get("tree_proof") == "settled"
              and own in (out.get("tree_descendants") or [])
              and "settled" in proofs, out)
        cap, _r, cproofs = final_case(rows, "cap", late)
        check(f"F3 {label}: cap keeps cap_exhausted and the judgment fact",
              cap.get("status") == "partial"
              and cap.get("error_class") == "cap_exhausted"
              and cap.get("review_work_live") is True
              and cap.get("tree_proof") == "settled"
              and "settled" in cproofs, cap)
        check(f"F3 {label}: neither plain edge nor validate clamp accepts the cap partial",
              not wf.wfcommon.released_partials([n], {"review": cap["status"]}, {"review": cap})
              and wf._harvest_clamp(n, cap).get("status") == "partial", cap)
        out, initial, proofs = account_case(rows, late)
        check(f"F3 {label}: clean exit accounting rejects the answer",
              initial is False and out and out[0] == "partial"
              and out[1].get("tree_proof") == "settled"
              and out[1].get("review_work_live") is True
              and "settled" in proofs, (initial, out, proofs))

    out, r, proofs = final_case([{}, {}], "done")
    check("F3 control already quiet: done stays byte-identical",
          out == r and not proofs, (out, proofs))
    out, r, proofs = final_case([FOREIGN, FOREIGN], "done")
    check("F3 control unrelated session: done untouched, no event",
          out == r and not proofs, (out, proofs))
    out, r, proofs = final_case(
        [HELPER, HELPER, {}, {}], "done",
        trusted=lambda snap: ({helper} if helper in snap else set(), "ok"))
    check("F3 control CLI helper drains naturally: done stays done",
          out.get("status") == "done" and not out.get("review_work_live")
          and out.get("tree_proof") is None and "settled" in proofs, out)
    out, initial, proofs = account_case(
        [HELPER, HELPER, {}, {}],
        trusted=lambda snap: ({helper} if helper in snap else set(), "ok"))
    check("F3 control CLI helper exits cleanly: no served verdict",
          initial is False and out is None and "settled" in proofs,
          (initial, out, proofs))


def retry_served_fixtures():
    """F4 (mf-2 retry): a served-session command of the capped attempt first
    identified during pre-retry quarantine stays judgment evidence when the
    bounded retry returns no answer and the original cap harvest is kept.
    It blocks plain release and validate promotion while keeping cap_exhausted;
    a quiet cap still releases and a fresh completed retry answer stands."""
    sys.path.insert(0, str(ROOT))
    import wf

    n = node("review", "ANSWER", shape="review", harvest_policy="validate")
    run = RUNS / "unit-retry"
    run.mkdir(parents=True, exist_ok=True)
    ident = {"node": n["id"], "index": None}
    own, launcher = 55001, 55000
    OWN = {own: (999999, own)}
    DONE = {"status": "done", "pid": launcher, "output": {"result": "fixture"}}
    CAP = {**DONE, "status": "partial", "error_class": "cap_exhausted", "remaining": [],
           "harvest": {}, "skey": "wf:fixture-run:review:abcd.1234", "spawn": 0}

    def probe(rows, stamp_at, retry_result):
        seq, samples, phases, clock = iter(rows), [], [], [0.0]

        def census():
            row = next(seq, {})
            samples.append(sorted(row))
            return row

        def envv(pid):
            if pid == own and len(samples) >= stamp_at:
                return {"HERMES_SESSION_ID": "fixture-lane"}
            return {}

        with contextlib.ExitStack() as stack:
            meta = {"_run": run, "_stop": threading.Event(), "_procs_lock": threading.Lock(),
                    "_procs": {}, "proctree_hold_s": 1, "proctree_kill_proof_s": 1}
            wf._spawn_tokens(meta, n, None).append(wf.SESSION_TOKEN + "fixture-lane")
            r = dict(CAP)
            r.pop("review_work_live", None)
            quiesce = wf._quiesce_attributed

            def observed_quiesce(*args, **kwargs):
                result = quiesce(*args, **kwargs)
                phases.append(result[0])
                return result

            def fake_spawn(*args, **kwargs):
                if not kwargs:
                    if wf._served_review_live(meta, n["id"], None):
                        r["review_work_live"] = True
                    return r
                return dict(retry_result)

            stack.enter_context(patch.object(wf, "_BOUNDED_RETRY_BACKOFF", 0))
            for key, value in (("_tool_progress", lambda *_: True),
                               ("_owner_turn_gate", lambda *_: {"pass": True}),
                               ("_claim_retry_budget", lambda *_: True),
                               ("_session_has_messages", lambda *_: True),
                               ("_attempt_counts", lambda *_: {}),
                               ("_resume_hint_block", lambda *_: ""),
                               ("_proc_snapshot", census),
                               ("_proc_envv", envv),
                               ("_proc_alive",
                                lambda pid: bool(samples) and pid in samples[-1]),
                               ("_proc_pids_by_pgid", lambda _pgid: set()),
                               ("_proc_cmdline", lambda _p: "fixture"),
                               ("_sidecar_trusted_pids", lambda *_a: (set(), "ok")),
                               ("_quarantine_row", lambda *_a: None),
                               ("_quiesce_attributed", observed_quiesce),
                               ("log", lambda *_a, **_k: None)):
                stack.enter_context(patch.object(wf, key, side_effect=value))
            spawns = stack.enter_context(patch.object(wf, "run_child", side_effect=fake_spawn))
            for owner, name in ((wf.os, "kill"), (wf.os, "killpg"), (wf.os, "pidfd_open"),
                                (wf.signal, "pidfd_send_signal")):
                stack.enter_context(patch.object(owner, name,
                                                 side_effect=AssertionError(name)))
            stack.enter_context(patch.object(wf.time, "monotonic", side_effect=lambda: clock[0]))
            stack.enter_context(patch.object(
                wf.time, "sleep", side_effect=lambda s: clock.__setitem__(0, clock[0] + s)))
            out = wf._drive_retry_ladders(meta, spawns, "node", ident, n)
            calls = spawns.call_count
        return out, phases, calls

    answerless = {"status": "failed", "error_class": "final_empty", "pid": launcher + 6,
                  "spawn": 1}
    for label, rows, stamp in (("same-pid late stamp", [OWN, OWN, OWN, {}, {}, {}], 2),
                               ("first seen late pid", [{}, OWN, OWN, {}, {}, {}], 2)):
        out, phases, calls = probe(rows, stamp, answerless)
        check(f"F4 {label}: answerless retry keeps cap_exhausted and the judgment fact",
              calls == 2 and out.get("status") == "partial"
              and out.get("error_class") == "cap_exhausted"
              and out.get("review_work_live") is True and phases == ["settled"],
              (out, phases, calls))
        check(f"F4 {label}: neither plain edge nor validate clamp accepts the cap partial",
              not wf.wfcommon.released_partials([n], {"review": out["status"]},
                                                {"review": out})
              and wf._harvest_clamp(n, out).get("status") == "partial", out)

    out, phases, calls = probe([{}, {}, {}, {}], 99, answerless)
    check("F4 control quiet cap: releases and clamps as before",
          calls == 2 and out.get("status") == "partial"
          and out.get("error_class") == "cap_exhausted"
          and not out.get("review_work_live") and phases == []
          and bool(wf.wfcommon.released_partials([n], {"review": "partial"}, {"review": out}))
          and wf._harvest_clamp(n, out).get("status") == "done", (out, phases))

    out, phases, calls = probe([OWN, OWN, OWN, {}, {}, {}, {}, {}], 2, DONE)
    check("F4 control fresh retry answer stands",
          calls == 2 and out.get("status") == "done"
          and not out.get("review_work_live") and phases == ["settled"]
          and wf._harvest_clamp(n, out).get("status") == "done", (out, phases))


def main():
    judgment_fixtures()
    late_served_fixtures()
    retry_served_fixtures()
    # ---- A + D: a verdict given while the suite still runs
    session("local-other", "wf:other-run:review:abc.1#a0")
    session("local-chat", "Survey")
    others = [start(s, COMMANDS["server"]) for s in ("local-other", "local-chat")]
    run = drive("a", [node("review", "START=suite START=subagent ANSWER", shape="review"),
                      node("merge", "ANSWER", after=["review"])])
    r = rec(run, "review")
    check("A the verdict is not done and names the live work",
          r.get("status") == "partial" and r.get("error_class") == "left_live_descendants", brief(r))
    check("A the next node never ran", rec(run, "merge").get("error_class") == "precondition",
          brief(rec(run, "merge")))
    kills = events(run, "node.tree_kill")
    check("A the event names the command that was stopped",
          any("suite.py" in v for e in kills for v in (e.get("argv") or {}).values()), kills)
    left = [m for m in marked() if m[0] not in [p.pid for p in others]]
    check("A nothing the lane started is alive", not left, left)
    check("D another lane's and a chat's commands are untouched", all(p.poll() is None for p in others))
    sweep()
    for p in others:
        p.wait(10)

    # ---- A2: a build lane may leave a server up
    run = drive("a2", [node("build", "START=server ANSWER", shape="build"),
                       node("plain", "START=server ANSWER")])
    check("A2 build and unshaped lanes commit done",
          [rec(run, n).get("status") for n in ("build", "plain")] == ["done", "done"],
          [brief(rec(run, n)) for n in ("build", "plain")])
    check("A2 their servers are left alone", len(marked()) == 2, marked())
    check("A2 only the review lane's prompt states the rule",
          [RULE in (RUNS / r / "logs" / f"{n}.a0.prompt.md").read_text()
           for r, n in (("a", "review"), ("a2", "build"), ("a2", "plain"))] == [True, False, False])
    sweep()

    # ---- B: the field shape
    run = drive("b", [node("review", "START=suite CAP", shape="review", retry=NO_RETRY)])
    r = rec(run, "review")
    check("B the death keeps its class", r.get("status") == "failed"
          and r.get("error_class") == "cap_exhausted" and r.get("tree_proof") == "dead", brief(r))
    check("B suite, cases and detached children are all dead", not marked(), marked())
    sweep()

    # ---- B2: a harvested answer over a live suite is not released
    run = drive("b2", [node("review", "START=suite ANSWER CAP", shape="review", retry=NO_RETRY),
                       node("merge", "ANSWER", after=["review"]),
                       node("clamp", "START=suite ANSWER CAP", shape="review", retry=NO_RETRY,
                            harvest_policy="validate"),
                       node("quiet", "ANSWER CAP", shape="review", retry=NO_RETRY),
                       node("after_quiet", "ANSWER", after=["quiet"])])
    r = rec(run, "review")
    check("B2 the answer is kept as partial", r.get("status") == "partial"
          and r.get("error_class") == "cap_exhausted" and r.get("output") == {"result": "ok"}, brief(r))
    check("B2 the next node never ran", rec(run, "merge").get("error_class") == "precondition",
          brief(rec(run, "merge")))
    check("B2 harvest_policy does not clamp it to done", rec(run, "clamp").get("status") == "partial",
          brief(rec(run, "clamp")))
    check("B2 control: with nothing left running the same answer is released",
          rec(run, "after_quiet").get("status") == "done", brief(rec(run, "after_quiet")))
    sweep()

    # ---- C: the retry starts on a quiet lane
    pid = TMP / "last.pid"
    run = drive("c", [node("review", f"START=suite CAP FIRST_ONLY PROBE={pid}", shape="review")])
    seen = (TMP / "last.pid.seen").read_text().split()
    check("C two attempts, and the first one's suite was dead when the second started",
          seen == ["dead", "dead"] and len(events(run, "node.retry")) == 1, (seen, brief(rec(run, "review"))))
    check("C the retry commits done with nothing left", rec(run, "review").get("status") == "done"
          and not marked(), (brief(rec(run, "review")), marked()))
    sweep()

    # ---- F: a command already finished before the fake CLI answers
    run = drive("f", [node("review", "START=short ANSWER", shape="review")])
    r = rec(run, "review")
    check("F completed before judgment: done, no tree keys", r.get("status") == "done"
          and not r.get("review_work_live") and not [k for k in r if k.startswith("tree_")], brief(r))

    # ---- G: runner and CLI die, the run is resumed
    for kind, role in (("suite", "suite"), ("burst", "forks")):
        run = prepare("g_" + kind, [node("review", f"START={kind} HANG FIRST_ONLY PROBE={pid}", shape="review")])
        p = launch(run)
        end = time.time() + 60
        while time.time() < end and not (pid.exists() and any(r == role for _p, r in marked())):
            time.sleep(0.05)
        cli = rec(run, "review").get("pid")
        p.kill()
        p.communicate()
        if isinstance(cli, int):
            os.killpg(cli, signal.SIGKILL)
        check(f"G the {kind} outlived both", any(r == role for _p, r in marked()), marked())
        out = launch(run).communicate(timeout=150)[0]
        seen = (TMP / "last.pid.seen").read_text().split()
        check(f"G the old {kind} was dead when the new attempt started", seen == ["dead", "dead"],
              (seen, out[-400:]))
        check(f"G the resumed lane is done with nothing of the {kind} left",
              rec(run, "review").get("status") == "done" and not marked(), (brief(rec(run, "review")), marked()))
        sweep()

    # ---- H: the runner dies, the CLI does not
    started = len(STARTED)
    go = TMP / "go"
    run = prepare("h", [node("review", "{item}", shape="review",
                             fanout={"items": [f"START=suite HOLD={go} ANSWER"]})])
    p = launch(run)
    end = time.time() + 60
    while time.time() < end and not pid.exists():
        time.sleep(0.05)
    p.kill()
    p.communicate()
    p = launch(run)
    end = time.time() + 60
    while time.time() < end and not events(run, "item.adopted"):
        time.sleep(0.05)
    go.touch()
    out = p.communicate(timeout=150)[0]
    r = (events(run, "item.finished") or [{}])[-1]
    check("H the child was adopted, not restarted", len(events(run, "item.adopted")) == 1
          and len(STARTED) == started + 1, (out[-400:], len(STARTED) - started))
    check("H its answer over a live suite is not done", r.get("status") == "partial"
          and r.get("error_class") == "left_live_descendants" and not marked(), (brief(r), marked()))
    sweep()

    # ---- I: siblings of one fan-out
    drive("i", [node("review", "{item}", shape="review",
                     fanout={"items": [f"HOLD={pid} ANSWER", f"START=server LINGER={pid} ANSWER"]})])
    late = TMP / "last.pid.late"
    check("I the first item's end left the second item's command running",
          late.exists() and late.read_text() == "alive", late.exists() and late.read_text())
    check("I the second item's own end stopped it", not marked(), marked())
    sweep()

    # ---- J: new detached children keep coming while the lane is being stopped
    for name, goal in (("j1", "START=burst CAP"), ("j2", "START=burst ANSWER"), ("j3", "START=tidy CAP")):
        run = drive(name, [node("review", goal, shape="review", retry=NO_RETRY)])
        r = rec(run, "review")
        check(f"J {goal}: nothing of it is alive", r.get("status") != "done" and r.get("tree_proof") == "dead"
              and not marked(), (brief(r), marked()))
        sweep()

    # ---- E: no trustworthy answer from the session store
    DB_OK[0] = False
    DB.write_bytes(b"not a database, long enough to be read as one" * 40)
    run = drive("e", [node("review", "ANSWER", shape="review"), node("build", "ANSWER")])
    r = rec(run, "review")
    check("E the review fails closed", r.get("status") == "failed"
          and r.get("error_class") == "left_live_descendants" and "session store" in r.get("error", ""), brief(r))
    check("E a build lane never reads the store for this", rec(run, "build").get("status") == "done",
          brief(rec(run, "build")))


if __name__ == "__main__":
    if not os.path.isdir("/proc/self"):
        print("SKIP no procfs: these commands cannot be attributed here")
        sys.exit(0)
    RUNS.mkdir(parents=True)
    (TMP / "fake").write_text(FAKE)
    (TMP / "fake").chmod(0o755)
    (TMP / "suite.py").write_text(SUITE)
    con = sqlite3.connect(str(DB))
    con.execute("create table sessions (id text primary key, title text, parent_session_id text,"
                " model text, billing_provider text, input_tokens int, output_tokens int,"
                " cache_read_tokens int, reasoning_tokens int, api_call_count int, tool_call_count int,"
                " estimated_cost_usd real, last_activity_at real, last_activity_description text,"
                " ended_at real, started_at real, runtime_generation int, expiry_finalized int)")
    con.commit()
    con.close()
    t = threading.Thread(target=gateway, daemon=True)
    t.start()
    try:
        main()
    finally:
        STOP.set()
        t.join(5)
        sweep()
        shutil.rmtree(TMP, ignore_errors=True)
    print(f"FAILS {len(FAILS)}")
    sys.exit(1 if FAILS else 0)
