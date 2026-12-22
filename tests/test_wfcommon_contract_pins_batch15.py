"""est-oe7dy sweep-c: batch-15 direct contract pins for five zero-ref wfcommon
helpers: `wfcommon.advisory_seconds`, `wfcommon.fanout_cell_wait_clause`,
`wfcommon.fanout_inputs_path`, `wfcommon.seat_cap_error` and
`wfcommon.depth_refusal`.
Measured ZERO direct test references in the 228-public-function census of
wfcommon.py vs tests/ (20 zero-ref at 1f77ad81, after batch-14 pinned
meter_owner + meter_stem + meter_path).
Pins: advisory_seconds prints whole seconds as integers and positive fractions
in plain decimal form (never %g's 1e+06 exponent, never rounded to '0' at six
places); fanout_cell_wait_clause names the real commit bar for the uncelled-fan
advisory — "waits for every item" ONLY on a wait-all wave (authored
quorum_mode all/settle, n<=2 with no bar, or an explicit bar equal to the full
wave), the implicit n>=3 default races at the majority (n//2+1); fanout_inputs_path
is `<run>/fanout-inputs/<nid>.json`, OUTSIDE nodes/*.json so record enumeration
and every recovery read never touch it; seat_cap_error is the ONE refusal text
naming WORKFLOW_MAX_SEATS / config workflows.max_seats, the [floor, ceiling]
range and the graph/run.json max_seats: 0 opt-out; depth_refusal is the launch
refusal payload (error text, error_type, knob, depth/current_depth/max_depth,
optional invalid_raw note and parent_run_id).
Notice lives here, not in AGENTS.md: the docs hint-cap (test_docs_hint_cap_73c)
caps that file at 32,000 chars and any addition is born-red. Batch-14 house
shape, batch-3..14 precedent. Stdlib, serial, auto-discovered by scripts/suite.py;
zero production lines touched.
"""
import os
import sys
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)) + "/..")
import wfcommon as W

fails = 0


def check(label, cond):
    global fails
    print(("PASS " if cond else "FAIL ") + label)
    fails += 0 if cond else 1


# ---- advisory_seconds -----------------------------------------------------
check(
    "advisory_seconds: whole seconds print as integers (no decimal point)",
    W.advisory_seconds(90) == "90"
    and W.advisory_seconds(1000000) == "1000000"
    and W.advisory_seconds(0) == "0",
)
check(
    "advisory_seconds: positive fractions keep plain decimal form, never %g's 1e+06 exponent",
    W.advisory_seconds(0.5) == "0.5"
    and W.advisory_seconds(1e6 + 0.25) == "1000000.25",
)
check(
    "advisory_seconds: tiny fractions are never rounded to '0' at six places",
    W.advisory_seconds(1e-6) == "0.000001"
    and W.advisory_seconds(1e-7) == "0.0000001",
)
check(
    "advisory_seconds: a negative fraction keeps its sign",
    W.advisory_seconds(-2.5) == "-2.5",
)

# ---- fanout_cell_wait_clause ---------------------------------------------
WAIT_ALL = "waits for every item \u2014 the straggler tail blocks everything downstream"
check(
    "fanout_cell_wait_clause: an authored quorum_mode all/settle wave waits for every item",
    W.fanout_cell_wait_clause({"quorum_mode": "all"}) == WAIT_ALL
    and W.fanout_cell_wait_clause({"quorum_mode": "settle"}) == WAIT_ALL,
)
check(
    "fanout_cell_wait_clause: an explicit bar below the wave size commits at that bar, not at every item",
    W.fanout_cell_wait_clause({"quorum": 2, "items": [1, 2, 3, 4]})
    == "commits at its authored quorum (2 of 4), not at every item",
)
check(
    "fanout_cell_wait_clause: an explicit bar equal to the full wave waits for every item",
    W.fanout_cell_wait_clause({"quorum": 4, "items": [1, 2, 3, 4]})
    == "waits for every item \u2014 its authored quorum (4 of 4) is the full wave",
)
check(
    "fanout_cell_wait_clause: an explicit bar with unknown wave size names the equal-to-wave-size caveat",
    W.fanout_cell_wait_clause({"quorum": 3})
    == "commits at its authored quorum (a bar equal to the wave size requires every item), "
       "not at every item until the wave size is known",
)
check(
    "fanout_cell_wait_clause: no bar and n<=2 waits for every item; n>=3 races at the implicit majority",
    W.fanout_cell_wait_clause({"items": [1, 2]}) == WAIT_ALL
    and W.fanout_cell_wait_clause({"items": [1, 2, 3, 4, 5]})
    == "races at the implicit majority (3 of 5 = n//2+1), not at every item"
    and W.fanout_cell_wait_clause({})
    == "races at the implicit majority once it launches with 3+ items "
       "(n<=2 waits for every item), not at every item",
)

# ---- fanout_inputs_path ---------------------------------------------------
p = W.fanout_inputs_path("/run", "wave")
check(
    "fanout_inputs_path: `<run>/fanout-inputs/<nid>.json` under the run dir",
    p == Path("/run") / "fanout-inputs" / "wave.json" and isinstance(p, Path),
)
check(
    "fanout_inputs_path: OUTSIDE nodes/*.json — record enumeration and recovery never touch it",
    p.parent.name == "fanout-inputs"
    and p.parent.parent == Path("/run")
    and "nodes" not in p.parts,
)
check(
    "fanout_inputs_path: accepts a Path run root and keeps the node id verbatim",
    W.fanout_inputs_path(Path("/r"), "fan.0") == Path("/r/fanout-inputs/fan.0.json"),
)

# ---- seat_cap_error -------------------------------------------------------
msg = W.seat_cap_error("WORKFLOW_MAX_SEATS='x'")
check(
    "seat_cap_error: the ONE refusal text carries the caller error verbatim",
    msg.startswith("invalid seat cap: WORKFLOW_MAX_SEATS='x' "),
)
check(
    "seat_cap_error: names the env/config knobs, the [floor, ceiling] range and the max_seats: 0 opt-out",
    "WORKFLOW_MAX_SEATS env or config workflows.max_seats" in msg
    and "an integer in [4, 128]" in msg
    and "the per-run opt-out stays graph/run.json max_seats: 0" in msg,
)

# ---- depth_refusal --------------------------------------------------------
d = W.depth_refusal(2, 4)
check(
    "depth_refusal: payload names the refused depth = caller_depth + 1 and the cap",
    d["error"].startswith("workflow nesting cap: this launch would start depth 3 "
                          "from a depth-2 workflow; WORKFLOW_MAX_DEPTH=4")
    and d["error"].endswith("raise WORKFLOW_MAX_DEPTH to allow deeper nesting"),
)
check(
    "depth_refusal: payload fields are error_type/knob/depth/current_depth/max_depth",
    d["error_type"] == W.WORKFLOW_DEPTH_REFUSAL
    and d["knob"] == W.WORKFLOW_MAX_DEPTH_ENV
    and d["depth"] == 3 and d["current_depth"] == 2 and d["max_depth"] == 4
    and "parent_run_id" not in d,
)
d2 = W.depth_refusal(0, 4, invalid_raw="x")
check(
    "depth_refusal: invalid_raw adds the not-a-positive-integer note and the default stands",
    "(WORKFLOW_MAX_DEPTH='x' is not a positive integer; the default 4 stands)" in d2["error"]
    and d2["depth"] == 1 and d2["max_depth"] == 4,
)
d3 = W.depth_refusal(1, 4, parent_run_id="r1")
check(
    "depth_refusal: parent_run_id is carried only when supplied",
    d3.get("parent_run_id") == "r1" and "parent_run_id" not in d,
)

print("OK: %d failure(s)" % fails)
sys.exit(1 if fails else 0)
