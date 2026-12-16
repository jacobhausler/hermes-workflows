#!/usr/bin/env python3
"""Door hygiene guards: unknown-action and #42 owner-settings fail-closed."""
import importlib.util
import json
import os
import tempfile
from pathlib import Path

os.environ["HERMES_HOME"] = tempfile.mkdtemp(prefix="wf-door-hygiene-")
os.environ["WF_RUNS_ROOT"] = str(Path(os.environ["HERMES_HOME"]) / "workflows")
ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("wf_door_hygiene_737", ROOT / "__init__.py")
wf = importlib.util.module_from_spec(spec)
spec.loader.exec_module(wf)
try:
    import wf_test_isolation as _iso
    _iso.install(wf)
except Exception:
    pass


def test_unknown_action_lists_sorted_actions():
    out = json.loads(wf.handle({"action": "definitely-not-an-action"}))
    assert out.get("error", "").startswith("unknown action "), out
    assert out.get("actions") == sorted(wf.ACTIONS), out


def test_unknown_action_precedes_owner_settings_guard():
    original = wf._common.settings_runs_root
    wf._common.settings_runs_root = lambda: (_ for _ in ()).throw(ValueError("bad root"))
    try:
        out = json.loads(wf.handle({"action": "definitely-not-an-action"}))
        assert out.get("error", "").startswith("unknown action "), out
        assert "owner settings invalid" not in out.get("error", ""), out
    finally:
        wf._common.settings_runs_root = original


def test_owner_settings_fail_closed_writes_nothing():
    original = wf._common.settings_runs_root
    wf._common.settings_runs_root = lambda: (_ for _ in ()).throw(ValueError("bad root"))
    before = sorted(p.name for p in Path(os.environ["WF_RUNS_ROOT"]).iterdir()) \
        if Path(os.environ["WF_RUNS_ROOT"]).exists() else []
    try:
        graph = {"name": "probe", "nodes": [{"id": "a", "type": "echo", "output": "ok"}]}
        out = json.loads(wf.handle({"action": "run", "graph": graph}))
        assert "owner settings invalid: bad root" in out.get("error", ""), out
        assert "(fix plugins.entries.hermes-workflows.settings)" in out.get("error", ""), out
        after = sorted(p.name for p in Path(os.environ["WF_RUNS_ROOT"]).iterdir()) \
            if Path(os.environ["WF_RUNS_ROOT"]).exists() else []
        assert after == before, (before, after)
    finally:
        wf._common.settings_runs_root = original


for fn in (test_unknown_action_lists_sorted_actions,
           test_unknown_action_precedes_owner_settings_guard,
           test_owner_settings_fail_closed_writes_nothing):
    fn()
print("ALL PASS test_door_hygiene_guards_737")
