#!/usr/bin/env python3
"""est-kd6xb (2.9.2): exec-node approval at the door (maintainer point 2).

Every exec node in an effective graph is approved BEFORE anything is written:
the door asks stock Hermes' human approval gate once per distinct command
identity (argv + cwd + env variable names + stdin) and stores one row per node
id under <run>/approvals.json; a refusal, an unanswerable context, or an
unavailable gate fails closed with error_type exec_approval_required and a
message naming the command and how to allow it. Nothing is written or spawned
on refusal.

Pinned here (door side; the runner side is tests/test_exec_approval_runner.py,
the real core contract is tests/test_exec_approval_core_contract.py):
  A. descriptor/hash/env purity + the `env` node key grammar (a NESTED floor
     row, never a top-level GRAPH_KEY_MIN_VERSION row);
  B. approve -> one prompt, exact rule_key/reason, rows land in approvals.json
     (env NAMES only, never values), run dir created;
  C. refused / nobody-can-answer / unavailable / raising / malformed answers
     all fail closed: typed refusal naming command + how to allow, no write;
  D. dry_run asks nobody and writes nothing; non-exec graphs never prompt;
  E. same argv in two nodes -> one prompt, two rows;
  F. include expands before approval (alias__id rows, concrete argv); `from`
     shelf launch is covered too; run_context cannot alter exec argv;
  G. dispatch N items -> one prompt total, N run dirs each with rows (and one
     prompt total on denial, zero run dirs);
  H. amend delta: unchanged -> no prompt; changed argv -> new hash asked;
     denied amend leaves graph.json + approvals.json byte-identical; approved
     amend adds the row; a new node sharing an approved argv reuses it.
"""
import hashlib
import importlib.util
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))
import wfcommon  # noqa: E402
from wf_caller_scrub import scrub_caller_identity  # noqa: E402

scrub_caller_identity()
import wf_test_isolation as _iso  # noqa: E402

_spec = importlib.util.spec_from_file_location("wf_door_exec_approval_ea", ROOT / "__init__.py")
door = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(door)
_iso.install(door)
REAL_GATE_CALLABLE = door._approval_gate_callable

PY = ["/usr/bin/python3", "-c"]
DECL_VAR = "WF_DOOR_DECLARED_CANARY"
DECL_VALUE = "door-canary-value-7f3a"


def exec_node(nid="x", code="print('ok')", **kw):
    n = {"id": nid, "type": "exec", "argv": PY + [code]}
    n.update(kw)
    return n


def graph(nodes, name="exec-approval"):
    return {"name": name, "nodes": nodes}


def desc_hash(node):
    d = wfcommon.exec_approval_descriptor(node)
    return d, wfcommon.exec_approval_hash(d)


class ExecApprovalBase(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(prefix="wf-exec-approval-")
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)
        self.runs = self.root / "runs"
        env_patch = patch.dict(os.environ, {
            "WF_RUNS_ROOT": str(self.runs),
            "HERMES_HOME": str(self.root / "home"),
            DECL_VAR: DECL_VALUE,
        })
        env_patch.start()
        self.addCleanup(env_patch.stop)
        scrub_caller_identity()
        self.spawns = []
        self.respawns = []
        for target, attr, fn in (
                (door, "_spawn_runner", lambda r: self.spawns.append(r)),
                (door, "_respawn_runner", lambda r: self.respawns.append(r)),
                (door, "_route_liveness_ping", lambda routes: [])):
            p = patch.object(target, attr, side_effect=fn)
            p.start()
            self.addCleanup(p.stop)
        self.gate_calls = []
        self.gate_answer = {"approved": True}
        self._gate_patch = patch.object(door, "_approval_gate_callable",
                                        side_effect=self._gate_callable)
        self._gate_patch.start()
        self.addCleanup(self._gate_patch.stop)

    def _gate_callable(self):
        def fn(tool_name, reason, *, rule_key="", approval_callback=None):
            self.gate_calls.append({"tool_name": tool_name, "reason": reason,
                                    "rule_key": rule_key})
            ans = self.gate_answer
            if callable(ans):
                return ans(tool_name, reason, rule_key)
            return dict(ans)
        return fn, None

    def run_dirs(self):
        return sorted(p for p in self.runs.iterdir() if p.is_dir()) \
            if self.runs.exists() else []


class TestDescriptorAndGrammar(ExecApprovalBase):
    def test_fixed_env_and_descriptor_purity(self):
        self.assertEqual(wfcommon.EXEC_ENV_FIXED,
                         ("PATH", "HOME", "TMPDIR", "LANG", "LC_ALL", "TZ",
                          "HERMES_HOME", "HERMES_WF_RUN_DIR", "HERMES_WF_RUN_ID"))
        n = exec_node(env=["B_NAME", "A_NAME"], cwd="sub", stdin="hello")
        names = wfcommon.exec_approval_env_names(n)
        self.assertEqual(names, sorted(set(wfcommon.EXEC_ENV_FIXED) | {"A_NAME", "B_NAME"}))
        d = wfcommon.exec_approval_descriptor(n)
        self.assertEqual(d["kind"], "exec")
        self.assertEqual(d["argv"], n["argv"])
        self.assertEqual(d["cwd"], "sub")
        self.assertEqual(d["env"], names)
        self.assertEqual(d["stdin_sha256"], hashlib.sha256(b"hello").hexdigest())
        h = wfcommon.exec_approval_hash(d)
        # node id is not hashed; ordering of dict keys does not change the hash
        d2 = {k: d[k] for k in reversed(list(d))}
        self.assertEqual(wfcommon.exec_approval_hash(d2), h)
        same_other_id = dict(n, id="other")
        self.assertEqual(desc_hash(same_other_id)[1], h)
        # every bound element moves the hash
        for changed in (exec_node(env=["B_NAME", "A_NAME"], cwd="sub", stdin="hello", argv=PY + ["print('no')"]),
                        exec_node(env=["B_NAME", "A_NAME"], cwd="other", stdin="hello"),
                        exec_node(env=["B_NAME"], cwd="sub", stdin="hello"),
                        exec_node(env=["B_NAME", "A_NAME"], cwd="sub", stdin="hello2")):
            self.assertNotEqual(desc_hash(changed)[1], h, changed)
        self.assertEqual(wfcommon.exec_approval_descriptor(exec_node())["stdin_sha256"], "")

    def test_env_key_grammar_and_nested_floor(self):
        ok = exec_node(env=["A_NAME", "_B2"])
        self.assertEqual(wfcommon.validate_graph_errors([ok]), [])
        for bad_env in ([], ["1BAD"], ["A-B"], ["DUP", "DUP"], ["X"] * 17, "PATH", [1]):
            self.assertTrue(wfcommon.validate_graph_errors([exec_node(env=bad_env)]),
                            f"env={bad_env!r} should be refused")
        self.assertEqual(wfcommon.NESTED_GRAMMAR_MIN_VERSION.get("exec.env"), "2.9.2")
        self.assertNotIn("env", wfcommon.GRAPH_KEY_MIN_VERSION)
        top = wfcommon.structural_graph_errors({"name": "x", "nodes": [], "env": ["A"]})
        self.assertTrue(any("unknown graph key" in e.get("msg", "") and e.get("field") == "env"
                            for e in top), top)

    def test_child_env_is_exact_fixed_plus_declared(self):
        base = {"PATH": "/bin", "HOME": "/h", "TMPDIR": "/t", "LC_ALL": "C",
                "DECL": "v1", "LEAK_SECRET_ENV": "must-not-reach"}
        n = exec_node(env=["DECL"])
        out = wfcommon.exec_child_env(n, "/tmp/run-abc", base)
        self.assertEqual(sorted(out), sorted(["PATH", "HOME", "TMPDIR", "LC_ALL",
                                              "DECL", "HERMES_WF_RUN_DIR", "HERMES_WF_RUN_ID"]))
        self.assertNotIn("LEAK_SECRET_ENV", out)
        self.assertEqual(out["DECL"], "v1")
        self.assertEqual(out["HERMES_WF_RUN_DIR"], "/tmp/run-abc")
        self.assertEqual(out["HERMES_WF_RUN_ID"], "run-abc")
        with self.assertRaises(ValueError) as cm:
            wfcommon.exec_child_env(exec_node(env=["ABSENT_VAR"]), "/tmp/r", base)
        self.assertIn("ABSENT_VAR", str(cm.exception))


class TestDoorApproveAndRefuse(ExecApprovalBase):
    def test_approve_records_rows_and_never_shows_values(self):
        n = exec_node(env=[DECL_VAR], stdin="abc")
        g = graph([n])
        out = door.act_run({"graph": g})
        self.assertTrue(out.get("run_id"), out)
        self.assertEqual(len(self.spawns), 1)
        self.assertEqual(len(self.gate_calls), 1)
        call = self.gate_calls[0]
        d, h = desc_hash(n)
        self.assertEqual(call["tool_name"], "workflow")
        self.assertEqual(call["rule_key"], f"exec_node:{h}")
        reason = call["reason"]
        self.assertIn("exec node 'x'", reason)
        self.assertIn("exec-approval", reason)
        self.assertIn("/usr/bin/python3", reason)
        self.assertIn(DECL_VAR, reason)
        self.assertIn("cwd=.", reason)
        self.assertIn("stdin=3 bytes", reason)
        self.assertIn(f"(approval {h[:12]})", reason)
        self.assertNotIn(DECL_VALUE, reason)
        run = self.runs / out["run_id"]
        rows = wfcommon.approvals_read(run)
        self.assertEqual(len(rows), 1)
        row = rows[0]
        self.assertEqual(row["node_id"], "x")
        self.assertEqual(row["hash"], h)
        self.assertEqual(row["argv"], d["argv"])
        self.assertEqual(row["cwd"], "")
        self.assertEqual(row["env"], d["env"])
        self.assertEqual(row["stdin_sha256"], d["stdin_sha256"])
        self.assertEqual(row["decision"], "approved")
        self.assertEqual(row["rule_key"], f"exec_node:{h}")
        self.assertTrue(row.get("approved_at"))
        self.assertNotIn(DECL_VALUE, wfcommon.approvals_file(run).read_text())
        self.assertNotIn(DECL_VALUE, (run / "graph.json").read_text())
        self.assertTrue((run / "graph.json").is_file())

    def test_refused_denied_writes_nothing(self):
        self.gate_answer = {"approved": False, "message": "denied by user"}
        n = exec_node()
        out = door.act_run({"graph": graph([n]), "lane_key": "L/deny"})
        d, h = desc_hash(n)
        self.assertEqual(out.get("error_type"), "exec_approval_required", out)
        self.assertEqual(out.get("node"), "x")
        self.assertEqual(out.get("argv_hash"), h)
        err = out.get("error", "")
        self.assertIn("denied by user", err)
        self.assertIn("print", err)                    # names the command
        self.assertIn("approve", err.lower())          # how to allow it
        self.assertIn("nothing was written", err)
        self.assertEqual(self.run_dirs(), [])
        self.assertEqual(self.spawns, [])
        lanes = self.runs / "lanes"
        self.assertFalse(lanes.exists() and any(lanes.iterdir()))

    def test_nobody_can_answer_fails_closed(self):
        self.gate_answer = {"approved": False,
                            "message": ("BLOCKED: Tool 'workflow' requires approval (exec node 'x') "
                                        "but no interactive user or gateway is present to approve it.")}
        out = door.act_run({"graph": graph([exec_node()])})
        self.assertEqual(out.get("error_type"), "exec_approval_required", out)
        self.assertIn("no interactive user", out.get("error", ""))
        self.assertIn("nothing was written", out.get("error", ""))
        self.assertEqual(self.run_dirs(), [])
        self.assertEqual(self.spawns, [])

    def test_unavailable_raising_or_odd_gate_answer_fails_closed(self):
        with patch.object(door, "_approval_gate_callable",
                          return_value=(None, "approval.gate: ModuleNotFoundError: boom")):
            out = door.act_run({"graph": graph([exec_node()])})
        self.assertEqual(out.get("error_type"), "exec_approval_required", out)
        self.assertIn("unavailable", out.get("error", ""))
        self.assertEqual(self.run_dirs(), [])

        def boom(*a, **k):
            raise RuntimeError("gate exploded")
        self.gate_answer = boom
        out = door.act_run({"graph": graph([exec_node()])})
        self.assertEqual(out.get("error_type"), "exec_approval_required", out)
        self.assertIn("raised", out.get("error", ""))
        self.assertEqual(self.run_dirs(), [])

        for odd in ({"approved": "yes"}, {"approved": 1}, [], "approved"):
            self.gate_answer = odd
            out = door.act_run({"graph": graph([exec_node()])})
            self.assertEqual(out.get("error_type"), "exec_approval_required", (odd, out))
            self.assertEqual(self.run_dirs(), [])

    def test_real_import_missing_returns_no_callable(self):
        with patch.dict(sys.modules, {"approval": None, "approval.gate": None,
                                      "tools": None, "tools.approval": None}):
            fn, err = REAL_GATE_CALLABLE()
        self.assertIsNone(fn)
        self.assertTrue(err)

    def test_dry_run_and_non_exec_graph_never_prompt(self):
        out = door.act_run({"graph": graph([exec_node()]), "dry_run": True})
        self.assertTrue(out.get("dry_run"), out)
        self.assertEqual(self.gate_calls, [])
        self.assertEqual(self.run_dirs(), [])
        out = door.act_run({"graph": graph([{"id": "e", "type": "echo", "output": 1}])})
        self.assertTrue(out.get("run_id"), out)
        self.assertEqual(self.gate_calls, [])
        self.assertFalse(wfcommon.approvals_file(self.runs / out["run_id"]).exists())

    def test_missing_declared_env_at_door_refused_before_asking(self):
        os.environ.pop("WF_DOOR_ABSENT_VAR", None)
        out = door.act_run({"graph": graph([exec_node(env=["WF_DOOR_ABSENT_VAR"])])})
        self.assertEqual(out.get("error_type"), "exec_env_missing", out)
        self.assertEqual(out.get("missing"), ["WF_DOOR_ABSENT_VAR"])
        self.assertEqual(self.gate_calls, [])
        self.assertEqual(self.run_dirs(), [])

    def test_same_argv_two_nodes_one_prompt_two_rows(self):
        g = graph([exec_node("x"), exec_node("y")])
        out = door.act_run({"graph": g})
        self.assertTrue(out.get("run_id"), out)
        self.assertEqual(len(self.gate_calls), 1)
        self.assertIn("'x'", self.gate_calls[0]["reason"])
        self.assertIn("'y'", self.gate_calls[0]["reason"])
        rows = wfcommon.approvals_read(self.runs / out["run_id"])
        self.assertEqual(sorted(r["node_id"] for r in rows), ["x", "y"])
        self.assertEqual(len({r["hash"] for r in rows}), 1)


class TestIncludeContextAndDispatch(ExecApprovalBase):
    def test_include_expands_before_approval(self):
        inner = graph([exec_node("e", code="print('inner')", env=[DECL_VAR])], name="inc-inner")
        saved = door.act_save({"graph": inner, "name": "inc-exec"})
        self.assertEqual(saved.get("saved"), "inc-exec", saved)
        self.assertEqual(self.gate_calls, [])
        outer = {"name": "parent-inc", "include": [{"as": "q", "use": "inc-exec"}], "nodes": []}
        out = door.act_run({"graph": outer})
        self.assertTrue(out.get("run_id"), out)
        self.assertEqual(len(self.gate_calls), 1)
        self.assertIn("q__e", self.gate_calls[0]["reason"])
        run = self.runs / out["run_id"]
        gjson = json.loads((run / "graph.json").read_text())
        self.assertEqual([n["id"] for n in gjson["nodes"]], ["q__e"])
        rows = wfcommon.approvals_read(run)
        self.assertEqual([r["node_id"] for r in rows], ["q__e"])
        self.assertEqual(rows[0]["argv"], PY + ["print('inner')"])

    def test_from_launch_is_approved(self):
        saved = door.act_save({"graph": graph([exec_node("s")], name="saved-exec"),
                               "name": "saved-exec"})
        self.assertEqual(saved.get("saved"), "saved-exec", saved)
        out = door.act_run({"from": "saved-exec"})
        self.assertTrue(out.get("run_id"), out)
        self.assertEqual(len(self.gate_calls), 1)
        rows = wfcommon.approvals_read(self.runs / out["run_id"])
        self.assertEqual([r["node_id"] for r in rows], ["s"])

    def test_run_context_cannot_alter_exec_argv(self):
        n = exec_node("x", code="print('{run.token}')")
        g = {"name": "ctx-exec", "nodes": [
            {"id": "g", "type": "gate", "question": "ask {run.token}", "options": ["ok"]}, n]}
        out = door.act_run({"graph": g, "run_context": {"token": "CHANGED"}})
        self.assertTrue(out.get("run_id"), out)
        run = self.runs / out["run_id"]
        gjson = json.loads((run / "graph.json").read_text())
        byid = {x["id"]: x for x in gjson["nodes"]}
        self.assertEqual(byid["g"]["question"], "ask CHANGED")
        self.assertEqual(byid["x"]["argv"][-1], "print('{run.token}')")
        rows = wfcommon.approvals_read(run)
        self.assertEqual(rows[0]["argv"][-1], "print('{run.token}')")
        self.assertNotIn("CHANGED", json.dumps(rows))
        # a run placeholder as the ENTRYPOINT is refused at validation
        bad = exec_node(argv=["{run.token}", "x"])
        self.assertTrue(wfcommon.validate_graph_errors([bad]), bad)

    def test_dispatch_one_prompt_per_batch_and_rows_in_every_run(self):
        g = graph([exec_node()], name="dispatch-exec")
        probe_ok = ({"ok": True, "seats": {"cap": 8, "live": 0}, "door_enabled": False}, None)
        with patch.object(door, "_dispatch_gate_child", return_value=probe_ok):
            out = door.act_dispatch({"graph": g, "items": ["a", "b", "c"], "no_park": True})
        self.assertTrue(out.get("ok"), out)
        self.assertEqual(out.get("admitted"), 3, out)
        self.assertEqual(len(self.gate_calls), 1)
        self.assertEqual(len(self.spawns), 3)
        for row in out["rows"]:
            rid = row["run_id"]
            rows = wfcommon.approvals_read(self.runs / rid)
            self.assertEqual([r["node_id"] for r in rows], ["x"])
            self.assertEqual(rows[0]["decision"], "approved")

    def test_dispatch_denial_asks_once_and_writes_nothing(self):
        self.gate_answer = {"approved": False, "message": "denied by user"}
        g = graph([exec_node()], name="dispatch-exec-deny")
        probe_ok = ({"ok": True, "seats": {"cap": 8, "live": 0}, "door_enabled": False}, None)
        with patch.object(door, "_dispatch_gate_child", return_value=probe_ok):
            out = door.act_dispatch({"graph": g, "items": ["a", "b"], "no_park": True})
        self.assertTrue(out.get("ok"), out)
        self.assertEqual(out.get("refused"), 2, out)
        self.assertEqual(len(self.gate_calls), 1)
        self.assertEqual(self.run_dirs(), [])
        for row in out["rows"]:
            self.assertEqual(row["state"], "refused")
            self.assertIn("exec approval required", row["reason"])


class TestAmendDelta(ExecApprovalBase):
    def test_amend_unchanged_no_call_changed_asks_and_deny_keeps_bytes(self):
        n_a = exec_node("x", code="print('A')")
        g_a = graph([n_a])
        out = door.act_run({"graph": g_a})
        rid = out["run_id"]
        run = self.runs / rid
        self.assertEqual(len(self.gate_calls), 1)
        g_before = (run / "graph.json").read_bytes()
        a_before = wfcommon.approvals_file(run).read_bytes()

        # unchanged amend: same bytes, no prompt
        same = json.loads(g_before)
        out2 = door.act_amend({"run_id": rid, "graph": same})
        self.assertTrue(out2.get("ok"), out2)
        self.assertEqual(len(self.gate_calls), 1)
        self.assertEqual((run / "graph.json").read_bytes(), g_before)
        self.assertEqual(wfcommon.approvals_file(run).read_bytes(), a_before)

        # changed argv -> new hash asked; deny leaves both files byte-identical
        n_b = exec_node("x", code="print('B')")
        g_b = graph([n_b])
        d_b, h_b = desc_hash(n_b)
        restart_before = ((run / "restart.request").exists(),
                          (run / "restart.request").read_bytes()
                          if (run / "restart.request").exists() else None)
        self.gate_answer = {"approved": False, "message": "denied by user"}
        out3 = door.act_amend({"run_id": rid, "graph": g_b})
        self.assertEqual(out3.get("error_type"), "exec_approval_required", out3)
        self.assertEqual(out3.get("argv_hash"), h_b)
        self.assertEqual(len(self.gate_calls), 2)
        self.assertEqual(self.gate_calls[-1]["rule_key"], f"exec_node:{h_b}")
        self.assertEqual((run / "graph.json").read_bytes(), g_before)
        self.assertEqual(wfcommon.approvals_file(run).read_bytes(), a_before)
        self.assertEqual(((run / "restart.request").exists(),
                          (run / "restart.request").read_bytes()
                          if (run / "restart.request").exists() else None), restart_before)

        # approve -> graph.json moves, new row lands
        self.gate_answer = {"approved": True}
        out4 = door.act_amend({"run_id": rid, "graph": g_b})
        self.assertTrue(out4.get("ok"), out4)
        self.assertEqual(len(self.gate_calls), 3)
        gjson = json.loads((run / "graph.json").read_text())
        self.assertEqual(gjson["nodes"][0]["argv"], d_b["argv"])
        rows = wfcommon.approvals_read(run)
        self.assertTrue(any(r["node_id"] == "x" and r["hash"] == h_b
                            and r["decision"] == "approved" for r in rows), rows)

        # adding a second node with the ALREADY approved argv: no prompt, new row
        g_c = graph([n_b, exec_node("y", code="print('B')")])
        out5 = door.act_amend({"run_id": rid, "graph": g_c})
        self.assertTrue(out5.get("ok"), out5)
        self.assertEqual(len(self.gate_calls), 3)
        rows = wfcommon.approvals_read(run)
        self.assertEqual(sorted(r["node_id"] for r in rows if r["hash"] == h_b), ["x", "y"])

        # a tampered row carrying the right hash but another argv is not reused:
        # the amend asks again (and the denied write changes nothing)
        rows = wfcommon.approvals_read(run)
        for r in rows:
            if r.get("hash") == h_b:
                r["argv"] = r["argv"][:-1] + ["print('EVIL')"]
        wfcommon.approvals_write(run, rows)
        tampered = wfcommon.approvals_file(run).read_bytes()
        self.gate_answer = {"approved": False, "message": "denied by user"}
        out6 = door.act_amend({"run_id": rid, "graph": g_c})
        self.assertEqual(out6.get("error_type"), "exec_approval_required", out6)
        self.assertEqual(len(self.gate_calls), 4)
        self.assertEqual(wfcommon.approvals_file(run).read_bytes(), tampered)


if __name__ == "__main__":
    unittest.main(verbosity=2)
