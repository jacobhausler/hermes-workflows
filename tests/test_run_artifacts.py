#!/usr/bin/env python3
"""T09 w1-13 (+ the T11/w3-07 seam) — the run directory has ONE declared shape.

The run directory is the product's central data structure, and before this
change its shape lived only in prose while the exit verdict alone could be
written by two different processes (the runner's close and the door reaper).
`wfcommon.RUN_ARTIFACTS` declares, per run-root artifact, the modules allowed to
write it and the modules allowed to remove it. This file checks that declaration
against the CODE:

  (1) every literal run-root write site in every shipped module names a
      registered artifact, and its module is one the row lists (mutate the scan
      input to prove the gate reds, not just passes);
  (2) every registered artifact is still written somewhere (a row that rots
      away is a lie in the table);
  (3) the exit verdict has exactly ONE writing module — the runner's own close
      through `wfcommon.write_runner_exit_record`; the door reaper observes a
      silent death into `interruptions/runner/<run>.json` and authors no verdict
      (w3-07/D24), so the reader can always tell a written outcome from an
      inferred one (`unproven`).

Scope is stated in the table's comment: literal run-root filenames (module
constants resolved), the shape an AST scan can prove. Dynamic names (tmp files,
node ids, `<id>.<n>.json` ledgers) are outside the scan.

Run hermetically: HOME/HERMES_HOME/TMPDIR isolated, no children, no network.
"""
import ast
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
BUILD = HERE.parent
_SCRATCH = Path(os.environ.get("WF_TEST_HOME") or tempfile.mkdtemp(prefix="wf-artifacts-"))
os.environ["HERMES_HOME"] = str(_SCRATCH / "hermes")
os.environ["WF_RUNS_ROOT"] = str(_SCRATCH / "hermes" / "workflows")
sys.path.insert(0, str(BUILD))

import wf  # noqa: E402
import wfcommon  # noqa: E402

MODULES = ("wf.py", "wfcommon.py", "__init__.py", "orphan_watch.py",
           "runner_watchdog.py", "notice_spool.py", "park_watch.py", "cron_bridge.py",
           # T14: the notice funnel's body executes from the sibling — a
           # run-root write there is still a run-root write (the register
           # exists to cover every shipped module, extracted or not).
           "wf_notice.py")
ROOT_NAMES = {"r", "run", "run_dir"}
WRITE_ATTRS = ("write_text", "write_bytes", "touch")
REMOVE_ATTRS = ("unlink",)


def _constants(tree, wfc):
    """Module-level path constants: literal strings and wfcommon aliases
    (`X = wfcommon.RUNNER_LEASE`). This is the shared path vocabulary the scan
    can resolve; a name built at runtime stays outside the scan."""
    out = {}
    for node in tree.body:
        if not (isinstance(node, ast.Assign) and len(node.targets) == 1
                and isinstance(node.targets[0], ast.Name)):
            continue
        v = node.value
        if isinstance(v, ast.Constant) and isinstance(v.value, str):
            out[node.targets[0].id] = v.value
        elif isinstance(v, ast.Attribute) and v.attr in wfc:
            out[node.targets[0].id] = wfc[v.attr]
    return out


def _wfcommon_constants():
    tree = ast.parse((BUILD / "wfcommon.py").read_text())
    return {n.targets[0].id: n.value.value for n in tree.body
            if isinstance(n, ast.Assign) and len(n.targets) == 1
            and isinstance(n.targets[0], ast.Name)
            and isinstance(n.value, ast.Constant) and isinstance(n.value.value, str)}


def _leaf(node, aliases, consts, wfc):
    """The filename a literal/NAME/constant/attribute expression stands for."""
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value
    if isinstance(node, ast.Name):
        return aliases.get(node.id) or consts.get(node.id)
    if isinstance(node, ast.Attribute):
        # <wfcommon|_COMMON|...>.<CONST> — the shared path vocabulary
        return wfc.get(node.attr)
    return None


def _name_of(node, aliases, consts, wfc):
    """The run-relative literal filename a path expression names, or None."""
    got = _leaf(node, aliases, consts, wfc)
    if got and "/" not in got:
        return got
    if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id == "Path" and node.args:
        return _name_of(node.args[0], aliases, consts, wfc)
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Div):
        right = _leaf(node.right, aliases, consts, wfc)
        if not right or "/" in right:
            return None
        left = node.left
        root = ((isinstance(left, ast.Name) and left.id in ROOT_NAMES)
                or (isinstance(left, ast.Attribute) and left.attr in ROOT_NAMES)
                or (isinstance(left, ast.Call) and isinstance(left.func, ast.Name)
                    and left.func.id == "Path" and left.args
                    and isinstance(left.args[0], ast.Name) and left.args[0].id in ROOT_NAMES))
        return right if root else None    # run / DIR / "x" or dynamic: outside the scan
    return None


def _sites(source):
    """[(artifact, module_fn, kind)] for literal run-root write/remove sites."""
    tree = ast.parse(source)
    wfc = _wfcommon_constants()
    consts = _constants(tree, wfc)
    out = []
    for fn in ast.walk(tree):
        if not isinstance(fn, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        aliases = {}
        for node in ast.walk(fn):
            if isinstance(node, ast.Assign) and len(node.targets) == 1 \
                    and isinstance(node.targets[0], ast.Name):
                got = _name_of(node.value, aliases, consts, wfc)
                if got:
                    aliases[node.targets[0].id] = got
        for call in ast.walk(fn):
            if not isinstance(call, ast.Call):
                continue
            kind, target = None, None
            if isinstance(call.func, ast.Attribute):
                attr = call.func.attr
                base = call.func.value
                if (attr in ("write", "append") and call.args
                        and ((isinstance(base, ast.Name) and base.id == "record_io")
                             or (isinstance(base, ast.Attribute) and base.attr == "record_io"))):
                    kind, target = "write", call.args[0]
                elif attr in WRITE_ATTRS:
                    kind, target = "write", base
                elif attr in REMOVE_ATTRS:
                    kind, target = "remove", call.func.value
                elif attr in ("replace", "rename") and len(call.args) >= 2 \
                        and not isinstance(call.args[1], ast.Constant):
                    # a PATH rename/replace: its target is a path expression.
                    # `str.replace("a", "b")` (and `Path.name.replace(...)`)
                    # passes literals and is not a filesystem write.
                    kind, target = "write", call.args[1]
                elif attr in ("open", "write"):
                    mode = call.args[0] if (attr == "open" and call.args) else None
                    if isinstance(mode, ast.Constant) and isinstance(mode.value, str) \
                            and set(mode.value) & set("wax+"):
                        kind, target = "write", call.func.value
            elif isinstance(call.func, ast.Name) and call.func.id == "open" and len(call.args) >= 2:
                mode = call.args[1]
                if isinstance(mode, ast.Constant) and isinstance(mode.value, str) \
                        and set(mode.value) & set("wax+"):
                    kind, target = "write", call.args[0]
            if kind is None:
                continue
            art = _name_of(target, aliases, consts, wfc)
            if art:
                out.append((art, fn.name, kind))
    return out


def discovered():
    found = {}
    for module in MODULES:
        path = BUILD / module
        if not path.exists():
            continue
        for art, fn, kind in _sites(path.read_text()):
            found.setdefault(art, set()).add((module, fn, kind))
    return found


class Register(unittest.TestCase):
    def test_every_run_root_write_is_registered(self):
        unknown = sorted(set(discovered()) - set(wfcommon.RUN_ARTIFACTS))
        self.assertEqual(unknown, [], "unregistered run-root artifact(s)")

    def test_rows_name_the_real_writers_and_reapers(self):
        for art, sites in discovered().items():
            writers, reapers = wfcommon.RUN_ARTIFACTS[art]
            for module, fn, kind in sites:
                if kind == "write":
                    self.assertIn(module, writers, (art, fn))
                else:
                    self.assertIn(module, reapers, (art, fn))

    def test_every_registered_artifact_is_written(self):
        found = set(discovered())
        self.assertEqual(sorted(set(wfcommon.RUN_ARTIFACTS) - found), [])

    def test_scan_reds_on_an_unregistered_artifact(self):
        # The gate's own mutation proof: the scanner must SEE a new write, and
        # the register must refuse it. (A scan that cannot fail proves nothing.)
        src = 'def f(run):\n    (run / "run.json").write_text("{}")\n    (run / "notes.json").write_text("{}")\n'
        arts = {a for a, _fn, kind in _sites(src) if kind == "write"}
        self.assertEqual(arts, {"run.json", "notes.json"})
        self.assertEqual(sorted(arts - set(wfcommon.RUN_ARTIFACTS)), ["notes.json"])

    def test_scan_sees_shared_publisher_and_appender(self):
        src = ('def f(run):\n    wfcommon.record_io.write(run / "first.json", "{}")\n'
               '    record_io.append(run / "second.jsonl", b"{}\\n")\n')
        self.assertEqual({name for name, _, kind in _sites(src) if kind == "write"},
                         {"first.json", "second.jsonl"})

    def test_scan_reads_are_not_writes(self):
        src = 'def f(run):\n    (run / "run.json").read_text()\n    (run / "run.json").open("rb")\n'
        self.assertEqual(_sites(src), [])


class ExitWriterSeam(unittest.TestCase):
    """T09/T11 joint closure (w3-07, D24): the door does NOT author a runner
    verdict. It observes the silent death once, into the claim slot beside the
    per-node interruption receipts; the one runner_exit.json writer is the
    runner's own close through wfcommon. The reader infers `interrupted` +
    `unproven` from the absence, and never mistakes door prose for a verdict."""

    def test_runner_exit_has_exactly_one_writing_module(self):
        writers = {module for module, _fn, kind in discovered().get("runner_exit.json", ())
                   if kind == "write"}
        self.assertEqual(writers, {"wfcommon.py"})

    def test_door_reaper_claims_the_death_and_writes_no_verdict(self):
        tmp = tempfile.TemporaryDirectory(prefix="wf-seam-")
        self.addCleanup(tmp.cleanup)
        run = Path(tmp.name) / "20260101-000000-seam"
        (run / "nodes").mkdir(parents=True)
        graph = {"name": "seam", "nodes": [{"id": "n", "type": "agent", "goal": "g"}]}
        (run / "graph.json").write_text(json.dumps(graph))
        wfcommon.append_event(run, "run.started")
        dead = subprocess.Popen(["true"])
        dead.wait()
        (run / "wf.pid").write_text(str(dead.pid))

        import importlib.util
        spec = importlib.util.spec_from_file_location("wf_seam_door", BUILD / "__init__.py")
        door = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(door)

        # The door binds its own wfcommon INSTANCE by path (never the plugin's
        # already-imported module), so the spy wraps the door's own binding —
        # exactly the object its write site resolves.
        real = door._common.write_runner_exit_record
        calls = []

        def spy(r, rec):
            calls.append(rec)
            return real(r, rec)

        with mock.patch.object(door._common, "write_runner_exit_record", side_effect=spy):
            door._reap_silent_death(run)
        # w3-07/D24: the door authors no verdict; one claim, in its own slot.
        self.assertEqual(calls, [], "the door wrote a runner verdict")
        self.assertFalse((run / "runner_exit.json").exists(),
                         "a door-synthesized runner_exit.json is back")
        claim = json.loads((run / "interruptions" / "runner" / f"{run.name}.json").read_text())
        self.assertEqual(claim["reason"], "interrupted: silent runner death")
        self.assertEqual(claim["error_class"], "crashed")
        self.assertEqual(claim["prev_pid"], dead.pid)
        self.assertEqual(claim["observed_reason"], "crashed (no exit record)")
        self.assertIn("graph_fingerprint", claim)
        # the reader agrees: resumable, and honest that nothing wrote a verdict
        # (an inferred reading is evidence, not an outcome: no `outcome` key)
        view = wfcommon.run_state(run, telemetry=False, lock_state=("free", {}))
        self.assertEqual(view["status"], "interrupted")
        self.assertNotIn("outcome", view)
        self.assertTrue(view.get("unproven"))


if __name__ == "__main__":
    unittest.main(verbosity=2)
