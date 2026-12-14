#!/usr/bin/env python3
"""The real read surfaces agree on a capped run's terminality.

(The card-ledger rung — card_enforcement.py — was cut at SLIM-30 WP-R16;
the surfaces below are the whole agreement the row names.)"""
import importlib.util
import json
import os
import re
import sqlite3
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
    db = root / 'synthetic-thinking.db'
    sid = 'local-' + 'a' * 64
    other = 'local-' + 'b' * 64
    approved = {'type': 'reasoning', 'summary': [{'type': 'summary_text', 'text': 'Visible summary'}],
                'encrypted_content': 'never publish replay payload'}
    with sqlite3.connect(db) as conn:
        conn.execute('CREATE TABLE messages (id INTEGER PRIMARY KEY, session_id TEXT, role TEXT, active INT, '
                     'codex_reasoning_items TEXT, reasoning TEXT)')
        conn.execute('CREATE INDEX ix_messages_session ON messages(session_id, id)')
        for entry in [(sid, 'assistant', 1, [approved]), (sid, 'assistant', 0, [approved]),
                      (other, 'assistant', 1, [approved]), (sid, 'user', 1, [approved]),
                      (sid, 'assistant', 1, [{'type': 'reasoning', 'content': 'no raw reasoning'}])]:
            conn.execute('INSERT INTO messages(session_id, role, active, codex_reasoning_items, reasoning) '
                         'VALUES (?, ?, ?, ?, ?)', (*entry[:3], json.dumps(entry[3]), 'private raw content'))
    thinking = dash._recorded_thinking(db, {'session_current': sid})
    assert thinking == [{'messageId': 1, 'text': 'Visible summary'}], thinking
    assert dash._recorded_thinking(db, {'session_ids': [sid]}) == []
    assert dash._recorded_thinking(db, {'session_current': sid, 'session_ids_expired': [sid]}) == []
    assert dash._recorded_thinking(db, {'session_current': 'invalid'}) == []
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
    partial = views['partial'][0]
    with (partial / 'wake.jsonl').open('w') as ledger:
        for identity, delivered in [('decision', True), ('decision', True),
                                    ('retry', False), ('suppressed', False)]:
            ledger.write(json.dumps({'run_id': partial.name, 'id': identity,
                                     'delivered': delivered}) + '\n')
    rows = {r['id']: r for r in dash._list_runs()['runs']}
    assert rows[partial.name]['notices'] == 1
    assert dash._view(partial, full=True)['notices'] == 1
    assert 'notices' not in rows[views['interrupted'][0].name]
    with (partial / 'wake.jsonl').open('a') as ledger:
        ledger.write('{')
    assert 'notices' not in dash._view(partial)
    tool_rows = {r['run_id']: r for r in door.act_list({})['runs']}
    for status, (run, view) in views.items():
        surfaces = (view, rows[run.name], dash._view(run, full=True), tool_rows[run.name])
        assert all(r['status'] == status and r.get('terminal') is (status == 'partial')
                   for r in surfaces), surfaces
    assert door.act_wait({'run_id': views['partial'][0].name, 'timeout': 0.1})['terminal'] is True
    owner = door._common.RUN_TERMINAL
    assert owner == {'done', 'failed', 'stopped', 'partial'}
    path = ROOT / 'desktop/plugin.js'
    text = path.read_text()
    # w2-03: the desktop half carries ONE vocabulary table; its `terminal` row is
    # the pre-stamp fallback and must name exactly the owner's words. There is no
    # second `new Set([...])` copy left to drift against.
    m = re.search(r"terminal: Object\.freeze\(\[([^\]]+)\]\)", text)
    assert m and set(re.findall(r"'([^']+)'", m[1])) == owner, path
    assert not re.search(r"new Set\(\['done'", text), 'no hand-copied terminal set survives in the desktop half'
    assert not hasattr(door._orphan_watch, '_TERMINAL_STATUS')
    print('PASS terminal stamps on detail/list/status/wait; pinned compatibility vocabulary')


with tempfile.TemporaryDirectory(prefix='wf-terminal-') as tmp:
    main(Path(tmp))
