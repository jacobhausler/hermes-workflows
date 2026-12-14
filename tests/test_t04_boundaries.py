#!/usr/bin/env python3
"""T04 boundary behavior: resolution stages, env casts, argv law, shape parity.

These pin the MEANINGS the scans in tests/test_single_source.py spell; every case
runs on fake children, an isolated HOME and no network.
"""
import json
import os
import re
import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import wf                                       # noqa: E402
import wfcommon                                 # noqa: E402


def isolated_env(**extra):
    import tempfile
    tmp = tempfile.mkdtemp(prefix="t04-")
    env = {"PATH": os.environ.get("PATH", "/usr/bin:/bin"), "HOME": tmp,
           "HERMES_HOME": os.path.join(tmp, "hermes"),
           "TMPDIR": os.path.join(tmp, "tmp"), "PYTHONDONTWRITEBYTECODE": "1"}
    os.makedirs(env["HERMES_HOME"], exist_ok=True)
    os.makedirs(env["TMPDIR"], exist_ok=True)
    env.update(extra)
    return env


class AliasStages(unittest.TestCase):
    """w2-20: the refusal names the stage, and an install defect is never a miss."""

    def test_seat_alias_and_tier_stages(self):
        seat = {"aliases": {"fast": "prov/model-a", "bare": "model-b"}}
        self.assertEqual(wfcommon.alias_resolution("fast", seat, {}),
                         ("prov", "model-a", "seat-alias"))
        self.assertEqual(wfcommon.alias_resolution("bare", seat, {}),
                         (None, "model-b", "seat-alias"))
        self.assertEqual(wfcommon.alias_resolution("deep", {}, {"deep": "p2/model-c"}),
                         ("p2", "model-c", "tier"))

    def test_seat_owned_name_never_consults_core(self):
        # a name the seat owns with no provider prefix is NOT a miss
        self.assertEqual(wfcommon.alias_resolution("mine", {}, {}, ("mine",)),
                         (None, None, "seat-known"))

    def test_miss_vs_core_unavailable(self):
        real = sys.modules.get("hermes_cli.model_switch")
        try:
            import types
            broken = types.ModuleType("hermes_cli.model_switch")
            def _boom():
                raise RuntimeError("install defect")
            broken._ensure_direct_aliases = _boom
            broken.DIRECT_ALIASES = {}
            sys.modules["hermes_cli.model_switch"] = broken
            self.assertEqual(wfcommon.alias_resolution("ghost-zz", {}, {}),
                             (None, None, "core-unavailable"))
            # the 2-tuple API still degrades the same way (unchanged legacy)
            self.assertEqual(wfcommon.alias_provider_pair("ghost-zz", {}, {}), (None, None))
        finally:
            if real is not None:
                sys.modules["hermes_cli.model_switch"] = real
            else:
                sys.modules.pop("hermes_cli.model_switch", None)

    def test_the_door_refusal_names_the_stage(self):
        import __init__ as door
        err, _models, _routes = door._resolve_models(
            [{"id": "a", "type": "agent", "goal": "x", "model": "ghost-name-zz"}])
        self.assertIsNotNone(err)
        self.assertIn("not a tier, alias, or provider/model id", err)
        self.assertTrue("no such entry" in err or "UNREADABLE" in err, err)

    def test_every_stage_is_declared(self):
        seat = {"aliases": {"a": "p/m"}}
        for args in (("a", seat, {}), ("t", {}, {"t": "p/m"}), ("k", {}, {}, ("k",)),
                     ("ghost-zz", {}, {})):
            stage = wfcommon.alias_resolution(*args)[2]
            self.assertIn(stage, wfcommon.ALIAS_STAGES)


class EnvCasts(unittest.TestCase):
    """w2-12: a malformed process setting never kills the module import."""

    def test_env_int_defect_row(self):
        self.assertEqual(wfcommon.env_int("WF_HARVEST_SCAN_MAX_BYTES",
                                          environ={"WF_HARVEST_SCAN_MAX_BYTES": "abc"}),
                         (256 * 1024, {"node": None, "field": "WF_HARVEST_SCAN_MAX_BYTES",
                                       "msg": "WF_HARVEST_SCAN_MAX_BYTES requires an integer; "
                                              "using 262144"}))
        self.assertEqual(wfcommon.env_int("WF_HARVEST_SCAN_MAX_BYTES", environ={}),
                         (256 * 1024, None))
        # empty is unset for the harvest knob, a defect for the window knob
        self.assertEqual(wfcommon.env_int("WF_HARVEST_SCAN_MAX_BYTES",
                                          environ={"WF_HARVEST_SCAN_MAX_BYTES": ""}),
                         (256 * 1024, None))
        value, row = wfcommon.env_int("WF_CONFIG_INPUT_WINDOW_MS",
                                      environ={"WF_CONFIG_INPUT_WINDOW_MS": ""})
        self.assertEqual((value, row["field"]), (3500, "WF_CONFIG_INPUT_WINDOW_MS"))

    def test_defect_rows_ride_validate_warnings(self):
        real = os.environ.get("WF_CONFIG_INPUT_WINDOW_MS")
        os.environ["WF_CONFIG_INPUT_WINDOW_MS"] = "soon"
        try:
            rows = wfcommon.validate_graph_warnings([{"id": "a", "type": "agent", "goal": "x"}])
            self.assertTrue(any(isinstance(r, dict) and r.get("field") == "WF_CONFIG_INPUT_WINDOW_MS"
                                for r in rows), rows)
        finally:
            if real is None:
                os.environ.pop("WF_CONFIG_INPUT_WINDOW_MS", None)
            else:
                os.environ["WF_CONFIG_INPUT_WINDOW_MS"] = real

    def test_malformed_env_no_longer_makes_wf_unimportable(self):
        env = isolated_env(WF_HARVEST_SCAN_MAX_BYTES="not-a-number",
                           WF_CONFIG_INPUT_WINDOW_MS="soon")
        out = subprocess.run([sys.executable, "-B", "-S", "-c",
                              "import wf; print(wf.HARVEST_SCAN_MAX_BYTES, "
                              "wf._CONFIG_INPUT_WINDOW_MS)"],
                             cwd=str(ROOT), env=env, capture_output=True, text=True,
                             timeout=120)
        self.assertEqual(out.returncode, 0, out.stderr[-2000:])
        self.assertEqual(out.stdout.split(), ["262144", "3500"])

    def test_register_job_bad_pid_is_usage_exit_2(self):
        env = isolated_env()
        out = subprocess.run([sys.executable, "-B", "-S", "wf.py", "register-job",
                              "20260101-000000-probe", "a", "not-a-pid", "x", "y"],
                             cwd=str(ROOT), env=env, capture_output=True, text=True,
                             timeout=120)
        self.assertEqual(out.returncode, 2, out.stdout + out.stderr)
        self.assertIn("register-job <run_id> <node_id> <pid> <artifact> <log>", out.stderr)
        self.assertNotIn("Traceback", out.stderr)

    def test_flag_dialect_is_one_law(self):
        for raw in ("0", "false", "no", "off", "", " OFF "):
            self.assertFalse(wfcommon.flag_value(raw), raw)
        for raw in ("1", "true", "yes", "on", "anything"):
            self.assertTrue(wfcommon.flag_value(raw), raw)
        self.assertTrue(wfcommon.flag_value(None, default=True))
        self.assertFalse(wfcommon.flag_value(None, default=False))
        self.assertTrue(wfcommon.flag_value(False, default=True) is False)
        self.assertTrue(wfcommon.env_flag("T04_NO_SUCH_ENV_VAR", default=True))


class ShapeParity(unittest.TestCase):
    """w2-05 / w3-36: one word must not mean two things, and the default stands."""

    def _baked(self, node, defaults=None):
        graph = {"name": "g", "nodes": [dict(node)], "defaults": defaults or {}}
        return wfcommon.apply_graph_defaults(graph)["nodes"][0]

    def test_unshaped_takes_the_build_numbers(self):
        n = self._baked({"id": "a", "type": "agent", "goal": "x"})
        self.assertEqual((n.get("max_turns"), n.get("timeout")),
                         (wfcommon.SHAPE_PRESETS["build"]["max_turns"],
                          wfcommon.SHAPE_PRESETS["build"]["timeout"]))
        self.assertEqual(wfcommon.DEFAULT_SHAPE, "build")   # legacy advisory label

    def test_explicit_null_shape_picks_no_preset(self):
        # the historical bake law: a PRESENT null is not the absent floor
        n = self._baked({"id": "a", "type": "agent", "goal": "x", "shape": None})
        self.assertIsNone(n.get("max_turns"))
        self.assertIsNone(n.get("timeout"))

    def test_solo_is_not_an_author_value(self):
        # w2-05 proposal offered SHAPE_PRESETS['solo']; adding it would silently
        # widen the author-facing enum and the shipped shape docs, so the bucket
        # stays private and `solo` stays refused (behavior preserved from 2.7.x).
        self.assertNotIn("solo", wfcommon.SHAPE_PRESETS)
        errs = wfcommon.validate_graph_errors(
            [{"id": "a", "type": "agent", "goal": "x", "shape": "solo"}])
        self.assertTrue(any(e.get("field") == "shape" for e in errs), errs)

    def test_named_shape_still_wins_over_defaults(self):
        n = self._baked({"id": "a", "type": "agent", "goal": "x", "shape": "recon"},
                        {"max_turns": 20})
        self.assertEqual(n["max_turns"], wfcommon.SHAPE_PRESETS["recon"]["max_turns"])

    def test_pooled_p95_is_not_offered(self):
        # w3-36: the pooled p95 over all 219 nodes is not recoverable from
        # per-shape p95s + counts; the default must stay a named decision, not
        # an averaged invention.
        with self.assertRaises(KeyError):
            wfcommon.SHAPE_PRESETS["pooled"]


if __name__ == "__main__":
    unittest.main(verbosity=2)
