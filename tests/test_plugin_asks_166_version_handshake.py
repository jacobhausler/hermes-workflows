#!/usr/bin/env python3
"""est-2ek.1.166: version handshake — the plugin reports its OWN version
(plugin.yaml) and an optional graph key `requires_plugin` fails a STALE runner
LOUDLY AT ARM TIME, naming both versions (spool key e6e55416cd78c9bd: a stale
seat ran hermes-workflows 0.8.0 and a 1.0.x graph died at 03:00 on a
boolean schema the old door never saw coming).

Three surfaces:
  * door run/amend: graph.requires_plugin > runner version => refusal BEFORE any
    write/spawn, error names the runner version AND the required minimum;
  * run.json stamps plugin_version (the arming door's truth) and act_status
    passes it back, so a stale seat is visible without opening a run dir;
  * the runner itself re-checks at boot (old door + new runner still safe) and
    dies typed, naming both versions in runner_exit.
Coarse >= comparison (dot-integer tuples); absent key = no check; a malformed
value is a named validation error, never a crash.

Repeat law (est-sy342.86): the fixture's MUTABLE state is per invocation and the
fixture waits for every runner it arms, so back-to-back runs cannot contaminate
each other. Why: act_run daemonizes its runner out of the caller's tree (the #8
hop), so an armed run can still be writing when this process exits; the next
invocation wiped the shared `tests/home_166` at import and that old writer
recreated it inside the window, reddening check (1) on a run it never armed.
Witness + staged reproduction: tests/test_asks166_fixture_isolation_sy34286.py.
"""
import atexit
import importlib.util
import json
import os
import shutil
import signal
import subprocess
import sys
import tempfile
import time
from pathlib import Path

BUILD = Path(os.environ.get("WF_TEST_BUILD") or Path(__file__).parent)
if os.environ.get("WF_TEST_BUILD") and not (BUILD / "fake").exists():
    raise SystemExit("WF_TEST_BUILD names a tests/ dir (this test reads fixtures under it); got " + str(BUILD))

ROOT = BUILD.parent
sys.path.insert(0, str(ROOT))
# Per-invocation state root: only READ-ONLY fixtures (the fake launcher) ride
# BUILD; everything the run can write gets a fresh mkdtemp, so an outliving
# writer from a previous invocation has no path of ours to land on. The conftest
# sandbox is honoured when a pytest floor provides one; the suite runs these
# files as plain subprocesses, so fall back to the system temp dir.
_STATE_PARENT = Path(os.environ.get("WF_TEST_SANDBOX_ROOT") or tempfile.gettempdir())
_STATE_PARENT.mkdir(parents=True, exist_ok=True)
HOME = Path(tempfile.mkdtemp(prefix="home_166-", dir=_STATE_PARENT))
# est-sy342.118 item 2 (v2.7.0 release review): hermetic to the CALLER — a
# workflow child's shell carries HERMES_SESSION_ID naming a wf: session whose run
# lives in ANOTHER runs root, and this fixture's door calls fail CLOSED
# (caller-run-record-unreadable, workflow_depth_exceeded) on that proven-but-
# unreadable parent. Scrub the caller's nesting identity; the door process and the
# env dict below are both built from the scrubbed os.environ, so the arm, the
# probe-verb call, and every launch are measured as FRESH top-level family.
# (test_asks166_fixture_isolation_sy34286.py relies on this scrub riding into the
# fixture subprocess it launches.)
for _scrub_k in ("HERMES_SESSION_ID", "HERMES_UI_SESSION_ID", "HERMES_WF_RUN_ID",
                 "HERMES_WF_RUN_DIR", "WF_RUN_ID", "WF_RUN_DEPTH"):
    os.environ.pop(_scrub_k, None)
# est-iftr3 (#763 ask a): declare this fixture's runs ephemeral test children.
# WF_TEST_SCRATCH=1 in the launch env makes the door COMMIT `ephemeral_test` to
# run.json and the runner's wake seam suppress the whole owner-wake class with
# reason `test_scratch` (est-xfcps) — hermetic fixture runs must never page live
# seats, independent of the ambient WF_OWNER_SESSION fence.
env = dict(os.environ, HERMES_HOME=str(HOME), FAKE_LOG=str(HOME / "fake_166.log"),
           WF_TEST_SCRATCH="1")
FAKE = str(BUILD / "fake")

fails = 0
def check(label, cond, detail=""):
    global fails
    print(("PASS " if cond else "FAIL ") + label + (f"  [{detail}]" if detail and not cond else ""))
    fails += 0 if cond else 1

ARMED = []           # every run id this fixture armed; leg (8) waits for each
owner_fence_null = False   # leg (2) sets it once an armed run.json is read
def arm(payload):
    """door.act_run, booking every run the fixture starts so the fixture can
    wait for it. A refusal or a dry run carries no run_id and starts nothing."""
    r = door.act_run(payload)
    if isinstance(r, dict) and r.get("run_id"):
        ARMED.append(r["run_id"])
    return r

def runner_alive(run_dir):
    """True while this run's runner process can still write the tree. The
    admitted runner stamps its own pid into wf.pid and lifts the stamp on
    terminal release (wf.py _release_terminal_lock), so an absent or dead pid
    means no writer; the terminal verdict file carries the proof."""
    try:
        pid = int((run_dir / "wf.pid").read_text().strip())
    except (OSError, ValueError):
        return False
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True

def run_open(run_dir):
    """A run dir whose runner is still live, or which carries no terminal
    verdict yet — i.e. a writer this fixture may not walk away from."""
    return runner_alive(run_dir) or not (run_dir / "runner_exit.json").exists()

def _leave():
    """Crash backstop: stop any armed runner still alive so a failure inside the
    fixture cannot leave a writer on the host, then drop the state root. The
    normal path settles in leg (8) long before this runs."""
    for rid in ARMED:
        try:
            pid = int((HOME / "workflows" / rid / "wf.pid").read_text().strip())
        except (OSError, ValueError):
            continue
        try:
            os.kill(pid, signal.SIGTERM)
        except OSError:
            pass
    shutil.rmtree(HOME, ignore_errors=True)

atexit.register(_leave)

os.environ["WF_RUNS_ROOT"] = str(HOME / "workflows")
os.environ["HERMES_WF_HERMES_BIN"] = FAKE
# est-orcj9.591 fixture hygiene: an act_run-armed run otherwise inherits the LIVE
# session's HERMES_SESSION_ID into owner.session_id (door _owner_stamp), so a
# gateway-served runner publishes real run.done wakes into the chat that ran this
# test. An EMPTY WF_OWNER_SESSION states "no chat owns this run" (the estate-shape
# law): owner keys land null, the runner's wake seam returns "skipped" — zero
# POSTs, zero notices, pane-only. Precedent: test_blocked_legibility_100,
# test_convoy_splice_ij0.
os.environ["WF_OWNER_SESSION"] = ""
# est-iftr3 (hold 7556693545 B1): the launch-env dict above reaches only the
# `wf.py run` subprocesses. Every run this fixture arms is armed through the
# in-process door, and act_run decides the committed `ephemeral_test` stamp from
# the DOOR's own process env — so the opt-in is pinned here as well, exactly as
# test_unconditional_version_stamp.py does it. Leg (9) is the check that fails
# without it.
os.environ["WF_TEST_SCRATCH"] = "1"

spec = importlib.util.spec_from_file_location("asks166_door", ROOT / "__init__.py")
door = importlib.util.module_from_spec(spec)
spec.loader.exec_module(door)
import wf_test_isolation
wf_test_isolation.install(door)

import re
m = re.search(r"(?m)^version:\s*(\S+)\s*$", (ROOT / "plugin.yaml").read_text())
RUNNER_V = m.group(1)
check("(0) plugin.yaml carries the runner version", bool(RUNNER_V), RUNNER_V)

G = {"name": "asks166", "nodes": [{"id": "a", "type": "agent", "goal": "GO asks166"}]}

# ---- (1) RED: stale runner refuses AT ARM TIME naming BOTH versions ----
bad = arm({"graph": dict(G, requires_plugin="99.0.0")})
err = bad.get("error", "")
check("(1) requires_plugin=99.0.0 refuses immediately", "error" in bad, json.dumps(bad)[:200])
check("(1) refusal names runner-version and required",
      RUNNER_V in err and "99.0.0" in err and "requires_plugin" in err, err[:300])
check("(1) refused before any run dir was created",
      not any((HOME / "workflows").glob("*")) if (HOME / "workflows").exists() else True)

# ---- (2) coarse >= OK: a satisfied requirement launches and reports ----
ok = arm({"graph": dict(G, requires_plugin="0.1.0"), "dry_run": True})
check("(2) satisfied requires_plugin passes (dry_run ok)", ok.get("ok") is True,
      json.dumps(ok)[:200])

real = arm({"graph": dict(G, requires_plugin="0.1.0")})
rid = real.get("run_id")
check("(2) armed run carries requires_plugin provenance", bool(rid), real)
if rid:
    meta = json.loads((HOME / "workflows" / rid / "run.json").read_text())
    check("(2) run.json reports the plugin's own version (plugin.yaml)",
          meta.get("plugin_version") == RUNNER_V, json.dumps(meta)[:200])
    # est-orcj9.591's fence, named: an armed fixture run carries NO chat, so the
    # runner's wake seam has no recipient — zero POSTs, zero live wakes.
    _ow = meta.get("owner") or {}
    owner_fence_null = (_ow.get("session_id") is None
                        and _ow.get("ui_session_id") is None
                        and _ow.get("platform") is None)
    check("(2) #843 owner fence: armed run.json carries null owner keys",
          owner_fence_null, json.dumps(_ow)[:200])
    # let the runner finish so status is terminal
    t = subprocess.run([sys.executable, str(ROOT / "wf.py"), "run", rid],
                       env={**env, "WF_RUNS_ROOT": str(HOME / "workflows")},
                       capture_output=True, text=True, timeout=120)
    st = door.act_status({"run_id": rid})
    check("(2) status reports the plugin version too",
          st.get("plugin_version") == RUNNER_V, json.dumps(st)[:200])

# ---- (3) absent key = byte-identical old behavior (no key forced, no refusal) ----
plain = arm({"graph": dict(G, name="asks166-plain"), "dry_run": True})
check("(3) no requires_plugin: unchanged pass", plain.get("ok") is True, json.dumps(plain)[:150])

# ---- (4) malformed value is a NAMED validation error, never a crash ----
bad4 = arm({"graph": dict(G, name="asks166-bad", requires_plugin="latest")})
check("(4) non-numeric requires_plugin rejected at validation",
      "error" in bad4 and "requires_plugin" in json.dumps(bad4), json.dumps(bad4)[:250])

# ---- (5) runner-side boot check: an armed run whose graph demands a future
# ---- plugin dies typed at boot, naming both versions, zero children ----
r5 = HOME / "workflows" / "asks166-stale"
if r5.exists():
    shutil.rmtree(r5)
(r5 / "nodes").mkdir(parents=True)
(r5 / "gates").mkdir()
(r5 / "graph.json").write_text(json.dumps(
    {"name": "asks166-stale", "requires_plugin": "99.0.0",
     "nodes": [{"id": "a", "type": "agent", "goal": "GO asks166-stale"}]}))
(r5 / "run.json").write_text(json.dumps({"hermes_bin": FAKE, "node_timeout": 30}))
fake_log5 = HOME / "fake_166_stale.log"
fake_log5.write_text("")
p5 = subprocess.run([sys.executable, str(ROOT / "wf.py"), "run", "asks166-stale"],
                    env=dict(env, FAKE_LOG=str(fake_log5), WF_RUNS_ROOT=str(HOME / "workflows")),
                    capture_output=True, text=True, timeout=60)
out5 = p5.stdout
rx = json.loads((r5 / "runner_exit.json").read_text()) if (r5 / "runner_exit.json").exists() else {}
check("(5) stale runner refuses at boot, typed",
      "WORKFLOW_FAILED" in out5, out5[:200])
check("(5) boot refusal names BOTH versions",
      RUNNER_V in json.dumps(rx) + out5 and "99.0.0" in json.dumps(rx) + out5,
      json.dumps(rx)[:250])
check("(5) refused with ZERO children spawned",
      fake_log5.read_text().strip() == "", fake_log5.read_text()[:120])

# ---- (6) zap #261-followups probe A: mixed-length versions are the SAME
# ---- release written two ways — '1.2.0' vs runner '1.2' must NOT refuse.
# ---- Raw tuple compare said (1,2,0) < (1,2); pad to equal length first.
import wfcommon as _wc6
check("(6a) version_tuple('1.2.0') vs '1.2' padded: no refusal",
      _wc6.version_handshake_error("1.2.0", "1.2") is None,
      repr(_wc6.version_handshake_error("1.2.0", "1.2")))
check("(6a) the symmetric direction passes too",
      _wc6.version_handshake_error("1.2", "1.2.0") is None,
      repr(_wc6.version_handshake_error("1.2", "1.2.0")))
check("(6a) padding stays honest: '1.2.1' > '1.2' still refuses",
      _wc6.version_handshake_error("1.2.1", "1.2") is not None,
      repr(_wc6.version_handshake_error("1.2.1", "1.2")))
check("(6a) trailing zeros equal: '1.2.0' vs '1.2.0.0' passes",
      _wc6.version_handshake_error("1.2.0", "1.2.0.0") is None,
      repr(_wc6.version_handshake_error("1.2.0", "1.2.0.0")))
# door-side, the way an operator writes it: the current plugin version spelled
# with an extra .0 must arm exactly like the plugin.yaml spelling.
bad6 = arm({"graph": dict(G, name="asks166-mixed",
                          requires_plugin=RUNNER_V + ".0")})
# armed above; refuse path would carry "error"
check("(6b) door arms when requires_plugin is runner version + a trailing .0",
      isinstance(bad6, dict) and "run_id" in bad6, json.dumps(bad6)[:200])
# (the boot re-check must agree with the door on the padded spelling)
r6 = HOME / "workflows" / "asks166-mixed-boot"
if r6.exists():
    shutil.rmtree(r6)
(r6 / "nodes").mkdir(parents=True)
(r6 / "gates").mkdir()
(r6 / "graph.json").write_text(json.dumps(
    {"name": "asks166-mixed-boot", "requires_plugin": RUNNER_V + ".0",
     "nodes": [{"id": "a", "type": "agent", "goal": "GO asks166-mixed-boot"}]}))
(r6 / "run.json").write_text(json.dumps({"hermes_bin": FAKE, "node_timeout": 30}))
fake_log6 = HOME / "fake_166_mixed.log"
fake_log6.write_text("")
p6 = subprocess.run([sys.executable, str(ROOT / "wf.py"), "run", "asks166-mixed-boot"],
                    env=dict(env, FAKE_LOG=str(fake_log6), WF_RUNS_ROOT=str(HOME / "workflows")),
                    capture_output=True, text=True, timeout=120)
check("(6c) boot accepts the same release spelled longer (no WORKFLOW_FAILED)",
      "WORKFLOW_FAILED" not in p6.stdout, p6.stdout[:250])
check("(6c) boot actually ran the node (one child)",
      fake_log6.read_text().strip() != "", fake_log6.read_text()[:120])

# ---- (7) zap #261-followups probe B: the docstring claims "door run/amend",
# ---- so amend enforces the handshake the same way run does: a replacement
# ---- graph demanding a future plugin is REFUSED before graph.json/amends.
# ---- A run armed without requires_plugin must not smuggle one in via amend.
rid7 = arm({"graph": dict(G, name="asks166-amend")}).get("run_id")
check("(7) base run armed for the amend probe", bool(rid7), rid7)
if rid7:
    g7_before = (HOME / "workflows" / rid7 / "graph.json").read_text()
    bad7 = door.act_amend({"run_id": rid7,
                           "graph": dict(G, name="asks166-amend", requires_plugin="99.0.0")})
    err7 = bad7.get("error", "")
    check("(7) amend with requires_plugin=99.0.0 refuses immediately",
          "error" in bad7, json.dumps(bad7)[:200])
    check("(7) amend refusal names BOTH versions",
          RUNNER_V in err7 and "99.0.0" in err7 and "requires_plugin" in err7, err7[:300])
    check("(7) refused BEFORE graph.json or amends.jsonl were touched",
          (HOME / "workflows" / rid7 / "graph.json").read_text() == g7_before
          and not (HOME / "workflows" / rid7 / "amends.jsonl").exists(),
          json.dumps(bad7)[:200])
    ok7 = door.act_amend({"run_id": rid7, "dry_run": True,
                          "graph": dict(G, name="asks166-amend", requires_plugin="0.1.0")})
    check("(7) satisfied requires_plugin passes the amend gate (dry_run ok)",
          ok7.get("ok") is True, json.dumps(ok7)[:200])

# ---- (8) est-sy342.86 lifecycle: the fixture owns every runner it started.
# ---- A writer that outlives this process is precisely what made the old shared
# ---- state root unrepeatable, so the file does not leave until each armed run
# ---- carries its runner's terminal verdict, and the state root does not come
# ---- back after teardown. The budget is a deadline, never a sleep.
def settle(ids, budget_s=30.0):
    """Wait (bounded) for every armed run's runner to reach a terminal verdict.
    Returns the ids that never got one — the stragglers this fixture must not
    walk away from."""
    deadline = time.monotonic() + budget_s
    pending = list(ids)
    while pending:
        pending = [r for r in pending if run_open(HOME / "workflows" / r)]
        if not pending or time.monotonic() >= deadline:
            break
        time.sleep(0.05)
    return pending

stragglers = settle(ARMED)
check("(8) every run this fixture armed reached its runner verdict",
      not stragglers, json.dumps(stragglers))
# The runs root also carries the runner's own bookkeeping (`.seats`, a possible
# `library`), so a writer is a DIRECTORY THAT CARRIES A GRAPH and has no terminal
# verdict yet — not every entry under the root.
mid_write = sorted(p.name for p in (HOME / "workflows").glob("*")
                   if p.is_dir() and (p / "graph.json").exists() and run_open(p))
check("(8) no run dir in the fixture's own tree was left mid-write",
      not mid_write, json.dumps(mid_write))

# ---- (9) est-iftr3 (#763 ask a, hold 7556693545 B1): the opt-in reaches the
# ---- runs the DOOR ARMS. act_run commits `ephemeral_test` from the door's OWN
# ---- process env (__init__.py act_run), so a launch-env dict — which only the
# ---- `wf.py run` subprocesses ever see — leaves every armed run unstamped and
# ---- its wake on the delivery path (the hold's probe recorded 4 `delivered:false`
# ---- run.done rows with no `suppressed`). RED at f26cf707 for all three runs.
# ---- The suppression below must rest on the COMMITTED fact, never on the ambient
# ---- WF_OWNER_SESSION="" fence leg (2) pins, so the env marker is lifted from the
# ---- decision call and restored: wf._wake_test_scratch's env fallback may not
# ---- launder a missing stamp.
import wf as _wf9
_ARMED9 = [x for x in (real.get("run_id"),
                       (bad6 if isinstance(bad6, dict) else {}).get("run_id"),
                       rid7) if x]
check("(9) the probe covers the three runs the door armed",
      len(_ARMED9) == 3, json.dumps(_ARMED9))
for _rid9 in sorted(_ARMED9):        # sorted(): the printed row order is stable across runs
    _rd9 = HOME / "workflows" / _rid9
    _m9 = json.loads((_rd9 / "run.json").read_text())
    check(f"(9) armed run {_rid9} run.json carries the ephemeral_test stamp",
          isinstance(_m9.get("ephemeral_test"), dict), json.dumps(_m9)[:200])
    _held9 = os.environ.pop("WF_TEST_SCRATCH", None)
    try:
        _sup9 = _wf9._wake_suppression(_rd9, "run.done", None,
                                       json.loads((_rd9 / "graph.json").read_text()))
    finally:
        if _held9 is not None:
            os.environ["WF_TEST_SCRATCH"] = _held9
    check(f"(9) armed run {_rid9} wake is suppressed as test_scratch",
          _sup9 == "test_scratch", repr(_sup9))

shutil.rmtree(HOME, ignore_errors=True)
time.sleep(0.5)   # one runner tick: enough for a writer that escaped leg (8) to land
check("(8) no fixture writer outlived the teardown (state root stays gone)",
      not HOME.exists(), str(HOME))

# Machine-readable handoff for the isolation witness (it must not re-derive the
# fixture's internals to prove repeat-safety).
print("STATE_ROOT", HOME)
print("OWNER_FENCE_NULL", "ok" if owner_fence_null else "no")
print("OUTLIVING_WRITERS", len(set(stragglers) | set(mid_write)))
print("FAILURES:", fails)
sys.exit(1 if fails else 0)
