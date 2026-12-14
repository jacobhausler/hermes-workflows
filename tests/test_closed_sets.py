#!/usr/bin/env python3
"""Closed vocabularies (w2-01, w1-19, w2-06).

Every literal producer must be a member of ONE declared table, and the tables
must be the only place the vocabulary is spelled. The producer scan is a pure
function over text so the mutation proof below can bite it without touching the
tree: change one `error_class` literal in memory and the same scan must refuse it.
"""
import re
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import wf                                        # noqa: E402
import wfcommon                                  # noqa: E402

BACKEND_MODULES = ("__init__.py", "wf.py", "wfcommon.py", "notice_spool.py",
                   "orphan_watch.py", "runner_watchdog.py", "outcome.py",
                   "wake_native.py", "park_watch.py", "cron_bridge.py",
                   "node_telemetry.py", "wfstart.py")

# error_class="x" / error_class: "x" / "error_class": "x" — the literal producer
# shapes. A class produced from a variable is out of scope BY DESIGN (the scan
# pins spellings, the behavioral suites pin the paths that compute one).
_PRODUCER = re.compile(r"""error_class["']?\s*[=:]\s*["']([a-z0-9_]+)["']""")


def producer_literals(text):
    """[(class, line_no)] for every literal error_class producer in `text`."""
    out = []
    for i, line in enumerate(text.splitlines(), 1):
        if line.lstrip().startswith("#"):
            continue
        for cls in _PRODUCER.findall(line):
            out.append((cls, i))
    return out


TABLES = ("RETRY_LAW", "RUN_LEVEL_ERROR_CLASSES", "WAKE_ERROR_CLASSES",
          "DOOR_ERROR_CLASSES")


def known_classes():
    out = set()
    for name in TABLES:
        table = getattr(wfcommon, name)
        out |= set(table)
    return out


def unregistered(text, known):
    return [(c, n) for c, n in producer_literals(text) if c not in known]


class RetryLaw(unittest.TestCase):
    def test_table_shape(self):
        self.assertEqual(len(wfcommon.RETRY_LAW), 46)
        for cls, rungs in wfcommon.RETRY_LAW.items():
            self.assertRegex(cls, r"^[a-z0-9_]+$")
            self.assertEqual(tuple(rungs), tuple(r for r in rungs
                                                 if r in wfcommon.RETRY_RUNGS))
            # no duplicate rung, and order follows RETRY_RUNGS
            self.assertEqual(list(rungs), sorted(rungs, key=wfcommon.RETRY_RUNGS.index))

    def test_error_classes_derives_from_the_table(self):
        self.assertEqual(set(wf.ERROR_CLASSES), set(wfcommon.RETRY_LAW))
        self.assertEqual(set(wf._RETRYABLE_CLASSES), set(wfcommon.TRANSIENT_RETRY_CLASSES))
        self.assertEqual(set(wf._BOUNDED_RETRY_CLASSES), set(wfcommon.BOUNDED_RETRY_CLASSES))

    def test_rung_membership_is_unchanged(self):
        # the pre-table law, restated: a class in neither tuple is terminal at
        # the ladder seam; transport sits in both on purpose.
        self.assertEqual(set(wfcommon.TRANSIENT_RETRY_CLASSES),
                         {"transport", "unknown", "session_create_failed", "not_sent"})
        self.assertEqual(set(wfcommon.BOUNDED_RETRY_CLASSES),
                         {"transport", "early_death", "cap_exhausted", "timeout",
                          "malformed_turn", "lease_busy"})
        self.assertEqual(wfcommon.retry_rungs("route_inexpressible"), ())
        self.assertEqual(wfcommon.retry_rungs("transport"),
                         ("transient", "bounded"))
        self.assertEqual(len(wfcommon.NEVER_RETRY_CLASSES), 37)

    def test_the_four_namespaces_are_pairwise_disjoint(self):
        # a spelling that lives in two vocabularies is a producer nobody can
        # classify by table alone.
        for i, a in enumerate(TABLES):
            for b in TABLES[i + 1:]:
                self.assertEqual(set(getattr(wfcommon, a)) & set(getattr(wfcommon, b)),
                                 set(), f"{a} and {b} overlap")

    def test_every_producer_literal_is_registered(self):
        known = known_classes()
        bad = []
        for name in BACKEND_MODULES:
            bad += [(name,) + row for row in
                    unregistered((ROOT / name).read_text(encoding="utf-8"), known)]
        self.assertEqual(bad, [], "unregistered error_class producer(s): %r" % (bad,))

    def test_the_scan_bites_on_a_mutated_literal(self):
        text = (ROOT / "wf.py").read_text(encoding="utf-8")
        known = known_classes()
        self.assertEqual(unregistered(text, known), [])
        mutated = text.replace('error_class="crashed"',
                               'error_class="crashed_typo"', 1)
        self.assertNotEqual(mutated, text)
        hits = unregistered(mutated, known)
        self.assertEqual([c for c, _ in hits], ["crashed_typo"])


class NodeStatusVocabulary(unittest.TestCase):
    def test_declared_sets(self):
        self.assertEqual(set(wfcommon.COMMITTED_STATUSES),
                         {"done", "partial", "failed", "skipped"})
        self.assertEqual(set(wfcommon.PENDING_RECORD_STATUSES),
                         {"running", "interrupted", "registered", "adopted"})
        self.assertEqual(wfcommon.NODE_STATUSES,
                         wfcommon.COMMITTED_STATUSES | wfcommon.PENDING_RECORD_STATUSES)

    def test_unknown_status_fails_closed(self):
        # an unknown spelling is never "committed" (a scheduler must not replay
        # it) and its disposition is the total UNKNOWN, never a success value.
        for bogus in ("finished", "Done", "", None, 7, ["done"]):
            self.assertFalse(wfcommon._is_committed_status(bogus))
            self.assertEqual(wfcommon.disposition_of(bogus), wfcommon.DISPOSITION_UNKNOWN)
        # every committed spelling still projects its historical disposition
        for st in wfcommon.COMMITTED_STATUSES:
            self.assertIn(wfcommon.disposition_of(st),
                          {"SUCCEEDED", "PARTIAL", "FAILED", "SKIPPED"})


class OnFailSet(unittest.TestCase):
    def test_accepted_set_is_the_printed_set(self):
        msg = wfcommon.validate_graph([{"id": "a", "type": "agent",
                                        "goal": "x", "on_fail": "ghost"}]) or ""
        for kw in wfcommon.OF_ALLOWED:
            self.assertIn(repr(kw), msg, "refusal text omits an accepted keyword: " + msg)
        self.assertIn("existing node id", msg)

    def test_both_keyword_arms_are_accepted(self):
        base = [{"id": "a", "type": "agent", "goal": "x"}]
        for kw in wfcommon.OF_ALLOWED:
            nodes = base + [{"id": "b", "type": "agent", "goal": "y",
                             "after": ["a"], "on_fail": kw}]
            self.assertIsNone(wfcommon.validate_graph(nodes), kw)


if __name__ == "__main__":
    unittest.main(verbosity=2)
