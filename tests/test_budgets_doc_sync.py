#!/usr/bin/env python3
"""The published shape-budget table must agree with the executable presets."""
from pathlib import Path
import re
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from wfcommon import SHAPE_PRESETS


class BudgetDocSync(unittest.TestCase):
    def test_no_shipped_doc_claims_an_unqualified_p95(self):
        # w3-02: the census is over SUCCESSFUL nodes, so "measured p95" without
        # that population is the false claim this test keeps out.
        for path in sorted((ROOT / "references").glob("*.md")) + [ROOT / "SKILL.md"]:
            self.assertNotIn("measured p95", path.read_text(encoding="utf-8"),
                             f"{path.name} claims an unqualified measured p95")

    def test_shape_table(self):
        text = (ROOT / "references" / "budgets.md").read_text(encoding="utf-8")
        header = "| shape | max_turns | timeout |"
        self.assertEqual(text.count(header), 1)
        rows = {}
        for line in text.split(header, 1)[1].strip().splitlines()[1:]:
            if not line.startswith("|"):
                break
            match = re.fullmatch(r"\|\s*([a-z_]+)\s*\|\s*(\d+)\s*\|\s*(\d+)\s*\|", line)
            if match is None:
                self.fail(f"malformed shape row: {line}")
            shape, turns, wall = match.groups()
            self.assertNotIn(shape, rows)
            rows[shape] = {"max_turns": int(turns), "timeout": int(wall)}
        self.assertEqual(rows, SHAPE_PRESETS)


if __name__ == "__main__":
    unittest.main(verbosity=2)
