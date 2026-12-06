#!/usr/bin/env python3
"""PR #791 review round 1 — the four must_fix rows, pinned by failing test first.

One file per HOLD item, each asserting the MAIN behavior the row must restore
(review receipts: x112 wake-ledger write truth, x222 session-close hook byte
cap, x066 lost re-drive lifetime count, x231 explicit-null forbidden floor):

  x112  _notify_reap over an unwritable wake ledger must report "failed"
        (the row was never persisted), not "recorded"; the writable control
        keeps the funnel stamping (schema + key) and returns "recorded".
        The re-drive itself still fails open (the tick never dies here).
  x222  the session-close hook reads EXACTLY one 65,536-byte window of a
        multi-MiB low-line-count journal (main's fixed budget) and returns
        the tail events the fragment-drop yields; the dashboard caller keeps
        its own file-size-bound budget (uncapped doubling).
  x066  prior spawn 4 + answer-less re-drive spawn 5 records SIX lifetime
        attempts (main's r2.spawn+1 floor), keeps the harvest, and still
        spends the one retry.
  x231  an explicit `workflows_forbidden_models: null` fails closed at the
        door (main rejected it); a missing key stays the only opt-out;
        explicit [] and a block list stay valid.

Standalone (NOT pytest): python3 tests/test_review_pr791_round2.py
"""
import importlib.util
import io
import json
import os
import sys
import tempfile
import threading
from contextlib import redirect_stderr
from unittest.mock import patch
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import wfcommon as WFC  # noqa: E402  (real read model; runs nothing)

FAILS = []


def check(value, label):
    if value:
        print("PASS", label)
    else:
        print("FAIL", label)
        FAILS.append(label)


def _load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


# ---------- x112: the reap wake reports the WRITE outcome ----------

def case_x112(tmp):
    wd = _load("wd_x112", ROOT / "runner_watchdog.py")
    wd.bind(WFC)

    run_ok = Path(tmp) / "run-ok"
    run_ok.mkdir()
    (run_ok / "run.json").write_text(json.dumps({"owner": {}}))
    out = wd._notify_reap(run_ok, 4242, [], "respawned on tick")
    check(out == "recorded", "x112 writable ledger -> recorded")
    rows = [json.loads(l) for l in (run_ok / "wake.jsonl").read_text().splitlines()]
    check(len(rows) == 1 and rows[0].get("schema") and rows[0].get("key") == rows[0].get("id"),
          "x112 the funnel stamped schema + key on the one row")

    run_bad = Path(tmp) / "run-bad"
    run_bad.mkdir()
    (run_bad / "run.json").write_text(json.dumps({"owner": {}}))
    (run_bad / "wake.jsonl").mkdir()  # deterministic EISDIR on append
    err = io.StringIO()
    with redirect_stderr(err):
        out = wd._notify_reap(run_bad, 4243, [], "respawned on tick")
    check(out == "failed", "x112 unwritable ledger -> failed (main's truth, not 'recorded')")
    check("WORKFLOW_WAKE_RECORD_FAILED" in err.getvalue(),
          "x112 the failed write still logs loud on stderr (fail-open re-drive)")


# ---------- x222: the session-close hook keeps its 64 KiB read budget ----------

_ORIG_OPEN = open
READS = []


class _CountedFile:
    def __init__(self, f):
        self._f = f

    def read(self, *a):
        data = self._f.read(*a)
        READS.append(len(data))
        return data

    def seek(self, *a):
        return self._f.seek(*a)

    def __enter__(self):
        return self

    def __exit__(self, *a):
        self._f.close()
        return False


def _counting_open(p, mode="r", **kw):
    f = _ORIG_OPEN(p, mode, **kw)
    return _CountedFile(f) if "b" in mode else f


def case_x222(tmp):
    run = Path(tmp) / "run-tail"
    run.mkdir()
    p = run / "events.jsonl"
    with _ORIG_OPEN(p, "w") as f:
        for i in range(6):  # low line count, fat lines: doubling without a cap reads the world
            f.write(json.dumps({"ts": "t", "event": "tick", "id": i, "pad": "x" * 600_000}) + "\n")
        for i in (7, 8):
            f.write(json.dumps({"ts": "t", "event": "gate.held", "id": i}) + "\n")
    size = p.stat().st_size
    check(size > 3_000_000, "x222 fixture is a multi-MiB low-line-count journal")

    ow = _load("ow_x222", ROOT / "orphan_watch.py")
    ow.bind(WFC)
    global READS
    READS = []
    wfcommon_open = getattr(WFC, "open", None)
    WFC.open = _counting_open
    try:
        out = ow._tail_events(run)  # the session-close hook: n=TAIL_LINES
        hook_bytes = sum(READS)
        check([e.get("id") for e in out] == [7, 8],
              "x222 hook returns exactly main's tail ([7, 8]; the cut fragment drops)")
        check(hook_bytes == 65_536,
              f"x222 hook read exactly one 64 KiB window (read {hook_bytes} bytes over {len(READS)} reads)")

        READS = []
        dash = WFC.tail_events(run, 400, max_bytes=None)  # dashboard's own caller budget
        check([e.get("id") for e in dash] == [0, 1, 2, 3, 4, 5, 7, 8],
              "x222 uncapped dashboard reader still sees every event")
        check(sum(READS) > 65_536, "x222 the uncapped budget is the opt-in, not the default")
    finally:
        if wfcommon_open is None:
            del WFC.open
        else:
            WFC.open = wfcommon_open


def case_x222_edge(tmp):
    """Round-2 must_fix: the hook's window must treat its first bytes like main's
    reader did — a whole `gate.held` starting exactly at the cut is a journal row
    and must reach the hook; only a genuinely cut fragment (which never parses)
    is lost. Three fixtures identical except the gate's byte distance to the
    window edge, driven through the hook's own decision function held_gate()."""
    run = Path(tmp) / "run-edge"
    run.mkdir()
    ow = _load("ow_x222e", ROOT / "orphan_watch.py")
    ow.bind(WFC)
    gate = b'{"event":"gate.held","node":"approve","question":"Ready?"}\n'
    tick = b'{"event":"tick","pad":""}\n'
    prefix = b'{"event":"run.started"}\n'
    global READS
    wfcommon_open = getattr(WFC, "open", None)
    WFC.open = _counting_open
    try:
        for skew, label in ((-1, "1 byte inside"), (0, "exactly at the cutoff"),
                            (1, "1 byte outside")):
            tail = tick.replace(b'""', b'"' + b"x" * (65_536 + skew - len(gate) - len(tick)) + b'"')
            data = prefix + gate + tail
            (run / "events.jsonl").write_bytes(data)
            READS = []
            got = (ow.held_gate(run) or {}).get("gate_id")
            read_one = sum(READS) == 65_536  # the fixed window, never widened
            if skew == 1:
                check(got is None, f"x222 gate {label}: fragment skipped, no gate (main agrees)")
            else:
                check(got == "approve", f"x222 gate {label}: intact row reaches the hook (main stamps)")
                if skew == 0:
                    check(read_one, f"x222 at the cutoff the hook still reads exactly one 64 KiB window ({sum(READS)})")
    finally:
        if wfcommon_open is None:
            del WFC.open
        else:
            WFC.open = wfcommon_open


# ---------- x066: a lost re-drive counts in the lifetime attempts ----------

def case_x066(tmp):
    wf = _load("wf_x066", ROOT / "wf.py")
    run = Path(tmp) / "run-redrive"
    run.mkdir()
    meta = {"_run": run, "_stop": threading.Event(), "_retries_left": 4,
            "_procs_lock": threading.Lock()}
    r = {"status": "partial", "harvest": {"answer": "kept"}, "error_class": "transport",
         "spawn": 4, "attempts": 5, "skey": "worker.a0"}
    r2 = {"status": "failed", "error_class": "transport", "spawn": 5}
    prog, backoff = wf._tool_progress, wf._BOUNDED_RETRY_BACKOFF
    wf._tool_progress = lambda *a, **k: True
    wf._BOUNDED_RETRY_BACKOFF = 0
    try:
        out = wf._bounded_retry(meta, r, lambda **kw: dict(r2), "node", {"node": "worker"})
    finally:
        wf._tool_progress, wf._BOUNDED_RETRY_BACKOFF = prog, backoff
    check(out["attempts"] == 6,
          f"x066 prior spawn 4 + lost re-drive spawn 5 -> 6 lifetime attempts (got {out['attempts']})")
    check(out["harvest"] == r["harvest"], "x066 the harvest is kept")
    log = out["attempts_log"]
    check(log[-1].get("redrive_lost") is True, "x066 the lost re-drive is recorded in the ledger")
    check(meta["_retries_left"] == 3, "x066 the retry was spent")


# ---------- x231: explicit null forbidden floor fails closed ----------

MIN_GRAPH = {"name": "x231", "nodes": [{"id": "a", "type": "echo", "output": {"ok": True}}]}


def case_x231(tmp):
    home = Path(tmp) / "home"
    home.mkdir()
    cfg = home / "config.yaml"

    def probe(text):
        cfg.write_text(text)
        v = WFC.seat_forbidden_models()
        errs = [e["field"] for e in WFC.structural_graph_errors(dict(MIN_GRAPH))]
        return v, "model.workflows_forbidden_models" in errs

    with patch.dict(sys.modules, {"hermes_cli.config": None}), \
            patch.dict(os.environ, {"HERMES_HOME": str(home)}):
        v, door_err = probe("model:\n  workflows_forbidden_models: null\n")
        check(not WFC.model_names_valid(v) and door_err,
              f"x231 explicit null rejected (got {v!r}, door error {door_err})")
        v, door_err = probe("model:\n  default: safe\n")
        check(v == [] and not door_err, "x231 missing key stays the opt-out ([] accepted)")
        v, door_err = probe("model:\n  workflows_forbidden_models: []\n")
        check(v == [] and not door_err, "x231 explicit empty list accepted")
        v, door_err = probe("model:\n  workflows_forbidden_models:\n    - banned-seat\n")
        check(v == ["banned-seat"] and not door_err, "x231 block list accepted")
        v, door_err = probe("model:\n  workflows_forbidden_models: banned yes\n")
        check(not WFC.model_names_valid(v) and door_err,
              "x231 malformed scalar still rejected (regression pin, unchanged path)")


def main():
    with tempfile.TemporaryDirectory(prefix="pr791r2-") as tmp:
        for fn in (case_x112, case_x222, case_x222_edge, case_x066, case_x231):
            try:
                fn(tmp)
            except Exception as exc:
                import traceback
                traceback.print_exc()
                FAILS.append(f"{fn.__name__} crashed: {exc}")
    print("\n%d FAIL" % len(FAILS) if FAILS else "\nALL PASS")
    sys.exit(1 if FAILS else 0)


if __name__ == "__main__":
    main()
