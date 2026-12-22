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
 F  a command that ends by itself inside the hold window costs nothing
 G  runner and CLI killed mid-lane: the next drive stops the old suite first
 H  runner killed, CLI alive: an adopted fan-out item meets the same rule as A
 I  a fan-out item's end never touches its sibling's running command
 J  a command that keeps forking while it is being stopped leaves nothing behind,
    nor does one that starts a cleanup command when it is told to stop
"""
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


def main():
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

    # ---- F: a command that finishes by itself
    run = drive("f", [node("review", "START=short ANSWER", shape="review")])
    r = rec(run, "review")
    check("F done, no tree keys on the record", r.get("status") == "done"
          and not [k for k in r if k.startswith("tree_")], brief(r))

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
