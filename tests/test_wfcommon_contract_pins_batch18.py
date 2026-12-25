"""est-zb59m sweep-c: batch-18 direct contract pins for five zero-ref wfcommon
helpers: `wfcommon.graph_content_sha_bytes`, `wfcommon.retry_window_generation`,
`wfcommon.gate_when_ref_issue`, `wfcommon.work_outlived_answer` and
`wfcommon.delivered_steer_ids`.

Measured ZERO direct test references in the 279-public-function census of
wfcommon.py vs tests/ (20 zero-ref at deca26ee, after batch-17 pinned
command_approval_descriptor + command_approval_hash + exec_env_missing_names +
approval_row_matches + steer_line_is_addressed).

Pins: graph_content_sha_bytes is the delta ledger's "did it land?" key taken from
graph.json BYTES — the 16-hex digest of the PARSED document, so whitespace and key
order never change it; None for non-bytes, invalid JSON, non-UTF8 bytes or a
document that is not a dict. retry_window_generation reads the run's
retry-window.gen: a non-negative int is the generation, and every other shape
(missing file, malformed JSON, negative, float, bool, string, object) reads 0.
gate_when_ref_issue is the ONE gate-head `when` ref lint row: None for a non-gate
or non-dict head, an unknown gate kind (non-dict `wait`) or an empty seg;
"unknown_field" for a seg outside the closed committed-field set of that gate kind
(no-wait hold = common, wait without until_argv = common+waited_s, until_argv =
check); "pass_skip_answer" (advisory) only for `answer` on a gate that can pass
skip (a `when` plus on_skip "pass", which also publishes the skip record's own
fields); a valid field is None. work_outlived_answer is True for a record whose
error_class is left_live_descendants, or a review-shape node with review_work_live
or tree_descendants; a non-review node never qualifies through those two fields.
delivered_steer_ids is the set of steer.delivered line ids in the run's
events.jsonl: exactly 32 lowercase hex characters, malformed/legacy lines and
not_delivered records excluded, an absent or unreadable events file answering the
empty set.

Notice lives here, not in AGENTS.md: the docs hint-cap (test_docs_hint_cap_73c)
caps that file at 32,000 chars and any addition is born-red. Batch-17 house shape,
batch-3..17 precedent. Stdlib, serial, auto-discovered by scripts/suite.py; zero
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


TMP = tempfile.mkdtemp(prefix="wfb18-")
try:
    # ---- graph_content_sha_bytes ---------------------------------------------
    doc = {"name": "g", "nodes": [{"id": "a", "type": "agent"}, {"id": "b", "type": "gate"}]}
    compact = json.dumps(doc, separators=(",", ":")).encode("utf-8")
    spaced = json.dumps(doc, indent=2, sort_keys=True).encode("utf-8")
    check(
        "graph_content_sha_bytes: equal digest for compact and re-indented bytes (whitespace never matters)",
        W.graph_content_sha_bytes(compact) == W.graph_content_sha_bytes(spaced),
    )
    check(
        "graph_content_sha_bytes: the digest IS graph_content_sha of the parsed document (16 lowercase hex)",
        W.graph_content_sha_bytes(compact) == W.graph_content_sha(doc)
        and len(W.graph_content_sha_bytes(compact)) == 16
        and all(c in "0123456789abcdef" for c in W.graph_content_sha_bytes(compact)),
    )
    check(
        "graph_content_sha_bytes: one changed node field changes the digest",
        W.graph_content_sha_bytes(compact) != W.graph_content_sha_bytes(
            json.dumps({**doc, "name": "h"}).encode("utf-8")),
    )
    check(
        "graph_content_sha_bytes: non-bytes input (str or dict) is None",
        W.graph_content_sha_bytes("{}") is None and W.graph_content_sha_bytes(doc) is None,
    )
    check(
        "graph_content_sha_bytes: invalid JSON and non-UTF8 bytes are None",
        W.graph_content_sha_bytes(b"{not json") is None
        and W.graph_content_sha_bytes(b"\xff\xfe") is None,
    )
    check(
        "graph_content_sha_bytes: valid JSON that is not a dict document is None",
        W.graph_content_sha_bytes(b"[1, 2]") is None
        and W.graph_content_sha_bytes(b'"text"') is None,
    )

    # ---- retry_window_generation --------------------------------------------
    rd = os.path.join(TMP, "run-gen")
    os.makedirs(rd)
    gen_file = os.path.join(rd, W.RETRY_WINDOW_GEN if hasattr(W, "RETRY_WINDOW_GEN") else "retry-window.gen")
    check(
        "retry_window_generation: a missing generation file reads 0",
        W.retry_window_generation(rd) == 0,
    )

    def gen(text):
        with open(gen_file, "w", encoding="utf-8") as f:
            f.write(text)
        return W.retry_window_generation(rd)

    check(
        "retry_window_generation: a non-negative int is the generation (3 and 0)",
        gen("3") == 3 and gen("0") == 0,
    )
    check(
        "retry_window_generation: a negative generation reads 0",
        gen("-1") == 0,
    )
    check(
        "retry_window_generation: a float, a JSON string, a bool and an object all read 0",
        gen("2.0") == 0 and gen('"3"') == 0 and gen("true") == 0 and gen('{"gen": 4}') == 0,
    )
    check(
        "retry_window_generation: malformed JSON reads 0 (never raises)",
        gen("{") == 0,
    )
    other = os.path.join(TMP, "run-gen-other")
    os.makedirs(other)
    with open(os.path.join(other, "other.gen"), "w", encoding="utf-8") as f:
        f.write("9")
    check(
        "retry_window_generation: only <run>/retry-window.gen is read (a value under another name is invisible)",
        os.path.basename(gen_file) == "retry-window.gen"
        and W.retry_window_generation(other) == 0
        and gen("9") == 9,
    )

    # ---- gate_when_ref_issue ------------------------------------------------
    hold_gate = {"id": "g", "type": "gate"}
    timer_gate = {"id": "g", "type": "gate", "wait": {"seconds": 30}}
    check_gate = {"id": "g", "type": "gate", "wait": {"until_argv": ["true"]}}
    skip_gate = {"id": "g", "type": "gate", "when": "out.up.answer == true", "on_skip": "pass"}
    check(
        "gate_when_ref_issue: a non-gate or non-dict head is None (the lint owns gates only)",
        W.gate_when_ref_issue("out.g.answer", "g", {"type": "agent"}, "answer") is None
        and W.gate_when_ref_issue("out.g.answer", "g", None, "answer") is None,
    )
    check(
        "gate_when_ref_issue: a valid field of the gate kind is None (hold: answer; timer: waited_s; check: attempt)",
        W.gate_when_ref_issue("out.g.answer", "g", hold_gate, "answer") is None
        and W.gate_when_ref_issue("out.g.waited_s", "g", timer_gate, "waited_s") is None
        and W.gate_when_ref_issue("out.g.attempt", "g", check_gate, "attempt") is None,
    )
    bad = W.gate_when_ref_issue("out.g.action", "g", hold_gate, "action")
    check(
        "gate_when_ref_issue: a seg outside the closed field set is the unknown_field refusal",
        isinstance(bad, tuple) and bad[0] == "unknown_field"
        and "out.g.action" in bad[1] and "is a gate" in bad[1],
    )
    check(
        "gate_when_ref_issue: the field set is per KIND — check-only fields are unknown on a timer, waited_s is unknown on a hold",
        W.gate_when_ref_issue("out.g.attempt", "g", timer_gate, "attempt")[0] == "unknown_field"
        and W.gate_when_ref_issue("out.g.waited_s", "g", hold_gate, "waited_s")[0] == "unknown_field",
    )
    check(
        "gate_when_ref_issue: a when+on_skip=pass gate publishes the skip record's fields (gate/when) as valid",
        W.gate_when_ref_issue("out.g.gate", "g", skip_gate, "gate") is None
        and W.gate_when_ref_issue("out.g.when", "g", skip_gate, "when") is None,
    )
    adv = W.gate_when_ref_issue("out.g.answer", "g", skip_gate, "answer")
    check(
        "gate_when_ref_issue: answer on a pass-skip gate is the pass_skip_answer advisory (conditional absence)",
        isinstance(adv, tuple) and adv[0] == "pass_skip_answer" and "on_skip=pass" in adv[1]
        and adv[0] != "unknown_field",
    )
    check(
        "gate_when_ref_issue: a when WITHOUT on_skip=pass keeps the plain release face (answer is valid, no advisory)",
        W.gate_when_ref_issue("out.g.answer", "g", {**hold_gate, "when": "out.up.answer == true"}, "answer") is None
        and W.gate_when_ref_issue(
            "out.g.gate", "g", {**hold_gate, "when": "out.up.answer == true"}, "gate")[0] == "unknown_field",
    )
    check(
        "gate_when_ref_issue: an unknown gate kind (malformed non-dict wait) and an empty seg are None (never guesses)",
        W.gate_when_ref_issue("out.g.answer", "g", {"type": "gate", "wait": "bad"}, "answer") is None
        and W.gate_when_ref_issue("out.g.answer", "g", hold_gate, "") is None,
    )

    # ---- work_outlived_answer -----------------------------------------------
    check(
        "work_outlived_answer: error_class left_live_descendants is True on any node shape",
        W.work_outlived_answer({"shape": "worker"}, {"error_class": "left_live_descendants"}) is True
        and W.work_outlived_answer({}, {"error_class": "left_live_descendants"}) is True,
    )
    check(
        "work_outlived_answer: a review-shape node with review_work_live OR tree_descendants is True",
        W.work_outlived_answer({"shape": "review"}, {"review_work_live": True}) is True
        and W.work_outlived_answer({"shape": "review"}, {"tree_descendants": ["c1"]}) is True,
    )
    check(
        "work_outlived_answer: a review node whose work drained keeps its death class (False)",
        W.work_outlived_answer({"shape": "review"}, {"error_class": "cap_exhausted"}) is False
        and W.work_outlived_answer({"shape": "review"}, {}) is False,
    )
    check(
        "work_outlived_answer: the work fields only count for review shape — a worker/timer node stays False",
        W.work_outlived_answer({"shape": "worker"}, {"review_work_live": True, "tree_descendants": ["c1"]}) is False
        and W.work_outlived_answer({"shape": "timer"}, {"tree_descendants": ["c1"]}) is False,
    )
    check(
        "work_outlived_answer: any other error class on a plain node is False",
        W.work_outlived_answer({"shape": "worker"}, {"error_class": "timeout"}) is False
        and W.work_outlived_answer({}, {}) is False,
    )

    # ---- delivered_steer_ids ------------------------------------------------
    lid_a, lid_b, lid_d = "a" * 32, "b" * 32, "d" * 32
    sr = os.path.join(TMP, "run-steer")
    os.makedirs(sr)
    events = [
        json.dumps({"event": "steer.delivered", "steer_line_id": lid_a, "ts": 1}),
        json.dumps({"event": "steer.not_delivered", "steer_line_id": lid_b, "ts": 2}),
        json.dumps({"event": "steer.delivered", "steer_line_id": "A" * 32, "ts": 3}),
        json.dumps({"event": "steer.delivered", "steer_line_id": "c" * 31, "ts": 4}),
        json.dumps({"event": "steer.delivered", "ts": 5}),
        json.dumps({"event": "node.done", "node": "n"}),
        "{not json",
        json.dumps({"event": "steer.delivered", "steer_line_id": lid_d, "ts": 6}),
    ]
    with open(os.path.join(sr, "events.jsonl"), "w", encoding="utf-8") as f:
        f.write("\n".join(events) + "\n")
    got = W.delivered_steer_ids(sr)
    check(
        "delivered_steer_ids: answers a SET of the delivered line ids only (not_delivered excluded)",
        isinstance(got, set) and got == {lid_a, lid_d},
    )
    check(
        "delivered_steer_ids: a not_delivered id never enters the delivered set",
        lid_b not in got,
    )
    check(
        "delivered_steer_ids: malformed ids (uppercase, 31 chars, absent) and non-steer lines are skipped",
        ("A" * 32) not in got and ("c" * 31) not in got and None not in got,
    )
    check(
        "delivered_steer_ids: an absent run dir or an unreadable events path answers the empty set",
        W.delivered_steer_ids(os.path.join(TMP, "nope")) == set()
        and W.delivered_steer_ids(os.path.join(sr, "events.jsonl")) == set(),
    )
    empty_run = os.path.join(TMP, "run-empty")
    os.makedirs(empty_run)
    open(os.path.join(empty_run, "events.jsonl"), "w").close()
    check(
        "delivered_steer_ids: an empty events file answers the empty set",
        W.delivered_steer_ids(empty_run) == set(),
    )
finally:
    shutil.rmtree(TMP, ignore_errors=True)

print("OK: %d failure(s)" % fails)
sys.exit(1 if fails else 0)
