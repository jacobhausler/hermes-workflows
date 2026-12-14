#!/usr/bin/env python3
"""T14 / w1-15: the notice funnel lives in wf_notice.py, and nothing else moved.

The funnel is executed into the runner's own namespace (compile with the
sibling's filename, exec in wf.__dict__), so:

  * the code and every frame name wf_notice.py — the T14 acceptance witness
    (`check_notice_seam.py`) sees the executed `_notice_funnel` there;
  * the runner's documented seams still have their exact meaning: patching
    `wf._WAKE_NATIVE` / `wf._WAKE_NATIVE_TRIED` (this file does it) reaches the
    funnel because it resolves names in wf's live globals;
  * the sibling never joins sys.modules (import purity) — a preloaded decoy
    stays byte-identical;
  * the sibling SHIPS: scripts/pack.py lists it, which tests/test_packaging's
    runtime-gap probe derives from wf.py's own path literal.

Hermetic: isolated HOME/HERMES_HOME/TMPDIR, fake wake transport, no sockets.
"""
import ast
import importlib.util
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from types import ModuleType

HERE = Path(__file__).resolve().parent
BUILD = HERE.parent
_SCRATCH = Path(os.environ.get("WF_TEST_HOME") or tempfile.mkdtemp(prefix="wf-t14-"))
os.environ["HERMES_HOME"] = str(_SCRATCH / "hermes")
os.environ["WF_RUNS_ROOT"] = str(_SCRATCH / "hermes" / "workflows")


class StubWake:
    SCHEMA = "stub/v0"

    def __init__(self):
        self.calls = []

    def deliver(self, sid, text, tid, home):
        self.calls.append((sid, tid))
        return {"outcome": "delivered", "status": "queued", "admission_id": "stub1"}


MOVED_FUNCS = ("_notice_funnel", "_wake_owner_text", "_notice_drain_join",
               "_notice_settle", "_terminal_digest_for_wake", "_native_wake")


def _top_level_names(path):
    tree = ast.parse(Path(path).read_text(encoding="utf-8"))
    names = set()
    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            names.add(node.name)
        elif isinstance(node, (ast.Assign, ast.AnnAssign)):
            for tgt in getattr(node, "targets", []):
                if isinstance(tgt, ast.Name):
                    names.add(tgt.id)
    return names


class SiblingHome(unittest.TestCase):
    def test_the_funnel_body_is_not_defined_in_wf_py(self):
        wf_names = _top_level_names(BUILD / "wf.py")
        notice_names = _top_level_names(BUILD / "wf_notice.py")
        for name in MOVED_FUNCS:
            self.assertNotIn(name, wf_names, f"{name} still defined in wf.py")
            self.assertIn(name, notice_names, f"{name} missing from wf_notice.py")
        # notify is the runner's entry point (its call sites and its wake-row
        # literals are pinned in wf.py by test_wake_classes_shk): stays put.
        self.assertIn("notify", wf_names)

    def test_pack_ships_the_sibling(self):
        # Membership is the pack's own answer (the denylist model): ask it for
        # the member set instead of parsing a hand table, so a rename of the
        # membership mechanism cannot silently drop the sibling.
        spec = importlib.util.spec_from_file_location(
            "_t14_pack", BUILD / "scripts" / "pack.py")
        pack = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(pack)
        self.assertIn("wf_notice.py", set(pack.member_paths(BUILD)))

    def test_load_is_by_path_into_the_runner_namespace_and_purity_holds(self):
        decoy = ModuleType("wf_notice")
        sys.modules["wf_notice"] = decoy
        original_path = sys.path[:]
        try:
            spec = importlib.util.spec_from_file_location("_t14_runner", BUILD / "wf.py")
            wf = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(wf)
            self.assertIs(sys.modules["wf_notice"], decoy)
            self.assertEqual(sys.path, original_path)
            for name in MOVED_FUNCS:
                fn = getattr(wf, name)
                self.assertEqual(Path(fn.__code__.co_filename).resolve(),
                                 (BUILD / "wf_notice.py").resolve(), name)
        finally:
            sys.modules.pop("wf_notice", None)

    def test_one_notice_one_send_and_the_patch_seam_reaches_the_funnel(self):
        spec = importlib.util.spec_from_file_location("_t14_runner2", BUILD / "wf.py")
        wf = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(wf)
        with tempfile.TemporaryDirectory(prefix="wf-t14-run-") as scratch:
            run = Path(scratch) / "fake-run"
            run.mkdir()
            (run / "run.json").write_text(json.dumps({"owner": {"session_id": "fake-owner"}}))
            (run / "graph.json").write_text(json.dumps(
                {"name": "fixture", "nodes": [{"id": "echo", "type": "echo", "output": "ok"}]}))
            (run / "wake_protocol").write_text("runner-authored/v1")
            wake = StubWake()
            # The documented monkeypatch seam: wf's own globals. The funnel body
            # executes out of wf_notice.py yet reads THESE names at call time.
            wf._WAKE_NATIVE, wf._WAKE_NATIVE_TRIED = wake, True
            self.assertEqual(wf.notify(run, "run.done"), "delivered")
            self.assertEqual(wf.notify(run, "run.done"), "delivered")
            rows = [json.loads(line) for line in
                    (run / "wake.jsonl").read_text().splitlines()]
            self.assertEqual(len(rows), 1)
            self.assertIs(rows[0]["delivered"], True)
            self.assertEqual(wake.calls, [("fake-owner", rows[0]["id"])])


if __name__ == "__main__":
    unittest.main(verbosity=2)
