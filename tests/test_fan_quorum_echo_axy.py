#!/usr/bin/env python3
"""w3-09 (hwsep-axy): one emitter for the fan-out advisory, and the quorum echoed.

The zero-loss cure for the implicit race was ADVISORY TEXT recomposed at four
door call sites (save, validate, run, amend) instead of being answered by the
default. The ruled default KEEPS its value here (a policy flip is the owner's
call, not a refactor's) — what changes is that the composition lives at ONE
call site, and the effective quorum the wave will run with is echoed in the run
reply instead of being left for the author to infer from a paragraph.
"""
import ast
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
# est-sy342.133 FU-5: a door launch is a FRESH top-level family. A gateway-served
# shell's HERMES_SESSION_ID (or a child shell's WF_RUN_ID/WF_RUN_DEPTH) would make
# the door's depth gate join the TEST's own run and fail closed; the suite strips
# the family per case, so a solo run must strip it here too (#945 B1).
import wf_caller_scrub as _caller_scrub  # caller-scrub: est-sy342.133 FU-5 shared helper
_caller_scrub.scrub_caller_identity()
import wf_test_isolation

spec = importlib.util.spec_from_file_location('fan_door', ROOT / '__init__.py')
door = importlib.util.module_from_spec(spec)
spec.loader.exec_module(door)
wf_test_isolation.install(door)
common = door._common


def graph(*nodes):
    return {'name': 'fan', 'nodes': list(nodes)}


def wave(**fan):
    return {'id': 'crew', 'type': 'agent', 'fanout': dict({'items': list('abcdefghi'),
                                                          'goal': 'Sweep {item}'}, **fan)}


class FanAdvisory(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.dict(os.environ, {'WF_RUNS_ROOT': str(self.root)}))
        self.enterContext(patch.object(door, '_gw_restart_window_match', return_value=False))
        self.enterContext(patch.object(door, '_route_liveness_ping', return_value=[]))

    def rows(self, out):
        got = list(out.get('run_warnings') or []) + list(out.get('warnings') or [])
        return [w for w in got if isinstance(w, dict)
                and 'implicit majority' in w.get('msg', '')]

    def test_one_composition_site(self):
        tree = ast.parse((ROOT / '__init__.py').read_text())
        sites = [n.lineno for n in ast.walk(tree) if isinstance(n, ast.Call)
                 and isinstance(n.func, ast.Attribute)
                 and n.func.attr == 'fan_default_race_warnings']
        self.assertLessEqual(len(sites), 1, f'composition duplicated at {sorted(sites)}')

    def test_every_door_face_still_names_the_default(self):
        g = graph(wave())
        self.assertEqual(len(self.rows(door.act_validate({'graph': g}))), 1)
        self.assertEqual(len(self.rows(door.act_run({'graph': g, 'dry_run': True}))), 1)

    def test_run_reply_echoes_the_implicit_quorum(self):
        out = door.act_run({'graph': graph(wave()), 'dry_run': True})
        self.assertEqual(out.get('fan_quorum'), {'crew': {'items': 9, 'quorum': 5,
                                                          'mode': 'race'}}, out.get('fan_quorum'))
        # The advisory still says the same number: one arithmetic, two faces.
        self.assertIn('5 of 9', self.rows(out)[0]['msg'])

    def test_authored_policies_echo_their_own_bar(self):
        cases = {'all': ({'quorum_mode': 'all'}, {'items': 9, 'quorum': 9, 'mode': 'all'}),
                 'explicit': ({'quorum': 2}, {'items': 9, 'quorum': 2, 'mode': 'explicit'}),
                 'small': ({'items': ['a', 'b']}, {'items': 2, 'quorum': 2, 'mode': 'all'})}
        for label, (fan, want) in cases.items():
            node = wave(**fan)
            out = door.act_run({'graph': graph(node), 'dry_run': True})
            self.assertEqual(out.get('fan_quorum'), {'crew': want}, label)
            self.assertEqual(self.rows(out), [], f'{label}: an authored policy was nagged')

    def test_items_from_has_no_concrete_echo(self):
        node = dict(wave(), after=['scan'])
        node['fanout'] = {'items_from': 'scan.items', 'goal': 'Sweep {item}'}
        out = door.act_run({'graph': graph({'id': 'scan', 'type': 'agent', 'goal': 'list'}, node),
                            'dry_run': True})
        self.assertTrue(out.get('ok'), out)
        self.assertNotIn('fan_quorum', out)          # sized at launch, never guessed
        self.assertEqual(len(self.rows(out)), 1)     # the advisory still warns


if __name__ == '__main__':
    unittest.main()
