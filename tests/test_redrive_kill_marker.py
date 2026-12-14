"""A redrive retries the killed lane, not its old kill request."""
import importlib.util
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(os.environ.get('AXY_SOURCE_TREE') or Path(__file__).resolve().parents[1])
sys.path.insert(0, str(ROOT))
import wf
import wf_test_isolation

spec = importlib.util.spec_from_file_location('redrive_kill_door', ROOT / '__init__.py')
assert spec is not None and spec.loader is not None
door = importlib.util.module_from_spec(spec)
spec.loader.exec_module(door)
wf_test_isolation.install(door)


class RedriveKillMarker(unittest.TestCase):
    def test_redrive_retires_the_retried_lanes_marker_only(self):
        for mode in ('same-fingerprint-resume', 'new-fingerprint-rerun'):
            with self.subTest(mode=mode), tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp)
                run = root / 'retry'
                (run / 'nodes').mkdir(parents=True)
                work = {'id': 'work', 'type': 'agent', 'goal': 'fake work'}
                peer = {'id': 'peer', 'type': 'agent', 'goal': 'preserve me'}
                byid = {'work': work, 'peer': peer}
                (run / 'graph.json').write_text(json.dumps({'name': 'retry', 'nodes': [work, peer]}))
                (run / 'run.json').write_text('{}')
                with patch.dict(os.environ, {'WF_RUNS_ROOT': str(root)}), \
                     patch.object(door, '_stop_custody', return_value={}), \
                     patch.object(door, '_gateway_cancel_suffix', return_value=''), \
                     patch.object(door, '_watchdog_module', return_value=None), \
                     patch.object(door, '_respawn_runner') as respawn:
                    self.assertTrue(door.act_kill({'run_id': 'retry', 'node': 'work'}).get('ok'))
                    # The runner's cancellation predicate still sees a kill on this attempt.
                    self.assertTrue(wf._lane_killed(run, 'work'))
                    marker = run / 'kill' / 'work.json'
                    unrelated = run / 'kill' / 'peer.json'
                    unrelated.write_text('{"node":"peer"}')
                    failed = run / 'nodes' / 'work.json'
                    failed.write_text(json.dumps({'status': 'failed', 'error_class': 'killed',
                                                  'efp': wf.efp(byid, work)}))
                    peer_rec = run / 'nodes' / 'peer.json'
                    peer_bytes = json.dumps({'status': 'done', 'efp': wf.efp(byid, peer)})
                    peer_rec.write_text(peer_bytes)
                    observed = []
                    respawn.side_effect = lambda r: observed.append((marker.exists(), failed.exists()))

                    reply = door.act_redrive({'run_id': 'retry', 'mode': mode})

                    self.assertTrue(reply.get('ok'), reply)
                    self.assertEqual(reply['re_drive'], ['work'])
                    respawn.assert_called_once_with(run)
                    self.assertEqual(observed, [(False, False)], 'retry inherits the stale kill')
                    self.assertEqual(unrelated.read_text(), '{"node":"peer"}')
                    self.assertEqual(peer_rec.read_text(), peer_bytes)


if __name__ == '__main__':
    unittest.main()
