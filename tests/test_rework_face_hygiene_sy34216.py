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
     `wf.main`) captures every face the pass saves — no open face may carry a
     trimmed top-level key (`carrier` — the filename stem IS the carrier;
     `fp_rule_version`; `opened_at`) and every `snapshot` must carry exactly
     `status`, the MF5 typed-abort proof the scheduler reads. Census on
     origin/main: zero readers of all five in wf.py/wfcommon.py/desktop/
     dashboard/scripts/docs.
  C  DOCS TELL THE STATUS TRUTH: references/grammar.md and the wf.py layout
     block say an open round carries the superseded carrier's committed
     STATUS (the typed-abort proof) — and the #804/#808 sentences of the
     rework paragraph survive the graft byte-identical on one physical line.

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
# payload key — `status` (read at the reviewing branch and carried across
# crash/resume as superset bytes: every face read is .get-based). The five
# trimmed keys had zero readers at the successor base (fresh census on
# origin/main). This leg drives one real loop (fix + review, HOLD once,
# approve) with the fake child and inspects EVERY face the pass wrote.
def fresh_run(name, graph):
    root = Path(tempfile.mkdtemp(prefix="face_hygiene_"))
    runs = root / "workflows"
    r = runs / name
    r.mkdir(parents=True)
    (r / "graph.json").write_text(json.dumps({"nodes": graph}))
    (r / "run.json").write_text(json.dumps({"hermes_bin": FAKE, "concurrency": 4}))
    return root, runs


captures = []
_real_save = wf._rework_face_save


def _spy_save(run, nid, face):
    captures.append(json.loads(json.dumps(face, default=str)))
    return _real_save(run, nid, face)


wf._rework_face_save = _spy_save
_root, _runs = fresh_run("hygiene_trim1", [
    {"id": "fix", "type": "agent", "goal": "FIXIT-work"},
    {"id": "review", "type": "agent", "after": ["fix"],
     "goal": "REVIEW b1 VERDICT-SEQ b1 HOLD=1 MUSTFIX=mf",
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
check("C3 the rework law is one physical line (paragraph graft, not rewrite)",
      len(_rw_lines) == 1 and
      all(kept in _rw_lines[0] for kept in (
          "A SECOND freeze exception is same-fixer carriers",
          "A carrier reworking a DIFFERENT target stays frozen",
          "neither re-derive (settle's or an abort's unfreeze) touches a "
          "SIBLING carrier whose face is open")),
      f"rework lines={len(_rw_lines)}")
check("C4 the wf.py layout block teaches the STATUS truth",
      "the superseded carrier's committed STATUS" in SRC
      and "(the typed-abort proof) rides in the face" in SRC
      and "the superseded carrier commit rides" not in SRC)

print(f"\n{total - fails}/{total} legs green")
sys.exit(1 if fails else 0)
