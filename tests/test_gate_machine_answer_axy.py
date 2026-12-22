#!/usr/bin/env python3
"""w2-33 (hwsep-axy): the machine gate default has its own file.

The operator answer and the hold-expiry default shared `gates/<id>.json` with no
shared lock. The park's pre-empt read (`gate_answer_valid`) and the expiry arm's
write are a pump pass apart, so an operator release landing between them was
replaced by `default_option` and the gate committed the default.

Split, not lock (R2-16): the door writes only `gates/<id>.json`; the machine
default writes `gates/<id>.machine.json`. The commit read resolves both for the
same efp and prefers the operator file. A gate literally named `<id>.machine`
beside `<id>` is refused at the door (R-ASZFY-6), so the routing now serves the
legal leftover case: an occupied non-machine record at `gates/<id>.machine.json`
(the answer a gate amended away left behind) routes the default to the
non-colliding `gates/machine/<id>.json` slot instead of clobbering it, and a
dotted gate id with no stem gate keeps its own operator answer.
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
import wf
import wf_test_isolation

spec = importlib.util.spec_from_file_location('gate_door', ROOT / '__init__.py')
door = importlib.util.module_from_spec(spec)
spec.loader.exec_module(door)
wf_test_isolation.install(door)
common = door._common


def put(path, value):
    path.write_text(json.dumps(value))


class MachineGateAnswer(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.dict(os.environ, {'WF_RUNS_ROOT': str(self.root)}))
        self.enterContext(patch.object(door, '_gw_restart_window_match', return_value=False))
        self.enterContext(patch.object(door._orphan_watch, 'revoke_run'))

    def scene(self, *nodes):
        run = self.root / 'axiom'
        (run / 'nodes').mkdir(parents=True)
        (run / 'gates').mkdir()
        put(run / 'graph.json', {'name': 'axiom', 'nodes': list(nodes)})
        put(run / 'run.json', {})
        return run

    def park(self, run, gate, byid, pump=None):
        put(run / 'gates' / f"{gate['id']}.held.json",
            {'since': 1, '_def': wf.efp(byid, gate), 'fp_rule_version': common.FP_RULE_VERSION})
        with patch.object(wf, 'notify', return_value='delivered'), \
             patch.object(wf, '_notice_drain_join'), \
             patch.object(wf.park_watch, 'config', return_value=None):
            return wf.park_gate(run, gate, byid, lambda: None, kind='hold', pump=pump)

    def test_operator_answer_landing_inside_the_expiry_tick_wins(self):
        gate = {'id': 'review', 'type': 'gate', 'question': 'Which?',
                'options': ['default', 'operator'], 'hold_timeout': 60,
                'default_option': 'default'}
        run = self.scene(gate)
        byid = {'review': gate}
        replies = []

        def release_in_pump():
            with door._graph_lock(run):
                replies.append(door._release_core(run, 'review', 'operator'))

        self.assertEqual(self.park(run, gate, byid, pump=release_in_pump), 'released')
        self.assertEqual(len(replies), 1)
        self.assertTrue(replies[0].get('ok'), replies)
        answer = wf.wfcommon.gate_answer_valid(run, gate, byid)
        self.assertIsNotNone(answer)
        wf._gate_release_commit(run, gate, byid, answer)
        committed = json.loads((run / 'nodes/review.json').read_text())
        self.assertEqual(committed['output']['answer'], 'operator')
        # The operator file is authoritative and the default never overwrote it.
        self.assertEqual(json.loads((run / 'gates/review.json').read_text())['answer'], 'operator')
        # The machine default is still visible, in ITS OWN slot.
        machine = json.loads((run / 'gates/review.machine.json').read_text())
        self.assertEqual(machine['answer'], 'default')
        self.assertEqual(machine.get('_machine'), 'auto_release')

    def test_machine_default_alone_releases(self):
        gate = {'id': 'review', 'type': 'gate', 'question': 'Which?',
                'options': ['default'], 'hold_timeout': 60, 'default_option': 'default'}
        run = self.scene(gate)
        byid = {'review': gate}
        self.assertEqual(self.park(run, gate, byid), 'released')
        self.assertFalse((run / 'gates/review.json').exists(), 'the runner wrote the door path')
        answer = wf.wfcommon.gate_answer_valid(run, gate, byid)
        self.assertEqual((answer or {}).get('answer'), 'default')

    def test_machine_answer_blocks_later_operator_release(self):
        gate = {'id': 'review', 'type': 'gate', 'question': 'Which?',
                'options': ['default', 'operator'], 'hold_timeout': 60,
                'default_option': 'default'}
        run = self.scene(gate)
        byid = {'review': gate}
        self.assertEqual(self.park(run, gate, byid), 'released')
        machine = wf.wfcommon.gate_answer_valid(run, gate, byid)
        self.assertEqual((machine or {}).get('answer'), 'default')
        refused = {'ok': False, 'error': 'gate already answered (current graph)'}
        self.assertEqual(door._release_core(run, 'review', 'operator'), refused)
        self.assertFalse((run / 'gates' / 'review.json').exists())
        wf._gate_release_commit(run, gate, byid, machine)
        self.assertEqual(door._release_core(run, 'review', 'operator'), refused)
        self.assertFalse((run / 'gates' / 'review.json').exists())

    def test_dotted_gate_id_keeps_its_own_operator_answer(self):
        # R-ASZFY-6: `review.machine` BESIDE gate `review` is refused at the
        # door, so this leg runs the dotted gate alone; the leftover-occupant
        # routing is pinned in test_occupied_primary_machine_slot_routes_the_default.
        other = {'id': 'review.machine', 'type': 'gate', 'question': 'Free text?'}
        run = self.scene(other)
        byid = {n['id']: n for n in (other,)}
        reply = door._release_core(run, 'review.machine', 'arbitrary words')
        self.assertTrue(reply.get('ok'), reply)
        self.assertEqual((wf.wfcommon.gate_answer_valid(run, other, byid) or {}).get('answer'),
                         'arbitrary words')

    def test_occupied_primary_machine_slot_routes_the_default(self):
        gate = {'id': 'review', 'type': 'gate', 'question': 'Which?',
                'options': ['default'], 'hold_timeout': 60, 'default_option': 'default'}
        run = self.scene(gate)
        byid = {gate['id']: gate}
        leftover = {'answer': 'operator-leftover'}
        put(run / 'gates/review.machine.json', leftover)
        self.assertEqual(self.park(run, gate, byid), 'released')
        self.assertEqual(json.loads((run / 'gates/review.machine.json').read_text()), leftover)
        self.assertEqual((wf.wfcommon.gate_answer_valid(run, gate, byid) or {}).get('answer'), 'default')
        nested = json.loads((run / 'gates/machine/review.json').read_text())
        self.assertEqual(nested.get('_machine'), 'auto_release')

    def test_stale_machine_answer_is_not_an_answer(self):
        gate = {'id': 'review', 'type': 'gate', 'question': 'Q?',
                'options': ['default'], 'hold_timeout': 60, 'default_option': 'default'}
        run = self.scene(gate)
        byid = {'review': gate}
        put(run / 'gates/review.machine.json',
            {'answer': 'default', '_machine': 'auto_release', '_def': 'stale-efp',
             'fp_rule_version': common.FP_RULE_VERSION})
        self.assertIsNone(wf.wfcommon.gate_answer_valid(run, gate, byid))
        # ... and a stale answer never blocks the door (documented law). The
        # answer is a declared option (w2-13 closed options; a scope payload is
        # the legal spelling for detail).
        self.assertTrue(door._release_core(run, 'review', 'default: fresh').get('ok'))

    def test_historical_machine_answer_in_the_old_location_still_reads(self):
        # Old runs carry the auto-release at the operator path; reading it is
        # the compatibility half of the split, never a write.
        gate = {'id': 'review', 'type': 'gate', 'question': 'Q?', 'options': ['default']}
        run = self.scene(gate)
        byid = {'review': gate}
        put(run / 'gates/review.json',
            {'answer': 'default', '_machine': 'auto_release', '_def': wf.efp(byid, gate),
             'fp_rule_version': common.FP_RULE_VERSION})
        self.assertEqual((wf.wfcommon.gate_answer_valid(run, gate, byid) or {}).get('answer'), 'default')


if __name__ == '__main__':
    unittest.main()
