"""RC11 H4: /runs exposes the canonical graph revision to every pane mount."""
from __future__ import annotations

import hashlib
import importlib.util
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import wfcommon

spec = importlib.util.spec_from_file_location("rc11_h4_plugin_api", ROOT / "dashboard" / "plugin_api.py")
assert spec is not None and spec.loader is not None
plugin_api = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = plugin_api
spec.loader.exec_module(plugin_api)


class GraphRevisionProjection(unittest.TestCase):
    def test_runs_projection_uses_the_canonical_cas_revision(self):
        state = {
            "run_id": "h4-run", "name": "H4", "status": "held", "runner_live": True,
            "started": None, "owner": {}, "done": 0, "skipped": 0, "total": 1,
            "held_gate": {"id": "review"},
        }
        common = SimpleNamespace(
            run_state=lambda _run_dir, **_kwargs: state,
            run_is_terminal=lambda _status: False,
            failed_run_still_working=lambda *_a, **_k: False,
            held_run_still_working=lambda *_a, **_k: False,
            graph_revision=wfcommon.graph_revision,
        )
        setattr(plugin_api, "_workflow_common", lambda: common)
        setattr(plugin_api, "profiles_by_session", lambda: {})
        with tempfile.TemporaryDirectory(prefix="h4rev-") as temp:
            run_dir = Path(temp)
            graph = b'{"nodes":[{"id":"review","type":"gate"}]}'
            (run_dir / "graph.json").write_bytes(graph)
            (run_dir / "amends.jsonl").write_text("", encoding="utf-8")
            first = plugin_api._view(run_dir)
            expected_first = f"0:{hashlib.sha256(graph).hexdigest()[:16]}"
            self.assertEqual(first["graph_revision"], expected_first)

            (run_dir / "amends.jsonl").write_text(
                '{"new":{"nodes":[{"id":"review","type":"gate"}]}}\n', encoding="utf-8")
            second = plugin_api._view(run_dir)
            expected_second = f"1:{hashlib.sha256(graph).hexdigest()[:16]}"
            self.assertEqual(second["graph_revision"], expected_second)
            self.assertNotEqual(first["graph_revision"], second["graph_revision"])


if __name__ == "__main__":
    unittest.main()
