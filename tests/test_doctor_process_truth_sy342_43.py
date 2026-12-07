#!/usr/bin/env python3
"""est-sy342.43: doctor_version reports PROCESS truth beside FILE truth, and
answers "is the running door the code on disk?" by content digest.

The field (dogfood, seat install of a new main over an old dev tree): the verb
read only plugin.yaml/install.json from disk, so it answered live_version of
the NEW files while the serving process still ran the OLD code — and version
strings alone cannot tell two dev-tree installs of one version apart. The
acceptance this file drives:

1) one single read carries door_version (wfcommon.CODE_VERSION — what this
   process loaded) and the reload note when file and process versions differ,
   beside the file-truth fields;
2) the same read answers loaded-vs-disk by CONTENT: a sha256 digest of the
   door's own modules taken at import, compared with the same digest of those
   files as they now sit on disk (one boolean + both digests). Stdlib only, no
   new knob, bounded: the process leg hashes once at import; the verb rehashes
   on demand;
3) the swap test below — files changed under a loaded door say loaded != disk,
   untouched (or byte-identical re-written) files say equal;
4) the verb's description in the tool schema names which fields are file truth
   and which are process truth.

The door under test is loaded from a MINI INSTALL (a temp dir holding copies of
the door's own modules + plugin.yaml), so "swap the files under a loaded door"
means rewriting those copies after import — the real repo tree is never
touched.
"""
import hashlib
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

# The recipe the door implements, restated independently here so a refactor
# that silently changes what the digest covers goes red: sha256 fed, per file,
# name + NUL, then the byte length + NUL + the bytes (a file that cannot be
# read contributes the literal marker b"unreadable" + NUL in place of the
# length-and-bytes segment), files in ascending filename order (the names are
# distinct, so the order is TOTAL and install-path independent).
MODULE_NAMES = {"__init__.py", "wfcommon.py", "wfstart.py", "orphan_watch.py"}


def ref_digest(install_dir):
    h = hashlib.sha256()
    for name in sorted(MODULE_NAMES):
        p = install_dir / name
        try:
            data = p.read_bytes()
        except OSError:
            data = None
        h.update(name.encode("utf-8") + b"\0")
        if data is None:
            h.update(b"unreadable\0")
        else:
            h.update(str(len(data)).encode("utf-8") + b"\0")
            h.update(data)
    return h.hexdigest()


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
    spec = importlib.util.spec_from_file_location("hw43", str(tmp / "__init__.py"))
    hw = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(hw)
    import wf_test_isolation as _iso43
    _iso43.install(hw)

    # ---------- 1) process truth beside file truth, in the SAME single read ----------
    out = call(action="doctor_version", plugin_dir=str(tmp))
    check("P1 the verb answers door_version with what THIS process loaded",
          out.get("door_version") == code_version, repr(out.get("door_version")))
    check("P2 the read is one read: file truth and process truth share one payload "
          "(exact field set)",
          set(out) == {"live_version", "newest_packaged", "source_commit",
                       "source_repo", "drift", "door_version", "reload_note",
                       "door_matches_disk", "door_source_digest",
                       "disk_source_digest"}, repr(sorted(out)))
    check("P3 an untouched install says no reload note (file version == process version)",
          out.get("reload_note") == "", repr(out.get("reload_note")))

    # ---------- 2/3) loaded-vs-disk by CONTENT ----------
    check("P4 untouched files: door_matches_disk true, both digests equal the "
          "independently computed recipe digest",
          out.get("door_matches_disk") is True
          and out.get("door_source_digest") == out.get("disk_source_digest")
          == ref_digest(tmp), repr(out))

    frozen = out.get("door_source_digest")

    # swap a module's bytes UNDER the loaded door: the process keeps its loaded
    # code, so the disk leg must split from the frozen import-time leg.
    (tmp / "wfcommon.py").write_bytes(
        (tmp / "wfcommon.py").read_bytes() + b"\n# swapped under the loaded door\n")
    out = call(action="doctor_version", plugin_dir=str(tmp))
    check("P5 swapped files: door_matches_disk false",
          out.get("door_matches_disk") is False, repr(out.get("door_matches_disk")))
    check("P6 the process digest is frozen at import (hashed once, not per call); "
          "the disk digest is the bytes now on disk",
          out.get("door_source_digest") == frozen
          and out.get("disk_source_digest") == ref_digest(tmp) != frozen,
          repr((out.get("door_source_digest"), out.get("disk_source_digest"))))

    # a touch that changes nothing: content addressing, not mtime.
    (tmp / "wfcommon.py").write_bytes(
        (tmp / "wfcommon.py").read_bytes()[:-len(b"\n# swapped under the loaded door\n")])
    out = call(action="doctor_version", plugin_dir=str(tmp))
    check("P7 byte-identical rewrite: equal again (digest of CONTENT, not mtime)",
          out.get("door_matches_disk") is True
          and out.get("disk_source_digest") == frozen, repr(out.get("door_matches_disk")))

    # the digest covers the door's MODULES, not only its own file: swap a sibling.
    (tmp / "wfstart.py").write_bytes(
        (tmp / "wfstart.py").read_bytes() + b"\n# sibling swapped\n")
    out = call(action="doctor_version", plugin_dir=str(tmp))
    check("P8 a swapped sibling (not __init__.py) also flips the boolean",
          out.get("door_matches_disk") is False, repr(out.get("door_matches_disk")))
    (tmp / "wfstart.py").write_bytes(
        (tmp / "wfstart.py").read_bytes()[:-len(b"\n# sibling swapped\n")])

    # the covered set is the door's import-time module set, pinned so a newly
    # bound sibling forces a conscious update here rather than silent drift.
    check("P9 the digest covers exactly the door's own module set",
          {p.name for p in hw._DOOR_SOURCE_MODULES} == MODULE_NAMES,
          repr([str(p) for p in hw._DOOR_SOURCE_MODULES]))

    # ---------- 1 (cont.) the reload note fires on the version split ----------
    (tmp / "plugin.yaml").write_text(
        re.sub(r"(?m)^version:.*$", "version: 99.99.99",
               (tmp / "plugin.yaml").read_text()), encoding="utf-8")
    out = call(action="doctor_version", plugin_dir=str(tmp))
    note = out.get("reload_note") or ""
    check("P10 a newer plugin.yaml beside the old process: reload_note names the "
          "boundary and both versions",
          "RELOAD BOUNDARY" in note and code_version in note and "99.99.99" in note,
          repr(note))
    check("P11 the two channels are independent: the version note fired while the "
          "code on disk still equals the code loaded",
          out.get("door_matches_disk") is True, repr(out))
    check("P12 file truth still rides the same read and disagrees with process truth",
          out.get("live_version") == "99.99.99" and out.get("door_version") == code_version,
          repr(out))

    # ---------- 4) the verb's description names the split ----------
    desc = hw.WORKFLOW_PARAMS["properties"]["action"]["description"]
    clause = next((c for c in desc.split(";") if c.strip().startswith("doctor_version=")), "")
    check("P13 the schema's doctor_version clause says which fields are file truth "
          "and which are process truth",
          "file truth" in clause and "process truth" in clause
          and "door_matches_disk" in clause, repr(clause))

sys.exit(0 if ok else 1)
