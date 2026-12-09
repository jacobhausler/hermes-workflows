#!/usr/bin/env python3
"""est-sy342.74 — the lane delete-fence (core pre_tool_call veto). RED at
origin/main: pre_tool_call is not on the shipped hook surface, so a workflow
child's `rm -rf <worktree>/../../*` (the 2026-12-08 incident shape) passed
through and erased operator state.

The cure (owner ruling, option (a)): register pre_tool_call and, for
workflow-sourced sessions only (the runner pins HERMES_WF_RUN_DIR on every
child and grants the node's own writable root as HERMES_WRITE_SAFE_ROOT_EXTRA),
refuse a delete verb (rm, git clean, find -delete, shutil.rmtree) whose target
carries a '..' chain, a wildcard, a shell variable, is home-relative, or
resolves outside that root. NON-WORKFLOW sessions are untouched. The fence is
a guard, not a sandbox: text-matching over shell prose, fail-open on parse
ambiguity.

Run: python3 tests/test_lane_delete_fence_sy342_74.py
"""
import importlib.util, os, re, shutil, sys
from pathlib import Path

BUILD = Path(os.environ.get("WF_TEST_BUILD") or Path(__file__).parent)
if os.environ.get("WF_TEST_BUILD") and not (BUILD / "fake").exists():
    raise SystemExit("WF_TEST_BUILD names a tests/ dir (this test reads fixtures under it); got " + str(BUILD))

ROOT = BUILD.parent
HOME = ROOT / "home-sy34274"
os.environ["HERMES_HOME"] = str(HOME)
os.environ["WF_RUNS_ROOT"] = str(HOME / "workflows")
sys.path.insert(0, str(ROOT))
sys.path.insert(0, "/opt/hermes")

spec = importlib.util.spec_from_file_location("wf_door_sy34274", ROOT / "__init__.py")
door = importlib.util.module_from_spec(spec)
spec.loader.exec_module(door)
import wf_test_isolation as _iso71; _iso71.install(door)  # #71 r5: settings-root pin beside the env pin

ok = True
def check(label, cond, detail=""):
    global ok
    print(("PASS " if cond else "FAIL ") + label + ("" if cond or not detail else f"  {detail}"))
    ok = ok and bool(cond)

shutil.rmtree(HOME, ignore_errors=True)
HOME.mkdir(parents=True)
RUN = HOME / "run"                       # the pinned HERMES_WF_RUN_DIR
WD = RUN / "work" / "node"               # the pinned writable root (ROOT_EXTRA, TERMINAL_CWD)
(WD / "scratch").mkdir(parents=True)
(WD / ".git").write_text("gitdir: /nowhere\n")  # the root IS a repo, for the git-clean legs
OP = HOME / "operator-state"             # operator tree OUTSIDE the run dir
(OP / "repo" / ".git").mkdir(parents=True)
OP.joinpath("squad_door.py").write_text("# operator state\n")

_SAVED = {k: os.environ.get(k) for k in ("HERMES_WF_RUN_DIR", "HERMES_WRITE_SAFE_ROOT_EXTRA", "TERMINAL_CWD")}
os.environ["HERMES_WF_RUN_DIR"] = str(RUN)
os.environ["HERMES_WRITE_SAFE_ROOT_EXTRA"] = str(WD)
os.environ["TERMINAL_CWD"] = str(WD)

def fence(command, **extra):
    f = getattr(door, "_lane_delete_fence", None)
    if f is None:
        return None
    return f(tool_name="terminal", args={"command": command, **extra})

def refused(command, **extra):
    r = fence(command, **extra)
    return isinstance(r, dict) and r.get("action") == "block" and bool(r.get("message"))

try:
    # ---- A: the hook is on the shipped surface, declared, and registers ------
    surface = dict(door._hook_surface())
    check("A1 pre_tool_call is on the plugin hook surface",
          callable(getattr(door, "_lane_delete_fence", None))
          and surface.get("pre_tool_call") is door._lane_delete_fence)
    ytxt = (ROOT / "plugin.yaml").read_text(encoding="utf-8")
    check("A2 plugin.yaml declares pre_tool_call in provides_hooks",
          re.search(r"(?m)^\s*-\s+pre_tool_call\b", ytxt))

    class _StubCtx:
        def __init__(self): self.hooks = []
        def register_skill(self, *a, **k): pass
        def register_tool(self, *a, **k): pass
        def register_command(self, *a, **k): pass
        def register_hook(self, name, fn): self.hooks.append(name)
    _prev = door._CTX
    try:
        _c = _StubCtx(); door.register(_c)
        check("A3 register() registers pre_tool_call through the gated loop (count still from config)",
              "pre_tool_call" in _c.hooks and _c.hooks == door._hook_allowlist()
              and _c.hooks == [h for h, _f in door._hook_surface()])
    finally:
        door._CTX = _prev

    # ---- B: the incident shapes are refused (pins in force) ------------------
    msg = fence("rm -rf ../../*") or {}
    mtext = msg.get("message", "") if isinstance(msg, dict) else ""
    check("B1 refuses `rm -rf ../../*` (the 2026-12-08 incident shape)", refused("rm -rf ../../*"))
    check("B1b the refusal names the writable root and the offending target",
          str(WD) in mtext and "../../*" in mtext, mtext[:160])
    check("B2 refuses `rm -rf <operator-root>/*` (absolute, outside the root)",
          refused("rm -rf " + str(OP) + "/*"))
    check("B3 refuses `rm -rf ../secrets` (plain dot-dot, no wildcard)",
          refused("rm -rf ../secrets"))
    check("B4 refuses `rm -rf $HOME/.cache/*` (variable + wildcard)",
          refused("rm -rf $HOME/.cache/*"))
    check("B5 refuses `sudo rm -rf /` (verb behind a wrapper)", refused("sudo rm -rf /"))
    check("B6 refuses `cd x && rm -rf ../../*` (verb in a later segment)",
          refused("cd x && rm -rf ../../*"))
    check("B7 refuses `find ../.. -type f -delete`", refused("find ../.. -type f -delete"))
    check("B8 refuses `git -C ../.. clean -fdx`", refused("git -C ../.. clean -fdx"))
    check("B9 refuses bare `git clean -fdx` whose repo resolves outside the root",
          refused("git clean -fdx", workdir=str(OP / "repo")))
    check("B10 refuses `shutil.rmtree('../..')` in a python -c payload",
          refused("python3 -c \"import shutil; shutil.rmtree('../..')\""))
    check("B11 refuses `shutil.rmtree(target)` (variable target)",
          refused("python3 -c \"import shutil; shutil.rmtree(target)\""))
    check("B12 refuses `rm -rf ~/*` (home-relative target)", refused("rm -rf ~/*"))
    check("B13 refuses `sh -c 'rm -rf ../../*'` (verb inside a compound payload)",
          refused("sh -c 'rm -rf ../../*'"))
    check("B14 refuses `rm -rf \"src/..\"` (quoted dot-dot via naive fallback)",
          refused("rm -rf \"src/.."))

    # ---- C: own-scratch deletions still ride ---------------------------------
    check("C1 allows `rm -rf ./scratch/junk` (literal, inside the root)",
          not refused("rm -rf ./scratch/junk"))
    check("C2 allows `rm -rf <root>/junk` (absolute, inside the root)",
          not refused("rm -rf " + str(WD) + "/junk"))
    check("C3 allows `find ./scratch -name '*.pyc' -delete` (in-root root, pattern arg)",
          not refused("find ./scratch -name '*.pyc' -delete"))
    check("C4 allows bare `git clean -fdx` when the repo IS the root",
          not refused("git clean -fdx"))
    check("C5 allows `grep rm notes.txt` (rm not at command position)",
          not refused("grep rm notes.txt"))
    check("C6 allows `git status` (no delete verb)", not refused("git status"))
    check("C7 allows `rm -rf ./scratch/\"oops` (parse-ambiguous fails OPEN)",
          not refused("rm -rf ./scratch/\"oops"))

    # ---- D: blast radius: workflow-sourced sessions only ---------------------
    os.environ.pop("HERMES_WF_RUN_DIR", None)
    check("D1 non-workflow session is untouched (`rm -rf ../../*` rides)",
          fence("rm -rf ../../*") is None)
    os.environ["HERMES_WF_RUN_DIR"] = str(RUN)
    check("D2 other tools are untouched",
          door._lane_delete_fence(tool_name="write_file", args={"content": "x"}) is None)
    check("D3 junk payloads fail open",
          door._lane_delete_fence(tool_name="terminal", args=None) is None
          and door._lane_delete_fence(tool_name="terminal", args={"command": "   "}) is None
          and door._lane_delete_fence() is None)
finally:
    for k, v in _SAVED.items():
        if v is None: os.environ.pop(k, None)
        else: os.environ[k] = v
    shutil.rmtree(HOME, ignore_errors=True)

print("ALL PASS" if ok else "FAILURES PRESENT")
sys.exit(0 if ok else 1)
