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
and the rule itself is driven through both call shapes in
LeftAnchorAtTheRule (why: see that class).

Teeth, mutation by mutation (each reds its named legs, not the whole file):
  * [0-9a-f]{64} (case-sensitive) -> the uppercase/mixed admission legs;
  * {1,64}                        -> the 63-char refusal legs;
  * drop \\Z                       -> the trailing-newline refusals (call
    sites use .match, which left-anchors for the pattern but never
    right-anchors, so the right anchor must live in the pattern);
  * drop \\A                       -> ONLY the rule-level re.search leg of
    LeftAnchorAtTheRule. No consumer leg can witness it: both call sites
    use .match, which refuses left-padded input on the call's own
    start-anchor, so a removed \\A leaves every consumer leg green — the
    masking the est-sy342.28 followup names. The probe therefore drives the
    exact call-site flip (.match -> re.search): re.search is the one call
    shape that does not left-anchor on the pattern's behalf, making it the
    only honest witness of \\A. The leading-whitespace refusal runs through
    BOTH shapes so the pin and the masking are each stated by a passing
    assertion.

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
SHA_TRAILING_NL = DIGEST + "\n"                           # refused: \\A\\Z anchors
SHA_63 = DIGEST[:-1]                                      # refused: wrong length
SHA_LEADING_WS = " " + DIGEST                             # refused: left anchor,
                                                          # pinned at the rule level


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

    def test_leading_whitespace_is_refused(self):
        # Surface-level pin: the door refuses a left-padded digest. The \\A
        # witness itself lives in LeftAnchorAtTheRule — .match cannot carry
        # it there, see that class.
        errs = self._effect_errors(SHA_LEADING_WS)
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

    def test_leading_whitespace_is_refused(self):
        # Surface-level pin mirrored at the second consumer (the \\A witness
        # is in LeftAnchorAtTheRule).
        errs = self._ledger_errors(SHA_LEADING_WS)
        self.assertEqual(len(errs), 1)
        self.assertEqual(errs[0]["node"], "fan")
        self.assertEqual(errs[0]["field"], "fanout.ledger")
        self.assertIn("64-char hex digest", errs[0]["msg"])
        self.assertIn(repr(SHA_LEADING_WS), errs[0]["msg"])

    def test_63_chars_is_refused(self):
        errs = self._ledger_errors(SHA_63)
        self.assertEqual(len(errs), 1)
        self.assertEqual(errs[0]["field"], "fanout.ledger")
        self.assertIn("64-char hex digest", errs[0]["msg"])


class LeftAnchorAtTheRule(unittest.TestCase):
    """\\A is pinned on the PATTERN, not on the call sites' .match.

    Both consumers above reach _SHA_OK through .match, and .match
    left-anchors on the caller's behalf — it refuses left-padded input
    whether or not the pattern carries \\A, so every consumer leg stays
    green with the anchor deleted
    (test_match_shape_masks_a_removed_left_anchor below asserts exactly
    that). This class drives the shipped pattern through the flip the rule
    must survive, .match -> re.search: re.search starts anywhere in the
    string, so the only thing refusing a left-padded digest is \\A itself.
    Delete \\A from the pattern and
    test_search_shape_refuses_left_padding_witnessing_A reds — the file's
    only witness of the left anchor at the rule level.
    """

    def test_search_shape_admits_the_bare_digest(self):
        self.assertIsNotNone(wfcommon._SHA_OK.search(DIGEST))

    def test_search_shape_refuses_left_padding_witnessing_A(self):
        self.assertIsNone(wfcommon._SHA_OK.search(SHA_LEADING_WS))

    def test_search_shape_refuses_trailing_newline_witnessing_Z(self):
        # \\Z is absolute string end (no trailing-newline grace like $), so
        # the search shape refuses it too — the right anchor is witnessed
        # under both call shapes.
        self.assertIsNone(wfcommon._SHA_OK.search(SHA_TRAILING_NL))

    def test_search_shape_refuses_63_chars(self):
        self.assertIsNone(wfcommon._SHA_OK.search(SHA_63))

    def test_match_shape_masks_a_removed_left_anchor(self):
        # Names the masking so the search probe above reads as a choice, not
        # an accident: .match refuses the left pad here, and stayed green on
        # this exact assertion at a mutation head with \\A deleted from
        # _SHA_OK (est-sy342.28 mutation check — named in the PR receipt).
        self.assertIsNone(wfcommon._SHA_OK.match(SHA_LEADING_WS))


if __name__ == "__main__":
    unittest.main(verbosity=2)
