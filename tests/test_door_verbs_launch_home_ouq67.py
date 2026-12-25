#!/usr/bin/env python3
"""est-ouq67 — the door's run-scoped verbs take the RUN's seat home from
run.json `launch_home` (est-aice1), not the door's own hermes_home().

est-aice1 made run.json record the accepting home. A shared runs root (#42)
holds runs accepted by another home (a profile gateway pinned to the estate
root, a test gateway). The door verbs that act on ONE run — the gateway cancel
dial on stop/kill, the steer push, and their state.db session lookup — still
resolved the caller's home, so from a door serving another profile they read
the wrong state.db and dialled the wrong gateway's control socket.

Dispatch admits NEW runs: their launch_home is this door's accepting home by
construction (_identity_stamps), so the probe child that gates the batch pins
that same home — now through the one _accepting_home() value and an explicit
`home` argument, so probe and runs cannot drift.

Legs:
  1  steer push: session row + dial come from the run's launch_home (the
     door home's state.db holds a DIFFERENT session under the same title, so
     a caller-home lookup picks the wrong session).
  2  gateway cancel (stop/kill): the custody pin and the cancel dial ride the
     run's home; the report settles instead of refusing "custody changed".
  3  dispatch probe child: HERMES_HOME is the accepting home the batch's runs
     get as launch_home, and an explicit home argument is honoured.

Run: WF_RUNS_ROOT=$(mktemp -d) /opt/hermes/.venv/bin/python tests/test_door_verbs_launch_home_ouq67.py
"""
import importlib.util
import json
import os
import shutil
import sqlite3
import subprocess
import sys
import tempfile
from pathlib import Path
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
TMP = Path(tempfile.mkdtemp(prefix="wf-ouq67-verbs-"))
DOOR_HOME = TMP / "profiles" / "other"
RUN_HOME = TMP / "home"
RUNS = TMP / "runs"
for _d in (DOOR_HOME, RUN_HOME, RUNS):
    _d.mkdir(parents=True, exist_ok=True)
os.environ["HERMES_HOME"] = str(DOOR_HOME)
os.environ["WF_RUNS_ROOT"] = str(RUNS)
sys.path.insert(0, str(ROOT))
import wf_caller_scrub  # noqa: E402
wf_caller_scrub.scrub_caller_identity()
import wf_test_isolation as _iso71  # noqa: E402
spec = importlib.util.spec_from_file_location("ouq67_door", ROOT / "__init__.py")
door = importlib.util.module_from_spec(spec)
spec.loader.exec_module(door)
_iso71.install(door)

fails = total = 0


def check(label, cond, detail=""):
    global fails, total
    total += 1
    print(("PASS " if cond else "FAIL ") + label
          + ("" if cond or not detail else f"  {detail[:400]}"), flush=True)
    if not cond:
        fails += 1


def seed_db(home, title, sid, gen):
    db = home / "state.db"
    c = sqlite3.connect(str(db))
    try:
        c.execute("create table if not exists sessions (id text primary key, title text, "
                  "ended_at text, runtime_generation integer)")
        c.execute("insert or replace into sessions (id,title,ended_at,runtime_generation) "
                  "values (?,?,?,?)", (sid, title, None, gen))
        c.commit()
    finally:
        c.close()


def mkrun(name, launch_home):
    r = RUNS / name
    (r / "nodes").mkdir(parents=True, exist_ok=True)
    (r / "gates").mkdir(exist_ok=True)
    (r / "graph.json").write_text(json.dumps(
        {"name": name, "nodes": [{"id": "n", "type": "agent", "goal": "x"}]}))
    meta = {"name": name, "hermes_bin": "/nonexistent", "node_timeout": 30}
    if launch_home is not None:
        meta["launch_home"] = str(launch_home)
    (r / "run.json").write_text(json.dumps(meta))
    return r


TITLE = "wf:ouq67-run:n:11223344.aabbcc#a0"
RUN_SID = "local-run-home-sid"
DOOR_SID = "local-door-home-sid"
seed_db(RUN_HOME, TITLE, RUN_SID, 3)
seed_db(DOOR_HOME, TITLE, DOOR_SID, 9)


class SteerWake:
    def __init__(self):
        self.calls = []

    def steer_push(self, session_id, text, execution_generation, home, timeout=None):
        self.calls.append({"sid": session_id, "gen": execution_generation,
                           "home": str(home), "text": text})
        return {"delivered": True, "status": "ok"}


class CancelWake:
    def __init__(self):
        self.calls = []

    def cancel_attempts(self, entries, home, budget_s=None):
        self.calls.append({"entries": [dict(e) for e in entries], "home": str(home)})
        return {"schema": "wake-native-cancel/v1", "endpoint": True,
                "sessions": [{"title": e.get("title"), "session_id": e.get("session_id"),
                              "outcome": "settled", "reason": "readback_idle",
                              "cancelled_admissions": []} for e in entries]}


# ---------------- 1 — steer push rides the run's home ----------------------
r1 = mkrun("steer-run", RUN_HOME)
wake = SteerWake()
with patch.object(door, "_wake_native", lambda: wake), \
     patch.object(door._common, "spawn_record_live",
                  lambda r, nid: [{"pid": os.getpid(), "skey": TITLE}]):
    out = door._steer_push(r1, "n", "hello")
check("1a the steer push reads the session row in the RUN's state.db",
      out.get("delivered") is True and out.get("session_id") == RUN_SID,
      json.dumps(out))
check("1b the steer push dials the RUN's gateway (home = launch_home, not the door's)",
      len(wake.calls) == 1 and wake.calls[0]["home"] == str(RUN_HOME)
      and wake.calls[0]["gen"] == 3,
      json.dumps(wake.calls))

# a run with no launch_home keeps the door's own home (pre-stamp runs)
r_old = mkrun("steer-old", None)
wake2 = SteerWake()
with patch.object(door, "_wake_native", lambda: wake2), \
     patch.object(door._common, "spawn_record_live",
                  lambda r, nid: [{"pid": os.getpid(), "skey": TITLE}]):
    out_old = door._steer_push(r_old, "n", "hello")
check("1c a pre-stamp run falls back to the door's own home",
      out_old.get("delivered") is True and wake2.calls
      and wake2.calls[0]["home"] == str(DOOR_HOME)
      and wake2.calls[0]["sid"] == DOOR_SID,
      json.dumps({"out": out_old, "calls": wake2.calls}))

# ---------------- 2 — gateway cancel rides the run's home ------------------
r2 = mkrun("cancel-run", RUN_HOME)
custody = [{"node": "n", "title": TITLE, "session_id": RUN_SID, "pid": 4242}]
cw = CancelWake()
with patch.object(door, "_wake_native", lambda: cw):
    suffix = door._gateway_cancel_suffix(custody, r2, why="stop")
check("2a the cancel dial rides the RUN's home and the turn settles",
      len(cw.calls) == 1 and cw.calls[0]["home"] == str(RUN_HOME)
      and "1 settled" in suffix and "never dialled" not in suffix,
      suffix[:400])
check("2b the pinned custody session is the RUN home's row (no custody-changed refusal)",
      cw.calls and cw.calls[0]["entries"]
      and cw.calls[0]["entries"][0]["session_id"] == RUN_SID,
      json.dumps(cw.calls)[:300])

# ---------------- 3 — dispatch probe child home ----------------------------
class FakeCP:
    returncode = 0
    stderr = ""
    stdout = json.dumps({"ok": True, "door_enabled": True, "seats": {"live": 0, "cap": 8},
                         "park": {"waited_s": 0.0, "outcome": None}}) + "\n"


seen = []


def fake_run(argv, **kw):
    seen.append({"env": dict(kw.get("env") or {})})
    return FakeCP()


with patch.object(door.subprocess, "run", fake_run):
    out1, why1 = door._dispatch_gate_child({"wait_s": 0.0})
    try:
        out2, why2 = door._dispatch_gate_child({"wait_s": 0.0}, home=RUN_HOME)
    except TypeError:                      # 2.9.6: no home argument exists
        out2 = None
stamps = door._identity_stamps({}, {"name": "x", "nodes": [{"id": "a", "type": "agent"}]})
check("3a the dispatch probe child pins the accepting home the batch's runs record "
      "as launch_home",
      out1 is not None and seen and seen[0]["env"].get("HERMES_HOME")
      == stamps.get("launch_home") == str(DOOR_HOME),
      json.dumps([stamps, seen[0]["env"].get("HERMES_HOME") if seen else None]))
check("3b an explicit home argument reaches the probe child's HERMES_HOME",
      out2 is not None and len(seen) == 2
      and seen[1]["env"].get("HERMES_HOME") == str(RUN_HOME),
      json.dumps(seen[1]["env"].get("HERMES_HOME") if len(seen) > 1 else None))
print(f"TOTAL {total - fails} PASS {fails} FAIL")
shutil.rmtree(TMP, ignore_errors=True)
sys.exit(1 if fails else 0)
