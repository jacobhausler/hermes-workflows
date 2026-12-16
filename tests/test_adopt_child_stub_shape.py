#!/usr/bin/env python3
"""est-mu9xn (bughunt-v203 bucket-a, wp-w102 row 16): stub-shape pin for the
two position-mirroring `_adopt_child` stubs in the cj2 probes.

tests/ship20-cj2-faults-probes.py and tests/test_fanout_input_generation_cj2.py
stand in for `wf._adopt_child` at their adoption seams (patch.object / direct
assignment). Neither probe is a suite case, so a drifted stub used to meet only
a runtime TypeError on some leg — or nothing at all when a position moved with
the same arity. This pin compares each stub's declared signature to the shipped
symbol's `inspect.signature`: parameter names in order, kinds and defaults must
be equal. The day `wf._adopt_child`'s signature moves, this case reds and names
the stub to update; the fix is the stub, never the pin.

Run: python3 tests/test_adopt_child_stub_shape.py
"""
import ast
import inspect
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import wf  # noqa: E402

PROBES = (
    "tests/ship20-cj2-faults-probes.py",
    "tests/test_fanout_input_generation_cj2.py",
)
FAILS = []


def check(name, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + name
          + (f"  [{detail}]" if detail and not cond else ""))
    if not cond:
        FAILS.append(name)


def shipped_shape():
    return [(p.name, p.kind.name,
             None if p.default is inspect.Parameter.empty else p.default)
            for p in inspect.signature(wf._adopt_child).parameters.values()]


def stub_shape(path):
    """(shape_list, error) for the single nested `def adopt` in a probe file."""
    tree = ast.parse(path.read_text())
    defs = [n for n in ast.walk(tree)
            if isinstance(n, ast.FunctionDef) and n.name == "adopt"]
    if len(defs) != 1:
        return None, f"{len(defs)} def adopt found"
    a = defs[0].args
    shape = []
    pos = ([(p.arg, "POSITIONAL_ONLY") for p in a.posonlyargs]
           + [(p.arg, "POSITIONAL_OR_KEYWORD") for p in a.args])
    first_default = len(pos) - len(a.defaults)
    for i, (name, kind) in enumerate(pos):
        dflt = a.defaults[i - first_default] if i >= first_default else None
        shape.append((name, kind,
                      ast.literal_eval(dflt) if dflt is not None else None))
    for p, d in zip(a.kwonlyargs, a.kw_defaults):
        shape.append((p.arg, "KEYWORD_ONLY",
                      ast.literal_eval(d) if d is not None else None))
    if a.vararg:
        shape.append((a.vararg.arg, "VAR_POSITIONAL", None))
    if a.kwarg:
        shape.append((a.kwarg.arg, "VAR_KEYWORD", None))
    return shape, None


ship = shipped_shape()
check("shipped _adopt_child is callable with a signature", bool(ship),
      "inspect.signature(wf._adopt_child) empty")
for rel in PROBES:
    p = ROOT / rel
    shape, err = stub_shape(p)
    check(f"{rel}: adopt stub signature equals wf._adopt_child",
          err is None and shape == ship,
          err or f"stub={shape} shipped={ship}")
    src = p.read_text()
    check(f"{rel}: the adopt stub is still wired to _adopt_child",
          "_adopt_child" in src, "no _adopt_child wiring found")

print(f"\n{2 * len(PROBES) + 1 - len(FAILS)}/{2 * len(PROBES) + 1} checks green")
sys.exit(1 if FAILS else 0)
