#!/usr/bin/env python3
"""w3-07 (hwsep-axy, T09 linkage): one writer for the runner's verdict.

The door's reaper fabricated `runner_exit.json` — `{reason: "interrupted: silent
runner death", error_class: "crashed", prev_pid, graph_fingerprint}` — and
`runner_exit_read` returned that door synthesis as a valid graph-bound verdict.
Its body sat under `except Exception: pass`, so the fabrication could also fail
invisibly, and T09's one-writer register and typed-outcome order can never hold
with two writers.

The death observation moves to the claim slot beside the per-node interruption
receipts: `interruptions/runner/<run>.json`. The path is collision-free — a
run-id-shaped node id can already own `interruptions/<run>.json`.
"""
import importlib.util
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / 'tests')]
import wf_test_isolation

spec = importlib.util.spec_from_file_location('reap_door', ROOT / '__init__.py')
door = importlib.util.module_from_spec(spec)
spec.loader.exec_module(door)
wf_test_isolation.install(door)
common = door._common


def put(path, value):
    path.write_text(json.dumps(value))


class ReaperDeathClaim(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.dict(os.environ, {'WF_RUNS_ROOT': str(self.root)}))
        self.enterContext(patch.object(door, '_gw_restart_window_match', return_value=False))
        self.enterContext(patch.object(door._orphan_watch, 'revoke_run'))

    def scene(self):
        work = {'id': 'work', 'type': 'agent', 'goal': 'fake work'}
        run = self.root / 'axiom'
        (run / 'nodes').mkdir(parents=True)
        put(run / 'graph.json', {'name': 'axiom', 'nodes': [work]})
        put(run / 'run.json', {})
        (run / 'wf.pid').write_text('99999998')
        prior = {'status': 'running', 'pid': 99999999, 'attempt': 0,
                 'skey': 'wf:axiom:work:x#a0', 'efp': common.efp({'work': work}, work),
                 'fp_rule_version': common.FP_RULE_VERSION}
        path = run / 'nodes/work.json'
        put(path, prior)
        return run, work, path

    def reap(self, run):
        with patch.object(door, 'runner_alive', return_value=False), \
             patch.object(common, 'runner_alive', return_value=False), \
             patch.object(common, '_verify_spawn_rec', return_value=None):
            door._reap_silent_death(run)
            door._reap_silent_death(run)

    def test_door_writes_no_runner_verdict(self):
        run, work, path = self.scene()
        saved = path.read_bytes()
        self.reap(run)
        self.assertFalse((run / 'runner_exit.json').exists(), 'the door wrote a runner verdict')
        self.assertEqual(path.read_bytes(), saved, 'the reaper edited the spawn record')
        claim = json.loads((run / 'interruptions/runner/axiom.json').read_text())
        self.assertEqual(claim['reason'], 'interrupted: silent runner death')
        self.assertEqual(claim['error_class'], 'crashed')
        self.assertEqual(claim['prev_pid'], 99999998)
        self.assertEqual(claim['fp_rule_version'], common.FP_RULE_VERSION)
        # The per-node claim receipt and both events are unchanged.
        self.assertTrue((run / 'interruptions/work.json').is_file())
        self.assertEqual(common.node_rec(run, work, {'work': work})[0], 'pending')
        events = [e['event'] for e in common.iter_event_rows(run)]
        self.assertEqual(events, ['runner.reaped', 'node.interrupted'])

    def test_the_claim_is_written_once(self):
        run, _, _ = self.scene()
        self.reap(run)
        first = (run / 'interruptions/runner/axiom.json').read_bytes()
        stamp = (run / 'interruptions/runner/axiom.json').stat().st_mtime_ns
        with patch.object(door, 'runner_alive', return_value=False), \
             patch.object(common, 'runner_alive', return_value=False), \
             patch.object(common, '_verify_spawn_rec', return_value=None):
            door._reap_silent_death(run)
        self.assertEqual((run / 'interruptions/runner/axiom.json').read_bytes(), first)
        self.assertEqual((run / 'interruptions/runner/axiom.json').stat().st_mtime_ns, stamp)

    def test_a_genuine_runner_verdict_is_left_alone(self):
        run, _, _ = self.scene()
        put(run / 'runner_exit.json', {'reason': 'crashed (no exit record)',
                                      'fp_rule_version': common.FP_RULE_VERSION})
        self.reap(run)
        self.assertEqual(json.loads((run / 'runner_exit.json').read_text())['reason'],
                         'crashed (no exit record)')
        self.assertFalse((run / 'interruptions/runner/axiom.json').exists())


    def test_the_claim_never_collides_with_a_node_receipt(self):
        # A node id shaped like the run id owns interruptions/<run>.json for its
        # OWN claim receipt: the runner claim lives in its own directory so the
        # two can never be the same file.
        work = {'id': 'axiom', 'type': 'agent', 'goal': 'a node named like the run'}
        run = self.root / 'axiom'
        (run / 'nodes').mkdir(parents=True)
        put(run / 'graph.json', {'name': 'axiom', 'nodes': [work]})
        put(run / 'run.json', {})
        (run / 'wf.pid').write_text('99999998')
        put(run / 'nodes/axiom.json', {'status': 'running', 'pid': 99999999, 'attempt': 0,
                                       'skey': 'wf:axiom:axiom:x#a0',
                                       'efp': common.efp({'axiom': work}, work),
                                       'fp_rule_version': common.FP_RULE_VERSION})
        (run / 'interruptions').mkdir(exist_ok=True)
        put(run / 'interruptions/axiom.json', {'status': 'interrupted', 'node': 'axiom'})
        self.reap(run)
        node_rec = json.loads((run / 'interruptions/axiom.json').read_text())
        self.assertEqual(node_rec['claim']['skey'], 'wf:axiom:axiom:x#a0')   # the NODE's claim
        claim = json.loads((run / 'interruptions/runner/axiom.json').read_text())
        self.assertEqual(claim['prev_pid'], 99999998)                        # the RUNNER's claim
        self.assertNotEqual(node_rec, claim)

    def test_the_door_has_no_runner_verdict_write_site(self):
        lines = (ROOT / '__init__.py').read_text().splitlines()
        offenders = [l.strip() for l in lines
                     if 'runner_exit' in l
                     and ('write_text' in l or 'os.replace' in l
                          or l.strip().startswith('rp ='))]
        self.assertEqual(offenders, [], 'the door still owns a runner-verdict write site')


if __name__ == '__main__':
    unittest.main()
