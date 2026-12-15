#!/usr/bin/env python3
"""T09 w1-12 / w2-15 — ONE run-verdict vocabulary, one writer, historical reads.

The defect this pins: a run's terminal verdict was free prose (`reason`) decoded
three ways (runner `_terminal_status`, read model `run_state`, desktop), the two
in-tree decoders already disagreed ("graph stuck" closed failed, read
interrupted — and `wait` re-drove it), and the read model took the run's status
from the LAST events.jsonl line while post-terminal writers (steer.queued,
graph.amended, watchdog rows) keep appending.

Pinned here:
  (1) the vocabulary table: every reason the runner/door can write maps to ONE
      typed outcome, and prose the vocabulary does not know stays untyped
      (honest absence, never a guess);
  (2) the ONE writer stamps `outcome` on the record it writes, and the reader
      reads it — writer and reader agree for every row (the drift the three
      decoders allowed cannot come back without this failing);
  (3) HISTORICAL records (no `outcome` key, written before this change) read
      exactly like stamped ones — every run already on disk keeps its verdict;
  (4) a stop survives the writers that trail it, an amend makes the stop's
      record HISTORICAL (the typed outcome is still reported, named `unproven`),
      a real resume boundary ends the stop, and `wait` does not respawn a
      stopped run (the w2-15 red witness).
  (5) the refusal boot ("blocked: ...") stays resumable — it is the
      `interrupted` class, not a crash.

Run hermetically: HOME/HERMES_HOME/TMPDIR isolated, no children, no network.
"""
import json
import os
import shutil
import sys
import tempfile
import unittest
from unittest import mock
from pathlib import Path

HERE = Path(__file__).resolve().parent
BUILD = HERE.parent
_SCRATCH = Path(os.environ.get("WF_TEST_HOME") or tempfile.mkdtemp(prefix="wf-verdict-"))
os.environ["HERMES_HOME"] = str(_SCRATCH / "hermes")
os.environ["WF_RUNS_ROOT"] = str(_SCRATCH / "hermes" / "workflows")
sys.path.insert(0, str(BUILD))

import wf  # noqa: E402
import wfcommon  # noqa: E402


ROWS = [
    ("done", "done", "done"),
    ("stopped", "stopped", "stopped"),
    ("budget_exhausted", "partial", "partial"),
    ("blocked by failed n", "failed", "failed"),
    ("blocked by failed: nid", "failed", "failed"),   # legacy colon shape (field runs)
    ("aborted by stop", "failed", "failed"),
    ("graph stuck", "failed", "failed"),                 # the w1-12 divergence
    ("crashed: RuntimeError: boom", "crashed", "failed"),
    ("interrupted: runner killed", "interrupted", "interrupted"),
    ("interrupted: silent runner death", "interrupted", "interrupted"),
    ("terminated: SIGTERM (external: x)", "interrupted", "interrupted"),
    ("crashed (no exit record)", None, "interrupted"),       # inference, not a verdict
    ("blocked: lane wreckage — bank first", "interrupted", "interrupted"),
    ("blocked by skip_unvalidated: a,b", None, "failed"),   # prose arm keeps its rows
    ("held at g", None, "interrupted"),                     # not an exit at all
]


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="wf-verdict-")
        self.addCleanup(self.tmp.cleanup)
        self.run_dir = Path(self.tmp.name) / "20260101-000000-vocab"
        (self.run_dir / "nodes").mkdir(parents=True)
        self.graph = {"name": "vocab", "nodes": [{"id": "n", "type": "agent", "goal": "g"}]}
        (self.run_dir / "graph.json").write_text(json.dumps(self.graph))

    def read(self):
        return wfcommon.run_state(self.run_dir, telemetry=False, lock_state=("free", {}))

    def event(self, name, **kw):
        wfcommon.append_event(self.run_dir, name, **kw)

    def exit(self, reason):
        with mock.patch.object(wf, "_EXIT_WRITTEN", [False]):
            wf.write_runner_exit(self.run_dir, reason, graph=self.graph)
        return json.loads((self.run_dir / "runner_exit.json").read_text())



class VocabularyTable(unittest.TestCase):
    def test_every_known_reason_has_one_typed_outcome(self):
        for reason, outcome, _status in ROWS:
            with self.subTest(reason=reason):
                self.assertEqual(wfcommon.verdict_outcome(reason), outcome)

    def test_unknown_prose_is_untyped_not_guessed(self):
        for prose in ("", "held at gate", "blocked by effect receipt x,y", None):
            with self.subTest(prose=prose):
                self.assertIsNone(wfcommon.verdict_outcome(prose))

    def test_runner_postmortem_status_is_the_terminal_subset(self):
        # wf._terminal_status feeds the on_exit postmortem; it is a projection of
        # the ONE vocabulary, not a second decoder.
        for reason, outcome, _status in ROWS:
            want = outcome if outcome in ("done", "stopped", "failed", "crashed") else None
            with self.subTest(reason=reason):
                self.assertEqual(wf._terminal_status(reason), want)


class WriterAndReader(Base):
    def test_writer_stamps_the_outcome_and_the_reader_reads_it(self):
        for reason, outcome, status in ROWS:
            with self.subTest(reason=reason):
                self.event("run.started")
                rec = self.exit(reason)
                if outcome is None:
                    self.assertNotIn("outcome", rec)     # honest absence on the record
                else:
                    self.assertEqual(rec.get("outcome"), outcome)
                self.assertIn("graph_fingerprint", rec)  # bound to the graph it ran
                view = self.read()
                self.assertEqual(view["status"], status, view.get("runner_exit"))
                self.assertEqual(view.get("outcome"), wfcommon.verdict_outcome(reason))

    def test_historical_record_without_outcome_reads_identically(self):
        # A pre-change record: prose only. Every reader must classify it the
        # same way it classifies a stamped one — old runs keep their verdicts.
        for reason, outcome, status in ROWS:
            with self.subTest(reason=reason):
                (self.run_dir / "events.jsonl").unlink(missing_ok=True)
                old = {"reason": reason, "at": "2026-11-01T00:00:00+00:00",
                       "graph_fingerprint": wfcommon.graph_fingerprint(self.graph),
                       "fp_rule_version": wfcommon.FP_RULE_VERSION}
                (self.run_dir / "runner_exit.json").write_text(json.dumps(old))
                self.event("run.started")
                view = self.read()
                self.assertEqual(view["status"], status, (reason, view.get("runner_exit")))
                self.assertEqual(view.get("outcome"), outcome, reason)

    def test_reaper_receipt_is_the_one_typed_shape(self):
        rec = wfcommon.runner_exit_record("interrupted: silent runner death", self.graph,
                                          error_class="crashed", prev_pid=1,
                                          observed_reason="crashed (no exit record)")
        self.assertEqual(rec["outcome"], "interrupted")
        self.assertEqual(rec["error_class"], "crashed")
        # A silent death is a run whose runner pid is gone: the pid file exists,
        # the process does not (the shape the door reaper is called on).
        import subprocess
        dead = subprocess.Popen(["true"]); dead.wait()
        (self.run_dir / "wf.pid").write_text(str(dead.pid))
        self.event("run.started")
        self.assertTrue(wfcommon.write_runner_exit_record(self.run_dir, rec))
        view = self.read()
        self.assertEqual((view["status"], view.get("outcome")), ("interrupted", "interrupted"))
        self.assertTrue(view.get("unproven"))     # inferred death: named, not presented as proof


class StopDurability(Base):
    def test_stop_survives_trailing_writers_then_amends_then_resumes(self):
        self.event("run.started")
        self.event("run.stopped")
        self.exit("stopped")
        view = self.read()
        self.assertEqual((view["status"], view.get("outcome")), ("stopped", "stopped"))
        self.assertFalse(view.get("unproven"))    # record-backed: proven

        # Trailing writers do not resume a run (the w2-15 red: last-line parity).
        for _ in range(20):
            self.event("steer.queued")
        self.assertEqual(self.read()["status"], "stopped")

        # An amend re-fingerprints the graph: the record is historical now. The
        # typed outcome is still reported, and named as unproven evidence.
        self.graph["nodes"][0]["goal"] = "amended"
        (self.run_dir / "graph.json").write_text(json.dumps(self.graph))
        self.event("graph.amended")
        view = self.read()
        self.assertEqual((view["status"], view.get("outcome")), ("stopped", "stopped"))
        self.assertTrue(view.get("unproven"))
        self.assertEqual(view["runner_exit"]["reason"], "stale")
        self.assertEqual(view["runner_exit"]["previous_outcome"], "stopped")

        # A real execution boundary ends the stop's authority.
        self.event("run.resumed")
        self.assertEqual(self.read()["status"], "interrupted")

    def test_redrive_boundary_ends_the_stop(self):
        self.event("run.started")
        self.event("run.stopped")
        self.exit("stopped")
        (self.run_dir / "runner_exit.json").unlink()   # act_redrive drops the record
        self.event("run.redriven")
        self.assertEqual(self.read()["status"], "interrupted")

    def test_wait_does_not_respawn_a_stopped_run(self):
        import importlib.util
        self.event("run.started")
        self.event("run.stopped")
        self.exit("stopped")
        self.event("graph.amended")
        view = self.read()
        spec = importlib.util.spec_from_file_location("wfv_door", BUILD / "__init__.py")
        door = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(door)
        with mock.patch.object(door, "_resolve_read_run", return_value=(self.run_dir, view, None)), \
                mock.patch.object(door, "run_state", return_value=view), \
                mock.patch.object(door, "_respawn_runner") as respawn, \
                mock.patch.object(door, "act_status", return_value=view):
            door.act_wait({"run_id": self.run_dir.name, "timeout": 0})
        self.assertEqual(respawn.call_count, 0)


if __name__ == "__main__":
    unittest.main(verbosity=2)
