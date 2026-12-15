#!/usr/bin/env python3
"""w1-10 + w1-19 — the door's typo lints reach gate output fields and after refs.

w1-10 (major): a `when` reading `out.<gate>.<field>` with a field the gate can
never commit sailed validate GREEN — the class-(1) advisory only consulted the
head's SCHEMA and a gate has none (wfcommon undeclared_seg read the absent
properties as clean). The fix: a gate head lints against the runner's CLOSED
committed-answer field set (human / timer / check kinds — gate_committed_fields),
emitting the same {node, field: "when", msg} advisory row, phrased as provably
DEAD (the ref resolves to None) rather than the agent-shaped "unless the child
emits it anyway". Statically-unknown kind (malformed non-dict `wait`) stays
silent — the error channel owns that defect and free-form gates keep their
semantics. Advisory only: never fatal, runtime semantics untouched.

w1-19 (minor): an unknown `after` id — the most common authoring typo — returned
no fix candidates and example:null, breaking the door's own
example-and-did-you-mean policy (RULE_EXAMPLES / unknown_graph_key_msg
precedent). The fix: difflib.get_close_matches(a, sorted(idset), n=2,
cutoff=0.6) appended as "; nearest node id(s): [...] — possible typo", plus the
banked accepting fragment RULE_EXAMPLES["unknown_after_ref"]. No near-miss keeps
the legacy message byte-identical; non-string refs never reach difflib.

Negative controls (valid cases must stay quiet): the shipped examples
approve-publish.json and release/gated-publish.workflow.json reference
out.approve.answer and earn ZERO when rows; their out.approve.verdict mutation
earns exactly the two arm-gate rows while STILL validating ok (advisory, not
refusal).

Run (suite-style):  python3 tests/test_door_typo_lints_w1_10_w1_19.py
"""
import copy
import importlib.util
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
for _k, _sub in (("HERMES_HOME", "home"), ("WF_RUNS_ROOT", "home/workflows")):
    os.environ[_k] = str(HERE / _sub) if _k == "HERMES_HOME" else str(HERE / "home" / "workflows")
os.makedirs(HERE / "home" / "workflows", exist_ok=True)
sys.path.insert(0, str(ROOT))

import wfcommon as W  # noqa: E402

_spec = importlib.util.spec_from_file_location("door_typo_lints", ROOT / "__init__.py")
door = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(door)

FAILS = []
N = 0

def check(name, cond, detail=""):
    global N
    N += 1
    if not cond:
        FAILS.append(f"FAIL {name} {detail}")
        print(f"FAIL {name} {detail}")
    else:
        print(f"ok   {name}")


def when_rows(nodes):
    return [r for r in W.validate_graph_warnings(nodes)
            if isinstance(r, dict) and r.get("field") == "when"]


SOLO = {"id": "solo", "type": "agent", "goal": "say hi"}
GATE = {"id": "approve", "type": "gate", "after": ["solo"], "question": "ship?"}

# ---------- w1-10: gate-head `when` lints against the closed committed set ----

rows = when_rows([dict(SOLO), dict(GATE),
                  {"id": "go", "type": "agent", "after": ["approve"], "goal": "x",
                   "when": "out.approve.verdict == 'yes'"}])
check("w1-10: a typo'd gate field (out.approve.verdict) earns exactly one when row",
      len(rows) == 1 and rows[0]["node"] == "go" and set(rows[0]) == {"node", "field", "msg"},
      json.dumps(rows))
check("w1-10: the row names the gate, the segment, the closed set, and says dead",
      len(rows) == 1 and "'approve'" in rows[0]["msg"] and "'verdict'" in rows[0]["msg"]
      and "gate" in rows[0]["msg"] and "closed" in rows[0]["msg"]
      and "this branch is dead" in rows[0]["msg"], json.dumps(rows))

VALID_SEGS = ["answer", "answer_detail", "answer_raw", "at", "_def",
              "fp_rule_version", "_machine", "owner_routing"]
rows = when_rows([dict(SOLO), dict(GATE),
                  {"id": "go", "type": "agent", "after": ["approve"], "goal": "x",
                   "when": " and ".join(f"out.approve.{s} != 'zz'" for s in VALID_SEGS)}])
check("w1-10/w2-05 (negative control): gate answer/meta/split segments stay silent",
      rows == [], json.dumps(rows))

# w2-06: the closed gate field set is enforced at SUBMIT, so an unknown gate
# field cannot reach runtime and silently prune its branch. Runtime re-validation
# (admission=False) keeps accepting persisted historical graphs (R10).
_TYPO_GATE = [dict(SOLO), dict(GATE),
              {"id": "go", "type": "agent", "after": ["approve"], "goal": "x",
               "when": "out.approve.verdict == 'yes'"}]
sub_errs = W.validate_graph_errors(_TYPO_GATE, admission=True)
check("w2-06: an unknown gate when-ref is a typed submit refusal, not a dead branch",
      any(e["node"] == "go" and e["field"] == "when" and "'verdict'" in e["msg"]
          and "closed" in e["msg"] for e in sub_errs), json.dumps(sub_errs))
check("w2-06 (compat): runtime re-validation still accepts a persisted shape (admission=False)",
      W.validate_graph_errors(_TYPO_GATE) == [], json.dumps(W.validate_graph_errors(_TYPO_GATE)))

TIMER = {"id": "t", "type": "gate", "after": ["solo"], "wait": {"wait_s": 60}}
rows = when_rows([dict(SOLO), dict(TIMER),
                  {"id": "go", "type": "agent", "after": ["t"], "goal": "x",
                   "when": "out.t.waited_s > 0 and out.t.answer == 'timer'"}])
check("w1-10 (negative control): timer-gate waited_s/answer stay silent",
      rows == [], json.dumps(rows))
rows = when_rows([dict(SOLO), dict(TIMER),
                  {"id": "go", "type": "agent", "after": ["t"], "goal": "x",
                   "when": "out.t.attempt == 1"}])
check("w1-10: timer-gate attempt (check-only field) warns — kind set is per-kind",
      len(rows) == 1 and "'attempt'" in rows[0]["msg"], json.dumps(rows))

CHECK = {"id": "c", "type": "gate", "after": ["solo"],
         "wait": {"until_argv": [sys.executable, "-c", "pass"]}}
rows = when_rows([dict(SOLO), dict(CHECK),
                  {"id": "go", "type": "agent", "after": ["c"], "goal": "x",
                   "when": "out.c.attempt >= 1 and out.c.last_exit == 0"}])
check("w1-10 (negative control): check-gate attempt/last_exit stay silent",
      rows == [], json.dumps(rows))

BROKEN = {"id": "b", "type": "gate", "after": ["solo"], "wait": "not-an-object"}
rows = when_rows([dict(SOLO), dict(BROKEN),
                  {"id": "go", "type": "agent", "after": ["b"], "goal": "x",
                   "when": "out.b.whatever == 1"}])
check("w1-10: statically-unknown kind (malformed wait) stays silent — advisory never guesses",
      rows == [], json.dumps(rows))
err_rows = [e for e in W.validate_graph_errors([dict(SOLO), dict(BROKEN),
            {"id": "go", "type": "agent", "after": ["b"], "goal": "x"}])
            if e.get("node") == "b"]
check("w1-10: the malformed wait IS named by the error channel (ownership, not silence)",
      len(err_rows) >= 1, json.dumps(err_rows))

# ---------- w1-10: shipped examples are negative controls; the mutation warns
for rel in ("examples/basics/approve-publish.json",
            "examples/release/gated-publish.workflow.json"):
    g = json.loads((ROOT / rel).read_text())
    rows = when_rows(g)
    check(f"negative control: {rel} (out.approve.answer) earns zero when rows",
          rows == [], json.dumps(rows))

mut = json.loads(json.dumps(json.loads(
    (ROOT / "examples/basics/approve-publish.json").read_text()))
    .replace("out.approve.answer", "out.approve.verdict"))
rows = when_rows(mut)
check("w1-10: the answer->verdict typo earns one row per referencing gate",
      sorted(r["node"] for r in rows) == ["publish_gate", "rewrite_gate"]
      and all("'verdict'" in r["msg"] for r in rows), json.dumps(rows))
mut_err = door._validation_error(mut)
check("w2-06: the typo'd gate when-ref is refused at submit (unknown when-ref never silently prunes)",
      isinstance(mut_err, dict)
      and sorted(r.get("node") for r in mut_err.get("errors", [])
                 if r.get("field") == "when") == ["publish_gate", "rewrite_gate"]
      and all("'verdict'" in r.get("msg", "") for r in mut_err.get("errors", [])
              if r.get("field") == "when"),
      json.dumps(mut_err or "")[:500])

with tempfile.TemporaryDirectory(prefix="w110-cli-") as home:
    env = dict(os.environ, HERMES_HOME=home, WF_RUNS_ROOT=str(Path(home) / "wf"))
    gp = Path(home) / "mut.workflow.json"
    gp.write_text(json.dumps(mut))
    r = subprocess.run([sys.executable, str(ROOT / "wf.py"), "validate", "--json", str(gp)],
                       capture_output=True, text=True, env=env, timeout=120)
    try:
        out = json.loads(r.stdout)
    except Exception:
        out = {}
    check("w2-06: wf.py validate --json refuses the gate-field typo (rc=1, ok False, when errors)",
          r.returncode == 1 and out.get("ok") is False
          and sorted(e.get("node") for e in out.get("errors", [])
                     if isinstance(e, dict) and e.get("field") == "when")
          == ["publish_gate", "rewrite_gate"], f"rc={r.returncode} out={r.stdout[:400]}")

# ---------- w1-19: after-ref near-miss candidates + banked example ------------

BASE = [dict(SOLO), {"id": "lanes", "type": "agent", "goal": "work"},
        {"id": "judge", "type": "agent", "after": ["lanes"], "goal": "judge"}]

def after_rows(ref):
    errs = W.validate_graph_errors(BASE + [
        {"id": "go", "type": "agent", "after": [ref], "goal": "go"}])
    return [e for e in errs if e.get("field") == "after"]

rows = after_rows("juge")
check("w1-19: a near-miss after ref names the difflib candidates",
      len(rows) == 1 and rows[0]["msg"].startswith("references unknown 'after': juge;")
      and "nearest node id(s)" in rows[0]["msg"] and "'judge'" in rows[0]["msg"]
      and "possible typo" in rows[0]["msg"], json.dumps(rows))
check("w1-19: the row carries the banked accepting fragment",
      len(rows) == 1 and rows[0].get("example") == W.RULE_EXAMPLES["unknown_after_ref"],
      json.dumps(rows)[:400])

rows = after_rows("zz")
check("w1-19: a no-near-miss ref keeps the legacy message byte-identical",
      len(rows) == 1 and rows[0]["msg"] == "references unknown 'after': zz",
      json.dumps(rows))
check("w1-19: even without candidates the row is no longer example:null",
      len(rows) == 1 and rows[0].get("example") == W.RULE_EXAMPLES["unknown_after_ref"],
      json.dumps(rows)[:400])

rows = after_rows(5)
check("w1-19: a non-string after ref reports without crashing difflib",
      len(rows) == 1 and rows[0]["msg"] == "references unknown 'after': 5",
      json.dumps(rows))

rows = W.validate_graph_errors([
    {"id": "build", "type": "agent", "goal": "x"},
    {"id": "built", "type": "agent", "goal": "y"},
    {"id": "go", "type": "agent", "after": ["biult"], "goal": "go"}])
rows = [e for e in rows if e.get("field") == "after"]
_cand = None
if len(rows) == 1 and "nearest node id(s): " in rows[0]["msg"]:
    import ast as _ast
    _tail = rows[0]["msg"].split("nearest node id(s): ", 1)[1].split(" — possible typo")[0]
    _cand = _ast.literal_eval(_tail)
check("w1-19: candidates are capped at n=2",
      isinstance(_cand, list) and len(_cand) == 2 and set(_cand) == {"build", "built"},
      json.dumps(rows))

frag = copy.deepcopy(W.RULE_EXAMPLES["unknown_after_ref"])
check("w1-19: the banked fragment is structured data and PASSES the door",
      isinstance(frag, (dict, list)) and door._validation_error(frag) is None,
      json.dumps(door._validation_error(frag) or ""))

after_rows("juge")[0]["example"]["nodes"].append({"id": "junk"})
check("w1-19: the table is immutable through the row (deep copy per rejection)",
      len(W.RULE_EXAMPLES["unknown_after_ref"]["nodes"]) == 2)

# ---------- regressions: the prior class-(1) surface is untouched -------------
rows = when_rows([{"id": "h", "schema": {"type": "object", "properties": {"ok": {}}}},
                  {"id": "h2", "fanout": {"items": [1], "quorum": 1}},
                  {"id": "h3"},
                  {"id": "w1", "type": "gate", "when": "out.h.nope == 1"},
                  {"id": "w2", "type": "gate", "when": "out.h2.nope == 1"},
                  {"id": "w3", "type": "gate", "when": "out.h3.nope == 1"}])
check("regression (batch6 shape): schema'd/agent/fan-out/no-schema heads keep the old surface",
      [(r["node"], r["field"]) for r in rows] == [("w1", "when")]
      and "'nope'" in rows[0]["msg"], json.dumps(rows))

rows = when_rows([dict(SOLO), dict(GATE),
                  {"id": "go", "type": "agent", "after": ["approve"], "goal": "x",
                   "when": "out.approve == 'yes'"}])
check("regression: a bare out.<gate> token (no field segment) is not linted",
      rows == [], json.dumps(rows))

print(f"{'FAILED' if FAILS else 'OK'}: {len(FAILS)} failure(s) across {N} checks")
sys.exit(1 if FAILS else 0)
