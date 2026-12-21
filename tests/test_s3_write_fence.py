#!/usr/bin/env python3
"""est-5k3dv.1.3 S3 — the canary write fence (METER-ROW.FENCE.md), report-only.

In this release the fence REPORTS and NEVER REFUSES. For every workflow child,
when a file-writing tool call names an ABSOLUTE target outside the child's own
node directory <run>/work/<node>[.<i>], the existing pre_tool_call hook appends
one `fence` row to that node's meter file and lets the call through. Always on
for workflow children: no flag, no graph key, no opt-in.

Legs: A gate (a workflow child, session-derived; non-workflow sessions and
relative/in-root targets write nothing) | B every target class | C the two
covered tools (core FILE_MUTATING_TOOL_NAMES: write_file, patch) and the named
gap (terminal / execute_code are not covered) | D the 65,536-byte cap (one
stat) | E an exception inside the leg changes nothing about the call | F the
delete fence's verdict is computed first and is unchanged beside the leg.

Run: python3 tests/test_s3_write_fence.py
"""
import importlib.util
import json
import os
import shutil
import sqlite3
import sys
from pathlib import Path

BUILD = Path(os.environ.get("WF_TEST_BUILD") or Path(__file__).parent)
ROOT = BUILD.parent
HOME = BUILD / "homeS3FENCE"
os.environ["HERMES_HOME"] = str(HOME)
os.environ["WF_RUNS_ROOT"] = str(HOME / "workflows")
sys.path.insert(0, str(ROOT))
sys.path.insert(0, "/opt/hermes")

spec = importlib.util.spec_from_file_location("wf_door_s3fence", ROOT / "__init__.py")
door = importlib.util.module_from_spec(spec)
spec.loader.exec_module(door)
import wf_test_isolation as _iso71  # noqa: E402
_iso71.install(door)

fails = total = 0


def check(label, cond, detail=""):
    global fails, total
    total += 1
    print(("PASS " if cond else "FAIL ") + label
          + ("" if cond or not detail else f"  {detail[:400]}"), flush=True)
    if not cond:
        fails += 1


shutil.rmtree(HOME, ignore_errors=True)
HOME.mkdir(parents=True)
RUNID = "r-s3fence"
RUN = HOME / "workflows" / RUNID
WD = RUN / "work" / "node"
WD.mkdir(parents=True)
(RUN / "work" / "node.1").mkdir(parents=True)
(RUN / "run.json").write_text("{}\n")
(RUN / "nodes").mkdir(parents=True)
CHILD_SKEY = f"wf:{RUNID}:node:abcdef01.234567"
ITEM_SKEY = f"wf:{RUNID}:node:1:abcdef01.234567"
(RUN / "nodes" / "node.json").write_text(json.dumps({"id": "node", "skey": CHILD_SKEY}) + "\n")
(RUN / "nodes" / "node.1.json").write_text(json.dumps({"id": "node", "skey": ITEM_SKEY}) + "\n")
_sdb = sqlite3.connect(HOME / "state.db")
_sdb.execute("create table sessions (id text primary key, title text)")
_sdb.executemany("insert into sessions (id, title) values (?, ?)", [
    ("child-0", CHILD_SKEY + "#a0"),
    ("child-1", ITEM_SKEY + "#a2"),
    ("operator", "operator console"),
])
_sdb.commit()
_sdb.close()

# the class fixtures
LIVING = HOME / "work" / "living30" / "lane" / "receipt.md"
DRAIN = HOME / "work" / "drain-20261220" / "x.json"
WORKOTHER = HOME / "work" / "scratchpad" / "a.txt"
RUNOTHER = RUN / "receipts" / "receipt.md"
RUNSOTHER = HOME / "workflows" / "r-other" / "nodes" / "x.json"
SCRATCH = HOME / "cache" / "scratch" / "tmp.bin"
HOMEOTHER = HOME / "notes" / "n.md"
OUTSIDE = Path("/var/tmp/s3-fence-outside.txt")
for p in (LIVING, DRAIN, WORKOTHER, RUNOTHER, RUNSOTHER, SCRATCH, HOMEOTHER):
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text("x\n")
(WD / "inside.txt").write_text("x\n")

FENCE_KEYS = {"v", "kind", "run_id", "node_id", "index", "attempt", "at", "owner",
              "free_bytes", "tool", "would_refuse", "target_class"}
CLASSES = {"numbered_root", "work_other", "run_other", "runs_other", "scratch",
           "home_other", "outside"}


def rows(stem="node"):
    p = RUN / "nodes" / f"{stem}.meter.jsonl"
    if not p.is_file():
        return []
    return [json.loads(l) for l in p.read_text().splitlines() if l.strip()]


def valid_fence(row):
    if set(row) != FENCE_KEYS:
        return f"key set {sorted(set(row) ^ FENCE_KEYS)}"
    if row["v"] != 1 or row["kind"] != "fence":
        return "v/kind"
    if row["free_bytes"] is not None:
        return "free_bytes must be null"
    if row["would_refuse"] is not True:
        return "would_refuse must be true"
    if row["target_class"] not in CLASSES:
        return f"target_class {row['target_class']!r}"
    if not isinstance(row["tool"], str) or not isinstance(row["run_id"], str) \
            or not isinstance(row["node_id"], str):
        return "types"
    if row["index"] is not None and type(row["index"]) is not int:
        return "index"
    if type(row["attempt"]) is not int:
        return "attempt"
    if not (isinstance(row["at"], str) and len(row["at"]) == 20 and row["at"].endswith("Z")):
        return "at"
    return None


def write_call(path, sid="child-0", tool="write_file"):
    return door._lane_delete_fence(tool_name=tool, args={"path": str(path), "content": "x"},
                                   session_id=sid)


# ---- A: gate ---------------------------------------------------------------
v = write_call(WD / "inside.txt")
check("A1 a target INSIDE the node's own directory: no row, call proceeds", v is None and rows() == [],
      json.dumps(rows()))
v = write_call("relative/inside.txt")
check("A2 a relative target writes nothing", v is None and rows() == [], json.dumps(rows()))
v = write_call(WORKOTHER, sid="operator")
check("A3 a non-workflow session writes nothing (and gets no verdict)",
      v is None and rows() == [], json.dumps(rows()))

# ---- B: every target class -------------------------------------------------
for want, target in (("numbered_root", LIVING), ("numbered_root", DRAIN),
                     ("work_other", WORKOTHER), ("run_other", RUNOTHER),
                     ("runs_other", RUNSOTHER), ("scratch", SCRATCH),
                     ("home_other", HOMEOTHER), ("outside", OUTSIDE)):
    before = len(rows())
    v = write_call(target)
    got = rows()[before:]
    check(f"B {want}: one fence row, call proceeds",
          v is None and len(got) == 1 and got[0]["target_class"] == want
          and valid_fence(got[0]) is None,
          json.dumps(got) if got else "no row")

# ---- C: covered tools; the named gap --------------------------------------
before = len(rows())
v = write_call(WORKOTHER, tool="patch")
got = rows()[before:]
check("C1 patch (the other core file-mutating tool) writes one row with tool=patch",
      v is None and len(got) == 1 and got[0]["tool"] == "patch", json.dumps(got))
before = len(rows())
v = door._lane_delete_fence(tool_name="terminal", args={"command": "echo hi > " + str(WORKOTHER)},
                            session_id="child-0")
check("C2 terminal is not a covered tool (named gap): no fence row",
      len(rows()) == before, json.dumps(rows()[before:]))
before = len(rows())
v = door._lane_delete_fence(tool_name="execute_code", args={"code": "open('/x','w').write('y')"},
                            session_id="child-0")
check("C3 execute_code is not a covered tool (named gap): no fence row",
      len(rows()) == before, json.dumps(rows()[before:]))

# ---- D: the fan item file and its attempt index ---------------------------
before = len(rows("node.1"))
v = write_call(RUNOTHER, sid="child-1")
got = rows("node.1")[before:]
check("D1 a fan item writes to <id>.<i>.meter.jsonl with index and attempt from the title",
      v is None and len(got) == 1 and got[0]["node_id"] == "node"
      and got[0]["index"] == 1 and got[0]["attempt"] == 2 and valid_fence(got[0]) is None,
      json.dumps(got))

# ---- E: the 65,536-byte cap (one stat) ------------------------------------
mp = RUN / "nodes" / "node.meter.jsonl"
keep = mp.read_bytes()
mp.write_bytes(keep + (b"x" * 70000))
_size = mp.stat().st_size
v = write_call(WORKOTHER)
check("E1 a meter file already larger than 65,536 bytes takes no new row",
      v is None and mp.stat().st_size == _size, f"size={mp.stat().st_size} before={_size}")
mp.write_bytes(keep)

# ---- F: an exception inside the leg changes nothing ------------------------
_orig = door._fence_meter_context
try:
    door._fence_meter_context = lambda sid: (_ for _ in ()).throw(RuntimeError("boom"))
    before = len(rows())
    v = write_call(WORKOTHER)
    check("F1 an exception in the leg: the call proceeds, no row, no error",
          v is None and len(rows()) == before)
finally:
    door._fence_meter_context = _orig
_orig_append = door._common.meter_append
try:
    door._common.meter_append = lambda *a, **k: (_ for _ in ()).throw(OSError("disk"))
    v = write_call(WORKOTHER)
    check("F2 a failed append: the call proceeds", v is None)
finally:
    door._common.meter_append = _orig_append

# ---- G: the delete fence's verdicts are unchanged beside the leg -----------
before = len(rows())
v = door._lane_delete_fence(tool_name="terminal",
                            args={"command": "rm -rf /etc"}, session_id="child-0")
check("G1 a delete outside the root is still refused (verdict first, unchanged)",
      isinstance(v, dict) and v.get("action") == "block", repr(v))
v = door._lane_delete_fence(tool_name="terminal",
                            args={"command": "rm -rf " + str(WD / "inside.txt")}, session_id="child-0")
check("G2 a delete inside the root still rides", v is None, repr(v))
v = write_call(OUTSIDE)
check("G3 the fence leg never blocks a write call (report-only)",
      v is None and rows()[-1]["kind"] == "fence" and rows()[-1]["target_class"] == "outside",
      json.dumps(rows()[-1:]))

# ---- H: every row written in this test validates ---------------------------
allrows = rows() + rows("node.1")
check("H1 every fence row validates against METER-ROW.FENCE.md",
      all(valid_fence(r) is None for r in allrows),
      json.dumps([valid_fence(r) for r in allrows if valid_fence(r)]))
check("H2 the node record files were never touched by the fence leg",
      json.loads((RUN / "nodes" / "node.json").read_text()).get("skey") == CHILD_SKEY)

print(f"\nTOTAL {total} FAIL {fails}")
sys.exit(1 if fails else 0)
