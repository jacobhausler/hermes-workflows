#!/usr/bin/env python3
"""est-pz7hm — stop/steer trust: real exception class, bounded cancel retry,
turns still running named by stop and status, and managed children by default.

Covers the plugin half of the 2026-12-23 failure:
  * wake_native keeps the exception CLASS in an unclassified transport reason
    (transport_error:<Class>) instead of a bare transport_error, never prose;
  * a gateway `session.steer` refusal `unsupported_control` (managed workers have
    no steer seam in Hermes core) is named as such;
  * runner exit re-dials an unresolved canonical cancel until settled/stale or
    a bounded attempt/window limit;
  * stop names the unresolved turns and writes the cancel report; status names
    them as turns_running;
  * managed children keep the v2.9.2 rule: --managed whenever the configured
    CLI advertises it (the measured latency win), WORKFLOW_CHILD_MANAGED=0 is
    the only off value, and the probe fails open.
"""
import importlib.util
import json
import os
import sqlite3
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
TMP = Path(tempfile.mkdtemp(prefix="wf-pz7hm-"))
HOME = TMP / "home"
RUNS = HOME / "workflows"
(HOME).mkdir(parents=True)
RUNS.mkdir(parents=True)
os.environ["HERMES_HOME"] = str(HOME)
os.environ["WF_RUNS_ROOT"] = str(RUNS)
sys.path.insert(0, str(ROOT))

import wake_native as WN  # noqa: E402
import wfcommon  # noqa: E402
spec = importlib.util.spec_from_file_location("pz7hm_door", ROOT / "__init__.py")
door = importlib.util.module_from_spec(spec)
spec.loader.exec_module(door)
spec2 = importlib.util.spec_from_file_location("pz7hm_wf", ROOT / "wf.py")
wf = importlib.util.module_from_spec(spec2)
spec2.loader.exec_module(wf)

FAILED = []


def check(label, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + label + (f"  [{str(detail)[:400]}]" if detail and not cond else ""))
    if not cond:
        FAILED.append(label)


class GatewayRPCError(Exception):
    pass


# ---- 1. the reason keeps the real exception class, never prose/secrets ----
def free(err_value):
    return WN._unclassified_reason(err_value)


r = free(RuntimeError("Bearer canary-secret-should-not-ride"))
check("1: unknown exception reason keeps the class",
      r == "transport_error:RuntimeError", r)
check("1: the reason never carries the exception prose/secret",
      "canary" not in r and "Bearer" not in r, r)
check("1: unlisted GatewayRPCError keeps its class (membership law intact)",
      free(GatewayRPCError("ghp_token_shaped")) == "transport_error:GatewayRPCError")
check("1: protocol steer refusal is a named code, not a transport error",
      WN._reason(GatewayRPCError("unsupported_control")) == "unsupported_control",
      WN._reason(GatewayRPCError("unsupported_control")))
check("1: an unlisted RPC code still yields no raw code",
      WN._reason(GatewayRPCError("ghp_74...Beef")) == "")

# ---- 2. runner exit retries an unresolved cancel, bounded ----
def mk_run(name):
    r = RUNS / name
    (r / "nodes").mkdir(parents=True)
    (r / "gates").mkdir()
    (r / "graph.json").write_text(json.dumps({
        "name": name, "nodes": [{"id": "sleeper", "type": "agent", "goal": "x"}]}))
    (r / "run.json").write_text(json.dumps({
        "name": name, "started": "2026-09-01T00:00:00+00:00", "node_timeout": 30}))
    return r


def seed_db(home, title, sid):
    db = home / "state.db"
    c = sqlite3.connect(str(db))
    try:
        c.execute("create table if not exists sessions (id text primary key, title text, "
                  "ended_at text, runtime_generation integer)")
        c.execute("insert or replace into sessions (id,title,ended_at,runtime_generation) "
                  "values (?,?,?,?)", (sid, title, None, 1))
        c.commit()
    finally:
        c.close()
    return db


def reset_db(home):
    db = home / "state.db"
    if db.exists():
        db.unlink()


class FakeWake:
    def __init__(self, reports):
        self.reports = list(reports)
        self.calls = []

    def cancel_attempts(self, entries, home, budget_s=None):
        self.calls.append([dict(e) for e in entries])
        return self.reports.pop(0) if self.reports else self.reports_last

    @property
    def reports_last(self):
        return self._last

    def __getattr__(self, name):
        raise AttributeError(name)


class FadeWake:
    """Unresolved first, settled second — the field's lost-dial shape."""
    def __init__(self, title, sid, unresolved_reason="transport_error:RuntimeError"):
        self.title, self.sid = title, sid
        self.unresolved_reason = unresolved_reason
        self.calls = []

    def cancel_attempts(self, entries, home, budget_s=None):
        self.calls.append([dict(e) for e in entries])
        if len(self.calls) == 1:
            sess = [{"title": self.title, "session_id": self.sid,
                     "outcome": "unresolved", "reason": self.unresolved_reason,
                     "cancelled_admissions": []}]
        else:
            sess = [{"title": self.title, "session_id": self.sid,
                     "outcome": "settled", "reason": "readback_idle",
                     "cancelled_admissions": [], "interrupted_generations": [1]}]
        return {"schema": "wake-native-cancel/v1", "endpoint": True, "sessions": sess}


class NeverWake:
    def __init__(self, title, sid):
        self.title, self.sid = title, sid
        self.calls = []

    def cancel_attempts(self, entries, home, budget_s=None):
        self.calls.append([dict(e) for e in entries])
        return {"schema": "wake-native-cancel/v1", "endpoint": True,
                "sessions": [{"title": self.title, "session_id": self.sid,
                              "outcome": "unresolved", "reason": "transport_error:RuntimeError",
                              "cancelled_admissions": []}]}


def meta_for(run):
    return {"_run": run, "hermes_bin": "/nonexistent", "_spawn_n": {},
            "_procs_lock": threading.Lock(), "_procs": {}, "_stop": threading.Event(),
            "owner_turn_cancel_s": 2.0}


reset_db(HOME)
title = "wf:retryrun:sleeper:11223344.aabbcc#a0"
sid = "local-retry-sid"
seed_db(HOME, title, sid)
run = mk_run("retryrun")
wake = FadeWake(title, sid)
with patch.object(wf, "_WAKE_NATIVE", wake), patch.object(wf, "_WAKE_NATIVE_TRIED", True), \
     patch.object(wf, "hermes_home", lambda: HOME), \
     patch.object(wf, "TURN_CANCEL_RETRY_SLEEP_S", 0.01):
    wf._end_run_turns(meta_for(run), why="test-retry")
evs = [json.loads(l) for l in (run / "events.jsonl").read_text().splitlines() if l.strip()]
tc = [e for e in evs if e.get("event") == "runner.turn_cancel"]
check("2: the runner re-dials an unresolved cancel and settles on the retry",
      len(wake.calls) == 2 and len(tc) == 1
      and tc[0]["cancel"]["sessions"][0]["outcome"] == "settled"
      and tc[0]["cancel"].get("attempts") == 2, json.dumps(tc)[:500])

reset_db(HOME)
title2 = "wf:neverrun:sleeper:11223344.aabbcc#a0"
sid2 = "local-never-sid"
seed_db(HOME, title2, sid2)
run2 = mk_run("neverrun")
never = NeverWake(title2, sid2)
t0 = time.monotonic()
with patch.object(wf, "_WAKE_NATIVE", never), patch.object(wf, "_WAKE_NATIVE_TRIED", True), \
     patch.object(wf, "hermes_home", lambda: HOME), \
     patch.object(wf, "TURN_CANCEL_RETRY_SLEEP_S", 0.01):
    wf._end_run_turns(meta_for(run2), why="test-bound")
took = time.monotonic() - t0
evs2 = [json.loads(l) for l in (run2 / "events.jsonl").read_text().splitlines() if l.strip()]
tc2 = [e for e in evs2 if e.get("event") == "runner.turn_cancel"]
check("2: an always-unresolved cancel is bounded by TURN_CANCEL_RETRY_MAX attempts",
      len(never.calls) == wf.TURN_CANCEL_RETRY_MAX and tc2
      and tc2[-1]["cancel"].get("attempts") == wf.TURN_CANCEL_RETRY_MAX and took < 5.0,
      (len(never.calls), took, json.dumps(tc2)[:400]))
saved = json.loads((run2 / "turn_cancel.json").read_text())
check("2: the unresolved report is persisted for status",
      saved["sessions"][0]["title"] == title2 and saved["sessions"][0]["outcome"] == "unresolved",
      json.dumps(saved)[:300])

# ---- 3. stop names unresolved turns; status names them as turns_running ----
class OneShot:
    def __init__(self, title, sid, reason="transport_error:RuntimeError"):
        self.title, self.sid, self.reason = title, sid, reason

    def cancel_attempts(self, entries, home, budget_s=None):
        return {"schema": "wake-native-cancel/v1", "endpoint": True,
                "sessions": [{"title": e.get("title"), "session_id": e.get("session_id"),
                              "outcome": "unresolved", "reason": self.reason,
                              "cancelled_admissions": []} for e in entries]}


run3 = mk_run("stoprun")
title3 = "wf:stoprun:sleeper:11223344.aabbcc#a0"
sid3 = "local-stop-sid"
seed_db(HOME, title3, sid3)
custody = [{"node": "sleeper", "title": title3, "session_id": sid3, "pid": 12345}]
with patch.object(door, "_wake_native", lambda: OneShot(title3, sid3)):
    suffix = door._gateway_cancel_suffix(custody, run3, why="stop")
check("3: stop names the unresolved turn (node + title) and its error class",
      "1 unresolved (transport_error:RuntimeError)" in suffix
      and "sleeper" in suffix and title3 in suffix, suffix)
st = door.act_status({"run_id": "stoprun"})
tr = st.get("turns_running") or []
check("3: status names the still-running turn and its reason",
      len(tr) == 1 and tr[0].get("title") == title3 and tr[0].get("node") == "sleeper"
      and tr[0].get("reason") == "transport_error:RuntimeError", json.dumps(st)[:500])
# a settled report clears the active list (no stale turns_running)
class SettledShot:
    def cancel_attempts(self, entries, home, budget_s=None):
        return {"schema": "wake-native-cancel/v1", "endpoint": True,
                "sessions": [{"title": e["title"], "session_id": e["session_id"],
                              "outcome": "settled", "reason": "readback_idle",
                              "cancelled_admissions": []} for e in entries]}
with patch.object(door, "_wake_native", lambda: SettledShot()):
    door._gateway_cancel_suffix(custody, run3, why="stop")
check("3: a settled cancel clears turns_running",
      "turns_running" not in door.act_status({"run_id": "stoprun"}),
      json.dumps(door.act_status({"run_id": "stoprun"}))[:300])

# ---- 4. managed children keep the v2.9.2 default; WORKFLOW_CHILD_MANAGED=0 is off ----
fake_bin = TMP / "fakehermes"
fake_bin.write_text("#!/bin/sh\nif [ \"$1\" = chat ] && [ \"$2\" = --help ]; then\n"
                    "  echo '  --managed   run this turn out of process'\n  exit 0\nfi\nexit 1\n")
fake_bin.chmod(0o755)
os.environ.pop("WORKFLOW_CHILD_MANAGED", None)
wf._CLI_HELP.clear()
meta4 = {"_run": mk_run("manageddefault"), "hermes_bin": str(fake_bin)}
with patch.object(wf, "_CLI_HELP_LOCK", threading.RLock()):
    on = wf._child_managed_requested(meta4)
ev4 = [json.loads(l) for l in (meta4["_run"] / "events.jsonl").read_text().splitlines() if l.strip()]
check("4: unset WORKFLOW_CHILD_MANAGED rides the measurement (capable -> --managed)",
      on is True and any(e.get("event") == "dispatch.managed_probe"
                         and e.get("outcome") == "capable" for e in ev4), (on, ev4))
os.environ["WORKFLOW_CHILD_MANAGED"] = "off"
wf._CLI_HELP.clear()
meta5 = {"_run": mk_run("managedauto"), "hermes_bin": str(fake_bin)}
with patch.object(wf, "_CLI_HELP_LOCK", threading.RLock()):
    other = wf._child_managed_requested(meta5)
check("4: any value other than 0 stays auto (off is the only off value)",
      other is True, other)
os.environ["WORKFLOW_CHILD_MANAGED"] = "0"
wf._CLI_HELP.clear()
meta6 = {"_run": mk_run("managedoff"), "hermes_bin": str(fake_bin)}
with patch.object(wf, "_CLI_HELP_LOCK", threading.RLock()):
    off = wf._child_managed_requested(meta6)
ev6 = [json.loads(l) for l in (meta6["_run"] / "events.jsonl").read_text().splitlines() if l.strip()]
check("4: WORKFLOW_CHILD_MANAGED=0 turns --managed off without probing",
      off is False and any(e.get("event") == "dispatch.managed_probe"
                           and e.get("outcome") == "off" for e in ev6), (off, ev6))
os.environ.pop("WORKFLOW_CHILD_MANAGED", None)
wf._CLI_HELP.clear()

print(("FAILED " + json.dumps(FAILED)) if FAILED else "ALL PASS est-pz7hm")
sys.exit(1 if FAILED else 0)
