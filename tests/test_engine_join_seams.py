#!/usr/bin/env python3
"""Engine join seams — the three findings whose fix spans two lanes (w2-01,
w2-08, w2-19), pinned against the INTEGRATED tree rather than either lane.

Each case names the seam it owns:

* w2-08 — one refusal envelope. The door composes rows with
  ``wfcommon.refusal`` (plan T04) and every envelope (graph validation,
  profile, model policy, params, include, the launch guards, release) returns
  through ``_refusal``. An AST scan proves no second ``{error, errors}``
  builder exists in ``__init__.py``; the behavioral cases prove the row key
  set survives the four paths the finding names.
* w2-19 — one run-root question. ``wfcommon.runs_roots`` /
  ``runs_root_list`` own the (resolved, launch) pair; no other runtime module
  re-parses ``WF_RUNS_ROOT`` out of the env.
* w2-01 — one retry table. ``wf.ERROR_CLASSES`` IS ``wfcommon.RETRY_LAW``'s
  key set, the rung tuples are derived, and the read model's wake vocabulary
  is producible by the runner's writer vocabulary.

Stdlib only; no live config, no spawns, no writes outside the test's tmpdir.
"""
import ast
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))
# est-sy342.133 FU-5: a door launch is a FRESH top-level family. A gateway-served
# shell's HERMES_SESSION_ID (or a child shell's WF_RUN_ID/WF_RUN_DEPTH) would make
# the door's depth gate join the TEST's own run and fail closed; the suite strips
# the family per case, so a solo run must strip it here too (#945 B1).
import wf_caller_scrub as _caller_scrub  # noqa: E402  # caller-scrub: est-sy342.133 FU-5 shared helper
_caller_scrub.scrub_caller_identity()
import wf                                        # noqa: E402
import wfcommon                                  # noqa: E402

ROW_KEYS = {"node", "field", "msg", "example"}

# Backend modules that resolve a runs root at runtime. wfcommon is the owner;
# wf.py's one mention is an env FORWARD list (a string, not a parse).
RUNTIME_MODULES = ("__init__.py", "wf.py", "notice_spool.py", "orphan_watch.py",
                   "runner_watchdog.py", "cron_bridge.py", "wfstart.py",
                   "outcome.py", "wake_native.py", "park_watch.py")


def load_door():
    import importlib.util
    spec = importlib.util.spec_from_file_location("join_door", ROOT / "__init__.py")
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class OneEnvelope(unittest.TestCase):
    """w2-08: the door has ONE refusal envelope builder."""

    def test_no_second_error_errors_dict_builder(self):
        tree = ast.parse((ROOT / "__init__.py").read_text())
        hits = []
        stack = []

        class Scan(ast.NodeVisitor):
            def visit_FunctionDef(self, node):
                stack.append(node.name)
                self.generic_visit(node)
                stack.pop()

            visit_AsyncFunctionDef = visit_FunctionDef

            def visit_Return(self, node):
                value = node.value
                if isinstance(value, ast.Dict):
                    keys = [k.value for k in value.keys if isinstance(k, ast.Constant)]
                    if "error" in keys and "errors" in keys:
                        hits.append((stack[-1] if stack else "<module>", node.lineno))
                self.generic_visit(node)

        Scan().visit(tree)
        self.assertEqual(hits, [], "a second {error, errors} envelope builder exists")

    def test_refusal_is_the_only_envelope_named(self):
        # The composers the w2-08 finding names must route through the builder.
        src = (ROOT / "__init__.py").read_text()
        for fn in ("_validation_error", "_profile_error", "_model_policy_error",
                   "_include_error_from_valueerror", "_gate_option_error"):
            tree = ast.parse(src)
            found = [n for n in ast.walk(tree)
                     if isinstance(n, ast.FunctionDef) and n.name == fn]
            self.assertEqual(len(found), 1, fn)
            calls = [n for n in ast.walk(found[0])
                     if isinstance(n, ast.Call) and isinstance(n.func, ast.Name)
                     and n.func.id == "_refusal"]
            self.assertTrue(calls, f"{fn} composes its own envelope")

    def test_rows_are_the_shared_row_shape(self):
        row = wfcommon.refusal("boom", node="a", field="model")
        self.assertEqual(set(row), ROW_KEYS)
        self.assertIsNone(row["example"])
        self.assertEqual(set(wfcommon.refusal("x", source="miss")),
                         ROW_KEYS | {"source"})


class DoorRows(unittest.TestCase):
    """w2-08: validate/run/amend and the door's argument laws emit rows."""

    def setUp(self):
        self.tmp = self.enterContext(tempfile.TemporaryDirectory(prefix="join-door-"))
        self.enterContext(patch.dict(os.environ, {
            "HOME": self.tmp, "HERMES_HOME": self.tmp,
            "WF_RUNS_ROOT": str(Path(self.tmp) / "workflows"),
            "HERMES_WF_HERMES_BIN": "offline"}))
        self.door = load_door()
        sys.path.insert(0, str(ROOT / "tests"))
        import wf_test_isolation
        wf_test_isolation.install(self.door)
        self.enterContext(patch.object(self.door, "_seat_model_cfg",
                                       return_value={"default": "seat-default",
                                                     "aliases": {}}))
        self.enterContext(patch.object(self.door, "_spawn_runner",
                                       side_effect=AssertionError("spawn")))
        self.enterContext(patch.object(self.door, "_route_liveness_ping",
                                       return_value=[]))
        self.enterContext(patch.object(self.door, "_quota_refusal", return_value=None))

    def _assert_rows(self, res):
        self.assertTrue(res.get("errors"), res)
        for row in res["errors"]:
            self.assertTrue(ROW_KEYS <= set(row), row)
            self.assertLessEqual(set(row), ROW_KEYS | {"source"}, row)

    def test_unknown_model_rows_on_validate_run_amend(self):
        graph = {"nodes": [{"id": "a", "type": "agent", "goal": "x",
                            "model": "join-unknown-model"}]}
        r = Path(self.tmp) / "workflows" / "20260101-010101-join-test"
        (r / "nodes").mkdir(parents=True)
        (r / "graph.json").write_text('{"name": "before", "nodes": '
                                      '[{"id": "a", "type": "agent", "goal": "x"}]}')
        (r / "run.json").write_text('{"name": "before", "hermes_bin": "offline"}')
        outs = {
            "validate": self.door.act_validate({"graph": dict(graph)}),
            "run": self.door.act_run({"graph": dict(graph), "dry_run": True}),
            "amend": self.door.act_amend({"run_id": r.name,
                                          "graph": dict(graph), "dry_run": True}),
        }
        for verb, res in outs.items():
            with self.subTest(verb=verb):
                self.assertIn("join-unknown-model", res["error"])
                self._assert_rows(res)
                self.assertEqual([(x["node"], x["field"]) for x in res["errors"]],
                                 [("a", "model")])

    def test_bad_graph_rows(self):
        res = self.door.act_validate({"graph": {"nodes": [{"id": "a",
                                                           "type": "agent"}]}})
        self.assertFalse(res.get("ok"))
        self._assert_rows(res)

    def test_unknown_argument_rows(self):
        res = self.door._unknown_arg_error({"action": "status", "runid": "x"})
        self.assertIsNotNone(res)
        self._assert_rows(res)

    def test_gate_typo_rows(self):
        res = self.door._gate_option_error({"options": ["publish", "hold"]},
                                           "g", "publishh")
        self.assertIsNotNone(res)
        self._assert_rows(res)
        self.assertEqual(res["options"], ["publish", "hold"])


class OneRunRoot(unittest.TestCase):
    """w2-19: the (resolved, launch) pair has ONE authority."""

    def test_one_env_parse(self):
        offenders = []
        for name in RUNTIME_MODULES:
            text = (ROOT / name).read_text()
            tree = ast.parse(text)
            for node in ast.walk(tree):
                if not isinstance(node, ast.Call):
                    continue
                fn = node.func
                # os.environ.get("WF_RUNS_ROOT") / os.environ["WF_RUNS_ROOT"]
                if (isinstance(fn, ast.Attribute) and fn.attr == "get"
                        and isinstance(fn.value, ast.Attribute)
                        and fn.value.attr == "environ"
                        and node.args and isinstance(node.args[0], ast.Constant)
                        and node.args[0].value == "WF_RUNS_ROOT"):
                    offenders.append((name, node.lineno))
                if (isinstance(fn, ast.Attribute) and fn.attr == "__getitem__"
                        and isinstance(fn.value, ast.Attribute)
                        and fn.value.attr == "environ"):
                    pass
                if isinstance(node, ast.Subscript):
                    pass
            for i, line in enumerate(text.splitlines(), 1):
                if line.lstrip().startswith("#"):
                    continue
                if 'os.environ["WF_RUNS_ROOT"]' in line or \
                        "os.environ['WF_RUNS_ROOT']" in line:
                    offenders.append((name, i))
        self.assertEqual(offenders, [], "a module re-parses WF_RUNS_ROOT")

    def test_pair_is_ordered_and_deduped(self):
        with patch.dict(os.environ, {"WF_RUNS_ROOT": "/tmp/join-pair-root"}):
            pair = wfcommon.runs_roots()
            self.assertEqual(pair[0], Path("/tmp/join-pair-root"))
            self.assertEqual(pair[1], wfcommon.launch_runs_root())
            listed = wfcommon.runs_root_list()
            self.assertEqual(len(listed), len({str(Path(p).resolve()) for p in listed}))
            self.assertEqual(str(listed[0]), str(pair[0]))


class OneRetryTable(unittest.TestCase):
    """w2-01: ERROR_CLASSES IS the retry table; rungs are derived."""

    def test_error_classes_is_the_table_key_set(self):
        self.assertEqual(set(wf.ERROR_CLASSES), set(wfcommon.RETRY_LAW))
        self.assertEqual(len(wfcommon.RETRY_LAW), 46)

    def test_rungs_are_derived(self):
        law = wfcommon.RETRY_LAW
        self.assertEqual(tuple(wfcommon.TRANSIENT_RETRY_CLASSES),
                         tuple(c for c, r in law.items() if "transient" in r))
        self.assertEqual(tuple(wfcommon.BOUNDED_RETRY_CLASSES),
                         tuple(c for c, r in law.items() if "bounded" in r))
        self.assertEqual(set(wfcommon.NEVER_RETRY_CLASSES),
                         {c for c, r in law.items() if not r})
        for cls, rungs in law.items():
            self.assertLessEqual(set(rungs), set(wfcommon.RETRY_RUNGS), cls)
        self.assertEqual(tuple(wf._RETRYABLE_CLASSES),
                         tuple(wfcommon.TRANSIENT_RETRY_CLASSES))
        self.assertEqual(tuple(wf._BOUNDED_RETRY_CLASSES),
                         tuple(wfcommon.BOUNDED_RETRY_CLASSES))

    def test_wake_read_vocabulary_is_producible(self):
        # The read model's wake error classes must all be spellable by the
        # runner's writer vocabulary; a class only the reader knows can never
        # appear on a row and a validator would refuse a legal write.
        self.assertLessEqual(set(wfcommon.WAKE_ERROR_CLASSES), set(wf.WAKE_CLASSES))


if __name__ == "__main__":
    unittest.main(verbosity=2)
