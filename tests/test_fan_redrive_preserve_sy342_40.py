#!/usr/bin/env python3
"""est-sy342.40 — a same-fingerprint fan redrive preserves DONE legs byte-exact.

Field incident (live v2.3.1, run 20261206-133910-routing-plan-v4-gauntlet,
14:56:16Z): a 6-item fan left items 0,1,3 done and 2,4,5 failed at session
create. The `redrive` verb (default mode same-fingerprint-resume) answered and
logged `run.redriven` naming wave_2.0/.1/.3 as PRESERVED; the scheduler then
logged item.started for ALL SIX under new skeys and the same item efp; item 0's
fresh create died and its failure record replaced the committed done record.
The receipt promised preservation; the scheduler re-launched (and re-killed)
exactly the legs the receipt named — two derivations of "what stands", no one
computation.

The law this file pins (door and scheduler agree by CONSTRUCTION, not by
mirrored rules):

  P replay-skip law: over a six-item fan (quorum_mode "all") whose first pass
    committed items 0,1,3 done and failed 2,4,5 at create, a default-mode
    redrive starts ONLY items 2,4,5: the done legs' record bytes are
    sha256-identical before and after, even though every (re-)launched create
    dies in this phase, and the preserved set the redrive reply and the
    run.redriven event name is EXACTLY the set that never started
    (door reply == spawn trace, the bead's acceptance).
  X destructive leg: on the converging redrive (2,4,5 create and answer; any
    formerly-done leg re-launched would die at create), the done legs still
    keep status/output/efp/committed_at — the committed fact survives the
    re-drive; only the E17 receipt_vs_parent ledger line may be re-stamped.
  R re-run law, rerun MODE (run 2): with a drifted NON-ancestor node in the
    graph, mode=new-fingerprint-rerun re-drives that drifted receipt and the
    failed fan, while the fan's efp-valid done legs stay preserved: started is
    only {2,4,5} and the done records survive (one map, either mode).
  A re-run law, drift INVALIDATION (run 3): drift the fan's own def (amend's
    mechanism) and every leg record turns stale — the run reads interrupted
    (the failed verdict itself went stale with the graph), the resume boot
    re-launches ALL SIX legs, and the re-committed records carry the NEW efp:
    invalidated items must still re-run.

Style: PASS/FAIL lines + exit code (test_failures_0923 house style, as
#692's). Children are tests/fake_hermes.py under FAKE_MODE=create_fail with
FAKE_CREATE_FAIL_IF token-gating (marker-in-prompt discrimination, inert
without the env): items carrying 'DurableDone'/'DurableFail' in their rendered
goal answer or die at create per phase. Event latches with bounds — no sleep
decides pass or fail.
"""
import hashlib, importlib.util, json, os, shutil, subprocess, sys, time
from pathlib import Path

HERE = Path(__file__).resolve().parent
BUILD = HERE.parent
HOME = HERE / "home_fx40"
RUNS = HOME / "workflows"
shutil.rmtree(HOME, ignore_errors=True); HOME.mkdir(); RUNS.mkdir()
os.environ["HERMES_HOME"] = str(HOME)
os.environ["WF_RUNS_ROOT"] = str(RUNS)     # #71 law: env pin, not home alone
os.environ["FAKE_LOG"] = str(HOME / "fake.log")
os.environ["WORKFLOW_DOOR"] = "off"        # this file pins redrive replay, not admission
sys.path.insert(0, str(BUILD))

ok = True
def check(label, cond, detail=""):
    global ok
    print(("PASS " if cond else "FAIL ") + label + ("" if cond or not detail else f"  {detail}"), flush=True)
    ok = ok and bool(cond)

specd = importlib.util.spec_from_file_location("hwfx40_door", BUILD / "__init__.py")
door = importlib.util.module_from_spec(specd); specd.loader.exec_module(door)
try:
    import wf_test_isolation as _iso; _iso.install(door)   # #71 writer pin
except Exception:
    pass
def call(**a):
    return json.loads(door.handle(a))

SCHEMA = {"type": "object", "properties": {"result": {"type": "string"}},
          "required": ["result"]}

def fan_nodes():
    return [{"id": "f", "type": "agent", "goal": "GOAL-FX40 base",
             "schema": SCHEMA,
             "fanout": {"items": [{"q": f"alpha{i} " + ("DurableDone" if i in (0, 1, 3) else "DurableFail")}
                                  for i in range(6)],
                        "goal": "GOAL-FX40 {q}", "quorum_mode": "all"},
             "retry": {"transient": 0}}]   # terminal create death, one spawn per attempt

def mk(rid):
    r = RUNS / rid
    shutil.rmtree(r, ignore_errors=True)
    (r / "nodes").mkdir(parents=True); (r / "gates").mkdir()
    (r / "graph.json").write_text(json.dumps({"name": rid, "nodes": fan_nodes()}))
    (r / "run.json").write_text(json.dumps(
        {"hermes_bin": str(HERE / "fake"), "concurrency": 4, "node_timeout": 60,
         "item_concurrency": 6, "retry_backoff": [0.05, 0.05]}))
    return r

def boot(rid, timeout=180):
    return subprocess.run([sys.executable, str(BUILD / "wf.py"), "run", rid],
                          env=dict(os.environ, HERMES_HOME=str(HOME)),
                          capture_output=True, text=True, timeout=timeout).stdout.strip()

def events(r):
    try:
        return [json.loads(l) for l in (r / "events.jsonl").read_text().splitlines()]
    except FileNotFoundError:
        return []

def n_events(r):
    try:
        return len((r / "events.jsonl").read_text().splitlines())
    except FileNotFoundError:
        return 0

def rec(r, stem):
    return json.loads((r / "nodes" / f"{stem}.json").read_text())

def rec_sha(r, stem):
    return hashlib.sha256((r / "nodes" / f"{stem}.json").read_bytes()).hexdigest()

def started_indices_since(r, mark):
    return {e["index"] for e in events(r)[mark:]
            if e.get("event") == "item.started" and e.get("node") == "f"}

def settle(rid, want, timeout=120):
    # Latch on the durable verdict, then DRAIN liveness: a runner can publish
    # runner_exit.json a beat before its process exits, and redrive refuses to
    # replace a live generation (X1's race, timing-dependent on host load).
    deadline = time.monotonic() + timeout
    st = {}
    while time.monotonic() < deadline:
        st = call(action="status", run_id=rid)
        if st.get("status") in want and not st.get("runner_live"):
            return st
        time.sleep(0.2)
    return call(action="status", run_id=rid)   # final read; the check reports the miss

# ============ run 1: the bead's shape — two redrives over a failed fan ============
os.environ["FAKE_MODE"] = "create_fail"
os.environ["FAKE_CREATE_FAIL_IF"] = "DurableFail"    # first pass: done legs answer, fail legs die at create
r1 = mk("fx40-preserve")
booted = boot("fx40-preserve")
check("F0 the first pass fails the fan: items 0,1,3 done, items 2,4,5 failed session_create_failed",
      "WORKFLOW_FAILED" in booted
      and all(rec(r1, f"f.{i}")["status"] == "done" for i in (0, 1, 3))
      and all(rec(r1, f"f.{i}")["status"] == "failed"
              and rec(r1, f"f.{i}").get("error_class") == "session_create_failed" for i in (2, 4, 5))
      and rec(r1, "f")["status"] == "failed",
      booted[-160:] + " " + str({i: rec(r1, f"f.{i}")["status"] for i in range(6)}))
sha_before = {i: rec_sha(r1, f"f.{i}") for i in (0, 1, 3)}
rec_before = {i: rec(r1, f"f.{i}") for i in (0, 1, 3)}

os.environ["FAKE_CREATE_FAIL_IF"] = "DurableDone,DurableFail"   # EVERY (re-)launched create dies
mark = n_events(r1)
out = call(action="redrive", run_id="fx40-preserve")            # no mode: same-fingerprint-resume
check("P1 the default-mode redrive answers re_drive=[f] and names the three DONE legs preserved",
      out.get("ok") is True and out.get("mode") == "same-fingerprint-resume"
      and out.get("re_drive") == ["f"]
      and sorted(p["item"] for p in out.get("preserved", []) if p.get("node") == "f" and "item" in p)
      == ["0", "1", "3"],
      json.dumps(out)[:260])
st = settle("fx40-preserve", {"failed", "done"})
started = started_indices_since(r1, mark)
check("P2 (i) item.started fired ONLY for the failed items 2,4,5 — the done legs never re-launched",
      started == {2, 4, 5}, f"started={sorted(started)}")
sha_after = {i: rec_sha(r1, f"f.{i}") for i in (0, 1, 3)}
check("P3 (ii) the DONE legs' record bytes are sha256-identical across the redrive, even though "
      "every re-launched create died",
      all(sha_after[i] == sha_before[i] for i in (0, 1, 3)),
      str({i: (sha_after[i][:8] != sha_before[i][:8]) for i in (0, 1, 3)}))
_pres_ev = [e for e in events(r1)[mark:] if e.get("event") == "run.redriven"]
pres_event = sorted(next(iter(_pres_ev), {}).get("preserved", []))
check("P4 (iii) the run.redriven event names the preserved legs as f.0/f.1/f.3",
      pres_event == ["f.0", "f.1", "f.3"], json.dumps(pres_event))
check("P5 (iii) the door's preserved set is EXACTLY the set that never started (reply == spawn trace)",
      {p["item"] for p in out.get("preserved", []) if "item" in p}
      == {str(i) for i in {0, 1, 2, 3, 4, 5} - started},
      f"preserved={sorted(p['item'] for p in out.get('preserved', []) if 'item' in p)} started={sorted(started)}")
check("P6 the re-driven legs re-failed (every create dies in this phase), so the run ends failed again",
      st.get("status") == "failed"
      and all(rec(r1, f"f.{i}")["status"] == "failed" for i in (2, 4, 5)),
      json.dumps(st.get("status")))

# ---- X: the destructive leg — converging redrive where a (re-)launched DONE leg would die ----
os.environ["FAKE_CREATE_FAIL_IF"] = "DurableDone"   # re-launched done legs die; the failed legs create+answer
mark = n_events(r1)
out = call(action="redrive", run_id="fx40-preserve")
check("X1 the second redrive again names the three DONE legs preserved",
      out.get("ok") is True
      and sorted(p["item"] for p in out.get("preserved", []) if "item" in p) == ["0", "1", "3"],
      json.dumps(out)[:260])
st = settle("fx40-preserve", {"done", "failed"}, timeout=120)
check("X2 the run reaches done (legs 2,4,5 landed; the wave completed)",
      st.get("status") == "done", json.dumps(st.get("status")))
check("X3 (iv) the done legs never re-launched on the converging pass either",
      started_indices_since(r1, mark) == {2, 4, 5},
      str(sorted(started_indices_since(r1, mark))))
_x_bad = []
for i in (0, 1, 3):
    now = rec(r1, f"f.{i}")
    orig = rec_before[i]
    if (now.get("status") != "done" or now.get("output") != orig.get("output")
            or now.get("efp") != orig.get("efp")
            or now.get("committed_at") != orig.get("committed_at")
            or {k: v for k, v in now.items() if k != "receipt_vs_parent"}
            != {k: v for k, v in orig.items() if k != "receipt_vs_parent"}):
        _x_bad.append(i)
check("X4 (iv) the DONE records SURVIVE the converging aggregate: status/output/efp/committed_at "
      "intact; only the E17 receipt_vs_parent ledger line may re-stamp",
      not _x_bad, f"drifted legs {_x_bad}")

# ============ run 2: new-fingerprint-rerun — drifted SOLO re-runs, valid fan legs stand ============
# The fan's own records sit under the fan's own efp, so a fan-level "drift then
# resume-mode" is the interrupted-refusal shape (run 3 drives that path by boot).
# Here the drift lands on an UNRELATED node (no edge into f, so f's efp is
# untouched): rerun-mode re-drives the drifted receipt (692's D law) while the
# fan's efp-valid done legs stay preserved and un-started — one scan decides
# both sides regardless of mode.
os.environ["FAKE_CREATE_FAIL_IF"] = "DurableFail"
r2 = mk("fx40-rerun")
(r2 / "graph.json").write_text(json.dumps({"name": "fx40-rerun", "nodes": [
    {"id": "prep", "type": "agent", "goal": "GOAL-FX40 prep"},
    fan_nodes()[0]]}))          # prep is NOT an ancestor of f: its def drift cannot move f's efp
boot("fx40-rerun")
rec2_before = {i: rec(r2, f"f.{i}") for i in (0, 1, 3)}
g = json.loads((r2 / "graph.json").read_text())
g["nodes"][0]["goal"] = "GOAL-FX40 prep — AMENDED"
(r2 / "graph.json").write_text(json.dumps(g))
os.environ["FAKE_CREATE_FAIL_IF"] = "NoSuchToken"          # everything creates and answers
mark = n_events(r2)
out = call(action="redrive", run_id="fx40-rerun", mode="new-fingerprint-rerun")
check("R1 rerun-mode re-drives the failed fan AND the drifted sibling, still naming the DONE legs preserved",
      out.get("ok") is True and set(out.get("re_drive", [])) == {"f", "prep"}
      and sorted(p["item"] for p in out.get("preserved", []) if "item" in p) == ["0", "1", "3"]
      and all(p.get("node") == "f" for p in out.get("preserved", []) if "item" in p),
      json.dumps(out)[:300])
st = settle("fx40-rerun", {"done", "failed"}, timeout=120)
check("R2 the rerun-mode redrive reaches done (drifted prep re-ran; legs 2,4,5 landed)",
      st.get("status") == "done" and rec(r2, "prep")["status"] == "done",
      json.dumps(st.get("status")))
check("R3 rerun-mode skips what it preserved: item.started only for legs 2,4,5",
      started_indices_since(r2, mark) == {2, 4, 5},
      str(sorted(started_indices_since(r2, mark))))
check("R4 the preserved legs' committed facts survived the rerun-mode pass too "
      "(only the E17 receipt_vs_parent ledger line may re-stamp)",
      all((lambda now, orig: now.get("status") == "done"
           and {k: v for k, v in now.items() if k != "receipt_vs_parent"}
           == {k: v for k, v in orig.items() if k != "receipt_vs_parent"})(
              rec(r2, f"f.{i}"), rec2_before[i]) for i in (0, 1, 3)),
      json.dumps(rec(r2, "f.0"))[:160])

# ============ run 3: an amend-drifted fan re-runs its DONE legs (invalidation still re-runs) ====
# Drift f's own def (amend's very mechanism): every leg record turns
# efp-invalid, replay_preserved goes empty, and a runner boot over the drifted
# graph re-launches ALL SIX — the stale==pending law (partial-rescue #134)
# applied per leg. A same-fingerprint redrive here is the honest interrupted
# refusal (the failed verdict itself went stale with the graph): the resume
# rides the boot, which is what `wait`/watchdog revive does.
os.environ["FAKE_CREATE_FAIL_IF"] = "DurableFail"
r3 = mk("fx40-amend")
boot("fx40-amend")
efp0 = rec(r3, "f.0")["efp"]
at0 = rec(r3, "f.0")["committed_at"]
g = json.loads((r3 / "graph.json").read_text())
g["nodes"][0]["goal"] = "GOAL-FX40 base — AMENDED"
(r3 / "graph.json").write_text(json.dumps(g))
os.environ["FAKE_CREATE_FAIL_IF"] = "NoSuchToken"
mark = n_events(r3)
st = settle("fx40-amend", {"done", "failed"}, timeout=10)   # nothing runs yet: dead runner, stale records
check("A0 a drifted graph turns the failed verdict stale: the run reads interrupted (not redrivable)",
      st.get("status") == "interrupted", json.dumps(st.get("status")))
boot("fx40-amend")                                           # the resume boot (watchdog/wait shape)
st = settle("fx40-amend", {"done", "failed"})
check("A1 amend-invalidated DONE legs RE-RUN: item.started covers all six on the drifted boot",
      st.get("status") == "done" and started_indices_since(r3, mark) == {0, 1, 2, 3, 4, 5},
      st.get("status") and f"started={sorted(started_indices_since(r3, mark))}")
check("A2 the re-run legs' records are overwritten under the NEW efp (the stale fact re-commits, "
      "the fresh answer is the new truth)",
      rec(r3, "f.0")["status"] == "done" and rec(r3, "f.0")["efp"] != efp0
      and rec(r3, "f.0")["committed_at"] != at0,
      json.dumps(rec(r3, "f.0"))[:200])

# teardown: stop anything still live so no daemon outlives the file
for _rid in ("fx40-preserve", "fx40-rerun", "fx40-amend"):
    _st = call(action="status", run_id=_rid)
    if _st.get("status") in ("running", "pending", "interrupted"):
        call(action="stop", run_id=_rid)

print("ALL PASS" if ok else "FAILURES PRESENT")
sys.exit(0 if ok else 1)
