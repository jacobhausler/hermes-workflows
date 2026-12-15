#!/usr/bin/env python3
"""T15 / w1-14: the liveness shadow agrees with the watchers, read-only.

Pins the four things the task's acceptance names:

  1. the three stuck states derive correctly from ONE observation —
     dead_runner (work left + no verified live runner), orphan_held (current
     hold + a mark for THAT gate, revokes respected), expired_park (the park
     watchdog's own arithmetic over the CURRENT efp-valid mirror);
  2. the projection is READ-ONLY: every byte and every mtime in the run root
     is unchanged by a shadow read (no stamp, no revoke, no settle, no heal);
  3. the verdict is ADDITIVE: default status stays key-free, `detail="full"`
     carries `liveness_shadow`;
  4. NO watcher is deleted by this task (`park_watch.py`, `orphan_watch.py`,
     `runner_watchdog.py` all exist; the census tool closes the loop).

Hermetic: isolated HOME/HERMES_HOME/TMPDIR, no children, no network. The fake
child binary is never used — no runner is spawned.
"""
import importlib.util
import json
import os
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
BUILD = HERE.parent
_SCRATCH = Path(os.environ.get("WF_TEST_HOME") or tempfile.mkdtemp(prefix="wf-t15-"))
os.environ["HERMES_HOME"] = str(_SCRATCH / "hermes")
os.environ["WF_RUNS_ROOT"] = str(_SCRATCH / "hermes" / "workflows")
sys.path.insert(0, str(BUILD))

import wfcommon  # noqa: E402


def _graph(gate=None):
    nodes = [{"id": "n", "type": "agent", "goal": "g"}]
    if gate:
        nodes.append(gate)
    return {"name": "fixture", "nodes": nodes}


def _run(root, name, graph, events=True):
    run = Path(root) / name
    (run / "nodes").mkdir(parents=True)
    (run / "gates").mkdir()
    (run / "graph.json").write_text(json.dumps(graph))
    if events:
        wfcommon.append_event(run, "run.started")
    return run


def _snapshot(root):
    return {str(p.relative_to(root)): (p.stat().st_mtime_ns, p.read_bytes() if p.is_file() else None)
            for p in sorted(Path(root).rglob("*"))}


GATE = {"id": "g", "type": "gate", "question": "Q?"}


class Slots(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="wf-t15-")
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)

    def test_dead_runner_is_work_left_and_no_verified_live_runner(self):
        graph = _graph()
        lost = _run(self.root, "lost", graph)
        alive = _run(self.root, "alive", graph)
        (alive / "runner.lock").write_text("")
        import fcntl
        fh = (alive / "runner.lock").open("a+b")
        self.addCleanup(fh.close)
        fcntl.flock(fh.fileno(), fcntl.LOCK_EX)          # this process holds it
        self.assertIs(wfcommon.liveness_shadow(lost, lock_state=("free", {}))["dead_runner"], True)
        self.assertIs(wfcommon.liveness_shadow(alive, lock_state=("held", {}))["dead_runner"], False)
        # a wedged lock is the heal path's fact, never a plain dead runner
        self.assertIsNone(wfcommon.liveness_shadow(lost, lock_state=("wedged", {}))["dead_runner"])

    def test_orphan_held_needs_the_current_hold_and_a_mark_for_it(self):
        run = _run(self.root, "orph", _graph(GATE))
        byid = {"g": GATE, "n": _graph()["nodes"][0]}
        state = wfcommon.run_state(run, telemetry=False, lock_state=("free", {}))
        self.assertEqual(state["status"], "held")
        self.assertIs(wfcommon.liveness_shadow(run, state=state)["orphan_held"], False)
        (run / "orphan_at").write_text(json.dumps({"ts": "2026-01-01T00:00:00+00:00", "gate_id": "g"}))
        self.assertIs(wfcommon.liveness_shadow(run, state=state)["orphan_held"], True)
        # a mark for a DIFFERENT gate describes an earlier hold, not this one
        (run / "orphan_at").write_text(json.dumps({"ts": "2026-01-01T00:00:00+00:00", "gate_id": "other"}))
        self.assertIs(wfcommon.liveness_shadow(run, state=state)["orphan_held"], False)
        # a revoke row at/after the mark wins
        (run / "orphan_at").write_text(json.dumps({"ts": "2026-01-01T00:00:00+00:00", "gate_id": "g"}))
        (self.root / "orphan-held.jsonl").write_text(json.dumps(
            {"ts": "2026-01-02T00:00:00+00:00", "run_id": run.name, "gate_id": "g", "revoked": True}) + "\n")
        self.assertIs(wfcommon.liveness_shadow(run, state=state)["orphan_held"], False)

    def test_expired_park_is_the_watchdogs_own_arithmetic_on_the_current_mirror(self):
        run = _run(self.root, "p", _graph(GATE))
        byid = {"g": GATE, "n": _graph()["nodes"][0]}
        now = time.time()
        mirror = run / "gates" / "g.parked.json"
        mirror.write_text(json.dumps({"since": 1, "_def": wfcommon.efp(byid, GATE),
                                      "fp_rule_version": wfcommon.FP_RULE_VERSION,
                                      "watch": {"blocked_since": now - 100_000, "strikes": 0}}))
        self.assertIs(wfcommon.liveness_shadow(run, now=now)["expired_park"], True)
        mirror.write_text(json.dumps({"since": 1, "_def": wfcommon.efp(byid, GATE),
                                      "fp_rule_version": wfcommon.FP_RULE_VERSION,
                                      "watch": {"blocked_since": now, "strikes": 0}}))
        self.assertIs(wfcommon.liveness_shadow(run, now=now)["expired_park"], False)
        # an OLD SETTLED mirror (stale _def) must not expire a NEW park
        mirror.write_text(json.dumps({"since": 1, "_def": "stale-efp",
                                      "fp_rule_version": wfcommon.FP_RULE_VERSION,
                                      "watch": {"blocked_since": 0, "settled": "timebox"}}))
        self.assertIs(wfcommon.liveness_shadow(run, now=now)["expired_park"], False)

    def test_the_projection_changes_no_byte(self):
        run = _run(self.root, "ro", _graph(GATE))
        (run / "orphan_at").write_text(json.dumps({"ts": "2026-01-01T00:00:00+00:00", "gate_id": "g"}))
        before = _snapshot(self.root)
        wfcommon.liveness_shadow(run, lock_state=("free", {}))
        self.assertEqual(_snapshot(self.root), before)


class DoorAdditive(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="wf-t15-door-")
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self._old_root = os.environ.get("WF_RUNS_ROOT")
        os.environ["WF_RUNS_ROOT"] = str(self.root)
        spec = importlib.util.spec_from_file_location("_t15_door", BUILD / "__init__.py")
        self.door = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(self.door)

    def tearDown(self):
        if self._old_root is None:
            os.environ.pop("WF_RUNS_ROOT", None)
        else:
            os.environ["WF_RUNS_ROOT"] = self._old_root

    def test_shadow_rides_detail_full_only(self):
        run = _run(self.root, "20260101-000000-additive", _graph(GATE))
        default = self.door.act_status({"run_id": run.name})
        self.assertNotIn("liveness_shadow", default)
        full = self.door.act_status({"run_id": run.name, "detail": "full"})
        self.assertIn("liveness_shadow", full)
        self.assertEqual(full["liveness_shadow"]["dead_runner"], False)
        self.assertEqual(full["liveness_shadow"]["orphan_held"], False)
        self.assertEqual(full["liveness_shadow"]["expired_park"], False)

    def test_no_watcher_module_is_deleted(self):
        for name in ("park_watch.py", "orphan_watch.py", "runner_watchdog.py"):
            self.assertTrue((BUILD / name).is_file(), f"{name} was deleted (T15 forbids it)")

    def test_census_tool_agrees_over_a_fixture_root(self):
        _run(self.root, "20260101-000000-c1", _graph(GATE))
        lost = _run(self.root, "20260101-000000-c2", _graph())
        (lost / "graph.json").write_text(json.dumps(_graph()))
        env = dict(os.environ, HOME=str(self.root / "home"), HERMES_HOME=str(self.root / "hh"),
                   TMPDIR=str(self.root / "t"))
        (self.root / "home").mkdir(); (self.root / "hh").mkdir(); (self.root / "t").mkdir()
        out = subprocess.run([sys.executable, str(BUILD / "scripts" / "liveness_shadow.py"),
                              "--root", str(self.root), "--limit", "5", "--json"],
                             capture_output=True, text=True, env=env, timeout=120)
        self.assertEqual(out.returncode, 0, out.stderr or out.stdout)
        report = json.loads(out.stdout)
        self.assertEqual(report["disagreements"], 0)
        self.assertGreater(report["compared_slots"], 0)


if __name__ == "__main__":
    unittest.main(verbosity=2)
