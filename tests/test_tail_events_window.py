#!/usr/bin/env python3
"""The bounded-tail contract, ONE file (est-sy342.35 fold of PR #791 review
rounds 2 and 3: tests/test_review_pr791_round2.py + tests/test_review_pr791_round3.py).

Each review round had been adding a shipped test file to the release ZIP; this
fold ends with fewer shipped files and no lost behavioral assertion. The one
dropped check is round-3 case c2's "one racing append landed before each ladder
read" self-check: it tested the harness, not the product.

Pinned here (provenance tags ride the check labels):

  x112   _notify_reap over an unwritable wake ledger must report "failed"
         (the row was never persisted), not "recorded"; the writable control
         keeps the funnel stamping (schema + key) and returns "recorded".
         The re-drive itself still fails open (the tick never dies here).
  x222   the session-close hook reads EXACTLY one 65,536-byte window of a
         multi-MiB low-line-count journal (the byte budget) and returns the
         tail events the fragment-drop yields; the dashboard caller keeps
         its own file-size-bound budget (uncapped doubling).
  x222e  the hook's window treats its first bytes like main's reader did — a
         whole `gate.held` starting exactly at the cut is a journal row and
         must reach the hook; only a genuinely cut fragment (which never
         parses) is lost (the torn tail).
  x066   prior spawn 4 + answer-less re-drive spawn 5 records SIX lifetime
         attempts, keeps the harvest, and still spends the one retry.
  x231   an explicit `workflows_forbidden_models: null` fails closed at the
         door; a missing key stays the only opt-out; explicit [] and a
         block list stay valid.
  c1     (#791 round-3) the hook path: a racing appender that lands 1 MiB of
         complete rows AFTER the size sample contributes ZERO bytes to the
         read and ZERO events to the result — "the tail" is the sampled
         snapshot, not a moving target (the shrink race: the file grows under
         the read while every read stays pinned to its window).
  c2     the uncapped dashboard caller: every read of the doubling ladder
         takes exactly its window, and every pre-sample event still parses
         out of the ladder — the returned ids are the full pre-sample prefix
         in file order, truncated nothing on the left.
  c3     snapshot stability is per CALL: on a journal that sits under one
         window, a row appended (through the ONE writer) before a later
         call's size sample is visible to that call — sub-window growth
         stays live across ticks.
  c4     (#844 hold) SHRINK inside the sample-to-read window: a 131,093-byte
         journal truncated to one 21-byte COMPLETE row after the sample and
         before the read yields [] and does not raise (stale offset past EOF).
  c5     (#844 hold) SUB-WINDOW APPEND in the same window: a 21-byte journal
         that gains one COMPLETE row after the sample and before the read
         returns both ids in the SAME call (c3 only proves the NEXT call).
Each write is injected at the reader's open(), which tail_events reaches only
after `p.stat()` — strictly after the sample, strictly before the read.

Standalone (NOT pytest): python3 tests/test_tail_events_window.py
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


_ORIG_OPEN = open
READS = []          # per-read byte counts of the CURRENT case
APPENDS = []        # rows the racing appender lands, in order
APPENDS_ID_BASE = 900
GATE_ID_BASE = 7


class _CountedFile:
    """Counts read() lengths; seek passes through, so the reader's shape stays
    the only thing under test (shared face of round-2 and round-3 harnesses)."""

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


def _racing_open(p, mode="r", **kw):
    """Interposed at the reader's open(): fires AFTER the reader sampled the
    size (stat precedes open in tail_events), so each append here is exactly
    a write that raced in between the size sample and the read. A reader that
    stops at its window cannot see these; a reader running to EOF does."""
    if "b" in mode:
        row = {"ts": "t", "event": "tick", "id": APPENDS_ID_BASE + len(APPENDS),
               "pad": "x" * (1024 * 1024)}
        APPENDS.append(row)
        with _ORIG_OPEN(p, "ab") as w:
            w.write((json.dumps(row) + "\n").encode())
        f = _ORIG_OPEN(p, mode, **kw)
        return _CountedFile(f)
    return _ORIG_OPEN(p, mode, **kw)


def _fat_journal(run):
    """Multi-MiB, low line count (the x222 fixture shape): a doubling reader
    that never caps reads the world."""
    run.mkdir()
    p = run / "events.jsonl"
    with _ORIG_OPEN(p, "w") as f:
        for i in range(6):
            f.write(json.dumps({"ts": "t", "event": "tick", "id": i,
                                "pad": "x" * 600_000}) + "\n")
        for i in (GATE_ID_BASE, GATE_ID_BASE + 1):
            f.write(json.dumps({"ts": "t", "event": "gate.held", "id": i}) + "\n")
    return p


def _injected_open(write):
    """A read-side open() with `write` injected: tail_events stats the journal
    before it opens it, so a write done here lands strictly after the size
    sample and strictly before the read. Fires once, on the first binary open."""
    def interpose(p, mode="r", **kw):
        nonlocal write
        if "b" in mode and write is not None:
            w, write = write, None
            w(Path(p))
        f = _ORIG_OPEN(p, mode, **kw)
        return _CountedFile(f) if "b" in mode else f
    return interpose


def _patched(fn, interpose=_racing_open):
    """Run fn() behind an interposed open(); returns fn()'s value."""
    global READS, APPENDS
    READS, APPENDS = [], []
    had = getattr(WFC, "open", None)
    WFC.open = interpose
    try:
        return fn()
    finally:
        if had is None:
            del WFC.open
        else:
            WFC.open = had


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

def case_x222(tmp):
    run = Path(tmp) / "run-tail"
    p = _fat_journal(run)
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
        check([e.get("id") for e in out] == [GATE_ID_BASE, GATE_ID_BASE + 1],
              "x222 hook returns exactly main's tail ([7, 8]; the cut fragment drops)")
        check(hook_bytes == 65_536,
              f"x222 hook read exactly one 64 KiB window (read {hook_bytes} bytes over {len(READS)} reads)")

        READS = []
        dash = WFC.tail_events(run, 400, max_bytes=None)  # dashboard's own caller budget
        check([e.get("id") for e in dash] == [0, 1, 2, 3, 4, 5, GATE_ID_BASE, GATE_ID_BASE + 1],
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


# ---------- c1/c2/c3: the explicit-window contract (#791 round 3) ----------

def case_c1_hook_snapshot(tmp):
    run = Path(tmp) / "run-c1"
    p = _fat_journal(run)
    size = p.stat().st_size
    check(size > 3_000_000, "c1 fixture is a multi-MiB low-line-count journal")

    ow = _load("ow_r3c1", ROOT / "orphan_watch.py")
    ow.bind(WFC)
    out = _patched(lambda: ow._tail_events(run))  # the session-close hook: n=TAIL_LINES
    check(sum(READS) == 65_536,
          f"c1 racing appends added ZERO bytes to the hook's read "
          f"(read {sum(READS)} over {len(READS)} reads; EOF-runner reads 65,536+1 MiB)")
    check([e.get("id") for e in out] == [GATE_ID_BASE, GATE_ID_BASE + 1],
          "c1 the hook resolves exactly the sampled snapshot [7, 8] — "
          "post-sample appends are outside the tail, not mid-read surprises")


def case_c2_uncapped_window_schedule(tmp):
    run = Path(tmp) / "run-c2"
    p = _fat_journal(run)
    anchor = p.stat().st_size

    dash = _patched(lambda: WFC.tail_events(run, 400, max_bytes=None))
    # The ladder's own windows from the anchor the reader sampled: 64 KiB
    # doubling while anchor > window (fixture math keeps every window below
    # the grown size, so an explicit-length read hits its cap each time).
    # Each read must equal its window — NOT window + everything appended so
    # far, which is what reading to EOF hands back.
    expected, w = [], WFC._EVENTS_TAIL_WINDOW
    while True:
        expected.append(w)
        if anchor <= w:
            break
        w *= 2
    check(READS == expected,
          f"c2 every ladder read takes exactly its window "
          f"(got {READS}, want {expected})")
    check([e.get("id") for e in dash if e.get("id", 0) < APPENDS_ID_BASE]
          == [0, 1, 2, 3, 4, 5, GATE_ID_BASE, GATE_ID_BASE + 1],
          "c2 the uncapped ladder still returns every pre-sample event "
          "in file order (explicit length truncates nothing on the left)")


def case_c3_next_call_sees_appends(tmp):
    run = Path(tmp) / "run-c3"
    run.mkdir()
    p = run / "events.jsonl"
    WFC.append_event_lines(run, [{"ts": "t", "event": "run.started"}])
    first = WFC.tail_events(run, 400)
    WFC.append_event(run, "gate.held", gate_id="approve")  # ONE writer, no wrapper
    second = WFC.tail_events(run, 400)
    check([e.get("event") for e in first] == ["run.started"],
          "c3 first call sees only the pre-call rows")
    check([e.get("event") for e in second] == ["run.started", "gate.held"],
          "c3 a row appended before the NEXT call's size sample is visible — "
          "the snapshot is per call, so the hook stays live across ticks")


# ---------- c4/c5: writes injected inside the sample-to-read window (#844 hold) ----------

_SHORT_ROW = b'{"id": 1, "s": "xx"}\n'        # 21 bytes: short, COMPLETE


def _truncate_to_one_row(path):
    os.truncate(path, len(_SHORT_ROW))


def _append_next_row(path):
    with _ORIG_OPEN(path, "ab") as w:
        w.write(b'{"id": 2, "s": "xx"}\n')    # 21 bytes: short, COMPLETE


def case_c4_shrink_between_sample_and_read(tmp):
    """The hold's shrink: sampled at 131,093 bytes (two windows + a short row),
    truncated to that short row before the read opens, so the seek to
    size - window = 65,557 is past EOF and the tail resolves to nothing."""
    run = Path(tmp) / "run-c4"
    run.mkdir()
    p = run / "events.jsonl"
    with _ORIG_OPEN(p, "wb") as f:
        f.write(_SHORT_ROW)
        f.write(json.dumps({"id": 2, "pad": "x" * (131_093 - 21 - 21)}).encode() + b"\n")
    check(p.stat().st_size == 131_093,
          f"c4 fixture is 131,093 bytes = two windows + a short row ({p.stat().st_size})")

    raised = None
    try:
        got = _patched(lambda: WFC.tail_events(run, 400),
                       interpose=_injected_open(_truncate_to_one_row))
    except Exception as exc:                       # the mutant this case exists to catch
        got, raised = "RAISED", exc
    check(raised is None,
          f"c4 shrink between sample and read does not raise (raised {raised!r})")
    check(got == [],
          "c4 the same call returns [] — the stale offset is past the truncated EOF "
          f"(short read of {READS})")


def case_c5_sub_window_append_between_sample_and_read(tmp):
    """The same window's other half: a sub-window sample seeks to 0, so a
    complete row landing after the sample is inside THIS call — the docstring's
    sub-window caveat, forced rather than described."""
    run = Path(tmp) / "run-c5"
    run.mkdir()
    p = run / "events.jsonl"
    p.write_bytes(_SHORT_ROW)
    check(len(_SHORT_ROW) == 21 and p.stat().st_size == 21,
          f"c5 fixture is one 21-byte row, under one window ({p.stat().st_size})")
    control = WFC.tail_events(run, 400)
    check([e.get("id") for e in control] == [1],
          "c5 control call (no injected write) sees only the pre-append row")

    got = _patched(lambda: WFC.tail_events(run, 400),
                   interpose=_injected_open(_append_next_row))
    check([e.get("id") for e in got] == [1, 2],
          "c5 the row that raced in after the sample is in the SAME call — "
          f"sub-window reads are not capped at the sampled size (got {[e.get('id') for e in got]})")


def main():
    with tempfile.TemporaryDirectory(prefix="tail-win-") as tmp:
        for fn in (case_x112, case_x222, case_x222_edge, case_x066, case_x231,
                   case_c1_hook_snapshot, case_c2_uncapped_window_schedule,
                   case_c3_next_call_sees_appends,
                   case_c4_shrink_between_sample_and_read,
                   case_c5_sub_window_append_between_sample_and_read):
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
