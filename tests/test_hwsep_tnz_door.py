#!/usr/bin/env python3
"""Focused door regressions for hwsep-tnz (T05): one admission pipeline, one
refusal envelope, typed route. Offline: no live config, pings or spawns.
The `example`/`json` fixture below is the file the parity suite and the T05
receipt share; TNZ_SOURCE points the same tests at a pinned base tree so the
RED witnesses are reproducible without touching this tree's bytes.
"""
import ast
import copy
import fcntl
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


class DoorFixture(unittest.TestCase):
    def setUp(self):
        tmp = self.enterContext(tempfile.TemporaryDirectory(prefix="tnz-door-"))
        self.root = Path(tmp) / "workflows"
        # HERMES_SESSION_ID pinned empty so the orphan watcher is deliberately
        # absent: an ambient host session id would make status_info observe a
        # foreign session and revoke (orphan_watch.status_info:401).
        self.enterContext(patch.dict(os.environ, {"HOME": tmp, "HERMES_HOME": tmp,
                                                 "WF_RUNS_ROOT": str(self.root),
                                                 "HERMES_SESSION_ID": "",
                                                 "HERMES_WF_HERMES_BIN": "offline"}))
        self.door = load("tnz_door", ROOT / "__init__.py")
        load("tnz_isolation", ROOT / "tests/wf_test_isolation.py").install(self.door)
        self.enterContext(patch.object(self.door, "_seat_model_cfg", return_value={
            "default": "seat-default", "aliases": {}}))
        self.enterContext(patch.object(self.door, "_spawn_runner", side_effect=AssertionError("spawn")))
        self.resume = self.enterContext(patch.object(self.door, "_resume_after_action", return_value="noop"))
        self.ping = self.enterContext(patch.object(self.door, "_route_liveness_ping", return_value=[]))
        self.enterContext(patch.object(self.door, "_quota_refusal", return_value=None))

    def run_fixture(self, node):
        r = self.root / "20260101-010101-tnz-test"
        (r / "nodes").mkdir(parents=True)
        (r / "graph.json").write_text(json.dumps({"name": "before", "nodes": [node]}))
        (r / "run.json").write_text(json.dumps({"name": "before", "hermes_bin": "offline"}))
        return r


class DoorTests(DoorFixture):
    # ---- w1-06: one verb table; w1-07: one line of help per verb -------------
    def test_w1_06_schema_verbs_derive_from_the_action_table(self):
        action = self.door.WORKFLOW_PARAMS["properties"]["action"]
        self.assertEqual(action["enum"], list(self.door.ACTION_ARG_KEYS))
        self.assertEqual(list(self.door.ACTIONS), list(self.door.ACTION_ARG_KEYS))
        # Structural witness: no second enumeration of the verbs in the source.
        self.assertFalse('"enum": ["run", "start",' in (ROOT / "__init__.py").read_text(),
                         "schema independently enumerates the dispatch verbs")
        # every row is advertised: the help line and the key row cannot drift
        self.assertEqual(set(self.door._ACTION_HELP), set(self.door.ACTION_ARG_KEYS))

    def test_w1_07_action_help_is_one_line_per_verb(self):
        action = self.door.WORKFLOW_PARAMS["properties"]["action"]
        self.assertLessEqual(len(action["description"]), 950)
        self.assertEqual([s.split("=", 1)[0] for s in action["description"].split("; ")],
                         action["enum"])

    # ---- w2-09: includes are the same door on all four graph verbs -----------
    def test_w2_09_missing_include_refuses_with_the_run_rows(self):
        node = {"id": "a", "type": "agent", "goal": "fixture"}
        r = self.run_fixture(node)
        prior = (r / "graph.json").read_bytes()
        g = {"nodes": [node], "include": [{"as": "q", "use": "tnz-does-not-exist"}]}
        validate = self.door.act_validate({"graph": copy.deepcopy(g)})
        self.assertFalse(validate["ok"], validate)
        self.assertEqual(validate["errors"][0]["node"], "include:q")
        for verb, act, args in (
            ("run", self.door.act_run, {"dry_run": True}),
            ("save", self.door.act_save, {"name": "tnz-bad"}),
            ("amend", self.door.act_amend, {"run_id": r.name, "dry_run": True}),
        ):
            with self.subTest(verb=verb):
                self.assertEqual(act(dict(args, graph=copy.deepcopy(g)))["errors"], validate["errors"])
        self.ping.assert_not_called()
        self.assertFalse(self.door.library_root().exists())
        self.assertEqual((r / "graph.json").read_bytes(), prior)
        self.assertFalse((r / "amends.jsonl").exists())

    def test_w2_09_validate_expands_includes_before_edges_and_knobs(self):
        lib = self.door.library_root()
        lib.mkdir(parents=True)
        (lib / "tnz-q.json").write_text(json.dumps({"nodes": [
            {"id": "q", "type": "agent", "goal": "included"}]}))
        g = {"nodes": [{"id": "a", "type": "agent", "goal": "parent", "after": ["q__q"]}],
             "include": [{"as": "q", "use": "tnz-q"}]}
        validate = self.door.act_validate({"graph": copy.deepcopy(g)})
        self.ping.assert_not_called()
        self.assertTrue(validate["ok"], validate)
        preview = self.door.act_run({"graph": copy.deepcopy(g), "dry_run": True})
        self.assertTrue(preview["ok"], preview)
        self.assertEqual(validate["resolved_routes"], preview["routes"])
        self.ping.assert_called_once()
        g["concurrency"] = False
        validate = self.door.act_validate({"graph": copy.deepcopy(g)})
        preview = self.door.act_run({"graph": copy.deepcopy(g), "dry_run": True})
        self.assertEqual(validate["errors"], preview["errors"])
        self.assertEqual({e["field"] for e in validate["errors"]}, {"concurrency"})
        self.assertEqual(list(self.root.iterdir()), [lib])  # no run/lane writes

    def test_w2_09_one_admission_pipeline_owner(self):
        tree = ast.parse((ROOT / "__init__.py").read_text())
        owners, callers = [], {}
        for f in tree.body:
            if not isinstance(f, ast.FunctionDef):
                continue
            calls = {c.func.id for c in ast.walk(f)
                     if isinstance(c, ast.Call) and isinstance(c.func, ast.Name)}
            if {"_expand_includes_at_door", "_validation_error"} <= calls:
                owners.append(f.name)
            if "_admission" in calls:
                callers[f.name] = calls
        self.assertEqual(owners, ["_admission"], owners)
        for verb in ("act_validate", "act_run", "act_amend", "act_save"):
            self.assertIn(verb, callers, f"{verb} bypasses the shared admission pipeline")

    # ---- w2-08: one refusal envelope, rows from the resolver -----------------
    def test_w2_08_model_refusal_rows_reach_validate_run_amend(self):
        old = {"id": "a", "type": "agent", "goal": "fixture"}
        r = self.run_fixture(old)
        g = {"nodes": [dict(old, model="tnz-unknown-model")]}
        out = {
            "validate": self.door.act_validate({"graph": copy.deepcopy(g)}),
            "run": self.door.act_run({"graph": copy.deepcopy(g), "dry_run": True}),
            "amend": self.door.act_amend({"run_id": r.name, "graph": copy.deepcopy(g), "dry_run": True}),
        }
        for verb, res in out.items():
            with self.subTest(verb=verb):
                self.assertIn("tnz-unknown-model", res["error"])
                self.assertTrue(res.get("errors"), res)
                self.assertEqual([(x["node"], x["field"]) for x in res["errors"]], [("a", "model")])
                self.assertIn("example", res["errors"][0])
        self.ping.assert_not_called()
        self.assertFalse((r / "amends.jsonl").exists())

    def test_w2_08_start_usage_also_has_rows(self):
        out = self.door.act_start({})
        self.assertTrue(out.get("error") and out.get("usage") and out.get("example"), out)
        self.assertTrue(out.get("errors"), out)
        for row in out["errors"]:
            self.assertTrue({"node", "field", "msg", "example"} <= row.keys(), row)

    # ---- w2-13: a closed choice refuses a non-member, naming the nearest -----
    def test_w2_13_closed_choice_typo_is_refused_naming_the_option(self):
        r = self.run_fixture({"id": "g", "type": "gate", "question": "Publish?",
                              "options": ["publish", "hold"]})
        out = self.door.act_release({"run_id": r.name, "gate_id": "g", "answer": "publishh"})
        self.assertFalse(out.get("ok"), out)
        self.assertIn("publish", out["error"])
        self.assertFalse((r / "gates" / "g.json").exists())
        self.resume.assert_not_called()

    def test_w2_13_legacy_listed_gate_can_request_an_answer_with_scope(self):
        # Shipped triage-route requires `act: <scope>`; bare `act` is not approval.
        graph = json.loads((ROOT / "examples/build/triage-route.workflow.json").read_text())
        r = self.run_fixture(graph["nodes"][0])
        (r / "graph.json").write_text(json.dumps(graph))
        answer = "act: notify the triage owner about item 1"
        out = self.door.act_release({"run_id": r.name, "gate_id": "escalate", "answer": answer})
        self.assertTrue(out["ok"], out)
        rec = json.loads((r / "gates" / "escalate.json").read_text())
        self.assertEqual(rec["answer"], "act")
        self.assertEqual(rec["answer_detail"], "notify the triage owner about item 1")
        self.assertEqual(rec["answer_raw"], answer)

    def test_w2_05_scoped_answer_splits_option_from_payload_and_branches(self):
        r = self.run_fixture({"id": "approve", "type": "gate", "question": "Publish?",
                              "options": ["publish", "rewrite"]})
        raw = "publish: copy staged.bin to release/"
        out = self.door.act_release({"run_id": r.name, "gate_id": "approve", "answer": raw})
        self.assertTrue(out.get("ok"), out)
        rec = json.loads((r / "gates" / "approve.json").read_text())
        self.assertEqual((rec["answer"], rec["answer_detail"], rec["answer_raw"]),
                         ("publish", "copy staged.bin to release/", raw))
        when = self.door._common.when_true
        self.assertTrue(when({"when": "out.approve.answer == 'publish'"}, {"approve": rec}))
        self.assertFalse(when({"when": "out.approve.answer == 'rewrite'"}, {"approve": rec}))
        again = self.door.act_release({"run_id": r.name, "gate_id": "approve", "answer": raw})
        self.assertTrue(again.get("ok") and again.get("already_answered"), again)

    def test_w2_13_optionless_gate_keeps_free_text(self):
        r = self.run_fixture({"id": "g", "type": "gate", "question": "Why?"})
        answer = "  Keep the exact answer.\nNext line."
        out = self.door.act_release({"run_id": r.name, "gate_id": "g", "answer": answer})
        self.assertTrue(out["ok"], out)
        rec = json.loads((r / "gates" / "g.json").read_text())
        self.assertEqual(rec["answer"], answer)
        self.assertNotIn("answer_detail", rec)
        self.assertNotIn("answer_raw", rec)

    def test_w2_13_exact_option_and_ship_shape_still_release(self):
        r = self.run_fixture({"id": "g", "type": "gate", "question": "Ship?",
                              "options": ["override: ship anyway", "stop"]})
        out = self.door.act_release({"run_id": r.name, "gate_id": "g",
                                     "answer": "override: ship anyway"})
        self.assertTrue(out["ok"], out)

    def test_w2_13_preexisting_off_list_answer_is_still_one_shot(self):
        gate = {"id": "g", "type": "gate", "question": "Publish?", "options": ["publish", "hold"]}
        r = self.run_fixture(gate)
        p = r / "gates" / "g.json"
        p.parent.mkdir()
        p.write_text(json.dumps({"answer": "publishh", "_def": self.door.efp({"g": gate}, gate),
                                 "fp_rule_version": self.door._common.FP_RULE_VERSION}))
        before = p.read_bytes()
        out = self.door.act_release({"run_id": r.name, "gate_id": "g", "answer": "publish"})
        self.assertIn("already answered", out["error"])
        self.assertEqual(p.read_bytes(), before)
        self.resume.assert_not_called()

    # ---- w2-14: one typed route; a provider is not proof of a model ----------
    def test_w2_14_offline_route_has_named_refusal_for_bad_explicit_provider(self):
        g = {"nodes": [{"id": "a", "type": "agent", "goal": "fixture",
                        "model": "tnz-typo", "provider": "tnz-unknown"}]}
        with patch.object(self.door, "_configured_provider_ids", return_value={"tnz-provider"}), \
             patch.object(self.door, "_credentialed_provider_catalog", return_value=(
                 {"tnz-provider"}, set(), {"source": "fixture", "as_of": "fixture"})):
            offline = self.door.act_validate({"graph": copy.deepcopy(g)})
            launch = self.door.act_run({"graph": copy.deepcopy(g), "dry_run": True})
        self.assertIn("provider_unrouted", launch["error"])
        self.assertFalse(offline["ok"], offline)
        self.assertIn("provider", {row["field"] for row in offline["errors"]})
        self.ping.assert_not_called()

    def test_w2_14_author_tier_is_not_a_route_receipt(self):
        g = {"nodes": [{"id": "a", "type": "agent", "goal": "fixture",
                        "model": "seat-default", "tier": "tnz-authored-stamp"}]}
        out = self.door.act_validate({"graph": g})
        self.assertFalse(out["ok"], out)
        self.assertIn("tier", {row["field"] for row in out["errors"]})

    def test_w2_14_known_provider_literal_still_admits(self):
        # A literal id under a provider the seat routes stays admissible (opaque
        # literal law) — the tightening bites only an UNROUTED claim.
        g = {"nodes": [{"id": "a", "type": "agent", "goal": "fixture",
                        "model": "tnz-literal-model", "provider": "tnz-provider"}]}
        with patch.object(self.door, "_configured_provider_ids", return_value={"tnz-provider"}):
            out = self.door.act_validate({"graph": copy.deepcopy(g)})
        self.assertTrue(out["ok"], out)

    def test_w2_14_shipped_authored_tier_still_validates(self):
        graph = json.loads((ROOT / "examples/basics/branch-on-verdict.json").read_text())
        self.assertTrue(any(n.get("tier") == "worker" for n in graph["nodes"]))
        out = self.door.act_validate({"graph": graph})
        self.assertTrue(out["ok"], out)
        self.ping.assert_not_called()

    # ---- w2-34: door metadata RMW under the door lock ------------------------
    def test_w2_34_amend_serializes_metadata_read_and_replace_with_graph(self):
        r = self.run_fixture({"id": "a", "type": "echo", "output": "value"})
        meta, lock = r / "run.json", r / "graph.lock"
        baked = {"concurrency": 4, "item_concurrency": 8, "retry": {"mode": "wall"}}
        meta.write_text(json.dumps(dict(json.loads(meta.read_text()), **baked)))
        jload, replace = self.door.jload, os.replace
        reads, writes = [], []

        def lock_held():
            with lock.open("a+b") as f:
                try:
                    fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
                except BlockingIOError:
                    return True
                return False

        def read(path, *args, **kwargs):
            if path == meta:
                reads.append(lock_held())
            return jload(path, *args, **kwargs)

        def write(src, dst):
            if dst == meta:
                writes.append((reads[-1], lock_held()))
            return replace(src, dst)

        g = json.loads((r / "graph.json").read_text())
        with patch.object(self.door, "jload", read), patch.object(os, "replace", write):
            out = self.door.act_amend({"run_id": r.name, "graph": dict(g, name="after")})
        self.assertEqual(out.get("name", json.loads(meta.read_text())["name"]), "after", out)
        self.assertEqual(writes, [(True, True)])
        after = json.loads(meta.read_text())
        self.assertEqual(after["name"], "after")
        self.assertEqual({k: after[k] for k in baked}, baked)
        self.assertEqual(out["knobs_frozen"], baked)

    def held_fixture(self):
        r = self.run_fixture({"id": "g", "type": "gate", "question": "Publish?"})
        (r / "run.json").write_text(json.dumps({"name": "before", "owner": {"session_id": "tnz-test-owner"}}))
        events = [dict(event="run.started", ts="2026-01-01T01:01:00Z"),
                  dict(event="gate.held", node="g", ts="2026-01-01T01:01:01Z", question="Publish?")]
        (r / "events.jsonl").write_text("".join(json.dumps(e) + "\n" for e in events))
        st = self.door.act_status({"run_id": r.name})
        self.assertEqual(st.get("status"), "held", st)
        return r

    def test_w2_34_finalize_marks_held_run_even_during_graph_lock(self):
        r = self.held_fixture()
        ow = self.door._orphan_watch
        meta = r / "run.json"
        before = meta.read_bytes()
        with self.door._graph_lock(r):
            ow.on_session_finalize(session_id="tnz-test-owner")
        self.assertEqual([(row["run_id"], row["gate_id"]) for row in ow.unrevoked()], [(r.name, "g")])
        self.assertEqual(meta.read_bytes(), before)
        st = self.door.act_status({"run_id": r.name})
        self.assertTrue(st.get("orphan_held"), st)
        self.assertTrue((r / "orphan_at").is_file())
        self.assertEqual(json.loads((r / "orphan_at").read_text())["gate_id"], "g")

    def test_w2_34_late_hook_cannot_resurrect_revoked_status(self):
        r = self.held_fixture()
        ow = self.door._orphan_watch
        real_stamp = ow._stamp

        def finish_after_revoke(run, at, gate_id=None):
            if at is not None:
                self.assertEqual(ow.revoke_run(r.name, "reattach"), 1)
            return real_stamp(run, at, gate_id)

        with patch.object(ow, "_stamp", finish_after_revoke):
            ow.on_session_finalize(session_id="tnz-test-owner")
        self.assertEqual(ow.unrevoked(), [])
        st = self.door.act_status({"run_id": r.name})
        self.assertEqual(st.get("status"), "held", st)
        self.assertFalse(st.get("orphan_held"), st)

    def test_w2_34_marker_for_another_gate_is_not_this_hold(self):
        r = self.held_fixture()
        (r / "orphan_at").write_text(json.dumps({"ts": "2026-01-01T01:01:02Z", "gate_id": "other"}))
        st = self.door.act_status({"run_id": r.name})
        self.assertFalse(st.get("orphan_held"), st)


if __name__ == "__main__":
    unittest.main(verbosity=2)
