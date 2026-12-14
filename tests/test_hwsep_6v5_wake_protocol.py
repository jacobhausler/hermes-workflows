"""Wake wire/dedupe regression: real disk records, fake delivery only."""
import hashlib
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import wf


class WakeProtocol(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.run_dir = Path(tmp.name) / "run1"
        self.run_dir.mkdir()
        self.graph = {"nodes": [{"id": "g", "type": "gate", "question": "Free text?"}]}
        (self.run_dir / "graph.json").write_text(json.dumps(self.graph))
        (self.run_dir / "run.json").write_text(json.dumps({"owner": {"session_id": "fixture"}}))

    def test_wake_v1_transition_bytes_and_preexisting_dedupe(self):
        event = "node.action_required"
        key = '{"node":"g","skey":"fixture","rev":2,"attempts":3}'
        disc = f"{event}|x:{key}"
        tid = hashlib.sha256(f"{self.run_dir.name}\0{event}\0{disc}".encode()).hexdigest()[:32]
        ledger = self.run_dir / "wake.jsonl"
        # A settled historical row predates the first-class fields. No resend.
        old = json.dumps({"schema": "wake-observe/v1", "id": tid, "delivered": True}) + "\n"
        ledger.write_text(old)
        with patch.object(wf, "_wake_deliver", return_value=None) as deliver:
            self.assertEqual(wf.notify(self.run_dir, event, key=key, node="g", graph=self.graph),
                             "delivered")
            deliver.assert_not_called()
            self.assertEqual(ledger.read_text(), old)
            next_key = key.replace('"rev":2', '"rev":3')
            wf.notify(self.run_dir, event, key=next_key, node="g", graph=self.graph)
            deliver.assert_called_once()
        row = json.loads(ledger.read_text().splitlines()[-1])
        self.assertEqual(row["schema"], "wake-observe/v2")
        self.assertEqual((row["skey"], row["rev"], row["attempts"]), ("fixture", 3, 3))
        self.assertTrue(row["text"].startswith("[runner-authored/v1] "), row["text"])
        self.assertIn(" transition=" + json.dumps(f"{event}|x:{next_key}"), row["text"])
        self.assertNotEqual(row["id"], tid)


if __name__ == "__main__":
    unittest.main()
