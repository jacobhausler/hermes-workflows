#!/usr/bin/env python3
"""est-y1kgk: scripts/suite.py exits.json carries per-file pass/skip/fail
tallies alongside the per-file exit — non-null for every row.

Defect pinned: a case that recorded a skip still exited 0, and the ledger row
carried only {test, path, exit, log, s}, so 'per-file exit 0' silently absorbed
the recorded skip. Each row now carries integer `pass`, `skip`, `fail` tallies
of the case's own leading PASS/FAIL/SKIP verdict lines (0 when absent, never
null). Tallies are counts, not outcomes: a full SKIP declaration still folds to
exit 77 + skipped:true, while a partial skip under a final PASS stays exit 0
and still reports skip >= 1.

Legs:
  A: mixed pass+skip case exits 0 (partial skip) yet its row reports
     skip == 1, pass == 2, fail == 0 — all non-null ints.
  B: all-pass case reports its pass tally and non-null zero skip/fail.
  C: red case reports its FAIL line and still carries the tallies.
  D: a full SKIP declaration keeps exit 77 + skipped:true and reports skip 1.
  E: verdict lookalike lines (FAILURES PRESENT, FAILME, SKIP-FIELDS, PASSED)
     are NOT counted.
  F: sharded lanes + --merge preserve the same tallies as the serial pass.
"""
import json
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SUITE = ROOT / "scripts" / "suite.py"

failures = 0


def check(label, ok, detail=""):
    global failures
    print(("PASS " if ok else "FAIL ") + label + (f" — {detail}" if detail and not ok else ""))
    failures += 0 if ok else 1


def run_suite(root, out, extra=()):
    p = subprocess.run([sys.executable, str(SUITE), str(root), str(out), *extra],
                       capture_output=True, text=True, timeout=120)
    return p


def rows_of(out):
    return {r["test"]: r for r in json.loads((out / "exits.json").read_text())}


with tempfile.TemporaryDirectory(prefix="suite-skip-tally-") as td:
    td = Path(td)
    root = td / "root"
    tests = root / "tests"
    tests.mkdir(parents=True)
    (tests / "test_partial_skip.py").write_text(
        'print("PASS check one")\n'
        'print("SKIP: optional leg not available")\n'
        'print("PASS check two")\n')
    (tests / "test_all_pass.py").write_text(
        'print("PASS alpha")\nprint("PASS beta")\n')
    (tests / "test_red.py").write_text(
        'print("PASS ok")\nprint("FAIL broken — detail")\nraise SystemExit(1)\n')
    (tests / "test_full_skip.py").write_text(
        'print("SKIP-reason: missing platform prerequisite")\n')
    (tests / "test_lookalikes.py").write_text(
        'print("PASS lookalike")\n'
        'print("FAILURES PRESENT: none")\n'
        'print("FAILME not a verdict")\n'
        'print("SKIP-FIELDS are not a skip")\n'
        'print("PASSED nothing")\n')

    out = td / "out"
    p = run_suite(root, out)
    check("suite exits 1 (one red case)", p.returncode == 1, p.returncode)
    rows = rows_of(out)
    check("ledger carries all five cases", len(rows) == 5, sorted(rows))

    # Every row carries three non-null integer tallies.
    for name, row in sorted(rows.items()):
        vals = [row.get(k) for k in ("pass", "skip", "fail")]
        check(f"{name}: pass/skip/fail present as non-null ints",
              all(type(v) is int for v in vals), vals)

    # A: exit-0 case with a recorded skip cannot hide it.
    r = rows["test_partial_skip.py"]
    check("A: partial-skip case stays exit 0, not a full skip",
          r["exit"] == 0 and "skipped" not in r, r)
    check("A: partial-skip tally is pass=2 skip=1 fail=0",
          (r["pass"], r["skip"], r["fail"]) == (2, 1, 0), r)

    # B: all-pass case.
    r = rows["test_all_pass.py"]
    check("B: all-pass tally is pass=2 skip=0 fail=0 with non-null zero skip",
          (r["exit"], r["pass"], r["skip"], r["fail"]) == (0, 2, 0, 0)
          and r["skip"] is not None, r)

    # C: red case.
    r = rows["test_red.py"]
    check("C: red case is exit 1 with pass=1 fail=1 skip=0",
          (r["exit"], r["pass"], r["fail"], r["skip"]) == (1, 1, 1, 0), r)

    # D: full skip declaration keeps the reserved outcome and reports skip 1.
    r = rows["test_full_skip.py"]
    check("D: full skip keeps exit 77 + skipped:true and reports skip=1",
          (r["exit"], r.get("skipped"), r["skip"], r["pass"], r["fail"])
          == (77, True, 1, 0, 0), r)
    check("D: full skip reason preserved",
          "missing platform prerequisite" in r.get("reason", ""), r.get("reason"))

    # E: prose lookalikes are not verdict lines.
    r = rows["test_lookalikes.py"]
    check("E: lookalike lines are not counted",
          (r["exit"], r["pass"], r["fail"], r["skip"]) == (0, 1, 0, 0), r)

    # F: shard + merge keeps the same tallies as the serial pass.
    lanes = [td / "lane-0", td / "lane-1"]
    for i, lane in enumerate(lanes):
        run_suite(root, lane, ("--shard", f"{i}/2"))
    merged = td / "merged"
    pm = run_suite(root, merged, ("--merge", *map(str, lanes)))
    check("F: merge exits 1 with the red case", pm.returncode == 1, pm.returncode)
    mrows = rows_of(merged)
    same = all((mrows[n]["pass"], mrows[n]["skip"], mrows[n]["fail"])
               == (rows[n]["pass"], rows[n]["skip"], rows[n]["fail"])
               for n in rows)
    check("F: merged tallies equal the serial tallies", same,
          {n: (rows[n], mrows.get(n)) for n in rows if n not in mrows})

print(f"\n{'OK' if not failures else 'FAILURES'}: {failures} failing checks")
sys.exit(1 if failures else 0)
