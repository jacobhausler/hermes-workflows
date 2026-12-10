#!/usr/bin/env python3
"""#71 regression pin: the shelf is a live production surface — no test may write
it, and nothing may rely on HERMES_HOME alone to sandbox door saves/runs.

Three parts, standalone (no pytest):
  S1 tripwire — snapshot the door's RESOLVED shelf + runs root, perform in-process
     door writes (save, run) under a pinned WF_RUNS_ROOT, assert the resolved
     production paths gained nothing and the writes landed in the sandbox.
  S2 leak-proof — simulate the accident that caused the 09-30 pollution: drop the
     WF_RUNS_ROOT pin and set the context-local home override (what a lane process
     carries). A save must then land under the OVERRIDE root, not where HERMES_HOME
     points — the proof that HERMES_HOME alone is not a sandbox and the pin is the
     only defense. The canary is cleaned up with the temp home.
  S3 static audit — every test file that calls door write verbs in-process must
     pin WF_RUNS_ROOT; a file reintroducing the leak pattern fails here RED.
"""
import importlib.util, json, os, shutil, sys, tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
BUILD = HERE.parent
ok = True


def check(label, cond, detail=""):
    global ok
    print(("PASS " if cond else "FAIL ") + label + ("" if cond or not detail else f"  {detail}"))
    ok = ok and bool(cond)


sys.path.insert(0, "/opt/hermes")
import hermes_constants as hc  # noqa: E402

spec = importlib.util.spec_from_file_location("hw71", str(BUILD / "__init__.py"))
door = importlib.util.module_from_spec(spec)
spec.loader.exec_module(door)
import wf_test_isolation as _iso71
_iso71.install(door)

G = {"name": "shelf-pollution-probe", "nodes": [{"id": "a", "type": "agent", "goal": "go"}]}

# Snapshot what the door resolves RIGHT NOW — in a lane/suite process this is the
# shared estate shelf; that is the surface nothing may gain entries on.
PROD_LIB = door.library_root()
PROD_RUNS = door.runs_root()
PROD_LIB_SNAP = {p.name: p.read_bytes() for p in PROD_LIB.glob("*.json")} if PROD_LIB.exists() else {}
PROD_RUNS_SNAP = {p.name for p in PROD_RUNS.iterdir()} if PROD_RUNS.exists() else set()

with tempfile.TemporaryDirectory(prefix="shelf71-") as td:
    sandbox = Path(td)
    saved_env = {k: os.environ.get(k) for k in ("WF_RUNS_ROOT", "HERMES_HOME")}
    try:
        # ---- S1: pinned sandbox keeps the production shelf untouched ----
        os.environ["WF_RUNS_ROOT"] = str(sandbox / "runs")
        os.environ["HERMES_HOME"] = str(sandbox / "home")

        r = json.loads(door.handle({"action": "save", "graph": G, "name": "shelf71-entry"}))
        check("S1a save succeeds under pin", r.get("saved") == "shelf71-entry", json.dumps(r))
        check("S1b save landed in sandbox", (sandbox / "runs" / "library" / "shelf71-entry.json").exists())
        lib_after = {p.name: p.read_bytes() for p in PROD_LIB.glob("*.json")} if PROD_LIB.exists() else {}
        runs_after = {p.name for p in PROD_RUNS.iterdir()} if PROD_RUNS.exists() else set()
        check("S1c production shelf gained NOTHING", lib_after == PROD_LIB_SNAP,
              f"new: {sorted(set(lib_after) - set(PROD_LIB_SNAP))}")
        stray_runs = {n for n in runs_after - PROD_RUNS_SNAP if "shelf71" in n or "pollution" in n}
        check("S1d no probe run dirs in the production runs root", not stray_runs, f"stray: {sorted(stray_runs)}")

        # ---- S2: without the pin, the context-local override outranks HERMES_HOME ----
        override_home = sandbox / "override-home"
        override_home.mkdir()
        token = hc.set_hermes_home_override(override_home)
        try:
            del os.environ["WF_RUNS_ROOT"]
            os.environ["HERMES_HOME"] = str(sandbox / "decoy-home")  # the test's naive claim
            r = json.loads(door.handle({"action": "save", "graph": G, "name": "shelf71-canary"}))
            canary_override = override_home / "workflows" / "library" / "shelf71-canary.json"
            canary_decoy = sandbox / "decoy-home" / "workflows" / "library" / "shelf71-canary.json"
            check("S2a save resolves via the OVERRIDE, not HERMES_HOME",
                  canary_override.exists() and not canary_decoy.exists(),
                  f"override={canary_override.exists()} decoy={canary_decoy.exists()} — "
                  "this is exactly how the 09-30 estate pollution happened")
        finally:
            hc.reset_hermes_home_override(token)
    finally:
        for k, v in saved_env.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v

# ---- S4 (r5): the owner-root escape is machine law. With the estate config
# carrying plugins.entries.hermes-workflows.settings.runs_root (which the resolver
# checks BEFORE WF_RUNS_ROOT — owner design, unchanged), a door that pins only the
# env var writes straight into the owner's canary while exiting 0. A properly
# pinned door (wf_test_isolation.install → settings.runs_root resolves to the SAME
# scratch root, context-locally) must leave the canary byte-for-byte EMPTY.
# est-sy342.91 (from the #891 review): the positive control depends on the core
# really parsing the profile config.yaml, and that parse needs PyYAML — without
# the yaml module the settings read returns {} and the control writes to the
# SCRATCH root instead of the configured canary. Name the missing parser in the
# S4a/S4c failure detail so a cold reader sees an environment gap, not a leak.
try:
    from wfcommon import _yaml_load as _s4_yaml_load_probe  # noqa: F401
    try:
        _s4_yaml_load_probe("a: 1")
        _S4_PARSER_NOTE = ""
    except ImportError:
        _S4_PARSER_NOTE = (
            "  [env note: NO YAML parser on this tree (hermes_yaml, ruamel.yaml "
            "and PyYAML all missing) — wfcommon._raw_owner_settings swallows the "
            "ImportError and reads the owner settings as {}, so the "
            "settings.runs_root canary above was never read and the positive "
            "control wrote to the scratch root instead of the configured "
            "canary. Install PyYAML to exercise S4; this is an environment "
            "gap, not the r5 tripwire firing.]")
except Exception:
    _S4_PARSER_NOTE = ""
with tempfile.TemporaryDirectory(prefix="shelf71b-") as td2:
    sb = Path(td2)
    canary = sb / "canary"                      # what the owner configured
    scratch = sb / "scratch"                    # what the test pins
    canary.mkdir(); scratch.mkdir()
    estate = sb / "estate"; prof = estate / "profiles" / "s4"
    prof.mkdir(parents=True)
    (estate / "config.yaml").write_text("")     # estate-home markers
    (estate / ".env").write_text("")
    (prof / "config.yaml").write_text(
        "plugins:\n  entries:\n   hermes-workflows:\n    settings:\n"
        f"     runs_root: \"{canary}\"\n")

    def fresh_door(tag):
        s = importlib.util.spec_from_file_location(f"hw71_{tag}", str(BUILD / "__init__.py"))
        m = importlib.util.module_from_spec(s)
        s.loader.exec_module(m)
        return m

    saved_env = {k: os.environ.get(k) for k in ("WF_RUNS_ROOT", "HERMES_HOME")}
    token = hc.set_hermes_home_override(prof)   # what a lane process carries
    try:
        os.environ["WF_RUNS_ROOT"] = str(scratch)
        os.environ["HERMES_HOME"] = str(sb / "home")
        # (a) positive control: the unpinned door IS escaped — env pin loses to the
        # owner setting (r5 counter-probe baked in as a tripwire; if this ever
        # FAILS, the resolver precedence changed and this whole section must be
        # re-derived, not quietly deleted).
        d_un = fresh_door("unpinned")
        r = json.loads(d_un.handle({"action": "save", "graph": G, "name": "s4-leak"}))
        check("S4a control: unpinned door leaks into the settings canary",
              (canary / "library" / "s4-leak.json").exists()
              and not (scratch / "library" / "s4-leak.json").exists(),
              json.dumps(r) + _S4_PARSER_NOTE)
        # (b) machine law: the pinned door — ZERO files in the owner canary.
        d_pin = fresh_door("pinned")
        import wf_test_isolation as _iso71
        _iso71.install(d_pin)
        r = json.loads(d_pin.handle({"action": "save", "graph": G, "name": "s4-pinned"}))
        check("S4b pinned save lands in the scratch root",
              r.get("saved") == "s4-pinned"
              and (scratch / "library" / "s4-pinned.json").exists(), json.dumps(r))
        leaked = sorted(p.relative_to(canary).as_posix() for p in canary.rglob("*") if p.is_file())
        check("S4c owner canary STAYS EMPTY under the pinned mechanism",
              leaked == ["library/s4-leak.json"], f"canary: {leaked}{_S4_PARSER_NOTE}")
        # (c) the pinned door's own resolution proves the pin, not just the files
        check("S4d resolved runs_root == env pin despite settings.runs_root",
              str(d_pin.runs_root()) == str(scratch.resolve())
              or str(d_pin.runs_root()) == str(scratch), str(d_pin.runs_root()))
    finally:
        hc.reset_hermes_home_override(token)
        for k, v in saved_env.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v

# ---- S5: execute the golden fixture's REAL save, not a token-presence audit. ----
# Its patch.dict(clear=True) must not lift the env pin at the actual save;
# otherwise the inherited core-home override's owner setting wins. Stop only
# AFTER the save so the regression is quick and never launches a runner.
with tempfile.TemporaryDirectory(prefix="shelf71-golden-") as td3:
    sb = Path(td3)
    canary = sb / "owner-canary"
    canary.mkdir()
    sentinel = canary / "sentinel.txt"
    sentinel.write_bytes(b"owner canary: unchanged\n")
    estate = sb / "estate"
    profile = estate / "profiles" / "golden"
    profile.mkdir(parents=True)
    (estate / "config.yaml").write_text("")
    (estate / ".env").write_text("")
    (profile / "config.yaml").write_text(
        "plugins:\n  entries:\n   hermes-workflows:\n    settings:\n"
        f'     runs_root: "{canary}"\n')
    baseline = {p.relative_to(canary).as_posix(): p.read_bytes()
                for p in canary.rglob("*") if p.is_file()}
    golden_spec = importlib.util.spec_from_file_location("shelf71_golden", HERE / "11-golden-solo.py")
    golden = importlib.util.module_from_spec(golden_spec)
    golden_spec.loader.exec_module(golden)
    golden.SCENARIOS = {"legacy-ra-sample": golden.SCENARIOS["legacy-ra-sample"]}

    class SavedGolden(Exception):
        pass

    observed = {}
    def after_golden_save(scratch_runs):
        observed["scratch_save"] = (scratch_runs / "library" / "ra-review-golden.json").exists()
        observed["canary_files"] = {p.relative_to(canary).as_posix(): p.read_bytes()
                                    for p in canary.rglob("*") if p.is_file()}
        raise SavedGolden

    saved_env = {k: os.environ.get(k) for k in ("WF_RUNS_ROOT", "HERMES_HOME")}
    token = hc.set_hermes_home_override(profile)
    try:
        os.environ["WF_RUNS_ROOT"] = str(sb / "harness-pin")
        os.environ["HERMES_HOME"] = str(sb / "decoy-home")
        try:
            golden.capture(BUILD, after_save=after_golden_save)
        except SavedGolden:
            pass
        check("S5a actual golden save callback ran", bool(observed))
        check("S5b golden save landed in its scratch runs root", observed.get("scratch_save"),
              str(observed))
        check("S5c owner canary gained no files and sentinel survived",
              observed.get("canary_files") == baseline,
              f"added: {sorted(set(observed.get('canary_files', {})) - set(baseline))}")
    finally:
        hc.reset_hermes_home_override(token)
        for k, v in saved_env.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v

# ---- S3: static audit — in-process door writers must pin BOTH doors ----
# WF_RUNS_ROOT alone is not a sandbox: the plugin's settings.runs_root (raw-read
# from the estate profile's config.yaml when the door carries no ctx) outranks it
# — so every writer must also neutralize/pin the settings path via
# wf_test_isolation.install beside the env pin.
import re
pattern = re.compile(r"\b(\w+)\.(handle|act_save|act_run|act_delete|act_amend)\(")
leakers = []
for p in sorted(HERE.glob("*.py")):
    if p.name == Path(__file__).name or p.name == "fake_hermes.py":
        continue
    t = p.read_text(encoding="utf-8", errors="replace")
    if pattern.search(t) and ("WF_RUNS_ROOT" not in t or "wf_test_isolation" not in t):
        leakers.append(p.name)
check("S3 every in-process door writer pins WF_RUNS_ROOT + settings.runs_root", not leakers, f"leakers: {leakers}")

# ---- S6 (est-sy342.133 FU-5): door-LAUNCHING test files must scrub the caller's ----
# session identity and nesting pins, or PR #945's B1 class bites the next new file:
# a gateway-served shell's HERMES_SESSION_ID (or a child shell's WF_RUN_ID/WF_RUN_DEPTH)
# makes the door's depth gate join the TEST's run — fail-closed
# (caller-run-record-unreadable) on every launch. The law is the shared helper: import
# tests/wf_caller_scrub and call scrub_caller_identity() before spec-loading the door,
# or keep a deliberate own-file scrub marked `# caller-scrub:`. The LEDGER below is
# FROZEN debt — files matching the shape that today rely on the suite's per-case env
# strip and are unproven under a solo poison run (each #945 B1 red began exactly
# there). The set may only SHRINK: adopting the helper (or the marker) deletes an
# entry; a NEW door-launching file not on this list fails here RED.
#
# WIDENED BY est-sy342.141 (FU-C): the rule saw ONE route — an in-process
# act_run/"action":"run" beside a door spec-load — while the class PR #945 closed is
# "any test that launches a door inherits the caller's identity". Three routes now get
# read, and the audit states plainly which it freezes per name and which it pins as a
# measured count:
#   in-process  act_run( / act_dispatch( / "action": "run" / "action": "dispatch" beside
#               a door spec-load. Frozen PER NAME below: on this route the poisoned env is
#               the test's OWN process env, so the exposure is certain, not conditional.
#   harness     an import of, or a spawn of, a tests/ module that launches a door itself
#               (fan_door_lib.py, 11-canary.py). Frozen PER NAME: the launch is invisible
#               to a file-level scan, which is exactly how a new file joins the class
#               without a reviewer ever seeing a verb. The harness inherits the CALLER's
#               env, so the exposure belongs to whoever pulled it in.
#   subprocess  a spawn of `str(BUILD / "wf.py"), "run"|"dispatch"` that carries the
#               caller's identity: a literal env built from os.environ — `dict(os.environ…)`,
#               `{**os.environ…}`, bare `os.environ`, `os.environ.copy()` — or a spawn call
#               naming no `env=` keyword at all (plain inheritance; the call is read from
#               the launch verb to its closing paren). Measured at SUBPROC_INHERIT_COUNT
#               files — far too many to freeze by name without burying the rule in a list —
#               so this route is pinned as a SHRINK-ONLY COUNT the leg computes, never a
#               number copied into a comment. A new file that spawns `wf.py` with an
#               inheriting env reddens it; one helper call, or a filtered spawn env, keeps
#               it green — and because a `<=` cap can never go red at zero, every counted
#               spelling is fixture-pinned in S6c.
# The counted spellings are LITERALS: an env assembled in a variable that never names
# os.environ in a counted spelling (a comprehension filter under its own name) is
# invisible either way — that is the boundary this comment states instead of pretending
# to see; a spawn env that strips the HERMES_*/WF_* families sits inside it, clean by
# construction (`_FILTERED_ENV` names that shape and the S6c negative fixture pins that
# the leg really skips it). A launch verb assembled at runtime (an f-string, a getattr)
# is the other one. A new route joins _INPROC_LAUNCH or the census regexes and a frozen
# set.
#
# FU-B: the caps turn "may only SHRINK" from prose into a check. Every entry is re-read:
# it must still exist, must still launch by the route that froze it, and must NOT have
# quietly adopted the helper — adoption deletes the entry and the cap comes down in the
# same commit, so the number on screen is always the whole debt. A NEW test file is never
# eligible to join a set: it calls the helper.

CALLER_SCRUB_LEDGER = {
    "11-canary.py", "11-golden-solo.py", "11-lane-supervisor.py",
    "test_11_door_lane.py", "test_11_integration_claim.py", "test_11_integration_team.py",
    "test_agent_experience_p01.py", "test_concurrency_bake_100.py", "test_death_loud_3qo.py",
    "test_dispatch_verb.py", "test_door_general_51.py", "test_door_lib_50.py",
    "test_engine_next_cut.py", "test_from_searched_roots_orcj965.py",
    "test_gateway_stop_cancel_orcj9121.py", "test_golden_seat_no_inherited_identity_862.py",
    "test_grant_ledger_generation_3qo.py", "test_graph_result_158.py",
    "test_harness_probe_and_park_races.py", "test_integration_080.py", "test_machine_watch_94.py",
    "test_mechanic_admission_gate_104.py", "test_model_law_dad50be0.py",
    "test_node_call_ceilings.py", "test_node_telemetry_sidecar_wqml6.py", "test_on_exit_129.py",
    "test_owner_session_override_z717.py", "test_retry_knobs_23c.py", "test_route_door_av3oj.py",
    "test_routes_echo_grouping_sy34220.py", "test_run_budget_3acn.py", "test_run_dir_proof_199.py",
    "test_runner_watchdog_ip975.py", "test_seat_cap_override_856.py", "test_sprint101_D-surface.py",
    "test_steer_push_sy3426.py", "test_steer_truth_0924.py", "test_string_type_validation_59.py",
    "test_validate_run_ref.py", "test_wait_payload_76.py", "test_wait_receipt_gate.py",
    "test_card_backend_080.py", "test_card_notice_157.py", "test_daemonize_8.py",
    "test_graph_legacy_pin_hw_sl0.py", "test_launcher_config.py", "test_library_door_orcj9592.py",
    "test_lost_handoff_sync_wake_r18.py", "test_node_id_advisory.py", "test_profile_home_0928.py",
    "test_run_binding.py", "test_run_context_seed_guard.py", "test_runctx_contract_kg3y.py",
    "test_unlabeled_shelf_l8i.py", "test_wall_invariant_475.py",
}
CALLER_SCRUB_LEDGER_HARNESS = {
    "test_11_integration_crash_resume.py",
    "test_11_integration_golden.py",
    "test_11_integration_lane_supervisor.py",
    "test_fan_create_retry_scf34.py",
    "test_fan_refill_hold_scf34.py",
    "test_fan_storm_recovery_scf34.py",
    "test_golden_seat_no_inherited_identity_862.py",
}
# FU-B: today's debt, frozen (55 in-process, 7 through a harness, 115 files with an
# inheriting `wf.py run|dispatch` spawn). A new entry reddens the cap leg; paying debt
# off lowers the cap in the SAME commit.
CALLER_SCRUB_CAPS = {"in-process": 55, "harness": 7}
# est-sy342.141 FU-C, HOLD 7580221659 cure (a): 115, measured on fresh origin/main
# d8080f2b (2026-12-10) with exactly this predicate — disjoint by first match: 98
# `env=dict(os.environ…)`, 13 `env={**os.environ…}`, 2 `env=os.environ.copy()`, 0 bare
# `env=os.environ`, and 2 files whose spawn call names no `env=` at all
# (test_node_id_advisory.py:135, test_quorum_cause_guard_6226.py:170). The number is
# re-derivable on any tree without retyping the predicate: extract the commit
# (`git -C <lane worktree> archive origin/main | tar -x -C <dir>`), copy this file over
# <dir>/tests/test_shelf_isolation_71.py, and run it — the S6d label prints the live
# count beside the cap on every run, PASS included.
SUBPROC_INHERIT_COUNT = 115
_INPROC_LAUNCH = ("act_run(", '"action": "run"', "'action': 'run'",
                  "act_dispatch(", '"action": "dispatch"', "'action': 'dispatch'")
_SUBPROC_LAUNCH = re.compile(r"""/\s*["']wf\.py["']\s*\)?\s*,\s*["'](?:run|dispatch)["']""")
_INHERITING_ENV = re.compile(
    r"""\benv\s*=\s*(?:dict\(\s*os\.environ\b|\{\s*\*\*\s*os\.environ\b|os\.environ\b)""")
_ANY_ENV_KW = re.compile(r"\benv\s*=(?!=)")
_FILTERED_ENV = re.compile(r"""startswith\(\(?\(?[^)]*['"](HERMES_|WF_)""")


def _spawn_call_region(text, launch_end, cap=1500):
    """The body of a spawn call, from just after its launch verb to the ')' that
    closes the call. The verb sits inside the argv list, so the first UNMATCHED ')'
    ends the call (nested openers are tracked; the argv ']' and other unmatched
    closers pass through). None when no closing paren appears within `cap` chars —
    the stop point of the no-`env=` leg, documented at the section header."""
    i, depth = launch_end, 0
    while i < len(text) and i - launch_end < cap:
        c = text[i]
        if c in "([{":
            depth += 1
        elif c in ")]}":
            if depth:
                depth -= 1
            elif c == ")":
                return text[launch_end:i + 1]
        i += 1
    return None


def _inherits_env(text):
    """True when a `wf.py run|dispatch` spawn in this file carries the caller's
    identity through the environment: a literal env built from os.environ
    (`dict(os.environ…)`, `{**os.environ…}`, bare `os.environ`, `os.environ.copy()`)
    anywhere in the file, or a spawn call that names no `env=` keyword at all —
    plain inheritance (est-sy342.141 FU-C, HOLD 7580221659 cure (a)). Every
    spelling is fixture-pinned in S6c so this predicate cannot silently go blind;
    the variable-carried env is the stated boundary."""
    if _INHERITING_ENV.search(text):
        return True
    for m in _SUBPROC_LAUNCH.finditer(text):
        region = _spawn_call_region(text, m.end())
        if region is not None and not _ANY_ENV_KW.search(region):
            return True
    return False


def _scrubbed(text):
    return "wf_caller_scrub" in text or "# caller-scrub:" in text


def _harnesses(files):
    """tests/ modules (not test_*.py) that launch a door themselves, by any route: the
    files that pull them in inherit the exposure."""
    return sorted(n for n, t in files.items()
                  if not n.startswith("test_")
                  and n not in ("fake_hermes.py", "wf_caller_scrub.py")
                  and (any(s in t for s in _INPROC_LAUNCH) or _SUBPROC_LAUNCH.search(t)))


def _harness_pulled(text, harness):
    """The harness route needs the module IMPORTED or SPAWNED, not merely named: a
    docstring pointer at a harness is documentation, not exposure."""
    out = []
    for name in harness:
        stem = name[:-3]
        if re.search(r"(^|\n)\s*(import|from)\s+" + re.escape(stem) + r"\b", text) \
                or any(name in line
                       and re.search(r"subprocess|Popen|run_progress_walled|check_call", line)
                       for line in text.splitlines()):
            out.append(name)
    return out


def _scrub_audit(files, ledgers=None, caps=None):
    """(offenders, problems, subproc) over {name: text} for tests/*.py. Pure, so the
    fixture trees below can prove the audit has teeth without a second checkout."""
    harness = _harnesses(files)
    ledgers = ledgers or {"in-process": CALLER_SCRUB_LEDGER,
                          "harness": CALLER_SCRUB_LEDGER_HARNESS}
    caps = caps or CALLER_SCRUB_CAPS
    offenders, problems = [], []
    for name, text in sorted(files.items()):
        if name == "test_shelf_isolation_71.py" or _scrubbed(text):
            continue
        routes = []
        if any(s in text for s in _INPROC_LAUNCH) \
                and "spec_from_file_location" in text and "__init__.py" in text:
            routes.append("in-process")     # a verb mention without a door load is not a launch
        if _harness_pulled(text, harness):
            routes.append("harness")
        for route in routes:
            if name not in ledgers[route]:
                offenders.append(f"{name} ({route})")
    for route, names in sorted(ledgers.items()):
        if len(names) > caps[route]:
            problems.append(
                f"{route}: {len(names)} entries over the frozen cap {caps[route]} "
                "— a new launching file calls the helper (tests/wf_caller_scrub.py), it does "
                "not join the debt list")
        for n in sorted(names):
            if n not in files:
                problems.append(f"{route}: entry {n} does not exist — a set that keeps gone "
                                "names is not debt, it is noise; delete the entry")
                continue
            text = files[n]
            still = (bool(_harness_pulled(text, harness)) if route == "harness"
                     else any(s in text for s in _INPROC_LAUNCH))
            if not still:
                problems.append(f"{route}: entry {n} no longer launches that way — the set may "
                                "only SHRINK, delete the entry")
            if _scrubbed(text):
                problems.append(f"{route}: entry {n} has already adopted the helper or a marker "
                                "— adoption DELETES the entry (est-sy342.141 FU-B)")
    subproc = sorted(n for n, t in files.items()
                     if n != "test_shelf_isolation_71.py" and not _scrubbed(t)
                     and _SUBPROC_LAUNCH.search(t) and _inherits_env(t))
    return offenders, problems, subproc


_FILES = {q.name: q.read_text(encoding="utf-8", errors="replace")
          for q in sorted(HERE.glob("*.py"))}
unscrubbed, _ledger_problems, _subproc = _scrub_audit(_FILES)
check("S6 every door-launching test file scrubs the caller identity (helper, marker, or frozen "
      "ledger) — the in-process and harness routes (est-sy342.118 FU-5, est-sy342.141 FU-C)",
      not unscrubbed, f"unscrubbed: {unscrubbed}")
check("S6b the frozen ledger may only SHRINK: every entry exists, still launches by its route, "
      "and has not quietly adopted the helper (est-sy342.141 FU-B)",
      not _ledger_problems, "\n  ".join(_ledger_problems))
check("S6b each set sits exactly AT its cap, so the next entry reddens the leg and the number "
      "on screen is always the whole debt (est-sy342.141 FU-B)",
      len(CALLER_SCRUB_LEDGER) == CALLER_SCRUB_CAPS["in-process"]
      and len(CALLER_SCRUB_LEDGER_HARNESS) == CALLER_SCRUB_CAPS["harness"],
      {"in-process": (len(CALLER_SCRUB_LEDGER), CALLER_SCRUB_CAPS["in-process"]),
       "harness": (len(CALLER_SCRUB_LEDGER_HARNESS), CALLER_SCRUB_CAPS["harness"])})
check("S6d the boundary FU-C asked to state is stated as a number that may only SHRINK: "
      f"{len(_subproc)} files (cap {SUBPROC_INHERIT_COUNT}) launch the door as a `wf.py "
      "run|dispatch` subprocess that inherits the caller's env — a literal env built "
      "from os.environ or a spawn call naming no env= keyword (est-sy342.141 FU-C, "
      "HOLD 7580221659 cure (a))",
      len(_subproc) <= SUBPROC_INHERIT_COUNT,
      f"{len(_subproc)}: " + ", ".join(n for n in _subproc if n not in CALLER_SCRUB_LEDGER)[:400]
      + " — one `wf_caller_scrub.scrub_caller_identity()` beside the spec-load, or a filtered "
        "spawn env, and the count stays where it is")

# The audit's own teeth (FU-C): a fresh file must redden on every frozen route, the clean
# shapes must stay clean, and a docstring pointer at a harness must cause no false offence.
# Run through the same function over fixture trees, so narrowing a predicate reddens HERE
# instead of on the next lane's green suite.
_LOAD = 'importlib.util.spec_from_file_location("door", BUILD / "__init__.py")'
_HARNESS = "canary_harness.py"
_HARNESS_LAUNCH = _LOAD + '\ndoor.act_run({"graph": G})\n'
_teeth_cases = (
    ("in-process act_run", _LOAD + '\ndoor.act_run({"graph": G})\n', "in-process"),
    ("in-process act_dispatch — the verb #955 launched with",
     _LOAD + '\ndoor.act_dispatch({"graph": G})\n', "in-process"),
    ("the action:run wire form",
     _LOAD + '\nhandle({"action": "run", "graph": G})\n', "in-process"),
    ("the action:dispatch wire form",
     _LOAD + '\nhandle({"action": "dispatch", "graph": G})\n', "in-process"),
    ("an imported launching harness",
     "import " + _HARNESS[:-3] + " as lib\nlib.run_it()\n", "harness"),
    ("a spawned launching harness",
     'subprocess.run([sys.executable, str(ROOT / "tests" / "' + _HARNESS + '")])\n', "harness"),
    ("a launch by a SHARED MODULE nobody imports yet", _HARNESS_LAUNCH, "in-process"),
)
_teeth_missed = []
for _label, _body, _route in _teeth_cases:
    _fx = {_HARNESS if _label.startswith("a launch by") else "test_fresh_lane.py": _body}
    if _route == "harness" and not _label.startswith("a launch by"):
        _fx[_HARNESS] = _HARNESS_LAUNCH      # the shared module that makes it a route
    _got = _scrub_audit(_fx)[0]
    if not any(n.startswith("test_fresh_lane." if not _label.startswith("a launch by")
                           else _HARNESS) and f"({_route})" in n for n in _got):
        _teeth_missed.append(_label)
_clean_cases = {
    "helper": _LOAD + "\nimport wf_caller_scrub\nwf_caller_scrub.scrub_caller_identity()\n"
                      'door.act_run({"graph": G})\n',
    "marker": _LOAD + "\n# caller-scrub: the spawn env drops HERMES_SESSION_ID\n"
                      'door.act_run({"graph": G})\n',
    "docstring-only": "# the law map lives in tests/" + _HARNESS + "\n",
}
_clean_fail = []
for _label, _body in _clean_cases.items():
    _fx = {f"test_clean_{_label}.py": _body}
    if _label == "docstring-only":
        _fx[_HARNESS] = _HARNESS_LAUNCH
    for _n in _scrub_audit(_fx)[0]:
        if _n.startswith(f"test_clean_{_label}."):
            _clean_fail.append(f"{_label}: {_n}")
check("S6c the audit has teeth: a fresh file reddens on every launch route, so the rule is as "
      "broad as the class (est-sy342.141 FU-C)", not _teeth_missed,
      "invisible routes: " + ", ".join(_teeth_missed) + " — a route the audit cannot see is a "
      "file the next lane meets as a mystery failure")
check("S6c …and the clean shapes stay clean: the helper call, the marker, and a docstring "
      "pointer at a launching harness", not _clean_fail, f"false offences: {_clean_fail}")

# FU-C's subprocess teeth (est-sy342.141, HOLD 7580221659 cure (a)): a `<=` cap can
# never go red at zero, so every counted spelling is pinned here instead of trusted.
# One fixture per inheriting spelling must be COUNTED in the subprocess set; the
# filtered-env fixture must NOT be, and doubles as the live use of `_FILTERED_ENV`
# (it was dead bytes) — the leg asserts the constant recognises this very body.
_SPAWN = 'subprocess.run([sys.executable, str(BUILD / "wf.py"), "run", "g.json"]'
_SUBPROC_TEETH = (
    ("env=dict(os.environ…)", "test_subproc_env_dict.py", _SPAWN + ", env=dict(os.environ))"),
    ("env={**os.environ…}", "test_subproc_env_splat.py", _SPAWN + ', env={**os.environ, "X": "1"})'),
    ("env=os.environ", "test_subproc_env_bare.py", _SPAWN + ", env=os.environ)"),
    ("env=os.environ.copy()", "test_subproc_env_copy.py", _SPAWN + ", env=os.environ.copy())"),
    ("no env= keyword at all", "test_subproc_env_implicit.py", _SPAWN + ", timeout=30)"),
)
_FNAME, _FBODY = "test_subproc_env_filtered.py", (
    _SPAWN + ',\n    env={k: v for k, v in os.environ.items()'
    ' if not k.startswith(("HERMES_", "WF_"))})')
_subproc_blind, _filtered_wrong = [], []
for _label, _n, _body in _SUBPROC_TEETH:
    if _n not in _scrub_audit({_n: _body})[2]:
        _subproc_blind.append(_label)
if _FNAME in _scrub_audit({_FNAME: _FBODY})[2]:
    _filtered_wrong.append("the filtered-env fixture was counted")
if not _FILTERED_ENV.search(_FBODY):
    _filtered_wrong.append("_FILTERED_ENV does not recognise the fixture's filter spelling")
check("S6c …and the subprocess leg counts every inheriting spelling — `dict(os.environ…)`, "
      "`{**os.environ…}`, bare `os.environ`, `os.environ.copy()`, and a spawn call naming "
      "no `env=` keyword — while a filtered spawn env stays clean, so the predicate cannot "
      "silently go blind (est-sy342.141 FU-C, HOLD 7580221659 cure (a))",
      not _subproc_blind and not _filtered_wrong,
      "not counted: " + ", ".join(_subproc_blind)
      + ("; " if _subproc_blind and _filtered_wrong else "") + "; ".join(_filtered_wrong))

# FU-B's own teeth: the three ledger assertions must each fire on the mutation they claim
# to catch. Driven through the same function over a one-entry fixture ledger, so the law
# is tested rather than asserted.
_ONE_LAUNCH = _LOAD + '\ndoor.act_run({"graph": G})\n'
_LEDGER_TEETH = []


def _expect(expect, files, ledgers, caps, why):
    probs = _scrub_audit(files, ledgers, caps)[1]
    hit = any(expect in p for p in probs) if expect else not probs
    if not hit:
        _LEDGER_TEETH.append(f"{why} — expected {expect!r}, got {probs}")


_expect(None, {"test_one.py": _ONE_LAUNCH},
        {"in-process": {"test_one.py"}, "harness": set()},
        {"in-process": 1, "harness": 0}, "a paid-off ledger stays silent")
_expect("does not exist", {"test_one.py": _ONE_LAUNCH},
        {"in-process": {"test_one.py", "test_ghost.py"}, "harness": set()},
        {"in-process": 2, "harness": 0}, "an entry whose file is gone reddens")
_expect("over the frozen cap", {"test_one.py": _ONE_LAUNCH, "test_newcomer.py": _ONE_LAUNCH},
        {"in-process": {"test_one.py", "test_newcomer.py"}, "harness": set()},
        {"in-process": 1, "harness": 0}, "a 56th entry reddens")
_expect("no longer launches",
        {"test_one.py": "print('the launch moved elsewhere')\n"},
        {"in-process": {"test_one.py"}, "harness": set()},
        {"in-process": 1, "harness": 0}, "an entry that stopped launching reddens")
_expect("adopted the helper", {"test_one.py": _ONE_LAUNCH + "import wf_caller_scrub\n"},
        {"in-process": {"test_one.py"}, "harness": set()},
        {"in-process": 1, "harness": 0}, "an entry that adopted the helper reddens")
_expect("over the frozen cap",
        {"test_harness_user.py": "import lib_h\n", "lib_h.py": _ONE_LAUNCH},
        {"in-process": set(), "harness": {"test_harness_user.py"}},
        {"in-process": 0, "harness": 0}, "the harness set is capped the same way")
check("S6c …and the ledger assertions have teeth: a ghost entry, an added entry, a silent "
      "entry and an adopted entry each redden the leg (est-sy342.141 FU-B)",
      not _LEDGER_TEETH, "; ".join(_LEDGER_TEETH))

print("ALL PASS" if ok else "FAILURES PRESENT")
sys.exit(0 if ok else 1)
