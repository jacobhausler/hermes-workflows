#!/usr/bin/env python3
"""est-h80xw: deep `after` chains written consumer first (status and kill).

A 1200-node chain whose consumer precedes its producer is a valid graph the door
accepts. Two reads must survive it without Python recursion:
  * wfcommon.dead_set walked its inner dead() recursively and raised
    RecursionError at ~499 pending nodes, so run_state (through release_law) and
    act_kill raised before writing a marker.
  * graph_fingerprint (after the iterative identity walk) re-walked the whole
    chain for each node because efp memoizes only the walk root; producers-first
    visitation makes def_hash run once per node.

Values must be identical to the recursive reference on random graphs, cycles
included.
"""
from contextlib import ExitStack
import importlib.util
import json
import os
from pathlib import Path
import random
import atexit
import hashlib
import shutil
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / 'tests')]
if not os.environ.get('WF_RUNS_ROOT'):
    _own_root = tempfile.mkdtemp(prefix='deep-chain-h80xw-')
    os.environ['WF_RUNS_ROOT'] = _own_root
    atexit.register(shutil.rmtree, _own_root, True)
import wf
import wfcommon
import wf_test_isolation

spec = importlib.util.spec_from_file_location('deep_chain_door', ROOT / '__init__.py')
door = importlib.util.module_from_spec(spec)
spec.loader.exec_module(door)
wf_test_isolation.install(door)

N_CHAIN = 1200


def chain_nodes(n, consumer_first=True):
    """n0 <- n1 <- ... <- n(n-1); consumer_first lists the consumer first."""
    nodes = [{'id': f'n{i:04d}', 'type': 'agent', 'goal': 'g',
              'after': [f'n{i + 1:04d}']} for i in range(n - 1)]
    nodes.append({'id': f'n{n - 1:04d}', 'type': 'agent', 'goal': 'g'})
    return nodes if consumer_first else list(reversed(nodes))


def ref_dead_set(nodes, states):
    """The pre-fix recursive implementation, kept as the value oracle."""
    byid = {n['id']: n for n in nodes}
    memo = {}

    def dead(nid):
        if nid in memo:
            return memo[nid]
        memo[nid] = False
        st = states.get(nid)
        if st == 'failed':
            memo[nid] = True
        elif st == 'pending' and nid in byid:
            oo = set(byid[nid].get('order_only') or ())
            memo[nid] = any(dead(a) for a in byid[nid].get('after', []) if a not in oo)
        return memo[nid]

    return {n['id'] for n in nodes if dead(n['id'])}


def random_graph(rng):
    n = rng.randint(1, 12)
    ids = [f'n{i}' for i in range(n)]
    nodes = []
    for nid in ids:
        after = rng.sample(ids, rng.randint(0, min(4, n)))
        rec = {'id': nid, 'type': 'agent', 'goal': f'g-{nid}'}
        if after:
            rec['after'] = after
            if rng.random() < 0.3:
                rec['order_only'] = rng.sample(after, rng.randint(1, len(after)))
        nodes.append(rec)
    states = {nid: rng.choice(['pending', 'done', 'failed', 'skipped']) for nid in ids}
    if rng.random() < 0.2:
        states.pop(rng.choice(ids))
    return nodes, states


def ref_graph_fingerprint(graph, *, rule=wfcommon.FP_RULE_VERSION):
    """The pre-fix graph_fingerprint order: nodes in list order sharing one memo."""
    nodes = graph.get('nodes')
    if not isinstance(nodes, list):
        return None
    try:
        byid = {n['id']: n for n in nodes}
        fp_memo = {}
        facts = {str(n['id']): wfcommon.efp(byid, n, rule=rule, memo=fp_memo)
                 for n in nodes}
        raw = json.dumps(facts, sort_keys=True, ensure_ascii=False, separators=(',', ':'))
        return hashlib.sha256(raw.encode()).hexdigest()[:16]
    except Exception:
        return None


def put(path, value):
    path.write_text(json.dumps(value))


class DeepChainConsumerFirst(unittest.TestCase):
    def test_dead_set_matches_recursive_reference_on_random_graphs(self):
        rng = random.Random(18080)
        for case in range(3000):
            nodes, states = random_graph(rng)
            self.assertEqual(
                wfcommon.dead_set(nodes, states), ref_dead_set(nodes, states),
                f'case {case}: {nodes} / {states}')

    def test_dead_set_and_run_state_on_deep_consumer_first_chain(self):
        nodes = chain_nodes(N_CHAIN)
        pending = {n['id']: 'pending' for n in nodes}
        self.assertEqual(wfcommon.dead_set(nodes, pending), set())
        failed_leaf = dict(pending)
        failed_leaf[nodes[-1]['id']] = 'failed'
        self.assertEqual(wfcommon.dead_set(nodes, failed_leaf),
                         {n['id'] for n in nodes})
        self.assertEqual(wfcommon.dead_set(chain_nodes(N_CHAIN, False), failed_leaf),
                         {n['id'] for n in nodes})
        with tempfile.TemporaryDirectory() as tmp:
            with patch.dict(os.environ, {'WF_RUNS_ROOT': tmp}):
                run = Path(tmp) / 'deep'
                (run / 'nodes').mkdir(parents=True)
                put(run / 'graph.json', {'name': 'deep', 'nodes': nodes})
                put(run / 'run.json', {})
                out = wfcommon.run_state(run)
                self.assertIsNotNone(out)
                self.assertEqual(len(out['nodes']), N_CHAIN)
                self.assertIn(out['status'], ('pending', 'interrupted'))

    def test_act_kill_on_deep_consumer_first_chain(self):
        nodes = chain_nodes(N_CHAIN)
        byid = {n['id']: n for n in nodes}
        for target in (nodes[0]['id'], nodes[-1]['id']):
            with self.subTest(target=target), tempfile.TemporaryDirectory() as tmp:
                with patch.dict(os.environ, {'WF_RUNS_ROOT': tmp}), \
                     patch.object(door, '_gw_restart_window_match', return_value=False), \
                     patch.object(door._orphan_watch, 'revoke_run'), \
                     patch.object(door, '_stop_custody', return_value={}), \
                     patch.object(door, '_gateway_cancel_suffix', return_value=''):
                    run = Path(tmp) / 'deep'
                    (run / 'nodes').mkdir(parents=True)
                    put(run / 'graph.json', {'name': 'deep', 'nodes': nodes})
                    put(run / 'run.json', {})
                    reply = door.act_kill({'run_id': run.name, 'node': target})
                    self.assertTrue(reply.get('ok'), reply)
                    marker = json.loads((run / 'kill' / f'{target}.json').read_text())
                    self.assertEqual(marker.get('node'), target)
                    self.assertEqual(marker.get('efp'), wf.efp(byid, byid[target]))

    def test_graph_fingerprint_matches_pre_fix_order_on_random_graphs(self):
        rng = random.Random(18081)
        for case in range(3000):
            nodes, _states = random_graph(rng)
            graph = {'name': 'random', 'nodes': nodes}
            self.assertEqual(
                wfcommon.graph_fingerprint(graph), ref_graph_fingerprint(graph),
                f'case {case}: {nodes}')

    def test_graph_fingerprint_duplicate_node_ids_are_last_wins(self):
        # Malformed input: validate_graph_errors refuses duplicate ids. The
        # chosen contract is last-wins, because graph_fingerprint reads nodes
        # through the same list-ordered byid table efp resolves `after` with.
        first = {'id': 'a', 'type': 'agent', 'goal': 'first'}
        second = {'id': 'a', 'type': 'agent', 'goal': 'second'}
        consumer = {'id': 'b', 'type': 'agent', 'goal': 'g', 'after': ['a']}

        def fp(nodes):
            return wfcommon.graph_fingerprint({'name': 'dup', 'nodes': nodes})

        last_wins = fp([first, second])
        self.assertEqual(last_wins, fp([second]))
        self.assertNotEqual(last_wins, fp([first]))
        # The first duplicate's own definition is ignored, as root and ancestor.
        self.assertEqual(last_wins, fp([dict(first, goal='changed'), second]))
        self.assertEqual(fp([first, second, consumer]),
                         fp([second, consumer]))
        self.assertNotEqual(fp([first, second, consumer]),
                            fp([first, consumer]))
        # The last duplicate's definition is the one that counts.
        self.assertNotEqual(last_wins, fp([first, dict(second, goal='changed')]))
        errs = wfcommon.validate_graph_errors(
            {'name': 'dup', 'nodes': [first, second]})
        self.assertTrue(any('duplicate node ids' in (e.get('msg') or '')
                            for e in errs), errs)

    def test_graph_fingerprint_hashes_each_node_once_on_deep_consumer_first_chain(self):
        nodes = chain_nodes(N_CHAIN)
        graph = {'name': 'deep', 'nodes': nodes}
        calls = [0]
        real_def_hash = wfcommon.def_hash

        def counting_def_hash(node, rule=wfcommon.FP_RULE_VERSION):
            calls[0] += 1
            return real_def_hash(node, rule)

        with patch.object(wfcommon, 'def_hash', counting_def_hash):
            fp = wfcommon.graph_fingerprint(graph)
        self.assertIsNotNone(fp)
        self.assertEqual(calls[0], N_CHAIN)
        self.assertEqual(fp, wfcommon.graph_fingerprint(
            {'name': 'deep', 'nodes': chain_nodes(N_CHAIN, False)}))


if __name__ == '__main__':
    unittest.main()
