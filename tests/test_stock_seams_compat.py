#!/usr/bin/env python3
"""Stock-seams compatibility probe — plugin default / site config / core patch.

THE QUESTION THIS FILE ANSWERS: what does this plugin require from a stock
Hermes install, what is opt-in at the SITE (config.yaml owner settings), and
what is opt-in at the CORE (the optional typed turn-report patch)? Each of the
three layers must degrade to a documented default when the other two are
absent; nothing may require a patched core and nothing may require a site
setting. The 2.7.x contract is: empty site config + unpatched core = the
plugin loads, registers its surface, and every typed signal reads "unknown",
never a fabricated value.

INVENTORY (measured here, not assumed) — the seven surfaces the plugin crosses:
  1. CLI      child spawn argv in wf.py: ``chat --query-file … --oneshot -Q
              --source workflow``; ``--managed`` ONLY after the measured
              ``chat --help`` probe says the bin advertises it (fail-open).
  2. imports  every core import is function-local (module import never touches
              hermes_cli/agent/gateway/toolsets); the private ones are the
              allow-list owned by tests/test_private_core_imports.py.
  3. RPCs     gateway JSON-RPC lives in wake_native.py only: session.resume,
              session.steer, session.interrupt, prompt.submit, prompt.receipt,
              prompt.cancel (plus the socket-verb ``session.interrupt`` in
              wf.py). The door (__init__.py) speaks no RPC itself.
  4. hooks    plugin.yaml declares exactly the names the registrars register;
              all registration flows through one allow-list loop, so an
              operator ``settings.enabled_hooks`` can only restrict.
  5. env      the plugin-owned namespaces (HERMES_WF_*, WORKFLOW_*, UI2_PROOF_*)
              are disjoint from the stock names the plugin reads; every stock
              name is read optionally (no unguarded ``os.environ[...]`` read).
              ``HERMES_QUIET_TURN_REPORT_FILE`` is WRITE-ONLY for the plugin:
              the core writes that file, the runner reads it back.
  6. route    dashboard/plugin_api.py registers RELATIVE paths; core mounts
              them under /api/plugins/hermes-workflows. fastapi absent => the
              module imports and the tool still works (router is None).
  7. patch    the typed turn-report field (``turn_exit_reason``) is optional:
              docs/stock-seams.md is the stock-shape evidence, ``wf.py``'s
              ``_typed_error_class`` returns honest nothing without it, and the
              read model records ``turn_report: untyped``.

FIXTURE vs ACTUAL STOCK — the rule this file is built on:
  * A FIXTURE is something written here to stand in for a stock behaviour (the
    turn-report JSON, a fake ctx for the telemetry gate). Fixtures are labelled
    as such and are DERIVED from a cited repo document; the test re-reads that
    document and fails if the documented shape moved, so a fixture can never
    quietly become the authority.
  * ACTUAL STOCK is only ever read from a real source tree (AST parse of the
    installed core's quiet_single_query.py) and is reported, never asserted —
    a host may legitimately run a patched/deployed core. The measured fact on
    this estate's host is reported as INFO: the deployed core carries the typed
    field, the stock checkouts at v0.23.3 and the fork tip do not.
  * No test here spawns ``hermes``, opens a socket, or writes outside its own
    sandbox: HOME/HERMES_HOME/TMPDIR point into a temporary root that is removed
    on exit, and the launcher's own HERMES_WF_*/WORKFLOW_*/WF_RUNS_ROOT/
    HERMES_SESSION_* identity is stripped before any plugin module loads.

Conventions (repo test style): stdlib only; PASS/FAIL lines; exit 0 = green;
SKIP-reason lines for legs whose precondition is absent (no YAML parser, no
fastapi, no importable core). An empty inventory is a FAIL, never a silent pass.

Run:  python3 tests/test_stock_seams_compat.py   (from the repo root)
"""

import ast
import unittest.mock
import json
import os
import re
import shutil
import sys
import tempfile
import importlib.util
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DOCS = ROOT / "docs"

_ok = True
_passed = 0
_failed = 0


def check(label, cond, detail=""):
    global _ok, _passed, _failed
    if cond:
        _passed += 1
        print("PASS " + label + ("" if not detail else f"  {detail}"))
    else:
        _failed += 1
        _ok = False
        print("FAIL " + label + ("" if not detail else f"  {detail}"))


def info(label):
    print("INFO " + label)


def skip(label):
    print("SKIP-reason: " + label)


# ---------------------------------------------------------------- sandbox
# The env floor MUST be applied before any plugin module is spec-loaded: the
# launching agent's identity (run dir pins, seat knobs, session ids) would
# otherwise be read as the operator's site config by the very code under test.
_STRIP_EXACT = {
    "WF_RUNS_ROOT", "WF_QUOTA_CACHE", "WF_RUN_DEPTH", "WF_RUN_ID",
    "HERMES_PROFILE", "HERMES_WRITE_SAFE_ROOT", "HERMES_WRITE_SAFE_ROOT_EXTRA",
    "HERMES_QUIET_TURN_REPORT_FILE", "TERMINAL_CWD", "HERMES_SESSION_ID",
    "HERMES_SESSION_PLATFORM", "HERMES_UI_SESSION_ID",
}
_STRIP_PREFIX = ("HERMES_WF_", "HERMES_SESSION_", "HERMES_UI_SESSION_",
                 "WORKFLOW_", "UI2_PROOF_", "WF_TEST_")

_BASE = Path(tempfile.mkdtemp(prefix="wf-stock-seams-"))
_HOME = _BASE / "home"
_HOME.mkdir()
_TMP = _BASE / "tmp"
_TMP.mkdir()
_ORIG_ENV = dict(os.environ)


def env_floor(home):
    for k in list(os.environ):
        if k in _STRIP_EXACT or k.startswith(_STRIP_PREFIX):
            del os.environ[k]
    os.environ["HOME"] = str(home)
    os.environ["HERMES_HOME"] = str(home)
    os.environ["TMPDIR"] = str(_TMP)
    os.environ["PYTHONDONTWRITEBYTECODE"] = "1"


env_floor(_HOME)


def make_home(name):
    h = _BASE / name
    h.mkdir(parents=True, exist_ok=True)
    return h


def write_config(home, body):
    (home / "config.yaml").write_text(body, encoding="utf-8")


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, Path(path))
    assert spec is not None and spec.loader is not None, path
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


# ------------------------------------------------------- shipped-file helpers
def shipped_py():
    files = sorted(ROOT.glob("*.py"))
    files += sorted((ROOT / "dashboard").glob("*.py"))
    return files


CORE_TOP = {"hermes_cli", "agent", "gateway", "toolsets", "hermes_yaml",
            "hermes_constants", "approval", "terminal_backends", "cron",
            "providers", "models", "hermes_bootstrap", "hermes_scope"}


def _module_level_imports(tree):
    """(module, lineno) for every import executed at module import time.

    Descends into module-level Try/If/With/For blocks (a guarded eager import
    is still eager) and stops at any function or class body.
    """
    out = []

    def walk(stmts):
        for n in stmts:
            if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                continue
            if isinstance(n, ast.Import):
                out.extend((a.name, n.lineno) for a in n.names)
            elif isinstance(n, ast.ImportFrom):
                out.append((n.module or "", n.lineno))
            elif isinstance(n, (ast.If, ast.Try, ast.With, ast.For, ast.While)):
                walk(n.body)
                walk(getattr(n, "orelse", []) or [])
                walk(getattr(n, "finalbody", []) or [])
                for h in getattr(n, "handlers", []) or []:
                    walk(h.body)

    walk(tree.body)
    return out


# =================================================================== S1 static
print("== S1 inventory: what the plugin crosses, read from the shipped bytes")

# --- 1. CLI spawn contract appear in wf.py as one list literal -------------
wf_src = (ROOT / "wf.py").read_text(encoding="utf-8")
wf_tree = ast.parse(wf_src)
spawn_lists = [
    [e.value for e in n.elts if isinstance(e, ast.Constant) and isinstance(e.value, str)]
    for n in ast.walk(wf_tree)
    if isinstance(n, ast.List)
    and any(isinstance(e, ast.Constant) and e.value == "--query-file" for e in n.elts)
    and any(isinstance(e, ast.Constant) and e.value == "chat" for e in n.elts)
]
check("1 spawn argv list literal found (routed + unrouted variants only)",
      1 <= len(spawn_lists) <= 2, f"found={len(spawn_lists)}")
if spawn_lists:
    need = ["chat", "--query-file", "--oneshot", "-Q", "--source", "workflow"]
    for i, argv in enumerate(spawn_lists):
        check(f"1 spawn argv variant {i} carries the stock -Q one-shot contract verbatim",
              all(t in argv for t in need), f"argv={argv}")
        check(f"1 spawn argv variant {i} has no --managed "
              "(capability-probed, appended only when measured)",
              "--managed" not in argv)

managed_probe = re.search(r"_managed = _child_managed_requested\(meta\)\s*\n", wf_src)
managed_append = re.search(r"if _managed:\s*\n\s*cmd \+= \[\"--managed\"\]", wf_src)
check("1 --managed is appended only behind the measured probe "
      "(decision computed before prompt assembly, flag added only inside `if _managed:`)",
      bool(managed_probe) and bool(managed_append)
      and len(re.findall(r"cmd \+= \[\"--managed\"\]", wf_src)) == 1)

# --- 2. imports: nothing core-ward at module import time -------------------
eager = []
for p in shipped_py():
    try:
        tree = ast.parse(p.read_text(encoding="utf-8", errors="replace"))
    except SyntaxError as e:
        check(f"2 {p.name} parses", False, str(e))
        continue
    for mod, line in _module_level_imports(tree):
        top = (mod or "").split(".")[0]
        if top in CORE_TOP:
            eager.append((p.name, line, mod))
check("2 no shipped module imports the core at module import time "
      "(every core import is function-local)", not eager, str(eager[:6]))
n_lazy = len(re.findall(r"^\s+(?:from|import) (?:hermes_cli|agent|gateway|toolsets|hermes_yaml|hermes_constants)",
                        "\n".join(p.read_text(encoding="utf-8", errors="replace")
                                  for p in shipped_py()), re.M))
info(f"function-local core import sites: {n_lazy}")

# --- 3. RPCs: one guarded client module, six methods ----------------------
wn_src = (ROOT / "wake_native.py").read_text(encoding="utf-8")
rpc_methods = set(re.findall(r"(?:client\.rpc|_rpc)\(\s*\"([a-z_.]+)\"", wn_src))
socket_verbs = set(re.findall(r"\"verb\":\s*\"([a-z_.]+)\"", wf_src))
EXPECTED_RPC = {"session.resume", "session.steer", "session.interrupt",
                "prompt.submit", "prompt.receipt", "prompt.cancel"}
check("3 RPC surface is exactly the documented gateway method set",
      rpc_methods == EXPECTED_RPC, f"seen={sorted(rpc_methods)}")
check("3 the only socket verb the runner sends is session.interrupt",
      socket_verbs == {"session.interrupt"}, f"seen={sorted(socket_verbs)}")
door_src = (ROOT / "__init__.py").read_text(encoding="utf-8")
check("3 the door (__init__.py) opens no gateway RPC of its own",
      not re.search(r"(?:client\.rpc|_rpc)\(\s*\"(?:session|prompt)\.", door_src))

# --- 4. hooks: manifest declares exactly what the registrars register -----
pl_text = (ROOT / "plugin.yaml").read_text(encoding="utf-8")
m = re.search(r"^provides_hooks:\n((?:[ \t]+-.*\n|[ \t]+#.*\n|(?:\s*\n))*)", pl_text, re.M)
manifest_hooks = []
if m:
    for ln in m.group(1).splitlines():
        s = ln.strip()
        if s.startswith("- "):
            manifest_hooks.append(re.split(r"[\s#]", s[2:].strip(), 1)[0])
check("4 plugin.yaml declares a hook list", bool(manifest_hooks),
      f"{len(manifest_hooks)} names")

door = load("_seams_door", ROOT / "__init__.py")
src_hooks = {h for h, _fn in door._hook_surface()}
src_hooks |= set(door._orphan_watch.HOOKS)
tel_src = (ROOT / "node_telemetry.py").read_text(encoding="utf-8")
src_hooks |= set(re.findall(r"register_hook\(\s*\"([a-z_]+)\"", tel_src))
check("4 manifest hook list == the source registration surface (both directions)",
      set(manifest_hooks) == src_hooks and len(manifest_hooks) == len(set(manifest_hooks)),
      f"manifest-only={sorted(set(manifest_hooks) - src_hooks)} "
      f"source-only={sorted(src_hooks - set(manifest_hooks))}")
info(f"hooks: {len(src_hooks)} names")

# --- 5. env: stock names are read optionally, never required -------------
STOCK_NS = re.compile(r"^HERMES_(?!WF_)|^(HOME|PATH|TMPDIR|TERMINAL_CWD)$")


def _os_environ_subscripts(tree, source):
    """(name, lineno, is_write) for literal ``os.environ["NAME"]`` subscripts.

    AST-based on purpose: the same text inside a docstring/comment is prose,
    not a read (wfcommon.py documents the pattern in a docstring).
    """
    out = []
    for n in ast.walk(tree):
        if not isinstance(n, ast.Subscript) or not isinstance(n.slice, ast.Constant):
            continue
        if not isinstance(n.slice.value, str):
            continue
        v = n.value
        if (isinstance(v, ast.Attribute) and v.attr == "environ"
                and isinstance(v.value, ast.Name) and v.value.id == "os"):
            out.append((n.slice.value, n.lineno, isinstance(n.ctx, ast.Store)))
    return out


unguarded = []
for p in shipped_py():
    tree = ast.parse(p.read_text(encoding="utf-8", errors="replace"))
    for name, line, is_write in _os_environ_subscripts(tree, p.name):
        if not is_write and STOCK_NS.search(name):
            unguarded.append(f"{p.name}:{line}:{name}")
check("5 no unguarded os.environ[...] read of a stock-owned variable "
      "(every stock name is read with a default)",
      not unguarded, str(unguarded[:6]))
check("5 HERMES_QUIET_TURN_REPORT_FILE is write-only for the plugin "
      "(core writes the record; the runner reads the file, never the env)",
      not re.search(r"os\.environ(?:\.get\(|\[)\s*[\"']HERMES_QUIET_TURN_REPORT_FILE",
                    "".join(p.read_text(encoding="utf-8", errors="replace")
                            for p in shipped_py())))
check("5 the spawn env names HERMES_QUIET_TURN_REPORT_FILE (the child contract)",
      "HERMES_QUIET_TURN_REPORT_FILE=str(report_path)" in wf_src)

# --- 6. route: relative plugin paths, optional fastapi --------------------
api_src = (ROOT / "dashboard" / "plugin_api.py").read_text(encoding="utf-8")
routes = re.findall(r"@router\.(?:get|post)\(\s*\"([^\"]+)\"", api_src)
check("6 dashboard routes are mounted-relative (no hardcoded plugin prefix)",
      bool(routes) and all(r.startswith("/") and "api/plugins" not in r for r in routes),
      str(routes))
check("6 fastapi is optional: import guarded, router None on absence",
      bool(re.search(r"try:\s*\n\s*from fastapi import.*\n\s*router = APIRouter\(\)\s*\n"
                     r"except ImportError:\s*\n\s*router = None", api_src)))
manifest = json.loads((ROOT / "dashboard" / "manifest.json").read_text(encoding="utf-8"))
check("6 dashboard manifest points at shipped files",
      (ROOT / "dashboard" / manifest["api"]).is_file()
      and (ROOT / "dashboard" / manifest["entry"]).is_file(),
      f"{manifest.get('api')} + {manifest.get('entry')}")

# --- 7. patch doc: the stock turn-record shape the fixture is derived from -
patch_doc = (DOCS / "stock-seams.md").read_text(encoding="utf-8")
STOCK_KEYS = {"pid", "exit_code", "error", "reply"}
check("7 docs/stock-seams.md still documents the stock record shape "
      "({pid, exit_code, error, reply}) — the fixture's source of truth",
      re.search(r"\{pid, exit_code, error, reply\}", patch_doc))
check("7 the same doc names the optional field as the ONLY typed channel",
      "turn_exit_reason" in patch_doc and "optional" in patch_doc.lower())

# ============================================ S2 runnable: empty site config
print("== S2 empty site config: the zero-config layer")

wf = load("_seams_wf", ROOT / "wf.py")
site = make_home("site-empty")            # no config.yaml at all
env_floor(site)

common = door._common
OWNER_KEYS = set(re.findall(r"owner_setting\(\s*[\"']([a-z_]+)[\"']", "\n".join(
    p.read_text(encoding="utf-8", errors="replace") for p in shipped_py())))
caps = re.search(r"_CONCURRENCY_CAPS = \{(.*?)\}", door_src, re.S)
for setting in re.findall(r"\(\"([a-z_]+)\",\s*\d+\)", caps.group(1) if caps else ""):
    OWNER_KEYS.add(setting)
check("2a site-config key inventory is non-empty (empty discovery is a failure)",
      len(OWNER_KEYS) >= 8, f"keys={sorted(OWNER_KEYS)}")

check("2a starters require no model aliases", door.model_tiers() == {})
bridge = load("_seams_cron", ROOT / "cron_bridge.py")
with unittest.mock.patch.dict(os.environ, {"WF_TICK_SCHEDULE": ""}):
    check("2a default watchdog cadence", bridge.tick_schedule({}) == "every 2m")
    check("2b top-level workflows.tick_schedule overrides the default",
          bridge.tick_schedule({"workflows": {"tick_schedule": "every 4m"}}) == "every 4m")

unset_ok = True
for k in sorted(OWNER_KEYS):
    try:
        v = common.owner_setting(k)
    except Exception as e:
        unset_ok = False
        check(f"2a owner_setting({k!r}) is optional under an empty site config", False, repr(e))
        continue
    check(f"2a owner_setting({k!r}) answers unset (None)", v is None, repr(v))
check("2a no site-config key is required to read", unset_ok)

check("2a runs_root falls back to <HERMES_HOME>/workflows",
      common.runs_root() == site / "workflows", str(common.runs_root()))
check("2a no owner-settings error is raised at the door", door._owner_settings_error() is None)
check("2a the hook surface is the shipped surface when enabled_hooks is unset",
      door._hook_allowlist() == [h for h, _f in door._hook_surface()])
check("2a concurrency defaults are 4 / 8, unchanged",
      door._concurrency_bake({"concurrency": 8, "item_concurrency": 20}) ==
      ({"concurrency": 4, "item_concurrency": 8}, None),
      str(door._concurrency_bake({"concurrency": 8, "item_concurrency": 20})))
check("2a the door exposes its tool schema and closed action table",
      "graph" in door.WORKFLOW_SCHEMA.get("parameters", {}).get("properties", {})
      and bool(getattr(door, "ACTIONS", {})),
      f"actions={len(getattr(door, 'ACTIONS', {}))}")
check("2a helper: a plain config.yaml with no plugin entry changes nothing",
      (lambda h: (write_config(h, "model:\n  default: some-model\n"),
                  env_floor(h),
                  common.owner_setting("runs_root") is None and
                  common.runs_root() == h / "workflows"))(make_home("site-plain")))

# --- dashboard tray: fail-closed OFF with no site config ------------------
try:
    api = load("_seams_api", ROOT / "dashboard" / "plugin_api.py")
except Exception as e:
    api = None
    skip(f"dashboard plugin_api not loadable here ({e!r})")
if api is not None and getattr(api, "router", None) is None:
    skip("fastapi absent: dashboard module imports, routes not mounted (tool path unaffected)")
elif api is not None:
    check("2a tray gate answers False with no site config (fail-closed, default OFF)",
          api.get_settings() == {"tray": False}, str(api.get_settings()))

# --- telemetry hooks: closed gate unless the runner pins BOTH env vars ----
tel = load("_seams_tel", ROOT / "node_telemetry.py")


class FakeCtx:
    def __init__(self):
        self.hooks = {}

    def register_hook(self, name, fn):
        self.hooks[name] = fn


ctx = FakeCtx()
check("2a telemetry registers 0 hooks without the runner's spawn pins",
      tel.register_observer_hooks(ctx) == 0 and ctx.hooks == {},
      f"hooks={sorted(ctx.hooks)}")
os.environ["HERMES_WF_TELEMETRY"] = "wf:node-key"
os.environ["HERMES_WF_RUN_DIR"] = str(site / "run-telemetry")
ctx2 = FakeCtx()
check("2b telemetry registers its pair only when both pins exist (opt-in capability)",
      tel.register_observer_hooks(ctx2) == 2
      and set(ctx2.hooks) == {"post_api_request", "post_tool_call"},
      f"hooks={sorted(ctx2.hooks)}")
del os.environ["HERMES_WF_TELEMETRY"]
del os.environ["HERMES_WF_RUN_DIR"]

# --- the door/runner import surface loads on a stock-shaped host ---------
check("2a the runner module loads with no core import executed at import time",
      hasattr(wf, "_typed_error_class") and hasattr(wf, "main"))
wn = load("_seams_wake", ROOT / "wake_native.py")
check("2a the gateway client module imports without a gateway or a core checkout",
      hasattr(wn, "deliver") and hasattr(wn, "steer_push"))

# ============================================ S3 runnable: opt-in site config
print("== S3 opt-in site config: owner settings, call-time reads, fail-closed")


def yaml_available(mod):
    try:
        return isinstance(mod._common._yaml_load("a: 1\n"), dict)
    except Exception:
        return False


YAML_OK = yaml_available(door)
if not YAML_OK:
    skip("no YAML parser on this host (hermes_yaml/ruamel/pyyaml absent): "
         "config-file legs deferred; owner-setting reads above still ran")
else:
    runs_a = _BASE / "runs-optin"
    cfg_home = make_home("site-optin")
    write_config(cfg_home, f"""\
model:
  default: some-model
plugins:
  entries:
    hermes-workflows:
      settings:
        runs_root: {runs_a}
        hermes_bin: /fake/launcher/hermes
        max_concurrency: 2
        max_item_concurrency: 3
        tray: true
        orphan_watch: false
        enabled_hooks: [transform_tool_result, pre_llm_call]
""")
    env_floor(cfg_home)
    check("3a settings.runs_root is honoured (site layer wins over the default)",
          common.runs_root() == runs_a.resolve() and
          common.settings_runs_root() == runs_a.resolve(), str(common.runs_root()))
    check("3a settings.hermes_bin is honoured as the launcher",
          common.owner_setting("hermes_bin") == "/fake/launcher/hermes"
          and common.hermes_bin() == "/fake/launcher/hermes", common.hermes_bin())
    check("3a settings.max_concurrency / max_item_concurrency clamp the graph",
          door._concurrency_bake({"concurrency": 9, "item_concurrency": 9}) ==
          ({"concurrency": 2, "item_concurrency": 3}, None),
          str(door._concurrency_bake({"concurrency": 9, "item_concurrency": 9})))
    check("3a settings.enabled_hooks restricts the surface (intersection only)",
          door._hook_allowlist() == ["transform_tool_result", "pre_llm_call"],
          str(door._hook_allowlist()))
    if api is not None and getattr(api, "router", None) is not None:
        check("3a tray answers True only for the literal boolean true",
              api.get_settings() == {"tray": True}, str(api.get_settings()))

    # the read is at CALL time: no restart, no re-import (the #42 law)
    other = make_home("site-optin-clear")
    env_floor(other)
    check("3b owner settings are re-read at call time (new home, same process)",
          common.owner_setting("runs_root") is None
          and common.runs_root() == other / "workflows")

    # legacy subtree is NOT read (SLIM-30 WP-30): settings: is the only place
    legacy = make_home("site-legacy")
    write_config(legacy, f"""\
plugins:
  entries:
    hermes-workflows:
      config:
        runs_root: {_BASE / 'runs-legacy'}
""")
    env_floor(legacy)
    check("3b the pre-rename `config:` subtree is not read (zero population)",
          common.owner_setting("runs_root") is None, repr(common.owner_setting("runs_root")))

    # malformed values fail CLOSED, never silently widen or fall back
    bad = make_home("site-malformed")
    write_config(bad, """\
plugins:
  entries:
    hermes-workflows:
      settings:
        enabled_hooks: pre_llm_call
        max_concurrency: 0
""")
    env_floor(bad)
    check("3c a malformed enabled_hooks fails closed (registers nothing)",
          door._hook_allowlist() == [], str(door._hook_allowlist()))
    baked, err = door._concurrency_bake({"concurrency": 1})
    check("3c an invalid concurrency cap is a typed error, never a silent ignore",
          baked is None and "positive integer" in (err or {}).get("error", ""), str(err))

    stamper = make_home("site-stamper-only")
    write_config(stamper, """\
plugins:
  entries:
    hermes-workflows:
      settings:
        enabled_hooks: [pre_llm_call]
""")
    env_floor(stamper)
    check("3c a stamper with no drain is dropped (no stranded notices)",
          door._hook_allowlist() == [], str(door._hook_allowlist()))

    # ${VAR} expansion follows core's own config semantics
    ref = make_home("site-ref")
    write_config(ref, f"""\
plugins:
  entries:
    hermes-workflows:
      settings:
        runs_root: ${{SEAMS_RUNS_DIR}}
""")
    env_floor(ref)
    os.environ["SEAMS_RUNS_DIR"] = str(_BASE / "runs-expanded")
    check("3d a resolved ${VAR} in settings expands (core's own semantics)",
          common.owner_setting("runs_root") == str(_BASE / "runs-expanded"),
          str(common.owner_setting("runs_root")))
    del os.environ["SEAMS_RUNS_DIR"]
    # fresh home: the settings cache is keyed by (path, mtime, size), so the
    # unresolved leg must not read the expanded value cached above
    unresolved_home = make_home("site-ref-unresolved")
    write_config(unresolved_home, """\
plugins:
  entries:
    hermes-workflows:
      settings:
        runs_root: ${SEAMS_RUNS_NEVER_SET}/runs
""")
    env_floor(unresolved_home)
    try:
        common.settings_runs_root()
        unresolved = None
    except ValueError as e:
        unresolved = str(e)
    check("3d an unresolved ${VAR} is refused, never resolved to a half path",
          unresolved is not None and "unresolved" in unresolved, unresolved)

    # non-boolean tray values are OFF, not coerced
    notbool = make_home("site-tray-string")
    write_config(notbool, """\
plugins:
  entries:
    hermes-workflows:
      settings:
        tray: "true"
""")
    env_floor(notbool)
    if api is not None and getattr(api, "router", None) is not None:
        check("3d tray is fail-closed on a non-boolean value", api.get_settings() == {"tray": False},
              str(api.get_settings()))

# ======================================== S4 runnable: absent patched fields
print("== S4 core patch: absent typed field vs opt-in typed channel")

run_a = _BASE / "run-stock-shape"
run_b = _BASE / "run-typed-shape"
run_c = _BASE / "run-lock"
for d in (run_a, run_b, run_c):
    d.mkdir(parents=True, exist_ok=True)
report = _BASE / "turn.json"
PID = os.getpid()


def write_report(obj):
    report.write_text(json.dumps(obj), encoding="utf-8")
    return str(report)


stock_fixture = {"pid": PID, "exit_code": 1, "error": "boom", "reply": ""}
check("4a the stock-shape FIXTURE keys equal the documented record keys "
      "(docs/stock-seams.md is its source; see check 7)",
      set(stock_fixture) == STOCK_KEYS)

report.unlink(missing_ok=True)
check("4a no turn report -> honest nothing, never a guessed class",
      wf._typed_error_class(str(report), pid=PID) == (None, ""))
wf._note_turn_tier(run_a, "n1", str(report))
check("4a no report -> turn_report tier untyped",
      json.loads((run_a / "turn_report.tier").read_text())["tier"] == "untyped")

write_report(stock_fixture)
check("4b stock-shape report (no typed field) -> no class, no prose grep",
      wf._typed_error_class(str(report), pid=PID) == (None, ""),
      str(wf._typed_error_class(str(report), pid=PID)))

write_report(dict(stock_fixture, turn_exit_reason=""))
check("4b present-but-empty typed field -> typed tier, still no class",
      wf._typed_error_class(str(report), pid=PID) == (None, ""))
wf._note_turn_tier(run_b, "n2", str(report))
check("4b present-but-empty typed field -> turn_report tier typed",
      json.loads((run_b / "turn_report.tier").read_text())["tier"] == "typed")

write_report(dict(stock_fixture, turn_exit_reason="max_iterations_reached(60/60)"))
check("4c patched cap reason -> typed cap_exhausted with the loop's own reason",
      wf._typed_error_class(str(report), pid=PID) ==
      ("cap_exhausted", "max_iterations_reached(60/60)"))

write_report(dict(stock_fixture, turn_exit_reason="submit_outcome_unknown"))
check("4c a submit-unknown reason classifies only for the reporting pid+rc",
      wf._typed_error_class(str(report), pid=PID) ==
      ("submit_outcome_unknown", "submit_outcome_unknown")
      and wf._typed_error_class(str(report), pid=PID + 1) == (None, ""))

write_report(dict(stock_fixture, turn_exit_reason="provider_request_ceiling_exceeded"))
check("4c the native request-refusal reasons map to their closed classes",
      wf._typed_error_class(str(report), pid=PID) ==
      ("ceiling_exceeded", "provider_request_ceiling_exceeded")
      and wf._typed_error_class(str(report), pid=PID, allow_native_refusal=False) ==
      (None, ""))

# the tier note is a one-shot lock: a later typed report never rewrites it
wf._note_turn_tier(run_c, "n3", write_report(stock_fixture))
wf._note_turn_tier(run_c, "n3", write_report(dict(stock_fixture,
                                                  turn_exit_reason="max_iterations_reached(1/1)")))
check("4c the tier note is written once and never rewritten (no laundering)",
      json.loads((run_c / "turn_report.tier").read_text())["tier"] == "untyped")

# --- actual stock evidence: AST-read the INSTALLED core, report only ------
print("== S4 evidence: what the installed core actually writes (read, not asserted)")


def installed_core_writer():
    try:
        spec = importlib.util.find_spec("hermes_cli")
    except (ImportError, ValueError, ModuleNotFoundError):
        return None, "hermes_cli is not importable in this environment"
    if spec is None or not spec.submodule_search_locations:
        return None, "hermes_cli has no source location here"
    for loc in spec.submodule_search_locations:
        p = Path(loc) / "quiet_single_query.py"
        if not p.is_file():
            continue
        tree = ast.parse(p.read_text(encoding="utf-8", errors="replace"))
        for node in ast.walk(tree):
            if isinstance(node, ast.FunctionDef) and node.name == "write_turn_report":
                params = [a.arg for a in node.args.args] + \
                         [a.arg for a in getattr(node.args, "kwonlyargs", [])]
                keys = set()
                for sub in ast.walk(node):
                    if isinstance(sub, ast.Dict):
                        for k in sub.keys:
                            if isinstance(k, ast.Constant) and isinstance(k.value, str):
                                keys.add(k.value)
                return {"path": str(p), "params": params, "keys": sorted(keys)}, None
    return None, "installed core has no quiet_single_query.write_turn_report"


writer, why = installed_core_writer()
if writer is None:
    skip(f"stock-evidence leg deferred: {why}")
else:
    info(f"actual stock evidence: {writer['path']}")
    info(f"  write_turn_report params={writer['params']} record_keys={writer['keys']}")
    if "turn_exit_reason" in writer["params"] or "turn_exit_reason" in writer["keys"]:
        info("  the installed core WRITES turn_exit_reason: this deployment is "
             "PATCHED (or newer than the documented stock floor) — it is NOT a "
             "stock baseline; the absent-field legs above are the stock contract")
    else:
        check("4d the fixture's key set matches the installed STOCK writer exactly",
              set(writer["keys"]) == STOCK_KEYS,
              f"fixture={sorted(STOCK_KEYS)} installed={writer['keys']}")

# ================================================================== summary
print()
if _ok:
    print(f"PASS: stock-seams compatibility contract green ({_passed} checks)")
else:
    print(f"FAIL: {_failed} check(s) red ({_passed} green)")
env_floor(_HOME)
shutil.rmtree(_BASE, ignore_errors=True)
sys.exit(0 if _ok else 1)