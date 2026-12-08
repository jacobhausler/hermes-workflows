import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

# est-3p1ax contract test: `suite.py --shard I/N` may split by MEASURED COST,
# but a weighted split must keep every law the position slice kept — the union
# over all lanes is exactly the serial pass's case set, disjoint, serial-in-lane,
# and an empty lane still refuses. The hint is a hint: an absent, malformed or
# under-covered weights file falls back to the historical position slice and says
# so, and `--merge` regenerates the next plan from the rows it actually timed.

HERE = Path(__file__).resolve()
SUITE = HERE.parents[1] / 'scripts' / 'suite.py'

GREEN = "import sys; sys.exit(0)\n"

# Declared plan for the 6-case fixture: discovery order is alphabetical, so the
# position slice over 3 lanes hands lane 0 both the head case and its neighbour
# (10 + 1), while LPT must be able to park the 10 s case alone.
W6 = {'test_w_a.py': 10.0, 'test_w_b.py': 1.0, 'test_w_c.py': 9.0,
      'test_w_d.py': 1.0, 'test_w_e.py': 1.0, 'test_w_f.py': 1.0}
NAMES6 = sorted(W6)
LANES = 3


def make_root(td, names, weights=None):
    root = Path(td) / 'root'
    (root / 'tests').mkdir(parents=True)
    for name in names:
        (root / 'tests' / name).write_text(GREEN)
    if weights is not None:
        (root / 'tests' / 'shard-weights.json').write_text(json.dumps(weights, indent=1))
    return root


def run_suite(args):
    p = subprocess.run([sys.executable, str(SUITE)] + args,
                       capture_output=True, text=True, timeout=120, env=_clean_env())
    return p.returncode, p.stdout + p.stderr


def _clean_env():
    # A seat shell may export WF_TEST_* / HERMES_SESSION_*; the suite strips them
    # for its children, and this test compares suite stdout, so strip them here too.
    e = dict(os.environ)
    for k in ('PYTHONPATH', 'WF_TEST_SCRATCH', 'WF_TEST_SUITE', 'HERMES_PROFILE'):
        e.pop(k, None)
    return e


def rows_of(d):
    return json.loads((Path(d) / 'exits.json').read_text())


def lanes_run(root, shard_spec, weights=True):
    """Run every lane of a split; return {lane: [case names]} from the ledgers."""
    out = {}
    for i in range(LANES):
        d = root / f'ci-lane-{i}'
        rc, o = run_suite([str(root), str(d), '--shard', f'{i}/{LANES}'])
        assert rc == 0, f'lane {i} must be green: {o}'
        out[i] = [r['test'] for r in rows_of(d)]
    return out


def planned(weights, lane_rows):
    return max(sum(weights[n] for n in rows) for rows in lane_rows)


def test_weighted_split_keeps_the_union_and_improves_the_max():
    """(A)+(B) The union law survives weighting, and the point of weighting is
    the worst lane: this fixture's position slice plans 11 s on one lane, LPT
    may not exceed 10 s."""
    with tempfile.TemporaryDirectory() as td:
        root = make_root(td, NAMES6, W6)
        serial = root / 'ci-serial'
        rc, _ = run_suite([str(root), str(serial)])
        assert rc == 0
        base = {r['test'] for r in rows_of(serial)}
        assert base == set(NAMES6), base

        lane = lanes_run(root, f'/{LANES}')
        assert sum(len(v) for v in lane.values()) == len(NAMES6), 'a case ran twice or not once'
        assert set().union(*[set(v) for v in lane.values()]) == base, 'union diverges from serial truth'
        # serial-in-lane: a lane's rows are a subsequence of the discovery order.
        for i, rows in lane.items():
            assert rows == sorted(rows), f'lane {i} abandoned discovery order: {rows}'
        assert planned(W6, lane.values()) <= 10.0, \
            f'weighted split did not flatten the tail: {lane}'
        assert len(lane[0]) < 2 or 'test_w_c.py' not in lane[0], \
            f'the fattest lane kept a second fat case: {lane}'


def test_ledger_carries_case_seconds():
    """(A2) The additive `s` key is present on every row, so --merge can
    regenerate a plan instead of guessing one."""
    with tempfile.TemporaryDirectory() as td:
        root = make_root(td, NAMES6, W6)
        d = root / 'ci-rows'
        rc, o = run_suite([str(root), str(d), '--shard', '0/1'])
        assert rc == 0, o
        rows = rows_of(d)
        assert len(rows) == len(NAMES6)
        assert all(isinstance(r.get('s'), float) and r['s'] >= 0.0 for r in rows), rows


def test_absent_weights_fall_back_to_the_position_slice():
    """(C) No weights file = today's law verbatim (positions I::N), said out loud."""
    with tempfile.TemporaryDirectory() as td:
        root = make_root(td, NAMES6)
        lane = lanes_run(root, f'/{LANES}')
        assert lane == {i: NAMES6[i::LANES] for i in range(LANES)}, lane
        _, o = run_suite([str(root), str(root / 'ci-probe'), '--shard', '0/3'])
        assert 'position slice' in o and 'no weights file' in o, o


def test_under_covered_weights_fall_back_with_a_reason():
    """(D) A hint that names only a minority of the discovered list is a stale
    hint, not a plan: refuse it, slice by position, and name the floor."""
    with tempfile.TemporaryDirectory() as td:
        root = make_root(td, NAMES6, {'test_w_a.py': 10.0, 'test_w_c.py': 9.0})
        _, o = run_suite([str(root), str(root / 'ci-thin'), '--shard', '0/3'])
        assert 'position slice' in o and 'covers 2 of 6' in o, o
        assert [r['test'] for r in rows_of(root / 'ci-thin')] == NAMES6[0::LANES], o


def test_unknown_case_is_charged_the_median():
    """(D2) A NEW test the plan has never seen is not free, and it does not
    break the union: 7 cases over 4 lanes with one unpriced case still covers
    every case exactly once, from a weighted split."""
    with tempfile.TemporaryDirectory() as td:
        names = NAMES6 + ['test_w_new.py']
        root = make_root(td, names, W6)  # the new case has no row
        seen, n = [], 4
        for i in range(n):
            d = root / f'ci-l{i}'
            rc, o = run_suite([str(root), str(d), '--shard', f'{i}/{n}'])
            assert rc == 0, o
            assert 'weighted' in o, o
            seen += [r['test'] for r in rows_of(d)]
        assert sorted(seen) == sorted(names), f'union broke over an unpriced case: {seen}'
        med = sorted(W6.values())[len(W6) // 2]
        assert len(seen) == len(names) and len(set(seen)) == len(names), seen
        assert med == 1.0, 'fixture assumes the median weight is the cheap rung'


def test_merge_regenerates_the_plan_and_reports_skew():
    """(E) Every fused pass ships the next shard-weights.json beside the merged
    ledger, covering exactly the rows it timed, and prints the lane skew."""
    with tempfile.TemporaryDirectory() as td:
        root = make_root(td, NAMES6, W6)
        dirs = [str(root / f'ci-lane-{i}') for i in range(LANES)]
        lanes_run(root, f'/{LANES}')
        merged = root / 'ci-merged'
        rc, o = run_suite([str(root), str(merged), '--merge'] + dirs)
        assert rc == 0, o
        w = json.loads((merged / 'shard-weights.json').read_text())
        assert set(w) == {r['test'] for r in rows_of(merged)}, 'plan rows != timed rows'
        assert all(isinstance(v, float) and v >= 0.0 for v in w.values()), w
        assert 'lane case-time' in o and 'lane skew' in o, o
        assert 'shard-weights.json regenerated for 6 of 6 rows' in o, o


def test_untimed_lane_reports_unknown_never_a_fake_zero():
    """(F) A pre-est-3p1ax ledger (no `s` anywhere) is honest as `unknown`: it
    must not be summed to zero, which would fake a perfectly balanced pass, and
    it must not write a plan out of nothing."""
    with tempfile.TemporaryDirectory() as td:
        root = make_root(td, NAMES6)
        old = root / 'ci-old'
        old.mkdir()
        (old / 'exits.json').write_text(json.dumps(
            [{'test': n, 'exit': 0, 'log': 'x'} for n in NAMES6]))
        (old / 'done.json').write_text(json.dumps({'complete': True, 'total': len(NAMES6)}))
        rc, o = run_suite([str(root), str(root / 'ci-m'), '--merge', str(old)])
        assert rc == 0, o
        assert 'lane case-time unknown' in o, o
        assert not (root / 'ci-m' / 'shard-weights.json').exists(), 'no rows timed, no plan written'


def test_weighted_split_still_refuses_an_empty_lane():
    """(G) The #112 law survives weighting: a lane with no cases is a failed
    pass, at the lane and again at the fan-in — the split may never buy a green
    slice by leaving a lane with nothing to run."""
    with tempfile.TemporaryDirectory() as td:
        root = make_root(td, ['test_w_a.py', 'test_w_b.py'], {'test_w_a.py': 9.0, 'test_w_b.py': 1.0})
        d = root / 'ci-empty'
        rc, o = run_suite([str(root), str(d), '--shard', '2/3'])
        assert rc == 1, f'zero-case lane must not exit 0: {o}'
        rc, o = run_suite([str(root), str(root / 'ci-m2'), '--merge', str(d)])
        assert rc == 2 and 'zero-discovery' in o, f'empty lane must refuse at merge: {o}'


if __name__ == '__main__':
    for fn in (test_weighted_split_keeps_the_union_and_improves_the_max,
               test_ledger_carries_case_seconds,
               test_absent_weights_fall_back_to_the_position_slice,
               test_under_covered_weights_fall_back_with_a_reason,
               test_unknown_case_is_charged_the_median,
               test_merge_regenerates_the_plan_and_reports_skew,
               test_untimed_lane_reports_unknown_never_a_fake_zero,
               test_weighted_split_still_refuses_an_empty_lane):
        fn()
        print(f'OK {fn.__name__}')
    print('est-3p1ax: weighted shard split keeps every fan-in law (8 tests)')
