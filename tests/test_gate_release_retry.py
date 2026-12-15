"""Tool release can recover the handoff without replacing a durable gate answer."""
import importlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import wf_test_isolation


class ReleaseRetry(unittest.TestCase):
    def setUp(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.dict(os.environ, {
            "HERMES_HOME": str(root), "WF_RUNS_ROOT": str(root / "runs"),
        }))
        self.door = importlib.import_module("__init__")
        wf_test_isolation.install(self.door)
        self.common = self.door._common
        self.enterContext(patch.object(self.common, "runner_lock_state", return_value=("free", {})))
        self.enterContext(patch.object(subprocess, "Popen", side_effect=AssertionError("real child")))
        self.live = self.enterContext(patch.object(self.door, "runner_alive", return_value=False))
        self.resume = self.enterContext(patch.object(self.door, "_respawn_runner"))
        self.run_dir = root / "runs" / "release-retry"
        (self.run_dir / "nodes").mkdir(parents=True)
        self.gate = {"id": "g", "type": "gate", "question": "What did you find?"}
        self.graph = {"name": "retry", "nodes": [self.gate]}
        (self.run_dir / "graph.json").write_text(json.dumps(self.graph))
        (self.run_dir / "run.json").write_text('{}')
        (self.run_dir / "events.jsonl").write_text('{"event":"run.started"}\n')
        self.receipt = self.run_dir / "gates/g.json"
        self.answer = "Free text, not an option: keep the café notes."

    def release(self, answer=None, **kw):
        return json.loads(self.door.handle({"action": "release", "run_id": self.run_dir.name,
                                            "gate_id": "g", "answer": self.answer if answer is None else answer,
                                            **kw}))

    def seed(self):
        self.assertEqual(self.door.run_state(self.run_dir)["status"], "held")
        first = self.release()
        self.assertTrue(first.get("ok"), first)
        self.assertTrue(first.get("auto_resumed"), first)
        self.resume.assert_called_once_with(self.run_dir)
        self.resume.reset_mock()
        self.assertEqual(json.loads(self.receipt.read_bytes())["answer"], self.answer)
        self.assertEqual(self.door.run_state(self.run_dir)["nodes"]["g"]["status"], "pending")
        return first, self.receipt.read_bytes(), self.receipt.stat().st_ino

    def assert_receipt_unchanged(self, saved):
        _, original, inode = saved
        self.assertEqual(self.receipt.read_bytes(), original)
        self.assertEqual(self.receipt.stat().st_ino, inode)

    def test_dead_runner_retries_same_answer(self):
        saved = self.seed()
        retry = self.release()
        self.assertTrue(retry.get("ok"), retry)
        self.assertIs(retry.get("already_answered"), True)
        self.assertEqual(retry.get("resume_mode"), "respawned")
        self.assertEqual(retry.get("at"), saved[0]["at"])
        self.resume.assert_called_once_with(self.run_dir)
        self.assert_receipt_unchanged(saved)

    def test_live_runner_does_not_respawn(self):
        saved = self.seed()
        self.live.return_value = True
        retry = self.release()
        self.assertTrue(retry.get("ok"), retry)
        self.assertIs(retry.get("already_answered"), True)
        self.assertEqual(retry.get("resume_mode"), "live")
        self.resume.assert_not_called()
        self.assert_receipt_unchanged(saved)

    def test_committed_or_conflicting_or_ui_duplicate_is_still_refused(self):
        saved = self.seed()
        refused = {"ok": False, "error": "gate already answered (current graph)"}
        self.assertEqual(self.release("Different answer"), refused)
        self.assertEqual(self.door._release_core(self.run_dir, "g", self.answer, ui=True), refused)
        for state in ("done", "skipped"):
            with self.subTest(state=state):
                (self.run_dir / "nodes/g.json").write_text(json.dumps({
                    "status": state, "efp": self.common.efp({"g": self.gate}, self.gate),
                    "fp_rule_version": self.common.FP_RULE_VERSION,
                }))
                self.assertEqual(self.release(), refused)
        self.resume.assert_not_called()
        self.assert_receipt_unchanged(saved)

    def test_stale_node_record_is_not_a_commit(self):
        saved = self.seed()
        (self.run_dir / "nodes/g.json").write_text(json.dumps({
            "status": "done", "efp": "0" * 64,
            "fp_rule_version": self.common.FP_RULE_VERSION,
        }))
        retry = self.release()
        self.assertTrue(retry.get("ok"), retry)
        self.assertIs(retry.get("already_answered"), True)
        self.resume.assert_called_once_with(self.run_dir)
        self.assert_receipt_unchanged(saved)

    def test_legacy_receipt_uses_the_existing_fingerprint_fallback(self):
        self.receipt.parent.mkdir()
        self.receipt.write_text(json.dumps({
            "answer": self.answer, "_def": self.common.def_hash(self.gate, rule=1),
        }))
        saved = None, self.receipt.read_bytes(), self.receipt.stat().st_ino
        retry = self.release()
        self.assertIs(retry.get("already_answered"), True, retry)
        self.assertEqual(retry.get("resume_mode"), "respawned")
        self.assertIsNone(retry.get("at"))
        self.resume.assert_called_once_with(self.run_dir)
        self.assert_receipt_unchanged(saved)

    def test_legacy_machine_answer_is_not_an_operator_retry(self):
        self.receipt.parent.mkdir()
        self.receipt.write_text(json.dumps({
            "answer": self.answer, "_def": self.common.efp({"g": self.gate}, self.gate),
            "fp_rule_version": self.common.FP_RULE_VERSION, "_machine": "auto_release",
        }))
        saved = None, self.receipt.read_bytes(), self.receipt.stat().st_ino
        self.assertEqual(self.release(), {"ok": False, "error": "gate already answered (current graph)"})
        self.resume.assert_not_called()
        self.assert_receipt_unchanged(saved)

    def test_stopped_and_revision_guards_still_refuse(self):
        saved = self.seed()
        self.assertEqual(self.release(graph_revision="before-current")["error"], "graph_revision_stale")
        (self.run_dir / "stop.request").touch()
        out = self.release()
        self.assertFalse(out["ok"])
        self.assertIn("stopped/stop pending", out["error"])
        self.resume.assert_not_called()
        self.assert_receipt_unchanged(saved)

    def test_terminal_handoff_is_not_reported_as_consumed(self):
        saved = self.seed()
        (self.run_dir / "runner_exit.json").write_text(json.dumps({
            "reason": "budget_exhausted", "at": "2026-10-25T00:00:02+00:00",
            "graph_fingerprint": self.common.graph_fingerprint(self.graph),
            "fp_rule_version": self.common.FP_RULE_VERSION,
        }))
        retry = self.release()
        self.assertTrue(retry.get("ok"), retry)
        self.assertIs(retry.get("already_answered"), True)
        self.assertEqual(retry.get("resume_mode"), "not_resumed")
        self.assertIn("commit was not observed", retry.get("hint", ""))
        self.resume.assert_not_called()
        self.assert_receipt_unchanged(saved)

    def test_post_write_failure_reports_effect_landed_and_retry_is_idempotent(self):
        # The gate answer is durable, then a LATER step of the same release raises.
        # The catch-all envelope must say effect=landed so the caller reconciles
        # with status/release instead of blindly repeating the write.
        with patch.object(self.door, "_resume_after_action",
                          side_effect=RuntimeError("post-write boom")):
            failed = self.release()
        self.assertEqual(failed.get("effect"), "landed", failed)
        self.assertIn("post-write boom", failed.get("error", ""))
        self.assertTrue(self.receipt.exists())
        first_bytes = self.receipt.read_bytes()
        first_inode = self.receipt.stat().st_ino
        self.assertEqual(json.loads(first_bytes)["answer"], self.answer)
        # A retry carrying the same answer observes the durable answer; it does
        # not rewrite the receipt and does not invite a second effect.
        retry = self.release()
        self.assertTrue(retry.get("ok"), retry)
        self.assertIs(retry.get("already_answered"), True)
        self.assertEqual(retry.get("at"), json.loads(first_bytes)["at"])
        self.assertEqual(self.receipt.read_bytes(), first_bytes)
        self.assertEqual(self.receipt.stat().st_ino, first_inode)
        self.resume.assert_called_once_with(self.run_dir)

    def test_pre_write_failure_reports_effect_none(self):
        with patch.object(self.door, "_release_core",
                          side_effect=RuntimeError("pre-write boom")):
            failed = self.release()
        self.assertEqual(failed.get("effect"), "none", failed)
        self.assertIn("pre-write boom", failed.get("error", ""))
        self.assertFalse(self.receipt.exists())

    def test_failed_durable_replace_reports_effect_unknown(self):
        # The write section was entered (the receipt temp file may exist) but the
        # atomic replace did not land: effect=unknown is the honest answer; only
        # "none" tells a caller a retry cannot duplicate a durable effect.
        with patch.object(self.door.os, "replace", side_effect=OSError("disk full")):
            failed = self.release()
        self.assertEqual(failed.get("effect"), "unknown", failed)
        self.assertFalse(self.receipt.exists())
        # once the storage is healthy, the same answer lands once
        retry = self.release()
        self.assertTrue(retry.get("ok"), retry)
        self.assertEqual(json.loads(self.receipt.read_bytes())["answer"], self.answer)


if __name__ == "__main__":
    unittest.main()
