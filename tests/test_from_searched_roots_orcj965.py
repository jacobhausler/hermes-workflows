#!/usr/bin/env python3
"""est-orcj9.65 (door DX): the library_not_found error distinguishes the roots a
lookup ACTUALLY searched from the packaged general fallback, so "the library is
empty" can never mislead a reader whose recipe sits on disk under another root
(the 2026-12-02 starvation symptom, triage comment on est-orcj9.65).

Review round 2 (verdict comment 7469283885 at 5bce3c1e) pinned here:
  (A) _lib_read reaches the packaged general root ONLY through a `general/<name>`
      name, so a BARE-name miss lists it under `not searched:` — never as
      searched. The reviewer's counterexample (empty, DISTINCT private roots;
      packaged root holds decision-park.json; from="decision-park") must not
      claim the packaged root was searched, and must tell the operator about the
      `general/` prefix — pointing at the file when the packaged set holds it.
  (B) The QUALIFIED miss (from="general/<name>") DID probe the packaged root, so
      it belongs IN the searched section — and then there is no not-searched
      line at all. The bare/qualified pair is what shows when the fallback
      applies.
  (C) The section's CONTENTS are pinned exactly (paths, role labels, order):
      moving the paths into an empty section, mislabelling the legacy twin, or
      reversing the list each fail here — all three mutations passed the
      round-1 test.
  (D) Resolution order is preserved: resolved runs_root library first, legacy
      launch-root library second (omitted when _library_roots collapses the
      pair, F1 #14), packaged general root last when consulted; the collapsed
      pair prints once.
  (E) Round-1 teeth kept: heading, the path strings, the legacy fuzzy
      suggestion, the typed class, and the missing-graph phrase.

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

RESOLVED_LABEL = "(resolved runs_root library)"
LEGACY_LABEL = "(legacy launch-root library)"
PACKAGED_LABEL = "(packaged general root)"


def _sections(err):
    """Parse the two root sections EXACTLY. Round 1 only did assertIn on the
    whole string, which the reviewer mutated: paths parked outside an explicitly
    empty `searched roots:` still passed. Entry splits are on ", " — temp-dir
    paths in this file never contain that pair."""
    i = err.index("searched roots:")
    tail = err[i + len("searched roots:"):]
    j = tail.index("not searched:")
    searched = [e.strip() for e in tail[:j].strip().rstrip(";").split(", ")]
    rest = tail[j + len("not searched:"):]
    k = rest.index(";")
    not_searched = [e.strip() for e in rest[:k].strip().rstrip(";").split(", ")]
    return searched, not_searched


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
        # Section pins must not ride the repo's real starter set: default the
        # packaged root to an EMPTY temp dir; tests that need contents plant them.
        self.packaged = self.root / "packaged"
        self.packaged.mkdir()
        pk = patch.object(door, "_packaged_general_root", return_value=self.packaged)
        pk.start()
        self.addCleanup(pk.stop)

    def _distinct_legacy(self, graphs=()):
        """A shared estate shelf under the launch root, resolved root empty, so
        _library_roots does NOT collapse the pair (F1 #14): the walk consults
        two distinct private roots. Returns the twin's library dir."""
        legacy = self.root / "launchroot"
        (legacy / "library").mkdir(parents=True)
        for name, graph in graphs:
            (legacy / "library" / f"{name}.json").write_text(json.dumps(graph))
        return legacy / "library"

    def test_empty_library_error_names_resolved_root(self):
        r = door.act_run({"from": "nightly-swee"})
        self.assertEqual(r.get("error_class"), "library_not_found", r)
        err = r.get("error", "")
        self.assertIn("no library graph", err)
        # (D)+(C): the launch root collapses onto the resolved root here (same
        # WF_RUNS_ROOT), so the section prints the collapsed root ALONE — a
        # mislabel, an extra entry, or a reversed pair all die on this exact pin.
        searched, not_searched = _sections(err)                     # RED at base (no sections at all)
        self.assertEqual(searched, [f"{door.library_root()} {RESOLVED_LABEL}"])
        # (A): a bare name never reaches the packaged root, so it is named under
        # NOT searched — discoverable, but never claimed as consulted.
        self.assertEqual(not_searched, [f"{self.packaged} {PACKAGED_LABEL}"])
        self.assertIn(str(self.packaged), err)

    def test_alt_root_starvation_names_every_consulted_root(self):
        legacy = self._distinct_legacy([("nightly-sweep", dict(G, name="nightly-sweep"))])
        # A profile-scoped seat on a shared host: resolved root != launch root.
        with patch.object(door._common, "launch_runs_root", return_value=legacy.parent):
            r = door.act_run({"from": "nightly-swee"})
            self.assertEqual(r.get("error_class"), "library_not_found", r)
            err = r.get("error", "")
            searched, not_searched = _sections(err)                 # RED at base
            # (C)+(D): exact paths, exact role labels, exact resolution order —
            # the reviewer's mislabel and reverse mutations die on this list.
            self.assertEqual(searched, [f"{door.library_root()} {RESOLVED_LABEL}",
                                        f"{legacy} {LEGACY_LABEL}"])
            # (A): still a bare name — packaged is listed as NOT searched.
            self.assertEqual(not_searched, [f"{self.packaged} {PACKAGED_LABEL}"])
            # (E) F1 #14: the twin's name feeds the fuzzy set, so the reader sees
            # the file they can actually cd to — nudge and roots agree.
            self.assertIn("nightly-sweep", r.get("closest", []))

    def test_bare_name_never_searched_the_packaged_root(self):
        # THE REVIEWER'S COUNTEREXAMPLE: empty, distinct private roots; the
        # packaged set HOLDS decision-park.json; from="decision-park". The
        # round-1 reply listed the packaged dir as searched and said the library
        # was empty — the "empty even though the file is there" misdiagnosis.
        legacy = self._distinct_legacy()
        (self.packaged / "decision-park.json").write_text(json.dumps(dict(G, name="decision-park")))
        with patch.object(door._common, "launch_runs_root", return_value=legacy.parent):
            r = door.act_run({"from": "decision-park"})
        self.assertEqual(r.get("error_class"), "library_not_found", r)
        err = r.get("error", "")
        searched, not_searched = _sections(err)                     # RED at base (packaged sat in searched)
        self.assertEqual(searched, [f"{door.library_root()} {RESOLVED_LABEL}",
                                    f"{legacy} {LEGACY_LABEL}"])
        self.assertNotIn(str(self.packaged), searched)              # never CLAIMED searched for a bare name
        self.assertEqual(not_searched, [f"{self.packaged} {PACKAGED_LABEL}"])
        # (A): tell the operator about the general/ prefix — and point at the
        # file the packaged set actually holds, with the exact re-ask.
        self.assertIn("general/", err)
        self.assertIn('from="general/decision-park"', err)
        self.assertIn("read-only", err)

    def test_qualified_miss_reports_packaged_root_searched(self):
        # (B): `general/<name>` IS the shape _lib_read probes the packaged set
        # for, so the qualified miss lists it IN the searched section — and with
        # no fallback outstanding there is no not-searched line at all.
        legacy = self._distinct_legacy()
        (self.packaged / "decision-park.json").write_text(json.dumps(dict(G, name="decision-park")))
        with patch.object(door._common, "launch_runs_root", return_value=legacy.parent):
            r = door.act_run({"from": "general/decision-parkk"})
        self.assertEqual(r.get("error_class"), "library_not_found", r)
        err = r.get("error", "")
        i = err.index("searched roots:")
        tail = err[i + len("searched roots:"):]
        self.assertNotIn("not searched:", tail)                     # fallback was applied, not withheld
        searched = [e.strip() for e in tail.strip().rstrip(";").split(", ")]
        self.assertEqual(searched, [f"{door.library_root()} {RESOLVED_LABEL}",
                                    f"{legacy} {LEGACY_LABEL}",
                                    f"{self.packaged} {PACKAGED_LABEL}"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
