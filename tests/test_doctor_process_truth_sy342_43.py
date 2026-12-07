#!/usr/bin/env python3
"""est-sy342.43 (round 3, narrowed): doctor_version reports PROCESS truth
beside FILE truth, in one read, as version STRINGS — and nothing more.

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

Legs marked (RED at round-2 head) reproduce the reviewer's counterexamples
at 876608cedafcece4edfa913ea1fb05f7c94f5b30 and fail there; the lane receipt
records the transplant run.

The door under test is loaded from a MINI INSTALL (a temp dir holding copies
of the door's own modules + plugin.yaml), so serving-manifest and
selected-manifest fixtures are explicit and the real repo tree is never
touched.
"""
import importlib.machinery
import importlib.util
import json
import os
import re
import shutil
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent

MODULE_NAMES = {"__init__.py", "wfcommon.py", "wfstart.py", "orphan_watch.py"}

ok = True
def check(label, cond, detail=""):
    global ok
    print(("PASS " if cond else "FAIL ") + label + ("" if cond or not detail else f"  {detail}"))
    ok = ok and cond
def call(**a):
    return json.loads(hw.handle(a))


with tempfile.TemporaryDirectory(prefix=".tmp-dpt43-") as td:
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

    # Capture the stdlib loader's read path BEFORE the door imports anything:
    # the door must not patch it, not even briefly, so identity is checked
    # after every door load below (P9).
    loader_get_data_before = importlib.machinery.SourceFileLoader.get_data

    # A real deployment warms __pycache__ (the seat's ambient
    # PYTHONDONTWRITEBYTECODE must not make P7's warm leg vacuous). Restored
    # after P7; reading a cache is never flag-gated, only writing.
    _no_bc = sys.dont_write_bytecode
    sys.dont_write_bytecode = False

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
          "(exact 8-key field set — the five file-truth fields plus three process-"
          "truth fields, no digest fields; RED at round-2 head, which answered 10)",
          set(out) == {"live_version", "newest_packaged", "source_commit",
                       "source_repo", "drift", "door_version", "reload_note",
                       "door_matches_disk"}, repr(sorted(out)))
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
    # unpinned — mutating it to true passed 19/19; it dies here now.
    dirB = Path(td) / "selectedB"
    yaml_at(dirB, "name: hermes-workflows\n")   # a manifest with NO version line
    out = call(action="doctor_version", plugin_dir=str(dirB))
    note = out.get("reload_note") or ""
    check("P5a unversioned selected manifest: live_version null and door_matches_disk "
          "NULL — not true, not false (RED at round-2 head: true; a null fallback "
          "mutated to true dies here)",
          out.get("live_version") is None and out.get("door_matches_disk") is None,
          repr(out))
    check("P5b the note stays SILENT on an unknown selected version and never borrows "
          "the serving install's version into the answer (RED at round-2 head: the "
          "serving manifest here is 99.99.99 and the note warned about it)",
          note == "", repr(note))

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

    # ---------- 5) warm restart with bytecode caches answers TRUE, not null ----------
    # Reviewer round-2 finding 2, first counterexample: an ordinary second
    # process reading the SAME unchanged install with normal .pyc caches got
    # door_matches_disk:null at the round-2 head (get_data is never called on
    # a cache hit, so the recorder bound nothing and the boolean degraded to
    # unknown on a perfectly ordinary restart). Deterministic replay
    # IN-PROCESS: the first import wrote __pycache__ under
    # tmp (cache files are named for the requested MODULE name); put the
    # serving manifest back in step (so P7's expectation equals P3's), then
    # re-import the same install under the SAME module name — the caches are
    # fresh, CPython reuses them, no source read happens — and the unchanged
    # install must still read equal.
    yaml_at(tmp, versioned_yaml(code_version))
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
    check("P10 the README verb row and INSTALL state the limit, distinguish the two "
          "channels, and no longer claim the executed-bytes digest (RED at round-2 "
          "head: both surfaces claimed it)",
          "do not prove equal code" in row and "door_matches_disk" in row
          and "door_source_digest" not in row
          and "do not PROVE equal code" in install
          and "door_source_digest" not in install,
          repr(row[:160]))

sys.exit(0 if ok else 1)
