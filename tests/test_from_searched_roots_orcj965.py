#!/usr/bin/env python3
"""est-orcj9.65 (door DX): the library_not_found error distinguishes the roots a
lookup ACTUALLY searched from the packaged general fallback, so "the library is
empty" can never mislead a reader whose recipe sits on disk under another root
(the 2026-12-02 starvation symptom, triage comment on est-orcj9.65).

OPERATOR RULING (round 4, verdict comment 7484085531; the lane owner decided the
shape) NARROWED this reply to facts. The bead asks ONE thing — that the reply
name the roots the lookup actually consulted — and every hold after the first
attacked the recovery ADVICE this PR had stacked on top (`re-ask with from=`,
`run with from=`), each round on another fixture where the advised command was
wrong. That advice and the helper that predicted whether another spelling would
resolve are DELETED. What remains, pinned here:

  * the PROBE-DERIVED sections — `searched roots:` lists ONLY roots this call
    consulted (the resolver's stat record, never the ask's spelling: a malformed
    private shadow stops the chain before the packaged root is stat'ed, and a
    `library name=` listing runs no lookup at all), and `not searched:` names the
    packaged general root when it was not. Exact paths, exact role labels, exact
    resolution order, de-duplicated when F1 #14 collapses the private pair;
  * the typed `library_not_found` class, the requested name echoed, the
    empty-library and `closest:` prose, and the standing hint — BOTH of its
    halves (comment 7484085531's battery deleted the `workflow library` half and
    round 3's file could not see it): test_standing_hint_is_pinned_whole;
  * the bare miss's `general/<name>` prefix rule, stated as the fact it is
    (packaged is read-only and answers only a qualified ask) — with no command;
  * the plain shadow fact: when the discovery walk read a private file it could
    not use, the reply names that file and the walk's own reason (path + reason,
    no instruction what to run);
  * the FALLBACK ARM of that fact (est-orcj9.592 item 4): when no quarantine record
    resolves — a directory stands on the resolved path — the fail-open
    os.path.exists probe names the path this lookup probed. That arm had no teeth
    until test_directory_on_the_resolved_path_names_the_probed_file: deleting it
    left this whole file green.
  * a denied packaged directory still yields the typed reply: the reply path
    performs no packaged stat at all, so nothing can raise on it.

Comment 7484085531's combined fixture — malformed private shadow at
library/general/decision-park.json, shipped starter intact, asked through BOTH
doors — is the round-4 addition: RED at the held head 21d8ac41 (the discovery
reply advertised `run with from="general/decision-park"`, and following that
command returns library_not_found again), GREEN at the narrowed head.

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

# The standing hint (main's text, untouched by this PR). The reply's only other
# prose besides the root sections, so it is pinned whole, not by truthiness.
STANDING_HINT = ("workflow library lists recipes; run with graph or graph_path"
                 " launches a one-off without saving")

# The command shapes the operator ruling deleted. Absence is asserted with these,
# not with one literal string, so a reworded re-ask cannot survive the test.
NO_COMMAND = ("re-ask", "run with from=", 'from="general/', "repair or remove",
              "would intercept")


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

    def assertNoRecoveryCommand(self, err):
        """The operator ruling's absence pins: no advised command of any shape,
        and no prediction about a spelling the caller did not use."""
        for frag in NO_COMMAND:
            self.assertNotIn(frag, err, f"recovery advice survived: {frag!r}")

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
        # The generic prefix rule (comment 7482184323's named gap) must stand on
        # its OWN here: packaged is EMPTY, so no re-ask could ride it, and after
        # the ruling no command may ride anything.
        self.assertIn("'general/<name>'", err)
        self.assertNoRecoveryCommand(err)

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
            self.assertNoRecoveryCommand(err)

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
        # (A), narrowed by the ruling: the prefix rule is taught as a FACT. The
        # reply does NOT point at the packaged file or advise the qualified
        # re-ask — pointing there is the prediction the ruling deleted, because
        # it can only ever be a guess about a lookup this call did not perform.
        self.assertIn("general/", err)
        self.assertIn("read-only", err)
        self.assertNoRecoveryCommand(err)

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
        self.assertNoRecoveryCommand(err)

    # ---- round 3 (verdict comment 7482184323 at 2fd9c849): claims ride the
    # probe record, not the ask's spelling. Round 4 (operator ruling, verdict
    # comment 7484085531): the recovery ADVICE that rode those claims is gone ----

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
        self.assertEqual(r.get("hint"), STANDING_HINT)             # standing hint intact (comment 7482184323 named a shortening of it a survivor)
        searched, not_searched = _sections(err)                    # RED at 2fd9c849: packaged sat in searched
        self.assertEqual(searched, [f"{door.library_root()} {RESOLVED_LABEL}",
                                    f"{legacy} {LEGACY_LABEL}"])   # only what this lookup walked/read
        self.assertEqual(not_searched, [f"{self.packaged} {PACKAGED_LABEL}"])
        # The plain shadow FACT (ruling item 2): the file the walk really read and
        # could not use, plus the walk's own reason. No repair instruction — the
        # round-3 text ending "repair or remove the shadow first" is deleted, and
        # pinning the path WITHOUT it is what makes that deletion visible here.
        self.assertIn(str(shadow), err)
        self.assertIn("invalid: not a JSON object", err)
        self.assertNoRecoveryCommand(err)

    def test_bare_miss_over_a_shadow_carries_no_command(self):
        # BLOCKER 2 (round 2), narrowed by the ruling: the SAME fixture, bare ask.
        # The bare lookup never consulted the qualified private path, so the reply
        # may not name it either — that name was the prediction the ruling
        # deleted ("the private X would intercept that ask"). Sections + prefix
        # rule, and nothing else.
        legacy, shadow = self._shadow_fixture()
        with patch.object(door._common, "launch_runs_root", return_value=legacy.parent):
            r = door.act_run({"from": "decision-park"})
        self.assertEqual(r.get("error_class"), "library_not_found", r)
        err = r.get("error", "")
        searched, not_searched = _sections(err)
        self.assertEqual(searched, [f"{door.library_root()} {RESOLVED_LABEL}",
                                    f"{legacy} {LEGACY_LABEL}"])   # RED at 21d8ac41: the shadow inference
        self.assertEqual(not_searched, [f"{self.packaged} {PACKAGED_LABEL}"])
        self.assertIn("'general/<name>'", err)                      # prefix rule still taught
        self.assertNotIn(str(shadow), err)                           # RED at 21d8ac41: it named the un-probed shadow
        self.assertNoRecoveryCommand(err)                            # RED at 21d8ac41: "repair or remove"

    def test_discovery_only_miss_does_not_claim_packaged(self):
        # BLOCKER 1b: `library name=general/<name>` on empty private shelves ran the
        # DISCOVERY walk only — the same composer must keep that walk distinct from
        # an exact lookup and never claim the packaged root. Round 3 pinned a
        # `run with from=` command here; the ruling DELETES it (that command is
        # what comment 7484085531 followed into the shadow).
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
        self.assertEqual(r.get("hint"), STANDING_HINT)
        self.assertNoRecoveryCommand(err)                          # RED at 21d8ac41: the run-with command
        self.assertIsInstance(r.get("closest"), list)

    def test_denied_packaged_probe_keeps_the_typed_reply(self):
        # BLOCKER 3: models the reviewer's real mode-000 packaged dir on Python
        # <=3.13, where pathlib.Path.exists() RE-RAISES EACCES (3.14 suppresses it,
        # which is why a 3.14-only replay looked healthy). The round-3 composer
        # made its optional probes fail open; the ruling then removed the probes
        # along with the advice they fed, so the reply path stats packaged not at
        # all — this pin keeps the invariant: a denied packaged root still yields
        # the typed reply, never a traceback.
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
        self.assertNoRecoveryCommand(err)
        self.assertIsInstance(r.get("closest"), list)
        self.assertTrue(r.get("hint"))

    def test_combined_shadow_fixture_both_doors(self):
        # Comment 7484085531's COMBINED fixture: malformed private shadow at
        # library/general/decision-park.json, shipped starter intact, asked
        # through BOTH doors. RED at the held head: the discovery reply advertised
        # `run with from="general/decision-park"` — an ask the shadow intercepts,
        # so the advertised command returns library_not_found again and never
        # reaches the packaged copy — and the run-door reply carried the matching
        # repair instruction. GREEN at the narrowed head: BOTH replies name the
        # shadow that stopped them, list packaged under `not searched:`, and carry
        # no command to run.
        legacy, shadow = self._shadow_fixture()
        with patch.object(door._common, "launch_runs_root", return_value=legacy.parent):
            r_lib = door.act_library({"name": "general/decision-park"})
            r_run = door.act_run({"from": "general/decision-park"})
        for label, r in (("library name=", r_lib), ("run from=", r_run)):
            self.assertEqual(r.get("error_class"), "library_not_found", r)
            err = r.get("error", "")
            searched, not_searched = _sections(err)
            self.assertEqual(searched, [f"{door.library_root()} {RESOLVED_LABEL}",
                                        f"{legacy} {LEGACY_LABEL}"], label)
            self.assertEqual(not_searched, [f"{self.packaged} {PACKAGED_LABEL}"], label)
            self.assertIn(str(shadow), err, f"{label}: the shadow is not named")
            self.assertIn("invalid: not a JSON object", err, label)
            self.assertNoRecoveryCommand(err)
        # The two doors stay distinct: the listing says the walk it ran, the
        # lookup says the lookup it ran. Neither says what to do next.
        self.assertIn("listing", r_lib.get("error", ""))
        self.assertIn("no library graph named 'general/decision-park'", r_run.get("error", ""))

    def test_directory_on_the_resolved_path_names_the_probed_file(self):
        # est-orcj9.592 item 4 — THE PIN FOR THE FALLBACK ARM. A directory stands
        # at the resolved path (absurd input, but it is what a stray `mkdir`
        # leaves behind). The walk reads it and quarantines it, so the record
        # matches the ask; but `_lib_entry_path` answers None — a directory is not
        # a file — so the reply can only name the path THIS lookup probed, through
        # the fail-open `elif probed_paths and os.path.exists(...)` arm. Before
        # this case existed, deleting that whole arm left this file green: the
        # arm's only other route to a report is the `stuck and shelf_file` branch,
        # which a directory cannot reach.
        legacy = self._distinct_legacy()
        standing = door.library_root() / "general" / "decision-park.json"
        standing.mkdir(parents=True)
        (standing / "inner.json").write_text(json.dumps(dict(G, name="inner")))
        (self.packaged / "decision-park.json").write_text(json.dumps(dict(G, name="decision-park")))
        with patch.object(door._common, "launch_runs_root", return_value=legacy.parent):
            r = door.act_run({"from": "general/decision-park"})
        self.assertEqual(r.get("error_class"), "library_not_found", r)
        err = r.get("error", "")
        # Named by the probed path itself, and not by the directory's contents —
        # asserted FIRST so the mutation dies on this claim, not in the parser.
        self.assertIn(f"; the private {standing} shadowed this lookup", err)
        self.assertNotIn("inner.json", err)
        searched, not_searched = _sections(err)
        self.assertEqual(searched, [f"{door.library_root()} {RESOLVED_LABEL}",
                                    f"{legacy} {LEGACY_LABEL}"])
        self.assertEqual(not_searched, [f"{self.packaged} {PACKAGED_LABEL}"])
        self.assertNoRecoveryCommand(err)

    def test_standing_hint_is_pinned_whole(self):
        # Comment 7484085531, live acceptance: "deleting only the `workflow
        # library` half of the hint ... still passes". The hint is main's text and
        # pre-dates this PR, so the ruling keeps it — pinned byte-exact, on both
        # doors, so a half-deletion cannot survive.
        legacy = self._distinct_legacy()
        with patch.object(door._common, "launch_runs_root", return_value=legacy.parent):
            r_run = door.act_run({"from": "decision-park"})
            r_lib = door.act_library({"name": "decision-park"})
        for r in (r_run, r_lib):
            self.assertEqual(r.get("error_class"), "library_not_found", r)
            self.assertEqual(r.get("hint"), STANDING_HINT)


if __name__ == "__main__":
    unittest.main(verbosity=2)
