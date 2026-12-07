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
    Aggregate certification re-adjudicates a replayed row — a problem still
    stamps and still refuses done — but a CLEAN adjudication is recorded by
    the aggregate's own done: the receipt keeps its E17 line from its commit
    boot, and the preserved file is never rewritten.
  R re-run law, rerun MODE (run 2, cycle-2 hold 3): with a drifted NON-ancestor
    node in the graph, mode=new-fingerprint-rerun re-drives that drifted
    receipt AND re-runs every leg of the re-driven fan — on main an explicit
    rerun of a failed static fan with an UNCHANGED definition starts all six.
    Preservation is the DEFAULT mode's contract only: in rerun mode the door
    drops every leg record of a re-driven fan (archived to redrive-history
    first), so the SAME scan the scheduler runs seeds nothing and all launch.
  Q quorum law (runs 4-5, cycle-2 hold 2): on a width-1 six-item fan whose
    first pass left 0,1,3 done and 2,4,5 failed, a default redrive where every
    launched create answers carries the three seeded dones into the wave, and
    item 2's live landing crosses quorum 4: the wave cancels queued 4 and 5
    before launch, exactly as main's re-launched item 3 does. started is
    exactly {2} — for the numeric quorum 4 AND the implicit majority. A
    replayed leg never skips the cancel and launches one extra child past
    where main cancels.
  C crash-recovery law (run 6, cycle-3 hold): the cancel a replay-sourced
    cutoff fires may drop only a leg that NEVER STARTED. A leg whose own record
    still carries the spawn-time started marker (status `running`, no commit)
    had already left the queue when the runner died — its work is spent, so the
    resume RE-DRIVES it and the aggregate lands every output (width 3: two
    committed winners plus one harvested-but-uncommitted leg = three outputs,
    not a done over a cancelled third). The fact is the ledger the engine
    already writes: the marker record itself — no new stored field, no
    boot-kind plumbing, no PID test; the runs 4-5 cancellation is the same
    scan read the other way (a leg with no marker belongs to the cutoff).
  S cutoff-source law (runs 7-8, exact-head hold on #820 at 5e77dbaf): the C
    exemption is owed only where the cutoff is REPLAY-ONLY — quorum satisfied
    by the standing receipts ALONE. The source is a scan-time classification
    of the ledger, made once before any live work can contribute: the LAST
    COUNTED receipt proves only the ORDER votes landed, never that preserved
    receipts alone were enough. Runs 4-5 pin the LIVE cutoff (a fresh
    completion reaches threshold -> marker legs cancel exactly as main
    cancels); run 8 pins both MIXED orderings, where seeding and landing
    interleave and a completion-transition view lets the landing INDEX decide
    the outcome — a scan-time source is order-free, so both orderings land
    identically. A cancelled-at-quorum pending item is NOT a preserved
    receipt — nothing stands for it.
  A re-run law, drift INVALIDATION (run 3): drift the fan's own def (amend's
    mechanism) and every leg record turns stale — the run reads interrupted
    (the failed verdict itself went stale with the graph), the resume boot
    re-launches ALL SIX legs, and the re-committed records carry the NEW efp:
    invalidated items must still re-run.
  D dynamic-roster law (run 9, exact-head hold finding 2 on #835): the scan's
    success/marker classification is STATIC-roster-only. An items_from leg has
    no 1:1 mapping onto a graph index the efp can prove (its values ride an
    upstream record's OUTPUT and can move under a byte-identical efp), so
    dispatch re-launches a dynamic wave wholesale — and then the door's
    preserved reply, the run.redriven event, the child ledger and the spawn
    trace must ALL agree nothing item-level was preserved. A dynamic done row
    advertised as preserved is a receipt the wave overwrites (main's false
    claim, red at cf0a5b1b). Reply, ledger, events and canonical bytes are
    tested together. D7-D9 (the exact-head review of #835) close this file's
    two blind spots on that shape: the standing PRODUCER receipt must survive
    the wholesale re-drive, every re-driven leg must leave its archive line,
    and the start claims are checked against the ACTUAL spawns (the fake
    child's invocation log and the runner's spawn ledger) — an
    `item.started`-only assertion can agree with a wave that never spawned.
  N ledger-name law (run 10, exact-head hold 1 on #835): a fan's item receipt
    is `<full node id>.<decimal index>.json`, and a node id may legally carry
    dots and digits. Read relative to the fan's own id, `nodes/wave.batch.0.json`
    is item 0 of the fan `wave.batch` — a first-dot split called it `batch.0`,
    dispatch could not use the key, the door advertised a name no file has, and
    the wave relaunched all six and re-killed the three receipts it promised.
    Read as a `<fan>.[0-9]*` wildcard, the same rule claimed the aggregate
    record of the independent node `wave.batch.7report` as an item of the fan
    (the rework-side face: test_rework_bounded_790 legE2). Run 10 is run 1's P
    block over the dotted id with the dotted sibling node in the ledger
    namespace, and the starts asserted against the actual spawn trace.
    wfcommon.fan_item_record_id is the ONE predicate; nothing re-derives it.
  O ledger-ownership law (run 11, exact-head hold 3 on #835): the NAME law is
    necessary and not sufficient, because a filename carries neither fact that
    decides ownership — that the writer DECLARES a fan-out, and that the row's
    name is not another node's id. `fan.7` beside the fan `fan`, and `fix.7`
    beside a `fix` that is no fan at all, are the two shapes the holds struck:
    the door's redrive scan archived and unlinked a receipt the fan never wrote,
    the rework round re-spawned the child (test_rework_bounded_790 legE3/legE4),
    a foreign lane's running row was handed out as this lane's kill handle, and
    the adoption face listed an item index no roster holds. The ONE enumeration
    seam (wfcommon.fan_item_record_paths) now reads the graph, and every consumer
    hands it the graph.

Style: PASS/FAIL lines + exit code (test_failures_0923 house style, as
#692's). Children are tests/fake_hermes.py under FAKE_MODE=create_fail with
FAKE_CREATE_FAIL_IF token-gating (marker-in-prompt discrimination, inert
without the env): items carrying 'DurableDone'/'DurableFail' in their rendered
goal answer or die at create per phase. Event latches with bounds — no sleep
decides pass or fail.
"""
import hashlib, importlib.util, json, os, re, shutil, subprocess, sys, time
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

def boot(rid, timeout=180, want_proc=False, extra_env=None):
    # want_proc/extra_env (cycle 3, crash leg): the leg needs the return code (the
    # runner SIGKILLs itself at the finalize hook) and a per-boot env. Plain
    # callers keep the old contract — the stripped stdout.
    p = subprocess.run([sys.executable, str(BUILD / "wf.py"), "run", rid],
                       env=dict(os.environ, HERMES_HOME=str(HOME), **(extra_env or {})),
                       capture_output=True, text=True, timeout=timeout)
    return p if want_proc else p.stdout.strip()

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

def rec_opt(r, stem):
    """A check's DETAIL text must never be what kills a run: a mutation that
    deletes a record reports `{"missing": stem}`, not a traceback."""
    try:
        return rec(r, stem)
    except FileNotFoundError:
        return {"missing": stem}

def rec_sha(r, stem):
    """Record bytes as a digest, or a sentinel naming the absence: a check's
    DETAIL must not be what kills a mutation round, and `== sha` against a
    missing record is a FAIL, which is the truth (a leg whose receipt vanished
    did not keep its bytes)."""
    try:
        return hashlib.sha256((r / "nodes" / f"{stem}.json").read_bytes()).hexdigest()
    except FileNotFoundError:
        return "MISSING:" + stem

def started_indices_since(r, mark, node="f"):
    return {e["index"] for e in events(r)[mark:]
            if e.get("event") == "item.started" and e.get("node") == node}

def ledger_rows(r):
    """The runner's own spawn ledger (one row per admitted runner/child spawn)."""
    try:
        return [json.loads(l) for l in (r / "spawn-ledger.jsonl").read_text().splitlines()
                if l.strip()]
    except FileNotFoundError:
        return []

def ledger_child_indices(r, nid, since=0):
    """Item indices of THIS node's child spawns, read from the ledger rows
    appended after `since` — the actual spawn trace, not the event log."""
    return [e.get("index") for e in ledger_rows(r)[since:]
            if e.get("role") == "child" and e.get("node") == nid]

def fake_index_calls(pattern, n, since=0):
    """Actual fake invocations per fan item: ONE FAKE_LOG line is ONE spawn, so
    the count of lines whose goal matches `pattern` (one anchored group, digits
    0..n-1) is the count of spawns that item's leg saw."""
    out = {i: 0 for i in range(n)}
    rx = re.compile(pattern)
    for ln in FAKELOG.read_text().splitlines()[since:]:
        m = rx.search(ln)
        if m:
            out[int(m[1])] += 1
    return out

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

# ============ runs 4-5: the seeded dones plus one live landing CANCEL like a live one ============
# Cycle-2 hold 2, the reviewer's width-1 forcing: six-item fan, first pass
# 0,1,3 done / 2,4,5 failed; the default redrive answers every launched
# create. At width 1 the wave settles in item order: three seeded dones ride
# into the boot (count 3 < quorum 4 — not replay-only), item 2 spawns and its
# live landing crosses quorum 4 — the SAME completion transition a live answer
# always ran cancels the queued legs 4 and 5 before item.started (main cancels
# both; the first cycle's head started 4 and cancelled only 5). Run 4 pins the
# explicit numeric quorum, run 5 the implicit-majority default — one threshold
# (6//2+1 == 4), the two cancel shapes.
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
    check(f"Q2[{_label}] the seeded dones plus item 2's LIVE landing cross the threshold on the "
          f"completion transition: started == {{2}} — 4 and 5 cancel before launch, no extra "
          f"child spawn (cycle-2 hold 2)",
          started == {2}, f"started={sorted(started)}")
    check(f"Q3[{_label}] the cancelled legs committed the cancelled verdict (records f.4/f.5 "
          f"carry error_class=cancelled)",
          all(rec(r4, f"f.{i}").get("error_class") == "cancelled" for i in (4, 5)),
          json.dumps({i: rec(r4, f"f.{i}").get("error_class") for i in (4, 5)})[:200])
    check(f"Q4[{_label}] the seeded legs stayed byte-frozen through the converging "
          f"certification (hold 1 on this shape too)",
          all(rec_sha(r4, f"f.{i}") == sha4_before[i] for i in (0, 1, 3)))

# ============ run 6: CRASH RECOVERY — a replayed leg cancels only a NEVER-STARTED
# leg (cycle-3 hold) ============
# The reviewer's width-3 forcing (review-fx40b-lap6.md; work/r40b/force-765-crash.py):
# a three-item racing fan at width 3, the runner SIGKILLed at item 2's finalize
# instant. Items 0 and 1 are committed done; item 2's answer is already harvested
# in its child log while its canonical record still sits at the spawn-time
# `running` status. On the resume boot the two replayed legs reach the implicit
# majority (2 of 3) BEFORE item 2 is dispatched. At d5ae4391 that pre-latched
# cancel cancelled the interrupted leg and the wave reported done with TWO
# outputs; origin/main and 14fd85af recover it and land three. The fact that tells
# the two legs apart is ALREADY on the ledger: f.2's record carries the started
# marker (write_spawn_record's spawn record, booked before the exec), while a
# genuinely queued leg has no file at all — or a committed failed fact the redrive
# verb deletes, which is how the runs 4-5 legs keep cancelling 4 and 5. Started
# means RECOVER; never-started means the cancel owns it. ONE predicate
# (wf.item_had_started), no new stored field.
os.environ.pop("FAKE_MODE", None)          # honest children: every create answers
os.environ.pop("FAKE_CREATE_FAIL_IF", None)
r6 = mk("fx40-crash", [{"id": "f", "type": "agent", "goal": "GOAL-FX40 crash base",
                        "schema": SCHEMA,
                        "fanout": {"items": [{"goal": f"GOAL-FX40 crash {i} reply QSLEEP {s}"}
                                             for i, s in ((0, "0.6"), (1, "0.6"), (2, "2.0"))],
                                   "goal": "GOAL-FX40 crash {q}"},
                        "retry": {"transient": 0}}], item_concurrency=3)
p6 = boot("fx40-crash", want_proc=True, timeout=120,
          extra_env={"WF_TEST_KILL_ITEM_AT_FINALIZE": "2"})
rec6 = {i: rec(r6, f"f.{i}") for i in range(3)}
check("C0 the crash setup holds: the runner died at item 2's finalize, 0/1 committed done, and "
      "item 2's record is the SPAWN-TIME started marker with its answer already in its child log",
      p6.returncode < 0 and "WORKFLOW_" not in (p6.stdout + p6.stderr)
      and rec6[0]["status"] == "done" and rec6[1]["status"] == "done"
      and rec6[2]["status"] == "running"
      and bool(rec6[2].get("pid")) and bool(rec6[2].get("started"))
      and '"result": "ok"' in Path(rec6[2]["log_path"]).read_text(),
      f"rc={p6.returncode} statuses={[rec6[i]['status'] for i in range(3)]}")
sha6_before = {i: rec_sha(r6, f"f.{i}") for i in (0, 1)}
mark = n_events(r6)
out6 = boot("fx40-crash", timeout=180)
settle("fx40-crash", {"done", "failed"})
agg6 = rec(r6, "f")
check("C1 (cycle-3 hold) the resume RECOVERS the interrupted leg: item 2 commits done with its "
      "answer and the aggregate lands THREE outputs (d5ae4391 cancelled it and shipped two)",
      "WORKFLOW_DONE" in out6 and rec(r6, "f.2")["status"] in ("done", "partial")
      and rec(r6, "f.2").get("output") is not None and agg6["status"] == "done"
      and len((agg6.get("output") or {}).get("items") or []) == 3,
      json.dumps({"item2": rec(r6, "f.2").get("status"),
                  "out2": rec(r6, "f.2").get("output"), "agg": agg6.get("status"),
                  "n_items": len(((agg6.get("output") or {}).get("items") or []))}))
check("C2 the recovery cost NOTHING to the preserved legs: item.started fired only for the "
      "interrupted leg and the two committed records stayed byte-frozen",
      started_indices_since(r6, mark) == {2}
      and all(rec_sha(r6, f"f.{i}") == sha6_before[i] for i in (0, 1)),
      str(sorted(started_indices_since(r6, mark))))

# ============ run 7: the cutoff is judged by SOURCE, not by dispatch timing
# (cycle-4 hold; the reviewer's width-1 boundary forcing — review-fx40c-lap6.md,
# work/r40c/boundary.py) ============
# Six-item static fan at width 1, explicit numeric quorum 3, quorum_drain_s 0.
# The first pass leaves items 0,1 committed done and item 2 create-failed, and
# dies mid item 3 — at the pre-Popen started marker (S-A: pid null, child log
# empty, ZERO child calls) and at the finalize instant (S-B: pid proven, answer
# already in the child log). The resume boot replays 0,1 (count 2 < 3), re-
# drives item 2, and item 2's answer — a LIVE completion on this boot — latches
# the quorum bit at count 3 BEFORE item 3's dispatch ever runs. The bit's source
# is not a replayed receipt, so the running-marker leg must land exactly where
# origin/main's cancelled straggler lands: cancelled, never spawned. At
# ecaec3b7 the cancel view's dispatch-instant snapshot masked this live bit and
# the leg really spawned (boundary2-head.log: starts [2,3], cancelled [4,5] —
# main starts [0,1,2] and cancels [3,4,5]). S-C keeps the OTHER half alive at
# width 1: when the bit's source IS replay (the #765 shape with the recovery
# width forced to 1, so the two seeds latch the majority before the interrupted
# leg is serialized to dispatch), the running-marker leg must still RECOVER.
def src_fan(prefix):
    f = fan_nodes()[0]
    f["fanout"].pop("quorum_mode")           # racing wave, explicit cutoff
    f["fanout"]["items"] = [{"q": f"{prefix}{i} " + ("DurableDone" if i in (0, 1, 3) else "DurableFail")}
                            for i in range(6)]
    f["fanout"].update(quorum=3, quorum_drain_s=0)
    return [f]

os.environ["FAKE_MODE"] = "create_fail"
os.environ["FAKE_CREATE_FAIL_IF"] = "DurableFail"   # first pass: 0,1 answer; 2 dies at create
FAKELOG = Path(os.environ["FAKE_LOG"])
def child_calls(token):
    return FAKELOG.read_text().count(token) if FAKELOG.exists() else 0

# --- S-A: crash AT the started marker — pre-Popen, no exec, no session (the
# review: "the marker written before Popen also cannot by itself prove a
# session opened"; recovery must NOT depend on that distinction) ---
SHIM = HOME / "marker-shim.py"
SHIM.write_text(
    "import os, sys\n"
    "sys.path.insert(0, os.environ['FX40_BUILD'])\n"
    "import wf\n"
    "_w = wf.write_spawn_record\n"
    "def _m(run, node, byid, index, *a, **k):\n"
    "    _w(run, node, byid, index, *a, **k)\n"
    "    if node.get('id') == 'f' and index == 3:\n"
    "        os.environ['WF_TEST_KILL_AT_SPAWN_MARKER'] = '1'\n"
    "wf.write_spawn_record = _m\n"
    "wf.main(sys.argv[1])\n")
r7a = mk("fx40-src-marker", src_fan("zeta"), item_concurrency=1)
p7a = subprocess.run([sys.executable, str(SHIM), "fx40-src-marker"],
                     env=dict(os.environ, FX40_BUILD=str(BUILD)),
                     capture_output=True, text=True, timeout=180)
rec7a3 = rec(r7a, "f.3")
check("S-A0 the marker-crash setup holds: 0,1 done, 2 create-failed, item 3 sits at the "
      "PRE-POPEN started marker — pid null, child log empty, zero child calls",
      p7a.returncode < 0 and "WORKFLOW_" not in (p7a.stdout + p7a.stderr)
      and rec(r7a, "f.0")["status"] == "done" and rec(r7a, "f.1")["status"] == "done"
      and rec(r7a, "f.2").get("error_class") == "session_create_failed"
      and rec7a3["status"] == "running" and rec7a3.get("pid") is None
      and Path(rec7a3["log_path"]).read_bytes() == b"" and child_calls("zeta3") == 0,
      f"rc={p7a.returncode} " + json.dumps(rec7a3)[:160])
sha7a = {i: rec_sha(r7a, f"f.{i}") for i in (0, 1)}
os.environ["FAKE_CREATE_FAIL_IF"] = "NoSuchToken"        # every launched create answers now
mark = n_events(r7a)
out7a = boot("fx40-src-marker", timeout=180)
settle("fx40-src-marker", {"done", "failed"})
check("S-A1 (cycle-4 hold, wrong launch) the resume starts EXACTLY the re-driven failed leg 2 — "
      "item 3's marker must not survive the cutoff this boot's own completions reached "
      "(red at ecaec3b7: started [2, 3], boundary2-head.log)",
      started_indices_since(r7a, mark) == {2}, str(sorted(started_indices_since(r7a, mark))))
check("S-A2 item 3 committed the cancel verdict (failed/cancelled, no output) — a cancelled "
      "at-quorum pending item is NOT a preserved receipt",
      rec(r7a, "f.3")["status"] == "failed"
      and rec(r7a, "f.3").get("error_class") == "cancelled"
      and rec(r7a, "f.3").get("output") is None, json.dumps(rec(r7a, "f.3"))[:200])
check("S-A3 the cancel cost nothing else: 4 and 5 cancel too, the run is done over the three "
      "banked/landed outputs, records f.0/f.1 stayed byte-frozen, and item 3 never ran a child "
      "across the whole run",
      "WORKFLOW_DONE" in out7a and rec(r7a, "f")["status"] == "done"
      and all(rec(r7a, f"f.{i}").get("error_class") == "cancelled" for i in (3, 4, 5))
      and rec(r7a, "f.2")["status"] == "done" and rec(r7a, "f.2").get("output") is not None
      and all(rec_sha(r7a, f"f.{i}") == sha7a[i] for i in (0, 1))
      and child_calls("zeta3") == 0,
      json.dumps({i: (rec(r7a, f"f.{i}")["status"], rec(r7a, f"f.{i}").get("error_class")) for i in range(6)}))

# --- S-B: crash at the FINALIZE instant — answer harvested, commit never landed
# (the reviewer's injected-ENOSPC shape, same cutoff source) ---
os.environ["FAKE_CREATE_FAIL_IF"] = "DurableFail"       # first pass again: 2 must die at create
r7b = mk("fx40-src-commit", src_fan("omega"), item_concurrency=1)
p7b = boot("fx40-src-commit", want_proc=True, timeout=180,
           extra_env={"WF_TEST_KILL_ITEM_AT_FINALIZE": "3"})
rec7b3 = rec(r7b, "f.3")
check("S-B0 the finalize-crash setup holds: item 3's answer is in its child log while its "
      "record still sits at the started marker (pid proven — recovery never reads the pid)",
      p7b.returncode < 0 and rec(r7b, "f.0")["status"] == "done"
      and rec(r7b, "f.1")["status"] == "done"
      and rec(r7b, "f.2").get("error_class") == "session_create_failed"
      and rec7b3["status"] == "running" and bool(rec7b3.get("pid"))
      and '"result"' in Path(rec7b3["log_path"]).read_text()   # answer harvested (mode-canonical body)
      and child_calls("omega3") == 1,
      f"rc={p7b.returncode} " + json.dumps(rec7b3)[:160])
sha7b = {i: rec_sha(r7b, f"f.{i}") for i in (0, 1)}
os.environ["FAKE_CREATE_FAIL_IF"] = "NoSuchToken"
mark = n_events(r7b)
out7b = boot("fx40-src-commit", timeout=180)
settle("fx40-src-commit", {"done", "failed"})
check("S-B1 (cycle-4 hold, wrong launch) the live cutoff cancels the interrupted-but-answered "
      "leg too: started EXACTLY {2} — main parity (boundary2 'terminal-interrupted-live-quorum': "
      "head started [2,3]; main cancelled [3,4,5])",
      started_indices_since(r7b, mark) == {2}, str(sorted(started_indices_since(r7b, mark))))
check("S-B2 item 3 lands failed/cancelled with NO output and no second child call — the prior "
      "generation's harvest is dropped by the cutoff exactly as main drops it, and the "
      "preserved seeds stay byte-frozen",
      "WORKFLOW_DONE" in out7b and rec(r7b, "f")["status"] == "done"
      and rec(r7b, "f.3")["status"] == "failed"
      and rec(r7b, "f.3").get("error_class") == "cancelled"
      and rec(r7b, "f.3").get("output") is None
      and child_calls("omega3") == 1
      and all(rec_sha(r7b, f"f.{i}") == sha7b[i] for i in (0, 1)),
      json.dumps({i: (rec(r7b, f"f.{i}")["status"], rec(r7b, f"f.{i}").get("error_class")) for i in range(6)}))

# --- S-C: the REPLAY-sourced cutoff still exempts the marker leg, even when the
# wave serializes so the bit latches BEFORE the leg's dispatch (the #765 shape
# re-driven at recovery width 1 — run 6's guarantee judged by source at width 1) ---
os.environ.pop("FAKE_MODE", None)
os.environ.pop("FAKE_CREATE_FAIL_IF", None)
r7c = mk("fx40-src-replay", [{"id": "f", "type": "agent", "goal": "GOAL-FX40 src base",
                              "schema": SCHEMA,
                              "fanout": {"items": [{"goal": f"GOAL-FX40 src {i} reply QSLEEP {s}"}
                                                   for i, s in ((0, "0.6"), (1, "0.6"), (2, "2.0"))],
                                         "goal": "GOAL-FX40 src {q}"},
                              "retry": {"transient": 0}}], item_concurrency=3)
p7c = boot("fx40-src-replay", want_proc=True, timeout=120,
           extra_env={"WF_TEST_KILL_ITEM_AT_FINALIZE": "2"})
check("S-C0 the width-3 crash setup holds: 0,1 committed done; item 2 carries the started "
      "marker with its answer already harvested (the #765 corpse)",
      p7c.returncode < 0 and rec(r7c, "f.0")["status"] == "done"
      and rec(r7c, "f.1")["status"] == "done" and rec(r7c, "f.2")["status"] == "running",
      f"rc={p7c.returncode}")
meta7c = json.loads((r7c / "run.json").read_text())
meta7c["item_concurrency"] = 1                    # recovery boot SERIALIZES the wave
(r7c / "run.json").write_text(json.dumps(meta7c))
sha7c = {i: rec_sha(r7c, f"f.{i}") for i in (0, 1)}
mark = n_events(r7c)
out7c = boot("fx40-src-replay", timeout=180)
settle("fx40-src-replay", {"done", "failed"})
check("S-C1 (cycle-4 preservation) with the seeds latched at majority BEFORE the serialized "
      "dispatch, the bit's source is REPLAY — the marker leg still RECOVERS: started EXACTLY {2}",
      started_indices_since(r7c, mark) == {2}, str(sorted(started_indices_since(r7c, mark))))
check("S-C2 the recovery lands the third output: item 2 done with its answer, the aggregate "
      "done with THREE items, and the two replayed records stayed byte-frozen",
      "WORKFLOW_DONE" in out7c and rec(r7c, "f.2")["status"] in ("done", "partial")
      and rec(r7c, "f.2").get("output") is not None and rec(r7c, "f")["status"] == "done"
      and len((rec(r7c, "f").get("output") or {}).get("items") or []) == 3
      and all(rec_sha(r7c, f"f.{i}") == sha7c[i] for i in (0, 1)),
      json.dumps({"item2": rec(r7c, "f.2").get("status"), "agg": rec(r7c, "f").get("status"),
                  "n_items": len((rec(r7c, "f").get("output") or {}).get("items") or [])}))

# ============ run 8: MIXED cutoff — both vote orderings, order-free source ============
# (exact-head hold on #820; the reviewer's forcing mixed-cutoff.py with the
# mixed-{head,old,main}.jsonl observations) A six-item static fan at width 1,
# explicit quorum 3, quorum_drain_s 0. The first pass commits two DONE legs,
# dies one leg at create, and HARVESTS a third leg's answer while an injected
# terminal commit fault leaves that record at the started marker; item 3's
# done row reaches quorum (the commit fault does not stop the count) and the
# queued 4/5 cancel before launch. The run ends failed on aggregate
# certification (item_record: item 3's record is no committed fact). Order A
# leaves 0 and 2 done with the create failure at 1, so on the resume boot the
# SECOND replayed receipt settles AFTER the one live landing — the last
# counted receipt is a REPLAY, and a cutoff-source judged at the transition
# exempts the marker leg and launches a child main cancels
# (mixed-head.jsonl: starts [1, 3], cancelled [4, 5]). Order B moves the
# create failure to 2: the last counted receipt is LIVE, and every candidate
# cancels item 3 (mixed-old head fails BOTH cases; mixed-main re-launches the
# banked winners in both). The scan-time source collapses the distinction —
# here the cutoff is NOT replay-only (two standing receipts under a quorum of
# three) — so in either ordering the marker leg belongs to the cutoff: boot 2
# starts EXACTLY the re-driven leg, cancels {3,4,5}, lands three outputs, and
# the standing records stay byte-identical across the door and the wave.
def mixed_fan(prefix, done_idx):
    f = fan_nodes()[0]
    f["fanout"].pop("quorum_mode")           # racing wave, explicit cutoff
    f["fanout"]["items"] = [{"q": f"{prefix}{i} " + ("DurableDone" if i in done_idx else "DurableFail")}
                            for i in range(6)]
    f["fanout"].update(quorum=3, quorum_drain_s=0)
    return [f]

SHIM8 = HOME / "mixed-shim.py"
SHIM8.write_text(
    "import os, sys\n"
    "sys.path.insert(0, os.environ['FX40_BUILD'])\n"
    "import wf\n"
    "_c = wf.commit_item_record\n"
    "def _m(run, node, byid, index, result):\n"
    "    if node.get('id') == 'f' and index == 3 and os.environ.pop('FX40_FAIL_COMMIT_3', None):\n"
    "        raise OSError('fixture: injected terminal commit fault (est-sy342.40 run 8)')\n"
    "    return _c(run, node, byid, index, result)\n"
    "wf.commit_item_record = _m\n"
    "wf.main(sys.argv[1])\n")
for _tag, _done, _leg, _pfx, _label in (
        ("fx40-mix-replay-last", (0, 2, 3), 1, "mixA", "REPLAY crosses last"),
        ("fx40-mix-live-last", (0, 1, 3), 2, "mixB", "LIVE crosses last (control)")):
    os.environ["FAKE_MODE"] = "create_fail"
    os.environ["FAKE_CREATE_FAIL_IF"] = "DurableFail"
    r8 = mk(_tag, mixed_fan(_pfx, _done), item_concurrency=1)
    p8 = subprocess.run([sys.executable, str(SHIM8), _tag],
                        env=dict(os.environ, FX40_BUILD=str(BUILD), FX40_FAIL_COMMIT_3="1"),
                        capture_output=True, text=True, timeout=180)
    rec83 = rec(r8, "f.3")
    check(f"M0[{_label}] the mixed setup holds: two committed done legs, one "
          f"session_create_failed leg, the marker leg answered with its record still at "
          f"`running` (pid proven), 4/5 cancelled before launch, and the run ends FAILED "
          f"on item_record certification",
          p8.returncode == 0 and "WORKFLOW_FAILED" in (p8.stdout + p8.stderr)
          and all(rec(r8, f"f.{i}")["status"] == "done" for i in _done[:2])
          and rec(r8, f"f.{_leg}").get("error_class") == "session_create_failed"
          and rec83["status"] == "running" and bool(rec83.get("pid"))
          and '"result"' in Path(rec83["log_path"]).read_text()
          and all(rec(r8, f"f.{i}").get("error_class") == "cancelled" for i in (4, 5))
          and rec(r8, "f")["status"] == "failed"
          and rec(r8, "f").get("error_class") == "item_record"
          and child_calls(_pfx + "3") == 1,
          f"rc={p8.returncode} " + json.dumps(rec83)[:160])
    sha83 = rec_sha(r8, "f.3")
    sha8_before = {i: rec_sha(r8, f"f.{i}") for i in _done[:2]}
    os.environ["FAKE_CREATE_FAIL_IF"] = "NoSuchToken"   # every (re-)launched create answers
    _handoff = {}
    _orig_spawn = door._spawn_runner
    def _detached(_r, _r8=r8, _handoff=_handoff):
        _handoff["sha"] = rec_sha(_r8, "f.3")     # marker bytes AT the handoff, post-delete
        return None
    door._spawn_runner = _detached
    try:
        out = call(action="redrive", run_id=_tag)   # default mode; public verb
    finally:
        door._spawn_runner = _orig_spawn
    check(f"M1[{_label}] the door names exactly the two standing receipts preserved and "
          f"touches NOTHING else: the marker's bytes are identical across the delete pass "
          f"(reply advertises what the wave will honor)",
          out.get("ok") is True and out.get("re_drive") == ["f"]
          and sorted(p["item"] for p in out.get("preserved", []) if "item" in p)
          == [str(i) for i in _done[:2]]
          and _handoff.get("sha") == sha83,
          json.dumps(out)[:260])
    mark = n_events(r8)
    out8 = boot(_tag, timeout=180)
    st = settle(_tag, {"done", "failed"})
    started = started_indices_since(r8, mark)
    check(f"M2[{_label}] boot 2 starts EXACTLY the re-driven leg {_leg} — the marker leg "
          f"cancels in EITHER vote ordering (order-free source; red at 5e77dbaf order A: "
          f"extra launch {3})",
          started == {_leg}, f"started={sorted(started)}")
    check(f"M3[{_label}] item 3 committed the cancel verdict over its marker (failed/"
          f"cancelled, no output, spawn evidence merged) and 4/5 cancel beside it",
          rec(r8, "f.3")["status"] == "failed"
          and rec(r8, "f.3").get("error_class") == "cancelled"
          and rec(r8, "f.3").get("output") is None
          and rec(r8, "f.3").get("pid") == rec83.get("pid")
          and rec(r8, "f.3").get("log_path") == rec83.get("log_path")
          and all(rec(r8, f"f.{i}").get("error_class") == "cancelled" for i in (4, 5)),
          json.dumps(rec(r8, "f.3"))[:220])
    check(f"M4[{_label}] the run is DONE over three outputs (two standing, one landed) "
          f"with the standing records byte-frozen through certification",
          "WORKFLOW_DONE" in out8 and st.get("status") == "done"
          and rec(r8, "f")["status"] == "done"
          and len((rec(r8, "f").get("output") or {}).get("items") or []) == 3
          and all(rec_sha(r8, f"f.{i}") == sha8_before[i] for i in _done[:2]),
          json.dumps({"status": st.get("status"),
                      "n_items": len((rec(r8, "f").get("output") or {}).get("items") or [])}))
    check(f"M5[{_label}] no extra marker spawn and no marker output across the whole run: "
          f"child calls for item 3 stay at 1 (the boot-1 answer main never harvests)",
          child_calls(_pfx + "3") == 1, str(child_calls(_pfx + "3")))

# ============ run 9: DYNAMIC roster — the door advertises EXACTLY what the wave
# reuses (exact-head hold finding 2) ============
# Door and wave ride ONE scan, so one gate in that scan decides both sides at
# once. At cf0a5b1b the scan gates its FINGERPRINT CHECK on `static_roster` —
# and lets a dynamic roster's done rows through UNVERIFIED as `preserved`.
# Dispatch replays only static rosters (an items_from roster's values ride an
# upstream OUTPUT that can move under a byte-identical efp — the cj2 law), so
# the reply named .0/.1/.3 preserved while the wave launched all six and every
# claimed record gained a fresh session and output under the same efp. Main has
# the same false claim; the grammar's law is the opposite: a DYNAMIC roster
# preserves nothing. Reply, child ledger, events and canonical bytes, together.
def dyn_nodes():
    f = fan_nodes()[0]
    items = f["fanout"].pop("items")
    f["fanout"]["items_from"] = "src.items"
    f["after"] = ["src"]
    return [{"id": "src", "type": "echo", "output": {"items": items}}, f]

# Token-gated create deaths cannot shape the FIRST pass here: an items_from
# fan takes `after`, so every child's Inputs carry the WHOLE roster (both
# tokens in every prompt). The shared counter at width 1 does it index-
# deterministically instead: draws 1-3 (items 0,1,2) die at create, 3,4,5
# answer; the counter is never reset, so the redrive boot's six launches are
# all past the bound and land — the incident's ledger, rebuilt honestly.
os.environ["FAKE_MODE"] = "create_fail"
os.environ.pop("FAKE_CREATE_FAIL_IF", None)
os.environ["FAKE_CREATE_FAILS"] = "3"
os.environ["FAKE_CREATE_SHARED"] = "1"
os.environ["FAKE_ATTEMPT_DIR"] = str(HOME / "attempt-dyn")
r9 = mk("fx40-dyn", dyn_nodes(), item_concurrency=1)
booted9 = boot("fx40-dyn")
done9 = [i for i in range(6) if rec(r9, f"f.{i}")["status"] == "done"]
check("D0 the items_from setup reproduces the incident's ledger shape: three done legs, "
      "three session_create_failed legs, the aggregate failed",
      "WORKFLOW_FAILED" in booted9 and done9 == [3, 4, 5]
      and all(rec(r9, f"f.{i}").get("error_class") == "session_create_failed" for i in (0, 1, 2))
      and rec(r9, "f")["status"] == "failed",
      booted9[-160:] + " " + str({i: rec(r9, f"f.{i}")["status"] for i in range(6)}))
efp9 = {i: rec(r9, f"f.{i}")["efp"] for i in done9}
skey9 = {i: rec(r9, f"f.{i}").get("skey") for i in done9}
sha9 = {i: rec_sha(r9, f"f.{i}") for i in done9}
mark = n_events(r9)
led9 = len(ledger_rows(r9))                  # spawn-ledger rows at the boundary
lines9 = len(FAKELOG.read_text().splitlines())   # fake invocations at the boundary
out9 = call(action="redrive", run_id="fx40-dyn")    # default mode: same-fingerprint-resume
st9 = settle("fx40-dyn", {"done", "failed"})
started9 = started_indices_since(r9, mark)
calls9 = fake_index_calls(r"GOAL-FX40 alpha([0-5]) ", 6, since=lines9)
led_children9 = sorted(ledger_child_indices(r9, "f", since=led9))
claims9 = sorted(p["item"] for p in out9.get("preserved", [])
                 if p.get("node") == "f" and "item" in p)
check("D1 (red at cf0a5b1b: claimed ['3','4','5']) the door claims NOTHING item-preserved on a "
      "dynamic roster — every f item row it names is a byte the wave re-commits",
      out9.get("ok") is True and out9.get("re_drive") == ["f"] and claims9 == [],
      json.dumps(out9)[:260])
_pres_ev9 = [e for e in events(r9)[mark:] if e.get("event") == "run.redriven"]
check("D2 (red at cf0a5b1b) the durable run.redriven receipt names no item stem either — the "
      "event, the reply and the ledger tell the same story",
      _pres_ev9
      and not [s for s in next(iter(_pres_ev9), {}).get("preserved", []) if "." in str(s)],
      json.dumps(next(iter(_pres_ev9), {}).get("preserved")))
check("D3 dispatch re-launches EVERY dynamic leg: item.started covers all six (the fresh "
      "captured-pair law #692-F, identical to main's trace)",
      started9 == set(range(6)), f"started={sorted(started9)}")
check("D4 (red at cf0a5b1b) P5's law generalized to both roster shapes: the claimed set is "
      "EXACTLY the legs that never restarted — reply == spawn trace",
      {p["item"] for p in out9.get("preserved", []) if "item" in p}
      == {str(i) for i in set(range(6)) - started9},
      f"claims={claims9} started={sorted(started9)}")
check("D5 (red at cf0a5b1b: all three claimed bytes drifted) whatever the reply calls "
      "preserved keeps its bytes — and the reply calls NOTHING preserved, so all three "
      "standing legs land as fresh sessions under the SAME efp",
      all(rec(r9, f"f.{i}")["efp"] == efp9[i] and rec(r9, f"f.{i}")["skey"] != skey9[i]
          and (f"f.{i}" not in {f'f.{c}' for c in claims9}
               or rec_sha(r9, f"f.{i}") == sha9[i]) for i in done9)
      and (bool(claims9) or all(rec_sha(r9, f"f.{i}") != sha9[i] for i in done9)),
      json.dumps({i: (rec(r9, f"f.{i}")["efp"] == efp9[i], rec(r9, f"f.{i}").get("skey"),
                      rec_sha(r9, f"f.{i}") == sha9[i]) for i in done9}))
check("D6 the wave converges done over six outputs (a dynamic redrive pays for itself)",
      st9.get("status") == "done" and rec(r9, "f")["status"] == "done"
      and len((rec(r9, "f").get("output") or {}).get("items") or []) == 6,
      json.dumps({"status": st9.get("status"), "agg": rec(r9, "f")["status"],
                  "n_items": len((rec(r9, "f").get("output") or {}).get("items") or [])}))
# D7-D9 (the exact-head review of #835 named both holes): D1-D6 assert the
# ITEM-level claim and the event, so a redrive that dropped the standing
# producer receipt, or left a re-driven generation unarchived, or logged starts
# no child ever earned, still passed them. Reply, durable event, the runner's
# spawn ledger and the fake child's own invocation log are the same fact at four
# surfaces — check all four.
_pro9 = [p for p in out9.get("preserved", []) if p.get("node") == "src"]
check("D7 the wholesale re-drive keeps the ONE claim a dynamic fan may make: the standing "
      "producer receipt rides the reply AND the run.redriven event, as its own node row",
      len(_pro9) == 1 and _pro9[0].get("status") == "done" and "item" not in _pro9[0]
      and _pro9[0].get("efp") == rec(r9, "src").get("efp")
      and "src" in next(iter(_pres_ev9), {}).get("preserved", []),
      json.dumps(out9.get("preserved"))[:300])
check("D8 every re-driven leg archived the generation it replaced: the three create-failed "
      "records left redrive-history lines and the three standing legs left none",
      all((r9 / "nodes" / f"f.{i}.redrive-history.jsonl").exists() for i in (0, 1, 2))
      and not any((r9 / "nodes" / f"f.{i}.redrive-history.jsonl").exists() for i in (3, 4, 5)),
      str({i: (r9 / "nodes" / f"f.{i}.redrive-history.jsonl").exists() for i in range(6)}))
check("D9 the starts ride the ACTUAL spawns, not the event log: the fake child took six new "
      "invocations (one per leg) and the runner's spawn ledger names exactly items 0-5",
      sum(calls9.values()) == 6 and all(v == 1 for v in calls9.values())
      and led_children9 == [0, 1, 2, 3, 4, 5] and led_children9 == sorted(started9),
      json.dumps({"fake_calls": calls9, "ledger": led_children9,
                  "events": sorted(started9)}))

# ============ run 10: N — the same acceptance over a DOTTED fan ID (hold 1) ====
# Only the fan's id moved (`wave.batch`) and one independent node joined the
# same ledger namespace (`wave.batch.7report` — a legal id, NOT item `7report`
# of the fan). At 340b3ad0 the scan keyed item 0 as `batch.0` (first-dot split),
# so dispatch could not use the key: the reply advertised `batch.0/.1/.3`, the
# durable event wrote identities no file ever had (`wave.batch.batch.0`), and
# the wave relaunched ALL SIX and re-killed the three receipts it had just
# promised to preserve. Item identity must be relative to the FULL fan id —
# the same rule that keeps an independent `wave.batch.7report` out of the fan's
# ledger. The dotted sibling also catches the other half of the split at the
# door: an independent numeric-prefix node's aggregate record is not a fan leg,
# so it is never archived, never deleted, and never re-spawned.
def dotted_nodes():
    f = fan_nodes()[0]
    f["id"] = "wave.batch"
    f["fanout"]["items"] = [{"q": f"dt{i} " + ("DurableDone" if i in (0, 1, 3) else "DurableFail")}
                            for i in range(6)]
    return [f, {"id": "wave.batch.7report", "type": "agent", "goal": "GOAL-FX40 INDEP"}]

DFAN = "wave.batch"
DSIDE = "wave.batch.7report"
os.environ["FAKE_MODE"] = "create_fail"
for _k in ("FAKE_CREATE_FAILS", "FAKE_CREATE_SHARED", "FAKE_ATTEMPT_DIR"):
    os.environ.pop(_k, None)                # token gating decides, not the counter
os.environ["FAKE_CREATE_FAIL_IF"] = "DurableFail"
r10 = mk("fx40-dotted", dotted_nodes(), item_concurrency=1)
booted10 = boot("fx40-dotted")
check("N0 the dotted setup reproduces the incident's ledger under a dotted id: items 0,1,3 "
      "done and 2,4,5 create-failed at nodes/wave.batch.<i>.json, the aggregate failed, and "
      "the independent numeric-prefix node committed done beside them",
      "WORKFLOW_FAILED" in booted10
      and [rec(r10, f"{DFAN}.{i}")["status"] for i in range(6)]
      == ["done", "done", "failed", "done", "failed", "failed"]
      and all(rec(r10, f"{DFAN}.{i}").get("error_class") == "session_create_failed"
              for i in (2, 4, 5))
      and rec(r10, DFAN)["status"] == "failed"
      and rec(r10, DSIDE)["status"] == "done"
      and (r10 / "nodes" / f"{DSIDE}.json").exists(),
      booted10[-160:] + " " + str({i: rec(r10, f"{DFAN}.{i}")["status"] for i in range(6)}))
sha10 = {i: rec_sha(r10, f"{DFAN}.{i}") for i in (0, 1, 3)}
rec10 = {i: rec(r10, f"{DFAN}.{i}") for i in (0, 1, 3)}
sha10_side = rec_sha(r10, DSIDE)
led10 = len(ledger_rows(r10))
lines10 = len(FAKELOG.read_text().splitlines())
os.environ["FAKE_CREATE_FAIL_IF"] = "DurableDone,DurableFail"   # EVERY (re-)launched create dies
mark = n_events(r10)
out10 = call(action="redrive", run_id="fx40-dotted")
st10 = settle("fx40-dotted", {"done", "failed"})
started10 = started_indices_since(r10, mark, node=DFAN)
calls10 = fake_index_calls(r"\bdt([0-5])\b", 6, since=lines10)
led_children10 = sorted(ledger_child_indices(r10, DFAN, since=led10))
side_calls10 = sum(1 for ln in FAKELOG.read_text().splitlines()[lines10:]
                   if "GOAL-FX40 INDEP" in ln)
_pres_ev10 = [e for e in events(r10)[mark:] if e.get("event") == "run.redriven"]
check("N1 (red at 340b3ad0: item keys batch.0/batch.1/batch.3) the redrive answer names the "
      "dotted fan's three DONE legs by INDEX, and re-drives only the fan",
      out10.get("ok") is True and out10.get("mode") == "same-fingerprint-resume"
      and out10.get("re_drive") == [DFAN]
      and sorted(p["item"] for p in out10.get("preserved", [])
                 if p.get("node") == DFAN and "item" in p) == ["0", "1", "3"]
      and any(p.get("node") == DSIDE for p in out10.get("preserved", [])),
      json.dumps(out10)[:300])
check("N2 (red at 340b3ad0: wave.batch.batch.0) the durable run.redriven receipt names the "
      "three kept legs exactly as wave.batch.0/.1/.3 — no doubled identity, none missing",
      _pres_ev10
      and sorted(next(iter(_pres_ev10), {}).get("preserved", []))
      == ["wave.batch.0", "wave.batch.1", "wave.batch.3", DSIDE],
      json.dumps(next(iter(_pres_ev10), {}).get("preserved")))
check("N3 (red at 340b3ad0: all six relaunched) item.started fired ONLY for the failed legs "
      "2,4,5 of the dotted fan",
      started10 == {2, 4, 5}, f"started={sorted(started10)}")
check("N4 (red at 340b3ad0) the starts are the ACTUAL spawn trace: three new fake invocations "
      "(one each on 2,4,5; zero on the kept legs and on the independent node) and three child "
      "rows in the runner's spawn ledger for wave.batch",
      calls10 == {0: 0, 1: 0, 2: 1, 3: 0, 4: 1, 5: 1}
      and led_children10 == [2, 4, 5] and side_calls10 == 0,
      json.dumps({"fake_calls": calls10, "ledger": led_children10, "side": side_calls10}))
check("N5 (red at 340b3ad0: three rewritten receipts) the DONE legs' record bytes are "
      "sha256-identical across a redrive where every resumed create died, and the kept legs "
      "are still done at the same skey",
      all(rec_sha(r10, f"{DFAN}.{i}") == sha10[i]
          and rec_opt(r10, f"{DFAN}.{i}").get("status") == "done"
          and rec_opt(r10, f"{DFAN}.{i}").get("skey") == rec10[i].get("skey")
          for i in (0, 1, 3)),
      str({i: (rec_sha(r10, f"{DFAN}.{i}")[:8] != sha10[i][:8],
               rec_opt(r10, f"{DFAN}.{i}").get("status")) for i in (0, 1, 3)}))
check("N6 the door's word is the spawn trace: the preserved item set is exactly the legs that "
      "never restarted",
      {p["item"] for p in out10.get("preserved", [])
       if p.get("node") == DFAN and "item" in p} == {str(i) for i in {0, 1, 2, 3, 4, 5} - started10},
      f"preserved={sorted(p['item'] for p in out10.get('preserved', []) if 'item' in p)}")
check("N7 (teeth: a delete that runs before the scan's efp validation — mutation class B) only "
      "the re-driven legs archived a generation: history lines exist for 2,4,5 and for none of "
      "0,1,3, and the run ends failed again with all six legs holding a typed verdict",
      all((r10 / "nodes" / f"{DFAN}.{i}.redrive-history.jsonl").exists() for i in (2, 4, 5))
      and not any((r10 / "nodes" / f"{DFAN}.{i}.redrive-history.jsonl").exists() for i in (0, 1, 3))
      and st10.get("status") == "failed"
      and all(rec_opt(r10, f"{DFAN}.{i}").get("status") == "failed"
              for i in (2, 4, 5)),
      json.dumps({"status": st10.get("status"),
                  "legs": {i: rec_opt(r10, f"{DFAN}.{i}") for i in (2, 4, 5)},
                  "hist": {i: (r10 / "nodes" / f"{DFAN}.{i}.redrive-history.jsonl").exists()
                           for i in range(6)}}))
check("N8 (teeth: the ledger glob claiming this node's record as item 7report, which the "
      "door's efp half happens to catch at 340b3ad0 and the rework half does NOT — see "
      "test_rework_bounded_790 legE2) the independent numeric-prefix node stands untouched "
      "through the fan's redrive: same bytes, still done, and it spawned zero times",
      rec_sha(r10, DSIDE) == sha10_side and rec_opt(r10, DSIDE).get("status") == "done"
      and side_calls10 == 0,
      json.dumps({"bytes_moved": rec_sha(r10, DSIDE) != sha10_side,
                  "status": rec_opt(r10, DSIDE).get("status"), "calls": side_calls10}))

# ============ run 11: O — the LEDGER OWNERSHIP LAW (exact-head hold 3) =======
# Holds 1 and 2 on this branch struck one inference twice, and the third hold
# named it: that the SHAPE of a record's name proves which fan wrote it. The
# name law added for hold 2 (`fan_item_record_id`) rejects `fan.7report`, but
# `<fan id>.<decimal>` IS an item-record name, so the sibling node `fan.7` was
# still claimed as item 7 of `fan`, and a target that declares no fan-out at all
# (`fix` beside `fix.7`) was still claiming a ledger it never wrote. A filename
# cannot carry either deciding fact — which node ids exist, and which of them
# declare a fan-out — so the ONE enumeration seam now asks the GRAPH, and every
# consumer hands it the graph. Run 11 pins that seam and the three read seams
# that consume it (the door's redrive scan, the kill/steer handle lookup, the
# adoption/liveness enumeration) over a hand-built graph: no child, no clock, no
# runner. The rows are the worst case the layout allows — the decimal sibling's
# aggregate carries the FAN's fingerprint, so the efp half that already protects
# the seed path is deliberately blind here and only ownership can refuse it.
C = door._common
R11 = RUNS / "fx40-own"
(R11 / "nodes").mkdir(parents=True)
O_NODES = [
    {"id": "fan", "type": "agent", "goal": "GOAL-FX40 fan",
     "fanout": {"items": ["alpha", "beta", "gamma", "delta"], "goal": "member {item}"}},
    {"id": "fan.2", "type": "agent", "goal": "GOAL-FX40 SIB-INRANGE"},
    {"id": "fan.9", "type": "agent", "goal": "GOAL-FX40 SIB-OUT"},
    {"id": "fix", "type": "agent", "goal": "GOAL-FX40 fixer"},
    {"id": "fix.7", "type": "agent", "goal": "GOAL-FX40 SIB-NONFAN"},
    {"id": "fix.8", "type": "agent", "goal": "GOAL-FX40 SIB-NONFAN2"},
    {"id": "wave.batch", "type": "agent", "goal": "GOAL-FX40 dotted",
     "fanout": {"items": ["d0", "d1", "d2"], "goal": "member {item}"}},
    {"id": "wave.batch.2", "type": "agent", "goal": "GOAL-FX40 SIB-DOTTED"},
    {"id": "wave.batch.1report", "type": "agent", "goal": "GOAL-FX40 SIB-NONDEC"},
]
BYID11 = {n["id"]: n for n in O_NODES}
TOKEN = sys.argv[0]                     # an exact argv token of this very process


def own_rec(stem, status, of, **kw):
    """One node record under the shipped validity law: `efp` of the def `of`,
    plus whatever liveness fields the caller names (a real `running` row carries
    pid/skey; a pre-Popen marker carries pid=None + skey)."""
    rec = {"node": stem, "status": status, "skey": f"wf-own:{stem}",
           "efp": C.efp(BYID11, of), "started": "2026-12-07T00:00:00+00:00"}
    rec.update(kw)
    (R11 / "nodes" / f"{stem}.json").write_text(json.dumps(rec))
    return rec


own_rec("fan.0", "done", BYID11["fan"])
own_rec("fan.1", "failed", BYID11["fan"])
own_rec("fan.2", "failed", BYID11["fan"])                      # sibling's aggregate, wearing the FAN's efp
own_rec("fan.3", "running", BYID11["fan"], pid=os.getpid(), skey=TOKEN)
own_rec("fan.9", "running", BYID11["fan"], pid=os.getpid(), skey=TOKEN)     # ditto, out of range
own_rec("fix.7", "running", BYID11["fix.7"], pid=None)         # pre-Popen marker: counts live
own_rec("fix.8", "failed", BYID11["fix.8"])
# `fix.9.json` is the ONLY pin on the fan-out-declared half: its name is not a node
# id (so the node-set half cannot refuse it) and it wears `fix`'s own fingerprint (so
# the comparison half cannot either) — only the fact that `fix` declares no fan-out
# refuses it. Drop that half and O2/O4b go red; keep it and every other cure fails.
own_rec("fix.9", "failed", BYID11["fix"])
own_rec("wave.batch.0", "done", BYID11["wave.batch"])
own_rec("wave.batch.1", "failed", BYID11["wave.batch"])
own_rec("wave.batch.2", "running", BYID11["wave.batch.2"], pid=None)
own_rec("wave.batch.1report", "done", BYID11["wave.batch.1report"])
(R11 / "graph.json").write_text(json.dumps({"nodes": O_NODES}))


def own_paths(node):
    """The ONE enumeration seam, graph in scope. The held head takes a bare id
    and infers ownership from the filename, so a refusal to accept the graph IS
    the red: at that head no seam can tell a leg from a neighbour's receipt."""
    try:
        return [(i, p.name) for i, p in C.fan_item_record_paths(R11, node, BYID11)]
    except TypeError:
        return "NO GRAPH AUTHORITY (TypeError: the seam takes an id and guesses)"


def own_handles(nid):
    try:
        return sorted(str(h.get("skey")) for h in C.spawn_record_live(R11, nid, BYID11))
    except TypeError:
        return ["NO GRAPH AUTHORITY (TypeError: the seam takes an id and guesses)"]


check("O1 (red at 3d0d6354: the seam enumerated by filename, so the fan's ledger held "
      "the sibling nodes' aggregates as items 2 and 9) a fan's ledger is what the graph "
      "says it is: its own three item rows, and neither the in-range nor the out-of-range "
      "decimal sibling",
      own_paths(BYID11["fan"]) == [("0", "fan.0.json"), ("1", "fan.1.json"),
                                   ("3", "fan.3.json")],
      json.dumps(own_paths(BYID11["fan"])))
check("O2 (red at 3d0d6354: `fix.[0-9]*` claimed the aggregates of `fix.7` and `fix.8` "
      "for a node that declares no fan-out) a node with no declared fan-out owns no item "
      "ledger, whatever names sit beside it — including `fix.9.json`, which is not a node "
      "id and wears this node's own fingerprint, so ONLY the missing fan-out declaration "
      "can refuse it (mutB's pin: drop that half and this check goes red)",
      own_paths(BYID11["fix"]) == [], json.dumps(own_paths(BYID11["fix"])))
check("O3 (teeth both ways — a cure that excluded every dotted suffix would redden "
      "this) the dotted fan keeps its own legs and refuses only what the graph gives "
      "elsewhere: `wave.batch.0/.1` are items, `wave.batch.2` is a node, "
      "`wave.batch.1report` never was a leg",
      own_paths(BYID11["wave.batch"]) == [("0", "wave.batch.0.json"),
                                          ("1", "wave.batch.1.json")],
      json.dumps(own_paths(BYID11["wave.batch"])))
_pres11, _fail11, _start11 = C.fan_item_replay_scan(R11, BYID11, BYID11["fan"])
check("O4 (red at 3d0d6354 on the DOOR's own computation: the failed delete-set held "
      "the sibling's record, so one redrive archived and unlinked a receipt the fan "
      "never wrote) the door's redrive scan claims item 0 done and item 1 failed, and "
      "names no sibling",
      sorted(_pres11) == ["0"] and sorted(_start11) == ["3"]
      and sorted(p.name for p in _fail11) == ["fan.1.json"],
      json.dumps({"preserved": sorted(_pres11), "started": sorted(_start11),
                  "failed": sorted(p.name for p in _fail11)}))
_pres_fix, _fail_fix, _start_fix = C.fan_item_replay_scan(R11, BYID11, BYID11["fix"])
check("O4b the same scan over a non-fan node claims nothing at all, and `fix.9.json` is "
      "the row that makes it a test of the DECLARATION and not of the node set (drop the "
      "fan-out gate and the door's delete-set gains a foreign record)",
      _pres_fix == {} and _start_fix == [] and _fail_fix == [],
      json.dumps({"preserved": _pres_fix, "started": _start_fix,
                  "failed": [p.name for p in _fail_fix]}))
check("O5 (red at 3d0d6354: a foreign lane's running record was returned as THIS lane's "
      "handle — and for `fix`, a node with no fan-out at all) the kill/steer handle set "
      "is exactly the lane's own live rows, and every sibling keeps its own handle",
      own_handles("fan") == [TOKEN] and own_handles("wave.batch") == []
      and own_handles("fix") == [] and own_handles("fan.9") == [TOKEN]
      and own_handles("fix.7") == ["wf-own:fix.7"],
      json.dumps({n: own_handles(n) for n in ("fan", "wave.batch", "fix", "fan.9", "fix.7")}))
_live11 = C._active_spawns(R11, BYID11["fan"], BYID11)
check("O6 (red at 3d0d6354: the adoption/liveness enumeration listed item 9 beside item "
      "3, because the sibling's row wore the fan's fingerprint and the efp half could not "
      "refuse it) the live-children face sees one item — the fan's own leg 3",
      sorted(x["index"] for x in _live11) == [3],
      json.dumps([{"index": x["index"], "skey": x.get("ledger_skey")} for x in _live11]))
check("O7 (teeth: a cure that trusted the caller's dict over the graph) the CURRENT def "
      "in the graph wins: a stale copy of the fan node with no fanout still enumerates the "
      "ledger the graph declares, and a stale copy with a phantom fanout enumerates nothing",
      own_paths({"id": "fan", "type": "agent"}) == [("0", "fan.0.json"), ("1", "fan.1.json"),
                                                    ("3", "fan.3.json")]
      and own_paths({"id": "fix", "type": "agent", "fanout": {"items": []}}) == [],
      json.dumps({"fan": own_paths({"id": "fan", "type": "agent"}),
                  "fix": own_paths({"id": "fix", "type": "agent", "fanout": {"items": []}})}))


# teardown: stop anything still live so no daemon outlives the file
for _rid in ("fx40-preserve", "fx40-rerun", "fx40-amend", "fx40-q4", "fx40-maj", "fx40-crash",
             "fx40-src-marker", "fx40-src-commit", "fx40-src-replay",
             "fx40-mix-replay-last", "fx40-mix-live-last", "fx40-dyn", "fx40-dotted"):
    _st = call(action="status", run_id=_rid)
    if _st.get("status") in ("running", "pending", "interrupted"):
        call(action="stop", run_id=_rid)

print("ALL PASS" if ok else "FAILURES PRESENT")
sys.exit(0 if ok else 1)
