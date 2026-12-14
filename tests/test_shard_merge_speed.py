import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

# ci-speed contract test: `suite.py --shard I/N` + `--merge` must reproduce the
# serial pass's ledger EXACTLY (same cases, same exits), and every fan-in refusal
# (missing lane, interrupted marker, empty lane, disjointness) must turn red —
# the shard/merge modes may bound wall clock, never the gate's honesty.

HERE = Path(__file__).resolve()
SUITE = HERE.parents[1] / 'scripts' / 'suite.py'

GREEN = "import sys; sys.exit(0)\n"
RED = "import sys; sys.exit(3)\n"


def make_root(td, names):
    root = Path(td) / 'root'
    (root / 'tests').mkdir(parents=True)
    for name, body in names.items():
        (root / 'tests' / name).write_text(body)
    return root


def run_suite(args, *, attempt=None):
    env = dict(os.environ)
    if attempt is None:
        env.pop('GITHUB_RUN_ATTEMPT', None)
    else:
        env['GITHUB_RUN_ATTEMPT'] = str(attempt)
    p = subprocess.run([sys.executable, str(SUITE)] + args, env=env,
                       capture_output=True, text=True, timeout=90)
    return p.returncode, p.stdout


def ledger_of(out):
    return {r['test']: r['exit'] for r in json.loads((out / 'exits.json').read_text())}


def test_shard_merge_reproduces_serial_ledger():
    with tempfile.TemporaryDirectory() as td:
        names = {f'test_ci_speed_{i}.py': (RED if i == 2 else GREEN) for i in range(5)}
        root = make_root(td, names)

        # serial reference pass (rc 1: it contains a red)
        serial = root / 'ci-serial'
        rc, _ = run_suite([str(root), str(serial)])
        assert rc == 1, f'serial reference must exit 1, got {rc}'
        base = ledger_of(serial)
        assert len(base) == 5 and sum(v != 0 for v in base.values()) == 1
        _mk = json.loads((serial / 'done.json').read_text())
        assert _mk['complete'] is True and _mk['total'] == 5, _mk
        assert _mk.get('subject', '').startswith('tests-sha256:'), _mk
        assert set(_mk) <= {'complete', 'total', 'shard', 'run_attempt', 'subject'}, _mk

        # 3 lanes, disjoint by position; merge must fuse to the same truth.
        # A lane's rc is lane-local law: red iff THIS lane holds the red case.
        dirs = []
        for i in range(3):
            d = root / f'ci-shard-{i}'
            rc, out = run_suite([str(root), str(d), '--shard', f'{i}/3'])
            lane = ledger_of(d)
            assert rc == (1 if any(v != 0 for v in lane.values()) else 0), \
                f'lane {i} rc diverges from its own rows:\n{out}'
            mk = json.loads((d / 'done.json').read_text())
            assert mk['complete'] is True and mk['shard'] == f'{i}/3'
            dirs.append(str(d))
        merged = root / 'ci-merged'
        rc, out = run_suite([str(root), str(merged), '--merge'] + dirs)
        assert rc == 1, f'merge must be red while a row is red:\n{out}'
        assert ledger_of(merged) == base, 'merged ledger diverges from serial truth'
        assert json.loads((merged / 'done.json').read_text())['total'] == 5
        assert 'TOTAL 5 FAIL 1 (merged)' in out
        adm = json.loads((merged / 'admission.json').read_text())
        assert adm['green'] is False and adm['zero_discovery'] is False


def test_green_merge_is_green():
    with tempfile.TemporaryDirectory() as td:
        names = {f'test_ci_speed_{i}.py': GREEN for i in range(5)}
        root = make_root(td, names)
        dirs = []
        for i in range(2):
            d = root / f'ci-shard-{i}'
            rc, out = run_suite([str(root), str(d), '--shard', f'{i}/2'])
            assert rc == 0, f'green lane must exit 0:\n{out}'
            dirs.append(str(d))
        merged = root / 'ci-merged'
        rc, out = run_suite([str(root), str(merged), '--merge'] + dirs)
        assert rc == 0, f'all-green lanes must merge green:\n{out}'
        assert 'TOTAL 5 FAIL 0 (merged)' in out
        assert json.loads((merged / 'admission.json').read_text())['green'] is True


def test_fan_in_refusals():
    with tempfile.TemporaryDirectory() as td:
        names = {f'test_ci_speed_{i}.py': GREEN for i in range(5)}
        root = make_root(td, names)

        good = root / 'ci-shard-0'
        rc, _ = run_suite([str(root), str(good), '--shard', '0/1'])
        assert rc == 0

        # interrupted lane: a valid all-green ledger WITHOUT its marker
        interrupted = root / 'ci-interrupted'
        interrupted.mkdir()
        (interrupted / 'exits.json').write_text(json.dumps(
            [{'test': f'test_ci_speed_{i}.py', 'exit': 0, 'log': 'x'} for i in range(5)]))
        rc, out = run_suite([str(root), str(root / 'out-i'), '--merge',
                             str(good), str(interrupted)])
        assert rc == 2 and 'done.json' in out, f'interrupted lane must refuse:\n{out}'
        # refused invocation leaves no standing green receipt
        assert not (root / 'out-i' / 'admission.json').exists()

        # missing lane dir entirely
        rc, out = run_suite([str(root), str(root / 'out-m'), '--merge',
                             str(good), str(root / 'does-not-exist')])
        assert rc == 2 and 'unusable' in out, f'missing lane must refuse:\n{out}'

        # zero-discovery lane: shard 7/8 over 5 cases runs nothing
        empty = root / 'ci-empty'
        rc, out = run_suite([str(root), str(empty), '--shard', '7/8'])
        assert rc == 1, f'zero-discovery shard must not exit 0:\n{out}'
        rc, out = run_suite([str(root), str(root / 'out-e'), '--merge',
                             str(good), str(empty)])
        assert rc == 2 and 'zero-discovery' in out, f'empty lane must refuse at merge:\n{out}'

        # disjointness: same lane fused twice
        rc, out = run_suite([str(root), str(root / 'out-d'), '--merge',
                             str(good), str(good)])
        assert rc == 2 and 'disjoint' in out, f'duplicate rows must refuse:\n{out}'


def test_merge_requires_current_attempt_for_stamped_shards():
    with tempfile.TemporaryDirectory() as td:
        root = make_root(td, {'test_a.py': GREEN, 'test_b.py': GREEN})
        a, b, merged = root / 'shard-a', root / 'shard-b', root / 'merged'
        for i, lane in enumerate((a, b)):
            rc, log = run_suite([str(root), str(lane), '--shard', f'{i}/2'], attempt=2)
            assert rc == 0, log
        args = [str(root), str(merged), '--merge', str(a), str(b)]
        rc, log = run_suite(args)
        assert rc == 0, log
        merged_done = json.loads((merged / 'done.json').read_text())
        assert merged_done['run_attempt'] == 2, merged_done
        rc, log = run_suite(args, attempt=2)
        assert rc == 0 and ledger_of(merged) == {'test_a.py': 0, 'test_b.py': 0}, log
        marker = b / 'done.json'
        done = json.loads(marker.read_text())
        assert done['run_attempt'] == 2, done
        marker.write_text(json.dumps({**done, 'run_attempt': 1}))
        rc, log = run_suite(args, attempt=2)
        assert rc == 2 and str(marker) in log and 'run_attempt' in log, (rc, log)
        assert not any((merged / f).exists() for f in ('done.json', 'exits.json', 'admission.json'))
        del done['run_attempt']
        marker.write_text(json.dumps(done))
        rc, log = run_suite(args)
        assert rc == 2 and 'attempt' in log.lower(), (rc, log)
        assert not any((merged / f).exists()
                       for f in ('done.json', 'exits.json', 'admission.json'))
        rc, log = run_suite(args, attempt=2)
        assert rc == 0 and str(marker) in log and 'legacy' in log, (rc, log)
        merged_done = json.loads((merged / 'done.json').read_text())
        assert 'run_attempt' not in merged_done, merged_done

        # All-legacy attempt markers remain accepted without inventing a stamp.
        marker_a = a / 'done.json'
        done_a = json.loads(marker_a.read_text())
        del done_a['run_attempt']
        marker_a.write_text(json.dumps(done_a))
        rc, log = run_suite(args)
        assert rc == 0, log
        assert 'run_attempt' not in json.loads((merged / 'done.json').read_text())

        # Stamped shards from different attempts must not combine even when
        # the merge invocation has no Actions attempt pin to compare against.
        for lane, attempt in ((a, 1), (b, 2)):
            path = lane / 'done.json'
            done = json.loads(path.read_text())
            done['run_attempt'] = attempt
            path.write_text(json.dumps(done))
        rc, log = run_suite(args)
        assert rc == 2 and 'run_attempt' in log and 'attempt' in log.lower(), (rc, log)
        assert not any((merged / f).exists()
                       for f in ('done.json', 'exits.json', 'admission.json'))


def test_merge_rejects_mixed_and_foreign_subjects():
    with tempfile.TemporaryDirectory() as td:
        td = Path(td)
        a = make_root(td / 'a', {'test_a.py': GREEN})
        b = make_root(td / 'b', {'test_b.py': GREEN})
        target = make_root(td / 'target', {'test_target.py': GREEN})
        out_a, out_b = a / 'out-a', b / 'out-b'
        for root, out in ((a, out_a), (b, out_b)):
            rc, log = run_suite([str(root), str(out), '--shard', '0/1'], attempt=2)
            assert rc == 0, log
        merged = target / 'out-mixed'
        rc, log = run_suite([str(target), str(merged), '--merge',
                             str(out_a), str(out_b)], attempt=2)
        assert rc == 2 and 'subject' in log.lower(), (rc, log)
        assert not any((merged / f).exists()
                       for f in ('done.json', 'exits.json', 'admission.json'))

        # Equal shard subjects are still foreign when merged against another
        # tree; the receiver may not relabel them as its own source.
        source = make_root(td / 'source', {'test_a.py': GREEN, 'test_b.py': GREEN})
        foreign = make_root(td / 'foreign', {
            'test_a.py': GREEN + '# a different source tree\n',
            'test_b.py': GREEN + '# a different source tree\n',
        })
        shard_a, shard_b = source / 'shard-a', source / 'shard-b'
        for i, lane in enumerate((shard_a, shard_b)):
            rc, log = run_suite([str(source), str(lane), '--shard', f'{i}/2'], attempt=2)
            assert rc == 0, log
        foreign_out = foreign / 'out-foreign'
        rc, log = run_suite([str(foreign), str(foreign_out), '--merge',
                             str(shard_a), str(shard_b)], attempt=2)
        assert rc == 2 and 'subject' in log.lower(), (rc, log)
        assert not any((foreign_out / f).exists()
                       for f in ('done.json', 'exits.json', 'admission.json'))


def test_legacy_subject_merge_does_not_invent_provenance():
    with tempfile.TemporaryDirectory() as td:
        root = make_root(td, {'test_a.py': GREEN, 'test_b.py': GREEN})
        a, b, merged = root / 'shard-a', root / 'shard-b', root / 'merged'
        subjects = []
        for i, lane in enumerate((a, b)):
            rc, log = run_suite([str(root), str(lane), '--shard', f'{i}/2'], attempt=2)
            assert rc == 0, log
            done_path = lane / 'done.json'
            done = json.loads(done_path.read_text())
            assert done.get('subject'), done
            subjects.append(done['subject'])
            del done['subject']
            done_path.write_text(json.dumps(done))
        args = [str(root), str(merged), '--merge', str(a), str(b)]
        rc, log = run_suite(args, attempt=2)
        assert rc == 0, log
        done = json.loads((merged / 'done.json').read_text())
        assert 'subject' not in done, done
        assert done['run_attempt'] == 2, done

        # Combining a legacy marker with a stamped marker cannot establish one
        # source, even though the one present subject matches the current tree.
        marker = a / 'done.json'
        done = json.loads(marker.read_text())
        done['subject'] = subjects[0]
        marker.write_text(json.dumps(done))
        rc, log = run_suite(args, attempt=2)
        assert rc == 2 and 'legacy' in log.lower() and 'subject' in log.lower(), (rc, log)
        assert not any((merged / f).exists()
                       for f in ('done.json', 'exits.json', 'admission.json'))


def test_shard_arg_validation():
    with tempfile.TemporaryDirectory() as td:
        root = make_root(td, {'test_ci_speed_0.py': GREEN})
        for bad in (['--shard', 'x/2'], ['--shard', '2/2'], ['--shard', '-1/2'], ['--shard', '0']):
            rc, out = run_suite([str(root), str(root / 'o')] + bad)
            assert rc == 2, f'{bad} must exit 2'
        rc, out = run_suite([str(root), str(root / 'o'), '--shard', '0/2', '--merge', 'x'])
        assert rc == 2 and 'exclusive' in out


if __name__ == '__main__':
    tests = (test_merge_requires_current_attempt_for_stamped_shards,
             test_merge_rejects_mixed_and_foreign_subjects,
             test_legacy_subject_merge_does_not_invent_provenance,
             test_shard_merge_reproduces_serial_ledger, test_green_merge_is_green,
             test_fan_in_refusals, test_shard_arg_validation)
    for fn in tests:
        fn()
        print(f'OK {fn.__name__}')
    print(f'ci-speed: shard/merge contract green ({len(tests)} tests)')
