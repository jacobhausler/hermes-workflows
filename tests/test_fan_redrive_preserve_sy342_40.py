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
  X destructive leg (cycle-2 hold 1): on the converging redrive (2,4,5 create
    and answer; any formerly-done leg re-launched would die at create), the
    done legs' record FILES are byte-identical before and after — sha256 of
    the raw bytes with NO excluded field, receipt_vs_parent included.
    Aggregate certification re-adjudicates a replayed row (a problem still
    stamps), but the fresh reconciliation line rides the AGGREGATE record's
    replayed_receipts ledger, never the preserved file.
  R re-run law, rerun MODE (run 2, cycle-2 hold 3): with a drifted NON-ancestor
    node in the graph, mode=new-fingerprint-rerun re-drives that drifted
    receipt AND re-runs every leg of the re-driven fan — on main an explicit
    rerun of a failed static fan with an UNCHANGED definition starts all six.
    Preservation is the DEFAULT mode's contract only: in rerun mode the door
    drops every leg record of a re-driven fan (archived to redrive-history
    first), so the SAME scan the scheduler runs seeds nothing and all launch.
  Q quorum law (runs 4-5, cycle-2 hold 2): on a width-1 six-item fan whose
    first pass left 0,1,3 done and 2,4,5 failed, a default redrive where every
    launched create answers seeds the done legs through the SAME completion
    transition a live answer takes: replayed item 3's done reaches quorum and
    cancels queued 4 and 5 before launch, exactly as main's re-launched item 3
    does. started is exactly {2} — for the numeric quorum 4 AND the implicit
    majority. A replayed leg never skips the cancel and launches one extra
    child past where main cancels.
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

def mk(rid, graph_nodes=None, item_concurrency=6):
    r = RUNS / rid
    shutil.rmtree(r, ignore_errors=True)
    (r / "nodes").mkdir(parents=True); (r / "gates").mkdir()
    (r / "graph.json").write_text(json.dumps(
        {"name": rid, "nodes": graph_nodes if graph_nodes is not None else fan_nodes()}))
    (r / "run.json").write_text(json.dumps(
        {"hermes_bin": str(HERE / "fake"), "concurrency": 4, "node_timeout": 60,
         "item_concurrency": item_concurrency, "retry_backoff": [0.05, 0.05]}))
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
sha_after_x = {i: rec_sha(r1, f"f.{i}") for i in (0, 1, 3)}
check("X4 (iv, cycle-2 hold 1) the DONE records are BYTE-IDENTICAL across the converging "
      "aggregate — sha256 of the raw file bytes, NO excluded field: the E17 ledger line "
      "re-adjudicates onto the aggregate, never onto a preserved record",
      all(sha_after_x[i] == sha_before[i] for i in (0, 1, 3)),
      str({i: (sha_after_x[i][:8] != sha_before[i][:8]) for i in (0, 1, 3)}))

# ============ run 2: new-fingerprint-rerun — an explicit rerun RE-RUNS every fan leg ============
# Cycle-2 hold 3: preservation is the DEFAULT mode's contract. On main an
# explicit rerun of a failed static fan with an UNCHANGED fan definition
# starts all six legs (run 3's true-drift control cannot stand in for that).
# The drift here lands on an UNRELATED node (no edge into f, so f's efp is
# untouched) — the only mode-driven difference is the rerun itself: the door
# drops every leg record of the re-driven fan (archived to redrive-history
# first, the ui2-round4 law), the SAME one scan the scheduler runs seeds
# nothing, and all six launch fresh.
os.environ["FAKE_CREATE_FAIL_IF"] = "DurableFail"
r2 = mk("fx40-rerun", graph_nodes=[{"id": "prep", "type": "agent", "goal": "GOAL-FX40 prep"},
                                   fan_nodes()[0]])
boot("fx40-rerun")
hist2 = r2 / "nodes" / "f.0.redrive-history.jsonl"
check("R0 rerun mode starts with NO redrive archive (nothing dropped yet)", not hist2.exists())
g = json.loads((r2 / "graph.json").read_text())
g["nodes"][0]["goal"] = "GOAL-FX40 prep — AMENDED"
(r2 / "graph.json").write_text(json.dumps(g))
os.environ["FAKE_CREATE_FAIL_IF"] = "NoSuchToken"          # everything creates and answers
mark = n_events(r2)
out = call(action="redrive", run_id="fx40-rerun", mode="new-fingerprint-rerun")
check("R1 rerun-mode re-drives the failed fan AND the drifted sibling and names NO fan leg "
      "preserved — the explicit mode reaches the fan with preservation off (cycle-2 hold 3)",
      out.get("ok") is True and set(out.get("re_drive", [])) == {"f", "prep"}
      and not any("item" in p for p in out.get("preserved", [])),
      json.dumps(out)[:300])
st = settle("fx40-rerun", {"done", "failed"}, timeout=120)
check("R2 the rerun-mode redrive reaches done (drifted prep re-ran; every fan leg landed)",
      st.get("status") == "done" and rec(r2, "prep")["status"] == "done"
      and all(rec(r2, f"f.{i}")["status"] == "done" for i in range(6)),
      json.dumps(st.get("status")))
check("R3 rerun-mode re-runs EVERY leg of the re-driven fan: item.started covers all six "
      "(main's unchanged-definition explicit rerun starts all six)",
      started_indices_since(r2, mark) == {0, 1, 2, 3, 4, 5},
      str(sorted(started_indices_since(r2, mark))))
check("R4 the rerun re-committed fresh done records and ARCHIVED the dropped generation "
      "(nodes/f.0.redrive-history.jsonl exists; only the former efp-valid legs are dropped)",
      hist2.exists() and rec(r2, "f.0")["status"] == "done" and len(hist2.read_text().splitlines()) == 1,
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

# ============ runs 4-5: a replayed leg reaches quorum and CANCELS like a live one ============
# Cycle-2 hold 2, the reviewer's width-1 forcing: six-item fan, first pass
# 0,1,3 done / 2,4,5 failed; the default redrive answers every launched
# create. At width 1 the wave settles in item order: seeds for 0 and 1, a
# live spawn of item 2 (done=3), then the seed of item 3 reaches quorum 4 —
# the SAME completion transition a live answer runs must cancel the queued
# legs 4 and 5 before item.started (main cancels both; the first cycle's head
# started 4 and cancelled only 5). Run 4 pins the explicit numeric quorum,
# run 5 the implicit-majority default — one threshold (6//2+1 == 4), the two
# cancel shapes.
def fan_racing(fo_add):
    f = fan_nodes()[0]
    f["fanout"].pop("quorum_mode", None)     # not wait-all: this wave races
    f["fanout"].update(fo_add)
    return [f]

for _tag, _fo, _label in (("fx40-q4", {"quorum": 4}, "numeric quorum 4"),
                          ("fx40-maj", {}, "implicit majority")):
    os.environ["FAKE_CREATE_FAIL_IF"] = "DurableFail"
    r4 = mk(_tag, fan_racing(_fo), item_concurrency=1)
    booted = boot(_tag)
    check(f"Q0[{_label}] the width-1 first pass fails the fan: 0,1,3 done, 2,4,5 failed",
          "WORKFLOW_FAILED" in booted
          and all(rec(r4, f"f.{i}")["status"] == "done" for i in (0, 1, 3))
          and all(rec(r4, f"f.{i}")["status"] == "failed" for i in (2, 4, 5)),
          str({i: rec(r4, f"f.{i}")["status"] for i in range(6)}))
    sha4_before = {i: rec_sha(r4, f"f.{i}") for i in (0, 1, 3)}
    os.environ["FAKE_CREATE_FAIL_IF"] = "NoSuchToken"    # every (re-)launched create answers
    mark = n_events(r4)
    out = call(action="redrive", run_id=_tag)            # default mode: seeds 0,1,3; re-drives 2,4,5
    st = settle(_tag, {"done", "failed"})
    check(f"Q1[{_label}] the redrive converges: three seeded + item 2 land done, the run is done",
          st.get("status") == "done" and rec(r4, "f")["status"] == "done",
          json.dumps(st.get("status")))
    started = started_indices_since(r4, mark)
    check(f"Q2[{_label}] the replayed item 3 reaches quorum through the LIVE transition: "
          f"started == {{2}} — 4 and 5 cancel before launch, no extra child spawn (cycle-2 hold 2)",
          started == {2}, f"started={sorted(started)}")
    check(f"Q3[{_label}] the cancelled legs committed the cancelled verdict (records f.4/f.5 "
          f"carry error_class=cancelled)",
          all(rec(r4, f"f.{i}").get("error_class") == "cancelled" for i in (4, 5)),
          json.dumps({i: rec(r4, f"f.{i}").get("error_class") for i in (4, 5)})[:200])
    check(f"Q4[{_label}] the seeded legs stayed byte-frozen through the converging "
          f"certification (hold 1 on this shape too)",
          all(rec_sha(r4, f"f.{i}") == sha4_before[i] for i in (0, 1, 3)))

# teardown: stop anything still live so no daemon outlives the file
for _rid in ("fx40-preserve", "fx40-rerun", "fx40-amend", "fx40-q4", "fx40-maj"):
    _st = call(action="status", run_id=_rid)
    if _st.get("status") in ("running", "pending", "interrupted"):
        call(action="stop", run_id=_rid)

print("ALL PASS" if ok else "FAILURES PRESENT")
sys.exit(0 if ok else 1)
