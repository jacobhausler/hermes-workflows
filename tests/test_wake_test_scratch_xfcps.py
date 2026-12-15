#!/usr/bin/env python3
"""est-xfcps (BUGHUNT-v203(a)9): the ephemeral test-run marker.

The failure mode this pins (the wp-w301 finding): a test suite launches
short-lived child graphs in tempdirs; their run.done notices POST into the
triggering session and each one costs a lane turn to attribute a message
whose named run dir tempfile teardown already destroyed — unsatisfiable by
design. The fix is a declared-throwaway marker: WF_TEST_SCRATCH=1 in the
launch env makes the door COMMIT the fact to run.json (`ephemeral_test`),
and the wake seam suppresses EVERY owner notice of a marked run with reason
`test_scratch` (lifecycle included — the whole wake class is tax for a run
that will not outlive its fixture). WF_TEST_SUITE is optional attribution
riding the wake probe row, never owner prose (AUTHORITY LAW r5 holds: the
template table stays the only author of owner text).

Law pinned here (in-process notify over crafted run dirs; the sink counts
POSTs, the same harness shape as the WF-GRAFT-1 matrix it extends):
  * committed stamp -> run.done POSTs nothing, records exactly ONE row typed
    `suppressed:"test_scratch"` with `delivered:false` and the suite name in
    the `suite` field;
  * RECORDED ONCE, NEVER RETRIED: re-driving the same instance adds zero rows
    and zero POSTs;
  * env marker alone (no stamp — a door predating the key, a crafted dir)
    grounds the same suppression, attribution from WF_TEST_SUITE;
  * the marker covers the WHOLE wake class: run.failed and a gate.held of a
    marked run suppress too (unlike [SILENT], which is only the run-result
    seam — a scratch run owes the owner no notice at all);
  * fail-open: unmarked -> ORDINARY routing (the run.done POSTs and the row
    records delivered:true); only the exact value "1" marks — "0", "true"
    and garbage are unmarked (the loud direction);
  * the door commits the stamp: launch with the marker -> run.json carries
    `ephemeral_test` {"suite": named-or-null}; launch without -> the key is
    ABSENT (an unmarked run's run.json keeps the golden key set);
  * MUTATION PROOF: neuter the marker read and the matrix goes red — the
    suppression depends on the fact, not on ambient luck.

RED at base 5f5645b0: no `test_scratch` reason exists, so every suppressed
row, zero-POST-on-marked, and door-stamp assertion below fails (ordinary-
routing and unmarked-key assertions hold at base — they are the no-drift
legs).
"""
import importlib.util
import json
import os
import shutil
import sys
import tempfile
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(ROOT))
import wfcommon                      # noqa: E402  (efp stamps, crafted like the door's)
import wf                            # noqa: E402

checks = 0
failures = 0


def check(label, cond, detail=""):
    global checks, failures
    checks += 1
    if cond:
        print(f"PASS {label}")
    else:
        failures += 1
        print(f"FAIL {label}: {detail}")


tmp = Path(tempfile.mkdtemp(prefix="wf-xfcps-"))
# est-sy342.118 item 2 (v2.7.0 release review): hermetic to the CALLER. This file
# launches through the real door (door_launch patches only its run root); a
# workflow child's shell carries HERMES_SESSION_ID naming a wf: session whose run
# lives in ANOTHER runs root, and the depth gate fails CLOSED on that proven-but-
# unreadable parent (caller-run-record-unreadable on every act_run). Scrub the
# caller's nesting identity — the suite strips HERMES_SESSION_* per case; a test
# launch is a FRESH top-level family, never a continuation of the shell.
import wf_caller_scrub as _caller_scrub  # noqa: E402  # caller-scrub: est-sy342.133 FU-5 shared helper
_caller_scrub.scrub_caller_identity()
OWNER = {"session_id": "xfcps-session", "ui_session_id": "xfcps-ui",
         "platform": "api_server"}

# ---------- the sink: one POST = one owner turn ----------
posts = []


class _Sink(BaseHTTPRequestHandler):
    def do_POST(self):
        n = int(self.headers.get("Content-Length") or 0)
        posts.append((self.path, self.rfile.read(n)))
        self.send_response(200)
        self.end_headers()
        self.wfile.write(b"{}")

    def log_message(self, *args, **kwargs):
        pass


_srv = ThreadingHTTPServer(("127.0.0.1", 0), _Sink)
threading.Thread(target=_srv.serve_forever, daemon=True).start()
SINK_PORT = _srv.server_address[1]

for _k in ("WF_RUNS_ROOT", "API_SERVER_KEY", "API_SERVER_HOST", "API_SERVER_PORT",
           "WF_TEST_SCRATCH", "WF_TEST_SUITE"):
    os.environ.pop(_k, None)
os.environ["WF_WAKE_SINK_PORT"] = str(SINK_PORT)


# ---------- the operator mirror: absent at this base (the outbound bridge is a
# newer-mainline seam); a suppression never touches the mirror law where it does
# exist, and the ops doc keeps that sentence honest.

def mk_run(run_id, graph, records, meta_extra=None):
    """A run dir with a crafted graph + committed node records under the door's
    own efp law (records: {node_id: {status, output}}), and optional extra
    run.json meta (meta_extra) — e.g. the door's ephemeral_test stamp."""
    r = tmp / run_id
    (r / "nodes").mkdir(parents=True)
    (r / "gates").mkdir()
    (r / "graph.json").write_text(json.dumps(graph))
    meta = {"hermes_bin": "fake", "concurrency": 1, "node_timeout": 60, "owner": OWNER}
    meta.update(meta_extra or {})
    (r / "run.json").write_text(json.dumps(meta))
    nodes = graph.get("nodes") or []
    byid = {n["id"]: n for n in nodes}
    for nid, rec in records.items():
        rec = dict(rec)
        stamp = wfcommon.efp(byid, byid[nid])
        rec["efp"] = stamp
        rec["fp_rule_version"] = wfcommon.FP_RULE_VERSION
        (r / "nodes" / f"{nid}.json").write_text(json.dumps(rec))
    return r


def wake(r, event, key=None, graph=None, node=None):
    """One notify() attempt -> (wake.jsonl rows, POSTs made by this attempt)."""
    before = len(posts)
    wf.notify(r, event, key=key, graph=graph, node=node)
    p = r / "wake.jsonl"
    try:
        rows = [json.loads(l) for l in p.read_text().splitlines() if l.strip()]
    except FileNotFoundError:
        rows = []
    return rows, len(posts) - before


def agent(nid, **extra):
    return dict({"id": nid, "type": "agent", "goal": "do it"}, **extra)


def gate(nid, **extra):
    return dict({"id": nid, "type": "gate", "question": "ship?"}, **extra)


STAMP = {"ephemeral_test": {"suite": "tests/test_params_contract_bwv0h.py"}}
G1 = {"name": "scratch-done", "nodes": [agent("work")]}
R1 = {"work": {"status": "done", "output": "report"}}

# ---------- T1: committed stamp suppresses run.done: one row, zero POSTs -------
with patch.dict(os.environ, {}, clear=False):
    os.environ.pop("WF_TEST_SCRATCH", None)
    os.environ.pop("WF_TEST_SUITE", None)
    r1 = mk_run("xfcps-stamped", G1, R1, meta_extra=STAMP)
    rows, n = wake(r1, "run.done")
    check("T1 zero POSTs for a stamped run", n == 0, f"{n} POSTs")
    check("T1 one row recorded", len(rows) == 1, rows)
    check("T1 row typed suppressed=test_scratch",
          rows and rows[0].get("suppressed") == "test_scratch", str(rows))
    check("T1 row names the emitting suite (ledger attribution)",
          rows and rows[0].get("suite") == STAMP["ephemeral_test"]["suite"], str(rows))
    check("T1 row is delivered:false (never a delivery claim)",
          rows and rows[0].get("delivered") is False, str(rows))
    check("T1 row carries the runner-authored text (legible, not a hole)",
          rows and "runner-authored/v1" in rows[0].get("text", ""), str(rows))
    rows2, n2 = wake(r1, "run.done")
    check("T2 re-drive adds no row and no POST",
          len(rows2) == 1 and n2 == 0, f"{len(rows2)} rows / {n2} POSTs")

# ---------- T3: env marker alone grounds the suppression (crafted / old-door) --
r3 = mk_run("xfcps-envonly", G1, R1)
with patch.dict(os.environ, {"WF_TEST_SCRATCH": "1",
                             "WF_TEST_SUITE": "tests/test_wake_test_scratch_xfcps.py"}):
    rows, n = wake(r3, "run.done")
check("T3 env marker suppresses without a stamp",
      n == 0 and rows and rows[0].get("suppressed") == "test_scratch", str(rows))
check("T3 attribution comes from WF_TEST_SUITE",
      rows and rows[0].get("suite") == "tests/test_wake_test_scratch_xfcps.py", str(rows))

# ---------- T4: the whole owner wake class is covered: lifecycle included -----
with patch.dict(os.environ, {"WF_TEST_SCRATCH": "1"}):
    rows, n = wake(r3, "run.failed", key="crash:g1")
    check("T4 run.failed of a marked run suppresses too",
          n == 0 and any(r_.get("suppressed") == "test_scratch"
                         and r_.get("event") == "run.failed" for r_ in rows), str(rows))
    G5 = {"name": "scratch-gate", "nodes": [agent("work"), gate("hold")]}
    r5 = mk_run("xfcps-gate", G5, {"work": {"status": "done", "output": "done it"}})
    rows, n = wake(r5, "gate.held", key="hold:def1", node="hold", graph=G5)
    check("T4 gate.held of a marked run suppresses too",
          n == 0 and any(r_.get("suppressed") == "test_scratch"
                         and r_.get("event") == "gate.held" for r_ in rows), str(rows))

# ---------- T5: fail-open — unmarked keeps ORDINARY routing; bad values loud ---
r6 = mk_run("xfcps-loud", G1, R1)
with patch.dict(os.environ, {"WF_TEST_SCRATCH": "0"}):
    rows, n = wake(r6, "run.done")
check("T5 unmarked run.done ORDINARILY routes (POST + delivered:true)",
      n == 1 and rows and rows[0].get("delivered") is True
      and not rows[0].get("suppressed"), f"{n} POSTs / {rows}")
for bad in ("0", "true", "yes", "on", " "):
    r7 = mk_run(f"xfcps-unmarked-{bad.strip() or 'blank'}", G1, R1)
    with patch.dict(os.environ, {"WF_TEST_SCRATCH": bad}):
        rows, n = wake(r7, "run.done")
    check(f"T5 marker value {bad!r} does NOT mark (only '1' does)",
          n == 1 and not any(r_.get("suppressed") for r_ in rows), f"{n} POSTs / {rows}")

# ---------- T6: the stamp is grounded in a fact — neuter it and the matrix reds -
_orig = wf._wake_test_scratch
wf._wake_test_scratch = lambda run: None
try:
    rows, n = wake(mk_run("xfcps-mutant", G1, dict(R1), meta_extra=STAMP), "run.done")
    check("T6 MUTATION PROOF: with the marker read neutered the stamped run wakes",
          n == 1, f"{n} POSTs — suppression not pinned to the marker")
finally:
    wf._wake_test_scratch = _orig

# ---------- T7: the door commits the stamp (presence AND absence legs) --------
spec = importlib.util.spec_from_file_location("hwbw_door_xfcps", str(ROOT / "__init__.py"))
door = importlib.util.module_from_spec(spec)
spec.loader.exec_module(door)
import wf_test_isolation as _iso                      # noqa: E402


class Owner:
    def __init__(self):
        self.settings = {}

    def get_config(self, key, default=None):
        return self.settings.get(key, default)


def door_launch(run_env):
    """One act_run launch under a controlled env; returns the committed run.json
    meta. The runner spawn is patched — this leg proves the DOOR's stamp, and
    the wake legs above already prove the runner's reading of it."""
    root = tmp / f"door-{abs(hash(json.dumps(run_env, sort_keys=True)))}"
    with patch.dict(os.environ, {"WF_RUNS_ROOT": str(root / "runs")}, clear=False):
        (root / "runs" / "library").mkdir(parents=True, exist_ok=True)
        _iso.install(door)  # #71 r5: strict pin lives inside the launch env pin
        with patch.object(door, "_CTX", Owner()), \
             patch.object(door, "_spawn_runner", lambda *a, **k: None), \
             patch.dict(os.environ, run_env):
            result = door.act_run({"graph": {"name": "xfcps-door",
                                             "nodes": [{"id": "a", "type": "echo",
                                                        "output": 1}]}})
            assert "run_id" in result, result
            meta = json.loads((root / "runs" / result["run_id"] / "run.json").read_text())
    return meta


meta_marked = door_launch({"WF_TEST_SCRATCH": "1", "WF_TEST_SUITE": "tests/xfcps-door"})
check("T7 marked launch commits ephemeral_test with the suite name",
      meta_marked.get("ephemeral_test") == {"suite": "tests/xfcps-door"},
      json.dumps(meta_marked))
meta_plain = door_launch({"WF_TEST_SCRATCH": ""})
check("T7 unmarked launch: NO ephemeral_test key (golden key set intact)",
      "ephemeral_test" not in meta_plain, json.dumps(meta_plain))

shutil.rmtree(tmp, ignore_errors=True)
print(f"\n{checks} checks, {failures} failures")
sys.exit(1 if failures else 0)
