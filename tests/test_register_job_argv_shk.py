import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


class RegisterJobArgv(unittest.TestCase):
    def test_nonnumeric_pid_is_a_usage_error(self):
        wf = Path(__file__).resolve().parents[1] / "wf.py"
        with tempfile.TemporaryDirectory() as tmp:
            run = Path(tmp) / "job-run"
            run.mkdir()
            (run / "graph.json").write_text(json.dumps({"nodes": [{"id": "work", "type": "agent"}]}))
            env = dict(os.environ, WF_RUNS_ROOT=tmp)
            result = subprocess.run(
                [sys.executable, str(wf), "register-job", run.name, "work", "notapid",
                 str(run / "answer.json"), str(run / "job.log")],
                env=env, capture_output=True, text=True, timeout=10,
            )
            self.assertEqual(result.returncode, 2, result.stderr)
            self.assertIn("usage: wf.py register-job <run_id> <node_id> <pid> <artifact> <log>",
                          result.stdout + result.stderr)
            self.assertNotIn("Traceback", result.stderr)
            self.assertEqual(list(run.iterdir()), [run / "graph.json"])


if __name__ == "__main__":
    unittest.main()
