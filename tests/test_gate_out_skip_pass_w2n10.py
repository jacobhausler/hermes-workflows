#!/usr/bin/env python3
"""Lint both directions against the pass-skipped gate actually published to out."""
import importlib.util
import json
import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import wf
import wfcommon as W


def case(root, mode):
    first = {'id': 'first', 'type': 'echo', 'output': {'go': False}}
    cond = 'out.first.go'
    gate = {'id': 'g', 'type': 'gate', 'after': ['first'], 'question': 'Proceed?'}
    if mode != 'release':
        gate.update(when=cond, on_skip=mode)
    refs = {'live': "out.g.gate == 'skipped' and out.g.when == 'out.first.go'",
            'answer': "out.g.answer == 'yes'", 'typo': 'out.g.nonexistent'}
    if mode == 'release':
        refs = {'live': refs['answer'], 'typo': 'out.g.gate'}
    consumers = [{'id': name, 'type': 'gate', 'after': ['g'], 'when': expr}
                 for name, expr in refs.items()]
    nodes = [first, gate, *consumers]
    byid = {n['id']: n for n in nodes}
    run = root / mode
    run.mkdir()
    (run / 'graph.json').write_text(json.dumps({'name': mode, 'nodes': nodes}))
    wf.save_node(run, first, byid, {'status': 'done', 'output': first['output']})
    if mode == 'release':
        spec = importlib.util.spec_from_file_location('gate_door', ROOT / '__init__.py')
        door = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(door)
        assert door._release_core(run, 'g', 'yes', ui=True)['ok']
        wf._gate_release_commit(run, gate, byid, W.gate_answer_valid(run, gate, byid))
    else:
        assert not W.when_true(gate, {'first': first['output']})
        wf._gate_skip_commit(run, gate, byid)
    record = json.loads((run / 'nodes/g.json').read_text())
    state = W.run_state(run, telemetry=False)
    rows = {r['node']: r['msg'] for r in W.validate_graph_warnings(nodes) if r['field'] == 'when'}
    return record, state, rows, refs, gate


with tempfile.TemporaryDirectory(prefix='wf-gate-skip-') as tmp:
    root = Path(tmp)
    os.environ['WF_RUNS_ROOT'] = tmp
    record, state, rows, refs, gate = case(root, 'pass')
    out = record['output']
    assert record['status'] == 'done' and set(out) == {'gate', 'when', '_def', 'fp_rule_version'}, record
    assert out['gate'] == 'skipped' and out['when'] == gate['when'] and 'answer' not in out, out
    assert state['held_gate']['id'] == 'live', state  # real out fold opens the consumer
    assert not W.when_true({'when': refs['answer']}, {'g': out})
    assert 'live' not in rows, f'false warnings on published fields: {rows}'
    assert 'answer' in rows and 'on_skip' in rows['answer'] and 'unavailable' in rows['answer'], rows
    assert 'typo' in rows and 'nonexistent' in rows['typo'], rows
    assert set(out) <= W.gate_committed_fields(gate)
    print('PASS pass skip: published gate/when stay quiet; answer warns conditionally; typo warns')

    record, state, rows, _, _ = case(root, 'release')
    assert state['held_gate']['id'] == 'live' and record['output']['answer'] == 'yes', state
    assert set(rows) == {'typo'}, rows
    record, state, rows, _, gate = case(root, 'prune')
    assert record['status'] == 'skipped' and state['held_gate'] is None, state
    assert 'live' in rows and 'answer' not in rows and 'gate' not in W.gate_committed_fields(gate), rows
    print('PASS ordinary release and prune retain their published-output rules')
