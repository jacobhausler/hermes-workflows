#!/usr/bin/env python3
"""A real Workflows child receives only its current attempt's submit cutoff."""
import json
import os
from pathlib import Path
import sys
import tempfile
import threading
import time
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import wf  # noqa: E402

KEY = "HERMES_QUIET_DEADLINE_MONOTONIC_NS"
CHILD = r'''import json, os, sys, time
from pathlib import Path
path = Path(os.environ['HERMES_HOME']) / ('child-' + str(os.getpid()) + '.json')
path.write_text(json.dumps(dict(cutoff=os.environ.get('HERMES_QUIET_DEADLINE_MONOTONIC_NS'),
                                wall=os.environ.get('HERMES_WF_SPAWN_WALL_S'),
                                observed=time.monotonic_ns())))
query = Path(sys.argv[sys.argv.index('--query-file') + 1]).read_text()
if 'expire-in-child' in query:
    cutoff = int(os.environ['HERMES_QUIET_DEADLINE_MONOTONIC_NS'])
    if cutoff <= time.monotonic_ns():
        sys.exit(3)
    time.sleep(max(0, (cutoff-time.monotonic_ns())/10**9))
    report = Path(os.environ['HERMES_QUIET_TURN_REPORT_FILE'])
    scratch = report.with_suffix('.tmp')
    scratch.write_text(json.dumps(dict(pid=os.getpid(), exit_code=1,
                                      turn_exit_reason='submit_outcome_unknown', reply='')))
    scratch.replace(report)
    print('```json\n{"result":"not a receipt"}\n```', flush=True)
    sys.exit(1)
print('```json\n{"result":"done"}\n```', flush=True)
'''


class QuietCutoff(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix=".quiet-cutoff-", dir=ROOT / "tests")
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name)
        self.bin = self.home / "child.py"
        self.bin.write_text("#!" + sys.executable + "\n" + CHILD)
        self.bin.chmod(0o755)
        env = {k: v for k, v in os.environ.items() if not k.startswith(("HERMES_WF_", "HERMES_SESSION_"))}
        # est-sy342.127 (H1): this stub counts ANY invocation as a child, so the
        # `chat --help` capability probe lands as a phantom spawn (and the probe's
        # own grandchild never gets the runner-pid pin). The operator off-switch
        # keeps this file's ledger at the pre-managed contract; the probe's
        # once-per-runner law is pinned by tests/test_child_managed_sy342_127.py.
        env.update({"HERMES_HOME": str(self.home), "WF_RUNS_ROOT": str(self.home / "runs"),
                    "WORKFLOW_CHILD_MANAGED": "0",
                    "HERMES_WF_HERMES_BIN": str(self.bin), "WORKFLOW_MAX_SEATS": "0", "WORKFLOW_DOOR": "off",
                    "PYTHONDONTWRITEBYTECODE": "1", KEY: "1"})
        env_patch = patch.dict(os.environ, env, clear=True)
        env_patch.start()
        self.addCleanup(env_patch.stop)

    def child(self, goal, wall, *, park=None, seat_delay: float = 0):
        run = self.home / "runs" / "one"
        for name in ("nodes", "gates", "logs", "work"):
            (run / name).mkdir(parents=True, exist_ok=True)
        n = {"id": "work", "type": "agent", "goal": goal, "timeout": wall}
        meta = {"_run": run, "_procs": {}, "_spawn_n": {}, "_procs_lock": threading.RLock(),
                "_stop": threading.Event(), "hermes_bin": str(self.bin)}
        if park is not None:
            meta["retry"] = {}
            meta["_rl_timeout_cap"] = {("work", None): time.time() + park}
        acquire, popen = wf._seat_acquire, wf.subprocess.Popen
        births = []

        def seat(*args, **kw):
            time.sleep(seat_delay)
            return acquire(*args, **kw)

        def spawn(*args, **kw):
            if args and isinstance(args[0], list) and args[0][0] == str(self.bin):
                births.append(time.monotonic_ns())
            return popen(*args, **kw)

        with patch.object(wf, "_seat_acquire", side_effect=seat), patch.object(wf.subprocess, "Popen", side_effect=spawn):
            rec = wf.run_child(meta, n, {"work": n}, goal, "", None)
        self.assertEqual(meta["_procs"], {})
        self.assertFalse(wf._proc_alive(rec["pid"]))
        only, = births
        child = json.loads((self.home / f"child-{rec['pid']}.json").read_bytes())
        return rec, child, only

    def assert_cutoff(self, child, birth, expected):
        got = int(child["cutoff"])
        self.assertGreater(got, child["observed"])
        self.assertLessEqual((got-birth)/10**9, expected)
        self.assertGreater((got-birth)/10**9, expected-.30)

    def test_seat_wait_does_not_spend_the_child_budget(self):
        rec, child, birth = self.child("normal", 12, seat_delay=.40)
        self.assertEqual(rec["status"], "done", rec)
        self.assert_cutoff(child, birth, 10)
        self.assertEqual(os.environ[KEY], "1")

    def test_cutoff_uses_the_remaining_wall_after_park_clamp(self):
        rec, child, birth = self.child("normal", 12, park=3)
        self.assertEqual(rec["status"], "done", rec)
        wall = float(child["wall"])
        self.assertLess(wall, 3)
        self.assert_cutoff(child, birth, wall*.8)

    def test_unbounded_child_does_not_inherit_a_stale_cutoff(self):
        # x067 folded wall resolution into _node_wall: an explicit timeout:None is
        # no longer a forever-wall belt — unreachable as a runner input (the door
        # validates a number in (0, 86400]) it degrades to the 900 floor. The
        # test's point stands: the cutoff is derived at spawn, never a stale carry.
        rec, child, birth = self.child("normal", None)
        self.assertEqual(rec["status"], "done", rec)
        # Band, not the .30 helper tolerance: the floor wall is derived at bake
        # (pre-Popen), so bake/steer time rides inside the 900 — a stale carry
        # would land on the old run's second, never inside (890, 901) of now.
        got = int(child["cutoff"])
        self.assertGreater(got, child["observed"])
        self.assertTrue(890 < (got - birth) / 10**9 < 901, (got - birth) / 10**9)

    def test_child_can_report_unknown_before_the_runner_kills_it(self):
        rec, child, birth = self.child("expire-in-child", 2)
        self.assert_cutoff(child, birth, 1.60)
        self.assertEqual(rec["error_class"], "submit_outcome_unknown", rec)
        self.assertEqual(rec["status"], "failed")
        self.assertNotIn("output", rec)


if __name__ == "__main__":
    unittest.main(verbosity=2)
