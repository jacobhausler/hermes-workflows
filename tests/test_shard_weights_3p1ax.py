#!/usr/bin/env python3
"""Contract for cost-weighted CI shard assignment (est-3p1ax).

The split reads the repo's own measured per-case timing manifest
(`tests/timing.json` — rows of {case, wall_s, timeout_s}, written by
scripts/timing_observe.py from a real CI run) and assigns lanes by greedy
longest-processing-time, so the pass wall stops being a lottery over which lane
happens to inherit the fat tails. The manifest is a HINT, never a gate: an
absent, junk, or stale manifest costs us the balance and says why, not the run.

  A  the weighted split still partitions exactly, and keeps each lane's cases in
     the serial pass's discovery order
  B  the weighted worst lane obeys the LPT bound (biggest item + mean) and is
     strictly lighter than the position split's worst lane on the same fixture
  C  every ledger row carries its measured wall (`s`) — additive keys
  D  absent / junk / stale manifests fall back to the historical position slice,
     each with its own named reason on the banner
  E  an unmeasured case is charged the manifest's median, never zero
  F  merge reports lane cost and skew, names the governed refresh path, and
     reports `unknown` rather than a fake zero for a lane predating the rows
  G  the empty-lane law (#112) survives the weighted split
  H  the shipped manifest is well-formed and covers this tree
  I  every shipped row follows the TIERS law timeout_s == ceil(wall_s * 3)
     (a hand edit reddens here; coverage is NOT pinned — a missing row is the
     leg-E median-charge hint, never a red)

House style (test_shard_merge_speed.py): drive scripts/suite.py as a subprocess —
it executes a whole pass at import, so it is not importable as a library.
"""
import json
import math
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve()
SUITE = HERE.parents[1] / 'scripts' / 'suite.py'
REPO = HERE.parents[1]
GREEN = "import sys; sys.exit(0)\n"
LANES = 4


def run_suite(args):
    p = subprocess.run([sys.executable, str(SUITE)] + args,
                       capture_output=True, text=True, timeout=240)
    return p.returncode, p.stdout


def write_manifest(root, rows):
    (root / 'tests' / 'timing.json').write_text(json.dumps(rows, indent=1) + '\n')


def make_root(td, costs):
    """A suite root whose tests/ holds one trivial case per name in `costs`."""
    root = Path(td) / 'root'
    (root / 'tests').mkdir(parents=True)
    for name in costs:
        (root / 'tests' / name).write_text(GREEN)
    write_manifest(root, [{'case': n, 'wall_s': float(c), 'timeout_s': max(1, int(c * 3))}
                          for n, c in sorted(costs.items())])
    return root


def run_lane(root, i, lanes, tag):
    d = root / f'{tag}-{i}'
    rc, out = run_suite([str(root), str(d), '--shard', f'{i}/{lanes}'])
    rows = json.loads((d / 'exits.json').read_text())
    return rc, out, {r['test'] for r in rows}, rows


def run_all_lanes(root, lanes, tag='lane'):
    """(per-lane case sets, banners). Asserts each lane is green: these legs
    judge the SPLIT, and a red lane would mean the fixture broke."""
    got, banners = [], []
    for i in range(lanes):
        rc, out, names, _ = run_lane(root, i, lanes, tag)
        assert rc == 0, f'lane {i} unexpectedly red (rc={rc}):\n{out}'
        got.append(names)
        banners.append(out)
    return got, banners


def fixture_costs():
    """24 cases, 1 s each but two: the heaviest sit 4 apart in discovery order —
    the accident a position slice cannot see, since with 4 lanes they collide."""
    costs = {f'test_w_{i:02d}.py': 1.0 for i in range(24)}
    costs['test_w_00.py'] = 100.0
    costs['test_w_04.py'] = 90.0
    return costs


def position_slice(order, lanes):
    return [{order[i] for i in range(k, len(order), lanes)} for k in range(lanes)]


def test_weighted_split_partitions_exactly():
    costs = fixture_costs()
    with tempfile.TemporaryDirectory() as td:
        root = make_root(td, costs)
        got, banners = run_all_lanes(root, LANES)
        flat = [n for lane in got for n in lane]
        assert len(flat) == len(costs) and len(set(flat)) == len(costs), \
            f'{len(flat)} rows surfaced for {len(costs)} cases — the union law broke'
        assert all('(weighted;' in b for b in banners), \
            f'the banner must say which split ran:\n{banners[0]}'
        order = sorted(costs)
        for lane in got:
            assert [n for n in order if n in lane] == sorted(lane), \
                'serial-within-lane discovery order broke'


def test_weighting_flattens_the_tail():
    costs = fixture_costs()
    order = sorted(costs)
    with tempfile.TemporaryDirectory() as td:
        root = make_root(td, costs)
        got, _ = run_all_lanes(root, LANES)
        loads = [sum(costs[n] for n in lane) for lane in got]
        mean = sum(costs.values()) / LANES
        worst_pos = max(sum(costs[n] for n in lane) for lane in position_slice(order, LANES))
        assert max(loads) <= max(costs.values()) + mean + 1e-6, \
            f'worst lane {max(loads)} exceeds the LPT bound ' \
            f'{max(costs.values()) + mean}'
        assert max(loads) < worst_pos, \
            f'weighting did not beat the position slice ({max(loads)} vs {worst_pos})'
        assert all(not {'test_w_00.py', 'test_w_04.py'} <= lane for lane in got), \
            'both fat tails landed in one lane anyway'


def test_ledger_rows_carry_wall_seconds():
    with tempfile.TemporaryDirectory() as td:
        root = make_root(td, fixture_costs())
        _rc, _out, _names, rows = run_lane(root, 0, LANES, 'lane')
        assert rows, 'lane produced no rows'
        for r in rows:
            assert {'test', 'exit', 'log'} <= set(r), f'row lost a key: {r}'
            assert isinstance(r.get('s'), (int, float)), f'row has no wall seconds: {r}'


def test_manifest_fallbacks_are_hints_not_gates():
    costs = fixture_costs()
    order = sorted(costs)
    cases = [
        ('absent', lambda r: (r / 'tests' / 'timing.json').unlink(), 'no timing manifest'),
        ('junk', lambda r: (r / 'tests' / 'timing.json').write_text('not json'),
         'unparseable'),
        ('thin', lambda r: write_manifest(r, [{'case': 'test_w_00.py', 'wall_s': 100.0,
                                               'timeout_s': 300}]),
         'under the 60% floor'),
    ]
    for label, mutate, needle in cases:
        with tempfile.TemporaryDirectory() as td:
            root = make_root(td, costs)
            mutate(root)
            got, banners = run_all_lanes(root, LANES, tag='fb')
            assert got == position_slice(order, LANES), \
                f'{label} manifest must fall back to the exact position slice'
            assert all('(position slice' in b and needle in b for b in banners), \
                f'{label} fallback must name its reason ({needle!r}):\n{banners[0]}'


def test_unmeasured_case_is_charged_the_median():
    costs = fixture_costs()
    med = sorted(costs.values())[len(costs) // 2]
    with tempfile.TemporaryDirectory() as td:
        root = make_root(td, costs)
        (root / 'tests' / 'test_w_99_brand_new.py').write_text(GREEN)   # no row
        got, _ = run_all_lanes(root, LANES)
        flat = {n for lane in got for n in lane}
        assert 'test_w_99_brand_new.py' in flat, 'an unmeasured case vanished'
        assert len(flat) == len(costs) + 1
        loads = [sum(costs.get(n, med) for n in lane) for lane in got]
        assert max(loads) <= max(costs.values()) + (sum(costs.values()) + med) / LANES + 1e-6, \
            f'a free-riding case would hide load: worst lane {max(loads)}'


def test_merge_reports_lane_cost_and_skew():
    costs = fixture_costs()
    with tempfile.TemporaryDirectory() as td:
        root = make_root(td, costs)
        run_all_lanes(root, LANES)
        dirs = [str(root / f'lane-{i}') for i in range(LANES)]
        rc, out = run_suite([str(root), str(root / 'merged'), '--merge'] + dirs)
        assert rc == 0, out
        assert 'lane case-time' in out, f'no lane telemetry:\n{out}'
        assert 'lane skew' in out, f'no skew line:\n{out}'
        # Fixture cases are trivial, so every lane measures near-zero and the
        # warn threshold stays quiet. That is the point of a threshold; the
        # branch that trips it is exercised by hand-built ledgers below.
        assert 'timing_observe.py' not in out, \
            f'a balanced pass must not nag about the refresh:\n{out}'


def test_skew_naming_the_generator_only_trips_on_real_drift():
    """The warn branch is the drift signal: over 1.6x it must name the ONE tool
    allowed to raise a weight, so an operator reading a fat-lane log is sent to
    the governed refresh and not to a hand edit. Hand-built ledgers let the test
    stamp the lane sums instead of waiting for slow cases."""
    with tempfile.TemporaryDirectory() as td:
        root = make_root(td, fixture_costs())
        skewed = Path(td) / 'skewed'
        for i, wall in enumerate((400.0, 100.0, 100.0, 100.0)):
            d = skewed / f'lane-{i}'
            d.mkdir(parents=True)
            (d / 'exits.json').write_text(json.dumps(
                [{'test': f'test_w_{i:02d}.py', 'exit': 0, 'log': 'x', 's': wall}]))
            (d / 'done.json').write_text(json.dumps(
                {'complete': True, 'total': 1, 'shard': f'{i}/4'}))
        rc, out = run_suite([str(root), str(root / 'merged'), '--merge']
                            + [str(skewed / f'lane-{i}') for i in range(4)])
        assert rc == 0, out
        assert 'lane skew 4.00x' in out, out
        assert 'timing_observe.py' in out, \
            f'above the warn ratio the line must name the governed refresh:\n{out}'


def test_merge_reports_unknown_not_a_fake_zero():
    """A lane whose ledger predates the `s` rows is honest as `unknown`: summing
    it as zero would fake a perfectly-balanced pass and teach the wrong lesson."""
    costs = fixture_costs()
    order = sorted(costs)
    with tempfile.TemporaryDirectory() as td:
        root = make_root(td, costs)
        stale = Path(td) / 'stale'
        for i in range(LANES):
            lane = sorted(order[i::LANES])
            d = stale / f'lane-{i}'
            d.mkdir(parents=True)
            (d / 'exits.json').write_text(json.dumps(
                [{'test': n, 'exit': 0, 'log': 'x'} for n in lane]))
            (d / 'done.json').write_text(json.dumps(
                {'complete': True, 'total': len(lane), 'shard': f'{i}/{LANES}'}))
        rc, out = run_suite([str(root), str(root / 'merged'), '--merge']
                            + [str(stale / f'lane-{i}') for i in range(LANES)])
        assert rc == 0 and 'lane case-time unknown' in out, \
            f'pre-timing rows must report unknown:\n{out}'
        assert 'lane skew' not in out, 'a pass with unknown lanes may not print a skew'


def test_empty_weighted_lane_still_refuses():
    """#112: weighting can legitimately leave a lane with nothing (3 cases, 4
    lanes). That lane is RED, not a green slice — the law must survive the split."""
    with tempfile.TemporaryDirectory() as td:
        root = make_root(td, {f'test_w_{i:02d}.py': 1.0 for i in range(3)})
        rc, out = run_suite([str(root), str(root / 'empty-lane'), '--shard', '3/4'])
        assert rc == 1 and 'refusing green' in out, \
            f'an empty weighted lane must not exit 0:\n{out}'
        good = root / 'good'
        rc2, out2 = run_suite([str(root), str(good), '--shard', '0/4'])
        assert rc2 == 0, out2
        rc3, out3 = run_suite([str(root), str(root / 'merged'), '--merge',
                               str(good), str(root / 'empty-lane')])
        assert rc3 == 2 and 'zero-discovery' in out3, \
            f'the empty lane must refuse at merge too:\n{out3}'


def test_shipped_manifest_is_usable_by_a_lane():
    """The file that ships is the one the next pass plans from: rows well-formed,
    and enough of this tree covered that a real lane takes the weighted path."""
    raw = json.loads((REPO / 'tests' / 'timing.json').read_text())
    assert isinstance(raw, list) and raw, 'the shipped manifest must be a non-empty row list'
    for row in raw:
        assert set(row) == {'case', 'wall_s', 'timeout_s'}, f'row shape drifted: {row}'
        assert isinstance(row['wall_s'], (int, float)) and row['wall_s'] >= 0
    names = sorted(f for f in os.listdir(REPO / 'tests')
                   if f.startswith('test_') and (f.endswith('.py') or f.endswith('.mjs')))
    covered = {r['case'] for r in raw} & set(names)
    assert len(covered) >= 0.6 * len(names), \
        f'the manifest covers {len(covered)} of {len(names)} — every CI lane would ' \
        'silently fall back to the position slice'


def test_shipped_rows_follow_the_tiers_law():
    """FU-3 (est-sy342.145): the generator's TIERS law is timeout_s ==
    ceil(wall_s * 3). The #960 review pass showed a shipped manifest could
    carry two rows outside that law (8.0/40 and 15.4/180) while every leg
    stayed green — the law lives nowhere a cold reader can trust. This leg
    asserts it on every shipped row so a hand edit reddens the focused file
    and the governed refresh (scripts/timing_observe.py, cited run) stays the
    only writer. It pins NO coverage: a test file without a row is the leg-E
    shape — the split charges it the median — never a red here."""
    raw = json.loads((REPO / 'tests' / 'timing.json').read_text())
    for row in raw:
        want = math.ceil(row['wall_s'] * 3)
        assert row['timeout_s'] == want, \
            f"{row['case']}: timeout_s {row['timeout_s']} breaks the TIERS law " \
            f"ceil(wall_s * 3) = {want} — refresh with scripts/timing_observe.py " \
            f"against a cited run; never hand edit a row"


def test_hang_cap_clears_the_slowest_shipped_case():
    """The retime law est-jggzt applied (cap = a deadline, never a sleep, and it
    must sit above the suite's own observed worst) pinned 180 s when the worst
    case was ~113 s. The same law against the shipped manifest now requires 240:
    a cap below the slowest passing case reds a green suite on a loaded runner,
    and a red we re-run is wall we paid twice."""
    src = SUITE.read_text()
    m = re.search(r'^DEFAULT_PER_FILE_TIMEOUT_S = (\d+)$', src, re.M)
    assert m, 'the cap must stay a single named module-level constant'
    cap = int(m.group(1))
    raw = json.loads((REPO / 'tests' / 'timing.json').read_text())
    worst = max(float(r['wall_s']) for r in raw)
    worst_case = max(raw, key=lambda r: float(r['wall_s']))['case']
    assert cap >= worst * 1.5, \
        f'cap {cap}s is under 1.5x the observed worst case {worst}s ' \
        f'({worst_case}) — raise the cap or retime that test'
    assert cap <= worst * 4, \
        f'cap {cap}s is 4x the worst case: a hang would eat the lane budget'


if __name__ == '__main__':
    # Repo idiom: print PASS/FAIL per leg and exit nonzero on any FAIL, so one
    # broken leg reports the whole picture instead of hiding the legs behind it.
    bad = []
    for fn in sorted(k for k in dir() if k.startswith('test_')):
        try:
            globals()[fn]()
            print(f'PASS {fn}')
        except AssertionError as exc:
            bad.append(fn)
            print(f'FAIL {fn} — {exc}')
    print(f'\nTOTAL {len(dir()) and len([k for k in dir() if k.startswith("test_")])} '
          f'FAIL {len(bad)}' + (f' — {bad}' if bad else ''))
    print('est-3p1ax: weighted-split contract green' if not bad else
          'est-3p1ax: weighted-split contract RED')
    sys.exit(1 if bad else 0)
