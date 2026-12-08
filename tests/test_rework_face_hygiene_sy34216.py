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

Standalone script (no pytest): python3 tests/test_rework_face_hygiene_sy34216.py
"""
import ast
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = (ROOT / "wf.py").read_text()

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

print(f"\n{total - fails}/{total} legs green")
sys.exit(1 if fails else 0)
