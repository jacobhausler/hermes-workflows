#!/usr/bin/env python3
"""est-sy342.110 (#447) — WORKFLOW_MAX_DEPTH: the nested-launch depth knob.

A workflow node may launch its own workflows; the DOOR counts the nesting and
bounds it at WORKFLOW_MAX_DEPTH (default 3). This file proves the row's
acceptance criteria, focused and hermetic (scratch HERMES_HOME, scratch runs
root, no network, one real runner boot):

  S1 the parse family: unset -> 3, clean ints pass, every invalid shape falls
     back to the default WITH a stderr WARN line and the raw named back;
  S2 the ladder: a depth-0 caller launches at 1, a depth-2 caller at 3, a
     depth-3 caller is refused, and the refusal (real AND dry-run previews
     alike) is one typed error naming knob, depth and cap that created nothing
     — no run dir, no lane entry, no runner;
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
     hand-stamped depth-2 run whose single shell node dumps its environment.

Run: python3 tests/test_nested_depth_knob_sy342110.py
"""
import importlib.util
import json
import os
import shutil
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
# a solo run of this file must see the same law.
os.environ.pop("HERMES_SESSION_ID", None)
os.environ["HERMES_WF_HERMES_BIN"] = str(HERE / "fake")   # door-resolved hermes bin
os.environ["WF_SEATS_DIR"] = str(SEATS)
sys.path.insert(0, str(BUILD))
import wfcommon  # noqa: E402

_spec = importlib.util.spec_from_file_location("doorSY342110", BUILD / "__init__.py")
door = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(door)
sys.path.insert(0, str(HERE))
import wf_test_isolation  # noqa: E402
wf_test_isolation.install(door)   # est-71 shelf isolation: pin settings.runs_root

ok = 0


def check(cond, msg):
    global ok
    assert cond, msg
    ok += 1
    print("PASS", msg)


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


if HOME.exists():
    shutil.rmtree(HOME)
HOME.mkdir(parents=True)
SEATS.mkdir(parents=True)

# ---------- S1: the parse family ----------
env(WORKFLOW_MAX_DEPTH=None)
check(wfcommon.workflow_max_depth() == (3, None),
      "S1 unset knob reads the default 3, clean")
env(WORKFLOW_MAX_DEPTH=5)
check(wfcommon.workflow_max_depth() == (5, None), "S1 knob=5 parses clean")
for bad in ("0", "-2", "seven", "3.5"):   # an all-whitespace value is UNSET (the first check)
    env(WORKFLOW_MAX_DEPTH=None)
    env(WORKFLOW_MAX_DEPTH=bad)
    e = StringIO()
    with redirect_stderr(e):
        cap, invalid = wfcommon.workflow_max_depth()
    check(cap == 3 and invalid == bad.strip() and
          "WORKFLOW_KNOB_WARN" in e.getvalue() and bad.strip() in e.getvalue(),
          f"S1 invalid {bad!r} falls back to 3 and WARNS, naming the raw value")

# ---------- S2: the ladder, and a refusal that created nothing ----------
env(WORKFLOW_MAX_DEPTH=3, WF_RUN_DEPTH=None, WF_RUN_ID=None, HERMES_WF_RUN_DIR=None)
out, errtxt = capture_launch({"graph": one_graph("l0"), "dry_run": True})
check(out.get("ok") and out.get("dry_run") and "depth" not in out,
      "S2 top-level dry_run previews at depth 1 — no depth keys on a level-1 answer")
out, _ = capture_launch({"graph": one_graph("l2"), "dry_run": True})
env(WF_RUN_DEPTH=1)
out, _ = capture_launch({"graph": one_graph("l2"), "dry_run": True})
check(out.get("ok") and out.get("depth") == 2 and out.get("parent_run_id") is None,
      "S2 a depth-1 caller's dry_run preview shows the depth it would start at")
env(WF_RUN_DEPTH=2)
out, _ = capture_launch({"graph": one_graph("l3"), "dry_run": True})
check(out.get("ok") and out.get("depth") == 3,
      "S2 the third level still launches (default cap 3 = node calls node calls node)")
env(WF_RUN_DEPTH=3)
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
check(run_json.get("depth") == 4 and "parent_run_id" not in run_json,
      "S2 a depth-only pin stamps depth 4 with no parent (honest absence)")
check(out.get("depth") == 4 and out.get("parent_run_id") is None,
      "S2 the nested launch answer echoes the level it started at")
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
check(out.get("error_type") == "workflow_depth_exceeded",
      "S5 with no session row an ambient depth pin still decides (fall-through law)")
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
env(WF_RUN_DEPTH=None)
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
env(WORKFLOW_MAX_DEPTH=3, WF_RUN_DEPTH=3)
n_before = sorted(p.name for p in RUNS.iterdir())
out = door.act_dispatch({"graph": one_graph("batch"), "items": ["one", "two"]})
n_after = sorted(p.name for p in RUNS.iterdir())
check(out.get("error_type") == "workflow_depth_exceeded" and "rows" not in out,
      "S6 the batch is refused as one typed error — no rows, no gate probe, no park")
check(n_before == n_after, "S6 the refusal created no run dirs")
env(WORKFLOW_MAX_DEPTH=None, WF_RUN_DEPTH=None)

# ---------- S7: the invalid knob reports on every knobs surface ----------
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


def s8_boot(name, meta_extra, dump):
    run = s8_runs / name
    (run / "nodes").mkdir(parents=True)
    (run / "gates").mkdir()
    (run / "graph.json").write_text(json.dumps(
        {"name": name, "nodes": [{"id": "a", "type": "agent", "goal": "x"}]}))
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

print(f"\nALL {ok} CHECKS PASSED")
