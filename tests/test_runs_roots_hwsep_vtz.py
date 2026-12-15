#!/usr/bin/env python3
"""Resolved-first pair; launch-only callers stay independent of owner settings."""
import os
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import wfcommon as common


class RunRoots(unittest.TestCase):
    def test_precedence(self):
        raw = Path(os.environ["HERMES_HOME"])
        profile = raw / "profiles" / "seat"
        override = raw / "shared"
        configured = raw / "configured"
        with patch.dict(os.environ, {"WF_RUNS_ROOT": ""}), \
             patch.object(common, "hermes_home", return_value=profile), \
             patch.object(common, "_OWNER_SETTING_READER", return_value=None) as reader:
            self.assertEqual(common.runs_roots(), (profile / "workflows", raw / "workflows"))
            os.environ["WF_RUNS_ROOT"] = str(override)
            self.assertEqual(common.runs_roots(), (override, override))
            reader.return_value = str(configured)
            self.assertEqual(common.runs_roots(), (configured, override))
            self.assertEqual(common.runs_root(), configured)
            self.assertEqual(common.launch_runs_root(), override)
            self.assertEqual(common.runs_roots(profile), (profile, override))

    def test_bad_settings_are_not_read_by_launch_or_pre_resolved_callers(self):
        override = Path(os.environ["HERMES_HOME"]) / "shared"
        with patch.dict(os.environ, {"WF_RUNS_ROOT": str(override)}), \
             patch.object(common, "_OWNER_SETTING_READER", return_value="relative") as reader:
            with self.assertRaisesRegex(ValueError, "must be an absolute path"):
                common.runs_roots()
            reader.reset_mock()
            self.assertEqual(common.launch_runs_root(), override)
            self.assertEqual(common.runs_roots(override), (override, override))
            reader.assert_not_called()


if __name__ == "__main__":
    unittest.main(verbosity=2)
