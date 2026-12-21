#!/usr/bin/env python3
"""est-5k3dv.1.3 S3 — the per-node meter and the report-only admission floor.

Contract (METER-ROW.md, plan-v8 S3/E4, lane brief s3.brief.md):

  * admit(subject) runs ONCE PER SPAWN at the ONE gate point
    (_admission_broker_gate_wait) before the child process is started: one
    statvfs read, a pure comparison against the floor literal, a typed result
    Admit{reason = FloorOk | ReadFailed | ReportOnlyWouldRefuse} or Hold{...}.
    In report_only a below-floor spawn appends an `admit` row with
    would_refuse true and ADMITS. In enforced it returns the typed refusal so
    no child is started, the node stays pending, and the scheduler re-drives
    it. A failed read admits and appends one ReadFailed row. A failed row
    write never blocks the spawn. One admit row per spawn in every case.
  * record(workroot) runs once at the node's terminal write: one bounded walk
    of the node's work directory, one `record` row (allocated_bytes,
    oldest_age_s). A failure skips the row and the node's write continues.
  * The floor literal and the mode are CODE CONSTANTS: this test moves them by
    patching the module attributes (never through a flag, env var or graph
    key) — the driver below patches wf.METER_FLOOR_BYTES / wf.METER_MODE /
    wf._METER_HOLD_PARK_S in the runner process it launches.
  * Nothing on the spawn path reads a meter file; the node record
    <run>/nodes/<id>.json is never touched by a meter write.

Legs: A pure/in-process admission and record rows, the meter-file invisibility to the
node-record readers (A9, METER-ROW.CORRECTION-1) | B end-to-end through the real runner
against tests/fake (report_only admits, enforced holds with no child, the re-drive spawns
exactly once after the floor clears) | C the launch-level refusal in the door's act_run
(brief item 4; enforced only, one notice to the existing notice spool within its cap;
report_only writes nothing there).

Run: python3 tests/test_s3_meter_admission.py
"""
import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
BUILD = HERE.parent
HOME = HERE / "homeS3METER"
RUNS = HOME / "workflows"
SEATS = HOME / "seats"
FAKE = str(HERE / "fake")
os.environ["HERMES_HOME"] = str(HOME)
os.environ["WF_RUNS_ROOT"] = str(RUNS)
os.environ["WF_SEATS_DIR"] = str(SEATS)
os.environ["WORKFLOW_SPAWN_SPACING_S"] = "0"
os.environ["WORKFLOW_CHILD_MANAGED"] = "0"
sys.path.insert(0, str(BUILD))
import wf as wfmod  # noqa: E402
wfc = wfmod.wfcommon

fails = total = 0


def check(label, cond, detail=""):
    global fails, total
    total += 1
    print(("PASS " if cond else "FAIL ") + label
          + ("" if cond or not detail else f"  {detail[:400]}"), flush=True)
    if not cond:
        fails += 1


shutil.rmtree(HOME, ignore_errors=True)
RUNS.mkdir(parents=True)
SEATS.mkdir(parents=True)

ADMIT_KEYS = {"v", "kind", "run_id", "node_id", "index", "attempt", "at", "owner",
              "free_bytes", "mode", "decision", "reason", "would_refuse",
              "floor_bytes", "total_bytes"}
RECORD_KEYS = {"v", "kind", "run_id", "node_id", "index", "attempt", "at", "owner",
               "free_bytes", "allocated_bytes", "oldest_age_s"}


def rows_for(run, stem):
    p = run / "nodes" / f"{stem}{wfc.METER_FILE_SUFFIX}"
    assert wfc.METER_FILE_SUFFIX == ".meter.jsonl"
    if not p.is_file():
        return []
    return [json.loads(l) for l in p.read_text().splitlines() if l.strip()]


def valid_row(row):
    """Every row validates against METER-ROW.md: required keys, types, values."""
    if not isinstance(row, dict):
        return "not an object"
    kind = row.get("kind")
    want = ADMIT_KEYS if kind == "admit" else RECORD_KEYS if kind == "record" else None
    if want is None:
        return f"kind {kind!r}"
    if set(row) != want:
        return f"key set {sorted(set(row) ^ want)}"
    if row["v"] != 1 or type(row["v"]) is not int:
        return "v"
    if not isinstance(row["run_id"], str) or not isinstance(row["node_id"], str):
        return "ids"
    if row["index"] is not None and type(row["index"]) is not int:
        return "index"
    if type(row["attempt"]) is not int:
        return "attempt"
    if not (isinstance(row["at"], str) and len(row["at"]) == 20 and row["at"].endswith("Z")):
        return "at"
    if not isinstance(row["owner"], str):
        return "owner"
    if row["free_bytes"] is not None and type(row["free_bytes"]) is not int:
        return "free_bytes"
    if kind == "admit":
        if row["mode"] not in ("report_only", "enforced"):
            return "mode"
        if row["decision"] not in ("admit", "hold"):
            return "decision"
        if row["reason"] not in ("FloorOk", "ReadFailed", "ReportOnlyWouldRefuse", "BelowFloor"):
            return "reason"
        if type(row["would_refuse"]) is not bool or type(row["floor_bytes"]) is not int:
            return "would_refuse/floor_bytes"
        if row["total_bytes"] is not None and type(row["total_bytes"]) is not int:
            return "total_bytes"
    else:
        if type(row["allocated_bytes"]) is not int or type(row["oldest_age_s"]) is not int:
            return "allocated/oldest"
    return None


class _St:
    """A fake statvfs result: free/total bytes at 4096 B blocks."""

    def __init__(self, free, total):
        self.f_frsize = 4096
        self.f_bavail = free // 4096
        self.f_bfree = self.f_bavail
        self.f_blocks = total // 4096


class _Patch:
    """Module-constant patch context (never a flag: the test moves the constants
    themselves and restores them after each leg)."""

    def __init__(self, **kw):
        self.kw = kw
        self.old = {}

    def __enter__(self):
        for k, v in self.kw.items():
            if k == "statvfs":
                self.old[k] = os.statvfs
                os.statvfs = v
            else:
                self.old[k] = getattr(wfmod, k)
                setattr(wfmod, k, v)
        return self

    def __exit__(self, *a):
        for k, v in self.old.items():
            if k == "statvfs":
                os.statvfs = v
            else:
                setattr(wfmod, k, v)


def unit_run(name):
    r = RUNS / name
    (r / "nodes").mkdir(parents=True)
    (r / "run.json").write_text(json.dumps({"name": name}))
    return r


# ============================================================ A — in process
# The shipped constants: the floor literal pinned by the S0b study, and
# report_only as the ONLY shipped mode.
check("A0 shipped floor literal is the pinned S0b number (80405428839)",
      wfmod.METER_FLOOR_BYTES == 80405428839, repr(wfmod.METER_FLOOR_BYTES))
check("A0 shipped mode is report_only", wfmod.METER_MODE == "report_only",
      repr(wfmod.METER_MODE))

r = unit_run("unit-a")
NODE = {"id": "solo"}
BIG = 100 * 1024 ** 3          # 100 GiB free
TOTAL = 468 * 1024 ** 3
BELOW = 200 * 1024 ** 3        # a floor above the fake free read

# A1 report_only, below the floor: would_refuse row, and the spawn is admitted.
with _Patch(METER_FLOOR_BYTES=BELOW, METER_MODE="report_only",
            statvfs=lambda p: _St(BIG, TOTAL)):
    got = wfmod._meter_gate_point(r, NODE, None, 1, abort=lambda: False, wall=60)
    rows = rows_for(r, "solo")
    check("A1 report_only below floor admits (gate answers None)", got is None, repr(got))
    check("A1 one admit row", len(rows) == 1, repr(rows))
    if rows:
        row = rows[0]
        check("A1 row validates", valid_row(row) is None, str(valid_row(row)))
        check("A1 would_refuse true, reason ReportOnlyWouldRefuse, decision admit",
              row["would_refuse"] is True and row["reason"] == "ReportOnlyWouldRefuse"
              and row["decision"] == "admit", json.dumps(row))
        check("A1 mode report_only, free/floor/total carried",
              row["mode"] == "report_only" and row["free_bytes"] == BIG
              and row["floor_bytes"] == BELOW and row["total_bytes"] == TOTAL,
              json.dumps(row))
        check("A1 owner is the empty string (run records no seat name)",
              row["owner"] == "", repr(row["owner"]))

# A2 above the floor: FloorOk, would_refuse false.
r2 = unit_run("unit-a2")
with _Patch(METER_FLOOR_BYTES=10 * 1024 ** 3, METER_MODE="report_only",
            statvfs=lambda p: _St(BIG, TOTAL)):
    got = wfmod._meter_gate_point(r2, NODE, None, 2, abort=lambda: False, wall=60)
    rows = rows_for(r2, "solo")
    check("A2 above floor admits with one FloorOk row",
          got is None and len(rows) == 1 and rows[0]["reason"] == "FloorOk"
          and rows[0]["would_refuse"] is False and valid_row(rows[0]) is None,
          json.dumps(rows))

# A3 a failed free read admits and writes one ReadFailed row.
r3 = unit_run("unit-a3")

def _boom(p):
    raise OSError("read failed")

with _Patch(METER_FLOOR_BYTES=BELOW, METER_MODE="enforced", statvfs=_boom):
    got = wfmod._meter_gate_point(r3, NODE, None, 3, abort=lambda: False, wall=60)
    rows = rows_for(r3, "solo")
    check("A3 failed read admits (None) with one ReadFailed row",
          got is None and len(rows) == 1 and rows[0]["reason"] == "ReadFailed"
          and rows[0]["free_bytes"] is None and rows[0]["total_bytes"] is None
          and rows[0]["decision"] == "admit" and valid_row(rows[0]) is None,
          json.dumps(rows))

# A4 a failed row write never blocks the spawn.
r4 = unit_run("unit-a4")
(r4 / "nodes" / "solo.meter.jsonl").mkdir()  # a directory where the file goes
with _Patch(METER_FLOOR_BYTES=BELOW, METER_MODE="report_only",
            statvfs=lambda p: _St(BIG, TOTAL)):
    got = wfmod._meter_gate_point(r4, NODE, None, 4, abort=lambda: False, wall=60)
    check("A4 unwritable meter path (row write fails) still admits", got is None, repr(got))

# A5 enforced below the floor: typed refusal dict, hold row, one row only.
r5 = unit_run("unit-a5")
with _Patch(METER_FLOOR_BYTES=BELOW, METER_MODE="enforced",
            _METER_HOLD_PARK_S=0.0, statvfs=lambda p: _St(BIG, TOTAL)):
    got = wfmod._meter_gate_point(r5, NODE, None, 5, abort=lambda: False, wall=60)
    rows = rows_for(r5, "solo")
    check("A5 enforced below floor returns the typed refusal",
          isinstance(got, dict) and got.get("status") == "failed"
          and got.get("error_class") == "cancelled" and got.get("ms") == 0
          and "disk_floor" in (got.get("error") or ""), repr(got))
    check("A5 one admit row: decision hold, reason BelowFloor, would_refuse true",
          len(rows) == 1 and rows[0]["decision"] == "hold"
          and rows[0]["reason"] == "BelowFloor" and rows[0]["would_refuse"] is True
          and rows[0]["mode"] == "enforced" and valid_row(rows[0]) is None,
          json.dumps(rows))

# A6 record(): allocated_bytes equals the fixture's bytes; oldest_age_s > 0.
r6 = unit_run("unit-a6")
wd = r6 / "work" / "solo"
(wd / "sub").mkdir(parents=True)
(wd / "a.bin").write_bytes(b"x" * 10000)
(wd / "sub" / "b.bin").write_bytes(b"y" * 4000)
expected = 0
for p in (wd / "a.bin", wd / "sub" / "b.bin"):
    expected += os.lstat(p).st_blocks * 512
old = time.time() - 120
os.utime(wd / "a.bin", (old, old))
wfmod._meter_record(r6, NODE, None, 1)
rows = rows_for(r6, "solo")
check("A6 record writes one row whose allocated_bytes equals the fixture's bytes",
      len(rows) == 1 and rows[0]["kind"] == "record"
      and rows[0]["allocated_bytes"] == expected and valid_row(rows[0]) is None,
      f"{json.dumps(rows)} expected={expected}")
check("A6 oldest_age_s is the oldest file's age (>= 100 s)",
      rows and rows[0]["oldest_age_s"] >= 100, json.dumps(rows))
check("A6 the node record file is untouched by the meter write",
      not (r6 / "nodes" / "solo.json").exists())

# A7 record() on an empty/missing work dir: zeros, still one row.
r7 = unit_run("unit-a7")
wfmod._meter_record(r7, NODE, 0, 2)     # a fan item file <id>.<i>.meter.jsonl
rows = rows_for(r7, "solo.0")
check("A7 empty work dir: one record row, 0 bytes, age 0, fan item file name",
      len(rows) == 1 and rows[0]["allocated_bytes"] == 0 and rows[0]["oldest_age_s"] == 0
      and rows[0]["index"] == 0 and valid_row(rows[0]) is None, json.dumps(rows))

# A8 a meter write never touches a node record: plant one and read it back.
r8 = unit_run("unit-a8")
rec_path = r8 / "nodes" / "solo.json"
rec_path.write_text('{"status":"done","output":{"result":"ok"}}')
before = rec_path.read_bytes()
with _Patch(METER_FLOOR_BYTES=BELOW, METER_MODE="report_only",
            statvfs=lambda p: _St(BIG, TOTAL)):
    wfmod._meter_gate_point(r8, NODE, None, 1, abort=lambda: False, wall=60)
wfmod._meter_record(r8, NODE, None, 1)
check("A8 the node record bytes are identical with and without the meter",
      rec_path.read_bytes() == before)

# A9 (METER-ROW.CORRECTION-1, ruling M-1a): a meter file beside node records is INVISIBLE
# to the node-record readers with NO skip filter in place — the suffix is .meter.jsonl,
# so no *.json or <id>.*.json glob can match it, and exact-path reads still parse the
# node record.
r9 = unit_run("unit-a9")
(r9 / "nodes" / "idn.json").write_text(json.dumps(
    {"id": "idn", "status": "done", "output": {"result": "ok"}}))
(r9 / "nodes" / "idn.0.json").write_text(json.dumps(
    {"id": "idn", "index": 0, "status": "done"}))
(r9 / "nodes" / "idn.meter.jsonl").write_text(json.dumps(
    {"v": 1, "kind": "admit", "node_id": "idn", "index": None}) + "\n")
(r9 / "nodes" / "idn.0.meter.jsonl").write_text(json.dumps(
    {"v": 1, "kind": "admit", "node_id": "idn", "index": 0}) + "\n")
items = wfc.fan_item_record_paths(str(r9), "idn")
check("A9 fan_item_record_paths returns only the item record, never a meter file",
      [p.name for _, p in items] == ["idn.0.json"], repr(items))
_seen_home = []
_orig_home_fn = wfc.node_child_home


def _capture_home(r_, nid, index=None, rec=None):
    _seen_home.append((nid, index))
    return _orig_home_fn(r_, nid, index, rec=rec)


try:
    wfc.node_child_home = _capture_home
    wfc.run_child_metrics(str(r9), graph={"name": "unit-a9", "nodes": [
        {"id": "idn", "type": "agent", "goal": "ok"}]})
finally:
    wfc.node_child_home = _orig_home_fn
check("A9 the read model's node-record listing (run_child_metrics) ignores the meter files",
      set(_seen_home) == {("idn", None), ("idn", "0")}, repr(sorted(_seen_home, key=str)))
check("A9 exact-path reads still parse the node record",
      json.loads((r9 / "nodes" / "idn.json").read_text()).get("id") == "idn"
      and json.loads((r9 / "nodes" / "idn.0.json").read_text()).get("index") == 0)

# ==================================================== B — end to end (runner)
DRIVER = HOME / "s3_driver.py"
DRIVER.write_text('''import json, os, sys
sys.path.insert(0, %r)
import wf
wf.METER_MODE = os.environ["S3_MODE"]
wf.METER_FLOOR_BYTES = int(os.environ["S3_FLOOR"])
wf._METER_HOLD_PARK_S = float(os.environ.get("S3_PARK", "30"))
_FF = os.environ["S3_FREE_FILE"]
class _S:
    f_frsize = 4096
    def __init__(self, free):
        self.f_bavail = free // 4096
        self.f_bfree = self.f_bavail
        self.f_blocks = (468 * 1024 ** 3) // 4096
def _statvfs(path):
    return _S(int(open(_FF).read().strip()))
os.statvfs = _statvfs
if __name__ == "__main__":
    wf.main(sys.argv[2])
''' % str(BUILD))


def make_run(name, graph, free_bytes):
    r = RUNS / name
    r.mkdir(parents=True)
    (r / "nodes").mkdir()
    (r / "graph.json").write_text(json.dumps({"name": name, "nodes": graph}))
    (r / "run.json").write_text(json.dumps(
        {"hermes_bin": FAKE, "concurrency": 1, "node_timeout": 60,
         "retry_backoff": [0.05, 0.05]}))
    ff = HOME / f"{name}.free"
    ff.write_text(str(free_bytes))
    return r, ff


def drive(name, mode, floor, free_file, park="0.2"):
    env = dict(os.environ, HERMES_HOME=str(HOME), WF_RUNS_ROOT=str(RUNS),
               WF_SEATS_DIR=str(SEATS / name), FAKE_LOG=str(HOME / f"{name}.fake.log"),
               S3_MODE=mode, S3_FLOOR=str(floor), S3_FREE_FILE=str(free_file),
               S3_PARK=park, WORKFLOW_SPAWN_SPACING_S="0", WORKFLOW_CHILD_MANAGED="0")
    return subprocess.Popen([sys.executable, str(DRIVER), "run", name], env=env,
                            stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)


def fake_spawns(name):
    p = HOME / f"{name}.fake.log"
    if not p.is_file():
        return 0
    return sum(1 for l in p.read_text().splitlines() if l.strip())


def graph_two():
    return [{"id": "a", "type": "agent", "goal": "ok"},
            {"id": "b", "type": "agent", "goal": "ok", "after": ["a"]}]


# B1 report_only below the floor: the child starts, one would_refuse row, the
# record row lands, and the node record's key set is unchanged by the meter.
r, ff = make_run("b1", graph_two(), 50 * 1024 ** 3)     # free 50 GiB
p = drive("b1", "report_only", BELOW, ff, park="0.0")
out, err = p.communicate(timeout=180)
rows = rows_for(r, "a")
check("B1 report_only below floor: child ran (node done) and spawns == 2 (a and b)",
      (r / "nodes" / "a.json").is_file()
      and json.loads((r / "nodes" / "a.json").read_text()).get("status") == "done"
      and fake_spawns("b1") == 2, f"rc={p.returncode} err={err[-300:]} spawns={fake_spawns('b1')}")
admits = [x for x in rows if x["kind"] == "admit"]
check("B1 exactly one admit row for node a, would_refuse true, report_only",
      len(admits) == 1 and admits[0]["would_refuse"] is True
      and admits[0]["mode"] == "report_only"
      and admits[0]["reason"] == "ReportOnlyWouldRefuse" and valid_row(admits[0]) is None,
      json.dumps(admits))
recs = [x for x in rows if x["kind"] == "record"]
check("B1 one record row with integer allocated_bytes (the node's own work dir)",
      len(recs) == 1 and type(recs[0]["allocated_bytes"]) is int
      and recs[0]["allocated_bytes"] >= 0 and valid_row(recs[0]) is None, json.dumps(recs))
check("B1 every row in the file validates against METER-ROW.md",
      all(valid_row(x) is None for x in rows), json.dumps([valid_row(x) for x in rows]))

key_b1 = set(json.loads((r / "nodes" / "a.json").read_text()))

# control: the same graph with an unreachable floor (the meter never triggers)
r, ff = make_run("b1ctl", graph_two(), 50 * 1024 ** 3)
p = drive("b1ctl", "report_only", 0, ff, park="0.0")
p.communicate(timeout=180)
key_ctl = set(json.loads((r / "nodes" / "a.json").read_text()))
check("B1 the node record's key set is identical with and without the meter",
      key_b1 == key_ctl, f"{sorted(key_b1 ^ key_ctl)}")

# B2 enforced below the floor: no child, node pending, downstream not failed;
# after the floor clears the re-drive spawns exactly once.
r, ff = make_run("b2", graph_two(), 50 * 1024 ** 3)
p = drive("b2", "enforced", BELOW, ff, park="0.25")
held_at = time.time() + 3.0
while time.time() < held_at:
    time.sleep(0.1)
rows_held = rows_for(r, "a")
held_admits = [x for x in rows_held if x["kind"] == "admit"]
check("B2 enforced below floor: zero child spawns while held", fake_spawns("b2") == 0,
      f"spawns={fake_spawns('b2')}")
check("B2 enforced below floor: at least one hold admit row (decision hold, BelowFloor)",
      len(held_admits) >= 1 and all(x["decision"] == "hold" and x["reason"] == "BelowFloor"
                                    and x["would_refuse"] is True and x["mode"] == "enforced"
                                    and valid_row(x) is None for x in held_admits),
      json.dumps(held_admits[:2]))
nodes = [json.loads(l) for l in (r / "events.jsonl").read_text().splitlines() if l.strip()]
check("B2 downstream node b is not failed while a is held",
      not (r / "nodes" / "b.json").exists()
      and not any(e.get("event") == "node.failed" and e.get("node") == "b" for e in nodes),
      json.dumps([e for e in nodes if e.get("node") == "b"])[:300])
pa = r / "nodes" / "a.json"
if pa.is_file():
    st, rec = wfc.node_rec(r, {"id": "a"}, {"a": next(n for n in graph_two())})
    check("B2 the held node a reads pending (node_rec), never a terminal failure",
          st == "pending", f"st={st} rec_status={(rec or {}).get('status')}")
    check("B2 the held node's persisted record carries the cancelled coding",
          (rec or {}).get("status") == "failed"
          and (rec or {}).get("error_class") == "cancelled", json.dumps(rec or {})[:300])
else:
    check("B2 the held node a reads pending (no committed record yet)", False,
          "nodes/a.json absent")

# the floor clears: free 200 GiB — the re-drive must spawn a ONCE
ff.write_text(str(200 * 1024 ** 3))
ok = False
deadline = time.time() + 90
while time.time() < deadline:
    if (r / "nodes" / "b.json").is_file() and \
            json.loads((r / "nodes" / "b.json").read_text()).get("status") == "done":
        ok = True
        break
    time.sleep(0.2)
try:
    p.wait(timeout=30)
except Exception:
    p.kill()
rows = rows_for(r, "a")
admits = [x for x in rows if x["kind"] == "admit"]
check("B2 after the floor clears: the run completes (a and b done)", ok,
      f"spawns={fake_spawns('b2')}")
check("B2 the re-drive spawned a exactly once", fake_spawns("b2") == 2,
      f"spawns={fake_spawns('b2')} (a once + b once)")
check("B2 the last admit row for node a is the FloorOk admit",
      admits and admits[-1]["decision"] == "admit" and admits[-1]["reason"] == "FloorOk"
      and admits[-1]["would_refuse"] is False, json.dumps(admits[-1:] if admits else []))
check("B2 every row written in the enforced run validates",
      all(valid_row(x) is None for x in rows),
      json.dumps([valid_row(x) for x in rows if valid_row(x)]))
check("B2 one record row for node a after the terminal write",
      sum(1 for x in rows if x["kind"] == "record") == 1,
      json.dumps([x for x in rows if x["kind"] == "record"]))

# ============================== C — launch-level refusal (brief item 4, enforced only)
# The launch-level floor lives in act_run BEFORE _create_run mkdirs a run dir: in
# `enforced` below the floor the door returns a typed refusal, never creates a run dir,
# and offers ONE notice to the existing notice spool (notice_spool.py, its own ENTRY_CAP);
# in report_only it writes nothing to the spool and the launch proceeds.
import importlib.util  # noqa: E402
sys.path.insert(0, str(HERE))
from wf_caller_scrub import scrub_caller_identity  # noqa: E402
scrub_caller_identity()                 # #945 B1: a fresh top-level launch in-process
_dspec = importlib.util.spec_from_file_location("wf_door_s3meter", BUILD / "__init__.py")
door = importlib.util.module_from_spec(_dspec)
_dspec.loader.exec_module(door)
import wf_test_isolation as _iso71  # noqa: E402
_iso71.install(door)

OWNER_SID = "s3-owner-launch"
os.environ["WF_OWNER_SESSION"] = OWNER_SID
os.environ["WF_TEST_SCRATCH"] = ""      # the absent-knob law: no scratch stamp leak
LAUNCH_GRAPH = {"name": "s3-launch-floor", "nodes": [{"id": "echo", "type": "echo", "output": 1}]}


class _Owner:
    def __init__(self):
        self.settings = {}

    def get_config(self, key, default=None):
        return self.settings.get(key, default)


door._CTX = _Owner()
_orig_spawn = door._spawn_runner
door._spawn_runner = lambda *a, **k: None
_d_floor0 = door._common.METER_FLOOR_BYTES
_d_mode0 = door._common.METER_MODE


def spool_entries():
    key = door._notice_spool._safe(OWNER_SID)
    out = []
    for root in door._notice_spool._roots_for():
        d = root / "o" / key / "e"
        if d.is_dir():
            out += sorted(d.glob("e-*.json"))
    return out


def run_json_dirs():
    return sorted(RUNS.glob("*/run.json"))


# C1 enforced below the floor at launch: typed refusal, no run dir, one notice spooled.
door._common.METER_FLOOR_BYTES = BELOW
door._common.METER_MODE = "enforced"
door._notice_spool.stamp_busy(OWNER_SID)
_runs_before = run_json_dirs()
spool_root = door._notice_spool._roots_for()[0]
shutil.rmtree(spool_root / "o" / door._notice_spool._safe(OWNER_SID), ignore_errors=True)
with _Patch(statvfs=lambda p: _St(BIG, TOTAL)):
    res = door.act_run({"graph": LAUNCH_GRAPH})
ents = spool_entries()
check("C1 enforced below floor: the door returns the typed refusal",
      isinstance(res, dict) and res.get("error_type") == "disk_floor"
      and "disk_floor" in (res.get("error") or "") and res.get("ok") is False
      and (res.get("disk_floor") or {}).get("free_bytes") == BIG
      and (res.get("disk_floor") or {}).get("floor_bytes") == BELOW, repr(res)[:300])
check("C1 enforced below floor: NO run directory was created",
      run_json_dirs() == _runs_before and not (RUNS / "s3-launch-floor").exists())
check("C1 enforced below floor: ONE notice landed in the existing notice spool",
      len(ents) == 1 and "launch refused at the door" in json.loads(ents[0].read_text()).get("text", "")
      and "no run directory was created" in json.loads(ents[0].read_text()).get("text", ""),
      repr([p.name for p in ents]))

# C2 the spool's own cap (ENTRY_CAP = 200) is respected: a full spool takes no new entry.
CAP = door._notice_spool.ENTRY_CAP
for i in range(len(ents), CAP):
    st = door._notice_spool.offer(OWNER_SID, {"event": "launch.disk_floor", "run_id": None},
                                  f"cap filler {i}", f"s3cap{i:04d}", None)
    if st == "spooled":
        continue
check("C2 the spool filled to its own ENTRY_CAP", len(spool_entries()) == CAP,
      f"{len(spool_entries())} != {CAP}")
with _Patch(statvfs=lambda p: _St(BIG, TOTAL)):
    res_cap = door._launch_disk_floor_refusal("s3-launch-cap")
check("C2 a full spool: the refusal still answers, and NO entry is added past ENTRY_CAP",
      isinstance(res_cap, dict) and res_cap.get("error_type") == "disk_floor"
      and len(spool_entries()) == CAP, f"entries={len(spool_entries())}")

# C3 report_only: below the floor the launch PROCEEDS and nothing is written to the spool.
shutil.rmtree(spool_root / "o" / door._notice_spool._safe(OWNER_SID), ignore_errors=True)
door._common.METER_MODE = "report_only"
with _Patch(statvfs=lambda p: _St(BIG, TOTAL)):
    res_ro = door.act_run({"graph": LAUNCH_GRAPH})
check("C3 report_only below floor: the launch proceeds (run dir created, no refusal)",
      isinstance(res_ro, dict) and res_ro.get("run_id")
      and (RUNS / str(res_ro.get("run_id")) / "run.json").is_file()
      and "error_type" not in res_ro, repr(res_ro)[:300])
check("C3 report_only: NOTHING is written to the notice spool", spool_entries() == [],
      repr([p.name for p in spool_entries()]))

# restore the door's constants and seams
door._common.METER_FLOOR_BYTES = _d_floor0
door._common.METER_MODE = _d_mode0
door._spawn_runner = _orig_spawn
os.environ.pop("WF_OWNER_SESSION", None)

print(f"\nTOTAL {total} FAIL {fails}")
sys.exit(1 if fails else 0)
