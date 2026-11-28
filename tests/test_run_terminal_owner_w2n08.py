#!/usr/bin/env python3
"""The real read surfaces and card ledger agree on a capped run's terminality."""
import importlib.util
import json
import os
import re
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, ROOT / path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def main(root):
    os.environ['WF_RUNS_ROOT'] = str(root)
    door = load('terminal_door', '__init__.py')
    dash = load('terminal_dash', 'dashboard/plugin_api.py')
    dash._workflow_common().set_owner_setting_reader(lambda _: None)
    sid = 'test-session'
    card = door._card_enforcement
    ledger = door._card_ledger
    views = {}
    for status in ('partial', 'interrupted'):
        rid = f'20990101-000001-{status}'
        run = root / rid
        run.mkdir(parents=True)
        (run / 'graph.json').write_text(json.dumps({'name': status, 'nodes': [
            {'id': 'a', 'type': 'agent', 'goal': 'synthetic'}]}))
        (run / 'events.jsonl').write_text(json.dumps({
            'event': 'run.partial' if status == 'partial' else 'run.started'}) + '\n')
        view = door.act_status({'run_id': rid})
        assert view['status'] == status and view['runner_live'] is False, view
        views[status] = (run, view)
        # Exercise the real ledger with a legacy result and then the current one.
        legacy = {k: v for k, v in view.items() if k != 'terminal'}
        for result in (legacy, view):
            ledger.add(sid, rid, status)
            card._post_tool_call(tool_name='workflow', args={'action': 'status'},
                                 result=result, session_id=sid)
            remains = any(row_id == rid for row_id, _ in ledger.entries(sid))
            assert remains == (status == 'interrupted'), (status, result, remains)
        print(f'PASS card ledger: {status}, legacy and current payloads')
    rows = {r['id']: r for r in dash._list_runs()['runs']}
    tool_rows = {r['run_id']: r for r in door.act_list({})['runs']}
    for status, (run, view) in views.items():
        surfaces = (view, rows[run.name], dash._view(run, full=True), tool_rows[run.name])
        assert all(r['status'] == status and r.get('terminal') is (status == 'partial')
                   for r in surfaces), surfaces
    assert door.act_wait({'run_id': views['partial'][0].name, 'timeout': 0.1})['terminal'] is True
    owner = door._common.RUN_TERMINAL
    assert owner == {'done', 'failed', 'stopped', 'partial'}
    for path in ('desktop/plugin.js', 'desktop/src/components/runtray.mjs'):
        m = re.search(r'^const TERMINAL = new Set\(\[([^\]]+)\]\)',
                      (ROOT / path).read_text(), re.M)
        assert m and set(re.findall(r"'([^']+)'", m[1])) == owner, path
    assert not hasattr(door._orphan_watch, '_TERMINAL_STATUS')
    print('PASS terminal stamps on detail/list/status/wait; pinned compatibility vocabulary')


with tempfile.TemporaryDirectory(prefix='wf-terminal-') as tmp:
    main(Path(tmp))
