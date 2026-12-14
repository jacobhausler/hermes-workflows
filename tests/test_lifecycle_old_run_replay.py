#!/usr/bin/env python3
"""Lifecycle integration: a run directory written BEFORE this night still reads.

The T09/T11/T13 merges changed what the read model DERIVES (typed outcomes,
one stop scan, one gate-answer read, efp-bound markers) and what the writers
add (runner_exit.outcome, gates/<id>.machine.json, stop.request.consumed).
Backward compatibility is a law: an old run dir is history, never a re-derive
target, and no migration may run on a read.

This file pins the documented OFFLINE shapes (the bytes old code actually
wrote), not invented ones:

  * runner_exit.json with prose `reason` and NO `outcome` key — the typed
    vocabulary must classify it (or honestly abstain), never blank the run;
  * the field run shape `blocked by failed: <ids>` (colon) — reads failed,
    never `pending`/`interrupted`;
  * kill/<node>.json as `{node, at}` with no stamp — honored as before;
  * gates/<id>.json carrying a machine answer (`_machine: auto_release`) —
    readable at the historical operator path, never rewritten;
  * retry-window.json entry with no `base`/`generation` — proves no respawns
    for a window it cannot bound (est-sy342.122's documented 0-floor);
  * a stopped run with a trailing writer row after the verdict — still
    stopped (w2-15: only an execution boundary ends a stop).

Hermetic: isolated HOME/HERMES_HOME/TMPDIR, no children, no network.
"""
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
BUILD = HERE.parent
_SCRATCH = Path(os.environ.get("WF_TEST_HOME") or tempfile.mkdtemp(prefix="wf-oldrun-"))
os.environ["HERMES_HOME"] = str(_SCRATCH / "hermes")
os.environ["WF_RUNS_ROOT"] = str(_SCRATCH / "hermes" / "workflows")
sys.path.insert(0, str(BUILD))

import wf  # noqa: E402
import wfcommon  # noqa: E402


def _run_dir(root, name="20261201-000000-legacy"):
    run = Path(root) / name
    (run / "nodes").mkdir(parents=True)
    (run / "gates").mkdir()
    (run / "kill").mkdir()
    return run


def _graph():
    return {"name": "legacy", "nodes": [
        {"id": "n1", "type": "agent", "goal": "g"},
        {"id": "gate", "type": "gate", "question": "Q?",
         "options": ["default"], "hold_timeout": 60, "default_option": "default"},
    ]}


def _legacy_exit(run, reason):
    """The pre-T09 record: prose only, no typed `outcome`, no outcome.py."""
    graph = json.loads((run / "graph.json").read_text())
    (run / "runner_exit.json").write_text(json.dumps({
        "reason": reason, "at": "2026-12-01T00:00:00+00:00",
        "graph_fingerprint": wfcommon.graph_fingerprint(graph),
        "fp_rule_version": wfcommon.FP_RULE_VERSION}))


class LegacyRunReads(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="wf-oldrun-")
        self.addCleanup(self.tmp.cleanup)
        self.run = _run_dir(self.tmp.name)
        (self.run / "graph.json").write_text(json.dumps(_graph()))
        wfcommon.append_event(self.run, "run.started")

    def test_legacy_done_record_reads_done_with_a_derived_outcome(self):
        _legacy_exit(self.run, "done")
        view = wfcommon.run_state(self.run, telemetry=False)
        self.assertEqual(view["status"], "done")
        # Derived from the prose by the ONE vocabulary: additive, not a claim
        # that the old runner wrote a typed record.
        self.assertEqual(view.get("outcome"), "done")
        self.assertNotIn("unproven", view)

    def test_legacy_colon_blocked_record_reads_failed(self):
        # The field shape: 'blocked by failed: fix_1,fix_2' (colon, not space).
        _legacy_exit(self.run, "blocked by failed: n1")
        view = wfcommon.run_state(self.run, telemetry=False)
        self.assertEqual(view["status"], "failed")
        self.assertEqual(view.get("outcome"), "failed")
        # No door remediation follows a read: nothing on disk changed.
        self.assertFalse((self.run / "interventions").exists())

    def test_legacy_kill_marker_is_still_honored(self):
        # A solo-node graph so the status answers for n1 alone (an unanswered
        # gate would read 'held' and mask the point).
        (self.run / "graph.json").write_text(json.dumps(
            {"name": "legacy", "nodes": [{"id": "n1", "type": "agent", "goal": "g"}]}))
        (self.run / "kill" / "n1.json").write_text(json.dumps(
            {"node": "n1", "at": "2026-12-01T00:00:00+00:00"}))
        self.assertTrue(wf._lane_killed(self.run, "n1"))
        run_state = wfcommon.run_state(self.run, telemetry=False)
        self.assertEqual(run_state["status"], "interrupted")   # unfinished work, no runner

    def test_historical_machine_answer_reads_at_the_old_path(self):
        graph = _graph()
        byid = {n["id"]: n for n in graph["nodes"]}
        gate = byid["gate"]
        (self.run / "gates" / "gate.json").write_text(json.dumps(
            {"answer": "default", "_machine": "auto_release",
             "_def": wfcommon.efp(byid, gate),
             "fp_rule_version": wfcommon.FP_RULE_VERSION}))
        ans = wfcommon.gate_answer_valid(self.run, gate, byid)
        self.assertEqual((ans or {}).get("answer"), "default")
        # Reading never moves the historical answer into the machine slot.
        self.assertFalse((self.run / "gates" / "gate.machine.json").exists())
        # An ANSWERED but uncommitted gate is unfinished work, not a hold and
        # not a terminal close: the read model has no live runner to advance it.
        self.assertEqual(wfcommon.run_state(self.run, telemetry=False).get("status"),
                         "interrupted")

    def test_legacy_retry_window_proves_no_respawns(self):
        entry = {"at": "2026-12-01T00:00:00+00:00", "attempts": 2,
                 "error_class": "transport"}      # no `base`, no `generation`
        (self.run / "retry-window.json").write_text(json.dumps({"n1": [entry]}))
        self.assertEqual(wf._window_proven_respawns(self.run, "n1", 0, entry), 0)
        view = wfcommon.run_state(self.run, telemetry=False)
        self.assertIn(view["status"], ("interrupted", "held", "running"))

    def test_stop_verdict_survives_a_trailing_writer(self):
        _legacy_exit(self.run, "stopped")
        wfcommon.append_event(self.run, "run.stopped")
        wfcommon.append_event(self.run, "steer.queued", node="n1")
        view = wfcommon.run_state(self.run, telemetry=False)
        self.assertEqual(view["status"], "stopped")
        self.assertEqual(view.get("outcome"), "stopped")


if __name__ == "__main__":
    unittest.main(verbosity=2)
