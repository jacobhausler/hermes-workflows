#!/usr/bin/env python3
"""Timing-manifest orphan-row gate (est-kccmn; BUGHUNT-v203 (a-triage/wp-w301)).

`tests/timing.json` is the measured per-case weight manifest read by
scripts/suite.py's weighted split; scripts/timing_observe.py owns its refresh.
A test file deleted from `tests/` used to leave its elapsed row behind (no
prune-on-delete): the row is invisible to the split (unknown cases are charged
the median) but wrong as census data, and a manifest that no longer names the
current tree rots silently.

Checks:
  A  every committed timing.json row names a test file that exists under
     tests/ (recursive, the suffixes scripts/suite.py discovers: test_*.py and
     test_*.mjs) — so a deletion must prune its row in the same change
  B  no duplicate case keys, and every row carries exactly
     {case, wall_s, timeout_s}
  C  mutation self-proof: orphan_rows() FLAGS a row whose file is missing and
     clears a row whose file exists — a gate that cannot go red is theater
  D  the generator's refresh path prunes: timing_observe.apply_law() drops a
     case absent from the measured run instead of carrying the old row

Stdlib, serial, auto-discovered by scripts/suite.py. Fix an orphan by
deleting its row or regenerating the manifest with scripts/timing_observe.py.
"""
import importlib.util
import json
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MANIFEST = ROOT / 'tests' / 'timing.json'
EXPECTED_KEYS = {'case', 'wall_s', 'timeout_s'}

fails = 0


def check(label, cond, detail=''):
    global fails
    print(('PASS ' if cond else 'FAIL ') + label + ('' if cond or not detail else f'  {detail}'))
    fails += 0 if cond else 1


def discovered_cases(tests_dir):
    """Basenames scripts/suite.py discovers (recursive test_*.py / test_*.mjs)."""
    return {p.name for ext in ('py', 'mjs')
            for p in tests_dir.rglob(f'test_*.{ext}') if p.is_file()}


def orphan_rows(rows, known):
    return sorted(str(r.get('case')) for r in rows
                  if isinstance(r, dict) and r.get('case') not in known)


def main():
    rows = json.loads(MANIFEST.read_text())
    known = discovered_cases(ROOT / 'tests')
    orphans = orphan_rows(rows, known)
    check('timing.json rows all name an existing tests/ file '
          f'({len(rows)} rows, {len(orphans)} orphan)',
          not orphans,
          f'orphan rows: {orphans[:10]} — delete them or regenerate with '
          f'scripts/timing_observe.py')

    cases = [r.get('case') for r in rows if isinstance(r, dict)]
    dupes = sorted({c for c in cases if cases.count(c) > 1})
    bad_keys = [r for r in rows if not isinstance(r, dict) or set(r) != EXPECTED_KEYS]
    check('timing.json has unique case keys and exact {case, wall_s, timeout_s} rows',
          not dupes and not bad_keys,
          f'dupes={dupes[:5]} bad_rows={bad_keys[:2]}')

    # C — mutation proof over a temp tree: the same discovery that passed A
    # must fail on a row naming a file that is not there.
    with tempfile.TemporaryDirectory() as td:
        tdir = Path(td) / 'tests'
        (tdir / 'nested').mkdir(parents=True)
        (tdir / 'test_present_abc.py').write_text('')
        (tdir / 'nested' / 'test_nested_moved.py').write_text('')
        (tdir / 'test_case_xyz.mjs').write_text('')
        tmp_known = discovered_cases(tdir)
        present = [{'case': 'test_present_abc.py', 'wall_s': 1.0, 'timeout_s': 3},
                   {'case': 'test_nested_moved.py', 'wall_s': 1.0, 'timeout_s': 3},
                   {'case': 'test_case_xyz.mjs', 'wall_s': 1.0, 'timeout_s': 3}]
        ghost = present + [{'case': 'test_ghost_deleted.py', 'wall_s': 2.0, 'timeout_s': 6}]
        check('orphan_rows: clean rows pass, a deleted-file row is FLAGGED',
              orphan_rows(present, tmp_known) == []
              and orphan_rows(ghost, tmp_known) == ['test_ghost_deleted.py'],
              f'{orphan_rows(present, tmp_known)} {orphan_rows(ghost, tmp_known)}')

    # D — refresh path drops the deleted case instead of carrying it forward.
    spec = importlib.util.spec_from_file_location(
        '_hw_timing_observe_kccmn', ROOT / 'scripts' / 'timing_observe.py')
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    with tempfile.TemporaryDirectory() as td:
        existing = Path(td) / 'timing.json'
        existing.write_text(json.dumps([
            {'case': 'test_kept.py', 'wall_s': 4.0, 'timeout_s': 12},
            {'case': 'test_ghost_deleted.py', 'wall_s': 9.0, 'timeout_s': 27},
        ]))
        out_rows, report = mod.apply_law({'test_kept.py': 4.0}, existing, None)
        out_cases = [r['case'] for r in out_rows]
        check('timing_observe.apply_law prunes a case absent from the measured run',
              out_cases == ['test_kept.py']
              and any('DROP' in line and 'test_ghost_deleted.py' in line for line in report),
              f'out={out_cases} report={report}')

    print(f'{"FAILED" if fails else "OK"}: {fails} failure(s)')
    return 1 if fails else 0


if __name__ == '__main__':
    raise SystemExit(main())
