#!/usr/bin/env python3
"""FB-E1 (est-orcj9.60): two execution-friction papercuts, one shape each.

(1) GRAPH-LEVEL CONSUMPTION DEFAULT. `defaults.after_partial: true` opts EVERY
    agent/gate node into consuming a partial ancestor's harvest — the
    "ancestor partial blocks the wave until every downstream is amended" class
    (spool key c4902964aa380a7b: ~15 min stall, manual 8-node amend) is now one
    graph line. The bake rides the ONE defaults machinery (apply_graph_defaults,
    per-node key wins), so runner and read model see one resolved truth. The
    auto-pass is LOUD: when the graph default (not an author's per-node opt-in)
    is what released a node over a partial ancestor, the runner logs exactly one
    `node.partial_default_pass {node, ancestors, via:"defaults.after_partial"}`.
(2) SYNTHESIZED DEFAULT GATE QUESTION. A human gate authored without `question`
    never surfaces `question: null` to the releaser: gate.held, the status held
    face, and the owner notice all render 'Release <id>? downstream: <ids> to
    run' (direct dependents sorted ascending — collapse-to-one total order;
    'Release <id>?' with none). An authored question passes through verbatim.

Run: env -u WF_RUNS_ROOT -u HERMES_HOME python3 tests/test_fb_e1_partial_default_gate_q.py
"""
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import wfcommon  # noqa: E402

FAKE = str(ROOT / "tests" / "fake")
SCHEMA = {"type": "object", "properties": {"result": {"type": "string"}},
          "required": ["result"]}


class U1GateQuestion(unittest.TestCase):
    """The synthesizer itself: authored text verbatim; absent/blank -> default."""

    def test_authored_verbatim(self):
        nodes = [{"id": "g", "type": "gate", "after": ["a"], "question": "ship?"}]
        self.assertEqual(wfcommon.gate_question(nodes[0], nodes), "ship?")

    def test_blank_authored_synthesizes(self):
        nodes = [{"id": "g", "type": "gate", "after": ["a"], "question": "   "}]
        self.assertEqual(wfcommon.gate_question(nodes[0], nodes), "Release g?")

    def test_downstream_sorted_total_order(self):
        nodes = [{"id": "g", "type": "gate"},
                 {"id": "zeta", "type": "agent", "after": ["g"]},
                 {"id": "alpha", "type": "agent", "after": ["g"]},
                 {"id": "other", "type": "agent", "after": ["zeta"]}]
        self.assertEqual(wfcommon.gate_question(nodes[0], nodes),
                         "Release g? downstream: alpha, zeta to run")

    def test_no_dependents(self):
        nodes = [{"id": "g", "type": "gate", "after": ["a"]}]
        self.assertEqual(wfcommon.gate_question(nodes[0], nodes), "Release g?")

    def test_pure_no_mutation(self):
        gate = {"id": "g", "type": "gate"}
        before = dict(gate)
        wfcommon.gate_question(gate, [gate])
        self.assertEqual(gate, before)


class U2DefaultsGrammar(unittest.TestCase):
    """defaults.after_partial: bool only, same bar the per-node key gets."""

    def test_bool_ok(self):
        for v in (True, False):
            self.assertEqual(wfcommon._defaults_errors({"after_partial": v}), [])

    def test_non_bool_refused(self):
        for bad in ("yes", 1, None, {}):
            errs = wfcommon._defaults_errors({"after_partial": bad})
            self.assertTrue(any(e["field"] == "defaults.after_partial" for e in errs),
                            f"after_partial={bad!r} must be refused: {errs}")

    def test_key_declared(self):
        self.assertIn("after_partial", wfcommon.DEFAULTS_KEYS)


class U3ApplyBake(unittest.TestCase):
    """The bake: agent AND gate kinds, per-node key wins, echo untouched."""

    def graph(self, defaults, extra_nodes=()):
        return {"name": "bake", "nodes": [
            {"id": "a", "type": "agent", "goal": "g"},
            {"id": "g", "type": "gate", "after": ["a"], "question": "?"},
            *extra_nodes], **({"defaults": defaults} if defaults is not None else {})}

    def byid(self, g):
        return {n["id"]: n for n in g["nodes"]}

    def test_bakes_agent_and_gate(self):
        out = self.byid(wfcommon.apply_graph_defaults(self.graph({"after_partial": True})))
        self.assertIs(out["a"].get("after_partial"), True)
        self.assertIs(out["g"].get("after_partial"), True)

    def test_per_node_false_wins(self):
        g = self.graph({"after_partial": True},
                       extra_nodes=[{"id": "hard", "type": "agent",
                                     "after": ["a"], "goal": "h",
                                     "after_partial": False}])
        out = self.byid(wfcommon.apply_graph_defaults(g))
        self.assertIs(out["hard"].get("after_partial"), False)

    def test_echo_never_baked(self):
        g = self.graph({"after_partial": True},
                       extra_nodes=[{"id": "e", "type": "echo",
                                     "after": ["a"], "output": {}}])
        out = self.byid(wfcommon.apply_graph_defaults(g))
        self.assertNotIn("after_partial", out["e"])

    def test_absent_default_absent_bake(self):
        # Neither author nor defaults asked: the key stays absent (fail-closed
        # blocking law must not become an invisible baked True).
        for g in (self.graph(None), self.graph({})):
            out = self.byid(wfcommon.apply_graph_defaults(g))
            self.assertNotIn("after_partial", out["a"])
            self.assertNotIn("after_partial", out["g"])


class RunnerBase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="fbe1-")
        self.addCleanup(self.tmp.cleanup)
        self.home = Path(self.tmp.name)
        self.runs = self.home / "workflows"
        self.runs.mkdir()
        (self.home / "fake.log").write_text("")

    def mk(self, run_id, nodes, defaults=None):
        """Write a DOOR-SHAPED run dir: defaults baked (apply_graph_defaults is
        what the door runs before graph.json lands), the defaults block kept."""
        g = {"name": run_id, "nodes": nodes}
        if defaults is not None:
            g["defaults"] = defaults
        r = self.runs / run_id
        (r / "nodes").mkdir(parents=True)
        (r / "gates").mkdir()
        (r / "graph.json").write_text(json.dumps(wfcommon.apply_graph_defaults(g)))
        (r / "run.json").write_text(json.dumps(
            {"hermes_bin": FAKE, "concurrency": 4, "node_timeout": 30}))
        return r

    def wf(self, run_id, extra_env=None, timeout=120):
        env = dict(os.environ, HERMES_HOME=str(self.home),
                   WF_RUNS_ROOT=str(self.runs),
                   FAKE_LOG=str(self.home / "fake.log"),
                   **(extra_env or {}))
        return subprocess.run([sys.executable, str(ROOT / "wf.py"), "run", run_id],
                              env=env, capture_output=True, text=True,
                              timeout=timeout).stdout.strip()

    def rec(self, r, nid):
        return json.loads((r / "nodes" / f"{nid}.json").read_text())

    def events(self, r):
        try:
            return [json.loads(l) for l in (r / "events.jsonl").read_text().splitlines()]
        except FileNotFoundError:
            return []

    def pass_events(self, r):
        return [e for e in self.events(r) if e.get("event") == "node.partial_default_pass"]


class D1DefaultPassesWave(RunnerBase):
    """The FB-E1 headline: a mid-wave partial must not stall the downstream."""

    def _wave(self, run_id, defaults):
        return self.mk(run_id, [
            {"id": "impl", "type": "agent", "goal": "DIETEST d1", "schema": SCHEMA},
            {"id": "verify", "type": "agent", "after": ["impl"],
             "goal": "VERIFY d1", "schema": SCHEMA}], defaults=defaults)

    def test_default_releases_and_loud_event(self):
        r = self._wave("fbe1-d1", {"after_partial": True})
        out = self.wf("fbe1-d1", {"FAKE_MODE": "die_after_json"})
        self.assertEqual(self.rec(r, "impl")["status"], "partial")   # harvest kept
        self.assertEqual(self.rec(r, "verify")["status"], "done",
                         "the graph default must release the plain after-edge")
        self.assertTrue(out.startswith("WORKFLOW_DONE"), out)
        ev = self.pass_events(r)
        self.assertEqual(len(ev), 1, f"exactly one loud event: {ev}")
        self.assertEqual(ev[0].get("node"), "verify")
        self.assertEqual(ev[0].get("ancestors"), ["impl"])
        self.assertEqual(ev[0].get("via"), "defaults.after_partial")

    def test_control_no_default_still_blocks_typed(self):
        r = self._wave("fbe1-d2", None)
        out = self.wf("fbe1-d2", {"FAKE_MODE": "die_after_json"})
        ver = self.rec(r, "verify")
        self.assertEqual(ver["status"], "failed")
        self.assertEqual(ver["error"], "blocked_by_partial_ancestor: impl")
        self.assertTrue(out.startswith("WORKFLOW_FAILED"), out)
        self.assertEqual(self.pass_events(r), [],
                         "the loud event is the DEFAULT's signature, never the block's")

    def test_per_node_optin_stays_silent(self):
        # Authored intent is already visible in the graph bytes; the event marks
        # auto-passes only, so D1's event can never be an opt-in's noise.
        r = self.mk("fbe1-d3", [
            {"id": "impl", "type": "agent", "goal": "DIETEST d3", "schema": SCHEMA},
            {"id": "verify", "type": "agent", "after": ["impl"], "goal": "VERIFY d3",
             "schema": SCHEMA, "after_partial": True}], defaults=None)
        out = self.wf("fbe1-d3", {"FAKE_MODE": "die_after_json"})
        self.assertEqual(self.rec(r, "verify")["status"], "done")
        self.assertTrue(out.startswith("WORKFLOW_DONE"), out)
        self.assertEqual(self.pass_events(r), [])


class G1GateQuestionSurfaces(RunnerBase):
    """gate.held, the status held face, and the notice render the same text."""

    def _hold(self, run_id, gate, tail):
        r = self.mk(run_id, [
            {"id": "impl", "type": "agent", "goal": "GEN g", "schema": SCHEMA},
            gate, *tail])
        out = self.wf(run_id, timeout=60)
        self.assertTrue(out.startswith("WORKFLOW_HELD"), out)
        return r, out

    def test_no_question_surfaces_downstream(self):
        r, _ = self._hold("fbe1-g1", {"id": "g", "type": "gate", "after": ["impl"]},
                          [{"id": "ship", "type": "agent", "after": ["g"],
                            "goal": "SHIP g", "schema": SCHEMA}])
        held = [e for e in self.events(r) if e.get("event") == "gate.held"]
        self.assertEqual(len(held), 1, str(held))
        want = "Release g? downstream: ship to run"
        self.assertEqual(held[0].get("question"), want)
        st = wfcommon.run_state(r)
        self.assertEqual(st["status"], "held")
        self.assertEqual(st["held_gate"]["question"], want)

    def test_terminal_gate_minimal_text(self):
        r, _ = self._hold("fbe1-g2", {"id": "g", "type": "gate", "after": ["impl"]}, [])
        held = [e for e in self.events(r) if e.get("event") == "gate.held"]
        self.assertEqual(held[0].get("question"), "Release g?")
        self.assertEqual(wfcommon.run_state(r)["held_gate"]["question"], "Release g?")

    def test_authored_question_byte_identical(self):
        r, _ = self._hold("fbe1-g3",
                          {"id": "g", "type": "gate", "after": ["impl"],
                           "question": "ship the report?"}, [])
        held = [e for e in self.events(r) if e.get("event") == "gate.held"]
        self.assertEqual(held[0].get("question"), "ship the report?")
        self.assertEqual(wfcommon.run_state(r)["held_gate"]["question"],
                         "ship the report?")


if __name__ == "__main__":
    unittest.main(verbosity=2)
