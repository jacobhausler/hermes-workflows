"""est-z6v9d sweep-c: batch-16 direct contract pins for five zero-ref wfcommon
helpers: `wfcommon.inbox_line`, `wfcommon.retry_window_entry`,
`wfcommon.stamp_error_examples`, `wfcommon.park_mirror_ended` and
`wfcommon.workflow_session_identity`.

Measured ZERO direct test references in the 251-public-function census of
wfcommon.py vs tests/ (24 zero-ref at 0175df03, after batch-15 pinned
advisory_seconds + fanout_cell_wait_clause + fanout_inputs_path +
seat_cap_error + depth_refusal).

Pins: inbox_line is the steering instruction row — the single-line JSONL blob
(ASCII-escaped) when it fits RUN_LINE_CAP_B bytes EXACTLY, and None (a refusal,
never a clipped instruction) one byte over; retry_window_entry resets
`attempts` to 0 for a row whose `grant_epoch` is strictly older than the
current retry-window generation (non-int/missing epoch reads as generation 0),
and returns every other row — same or newer generation, non-dict —
byte-unchanged; stamp_error_examples is the ONE rejection-envelope choke point
that defaults `example` to None on every dict row, keeps an already-present
example, skips non-dict entries and returns the same list (not a copy);
park_mirror_ended is True for exactly the two stored ended shapes
(`state` in timeout/watchdog_settled, or a non-empty string `watch.settled`)
and False for every other row, non-dict included;
workflow_session_identity parses `wf:<run>:<node>[:<index>]:<token>#a<N>` into
(run, node, index or None), accepts an aliased `~...` node segment and returns
None for any title that does not match.

Notice lives here, not in AGENTS.md: the docs hint-cap (test_docs_hint_cap_73c)
caps that file at 32,000 chars and any addition is born-red. Batch-15 house
shape, batch-3..15 precedent. Stdlib, serial, auto-discovered by
scripts/suite.py; zero production lines touched.
"""
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)) + "/..")
import wfcommon as W

fails = 0


def check(label, cond):
    global fails
    print(("PASS " if cond else "FAIL ") + label)
    fails += 0 if cond else 1


# ---- inbox_line ------------------------------------------------------------
small = W.inbox_line({"kind": "inbox", "text": "hi"})
check(
    "inbox_line: a row that fits returns the JSONL blob itself (bytes, newline-terminated, round-trips)",
    isinstance(small, bytes) and small.endswith(b"\n")
    and json.loads(small.decode()) == {"kind": "inbox", "text": "hi"},
)
esc = W.inbox_line({"text": "\u00e9"})
check(
    "inbox_line: the blob is ASCII-escaped (ensure_ascii), never raw UTF-8 bytes",
    esc is not None and b"\\u00e9" in esc,
)
cap = W.RUN_LINE_CAP_B
overhead = len((json.dumps({"t": ""}, ensure_ascii=True) + "\n").encode())
at_row = {"t": "x" * (cap - overhead)}
over_row = {"t": "x" * (cap + 1 - overhead)}
at_blob = (json.dumps(at_row, ensure_ascii=True) + "\n").encode()
check(
    "inbox_line: a row at EXACTLY RUN_LINE_CAP_B bytes is delivered unchanged",
    len(at_blob) == cap and W.inbox_line(at_row) == at_blob,
)
check(
    "inbox_line: a row one byte over the cap is REFUSED (None), never clipped",
    W.inbox_line(over_row) is None,
)

# ---- retry_window_entry ----------------------------------------------------
old = {"grant_epoch": 1, "attempts": 5, "note": "keep"}
r = W.retry_window_entry(dict(old), 2)
check(
    "retry_window_entry: an older-generation row resets attempts to 0 and keeps every other field",
    r == {"grant_epoch": 1, "attempts": 0, "note": "keep"},
)
same = {"grant_epoch": 2, "attempts": 5}
check(
    "retry_window_entry: a current-generation row is returned unchanged",
    W.retry_window_entry(same, 2) == {"grant_epoch": 2, "attempts": 5},
)
future = {"grant_epoch": 3, "attempts": 5}
check(
    "retry_window_entry: a newer-generation row is returned unchanged",
    W.retry_window_entry(future, 2) == {"grant_epoch": 3, "attempts": 5},
)
noepoch = {"attempts": 4}
check(
    "retry_window_entry: a missing grant_epoch is generation 0 (kept at gen 0, reset at gen 1)",
    W.retry_window_entry(noepoch, 0) == {"attempts": 4}
    and W.retry_window_entry(noepoch, 1) == {"attempts": 0},
)
check(
    "retry_window_entry: a non-int grant_epoch reads as generation 0 (reset at gen 1)",
    W.retry_window_entry({"grant_epoch": "3", "attempts": 9}, 1)
    == {"grant_epoch": "3", "attempts": 0},
)
check(
    "retry_window_entry: a non-dict entry is returned as-is",
    W.retry_window_entry(None, 3) is None
    and W.retry_window_entry("row", 3) == "row",
)

# ---- stamp_error_examples --------------------------------------------------
errs = [{"node": "a", "field": "x"}, {"node": "b", "example": {"k": 1}}, "raw"]
out = W.stamp_error_examples(errs)
check(
    "stamp_error_examples: every dict row gets example key, default None",
    out[0] == {"node": "a", "field": "x", "example": None},
)
check(
    "stamp_error_examples: an existing example is kept, never overwritten",
    out[1]["example"] == {"k": 1},
)
check(
    "stamp_error_examples: non-dict entries are skipped and the SAME list object is returned",
    out[2] == "raw" and out is errs,
)

# ---- park_mirror_ended -----------------------------------------------------
check(
    "park_mirror_ended: top-level ended states timeout/watchdog_settled are True",
    W.park_mirror_ended({"state": "timeout"}) is True
    and W.park_mirror_ended({"state": "watchdog_settled"}) is True,
)
check(
    "park_mirror_ended: a live park state is False",
    W.park_mirror_ended({"state": "parked"}) is False
    and W.park_mirror_ended({"state": "running"}) is False,
)
check(
    "park_mirror_ended: a non-empty string watch.settled is True; empty or non-string is False",
    W.park_mirror_ended({"watch": {"settled": "timeout"}}) is True
    and W.park_mirror_ended({"watch": {"settled": ""}}) is False
    and W.park_mirror_ended({"watch": {"settled": 5}}) is False
    and W.park_mirror_ended({"watch": {}}) is False,
)
check(
    "park_mirror_ended: anything that is not a dict (None, str, list) is False",
    W.park_mirror_ended(None) is False
    and W.park_mirror_ended("timeout") is False
    and W.park_mirror_ended([]) is False,
)

# ---- workflow_session_identity ---------------------------------------------
check(
    "workflow_session_identity: indexed title parses to (run, node, int index)",
    W.workflow_session_identity("wf:20261222-120000-wf-nightly:node_1:0:7f3a#a2")
    == ("20261222-120000-wf-nightly", "node_1", 0),
)
check(
    "workflow_session_identity: an item-less title yields index None",
    W.workflow_session_identity("wf:run-1:node_a:tok#a2") == ("run-1", "node_a", None),
)
check(
    "workflow_session_identity: an aliased ~node segment is accepted verbatim",
    W.workflow_session_identity("wf:run:~abc123:2:tok#a1") == ("run", "~abc123", 2),
)
check(
    "workflow_session_identity: a title without the #a<N> attempt suffix or with junk is None",
    W.workflow_session_identity("wf:run:n:0:tok") is None
    and W.workflow_session_identity("wf:run:n:0:tok#a") is None
    and W.workflow_session_identity("bogus") is None
    and W.workflow_session_identity("") is None
    and W.workflow_session_identity(None) is None,
)

print("OK: %d failure(s)" % fails)
sys.exit(1 if fails else 0)
