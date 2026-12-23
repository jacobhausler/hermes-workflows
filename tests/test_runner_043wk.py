#!/usr/bin/env python3
"""est-043wk part 2 — the runner's waiting cost: an unchanged scheduler pass
costs a stat per record and nothing else; a change is picked up as before.

What is pinned here:
  A. drain_inbox's stamp-keyed line cache answers exactly like the uncached
     read, sees an appended line, and sees an in-place rewrite.
  B. _rework_pass with the pass's shared efp memo / read context / record
     getter / face cache makes the SAME state and face decisions as the
     unshared call, and the face cache re-reads a rewritten face.
  C. A live runner on a 120-node board with one sleeping child stays low-CPU
     while it only waits, then sees an in-place record rewrite (existing file,
     same path) and launches the node that rewrite unblocked; a stop marker
     still ends it.
  D. _rework_face_load cache: stamp hit, rewrite miss.

Standalone, stdlib only: python3 tests/test_runner_043wk.py
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
BUILD = HERE.parent
sys.path.insert(0, str(BUILD))

import wf
import wfcommon as c

_tmp = tempfile.TemporaryDirectory(prefix=".tmp-runner043-")
HOME = Path(_tmp.name)
os.environ["HERMES_HOME"] = str(HOME)
os.environ["WF_RUNS_ROOT"] = str(HOME / "workflows")
(HOME / "config.yaml").write_text("model:\n  default: test-model\n")
RUNS = Path(os.environ["WF_RUNS_ROOT"])
RUNS.mkdir(parents=True, exist_ok=True)
FAKE = HERE / "fake"

FAILS = []


def check(name, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + name + (f"  [{detail}]" if detail and not cond else ""))
    if not cond:
        FAILS.append(name)


def write_run(rid, graph, records=None, run_json=None):
    d = RUNS / rid
    if d.exists():
        shutil.rmtree(d)
    (d / "nodes").mkdir(parents=True)
    (d / "gates").mkdir()
    (d / "graph.json").write_text(json.dumps(graph))
    meta = {"name": rid, "hermes_bin": str(FAKE), "concurrency": 4, "node_timeout": 30}
    if run_json:
        meta.update(run_json)
    (d / "run.json").write_text(json.dumps(meta))
    for nid, rec in (records or {}).items():
        (d / "nodes" / f"{nid}.json").write_text(json.dumps(rec))
    return d


def efp_of(graph, nid):
    byid = {n["id"]: n for n in graph["nodes"]}
    return c.efp(byid, byid[nid], memo=c.table_memo(byid))


def done_rec(graph, nid, **kw):
    r = {"status": "done", "efp": efp_of(graph, nid),
         "fp_rule_version": c.FP_RULE_VERSION, "ms": 5,
         "output": {"result": "ok"}}
    r.update(kw)
    return r


# ---- A. drain_inbox cache ---------------------------------------------------
def t_inbox_cache():
    d = RUNS / "inbox-cache"
    d.mkdir(parents=True, exist_ok=True)
    (d / "inbox.jsonl").write_text(
        json.dumps({"node": "a", "text": "first"}) + "\n"
        + json.dumps({"node": "b", "text": "second"}) + "\n")
    cache = {}
    x1 = wf.drain_inbox(d, set())
    x2 = wf.drain_inbox(d, set(), cache=cache)
    check("A1 cached drain equals uncached", x1 == x2 == {"a": ["first"], "b": ["second"]}, str(x2))
    x3 = wf.drain_inbox(d, set(), cache=cache)
    check("A2 unchanged cache answers the same", x3 == x1, str(x3))
    with (d / "inbox.jsonl").open("a") as f:
        f.write(json.dumps({"node": "a", "text": "third"}) + "\n")
    x4 = wf.drain_inbox(d, set(), cache=cache)
    x4b = wf.drain_inbox(d, set())
    check("A3 appended line is seen by the cache", x4 == x4b
          and x4["a"] == ["first", "third"], str(x4))
    (d / "inbox.jsonl").write_text(
        json.dumps({"node": "a", "text": "rewritten"}) + "\n"
        + json.dumps({"node": "b", "text": "second"}) + "\n")
    x5 = wf.drain_inbox(d, set(), cache=cache)
    check("A4 in-place rewrite is seen by the cache", x5 == {"a": ["rewritten"], "b": ["second"]},
          str(x5))
    cons = {0}
    check("A5 consumed line is skipped", wf.drain_inbox(d, cons, cache=cache) == {"b": ["second"]})


# ---- B. _rework_pass equivalence and face cache ----------------------------
def _rework_fixture(rid):
    nodes = [
        {"id": "t", "type": "agent", "goal": "fix it", "timeout": 600},
        {"id": "car", "type": "agent", "goal": "review", "after": ["t"],
         "rework": {"to": "t", "max_iters": 2}, "timeout": 600},
        {"id": "down", "type": "agent", "goal": "after review", "after": ["car"],
         "timeout": 600},
    ]
    g = {"name": rid, "nodes": nodes}
    recs = {n["id"]: done_rec(g, n["id"]) for n in nodes}
    d = write_run(rid, g, recs)
    byid = {n["id"]: n for n in nodes}
    face = {"to": "t", "max_iters": 2, "round": 1, "phase": "fixing",
            "efp": c.efp(byid, byid["car"]),
            "replaces": "0000000000000000", "feedback": {"notes": "redo"},
            "history": [{"round": 0, "verdict": "hold", "at": 1}]}
    fd = c.rework_face_dir(d)
    fd.mkdir(parents=True, exist_ok=True)
    (fd / "car.json").write_text(json.dumps(face))
    return d, g


def t_rework_equiv():
    d1, g = _rework_fixture("rw-plain")
    d2, _ = _rework_fixture("rw-shared")
    rs1, rs2 = wf.Run(d1), wf.Run(d2)
    st0 = {"t": "done", "car": "done", "down": "done"}

    def faces(run):
        fd = c.rework_face_dir(run)
        return {p.stem: json.loads(p.read_text()) for p in sorted(fd.glob("*.json"))}

    s1 = dict(st0)
    wf._rework_pass(d1, rs1, s1, {}, {})
    f1 = faces(d1)

    s2 = dict(st0)
    rctx = c.read_ctx(d2)
    memo = c.table_memo(rs2.byid)
    fc = {}
    wf._rework_pass(d2, rs2, s2, {}, {}, memo=memo, ctx=rctx,
                    rec_of=lambda nid: rctx.record(nid), face_cache=fc)
    f2 = faces(d2)
    check("B1 shared-call states equal the unshared call", s1 == s2, f"{s1} vs {s2}")
    check("B2 shared-call faces equal the unshared call", f1 == f2, f"{f1} vs {f2}")
    check("B3 the fixing round flipped to reviewing, invalidated the carrier "
          "and froze its downstream cone",
          f2.get("car", {}).get("phase") == "reviewing" and s2.get("car") == "pending"
          and s2.get("down") == "running", str((f2.get("car"), s2)))

    # face cache: a rewritten face is re-read (stamp miss), not served stale
    face2 = json.loads((c.rework_face_dir(d2) / "car.json").read_text())
    face2["round"] = 7
    time.sleep(0.05)      # filesystem mtime granularity is a coarse clock tick
    (c.rework_face_dir(d2) / "car.json").write_text(json.dumps(face2))
    got = wf._rework_face_load(d2, "car", cache=fc)
    check("B4 face cache re-reads a rewritten face", got and got.get("round") == 7, str(got))
    check("B5 face cache answers a missing face as None",
          wf._rework_face_load(d2, "nope", cache=fc) is None)


# ---- C. live runner: idle cost and change uptake ---------------------------
def _cpu_seconds(pid):
    try:
        with open(f"/proc/{pid}/stat") as f:
            parts = f.read().split(")")
            rest = parts[-1].split()
        return (int(rest[11]) + int(rest[12])) / os.sysconf("SC_CLK_TCK")
    except Exception:
        return 0.0


def t_live_runner():
    # A deep committed chain plus rework carriers on its leaf: the shape that
    # made the old pass re-walk every ancestor fingerprint on every poll slice.
    xml = []
    for i in range(200):
        n = {"id": f"f{i:03d}", "type": "agent", "goal": f"filler {i}",
             "timeout": 600}
        if i:
            n["after"] = [f"f{i - 1:03d}"]
        xml.append(n)
    carriers = []
    for i in range(40):
        carriers.append({"id": f"c{i:02d}", "type": "agent", "goal": f"review {i}",
                         "after": ["f199"], "rework": {"to": "f000", "max_iters": 2},
                         "timeout": 600})
    nodes = xml + carriers + [
        {"id": "main", "type": "agent", "goal": "SLEEP 25", "timeout": 600},
        {"id": "pre", "type": "agent", "goal": "blocked on main", "after": ["main"],
         "timeout": 600},
        {"id": "post", "type": "agent", "goal": "blocked on pre", "after": ["pre"],
         "timeout": 600},
    ]
    g = {"name": "idle", "nodes": nodes}
    recs = {}
    for n in xml + carriers:
        recs[n["id"]] = done_rec(g, n["id"])
    # pre carries a STALE done record: efp mismatch => pending, blocked behind main
    recs["pre"] = {"status": "done", "efp": "0000000000000000",
                   "fp_rule_version": c.FP_RULE_VERSION, "ms": 5}
    d = write_run("idle-run", g, recs)
    flog = HOME / "fake-runner.log"
    flog.write_text("")
    env = {k: v for k, v in os.environ.items()
           if not k.startswith("HERMES_") and k not in ("WF_RUNS_ROOT", "PYTHONPATH")}
    env.update({"HERMES_HOME": str(HOME), "WF_RUNS_ROOT": str(RUNS),
                "FAKE_LOG": str(flog), "WORKFLOW_CHILD_MANAGED": "0",
                "WORKFLOW_SPAWN_SPACING_S": "0"})
    p = subprocess.Popen([sys.executable, str(BUILD / "wf.py"), "run", "idle-run"],
                         env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                         text=True)
    try:
        t0 = time.time()
        while time.time() - t0 < 30:
            try:
                rec = json.loads((d / "nodes" / "main.json").read_text())
            except Exception:
                rec = {}
            if rec.get("status") == "running":
                break
            if p.poll() is not None:
                break
            time.sleep(0.05)
        check("C1 runner spawned the sleeping child",
              p.poll() is None and rec.get("status") == "running", str(rec)[:120])
        time.sleep(1.0)                       # settle into the idle wait
        c0, t0 = _cpu_seconds(p.pid), time.monotonic()
        time.sleep(2.5)
        cpu = _cpu_seconds(p.pid) - c0
        wall = time.monotonic() - t0
        duty = cpu / wall if wall > 0 else 0
        check("C2 waiting runner stays under 25% of a user-space core",
              duty < 0.25, f"cpu={cpu:.3f}s wall={wall:.2f}s duty={duty:.2f}")
        # in-place rewrite of the EXISTING pre.json (same path, same inode):
        # now efp-valid done => pre settles => post becomes ready and spawns.
        pre = json.loads((d / "nodes" / "pre.json").read_text())
        pre.update({"status": "done", "output": {"result": "ok"},
                    "efp": efp_of(g, "pre")})
        (d / "nodes" / "pre.json").write_text(json.dumps(pre))
        t1 = time.time()
        spawned = False
        while time.time() - t1 < 12:
            try:
                r = json.loads((d / "nodes" / "post.json").read_text())
            except Exception:
                r = {}
            if r.get("status") == "running":
                spawned = True
                break
            time.sleep(0.05)
        check("C3 an in-place record rewrite unblocks the next node (same pass law)",
              spawned, (d / "events.jsonl").read_text()[-400:] if (d / "events.jsonl").exists() else "")
        (d / "stop.request").write_text("1")
        try:
            out = p.communicate(timeout=20)[0]
        except subprocess.TimeoutExpired:
            p.kill()
            out = p.communicate()[0]
        check("C4 stop marker still ends the runner", "WORKFLOW_STOPPED" in (out or ""),
              (out or "")[-300:])
    finally:
        if p.poll() is None:
            p.kill()
            try:
                p.wait(timeout=5)
            except Exception:
                pass


# ---- E. review MF1: ready gates behind a deferred hold ----------------------
def t_gate_ready_behind_hold():
    nodes = [
        {"id": "holdgap", "type": "gate", "after": ["prep"], "question": "ok?",
         "options": ["yes", "no"]},
        {"id": "timer0", "type": "gate", "after": ["prep"], "wait": {"wait_s": 2}},
        {"id": "hold2", "type": "gate", "after": ["prep"], "question": "again?",
         "options": ["yes", "no"]},
        {"id": "skipgate", "type": "gate", "after": ["prep"],
         "when": "out.prep.status == 'never'", "on_skip": "prune"},
        {"id": "long", "type": "agent", "goal": "SLEEP 25", "timeout": 600},
        {"id": "prep", "type": "agent", "goal": "quick prep", "timeout": 600},
    ]
    g = {"name": "gate-ready", "nodes": nodes}
    d = write_run("gate-ready", g, {})
    flog = HOME / "fake-gate-ready.log"
    flog.write_text("")
    env = {k: v for k, v in os.environ.items()
           if not k.startswith("HERMES_") and k not in ("WF_RUNS_ROOT", "PYTHONPATH")}
    env.update({"HERMES_HOME": str(HOME), "WF_RUNS_ROOT": str(RUNS),
                "FAKE_LOG": str(flog), "WORKFLOW_CHILD_MANAGED": "0",
                "WORKFLOW_SPAWN_SPACING_S": "0"})
    p = subprocess.Popen([sys.executable, str(BUILD / "wf.py"), "run", "gate-ready"],
                         env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                         text=True)
    try:
        timer_done = hold2_announced = skipped = long_running = False
        t1 = time.time()
        while time.time() - t1 < 12:
            try:
                t_rec = json.loads((d / "nodes" / "timer0.json").read_text())
            except Exception:
                t_rec = {}
            if t_rec.get("status") == "done":
                timer_done = True
            evs = []
            if (d / "events.jsonl").exists():
                for line in (d / "events.jsonl").read_text().splitlines():
                    try:
                        evs.append(json.loads(line))
                    except Exception:
                        continue
            hold2_announced = hold2_announced or any(
                e.get("event") == "gate.held" and e.get("node") == "hold2" for e in evs)
            try:
                s_rec = json.loads((d / "nodes" / "skipgate.json").read_text())
            except Exception:
                s_rec = {}
            skipped = skipped or s_rec.get("status") == "skipped" or any(
                e.get("event") == "gate.skipped" and e.get("node") == "skipgate" for e in evs)
            try:
                l_rec = json.loads((d / "nodes" / "long.json").read_text())
            except Exception:
                l_rec = {}
            if l_rec.get("status") == "running":
                long_running = True
            if timer_done and hold2_announced and skipped and long_running:
                break
            if p.poll() is not None:
                break
            time.sleep(0.1)
        check("C6 ready timer behind a deferred hold parks and releases while the lane lives",
              timer_done and long_running, str(t_rec)[:120])
        check("C7 second ready hold behind a deferred hold announces while the lane lives",
              hold2_announced and long_running)
        check("C8 ready when-false gate behind a deferred hold skips while the lane lives",
              skipped and long_running)
        (d / "stop.request").write_text("1")
        try:
            out = p.communicate(timeout=20)[0]
        except subprocess.TimeoutExpired:
            p.kill()
            out = p.communicate()[0]
        check("C8b stop marker still ends the gate-ready runner",
              "WORKFLOW_STOPPED" in (out or ""), (out or "")[-300:])
    finally:
        if p.poll() is None:
            p.kill()
            try:
                p.wait(timeout=5)
            except Exception:
                pass


# ---- F. review MF2: a static failed board is an idle board -------------------
def t_failed_board_idle():
    chain = []
    for i in range(240):
        n = {"id": f"f{i:03d}", "type": "agent", "goal": f"filler {i}", "timeout": 600}
        if i:
            n["after"] = [f"f{i - 1:03d}"]
        chain.append(n)
    nodes = chain + [
        {"id": "bad", "type": "agent", "goal": "bad one", "after": ["f239"], "timeout": 600},
        {"id": "main", "type": "agent", "goal": "SLEEP 25", "timeout": 600},
        {"id": "after_main", "type": "agent", "goal": "blocked", "after": ["main"],
         "timeout": 600},
    ]
    g = {"name": "fail-idle", "nodes": nodes}
    recs = {n["id"]: done_rec(g, n["id"]) for n in chain}
    bad = {"status": "failed", "error_class": "precondition", "error": "blocked",
           "efp": efp_of(g, "bad"), "fp_rule_version": c.FP_RULE_VERSION,
           "attempts": 0, "ms": 5}
    recs["bad"] = bad
    d = write_run("fail-idle", g, recs)
    logp = HOME / "notify-calls.log"
    logp.write_text("")
    wrapper = HOME / "run_wrapped.py"
    wrapper.write_text(
        "import sys\n"
        "sys.path.insert(0, sys.argv[1])\n"
        "import wf\n"
        "import os\n"
        "_orig = wf._notify_node_failure\n"
        "def _wrapped(run, node_id, handoff=False):\n"
        "    with open(os.environ['CALL_LOG'], 'a') as f:\n"
        "        f.write(node_id + chr(10))\n"
        "    return _orig(run, node_id, handoff=handoff)\n"
        "wf._notify_node_failure = _wrapped\n"
        "wf.main(sys.argv[2])\n")
    flog = HOME / "fake-fail-idle.log"
    flog.write_text("")
    env = {k: v for k, v in os.environ.items()
           if not k.startswith("HERMES_") and k not in ("WF_RUNS_ROOT", "PYTHONPATH")}
    env.update({"HERMES_HOME": str(HOME), "WF_RUNS_ROOT": str(RUNS),
                "FAKE_LOG": str(flog), "CALL_LOG": str(logp),
                "WORKFLOW_CHILD_MANAGED": "0", "WORKFLOW_SPAWN_SPACING_S": "0"})
    p = subprocess.Popen([sys.executable, str(wrapper), str(BUILD), "fail-idle"],
                         env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                         text=True)
    try:
        casc = d / "notices" / "cascade.json"
        settled = False
        t0 = time.time()
        while time.time() - t0 < 12:
            try:
                cdoc = json.loads(casc.read_text())
            except Exception:
                cdoc = {}
            try:
                main_rec = json.loads((d / "nodes" / "main.json").read_text())
            except Exception:
                main_rec = {}
            if cdoc.get("bad", {}).get("notified") is True and main_rec.get("status") == "running":
                settled = True
                break
            if p.poll() is not None:
                break
            time.sleep(0.1)
        check("C9 failed record is observed and its cascade settles while the lane lives",
              settled, str(cdoc.get("bad")) if 'cdoc' in locals() else "")
        time.sleep(1.0)
        base_calls = len(logp.read_text().splitlines())
        c0, t0 = _cpu_seconds(p.pid), time.monotonic()
        time.sleep(2.5)
        cpu = _cpu_seconds(p.pid) - c0
        wall = time.monotonic() - t0
        duty = cpu / wall if wall > 0 else 0
        new_calls = len(logp.read_text().splitlines()) - base_calls
        check("C10 unchanged failed board costs no repeated observer calls",
              new_calls <= 1, f"calls={new_calls}")
        check("C11 unchanged failed board stays under 25% of a core while it waits",
              duty < 0.25, f"cpu={cpu:.3f}s wall={wall:.2f}s duty={duty:.2f}")
        bad2 = dict(bad, attempts=1)
        (d / "bad.rec.tmp").write_text(json.dumps(bad2))
        os.replace(d / "bad.rec.tmp", d / "nodes" / "bad.json")
        t1 = time.time()
        changed = False
        while time.time() - t1 < 4:
            if len(logp.read_text().splitlines()) > base_calls + new_calls:
                changed = True
                break
            time.sleep(0.05)
        check("C12 a changed failed record re-runs its observation", changed)
        (d / "stop.request").write_text("1")
        try:
            out = p.communicate(timeout=20)[0]
        except subprocess.TimeoutExpired:
            p.kill()
            out = p.communicate()[0]
        check("C12b stop marker still ends the failed-board runner",
              "WORKFLOW_STOPPED" in (out or ""), (out or "")[-300:])
    finally:
        if p.poll() is None:
            p.kill()
            try:
                p.wait(timeout=5)
            except Exception:
                pass


t_inbox_cache()
t_rework_equiv()
t_live_runner()
t_gate_ready_behind_hold()
t_failed_board_idle()

print("FAILS", len(FAILS), *(FAILS or ()))
sys.exit(1 if FAILS else 0)
