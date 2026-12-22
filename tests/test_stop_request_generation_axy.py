#!/usr/bin/env python3
"""w2-27 (hwsep-axy): the stop request is a ONE-GENERATION marker.

`act_stop` on a run with no runner leaves `stop.request` as residue ("the stop
is inert for this run"). amend+wait is the documented continue verb
(wfcommon promises "a later amend demotes a stopped run to interrupted"), but
the replacement runner consumes ANY existing marker, appends run.stopped again
and unlinks — the amended run dies at its first boundary with no diagnostic.

Rule: a marker whose stop verdict already committed is residue; act_amend
renames it aside into the one fixed `stop.request.consumed` slot before the
restart handoff. A stop with NO committed verdict is still pending work and
wins exactly as before — a live or fresh stop is never discarded.
"""
import importlib.util
import json
import os
from pathlib import Path
import sys
import tempfile
import time
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / 'tests')]
import wf
import wf_test_isolation
import wf_caller_scrub as _scrub
_scrub.scrub_caller_identity()

spec = importlib.util.spec_from_file_location('stop_door', ROOT / '__init__.py')
door = importlib.util.module_from_spec(spec)
spec.loader.exec_module(door)
wf_test_isolation.install(door)
common = door._common


def put(path, value):
    path.write_text(json.dumps(value))


class StopRequestGeneration(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.dict(os.environ, {'WF_RUNS_ROOT': str(self.root)}))
        self.enterContext(patch.object(door, '_gw_restart_window_match', return_value=False))
        self.enterContext(patch.object(door._orphan_watch, 'revoke_run'))

    def scene(self, node, stopped=True):
        run = self.root / 'axiom'
        (run / 'nodes').mkdir(parents=True)
        put(run / 'graph.json', {'name': 'axiom', 'nodes': [node]})
        put(run / 'run.json', {})
        (run / 'stop.request').write_text('2026-01-01T00:00:00+00:00')
        if stopped:
            common.append_event(run, 'run.stopped', stopped_ns=1)
            put(run / 'runner_exit.json', {'reason': 'stopped',
                                          'graph_fingerprint': common.graph_fingerprint(
                                              {'name': 'axiom', 'nodes': [node]}),
                                          'fp_rule_version': common.FP_RULE_VERSION})
        return run

    def amend(self, run, question):
        seen = []
        with patch.object(door, '_route_liveness_ping', return_value=[]), \
             patch.object(door, '_respawn_runner',
                          side_effect=lambda r: seen.append((r / 'stop.request').exists())):
            reply = door.act_amend({'run_id': run.name,
                                    'patch': {'nodes': {'review': {'question': question}}}})
            # 2.7.x handoff (T05 admission): a stopped residue leaves the typed
            # stop standing, so act_amend writes restart.request and returns —
            # the explicit wait is the only spawner then. Model that one
            # replacement spawn to observe exactly what the new generation
            # sees — the marker state, not the door's promise.
            if not seen:
                door._respawn_runner(run)
        return reply, seen

    def test_amend_does_not_hand_the_residue_stop_to_the_new_generation(self):
        gate = {'id': 'review', 'type': 'gate', 'question': 'Before?'}
        run = self.scene(gate)
        self.assertFalse(door._release_core(run, 'review', 'not yet').get('ok'))
        reply, seen = self.amend(run, 'After?')
        self.assertTrue(reply.get('ok'), reply)
        self.assertEqual(seen, [False], 'the replacement runner still sees the old stop')
        # The consumed slot is the ONE fixed name, never a per-revision archive.
        self.assertTrue((run / 'stop.request.consumed').is_file())
        # T09 (w2-15) publishes the typed stop with `unproven` until the
        # replacement generation CONSUMES the restart request; that consume is
        # the runner's own `graph.reloaded` boundary (wf.py consume_markers,
        # which also unlinks the marker). Model that one boundary, then the
        # operator's answer is accepted again.
        (run / 'restart.request').unlink()
        common.append_event(run, 'graph.reloaded', sha='test')
        self.assertEqual(common.run_state(run)['status'], 'held')   # the gate is awaiting an answer
        self.assertTrue(door._release_core(run, 'review', 'free text after amend').get('ok'))

    def test_pending_stop_still_wins(self):
        # No committed stop verdict: this marker asks for work not yet done.
        gate = {'id': 'review', 'type': 'gate', 'question': 'Before?'}
        run = self.scene(gate, stopped=False)
        reply, seen = self.amend(run, 'After?')
        self.assertTrue(reply.get('ok'), reply)
        self.assertEqual(seen, [True], 'a pending stop was silently discarded')
        self.assertFalse((run / 'stop.request.consumed').exists())

    def test_no_marker_no_write(self):
        gate = {'id': 'review', 'type': 'gate', 'question': 'Before?'}
        run = self.scene(gate, stopped=False)
        (run / 'stop.request').unlink()
        reply, seen = self.amend(run, 'After?')
        self.assertTrue(reply.get('ok'), reply)
        self.assertFalse((run / 'stop.request.consumed').exists())
        self.assertEqual(seen, [False])

    def test_amend_then_wait_restarts_a_stopped_run(self):
        # est-rmatq: a real detached runner. `wait` alone leaves a stopped run
        # stopped; after an amend the same `wait` starts it and keeps `a`.
        def state(rid):
            s = common.run_state(self.root / rid)
            return s['status'], s['nodes']['a']['status']

        def until(rid, want):
            end = time.monotonic() + 20
            while state(rid) != want and time.monotonic() < end:
                time.sleep(0.05)
            self.assertEqual(state(rid), want)

        timer = {'id': 't', 'type': 'gate', 'after': ['a'], 'wait': {'wait_s': 600}}
        rid = door.act_run({'graph': {'name': 'resume', 'nodes': [
            {'id': 'a', 'type': 'echo', 'output': {'x': '1'}}, timer]}})['run_id']
        self.addCleanup(door.act_stop, {'run_id': rid})
        until(rid, ('running', 'done'))
        first = (self.root / rid / 'nodes' / 'a.json').read_bytes()
        door.act_stop({'run_id': rid})
        until(rid, ('stopped', 'done'))
        self.assertEqual(door.act_wait({'run_id': rid, 'timeout': 1})['status'], 'stopped')
        reply = door.act_amend({'run_id': rid, 'patch': {'nodes': {'t': {'wait': {'wait_s': 601}}}}})
        self.assertTrue(reply.get('ok'), reply)
        self.assertIn('`wait`', reply['hint'])
        self.assertEqual(state(rid)[0], 'stopped')
        self.assertEqual(door.act_wait({'run_id': rid, 'timeout': 1})['status'], 'running')
        self.assertEqual((self.root / rid / 'nodes' / 'a.json').read_bytes(), first)
        door.act_stop({'run_id': rid})
        until(rid, ('stopped', 'done'))

    def test_runner_unlinks_both_stop_slots_on_consume(self):
        # The consume boundary owns the marker: the amended generation deletes
        # the renamed residue when it takes the lane, so nothing accumulates.
        gate = {'id': 'review', 'type': 'gate', 'question': 'Q?'}
        run = self.scene(gate)
        (run / 'stop.request.consumed').write_text('2026-01-01T00:00:00+00:00')
        wf._clear_stop_markers(run)
        self.assertFalse((run / 'stop.request').exists())
        self.assertFalse((run / 'stop.request.consumed').exists())


if __name__ == '__main__':
    unittest.main()
