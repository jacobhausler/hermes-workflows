#!/usr/bin/env python3
"""est-sy342.74 — the lane delete-fence (core pre_tool_call veto). RED at
origin/main: pre_tool_call is not on the shipped hook surface, so a workflow
child's `rm -rf <worktree>/../../*` (the 2026-12-08 incident shape) passed
through and erased operator state.

The cure (owner ruling, option (a)): register pre_tool_call and, for
workflow-sourced sessions only, refuse a delete verb (rm, git clean,
find -delete, shutil.rmtree) whose target carries a '..' chain, a wildcard, a
shell variable, is home-relative, or resolves outside the node's own writable
root. The workflow gate is the SESSION, not the process env: on the
gateway-served route the hook runs inside the one gateway process, whose env
carries no HERMES_WF_* pins (core agent/session_client_env.py drops HERMES_*
names), so the hook resolves its session_id through the same title join the
metrics path uses — the sessions row titled
`wf:<run_id>:<node>[:<i>]:<tail>#a<attempt>` — to the run dir and the node's
work dir. The runner's spawn pins (HERMES_WF_RUN_DIR +
HERMES_WRITE_SAFE_ROOT_EXTRA) ride as a second source for CLI-spawned,
non-gateway children. An unresolvable session rides: NON-WORKFLOW sessions are
untouched. The fence is a guard, not a sandbox: text-matching over shell prose,
fail-open on parse ambiguity. A `background: true` call is refused by the same
law — the flag must not launder the incident command past the veto.

est-sy342.103 (the #905 follow-up row) closes the named bypass classes with
the same refusal shape — section E: cd-tracked frames (`cd .. && rm x`),
`find -exec rm`, `rsync --delete`, and the execute_code tool leg — and names
the classes that cannot be closed soundly in the section comment beside the
fence, never papers them over.

est-o6h56 (section F) pins the read-only node veto: a node declaring
`read_only: true` may call only `wfcommon.READ_ONLY_TOOLS` (read/search), every
other tool name is refused at the tool layer, an ordinary node and the operator
session are untouched, the validator admits only a boolean on an agent node,
and a profile-delegated read_only node whose target profile cannot load this
plugin is refused at the door (`read_only_unsupported`).

Run: python3 tests/test_lane_delete_fence_sy342_74.py
"""
import importlib.util, json, os, re, shutil, sqlite3, sys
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

# ---- served-route fixture: a gateway-served lane child (the 2026-12-09 ruling) --
# The gateway process carries NO HERMES_WF_* pins; the child is identified only by
# its sessions row title — the same title join the metrics path uses — and by its
# committed node records under a findable run dir.
RUNID = "r-sy34274"
SRUN = HOME / "workflows" / RUNID           # WF_RUNS_ROOT names this root
SWD = SRUN / "work" / "node"                # the SESSION-derived writable root
(SWD / "scratch").mkdir(parents=True)
(SWD / "build").mkdir()
(SRUN / "work" / "aliasnode").mkdir(parents=True)
(SRUN / "run.json").write_text("{}\n")
(SRUN / "nodes").mkdir(parents=True, exist_ok=True)
CHILD_SKEY = "wf:%s:node:abcdef01.234567" % RUNID
ALIAS_SKEY = "wf:%s:~f0e1d2c3b4a5968778695a4b3c2d1e0f1029384756abcdef:0123456.789abc" % RUNID
(SRUN / "nodes" / "node.json").write_text(json.dumps({"id": "node", "skey": CHILD_SKEY}) + "\n")
(SRUN / "nodes" / "aliasnode.json").write_text(json.dumps({"id": "aliasnode", "skey": ALIAS_SKEY}) + "\n")
_sdb = sqlite3.connect(HOME / "state.db")
_sdb.execute("create table sessions (id text primary key, title text)")
_sdb.executemany("insert into sessions (id, title) values (?, ?)", [
    ("local-child", CHILD_SKEY + "#a0"),
    ("local-alias", ALIAS_SKEY + "#a1"),
    ("local-orphan", "wf:r-missing:node:abcdef01.234567#a0"),
    ("local-op", "operator console"),
])
_sdb.commit()
_sdb.close()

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

def fence_s(command, sid, **extra):
    """The served-route call: the hook driven with a session_id and NO HERMES_WF_*
    env — the real shape of a gateway-served lane child's tool call."""
    f = getattr(door, "_lane_delete_fence", None)
    if f is None:
        return None
    return f(tool_name="terminal", args={"command": command, **extra}, session_id=sid)

def refused_s(command, sid, **extra):
    r = fence_s(command, sid, **extra)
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

    # ---- S: the served route — session identity, EMPTY HERMES_WF_* env -------
    # Blocker 1 (operator ruling 2026-12-09): on the gateway-served route the
    # hook's process is the one gateway and carries none of the runner's pins,
    # so the fence must open on the SESSION the hook names, not on os.environ.
    for _k in ("HERMES_WF_RUN_DIR", "HERMES_WRITE_SAFE_ROOT_EXTRA", "TERMINAL_CWD"):
        os.environ.pop(_k, None)
    m_s = fence_s("rm -rf ../../*", "local-child") or {}
    m_s_text = m_s.get("message", "") if isinstance(m_s, dict) else ""
    check("S1 served route: session_id resolves the workflow child — refuses the incident shape",
          refused_s("rm -rf ../../*", "local-child"))
    check("S1b the served-route refusal names the SESSION-DERIVED node work dir",
          str(SWD) in m_s_text, m_s_text[:160])
    check("S2 served route: refuses `rm -rf <operator-root>/*` (absolute, outside the derived root)",
          refused_s("rm -rf " + str(OP) + "/*", "local-child"))
    check("S3 served route: own-scratch delete still rides (absolute, inside the derived root)",
          not refused_s("rm -rf " + str(SWD / "scratch"), "local-child"))
    check("S4 served route: '..' refused regardless of cwd (no TERMINAL_CWD, no workdir — do not guess the gateway's)",
          refused_s("rm -rf ../../*", "local-child") and refused_s("rm -rf ..", "local-child"))
    check("S4b served route: '..' refused even when the target resolves back inside the root",
          refused_s("rm -rf ../node", "local-child", workdir=str(SWD)))
    m_a = fence_s("rm -rf ../../*", "local-alias") or {}
    check("S5 alias node segment resolves through the committed node record (same title join)",
          isinstance(m_a, dict) and m_a.get("action") == "block"
          and str(SRUN / "work" / "aliasnode") in m_a.get("message", ""), str(m_a)[:160])
    check("S6 unresolvable workflow session rides (fail-open): wf: title, no run dir",
          not refused_s("rm -rf ../../*", "local-orphan"))
    check("S7 the operator's own session is never fenced (plain title, empty env)",
          not refused_s("rm -rf ../../*", "local-op"))
    check("BG2 served route: background: True refuses too (no background exemption on either gate source)",
          refused_s("rm -rf ../../*", "local-child", background=True))
    # S9 (B1, HOLD 7557220148): the served route with the process cwd OUTSIDE
    # the session root (the gateway's own cwd — no workdir, no TERMINAL_CWD):
    # `find <abs in-root> -exec rm {} +` is the ordinary lane shape and MUST
    # ride. '{}' is find's per-match placeholder, not a path: it must never be
    # resolved against the hook's cwd. An out-of-root starting point is still
    # refused — and the refusal must name the STARTING POINT, not the
    # placeholder (the placeholder reason is the B1 regression).
    _s9_cwd = os.getcwd()
    os.chdir(OP)  # gateway-shaped frame: cwd outside the session-derived root
    try:
        m_b1 = fence_s("find " + str(SWD / "build") + " -name '*.o' -exec rm {} +", "local-child") or {}
        check("S9 served route: `find <root>/build -name *.o -exec rm {} +` rides ('{}' is a placeholder, not a target)",
              not (isinstance(m_b1, dict) and m_b1.get("action") == "block"), str(m_b1)[:200])
        check("S9b served route: the ';' form rides too",
              not refused_s("find " + str(SWD / "build") + " -name '*.o' -exec rm {} ;", "local-child"))
        check("S9c served route: `-exec rm -- {} +` rides (after --, only the placeholder)",
              not refused_s("find " + str(SWD / "build") + " -name x -exec rm -- {} +", "local-child"))
        check("S9d served route: `-execdir`/`-ok` arms ride too (same arm serves them)",
              not refused_s("find " + str(SWD / "build") + " -execdir rm {} ;", "local-child")
              and not refused_s("find " + str(SWD / "build") + " -ok rm {} ;", "local-child"))
        m_b1e = fence_s("find " + str(SWD / "build") + " -exec rm {}/junk ;", "local-child") or {}
        check("S9e served route: an operand with '{}' embedded rides (never resolved as a target)",
              not (isinstance(m_b1e, dict) and m_b1e.get("action") == "block"), str(m_b1e)[:200])
        m_b1r = fence_s("find /etc -exec rm {} ;", "local-child") or {}
        check("S9f served route: out-of-root starting point still refused, naming the STARTING POINT",
              isinstance(m_b1r, dict) and m_b1r.get("action") == "block"
              and "writable root" in m_b1r.get("message", "")
              and m_b1r.get("message", "").split(".")[0].endswith(": /etc"), str(m_b1r)[:200])
        check("S9g served route: a '{}' EMBEDDED in an escaping shape is still refused",
              refused_s("find " + str(SWD / "build") + " -exec rm {}/../x ;", "local-child"))
    finally:
        os.chdir(_s9_cwd)
    os.environ["HERMES_WF_RUN_DIR"] = str(RUN)
    os.environ["HERMES_WRITE_SAFE_ROOT_EXTRA"] = str(WD)
    os.environ["TERMINAL_CWD"] = str(WD)
    check("S8 env pins remain a second source: pins in force fence a child whose session row says non-workflow",
          refused_s("rm -rf ../../*", "local-op"))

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
    check("BG1 refuses the incident shape with background: True (the ruling's command is not laundered by the flag)",
          refused("rm -rf ../../*", background=True))
    check("BG3 background: True does not blanket-refuse (literal in-root delete rides)",
          not refused("rm -rf ./scratch/junk", background=True))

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

    # ---- E: est-sy342.103 — the named bypass classes refuse with the same shape
    def fence_code(code, **extra):
        f = getattr(door, "_lane_delete_fence", None)
        if f is None:
            return None
        r = f(tool_name="execute_code", args={"code": code, **extra})
        return r if isinstance(r, dict) and r.get("action") == "block" and r.get("message") else None
    check("E1 refuses `cd .. && rm -rf secrets` (cd tracked: the frame moved, the target escapes)",
          refused("cd .. && rm -rf secrets"))
    check("E1b `cd scratch && rm -rf ./junk` rides (tracked frame stays inside the root)",
          not refused("cd scratch && rm -rf ./junk"))
    check("E1c refuses `cd /etc && rm -rf passwd` (absolute frame outside the root)",
          refused("cd /etc && rm -rf passwd"))
    check("E1d `cd $X && rm -rf y` fails OPEN (untrackable frame: shape checks only)",
          not refused("cd $X && rm -rf y"))
    check("E2 refuses `find ../secrets -name x -exec rm {} ;` (the -exec rm leg)",
          refused("find ../secrets -name x -exec rm {} ;"))
    check("E2b refuses `find . -exec rm -rf /etc {} ;` (literal arg of the exec'd rm)",
          refused("find . -exec rm -rf /etc {} ;"))
    check("E2c `find ./scratch -exec grep -l q {} ;` rides (non-delete verb)",
          not refused("find ./scratch -exec grep -l q {} ;"))
    check("E3 refuses `rsync -a --delete ./ /opt/data/` (destination outside the root)",
          refused("rsync -a --delete ./ /opt/data/"))
    check("E3b refuses `rsync -a --delete ../outside/ ./dst/` ('..' source)",
          refused("rsync -a --delete ../outside/ ./dst/"))
    check("E3c `rsync -a ./src/ ./dst/` rides (no --delete flag, nothing deletes)",
          not refused("rsync -a ./src/ ./dst/"))
    check("E4 execute_code refuses `shutil.rmtree(\"../x\")` (the tool leg the fence ignored)",
          fence_code("import shutil\nshutil.rmtree(\"../x\")") is not None)
    check("E4b execute_code refuses `shutil.rmtree(target)` (variable target)",
          fence_code("shutil.rmtree(target)") is not None)
    check("E4c execute_code rides an absolute in-root literal delete",
          fence_code("import shutil\nshutil.rmtree(\"" + str(WD) + "/junk\")") is None)
    check("E4d execute_code rides plain python (delete prose inside a string)",
          fence_code("print('git clean -fdx ../build')") is None)
    check("E4e execute_code junk payloads fail open like the terminal leg",
          door._lane_delete_fence(tool_name="execute_code", args=None) is None
          and door._lane_delete_fence(tool_name="execute_code", args={"code": "   "}) is None)
    check("E5 the bypass-class refusal carries the same shape and names the root",
          (fence("cd .. && rm -rf secrets") or {}).get("action") == "block"
          and str(WD) in (fence("cd .. && rm -rf secrets") or {}).get("message", ""))

    # ---- F: est-o6h56 read_only node surface (pre_tool_call veto) -------------
    # A node declaring read_only:true spawns with the frozen read/search surface
    # (wfcommon.READ_ONLY_TOOLS); the same pre_tool_call hook refuses every other
    # tool name. Ordinary nodes and non-workflow sessions are untouched.
    (SRUN / "graph.json").write_text(json.dumps({"nodes": [
        {"id": "node", "type": "agent", "goal": "g", "read_only": True},
        {"id": "aliasnode", "type": "agent", "goal": "g"},
    ]}) + "\n")
    def hook(tool, sid=None, **args):
        return door._lane_delete_fence(tool_name=tool, args=args, session_id=sid)
    def blocked(r):
        return isinstance(r, dict) and r.get("action") == "block" and bool(r.get("message"))
    check("F1 served read_only child: write_file refuses at the tool layer",
          blocked(hook("write_file", "local-child", path="x.py", content="x")))
    check("F1b patch refused", blocked(hook("patch", "local-child", path="a.py",
                                            old_string="a", new_string="b")))
    check("F1c terminal refused", blocked(hook("terminal", "local-child", command="echo hi")))
    check("F1d execute_code refused", blocked(hook("execute_code", "local-child", code="print(1)")))
    check("F1e delegate_task refused (no subagent bypass)",
          blocked(hook("delegate_task", "local-child", goal="x")))
    check("F1f mutation-adjacent tools refused (memory, cronjob_manage, skill_manage)",
          all(blocked(hook(t, "local-child")) for t in ("memory", "cronjob_manage", "skill_manage")))
    check("F2 read/search tools still work (read_file/search_files/web_search/web_extract/lcm_grep)",
          all(hook(t, "local-child", path="x") is None
              for t in ("read_file", "search_files", "web_search", "web_extract", "lcm_grep")))
    _m = (hook("write_file", "local-child", path="x") or {}).get("message", "")
    check("F3 refusal names the node and the surface",
          "read-only" in _m and "node" in _m and "read_file" in _m)
    check("F6 unknown tool name is refused on a read_only node (allowlist, not a denylist)",
          blocked(hook("some_future_tool", "local-child")))
    check("F4 ordinary node (no read_only flag) untouched: write_file rides",
          hook("write_file", "local-alias", path="x.py", content="x") is None)
    check("F5 operator session untouched",
          hook("write_file", "local-op", path="x.py", content="x") is None)
    # CLI-spawned (non-gateway) child: the runner pins RUN_DIR + STEER_NODE.
    (RUN / "graph.json").write_text(json.dumps({"nodes": [
        {"id": "node", "type": "agent", "goal": "g", "read_only": True},
        {"id": "plain", "type": "agent", "goal": "g"},
    ]}) + "\n")
    _old_sn = os.environ.get("HERMES_WF_STEER_NODE")
    try:
        os.environ["HERMES_WF_STEER_NODE"] = "node"
        check("F7 CLI-spawned read_only child (env pins) refuses write_file",
              blocked(door._lane_delete_fence(tool_name="write_file", args={"path": "x.py"})))
        os.environ["HERMES_WF_STEER_NODE"] = "plain"
        check("F7b CLI-spawned ordinary node rides",
              door._lane_delete_fence(tool_name="write_file", args={"path": "x.py"}) is None)
    finally:
        if _old_sn is None:
            os.environ.pop("HERMES_WF_STEER_NODE", None)
        else:
            os.environ["HERMES_WF_STEER_NODE"] = _old_sn
    # grammar: read_only is an agent-only boolean; joins the node fingerprint
    wfc = door._common
    check("F8 validator accepts read_only:true on an agent",
          wfc.validate_graph_errors([{"id": "a", "type": "agent", "goal": "g",
                                      "read_only": True}]) == [])
    _errs = wfc.validate_graph_errors([{"id": "a", "type": "agent", "goal": "g",
                                        "read_only": "yes"}])
    check("F8b non-boolean read_only refused",
          any(e["field"] == "read_only" and "boolean" in e["msg"] for e in _errs))
    _errs = wfc.validate_graph_errors([{"id": "g", "type": "gate", "question": "ok?",
                                        "read_only": True}])
    check("F8c gate refuses read_only by name",
          any(e["field"] == "read_only" and "agent-only" in e["msg"] for e in _errs))
    _errs = wfc.validate_graph_errors([{"id": "e", "type": "echo", "after": [],
                                        "output": "x", "read_only": True}])
    check("F8d echo refuses read_only by name", any(e["field"] == "read_only" for e in _errs))
    check("F8e read_only participates in the node fingerprint",
          wfc.def_hash({"id": "a", "goal": "g"})
          != wfc.def_hash({"id": "a", "goal": "g", "read_only": True}))
    # profile-delegated read_only: target must load the plugin, else typed refusal
    _launcher = wfc.launcher_profile()
    _prof = HOME / "profiles"
    for _name, _plugs in (("offseat", "    - hermes-beads\n"),
                          ("onseat", "    - hermes-workflows\n")):
        (_prof / _name).mkdir(parents=True, exist_ok=True)
        (_prof / _name / "workflow_team.json").write_text(
            json.dumps({"accept_from": [_launcher]}) + "\n")
        (_prof / _name / "config.yaml").write_text(
            "plugins:\n  enabled:\n" + _plugs
            + "model:\n  default: m\n  provider: p\n")
    _r = door._profile_error({"nodes": [{"id": "a", "type": "agent", "goal": "g",
                                         "profile": "offseat", "read_only": True}]})
    check("F9 profile target without the plugin fails closed typed (read_only_unsupported)",
          isinstance(_r, dict)
          and any(e.get("field") == "read_only"
                  and "read_only_unsupported" in e.get("msg", "")
                  for e in _r.get("errors", [])))
    check("F9b profile target that loads the plugin passes the profile gate",
          door._profile_error({"nodes": [{"id": "a", "type": "agent", "goal": "g",
                                          "profile": "onseat", "read_only": True}]}) is None)
finally:
    for k, v in _SAVED.items():
        if v is None: os.environ.pop(k, None)
        else: os.environ[k] = v
    shutil.rmtree(HOME, ignore_errors=True)

print("ALL PASS" if ok else "FAILURES PRESENT")
sys.exit(0 if ok else 1)
