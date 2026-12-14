#!/usr/bin/env python3
"""Pin the distinction between a committed node and a spawn/retirement marker."""
import ast
import json
from pathlib import Path
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import wfcommon as W


class RecordVocabulary(unittest.TestCase):
    def test_literal_marker_writers_are_classified(self):
        # Limit the source check to the actual record producers. A status in a
        # runner event or a jobs/<id>.json harvest is a different vocabulary.
        runner = ast.parse((ROOT / "wf.py").read_text())
        common = ast.parse((ROOT / "wfcommon.py").read_text())
        writers = {n.name: n for tree in (runner, common) for n in tree.body
                   if isinstance(n, ast.FunctionDef)}
        for name in ("write_spawn_record", "_adopt_child", "node_rec", "register_job"):
            values = []
            for n in ast.walk(writers[name]):
                if isinstance(n, ast.Dict):
                    values.extend(v for k, v in zip(n.keys, n.values)
                                  if isinstance(k, ast.Constant) and k.value == "status")
                elif isinstance(n, ast.Assign) and any(
                    isinstance(t, ast.Subscript) and isinstance(t.slice, ast.Constant)
                    and t.slice.value == "status" for t in n.targets
                ):
                    values.append(n.value)
            # _adopt_child also returns result rows; require every literal
            # status to have a classification, not every status to be pending.
            statuses = {v.value for v in values if isinstance(v, ast.Constant)
                        and isinstance(v.value, str)}
            with self.subTest(writer=name):
                self.assertTrue(statuses)
                self.assertLessEqual(statuses, W.NODE_STATUSES)
        self.assertFalse(W.COMMITTED_STATUSES & W.PENDING_RECORD_STATUSES)

    def test_reader_keeps_historical_and_uncommitted_semantics(self):
        node = {"id": "a", "type": "agent", "goal": "report"}
        byid = {"a": node}
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            record = root / "nodes/a.json"
            record.parent.mkdir()
            for raw, projected, disposition in (
                ("done", "done", "SUCCEEDED"), ("partial", "partial", "PARTIAL"),
                ("failed", "failed", "FAILED"), ("skipped", "skipped", "SKIPPED"),
                ("running", "pending", "UNKNOWN"), ("adopted", "pending", "UNKNOWN"),
                ("interrupted", "pending", "UNKNOWN"), ("registered", "pending", "UNKNOWN"),
                ("future-status", "pending", "UNKNOWN"), ({"bad": "type"}, "pending", "UNKNOWN"),
            ):
                with self.subTest(raw=raw):
                    rec = {"status": raw, "efp": W.efp(byid, node),
                           "fp_rule_version": W.FP_RULE_VERSION}
                    record.write_text(json.dumps(rec))
                    self.assertEqual(W.node_rec(root, node, byid), (projected, rec))
                    self.assertEqual(W.disposition_of(projected), disposition)
            rec = {"status": "done", "def_hash": W.def_hash(node, rule=W.FP_RULE_LEGACY)}
            record.write_text(json.dumps(rec))
            self.assertEqual(W.node_rec(root, node, byid), ("done", rec))
            rec["def_hash"] = "stale"
            record.write_text(json.dumps(rec))
            self.assertEqual(W.node_rec(root, node, byid), ("pending", rec))
            rec = {"status": "failed", "error_class": "cancelled", "efp": W.efp(byid, node)}
            record.write_text(json.dumps(rec))
            self.assertEqual(W.node_rec(root, node, byid), ("pending", rec))


if __name__ == "__main__":
    unittest.main(verbosity=2)
