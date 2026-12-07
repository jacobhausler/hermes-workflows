#!/usr/bin/env python3
"""est-orcj9.65 (door DX): the library_not_found error distinguishes the roots a
lookup ACTUALLY searched from the packaged general fallback, so "the library is
empty" can never mislead a reader whose recipe sits on disk under another root
(the 2026-12-02 starvation symptom, triage comment on est-orcj9.65).

Review round 3 (verdict comment 7482184323 at 2fd9c849) pinned here: the root
claims are PROBE-DERIVED, never inferred from the ask's spelling. A malformed
private shadow stops a qualified lookup BEFORE the packaged root is stat'ed, so
that reply must list packaged under `not searched:` and name the shadow; a bare
miss must not advertise the exact re-ask when the qualified ask would hit that
same shadow; a discovery listing (`library name=`) walks the private shelf only,
so it must never claim packaged either; and the optional re-ask probe must fail
open — a denied stat (Python <=3.13 pathlib re-raises EACCES) may not replace
the typed reply with a traceback.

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
import errno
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
        # (round 3, gap named in comment 7482184323): the generic prefix rule
        # needs its OWN no-match assertion — round 2's mutation battery caught it
        # only riding the exact re-ask, which also contains "general/". Packaged
        # is EMPTY here, so the note must stand alone and no re-ask may appear.
        self.assertIn("'general/<name>'", err)
        self.assertNotIn("re-ask", err)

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
            # (round 3, preservation): the suggestion must be in the PROSE too,
            # not only the machine list — the reviewer's battery deleted the
            # `closest:` clause while retaining the key and round 2's file could
            # not see it (a surviving mutation named in comment 7482184323).
            self.assertIn("closest: nightly-sweep", err)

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

    # ---- round 3 (verdict comment 7482184323 at 2fd9c849): claims ride the
    # probe record, not the ask's spelling ----

    def _shadow_fixture(self):
        """Reviewer's fixture: malformed private shadow over a real packaged
        starter copy, private roots DISTINCT. `_lib_read` stops at the shadow —
        the packaged root is never stat'ed."""
        legacy = self._distinct_legacy()
        (self.packaged / "decision-park.json").write_text(json.dumps(dict(G, name="decision-park")))
        shadow = door.library_root() / "general" / "decision-park.json"
        shadow.parent.mkdir(parents=True, exist_ok=True)
        shadow.write_text("{ not json")
        return legacy, shadow

    def test_shadowed_qualified_lookup_does_not_claim_packaged(self):
        # BLOCKER 1a: invalid JSON at <resolved>/library/general/decision-park.json,
        # shipped starter present, from="general/decision-park". The round-2 head
        # listed packaged as searched although _lib_read never reached it.
        legacy, shadow = self._shadow_fixture()
        with patch.object(door._common, "launch_runs_root", return_value=legacy.parent):
            r = door.act_run({"from": "general/decision-park"})
        self.assertEqual(r.get("error_class"), "library_not_found", r)
        err = r.get("error", "")
        self.assertIn("'general/decision-park'", err)              # exact requested name
        self.assertIn("the library is empty", err)                 # private walk really is empty
        self.assertIn("graph or graph_path", r.get("hint", ""))    # one-off-launch hint retained (and its text pinned: the reviewer's battery shortened it and round 2's truthiness check waved)
        searched, not_searched = _sections(err)                    # RED at 2fd9c849: packaged sat in searched
        self.assertEqual(searched, [f"{door.library_root()} {RESOLVED_LABEL}",
                                    f"{legacy} {LEGACY_LABEL}"])   # only what this lookup walked/read
        self.assertEqual(not_searched, [f"{self.packaged} {PACKAGED_LABEL}"])
        self.assertIn(str(shadow), err)                            # names the actual stopping point

    def test_bare_reask_omitted_when_the_shadow_intercepts(self):
        # BLOCKER 2: the SAME fixture, bare ask. Advertising from="general/decision-park"
        # sends the operator into the same broken shadow (test above proves that ask
        # never reaches packaged). Explain the shadow instead of the doomed re-ask.
        legacy, shadow = self._shadow_fixture()
        with patch.object(door._common, "launch_runs_root", return_value=legacy.parent):
            r = door.act_run({"from": "decision-park"})
        self.assertEqual(r.get("error_class"), "library_not_found", r)
        err = r.get("error", "")
        searched, not_searched = _sections(err)
        self.assertEqual(not_searched, [f"{self.packaged} {PACKAGED_LABEL}"])
        self.assertIn("'general/<name>'", err)                      # prefix rule still taught
        self.assertNotIn('re-ask with from="general/decision-park"', err)  # RED at 2fd9c849
        self.assertIn(str(shadow), err)                              # the reason, not silence

    def test_discovery_only_miss_does_not_claim_packaged(self):
        # BLOCKER 1b: `library name=general/<name>` on empty private shelves ran the
        # DISCOVERY walk only — the same composer must keep that walk distinct from
        # an exact lookup and never claim the packaged root.
        legacy = self._distinct_legacy()
        (self.packaged / "decision-park.json").write_text(json.dumps(dict(G, name="decision-park")))
        with patch.object(door._common, "launch_runs_root", return_value=legacy.parent):
            r = door.act_library({"name": "general/decision-park"})
        self.assertEqual(r.get("error_class"), "library_not_found", r)
        err = r.get("error", "")
        searched, not_searched = _sections(err)                    # RED at 2fd9c849: packaged sat in searched
        self.assertEqual(searched, [f"{door.library_root()} {RESOLVED_LABEL}",
                                    f"{legacy} {LEGACY_LABEL}"])
        self.assertEqual(not_searched, [f"{self.packaged} {PACKAGED_LABEL}"])
        self.assertIn("listing", err)                              # discovery-vs-lookup stated
        self.assertIn('from="general/decision-park"', err)         # points at the real lookup
        self.assertIsInstance(r.get("closest"), list)
        self.assertTrue(r.get("hint"))

    def test_denied_packaged_probe_keeps_the_typed_reply(self):
        # BLOCKER 3: models the reviewer's real mode-000 packaged dir on Python
        # <=3.13, where pathlib.Path.exists() RE-RAISES EACCES (3.14 suppresses it,
        # which is why a 3.14-only replay looked healthy). The optional recovery
        # diagnostic must fail open: lose the re-ask line, never the typed reply.
        class DeniedDir(Path):
            def exists(self, follow_symlinks=True):
                raise PermissionError(errno.EACCES, "Permission denied", str(self))
        legacy = self._distinct_legacy()
        (self.packaged / "decision-park.json").write_text(json.dumps(dict(G, name="decision-park")))
        with patch.object(door._common, "launch_runs_root", return_value=legacy.parent), \
             patch.object(door, "_packaged_general_root", return_value=DeniedDir(self.packaged)):
            r = door.act_run({"from": "decision-park"})            # RED at 2fd9c849: PermissionError escapes
        self.assertEqual(r.get("error_class"), "library_not_found", r)
        err = r.get("error", "")
        searched, not_searched = _sections(err)
        self.assertEqual(searched, [f"{door.library_root()} {RESOLVED_LABEL}",
                                    f"{legacy} {LEGACY_LABEL}"])
        self.assertEqual(not_searched, [f"{self.packaged} {PACKAGED_LABEL}"])
        self.assertIn("general/", err)
        self.assertIsInstance(r.get("closest"), list)
        self.assertTrue(r.get("hint"))


if __name__ == "__main__":
    unittest.main(verbosity=2)
