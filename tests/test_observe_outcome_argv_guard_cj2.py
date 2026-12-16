#!/usr/bin/env python3
"""cj2 observer argv guard (BUGHUNT-v203 a-39): tests/observe_outcome_cj2.mjs is an
argv-taking harness (source, out-dir, cases.json) driven by the cj2 python suites.
A bare `node tests/observe_outcome_cj2.mjs` (a lane's case-list expansion) must
print usage and exit 2 instead of throwing `TypeError` from `join(undefined, ...)`
— the spurious standalone red booked in the v2.0.2 bughunt.

Pure stdlib; needs node on PATH, like the other .mjs suites.
Run: python3 tests/test_observe_outcome_argv_guard_cj2.py
"""
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OBSERVER = ROOT / "tests" / "observe_outcome_cj2.mjs"

fails = total = 0


def check(name, cond, detail=""):
    global fails, total
    total += 1
    print(("PASS " if cond else "FAIL " + name) + (f" :: {detail[:300]}" if detail and not cond else ""),
          flush=True)
    if not cond:
        fails += 1


def run(*args):
    return subprocess.run(["node", str(OBSERVER), *args], capture_output=True, text=True, timeout=30)


bare = run()
out = bare.stderr + bare.stdout
check("bare invocation exits 2 (usage error, not a crash)", bare.returncode == 2,
      f"rc={bare.returncode} stderr={bare.stderr[-400:]!r}")
check("bare invocation prints a usage line naming the three-arg contract",
      "usage:" in out.lower() and "cases.json" in out,
      f"stderr={bare.stderr[-400:]!r}")
check("bare invocation raises no uncaught TypeError", "TypeError" not in bare.stderr,
      f"stderr={bare.stderr[-400:]!r}")

partial = run("desktop/plugin.js")
check("partial argv (one of three args) exits 2", partial.returncode == 2,
      f"rc={partial.returncode} stderr={partial.stderr[-400:]!r}")

print(f"TOTAL {total - fails} PASS {fails} FAIL", flush=True)
raise SystemExit(1 if fails else 0)
