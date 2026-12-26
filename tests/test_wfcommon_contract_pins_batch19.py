"""est-g60zt sweep-c: batch-19 direct contract pins for five zero-ref wfcommon
helpers: `wfcommon.runs_root_overridden`, `wfcommon.run_launch_home`,
`wfcommon.admission_broker_ledger_path`, `wfcommon.exec_approval_ok` and
`wfcommon.turn_cancel_settle`.

Measured ZERO direct test references in the 280-public-function census of
wfcommon.py vs tests/ (15 zero-ref at 93c363dc, after batch-18 pinned
graph_content_sha_bytes + retry_window_generation + gate_when_ref_issue +
work_outlived_answer + delivered_steer_ids).

Pins: runs_root_overridden is the ONE presence test for a process-level runs
root — True only for a non-empty WF_RUNS_ROOT, False when unset or empty (a
path that does not exist is still True: presence, not validation).
run_launch_home reads run.json's `launch_home` and answers Path(home) for a
non-empty str, else None (absent, empty, non-str, malformed json, missing run
dir, non-dict meta — never raises, never substitutes this process's home).
admission_broker_ledger_path is WF_SEATS_DIR/<door.jsonl> when the env names a
seats dir, else runs_root()/.seats/<door.jsonl>, and the file name is the
module constant. exec_approval_ok is True only when approvals.json carries a
row for this node id whose hash is the recomputed exec descriptor hash AND
whose argv / cwd / env-names (order-insensitive) / stdin digest equal that
descriptor with decision approved; a denied row, another command, another cwd
or stdin, a missing file and a non-dict node all answer False.
turn_cancel_settle records a LATER cancel pass's proved outcomes into
turn_cancel.json: only rows already in the report are touched, only for
outcomes in the settled set, never added or removed, stamped
settled_by=follow + settled_at with the reason copied; an already-settled row
is untouched, unknown sessions are ignored, and an unchanged or missing or
malformed report answers False without raising.

Notice lives here, not in AGENTS.md: the docs hint-cap (test_docs_hint_cap_73c)
caps that file at 32,000 chars and any addition is born-red. Batch-18 house shape,
batch-3..18 precedent. Stdlib, serial, auto-discovered by scripts/suite.py; zero
production lines touched.
"""
import json
import os
import shutil
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)) + "/..")
import wfcommon as W

fails = 0


def check(label, cond):
    global fails
    print(("PASS " if cond else "FAIL ") + label)
    fails += 0 if cond else 1


_TMP = tempfile.mkdtemp(prefix="wfb19-")

# ---- runs_root_overridden (presence only) -------------------------------------
_saved_runs = os.environ.get("WF_RUNS_ROOT")
try:
    os.environ.pop("WF_RUNS_ROOT", None)
    check(
        "runs_root_overridden: unset WF_RUNS_ROOT is False",
        W.runs_root_overridden() is False,
    )
    os.environ["WF_RUNS_ROOT"] = ""
    check(
        "runs_root_overridden: an EMPTY WF_RUNS_ROOT is False (presence, not key presence)",
        W.runs_root_overridden() is False,
    )
    os.environ["WF_RUNS_ROOT"] = os.path.join(_TMP, "does-not-exist-yet")
    check(
        "runs_root_overridden: a non-empty WF_RUNS_ROOT is True even when the path does not exist",
        W.runs_root_overridden() is True,
    )
finally:
    if _saved_runs is None:
        os.environ.pop("WF_RUNS_ROOT", None)
    else:
        os.environ["WF_RUNS_ROOT"] = _saved_runs

try:
    # ---- run_launch_home -----------------------------------------------------
    check(
        "run_launch_home: a non-empty launch_home string answers Path(home)",
        W.run_launch_home(_TMP, {"launch_home": "/h/seat"}) == __import__("pathlib").Path("/h/seat")
        and isinstance(W.run_launch_home(_TMP, {"launch_home": "/h/seat"}), __import__("pathlib").Path),
    )
    check(
        "run_launch_home: an absent or empty launch_home is None (pre-stamp run keeps the caller's home)",
        W.run_launch_home(_TMP, {}) is None and W.run_launch_home(_TMP, {"launch_home": ""}) is None,
    )
    check(
        "run_launch_home: a non-string launch_home (int, list, bool) is None",
        W.run_launch_home(_TMP, {"launch_home": 5}) is None
        and W.run_launch_home(_TMP, {"launch_home": ["/h"]}) is None
        and W.run_launch_home(_TMP, {"launch_home": True}) is None,
    )
    lh_run = os.path.join(_TMP, "run-lh")
    os.makedirs(lh_run)
    with open(os.path.join(lh_run, "run.json"), "w", encoding="utf-8") as f:
        json.dump({"launch_home": "/h/from-runjson", "name": "r"}, f)
    check(
        "run_launch_home: meta=None reads <run>/run.json's launch_home",
        W.run_launch_home(lh_run) == __import__("pathlib").Path("/h/from-runjson"),
    )
    lh_bad = os.path.join(_TMP, "run-lh-bad")
    os.makedirs(lh_bad)
    with open(os.path.join(lh_bad, "run.json"), "w", encoding="utf-8") as f:
        f.write("{not json")
    check(
        "run_launch_home: a malformed run.json answers None (never raises)",
        W.run_launch_home(lh_bad) is None,
    )
    lh_list = os.path.join(_TMP, "run-lh-list")
    os.makedirs(lh_list)
    with open(os.path.join(lh_list, "run.json"), "w", encoding="utf-8") as f:
        json.dump(["not", "a", "dict"], f)
    check(
        "run_launch_home: an absent run dir or a non-dict run.json / meta answers None",
        W.run_launch_home(os.path.join(_TMP, "nope-lh")) is None
        and W.run_launch_home(lh_list) is None
        and W.run_launch_home(_TMP, ["a"]) is None,
    )

    # ---- admission_broker_ledger_path ---------------------------------------
    _saved_seats = os.environ.get("WF_SEATS_DIR")
    try:
        seats = os.path.join(_TMP, "seats-x")
        os.environ["WF_SEATS_DIR"] = seats
        p1 = W.admission_broker_ledger_path()
        check(
            "admission_broker_ledger_path: WF_SEATS_DIR answers <seats dir>/<ADMISSION_BROKER_FILE_NAME>",
            p1 == __import__("pathlib").Path(seats) / W.ADMISSION_BROKER_FILE_NAME
            and p1.name == "door.jsonl" == W.ADMISSION_BROKER_FILE_NAME,
        )
        os.environ["WF_RUNS_ROOT"] = os.path.join(_TMP, "runs-root-x")
        p2 = W.admission_broker_ledger_path()
        check(
            "admission_broker_ledger_path: an explicit WF_SEATS_DIR wins over the runs root (.seats)",
            p2 == p1 and ".seats" not in p2.parts,
        )
        os.environ.pop("WF_SEATS_DIR", None)
        p3 = W.admission_broker_ledger_path()
        check(
            "admission_broker_ledger_path: without WF_SEATS_DIR it is runs_root()/.seats/<file> (same rule as the seat pool)",
            p3 == W.runs_root() / ".seats" / W.ADMISSION_BROKER_FILE_NAME,
        )
    finally:
        if _saved_seats is None:
            os.environ.pop("WF_SEATS_DIR", None)
        else:
            os.environ["WF_SEATS_DIR"] = _saved_seats
        if _saved_runs is None:
            os.environ.pop("WF_RUNS_ROOT", None)
        else:
            os.environ["WF_RUNS_ROOT"] = _saved_runs

    # ---- exec_approval_ok (+ the approvals row it reads) --------------------
    ar = os.path.join(_TMP, "run-appr")
    os.makedirs(ar)
    node = {"id": "n1", "type": "agent", "argv": ["echo", "hi"], "cwd": "/tmp",
            "env": ["B", "A"], "stdin": "hi"}
    check(
        "exec_approval_ok: no approvals.json answers False (fail closed, never an implicit approval)",
        W.exec_approval_ok(ar, node) is False,
    )
    desc = W.exec_approval_descriptor(node)
    h = W.exec_approval_hash(desc)
    W.approvals_record_exec(ar, "n1", desc, h)
    row = W.approvals_exec_row(ar, "n1", h)
    check(
        "exec_approval_ok: True after an approved row for this node id and recomputed descriptor hash",
        W.exec_approval_ok(ar, node) is True,
    )
    check(
        "exec_approval_ok: approvals_exec_row finds the row by (node_id, hash) and None for an unknown hash or node",
        isinstance(row, dict) and row.get("node_id") == "n1" and row.get("hash") == h
        and W.approvals_exec_row(ar, "n1", "deadbeef") is None
        and W.approvals_exec_row(ar, "other-node", h) is None,
    )
    check(
        "exec_approval_ok: another argv, cwd or stdin answers False (the command identity is exact)",
        W.exec_approval_ok(ar, {**node, "argv": ["echo", "bye"]}) is False
        and W.exec_approval_ok(ar, {**node, "cwd": "/other"}) is False
        and W.exec_approval_ok(ar, {**node, "stdin": "other"}) is False,
    )
    check(
        "exec_approval_ok: declared env NAMES are set-equal (order-insensitive) but a new name breaks the match",
        W.exec_approval_ok(ar, {**node, "env": ["A", "B", "A"]}) is True
        and W.exec_approval_ok(ar, {**node, "env": ["A", "B", "EXTRA"]}) is False
        and W.exec_approval_ok(ar, {**node, "env": ["A"]}) is False,
    )
    W.approvals_record_exec(ar, "n1", desc, h, decision="denied")
    check(
        "exec_approval_ok: a row recorded with decision denied answers False even at the same hash",
        W.exec_approval_ok(ar, node) is False,
    )
    W.approvals_record_exec(ar, "n1", desc, h)
    check(
        "exec_approval_ok: re-approving REPLACES the (node_id, hash) row — one row, True again",
        W.exec_approval_ok(ar, node) is True and len(W.approvals_read(ar)) == 1,
    )
    check(
        "exec_approval_ok: a non-dict node and a missing run dir answer False (never raises)",
        W.exec_approval_ok(ar, {}) is False
        and W.exec_approval_ok(os.path.join(_TMP, "nope-appr"), node) is False,
    )
    bare = {"id": "n2", "type": "agent"}
    bdesc = W.exec_approval_descriptor(bare)
    W.approvals_record_exec(ar, "n2", bdesc, W.exec_approval_hash(bdesc))
    check(
        "exec_approval_ok: a node with no argv/cwd/stdin approves on its empty-command descriptor",
        W.exec_approval_ok(ar, bare) is True
        and W.exec_approval_ok(ar, {**bare, "argv": ["x"]}) is False,
    )

    # ---- turn_cancel_settle --------------------------------------------------
    tr = os.path.join(_TMP, "run-tc")
    os.makedirs(tr)
    tcdoc = {"sessions": [
        {"session_id": "s1", "outcome": "running"},
        {"session_id": "s2", "outcome": "running"},
        {"session_id": "s3", "outcome": "settled", "settled_by": "stop"},
        {"session_id": "s4", "outcome": "running"},
        "junk",
    ]}
    tcfile = os.path.join(tr, "turn_cancel.json")
    with open(tcfile, "w", encoding="utf-8") as f:
        json.dump(tcdoc, f)
    res = [
        {"session_id": "s1", "outcome": "settled", "reason": "follow-pass"},
        {"session_id": "s2", "outcome": "live"},
        {"session_id": "s3", "outcome": "stale"},
        {"session_id": "zz-unknown", "outcome": "settled"},
        {"session_id": "s4", "outcome": "revived_settled"},
        {"outcome": "settled"},
        "junk",
    ]
    changed = W.turn_cancel_settle(tr, res)
    after = json.load(open(tcfile, encoding="utf-8"))["sessions"]
    by_id = {r.get("session_id"): r for r in after if isinstance(r, dict)}
    check(
        "turn_cancel_settle: a proved settled outcome is recorded for a row already in the report",
        changed is True and by_id["s1"]["outcome"] == "settled",
    )
    check(
        "turn_cancel_settle: the reason is copied and the row is stamped settled_by=follow + settled_at",
        by_id["s1"].get("reason") == "follow-pass"
        and by_id["s1"].get("settled_by") == "follow"
        and isinstance(by_id["s1"].get("settled_at"), str) and by_id["s1"]["settled_at"],
    )
    check(
        "turn_cancel_settle: revived_settled is a settled outcome too",
        by_id["s4"]["outcome"] == "revived_settled" and by_id["s4"].get("settled_by") == "follow",
    )
    check(
        "turn_cancel_settle: a result outside the settled set (live) leaves its row untouched",
        by_id["s2"]["outcome"] == "running" and "settled_by" not in by_id["s2"],
    )
    check(
        "turn_cancel_settle: an already-settled row is untouched (its original settled_by survives)",
        by_id["s3"]["outcome"] == "settled" and by_id["s3"].get("settled_by") == "stop"
        and "settled_at" not in by_id["s3"],
    )
    check(
        "turn_cancel_settle: rows are never added or removed — an unknown session and the non-dict entry are ignored, order kept",
        "zz-unknown" not in by_id and len(after) == 5 and after[-1] == "junk"
        and [r.get("session_id") for r in after if isinstance(r, dict)] == ["s1", "s2", "s3", "s4"],
    )
    raw_before = open(tcfile, encoding="utf-8").read()
    check(
        "turn_cancel_settle: a second pass with the same results changes nothing and answers False",
        W.turn_cancel_settle(tr, res) is False
        and open(tcfile, encoding="utf-8").read() == raw_before,
    )
    check(
        "turn_cancel_settle: an empty or junk results list answers False and writes nothing",
        W.turn_cancel_settle(tr, []) is False
        and W.turn_cancel_settle(tr, None) is False
        and W.turn_cancel_settle(tr, ["junk", {"session_id": "", "outcome": "settled"}]) is False,
    )
    gd = os.path.join(_TMP, "run-tc-garbage")
    os.makedirs(gd)
    with open(os.path.join(gd, "turn_cancel.json"), "w", encoding="utf-8") as f:
        f.write("{not json")
    ld = os.path.join(_TMP, "run-tc-list")
    os.makedirs(ld)
    with open(os.path.join(ld, "turn_cancel.json"), "w", encoding="utf-8") as f:
        json.dump([1, 2], f)
    check(
        "turn_cancel_settle: a missing run dir, a malformed report and a non-dict report all answer False (never raises)",
        W.turn_cancel_settle(os.path.join(_TMP, "nope-tc"), res) is False
        and W.turn_cancel_settle(gd, res) is False
        and W.turn_cancel_settle(ld, res) is False,
    )
finally:
    shutil.rmtree(_TMP, ignore_errors=True)

print("OK: %d failure(s)" % fails)
sys.exit(1 if fails else 0)
