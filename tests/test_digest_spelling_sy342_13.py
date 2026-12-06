#!/usr/bin/env python3
"""est-sy342.13 — pin the ONE 64-hex digest spelling rule at both consumers.

The w2-090 law (wfcommon._SHA_OK, born in PR #789) is: exactly 64 hex chars,
case-INSENSITIVE, anchored at both ends. So an UPPERCASE digest is admitted and
a TRAILING NEWLINE is refused — no trailing-whitespace grace. Before this file
the rule was carried only by a comment above the definition; the suite's other
64-hex pins (test_mechanic_admission_gate_104, test_portable_32) never exercise
the door's validator or the admission ledger guard.

The chosen rule is the shipped one (keep the stricter half of the merge), so
this test adds no product change — it makes a cold reader able to SEE the rule
from a passing test. Both consumers of _SHA_OK are driven:
  * the effect/artifact-row shape check (node `effects`, via
    wfcommon.validate_graph_errors), and
  * the ledger artifact check (fanout.ledger rows, via
    wfcommon.admission_ledger_errors — shape laws run without a run dir).

Teeth: mutating _SHA_OK to [0-9a-f]{64} (case-sensitive), to {1,64}, or to a
re.search without anchors reds the matching case below, not the whole file.

Run (repo convention):
  env -u HERMES_WRITE_SAFE_ROOT -u HERMES_HOME -u WF_RUNS_ROOT -u PYTHONPATH \
      python3 tests/test_digest_spelling_sy342_13.py
"""
import hashlib
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import wfcommon  # noqa: E402

DIGEST = hashlib.sha256(b"sy342-13").hexdigest()          # canonical lowercase
SHA_UPPER = DIGEST.upper()                                # legal: uppercase admitted
SHA_MIXED = "".join(c.upper() if i % 3 else c for i, c in enumerate(DIGEST))
SHA_TRAILING_NL = DIGEST + "\n"                           # refused: \A\Z anchors
SHA_63 = DIGEST[:-1]                                      # refused: wrong length


def effects_node(sha):
    """Minimal agent node whose only defect-candidate is the effects row."""
    return {"id": "pub", "type": "agent", "goal": "publish the artifact",
            "effects": [{"file": "out/report.md", "sha256": sha}]}


def ledger_graph(sha):
    """seed -> fan; one ledger row carrying an artifact digest."""
    return {"name": "g-sy342-13", "nodes": [
        {"id": "seed", "type": "agent", "goal": "seed the input"},
        {"id": "fan", "type": "agent", "goal": "consume {item}", "after": ["seed"],
         "fanout": {"items": [{"key": "k0"}], "goal": "process {item}",
                    "ledger": [{"source": "seed.facts.0",
                                "artifact": {"file": "in/part0.bin", "sha256": sha}}]}},
    ]}


class DigestSpellingAtTheDoor(unittest.TestCase):
    """validate_graph_errors: effects-row sha256 admits any case, refuses grace."""

    def _effect_errors(self, sha):
        return [e for e in wfcommon.validate_graph_errors([effects_node(sha)])
                if e["field"] == "effects[0]"]

    def test_lowercase_and_uppercase_and_mixed_are_admitted(self):
        for sha in (DIGEST, SHA_UPPER, SHA_MIXED):
            with self.subTest(sha=sha[:12]):
                self.assertEqual(self._effect_errors(sha), [])

    def test_trailing_newline_is_refused(self):
        errs = self._effect_errors(SHA_TRAILING_NL)
        self.assertEqual([e["msg"] for e in errs],
                         ["effects[0] sha256 must be a 64-hex digest"])
        self.assertEqual(errs[0]["node"], "pub")

    def test_63_chars_is_refused(self):
        errs = self._effect_errors(SHA_63)
        self.assertEqual([e["msg"] for e in errs],
                         ["effects[0] sha256 must be a 64-hex digest"])


class DigestSpellingAtTheLedgerGuard(unittest.TestCase):
    """admission_ledger_errors: artifact sha256 obeys the same single law."""

    def _ledger_errors(self, sha):
        return wfcommon.admission_ledger_errors(ledger_graph(sha))

    def test_lowercase_and_uppercase_and_mixed_are_admitted(self):
        for sha in (DIGEST, SHA_UPPER, SHA_MIXED):
            with self.subTest(sha=sha[:12]):
                self.assertEqual(self._ledger_errors(sha), [])

    def test_trailing_newline_is_refused(self):
        errs = self._ledger_errors(SHA_TRAILING_NL)
        self.assertEqual(len(errs), 1)
        self.assertEqual(errs[0]["node"], "fan")
        self.assertEqual(errs[0]["field"], "fanout.ledger")
        self.assertIn("64-char hex digest", errs[0]["msg"])
        self.assertIn(repr(SHA_TRAILING_NL), errs[0]["msg"])

    def test_63_chars_is_refused(self):
        errs = self._ledger_errors(SHA_63)
        self.assertEqual(len(errs), 1)
        self.assertEqual(errs[0]["field"], "fanout.ledger")
        self.assertIn("64-char hex digest", errs[0]["msg"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
