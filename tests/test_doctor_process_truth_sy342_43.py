#!/usr/bin/env python3
"""est-sy342.43 (round 4, review of 936a7401): doctor_version reports PROCESS
truth beside FILE truth, in one read, as version STRINGS — and nothing more.

The field: the verb read only plugin.yaml/install.json from disk, so it
answered live_version of the NEW files while the serving process still ran
the OLD code. The narrowed reply (operator ruling after the second hold):

1) one single read carries door_version (wfcommon.CODE_VERSION — the version
   constant THIS process holds in memory; release tests pin it equal to
   plugin.yaml at each release) beside the five file-truth fields, and the
   reload note derives from the SAME manifest read the reply reports;
2) door_matches_disk is the version-equality boolean: true/false ONLY when
   both versions are known, null when the selected manifest carries no
   version — never answered by borrowing the serving install's version;
3) THE LIMIT is pinned in the docs surfaces: equal version strings do not
   prove equal code; a same-version dev-tree edit is invisible to this verb.
   No digest, no executed-bytes channel, and the door process patches NO
   import machinery — the round-2 loader recorder chased a P3 diagnostic
   verb into a process-wide side effect and is deleted.

Round 4 (review of head 936a7401) narrowed the ADVICE and hardened the
pins under one decision — the process channel may only claim, order, and
advise within what this call actually inspected and what this door can
prove:
  * a plugin_dir that is NOT the serving install must not order a healthy
    serving process to restart — the note names the inspected directory and
    conditions the restart advice on that directory serving the plugin
    (P12a);
  * a version the note cannot order (digit-run past CPython's integer-string
    cap) reports as divergent; the note never erases the reply (P11a/b/c);
  * the rollback step conditions door_matches_disk on the RESTORED door
    carrying the process channel (P10b) — published v2.4.1 answers with the
    file-truth fields only;
  * the read contract, the explicit JSON null, the warm-cache fixture, and
    the rollback instructions are pinned separately (P2b, P5a/P5d, P7warm,
    P10a/b/c) — the reviewer's round-4 mutants passed the round-3 legs.

Round 5 (review of head be54a418) closed the SCOPE hold and the fixture's
machine dependencies, under the operator's ruling (three items, nothing else):
  * the shared parser went back to main's bytes — requires_plugin_errors and
    version_handshake_error behave exactly as on main for every input — and the
    unorderable fold moved into the doctor lane's own note, witnessed by P13
    (version_tuple RAISES on a past-cap digit-run, as main does) and P13b (both
    shared callers raise), which are the RED-at-be54a418 legs for this item;
  * the selected dir is resolved ONCE before any read, so the manifest bytes,
    the sidecar and the restart advice all describe one target — witnessed by
    P12c (a symlinked plugin_dir is opened through its resolved target and the
    advice names that same directory), not by a timing fixture (the operator
    ruled the mid-call retarget race a follow-up and told this pass not to test
    it);
  * the unorderable legs pin their own precondition: P11b sets the
    integer-string conversion cap inside the fixture instead of trusting the
    machine default (the round-3 hold found that disabling the cap made P11b
    alone fail), and P11a/P12a carry the one-line assertions that kill the
    reviewer's surviving mutations (drop source_commit on the unorderable
    reply; append the unconditional restart advice to a conditional note).

Round 6 (review of head a2b3ff5a, operator closing ruling: two items, nothing
else): the one resolved target is resolved STRICTLY, so a plugin_dir carrying a
missing component (`stagin/../current`) or a dangling alias
(`old-staging/../current` -> an already-removed directory) answers the plain
`no plugin.yaml under …` reply exactly as fresh main does — the non-strict
resolve collapsed those components lexically onto the healthy sibling `current`
and reported its eight facts for a path whose plugin.yaml stat fails with
ENOENT in every tree. Witnessed by P14/P14b (RED at a2b3ff5a), with P14c the
walkable-`..` control and P12c kept as the valid-alias control. The other item
is the PR title, which still named the deleted digest mechanism — no code.

Round 7 (closing pass at head 9080510, operator ruling: the lane closes on
one item): the ENOTDIR sibling of the round-6 ENOENT case. On CPython
3.11/3.12 resolve(strict=True) collapses `<file>/..` before proving `<file>`
is a directory, so `root/staging-file/../current` (staging-file an ordinary
file) reported `current`'s facts on the supported floor interpreters where
main refuses. The verb now performs main's own first act — the plugin.yaml
stat of the path AS GIVEN — before resolving, and resolves once after.
Witnessed by P14d.

Legs marked (RED at the round-3 head) fail at
936a7401b37f7d0a3d04dc8196d729d21c26906a; legs P12c, P13 and P13b are RED at the
round-4 head be54a418872751304d646cdc83cb1848f46566f5, legs P14 and P14b
are RED at the round-5 head a2b3ff5a38d321723205525bd970c438f1e0368c, and leg
P14d is RED at the round-6 head 9080510decb004af174cec5ef53ac449eba91758 but
only under CPython 3.11.15/3.12.13 — on 3.13+ the kernel itself refuses the
walk, so the red proof must run on the declared floor interpreters — green
here — they are this pass's evidence that each ruling item was actually broken
before it was fixed. legs marked (RED at round-2 head)
reproduce the reviewer's counterexamples at
876608cedafcece4edfa913ea1fb05f7c94f5b30 and stay for the regression
history. The receipt records the transplant and mutation runs.

The door under test is loaded from a MINI INSTALL (a temp dir holding copies
of the door's own modules + plugin.yaml), so serving-manifest and
selected-manifest fixtures are explicit and the real repo tree is never
touched.
"""
import builtins
import importlib.machinery
import importlib.util
import io
import json
import os
import re
import shutil
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent

MODULE_NAMES = {"__init__.py", "wfcommon.py", "wfstart.py", "orphan_watch.py",
                "notice_spool.py"}  # est-i9bn0 H: __init__.py binds it at import

ok = True
def check(label, cond, detail=""):
    global ok
    print(("PASS " if cond else "FAIL ") + label + ("" if cond or not detail else f"  {detail}"))
    ok = ok and cond
def call(**a):
    return json.loads(hw.handle(a))


with tempfile.TemporaryDirectory(prefix=".tmp-dpt43-") as td:
    # Round 5 (ruling item 2): the door binds the selected dir to ONE resolved
    # target before reading it, so the fixture resolves its own root once too.
    # Every expected path below then matches the resolved path the door records
    # even on a host whose temp root is a symlink (otherwise the counted-open
    # and advice-names-the-dir legs compare an unresolved string against the
    # resolved one and fail for the wrong reason).
    td = str(Path(td).resolve())
    tmp = Path(td) / "install"
    tmp.mkdir()
    for name in MODULE_NAMES:
        shutil.copyfile(ROOT / name, tmp / name)
    shutil.copyfile(ROOT / "plugin.yaml", tmp / "plugin.yaml")
    code_version = re.search(r'^CODE_VERSION = "([\d.]+)"',
                             (tmp / "wfcommon.py").read_text(), re.M).group(1)

    home = Path(td) / "home"
    home.mkdir()
    os.environ["HERMES_HOME"] = str(home)
    os.environ["WF_RUNS_ROOT"] = str(home / "workflows")

    def versioned_yaml(version):
        return re.sub(r"(?m)^version:.*$", f"version: {version}",
                      (ROOT / "plugin.yaml").read_text(encoding="utf-8"))

    def yaml_at(dirp, text):
        dirp.mkdir(parents=True, exist_ok=True)
        (dirp / "plugin.yaml").write_text(text, encoding="utf-8")

    def call_counting_manifest_reads(**a):
        """Call the verb with the open() the door uses spied; return
        (payload, [manifest paths opened]). pathlib routes Path.open through
        io.open looked up at call time, so both bindings are wrapped."""
        reads = []
        real_io, real_bi = io.open, builtins.open
        def spy(file, *rest, **kw):
            name = str(file)
            if name.endswith("plugin.yaml") or name.endswith("install.json"):
                reads.append(name)
            return real_io(file, *rest, **kw)
        io.open = builtins.open = spy
        try:
            out = json.loads(hw.handle(a))
        finally:
            io.open, builtins.open = real_io, real_bi
        return out, reads

    # Capture the stdlib loader's read path BEFORE the door imports anything:
    # the door must not patch it, not even briefly, so identity is checked
    # after every door load below (P9).
    loader_get_data_before = importlib.machinery.SourceFileLoader.get_data

    # A real deployment warms __pycache__ (the seat's ambient
    # PYTHONDONTWRITEBYTECODE and PYTHONPYCACHEPREFIX must not make P7's warm
    # leg vacuous — a prefix redirects caches OUT of the install tree, so the
    # warm fixture would silently never be warm). Restored after P7; reading a
    # cache is never flag-gated, only writing.
    _no_bc = sys.dont_write_bytecode
    _prefix_saved = sys.pycache_prefix
    sys.dont_write_bytecode = False
    sys.pycache_prefix = None

    spec = importlib.util.spec_from_file_location("hw43", str(tmp / "__init__.py"))
    hw = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(hw)
    import wf_test_isolation as _iso43
    _iso43.install(hw)

    # ---------- 1) process truth beside file truth, in the SAME single read ----------
    out = call(action="doctor_version", plugin_dir=str(tmp))
    check("P1 the verb answers door_version with the constant THIS process holds",
          out.get("door_version") == code_version, repr(out.get("door_version")))
    check("P2 the read is one read: file truth and process truth share one payload "
          "(exact 9-key field set — the five file-truth fields plus three process-"
          "truth fields plus the est-sy342.110 knobs report, no digest fields; RED "
          "at round-2 head, which answered 10)",
          set(out) == {"live_version", "newest_packaged", "source_commit",
                       "source_repo", "drift", "door_version", "reload_note",
                       "door_matches_disk", "knobs"}, repr(sorted(out)))
    _out2b, _reads2b = call_counting_manifest_reads(action="doctor_version",
                                                    plugin_dir=str(tmp))
    check("P2b one read, COUNTED: the selected plugin.yaml was opened exactly once "
          "and no other manifest was opened at all (RED under the reviewer's round-4 "
          "P2 mutant: a second manifest read passed 18/18 — the field-set pin has no "
          "teeth on read count)",
          _reads2b == [str(tmp / "plugin.yaml")], repr(_reads2b))
    check("P3 untouched install, both versions known and equal: no reload note, "
          "door_matches_disk true",
          out.get("reload_note") == "" and out.get("door_matches_disk") is True,
          repr(out))

    # ---------- 2) the version split flips the boolean and fires the note ----------
    yaml_at(tmp, versioned_yaml("99.99.99"))
    out = call(action="doctor_version", plugin_dir=str(tmp))
    note = out.get("reload_note") or ""
    check("P4a a newer plugin.yaml beside the old process: reload_note names the "
          "boundary and both versions",
          "RELOAD BOUNDARY" in note and code_version in note and "99.99.99" in note,
          repr(note))
    check("P4b known versions that differ: door_matches_disk FALSE (RED at round-2 "
          "head: the content-digest boolean said TRUE here — files were content-"
          "unchanged while the two version channels split. The narrowed verb "
          "compares the two reported strings, so boolean and note can never tell "
          "two stories)",
          out.get("door_matches_disk") is False, repr(out.get("door_matches_disk")))
    check("P4c the two channels report independently: file truth 99.99.99, process "
          "truth still the loaded constant",
          out.get("live_version") == "99.99.99" and out.get("door_version") == code_version,
          repr(out))

    # ---------- 3) unknown file version: no answer, never a borrowed one ----------
    # Reviewer round-2 finding 1 + finding 3: a present selected plugin.yaml with
    # no version line gave live_version:null plus a reload warning about the
    # SERVING manifest's version (an explicit None was conflated with "omitted"),
    # and the digest boolean confirmed true. The null fallback itself was
    # unpinned — mutating it to true passed 19/19; it dies here. Round 4: the
    # null must be an EXPLICIT JSON null — the round-3 legs passed a mutant that
    # simply omitted the field.
    dirB = Path(td) / "selectedB"
    yaml_at(dirB, "name: hermes-workflows\n")   # a manifest with NO version line
    out = call(action="doctor_version", plugin_dir=str(dirB))
    note = out.get("reload_note") or ""
    check("P5a unversioned selected manifest: live_version null and door_matches_disk "
          "PRESENT as an explicit JSON null — not true, not false, not omitted (RED "
          "at round-2 head: true; RED under the reviewer's round-4 omission mutant: "
          "the key vanished and .get() still said None)",
          out.get("live_version") is None and "door_matches_disk" in out
          and out["door_matches_disk"] is None,
          repr(out))
    check("P5b the note stays SILENT on an unknown selected version and never borrows "
          "the serving install's version into the answer (RED at round-2 head: the "
          "serving manifest here is 99.99.99 and the note warned about it)",
          note == "", repr(note))
    _out5d, _reads5d = call_counting_manifest_reads(action="doctor_version",
                                                    plugin_dir=str(dirB))
    check("P5d the selected read never touches the serving install: dirB's "
          "plugin.yaml opened exactly once, the SERVING plugin.yaml zero times "
          "(RED under the reviewer's second-read mutant shape — a borrowed read is "
          "invisible to a field-set pin)",
          _reads5d.count(str(dirB / "plugin.yaml")) == 1
          and str(tmp / "plugin.yaml") not in _reads5d, repr(_reads5d))

    # ---------- 4) the note derives from the REPORTED read, both directions ----------
    # (kept from round 2 — these pin the same-manifest fix and pass at both heads)
    # reported manifest newer, serving manifest agrees -> the note MUST fire
    yaml_at(tmp, versioned_yaml(code_version))
    yaml_at(dirB, versioned_yaml("99.99.99"))
    out = call(action="doctor_version", plugin_dir=str(dirB))
    note = out.get("reload_note") or ""
    check("P6a a split manifest under plugin_dir fires the note off the REPORTED "
          "file version (live_version=99.99.99 vs the loaded version; no note would "
          "be a false 'no boundary')",
          out.get("live_version") == "99.99.99"
          and "RELOAD BOUNDARY" in note and "99.99.99" in note and code_version in note,
          repr(out))
    # reported manifest agrees with the process, serving manifest diverges -> SILENT
    yaml_at(tmp, versioned_yaml("99.99.99"))
    yaml_at(dirB, versioned_yaml(code_version))
    out = call(action="doctor_version", plugin_dir=str(dirB))
    check("P6b an unrelated serving-manifest split cannot warn about a version the "
          "reply does not report (live_version == door_version -> no note)",
          out.get("live_version") == code_version
          and out.get("door_version") == code_version
          and out.get("reload_note") == "", repr(out))
    check("P6c omission still keeps the #509 serving-install meaning: the no-argument "
          "door_reload_note() reads THIS install's manifest (the serving manifest here "
          "is the diverged 99.99.99)",
          "RELOAD BOUNDARY" in (hw._common.door_reload_note() or ""),
          repr(hw._common.door_reload_note()))

    # ---------- 4b) round 4: the note cannot out-rank its own evidence ----------
    # P11/P12: the unorderable-version precondition is the interpreter's
    # integer-string CONVERSION CAP, so the fixture sets it (64 digits) rather
    # than trusting a machine default — the round-3 hold showed this leg going
    # red or green on `sys.set_int_max_str_digits(0)` alone. An interpreter
    # with no cap at all (<3.11) has no ValueError to catch, so the same reply
    # shape is pinned through a version whose last component is empty, which
    # version_tuple refuses on every interpreter.
    _set_cap = getattr(sys, "set_int_max_str_digits", None)
    _prev_cap = sys.get_int_max_str_digits() if _set_cap else None
    unorderable = "9" * 4400
    if _set_cap is None:
        unorderable = "99.99."            # version_tuple -> None, cap or no cap
    else:
        _set_cap(640)
    try:
        dirC = Path(td) / "selectedC"
        yaml_at(dirC, versioned_yaml(unorderable))
        try:
            out11 = call(action="doctor_version", plugin_dir=str(dirC))
            crash11 = ""
        except Exception as e:                    # the round-3 head lands here
            out11, crash11 = {}, repr(e)
        # P13 (scope): the shared parser and the shared handshake keep MAIN's
        # behavior for this same input — they raise. Round 4 folded the
        # ValueError inside version_tuple itself, which silently turned a
        # requires_plugin refusal into a None elsewhere in the lane's blast
        # radius; RED at the round-4 head, green from round 5 because the fold
        # lives in door_reload_note (the reply legs below pin that outcome).
        # Skipped where the interpreter has no cap to exceed (<3.11), the same
        # shape test_door_ux_509's R3 uses.
        if _set_cap is None:
            print("skip P13/P13b: no integer-string cap on this interpreter "
                  "(the reply shape is still pinned through an unparseable version)")
        else:
            try:
                hw._common.version_tuple(unorderable)
                raised = ""
            except ValueError as e:
                raised = repr(e)
            check("P13 the shared version_tuple keeps main's past-cap behavior (it "
                  "RAISES; the fold belongs to the doctor's note, not to the shared "
                  "parser — RED at the round-4 head, which swallowed it and refused "
                  "requires_plugin differently than main)",
                  bool(raised), "no ValueError — the shared helper swallowed it")
            try:
                hw._common.requires_plugin_errors({"requires_plugin": unorderable})
                _rpe_raised, _rpe_note = False, "no ValueError"
            except ValueError as e:
                _rpe_raised, _rpe_note = True, ""
            try:
                hw._common.version_handshake_error(unorderable, code_version)
                hs_raised = False
            except ValueError:
                hs_raised = True
            check("P13b both shared callers of the parser keep main's past-cap "
                  "behavior: requires_plugin_errors raises (main crashed too — the "
                  "fold turned it into a NAMED validation error main never returned) "
                  "and version_handshake_error raises rather than reading the past-cap "
                  "requirement as 'no requirement stated' (None = arm the run)",
                  hs_raised and bool(_rpe_raised), _rpe_note)
    finally:
        if _set_cap is not None:
            _set_cap(_prev_cap)
    note11 = out11.get("reload_note") or ""
    check("P11a an unorderable manifest version (digit-run past the CPython "
          "integer-string cap) still returns the WHOLE reply — a diagnostic note "
          "must not erase provenance (RED at the round-3 head: ValueError dropped all "
          "eight fields)",
          crash11 == "" and out11.get("live_version") == unorderable
          and set(out11) == {"live_version", "newest_packaged", "source_commit",
                             "source_repo", "drift", "door_version", "reload_note",
                             "door_matches_disk", "knobs"}
          and out11.get("newest_packaged") is None
          and out11.get("source_repo") is None and "drift" in out11
          and out11.get("door_version") == code_version, crash11 or repr(out11))
    check("P11b the split reports as divergent (ordering unavailable) — named, not "
          "silent, not a crash (RED at the round-3 head: the reply died; the cap is set by "
          "this fixture, not by the machine default)",
          "RELOAD BOUNDARY" in note11 and "divergent" in note11, repr(note11[:200]))
    check("P11c both versions known and unequal: door_matches_disk false even when "
          "they cannot be ordered (RED at the round-3 head: the reply died)",
          out11.get("door_matches_disk") is False, repr(out11.get("door_matches_disk")))
    yaml_at(dirB, versioned_yaml("99.99.99"))   # dirB is NOT this door's install dir
    out12 = call(action="doctor_version", plugin_dir=str(dirB))
    note12 = out12.get("reload_note") or ""
    check("P12a inspecting a plugin_dir that is not the serving install names that "
          "directory and CONDITIONS the restart advice (RED at the round-3 head: an "
          "uninstalled dir told a healthy serving process to restart on advice no "
          "reload could follow)",
          "RELOAD BOUNDARY" in note12 and str(dirB) in note12
          and "only if" in note12
          and "restart/reload the process that serves the plugin" not in note12,
          repr(note12))
    note12s = call(action="doctor_version").get("reload_note") or ""  # default dir == THIS install
    check("P12b the serving install's own split keeps the unconditional #509 advice "
          "byte-for-byte (the banner shape P6c and test_door_ux_509 pin)",
          "RELOAD BOUNDARY" in note12s
          and "restart/reload the process that serves the plugin" in note12s
          and "only if" not in note12s, repr(note12s))
    # ---------- 4c) ONE target: a symlinked plugin_dir is READ and ADVISED as
    # its resolved directory (round 5, ruling item 2). This is not a retarget
    # race — no timing, nothing moves mid-call; it pins that the manifest bytes,
    # the sidecar and the advice all come from the one resolved path. RED at the
    # round-4 head, which read through the LINK (so the recorded open was the
    # link's spelling and the note named the link) while classifying with a
    # SECOND resolve taken after the reads — the two could disagree about which
    # directory the sentence was about.
    linkD = Path(td) / "selectedD-link"
    linkD.symlink_to(dirB, target_is_directory=True)
    out12c, _reads12c = call_counting_manifest_reads(action="doctor_version",
                                                      plugin_dir=str(linkD))
    note12c = out12c.get("reload_note") or ""
    check("P12c a symlinked plugin_dir is read through its RESOLVED target and the "
          "advice names that same resolved directory (one target for bytes, sidecar "
          "and sentence)",
          out12c.get("live_version") == "99.99.99"
          and _reads12c == [str(dirB / "plugin.yaml")]
          and str(dirB) in note12c and str(linkD) not in note12c
          and "only if" in note12c,
          f"reads={_reads12c} live={out12c.get('live_version')!r} note={note12c!r}")
    yaml_at(dirB, versioned_yaml(code_version))

    # ---------- 4d) UNWALKABLE plugin_dir answers as main answers (round 6,
    # review of a2b3ff5a): `no plugin.yaml under <the path as given>`. The
    # round-5 binding resolved NON-STRICTLY, which collapses a missing
    # component (`stagin/..`) and a dangling-alias component
    # (`old-staging/..` -> an already-removed directory) LEXICALLY onto the
    # sibling `current` — the verb then reported that healthy install's eight
    # facts for a path whose plugin.yaml stat fails with ENOENT in every tree,
    # where fresh main replied `no plugin.yaml under …`. A path the kernel can
    # walk (`staging/../current`, staging exists) is not such a case: strict
    # resolution refuses unwalkable paths, not `..` itself (P14c), and P12c
    # stays the valid-alias positive control. Round 7: a NON-DIRECTORY
    # component (`staging-file/..`, an ordinary file) fails the walk with
    # ENOTDIR, but only 3.13+ refuses it in resolve(strict=True) — so the
    # door stats the as-given manifest first and P14d pins that case.
    root43 = Path(td) / "root43"
    yaml_at(root43 / "current", versioned_yaml(code_version))
    _gone = root43 / "staging-gone"
    _gone.mkdir()
    (root43 / "old-staging").symlink_to(_gone, target_is_directory=True)
    _gone.rmdir()                      # the alias dangles: target already removed
    _missing_path = str(root43 / "stagin" / ".." / "current")
    out14 = call(action="doctor_version", plugin_dir=_missing_path)
    check("P14 a plugin_dir with a MISSING component (stagin/../current) answers the "
          "plain missing-manifest reply naming the path as given — the sibling "
          "install's healthy facts would be a false match (RED at a2b3ff5a: the "
          "non-strict resolve collapsed the missing component lexically onto "
          "current)",
          out14 == {"error": f"no plugin.yaml under {_missing_path}"}, repr(out14))
    _dangling_path = str(root43 / "old-staging" / ".." / "current")
    out14b = call(action="doctor_version", plugin_dir=_dangling_path)
    check("P14b the same shape through a DANGLING ALIAS (old-staging -> a removed "
          "directory) answers the same reply (RED at a2b3ff5a: the dangling "
          "component also collapsed onto current)",
          out14b == {"error": f"no plugin.yaml under {_dangling_path}"},
          repr(out14b))
    (root43 / "staging-file").write_text("an ordinary file\n")
    _enotdir_path = str(root43 / "staging-file" / ".." / "current")
    out14d = call(action="doctor_version", plugin_dir=_enotdir_path)
    check("P14d the same shape through a NON-DIRECTORY component (staging-file is an "
          "ordinary FILE) answers the same reply (RED at 9080510 under CPython "
          "3.11.15/3.12.13: there resolve(strict=True) collapses <file>/.. before "
          "proving <file> is a directory, so the sibling install's healthy facts "
          "were reported; 3.13+ refuses the walk in the kernel, so the leg is green "
          "there for the kernel's reason, not the door's)",
          out14d == {"error": f"no plugin.yaml under {_enotdir_path}"}, repr(out14d))
    (root43 / "staging").mkdir()       # an EXISTING directory: the .. is walkable
    _walkable_path = str(root43 / "staging" / ".." / "current")
    out14c = call(action="doctor_version", plugin_dir=_walkable_path)
    check("P14c a WALKABLE .. (staging exists) still resolves and reports the healthy "
          "install — strict resolution, used once, binds one walked target "
          "(control; P12c pins the alias read)",
          out14c.get("live_version") == code_version
          and out14c.get("door_matches_disk") is True, repr(out14c))

    # ---------- 5) warm restart with bytecode caches answers TRUE, not null ----------
    # Reviewer round-2 finding 2, first counterexample: an ordinary second
    # process reading the SAME unchanged install with normal .pyc caches got
    # door_matches_disk:null at the round-2 head (get_data is never called on
    # a cache hit, so the recorder bound nothing and the boolean degraded to
    # unknown on a perfectly ordinary restart). Deterministic replay
    # IN-PROCESS: the first import wrote __pycache__ under
    # tmp (PEP 3147: cache files are named from the source filename — the
    # entrypoint lands as __init__.cpython-NN.pyc, siblings by module stem);
    # put the
    # serving manifest back in step (so P7's expectation equals P3's), then
    # re-import the same install under the SAME module name — the caches are
    # fresh, CPython reuses them, no source read happens — and the unchanged
    # install must still read equal. Round 4: the fixture is ASSERTED warm
    # first — the reviewer's mutant "disabling cache creation also passed"
    # means an unstated-warm warm leg pins nothing.
    yaml_at(tmp, versioned_yaml(code_version))
    _pycs = {p.name.split(".")[0] for p in (tmp / "__pycache__").glob("*.pyc")}
    check("P7warm the bytecode-cache fixture is actually warm: the first load wrote "
          ".pyc files for the door entrypoint AND its first sibling import (PEP 3147 "
          "names the entrypoint cache by file stem — __init__; RED under the "
          "reviewer's round-4 mutant 'disabling cache creation also passed')",
          {"__init__", "wfcommon"} <= _pycs, repr(sorted(_pycs)))
    spec_w = importlib.util.spec_from_file_location("hw43", str(tmp / "__init__.py"))
    hw_w = importlib.util.module_from_spec(spec_w)
    spec_w.loader.exec_module(hw_w)
    import wf_test_isolation as _iso43w
    _iso43w.install(hw_w)
    out_w = json.loads(hw_w.handle(dict(action="doctor_version", plugin_dir=str(tmp))))
    check("P7 bytecode-cache WARM re-import of an unchanged install: door_matches_disk "
          "true and no note — identical to the cold reply P3 (RED at round-2 head: "
          "null — an unchanged restart became 'unknown' merely because CPython "
          "reused its cache)",
          out_w.get("door_matches_disk") is True and out_w.get("reload_note") == "",
          repr(out_w))
    sys.dont_write_bytecode = _no_bc
    sys.pycache_prefix = _prefix_saved

    # ---------- 6) the door patches NO import machinery ----------
    # Reviewer round-2 scope finding: the loader recorder was a process-wide
    # hook; overlapping door imports left a stale recorder and an UNRELATED
    # import died with NameError: _door_exec_bytes. The mechanism is deleted;
    # these legs make its return impossible to re-introduce quietly.
    door_src = (ROOT / "__init__.py").read_text(encoding="utf-8")
    check("P8a the shipped door source contains no loader patch at all — no "
          "'importlib.machinery', no 'SourceFileLoader', no get_data assignment "
          "(RED at round-2 head, whose __init__.py named all three)",
          "importlib.machinery" not in door_src
          and "SourceFileLoader" not in door_src
          and not re.search(r"\bget_data\s*=", door_src))
    unrelated = Path(td) / "unrelated_mod.py"
    unrelated.write_text("VALUE = 43\n", encoding="utf-8")
    u_spec = importlib.util.spec_from_file_location("hw43_unrelated", str(unrelated))
    u_mod = importlib.util.module_from_spec(u_spec)
    imported_ok = True
    try:
        u_spec.loader.exec_module(u_mod)
        imported_ok = u_mod.VALUE == 43
    except Exception as e:
        imported_ok = False
        print("  unrelated import error:", repr(e))
    check("P8b an unrelated module loaded AFTER the door imports compiles and runs "
          "cleanly (the reviewer's NameError shape)", imported_ok)
    check("P8c SourceFileLoader.get_data is still the object that existed before "
          "any door import: no net patch survives from either door",
          importlib.machinery.SourceFileLoader.get_data is loader_get_data_before)

    # ---------- 7) the docs surfaces state the limit and dropped the old claims ----------
    # Reviewer round-2 finding 4: the executed-byte claims, the reload-note
    # guarantee, and the rollback expectation of `true` did not hold under the
    # probes. The narrowed verb must not CLAIM them, and must state the limit.
    # Round 4 splits the docs pins — one combined leg let a mutant delete the
    # rollback caveat or drop the README channel distinction and still pass.
    desc = hw.WORKFLOW_PARAMS["properties"]["action"]["description"]
    clause = next((c for c in desc.split(";") if c.strip().startswith("doctor_version=")), "")
    check("P9a the schema's doctor_version clause names both field groups, names "
          "door_matches_disk, states the string-equality limit, and DROPS the "
          "digest-field claims the narrowed verb no longer makes (RED at round-2 "
          "head: it named door_source_digest/disk_source_digest and claimed "
          "executed-bytes content addressing)",
          "file truth" in clause and "process truth" in clause
          and "door_matches_disk" in clause
          and "do not prove equal code" in clause and "invisible" in clause
          and "door_source_digest" not in clause
          and "disk_source_digest" not in clause,
          repr(clause[:200]))
    doc = hw.act_doctor_version.__doc__ or ""
    check("P9b the verb docstring states the limit and carries no digest/executed-"
          "byte claims (RED at round-2 head on both halves)",
          "do not PROVE equal code" in doc and "invisible" in doc
          and "digest" not in doc.lower(),
          repr(doc[-160:]))
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    row = next((ln for ln in readme.splitlines() if ln.startswith("| `doctor_version`")), "")
    install = (ROOT / "INSTALL.md").read_text(encoding="utf-8")
    m_rb = re.search(r"(?ms)^## Rollback\b.*?(?=^## \S)", install)
    rb_flat = " ".join((m_rb.group(0) if m_rb else "").split())
    check("P10a the README verb row states the limit, names door_matches_disk, and "
          "keeps the FILE-truth/PROCESS-truth channel distinction (RED under the "
          "reviewer's round-4 P10 mutant: the row loses the distinction while the "
          "limit sentence survives elsewhere)",
          "do not prove equal code" in row and "door_matches_disk" in row
          and "FILE truth" in row and "PROCESS truth" in row
          and "door_source_digest" not in row,
          repr(row[:160]))
    check("P10b the rollback step CONDITIONS door_matches_disk on the restored door "
          "carrying the process channel, says a legacy restore's missing field is "
          "'not a failed check', and directs checking the loaded version when "
          "reported (RED at the round-3 head: it promised '`door_matches_disk` reads true "
          "for the restored install' unconditionally — the reviewer restored "
          "published v2.4.1 and got the five file-truth fields, drift:false, and NO "
          "such field)",
          "predates" in rb_flat and "not a failed check" in rb_flat
          and "LOADED version" in rb_flat
          and "`door_matches_disk` reads true for the restored install" not in rb_flat,
          rb_flat[:200])
    check("P10c INSTALL states the string-equality limit and carries no digest "
          "claims (kept from round 3)",
          "do not PROVE equal code" in install and "door_source_digest" not in install,
          repr(install[:120]))

sys.exit(0 if ok else 1)
