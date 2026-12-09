#!/usr/bin/env python3
"""est-sy342.116: a dash-token in the out-dir slot is refused, never minted.

scripts/suite.py takes argv[2] as the out-dir unconditionally, so a
mis-invocation like `suite.py . --list` (a forgotten flag passed where the
generator called for OUTDIR) resolved to a brand-new dir literally named
`--list` at the repo root, wrote exits.json into it, and one such stray got
committed on main (#866) — shipping into every plugin install. The guard:
parse_args refuses any out-dir whose resolved basename starts with '-' as
exit 2 BEFORE any out-dir side effect (the #112 validate-first law), and the
stray dir itself is gone from the tree.

Hermetic: throwaway root of stub test files, run with sys.executable; every
leg runs with cwd=td so a minted `--list/` would appear inside the temp dir
and be detectable. The negative control proves the refusal has teeth against
the actual run path, not just against a broken invocation."""
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SUITE = ROOT / "scripts" / "suite.py"
fails = 0
total = 0


def check(name, ok, detail=""):
    global fails, total
    total += 1
    print(("PASS " if ok else "FAIL ") + name + (f" — {detail}" if detail and not ok else ""))
    fails += 0 if ok else 1


def make_root(base):
    """A valid suite root: tests/ holding one green stub."""
    root = Path(base) / "root"
    (root / "tests").mkdir(parents=True)
    (root / "tests" / "test_green.py").write_text("import sys\nsys.exit(0)\n")
    return root


def run_suite(cwd, *extra):
    argv = [sys.executable, str(SUITE), *extra]
    return subprocess.run(argv, capture_output=True, text=True, timeout=120, cwd=cwd)


with tempfile.TemporaryDirectory(prefix="suite-dash-116-") as td:
    td = Path(td)
    root = make_root(td / "a")

    # (a) the exact field mis-invocation: `suite.py ROOT --list`.
    ra = run_suite(td, str(root), "--list")
    check("(a) dash-token out-dir exits 2", ra.returncode == 2, str(ra.returncode))
    check("(a) refusal names the dash-named out-dir",
          "dash-named out-dir" in ra.stdout, ra.stdout[-200:])
    check("(a) no `--list/` dir minted at cwd", not (td / "--list").exists(),
          str(td / "--list"))

    # (b) the same class through --shard: the token still sits in the out-dir
    # slot and must refuse before any side effect.
    rb = run_suite(td, str(root), "--list", "--shard", "0/2")
    check("(b) dash-token out-dir refuses with --shard too", rb.returncode == 2, str(rb.returncode))
    check("(b) no `--list/` dir minted (shard leg)", not (td / "--list").exists())

    # (c) single-dash token: same class (`-o` in the out-dir slot).
    rc_ = run_suite(td, str(root), "-o")
    check("(c) single-dash out-dir exits 2", rc_.returncode == 2, str(rc_.returncode))
    check("(c) no `-o` dir minted at cwd", not (td / "-o").exists())

    # (d) negative control: a real out-dir runs green from the SAME cwd. If a
    # blanket out-dir ban had shipped, this leg would redden.
    rd = run_suite(td, str(root), "ci-out-ctl")
    check("(d) control: real out-dir exits 0", rd.returncode == 0, str(rd.returncode) + rd.stdout[-200:])
    check("(d) control: ledger written in the out-dir",
          (td / "ci-out-ctl" / "exits.json").is_file(), str(td / "ci-out-ctl"))

print(f"TOTAL {total - fails} PASS {fails} FAIL", flush=True)
raise SystemExit(1 if fails else 0)
