#!/usr/bin/env python3
"""Executable machine-watch contract: probe transitions and native gate scheduling."""
import copy
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time

ROOT = Path(__file__).resolve().parents[1]
GRAPH = json.loads((ROOT / 'examples/release/machine-watch.workflow.json').read_text())


def argv(root):
    # 133387 ask #3: the shipped probe roots itself under $HERMES_HOME by
    # default; tests steer the root with the MW_STATE_ROOT override (the
    # probe reads it FIRST), so the executed bytes are the shipped bytes.
    return list(GRAPH['nodes'][1]['wait']['until_argv'])


def check(root, cmd):
    root.mkdir(parents=True, exist_ok=True)
    file = root / 'check_cmd.txt'
    if cmd is None:
        file.unlink(missing_ok=True)
    else:
        file.write_text(cmd)
    # est-bwqq1 (#699): direct-probe wall 5 -> 30. Same class as the cadence
    # retime in native_engine: under suite-load storms the probe boot exceeds
    # 5s and the SIGKILL (last_exit=-9) pollutes the transition table; the
    # table never depends on the wall, and 30s is ~175x measured p90 boot.
    p = subprocess.run(argv(root), capture_output=True, text=True, timeout=30,
                     env=dict(os.environ, MW_STATE_ROOT=str(root)))
    return p.returncode, (root / 'probe_broken').exists(), p.stderr


def probe_transitions(tmp):
    s = tmp / 'transitions'
    cases = [('exit 1', 1, False), ('exit 2', 2, True),
             ('exit 1', 1, True), ('true', 0, False)]
    for cmd, rc, sticky in cases:
        got, marked, stderr = check(s, cmd)
        assert (got, marked) == (rc, sticky), (cmd, got, marked)
        if rc == 2:
            assert 'probe broken' in stderr and 'adapter exit 2' in stderr
    assert (s / 'transition.claim').exists()
    assert check(s, 'true')[0] == 1  # unchanged healthy: no second report
    assert check(s, 'exit 1')[0] == 1  # genuine unhealthy re-arms
    assert not (s / 'transition.claim').exists()
    assert check(s, 'true')[0] == 0
    for cmd in (None, '', '  \t  '):
        q = tmp / ('missing' if cmd is None else 'empty' if not cmd else 'blank')
        got, marked, stderr = check(q, cmd)
        assert (got, marked) == (2, True), (cmd, got, marked)
        assert 'probe broken' in stderr
        assert check(q, 'exit 1')[:2] == (1, True)
        assert check(q, 'true')[:2] == (0, False)
    s = tmp / 'broken-retarget'
    assert check(s, 'exit 2')[:2] == (2, True)
    assert check(s, ' ')[0] == 2
    assert (s / 'probe_broken').exists()
    print('PASS probe transition table 1,2,1,0, blank fail-closed, sticky marker')


def native_engine(tmp):
    # Only root/cadence/deadline are redirected; the shipped inline argv is executed.
    os.environ['HERMES_HOME'] = str(tmp / 'home')
    os.environ['WF_RUNS_ROOT'] = str(tmp / 'runs')
    (tmp / 'home').mkdir()
    (tmp / 'home' / 'config.yaml').write_text('{}\n')
    sys.path.insert(0, str(ROOT))
    spec = importlib.util.spec_from_file_location('watch94door', ROOT / '__init__.py')
    door = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(door)
    import wf_test_isolation as _iso71
    _iso71.install(door)
    fake = tmp / 'fake_hermes.py'
    fake.write_text('''#!/usr/bin/env python3
import json, os, pathlib, re, sys
q=pathlib.Path(sys.argv[sys.argv.index('--query-file')+1]).read_text()
s=pathlib.Path(os.environ['MW_STATE']); s.mkdir(exist_ok=True,parents=True)
with (pathlib.Path(os.environ['MW_ROOT'])/'children.jsonl').open('a') as f:
 f.write(json.dumps({'kind':'bootstrap' if 'Install the watch probe.' in q else 'report'})+'\\n')
if 'Install the watch probe.' in q:
 cmd=q.split('check_cmd.txt:\\n',1)[1].split('\\n4)',1)[0]
 (s/'check_cmd.txt').write_text(cmd+'\\n')
 out={'watch_name':'test-watch','check_cmd':cmd,'state_written':True}
else:
 if os.environ.get('MW_ACK')=='1':
  (s/'delivered.transition').write_text('test-watch accepted\\n')
 out={'released':True,'report':'test-watch cleared'}
print('```json\\n'+json.dumps(out)+'\\n```',flush=True)
''')
    fake.chmod(0o755)
    door._hermes_bin = lambda: str(fake)
    procs = {}
    streams = []
    state = tmp / 'state'
    state.mkdir()
    def spawn(run):
        env = dict(os.environ, MW_STATE=str(state), MW_ROOT=str(tmp), MW_ACK='1',
                 MW_STATE_ROOT=str(state))
        f = (run / 'native-runner.log').open('w')
        streams.append(f)
        procs[run.name] = subprocess.Popen(
            [sys.executable, str(ROOT / 'wf.py'), 'run', run.name],
            env=env, stdout=f, stderr=subprocess.STDOUT)
    door._spawn_runner = spawn
    g = copy.deepcopy(GRAPH)
    for n in g['nodes']:
        if 'goal' in n:
            n['goal'] = n['goal'].replace('$HERMES_HOME/machine-watch-example', str(state))
    # est-jggzt (#592) retime, same discipline as #550/#581: at the old budgets
    # (1.5s bounded wait / 6s two-park loop / 12s runner join) this file flakes
    # 3/5 on the estate host AND 3/5 on clean main in the SAME interleaved A/B
    # (receipts: repo-admin/est-jggzt/mw-ab.json, 7faed79 vs 7ae347d, /opt venv
    # + pinned core) — the red is the load window, not release content. The
    # estate host is never quiet (tenant load ~25/72 cores), and the REAL
    # killer is the per-probe budget: wf.py runs each until_argv attempt with
    # timeout=min(every, 300), so the old every_s=.15 SIGKILLed the probe
    # before /usr/bin/python3 could even start+run (last_exit=-9; receipts:
    # repo-admin/est-jggzt/mwdiag + mw-cure3.log) — measured probe latency at
    # load 32: p50=0.153s p90=0.171s, straddling the old budget exactly.
    # est-bwqq1 (#699): the est-jggzt every_s=1.0 override re-straddles the
    # full-pass storm tail — the nightly serial ledger parked last_exit=-9 != 2,
    # i.e. SIGKILL still beat the 1.0s budget. The shipped example uses
    # every_s=3.0 and never flakes, so the override is DROPPED: the executed
    # cadence is the shipped cadence (~17x measured p90). timeout_s=30 stays,
    # and with it the 90s join and the 75s two-park loop — every assertion
    # still stands: a gate that never parks still dies on the same checks,
    # just later.
    # est-7ub5o: the cadence still doubled as the probe's kill budget, so a
    # probe that needed more than 3 s to start was killed (last_exit=-9) before
    # it could give its verdict. The gate has its own knob for that budget; the
    # cadence stays the shipped one. Red run 2789 attempt 1 shard 10 read
    # last_exit != 2 after two parks. Measurements: a 5 s probe start stays
    # inside the 30 s budget (25 s room) and the leg is green; two attempts of
    # at most 30 s each plus one 3 s cadence = 63 s inside the 75 s loop
    # (12 s room).
    g['nodes'][1]['wait'].update(until_argv=argv(state), timeout_s=30,
                                 check_timeout_s=30)
    args = {'graph':g, 'name':'native-machine-watch',
            'run_context':{'watch_name':'test-watch','check_cmd':'true'},
            'lane_key':'example/machine-watch-94'}
    def start():
        r = door.act_run(args)
        assert 'run_id' in r, r
        path = tmp / 'runs' / r['run_id']
        return r, path
    def finish(r, path):
        # Join must exceed the FULL worst-case lifecycle it contains: the gate
        # wait alone can spend 30s before the runner settles, so the join is
        # 90s — beyond wait(30) + spawn + bootstrap child + settle. A runner
        # still alive past 90s is a real hang, not a scheduling artifact.
        procs[r['run_id']].wait(timeout=90)  # est-jggzt (#592): join widened past the wait budget, see retime note above
        return json.loads((path / 'runner_exit.json').read_text())
    try:
        first, path = start()
        assert finish(first, path)['reason'] == 'done'
        assert (state / 'delivered.transition').exists()
        # Fresh completed dispatches with the same lane_key MUST NOT spawn report.
        again, path2 = start()
        assert again['run_id'] != first['run_id']
        assert finish(again, path2)['reason'] != 'done'
        events = [json.loads(line) for line in (path2 / 'events.jsonl').read_text().splitlines()]
        assert not any(e['event']=='node.started' and e.get('node')=='report' for e in events)
        # Broken -> blank retarget in one native gate run must never release.
        (state / 'check_cmd.txt').write_text('exit 1')
        # The next dispatch's bootstrap re-installs the seeded command.
        args['run_context']['check_cmd']='exit 2'
        broken, path3 = start()
        deadline = time.monotonic() + 75  # est-jggzt (#592): two parks now cost up to 2x30s plus dispatch slack, see retime note above
        while time.monotonic() < deadline:
            parked = path3 / 'gates/watch.parked.json'
            park = json.loads(parked.read_text()) if parked.exists() else {}
            if park.get('attempt', 0) >= 2:
                break
            time.sleep(.03)
        else:
            raise AssertionError('broken native probe did not park twice')
        assert (state / 'probe_broken').exists()
        assert park['last_exit'] == 2, park
        (state / 'check_cmd.txt').write_text('  ')
        assert finish(broken, path3)['reason'] != 'done'
        assert (state / 'probe_broken').exists()
        delivered = [json.loads(l) for l in (tmp / 'children.jsonl').read_text().splitlines()]
        assert sum(e['kind']=='report' for e in delivered) == 1
        print('PASS native gate release, broken park, empty retarget, completed-run dedup')
    finally:
        for proc in procs.values():
            if proc.poll() is None:
                proc.kill(); proc.wait()
        for f in streams:
            f.close()


if __name__ == '__main__':
    with tempfile.TemporaryDirectory() as d:
        t = Path(d)
        probe_transitions(t)
        native_engine(t)
