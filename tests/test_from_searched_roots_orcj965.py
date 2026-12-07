#!/usr/bin/env python3
"""est-orcj9.65 (door DX): the library_not_found error names every root the
library walk consulted, so "the library is empty" can never mislead a reader
whose recipe sits on disk under a different root (the 2026-12-02 starvation
symptom, triage comment on est-orcj9.65).

Contracts pinned:
  (1) run from=<unknown> against an EMPTY resolved shelf returns a
      library_not_found error whose body carries a "searched roots:" section
      naming the resolved runs_root library path.
  (2) The starvation shape: the recipe lives on the LEGACY launch-root library
      while the name misses the resolved root — the error names BOTH private
      roots AND the packaged general root, and the legacy twin's name still
      feeds the fuzzy set (F1 #14), so nudge and root list agree.

Standalone script (no pytest): python3 tests/test_from_searched_roots_orcj965.py
"""
import importlib.util
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("wf_door_orcj965", ROOT / "__init__.py")
door = importlib.util.module_from_spec(spec)
spec.loader.exec_module(door)
import wf_test_isolation as _iso71_door965; _iso71_door965.install(door)  # #71 r5: pin settings.runs_root alongside WF_RUNS_ROOT

G = {"name": "nightly-sweep", "nodes": [{"id": "e", "type": "echo", "output": 1}]}


class DoorSearchedRoots965(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        env = patch.dict(os.environ, {"WF_RUNS_ROOT": str(self.root),
                                      "HERMES_HOME": str(self.root / "home")})
        env.start()
        self.addCleanup(env.stop)
        # Standalone isolation (house convention, cf. test_door_lib_50): a door
        # test must never inherit a surrounding workflow spawn's baked steer env.
        for k in ("HERMES_WF_STEER_FILE", "HERMES_WF_STEER_CURSOR", "HERMES_WF_STEER_HWM",
                  "HERMES_WF_STEER_NODE", "HERMES_WF_STEER_SPAWN", "HERMES_WF_RUN_DIR"):
            os.environ.pop(k, None)
        spawn = patch.object(door, "_spawn_runner", side_effect=lambda r: None)
        spawn.start()
        self.addCleanup(spawn.stop)

    def _legacy_shelf(self):
        """A shared estate shelf under the launch root, resolved root empty."""
        legacy = self.root / "launchroot"
        (legacy / "library").mkdir(parents=True)
        (legacy / "library" / "nightly-sweep.json").write_text(json.dumps(G))
        return legacy

    def test_empty_library_error_names_resolved_root(self):
        r = door.act_run({"from": "nightly-swee"})
        self.assertEqual(r.get("error_class"), "library_not_found", r)
        err = r.get("error", "")
        self.assertIn("no library graph", err)
        self.assertIn("searched roots:", err)                    # RED at base
        self.assertIn(str(door.library_root()), err)             # resolved runs_root library
        self.assertIn(str(door._packaged_general_root()), err)   # packaged general root

    def test_alt_root_starvation_names_every_consulted_root(self):
        legacy = self._legacy_shelf()
        # A profile-scoped seat on a shared host: resolved root != launch root,
        # so the walk consults both private roots plus the packaged fallback.
        with patch.object(door._common, "launch_runs_root", return_value=legacy):
            r = door.act_run({"from": "nightly-swee"})
            self.assertEqual(r.get("error_class"), "library_not_found", r)
            err = r.get("error", "")
            self.assertIn("searched roots:", err)                # RED at base
            self.assertIn(str(door.library_root()), err)         # resolved runs_root library
            self.assertIn(str(legacy / "library"), err)          # legacy launch-root library
            self.assertIn(str(door._packaged_general_root()), err)
            # F1 #14: the twin's name feeds the fuzzy set, so the reader sees
            # the file they can actually cd to — nudge and roots agree.
            self.assertIn("nightly-sweep", r.get("closest", []))


if __name__ == "__main__":
    unittest.main(verbosity=2)
