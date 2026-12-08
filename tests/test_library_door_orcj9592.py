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
  (3) TYPED REPLY SURVIVES EACCES on Python <=3.13, where `pathlib` re-raises
      EACCES from `Path.exists()`/`Path.is_file()` instead of answering False
      (3.14 suppresses it, which is why the estate seat never saw this face):
      `_lib_read`'s packaged stat and `_lib_entry_path`'s file test are the door's
      last two raising sites on a lookup path. A packaged root the process may not
      enter, and a `library/general/` dir that is listable but not searchable, both
      still answer `library_not_found` — never the handle()-caught
      `{"error": "PermissionError: ...", "trace": ...}` blob that carries no
      error_class and teaches the reader nothing. The qualified twin probe added by
      (1) fails closed under the SAME law: a denied launch-root `library/general/`
      sinks to the packaged set instead of escaping the door (closing HOLD).

Standalone script (no pytest): python3 tests/test_library_door_orcj9592.py
"""
import errno
import importlib.util
import json
import os
import stat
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

# CPython <=3.13 pathlib law: `Path.is_file()` answers False ONLY for the
# enumerated harmless errnos and RE-RAISES anything else (3.14 broadened the
# suppression to every OSError, which is why the estate seat never saw this
# face). The old policy is installed for a test that plants a REAL mode-400
# directory, so the EACCES is the filesystem's, not a mock's.
_IGNORED_LEGACY = frozenset({errno.ENOENT, errno.ENOTDIR, errno.EBADF, errno.ELOOP})


def _legacy_is_file(self):
    try:
        return stat.S_ISREG(os.stat(str(self)).st_mode)
    except OSError as e:
        if e.errno in _IGNORED_LEGACY:
            return False
        raise


def _legacy_exists(self, follow_symlinks=True):
    """The <=3.13 error policy for Path.exists(): only the enumerated harmless
    errnos answer False; EACCES re-raises (3.14 suppresses every OSError)."""
    try:
        os.stat(str(self), follow_symlinks=follow_symlinks)
    except OSError as e:
        if e.errno in _IGNORED_LEGACY:
            return False
        raise
    return True


def _untyped(r):
    """True when handle() swallowed a raised exception instead of answering with a
    typed door error: the catch-all envelope carries a `trace` and no error_class."""
    return "trace" in r and "error_class" not in r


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

    def test_denied_twin_general_dir_still_bakes_the_packaged_graph(self):
        """Closing HOLD on 2eef5b5: the qualified twin probe added for item 1
        used `legacy.exists()`, which on <=3.13 RE-RAISES EACCES — so a
        launch-root `library/general/` the process may not enter sank a
        packaged hit that main baked fine. The twin stat must fail CLOSED like
        the packaged stat: denied twin directory + readable packaged recipe ->
        the run door bakes the PACKAGED graph (a readable twin still wins; see
        test_twin_general_entry_loses_to_the_resolved_shelf)."""
        legacy = self._seat()
        denied = legacy / "library" / "general"
        denied.mkdir()
        (denied / "other.json").write_text(json.dumps(G))
        denied.chmod(0o400)                      # listable, NOT searchable
        self.addCleanup(denied.chmod, 0o755)
        try:
            os.stat(str(denied / "review-notes.json"))
        except PermissionError:
            pass
        else:
            raise unittest.SkipTest(f"{denied}: stat works through mode 400 — "
                                    "this user bypasses the search bit")
        (self.packaged / "review-notes.json").write_text(json.dumps(
            {"name": "door9592", "nodes": [{"id": "pkg", "type": "echo", "output": 1}]}))
        with patch.object(door._common, "launch_runs_root", return_value=legacy), \
             patch.object(Path, "exists", _legacy_exists):    # the <=3.13 error policy
            self.assertEqual(self.packaged / "review-notes.json",
                             door._lib_read("general/review-notes"))
            launched = json.loads(door.handle({"action": "run", "from": "general/review-notes"}))
        # RED at the held head: PermissionError escapes _lib_read and handle()
        # answers an untyped trace blob instead of launching.
        self.assertFalse(_untyped(launched), json.dumps(launched))
        self.assertNotIn("error", launched, launched)
        self.assertIn("run_id", launched, launched)
        baked = json.loads((door.run_dir(launched["run_id"]) / "graph.json").read_text())
        self.assertEqual(["pkg"], [n["id"] for n in baked["nodes"]])   # packaged bytes ran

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

    # ---------------- item 3: EACCES keeps the reply typed (Python <=3.13) ----------------

    def test_denied_packaged_root_keeps_the_typed_reply(self):
        """`general/<name>` is the ONE spelling that stats the packaged root, so
        that stat is the door's last unguarded raise on a qualified lookup. The
        DeniedDir models <=3.13 pathlib, where `Path.exists()` re-raises EACCES
        instead of answering False (3.14 suppresses — the estate seat's 3.14.9
        cannot see this face without the model)."""
        class DeniedDir(Path):
            def exists(self, follow_symlinks=True):      # <=3.13 re-raises EACCES here
                raise PermissionError(errno.EACCES, "Permission denied", str(self))
        legacy = self._seat()
        with patch.object(door._common, "launch_runs_root", return_value=legacy), \
             patch.object(door, "_packaged_general_root", return_value=DeniedDir(self.packaged)):
            r = json.loads(door.handle({"action": "run", "from": "general/decision-park"}))
        self.assertFalse(_untyped(r), json.dumps(r))          # RED at base: PermissionError escapes
        self.assertEqual("library_not_found", r.get("error_class"), r)
        self.assertIn("general/decision-park", r["error"], r)

    def test_unsearchable_general_dir_keeps_the_typed_reply(self):
        """library/general/ readable (listable) but not searchable: the walk READS
        the entry's failure and quarantines it, then `_lib_entry_path`'s file test
        hits the same EACCES. On <=3.13 that raised out of the door; the EACCES
        here is a real mode-400 directory, and the old interpreter's error policy
        is installed as `Path.is_file` for the call."""
        general = door.library_root() / "general"
        general.mkdir(parents=True)
        (general / "foo.json").write_text(json.dumps(G))
        general.chmod(0o400)
        self.addCleanup(general.chmod, 0o755)
        try:
            os.stat(str(general / "foo.json"))
        except PermissionError:
            pass
        else:
            general.chmod(0o755)
            raise unittest.SkipTest(f"{general}: listing works but stat does not — "
                                    "this user bypasses the search bit")
        with patch.object(Path, "is_file", _legacy_is_file):   # the <=3.13 error policy
            r = json.loads(door.handle({"action": "library", "name": "general/foo"}))
        self.assertFalse(_untyped(r), json.dumps(r))          # RED at base: PermissionError escapes
        self.assertEqual("library_not_found", r.get("error_class"), r)
        self.assertIn("general/foo", r["error"], r)
        self.assertIsInstance(r.get("closest"), list)
        self.assertTrue(r.get("hint"))


if __name__ == "__main__":
    unittest.main(verbosity=2)
