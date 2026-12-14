#!/usr/bin/env python3
"""hwsep-tnz T05 acceptance: one admission pipeline and one refusal envelope.

Four probes, each the plan's acceptance sentence verbatim:
  1. a graph with include:[{as:'q', use:'general/does-not-exist'}] answers from
     validate with the rows run returns (and save/amend agree);
  2. a legal composite using after:['q__q'] validates, and validate's route echo
     is the launch door's;
  3. workflow{action:'status', runid:'x'} answers an unknown-parameter row;
  4. a gate announced with options ['publish','hold'] refuses 'publishh' naming
     the nearest option, while the shipped `act: <scope>` and free-text gates
     keep their contracts.

Run standalone: PYTHONPATH=tests python3 -m unittest tests.test_door_pipeline_parity -v
"""
import copy
import importlib.util
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(os.environ.get("TNZ_SOURCE") or Path(__file__).resolve().parents[1]).resolve()
sys.path.insert(0, str(ROOT / "tests"))
# est-sy342.133 FU-5: a door launch is a FRESH top-level family. A gateway-served
# shell's HERMES_SESSION_ID (or a child shell's WF_RUN_ID/WF_RUN_DEPTH) would make
# the door's depth gate join the TEST's own run and fail closed; the suite strips
# the family per case, so a solo run must strip it here too (#945 B1).
import wf_caller_scrub as _caller_scrub  # noqa: E402  # caller-scrub: est-sy342.133 FU-5 shared helper
_caller_scrub.scrub_caller_identity()


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class Parity(unittest.TestCase):
    def setUp(self):
        tmp = self.enterContext(tempfile.TemporaryDirectory(prefix="tnz-parity-"))
        self.root = Path(tmp) / "workflows"
        self.enterContext(patch.dict(os.environ, {"HOME": tmp, "HERMES_HOME": tmp,
                                                 "WF_RUNS_ROOT": str(self.root),
                                                 "HERMES_WF_HERMES_BIN": "offline"}))
        self.door = load("tnz_parity_door", ROOT / "__init__.py")
        load("tnz_parity_isolation", ROOT / "tests/wf_test_isolation.py").install(self.door)
        self.enterContext(patch.object(self.door, "_seat_model_cfg", return_value={
            "default": "seat-default", "aliases": {}}))
        self.enterContext(patch.object(self.door, "_spawn_runner", side_effect=AssertionError("spawn")))
        self.enterContext(patch.object(self.door, "_resume_after_action", return_value="noop"))
        self.enterContext(patch.object(self.door, "_route_liveness_ping", return_value=[]))
        self.enterContext(patch.object(self.door, "_quota_refusal", return_value=None))

    def run_dir(self):
        r = self.root / "20260101-010101-tnz-parity"
        (r / "nodes").mkdir(parents=True)
        (r / "graph.json").write_text(json.dumps({"name": "parity", "nodes": [
            {"id": "a", "type": "agent", "goal": "fixture"}]}))
        (r / "run.json").write_text(json.dumps({"name": "parity", "hermes_bin": "offline"}))
        return r

    def test_probe1_missing_include_answers_the_run_rows_on_every_verb(self):
        r = self.run_dir()
        g = {"nodes": [{"id": "a", "type": "agent", "goal": "fixture"}],
             "include": [{"as": "q", "use": "general/does-not-exist"}]}
        validate = self.door.act_validate({"graph": copy.deepcopy(g)})
        self.assertFalse(validate["ok"], validate)
        rows = validate["errors"]
        self.assertEqual(rows[0]["node"], "include:q")
        self.assertIn("does-not-exist", rows[0]["msg"])
        self.assertIn("example", rows[0])
        run = self.door.act_run({"graph": copy.deepcopy(g), "dry_run": True})
        save = self.door.act_save({"graph": copy.deepcopy(g), "name": "tnz-parity-bad"})
        amend = self.door.act_amend({"run_id": r.name, "graph": copy.deepcopy(g), "dry_run": True})
        for name, out in (("run", run), ("save", save), ("amend", amend)):
            self.assertEqual(out["errors"], rows, name)
        self.assertFalse(self.door.library_root().exists())
        self.assertFalse((r / "amends.jsonl").exists())

    def test_probe2_legal_composite_after_alias_edge_validates(self):
        lib = self.door.library_root()
        lib.mkdir(parents=True)
        (lib / "tnz-qq.json").write_text(json.dumps({"nodes": [
            {"id": "q", "type": "agent", "goal": "included"}]}))
        g = {"nodes": [{"id": "a", "type": "agent", "goal": "parent", "after": ["q__q"]}],
             "include": [{"as": "q", "use": "tnz-qq"}]}
        validate = self.door.act_validate({"graph": copy.deepcopy(g)})
        self.assertTrue(validate["ok"], validate)
        launch = self.door.act_run({"graph": copy.deepcopy(g), "dry_run": True})
        self.assertTrue(launch["ok"], launch)
        self.assertEqual(validate["resolved_routes"], launch["routes"])

    def test_probe3_unknown_parameter_answers_a_row(self):
        out = json.loads(self.door.handle({"action": "status", "runid": "x"}))
        self.assertFalse(out.get("ok"), out)
        self.assertIn("runid", out["error"])
        self.assertIn("run_id", out["error"])            # the accepted spelling
        self.assertEqual([(row["node"], row["field"]) for row in out["errors"]],
                         [(None, "runid")])
        self.assertIn("example", out["errors"][0])
        # The published schema closes the object it used to leave open.
        self.assertIs(self.door.WORKFLOW_PARAMS.get("additionalProperties"), False)
        # A wrong-action key is refused by name, never silently dropped.
        out = json.loads(self.door.handle({"action": "validate", "timeout": 5,
                                           "graph": {"nodes": [
                                               {"id": "a", "type": "echo", "output": "x"}]}}))
        self.assertIn("timeout", out["error"])
        self.assertEqual(out["errors"][0]["field"], "timeout")

    def test_probe4_closed_choice_refuses_a_typo_and_keeps_legacy_contracts(self):
        r = self.run_dir()
        gate = {"id": "g", "type": "gate", "question": "Publish?", "options": ["publish", "hold"]}
        (r / "graph.json").write_text(json.dumps({"name": "parity", "nodes": [gate]}))
        typo = self.door.act_release({"run_id": r.name, "gate_id": "g", "answer": "publishh"})
        self.assertFalse(typo.get("ok"), typo)
        self.assertIn("did you mean", typo["error"])
        self.assertIn("'publish'", typo["error"])
        self.assertFalse((r / "gates" / "g.json").exists())
        ok = self.door.act_release({"run_id": r.name, "gate_id": "g", "answer": "publish"})
        self.assertTrue(ok.get("ok"), ok)

        triage = json.loads((ROOT / "examples/build/triage-route.workflow.json").read_text())
        r2 = self.root / "20260101-010102-tnz-scope"
        (r2 / "nodes").mkdir(parents=True)
        (r2 / "graph.json").write_text(json.dumps(triage))
        (r2 / "run.json").write_text(json.dumps({"name": "triage", "hermes_bin": "offline"}))
        scoped = self.door.act_release({"run_id": r2.name, "gate_id": "escalate",
                                        "answer": "act: refund pw-101 up to $50"})
        self.assertTrue(scoped.get("ok"), scoped)

        free = self.root / "20260101-010103-tnz-free"
        (free / "nodes").mkdir(parents=True)
        (free / "graph.json").write_text(json.dumps({"name": "free", "nodes": [
            {"id": "g", "type": "gate", "question": "Why?"}]}))
        (free / "run.json").write_text(json.dumps({"name": "free", "hermes_bin": "offline"}))
        text = "  Keep the exact answer.\nNext line."
        out = self.door.act_release({"run_id": free.name, "gate_id": "g", "answer": text})
        self.assertTrue(out.get("ok"), out)
        self.assertEqual(json.loads((free / "gates" / "g.json").read_text())["answer"], text)


if __name__ == "__main__":
    unittest.main(verbosity=2)
