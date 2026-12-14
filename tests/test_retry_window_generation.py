#!/usr/bin/env python3
"""T09 w3-08 — the retry-window ledger names the generation that spent it.

`retry-window.json` is persisted across boots ("one file two ends"), so before
this change a resumed boot could not tell its own spend from a predecessor's:
`base`, `park_pending` and the pre-billed `imminent` raise are three
reconcilers that exist to un-mix them after the fact. Every save now stamps the
writing process's identity in the currency the admission lease already uses
(pid + kernel boottime), and the ONE place that needed the answer asks it:
the spawn-log floor proves spawns about the CURRENT window only, so a
predecessor generation's respawns are never billed to this window's ladder.

What the stamp deliberately does NOT change (documented divergence from the
ledger's "delete base/park_pending/imminent" sketch): the persisted attempt
count stays the LIFETIME bound across every seam. est-9qhpf's spent-cap refusal
is the product's safety against a crash-loop re-earning grants it never earned,
and tests/test_lifetime_bound_redrive_9qhpf.py pins it; voiding a foreign
generation's count here would hand every redrive a fresh ladder. The P40
generation reset stays where it is (the watchdog's respawn route zeroes the
ledger at ITS boundary). Deleting the three reconcilers outright is a separate
proof this node did not earn, so they remain the within-generation path.

Run hermetically: HOME/HERMES_HOME/TMPDIR isolated, no children, no network.
"""
import json
import os
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
BUILD = HERE.parent
_SCRATCH = Path(os.environ.get("WF_TEST_HOME") or tempfile.mkdtemp(prefix="wf-window-"))
os.environ["HERMES_HOME"] = str(_SCRATCH / "hermes")
os.environ["WF_RUNS_ROOT"] = str(_SCRATCH / "hermes" / "workflows")
sys.path.insert(0, str(BUILD))

import wf  # noqa: E402

ME = 4242          # the boottime every "this process" read answers
THEM = 1111        # a predecessor generation


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="wf-window-")
        self.addCleanup(self.tmp.cleanup)
        self.run_dir = Path(self.tmp.name)
        self.path = self.run_dir / wf.RETRY_WINDOW_FILE

    def entry(self, **kw):
        base = {"attempts": 1, "deadline": 0.0, "log": []}
        base.update(kw)
        self.path.write_text(json.dumps({"n": base}))
        return base


class Stamp(Base):
    def test_save_stamps_the_writer_generation(self):
        with mock.patch.object(wf, "_proc_boottime", return_value=ME):
            wf._retry_window_save(self.run_dir, "n", 1.0, 1)
        saved = json.loads(self.path.read_text())["n"]
        self.assertEqual(saved["generation"], {"pid": os.getpid(), "boottime": ME})
        with mock.patch.object(wf, "_proc_boottime", return_value=ME):
            self.assertFalse(wf._window_foreign(saved))

    def test_unverified_identity_is_legacy_not_foreign(self):
        with mock.patch.object(wf, "_proc_boottime", return_value=None):
            wf._retry_window_save(self.run_dir, "n", 1.0, 1)
        saved = json.loads(self.path.read_text())["n"]
        self.assertNotIn("generation", saved)          # no invented identity
        self.assertFalse(wf._window_foreign(saved))

    def test_foreign_predicate(self):
        self.assertFalse(wf._window_foreign({"attempts": 1}))                       # legacy
        self.assertFalse(wf._window_foreign({"generation": {"pid": 1}}))            # unverified
        with mock.patch.object(wf, "_proc_boottime", return_value=ME):
            self.assertFalse(wf._window_foreign({"generation": {"pid": 2, "boottime": ME}}))
            self.assertTrue(wf._window_foreign({"generation": {"pid": 2, "boottime": THEM}}))


class Floor(Base):
    def test_floor_is_not_billed_across_generations(self):
        (self.run_dir / "logs").mkdir()
        for n in range(3):
            (self.run_dir / "logs" / f"a.a{n}.log").write_text("x")
        same = {"attempts": 1, "base": 0, "generation": {"pid": 1, "boottime": ME}}
        them = {"attempts": 1, "base": 0, "generation": {"pid": 1, "boottime": THEM}}
        with mock.patch.object(wf, "_proc_boottime", return_value=ME):
            # a0..a2 on disk, window opened at a0 -> two respawns proven
            self.assertEqual(wf._window_proven_respawns(self.run_dir, "a", None, same), 2)
            self.assertEqual(wf._window_proven_respawns(self.run_dir, "a", None, them), 0)


class LifetimeLawPreserved(Base):
    """est-9qhpf: a spent cap refuses the boot's spawn across ANY seam."""

    def _spent(self, entry):
        node = {"id": "n", "retry": {"transient": 2}}
        with mock.patch.object(wf, "_proc_boottime", return_value=ME):
            return wf._honor_retry_window({"_run": self.run_dir, "_stop": threading.Event()},
                                          "n", node=node)

    def test_foreign_generation_still_refuses_a_spent_cap(self):
        self.entry(attempts=2, deadline=0.0, generation={"pid": 1, "boottime": THEM})
        self.assertIsNotNone(self._spent("n"))

    def test_same_generation_refuses_a_spent_cap(self):
        self.entry(attempts=2, deadline=0.0, generation={"pid": 1, "boottime": ME})
        self.assertIsNotNone(self._spent("n"))

    def test_legacy_entry_refuses_a_spent_cap(self):
        self.entry(attempts=2, deadline=0.0)
        self.assertIsNotNone(self._spent("n"))

    def test_below_cap_the_deadline_still_paces(self):
        import time as _time
        self.entry(attempts=1, deadline=_time.time() + 0.2,
                   generation={"pid": 1, "boottime": THEM})
        t0 = _time.time()
        self.assertIsNone(self._spent("n"))
        self.assertGreaterEqual(_time.time() - t0, 0.1)   # paid the remaining window


if __name__ == "__main__":
    unittest.main(verbosity=2)
