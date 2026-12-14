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
  H  inline generator-shaped rows drive the weighted loader using only wall_s
  I  the hang cap clears the slowest measured fixture row
  J  recursive discovery and skip outcomes survive lane merge
House style (test_shard_merge_speed.py): drive scripts/suite.py as a subprocess —
it executes a whole pass at import, so it is not importable as a library.
"""
import json
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve()
SUITE = HERE.parents[1] / 'scripts' / 'suite.py'
GREEN = "import sys; sys.exit(0)\n"
LANES = 4

# Slowest observed rows at the pinned source revision. Carry the witnesses,
# not a dependency on the checkout-only timing manifest.
MANIFEST_ROWS = [
    {'case': 'test_persisted_retry_window_9ceqc.py', 'wall_s': 91.3, 'timeout_s': 274},
    {'case': 'test_fan_redrive_preserve_sy342_40.py', 'wall_s': 87.6, 'timeout_s': 263},
    {'case': 'test_suite_runs_root_762.py', 'wall_s': 83.0, 'timeout_s': 249},
]


def run_suite(args):
    p = subprocess.run([sys.executable, str(SUITE)] + args,
                       capture_output=True, text=True, timeout=240)
    return p.returncode, p.stdout


def write_manifest(root, rows):
    (root / 'tests' / 'timing.json').write_text(json.dumps(rows, indent=1) + '\n')


def make_root(td, costs, rows=None):
    """A suite root whose tests/ holds one trivial case per name in `costs`."""
    root = Path(td) / 'root'
    (root / 'tests').mkdir(parents=True)
    for name in costs:
        (root / 'tests' / name).write_text(GREEN)
    if rows is None:
        rows = [{'case': n, 'wall_s': float(c), 'timeout_s': max(1, int(c * 3))}
                for n, c in sorted(costs.items())]
    write_manifest(root, rows)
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


def test_manifest_row_shape_is_what_the_loader_reads():
    """H: the shipped generator writes {case, wall_s, timeout_s}; the split
    must be driven by exactly that shape — and by `wall_s` ALONE. (a) the
    generator's row shape over the cases it names takes the weighted path;
    (b) dropping the deadline column from the same walls plans the identical
    lanes, so a manifest whose timeout_s column drifted cannot move a plan."""
    costs = {r['case']: float(r['wall_s']) for r in MANIFEST_ROWS}
    with tempfile.TemporaryDirectory() as td:
        root = make_root(td, costs, rows=MANIFEST_ROWS)
        got, banners = run_all_lanes(root, len(costs))
        assert all('(weighted;' in b for b in banners), \
            f'the generator row shape must be accepted:\n{banners[0]}'
        assert sum(len(l) for l in got) == len(costs)
        assert len({frozenset(l) for l in got}) == len(costs), \
            'three weighted cases over three lanes must land one per lane'

    costs = fixture_costs()
    rows_with = [{'case': n, 'wall_s': float(c), 'timeout_s': max(1, int(c * 3))}
                 for n, c in sorted(costs.items())]
    rows_without = [{'case': n, 'wall_s': float(c)} for n, c in sorted(costs.items())]
    with tempfile.TemporaryDirectory() as td:
        a = make_root(Path(td) / 'with', costs, rows=rows_with)
        b = make_root(Path(td) / 'without', costs, rows=rows_without)
        g1, _ = run_all_lanes(a, LANES, tag='with')
        g2, _ = run_all_lanes(b, LANES, tag='without')
        assert g1 == g2, \
            'timeout_s must not steer the split — wall_s is the only weight'

def test_hang_cap_clears_the_slowest_known_case():
    """Check the timeout against the inline measured witness, not checkout files."""
    src = SUITE.read_text()
    m = re.search(r'^DEFAULT_PER_FILE_TIMEOUT_S = (\d+)$', src, re.M)
    assert m, 'the cap must stay a single named module-level constant'
    cap = int(m.group(1))
    worst_row = max(MANIFEST_ROWS, key=lambda r: float(r['wall_s']))
    worst = float(worst_row['wall_s'])
    assert cap >= worst * 1.5, \
        f'cap {cap}s is under 1.5x the observed worst case {worst}s ' \
        f"({worst_row['case']}) — raise the cap or retime that test"
    assert cap <= worst * 4, \
        f'cap {cap}s is 4x the worst case: a hang would eat the lane budget'


def test_nested_skip_rows_survive_merge():
    with tempfile.TemporaryDirectory() as td:
        root = make_root(td, {'test_checked.py': 1})
        nested = root / 'tests' / 'notice'
        nested.mkdir()
        reason = 'SKIP-reason: missing optional prerequisite'
        (nested / 'test_declined.py').write_text(f'print({reason!r}); print("QH32B_OK")\n')
        (root / 'tests' / 'test_checked.py').write_text('print("SKIP one leg"); print("ALL PASS")\n')
        (root / 'tests' / 'test_red.py').write_text('print("SKIP not a pass"); raise SystemExit(1)\n')
        lanes = [root / 'lane-0', root / 'lane-1']
        for i, lane in enumerate(lanes):
            run_suite([str(root), str(lane), '--shard', f'{i}/2'])
        out = root / 'merged'
        rc, stdout = run_suite([str(root), str(out), '--merge', *map(str, lanes)])
        assert rc == 1 and 'TOTAL 3 FAIL 1 (merged)' in stdout, stdout
        assert reason in stdout
        rows = {r['test']: r for r in json.loads((out / 'exits.json').read_text())}
        skip = rows['test_declined.py']
        assert (skip['path'], skip['exit'], skip['skipped'], skip['reason']) == (
            'notice/test_declined.py', 77, True, reason), skip
        assert rows['test_checked.py']['exit'] == 0 and 'skipped' not in rows['test_checked.py']
        assert rows['test_red.py']['exit'] == 1 and 'skipped' not in rows['test_red.py']
        # A skipped base red is neither missing nor fixed, but still blocks.
        (root / 'tests' / 'test_red.py').write_text('print("SKIP optional red prerequisite")\n')
        after = root / 'after'
        rc, stdout = run_suite([str(root), str(after), '--baseline', str(out / 'exits.json')])
        assert rc == 1, stdout
        adm = json.loads((after / 'admission.json').read_text())
        assert adm['unchecked_base_reds'] == adm['blocking_base_reds'] == ['test_red.py'], adm
        assert not adm['fixed'] and not adm['green'], adm


def load_tests(loader, tests, pattern):
    return unittest.TestSuite(unittest.FunctionTestCase(test)
                              for name, test in sorted(globals().items())
                              if name.startswith('test_'))


if __name__ == '__main__':
    unittest.main(verbosity=2)
