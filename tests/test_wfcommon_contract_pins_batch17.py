"""est-bbb8x sweep-c: batch-17 direct contract pins for five zero-ref wfcommon
helpers: `wfcommon.command_approval_descriptor`, `wfcommon.command_approval_hash`,
`wfcommon.exec_env_missing_names`, `wfcommon.approval_row_matches` and
`wfcommon.steer_line_is_addressed`.

Measured ZERO direct test references in the 274-public-function census of
wfcommon.py vs tests/ (25 zero-ref at dbd57140, after batch-16 pinned
inbox_line + retry_window_entry + stamp_error_examples + park_mirror_ended +
workflow_session_identity).

Pins: command_approval_descriptor is the exact command identity a person
approves — the five-key shape, str-coerced kind and argv items, cwd or "",
env names deduped+sorted (order-insensitive, set semantics), and the
stdin_sha256 digest (empty string when stdin is empty); no node id, no graph
name, no env VALUES. command_approval_hash is the deterministic sha256 over
{"v": 1, **desc} serialized with sort_keys + compact separators + ensure_ascii
False — key insertion order never changes the digest. exec_env_missing_names
reports declared `env` names that are neither in EXEC_ENV_FIXED nor present in
base_env (sorted unique; non-str entries skipped; non-dict node = []).
approval_row_matches is True only for a dict row whose decision is "approved"
and whose argv (order included), cwd, env (sorted) and stdin_sha256 all equal
the descriptor. steer_line_is_addressed is True exactly for a dict row carrying
a non-None spawn_title, or run_id together with the attempt key (attempt 0
counts); a plain queued row and every non-dict are False.

Notice lives here, not in AGENTS.md: the docs hint-cap (test_docs_hint_cap_73c)
caps that file at 32,000 chars and any addition is born-red. Batch-16 house
shape, batch-3..16 precedent. Stdlib, serial, auto-discovered by
scripts/suite.py; zero production lines touched.
"""
import hashlib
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


# ---- command_approval_descriptor ------------------------------------------
d = W.command_approval_descriptor("exec", ["echo", "hi"], cwd="sub", env_names=["B", "A"], stdin="hi")
check(
    "command_approval_descriptor: the exact five-key shape, kind/argv str-coerced, cwd kept",
    d == {"kind": "exec", "argv": ["echo", "hi"], "cwd": "sub", "env": ["A", "B"],
          "stdin_sha256": hashlib.sha256(b"hi").hexdigest()},
)
check(
    "command_approval_descriptor: env names are deduped and sorted (set semantics, order-insensitive)",
    W.command_approval_descriptor("exec", ["x"], env_names=["B", "A", "B", "A"])["env"] == ["A", "B"],
)
check(
    "command_approval_descriptor: empty stdin yields an EMPTY stdin_sha256 (never the sha of '')",
    W.command_approval_descriptor("exec", ["x"])["stdin_sha256"] == ""
    and W.command_approval_descriptor("exec", ["x"], stdin="")["stdin_sha256"] == "",
)
check(
    "command_approval_descriptor: None argv -> [], cwd None -> '', argv items str-coerced",
    W.command_approval_descriptor("exec", None)["argv"] == []
    and W.command_approval_descriptor("exec", ["x"], cwd=None)["cwd"] == ""
    and W.command_approval_descriptor("exec", [1, 2])["argv"] == ["1", "2"],
)
check(
    "command_approval_descriptor: identical commands share ONE descriptor (no node id / graph name / env values)",
    W.command_approval_descriptor("exec", ["echo", "hi"], cwd="", env_names=["B", "A"])
    == W.command_approval_descriptor("exec", ["echo", "hi"], cwd="", env_names=["A", "B", "A"]),
)

# ---- command_approval_hash -------------------------------------------------
h = W.command_approval_hash({"kind": "exec", "argv": ["echo", "hi"], "cwd": "",
                             "env": ["A", "B"], "stdin_sha256": ""})
check(
    "command_approval_hash: sha256 of {\"v\":1,...} with sorted keys + compact separators (literal digest)",
    h == "e2db9e20ed07aa40baef8ec11d8629dcac1c824320aa1af3cf3adde73716483d",
)
check(
    "command_approval_hash: key insertion order never changes the digest",
    h == W.command_approval_hash({"stdin_sha256": "", "env": ["A", "B"], "cwd": "",
                                  "argv": ["echo", "hi"], "kind": "exec"}),
)
check(
    "command_approval_hash: a one-item change in argv changes the digest",
    h != W.command_approval_hash({"kind": "exec", "argv": ["echo", "HI"], "cwd": "",
                                  "env": ["A", "B"], "stdin_sha256": ""}),
)

# ---- exec_env_missing_names -------------------------------------------------
check(
    "exec_env_missing_names: declared names absent from base_env are reported sorted-unique; fixed and bare names skipped",
    W.exec_env_missing_names({"env": ["ZED", "ALPHA", "ZED", "PATH", 7]}, base_env={"ALPHA": "1"})
    == ["ZED"],
)
check(
    "exec_env_missing_names: EXEC_ENV_FIXED names are never reported even when base_env lacks them",
    W.exec_env_missing_names({"env": list(W.EXEC_ENV_FIXED)}, base_env={}) == [],
)
check(
    "exec_env_missing_names: every declared non-fixed name present in base_env -> []",
    W.exec_env_missing_names({"env": ["ALPHA", "BETA"]}, base_env={"ALPHA": "1", "BETA": "2"}) == [],
)
check(
    "exec_env_missing_names: a node with no env list, an empty list, or a non-dict node, is []",
    W.exec_env_missing_names({}, base_env={}) == []
    and W.exec_env_missing_names({"env": []}, base_env={}) == []
    and W.exec_env_missing_names(None, base_env={}) == [],
)

# ---- approval_row_matches ---------------------------------------------------
desc = {"kind": "exec", "argv": ["echo", "hi"], "cwd": "sub", "env": ["A", "B"], "stdin_sha256": ""}
row = {"node_id": "n1", "hash": "h", "argv": ["echo", "hi"], "cwd": "sub",
       "env": ["A", "B"], "stdin_sha256": "", "decision": "approved"}
check(
    "approval_row_matches: an approved row whose argv/cwd/env/stdin equal the descriptor matches",
    W.approval_row_matches(row, desc) is True,
)
check(
    "approval_row_matches: env comparison is sorted (a reordered env list still matches)",
    W.approval_row_matches({**row, "env": ["B", "A"]}, desc) is True,
)
check(
    "approval_row_matches: argv ORDER is significant — a reordered argv does not match",
    W.approval_row_matches({**row, "argv": ["hi", "echo"]}, desc) is False,
)
check(
    "approval_row_matches: any decision other than approved does not match",
    W.approval_row_matches({**row, "decision": "denied"}, desc) is False
    and W.approval_row_matches({**row, "decision": None}, desc) is False,
)
check(
    "approval_row_matches: a cwd or stdin_sha256 difference does not match",
    W.approval_row_matches({**row, "cwd": "other"}, desc) is False
    and W.approval_row_matches({**row, "stdin_sha256": "abc"}, desc) is False,
)
check(
    "approval_row_matches: a non-dict row is False; absent optional fields compare as ''/[]",
    W.approval_row_matches(None, desc) is False
    and W.approval_row_matches("row", desc) is False
    and W.approval_row_matches({"decision": "approved"}, {"argv": [], "cwd": "", "env": []}) is True,
)

# ---- steer_line_is_addressed ------------------------------------------------
check(
    "steer_line_is_addressed: a row with a non-None spawn_title is addressed (run_id not required)",
    W.steer_line_is_addressed({"spawn_title": "wf:20990101-000000-demo:n:0:tok#a1"}) is True
    and W.steer_line_is_addressed({"spawn_title": ""}) is True,
)
check(
    "steer_line_is_addressed: run_id + the attempt KEY is addressed even when attempt == 0",
    W.steer_line_is_addressed({"run_id": "r1", "attempt": 0}) is True,
)
check(
    "steer_line_is_addressed: run_id WITHOUT an attempt key, or attempt without run_id, is NOT addressed",
    W.steer_line_is_addressed({"run_id": "r1"}) is False
    and W.steer_line_is_addressed({"attempt": 1}) is False,
)
check(
    "steer_line_is_addressed: a plain queued row (no spawn_title/run_id) keeps the prompt channel = False",
    W.steer_line_is_addressed({"kind": "inbox", "text": "hi"}) is False
    and W.steer_line_is_addressed({}) is False,
)
check(
    "steer_line_is_addressed: anything that is not a dict (None, str, list) is False",
    W.steer_line_is_addressed(None) is False
    and W.steer_line_is_addressed("spawn_title") is False
    and W.steer_line_is_addressed([]) is False,
)

print("OK: %d failure(s)" % fails)
sys.exit(1 if fails else 0)
