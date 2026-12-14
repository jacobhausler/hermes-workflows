"""Focused notice regressions: real disk records, fake delivery only."""
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import wf


class Notices(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.run_dir = Path(tmp.name) / "run1"
        self.run_dir.mkdir()
        self.graph = {"nodes": [{"id": "g", "type": "gate", "question": "Free text?"}]}
        (self.run_dir / "graph.json").write_text(json.dumps(self.graph))
        (self.run_dir / "run.json").write_text(json.dumps({"owner": {"session_id": "fixture"}}))
        self.spool = wf._notice_spool()

    def events(self, *events):
        (self.run_dir / "events.jsonl").write_text("\n".join(
            json.dumps({"event": e, "ts": "2026-01-01T00:00:00Z"}) for e in events) + "\n")

    def test_gate_hold_history_agrees_at_notify_and_fold(self):
        for close in ("run.done", "run.failed", "run.partial", "run.stopped", "run.blocked"):
            for follows in ("steer.queued", "run.resumed", "gate.released", "graph.reloaded"):
                with self.subTest(close=close, follows=follows):
                    self.events("run.started", "gate.held", close, follows)
                    with patch.object(wf, "_wake_deliver", return_value=None) as deliver:
                        wf.notify(self.run_dir, "gate.held", key=f"g:{close}:{follows}",
                                  node="g", graph=self.graph)
                    entry = {"event": "gate.held", "gate": "g", "text": "hold at offer",
                             "run_dir": str(self.run_dir)}
                    text = self.spool._fold_stale_mark(entry).get("text", "")
                    terminal = follows == "steer.queued"
                    self.assertEqual((deliver.call_count, "run_terminal_at_2026-01-01T00:00:00Z" in text),
                                     (0, True) if terminal else (1, False))

if __name__ == "__main__":
    unittest.main()
