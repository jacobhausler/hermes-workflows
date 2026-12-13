#!/usr/bin/env python3
"""R12 lane test: the census exposes only one exact live non-fan execution."""
import importlib.util
import os
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest.mock import patch

_tmp = tempfile.TemporaryDirectory()
os.environ["HERMES_HOME"] = str(Path(_tmp.name) / "home")
os.environ["WF_RUNS_ROOT"] = str(Path(_tmp.name) / "home" / "workflows")
ROOT = Path(os.environ.get("R12_REPO_ROOT") or Path(__file__).resolve().parents[2])
sys.path.insert(0, str(ROOT))

import wfcommon as WFC  # noqa: E402


def load_api():
    spec = importlib.util.spec_from_file_location("r12_summary_dashboard", ROOT / "dashboard" / "plugin_api.py")
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


api = load_api()
RUN = "20261213000000-r12-model-summary"
SK = f"wf:{RUN}:solo:abcd1234.000001"
SK_FAN = f"wf:{RUN}:fan:0:abcd1234.000002"
LONG = "openrouter/anthropic/meridian-reasoner-5-5-20261201-preview-extended-context"


class SummaryExecution(unittest.TestCase):
    def view(self, nodes, sessions, graph=None):
        run_dir = Path(tempfile.mkdtemp(prefix="r12-summary-", dir=_tmp.name)) / RUN
        (run_dir / "nodes").mkdir(parents=True)
        graph = graph or {"name": "r12", "nodes": [
            {"id": "solo", "type": "agent", "goal": "g", "model": "local-demo/worker-next"},
            {"id": "fan", "type": "agent", "goal": "g", "model": "local-demo/worker-next",
             "fanout": {"items": ["x", "y"]}},
            {"id": "other", "type": "agent", "goal": "g"},
        ]}
        st = {"run_id": RUN, "name": "r12", "status": "running", "runner_live": True,
              "failed_nodes": [], "nodes": nodes, "done": 0, "skipped": 0, "total": len(graph["nodes"]),
              "held_gate": None, "started": None, "owner": None, "graph": graph}
        reads = []
        cm = sessions
        fake = types.SimpleNamespace(
            run_state=lambda r, **_: dict(st),
            run_is_terminal=WFC.run_is_terminal,
            node_child_home=lambda r, nid, index=None: None,
            child_metrics=lambda run_id, home=None, skey=None: (
                reads.append((run_id, home, skey)) or dict(cm)),
            attempt_route=WFC.attempt_route,
        )
        with patch.object(api, "_workflow_common", lambda: fake), \
             patch.object(api, "profiles_by_session", lambda: {}):
            result = api._view(run_dir, full=False)
        return result, reads

    def test_unique_live_attempt_projects_served_and_configured_identity(self):
        spawn = {"skey": f"{SK}#a1", "attempt": 1}
        sessions = {SK: {"sessions": {f"{SK}#a1": {
            "model": LONG, "billing_provider": "openrouter"}}}}
        view, reads = self.view({"solo": {"type": "agent", "status": "running",
            "active_spawns": [spawn]}}, sessions)
        self.assertEqual(view["execution"], {
            "node_id": "solo", "type": "agent", "model": "local-demo/worker-next",
            "metrics": {"route": {"model": LONG, "provider": "openrouter", "attempt": 1, "phase": "live"}},
        })
        self.assertEqual(reads, [(RUN, None, SK)], "the list reads only the active node's attempt range")
        self.assertNotIn("graph", view)

    def test_configured_fallback_and_unknown_absence(self):
        spawn = {"skey": f"{SK}#a1", "attempt": 1}
        nodes = {"solo": {"type": "agent", "status": "running", "active_spawns": [spawn]}}
        view, _ = self.view(nodes, {SK: {"sessions": {f"{SK}#a1": {}}}})
        self.assertEqual(view["execution"]["model"], "local-demo/worker-next")
        self.assertEqual(view["execution"]["metrics"], {})

        graph = {"name": "r12", "nodes": [{"id": "solo", "type": "agent", "goal": "g"}]}
        unknown, _ = self.view(nodes, {}, graph=graph)
        self.assertNotIn("execution", unknown)

    def test_ambiguous_and_fan_execution_do_not_get_a_run_identity(self):
        a = {"skey": f"{SK}#a1", "attempt": 1}
        b = {"skey": f"{SK_FAN}#a0", "attempt": 0}
        sessions = {SK: {"sessions": {f"{SK}#a1": {"model": LONG}}},
                    SK_FAN: {"sessions": {f"{SK_FAN}#a0": {"model": LONG}}}}
        ambiguous, reads = self.view({
            "solo": {"type": "agent", "status": "running", "active_spawns": [a]},
            "other": {"type": "agent", "status": "running", "active_spawns": [b]},
        }, sessions)
        self.assertNotIn("execution", ambiguous)
        self.assertEqual(reads, [], "ambiguous summaries do not open child databases")

        fan, reads = self.view({"fan": {"type": "agent", "status": "running",
            "fanout": True, "active_spawns": [b]}}, sessions)
        self.assertNotIn("execution", fan)
        self.assertEqual(reads, [], "fan parents never borrow a child route")


if __name__ == "__main__":
    unittest.main(verbosity=1)
