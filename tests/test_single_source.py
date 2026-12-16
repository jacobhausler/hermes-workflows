#!/usr/bin/env python3
"""One law, one spelling (w2-04, w2-07, w2-12, w2-19, w2-20).

Each test here fails when a second copy of a named law appears in the backend.
The scans are textual on purpose: they pin the SPELLING (the thing that drifts),
while the behavioral suites pin the meaning.
"""
import re
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import wfcommon                                  # noqa: E402

BACKEND = ("__init__.py", "wf.py", "wfcommon.py", "wf_notice.py",
           "notice_spool.py", "orphan_watch.py", "runner_watchdog.py")


def texts():
    return {name: (ROOT / name).read_text(encoding="utf-8") for name in BACKEND}


def count_in(needle, src, *, skip=()):
    """Occurrences of `needle`, minus the files listed in `skip`."""
    return {name: text.count(needle) for name, text in src.items()
            if name not in skip and needle in text}


class ImplicitQuorum(unittest.TestCase):
    def test_value_law(self):
        for n in range(0, 21):
            self.assertEqual(wfcommon.implicit_quorum(n), n // 2 + 1)

    def test_formula_spelled_once(self):
        # the division lives in wfcommon.implicit_quorum and nowhere else
        hits = count_in("// 2 + 1", texts(), skip=("wfcommon.py",))
        self.assertEqual(hits, {}, f"a second majority formula: {hits}")
        body = wfcommon.implicit_quorum.__doc__ or ""
        src = (ROOT / "wfcommon.py").read_text(encoding="utf-8")
        self.assertEqual(src.count("n // 2 + 1"), 1)

    def test_the_runner_and_the_advisory_read_it(self):
        src = texts()
        # T13 (w3-09): the ONE arithmetic lives in fan_quorum_face, and the
        # runner schedules from its `quorum` face; the advisory text keeps
        # naming implicit_quorum's own number. A second majority formula is
        # still caught by test_formula_spelled_once.
        self.assertIn("wfcommon.fan_quorum_face(", src["wf.py"])
        self.assertIn("implicit_quorum(n_wave)", src["wfcommon.py"])


class BudgetCaps(unittest.TestCase):
    def test_pair_spelled_once(self):
        # T13: the cap pair reads the one MAX constant pair; the numbers
        # themselves are defined once, beside their basis comment.
        hits = count_in('(("timeout", MAX_TIMEOUT_S), ("max_turns", MAX_MAX_TURNS))',
                        texts())
        self.assertEqual(hits, {"wfcommon.py": 1},
                         f"the budget cap pair is re-typed: {hits}")
        self.assertEqual((wfcommon.MAX_TIMEOUT_S, wfcommon.MAX_MAX_TURNS), (86400, 200))

    def test_both_validators_call_the_one_rule(self):
        src = (ROOT / "wfcommon.py").read_text(encoding="utf-8")
        self.assertEqual(src.count("_budget_cap_errors("), 3)  # def + 2 call sites


class RunsRoots(unittest.TestCase):
    def test_env_override_is_read_in_one_place(self):
        # w2-19: WF_RUNS_ROOT is parsed by wfcommon only; a second parse is how
        # the resolved/launch pair drifted apart per site.
        hits = {name: len(re.findall(r'os\.environ\.get\(["\']WF_RUNS_ROOT', text))
                for name, text in texts().items()}
        hits = {k: v for k, v in hits.items() if v}
        # wfcommon may mention it twice (the accessor + the predicate's docstring);
        # any other file with one is the defect this test exists for.
        self.assertEqual(set(hits) - {"wfcommon.py"}, set(),
                         f"re-typed WF_RUNS_ROOT read: {hits}")

    def test_launch_twin_has_one_authority(self):
        src = texts()
        self.assertNotIn("_COMMON.launch_runs_root()\n", src["orphan_watch.py"])
        # watchers/spool take the pair from the constructor
        self.assertIn("runs_root_list(", src["orphan_watch.py"])
        self.assertIn("runs_root_list(", src["runner_watchdog.py"])
        self.assertIn("_COMMON.runs_root", src["notice_spool.py"])

    def test_pair_shape(self):
        # the pair is (resolved, launch) in read order; an explicit root skips
        # the settings read entirely (resolved is already the answer).
        pair = wfcommon.runs_roots(Path("/tmp/resolved-probe"))
        self.assertEqual(pair[0], Path("/tmp/resolved-probe"))
        self.assertEqual(list(wfcommon.runs_root_list(pair[0])),
                         [pair[0]] if pair[1] == pair[0] else [pair[0], pair[1]])


class WaitConstants(unittest.TestCase):
    def test_door_and_runner_read_the_named_caps(self):
        src = texts()
        self.assertEqual(src["__init__.py"].count("min(float(args.get(\"timeout\", 600)), 1800)"),
                         0, "the wait clamp is still a bare literal")
        self.assertIn("_common.WAIT_BLOCK_CAP_S", src["__init__.py"])
        self.assertIn("_common.WAIT_BLOCK_DEFAULT_S", src["__init__.py"])
        self.assertIn("wfcommon.GATE_WAIT_DEFAULTS", src["wf.py"])
        self.assertNotIn('every_s", 60', src["wf.py"])
        self.assertNotIn('timeout_s", 3600', src["wf.py"])

    def test_values(self):
        self.assertEqual(wfcommon.WAIT_BLOCK_DEFAULT_S, 600)
        self.assertEqual(wfcommon.WAIT_BLOCK_CAP_S, 1800)
        self.assertEqual(wfcommon.GATE_WAIT_DEFAULTS, {"every_s": 60, "timeout_s": 3600})


class EnvAccessors(unittest.TestCase):
    def test_runner_int_settings_go_through_env_int(self):
        src = texts()
        for name in wfcommon.RUNNER_INT_SETTINGS:
            self.assertNotIn('int(os.environ.get("%s"' % name, src["wf.py"])
            self.assertNotIn("int(os.environ.get('%s'" % name, src["wf.py"])
        self.assertIn("wfcommon.env_int(", src["wf.py"])


class RefusalRow(unittest.TestCase):
    def test_row_shape(self):
        row = wfcommon.refusal("boom", node="a", field="model")
        self.assertEqual(list(row), ["node", "field", "msg", "example"])
        self.assertIsNone(row["example"])
        self.assertEqual(wfcommon.refusal("z", example={"id": "x"}, source="miss")["source"],
                         "miss")

    def test_example_is_never_kind_mismatched(self):
        errs = wfcommon.validate_graph_errors(
            {"nodes": [{"id": "a", "type": "agent", "goal": "x"},
                       {"id": "b", "type": "gate", "after": ["a"],
                        "question": "?", "gate": "bogus"}]})
        row = [e for e in errs if e.get("node") == "b"][0]
        self.assertIsNone(row.get("example"))
        # the agent row still teaches (the fragment's kind matches)
        errs = wfcommon.validate_graph_errors(
            {"nodes": [{"id": "a", "type": "agent", "goal": "x", "nope": 1}]})
        self.assertEqual(errs[0]["example"].get("type"), "agent")


class PsFallback(unittest.TestCase):
    """est-0jqhb (w601 fold): the ps-fallback shape had no single home."""

    def test_ps_invocation_spelled_once(self):
        hits = {name: len(re.findall(r'subprocess\.run\(\["ps"', text))
                for name, text in texts().items()}
        hits = {k: v for k, v in hits.items() if v}
        self.assertEqual(hits, {"wfcommon.py": 1},
                         f"a second ps invocation shape: {hits}")

    def test_every_fallback_asks_the_one_helper(self):
        src = texts()
        self.assertEqual(src["wfcommon.py"].count("_ps_out("), 4,
                         "def + three call sites in wfcommon")
        self.assertEqual(src["wf.py"].count("wfcommon._ps_out("), 2,
                         "_ppid_of and _proc_alive route through the one helper")

    def test_shape_and_strip(self):
        from unittest.mock import patch
        class _R:
            stdout = "  1234\n"
        with patch.object(wfcommon.subprocess, "run", return_value=_R()) as run:
            self.assertEqual(wfcommon._ps_out("-o", "ppid=", "-p", "42"), "1234")
        argv = run.call_args[0][0]
        self.assertEqual(argv, ["ps", "-o", "ppid=", "-p", "42"])
        self.assertEqual(run.call_args[1].get("timeout"), 2)


if __name__ == "__main__":
    unittest.main(verbosity=2)
