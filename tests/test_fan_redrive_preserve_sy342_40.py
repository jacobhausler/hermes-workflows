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
  D dynamic-roster law (run 9, exact-head hold finding 2 on #835; RE-RULED by
    est-sy342.137): the scan's success/marker claim is NOT static-only — a
    dynamic leg is a claim when the run's own dispatch-input capture BINDS it:
    the record's base execution key names a capture slot at that canonical
    index whose value equals the roster value this wave would dispatch there.
    The efp hashes the node DEF, so an items_from roster's values riding an
    upstream OUTPUT can move under a byte-identical efp (the cj2 law) — the
    BIND, not the fingerprint, is what makes a dynamic row's identity decidable.
    Where it cannot bind (no artifact, a foreign key, a moved value, an
    unresolvable roster) the leg re-launches as one fresh captured pair
    (#692-F) and may not be claimed. Run 9 pins the bound shape (door reply,
    run.redriven event, child ledger, spawn trace and canonical bytes ALL
    agree); run 14 pins the crash → `wait` → resume face — the field incident
    (rc11-p1, plugin 2.7.0, run 20261210-035701-hw-rc11-p1) relaunched six DONE
    dynamic legs over a gateway restart and rewrote their receipts, and freed
    slots went to committed work while the INTERRUPTED legs waited; run 15
    drifts ONE producer value and shows the precision: exactly that leg
    re-launches, its siblings keep their bytes. D7-D9 (the exact-head review of
    #835) keep their force on the new set: the standing PRODUCER receipt must
    survive the re-drive, every re-driven leg must leave its archive line, and
    the start claims are checked against the ACTUAL spawns (the fake child's
    invocation log and the runner's spawn ledger) — an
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
  O-9 and the DOOR id rule (runs 11-12, this PR's close): a node id may never be
    `<another node id>.<decimal digits>` — item N of fan X is recorded at
    `nodes/X.N.json`, exactly where a node literally named `X.N` writes its own
    aggregate, and the one filename carries no fact saying which of the two it
    is. Arbitrating that at each READ against the graph traded one silent
    relaunch or receipt deletion for a reader consulting a node set no record
    references, so the collision is refused at the DOOR instead — one validator
    error naming both ids, measured through validate, run and amend alike — and
    the item-ledger enumeration stays shape-scanned. The layout cannot be
    authored, so neither reading exists (the estate scan of 139 shelf/example
    graphs and 280 run graphs found zero such pairs). Run 12 pins the handle law
    the door rule protects: a live FAN amended away before its aggregate exists
    keeps its steer/kill handle through the amended-away fallback, enumerated by
    shape (bd_2026-11-13-oaro O-9: one over-claim beats a stranded child). Run
    13 keeps the crash face of the preservation on a graph the door admits: a
    crash at the finalize boundary resumes by starting only the unfinished
    member, byte-frozen over the committed record.

  G over-cap digest law (run 16, est-sy342.158 — #969 FU-2): the capture is
    SIZE-BOUNDED (16 KB slot, 64 KB doc) and raising the caps is not the fix.
    Six items whose every dispatch value exceeds the slot cap leave the
    artifact with no slot at all, so main's bind can claim nothing and the
    crash -> resume -> crash -> resume cycles relaunch and rewrite the done
    legs. At head the commit stamps a fixed-width dispatch DIGEST on the item
    record (never the payload — the frozen-record law holds) and a leg whose
    slot the capture could not carry binds by digest: two crash/resume cycles
    keep every done leg byte-exact, the SECOND cycle including a leg that was
    only ever committed inside the first resume and never had a slot either.
    A slot that exists and disagrees still unbinds (the digest never overrules
    the capture), a moved roster value still unbinds the digest path, and a
    foreign-key row cannot claim a sibling's slot lineage.
  G-A spawn-marker stamp (run 16c, est-sy342.179 FU-A): an over-cap dynamic
    `running` marker carried neither slot nor digest, so the scan read it
    unbound and a replay-only cutoff cancelled it instead of re-driving it.
    The spawn-time marker now carries the same dispatch digest the commit
    stamps (run 16 G0b, run 16c H0-H2), so the exemption holds under the caps.
  M schema-correction digest carry (run 19, est-sy342.179): run_child's recursive
    schema-correction re-drive forwards the dispatch digest, so a dynamic
    over-cap leg whose first answer failed schema validation keeps a BOUND
    attempt-1 running marker and the replay scan lists it in `started`.
  G-B doc-cap isolation and negative pins (runs 16b/16d, est-sy342.179 FU-D/E):
    run 16b makes every slot FIT and crosses 64 KB on the image alone (the doc
    cap is the gate; the fourth slot is refused and its leg is bound by
    digest); 16d adopts live children with no capture and pins that an adopted
    row carries no `idig` (and a static fan's records carry none either, G6).
    The digest shape pins are [0-9a-f]{64}, not length alone.
  K dynamic replay-only cutoff law (run 17, est-sy342.159 FU-3): the grammar
    says the bind carries a dynamic roster's `running` markers into the
    recovery exemption — the V/Y faces run `quorum_mode:"all"`, so no dynamic
    leg ever reached a replay-only cutoff with a bound marker (the S legs are
    static). Run 17 is the S-C forcing over `items_from`: three dynamic legs at
    width 3 (implicit majority, a running lane never SIGKILLed), the runner
    killed at item 2's finalize, and the recovery boot SERIALIZED to width 1 so
    the two standing receipts alone latch the cutoff before the marker leg is
    dispatched — the bound marker RE-DRIVES and the replayed legs keep every
    owned byte. In-process, a marker beyond the roster the wave would dispatch
    is no longer an exempt marker (the roster-bound filter).
  L interleaved-width crash law (run 18, est-sy342.159 FU-4): the V crash
    face runs width 1 (one live leg); the field had width 9 with interleaved
    done and live legs. Run 18 crashes a width-3 dynamic wave holding done
    {0,2} and live {1,3} and pins the interleaved index shape: exactly {1,3}
    re-drive and the standing {0,2} rows keep every owned byte.

Style: PASS/FAIL lines + exit code (test_failures_0923 house style, as
#692's). Children are tests/fake_hermes.py under FAKE_MODE=create_fail with
FAKE_CREATE_FAIL_IF token-gating (marker-in-prompt discrimination, inert
without the env): items carrying 'DurableDone'/'DurableFail' in their rendered
goal answer or die at create per phase. Event latches with bounds — no sleep
decides pass or fail.
"""
import hashlib, importlib.util, json, os, re, shutil, signal, subprocess, sys, time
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
import wfcommon
# est-sy342.42 (fan double-ship): the aggregate ships ONE copy of each item's
# output — the certified `all_results` rows — so an item count reads the LOGICAL
# items view (`wfcommon.fan_items_view`), the same derivation every reader uses.
# A raw `output.items` here would read 0 on a post-#821 record and 3 on a
# pre-#821 one, i.e. it would be pinning the storage layout, not the behaviour
# this file guards. Every file-hash and actual-spawn assertion below stays raw.
def _items(rec_):
    return wfcommon.fan_items_view((rec_.get("output") or {})) or []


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

def leg_bytes(r, stem):
    """est-sy342.137: EVERY byte one leg owns in the run dir — its committed
    record, its per-attempt prompt/log pair, and its child work dir (the
    incident's `work/score.3/answer.json` family) — as {relpath: sha256}. A
    resume that re-dispatches a standing receipt moves this map whatever the
    child's own output happens to contain: a second attempt adds an `a<n>` log,
    so the surface cannot be fooled by a deterministic stub that re-emits the
    same artifact bytes, which is why a bare record-file hash is not enough."""
    out = {}
    for pat in (f"nodes/{stem}.json", f"logs/{stem}.a*", f"work/{stem}/**"):
        for p in sorted(r.glob(pat)):
            if p.is_file():
                out[str(p.relative_to(r))] = hashlib.sha256(p.read_bytes()).hexdigest()
    return out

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
      and len(_items(agg6)) == 3,
      json.dumps({"item2": rec(r6, "f.2").get("status"),
                  "out2": rec(r6, "f.2").get("output"), "agg": agg6.get("status"),
                  "n_items": len(_items(agg6))}))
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
      and len(_items(rec(r7c, "f"))) == 3
      and all(rec_sha(r7c, f"f.{i}") == sha7c[i] for i in (0, 1)),
      json.dumps({"item2": rec(r7c, "f.2").get("status"), "agg": rec(r7c, "f").get("status"),
                  "n_items": len(_items(rec(r7c, "f"))) }))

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
          and len(_items(rec(r8, "f"))) == 3
          and all(rec_sha(r8, f"f.{i}") == sha8_before[i] for i in _done[:2]),
          json.dumps({"status": st.get("status"),
                      "n_items": len(_items(rec(r8, "f"))) }))
    check(f"M5[{_label}] no extra marker spawn and no marker output across the whole run: "
          f"child calls for item 3 stay at 1 (the boot-1 answer main never harvests)",
          child_calls(_pfx + "3") == 1, str(child_calls(_pfx + "3")))

# ============ run 9: DYNAMIC roster — the door advertises EXACTLY what the wave
# reuses (exact-head hold finding 2; re-ruled by est-sy342.137) ============
# Door and wave ride ONE scan, so one gate in that scan decides both sides at
# once. At cf0a5b1b the scan gated its FINGERPRINT CHECK on `static_roster` —
# and let a dynamic roster's done rows through UNVERIFIED as `preserved`: the
# reply named .0/.1/.3 while the wave launched all six and every claimed record
# gained a fresh session and output under the same efp (main's false claim).
# est-sy342.40's cure was to refuse ALL dynamic claims; est-sy342.137 replaces
# the refusal with the proof the refusal was missing: a dynamic leg is claimed
# when the run's dispatch-input capture binds its record key to the value this
# wave would dispatch at that index. The bound legs are the legs that do not
# re-launch; the reply, the event, the ledger and the bytes say the same thing.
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
check("D1 (red at cf0a5b1b; re-ruled est-sy342.137) the door claims the three BOUND DONE legs "
      "item-preserved on a dynamic roster — the capture proves their bytes, so they are claims",
      out9.get("ok") is True and out9.get("re_drive") == ["f"] and claims9 == ["3", "4", "5"],
      json.dumps(out9)[:260])
_pres_ev9 = [e for e in events(r9)[mark:] if e.get("event") == "run.redriven"]
check("D2 (red at cf0a5b1b) the durable run.redriven receipt names those three item stems and "
      "no others — the event, the reply and the ledger tell the same story",
      _pres_ev9
      and sorted(s for s in next(iter(_pres_ev9), {}).get("preserved", [])
                 if "." in str(s)) == ["f.3", "f.4", "f.5"],
      json.dumps(next(iter(_pres_ev9), {}).get("preserved")))
check("D3 (red at cf0a5b1b: all six relaunched) dispatch re-launches ONLY the unbound legs: "
      "item.started covers the three failed legs 0,1,2 (the bound three are seeded rows; the "
      "#692-F wholesale pair survives as the DRIFT law — run 15)",
      started9 == {0, 1, 2}, f"started={sorted(started9)}")
check("D4 (red at cf0a5b1b) P5's law generalized to both roster shapes: the claimed set is "
      "EXACTLY the legs that never restarted — reply == spawn trace",
      {p["item"] for p in out9.get("preserved", []) if "item" in p}
      == {str(i) for i in set(range(6)) - started9},
      f"claims={claims9} started={sorted(started9)}")
check("D5 (red at cf0a5b1b: all three claimed bytes drifted) every leg the reply calls "
      "preserved keeps its bytes: the three bound legs are sha- AND skey-identical across the "
      "redrive, under the SAME efp",
      all(rec(r9, f"f.{i}")["efp"] == efp9[i] and rec(r9, f"f.{i}")["skey"] == skey9[i]
          and rec_sha(r9, f"f.{i}") == sha9[i] for i in done9),
      json.dumps({i: (rec(r9, f"f.{i}")["efp"] == efp9[i], rec(r9, f"f.{i}").get("skey"),
                      rec_sha(r9, f"f.{i}") == sha9[i]) for i in done9}))
check("D6 the wave converges done over six outputs (a dynamic redrive pays for itself)",
      st9.get("status") == "done" and rec(r9, "f")["status"] == "done"
      and len(_items(rec(r9, "f"))) == 6,
      json.dumps({"status": st9.get("status"), "agg": rec(r9, "f")["status"],
                  "n_items": len(_items(rec(r9, "f"))) }))
# D7-D9 (the exact-head review of #835 named both holes): D1-D6 assert the
# ITEM-level claim and the event, so a redrive that dropped the standing
# producer receipt, or left a re-driven generation unarchived, or logged starts
# no child ever earned, still passed them. Reply, durable event, the runner's
# spawn ledger and the fake child's own invocation log are the same fact at four
# surfaces — check all four.
_pro9 = [p for p in out9.get("preserved", []) if p.get("node") == "src"]
check("D7 the re-drive keeps the ONE claim a dynamic fan always made: the standing "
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
check("D9 the starts ride the ACTUAL spawns, not the event log: the fake child took three new "
      "invocations (one per re-driven leg) and the runner's spawn ledger names exactly items "
      "0,1,2 — the bound legs never re-spawned",
      sum(calls9.values()) == 3 and all(calls9[i] == (1 if i < 3 else 0) for i in range(6))
      and led_children9 == [0, 1, 2] and led_children9 == sorted(started9),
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

# ============ run 11: R — the door REFUSES an id that shadows the item ledger ====
# Fan item N of node X is recorded at `nodes/X.N.json`; a node literally named
# `X.N` writes its aggregate to that same path. Two facts, one file, and the
# filename carries no word about which one it holds — the collision is what the
# exact-head holds on this branch kept re-deriving differently at each reader.
# It is refused HERE, at the door: one error naming both ids and the shared
# path, measured through validate, run and amend alike. The layout cannot be
# authored, so no reader ever faces it: the item-ledger enumeration stays the
# shape scan it was (wfcommon.fan_item_record_id).
C = door._common
COLLIDERS = (
    ("a fan with a decimal sibling",
     [{"id": "fan", "type": "agent", "goal": "GOAL-R fan",
       "fanout": {"items": ["a", "b"], "goal": "member {item}"}},
      {"id": "fan.7", "type": "agent", "goal": "GOAL-R sibling"}],
     "fan", "fan.7", "7"),
    ("a non-fan with a decimal sibling",
     [{"id": "fix", "type": "agent", "goal": "GOAL-R fixer"},
      {"id": "fix.7", "type": "agent", "goal": "GOAL-R sibling"}],
     "fix", "fix.7", "7"),
    ("a fan with a downstream alias of its own item-0 record",
     [{"id": "fan", "type": "agent", "goal": "GOAL-R fan",
       "fanout": {"items": ["a", "b"], "goal": "member {item}"}},
      {"id": "fan.0", "type": "agent", "after": ["fan"], "goal": "GOAL-R downstream"}],
     "fan", "fan.0", "0"),
)
for _label, _nodes, _parent, _child, _idx in COLLIDERS:
    _rows = [e for e in C.validate_graph_errors(_nodes) if e.get("field") == "id"]
    _proj = [(e["node"], e["msg"]) for e in _rows]   # door rows carry `example` on top
    check(f"R1 the validator refuses {_label}: exactly one id row, on the shadowing "
          f"node, naming both ids and the shared record path",
          len(_rows) == 1 and _rows[0]["node"] == _child
          and f"'{_parent}'" in _rows[0]["msg"] and f"'{_child}'" in _rows[0]["msg"]
          and f"item {_idx}" in _rows[0]["msg"]
          and f"nodes/{_child}.json" in _rows[0]["msg"],
          json.dumps(_rows))
    _v = call(action="validate", graph={"name": "fx40-collision", "nodes": _nodes})
    check(f"R2 the VALIDATE door refuses {_label}",
          _v.get("ok") is False
          and [(e.get("node"), e.get("msg")) for e in _v.get("errors", [])
               if e.get("field") == "id"] == _proj,
          json.dumps(_v)[:400])
    _dirs0 = sorted(p.name for p in RUNS.iterdir() if p.is_dir())
    _r = call(action="run", graph={"name": "fx40-collision", "nodes": _nodes})
    check(f"R3 the RUN door refuses {_label}: a graph_invalid error and no run directory "
          f"is created for a graph that cannot be admitted",
          _r.get("error_class") == "graph_invalid"
          and [(e.get("node"), e.get("msg")) for e in _r.get("errors", [])
               if e.get("field") == "id"] == _proj
          and sorted(p.name for p in RUNS.iterdir() if p.is_dir()) == _dirs0,
          json.dumps(_r)[:400])
    _a = call(action="amend", run_id="fx40-preserve",
              graph={"name": "fx40-collision", "nodes": _nodes})
    check(f"R4 the AMEND door refuses {_label}: refused on the new graph's shape before "
          f"any patch is written",
          _a.get("error_class") == "graph_invalid"
          and [(e.get("node"), e.get("msg")) for e in _a.get("errors", [])
               if e.get("field") == "id"] == _proj
          and json.loads((r1 / "graph.json").read_text())["nodes"]
              .pop(0)["id"] == "f",
          json.dumps(_a)[:400])
_check_sibling = C.validate_graph_errors(
    [COLLIDERS[0][1][0], {"id": "fan.7report", "type": "agent", "goal": "GOAL-R sibling"}])
check("R5 (teeth: a refusal keyed on the id containing a dot instead of on the DECIMAL "
      "tail) the same sibling as `fan.7report` keeps the graph legal",
      _check_sibling == [], json.dumps(_check_sibling))

# ============ run 11b: R-ASZFY-6 — a gate id that IS another gate's face path ====
# A gate X answers at gates/X.json and writes its held face, park mirror and
# machine default at gates/X.{held,parked,machine}.json. A gate literally named
# X.held (X.parked, X.machine) owns that same path as its ANSWER, so an early
# hold announcement of X destroys a valid accepted answer for X.held (review 254,
# B6). Same one-path rule as run 11's fan item: the pair dies at the DOOR, only
# when BOTH nodes are gates (only gates write under gates/). A dotted gate id
# with no stem gate stays legal — the B3 legs use one alone.
def _r6_gate(gid):
    return {"id": gid, "type": "gate", "question": f"Approve {gid}?", "options": ["go"]}


R6_ALIAS = [
    {"id": "Z", "type": "gate", "question": "Approve Z?", "options": ["go"], "after": []},
    {"id": "A", "type": "gate", "question": "Approve A?", "options": ["go"], "after": []},
    {"id": "A.held", "type": "gate", "question": "Approve A.held?", "options": ["go"], "after": []},
    {"id": "C", "type": "agent", "after": ["A.held"], "goal": "review fixture"},
]
for _face in ("held", "parked", "machine"):
    _pair = [_r6_gate("G"), _r6_gate(f"G.{_face}")]
    _r6_rows = [e for e in C.validate_graph_errors(_pair) if e.get("field") == "id"]
    check(f"R6 the validator refuses gate G.{_face} beside gate G: one id row on the "
          f"shadowing gate, naming both ids and the shared gates/G.{_face}.json path",
          len(_r6_rows) == 1 and _r6_rows[0]["node"] == f"G.{_face}"
          and "'G'" in _r6_rows[0]["msg"] and f"'G.{_face}'" in _r6_rows[0]["msg"]
          and f"gates/G.{_face}.json" in _r6_rows[0]["msg"], json.dumps(_r6_rows))
    _r6_alone = C.validate_graph_errors([_pair[1]])
    check(f"R6 (teeth: a refusal keyed on any dotted gate id) gate G.{_face} ALONE is legal",
          _r6_alone == [], json.dumps(_r6_alone))
    _r6_as = [{"id": "G", "type": "agent", "goal": "GOAL-R6 stem"}, _pair[1]]
    check(f"R6 (teeth: only gates write under gates/) an AGENT stem G beside gate "
          f"G.{_face} is legal", C.validate_graph_errors(_r6_as) == [],
          json.dumps(C.validate_graph_errors(_r6_as)))
    _r6_ac = [_pair[0], {"id": f"G.{_face}", "type": "agent", "goal": "GOAL-R6 child"}]
    check(f"R6 (teeth: only gates write under gates/) gate G beside an AGENT G.{_face} "
          f"is legal", C.validate_graph_errors(_r6_ac) == [],
          json.dumps(C.validate_graph_errors(_r6_ac)))
_r6_alias_all = C.validate_graph_errors(R6_ALIAS)
_r6_alias_id = [e for e in _r6_alias_all if e.get("field") == "id"]
_r6_alias_proj = [(e["node"], e["msg"]) for e in _r6_alias_id]
check("R6 the review-254 alias-held graph (gates Z, A and A.held) is refused by the "
      "validator with exactly one id row on A.held, naming gates/A.held.json",
      len(_r6_alias_all) == 1 and len(_r6_alias_id) == 1
      and _r6_alias_id[0]["node"] == "A.held" and "'A'" in _r6_alias_id[0]["msg"]
      and "gates/A.held.json" in _r6_alias_id[0]["msg"], json.dumps(_r6_alias_all))
_r6_why = ("R6 alias-held study fixture: the library has no gate-face collision graph, "
           "and this pin proves the submit door refuses the alias pair before study")
_r6_sub = call(action="submit", graph={"name": "fx40-gateface-alias", "nodes": R6_ALIAS},
               why_not_library=_r6_why)
check("R6 the SUBMIT door refuses the alias-held graph: graph_invalid carrying the same "
      "id row before anything reaches the study inbox",
      _r6_sub.get("error_class") == "graph_invalid"
      and "submitted" not in _r6_sub
      and [(e.get("node"), e.get("msg")) for e in _r6_sub.get("errors", [])
           if e.get("field") == "id"] == _r6_alias_proj,
      json.dumps(_r6_sub)[:400])
_r6_am_run = mk("fx40-gateface-amend", [{"id": "base", "type": "agent", "goal": "GOAL-R6 base"}])
_r6_am_before = (_r6_am_run / "graph.json").read_text()
_r6_am = call(action="amend", run_id="fx40-gateface-amend",
              graph={"name": "fx40-gateface-alias", "nodes": R6_ALIAS})
check("R6 the AMEND door refuses the alias-held graph: graph_invalid carrying the same "
      "id row with graph.json untouched",
      _r6_am.get("error_class") == "graph_invalid"
      and [(e.get("node"), e.get("msg")) for e in _r6_am.get("errors", [])
           if e.get("field") == "id"] == _r6_alias_proj
      and (_r6_am_run / "graph.json").read_text() == _r6_am_before,
      json.dumps(_r6_am)[:400])
_r6_disk = mk("fx40-gateface-disk", R6_ALIAS)
_r6_dout = boot("fx40-gateface-disk", timeout=90)
_r6_dex = json.loads((_r6_disk / "runner_exit.json").read_text()) \
    if (_r6_disk / "runner_exit.json").exists() else {}
check("R6 a RUNNER STARTED on the alias-held graph written straight to disk refuses at "
      "boot: typed graph invalid naming gates/A.held.json and zero node records",
      "WORKFLOW_FAILED" in _r6_dout and "graph invalid" in _r6_dout
      and "A.held" in _r6_dout and "gates/A.held.json" in _r6_dout
      and _r6_dex.get("reason") == "crashed: graph invalid"
      and not list((_r6_disk / "nodes").glob("*.json")),
      (_r6_dout[-240:], _r6_dex))
_r6_ok_nodes = json.loads(json.dumps(R6_ALIAS))
_r6_ok_nodes[2]["id"] = "A.other"
_r6_ok_nodes[3]["after"] = ["A.other"]
_r6_okr = mk("fx40-gateface-ok", _r6_ok_nodes)
_r6_okout = boot("fx40-gateface-ok", timeout=90)
_r6_okex = json.loads((_r6_okr / "runner_exit.json").read_text()) \
    if (_r6_okr / "runner_exit.json").exists() else {}
check("R6 (teeth: the runner admits a disk graph whose dotted gate is not a face path) "
      "A.other beside gate A starts and reaches its hold, never graph invalid",
      "WORKFLOW_HELD" in _r6_okout and "graph invalid" not in _r6_okout
      and str(_r6_okex.get("reason", "")).startswith("held at "),
      _r6_okout[-240:] + json.dumps(_r6_okex)[:160])

# ============ run 11c: R-ASZFY-7 — gate names compare with case folded ====
# R-ASZFY-6 compared ids byte-exactly, while the estate Mac's APFS treats
# gates/A.Held.json and gates/A.held.json as one file (review 266 B6-ci). Both
# the suffix and the stem fold case on every host.
def _r7_rows(nodes):
    return [e for e in C.validate_graph_errors(nodes) if e.get("field") == "id"]


_r7_hi = _r7_rows([_r6_gate("A"), _r6_gate("A.Held")])
check("R7 gate A.Held beside gate A is refused: one id row on A.Held naming both "
      "shared files gates/A.Held.json and gates/A.held.json",
      len(_r7_hi) == 1 and _r7_hi[0]["node"] == "A.Held"
      and "'A'" in _r7_hi[0]["msg"]
      and "gates/A.Held.json" in _r7_hi[0]["msg"]
      and "gates/A.held.json" in _r7_hi[0]["msg"], json.dumps(_r7_hi))
_r7_lo = _r7_rows([_r6_gate("a"), _r6_gate("A.held")])
check("R7 gate A.held beside gate a is refused: one id row on A.held naming both "
      "shared files gates/A.held.json and gates/a.held.json",
      len(_r7_lo) == 1 and _r7_lo[0]["node"] == "A.held"
      and "'a'" in _r7_lo[0]["msg"]
      and "gates/A.held.json" in _r7_lo[0]["msg"]
      and "gates/a.held.json" in _r7_lo[0]["msg"], json.dumps(_r7_lo))
_r7_other = C.validate_graph_errors([_r6_gate("A"), _r6_gate("A.Other")])
check("R7 (teeth: folding case must not refuse a different face suffix) gate A.Other "
      "beside gate A stays legal", _r7_other == [], json.dumps(_r7_other))
_r7_alone = C.validate_graph_errors([_r6_gate("A.Held")])
check("R7 (teeth: a dotted gate id with no stem gate) gate A.Held ALONE stays legal",
      _r7_alone == [], json.dumps(_r7_alone))

# ============ run 12: O-9 — a live FAN amended away before its aggregate exists ===
# The handle law (bd_2026-11-13-oaro O-9: one over-claim beats a stranded child)
# over a FAN. The fan is live; its item 0 is the only spawn record — the node's
# aggregate arrives at wave end, which is exactly what removing the node moved.
# Steer and kill must still reach the lane through the amended-away fallback,
# which enumerates the item rows by shape. An in-range head answered steer "no
# such node" and kill "unknown node 'gone'": the fan def, read from the amended
# graph, carried no fan-out fact, and the child stranded live in a run whose
# graph no longer named its node.
os.environ.pop("FAKE_MODE", None)
os.environ.pop("FAKE_CREATE_FAIL_IF", None)
GONE12 = {"id": "gone", "type": "agent", "goal": "GOAL-GONE12 base",
          "fanout": {"items": ["one", "two"], "goal": "OK GOAL-GONE12-{item} QSLEEP 18",
                     "quorum_mode": "all"}}
r12 = mk("fx40-o9-fan", [GONE12], item_concurrency=1)
proc12 = subprocess.Popen([sys.executable, str(BUILD / "wf.py"), "run", "fx40-o9-fan"],
                          env=dict(os.environ, HERMES_HOME=str(HOME),
                                   WF_ARGV_STABLE_ROOTS=str(HOME)),
                          stdout=subprocess.DEVNULL, stderr=subprocess.STDOUT)


def _gone_live():
    rec = rec_opt(r12, "gone.0")
    return (rec.get("status") == "running" and isinstance(rec.get("pid"), int)
            and Path(f"/proc/{rec['pid']}/cmdline").exists())


_deadline = time.monotonic() + 15
while time.monotonic() < _deadline and not _gone_live():
    time.sleep(0.1)
_pid12 = rec_opt(r12, "gone.0").get("pid")
check("O1 the setup IS the O-9 shape: item 0 holds a live running record and the fan "
      "has no aggregate yet", _gone_live() and not (r12 / "nodes" / "gone.json").exists(),
      json.dumps(rec_opt(r12, "gone.0")))
_a12 = call(action="amend", run_id="fx40-o9-fan",
            graph={"name": "fx40-o9-fan", "nodes": [
                {"id": "replacement", "type": "agent",
                 "goal": "OK REPLACEMENT12 QSLEEP 1"}]})
check("O2 the amend lands while the child lives and leaves the running record untouched",
      _a12.get("ok") is True and _gone_live()
      and rec_opt(r12, "gone.0").get("pid") == _pid12, json.dumps(_a12)[:300])
_s12 = call(action="steer", run_id="fx40-o9-fan", node="gone", text="closing lap")
check("O3 (red at an in-range head: 'no such node') steer reaches the amended-away fan "
      "lane and stays honest about its delivery channel",
      _s12.get("ok") is True and "amended away" in str(_s12.get("delivery", "")),
      json.dumps(_s12))
_k12 = call(action="kill", run_id="fx40-o9-fan", node="gone")
check("O4 (red at an in-range head: unknown node — the lane kill was REFUSED, so the "
      "child stranded) the lane kill is ACCEPTED against the fan's spawn record",
      _k12.get("ok") is True, json.dumps(_k12))
_deadline = time.monotonic() + 25
_end12 = rec_opt(r12, "gone.0")
while time.monotonic() < _deadline and _end12.get("status") != "failed":
    time.sleep(0.2)
    _end12 = rec_opt(r12, "gone.0")
check("O5 the kill EXECUTES: the amended-away fan's child dies typed killed, not done "
      "and not stranded",
      _end12.get("status") == "failed" and _end12.get("error_class") == "killed",
      json.dumps({k: _end12.get(k) for k in ("status", "error_class", "pid")}))
proc12.wait(timeout=120)

# ============ run 13: crash at the finalize boundary, resumed over an admitted ====
# graph — the preservation's crash face, WITHOUT an id collision: a two-item
# static fan at width 1, SIGKILLed at item 1's finalize (item 0's done is a
# committed fact; item 1 is the spawn-time running marker; neither aggregate
# exists), then `wait` restarts the runner. The wave must start only the
# unfinished member: item 0's record byte-frozen, item 1 re-driven, the
# downstream node running on the repaired aggregate. (The crash re-launch an
# in-range head performed on the COMMITTED member belonged to a graph whose
# downstream node was named `fan.0` — run 11 refuses that graph at the door.)
os.environ.pop("FAKE_MODE", None)
os.environ.pop("FAKE_CREATE_FAIL_IF", None)
os.environ["FAKE_MODE"] = "create_fail"
os.environ["FAKE_CREATE_FAIL_IF"] = "NO_MATCH_QQQZZZ"   # nothing fails at create: honest
r13 = mk("fx40-crash-wait", [
    {"id": "fan", "type": "agent", "goal": "GOAL-FX40 cw base", "schema": SCHEMA,
     "fanout": {"items": ["CRASH-MEMBER0", "CRASH-MEMBER1"],
                "goal": "GOAL-FX40 {item}", "quorum_mode": "all"},
     "retry": {"transient": 0}},
    {"id": "report", "type": "agent", "after": ["fan"], "goal": "OK CW-REPORT"}],
    item_concurrency=1)
_p13 = boot("fx40-crash-wait", want_proc=True, timeout=60,
            extra_env={"WF_TEST_KILL_ITEM_AT_FINALIZE": "1"})
_b13 = rec(r13, "fan.0")
_st0_13 = call(action="status", run_id="fx40-crash-wait")
check("W1 the crash lands on the finalized boundary: the runner died by signal, item 0 "
      "is a committed done fact, the run is interrupted, and no aggregate exists",
      _p13.returncode is not None and _p13.returncode < 0
      and _b13.get("status") == "done" and _st0_13.get("status") == "interrupted"
      and not (r13 / "nodes" / "fan.json").exists(),
      json.dumps({"rc": _p13.returncode, "item0": _b13.get("status"),
                  "run": _st0_13.get("status")}))
_sha13 = rec_sha(r13, "fan.0")
_mark13 = n_events(r13)
_led13 = len(ledger_rows(r13))
call(action="wait", run_id="fx40-crash-wait", timeout=30)
_st13 = settle("fx40-crash-wait", {"done", "failed"}, timeout=90)
check("W2 (teeth: the resume that re-launches the committed member) the resumed wave "
      "starts only the unfinished member — item.started rows, the spawn ledger, and the "
      "fake's own invocations all agree item 0 never restarted",
      started_indices_since(r13, _mark13, node="fan") == {1}
      and ledger_child_indices(r13, "fan", since=_led13) == [1]
      and sum(1 for ln in FAKELOG.read_text().splitlines()
              if " CRASH-MEMBER0" in ln) == 1,
      json.dumps({"starts": sorted(started_indices_since(r13, _mark13, node="fan")),
                  "ledger": ledger_child_indices(r13, "fan", since=_led13),
                  "invocations": sum(1 for ln in FAKELOG.read_text().splitlines()
                                     if " CRASH-MEMBER0" in ln)}))
check("W3 (teeth: the resume that rewrites the committed record) the committed item 0 "
      "is byte-identical across the crash — same state key, same sha256 — and the run "
      "ends done with item 1 and the downstream node committed once",
      rec_sha(r13, "fan.0") == _sha13 and rec(r13, "fan.0").get("skey") == _b13.get("skey")
      and _st13.get("status") == "done"
      and rec(r13, "fan.1").get("status") == "done" and rec(r13, "fan")["status"] == "done"
      and sum(1 for ln in FAKELOG.read_text().splitlines() if " CW-REPORT" in ln) == 1,
      json.dumps({"status": _st13.get("status"),
                  "rewrote": rec_sha(r13, "fan.0") != _sha13}))


# ============ run 14: V — the bead's face: a crashed DYNAMIC wave resumed by ===
# `wait` must not re-launch its committed legs -------------------------------
# Field incident (plugin 2.7.0, run 20261210-035701-hw-rc11-p1, fan `score`,
# fanout.items_from: capture.frames, width 9): the gateway restarted at 05:25Z,
# the runner was reaped `crashed (no exit record)`, and `workflow action=wait`
# resumed the run at 05:33:16Z. item.started then fired for items 3,4,5,6,7 and
# 8 — every one of them a committed DONE receipt — and those node records came
# back `status: running` with no output: the verdicts were gone, the work was
# re-paid. The INTERRUPTED legs (1, 2, 11, 15-20) were not relaunched first: the
# freed slots went to finished work. This is run 13's crash face over an
# items_from roster, where the scan's static-only claim scope let it happen.
def dyn_crash_nodes():
    # No EFFECT-EMIT here even though it is the sanctioned way to make a leg
    # publish a work-dir artifact: the fake echoes the RENDERED goal into the
    # aggregate's `output.goal`, so a downstream prompt would re-parse the token
    # (and its JSON-quoted `BYTES=40",` twin dies in the stub's int()). The leg's
    # owned bytes are pinned from the runner's own artifacts instead — record,
    # prompt and per-attempt log — which is the surface a re-dispatch cannot
    # leave unmoved (see `leg_bytes`).
    return [{"id": "src", "type": "echo",
             "output": {"items": [{"q": f"dyn{i} DYNMARK{i}"} for i in range(6)]}},
            {"id": "f", "type": "agent", "after": ["src"], "goal": "GOAL-FX40 dyn base",
             "schema": SCHEMA,
             "fanout": {"items_from": "src.items", "goal": "GOAL-FX40 {q}",
                        "quorum_mode": "all"},
             "retry": {"transient": 0}},
            {"id": "report", "type": "agent", "after": ["f"], "goal": "OK V-REPORT"}]


os.environ["FAKE_MODE"] = "create_fail"
os.environ["FAKE_CREATE_FAIL_IF"] = "NO_MATCH_QQQZZZ"   # nothing fails at create: honest
for _k in ("FAKE_CREATE_FAILS", "FAKE_CREATE_SHARED", "FAKE_ATTEMPT_DIR"):
    os.environ.pop(_k, None)                            # no counter may gate this run
r14 = mk("fx40-dyn-crash", dyn_crash_nodes(), item_concurrency=1)
_p14 = boot("fx40-dyn-crash", want_proc=True, timeout=90,
            extra_env={"WF_TEST_KILL_ITEM_AT_FINALIZE": "2"})
_st0_14 = call(action="status", run_id="fx40-dyn-crash")
_legs14 = {i: rec_opt(r14, f"f.{i}") for i in range(6)}
check("V1 the crash lands mid-wave on a dynamic roster: items 0,1 are committed done facts, "
      "item 2 stands at the spawn-time running marker, items 3-5 never started, the fan has no "
      "aggregate, the run reads interrupted, and the dispatch-input carrier exists",
      _p14.returncode is not None and _p14.returncode < 0
      and [_legs14[i].get("status") for i in range(6)]
      == ["done", "done", "running", None, None, None]
      and _st0_14.get("status") == "interrupted" and not (r14 / "nodes" / "f.json").exists()
      and (r14 / "fanout-inputs" / "f.json").is_file(),
      json.dumps({"rc": _p14.returncode,
                  "legs": {i: _legs14[i].get("status") for i in range(6)},
                  "run": _st0_14.get("status"),
                  "carrier": (r14 / "fanout-inputs" / "f.json").is_file()}))
_sha14 = {i: rec_sha(r14, f"f.{i}") for i in (0, 1)}
_bytes14 = {i: leg_bytes(r14, f"f.{i}") for i in (0, 1)}
_skey14 = {i: _legs14[i].get("skey") for i in range(6)}
_mark14 = n_events(r14)
_led14 = len(ledger_rows(r14))
_lines14 = len(FAKELOG.read_text().splitlines())
call(action="wait", run_id="fx40-dyn-crash", timeout=30)
_st14 = settle("fx40-dyn-crash", {"done", "failed"}, timeout=90)
_started14 = started_indices_since(r14, _mark14, node="f")
_led14b = ledger_child_indices(r14, "f", since=_led14)
_calls14 = fake_index_calls(r"GOAL-FX40 dyn([0-5]) ", 6, since=_lines14)
check("V2 (RED at the incident: item.started for six already-done legs) the resumed wave "
      "starts ONLY the unfinished legs — items 2,3,4,5 — and the two committed receipts never "
      "restart: event rows, the spawn ledger and the fake's own invocations all agree",
      _started14 == {2, 3, 4, 5} and _led14b == [2, 3, 4, 5]
      and all(_calls14[i] == (1 if i >= 2 else 0) for i in range(6)),
      json.dumps({"starts": sorted(_started14), "ledger": _led14b, "invocations": _calls14}))
check("V3 (RED at the incident: the done verdicts are gone) the two committed done legs are "
      "BYTE-IDENTICAL across the crash and the resume at every surface the leg owns — the "
      "record file's sha256 (which carries its committed `output`), the leg's prompt and "
      "attempt-0 log, and NO second attempt artifact — same state key, still done",
      all(rec_sha(r14, f"f.{i}") == _sha14[i] and rec(r14, f"f.{i}").get("status") == "done"
          and rec(r14, f"f.{i}").get("skey") == _skey14[i]
          and leg_bytes(r14, f"f.{i}") == _bytes14[i]
          and {f"nodes/f.{i}.json", f"logs/f.{i}.a0.log",
               f"logs/f.{i}.a0.prompt.md"} <= set(_bytes14[i])
          and f"logs/f.{i}.a1.log" not in leg_bytes(r14, f"f.{i}")
          for i in (0, 1)),
      json.dumps({i: {"rec": rec_sha(r14, f"f.{i}")[:8] != _sha14[i][:8],
                      "status": rec_opt(r14, f"f.{i}").get("status"),
                      "moved": sorted(set(leg_bytes(r14, f"f.{i}").items())
                                      ^ set(_bytes14[i].items()))[:6]} for i in (0, 1)}))
check("V4 (the recovery face) the leg the crash interrupted RE-DRIVES rather than being "
      "cancelled by the resume: exactly one more child on item 2, its marker record becomes a "
      "committed done under a fresh state key, and no leg of this wave lands `failed/cancelled`",
      rec(r14, "f.2")["status"] == "done" and rec(r14, "f.2").get("skey") != _skey14[2]
      and _calls14[2] == 1
      and all(rec(r14, f"f.{i}").get("error_class") != "cancelled" for i in range(6)),
      json.dumps({f".{i}": rec_opt(r14, f"f.{i}").get("status") for i in range(6)}))
check("V5 the run still converges: done over six item outputs, the aggregate certified once "
      "over two standing receipts plus four landed legs, and the downstream node spawned once",
      _st14.get("status") == "done" and rec(r14, "f")["status"] == "done"
      and len(_items(rec(r14, "f"))) == 6 and rec(r14, "report")["status"] == "done"
      and sum(1 for ln in FAKELOG.read_text().splitlines() if " V-REPORT" in ln) == 1,
      json.dumps({"status": _st14.get("status"), "agg": rec_opt(r14, "f").get("status"),
                  "items": len(_items(rec_opt(r14, "f") or {}))}))
# V6 — teeth at the seam itself: the same ledger, the same records, and a roster
# whose value MOVED. One leg unbinds, exactly that leg stops being a claim: the
# #692-F wholesale law, narrowed to the drift it was always about.
_byid14 = {n["id"]: n for n in json.loads((r14 / "graph.json").read_text())["nodes"]}
_fnode14 = _byid14["f"]
_roster14 = [{"q": f"dyn{i} DYNMARK{i}"} for i in range(6)]
_claim_true = sorted(wfcommon.fan_item_replay_scan(
    r14, _byid14, _fnode14, items=_roster14)[0])
_claim_drift = sorted(wfcommon.fan_item_replay_scan(
    r14, _byid14, _fnode14, items=[dict(_roster14[0], q="dyn0 DRIFTED")] + _roster14[1:])[0])
_claim_disk = sorted(wfcommon.fan_item_replay_scan(r14, _byid14, _fnode14)[0])
check("V6 (teeth: a claim reads the roster it is dispatching) the scan claims ALL SIX legs "
      "over the true roster, FIVE over a roster whose item 0 moved, and answers the SAME set "
      "with items=None — the door's shape, one computation, no plumbing",
      _claim_true == [str(i) for i in range(6)]
      and _claim_drift == [str(i) for i in range(1, 6)] and _claim_disk == _claim_true,
      json.dumps({"true": _claim_true, "drift": _claim_drift, "disk": _claim_disk}))
# V6b — the fail-closed half of the same law, inside ONE check so the contrast is
# not a second, independently-green file: an UNRESOLVABLE roster claims nothing.
# The producer's committed record is what `fan_replay_roster` reads; knock it off
# `done` and every dynamic claim disappears while the ledger bytes are untouched —
# the bind is a proof, never a default.
_srcpath14 = r14 / "nodes" / "src.json"
_srcbytes14 = _srcpath14.read_bytes()
_srcdown14 = json.loads(_srcbytes14)
_srcdown14["status"] = "interrupted"
_srcpath14.write_text(json.dumps(_srcdown14))
_claim_unbound = sorted(wfcommon.fan_item_replay_scan(r14, _byid14, _fnode14)[0])
_claim_forced = sorted(wfcommon.fan_item_replay_scan(
    r14, _byid14, _fnode14, items=_roster14)[0])
_srcpath14.write_bytes(_srcbytes14)
check("V6b (fail-closed) with the producer record off `done`, the disk-rebuilt roster claims "
      "NOTHING (the door's shape has no roster to bind), while a caller that hands in a roster "
      "still binds against the same capture — and the restored record answers six again",
      _claim_unbound == [] and _claim_forced == [str(i) for i in range(6)]
      and sorted(wfcommon.fan_item_replay_scan(r14, _byid14, _fnode14)[0]) == _claim_true,
      json.dumps({"unbound": _claim_unbound, "forced": _claim_forced}))

# ============ run 15: Y — the drift law on the live path: ONE moved producer ===
# value unbinds exactly the leg that used to ride it. The field shape again, but
# the producer's committed OUTPUT is edited between the crash and the resume —
# the cj2 scenario (an `items_from` roster moving under a byte-identical efp)
# expressed as bytes instead of as a refusal to claim anything at all.
os.environ["FAKE_MODE"] = "create_fail"
os.environ["FAKE_CREATE_FAIL_IF"] = "NO_MATCH_QQQZZZ"
r15 = mk("fx40-dyn-drift", dyn_crash_nodes(), item_concurrency=1)
_p15 = boot("fx40-dyn-drift", want_proc=True, timeout=90,
            extra_env={"WF_TEST_KILL_ITEM_AT_FINALIZE": "2"})
check("Y1 the same crash fixture, re-cut: two done receipts, one running marker, three "
      "never-started legs",
      _p15.returncode is not None and _p15.returncode < 0
      and [rec_opt(r15, f"f.{i}").get("status") for i in range(6)]
      == ["done", "done", "running", None, None, None],
      json.dumps({i: rec_opt(r15, f"f.{i}").get("status") for i in range(6)}))
_src15 = json.loads((r15 / "nodes" / "src.json").read_text())
# The drift is ONE value: item 0's roster entry moves while item 1's entry —
# also a committed done — is untouched byte for byte. The def efp did not move,
# which is exactly the cj2 shape the old refusal was standing in for.
_src15["output"]["items"][0] = {"q": "dyn0 DRIFTED"}
(r15 / "nodes" / "src.json").write_text(json.dumps(_src15))   # output moved, def efp untouched
_sha15 = {i: rec_sha(r15, f"f.{i}") for i in (0, 1)}
_bytes15 = {i: leg_bytes(r15, f"f.{i}") for i in (0, 1)}
_mark15 = n_events(r15)
_led15 = len(ledger_rows(r15))
_lines15 = len(FAKELOG.read_text().splitlines())
call(action="wait", run_id="fx40-dyn-drift", timeout=30)
_st15 = settle("fx40-dyn-drift", {"done", "failed"}, timeout=90)
_started15 = started_indices_since(r15, _mark15, node="f")
_led15b = ledger_child_indices(r15, "f", since=_led15)
_calls15 = fake_index_calls(r"GOAL-FX40 dyn([0-5]) ", 6, since=_lines15)
check("Y2 (the drift law, and the precision of the bind) a producer value that moved unbinds "
      "ITS leg and only its leg: item 0 re-launches alongside the interrupted 2 and the "
      "never-started 3,4,5, while item 1 — bound, unchanged — keeps its bytes and spawns zero "
      "times; the bytes that move are the re-launched leg's OWN (a new record generation and a "
      "second attempt log) and leg 1's whole byte map is untouched",
      _started15 == {0, 2, 3, 4, 5} and _led15b == [0, 2, 3, 4, 5]
      and all(_calls15[i] == (0 if i == 1 else 1) for i in range(6))
      and rec_sha(r15, "f.1") == _sha15[1] and rec(r15, "f.1")["status"] == "done"
      and leg_bytes(r15, "f.1") == _bytes15[1]
      and rec_sha(r15, "f.0") != _sha15[0]
      and "logs/f.0.a1.log" in leg_bytes(r15, "f.0"),
      json.dumps({"starts": sorted(_started15), "ledger": _led15b, "invocations": _calls15,
                  "kept1": rec_sha(r15, "f.1") == _sha15[1],
                  "bytes1": leg_bytes(r15, "f.1") == _bytes15[1],
                  "a1_for_0": "logs/f.0.a1.log" in leg_bytes(r15, "f.0"),
                  "rewrote0": rec_sha(r15, "f.0") != _sha15[0]}))
check("Y3 the drifted run still converges done over six outputs",
      _st15.get("status") == "done" and rec(r15, "f")["status"] == "done"
      and len(_items(rec(r15, "f"))) == 6,
      json.dumps({"status": _st15.get("status"), "agg": rec_opt(r15, "f").get("status")}))


# ============ run 16: G — OVER-CAP dynamic legs preserved by the dispatch ====
# digest across TWO crash/resume cycles (est-sy342.158, #969 FU-2) ----------
# Every dispatch value here exceeds the 16 KB slot cap, so the bounded
# capture holds NO slot for any leg (and the doc cap would refuse the image
# even slot-by-slot): the bind has nothing to claim but the digest the commit
# stamps. Raising or removing the caps is NOT the fix — the caps stay exactly
# as shipped and the carrier stays empty through every settle; preservation
# comes from the fixed-width pointer, not a bigger artifact.
_specw = importlib.util.spec_from_file_location("hwfx40_wf", BUILD / "wf.py")
assert _specw is not None and _specw.loader is not None
wfmod = importlib.util.module_from_spec(_specw); _specw.loader.exec_module(wfmod)
_CAPS_ITEMS = [{"q": f"dyn{i} DYNMARK{i}", "blob": f"CAP{i}-" + ("Z" * 24576)}
               for i in range(6)]
_slot_bytes = len(json.dumps({"skey": "x", "item": _CAPS_ITEMS[0]},
                             separators=(",", ":")).encode("utf-8"))


def dyn_caps_nodes():
    return [{"id": "src", "type": "echo", "output": {"items": _CAPS_ITEMS}},
            {"id": "f", "type": "agent", "after": ["src"], "goal": "GOAL-FX40 caps base",
             "schema": SCHEMA,
             "fanout": {"items_from": "src.items", "goal": "GOAL-FX40 {q}",
                        "quorum_mode": "all"},
             "retry": {"transient": 0}},
            {"id": "report", "type": "agent", "after": ["f"], "goal": "OK G-REPORT"}]


os.environ["FAKE_MODE"] = "create_fail"
os.environ["FAKE_CREATE_FAIL_IF"] = "NO_MATCH_QQQZZZ"   # nothing fails at create: honest
os.environ.pop("WF_TEST_KILL_ITEM_AT_FINALIZE", None)
r16 = mk("fx40-dyn-caps", dyn_caps_nodes(), item_concurrency=1)
_p16a = boot("fx40-dyn-caps", want_proc=True, timeout=120,
             extra_env={"WF_TEST_KILL_ITEM_AT_FINALIZE": "2"})
_st16a = call(action="status", run_id="fx40-dyn-caps")
check("G0 (the premise, not an accident) every item serializes over the slot cap, and crash #1 "
      "leaves items 0,1 committed done, item 2 at the running marker, 3-5 never started — with "
      "NO capture artifact at all (the slot cap ate every leg; the doc cap would refuse the "
      "image too) and no `item` payload smuggled into the frozen records",
      _slot_bytes > wfmod._FANOUT_INPUTS_MAX_SLOT
      and _slot_bytes * 6 > wfmod._FANOUT_INPUTS_MAX_DOC
      and _p16a.returncode is not None and _p16a.returncode < 0
      and [_legs16.get("status") for _legs16 in (rec_opt(r16, f"f.{i}") for i in range(6))]
      == ["done", "done", "running", None, None, None]
      and _st16a.get("status") == "interrupted"
      and not (r16 / "fanout-inputs" / "f.json").exists()
      and wfcommon.fanout_inputs_read(r16, "f") == {}
      and "item" not in rec(r16, "f.0"),
      json.dumps({"slot_bytes": _slot_bytes, "rc": _p16a.returncode, "run": _st16a.get("status"),
                  "carrier": (r16 / "fanout-inputs" / "f.json").is_file()}))
_byid16a = {n["id"]: n for n in json.loads((r16 / "graph.json").read_text())["nodes"]}
_p16a_scan, _f16a_scan, _s16a_scan = wfcommon.fan_item_replay_scan(r16, _byid16a, _byid16a["f"])
check("G0b (est-sy342.179 FU-A: the spawn-time marker is stamped too) the interrupted marker at "
      "item 2 carries the dispatch digest and the disk-rebuilt scan BINDS it — the over-cap "
      "marker is no longer unbound: preserved 0,1, started [2], no failed rows",
      rec_opt(r16, "f.2").get("idig") == wfcommon.item_dispatch_digest(_CAPS_ITEMS[2])
      and sorted(_p16a_scan) == ["0", "1"] and _s16a_scan == ["2"] and _f16a_scan == [],
      json.dumps({"marker_idig": rec_opt(r16, "f.2").get("idig"),
                  "want": wfcommon.item_dispatch_digest(_CAPS_ITEMS[2]),
                  "preserved": sorted(_p16a_scan), "started": _s16a_scan}))
_sha16 = {i: rec_sha(r16, f"f.{i}") for i in (0, 1)}
_bytes16 = {i: leg_bytes(r16, f"f.{i}") for i in (0, 1)}
_mark16a = n_events(r16)
_led16a = len(ledger_rows(r16))
_lines16a = len(FAKELOG.read_text().splitlines())
os.environ["WF_TEST_KILL_ITEM_AT_FINALIZE"] = "3"       # crash #2 rides the FIRST resume boot
call(action="wait", run_id="fx40-dyn-caps", timeout=30)
_st16b = settle("fx40-dyn-caps", {"interrupted"}, timeout=120)
_started16a = started_indices_since(r16, _mark16a, node="f")
_led16b = ledger_child_indices(r16, "f", since=_led16a)
_calls16a = fake_index_calls(r"GOAL-FX40 dyn([0-5]) ", 6, since=_lines16a)
check("G1 (RED at origin/main: no digest path exists, the capture holds no slot, resume #1 "
      "re-launches the done legs) the first resume starts ONLY the unfinished legs — the "
      "interrupted 2 and the never-started 3 — while the digest-bound 0,1 never restart "
      "(events, spawn ledger and the fake's own invocations agree)",
      _st16b.get("status") == "interrupted"
      and _started16a == {2, 3} and _led16b == [2, 3]
      and all(_calls16a[i] == (1 if i in (2, 3) else 0) for i in range(6)),
      json.dumps({"run": _st16b.get("status"), "starts": sorted(_started16a),
                  "ledger": _led16b, "invocations": _calls16a}))
check("G1b the done legs 0,1 are byte-frozen across cycle #1 at every owned surface, and the leg "
      "the resume completed (item 2, committed WITHOUT any capture slot) is itself a digest-"
      "stamped done fact for the next crash to read",
      all(rec_sha(r16, f"f.{i}") == _sha16[i]
          and leg_bytes(r16, f"f.{i}") == _bytes16[i]
          and f"logs/f.{i}.a1.log" not in leg_bytes(r16, f"f.{i}")
          for i in (0, 1))
      and rec(r16, "f.2")["status"] == "done"
      and isinstance(rec(r16, "f.2").get("idig"), str)
      and re.fullmatch(r"[0-9a-f]{64}", rec(r16, "f.2")["idig"]) is not None
      and not (r16 / "fanout-inputs" / "f.json").exists(),
      json.dumps({"moved01": {i: rec_sha(r16, f"f.{i}") != _sha16[i] for i in (0, 1)},
                  "item2": rec_opt(r16, "f.2").get("status"),
                  "carrier": (r16 / "fanout-inputs" / "f.json").is_file()}))
_sha16_2 = rec_sha(r16, "f.2")
_bytes16_2 = leg_bytes(r16, "f.2")
_mark16b = n_events(r16)
_led16c = len(ledger_rows(r16))
_lines16b = len(FAKELOG.read_text().splitlines())
os.environ.pop("WF_TEST_KILL_ITEM_AT_FINALIZE", None)
call(action="wait", run_id="fx40-dyn-caps", timeout=30)
_st16c = settle("fx40-dyn-caps", {"done", "failed"}, timeout=120)
_started16b = started_indices_since(r16, _mark16b, node="f")
_led16d = ledger_child_indices(r16, "f", since=_led16c)
_calls16b = fake_index_calls(r"GOAL-FX40 dyn([0-5]) ", 6, since=_lines16b)
check("G2 (the SECOND cycle's teeth: item 2 was committed inside resume #1 and never had a slot "
      "under any cap — at origin/main it is unbindable and relaunches here) the second resume "
      "starts exactly the interrupted 3 and the never-started 4,5, and preserves every standing "
      "receipt including the one born in the previous resume",
      _started16b == {3, 4, 5} and _led16d == [3, 4, 5]
      and all(_calls16b[i] == (1 if i in (3, 4, 5) else 0) for i in range(6)),
      json.dumps({"starts": sorted(_started16b), "ledger": _led16d,
                  "invocations": _calls16b}))
check("G3 across BOTH crash/resume cycles every committed-done leg keeps every owned byte — "
      "0,1 from crash #1 and 2 from crash #2 — and the run converges done over six outputs "
      "with no cancelled leg, one downstream spawn, and the caps still unbent (carrier empty)",
      all(rec_sha(r16, f"f.{i}") == _sha16[i] and leg_bytes(r16, f"f.{i}") == _bytes16[i]
          for i in (0, 1))
      and rec_sha(r16, "f.2") == _sha16_2 and leg_bytes(r16, "f.2") == _bytes16_2
      and _st16c.get("status") == "done" and rec(r16, "f")["status"] == "done"
      and len(_items(rec(r16, "f"))) == 6
      and all(rec(r16, f"f.{i}").get("error_class") != "cancelled" for i in range(6))
      and sum(1 for ln in FAKELOG.read_text().splitlines() if " G-REPORT" in ln) == 1
      and not (r16 / "fanout-inputs" / "f.json").exists(),
      json.dumps({"status": _st16c.get("status"),
                  "moved": {i: rec_sha(r16, f"f.{i}") != (_sha16_2 if i == 2 else _sha16[i])
                            for i in (0, 1, 2)}}))
_byid16 = {n["id"]: n for n in json.loads((r16 / "graph.json").read_text())["nodes"]}
_fnode16 = _byid16["f"]
_claim_disk16 = sorted(wfcommon.fan_item_replay_scan(r16, _byid16, _fnode16)[0])
_claim_drift16 = sorted(wfcommon.fan_item_replay_scan(
    r16, _byid16, _fnode16,
    items=[dict(v, blob="CAP4-DRIFTED") if i == 4 else v
           for i, v in enumerate(_CAPS_ITEMS)])[0])
check("G4 (teeth at the digest seam itself) the disk-rebuilt scan claims ALL SIX legs over an "
      "artifact holding ZERO slots — the digest is the only evidence left — and a roster value "
      "that moved still unbinds EXACTLY its leg on the digest path (the drift law does not "
      "bend for a digest)",
      _claim_disk16 == [str(i) for i in range(6)]
      and _claim_drift16 == [str(i) for i in range(6) if i != 4],
      json.dumps({"disk": _claim_disk16, "drift": _claim_drift16}))
_rec0_16 = rec(r16, "f.0")
_sk0_16 = _rec0_16["skey"].split("#a", 1)[0]
_scope16 = (r16.name, "f")
_bind_slot_match = wfcommon._dynamic_leg_is_bound(
    _rec0_16, {"0": [{"skey": _sk0_16, "item": _CAPS_ITEMS[0]}]}, _CAPS_ITEMS, "0",
    scope=_scope16)
_bind_slot_conflict = wfcommon._dynamic_leg_is_bound(
    _rec0_16, {"0": [{"skey": _sk0_16, "item": {"q": "dyn0 MOVED", "blob": "x"}}]},
    _CAPS_ITEMS, "0", scope=_scope16)
_check_digest16 = _rec0_16.get("idig")
_bind_foreign = wfcommon._dynamic_leg_is_bound(
    _rec0_16, {}, [dict(_CAPS_ITEMS[0])], "0", scope=(r16.name, "other"))
check("G5 (the precedence and scope of the new branch) a slot that EXISTS and agrees binds; "
      "a slot that exists but DISAGREES unbinds even though the record's own digest still "
      "matches the roster (a digest never overrules a capture that disagrees); and a record "
      "read under a foreign node's scope never claims by digest",
      _bind_slot_match is True and _bind_slot_conflict is False
      and isinstance(_check_digest16, str)
      and re.fullmatch(r"[0-9a-f]{64}", _check_digest16) is not None
      and _bind_foreign is False,
      json.dumps({"slot_match": _bind_slot_match, "slot_conflict": _bind_slot_conflict,
                  "foreign": _bind_foreign}))

# --- est-sy342.179 FU-E negative pin 1: a STATIC fan's item records carry NO `idig` ---
check("G6 (est-sy342.179 FU-E negative pin) a STATIC fan's committed item records carry NO "
      "`idig`: the digest is a dynamic-roster dispatch fact and never spreads to a static one",
      all(rec_opt(r1, f"f.{i}").get("status") in ("done", "failed", "partial")
          and "idig" not in rec_opt(r1, f"f.{i}") for i in range(6)),
      json.dumps({i: rec_opt(r1, f"f.{i}").get("status") for i in range(6)}))


# ============ run 16b: I — the 64 KB DOC cap isolated (est-sy342.179 FU-D) ====
# Run 16's every item was over the 16 KB SLOT cap, so the slot cap dropped every
# leg before the doc cap could speak. Here every slot FITS (asserted below) and
# the IMAGE is what crosses 64 KB: the writer refuses the image by the DOC cap
# alone. At width 1 the single-key writes publish slots 0,1,2 and the fourth
# slot's image is refused, so legs 3 and 4 never hold a slot; leg 3's committed
# digest is the only bind left for its standing receipt, and leg 4's interrupted
# marker (the stamped spawn marker, FU-A) is what keeps it in the recovery set.
_DOC_ITEMS = [{"q": f"dyn{i} DYNMARK{i}", "blob": f"DOC{i}-" + ("Z" * 16270)}
              for i in range(5)]
_DOC_SKEY = wfcommon.skey_base_for("fx40-doc-cap", "f", 0) + ":0:abcdefgh.123456"
_DOC_SLOT = len(json.dumps({"skey": _DOC_SKEY, "item": _DOC_ITEMS[0]},
                           separators=(",", ":"), allow_nan=False).encode("utf-8"))
_DOC_IMG = len(json.dumps({"version": wfcommon.FANOUT_INPUTS_VERSION,
                           "items": {str(i): {"current": {"skey": _DOC_SKEY,
                                                          "item": _DOC_ITEMS[0]}}
                                     for i in range(4)}}).encode("utf-8"))


def dyn_doc_nodes():
    return [{"id": "src", "type": "echo", "output": {"items": _DOC_ITEMS}},
            {"id": "f", "type": "agent", "after": ["src"], "goal": "GOAL-FX40 doc base",
             "schema": SCHEMA,
             "fanout": {"items_from": "src.items", "goal": "GOAL-FX40 {q}",
                        "quorum_mode": "all"},
             "retry": {"transient": 0}},
            {"id": "report", "type": "agent", "after": ["f"], "goal": "OK I-REPORT"}]


os.environ["FAKE_MODE"] = "create_fail"
os.environ["FAKE_CREATE_FAIL_IF"] = "NO_MATCH_QQQZZZ"
os.environ.pop("WF_TEST_KILL_ITEM_AT_FINALIZE", None)
r16b = mk("fx40-doc-cap", dyn_doc_nodes(), item_concurrency=1)
_p16b = boot("fx40-doc-cap", want_proc=True, timeout=120,
             extra_env={"WF_TEST_KILL_ITEM_AT_FINALIZE": "4"})
_carrier16b = wfcommon.fanout_inputs_read(r16b, "f")
check("I0 (the isolation itself) every slot FITS under the 16 KB slot cap while a 4-slot image "
      "is over the 64 KB doc cap — the doc cap, never the slot cap, is the gate — and crash #1 "
      "leaves 0-3 committed done, item 4 at the running marker, with the carrier holding EXACTLY "
      "slots 0,1,2 (the fourth slot's write was refused)",
      _DOC_SLOT <= wfmod._FANOUT_INPUTS_MAX_SLOT
      and _DOC_IMG > wfmod._FANOUT_INPUTS_MAX_DOC
      and _p16b.returncode is not None and _p16b.returncode < 0
      and [rec_opt(r16b, f"f.{i}").get("status") for i in range(5)]
      == ["done", "done", "done", "done", "running"]
      and sorted(_carrier16b) == ["0", "1", "2"]
      and call(action="status", run_id="fx40-doc-cap").get("status") == "interrupted",
      json.dumps({"slot": _DOC_SLOT, "slot_cap": wfmod._FANOUT_INPUTS_MAX_SLOT,
                  "doc_img": _DOC_IMG, "doc_cap": wfmod._FANOUT_INPUTS_MAX_DOC,
                  "carrier": sorted(_carrier16b),
                  "legs": [rec_opt(r16b, f"f.{i}").get("status") for i in range(5)]}))
_sha16b = {i: rec_sha(r16b, f"f.{i}") for i in range(4)}
_bytes16b = {i: leg_bytes(r16b, f"f.{i}") for i in range(4)}
_mark16b = n_events(r16b)
_led16b = len(ledger_rows(r16b))
_lines16b = len(FAKELOG.read_text().splitlines())
os.environ.pop("WF_TEST_KILL_ITEM_AT_FINALIZE", None)
call(action="wait", run_id="fx40-doc-cap", timeout=30)
_st16b = settle("fx40-doc-cap", {"done", "failed"}, timeout=120)
_started16b = started_indices_since(r16b, _mark16b, node="f")
_led16c = ledger_child_indices(r16b, "f", since=_led16b)
_calls16c = fake_index_calls(r"GOAL-FX40 dyn([0-4]) ", 5, since=_lines16b)
check("I1 (red without committed digest fallback: the DOC-refused slots 3 and 4 are unbound and relaunch) "
      "the resume starts ONLY the interrupted leg 4 — legs 0,1,2 bind by their capture slots and "
      "leg 3, whose slot the doc cap refused at commit time too, binds by its committed digest",
      _started16b == {4} and _led16c == [4]
      and all(_calls16c[i] == (1 if i == 4 else 0) for i in range(5)),
      json.dumps({"starts": sorted(_started16b), "ledger": _led16c, "invocations": _calls16c}))
check("I2 the four standing receipts keep every owned byte and the run converges done over five "
      "outputs with one downstream spawn",
      all(rec_sha(r16b, f"f.{i}") == _sha16b[i] and leg_bytes(r16b, f"f.{i}") == _bytes16b[i]
          for i in range(4))
      and _st16b.get("status") == "done" and rec(r16b, "f")["status"] == "done"
      and len(_items(rec(r16b, "f"))) == 5
      and sum(1 for ln in FAKELOG.read_text().splitlines() if " I-REPORT" in ln) == 1,
      json.dumps({"run": _st16b.get("status"),
                  "moved": {i: rec_sha(r16b, f"f.{i}") != _sha16b[i] for i in range(4)},
                  "agg": rec_opt(r16b, "f").get("status"),
                  "report": sum(1 for ln in FAKELOG.read_text().splitlines() if " I-REPORT" in ln)}))


# ============ run 16c: H — an OVER-CAP dynamic marker is exempt from a replay-only cutoff
# (est-sy342.179 FU-A) =======================================================
# Run 17 (K) pins the dynamic marker exemption over a roster whose slots FIT.
# Here every item is over the 16 KB slot cap (the carrier never exists), so the
# spawn-time marker is the ONLY place the dispatch identity can live: without
# the marker's stamped digest the scan reads the interrupted leg unbound, it is
# not in `started`, and the replay-only cutoff cancels it instead of re-driving
# it. The racing shape is K's: four legs at width 4 (implicit majority 3), the
# runner SIGKILLed at item 3's finalize after 0,1,2 committed done; the
# recovery boot is serialized to width 1 so the three standing receipts latch
# the cutoff BEFORE leg 3 is dispatched.
_RACE_CAPS = [{"q": f"dyn{i} DYNMARK{i} " + ("QSLEEP 1.5" if i == 3 else "QSLEEP 0.4"),
               "blob": f"CAP{i}-" + ("Z" * 24576)} for i in range(4)]


def dyn_caps_race_nodes():
    return [{"id": "src", "type": "echo", "output": {"items": _RACE_CAPS}},
            {"id": "f", "type": "agent", "after": ["src"], "goal": "GOAL-FX40 capsrace base",
             "schema": SCHEMA,
             "fanout": {"items_from": "src.items", "goal": "GOAL-FX40 {q}"},
             "retry": {"transient": 0}},
            {"id": "report", "type": "agent", "after": ["f"], "goal": "OK H-REPORT"}]


os.environ["FAKE_MODE"] = "create_fail"
os.environ["FAKE_CREATE_FAIL_IF"] = "NO_MATCH_QQQZZZ"
os.environ.pop("WF_TEST_KILL_ITEM_AT_FINALIZE", None)
r16c = mk("fx40-caps-race", dyn_caps_race_nodes(), item_concurrency=4)
_p16c = boot("fx40-caps-race", want_proc=True, timeout=120,
             extra_env={"WF_TEST_KILL_ITEM_AT_FINALIZE": "3"})
_byid16c = {n["id"]: n for n in json.loads((r16c / "graph.json").read_text())["nodes"]}
_p_scan16c, _f_scan16c, _s_scan16c = wfcommon.fan_item_replay_scan(r16c, _byid16c, _byid16c["f"])
check("H0 (the premise and the stamp) the crash leaves 0,1,2 committed done and item 3 at the "
      "running marker with NO capture artifact; the marker carries the stamped dispatch digest "
      "and the disk-rebuilt scan binds it: preserved 0,1,2, started [3]",
      _p16c.returncode is not None and _p16c.returncode < 0
      and [rec_opt(r16c, f"f.{i}").get("status") for i in range(4)]
      == ["done", "done", "done", "running"]
      and call(action="status", run_id="fx40-caps-race").get("status") == "interrupted"
      and not (r16c / "fanout-inputs" / "f.json").exists()
      and rec_opt(r16c, "f.3").get("idig") == wfcommon.item_dispatch_digest(_RACE_CAPS[3])
      and sorted(_p_scan16c) == ["0", "1", "2"] and _s_scan16c == ["3"] and _f_scan16c == [],
      json.dumps({"rc": _p16c.returncode,
                  "legs": [rec_opt(r16c, f"f.{i}").get("status") for i in range(4)],
                  "carrier": (r16c / "fanout-inputs" / "f.json").is_file(),
                  "preserved": sorted(_p_scan16c), "started": _s_scan16c}))
_sha16c = {i: rec_sha(r16c, f"f.{i}") for i in (0, 1, 2)}
_bytes16c = {i: leg_bytes(r16c, f"f.{i}") for i in (0, 1, 2)}
_mark16c = n_events(r16c)
_led16d = len(ledger_rows(r16c))
_lines16c = len(FAKELOG.read_text().splitlines())
os.environ.pop("WF_TEST_KILL_ITEM_AT_FINALIZE", None)
_meta16c = json.loads((r16c / "run.json").read_text())
_meta16c["item_concurrency"] = 1                # the recovery boot SERIALIZES the wave
(r16c / "run.json").write_text(json.dumps(_meta16c))
call(action="wait", run_id="fx40-caps-race", timeout=30)
_st16c = settle("fx40-caps-race", {"done", "failed"}, timeout=120)
_started16c = started_indices_since(r16c, _mark16c, node="f")
_led16e = ledger_child_indices(r16c, "f", since=_led16d)
_calls16d = fake_index_calls(r"GOAL-FX40 dyn([0-3]) ", 4, since=_lines16c)
check("H1 (red without the marker stamp: the replay-only cutoff cancels the interrupted leg) the "
      "serialised resume starts EXACTLY leg 3 and the marker RE-DRIVES to done — nothing of this "
      "wave lands failed+cancelled",
      _started16c == {3} and _led16e == [3]
      and all(_calls16d[i] == (1 if i == 3 else 0) for i in range(4))
      and _st16c.get("status") == "done" and rec_opt(r16c, "f.3").get("status") == "done"
      and all(rec_opt(r16c, f"f.{i}").get("error_class") != "cancelled" for i in range(4)),
      json.dumps({"starts": sorted(_started16c), "ledger": _led16e, "invocations": _calls16d,
                  "run": _st16c.get("status"),
                  "legs": [rec_opt(r16c, f"f.{i}").get("status") for i in range(4)]}))
check("H2 the three standing receipts are byte-frozen and the run converges done over four outputs",
      all(rec_sha(r16c, f"f.{i}") == _sha16c[i] and leg_bytes(r16c, f"f.{i}") == _bytes16c[i]
          for i in (0, 1, 2))
      and rec(r16c, "f")["status"] == "done" and len(_items(rec(r16c, "f"))) == 4
      and sum(1 for ln in FAKELOG.read_text().splitlines() if " H-REPORT" in ln) == 1,
      json.dumps({"run": _st16c.get("status"),
                  "moved": {i: rec_sha(r16c, f"f.{i}") != _sha16c[i] for i in (0, 1, 2)}}))


# ============ run 16d: J — an ADOPTED row with no proven capture carries no `idig`
# (est-sy342.179 FU-E negative pin 2) =======================================
# The adopted-merge law forbids stamping a newly enumerated value onto an
# adopted row: with no capture slot for its key the row drops `item` and is
# committed without the digest — the stamp may never spread to a row whose
# dispatch bytes were never proven. Every item is over the slot cap, so the
# carrier never exists; the runner is SIGKILLed while its children live and
# the resume adopts them.
_ADOPT_CAPS = [{"q": f"dyn{i} DYNMARK{i} QSLEEP 4.0", "blob": f"CAP{i}-" + ("Z" * 24576)}
               for i in range(4)]


def dyn_caps_adopt_nodes():
    return [{"id": "src", "type": "echo", "output": {"items": _ADOPT_CAPS}},
            {"id": "f", "type": "agent", "after": ["src"], "goal": "GOAL-FX40 capsadopt base",
             "schema": SCHEMA,
             "fanout": {"items_from": "src.items", "goal": "GOAL-FX40 {q}",
                        "quorum_mode": "all"},
             "retry": {"transient": 0}},
            {"id": "report", "type": "agent", "after": ["f"], "goal": "OK J-REPORT"}]


os.environ["FAKE_MODE"] = "create_fail"
os.environ["FAKE_CREATE_FAIL_IF"] = "NO_MATCH_QQQZZZ"
os.environ.pop("WF_TEST_KILL_ITEM_AT_FINALIZE", None)
r16d = mk("fx40-caps-adopt", dyn_caps_adopt_nodes(), item_concurrency=4)
_proc16d = subprocess.Popen([sys.executable, str(BUILD / "wf.py"), "run", "fx40-caps-adopt"],
                            env=dict(os.environ, HERMES_HOME=str(HOME),
                                     WF_ARGV_STABLE_ROOTS=str(HOME)),
                            stdout=subprocess.DEVNULL, stderr=subprocess.STDOUT)


def _adopt_live16d():
    out = []
    for i in range(4):
        r_ = rec_opt(r16d, f"f.{i}")
        if (r_.get("status") == "running" and isinstance(r_.get("pid"), int)
                and Path(f"/proc/{r_['pid']}/cmdline").exists()):
            out.append(i)
    return out


_deadline16d = time.monotonic() + 25
while time.monotonic() < _deadline16d and len(_adopt_live16d()) < 4:
    time.sleep(0.05)
_live16d = _adopt_live16d()
_proc16d.kill()
_proc16d.wait(timeout=10)
_boot16d = boot("fx40-caps-adopt", timeout=180)
_st16d = settle("fx40-caps-adopt", {"done", "failed"}, timeout=120)
_recs16d = {i: rec_opt(r16d, f"f.{i}") for i in range(4)}
check("J0 (FU-E negative pin) the runner kill leaves four live children and the resume ADOPTS "
      "them (4 adopted rows, aggregate done over four outputs); because the carrier never "
      "existed each adopted row has NO `item` and NO `idig` — the stamp never lands on a row "
      "whose dispatch bytes were not proven",
      _live16d == [0, 1, 2, 3]
      and _st16d.get("status") == "done" and rec_opt(r16d, "f").get("status") == "done"
      and len(_items(rec_opt(r16d, "f"))) == 4
      and all(_recs16d[i].get("status") == "adopted"
              and "item" not in _recs16d[i] and "idig" not in _recs16d[i] for i in range(4))
      and wfcommon.fanout_inputs_read(r16d, "f") == {}
      and sum(1 for ln in FAKELOG.read_text().splitlines() if " J-REPORT" in ln) == 1,
      json.dumps({"live": _live16d, "run": _st16d.get("status"), "boot": str(_boot16d)[-120:],
                  "rows": {i: {k: _recs16d[i].get(k) for k in ("status", "item", "idig")}
                           for i in range(4)},
                  "agg": rec_opt(r16d, "f").get("status")}))


# ============ run 17: K — a DYNAMIC wave whose standing receipts alone reach ==
# the cutoff: the replay-only cancel may drop only a NEVER-STARTED leg, so the ==
# bound `running` marker RE-DRIVES (est-sy342.159 FU-3) ======================
# V and Y run `quorum_mode:"all"`, so no dynamic leg ever met a replay-only
# quorum cutoff with a bound marker — the S-C face that did runs a STATIC
# roster, and the grammar promises the bind carries a dynamic roster's
# `running` markers into the same exemption. This is S-C over `items_from`:
# three dynamic legs at width 3 (the auto-race shape: no `quorum` key, so the
# implicit majority is 2 of 3 and a running lane is never SIGKILLed), the runner
# SIGKILLed at item 2's finalize — so 0,1 stand as receipts and item 2 holds the
# started marker. The recovery boot is SERIALIZED to width 1, the same forcing
# S-C uses, so the two seeded receipts latch the cutoff BEFORE the marker leg is
# dispatched: the cutoff's source is REPLAY, and the bound dynamic marker earns
# the exemption its static twin already had. In-process, the same scan is read
# over a roster shrunk below the marker: a marker beyond the roster the wave
# would dispatch is not an exempt marker (the roster-bound filter).
_ROSTER17 = [{"q": f"dyn{i} DYNMARK{i} QSLEEP {s}"}
             for i, s in ((0, "0.6"), (1, "0.6"), (2, "2.0"))]


def dyn_race_nodes():
    return [{"id": "src", "type": "echo", "output": {"items": _ROSTER17}},
            {"id": "f", "type": "agent", "after": ["src"], "goal": "GOAL-FX40 race base",
             "schema": SCHEMA,
             "fanout": {"items_from": "src.items", "goal": "GOAL-FX40 {q}"},
             "retry": {"transient": 0}},
            {"id": "report", "type": "agent", "after": ["f"], "goal": "OK K-REPORT"}]


os.environ["FAKE_MODE"] = "create_fail"
os.environ["FAKE_CREATE_FAIL_IF"] = "NO_MATCH_QQQZZZ"   # honest answers, one honest crash
r17 = mk("fx40-dyn-race", dyn_race_nodes(), item_concurrency=3)
_p17a = boot("fx40-dyn-race", want_proc=True, timeout=120,
             extra_env={"WF_TEST_KILL_ITEM_AT_FINALIZE": "2"})
_st17a = call(action="status", run_id="fx40-dyn-race")
_byid17 = {n["id"]: n for n in json.loads((r17 / "graph.json").read_text())["nodes"]}
_fnode17 = _byid17["f"]
_p17, _f17, _s17 = wfcommon.fan_item_replay_scan(r17, _byid17, _fnode17, items=_ROSTER17)
_p17c, _f17c, _s17c = wfcommon.fan_item_replay_scan(r17, _byid17, _fnode17,
                                                    items=_ROSTER17[:2])
check("K0 crash #1 leaves 0,1 committed done and item 2 at the running marker (the crash hook "
      "killed the runner before its record swap; its child answered and died with the wave), and "
      "the scan over the DYNAMIC roster classifies EXACTLY that — preserved 0,1, marker [2], no "
      "failed rows — while over a roster shrunk below the marker the marker is no longer an exempt "
      "marker (the roster-bound filter, the same predicate the wave applies to its own items list)",
      _p17a.returncode is not None and _p17a.returncode < 0
      and [_legs17.get("status") for _legs17 in (rec_opt(r17, f"f.{i}") for i in range(3))]
      == ["done", "done", "running"]
      and _st17a.get("status") == "interrupted" and not (r17 / "nodes" / "f.json").exists()
      and sorted(_p17) == ["0", "1"] and _s17 == ["2"] and _f17 == []
      and sorted(_p17c) == ["0", "1"] and _s17c == [],
      json.dumps({"rc": _p17a.returncode,
                  "legs": {i: rec_opt(r17, f"f.{i}").get("status") for i in range(3)},
                  "run": _st17a.get("status"),
                  "preserved": sorted(_p17), "started": _s17, "shrunk_started": _s17c}))
_sha17 = {i: rec_sha(r17, f"f.{i}") for i in (0, 1)}
_bytes17 = {i: leg_bytes(r17, f"f.{i}") for i in (0, 1)}
_skey17 = {i: rec(r17, f"f.{i}").get("skey") for i in (0, 1)}
_skey17m = rec(r17, "f.2").get("skey")
_mark17 = n_events(r17)
_led17a = len(ledger_rows(r17))
_lines17a = len(FAKELOG.read_text().splitlines())
os.environ.pop("WF_TEST_KILL_ITEM_AT_FINALIZE", None)
_meta17 = json.loads((r17 / "run.json").read_text())
_meta17["item_concurrency"] = 1                # the recovery boot SERIALIZES the wave
(r17 / "run.json").write_text(json.dumps(_meta17))
call(action="wait", run_id="fx40-dyn-race", timeout=30)
_st17b = settle("fx40-dyn-race", {"done", "failed"}, timeout=120)
_started17 = started_indices_since(r17, _mark17, node="f")
_led17b = sorted(ledger_child_indices(r17, "f", since=_led17a))
_calls17 = fake_index_calls(r"GOAL-FX40 dyn([0-2]) ", 3, since=_lines17a)
check("K1 (RED when the bind stops carrying a dynamic marker into the exemption: the cutoff is "
      "REPLAY-ONLY — the two standing receipts alone reach the implicit majority — so the cancel "
      "may drop nothing at all) the serialised resume starts EXACTLY the marker leg 2, with one "
      "child on it and none on the replayed legs",
      _started17 == {2} and _led17b == [2]
      and all(_calls17[i] == (1 if i == 2 else 0) for i in range(3)),
      json.dumps({"starts": sorted(_started17), "ledger": _led17b, "invocations": _calls17}))
check("K2 the marker RE-DRIVES rather than cancels: item 2 commits done under a fresh state key "
      "with exactly one child, and no leg of this wave lands failed+cancelled",
      rec(r17, "f.2")["status"] == "done" and rec(r17, "f.2").get("output") is not None
      and rec(r17, "f.2").get("skey") != _skey17m
      and all(rec_opt(r17, f"f.{i}").get("error_class") != "cancelled" for i in range(3)),
      json.dumps({i: [rec_opt(r17, f"f.{i}").get(k) for k in ("status", "error_class")]
                  for i in range(3)}))
check("K3 the two standing receipts are byte-frozen across the racing resume (same skey, no "
      "second-attempt artifact) and the run converges done over three outputs, one downstream spawn",
      all(rec_sha(r17, f"f.{i}") == _sha17[i] and leg_bytes(r17, f"f.{i}") == _bytes17[i]
          and rec(r17, f"f.{i}").get("skey") == _skey17[i] for i in (0, 1))
      and _st17b.get("status") == "done" and rec(r17, "f")["status"] == "done"
      and len(_items(rec(r17, "f"))) == 3
      and sum(1 for ln in FAKELOG.read_text().splitlines() if " K-REPORT" in ln) == 1,
      json.dumps({"status": _st17b.get("status"),
                  "moved": {i: rec_sha(r17, f"f.{i}") != _sha17[i] for i in (0, 1)}}))

# ============ run 18: L — the crash face at width > 1 with INTERLEAVED done ===
# and live legs (est-sy342.159 FU-4): the field incident had width 9 with done
# and live legs alternating; V runs width 1. -------------------------------
def dyn_w3_nodes():
    return [{"id": "src", "type": "echo",
             "output": {"items": [{"q": f"dyn{i} DYNMARK{i}" + (f" QSLEEP {s}" if s else "")}
                                  for i, s in ((0, 0.1), (1, 10), (2, 0.2), (3, 0.6))]}},
            {"id": "f", "type": "agent", "after": ["src"], "goal": "GOAL-FX40 w3 base",
             "schema": SCHEMA,
             "fanout": {"items_from": "src.items", "goal": "GOAL-FX40 {q}",
                        "quorum_mode": "all"},
             "retry": {"transient": 0}},
            {"id": "report", "type": "agent", "after": ["f"], "goal": "OK L-REPORT"}]


os.environ.pop("WF_TEST_KILL_ITEM_AT_FINALIZE", None)
r18 = mk("fx40-dyn-w3", dyn_w3_nodes(), item_concurrency=3)
_p18a = boot("fx40-dyn-w3", want_proc=True, timeout=120,
             extra_env={"WF_TEST_KILL_ITEM_AT_FINALIZE": "3"})
_st18a = call(action="status", run_id="fx40-dyn-w3")
check("L0 crash #1 lands on the interleaved shape the field had: width 3, items 0 and 2 "
      "committed DONE, items 1 and 3 both at running markers (1 in flight when the runner died, "
      "3 killed at its own finalize)",
      _p18a.returncode is not None and _p18a.returncode < 0
      and [_legs18.get("status") for _legs18 in (rec_opt(r18, f"f.{i}") for i in range(4))]
      == ["done", "running", "done", "running"]
      and _st18a.get("status") == "interrupted",
      json.dumps({"legs": {i: rec_opt(r18, f"f.{i}").get("status") for i in range(4)}}))
_pid18 = rec(r18, "f.1").get("pid")          # the in-flight orphan: reap it so the resume
try:                                          # deterministically RE-DRIVES (not adopts)
    os.kill(_pid18, signal.SIGKILL)
except (OSError, TypeError):
    pass
_deadline18 = time.monotonic() + 10
while time.monotonic() < _deadline18 and Path(f"/proc/{_pid18}").exists():
    time.sleep(0.1)
_sha18 = {i: rec_sha(r18, f"f.{i}") for i in (0, 2)}
_bytes18 = {i: leg_bytes(r18, f"f.{i}") for i in (0, 2)}
_mark18 = n_events(r18)
_led18a = len(ledger_rows(r18))
_lines18a = len(FAKELOG.read_text().splitlines())
call(action="wait", run_id="fx40-dyn-w3", timeout=30)
_st18b = settle("fx40-dyn-w3", {"done", "failed"}, timeout=120)
_started18 = started_indices_since(r18, _mark18, node="f")
_led18b = ledger_child_indices(r18, "f", since=_led18a)
_calls18 = fake_index_calls(r"GOAL-FX40 dyn([0-3]) ", 4, since=_lines18a)
check("L2 (teeth: the interleaved indices themselves — a bind that mis-pairs index to record "
      "preserves the wrong legs) the resume starts EXACTLY {1,3} (both markers, the live one "
      "included), the done legs 0 and 2 keep every owned byte, and the run converges done "
      "over four outputs with nothing cancelled",
      _started18 == {1, 3} and sorted(_led18b) == [1, 3]
      and all(_calls18[i] == (1 if i in (1, 3) else 0) for i in range(4))
      and all(rec_sha(r18, f"f.{i}") == _sha18[i] and leg_bytes(r18, f"f.{i}") == _bytes18[i]
              and f"logs/f.{i}.a1.log" not in leg_bytes(r18, f"f.{i}") for i in (0, 2))
      and rec(r18, "f.1")["status"] == "done" and rec(r18, "f.3")["status"] == "done"
      and _st18b.get("status") == "done" and rec(r18, "f")["status"] == "done"
      and all(rec(r18, f"f.{i}").get("error_class") != "cancelled" for i in range(4))
      and sum(1 for ln in FAKELOG.read_text().splitlines() if " L-REPORT" in ln) == 1,
      json.dumps({"starts": sorted(_started18), "ledger": _led18b, "invocations": _calls18,
                  "moved": {i: rec_sha(r18, f"f.{i}") != _sha18[i] for i in (0, 2)}}))


# ============ run 19: M — the dispatch digest survives run_child's
# SCHEMA-CORRECTION re-drive (est-sy342.179, exact-head hold on #90) =========
# run_child recursed into itself for the schema-correction re-drive WITHOUT
# forwarding `idig`, so a dynamic over-cap leg whose first answer failed
# schema validation overwrote its own spawn marker with a `running` record
# that carried neither capture slot nor digest: the replay scan read it
# unbound and a replay-only cutoff would cancel it exactly as FU-A described.
# The fake answers schema-invalid on attempt 0 and HOLDS on the correction
# attempt (prompt carries the runner's schema note) until released, so the
# attempt-1 marker and the scan are read WHILE the leg is running.
# Mutation: drop `idig=idig` from the recursive run_child call and M0 reddens
# (the marker has no `idig`; the scan returns started=[]).
_M_ITEMS = [{"q": "dyn0 DYNMARK0", "blob": "CAP0-" + ("Z" * 24576)}]


def dyn_schema_nodes():
    return [{"id": "src", "type": "echo", "output": {"items": _M_ITEMS}},
            {"id": "f", "type": "agent", "after": ["src"], "goal": "GOAL-FX40 schema base",
             "schema": SCHEMA,
             "fanout": {"items_from": "src.items", "goal": "GOAL-FX40 {q}",
                        "quorum_mode": "all"},
             "retry": {"transient": 0}},
            {"id": "report", "type": "agent", "after": ["f"], "goal": "OK M-REPORT"}]


_M_MARK = HOME / "schema-hold-correction.mark"
_M_REL = HOME / "schema-hold-correction.release"
os.environ["FAKE_MODE"] = "schema_hold_correction"
os.environ.pop("FAKE_CREATE_FAIL_IF", None)
os.environ["FAKE_SCHEMA_HOLD_MARK"] = str(_M_MARK)
os.environ["FAKE_SCHEMA_HOLD_RELEASE"] = str(_M_REL)
os.environ["FAKE_SCHEMA_HOLD_MAX"] = "45"
r19 = mk("fx40-schema-correction", dyn_schema_nodes(), item_concurrency=1)
_proc19 = subprocess.Popen([sys.executable, str(BUILD / "wf.py"), "run", "fx40-schema-correction"],
                           env=dict(os.environ, HERMES_HOME=str(HOME),
                                    WF_ARGV_STABLE_ROOTS=str(HOME)),
                           stdout=subprocess.DEVNULL, stderr=subprocess.STDOUT)
_deadline19 = time.monotonic() + 40
while time.monotonic() < _deadline19 and not (_M_MARK.exists()
                                              and isinstance(rec_opt(r19, "f.0").get("pid"), int)
                                              and rec_opt(r19, "f.0").get("status") == "running"):
    time.sleep(0.05)
_marker19 = rec_opt(r19, "f.0")
_byid19 = {n["id"]: n for n in json.loads((r19 / "graph.json").read_text())["nodes"]}
_p19, _f19, _s19 = wfcommon.fan_item_replay_scan(r19, _byid19, _byid19["f"], items=_M_ITEMS)
check("M0 (RED when the correction re-drive drops the digest: the attempt-1 marker carries no "
      "`idig` and the over-cap leg reads unbound) the correction attempt's running marker keeps "
      "the dispatch digest (no capture artifact exists: the item is over the slot cap) and the "
      "disk-rebuilt scan binds it — preserved [], failed [], started [0]",
      _M_MARK.exists() and _marker19.get("status") == "running"
      and _marker19.get("idig") == wfcommon.item_dispatch_digest(_M_ITEMS[0])
      and not (r19 / "fanout-inputs" / "f.json").exists()
      and not _p19 and _f19 == [] and _s19 == ["0"],
      json.dumps({"mark": _M_MARK.exists(), "status": _marker19.get("status"),
                  "idig": _marker19.get("idig"),
                  "want": wfcommon.item_dispatch_digest(_M_ITEMS[0]),
                  "carrier": (r19 / "fanout-inputs" / "f.json").is_file(),
                  "preserved": sorted(_p19), "failed": _f19, "started": _s19}))
_M_REL.write_text("go\n")
try:
    _proc19.wait(timeout=90)
except subprocess.TimeoutExpired:
    _proc19.kill()
    _proc19.wait(timeout=10)
_st19 = settle("fx40-schema-correction", {"done", "failed"}, timeout=120)
check("M1 the released correction lands the leg done (the schema-corrected answer) and the run "
      "converges done over one output with one downstream spawn",
      _st19.get("status") == "done" and rec_opt(r19, "f.0").get("status") == "done"
      and (rec_opt(r19, "f.0").get("output") or {}).get("result") == "corrected"
      and rec_opt(r19, "f").get("status") == "done"
      and len(_items(rec_opt(r19, "f"))) == 1
      and sum(1 for ln in FAKELOG.read_text().splitlines() if " M-REPORT" in ln) == 1,
      json.dumps({"run": _st19.get("status"), "leg": rec_opt(r19, "f.0").get("status"),
                  "out": (rec_opt(r19, "f.0").get("output") or {}).get("result"),
                  "report": sum(1 for ln in FAKELOG.read_text().splitlines() if " M-REPORT" in ln)}))
os.environ.pop("FAKE_SCHEMA_HOLD_MARK", None)
os.environ.pop("FAKE_SCHEMA_HOLD_RELEASE", None)
os.environ.pop("FAKE_SCHEMA_HOLD_MAX", None)


# teardown: stop anything still live so no daemon outlives the file
for _rid in ("fx40-preserve", "fx40-rerun", "fx40-amend", "fx40-q4", "fx40-maj", "fx40-crash",
             "fx40-src-marker", "fx40-src-commit", "fx40-src-replay",
             "fx40-mix-replay-last", "fx40-mix-live-last", "fx40-dyn", "fx40-dotted",
             "fx40-o9-fan", "fx40-crash-wait", "fx40-dyn-crash", "fx40-dyn-drift",
             "fx40-dyn-caps", "fx40-dyn-race", "fx40-dyn-w3", "fx40-doc-cap",
             "fx40-caps-race", "fx40-caps-adopt", "fx40-schema-correction",
             "fx40-gateface-amend", "fx40-gateface-disk", "fx40-gateface-ok"):
    _st = call(action="status", run_id=_rid)
    if _st.get("status") in ("running", "pending", "interrupted"):
        call(action="stop", run_id=_rid)

print("ALL PASS" if ok else "FAILURES PRESENT")
sys.exit(0 if ok else 1)
