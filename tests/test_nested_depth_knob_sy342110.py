#!/usr/bin/env python3
"""est-sy342.110 (#447) — WORKFLOW_MAX_DEPTH: the nested-launch depth knob.

A workflow node may launch its own workflows; the DOOR counts the nesting and
bounds it at WORKFLOW_MAX_DEPTH (default 3). This file proves the row's
acceptance criteria, focused and hermetic (scratch HERMES_HOME, scratch runs
root, no network, one real runner boot):

  S1 the parse family: unset -> 3, clean ints pass, every invalid shape falls
     back to the default WITH a stderr WARN line and the raw named back; the
     WARN prints ONCE per process (est-sy342.118 item 3 / FU3) while every
     read still returns (default, raw);
  S2 the ladder: a depth-0 caller launches at 1, a depth-2 caller at 3, a
     depth-3 caller is refused, and the refusal (real AND dry-run previews
     alike) is one typed error naming knob, depth and cap that created nothing
     — no run dir, no lane entry, no runner. A depth-ONLY pin (no WF_RUN_ID)
     is IGNORED (est-sy342.118 item 3 / FU5): a number that cannot name its
     run proves no child and buys top-level depth, not nesting credit;
  S3 the record beats the pin: a parent whose run.json says depth 2 launches a
     depth-3 run whatever its env depth pin claims, and the child's run.json
     carries depth + parent_run_id (a top-level run carries neither echo);
  S4 fail-closed on a proven child whose record cannot be read (both the
     WF_RUN_ID pair pin and the runner's HERMES_WF_RUN_DIR route);
  S5 the SESSION join: a non-wf session title PROVES not-a-child (ambient pins
     cannot impersonate nesting), a wf: title outranks the pins, and a session
     with no row falls through honestly to the pins;
  S6 dispatch refuses a past-cap batch WHOLE before any gate probe or row;
  S7 the invalid knob is reported on every surface that reports knobs: the
     launch answer's run_warnings and the doctor_version knobs block (and S1's
     stderr line);
  S8 the runner boot exports its stamped level (and its run id) to its own
     process env and every child spawn env — proved by a REAL `wf.py run` of a
     hand-stamped depth-2 run whose single shell node dumps its environment;
     S8b adds the est-sy342.118 item 1 boot law: the runner DROPS an inherited
     HERMES_SESSION_ID at boot, so a machine gate's until_argv probe launches
     without an id that would outrank the run's own depth pins in the door. S8b
     pins the UNION of the two seams (boot pop + probe strip); S8c pins the BOOT
     POP ALONE — a direct-CLI boot whose AGENT child env must also lack the id.
  S9 the served shell (HOLD B1): HERMES_SESSION_ID alone bounds the 4th level;
  S10 the record-gone branch fails CLOSED (HOLD B2);
  S11 knobs ride status ONLY when the value is INVALID (HOLD B3).
  S12 (est-sy342.118 item 1): the door's runner-env builder sheds
     HERMES_SESSION_ID — the runner is not an agent; a helper or gate script
     inheriting the id would join a non-wf session, read NOT a child, and slip
     a past-cap level in (the reviewer's forced repro class).

Hygiene (est-sy342.118 item 4): checks accumulate instead of aborting at the
first red — every launched run gets its teardown — and the teardown itself
runs at exit (registered under an atexit handler, the finally for module-level
test files, the precedent test_plugin_asks_166_version_handshake.py runs with
arm()/_leave()): a red S9 can no longer leave a live runner under
tests/homeSY342110 racing the next run's rmtree.

Run: python3 tests/test_nested_depth_knob_sy342110.py
"""
import atexit
import importlib.util
import json
import os
import re
import shutil
import signal
import sqlite3
import subprocess
import sys
import time
from contextlib import redirect_stderr
from io import StringIO
from pathlib import Path

HERE = Path(__file__).resolve().parent
BUILD = HERE.parent
HOME = HERE / "homeSY342110"
RUNS = HOME / "workflows"
SEATS = HOME / "seats"
os.environ["HERMES_HOME"] = str(HOME)
os.environ["WF_RUNS_ROOT"] = str(RUNS)
os.environ["WORKFLOW_SPAWN_SPACING_S"] = "0"
# A lane shell may itself be gateway-served (it then carries HERMES_SESSION_ID, and the
# depth gate's session join would read the ESTATE db instead of this scratch one). The
# suite strips HERMES_SESSION_* for every case (scripts/suite.py `_NO_SESSION_IDENTITY`);
# a solo run of this file must see the same law. est-sy342.118 item 2 extends the hermetic
# scrub to the nesting pins: a workflow CHILD's shell can carry WF_RUN_ID/WF_RUN_DEPTH (and
# the runner's HERMES_WF_RUN_DIR), and a launch from this file is a FRESH top-level family —
# it must not inherit an ancestor's level. est-sy342.133 FU-5: the copy became the shared
# helper call (the helper also clears HERMES_UI_SESSION_ID and HERMES_WF_RUN_ID — honest
# absence, same law as scripts/suite.py's per-case env).
import wf_caller_scrub as _caller_scrub  # noqa: E402  # caller-scrub: est-sy342.133 FU-5 shared helper
_caller_scrub.scrub_caller_identity()
os.environ["HERMES_WF_HERMES_BIN"] = str(HERE / "fake")   # door-resolved hermes bin
os.environ["WF_SEATS_DIR"] = str(SEATS)
sys.path.insert(0, str(BUILD))
import wfcommon  # noqa: E402


def _rearm_warn():
    """Clear the knob-WARN once-stamp in BOTH shapes this file must run
    against: main's per-instance module global (the pre-FU-3 flag) and the
    process-wide `sys` attribute behind wfcommon._reset_depth_warn() (the
    est-sy342.133 FU-3 cure). Each shape ignores the other's write, so
    clearing both is correct at base and at head."""
    wfcommon._DEPTH_WARN_SHOWN = False
    if hasattr(wfcommon, "_reset_depth_warn"):
        wfcommon._reset_depth_warn()


_spec = importlib.util.spec_from_file_location("doorSY342110", BUILD / "__init__.py")
door = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(door)
sys.path.insert(0, str(HERE))
import wf_test_isolation  # noqa: E402
wf_test_isolation.install(door)   # est-71 shelf isolation: pin settings.runs_root

ok = 0
failures = []


def check(cond, msg):
    global ok
    if cond:
        ok += 1
        print("PASS", msg)
    else:
        failures.append(msg)
        print("FAIL " + msg)


def one_graph(name):
    return {"name": name, "nodes": [
        {"id": "a", "type": "agent", "goal": "x"}]}


def env(**pins):
    """Set/remove (None) the knob and the pin family for one call."""
    for k, v in pins.items():
        if v is None:
            os.environ.pop(k, None)
        else:
            os.environ[k] = str(v)


def capture_launch(args, extra=()):
    """act_run with stderr captured (the WARN family must be visible there)."""
    err = StringIO()
    with redirect_stderr(err):
        out = door.act_run(dict(args))
    return out, err.getvalue()


def kill_run(rid):
    if not rid:
        return
    try:
        door.act_stop({"run_id": rid})
    except Exception:
        pass


def _sweep_runs():
    """Teardown: SIGTERM any runner still stamped under either scratch root,
    wait briefly for the exits, and only then remove the scratch home."""
    for root in (RUNS, HOME / "s8-runs"):
        if not root.exists():
            continue
        for d in root.iterdir():
            pid_f = d / "wf.pid"
            if not pid_f.is_file():
                continue
            try:
                os.kill(int(pid_f.read_text().strip()), signal.SIGTERM)
            except (OSError, ValueError):
                pass
    deadline = time.time() + 5.0
    while time.time() < deadline:
        live = False
        for root in (RUNS, HOME / "s8-runs"):
            if not root.exists():
                continue
            for d in root.iterdir():
                pid_f = d / "wf.pid"
                if not pid_f.is_file():
                    continue
                try:
                    os.kill(int(pid_f.read_text().strip()), 0)
                    live = True
                except (OSError, ValueError):
                    pass
        if not live:
            break
        time.sleep(0.1)
    shutil.rmtree(HOME, ignore_errors=True)


def _rmtree_scratch_home():
    # A previous red run's dying runner can still be holding the last
    # directories open (the observed OSError: Directory not empty race).
    for _ in range(25):
        try:
            shutil.rmtree(HOME)
            return
        except OSError:
            time.sleep(0.2)
    raise


if HOME.exists():
    _rmtree_scratch_home()
HOME.mkdir(parents=True)
SEATS.mkdir(parents=True)
atexit.register(_sweep_runs)     # est-sy342.118 item 4: teardown ALWAYS runs —
                                 # the finally of a module-level test file

# ---------- S1: the parse family ----------
env(WORKFLOW_MAX_DEPTH=None)
check(wfcommon.workflow_max_depth() == (3, None),
      "S1 unset knob reads the default 3, clean")
env(WORKFLOW_MAX_DEPTH=5)
check(wfcommon.workflow_max_depth() == (5, None), "S1 knob=5 parses clean")
for bad in ("0", "-2", "seven", "3.5"):   # an all-whitespace value is UNSET (the first check)
    _rearm_warn()                          # re-arm: each invalid shape gets its own first WARN
    env(WORKFLOW_MAX_DEPTH=None)
    env(WORKFLOW_MAX_DEPTH=bad)
    e = StringIO()
    with redirect_stderr(e):
        cap, invalid = wfcommon.workflow_max_depth()
    check(cap == 3 and invalid == bad.strip() and
          "WORKFLOW_KNOB_WARN" in e.getvalue() and bad.strip() in e.getvalue(),
          f"S1 invalid {bad!r} falls back to 3 and WARNS, naming the raw value")
_rearm_warn()
env(WORKFLOW_MAX_DEPTH="wide")
e = StringIO()
with redirect_stderr(e):
    _r1 = wfcommon.workflow_max_depth()
    _r2 = wfcommon.workflow_max_depth()
check(_r1 == _r2 == (3, "wide") and e.getvalue().count("WORKFLOW_KNOB_WARN") == 1,
      f"S1 the WARN line prints ONCE per process while every read still returns "
      f"(3, raw) [est-sy342.118 item 3 / FU3] (stderr={e.getvalue()!r})")

# ---------- S1b: once per PROCESS, not per module instance (est-sy342.133 FU-3) ----------
# The door loads wfcommon as a PRIVATE copy under `_hermes_workflows_wfcommon`
# (a direct `import wfcommon` above is the second instance of the same file),
# so the once-stamp must live outside either module's globals. One invalid read
# through EACH instance prints the WARN at most once in this process.
_rearm_warn()
_priv_spec = importlib.util.spec_from_file_location("_hermes_workflows_wfcommon",
                                                    BUILD / "wfcommon.py")
wfcommon_priv = importlib.util.module_from_spec(_priv_spec)
_priv_spec.loader.exec_module(wfcommon_priv)
env(WORKFLOW_MAX_DEPTH="wide")
e = StringIO()
with redirect_stderr(e):
    _b1 = wfcommon.workflow_max_depth()
    _b2 = wfcommon_priv.workflow_max_depth()
check(_b1 == _b2 == (3, "wide") and e.getvalue().count("WORKFLOW_KNOB_WARN") == 1,
      f"S1b the direct instance AND the door's private copy print the WARN ONCE "
      f"per process [est-sy342.133 FU-3] (stderr={e.getvalue()!r})")
_rearm_warn()
env(WORKFLOW_MAX_DEPTH=None)

# ---------- S2: the ladder, and a refusal that created nothing ----------
env(WORKFLOW_MAX_DEPTH=3, WF_RUN_DEPTH=None, WF_RUN_ID=None, HERMES_WF_RUN_DIR=None)
out, errtxt = capture_launch({"graph": one_graph("l0"), "dry_run": True})
check(out.get("ok") and out.get("dry_run") and "depth" not in out,
      "S2 top-level dry_run previews at depth 1 — no depth keys on a level-1 answer")


def seal(name, depth):
    """A hand-sealed parent RECORD under the scratch runs root — the level an
    env pin-pair must resolve through (the pair arm reads the record, not the
    pin), without paying a real launch per level."""
    d = RUNS / name
    d.mkdir(parents=True)
    (d / "run.json").write_text(json.dumps({"name": name, "depth": depth}))
    return name


rec1 = seal("20990101-000001-rec1", 1)
rec2 = seal("20990101-000002-rec2", 2)
rec3 = seal("20990101-000003-rec3", 3)
env(WF_RUN_ID=rec1, WF_RUN_DEPTH=1)
out, _ = capture_launch({"graph": one_graph("l2"), "dry_run": True})
check(out.get("ok") and out.get("depth") == 2 and out.get("parent_run_id") == rec1,
      "S2 a depth-1 caller's dry_run preview shows the depth it would start at")
env(WF_RUN_ID=rec2, WF_RUN_DEPTH=2)
out, _ = capture_launch({"graph": one_graph("l3"), "dry_run": True})
check(out.get("ok") and out.get("depth") == 3,
      "S2 the third level still launches (default cap 3 = node calls node calls node)")
env(WF_RUN_ID=rec3, WF_RUN_DEPTH=2)          # the PIN LIES low; the record says depth 3
refused_dry, _ = capture_launch({"graph": one_graph("l4"), "dry_run": True})
n_before = sorted(p.name for p in RUNS.iterdir()) if RUNS.exists() else []
refused, _ = capture_launch({"graph": one_graph("l4")})
n_after = sorted(p.name for p in RUNS.iterdir()) if RUNS.exists() else []
for label, r in (("real launch", refused), ("dry_run preview", refused_dry)):
    check(r.get("error_type") == "workflow_depth_exceeded"
          and "WORKFLOW_MAX_DEPTH" in r["error"]
          and "depth 4" in r["error"] and "=3" in r["error"]
          and r.get("knob") == "WORKFLOW_MAX_DEPTH"
          and r.get("depth") == 4 and r.get("current_depth") == 3
          and r.get("max_depth") == 3,
          f"S2 past-cap refusal on the {label}: one typed error naming knob, depth and cap")
check(n_before == n_after, "S2 the refusal created no run dir (and pays no lane entry)")
env(WORKFLOW_MAX_DEPTH=4)
out, _ = capture_launch({"graph": one_graph("l4b")})
check(out.get("run_id"), "S2 raising the knob to 4 admits the fourth level")
check(not out.get("dry_run"), "S2 the admitting call was real")
run_json = json.loads((RUNS / out["run_id"] / "run.json").read_text())
check(run_json.get("depth") == 4 and run_json.get("parent_run_id") == rec3,
      "S2 a pair-pinned depth-3 parent stamps depth 4 and the named parent")
check(out.get("depth") == 4 and out.get("parent_run_id") == rec3,
      "S2 the nested launch answer echoes the level it started at and its parent")
kill_run(out.get("run_id"))
env(WF_RUN_ID=None, WF_RUN_DEPTH=3)          # a depth pin with NO id to resolve
out, _ = capture_launch({"graph": one_graph("l4c")})
check(out.get("run_id") and "depth" not in out,
      "S2 a depth-ONLY pin is IGNORED — the caller proves no child and launches "
      "top-level (est-sy342.118 item 3 / FU5; before the ruling this bought depth 4)")
kill_run(out.get("run_id"))
env(WORKFLOW_MAX_DEPTH=None, WF_RUN_DEPTH=None)
out, _ = capture_launch({"graph": one_graph("top")})
check(out.get("run_id") and "depth" not in out,
      "S2 the top-level launch answer keeps its historic key set (no depth keys at level 1)")
top_rid = out["run_id"]
run_json = json.loads((RUNS / top_rid / "run.json").read_text())
check(run_json.get("depth") == 1,
      "S2 every run stamps its level — a top-level run stamps 1, not absent")
kill_run(top_rid)

# ---------- S3: the record beats the pin ----------
env(WORKFLOW_MAX_DEPTH=3, WF_RUN_DEPTH=2, WF_RUN_ID=top_rid)
out, _ = capture_launch({"graph": one_graph("child")})
check(out.get("run_id"), "S3 the pair pin resolves through the parent's record")
# top_rid's record says depth 1; the env pin (2) must LOSE to it:
run_json = json.loads((RUNS / out["run_id"] / "run.json").read_text())
check(run_json.get("depth") == 2 and run_json.get("parent_run_id") == top_rid,
      "S3 record over pin: a depth-1 parent launches depth 2 whatever the pin claims")
check(out.get("depth") == 2 and out.get("parent_run_id") == top_rid,
      "S3 the parent stamp rides the launch answer")
_st = door.act_status({"run_id": out["run_id"]})
check(_st.get("depth") == 2 and _st.get("parent_run_id") == top_rid,
      "S3 a NESTED run's status derives depth + parent from the record")
_st1 = door.act_status({"run_id": top_rid})
check("depth" not in _st1 and "parent_run_id" not in _st1,
      "S3 a depth-1 status keeps the historic key set (the wire-identity law "
      "test_wait_payload_76 (g) pins against main)")
kill_run(out.get("run_id"))
env(WORKFLOW_MAX_DEPTH=None, WF_RUN_DEPTH=None, WF_RUN_ID=None)

# ---------- S4: proven child + unreadable record fails CLOSED ----------
env(WORKFLOW_MAX_DEPTH=3)
gone_dir = RUNS / "20990101-000000-gone"
gone_dir.mkdir(parents=True)
(gone_dir / "run.json").write_text("{not json")
env(HERMES_WF_RUN_DIR=str(gone_dir))
out, _ = capture_launch({"graph": one_graph("s4a")})
check(out.get("error_type") == "workflow_depth_exceeded"
      and "20990101-000000-gone" in out["error"]
      and "unreadable" in out["error"],
      "S4 HERMES_WF_RUN_DIR whose run.json cannot be read refuses fail-closed")
env(HERMES_WF_RUN_DIR=None, WF_RUN_ID="20990101-000000-gone", WF_RUN_DEPTH=2)
out, _ = capture_launch({"graph": one_graph("s4b")})
check(out.get("error_type") == "workflow_depth_exceeded"
      and out.get("parent_run_id") == "20990101-000000-gone",
      "S4 the pair pin whose record is unreadable refuses, naming the parent")
env(WF_RUN_ID="not-an-id", WF_RUN_DEPTH=2)
out, _ = capture_launch({"graph": one_graph("s4c")})
check(out.get("error_type") == "workflow_depth_exceeded",
      "S4 a malformed id pin reads as gone — it cannot buy free nesting")
env(WF_RUN_ID=None, WF_RUN_DEPTH=None)
out, _ = capture_launch({"graph": one_graph("s4ok"), "dry_run": True})
check(out.get("ok") and "depth" not in out,
      "S4 with no pins and no session row the caller honestly reads as top-level")
(gone_dir / "run.json").write_text('{"depth": 5, "name": "gone"}')
env(WORKFLOW_MAX_DEPTH=3)

# ---------- S5: the session join ----------
env(WORKFLOW_MAX_DEPTH=3, WF_RUN_DEPTH=9, WF_RUN_ID=None, HERMES_WF_RUN_DIR=None)
out, _ = capture_launch({"graph": one_graph("s5x"), "_session_id": "sess-plain"})
check(out.get("run_id") and "depth" not in out,
      "S5 with no session row a depth-ONLY pin proves nothing and is IGNORED — "
      "the caller reads top-level (est-sy342.118 item 3 / FU5)")
kill_run(out.get("run_id"))
env(WF_RUN_ID=rec1, WF_RUN_DEPTH=9)
out, _ = capture_launch({"graph": one_graph("s5x2"), "_session_id": "sess-plain"})
check(out.get("run_id") and out.get("depth") == 2
      and out.get("parent_run_id") == rec1,
      "S5 with no session row a PAIR pin still decides (fall-through law): the record's "
      f"depth-1 parent launches at depth 2 (got {json.dumps(out)[:160]})")
kill_run(out.get("run_id"))
db = HOME / "state.db"
c = sqlite3.connect(db)
c.execute("create table sessions (id TEXT PRIMARY KEY, title TEXT, origin TEXT,"
          " origin_topic TEXT, updated_at REAL)")
c.execute("insert into sessions values ('sess-plain','an ordinary chat','cli',"
          " null, 1.0)")
c.execute("insert into sessions values ('sess-child',?,'cron', null, 1.0)",
          (f"wf:{top_rid}:a:0#a1",))
c.commit()
c.close()
out, _ = capture_launch({"graph": one_graph("s5a"), "_session_id": "sess-plain"})
check(out.get("run_id") and "depth" not in out,
      "S5 a non-wf session title PROVES not-a-child — an ambient WF_RUN_DEPTH=9 cannot "
      "impersonate nesting (the launch is depth 1, env ignored)")
rid_s5 = out["run_id"]
kill_run(rid_s5)
out, _ = capture_launch({"graph": one_graph("s5b"), "_session_id": "sess-child"})
check(out.get("run_id") and out.get("depth") == 2
      and out.get("parent_run_id") == top_rid,
      "S5 a wf: session title joins the parent run's RECORD over the env pin (depth 9 lost)")
kill_run(out.get("run_id"))
env(WF_RUN_DEPTH=None, WF_RUN_ID=None)
out, _ = capture_launch({"graph": one_graph("s5c"), "_session_id": "sess-child"})
check(out.get("run_id") and out.get("parent_run_id") == top_rid,
      "S5 the child join needs no pins at all — the session row alone is enough")
kill_run(out.get("run_id"))

# The owed proof (HOLD B1): a depth-3 run's node over the SERVED route — NO
# WF_RUN_* anywhere in the env — sees every launch face refuse the 4th level.
deep = RUNS / "20990101-000003-deep"
deep.mkdir()
(deep / "run.json").write_text(json.dumps({"name": "deep3", "depth": 3}))
c = sqlite3.connect(db)
c.execute("insert into sessions values ('sess-deep3',?,'cron', null, 1.0)",
          ("wf:20990101-000003-deep:a:0#a1",))
c.commit()
c.close()
env(WF_RUN_DEPTH=None, WF_RUN_ID=None, HERMES_WF_RUN_DIR=None)
out_dry, _ = capture_launch({"graph": one_graph("s5d"), "dry_run": True,
                             "_session_id": "sess-deep3"})
check(out_dry.get("error_type") == "workflow_depth_exceeded"
      and out_dry.get("current_depth") == 3,
      "S5 the served-route dry_run PREVIEW answers the 4th-level refusal")
out_run, _ = capture_launch({"graph": one_graph("s5d"), "_session_id": "sess-deep3"})
check(out_run.get("error_type") == "workflow_depth_exceeded"
      and out_run.get("max_depth") == 3 and out_run.get("depth") == 4,
      "S5 the served-route run refuses the 4th level (session join, no env pins)")
n_before = sorted(p.name for p in RUNS.iterdir())
out_disp = door.act_dispatch({"graph": one_graph("s5batch"), "items": ["one", "two"],
                              "_session_id": "sess-deep3"})
check(out_disp.get("error_type") == "workflow_depth_exceeded" and "rows" not in out_disp,
      "S5 the served-route dispatch refuses the batch WHOLE")
check(sorted(p.name for p in RUNS.iterdir()) == n_before,
      "S5 the served-route refusals created nothing")
# The gateway seam itself: core hands session_id as a KWARG (tools/registry.py
# signature inspection) — handle() must inject it and the join must refuse.
out_h = json.loads(door.handle({"action": "run", "graph": one_graph("s5h")},
                               session_id="sess-deep3"))
check(out_h.get("error_type") == "workflow_depth_exceeded"
      and out_h.get("depth") == 4 and out_h.get("max_depth") == 3,
      "S5 handle(args, session_id=…) — the real registry kwarg — refuses the 4th level")

# ---------- S6: dispatch refuses a past-cap batch WHOLE ----------
# The batch caller is pinned by the TRAVEL-ABLE PAIR resolving through the
# depth-3 record (a depth pin alone proves nothing — S2/S5 FU5).
env(WORKFLOW_MAX_DEPTH=3, WF_RUN_DEPTH=3, WF_RUN_ID=deep.name)
n_before = sorted(p.name for p in RUNS.iterdir())
out = door.act_dispatch({"graph": one_graph("batch"), "items": ["one", "two"]})
n_after = sorted(p.name for p in RUNS.iterdir())
check(out.get("error_type") == "workflow_depth_exceeded" and "rows" not in out,
      "S6 the batch is refused as one typed error — no rows, no gate probe, no park")
check(n_before == n_after, "S6 the refusal created no run dirs")
env(WORKFLOW_MAX_DEPTH=None, WF_RUN_DEPTH=None, WF_RUN_ID=None)

# ---------- S7: the invalid knob reports on every knobs surface ----------
_rearm_warn()                                    # re-arm for this surface's first WARN
env(WORKFLOW_MAX_DEPTH="wide")
out, errtxt = capture_launch({"graph": one_graph("knob")})
check(out.get("run_id"), "S7 an invalid knob degrades, it never refuses the launch")
check(any("WORKFLOW_MAX_DEPTH='wide'" in w for w in (out.get("run_warnings") or [])),
      "S7 the launch answer names the ignored value in run_warnings")
check("WORKFLOW_KNOB_WARN" in errtxt and "'wide'" in errtxt,
      "S7 the stderr WARN line fires on the read (the family's own channel)")
dv = door.act_doctor_version({})
kn = (dv.get("knobs") or {}).get("WORKFLOW_MAX_DEPTH") or {}
check(kn.get("value") == 3 and kn.get("source") == "default" and kn.get("ignored") == "wide",
      "S7 doctor_version's knobs block reports {value:3, source:default, ignored:'wide'}")
st = door.act_status({"run_id": out["run_id"]})
check((st.get("knobs") or {}).get("WORKFLOW_MAX_DEPTH", {}).get("ignored") == "wide",
      "S7 status reports the same fallback beside the run truth")
kill_run(out.get("run_id"))
env(WORKFLOW_MAX_DEPTH=None)
dv = door.act_doctor_version({})
check(dv["knobs"]["WORKFLOW_MAX_DEPTH"] == {"value": 3, "source": "default"},
      "S7 with no override the knobs block still reports the default honestly")
st = door.act_status({"run_id": top_rid})
check("knobs" not in st,
      "S7 status ships the knobs block only when the value needs reporting (historic "
      "keys intact; the valid-override case is S11)")
check("depth" not in st and "parent_run_id" not in st,
      "S7 a depth-1 status ships neither nesting key (the wire-identity law; "
      "the nested echo is proven in S3)")

# ---------- S8: the runner boot exports its stamped level to children ----------
env(WORKFLOW_MAX_DEPTH=None, WF_RUN_DEPTH=None, WF_RUN_ID=None, HERMES_WF_RUN_DIR=None)
s8_home = HOME / "s8"
s8_home.mkdir()
(s8_runs := HOME / "s8-runs").mkdir()


def s8_boot(name, meta_extra, dump, nodes=None):
    run = s8_runs / name
    (run / "nodes").mkdir(parents=True)
    (run / "gates").mkdir()
    (run / "graph.json").write_text(json.dumps(
        {"name": name, "nodes": nodes or [{"id": "a", "type": "agent", "goal": "x"}]}))
    (run / "run.json").write_text(json.dumps({
        "name": name, "hermes_bin": str(HERE / "fake"), "concurrency": 1,
        "node_timeout": 30, "started": "2099-01-01T00:00:00+00:00", **meta_extra}))
    p = subprocess.run([sys.executable, str(BUILD / "wf.py"), "run", run.name],
                       env={**os.environ, "HERMES_HOME": str(s8_home),
                            "WF_RUNS_ROOT": str(s8_runs), "HOME": str(s8_home),
                            "FAKE_NESTING_LOG": str(dump)},
                       capture_output=True, text=True, timeout=120, cwd=str(BUILD))
    check(p.returncode == 0, f"S8 {name} boots clean ({p.returncode})")
    waited = 0.0
    while not dump.exists() and waited < 60:
        time.sleep(0.2); waited += 0.2
    return dump.read_text().splitlines() if dump.exists() else []


# The stamped record is the SOURCE of the child's pin: an env WF_RUN_DEPTH=9
# exported into the runner's own env must LOSE to the run's depth-2 stamp.
lines = s8_boot("20990101-000001-stamped",
                {"depth": 2, "parent_run_id": top_rid}, s8_home / "dump1.txt")
check(lines and lines[0].split() == ["2", "20990101-000001-stamped"],
      f"S8 boot re-stamped WF_RUN_DEPTH=2/WF_RUN_ID from run.json, not the ambient env "
      f"(child saw: {lines!r})")

# A LEGACY record (no depth key) boots as level 1 — the same seam, honest default.
lines2 = s8_boot("20990101-000002-legacy", {}, s8_home / "dump2.txt")
check(lines2 and lines2[0].split() == ["1", "20990101-000002-legacy"],
      f"S8 a pre-knob run.json (no depth key) exports level 1, not zero, not absent "
      f"(child saw: {lines2!r})")

# ---------- S8b: the runner boot DROPS the inherited session id (item 1) ----------
# The reviewer's class: a machine gate's until_argv probe is launched from the
# runner env ({**os.environ, HERMES_WF_RUN_DIR…}); if an inherited
# HERMES_SESSION_ID rode along, the probe's `wf.py dispatch` joined THAT
# session (often a non-wf one), read NOT a child, and slipped a past-cap level
# in — the door ranks a proven session row above the pins. The cure is runner-
# side (the runner is not an agent; agent children rebind their own id as
# today): boot strips the name, so the probe is measured by the pins alone.
# The planted id mimics the residue a served shell or an ancestor runner leaves:
# a NON-wf session row (proven not-a-child) — the ranking makes it outrank the
# depth-2 pins the probe WOULD otherwise carry.
env(HERMES_SESSION_ID="sess-ghost-nonwf")
_DUMP_SH = ("import os,sys; open(sys.argv[1],'w').write(chr(10).join("
            "k + '=' + os.environ.get(k, '<ABSENT>') for k in "
            "('HERMES_SESSION_ID', 'WF_RUN_DEPTH', 'WF_RUN_ID', 'HERMES_WF_RUN_DIR')))")
_probe_dump = s8_home / "probe-env.txt"
lines3 = s8_boot("20990101-000006-probe", {"depth": 2}, s8_home / "dump3.txt",
                 nodes=[{"id": "g", "type": "gate",
                         "wait": {"until_argv": [sys.executable, "-c", _DUMP_SH,
                                                 str(_probe_dump)],
                                  "every_s": 0.2, "timeout_s": 60}}])
env(HERMES_SESSION_ID=None)
_penv3 = dict((kv.split("=", 1) + [""])[:2] for kv in
              _probe_dump.read_text().splitlines() if "=" in kv) if _probe_dump.exists() else {}
check(_penv3.get("HERMES_SESSION_ID") == "<ABSENT>",
      "S8b the machine gate's until_argv probe launched WITHOUT the inherited "
      "HERMES_SESSION_ID — this leg pins the UNION of the two seams (the boot pop and "
      "the probe-seam strip; removing either ONE alone keeps it green), and the boot "
      "pop ALONE is pinned by S8c (est-sy342.118 item 1 / HOLD 7572485904 B2; "
      f"probe env saw: {_penv3.get('HERMES_SESSION_ID')!r})")
check(_penv3.get("WF_RUN_DEPTH") == "2"
      and _penv3.get("WF_RUN_ID") == "20990101-000006-probe"
      and _penv3.get("HERMES_WF_RUN_DIR", "").endswith("20990101-000006-probe"),
      f"S8b the probe still carries the run's OWN depth pins and run dir (measured law; "
      f"probe env saw: {_penv3!r})")

# The probe-shaped CLI: pins WITHOUT any session id — the level the probe's own
# `wf.py dispatch` is measured at — is refused the 4th level (the law S5 owed,
# re-paid through the real CLI verb the probe would use).
_spec8b = HOME / "s8b-dispatch.json"
_spec8b.write_text(json.dumps({"graph": one_graph("s8b"), "items": ["one", "two"],
                               "wait_s": -1}))
_cli8b = {k: v for k, v in os.environ.items()
          if not k.startswith(("HERMES_WF_", "WF_RUN_", "HERMES_SESSION_"))}
_cli8b.update(WORKFLOW_MAX_DEPTH="3", WF_RUN_DEPTH="3", WF_RUN_ID=deep.name)
_p8b = subprocess.run([sys.executable, str(BUILD / "wf.py"), "dispatch", str(_spec8b)],
                      env=_cli8b, capture_output=True, text=True, timeout=120,
                      cwd=str(BUILD))
try:
    _o8b = json.loads(_p8b.stdout.strip().splitlines()[-1])
except Exception:
    _o8b = {"raw": _p8b.stdout[-300:], "stderr": _p8b.stderr[-300:]}
check(_p8b.returncode == 1 and _o8b.get("error_type") == "workflow_depth_exceeded"
      and _o8b.get("current_depth") == 3 and _o8b.get("max_depth") == 3,
      "S8b a `wf.py dispatch` carrying ONLY the runner's pins (no session id) is refused "
      f"the 4th level (rc={_p8b.returncode} out={json.dumps(_o8b)[:200]})")

# ---------- S8c: the BOOT POP alone has a pin (HOLD 7572485904 B2) ----------
# S8b's probe is defended TWICE (boot pop + probe-seam strip), so it cannot name
# which seam did the work. The boot pop's UNIQUE job is every OTHER runner child:
# a runner booted outside `_spawn_runner` — a direct `wf.py run` CLI boot, or a
# watchdog revive — hands its own environment to its AGENT children (the spawn
# site builds `env = dict(os.environ, …)` and the routed branch's keep-set is a
# second belt there, not a substitute), and no probe-seam strip stands between
# that copy and the child. Plant the residue for a direct-CLI boot and prove the
# fake agent child never sees it. MUT-6 (boot pop removed alone) reddens THIS leg
# and leaves S8b green — the pair is what makes each seam individually pinned.
_agent_sess = s8_home / "agent-session.txt"
env(HERMES_SESSION_ID="sess-direct-cli", FAKE_SESSION_LOG=str(_agent_sess))
lines4 = s8_boot("20990101-000007-cliagent", {"depth": 2}, s8_home / "dump4.txt")
env(HERMES_SESSION_ID=None, FAKE_SESSION_LOG=None)
_t8c = time.time()
while not _agent_sess.exists() and time.time() - _t8c < 30:
    time.sleep(0.1)
_sess_seen = _agent_sess.read_text().splitlines() if _agent_sess.exists() else []
check(_sess_seen == ["<ABSENT>"],
      "S8c a direct-CLI `wf.py run` boot drops the inherited HERMES_SESSION_ID before "
      "any AGENT child env is built — the boot pop ALONE is pinned (est-sy342.118 item 1 "
      f"/ HOLD 7572485904 B2; agent child saw: {_sess_seen!r})")
check(lines4 and lines4[0].split() == ["2", "20990101-000007-cliagent"],
      f"S8c the same boot still re-stamps the agent child's OWN depth pins (child saw: "
      f"{lines4!r})")

# ---------- S9: THE SERVED SHELL — the caller names itself by session alone ----------
# HOLD 7555933012 B1, ported from the reviewer's t8 legs (bank/depthknob-t8-88abd4f0 is
# reference only). A gateway-SERVED node's shell carries HERMES_SESSION_ID and NO
# HERMES_WF_*/WF_RUN_* pins: core's client-env filter (agent/session_client_env.py
# `_travels`) drops every HERMES_* name, and the non-HERMES nesting pair travels only
# when the seat lists it under `terminal.client_env_passthrough` — seat config the door
# cannot assume. The CLI verbs (`wf.py dispatch`) call handle() with NO kwargs, and so
# does any direct act_* caller in that shell, so a gate that trusted only the session
# ARGUMENT bounded nothing on the route every served node actually launches from. The
# cure is one seam: fall back to `_session_env`, the read `_owner_stamp` already uses.
# The trust order is unchanged, so an operator shell stays safe: a non-wf title proves
# no child (depth 1) whatever the ambient env claims.
_srv = RUNS / "20990101-000004-srv"
_srv.mkdir()
(_srv / "run.json").write_text(json.dumps({"name": "srv2", "depth": 2}))
c = sqlite3.connect(db)
c.execute("insert into sessions values ('sess-srv2',?,'cli', null, 1.0)",
          ("wf:20990101-000004-srv:a:0#a1",))
c.commit()
c.close()
env(WORKFLOW_MAX_DEPTH=3, WF_RUN_DEPTH=None, WF_RUN_ID=None, HERMES_WF_RUN_DIR=None)
_nlog9 = HOME / "s9-nesting.txt"
env(HERMES_SESSION_ID="sess-srv2", FAKE_NESTING_LOG=str(_nlog9))
try:
    out, _ = capture_launch({"graph": one_graph("s9c")})       # NO session argument
    _rid9 = out.get("run_id") or ""
    check(out.get("depth") == 3 and out.get("parent_run_id") == _srv.name,
          "S9 HERMES_SESSION_ID in the PROCESS ENV (a served shell: no pins, no session "
          f"argument) joins the caller — the launch is depth 3 with the served parent "
          f"(got {json.dumps(out)[:180]})")
    _j9 = (json.loads((RUNS / _rid9 / "run.json").read_text()) if _rid9 else {})
    check(_j9.get("depth") == 3 and _j9.get("parent_run_id") == _srv.name,
          "S9 the served-shell launch STAMPS depth 3 + the served parent in run.json")
    _t9 = time.time()
    while not _nlog9.exists() and time.time() - _t9 < 60:
        time.sleep(0.1)
    _rows9 = ([r for r in _nlog9.read_text().splitlines() if r.strip()]
              if _nlog9.exists() else [])
    check(_rows9 == [f"3 {_rid9}"],
          "S9 the served-shell parent's runner exports the JOINED level to its child "
          f"(child saw: {_rows9!r})")
    kill_run(_rid9)
finally:
    env(FAKE_NESTING_LOG=None)

# The REAL CLI verb in a served shell's env — the leg the review turned on. `wf.py
# dispatch <spec>` exec's the sibling door and calls handle(spec) with no kwargs.
# wait_s:-1 is the DISCRIMINATOR: the depth gate is the first check in act_dispatch, so
# a gate that PASSED answers 'dispatch wait_s must be…' instead of the refusal.
_spec9 = HOME / "s9-dispatch.json"
_spec9.write_text(json.dumps({"graph": one_graph("s9d"), "items": ["one", "two"],
                              "wait_s": -1}))
_cli9 = {k: v for k, v in os.environ.items()
         if not k.startswith(("HERMES_WF_", "WF_RUN_"))}
_cli9.update(HERMES_SESSION_ID="sess-deep3",       # a node of the DEPTH-3 run
             WORKFLOW_MAX_DEPTH="3")
_n9 = sorted(p.name for p in RUNS.iterdir())
_p9 = subprocess.run([sys.executable, str(BUILD / "wf.py"), "dispatch", str(_spec9)],
                     env=_cli9, capture_output=True, text=True, timeout=120,
                     cwd=str(BUILD))
try:
    _o9 = json.loads(_p9.stdout.strip().splitlines()[-1])
except Exception:
    _o9 = {"raw": _p9.stdout[-300:], "stderr": _p9.stderr[-300:]}
check(_p9.returncode == 1 and _o9.get("error_type") == "workflow_depth_exceeded"
      and _o9.get("current_depth") == 3 and _o9.get("max_depth") == 3,
      "S9 a real `wf.py dispatch` from a served shell (HERMES_SESSION_ID only, no pins) "
      f"is REFUSED the 4th level (rc={_p9.returncode} out={json.dumps(_o9)[:200]})")
check(sorted(p.name for p in RUNS.iterdir()) == _n9,
      "S9 the served-CLI refusal created nothing")
env(HERMES_SESSION_ID=None)

# ---------- S10: the record-gone branch ACTUALLY RUNS (HOLD 7555933012 B2) ----------
# `_depth_session_join` answers 'record-gone:<run_id>'; the gate tested
# `why == "record-gone"`, which never matches, so the documented fail-closed branch was
# dead code: a PROVEN workflow child whose record was reaped launched at depth 1 with no
# parent — the accident this item exists to prevent, wearing the shape of a success.
c = sqlite3.connect(db)
c.execute("insert into sessions values ('sess-reaped',?,'cli', null, 1.0)",
          ("wf:20990101-000005-reaped:a:0#a1",))
c.commit()
c.close()
env(WORKFLOW_MAX_DEPTH=3, WF_RUN_DEPTH=None, WF_RUN_ID=None, HERMES_WF_RUN_DIR=None,
    HERMES_SESSION_ID=None)
_n10 = sorted(p.name for p in RUNS.iterdir())
for _lbl, _a10 in (("run", {}), ("dry_run", {"dry_run": True})):
    o = door.act_run({"graph": one_graph("s10" + _lbl), "_session_id": "sess-reaped", **_a10})
    check(o.get("error_type") == "workflow_depth_exceeded"
          and o.get("detail") == "caller-run-record-unreadable"
          and o.get("parent_run_id") == "20990101-000005-reaped"
          and o.get("max_depth") == 3,
          f"S10 a proven child whose run record is reaped fails CLOSED on {_lbl} with the "
          f"cap's own error_type and detail caller-run-record-unreadable "
          f"(got {json.dumps(o)[:220]})")
o = door.act_dispatch({"graph": one_graph("s10b"), "items": ["one", "two"],
                       "_session_id": "sess-reaped"})
check(o.get("error_type") == "workflow_depth_exceeded"
      and o.get("detail") == "caller-run-record-unreadable" and "rows" not in o,
      f"S10 the batch refuses WHOLE on a reaped caller record (got {json.dumps(o)[:220]})")
check(sorted(p.name for p in RUNS.iterdir()) == _n10,
      "S10 the fail-closed refusals created nothing")

# ---------- S11: knobs on STATUS only when the value is INVALID (HOLD B3) ----------
# The suite pins WORKFLOW_MAX_DEPTH=64 (valid) for every case, and
# `test_wait_payload_76` leg (g) compares the small terminal `status` answer
# BYTE-FOR-BYTE against origin/main. Shipping the block whenever the env merely EXISTS
# made the reviewed wire differ from main for any caller who set a legal override — a
# 65-byte delta on the answer a gate branches on. Acceptance #1 asks for honesty where
# silence would lie (an INVALID value); `doctor_version` keeps reporting always.
env(WORKFLOW_MAX_DEPTH=64, WF_RUN_DEPTH=None, WF_RUN_ID=None, HERMES_WF_RUN_DIR=None)
st = door.act_status({"run_id": top_rid})
dv = door.act_doctor_version({})
check("knobs" not in st
      and dv["knobs"]["WORKFLOW_MAX_DEPTH"] == {"value": 64, "source": "env"},
      f"S11 a VALID override moves the doctor report but NOT the status wire "
      f"(status knobs={st.get('knobs')!r})")
env(WORKFLOW_MAX_DEPTH="wide")
st = door.act_status({"run_id": top_rid})
check(st.get("knobs") == {"WORKFLOW_MAX_DEPTH":
                          {"value": 3, "source": "default", "ignored": "wide"}},
      f"S11 an INVALID value STILL reports on status — the default fallback is never "
      f"silent (got {st.get('knobs')!r})")
env(WORKFLOW_MAX_DEPTH=None)

# ---------- S12: the door's runner-env builder sheds the session id (item 1) ----------
# The reviewer's forced repro class (MERGE 7561287866 item 1): pins
# WF_RUN_ID/WF_RUN_DEPTH=3 PLUS HERMES_SESSION_ID of a NON-wf session — the
# session join ranks first (a proven row outranks the pins; that law is
# UNCHANGED, S5 proves it), so a helper or gate script carrying an inherited
# id read NOT a child and bought the 4th level. The door's ranking is the
# right one; the runner-side cure (S8b) makes sure a runner and its non-agent
# children never CARRY that inherited id. This leg tests the seam directly.
_b12 = getattr(door, "_runner_spawn_env", None)
check(_b12 is not None,
      "S12 the door exposes its runner-env builder at a testable seam "
      "(_runner_spawn_env, extracted from _spawn_runner)")
if _b12 is not None:
    env(HERMES_SESSION_ID="sess-lane-ambient")
    _e12 = _b12(RUNS / "20990101-000008-builder")
    check("HERMES_SESSION_ID" not in _e12,
          "S12 the runner's spawn env carries NO HERMES_SESSION_ID — the runner is "
          "not an agent (est-sy342.118 item 1)")
    check(_e12.get("HERMES_HOME") == str(HOME)
          and _e12.get("PATH") == os.environ.get("PATH"),
          "S12 the drop removes ONE name only: the profile stamp and the rest of "
          "the environment ride unchanged")
    check(os.environ.get("HERMES_SESSION_ID") == "sess-lane-ambient",
          "S12 the builder never mutates the DOOR's own env (the session join "
          "still reads it there — the S9 served route is intact)")
    env(HERMES_SESSION_ID=None)

# ---------- S13: the shared helper has teeth under a SOLO poison (FU-D) ----------
# #945 replaced this file's inline pin-clearing with the shared helper, and the
# review of that PR read the call and found it doing nothing: the file clears the
# nesting pins itself at S2, and its sandbox state.db holds no row an ambient
# session id could match, so the helper's extra scrubs rode nothing. Main behaves
# the same, so the PR lost no coverage — it just never GAINED any here. This leg
# supplies the missing shape: seed a row the ambient env CAN name, poison with
# the SESSION ID ALONE (no nesting pins at all), and show both halves — the
# poison really reaches the door, and one helper call removes it.
_c13 = sqlite3.connect(HOME / "state.db")
_c13.execute("insert into sessions values ('sess-solo-poison',?,'cli', null, 1.0)",
             (f"wf:{top_rid}:a:0#a1",))
_c13.commit()
_c13.close()
env(WF_RUN_DEPTH=None, WF_RUN_ID=None, HERMES_WF_RUN_DIR=None,
    HERMES_SESSION_ID="sess-solo-poison", HERMES_UI_SESSION_ID="sess-solo-poison")
out, _ = capture_launch({"graph": one_graph("s13a")})
check(out.get("run_id") and out.get("depth") == 2 and out.get("parent_run_id") == top_rid,
      "S13 a SOLO session-id poison reaches the door: with NO nesting pins, an ambient "
      "HERMES_SESSION_ID whose row names a run joins that record and the launch is a "
      "CHILD at depth 2 — the exposure the shared helper exists to remove, and the shape "
      "the WF-pair poison could not show (est-sy342.141 FU-D)")
kill_run(out.get("run_id"))
_cleared = _caller_scrub.scrub_caller_identity()
out, _ = capture_launch({"graph": one_graph("s13b")})
check(out.get("run_id") and "depth" not in out and not out.get("parent_run_id"),
      "S13 one helper call and the same launch is a FRESH top-level family again — the "
      "call in this file now has teeth of its own (est-sy342.141 FU-D; reversal: drop "
      "the call, or make it pop nothing, and THIS check reddens while every other leg "
      "stays green)")
check(set(_cleared) >= {"HERMES_SESSION_ID", "HERMES_UI_SESSION_ID", "WF_RUN_ID",
                        "WF_RUN_DEPTH"},
      "S13 the helper names both session-id spellings and both nesting pins, so a served "
      "shell of either kind and a child shell both scrub clean on one call")
# est-sy342.153 FU-6 (HOLD 7580221659): every other leg kills its own run; this
# launch was left to the atexit `_sweep_runs`, so the leg ended holding a live
# runner and the teardown did the leg's housekeeping. The kill now rides the leg,
# and its effect is OBSERVED by its SIGNATURE, not by terminality: a fake-node run
# finishes on its own within seconds, so `status == "stopped"` (what act_stop
# records) is the only answer that can mean "the leg stopped it". Reversal: drop
# the kill_run and THIS check reddens with the self-completion status in the
# detail, while every other leg stays green — the sweep still tears the family
# down at exit, which is exactly why the pin lives here.
kill_run(out.get("run_id"))
_s13b_stopped = None
for _ in range(50):
    st = door.act_status({"run_id": out["run_id"]})
    if st.get("status") == "stopped":
        _s13b_stopped = True
        break
    if st.get("status") in ("done", "partial", "failed"):
        break
    time.sleep(0.2)
check(_s13b_stopped, "S13 the s13b relaunch is stopped BY THE LEG: the run reaches "
                     "status 'stopped' (act_stop's signature), not a self-completion "
                     "— the atexit sweep is a backstop, not a plan (est-sy342.153 FU-6)")
if not _s13b_stopped:
    # est-sy342.162 FU-3: the observed status is failure detail, not label text —
    # interpolated, a PASS line read "not a self-completion 'stopped'" and
    # contradicted itself on the very status that justified the pass.
    print("  S13 detail: observed terminal status", repr(st.get("status")))
env(HERMES_SESSION_ID=None, HERMES_UI_SESSION_ID=None)

# ---------- S14: the law the depth-only clause states is pinned in the docs (FU-A) ----------
# references/operations.md carries the knob paragraph that FU-1 rewrote, and a law
# that lives only in prose can be dropped by a later edit with nothing red. The leg
# locates the shipped bullet and requires the depth-only clause IN IT — and the same
# predicate must REJECT the bullet with the clause cut, so the leg tests the law
# rather than praying at a substring (est-sy342.141 FU-A).
_DOC14 = (BUILD / "references" / "operations.md").read_text(encoding="utf-8")
_DOC14_LINES = _DOC14.splitlines()
_BULL14_I = next((i for i, ln in enumerate(_DOC14_LINES)
                  if "**The nesting-depth knob" in ln), -1)
_BULL14 = ""
if _BULL14_I >= 0:
    _BULL14_PARTS = []
    for _ln in _DOC14_LINES[_BULL14_I:]:
        if not _ln.strip():
            break
        _BULL14_PARTS.append(_ln)
    # The bullet is wrapped at sentence ends to stay under read_file's
    # 2,000-char line cap; the predicate reads the full logical bullet.
    _BULL14 = " ".join(" ".join(_BULL14_PARTS).split())
_DEPTH_ONLY14 = re.compile(r"a depth-only `WF_RUN_DEPTH` pin[^;]*?\bIGNORED\b[^.]*?"
                           r"buys top-level depth", re.S)
check(_BULL14 != "" and bool(_DEPTH_ONLY14.search(_BULL14)),
      "S14 references/operations.md still states the depth-only clause S2/FU5 proves: a "
      "lone WF_RUN_DEPTH pin is IGNORED and buys top-level depth, not nesting credit")
_CUT14 = _DEPTH_ONLY14.sub("the caller is not a child", _BULL14, count=1)
check(_CUT14 != _BULL14 and not _DEPTH_ONLY14.search(_CUT14),
      "S14 the docs predicate has teeth: the same bullet with the depth-only clause "
      "rewritten away fails it, so a docs edit that deletes the law cannot pass this leg")

print(f"\n{'ALL ' + str(ok) + ' CHECKS PASSED' if not failures else str(len(failures)) + ' FAILURE(S)'}")
if failures:
    sys.exit(1)
