#!/usr/bin/env python3
"""Pin the wfcommon gate-skip contract trio (est-1ek89): the truth table, the
closed skip record, and the per-kind committed-field law. Pure imports — the
runtime mirror is wf.py's answer()/timer/check parks, so no source-text reads."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from wfcommon import (FP_RULE_VERSION, GATE_OUT_CHECK, GATE_OUT_COMMON,
                      GATE_OUT_SKIP_PASS, GATE_OUT_TIMER, gate_can_pass_skip,
                      gate_committed_fields, gate_skip_output)

# (1) truth table: True ONLY for a truthy `when` AND on_skip == 'pass'
assert gate_can_pass_skip({'when': 'out.a.b', 'on_skip': 'pass'}) is True
for node in ({}, {'when': ''}, {'when': None}, {'on_skip': 'pass'},
             {'when': 'out.a.b'}, {'when': 'out.a.b', 'on_skip': 'prune'}):
    assert gate_can_pass_skip(node) is False, node
print('PASS gate_can_pass_skip truth table')

# (2) skip record: closed 4-key face, emission order, version pinned
record = gate_skip_output('out.a.b', 'FP12')
assert record == {'gate': 'skipped', 'when': 'out.a.b', '_def': 'FP12',
                  'fp_rule_version': FP_RULE_VERSION}, record
assert FP_RULE_VERSION == 2 and set(record) == GATE_OUT_SKIP_PASS, record
assert tuple(record) == ('gate', 'when', '_def', 'fp_rule_version'), record
print('PASS gate_skip_output closed face and emission order')

# (3) kind law: plain face per kind, skip-joined face, malformed wait -> None
HOLD = {'type': 'gate'}
TIMER = {'wait': {'wait_s': 60}}
CHECK = {'wait': {'until_argv': ['true'], 'every_s': 1}}
assert set(GATE_OUT_TIMER) == set(GATE_OUT_COMMON) | {'waited_s'}
assert set(GATE_OUT_CHECK) == set(GATE_OUT_TIMER) | {
    'attempt', 'last_exit', 'stdout_tail', 'stderr_tail'}
for kind, face in ((HOLD, GATE_OUT_COMMON), (TIMER, GATE_OUT_TIMER),
                   (CHECK, GATE_OUT_CHECK)):
    assert set(gate_committed_fields(kind)) == face, kind
    joined = gate_committed_fields(dict(kind, when='out.a.b', on_skip='pass'))
    assert joined == face | GATE_OUT_SKIP_PASS >= GATE_OUT_SKIP_PASS, kind
    assert gate_committed_fields(dict(kind, when='out.a.b')) == face, kind
    assert gate_committed_fields(
        dict(kind, when='out.a.b', on_skip='prune')) == face, kind
for bad in ({'wait': 5}, {'wait': 'x'}, {'wait': []}):
    assert gate_committed_fields(bad) is None, bad  # None precedes the join
    assert gate_committed_fields(
        dict(bad, when='out.a.b', on_skip='pass')) is None, bad
print('PASS gate_committed_fields kind law (plain, skip-joined, malformed None)')
