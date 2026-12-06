#!/usr/bin/env python3
"""PR #791 round-3 follow-up — the session-close hook's read LENGTH is explicit.

The round-3 review (issuecomment-7443945532, non-blocking follow-up) named the
last implicit edge of the x222 fixed-window tail: `tail_events` sampled the
file size once, sought to `size - window`, then READ TO EOF — so an appender
racing between the size sample and the read inflated the hook's one 64 KiB
budget and moved what "the tail" resolved to mid-read. The contract, now
stated in the reader's own docstring and pinned here: every read takes exactly
`min(window, size)` bytes at offset `max(0, size - window)` for the ONE `size`
sampled at entry — an explicit offset/length, never an EOF race.

  c1  the hook path (default budget): a racing appender that lands 1 MiB of
      complete rows AFTER the size sample contributes ZERO bytes to the read
      (hook_bytes stays exactly 65,536) and ZERO events to the result —
      "the tail" is the sampled snapshot, not a moving target.
  c2  the uncapped dashboard caller: every read of the doubling ladder takes
      exactly its window (per-read lengths are the window schedule, not
      window+appends), and every pre-sample event still parses out of the
      ladder — the caller budget is enforced per read, and the snapshot is
      never truncated on the left.
  c3  snapshot stability is per CALL, not per file: a row appended (through
      the ONE writer) before a later call's size sample is visible to that
      call. The hook re-samples each tick, so live journals stay live.

Standalone (NOT pytest): python3 tests/test_review_pr791_round3.py
"""
import json
import sys
import tempfile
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
    import importlib.util
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


_ORIG_OPEN = open
READS = []          # per-read byte counts of the CURRENT case
APPENDS = []        # rows the racing appender lands, in order


class _RacingFile:
    """Counts read() lengths; seek passes through (same face as round2's
    _CountedFile, so the reader's shape stays the only thing under test)."""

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
        return _RacingFile(f)
    return _ORIG_OPEN(p, mode, **kw)


APPENDS_ID_BASE = 900
GATE_ID_BASE = 7


def _fat_journal(run):
    """Multi-MiB, low line count (round-2's x222 fixture shape): a doubling
    reader that never caps reads the world."""
    run.mkdir()
    p = run / "events.jsonl"
    with _ORIG_OPEN(p, "w") as f:
        for i in range(6):
            f.write(json.dumps({"ts": "t", "event": "tick", "id": i,
                                "pad": "x" * 600_000}) + "\n")
        for i in (GATE_ID_BASE, GATE_ID_BASE + 1):
            f.write(json.dumps({"ts": "t", "event": "gate.held", "id": i}) + "\n")
    return p


def _patched(fn):
    global READS, APPENDS
    READS, APPENDS = [], []
    had = getattr(WFC, "open", None)
    WFC.open = _racing_open
    try:
        return fn()
    finally:
        if had is None:
            del WFC.open
        else:
            WFC.open = had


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

    def call():
        return WFC.tail_events(run, 400, max_bytes=None)

    dash = _patched(call)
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
    check(len(APPENDS) == len(expected),
          f"c2 one racing append landed before each ladder read "
          f"({len(APPENDS)} appends, {len(expected)} reads)")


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


def main():
    with tempfile.TemporaryDirectory(prefix="pr791r3-") as tmp:
        for fn in (case_c1_hook_snapshot, case_c2_uncapped_window_schedule,
                   case_c3_next_call_sees_appends):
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
