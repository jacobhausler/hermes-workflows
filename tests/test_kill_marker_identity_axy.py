#!/usr/bin/env python3
"""w2-26 (hwsep-axy): the lane-kill marker is bound to the definition it killed.

A permanent, identity-free `kill/<id>.json` re-killed every later generation of
the same node id: redrive relaunched the lane and the fresh spawn died on
arrival (wf.py `_lane_killed` is an existence test, act_kill wrote only
{node, at}). The marker now carries the node's efp and is honored only while
that identity is current; an amendment/redrive moves the identity and the
marker stops applying BY ITSELF, with no cleanup verb for the operator to run.
Legacy unstamped markers keep their old meaning (honored), so historical runs
are unchanged.
"""
from contextlib import ExitStack
import errno
import importlib.util
import json
import os
from pathlib import Path
import select
import signal
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / 'tests')]
import wf
import wf_test_isolation

spec = importlib.util.spec_from_file_location('kill_door', ROOT / '__init__.py')
door = importlib.util.module_from_spec(spec)
spec.loader.exec_module(door)
wf_test_isolation.install(door)
common = door._common


def put(path, value):
    # The way the product writes: act_amend lands graph.json as a tmp file plus
    # os.replace (atomic rename, new inode). The stamp the new inode carries is
    # then PINNED back to the one the old file had, because that is the exact
    # collision the byte key exists for: two renames of equal-length JSON a
    # clock tick apart are indistinguishable to a (mtime_ns, size) key, and a
    # fixture that lets the clock decide reds the stamp key only sometimes.
    # Pinned, this file's assertion fails on the stamp key every run and passes
    # on the byte key every run — the guard enforces the lesson, not the clock.
    prev = path.stat() if path.exists() else None
    tmp = path.with_name(path.name + f'.{os.getpid()}.tmp')
    tmp.write_text(json.dumps(value))
    os.replace(tmp, path)
    if prev is not None:
        os.utime(path, ns=(prev.st_atime_ns, prev.st_mtime_ns))


class KillMarkerIdentity(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.dict(os.environ, {'WF_RUNS_ROOT': str(self.root)}))
        self.enterContext(patch.object(door, '_gw_restart_window_match', return_value=False))
        self.enterContext(patch.object(door._orphan_watch, 'revoke_run'))

    def scene(self, *nodes):
        run = self.root / 'axiom'
        (run / 'nodes').mkdir(parents=True)
        put(run / 'graph.json', {'name': 'axiom', 'nodes': list(nodes)})
        put(run / 'run.json', {})
        return run

    def test_marker_carries_the_definition_it_killed(self):
        agent = {'id': 'work', 'type': 'agent', 'goal': 'old work'}
        run = self.scene(agent)
        with patch.object(door, '_stop_custody', return_value={}), \
             patch.object(door, '_gateway_cancel_suffix', return_value=''):
            self.assertTrue(door.act_kill({'run_id': run.name, 'node': 'work'}).get('ok'))
        marker = json.loads((run / 'kill/work.json').read_text())
        self.assertEqual(marker.get('efp'), wf.efp({'work': agent}, agent), marker)
        self.assertEqual(marker.get('fp_rule_version'), common.FP_RULE_VERSION)
        self.assertEqual(marker.get('node'), 'work')

    def test_same_definition_stays_killed(self):
        # Compatibility pin: nothing about the stamp weakens the kill itself.
        agent = {'id': 'work', 'type': 'agent', 'goal': 'same work'}
        run = self.scene(agent)
        (run / 'kill').mkdir()
        put(run / 'kill/work.json', {'node': 'work', 'efp': wf.efp({'work': agent}, agent),
                                     'fp_rule_version': common.FP_RULE_VERSION})
        self.assertTrue(wf._lane_killed(run, 'work'))

    def test_amended_definition_is_not_killed(self):
        old = {'id': 'work', 'type': 'agent', 'goal': 'old work'}
        new = dict(old, goal='new work')
        run = self.scene(old)
        (run / 'kill').mkdir()
        put(run / 'kill/work.json', {'node': 'work', 'efp': wf.efp({'work': old}, old),
                                     'fp_rule_version': common.FP_RULE_VERSION})
        self.assertTrue(wf._lane_killed(run, 'work'))
        put(run / 'graph.json', {'name': 'axiom', 'nodes': [new]})
        self.assertFalse(wf._lane_killed(run, 'work'), 'the amended lane is still killed')

    def test_legacy_unstamped_marker_is_honored(self):
        agent = {'id': 'work', 'type': 'agent', 'goal': 'g'}
        run = self.scene(agent)
        (run / 'kill').mkdir()
        put(run / 'kill/work.json', {'node': 'work', 'at': '2026-01-01T00:00:00+00:00'})
        self.assertTrue(wf._lane_killed(run, 'work'))

    def test_unknown_or_amended_away_node_keeps_its_kill(self):
        # The kill handle is keyed by the SPAWN: an amendment that dropped the
        # node's graph entry must still end its stray child (overwatch O-9).
        agent = {'id': 'work', 'type': 'agent', 'goal': 'g'}
        run = self.scene(agent)
        (run / 'kill').mkdir()
        put(run / 'kill/work.json', {'node': 'work', 'efp': 'deadbeefdeadbeef',
                                     'fp_rule_version': common.FP_RULE_VERSION})
        put(run / 'graph.json', {'name': 'axiom', 'nodes': []})
        self.assertTrue(wf._lane_killed(run, 'work'))

    def test_unreadable_marker_stands(self):
        agent = {'id': 'work', 'type': 'agent', 'goal': 'g'}
        run = self.scene(agent)
        (run / 'kill').mkdir()
        (run / 'kill/work.json').write_text('{not json')
        self.assertTrue(wf._lane_killed(run, 'work'))

    def test_unusable_graph_shapes_stand_the_marker(self):
        # est-v6sfn r3 B1: a graph with the wrong top-level or `nodes` shape is
        # no usable definition table, so it can never affirmatively disprove a
        # current-rule stamp: the marker stands (fail-closed) instead of
        # raising out of `_lane_killed` / the sweep.
        agent = {'id': 'work', 'type': 'agent', 'goal': 'g'}
        run = self.scene(agent)
        (run / 'kill').mkdir()
        put(run / 'kill/work.json', {'node': 'work', 'efp': wf.efp({'work': agent}, agent),
                                     'fp_rule_version': common.FP_RULE_VERSION})
        for bad in ('[]', '{"nodes": true}', '{"nodes": "work"}', '{"nodes": [1, 2]}',
                    'null', '7',
                    json.dumps({'name': 'axiom', 'nodes': [dict(agent, after=True)]}),
                    json.dumps({'name': 'axiom', 'nodes': [dict(agent, after=[{'x': 1}])]})):
            (run / 'graph.json').write_text(bad)
            self.assertTrue(wf._lane_killed(run, 'work'),
                            f'current-rule marker retired under unusable graph {bad}')

    def test_deep_after_chain_keeps_identity_and_kills(self):
        # est-9wml7: a stamped node whose on-disk after chain is deeper than the
        # interpreter recursion limit must not raise out of identity evaluation;
        # its stamped marker stays honored and the sweep still signals SIGKILL.
        work = {'id': 'work', 'type': 'agent', 'goal': 'g'}
        run = self.scene(work)
        (run / 'kill').mkdir()
        depth = sys.getrecursionlimit() + 250
        nodes = [{'id': f'n{i}', 'type': 'echo', 'output': str(i)}
                 for i in range(depth)]
        nodes[0] = dict(work, after=['n1'])
        for i in range(1, depth):
            nodes[i]['after'] = [f'n{i + 1}'] if i + 1 < depth else []
        byid = {n['id']: n for n in nodes}
        put(run / 'graph.json', {'name': 'axiom', 'nodes': nodes})
        put(run / 'kill/work.json',
            {'node': 'work', 'efp': wf.efp(byid, byid['work']),
             'fp_rule_version': common.FP_RULE_VERSION})
        self.assertTrue(wf._lane_killed(run, 'work'),
                        'deep after chain escaped or retired the stamped marker')
        with _FixtureOwner() as owner:
            proc = owner.spawn()
            meta = {'_run': run, '_procs_lock': threading.Lock(),
                    '_procs': {'work:0:fixture': proc}, '_proctree_tracked': {}}
            wf._lane_kill_sweep(run, meta)
            try:
                proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                pass
            self.assertEqual(proc.returncode, -signal.SIGKILL,
                             'deep-chain stamped node escaped the sweep signal')

    def test_string_after_does_not_retire_a_live_marker(self):
        # est-9wml7: a string `after` iterates its characters in sorted() and
        # yields a computable but different identity, so the live marker was
        # retired as if the node had been amended. Malformed shape = no proof of
        # staleness: the marker stands (fail-closed).
        work = {'id': 'work', 'type': 'agent', 'goal': 'g'}
        dep = {'id': 'dep', 'type': 'echo', 'output': 'x'}
        cases = (
            ('target', [dict(work, after='dep'), dep]),
            ('ancestor', [dict(work, after=['dep']), dict(dep, after='zzz')]),
        )
        for label, nodes in cases:
            with self.subTest(position=label):
                run = self.root / f'string-after-{label}'
                (run / 'nodes').mkdir(parents=True)
                (run / 'kill').mkdir()
                put(run / 'graph.json', {'name': 'axiom', 'nodes': [work]})
                put(run / 'run.json', {})
                put(run / 'kill/work.json',
                    {'node': 'work', 'efp': wf.efp({'work': work}, work),
                     'fp_rule_version': common.FP_RULE_VERSION})
                put(run / 'graph.json', {'name': 'axiom', 'nodes': nodes})
                self.assertTrue(wf._lane_killed(run, 'work'),
                                f'{label} string after retired the live marker')

    def test_malformed_after_still_kills_through_the_kill_verb(self):
        # est-9wml7 review: _efp reads `after` as main does (no shape refusal);
        # the malformed-shape rule lives in _kill_defs. The real kill verb and
        # the real sweep (no run_state mock) must kill a live fixture child on
        # a graph whose target or ancestor carries a non-list after.
        work = {'id': 'work', 'type': 'agent', 'goal': 'g'}
        dep = {'id': 'dep', 'type': 'echo', 'output': 'x'}
        healthy = {'work': work, 'dep': dep}
        cases = (
            ('healthy', [dict(work, after=['dep']), dep]),
            ('target string', [dict(work, after='dep'), dep]),
            ('ancestor string', [dict(work, after=['dep']), dict(dep, after='zz')]),
            ('target [7]', [dict(work, after=[7]), dep]),
        )
        for index, (label, nodes) in enumerate(cases):
            with self.subTest(case=label):
                run = self.root / f'kill-verb-{index}'
                (run / 'nodes').mkdir(parents=True)
                put(run / 'run.json', {})
                put(run / 'graph.json', {'name': 'axiom', 'nodes': [work]})
                put(run / 'nodes/dep.json',
                    {'id': 'dep', 'status': 'done', 'output': 'x',
                     'efp': wf.efp(healthy, dep),
                     'fp_rule_version': common.FP_RULE_VERSION})
                put(run / 'graph.json', {'name': 'axiom', 'nodes': nodes})
                with _FixtureOwner() as owner:
                    proc = owner.spawn()
                    with patch.object(door, '_stop_custody', return_value={}), \
                         patch.object(door, '_gateway_cancel_suffix', return_value=''):
                        reply = door.act_kill({'run_id': run.name, 'node': 'work'})
                    self.assertTrue(reply.get('ok'), f'{label}: {reply}')
                    self.assertTrue((run / 'kill/work.json').is_file(),
                                    f'{label}: act_kill wrote no marker')
                    meta = {'_run': run, '_procs_lock': threading.Lock(),
                            '_procs': {'work:0:fixture': proc},
                            '_proctree_tracked': {}}
                    wf._lane_kill_sweep(run, meta)
                    try:
                        proc.wait(timeout=5)
                    except subprocess.TimeoutExpired:
                        pass
                    self.assertEqual(proc.returncode, -signal.SIGKILL,
                                     f'{label}: sweep did not signal the killed lane')

    def test_run_state_answers_on_a_string_after(self):
        # est-9wml7 review: the status read of a run with done records and a
        # string after must answer (main: pending), not raise out of identity.
        work = {'id': 'work', 'type': 'echo', 'output': 'w', 'after': ['dep']}
        dep = {'id': 'dep', 'type': 'echo', 'output': 'x'}
        run = self.scene(work, dep)
        byid = {n['id']: n for n in (work, dep)}
        for n in (work, dep):
            put(run / f'nodes/{n["id"]}.json',
                {'id': n['id'], 'status': 'done', 'output': 'x',
                 'efp': wf.efp(byid, n), 'fp_rule_version': common.FP_RULE_VERSION})
        put(run / 'graph.json',
            {'name': 'axiom', 'nodes': [dict(work, after='dep'), dep]})
        state = common.run_state(run)
        self.assertIsInstance(state, dict)
        self.assertEqual(state['status'], 'pending')
        self.assertEqual(state['nodes']['work']['status'], 'pending')
        self.assertEqual(state['nodes']['dep']['status'], 'done')

    def test_redrive_relaunches_a_killed_lane(self):
        # The redrive half (already landed): the retire happens under the same
        # lock, before the failed receipt is dropped.
        agent = {'id': 'work', 'type': 'agent', 'goal': 'g'}
        run = self.scene(agent)
        (run / 'kill').mkdir()
        put(run / 'kill/work.json', {'node': 'work', 'efp': wf.efp({'work': agent}, agent),
                                     'fp_rule_version': common.FP_RULE_VERSION})
        put(run / 'nodes/work.json', {'status': 'failed', 'error_class': 'killed',
                                      'efp': wf.efp({'work': agent}, agent),
                                      'fp_rule_version': common.FP_RULE_VERSION})
        common.append_event(run, 'run.failed')
        put(run / 'runner_exit.json', {'reason': 'failed'})
        seen = []
        with patch.object(door, '_respawn_runner', side_effect=lambda r: seen.append(
                (r / 'kill/work.json').exists())):
            reply = door.act_redrive({'run_id': run.name})
        self.assertTrue(reply.get('ok'), reply)
        self.assertEqual(seen, [False], 'the relaunched lane is still marked killed')


def _spawn_fixture():
    """An isolated fixture child in its own session — never a real worker/run."""
    return subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(60)'],
                            stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                            stderr=subprocess.DEVNULL, start_new_session=True)


def _reap(proc):
    if proc.poll() is None:
        try:
            proc.kill()
        except Exception:
            pass
    try:
        proc.wait(timeout=5)
    except Exception:
        pass


def _group_has_member(pgid):
    for name in os.listdir('/proc'):
        if not name.isdigit():
            continue
        try:
            fields = Path(f'/proc/{name}/stat').read_text().rsplit(')', 1)[1].split()
        except OSError:
            continue
        if int(fields[2]) == pgid:
            return True
    return False


def _stop_fixture(proc, graceful=False):
    """Reap ONE owned fixture child. `graceful` lets the fixture parent kill
    and wait its own helper on SIGTERM first; only a stuck parent falls back
    to a bounded owned-group SIGKILL, and a leftover session-group member is
    swept only when the group belongs to this fixture (an empty group is never
    touched)."""
    if graceful and proc.poll() is None:
        try:
            proc.terminate()        # parent handler kills+waits its helper
        except OSError:
            pass
        try:
            proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            pass
    if proc.poll() is None:
        try:
            os.killpg(proc.pid, signal.SIGKILL)   # bounded owned-group fallback
        except OSError:
            pass
        try:
            proc.kill()
        except OSError:
            pass
    try:
        proc.wait(timeout=5)
    except Exception:
        pass
    if graceful and proc.poll() is not None and _group_has_member(proc.pid):
        # Belt for a fixture parent that died before it could reap its helper:
        # the session group is the parent's pid, so a survivor is SIGKILLed in
        # place (an empty group is never touched).
        try:
            os.killpg(proc.pid, signal.SIGKILL)
        except OSError:
            pass


class _FixtureOwner(ExitStack):
    """Scoped custody for every fixture child a test spawns.

    The owner is entered BEFORE the FIRST spawn; each successful Popen is
    registered for teardown the instant it exists, so a forced startup failure
    (e.g. EAGAIN on a later spawn) or a partial ready handoff still leaves no
    surviving fixture when the scope exits. One cleanup pattern for every
    helper; `procs` keeps the handles for the end-of-test reaped assertion."""

    def __init__(self):
        super().__init__()
        self.procs = []

    def spawn(self, graceful=False):
        proc = _spawn_fixture()
        self.procs.append(proc)
        self.callback(_stop_fixture, proc, graceful=graceful)
        return proc

    def spawn_popen(self, args, graceful=False, **kwargs):
        proc = subprocess.Popen(args, **kwargs)
        self.procs.append(proc)
        self.callback(_stop_fixture, proc, graceful=graceful)
        return proc


HELPER_SCRIPT = (
    "import os, signal, subprocess, sys, time\n"
    "stop = [False]\n"
    "def onterm(*_a):\n"
    "    stop[0] = True\n"
    "signal.signal(signal.SIGTERM, onterm)\n"
    "h = subprocess.Popen([sys.executable, '-c', "
    "'import time; time.sleep(60)'])\n"
    "rc = 1\n"
    "try:\n"
    "    try:\n"
    "        os.write(int(sys.argv[1]), ('%d\\n' % h.pid).encode())\n"
    "    except Exception:\n"
    "        pass\n"
    "    while not stop[0]:\n"
    "        code = h.poll()\n"
    "        if code is not None:\n"
    "            rc = 1 if code != 0 else 0\n"
    "            break\n"
    "        time.sleep(0.02)\n"
    "finally:\n"
    "    try: h.kill()\n"
    "    except Exception: pass\n"
    "    try: h.wait(timeout=5)\n"
    "    except Exception: pass\n"
    "os._exit(rc)\n")


def _admit_replacement(run, meta, owner, new, new_token):
    """The replacement generation admitted after the group kill. Every Popen
    goes through the owner BEFORE any ready handoff read, so a refused spawn
    or an empty/partial ready pipe leaves no surviving fixture."""
    put(run / 'graph.json', {'name': 'axiom', 'nodes': [new]})
    rfd, wfd = os.pipe()
    try:
        repl = owner.spawn_popen(
            [sys.executable, '-c', HELPER_SCRIPT, str(wfd)],
            graceful=True,
            stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL, start_new_session=True,
            pass_fds=(wfd,))
        os.close(wfd)
        wfd = None
        ready, _, _ = select.select([rfd], [], [], 5)
        data = os.read(rfd, 64) if ready else b''
    finally:
        if wfd is not None:
            try: os.close(wfd)
            except OSError: pass
        try: os.close(rfd)
        except OSError: pass
    if not data.strip():
        raise RuntimeError('replacement fixture never handed off its helper pid')
    helper_pid = int(data.split()[0])
    meta['_spawn_tokens'].setdefault('lane:0', []).append(new_token)
    wf._register_survivor(wf._sidecar_path(run), new_token, helper_pid)
    track = owner.spawn()
    meta['_proctree_tracked'].setdefault(('lane', 0), set()).add(track.pid)
    return repl, helper_pid, track


class _SweeperGate:
    """Pause only the sweeper thread just before it acquires the real registry
    mutex, then let the test amend the definition and register the replacement
    inside that exact pre-snapshot window. Deterministic: no sleeps."""

    def __init__(self):
        self.mutex = threading.Lock()
        self.at_lock = threading.Event()
        self.resume = threading.Event()
        self.sweeper = None

    def __enter__(self):
        if threading.current_thread() is self.sweeper:
            self.at_lock.set()
            if not self.resume.wait(10):
                raise TimeoutError('no fixture replacement registration')
        return self.mutex.__enter__()

    def __exit__(self, *args):
        return self.mutex.__exit__(*args)


class KillSweepHonorsMarkerIdentity(unittest.TestCase):
    # est-v6sfn: the sweep re-killed an amended node's restarted child because
    # it SIGKILLed every registry key under a marker without asking the policy
    # that owns the marker (`_lane_killed`). Both legs drive the sweep itself
    # against hermetic fixture children in a tempfile run dir.

    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.dict(os.environ, {'WF_RUNS_ROOT': str(self.root)}))

    def scene(self, *nodes):
        run = self.root / 'sweep-axiom'
        (run / 'nodes').mkdir(parents=True)
        (run / 'kill').mkdir()
        put(run / 'graph.json', {'name': 'axiom', 'nodes': list(nodes)})
        put(run / 'run.json', {})
        return run

    def sweep_meta(self, run, nid, proc):
        return {'_run': run, '_procs_lock': threading.Lock(),
                '_procs': {f'{nid}:0:fixture': proc},
                '_proctree_tracked': {}}

    def test_sweep_spares_an_amended_definition(self):
        old = {'id': 'amended', 'type': 'agent', 'goal': 'old work'}
        new = dict(old, goal='new work')
        run = self.scene(old)
        put(run / 'kill/amended.json',
            {'node': 'amended', 'efp': wf.efp({'amended': old}, old),
             'fp_rule_version': common.FP_RULE_VERSION})
        put(run / 'graph.json', {'name': 'axiom', 'nodes': [new]})
        with _FixtureOwner() as owner:
            proc = owner.spawn()
            meta = self.sweep_meta(run, 'amended', proc)
            for _ in range(2):
                wf._lane_kill_sweep(run, meta)
                time.sleep(0.2)
            self.assertIsNone(
                proc.poll(),
                'an amended definition\'s restarted child was re-killed by the sweep')
            self.assertTrue((run / 'kill/amended.json').exists(),
                            'the sweep consumed a marker it did not honor')

    def test_sweep_kills_every_marker_under_unusable_graph_shapes(self):
        # est-v6sfn r3 B1: structurally invalid graph JSON is no usable
        # definition table. It must neither abort the sweep before any signal
        # nor let a marked case silently survive — for a current-rule stamp
        # and a legacy marker alike, in the same sweep (mixed records).
        node = {'id': 'stamped', 'type': 'agent', 'goal': 'unchanged fixture'}
        before_true = dict(node, after=True)      # passes container checks, breaks efp
        for idx, shape in enumerate(('[]', '{"nodes": true}', '{"nodes": "stamped"}',
                                     json.dumps({'name': 'axiom', 'nodes': [before_true]}))):
            with self.subTest(shape=shape):
                run = self.root / f'sweep-shape-{idx}'
                (run / 'nodes').mkdir(parents=True)
                (run / 'kill').mkdir()
                put(run / 'graph.json', {'name': 'axiom', 'nodes': [node]})
                put(run / 'run.json', {})
                put(run / 'kill/stamped.json',
                    {'node': 'stamped', 'efp': wf.efp({'stamped': node}, node),
                     'fp_rule_version': common.FP_RULE_VERSION})
                (run / 'kill/legacy.json').write_text('{"node":"legacy"}')
                (run / 'graph.json').write_text(shape)
                with _FixtureOwner() as owner:
                    procs = {lane: owner.spawn() for lane in ('stamped', 'legacy')}
                    meta = {'_run': run, '_procs_lock': threading.Lock(),
                            '_procs': {f'{lane}:0:fixture': proc
                                       for lane, proc in procs.items()},
                            '_proctree_tracked': {}}
                    wf._lane_kill_sweep(run, meta)      # must not raise
                    for lane, proc in procs.items():
                        try:
                            proc.wait(timeout=5)
                        except subprocess.TimeoutExpired:
                            pass
                        self.assertEqual(
                            proc.returncode, -signal.SIGKILL,
                            f'{lane} marker survived under graph shape {shape}')

    def test_sweep_kills_an_unchanged_definition(self):
        stable = {'id': 'stable', 'type': 'agent', 'goal': 'same work'}
        run = self.scene(stable)
        put(run / 'kill/stable.json',
            {'node': 'stable', 'efp': wf.efp({'stable': stable}, stable),
             'fp_rule_version': common.FP_RULE_VERSION})
        with _FixtureOwner() as owner:
            proc = owner.spawn()
            meta = self.sweep_meta(run, 'stable', proc)
            wf._lane_kill_sweep(run, meta)
            try:
                proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                pass
            self.assertIsNotNone(
                proc.poll(),
                'a killed node with an unchanged definition survived the sweep')
            self.assertEqual(proc.returncode, -signal.SIGKILL)


    def test_sweep_spares_replacement_registered_before_registry_snapshot(self):
        # est-v6sfn r2: _lane_killed and the registry snapshot must be ONE
        # critical section. The gate pauses the sweeper just before it takes
        # the real registry mutex; in that window the test amends the graph
        # and registers the replacement, mirroring run_child's revalidate +
        # register under the same lock.
        old = {'id': 'lane', 'type': 'agent', 'goal': 'old work'}
        new = dict(old, goal='new work')
        run = self.scene(old)
        marker = run / 'kill/lane.json'
        put(marker, {'node': 'lane', 'efp': wf.efp({'lane': old}, old),
                     'fp_rule_version': common.FP_RULE_VERSION})
        original_marker = marker.read_bytes()

        replacement = None
        allowed = set()
        signalled = []
        real_killpg = os.killpg

        def trace_killpg(group, signum):
            if group not in allowed:
                raise AssertionError(f'refusing to signal non-fixture group {group}')
            real_killpg(group, signum)
            signalled.append(group)

        gate = _SweeperGate()
        with _FixtureOwner() as owner:
            prior = owner.spawn()             # armed BEFORE the first spawn
            allowed.add(prior.pid)
            meta = {'_run': run, '_procs_lock': gate,
                    '_procs': {'lane:0:prior': prior}, '_proctree_tracked': {}}
            with patch.object(wf.os, 'killpg', trace_killpg):
                # The old generation is genuinely killed by a real sweep.
                wf._lane_kill_sweep(run, meta)
                try:
                    prior.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    pass
                self.assertEqual(prior.returncode, -signal.SIGKILL)
                meta['_procs'].clear()

                errors = []

                def sweep():
                    try:
                        wf._lane_kill_sweep(run, meta)
                    except BaseException as exc:
                        errors.append(exc)

                gate.sweeper = threading.Thread(
                    target=sweep, name='fixture-sweep', daemon=True)
                gate.sweeper.start()
                try:
                    self.assertTrue(
                        gate.at_lock.wait(5),
                        'sweeper never reached the registry lock')
                    put(run / 'graph.json', {'name': 'axiom', 'nodes': [new]})
                    with gate:
                        # run_child's policy check under the same lock.
                        self.assertFalse(wf._lane_killed(run, 'lane'))
                        replacement = owner.spawn()
                        meta['_procs']['lane:0:replacement'] = replacement
                        allowed.add(replacement.pid)
                finally:
                    gate.resume.set()
                    gate.sweeper.join(timeout=5)
                self.assertFalse(gate.sweeper.is_alive())
                if errors:
                    raise errors[0]

                wf._lane_kill_sweep(run, meta)
                time.sleep(0.2)
                self.assertIsNone(
                    replacement.poll(),
                    'a replacement admitted under the amended definition was '
                    're-killed by the sweep')
                self.assertEqual(signalled, [prior.pid])
                self.assertEqual(marker.read_bytes(), original_marker,
                                 'the sweep consumed or rewrote a marker it did not honor')


    def test_sweep_keeps_old_tree_only_after_replacement_is_admitted(self):
        # est-v6sfn r2 B2: the sweep kills the old group, then runs
        # _lane_kill_endtree OUTSIDE the lock. If endtree re-reads the node's
        # live _spawn_tokens / _proctree_tracked there, it adopts a replacement
        # generation admitted in that gap and SIGTERMs its helper (exit -15),
        # making the replacement exit 1. The attribution snapshot must travel
        # with the selected generation; old-generation survivors (tracked and
        # token-registered) must still be quiesced.
        old = {'id': 'lane', 'type': 'agent', 'goal': 'old work'}
        new = dict(old, goal='new work')
        run = self.scene(old)
        marker = run / 'kill/lane.json'
        put(marker, {'node': 'lane', 'efp': wf.efp({'lane': old}, old),
                     'fp_rule_version': common.FP_RULE_VERSION})
        old_token = 'lane:0:old:fixture'
        new_token = 'lane:0:new:fixture'

        # est-v6sfn r4: ONE cleanup pattern (scoped ExitStack owner) across
        # every fixture helper. The owner is entered BEFORE the first spawn
        # and each successful Popen is registered for teardown the instant it
        # exists, so forced startup failures (EAGAIN at any position) and a
        # partial ready handoff leave no surviving fixture.
        with _FixtureOwner() as owner:
            prior, old_tracked, old_token_helper = (owner.spawn(),
                                                    owner.spawn(),
                                                    owner.spawn())
            new_tracked = None
            new_helper_pid = None

            allowed = {prior.pid}
            signalled = []
            sentinels = []
            admitted = []
            real_killpg = os.killpg
            results = {'repl': None, 'hp': None, 'nt': None}
            meta = {'_run': run, '_procs_lock': threading.Lock(),
                    '_procs': {'lane:0:prior': prior},
                    '_spawn_tokens': {'lane:0': [old_token]},
                    '_proctree_tracked': {('lane', 0): {old_tracked.pid}}}

            def admit_replacement():
                """The replacement generation admitted after the group kill."""
                r, hp, nt = _admit_replacement(run, meta, owner, new, new_token)
                return r, hp, nt

            def trace_killpg(group, signum):
                if group == -1:                       # _lane_kill_endtree's pgid=-1
                    # The no-group sentinel is refused, never forwarded: killpg(-1)
                    # would signal every process the caller may signal.
                    sentinels.append(int(signum))
                    raise OSError(errno.EINVAL, 'no-group sentinel is not an owned group')
                if group not in allowed:
                    raise AssertionError(f'refusing to signal non-fixture group {group}')
                real_killpg(group, signum)
                signalled.append(group)
                if not admitted:
                    admitted.append(True)
                    r, hp, nt = admit_replacement()
                    results['repl'], results['hp'], results['nt'] = r, hp, nt

            wf._register_survivor(wf._sidecar_path(run), old_token, old_token_helper.pid)
            with patch.object(wf.os, 'killpg', trace_killpg):
                wf._lane_kill_sweep(run, meta)
            replacement, new_helper_pid, new_tracked = (
                results['repl'], results['hp'], results['nt'])
            try:
                prior.wait(timeout=5)
            except subprocess.TimeoutExpired:
                pass
            self.assertEqual(prior.returncode, -signal.SIGKILL)
            self.assertEqual(signalled, [prior.pid])
            # Old-tree cleanup is preserved through the snapshot.
            for name, proc in (('tracked', old_tracked), ('token', old_token_helper)):
                try:
                    proc.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    pass
                self.assertIsNotNone(
                    proc.poll(), f'old-generation {name} survivor was not quiesced')
            # The admitted replacement generation stays untouched.
            time.sleep(0.5)
            self.assertIsNotNone(new_tracked, 'fixture never admitted a replacement')
            self.assertIsNone(
                replacement.poll(),
                'the sweep SIGTERMed the replacement helper (exit -15 -> exit 1)')
            self.assertIsNone(
                new_tracked.poll(),
                'the sweep adopted the replacement generation via live tracked pids')
            owner_procs = list(owner.procs)
        unreaped = [proc.pid for proc in owner_procs if proc.returncode is None]
        self.assertFalse(unreaped, f'fixture processes not reaped at teardown: {unreaped}')

    def _flaky_popen(self, fail_at, real_popen):
        calls = []

        def flaky(*args, **kwargs):
            calls.append(1)
            if len(calls) == fail_at:
                raise OSError(errno.EAGAIN, 'forced EAGAIN')
            return real_popen(*args, **kwargs)
        return flaky

    def test_fixture_startup_failures_leave_no_survivor(self):
        # est-v6sfn r4: forced EAGAIN at EACH startup position (mixed-marker
        # first/second spawn, B2's three initial spawns and the replacement
        # spawn) must leave NO surviving fixture child at method return.
        real_popen = subprocess.Popen
        for fail_at in (1, 2):
            owner = _FixtureOwner()
            with self.assertRaises(OSError):
                with owner:
                    with patch.object(subprocess, 'Popen',
                                      self._flaky_popen(fail_at, real_popen)):
                        for _lane in ('stamped', 'legacy'):
                            owner.spawn()
            self.assertEqual(len(owner.procs), fail_at - 1)
            for proc in owner.procs:
                self.assertIsNotNone(proc.returncode,
                                     f'mixed spawn failure at {fail_at} leaked {proc.pid}')
                self.assertFalse(_group_has_member(proc.pid),
                                 f'mixed spawn failure at {fail_at} left group member')
        for fail_at in (1, 2, 3, 4):
            run = self.root / f'b2-eagain-{fail_at}'
            (run / 'nodes').mkdir(parents=True)
            (run / 'kill').mkdir()
            node = {'id': 'lane', 'type': 'agent', 'goal': 'old work'}
            new = dict(node, goal='new work')
            put(run / 'graph.json', {'name': 'axiom', 'nodes': [node]})
            put(run / 'run.json', {})
            meta = {'_run': run, '_procs_lock': threading.Lock(),
                    '_procs': {}, '_spawn_tokens': {'lane:0': []},
                    '_proctree_tracked': {}}
            owner = _FixtureOwner()
            with self.assertRaises(OSError):
                with owner:
                    with patch.object(subprocess, 'Popen',
                                      self._flaky_popen(fail_at, real_popen)):
                        owner.spawn()
                        owner.spawn()
                        owner.spawn()
                        _admit_replacement(run, meta, owner, new, 'lane:0:new:fixture')
            self.assertEqual(len(owner.procs), fail_at - 1)
            for proc in owner.procs:
                self.assertIsNotNone(proc.returncode,
                                     f'B2 spawn failure at {fail_at} leaked {proc.pid}')
                self.assertFalse(_group_has_member(proc.pid),
                                 f'B2 spawn failure at {fail_at} left group member')

    def test_partial_ready_replacement_handoff_leaves_no_survivor(self):
        # est-v6sfn r4: the replacement's ready handoff comes back empty
        # (partial start) — the already-spawned fixture is owned and reaped.
        run = self.root / 'partial-ready'
        (run / 'nodes').mkdir(parents=True)
        (run / 'kill').mkdir()
        node = {'id': 'lane', 'type': 'agent', 'goal': 'old work'}
        new = dict(node, goal='new work')
        put(run / 'graph.json', {'name': 'axiom', 'nodes': [new]})
        put(run / 'run.json', {})
        meta = {'_run': run, '_procs_lock': threading.Lock(),
                '_procs': {}, '_spawn_tokens': {'lane:0': []},
                '_proctree_tracked': {}}
        owner = _FixtureOwner()
        with self.assertRaises(RuntimeError):
            with owner:
                with patch.object(select, 'select', return_value=([], [], [])):
                    _admit_replacement(run, meta, owner, new, 'lane:0:new:fixture')
        self.assertEqual(len(owner.procs), 1)
        proc = owner.procs[0]
        self.assertIsNotNone(proc.returncode, 'partial-ready fixture was not reaped')
        self.assertFalse(_group_has_member(proc.pid),
                         'partial-ready fixture left a session-group survivor')


if __name__ == '__main__':
    unittest.main()
