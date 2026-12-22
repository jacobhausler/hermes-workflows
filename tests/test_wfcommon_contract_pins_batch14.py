"""est-9gsem sweep-c: batch-14 direct contract pins for the per-node meter
path/owner helpers `wfcommon.meter_owner`, `wfcommon.meter_stem` and
`wfcommon.meter_path` — the ONE naming and ownership contract the runner's lane
thread and the door's pre_tool_call fence leg share for the meter files
(METER-ROW.md; est-5k3dv.1.3, landed #95).
Measured ZERO direct test references in the 225-public-callable census of
wfcommon.py vs tests/ (21 zero-ref at 50cfa866, after batch-13 pinned
open_rework_faces + rework_carrier_ids).
Pins: meter_stem is `<id>` for a plain node and `<id>.<i>` for fan item i —
index 0 is a real fan item, never treated as "no index"; meter_path is
`<run>/nodes/<stem>.meter.jsonl`, a sibling of the node record and never a
`*.json` name any record enumeration can match; meter_owner answers the first
non-empty of run.json owner.profile / owner.seat / profile / seat, strips and
caps at 64 chars, and answers '' (never raises) for a missing run dir, missing
run.json, corrupt JSON, or a door-made run whose owner is only a session stamp.
Notice lives here, not in AGENTS.md: the docs hint-cap (test_docs_hint_cap_73c)
caps that file at 32,000 chars and any addition is born-red. Batch-13 house
shape, batch-3..13 precedent. Stdlib, serial, auto-discovered by
scripts/suite.py; zero production lines touched.
"""
import json
import os
import shutil
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)) + "/..")
import wfcommon as W

fails = 0


def check(label, cond):
    global fails
    print(("PASS " if cond else "FAIL ") + label)
    fails += 0 if cond else 1


# ---- meter_stem ----------------------------------------------------------
check(
    "meter_stem: a plain node (index None) is the bare node id",
    W.meter_stem("review") == "review",
)
check(
    "meter_stem: fan item index 0 is `<id>.0` — zero is a real fan item, not 'no index'",
    W.meter_stem("review", 0) == "review.0" and W.meter_stem("review", 7) == "review.7",
)

# ---- meter_path ----------------------------------------------------------
run = "/tmp/wf-batch14-run"
p = W.meter_path(run, W.meter_stem("review", 3))
check(
    "meter_path: `<run>/nodes/<stem>.meter.jsonl` under the node's stem",
    Path(p) == Path(run) / "nodes" / "review.3.meter.jsonl",
)
check(
    "meter_path: the meter file is a sibling of the node record, never a *.json name",
    Path(p).parent == Path(run) / "nodes"
    and Path(p).name.endswith(".meter.jsonl")
    and not Path(p).name.endswith(".json"),
)
check(
    "meter_path: a plain node lands at `<id>.meter.jsonl` in the same nodes dir",
    Path(W.meter_path(run, W.meter_stem("plain"))) == Path(run) / "nodes" / "plain.meter.jsonl",
)

# ---- meter_owner ---------------------------------------------------------
base = tempfile.mkdtemp(prefix="wf-batch14-")


def mkrun(name, meta):
    rd = os.path.join(base, name)
    os.makedirs(rd, exist_ok=True)
    if isinstance(meta, str):
        with open(os.path.join(rd, "run.json"), "w", encoding="utf-8") as f:
            f.write(meta)
    elif meta is not None:
        with open(os.path.join(rd, "run.json"), "w", encoding="utf-8") as f:
            json.dump(meta, f)
    return rd


check(
    "meter_owner: '' for a missing run dir — never a raise",
    W.meter_owner(os.path.join(base, "absent")) == "",
)
check(
    "meter_owner: '' when the run has no run.json and '' on corrupt JSON",
    W.meter_owner(mkrun("nojson", None)) == ""
    and W.meter_owner(mkrun("corrupt", "{not json")) == "",
)
check(
    "meter_owner: a door-made run whose owner is only a session stamp answers ''",
    W.meter_owner(mkrun("stamp", {"owner": {"session_id": "abc"}, "session_id": "abc"})) == "",
)
check(
    "meter_owner: owner.profile, owner.seat, top-level profile and top-level seat all answer",
    W.meter_owner(mkrun("op", {"owner": {"profile": "hermes"}})) == "hermes"
    and W.meter_owner(mkrun("os", {"owner": {"seat": "seat-a"}})) == "seat-a"
    and W.meter_owner(mkrun("p", {"profile": "hermes"})) == "hermes"
    and W.meter_owner(mkrun("s", {"seat": "seat-a"})) == "seat-a",
)
check(
    "meter_owner: precedence is owner.profile > owner.seat > profile > seat",
    W.meter_owner(mkrun(
        "prec",
        {"owner": {"profile": "a", "seat": "b"}, "profile": "c", "seat": "d"},
    )) == "a"
    and W.meter_owner(mkrun(
        "prec2", {"owner": {"seat": "b"}, "profile": "c", "seat": "d"}
    )) == "b",
)
check(
    "meter_owner: whitespace is stripped, blanks are skipped, and the answer is capped at 64 chars",
    W.meter_owner(mkrun("ws", {"owner": {"profile": "   "}, "profile": "  hermes  "})) == "hermes"
    and W.meter_owner(mkrun("cap", {"profile": "x" * 100})) == "x" * 64,
)

shutil.rmtree(base, ignore_errors=True)
print(f"{'FAILED' if fails else 'OK'}: {fails} failure(s)")
sys.exit(1 if fails else 0)
