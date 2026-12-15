"""Engine branch contracts, exercised by the actual runner and fake CLI (no provider)."""
import copy
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import wfcommon


class EngineNextCut(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(dir=ROOT / "tests", prefix="engine-next-")
        self.addCleanup(self.tmp.cleanup)
        self.home = Path(self.tmp.name)
        self.env = {**os.environ, "HERMES_HOME": str(self.home),
                    # #71: pin the shelf too — HERMES_HOME alone can lose to the
                    # context-local home override; WF_RUNS_ROOT is checked first.
                    "WF_RUNS_ROOT": str(self.home / "workflows"),
                    "FAKE_LOG": str(self.home / "fake.log")}

    def example(self, name):
        hits = sorted((ROOT / "examples").rglob(f"{name}.json"))
        assert hits, f"example {name} not found"
        return json.loads(hits[0].read_text())

    def run_graph(self, name, graph):
        run = self.home / "workflows" / name
        for folder in ("nodes", "gates"):
            (run / folder).mkdir(parents=True, exist_ok=True)
        (run / "graph.json").write_text(json.dumps(graph))
        (run / "run.json").write_text(json.dumps({"hermes_bin": str(ROOT / "tests" / "fake"),
                                                  "concurrency": 4}))
        return run

    def step(self, run, expected):
        p = subprocess.run([sys.executable, str(ROOT / "wf.py"), "run", run.name],
                           env=self.env, text=True, capture_output=True, timeout=30)
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertIn(expected, p.stdout, p.stdout + p.stderr)

    def release(self, run, gate, answer):
        graph = json.loads((run / "graph.json").read_text())
        nodes = {n["id"]: n for n in graph["nodes"]}
        (run / "gates" / f"{gate}.json").write_text(json.dumps(
            {"answer": answer, "_def": wfcommon.efp(nodes, nodes[gate])}))

    def release_via_door(self, run, gate, answer):
        import importlib.util
        saved = {k: os.environ.get(k) for k in ("HERMES_HOME", "WF_RUNS_ROOT")}
        os.environ["HERMES_HOME"] = str(self.home)
        os.environ["WF_RUNS_ROOT"] = str(self.home / "workflows")
        try:
            spec = importlib.util.spec_from_file_location(
                "engine_next_door_release", ROOT / "__init__.py")
            assert spec is not None and spec.loader is not None
            door = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(door)
            res = door._release_core(run, gate, answer)
        finally:
            for k, v in saved.items():
                if v is None:
                    os.environ.pop(k, None)
                else:
                    os.environ[k] = v
        self.assertTrue(res.get("ok"), res)
        return res

    def states(self, run):
        return {k: v["status"] for k, v in wfcommon.run_state(run)["nodes"].items()}

    def test_agent_when_is_validated_not_silently_ignored(self):
        # est-l2ey (issue #132): agents take `when` — the gate-as-branch rejection is
        # retired. The grammar still owns the key: a self-referencing head is refused.
        errors = wfcommon.validate_graph_errors([
            {"id": "a", "type": "agent", "goal": "JSON:{}", "when": "out.a.ok"}])
        self.assertEqual([e["field"] for e in errors], ["when"])
        self.assertIn("ancestry", errors[0]["msg"])
        # a VALID ancestor-head predicate now validates clean
        self.assertEqual(wfcommon.validate_graph_errors([
            {"id": "a", "type": "agent", "goal": "JSON:{}"},
            {"id": "b", "type": "agent", "after": ["a"], "goal": "JSON:{}",
             "when": "out.a.ok == True", "on_skip": "prune"}]), [])

    def test_submit_rejects_ignored_when_before_run_directory_creation(self):
        import importlib.util
        spec = importlib.util.spec_from_file_location("engine_next_door", ROOT / "__init__.py")
        door = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(door)
        import wf_test_isolation as _iso71; _iso71.install(door)  # #71 r5: pin settings.runs_root alongside WF_RUNS_ROOT
        original = os.environ.get("HERMES_HOME")
        original_runs = os.environ.get("WF_RUNS_ROOT")
        os.environ["HERMES_HOME"] = str(self.home)
        os.environ["WF_RUNS_ROOT"] = str(Path(os.environ["HERMES_HOME"]) / "workflows")  # est-2ek.1.762 pin: HERMES_HOME alone is not a sandbox
        os.environ["WF_RUNS_ROOT"] = str(self.home / "workflows")  # #71 shelf pin
        try:
            # est-l2ey (issue #132): the door law under the new grammar — a MALFORMED
            # agent `when` is refused before write/spawn (a well-formed one is legal).
            res = door.act_run({"graph": {"name": "reject", "nodes": [
                {"id": "a", "type": "agent", "goal": "JSON:{}", "when": "garbage ="}]}})
        finally:
            if original is None:
                os.environ.pop("HERMES_HOME", None)
            else:
                os.environ["HERMES_HOME"] = original
                os.environ["WF_RUNS_ROOT"] = str(Path(os.environ["HERMES_HOME"]) / "workflows")  # est-2ek.1.762 pin: HERMES_HOME alone is not a sandbox
            if original_runs is None:
                os.environ.pop("WF_RUNS_ROOT", None)
            else:
                os.environ["WF_RUNS_ROOT"] = original_runs
        # est-l2ey (issue #132): a well-formed agent `when` is LEGAL now — the door
        # law this test pins is that a refusal at the door creates NO run dir; the
        # malformed expr ("garbage =") keeps the test on the refusal path.
        self.assertIn("when", res["error"])
        self.assertFalse((self.home / "workflows").exists())

    def test_lowercase_bool_literals_are_bounded_and_functional(self):
        for literal, expected in (("true", True), ("false", False),
                                  ("True", True), ("False", False)):
            expr = f"out.judge.clean == {literal}"
            self.assertIsNone(wfcommon.when_expr_ok(expr), expr)
            self.assertEqual(wfcommon.when_true({"when": expr}, {"judge": {"clean": True}}),
                             expected, expr)
        self.assertIsNotNone(wfcommon.when_expr_ok("out.judge.clean == maybe"))

    def test_approve_publish_example_each_answer_runs_one_arm(self):
        for tag, answer, live, dead in (
                ("publish", "publish", "publish", "rewrite"),
                ("rewrite", "rewrite", "rewrite", "publish"),
                ("scoped-publish", "publish: ship the note to prod", "publish", "rewrite"),
                ("scoped-rewrite", "rewrite: tighten line two", "rewrite", "publish")):
            with self.subTest(answer=answer):
                graph = self.example("approve-publish")
                self.assertEqual(wfcommon.validate_graph_errors(graph["nodes"]), [])
                for n in graph["nodes"]:
                    if n["type"] == "agent":
                        n["goal"] = 'JSON:{"result":"' + n["id"] + '"}'
                run = self.run_graph("approve-" + tag, graph)
                self.step(run, "WORKFLOW_HELD")
                self.release_via_door(run, "approve", answer)
                self.step(run, "WORKFLOW_DONE")
                statuses = self.states(run)
                self.assertEqual((statuses[live], statuses[dead]), ("done", "skipped"))
                self.assertFalse((run / "nodes" / (dead + ".0.json")).exists())
                self.assertFalse(list((run / "logs").glob(dead + ".a*.log")))
                state = wfcommon.run_state(run)
                self.assertEqual((state["status"], state["done"], state["total"]),
                                 ("done", len(graph["nodes"]), len(graph["nodes"])))

    def test_gated_publish_scoped_answer_selects_exactly_one_arm(self):
        for tag, answer, live, dead in (
                ("publish", "publish: copy staged.bin to release/", "publish", "rewrite"),
                ("rewrite", "rewrite: tighten line two", "rewrite", "publish")):
            with self.subTest(answer=answer):
                graph = self.example("gated-publish.workflow")
                answers = {
                    "draft": {"artifact": "note", "draft": "three lines"},
                    "publish": {"result": "published"},
                    "rewrite": {"result": "rewrite-requested", "handoff": "tighten"},
                }
                for n in graph["nodes"]:
                    if n["type"] == "agent":
                        n["goal"] = "JSON:" + json.dumps(answers.get(n["id"], {"ok": True}))
                self.assertEqual(wfcommon.validate_graph_errors(graph["nodes"]), [])
                run = self.run_graph("gated-" + tag, graph)
                self.step(run, "WORKFLOW_HELD")
                self.release_via_door(run, "approve", answer)
                self.step(run, "WORKFLOW_DONE")
                statuses = self.states(run)
                self.assertEqual((statuses[live], statuses[dead]), ("done", "skipped"))
                self.assertEqual((statuses[live + "_gate"], statuses[dead + "_gate"]),
                                 ("done", "skipped"))
                self.assertEqual(wfcommon.run_state(run)["status"], "done")

    def test_triage_route_scoped_gate_answer_is_structured_for_its_consumer(self):
        graph = self.example("triage-route.workflow")
        answers = {
            "intake": {"items": [], "count": 0},
            "classify": {"has_urgent": True, "routine": [], "urgent": [],
                         "ambiguous": [], "rule_citations": "test", "routine_empty": False},
            "handle-urgent": {"acted": []},
            "report": {"lane": "urgent", "seen": 0, "done": [],
                       "ambiguous_for_owner": []},
        }
        for n in graph["nodes"]:
            if n["type"] == "agent":
                n["goal"] = "JSON:" + json.dumps(answers.get(n["id"], {"ok": True}))
        self.assertEqual(wfcommon.validate_graph_errors(graph["nodes"]), [])
        run = self.run_graph("triage-scoped", graph)
        self.step(run, "WORKFLOW_HELD")
        raw = "act: refund pw-101 up to $50"
        self.release_via_door(run, "escalate", raw)
        self.step(run, "WORKFLOW_DONE")
        rec = json.loads((run / "gates" / "escalate.json").read_text())
        self.assertEqual((rec.get("answer"), rec.get("answer_detail"), rec.get("answer_raw")),
                         ("act", "refund pw-101 up to $50", raw))
        self.assertEqual(self.states(run)["handle-urgent"], "done")

    def test_branch_example_ship_hold_and_mixed_join(self):
        for verdict, live, dead in (("ship", "ship_it", "escalate"),
                                    ("hold", "escalate", "ship_it")):
            with self.subTest(verdict=verdict):
                graph = self.example("branch-on-verdict")
                self.assertEqual(wfcommon.validate_graph_errors(graph["nodes"]), [])
                for n in graph["nodes"]:
                    if n["type"] == "agent":
                        if n["id"] == "judge":
                            val = {"verdict": verdict, "why": "test"}
                        elif n["id"] == "ship_it":
                            val = {"arm": "go", "echo": "test"}
                        elif n["id"] == "join":
                            val = {"arms_seen": [live]}
                        else:
                            val = {"arm": "hold"}
                        n["goal"] = "JSON:" + json.dumps(val)
                run = self.run_graph("verdict-" + verdict, graph)
                self.step(run, "WORKFLOW_HELD" if verdict == "hold" else "WORKFLOW_DONE")
                if verdict == "hold":
                    self.release(run, "hold", "stop")
                    self.step(run, "WORKFLOW_DONE")
                states = self.states(run)
                self.assertEqual((states[live], states[dead], states["join"]),
                                 ("done", "skipped", "done"))
                self.assertEqual(wfcommon.run_state(run)["status"], "done")
                self.assertFalse(list((run / "logs").glob(dead + ".a*.log")))

    def test_amend_swaps_pruned_and_live_arms_without_stale_exit_suppression(self):
        graph = self.example("approve-publish")
        for n in graph["nodes"]:
            if n["type"] == "agent":
                n["goal"] = 'JSON:{"result":"' + n["id"] + '"}'
        run = self.run_graph("amended", graph)
        self.step(run, "WORKFLOW_HELD")
        self.release(run, "approve", "publish")
        self.step(run, "WORKFLOW_DONE")
        graph = copy.deepcopy(graph)
        graph["nodes"][0]["goal"] = 'JSON:{"result":"draft-amended"}'  # invalidate both arms
        (run / "graph.json").write_text(json.dumps(graph))
        self.step(run, "WORKFLOW_HELD")
        self.release(run, "approve", "rewrite")
        self.step(run, "WORKFLOW_DONE")
        self.assertEqual((self.states(run)["publish"], self.states(run)["rewrite"]),
                         ("skipped", "done"))
        self.assertEqual(wfcommon.run_state(run)["status"], "done")

    def test_ignored_graph_keys_are_rejected(self):
        base = {"id": "a", "type": "agent", "goal": "JSON:{}"}
        for node, field in ((dict(base, name="Friendly"), "name"),
                            ({**base, "fanout": {"items": ["x"], "goal": "JSON:{}",
                                                 "timeout": 2}}, "fanout.timeout"),
                            ({**base, "fanout": {"items": ["x"], "goal": "JSON:{}",
                                                 "max_turns": 2}}, "fanout.max_turns"),
                            ({"id": "g", "type": "gate", "question": "?", "name": "Friendly"}, "name")):
            with self.subTest(field=field):
                self.assertIn(field, [e["field"] for e in wfcommon.validate_graph_errors([node])])

    def test_unimplemented_schema_keyword_is_rejected(self):
        # #107 flipped the enum law: a well-formed enum (non-empty list of
        # non-empty strings on type:'string') is ADMITTED and ENFORCED at
        # harvest (tests/test_schema_enum_107.py). The unimplemented-keyword
        # refusal stays for everything the validator cannot enforce.
        ok_schema = {"type": "object", "properties": {"verdict": {"type": "string",
                                                                   "enum": ["ship", "hold"]}}}
        bad_schema = {"type": "object", "properties": {"verdict": {"type": "string",
                                                                    "patternProperties": {}}}}
        for field, schema, good in (("schema", ok_schema, True),
                                    ("fanout.schema", ok_schema, True),
                                    ("schema", bad_schema, False),
                                    ("fanout.schema", bad_schema, False)):
            node = {"id": "a", "type": "agent", "goal": "JSON:{}"}
            if field == "schema":
                node["schema"] = schema
            else:
                node["fanout"] = {"items": ["x"], "goal": "JSON:{}", "schema": schema}
            with self.subTest(field=field, good=good):
                errors = wfcommon.validate_graph_errors([node])
                kw = [e for e in errors if "unsupported schema keyword" in e["msg"]]
                if good:
                    self.assertEqual([], kw, errors)
                else:
                    self.assertTrue(any(e["field"] == field + ".properties.verdict.patternProperties"
                                        for e in kw), errors)

    def test_missing_upstream_input_fails_loud(self):
        graph = {"nodes": [{"id": "seed", "type": "agent", "goal": "JSON:{}"},
                            {"id": "consumer", "type": "agent", "after": ["seed"],
                             "inputs": ["seed.absent"], "goal": "JSON:{}"}]}
        run = self.run_graph("missing-input", graph)
        self.step(run, "WORKFLOW_FAILED")
        rec = json.loads((run / "nodes" / "consumer.json").read_text())
        self.assertEqual(rec["status"], "failed")
        self.assertIn("seed.absent not resolvable", rec["error"])
        self.assertFalse(list((run / "logs").glob("consumer.a*.log")))


if __name__ == "__main__":
    unittest.main(verbosity=2)
