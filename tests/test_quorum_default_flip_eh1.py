#!/usr/bin/env python3
"""bd_2026-11-13-eh1 — the 2.0 quorum default flip, behavior in BOTH directions.

Pre-flip, an unkeyed fan-out waited for every item and only an explicit numeric
`quorum` ever cancelled. The flip (8gx replay; owner ruling "FLIP AS
RECOMMENDED" on 3ia; owner ZERO-LOSS gate on this bead 2026-11-25): with no
authored policy a wave of n>=3 RACES at the implicit majority — at the quorum
moment UN-STARTED lanes are cancelled (zero tokens spent) and a lane already
RUNNING always gets to land its answer (the bounded kill is authored, never
defaulted); n<=2 waits for all; `quorum_mode:"all"` is the authored opt-out
that restores the pre-flip wait-all default. An explicit numeric `quorum` is
byte-for-byte the pre-flip race (pinned by test_quorum_drain_deadline_06xk.py).

Direction 1 (the flip is ON): A1 the queued lane cancels at majority and never
spawns; A2 a RUNNING lane is never auto-cancelled — it lands, and the default
drops zero completed answers (the gate). Direction 2 (the author can still get
the old kill): C quorum_drain_s:0 on the default race is the full immediate
cancel; C2 an authored window bounds the kill exactly like est-06xk. A3/A4 pin
n<=2 waits, B pins the opt-out, V/D pin the door and the honest
`fanout.drain_inert` record.

Run: PYTHONPATH=<repo root> python3 tests/test_quorum_default_flip_eh1.py
"""
import json, os, shutil, subprocess, sys, time
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
HOME = HERE / "home-eh1"
shutil.rmtree(HOME, ignore_errors=True)
HOME.mkdir()
RUNS = HOME / "workflows"
os.environ["HERMES_HOME"] = str(HOME)
os.environ["WF_RUNS_ROOT"] = str(RUNS)
os.environ["WORKFLOW_SPAWN_SPACING_S"] = "0"  # est-40zxg.22: this file pins quorum law; the spacing-park twin of leg C lives in tests/test_spawn_spacing_40zxg22.py S7

sys.path.insert(0, str(ROOT))
import wfcommon  # noqa: E402

ok = True
def check(label, cond, detail=""):
    global ok
    print(("PASS " if cond else "FAIL ") + label + ("" if cond or not detail else f"  {detail}"[:300]))
    ok = ok and bool(cond)

# ---------------- validator shapes (in-process, no runner) ----------------
def verr(fo, items=("a", "b", "c")):
    return wfcommon.validate_graph_errors(
        [{"id": "n", "type": "agent", "goal": "g",
          "fanout": {"items": list(items), "goal": "t {item}", **fo}}])

check("V1 the flipped default needs no key at all", not verr({}))
check("V1b unkeyed drain is LEGAL on a literal wave of n>=3 (authors the bounded kill)",
      not verr({"quorum_drain_s": 2}))
check("V2 unkeyed drain refused on a literal wave of n<=2 (dead config, names the minimum)",
      any(e["field"] == "fanout.quorum_drain_s" and "at least 3" in e["msg"]
          for e in verr({"quorum_drain_s": 2}, items=("a", "b"))),
      json.dumps(verr({"quorum_drain_s": 2}, items=("a", "b")))[:220])
check("V3 drain refused alongside the wait-all opt-out",
      any(e["field"] == "fanout.quorum_drain_s" for e in verr({"quorum_mode": "all", "quorum_drain_s": 2})))
check("V4 numeric quorum refused alongside the opt-out",
      any(e["field"] == "fanout.quorum_mode" for e in verr({"quorum_mode": "all", "quorum": 2})))
check("V5 drain shape law unchanged (bool is not a number)",
      any(e["field"] == "fanout.quorum_drain_s" for e in verr({"quorum_drain_s": True})))

# ---------------- runner-level cases (fake agent like est-06xk) ----------------
def mk(run_id, fo_extra, items, nodes=None, item_conc=3):
    r = RUNS / run_id
    shutil.rmtree(r, ignore_errors=True)
    (r / "nodes").mkdir(parents=True); (r / "gates").mkdir()
    fan = {"goal": "{item}", "items": [{"goal": t} for t in items], **fo_extra}
    node = {"id": "w", "type": "agent", "fanout": fan}
    (r / "graph.json").write_text(json.dumps(
        {"name": run_id, "nodes": nodes if nodes is not None else [node]}))
    (r / "run.json").write_text(json.dumps(
        {"hermes_bin": str(HERE / "fake"), "concurrency": 1,
         "item_concurrency": item_conc, "node_timeout": 60}))
    return r

def run(r):
    t0 = time.time()
    fake_log = HOME / f"{r.name}.log"
    fake_log.write_text("")
    env = dict(os.environ, HERMES_HOME=str(HOME), FAKE_LOG=str(fake_log))
    p = subprocess.Popen([sys.executable, str(ROOT / "wf.py"), "run", r.name],
                         env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    rec = None
    deadline = time.time() + 60
    while time.time() < deadline:
        np_ = r / "nodes" / "w.json"
        if np_.exists():
            try:
                d = json.loads(np_.read_text())
            except Exception:
                d = {}
            if d.get("status") in ("done", "failed"):
                rec = d
                break
        time.sleep(0.05)
    try:
        p.wait(timeout=30)
    except subprocess.TimeoutExpired:
        p.kill(); p.wait()
    assert rec is not None, f"{r.name}: node never committed"
    return rec, time.time() - t0, fake_log

def parts(rec):
    rs = (rec.get("output") or {}).get("all_results") or []
    return (rs, [x for x in rs if x.get("status") == "done"],
            [x for x in rs if x.get("error_class") == "cancelled"])

def spawns_of(flog):
    return len([l for l in flog.read_text().splitlines() if l.strip()])

# ---- A1: the flipped default cancels the QUEUED lane at majority ----
# Serial admission, 4 unkeyed items, quorum 3/4: the moment the third lands the
# fourth — never yet spawned — becomes a cancelled record. No child is killed
# (there is nothing running); the wave ends at ~1s, not ~30s.
r = mk("a1-queue-cancel", {}, ["SLEEP 0.3 a", "SLEEP 0.3 b", "SLEEP 0.3 c", "QSLEEP 30 d"],
       item_conc=1)
rec, wall, flog = run(r)
rs, done, cancel = parts(rec)
check("A1 unkeyed 4-item wave commits done on the majority", rec.get("status") == "done",
      json.dumps({k: rec.get(k) for k in ("status", "error_class", "error")})[:200])
check("A1 flipped default: three done, the UN-STARTED lane cancelled",
      len(done) == 3 and len(cancel) == 1, json.dumps([x.get("status") for x in rs]))
check("A1 the cancelled lane never spawned (zero tokens spent)", spawns_of(flog) == 3,
      f"{spawns_of(flog)} children spawned")
check("A1 the cancel is the established A5 queued-lane shape (never-launched, zero attempts)",
      all((x.get("error") or "").startswith("stopped before launch")
          and x.get("error_class") == "cancelled" and not x.get("attempts") for x in cancel),
      json.dumps([{k: x.get(k) for k in ("error", "error_class", "attempts")} for x in cancel])[:250])
check("A1 the wave ended at the majority, not at the would-be 30 s lane", wall < 10,
      f"wall={wall:.1f}s")

# ---- A2: a RUNNING lane is never auto-cancelled (the zero-loss gate) ----
# Wide admission: at majority (2/3) the third child is mid-flight for ~2 s more.
# The default race sets the cancel flag but leaves the running child alone: it
# lands, commits, and the wave drops ZERO completed answers.
r = mk("a2-running-lands", {}, ["SLEEP 0.3 a", "SLEEP 0.3 b", "SLEEP 2.0 running straggler"])
rec, wall, flog = run(r)
rs, done, cancel = parts(rec)
check("A2 in-flight straggler LANDS and commits — zero cancels (the gate, behavior-level)",
      rec.get("status") == "done" and len(done) == 3 and not cancel,
      json.dumps([{k: x.get(k) for k in ("status", "error_class")} for x in rs])[:300])
check("A2 the straggler ran its full 2 s (never killed at majority)", 2.0 <= wall < 10,
      f"wall={wall:.1f}s")
check("A2 all three children really spawned", spawns_of(flog) == 3, flog.read_text()[:200])

# ---- A3: n<=2 NEVER races ----
r = mk("a3-two-item-waits", {}, ["SLEEP 0.3 quick", "SLEEP 4.0 slow"])
rec, wall, flog = run(r)
rs, done, cancel = parts(rec)
check("A3 n=2 waits for every item — the majority bar equals all, no cancel fires",
      rec.get("status") == "done" and len(done) == 2 and not cancel,
      json.dumps([x.get("status") for x in rs])[:200])
check("A3 the slow lane ran to completion", wall >= 3.5, f"wall={wall:.1f}s")

# ---- A4: n=1 trivially waits ----
r = mk("a4-one-item", {}, ["SLEEP 0.3 only"])
rec, wall, _ = run(r)
rs, done, cancel = parts(rec)
check("A4 single-item wave commits its one lane, no cancel",
      rec.get("status") == "done" and len(done) == 1 and not cancel)

# ---- B: the authored OPT-OUT restores the pre-flip wait-all default ----
r = mk("b-opt-out-waits", {"quorum_mode": "all"},
       ["SLEEP 0.3 a", "SLEEP 0.3 b", "SLEEP 1.2 slow lane"])
rec, wall, _ = run(r)
rs, done, cancel = parts(rec)
check('B quorum_mode:"all" waits every lane despite the flipped default',
      rec.get("status") == "done" and len(done) == 3 and not cancel,
      json.dumps([x.get("status") for x in rs])[:200])

# ---- C: authored quorum_drain_s:0 on the default race = the FULL immediate cancel ----
r = mk("c-zero-drain", {"quorum_drain_s": 0},
       ["SLEEP 0.3 a", "SLEEP 0.3 b", "QSLEEP 30 running"])
rec, wall, _ = run(r)
rs, done, cancel = parts(rec)
check("C authored 0-drain restores the pre-flip kill of RUNNING lanes at majority",
      rec.get("status") == "done" and len(done) == 2 and len(cancel) == 1 and wall < 10,
      json.dumps({"wall": round(wall, 2), "statuses": [x.get("status") for x in rs]})[:200])
check("C the kill carries the quorum-moment evidence",
      any("quorum moment" in (x.get("error") or "") for x in cancel),
      json.dumps([x.get("error") for x in cancel])[:250])

# ---- C2: an authored window on the default race bounds the kill (06xk twin) ----
# Straggler lands at ~1.4 s INSIDE the 2.5 s window: nothing dies.
r = mk("c2-window-lands", {"quorum_drain_s": 2.5},
       ["SLEEP 0.3 a", "SLEEP 0.3 b", "SLEEP 1.2 drainer"])
rec, wall, _ = run(r)
rs, done, cancel = parts(rec)
check("C2 landing inside the authored window commits — zero cancels",
      rec.get("status") == "done" and len(done) == 3 and not cancel,
      json.dumps([x.get("status") for x in rs])[:200])
# Same window, straggler silent for 30 s: dies at the DEADLINE, not at majority.
r = mk("c2b-window-expires", {"quorum_drain_s": 2.5},
       ["SLEEP 0.3 a", "SLEEP 0.3 b", "QSLEEP 30 running"])
rec, wall, _ = run(r)
rs, done, cancel = parts(rec)
check("C2b the authored deadline kills the running straggler at ~2.8 s, not 0.4 s and not 30 s",
      rec.get("status") == "done" and len(done) == 2 and len(cancel) == 1 and 2.0 < wall < 10,
      f"wall={wall:.1f}s")

# ---- D: a dynamic wave that settles too small to race says so honestly ----
src = {"id": "src", "type": "echo", "output": {"items": ["SLEEP 0.3 a", "SLEEP 2.5 b"]}}
fan = {"id": "w", "type": "agent", "after": ["src"],
       "fanout": {"goal": "{item}", "items_from": "src.items", "quorum_drain_s": 1.0}}
r = mk("d-dynamic-inert", {}, [], nodes=[src, fan])
errs = wfcommon.validate_graph_errors(json.loads((r / "graph.json").read_text())["nodes"])
check("D admission accepts drain on an items_from wave (n unknown at the door)", not errs,
      json.dumps(errs)[:200])
rec, wall, _ = run(r)
rs, done, cancel = parts(rec)
ev = (r / "events.jsonl").read_text()
check("D settled 2-item wave waits for both lanes",
      rec.get("status") == "done" and len(done) == 2 and not cancel,
      json.dumps([x.get("status") for x in rs])[:200])
check("D the inert drain is RECORDED, never silent",
      "fanout.drain_inert" in ev and "quorum_drain_s" in ev,
      str([l[:160] for l in ev.splitlines() if "drain_inert" in l][:1]))

shutil.rmtree(HOME, ignore_errors=True)
print(("" if ok else "FAILURES PRESENT ") + "DONE")
sys.exit(0 if ok else 1)
