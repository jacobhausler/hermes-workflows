"""est-sy342.34 — shared harness for the create-storm law cases (est-qz107).

FIELD INCIDENT (live v2.3.1, 2026-12-06 14:06Z-14:14Z): a 5-item fan at
item_concurrency 2 dead-lettered 4 of 5 items to session_create_failed, one
item every ~34 s, each dying at attempts=1 under a node that carried
retry {transient: 2}; neighbours' runs lost creates in the same window; and
`status seats:true` 90 s after seven create failures across three runs still
read door {signal: green}. The trigger (row comment 14:16Z): three or more
creates arriving inside ~30 s while each takes 15-40 s under one lock — and
the fan's INSTANT REFILL supplies the next arrival.

WHY THIS HARNESS IS SHARED (est-qz107). The laws below were pinned by a single
422-line case, and one case is one indivisible unit of both risk and balance:
est-3p1ax measured its wall at 157-158 s on CI runners, 182 s under 2x CPU
oversubscription and 200 s at 3x (8 and 6 reps, 2026-12-08) — 66% of the
suite's 240 s per-file hang deadline and 40% of a 402 s lane. A case that fat
reds a green suite the moment a runner is 50% slower (the est-jggzt/#592
failure mode the deadline comment already documents) and starves its seven
lane-mates at the drain. Splitting along the law-seams this docstring already
named gives three ~54 s cases: each its own deadline unit, each a weight the
splitter can actually move.

THE LAWS, and the case that now pins each:

  (0) ESTIMATOR LEDGER FIXTURES — admission_broker_estimate/admission_broker_view read create_failed
      rows as designed;      tests/test_fan_create_retry_scf34.py
  (1) SAME-ITEM RETRY — a fan item whose child exits session_create_failed is
      re-driven by the node's transient ladder (a stubbed create that fails
      twice then succeeds turns the item DONE at attempts=3; the retry events
      and attempts_log carry the class verbatim);
  (1b) LEDGER SHAPE — the deaths and the surviving answer stamp create_failed
      / accepted rows end to end;   tests/test_fan_create_retry_scf34.py
  (2) REFILL HOLD — a create death sets the RUN's backoff deadline, and the
      ONE gate point starts no new spawn of this run inside it: the QUEUED
      items (index >= item_concurrency) park at door.park
      signal=create_hold;   tests/test_fan_refill_hold_scf34.py
  (2b) the hold fires at the verdict seam, so it paces refills even when the
      author opted the item out of the ladder (retry.transient=0);
      tests/test_fan_refill_hold_scf34.py
  (3) NON-GREEN ADMISSION ON CREATE FAILURES — a ledger fixture holding two
      create failures reads amber through admission_broker_view AND pauses the next
      spawn's gate (door.park signal=amber) before the create even starts;
      tests/test_fan_storm_recovery_scf34.py
  (4) BOUNDED RECOVERY — the arm is a lapse, not a latch: a run that ended
      storm-held is re-driveable and completes once its rows age out;
      tests/test_fan_storm_recovery_scf34.py

IMPORT ORDER IS THE LAW: wf/wfcommon read HERMES_HOME and WF_RUNS_ROOT at
import time, so a case pins its own home BEFORE importing this module (the
#71 shape — WF_RUNS_ROOT alone is not a sandbox). Each case names a distinct
home, so two cases of this family cannot poison each other's door ledger in
either order, in any lane.

Run each case on its own: cd tests && python3 test_fan_<name>.py
"""
import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
BUILD = HERE.parent
FAKE = str(HERE / "fake")

if str(BUILD) not in sys.path:
    sys.path.insert(0, str(BUILD))
import wf                # noqa: E402  (after the caller's home pin)
import wfcommon          # noqa: E402

SCHEMA = {"type": "object", "properties": {"result": {"type": "string"}},
          "required": ["result"]}


def row(ts, outcome):
    """One door-ledger row, as the pure estimator fixtures write them."""
    return json.dumps({"ts": ts, "runner": "fixture", "outcome": outcome})


class Harness:
    """One case's sandbox, rooted at the home the case pinned before import."""

    def __init__(self, home):
        self.home = Path(home)
        self.runs = self.home / "workflows"
        self.ok = True

    # ---- reporting ------------------------------------------------------
    def check(self, label, cond, detail=""):
        print(("PASS " if cond else "FAIL ") + label
              + ("" if cond or not detail else f"  {detail}"), flush=True)
        self.ok = self.ok and bool(cond)

    def finish(self):
        print(f"TOTAL {'PASS' if self.ok else 'FAIL'}")
        raise SystemExit(0 if self.ok else 1)

    # ---- sandbox --------------------------------------------------------
    def fresh(self):
        """Wipe and rebuild this case's home — the preamble the monolith ran
        once before its live legs."""
        shutil.rmtree(self.home, ignore_errors=True)
        self.home.mkdir(parents=True)
        self.runs.mkdir()
        (self.home / "fake.log").write_text("")

    # ---- run fixtures ---------------------------------------------------
    def mk(self, run_id, nodes, **meta):
        r = self.runs / run_id
        shutil.rmtree(r, ignore_errors=True)
        (r / "nodes").mkdir(parents=True)
        (r / "gates").mkdir()
        (r / "graph.json").write_text(json.dumps({"name": run_id, "nodes": nodes}))
        m = {"hermes_bin": FAKE, "concurrency": 4, "node_timeout": 60}
        m.update(meta)
        (r / "run.json").write_text(json.dumps(m))
        return r

    def wf_run(self, run_id, extra_env=None, timeout=180):
        # A drive bound can only be sized from a number that outlives it, so
        # the measurement knobs stay: SCF34_DRIVE_TIMEOUT loosens every bound
        # for a measurement pass, SCF34_TIMING=1 prints what each drive cost
        # (est-3p1ax used them to find the 158 s monolith and the +40 s boot
        # wait that was eating a leg's premise).
        timeout = int(os.environ.get("SCF34_DRIVE_TIMEOUT") or timeout)
        env = dict(os.environ, HERMES_HOME=str(self.home),
                   WF_RUNS_ROOT=str(self.runs),
                   FAKE_LOG=str(self.home / "fake.log"), **(extra_env or {}))
        _t0 = time.time()
        try:
            _o = subprocess.run([sys.executable, str(BUILD / "wf.py"), "run", run_id],
                                env=env, capture_output=True, text=True,
                                timeout=timeout).stdout.strip()
        except subprocess.TimeoutExpired as e:
            _out = e.stdout
            if isinstance(_out, bytes):
                _out = _out.decode("utf-8", errors="replace")
            return (_out or "").strip() + f"\nLEG_TIMEOUT after {time.time() - _t0:.0f}s"
        if os.environ.get("SCF34_TIMING"):
            print(f"DRIVE {run_id} wall={time.time() - _t0:.1f}s bound={timeout}s")
        return _o

    # ---- reads ----------------------------------------------------------
    def rec_of(self, r, nid):
        return json.loads((r / "nodes" / f"{nid}.json").read_text())

    def spawns_of(self, run_id):
        return len(list((self.runs / run_id / "logs").glob("*.log")))

    def events(self, r):
        try:
            return [json.loads(ln) for ln in (r / "events.jsonl").read_text().splitlines()]
        except FileNotFoundError:
            return []

    def door_rows(self, seats_dir, run_id):
        p = Path(seats_dir) / wfcommon.ADMISSION_BROKER_FILE_NAME
        if not p.exists():
            return []
        return [r0 for r0 in (json.loads(ln) for ln in p.read_text().splitlines())
                if r0.get("runner") == run_id]
