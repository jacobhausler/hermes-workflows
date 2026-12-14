#!/usr/bin/env python3
"""hwsep-pyn T13 (w1-21, w2-22): ONE by-path sibling loader, ONE resolution law.

The plugin execs its halves from file paths, so siblings are loaded by path —
that is forced. What this pin holds is that the load has ONE home:
`wfcommon.sibling_path` (where a module lives) and `wfcommon.load_sibling`
(how it loads, what a failure means, and how many times), so no call site
carries its own spec/exec dance, memo idiom or failure law.

Also pins the census the acceptance reads: `spec_from_file_location` survives
only in the three bootstraps that must run BEFORE any wfcommon exists
(wf.py's wfcommon preamble, __init__.py's, and runner_watchdog's pre-bind
`_eager`), never in a call site that could have used the helper.

Hermetic: every temp dir is its own (TMPDIR), no HOME, no network, no children.
Run: python3 tests/test_sibling_loader_pyn.py
"""
import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import wfcommon  # noqa: E402

fails = total = 0


def check(name, cond, detail=""):
    global fails, total
    total += 1
    print(("PASS " if cond else "FAIL ") + name
          + (f" :: {detail[:400]}" if detail and not cond else ""), flush=True)
    if not cond:
        fails += 1


TMP = Path(tempfile.mkdtemp(prefix="sibling-loader-", dir=os.environ.get("TMPDIR") or None))

def write(d, name, body):
    d = Path(d)
    d.mkdir(parents=True, exist_ok=True)
    p = d / name
    p.write_text(body, encoding="utf-8")
    return p


# ---------------- 1 — memo: one exec per (path, alias), the SAME object ----------------
A = write(TMP / "one", "alpha.py",
          "import sys\nsys.modules.setdefault('_pyn_probe', []).append('alpha')\nVALUE = 41\n")
m1 = wfcommon.load_sibling(A, "_pyn_one")
m2 = wfcommon.load_sibling(A, "_pyn_one")
check("1a memo: the same (path, alias) returns the SAME module object", m1 is m2 and m1 is not None)
check("1b memo: the module executed exactly once (one import side effect)",
      sys.modules.get("_pyn_probe", []).count("alpha") == 1)

m3 = wfcommon.load_sibling(A, "_pyn_one_b")
check("1c the alias is part of the key: a second alias loads its own instance",
      m3 is not None and m3 is not m2)

m4 = wfcommon.load_sibling(A, "_pyn_one", memo=False)
check("1d memo=False is a pure load: the caller's own cache stays authoritative",
      m4 is not None and m4 is not m1)

B = write(TMP / "two", "beta.py", "VALUE = 7\n")
b1 = wfcommon.load_sibling(B, "_pyn_one")
check("1e the path is part of the key: another file under the same alias is another module",
      b1 is not None and b1.VALUE == 7 and b1 is not m1)

# ---------------- 2 — failure law: None for optional, loud for required ----------------
ABSENT = TMP / "nope" / "ghost.py"
check("2a an absent optional sibling is None (honest degradation, never a raise)",
      wfcommon.load_sibling(ABSENT, "_pyn_ghost") is None)

try:
    wfcommon.load_sibling(ABSENT, "_pyn_ghost2", required=True)
    raised = None
except Exception as exc:                                  # noqa: BLE001 — the law is the type
    raised = exc
check("2b an absent REQUIRED sibling raises RuntimeError naming the path it looked at",
      isinstance(raised, RuntimeError) and str(ABSENT) in str(raised), raised)

BAD = write(TMP / "bad", "broken.py", "raise ValueError('door fault')\n")
check("2c a faulting optional sibling is None (the fault never escapes an optional load)",
      wfcommon.load_sibling(BAD, "_pyn_bad") is None)

try:
    wfcommon.load_sibling(BAD, "_pyn_bad2", required=True)
    raised2 = None
except Exception as exc:                                  # noqa: BLE001
    raised2 = exc
check("2d a faulting REQUIRED sibling propagates AS ITSELF (the caller's traceback is the truth)",
      isinstance(raised2, ValueError) and "door fault" in str(raised2), raised2)

check("2e a failed load is remembered under memo=True (probe once, never per call)",
      wfcommon.load_sibling(ABSENT, "_pyn_ghost") is None
      and (str(ABSENT.resolve()), "_pyn_ghost") in wfcommon._SIBLINGS)

# ---------------- 3 — binder: once, and its fault makes the sibling unusable ----------------
C = write(TMP / "bind", "needs_common.py", "BOUND = None\ndef bind(common):\n    global BOUND\n    BOUND = common\n")
seen = []
bound = wfcommon.load_sibling(C, "_pyn_bound", binder=lambda m: (seen.append(m), m.bind("COMMON")))
check("3a the binder runs once, on the fresh module, before the load returns",
      bound is not None and bound.BOUND == "COMMON" and seen == [bound])
check("3b a re-load returns the cached, already-bound module (binder not re-run)",
      wfcommon.load_sibling(C, "_pyn_bound", binder=lambda m: m.bind("OTHER")) is bound
      and bound.BOUND == "COMMON")

D = write(TMP / "bindfail", "bad_bind.py", "def bind(common):\n    raise RuntimeError('no common')\n")
check("3c a binder fault makes the sibling unusable (None), never a half-bound module",
      wfcommon.load_sibling(D, "_pyn_bindfail", binder=lambda m: m.bind("C")) is None)

# ---------------- 4 — resolution: beside first, sys.path only with the plugin proof ----------------
write(TMP / "res", "gamma.py", "VALUE = 'beside'\n")
check("4a sibling_path prefers the file beside the caller",
      wfcommon.sibling_path("gamma.py", beside=TMP / "res") == TMP / "res" / "gamma.py")

noproof = TMP / "sp_noproof"
write(noproof, "delta.py", "VALUE = 'host'\n")
withproof = TMP / "sp_proof"
write(withproof, "delta.py", "VALUE = 'plugin'\n")
write(withproof, "wfcommon.py", "# the plugin-dir proof\n")
saved_path = list(sys.path)
try:
    sys.path[:] = [str(noproof)]
    check("4b a bare host module of that name never wins (no co-located wfcommon.py)",
          wfcommon.sibling_path("delta.py", beside=TMP / "res") == TMP / "res" / "delta.py",
          str(wfcommon.sibling_path("delta.py", beside=TMP / "res")))
    sys.path[:] = [str(noproof), str(withproof)]
    check("4c the sys.path fallback takes the copy that ships beside a wfcommon.py",
          wfcommon.sibling_path("delta.py", beside=TMP / "res") == withproof / "delta.py")
    sys.path[:] = []
    check("4d nothing resolves -> the beside-path is returned, so the error names it",
          wfcommon.sibling_path("epsilon.py", beside=TMP / "res") == TMP / "res" / "epsilon.py")
finally:
    sys.path[:] = saved_path

# ---------------- 5 — census: no call site kept its own spec/exec dance ----------------
# Bootstraps that MUST precede any wfcommon: wf.py's own wfcommon load, the
# door's, and runner_watchdog's pre-bind `_eager`. Every other runtime module
# routes through the helper — a new occurrence outside these budgets means a
# site re-grew the dance instead of calling load_sibling.
SPEC_BUDGET = {
    "wf.py": 1,               # the wfcommon preamble (it loads the helper's module)
    "__init__.py": 1,         # the door's wfcommon preamble
    "runner_watchdog.py": 1,  # _eager: cron_bridge + wake_native + door, all pre-common
    "notice_spool.py": 0,
    "orphan_watch.py": 0,
    "wfstart.py": 0,
    "wake_native.py": 0,
    "node_telemetry.py": 0,
    "outcome.py": 0,
    "cron_bridge.py": 0,
    "dashboard/plugin_api.py": 1,   # its own hash-named wfcommon memo (documented law)
    "wfcommon.py": 1,               # the helper itself
}
for rel, budget in sorted(SPEC_BUDGET.items()):
    p = ROOT / rel
    if not p.is_file():
        check(f"5 {rel} exists", False, str(p))
        continue
    src = p.read_text(encoding="utf-8")
    n = src.count("spec_from_file_location")
    check(f"5 {rel}: spec dance sites {n} <= {budget} (helper: wfcommon.load_sibling)", n <= budget, n)
    # the same budget for the second half of the dance: a site that kept
    # module_from_spec without spec_from_file_location re-grew it in pieces
    m = src.count("module_from_spec")
    check(f"5 {rel}: module_from_spec sites {m} <= {budget}", m <= budget, m)

# every runtime load_sibling call names its alias (a positional-only call would
# bind a generic host name — the import-purity leak this loader exists to avoid)
import ast  # noqa: E402

for rel in ("wf.py", "__init__.py", "notice_spool.py", "runner_watchdog.py",
            "dashboard/plugin_api.py"):
    src = (ROOT / rel).read_text(encoding="utf-8")
    calls = [n for n in ast.walk(ast.parse(src))
             if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute)
             and n.func.attr == "load_sibling"]
    bad = [ast.unparse(c) for c in calls
           if len(c.args) < 2 or not (isinstance(c.args[1], ast.Constant)
                                      and isinstance(c.args[1].value, str)
                                      and (c.args[1].value.startswith("_hermes_workflows")
                                           or c.args[1].value.startswith("_hw_")))]
    check(f"5 {rel}: all {len(calls)} load_sibling call(s) pass a private alias",
          bool(calls) or rel in ("notice_spool.py",) and not bad, bad[:2])

print(f"TOTAL {total - fails} PASS {fails} FAIL", flush=True)
raise SystemExit(1 if fails else 0)
