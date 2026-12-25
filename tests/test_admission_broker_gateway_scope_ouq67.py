#!/usr/bin/env python3
"""est-ouq67 — the admission door counts outcomes only for the gateway they
came from.

Field incident 2026-12-24 13:50Z-13:56Z: two runs started against another
gateway (a test) in the SHARED runs root wrote five create_failed rows into
the one ledger, .seats/door.jsonl. Every runner of the healthy live gateway
read that file as red and the door stayed closed for the live gateway for
about six minutes; a step of another run died door_wait after a 120 s park
while the live gateway answered health in 5 ms.

The ledger is one file per runs root (#42); the runners writing it belong to
different Hermes homes (one gateway per home in core: gateway.lock). A row now
carries `gw` = admission_broker_gateway_id(the seat home the outcome came
from), the stamp resolves it from run.json's launch_home (est-aice1) and the
gate point resolves its own the same way. Rows with no `gw` are pre-tag
writers of a mixed-version fleet and still count for everyone.

Legs:
  A  real stamps from two homes: the other gateway's five create_failed rows
     arm ITS door (red) and never this gateway's (green, zero in-window rows);
     pre-tag rows still count for both.
  B  the real gate point (wf._admission_broker_gate_wait) for a run whose
     launch_home is the healthy gateway admits the spawn while the ledger is
     red only with the other gateway's rows, and still refuses door_wait when
     the red rows are its OWN (the filter is not a blanket immunity).
  C  a real runner + fake child in the shared root: the run completes done
     while the ledger is red with the other gateway's rows, and the accepted
     outcome it stamps carries ITS gateway id.

Run: WF_RUNS_ROOT=$(mktemp -d) /opt/hermes/.venv/bin/python tests/test_admission_broker_gateway_scope_ouq67.py
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
BUILD = HERE.parent
FAKE = str(HERE / "fake")
TMP = Path(tempfile.mkdtemp(prefix="wf-ouq67-scope-"))
LIVE = TMP / "home"            # the healthy gateway the door must stay open for
OTHER = TMP / "other-home"     # the other gateway (test / another profile)
RUNS = TMP / "runs"            # the shared runs root
SEATS = TMP / "seats"
for _d in (LIVE, OTHER, RUNS, SEATS):
    _d.mkdir(parents=True, exist_ok=True)
os.environ["HERMES_HOME"] = str(LIVE)
os.environ["WF_RUNS_ROOT"] = str(RUNS)
os.environ["WF_SEATS_DIR"] = str(SEATS)
os.environ["WORKFLOW_SPAWN_SPACING_S"] = "0"
sys.path.insert(0, str(BUILD))
import wf as wfmod   # noqa: E402
import wfcommon as wfc   # noqa: E402

fails = total = 0


def check(label, cond, detail=""):
    global fails, total
    total += 1
    print(("PASS " if cond else "FAIL ") + label
          + ("" if cond or not detail else f"  {detail[:400]}"), flush=True)
    if not cond:
        fails += 1


def gid(home):
    """The gateway id helper (absent at 2.9.6: the legs below then read as
    FAIL lines — a missing tag is exactly what the base tree does)."""
    fn = getattr(wfc, "admission_broker_gateway_id", None)
    return fn(home) if fn else None


def stamp(led, runner, outcome, now, home=None):
    try:
        wfc.admission_broker_stamp(led, runner, outcome, ms=900, now=now, home=home)
    except TypeError:                      # pre-tag writer: no home/gw leg
        wfc.admission_broker_stamp(led, runner, outcome, ms=900, now=now)


_DEFAULT = object()


def view(led, now, gateway=_DEFAULT):
    if gateway is _DEFAULT:
        return wfc.admission_broker_view(led, now=now)
    try:
        return wfc.admission_broker_view(led, now=now, gateway=gateway)
    except TypeError:                      # pre-tag reader: no gateway filter
        return wfc.admission_broker_view(led, now=now)


LIVE_ID = gid(LIVE)
OTHER_ID = gid(OTHER)

# ---------------- A — real stamps, two gateways, one ledger ----------------
led_a = TMP / "ledger-a.jsonl"
now = time.time()
check("A0 the two homes resolve to different gateway ids",
      bool(LIVE_ID) and bool(OTHER_ID) and LIVE_ID != OTHER_ID,
      f"{LIVE_ID} {OTHER_ID}")
for i in range(5):
    stamp(led_a, f"other-run-{i}", "create_failed", now - i, home=OTHER)
rows_a = [json.loads(l) for l in led_a.read_text().splitlines() if l.strip()]
check("A1 each stamped row carries the OTHER gateway's id as gw",
      len(rows_a) == 5 and bool(OTHER_ID)
      and all(r.get("gw") == OTHER_ID for r in rows_a),
      str(rows_a[:1]))
v_other = view(led_a, now + 1, gateway=OTHER_ID)
check("A2 the other gateway sees its own storm (red, create_recent 5)",
      v_other["signal"] == "red" and v_other["create_recent"] == 5,
      json.dumps(v_other))
v_live = view(led_a, now + 1, gateway=LIVE_ID)
check("A3 the healthy gateway counts none of them (green, zero in-window rows)",
      v_live["signal"] == "green" and v_live["create_recent"] == 0
      and v_live["lines_in_window"] == 0, json.dumps(v_live))
v_default = view(led_a, now + 1)
check("A4 the default view reads this process's own home and stays green",
      v_default["signal"] == "green" and v_default["create_recent"] == 0,
      json.dumps(v_default))
v_all = view(led_a, now + 1, gateway=None)
check("A5 an explicit gateway=None disables the filter (all rows count)",
      v_all["signal"] == "red" and v_all["create_recent"] == 5, json.dumps(v_all))

# pre-tag rows (a mixed-version fleet) keep counting for every gateway
led_b = TMP / "ledger-b.jsonl"
legacy = json.dumps({"ts": int(now - 3), "runner": "pre-tag", "outcome": "convoy"},
                    separators=(",", ":"))
led_b.write_text(legacy + "\n" + legacy.replace('"convoy"', '"create_failed"') + "\n")
for i in range(3):
    stamp(led_b, f"other-run-{i}", "create_failed", now - 4 - i, home=OTHER)
v_b_live = view(led_b, now, gateway=LIVE_ID)
check("A6 pre-tag rows still count for the live gateway; only tagged foreign rows are filtered",
      v_b_live["create_recent"] == 1 and v_b_live["convoy_recent"] == 1
      and v_b_live["lines_in_window"] == 2, json.dumps(v_b_live))
v_b_other = view(led_b, now, gateway=OTHER_ID)
check("A7 the other gateway counts its own rows beside the pre-tag ones",
      v_b_other["create_recent"] == 4 and v_b_other["lines_in_window"] == 5,
      json.dumps(v_b_other))

# ---------------- B — the real gate point, one ledger, two runs -------------
def mkrun(name, launch_home):
    r = RUNS / name
    (r / "nodes").mkdir(parents=True, exist_ok=True)
    (r / "gates").mkdir(exist_ok=True)
    (r / "graph.json").write_text(json.dumps(
        {"name": name, "nodes": [{"id": "solo", "type": "agent", "goal": "ok"}]}))
    (r / "run.json").write_text(json.dumps(
        {"hermes_bin": FAKE, "concurrency": 1, "node_timeout": 60,
         "launch_home": str(launch_home)}))
    return r


def gate(run_dir, wall=0.3):
    return wfmod._admission_broker_gate_wait(run_dir, {"id": "solo"}, None, 0, wall,
                                             lambda: False, reserve=False)


def seed_other_red():
    led = SEATS / wfc.ADMISSION_BROKER_FILE_NAME
    led.parent.mkdir(parents=True, exist_ok=True)
    with open(led, "w") as fh:
        for i in range(5):
            fh.write(json.dumps({"ts": int(time.time()) - i, "runner": f"other-{i}",
                                 "outcome": "create_failed", "ms": 900,
                                 "gw": OTHER_ID}, separators=(",", ":")) + "\n")
    return led


def seed_live_red():
    led = SEATS / wfc.ADMISSION_BROKER_FILE_NAME
    led.parent.mkdir(parents=True, exist_ok=True)
    with open(led, "w") as fh:
        for i in range(5):
            fh.write(json.dumps({"ts": int(time.time()) - i, "runner": f"live-{i}",
                                 "outcome": "create_failed", "ms": 900,
                                 "gw": LIVE_ID}, separators=(",", ":")) + "\n")
    return led


seed_other_red()
r_live = mkrun("gate-live", LIVE)
res = gate(r_live)
check("B1 the gate ADMITS a live-gateway run while the red rows are another "
      "gateway's (no door_wait, no park)",
      res is None and not (r_live / "events.jsonl").exists(),
      json.dumps(res)[:300])
seed_live_red()
res = gate(r_live)
check("B2 the same gate still refuses door_wait when the red rows are its OWN",
      isinstance(res, dict) and res.get("error_class") == "door_wait",
      json.dumps(res)[:300])

# ---------------- C — a real runner in the shared root ----------------------
led_c = seed_other_red()
r_run = mkrun("run-live-c", LIVE)
# A filtered spawn env (built here, never a copy of os.environ): the run must
# not inherit this seat's ambient pins, and the shelf-isolation count of
# env-inheriting door spawns stays put.
env = {"PATH": os.environ.get("PATH", "/usr/bin:/bin"), "HOME": str(TMP),
       "TMPDIR": os.environ.get("TMPDIR", "/tmp"),
       "HERMES_HOME": str(LIVE), "WF_RUNS_ROOT": str(RUNS),
       "WF_SEATS_DIR": str(SEATS), "WORKFLOW_CHILD_MANAGED": "0",
       "WORKFLOW_SPAWN_SPACING_S": "0"}
p = subprocess.run([sys.executable, str(BUILD / "wf.py"), "run", "run-live-c"],
                   env=env, capture_output=True, text=True, timeout=180)
rec = json.loads((r_run / "nodes" / "solo.json").read_text())
check("C1 a real run accepted by the healthy gateway completes done while the "
      "ledger is red with another gateway's five create_failed rows",
      rec.get("status") == "done", json.dumps(rec)[:400])
rows_c = [json.loads(l) for l in led_c.read_text().splitlines() if l.strip()] \
    if led_c.exists() else []
check("C2 the accepted outcome the run stamped carries ITS OWN gateway id",
      any(r.get("outcome") == "accepted" and r.get("gw") == LIVE_ID for r in rows_c),
      json.dumps(rows_c[-2:])[:300])

print(f"TOTAL {total - fails} PASS {fails} FAIL")
shutil.rmtree(TMP, ignore_errors=True)
sys.exit(1 if fails else 0)
