#!/usr/bin/env python3
"""wfperf/notify lane (Task 1) — one notify() parses events.jsonl ONCE.

The durable amendment generation (rev) has TWO consumers inside a single
notify(): _wake_identity (the rN suffix of the transition discriminant) and
_wake_subject_fields (the rev field of the persisted trio row). On the base
each consumer ran its own FULL read of events.jsonl; this lane reads the
ledger once in notify() and hands the parsed value to both (the value is a
whole-file count — an amended line can sit anywhere — so no bounded tail can
prove it, and sharing one parse is the only safe cut).

Pinned here by the OBSERVABLE read count: _wake_rev invocations across a single
gate.held notice (each call == one full ledger parse). Branch == 1; the base
does 2, so this test is RED on the base by construction. The persisted row is
unchanged (byte-identical modulo timestamps — the lane differential verifies
that separately over 18 cases x 3 ledger sizes); the rev it carries is still
the true amendment generation.

Run: cd tests && python3 test_wake_single_events_read.py
"""
import json, os, shutil, sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
BUILD = HERE.parent
HOME = HERE / "home-ntfyread"
os.environ["HERMES_HOME"] = str(HOME)
os.environ["WF_RUNS_ROOT"] = str(HOME / "workflows")
os.environ["WORKFLOW_MAX_SEATS"] = "0"
sys.path.insert(0, str(BUILD))
import wf  # noqa: E402

ok = True
def check(label, cond, detail=""):
    global ok
    print(("PASS " if cond else "FAIL ") + label + ("" if cond or not detail else f"  {detail}"))
    ok = ok and bool(cond)

if HOME.exists():
    shutil.rmtree(HOME)
RUN = HOME / "workflows" / "20261208-ntfyread"
(RUN / "nodes").mkdir(parents=True)
(RUN / "gates").mkdir()
NODES = [{"id": "n1", "type": "agent", "goal": "g"},
         {"id": "g1", "type": "gate", "question": "q?", "options": ["y"]}]
(RUN / "graph.json").write_text(json.dumps({"name": "ntfyread", "nodes": NODES}))
(RUN / "run.json").write_text(json.dumps({"owner": {"session_id": "sess-ntfy"}}))
(RUN / "wake_protocol").write_text("runner-authored/v1")
# rev 1: exactly one amendment in this run's own ledger
(RUN / "events.jsonl").write_text(
    json.dumps({"event": "graph.amended", "at": "2026-12-08T00:00:00+00:00"}) + "\n")

# Count _wake_rev invocations: each call is one FULL events.jsonl parse.
calls = {"n": 0}
_real_rev = wf._wake_rev
def _counting_rev(run):
    calls["n"] += 1
    return _real_rev(run)
wf._wake_rev = _counting_rev

wf.notify(RUN, "gate.held", key="g1", graph={"nodes": NODES}, node="n1")
wf._wake_rev = _real_rev

rows = ([json.loads(l) for l in (RUN / "wake.jsonl").read_text().splitlines() if l.strip()]
        if (RUN / "wake.jsonl").exists() else [])
check("the notice reached delivery (a wake row persisted)", len(rows) >= 1, str(len(rows)))
check("one notify() parses events.jsonl exactly once (the base parses twice)",
      calls["n"] == 1, f"_wake_rev called {calls['n']}x")
if rows:
    check("the persisted row still carries the true amendment generation",
          rows[-1].get("rev") == 1, str(rows[-1].get("rev")))

print("EXIT " + ("0" if ok else "1"))
sys.exit(0 if ok else 1)
