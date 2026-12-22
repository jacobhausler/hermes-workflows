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
import importlib.util
import json
import os
from pathlib import Path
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
        proc = _spawn_fixture()
        try:
            meta = self.sweep_meta(run, 'amended', proc)
            for _ in range(2):
                wf._lane_kill_sweep(run, meta)
                time.sleep(0.2)
            self.assertIsNone(
                proc.poll(),
                'an amended definition\'s restarted child was re-killed by the sweep')
            self.assertTrue((run / 'kill/amended.json').exists(),
                            'the sweep consumed a marker it did not honor')
        finally:
            _reap(proc)

    def test_sweep_kills_an_unchanged_definition(self):
        stable = {'id': 'stable', 'type': 'agent', 'goal': 'same work'}
        run = self.scene(stable)
        put(run / 'kill/stable.json',
            {'node': 'stable', 'efp': wf.efp({'stable': stable}, stable),
             'fp_rule_version': common.FP_RULE_VERSION})
        proc = _spawn_fixture()
        try:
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
        finally:
            _reap(proc)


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

        prior = _spawn_fixture()
        replacement = None
        allowed = {prior.pid}
        signalled = []
        real_killpg = os.killpg

        def trace_killpg(group, signum):
            if group not in allowed:
                raise AssertionError(f'refusing to signal non-fixture group {group}')
            real_killpg(group, signum)
            signalled.append(group)

        gate = _SweeperGate()
        meta = {'_run': run, '_procs_lock': gate,
                '_procs': {'lane:0:prior': prior}, '_proctree_tracked': {}}
        try:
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
                        replacement = _spawn_fixture()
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
        finally:
            _reap(prior)
            if replacement is not None:
                _reap(replacement)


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

        prior = _spawn_fixture()                  # the killed seat (own group)
        old_tracked = _spawn_fixture()            # old tree, tracked channel
        old_token_helper = _spawn_fixture()       # old tree, token channel
        replacement = None
        new_tracked = None
        new_helper_pid = None

        allowed = {prior.pid}
        signalled = []
        admitted = []
        real_killpg = os.killpg

        def admit_replacement():
            """The replacement generation admitted after the group kill."""
            put(run / 'graph.json', {'name': 'axiom', 'nodes': [new]})
            pid_file = run / 'replacement_helper.pid'
            script = (
                "import subprocess, sys, time, signal\n"
                "h = subprocess.Popen([sys.executable, '-c', "
                "'import time; time.sleep(60)'])\n"
                "open(sys.argv[1], 'w').write(str(h.pid))\n"
                "signal.signal(signal.SIGTERM, lambda *a: sys.exit(1))\n"
                "while True:\n"
                "    rc = h.poll()\n"
                "    if rc is not None:\n"
                "        sys.exit(1 if rc != 0 else 0)\n"
                "    time.sleep(0.02)\n")
            repl = subprocess.Popen(
                [sys.executable, '-c', script, str(pid_file)],
                stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL, start_new_session=True)
            deadline = time.time() + 5
            while not pid_file.exists() and time.time() < deadline:
                time.sleep(0.02)
            helper_pid = int(pid_file.read_text())
            meta['_spawn_tokens'].setdefault('lane:0', []).append(new_token)
            wf._register_survivor(wf._sidecar_path(run), new_token, helper_pid)
            track = _spawn_fixture()
            meta['_proctree_tracked'].setdefault(('lane', 0), set()).add(track.pid)
            return repl, helper_pid, track

        def trace_killpg(group, signum):
            if group == -1:                       # _lane_kill_endtree's pgid=-1
                real_killpg(group, signum)        # raises EINVAL, caught there
                return
            if group not in allowed:
                raise AssertionError(f'refusing to signal non-fixture group {group}')
            real_killpg(group, signum)
            signalled.append(group)
            if not admitted:
                admitted.append(True)
                r, hp, nt = admit_replacement()
                results['repl'], results['hp'], results['nt'] = r, hp, nt

        results = {'repl': None, 'hp': None, 'nt': None}
        meta = {'_run': run, '_procs_lock': threading.Lock(),
                '_procs': {'lane:0:prior': prior},
                '_spawn_tokens': {'lane:0': [old_token]},
                '_proctree_tracked': {('lane', 0): {old_tracked.pid}}}
        try:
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
        finally:
            if new_helper_pid:
                try:
                    os.kill(new_helper_pid, signal.SIGKILL)
                except Exception:
                    pass
            for proc in (prior, old_tracked, old_token_helper,
                         results['nt'], results['repl']):
                if proc is not None:
                    _reap(proc)


if __name__ == '__main__':
    unittest.main()
