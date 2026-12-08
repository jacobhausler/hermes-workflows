#!/usr/bin/env python3
"""est-orcj9.592 (door follow-ups from PR #836's closing review): the library door
answers the same way on both sides of one rule, and never lies about WHY a shelf
file is dead.

Contracts pinned here (each RED on the pre-fix main, GREEN at this PR's head):

  (1) LISTING AND LOOKUP AGREE for a legacy `general/` entry. A valid
      <launch>/library/general/foo.json on a profile seat LISTED with the launch
      command `run from=general/foo`, and that exact command answered
      library_not_found — `_lib_read` consulted the launch-root twin for a BARE
      name but never for a qualified one, so the two sides of the walk ran
      different rules. The fix applies the one launch-root rule
      (`_library_roots()[1:]`, F1 #14) to both spellings, in the documented order
      (resolved shelf > launch-root twin > packaged starter set).
  (2) AN UNREADABLE OVERRIDE SAYS SO. A mode-000 shelf file failed the walk's
      `read_text` with an OSError, the OSError was folded into `data = None`, and
      `library_entry(None)` then reported the file as `invalid: not a JSON
      object` — a content verdict on a file whose bytes were never read, with a
      root-relative id that cannot tell the resolved shelf from the launch-root
      twin. The quarantine reason now carries the real error and the real path.

Standalone script (no pytest): python3 tests/test_library_door_orcj9592.py
"""
import errno
import importlib.util
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("wf_door_orcj9592", ROOT / "__init__.py")
door = importlib.util.module_from_spec(spec)
spec.loader.exec_module(door)
import wf_test_isolation as _iso9592; _iso9592.install(door)  # #71 r5: pin settings.runs_root alongside WF_RUNS_ROOT

G = {"name": "door9592", "nodes": [{"id": "e", "type": "echo", "output": 1}]}


class DoorLibrary592(unittest.TestCase):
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
                  "HERMES_WF_STEER_NODE", "HERMES_WF_STEER_SPAWN", "HERMES_WF_RUN_DIR",
                  "HERMES_WF_RUN_ID"):
            os.environ.pop(k, None)
        self.spawns = []
        spawn = patch.object(door, "_spawn_runner", side_effect=lambda r: self.spawns.append(r))
        spawn.start()
        self.addCleanup(spawn.stop)
        # Never ride the repo's real starter set: default the packaged root to an
        # EMPTY temp dir; tests that need contents plant them.
        self.packaged = self.root / "packaged"
        self.packaged.mkdir()
        pk = patch.object(door, "_packaged_general_root", return_value=self.packaged)
        pk.start()
        self.addCleanup(pk.stop)

    def _seat(self, graphs=()):
        """A profile-scoped seat on a shared host: the launch root (the estate
        shelf) is NOT the resolved root, so _library_roots keeps the pair. Plants
        each (relpath, bytes-or-dict) graph under <launch>/library/."""
        legacy = self.root / "launchroot"
        (legacy / "library").mkdir(parents=True)
        for rel, payload in graphs:
            p = legacy / "library" / rel
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text(json.dumps(payload) if isinstance(payload, dict) else payload)
        return legacy

    def _shelf(self, rel, payload):
        """Plant a file on the RESOLVED private shelf, returning its path."""
        p = door.library_root() / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps(payload) if isinstance(payload, dict) else payload)
        return p

    def _quarantine(self, out, name):
        return next((q for q in out.get("quarantined", []) if q["name"] == name), None)

    # ---------------- item 1: the listing's own command must launch ----------------

    def test_legacy_general_entry_lists_and_launches(self):
        legacy = self._seat()
        shadow = legacy / "library" / "general" / "foo.json"
        shadow.parent.mkdir(parents=True, exist_ok=True)
        shadow.write_text(json.dumps(G))
        with patch.object(door._common, "launch_runs_root", return_value=legacy):
            listed = json.loads(door.handle({"action": "library", "name": "general/foo"}))
            self.assertIn("entry", listed, listed)                 # the listing sees it
            cmd = listed["entry"]["command"]
            self.assertIn('"from": "general/foo"', cmd, cmd)       # and advertises this ask
            self.assertEqual({"action": "run", "from": "general/foo"},
                             listed["entry"]["instantiate"])
            launched = json.loads(door.handle({"action": "run", "from": "general/foo"}))
        # RED at base: library_not_found; closest: general/foo — the listed
        # command's own name was refused by the lookup.
        self.assertNotIn("error", launched, launched)
        self.assertIn("run_id", launched, launched)
        self.assertEqual(1, len(self.spawns), launched)
        baked = json.loads((door.run_dir(launched["run_id"]) / "graph.json").read_text())
        self.assertEqual(["e"], [n["id"] for n in baked["nodes"]])  # the twin's bytes ran

    def test_twin_general_entry_loses_to_the_resolved_shelf(self):
        """The one rule is the ONE order: resolved shelf first, launch-root twin
        second, packaged last. A live shadow must still win the qualified ask."""
        legacy = self._seat([("general/foo.json", G)])
        fresh = self._shelf("general/foo.json", {"name": "door9592",
                                                 "nodes": [{"id": "win", "type": "echo", "output": 1}]})
        with patch.object(door._common, "launch_runs_root", return_value=legacy):
            self.assertEqual(fresh, door._lib_read("general/foo"))
            launched = json.loads(door.handle({"action": "run", "from": "general/foo"}))
        baked = json.loads((door.run_dir(launched["run_id"]) / "graph.json").read_text())
        self.assertEqual(["win"], [n["id"] for n in baked["nodes"]])

    def test_qualified_miss_still_falls_back_to_packaged(self):
        """Adding the twin to the qualified chain must not displace the #51
        fallback: with both private roots missing, the packaged starter answers."""
        legacy = self._seat()
        (self.packaged / "foo.json").write_text(json.dumps(G))
        with patch.object(door._common, "launch_runs_root", return_value=legacy):
            self.assertEqual(self.packaged / "foo.json", door._lib_read("general/foo"))
            launched = json.loads(door.handle({"action": "run", "from": "general/foo"}))
        self.assertIn("run_id", launched, launched)

    def _deniable(self, p):
        """Mode 000 a file, and skip (never silently pass) if this user bypasses
        file modes — the shape only bites for a DAC-enforcing process."""
        p.chmod(0o000)
        self.addCleanup(p.chmod, 0o644)
        try:
            p.read_text(encoding="utf-8")
        except PermissionError:
            return
        except OSError as e:                                  # EACCES under another errno name
            if e.errno == errno.EACCES:
                return
        raise unittest.SkipTest(f"{p}: this user is not blocked by mode 000 (running as root?)")

    # ---------------- item 2: an unreadable override names the real reason ----------------

    def test_unreadable_override_reports_path_and_reason(self):
        shadow = self._shelf("general/decision-park.json", G)
        self._deniable(shadow)
        out = json.loads(door.handle({"action": "library"}))
        q = self._quarantine(out, "general/decision-park")
        self.assertIsNotNone(q, json.dumps(out))
        # RED at base: 'invalid: not a JSON object' — a content verdict on a file
        # whose bytes were never read, and no path the reader can chmod.
        self.assertTrue(q["reason"].startswith("invalid: unreadable:"), q)
        self.assertIn("Permission denied", q["reason"], q)
        self.assertIn(str(shadow), q["reason"], q)             # the REAL path, not the root-relative id
        self.assertNotIn("not a JSON object", q["reason"], q)

    def test_unreadable_override_names_itself_through_the_run_door(self):
        """The same honest reason rides the lookup miss: the run door quotes the
        walk's own quarantine record."""
        legacy = self._seat()
        shadow = self._shelf("general/decision-park.json", G)
        self._deniable(shadow)
        with patch.object(door._common, "launch_runs_root", return_value=legacy):
            r = json.loads(door.handle({"action": "run", "from": "general/decision-park"}))
        self.assertEqual("library_not_found", r.get("error_class"), r)
        self.assertIn("is on the shelf but invalid: unreadable:", r["error"], r)
        self.assertNotIn("not a JSON object", r["error"], r)


if __name__ == "__main__":
    unittest.main(verbosity=2)
