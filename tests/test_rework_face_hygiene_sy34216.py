#!/usr/bin/env python3
"""est-sy342.16 (#803 successor): rework-face hygiene — one shared ancestor
walk, no write-only face keys, and docs that tell the snapshot truth.

Legs (each RED on the pre-successor main, GREEN at this PR's head):
  A  NO PRIVATE ANCESTOR WALK: `_rework_ancestors` is gone from wf.py and BOTH
     round-chain intersection sites (`_rework_freeze_ids`, `_rework_pass`)
     call the validator's ONE shared walk, `wfcommon._after_closure`. A bare
     port of #803 — delete the def, rewire only `_rework_pass` — leaves
     `_rework_freeze_ids` (the #808 second call site) calling a deleted name:
     a NameError on every scheduler pass with an open rework round. The
     behavioural twin of this law is exercised by the drive below: the
     round-chain exemption runs on every re-drive (legs 1/2/5 of
     tests/test_rework_loop_459.py, leg A of tests/test_rework_bounded_790.py).

  B  NO WRITE-ONLY FACE KEYS: one real rework round (fake children, in-process
     `wf.main`) with TWO HOLDs before the approval — so all three snapshot
     saves run: the fixing->reviewing flip, the round advance, and the settle.
     The spy captures the ACTUAL COMMITTED face JSON after every save. No
     open face may carry a trimmed top-level key (`carrier` — the filename
     stem IS the carrier; `fp_rule_version`; `opened_at`), every `snapshot`
     must carry exactly `status`, the MF5 typed-abort proof the scheduler
     reads, and B5/B6 pin that the round-advance save really happened and
     that ITS snapshot is status-only — so reintroducing `snapshot.output`
     only at that site reddens the leg. Census on origin/main: zero readers
     of all five in wf.py/wfcommon.py/desktop/dashboard/scripts/docs.
  C  DOCS TELL THE STATUS TRUTH: references/grammar.md and the wf.py layout
     block say an open round carries the superseded carrier's committed
     STATUS (the typed-abort proof) — and the #804/#808 sentences of the
     rework paragraph survive the graft byte-identical on one physical line.
     C5 pins the compatibility rationale itself, in the changelog fragment
     and in this file's bytes: no reader requires any retired field and
     `status` is the only consumed snapshot key — never the false universal
     `.get`-based read claim (a guarded subscript reads `snapshot.status`
     at the reviewing branch).

  D  RESUME SAVES DROP THE RETIRED TRIO (PR #878 hold 1): a run hard-cut
     right after a MAIN-shaped round-2 face save, resumed at this head, must
     not re-serialize `carrier`/`fp_rule_version`/`opened_at` into the face —
     asserted on the actual committed JSON after EACH production save.
     `tests/test_rework_bounded_790.py` legs C and G own the cut-and-resume
     mechanics this leg rides.

Standalone script (no pytest): python3 tests/test_rework_face_hygiene_sy34216.py
"""
import ast
import importlib.util
import json
import os
import sys
import tempfile
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
SRC = (ROOT / "wf.py").read_text()

_spec_iso = importlib.util.spec_from_file_location(
    "wf_spawn_isolation_762_face_hygiene", Path(__file__).parent / "fixtures" / "wf_spawn_isolation_762.py")
assert _spec_iso and _spec_iso.loader
_iso = importlib.util.module_from_spec(_spec_iso)
_spec_iso.loader.exec_module(_iso)
pin_env = _iso.pin_env

FAKE = str(ROOT / "tests" / "fake")
assert os.path.exists(FAKE), "missing %s -- run from the repo checkout root" % FAKE

_spec_wf = importlib.util.spec_from_file_location("wf_face_hygiene", ROOT / "wf.py")
assert _spec_wf and _spec_wf.loader
wf = importlib.util.module_from_spec(_spec_wf)
_spec_wf.loader.exec_module(wf)
WFC = wf.wfcommon

TRIMMED_TOP = {"carrier", "opened_at", "fp_rule_version"}   # face-level write-only keys (census on
TRIMMED_SNAP = {"output", "round"}                          # origin/main: zero readers anywhere)

fails = 0
total = 0


def check(name, ok, detail=None):
    global fails, total
    total += 1
    print(("PASS " if ok else "FAIL ") + name + (f" — {detail}" if detail and not ok else ""))
    fails += 0 if ok else 1


def fn_def(tree, name):
    return next((n for n in tree.body
                 if isinstance(n, ast.FunctionDef) and n.name == name), None)


def calls_shared_walk(fn):
    """True iff `fn` contains a Call to wfcommon._after_closure."""
    return any(isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute)
               and n.func.attr == "_after_closure"
               and isinstance(n.func.value, ast.Name) and n.func.value.id == "wfcommon"
               for n in ast.walk(fn))


# ---------------------------------------------------------------- leg A
tree = ast.parse(SRC)
check("A1 wf.py carries no `_rework_ancestors` token anywhere",
      "_rework_ancestors" not in SRC)
check("A2 no module-level `_rework_ancestors` definition",
      fn_def(tree, "_rework_ancestors") is None)
for _fn in ("_rework_freeze_ids", "_rework_pass"):
    _d = fn_def(tree, _fn)
    check(f"A3 `{_fn}` still exists", _d is not None)
    check(f"A4 `{_fn}` routes through wfcommon._after_closure",
          _d is not None and calls_shared_walk(_d))


# ---------------------------------------------------------------- leg B
# The face dict is written by three snapshot sites and one open site inside
# `_rework_pass`. The snapshot is the MF5 typed-abort proof and needs ONE
# payload key — `status`: the compatibility invariant across crash/resume is
# that no reader requires any retired field (the reviewing branch guards its
# one subscript and consumes only `snapshot.status`), and a resumed runner
# sheds the retired top-level trio at its next save (leg D). The five
# trimmed keys had zero readers at the successor base (fresh census on
# origin/main). This leg drives one real loop (fix + review, TWO HOLDs before
# approval — so all three snapshot saves run: the flip, the round advance, and
# the settle) with the fake child and inspects the ACTUAL COMMITTED face JSON
# after EVERY production save.
def fresh_run(name, graph):
    root = Path(tempfile.mkdtemp(prefix="face_hygiene_"))
    runs = root / "workflows"
    r = runs / name
    r.mkdir(parents=True)
    (r / "graph.json").write_text(json.dumps({"nodes": graph}))
    (r / "run.json").write_text(json.dumps({"hermes_bin": FAKE, "concurrency": 4}))
    return root, runs


class Cut(RuntimeError):
    pass


def _cleanup_runner():
    if wf._LOCK_FD is not None:
        os.close(wf._LOCK_FD)
        setattr(wf, "_LOCK_FD", None)
    wf._EXIT_WRITTEN[0] = False


def _committed_face(run, nid):
    return json.loads(wf._rework_face_path(run, nid).read_text())


def _retired_in(face):
    bad = sorted(TRIMMED_TOP & set(face))
    snap = face.get("snapshot")
    if isinstance(snap, dict):
        bad += sorted(TRIMMED_SNAP & set(snap))
    return bad


captures = []
_real_save = wf._rework_face_save


def _spy_save(run, nid, face):
    _real_save(run, nid, face)
    captures.append(_committed_face(run, nid))   # committed bytes, not the argument


wf._rework_face_save = _spy_save
_root, _runs = fresh_run("hygiene_trim1", [
    {"id": "fix", "type": "agent", "goal": "FIXIT-work"},
    {"id": "review", "type": "agent", "after": ["fix"],
     "goal": "REVIEW b1 VERDICT-SEQ b1 HOLD=2 MUSTFIX=mf",
     "rework": {"to": "fix", "max_iters": 2}},
])
_env = pin_env(dict(os.environ, HERMES_HOME=str(_root)), _runs, home=_root)
_env["FAKE_LOG"] = str(_root / "fake.log")
_env["FAKE_PROMPT_LOG"] = str(_root / "prompts.log")
_env["FAKE_ATTEMPT_DIR"] = str(_root / "attempts")
if wf._LOCK_FD is not None:
    os.close(wf._LOCK_FD)
    setattr(wf, "_LOCK_FD", None)
wf._EXIT_WRITTEN[0] = False
with patch.dict(os.environ, _env, clear=True):
    wf.main("hygiene_trim1")
if wf._LOCK_FD is not None:
    os.close(wf._LOCK_FD)
    setattr(wf, "_LOCK_FD", None)

check("B1 the loop ran and settled (face lifecycle captured)",
      len(captures) >= 2 and
      WFC.run_state(_runs / "hygiene_trim1")["status"] == "done",
      f"captures={len(captures)}")
check("B2 at least one snapshot site wrote (a capture carries `snapshot`)",
      any("snapshot" in f for f in captures))
check("B3 no open face carries a write-only top-level key",
      all(not (TRIMMED_TOP & set(f)) for f in captures),
      next((sorted(TRIMMED_TOP & set(f)) for f in captures if TRIMMED_TOP & set(f)), None))
check("B4 every snapshot carries exactly the typed-abort proof `status`",
      all(set(f["snapshot"]) == {"status"} for f in captures if "snapshot" in f),
      next((f["snapshot"].keys() for f in captures
            if "snapshot" in f and set(f["snapshot"]) != {"status"}), None))
_nextround_saves = [f for f in captures
                    if f.get("phase") == "fixing" and "snapshot" in f]
check("B5 the next-round save (the round-advance site) actually occurred and rode the face",
      bool(_nextround_saves) and any(f.get("round") == 2 for f in _nextround_saves),
      _nextround_saves)
check("B6 the next-round save carries the status-only snapshot (no retired snapshot key)",
      all(set(f["snapshot"]) == {"status"} for f in _nextround_saves),
      next((f["snapshot"].keys() for f in _nextround_saves
            if set(f["snapshot"]) != {"status"}), None))


# ---------------------------------------------------------------- leg D
# PR #878 review hold 1 (resume writes): a face that main's next-round site
# saved carries the retired top-level trio, and a resumed runner that UPDATES
# that legacy face must not re-serialize them. This leg drives the same loop
# with two HOLDs before approval, hard-cuts right after the round-2 face
# save (the on-disk face is rewritten to main's byte shape: the trio plus
# snapshot.output/snapshot.round), and resumes at this head. It asserts on
# the ACTUAL committed face JSON after EACH production save of the resumed
# runner — not on final success and not on the face merely disappearing —
# that none of the five retired keys rides the bytes. Old faces stay
# readable; this is a drop at the next save, no migration, no reader rewrite.
wf._rework_face_save = _real_save          # leg B's spy is done
_droot, _druns = fresh_run("hygiene_resume1", [
    {"id": "fix", "type": "agent", "goal": "FIXIT-work"},
    {"id": "review", "type": "agent", "after": ["fix"],
     "goal": "REVIEW r1 VERDICT-SEQ r1 HOLD=2 MUSTFIX=mf",
     "rework": {"to": "fix", "max_iters": 2}},
])
_denv = pin_env(dict(os.environ, HERMES_HOME=str(_droot)), _druns, home=_droot)
_denv["FAKE_LOG"] = str(_droot / "fake.log")
_denv["FAKE_PROMPT_LOG"] = str(_droot / "prompts.log")
_denv["FAKE_ATTEMPT_DIR"] = str(_droot / "attempts")
_run_d = _druns / "hygiene_resume1"
_pre_cuts = []


def _spy_cut_save(run, nid, face):
    _real_save(run, nid, face)
    snap = _committed_face(run, nid)
    _pre_cuts.append(snap)
    if snap.get("phase") == "fixing" and snap.get("round", 0) >= 2 \
            and "snapshot" in snap:
        # the next-round save: re-shape the committed bytes into what main's
        # next-round site wrote, then die — the resumed runner continues
        # from exactly these bytes.
        snap["carrier"] = nid
        snap["fp_rule_version"] = wf.FP_RULE_VERSION
        snap["opened_at"] = "2026-12-08T00:00:00+00:00"
        snap["snapshot"] = dict(snap["snapshot"],
                                output={"verdict": "hold", "must_fix": ["mf#r2"]},
                                round=snap["round"] - 1)
        wf._rework_face_path(run, nid).write_text(
            json.dumps(snap, ensure_ascii=False, default=str))
        raise Cut("hard-cut after the main-shaped round-2 face save")


wf._rework_face_save = _spy_cut_save
_cleanup_runner()
with patch.dict(os.environ, _denv, clear=True):
    try:
        wf.main("hygiene_resume1")
    except Cut:
        pass
_cleanup_runner()
(_run_d / "runner_exit.json").unlink(missing_ok=True)   # no receipt on an abrupt exit
_face_at_cut = _committed_face(_run_d, "review")
check("D0 the face on disk at the cut is main-shaped (trio + snapshot.output/round)",
      TRIMMED_TOP <= set(_face_at_cut)
      and TRIMMED_SNAP <= set(_face_at_cut.get("snapshot") or {}),
      (sorted(_face_at_cut), sorted(_face_at_cut.get("snapshot") or {})))
check("D0b the run cut with a round open reads interrupted (the resume premise)",
      WFC.run_state(_run_d)["status"] == "interrupted",
      WFC.run_state(_run_d)["status"])

_resume_captures = []


def _spy_resume_save(run, nid, face):
    _real_save(run, nid, face)
    _resume_captures.append(_committed_face(run, nid))


wf._rework_face_save = _spy_resume_save
with patch.dict(os.environ, _denv, clear=True):
    wf.main("hygiene_resume1")
_cleanup_runner()
wf._rework_face_save = _real_save

check("D1 the resume drove past the legacy face: the flip save and the settle save both committed, the run settled done, the face dropped",
      len(_resume_captures) == 2
      and WFC.run_state(_run_d)["status"] == "done"
      and not (WFC.rework_face_dir(_run_d) / "review.json").exists(),
      (len(_resume_captures), WFC.run_state(_run_d)["status"]))
check("D2 no resumed save re-serialized a retired key (actual committed JSON after EACH save)",
      all(not _retired_in(f) for f in _resume_captures)
      and all(set(f["snapshot"]) == {"status"} for f in _resume_captures),
      next(((i, _retired_in(f)) for i, f in enumerate(_resume_captures)
            if _retired_in(f) or set(f.get("snapshot") or {}) != {"status"}), None))


# ---------------------------------------------------------------- leg C
# The docs must teach the trimmed truth: an open round carries the superseded
# carrier's committed STATUS (the typed-abort proof), not its commit — in the
# grammar AND in the layout block. The #804/#808 sentences of the rework
# paragraph (same-fixer freeze exemption, different-target rule,
# settle-invalidates-first + sibling re-derive rule) must survive byte-
# identical on the same physical line — this leg plus
# tests/test_docs_surface_drift.py is the graft's teeth.
GRAMMAR = (ROOT / "references" / "grammar.md").read_text()
NEW_SUB = ("an open round carries the superseded carrier's committed STATUS "
           "in the face's `snapshot` (the typed-abort proof) while its record "
           "is unlinked")
check("C1 grammar teaches the STATUS sub-clause", NEW_SUB in GRAMMAR)
check("C2 the stale 'carries the superseded commit' phrase is gone",
      "an open round carries the superseded commit in the face's" not in GRAMMAR)
_rw_lines = [ln for ln in GRAMMAR.splitlines() if "BONDED LOOP-BACK EDGE" in ln]
_rw_para = ""
if len(_rw_lines) == 1:
    _rw_all = GRAMMAR.splitlines()
    _rw_i = _rw_all.index(_rw_lines[0])
    _rw_parts = []
    for _ln in _rw_all[_rw_i:]:
        if not _ln.strip():
            break
        _rw_parts.append(_ln)
    # The law is wrapped at sentence ends to stay under read_file's 2,000-char
    # line cap; graft teeth read the whole paragraph, not one physical line.
    _rw_para = " ".join(" ".join(_rw_parts).split())
check("C3 the rework law is one paragraph (paragraph graft, not rewrite)",
      len(_rw_lines) == 1 and
      all(kept in _rw_para for kept in (
          "A SECOND freeze exception is same-fixer carriers",
          "A carrier reworking a DIFFERENT target stays frozen",
          "neither re-derive (settle's or an abort's unfreeze) touches a "
          "SIBLING carrier whose face is open")),
      f"rework lines={len(_rw_lines)}")
check("C4 the wf.py layout block teaches the STATUS truth",
      "the superseded carrier's committed STATUS" in SRC
      and "(the typed-abort proof) rides in the face" in SRC
      and "the superseded carrier commit rides" not in SRC)
_TRUTH = "no reader requires any retired field"   # the real compatibility invariant
_MARKER = "face read " + "is"                     # the false universal claim (split at
                                                  # the seam so this file never carries
                                                  # the marker its own bytes forbid)
_FRAG = ROOT / "changelog.d" / "878.md"
# Fold-safe source (v2.5.1 cut): the fragment is deleted when a release folds it into
# CHANGELOG.md, so after the fold the rationale is read from its folded bullet — the
# one top-level entry that opens "Rework-face hygiene (est-sy342.16". Same assertions.
def _rationale_source():
    if _FRAG.exists():
        return _FRAG.read_text()
    log = (ROOT / "CHANGELOG.md").read_text()
    hits = [b for b in log.split("\n- ") if b.startswith("Rework-face hygiene (est-sy342.16")]
    return hits[0].split("\n## ")[0] if len(hits) == 1 else ""
_frag_txt = _rationale_source()
_self_txt = Path(__file__).read_text()
check("C5 compat rationale states the true invariant in fragment and in this file's bytes",
      _TRUTH in _frag_txt and _TRUTH in _self_txt
      and _MARKER not in _frag_txt and _MARKER not in _self_txt,
      {"frag_truth": _TRUTH in _frag_txt, "self_truth": _TRUTH in _self_txt,
       "frag_marker": _MARKER in _frag_txt, "self_marker": _MARKER in _self_txt})

print(f"\n{total - fails}/{total} legs green")
sys.exit(1 if fails else 0)
