#!/usr/bin/env python3
"""w2-17 (second half): the CLI argv boundary admits run ids the door refuses.

`find_run` deliberately answers the resolved path for unknown ids (the
create/resume shape), so it validates nothing; before this change `recover`,
`release-lock` and `register-job` handed `sys.argv[2]` straight to it, and
`Path(root/"..").name == ".."` survived register-job's only guard. A malformed
id is an argv fault, not a run-state answer: it refuses with the usage exit
code (2) BEFORE any path resolution, the door's own id law, and no writes.

Pinned here:
  A1 three arms refuse a malformed id with exit 2, a typed refusal on stderr,
     no traceback and no side effect;
  A2 the refusal is the door's grammar, not a second one (`wfcommon.valid_run_id`
     is the ONE function the door's `_valid_run_id` now delegates to);
  A3 valid ids are untouched: unknown run still answers exit 1 `REFUSED ...`
     (the documented not-found contract), a real run still answers.
"""
import ast
import importlib.util
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
WF = ROOT / "wf.py"
BAD_IDS = ("..", "../run", "a/b", "", "a b", ".hidden", "a\\b")


def _spec(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class CliRunId(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="cli-run-id-")
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.rundir = self.root / "job-run"
        self.rundir.mkdir()
        (self.rundir / "graph.json").write_text(json.dumps(
            {"name": "cli-run-id", "nodes": [{"id": "work", "type": "agent", "goal": "x"}]}))
        self.env = {k: v for k, v in os.environ.items() if not k.startswith("WF_")}
        self.env.update(WF_RUNS_ROOT=str(self.root), PYTHONDONTWRITEBYTECODE="1",
                        HERMES_HOME=str(self.root / "hermes-home"))

    def wf(self, *argv):
        return subprocess.run([sys.executable, "-B", str(WF), *argv], cwd=str(ROOT),
                              env=self.env, capture_output=True, text=True, timeout=60)

    def test_each_arm_refuses_a_malformed_id_with_the_usage_exit(self):
        for bad in BAD_IDS:
            with self.subTest(run_id=bad):
                for argv in (("recover", bad), ("release-lock", bad),
                             ("register-job", bad, "work", "1",
                              str(self.rundir / "a.json"), str(self.rundir / "j.log"))):
                    with self.subTest(verb=argv[0]):
                        out = self.wf(*argv)
                        self.assertEqual(out.returncode, 2, argv + (out.stdout, out.stderr))
                        self.assertIn("invalid run id", out.stderr, argv)
                        self.assertIn("REFUSED", out.stderr, argv)
                        self.assertNotIn("Traceback", out.stderr, argv)

    def test_refusal_leaves_the_runs_root_bytes_alone(self):
        before = sorted(p.name for p in self.root.iterdir())
        self.wf("register-job", "..", "work", "1",
                str(self.rundir / "a.json"), str(self.rundir / "j.log"))
        self.assertEqual(sorted(p.name for p in self.root.iterdir()), before)
        self.assertEqual(sorted(p.name for p in self.rundir.iterdir()), ["graph.json"])

    def test_valid_ids_keep_the_not_found_and_success_contracts(self):
        missing = self.wf("recover", "no-such-run")
        self.assertEqual(missing.returncode, 1, missing.stdout + missing.stderr)
        self.assertIn("REFUSED no-such-run (unknown run", missing.stdout)
        locked = self.wf("release-lock", "no-such-run")
        self.assertEqual(locked.returncode, 1, locked.stdout + locked.stderr)
        self.assertIn("REFUSED", locked.stdout)
        ok = self.wf("recover", "job-run")
        self.assertEqual(ok.returncode, 0, ok.stdout + ok.stderr)
        self.assertIn("applied", json.loads(ok.stdout))

    def test_one_id_grammar_shared_with_the_door(self):
        wfcommon = _spec("cli_run_id_wfcommon", ROOT / "wfcommon.py")
        door = _spec("cli_run_id_door", ROOT / "__init__.py")
        for bad in BAD_IDS:
            with self.subTest(run_id=bad):
                with self.assertRaises(ValueError):
                    wfcommon.valid_run_id(bad)
                with self.assertRaises(ValueError):
                    door._valid_run_id(bad)
        self.assertEqual(wfcommon.valid_run_id("run-20260101-abcd.e"),
                         door._valid_run_id("run-20260101-abcd.e"))
        # The door's five call sites keep resolving through the moved function.
        tree = ast.parse((ROOT / "__init__.py").read_text(encoding="utf-8"))
        calls = [n for n in ast.walk(tree) if isinstance(n, ast.Call)
                 and isinstance(n.func, ast.Name) and n.func.id == "_valid_run_id"]
        self.assertGreaterEqual(len(calls), 5)


if __name__ == "__main__":
    unittest.main(verbosity=2)
