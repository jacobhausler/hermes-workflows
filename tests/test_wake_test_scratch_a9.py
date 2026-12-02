#!/usr/bin/env python3
"""Wake-tax pin (BUGHUNT bucket a-9): WF_TEST_SCRATCH suppresses owner wakes at
the ONE emitter seam, for EVERY lifecycle class.

Failure mode pinned: a test-run child graph stamped with an owner (the door
stamps the live triggering session) spawns a runner that inherits the host's
wake endpoint. When the run reaches a terminal transition the runner POSTs a
live wake to the REAL gateway — and the session wakes for a run whose directory
the test's tempfile teardown has already destroyed: a phantom run_id, an
unreachable run_dir pointer, one wasted owner turn per scratch run. Nothing
in the pre-fix emitter could opt out: wake tiers are graph-authored and never
govern run-terminal wakes, and the [SILENT] marker needs a declared verdict.

Law pinned here: with WF_TEST_SCRATCH engaged in the runner process env
(value in {1,true,yes,on}, case-insensitive, read FRESH at every emit like the
other WF knobs), notify() suppresses EVERY lifecycle wake — run.done,
run.failed, run.partial, gate.held, node.action_required, fanout.stragglers —
exactly as the WF-GRAFT-1 suppressions behave: zero POSTs, exactly ONE probe
row typed `suppressed:"test_scratch"` with `delivered:false` per transition
instance, re-drives silent, and a loud
`WORKFLOW_WAKE_SUPPRESSED <run> <event> test_scratch` stdout line. Any other
value (including junk) leaves the wake LOUD: the marker swallows pushes only
when it was clearly set on purpose — fail-open, never a typo-induced hole.
The run itself is untouched: verdicts, events.jsonl and the probe stay whole.

RED on d50727fc (v2.2.0): no emitter path reads WF_TEST_SCRATCH, so the
suppression legs get one POST and a delivered row instead of a test_scratch
row; the control legs (marker unset / unset-valued) pass on the base exactly
as they must on the fix.
usage: python3 test_wake_test_scratch_a9.py
"""
import contextlib
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(ROOT))
import wfcommon  # noqa: E402  (efp stamps, crafted like the door's)
import wf        # noqa: E402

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


tmp = Path(tempfile.mkdtemp(prefix="wf-a9-"))
OWNER = {"session_id": "a9-session", "ui_session_id": "a9-ui",
         "platform": "api_server"}

# ---------- the sink: one POST = one live owner turn ----------
posts = []


class _Sink(BaseHTTPRequestHandler):
    def do_POST(self):
        n = int(self.headers.get("Content-Length") or 0)
        posts.append((self.headers.get("X-Hermes-Session-Id", ""), self.rfile.read(n)))
        self.send_response(200)
        self.end_headers()
        self.wfile.write(b"{}")

    def log_message(self, *args, **kwargs):
        pass


_srv = ThreadingHTTPServer(("127.0.0.1", 0), _Sink)
threading.Thread(target=_srv.serve_forever, daemon=True).start()
SINK_PORT = _srv.server_address[1]

# Hermeticity (test_wake_hermetic_env law): strip the inherited env that
# outranks this suite's own sandbox, then self-pin the sink.
for _k in ("WF_RUNS_ROOT", "API_SERVER_KEY", "API_SERVER_HOST", "API_SERVER_PORT",
           "WF_WAKE_SINK_PORT", "WF_TEST_SCRATCH"):
    os.environ.pop(_k, None)
os.environ["WF_WAKE_SINK_PORT"] = str(SINK_PORT)


def mk_run(run_id, graph, records):
    """A run dir with a crafted graph + efp-stamped committed node records."""
    r = tmp / run_id
    (r / "nodes").mkdir(parents=True)
    (r / "gates").mkdir()
    (r / "graph.json").write_text(json.dumps(graph))
    (r / "run.json").write_text(json.dumps(
        {"hermes_bin": "fake", "concurrency": 1, "node_timeout": 60, "owner": OWNER}))
    nodes = graph.get("nodes") or []
    byid = {n["id"]: n for n in nodes}
    for nid, rec in records.items():
        rec = dict(rec)
        rec["efp"] = wfcommon.efp(byid, byid[nid])
        rec["fp_rule_version"] = wfcommon.FP_RULE_VERSION
        (r / "nodes" / f"{nid}.json").write_text(json.dumps(rec))
    return r


def wake(r, event, key=None, graph=None, node=None):
    """One notify() attempt -> (wake.jsonl rows, POSTs made, stdout lines)."""
    before = len(posts)
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        wf.notify(r, event, key=key, graph=graph, node=node)
    p = r / "wake.jsonl"
    try:
        rows = [json.loads(l) for l in p.read_text().splitlines() if l.strip()]
    except FileNotFoundError:
        rows = []
    return rows, len(posts) - before, buf.getvalue()


def agent(nid, **extra):
    return dict({"id": nid, "type": "agent", "goal": "do it"}, **extra)


def gate(nid, **extra):
    return dict({"id": nid, "type": "gate", "question": "ship?"}, **extra)


try:
    # ---------- 0. CONTROL: marker unset — the pre-fix world (the bug) ----------
    g_done = {"name": "a9-ctl", "nodes": [agent("verdict")]}
    r0 = mk_run("a9-ctl", g_done, {"verdict": {"status": "done", "output": "report"}})
    rows, n, out = wake(r0, "run.done")
    check("C1 marker unset: run.done POSTs live (the tax this pin stops)",
          n == 1 and rows and rows[-1].get("delivered") is True
          and not rows[-1].get("suppressed"), f"{n} POSTs {rows}")

    # ---------- 1. marker engaged: run.done suppressed at the seam ----------
    os.environ["WF_TEST_SCRATCH"] = "1"
    r1 = mk_run("a9-done", g_done, {"verdict": {"status": "done", "output": "report"}})
    rows, n, out = wake(r1, "run.done")
    check("S1 zero POSTs with WF_TEST_SCRATCH=1", n == 0, f"{n} POSTs")
    check("S1 one row recorded, typed suppressed=test_scratch",
          len(rows) == 1 and rows[0].get("suppressed") == "test_scratch", str(rows))
    check("S1 row is delivered:false (never a delivery claim)",
          rows and rows[0].get("delivered") is False, str(rows))
    check("S1 row carries the runner-authored text (legible, not a hole)",
          rows and "workflow" in rows[0].get("text", "").lower(), str(rows))
    check("S1 stdout line WORKFLOW_WAKE_SUPPRESSED ... test_scratch",
          f"WORKFLOW_WAKE_SUPPRESSED {r1.name} run.done test_scratch" in out, out)
    rows2, n2, _ = wake(r1, "run.done")
    check("S1 re-drive of the same suppressed instance adds no row, no POST",
          len(rows2) == 1 and n2 == 0, f"{len(rows2)} rows {n2} POSTs")

    # ---------- 2. EVERY lifecycle class is covered (run-terminal included) -----
    rf = mk_run("a9-fail", g_done, {"verdict": {"status": "failed", "output": None}})
    rows, n, _ = wake(rf, "run.failed", key="crash:g1")
    check("X1 run.failed suppressed by the marker (tiers never reach it; this does)",
          n == 0 and rows and rows[0].get("suppressed") == "test_scratch", f"{n} {rows}")
    rows, n, _ = wake(rf, "run.partial", key="budget cap")
    check("X2 run.partial suppressed by the marker",
          n == 0 and rows and rows[-1].get("suppressed") == "test_scratch", f"{n} {rows}")
    rg = mk_run("a9-gate", {"name": "a9-gate", "nodes": [agent("verdict"), gate("ship")]},
                {"verdict": {"status": "done", "output": "report"}})
    rows, n, _ = wake(rg, "gate.held", key="ship:def1", node="ship")
    check("X3 gate.held suppressed by the marker",
          n == 0 and rows and rows[-1].get("suppressed") == "test_scratch", f"{n} {rows}")
    fan = agent("lanes", fanout={"items": ["a"], "goal": "x {item}"})
    rs = mk_run("a9-strag", {"name": "a9-strag", "nodes": [fan]},
                {"lanes": {"status": "done", "output": {}}})
    rows, n, _ = wake(rs, "fanout.stragglers", key="lanes:1", node="lanes")
    check("X4 fanout.stragglers suppressed by the marker",
          n == 0 and rows and rows[-1].get("suppressed") == "test_scratch", f"{n} {rows}")
    rows, n, _ = wake(rs, "node.action_required", key="lanes:fail", node="lanes")
    check("X5 node.action_required suppressed by the marker",
          n == 0 and rows and rows[-1].get("suppressed") == "test_scratch", f"{n} {rows}")

    # ---------- 3. engagement is a closed set; junk fails OPEN (never a hole) ---
    for v in ("0", "", "off", "banana"):
        os.environ["WF_TEST_SCRATCH"] = v
        rv = mk_run(f"a9-loud-{v or 'empty'}", g_done,
                    {"verdict": {"status": "done", "output": "report"}})
        rows, n, _ = wake(rv, "run.done")
        check(f"E1 value {v!r} does NOT engage (wake stays loud)",
              n == 1 and not rows[-1].get("suppressed"), f"{n} POSTs {rows}")
    for v in ("1", "true", "TRUE", "Yes", "on"):
        os.environ["WF_TEST_SCRATCH"] = v
        rv = mk_run(f"a9-on-{v}", g_done,
                    {"verdict": {"status": "done", "output": "report"}})
        rows, n, _ = wake(rv, "run.done")
        check(f"E2 value {v!r} engages (suppressed row, zero POSTs)",
              n == 0 and rows[0].get("suppressed") == "test_scratch", f"{n} POSTs {rows}")

    # ---------- 4. the marker suppresses the PUSH, never the run -----------------
    # A read model still sees the transition: wake.jsonl + events.jsonl facts stand.
    check("R1 suppressed probe row keeps the event + run_id fields",
          rows and rows[0].get("event") == "run.done" and rows[0].get("run_id"), str(rows))

    # ---------- 5. END-TO-END: a spawned scratch runner never taxes the sink ------
    del os.environ["WF_TEST_SCRATCH"]
    e2e = tmp / "e2e-runs"
    e2e.mkdir()

    def drive(run_id, scratch):
        r = e2e / run_id
        (r / "nodes").mkdir(parents=True)
        (r / "gates").mkdir()
        (r / "graph.json").write_text(json.dumps(
            {"name": run_id, "nodes": [{"id": "n1", "type": "agent", "goal": "LIST: go"}]}))
        (r / "run.json").write_text(json.dumps(
            {"hermes_bin": str(HERE / "fake"), "concurrency": 1,
             "node_timeout": 60, "owner": OWNER}))
        e = dict(os.environ)
        e.update(HERMES_HOME=str(tmp / "home"), WF_RUNS_ROOT=str(e2e),
                 FAKE_LOG=str(tmp / "fake.log"))
        (tmp / "fake.log").write_text("")
        if scratch:
            e["WF_TEST_SCRATCH"] = "1"
        else:
            e.pop("WF_TEST_SCRATCH", None)
        cp = subprocess.run([sys.executable, str(ROOT / "wf.py"), "run", run_id],
                            env=e, capture_output=True, text=True, timeout=90, cwd=str(ROOT))
        wl = r / "wake.jsonl"
        wr = ([json.loads(l) for l in wl.read_text().splitlines() if l.strip()]
              if wl.exists() else [])
        return cp, wr

    posts.clear()
    cp, wr = drive("a9-e2e-loud", scratch=False)
    check("P1 spawned runner WITHOUT the marker POSTs run.done (repro of the tax)",
        cp.returncode == 0 and any(p[0] == OWNER["session_id"] for p in posts)
        and wr and not wr[-1].get("suppressed"), f"rc={cp.returncode} posts={len(posts)} {wr}")
    posts.clear()
    cp, wr = drive("a9-e2e-scratch", scratch=True)
    check("P2 spawned runner WITH the marker completes and POSTs ZERO wakes",
          cp.returncode == 0 and len(posts) == 0, f"rc={cp.returncode} posts={len(posts)}")
    check("P2 scratch run still committed run.done in the probe (decision, not hole)",
          wr and wr[-1].get("suppressed") == "test_scratch"
          and wr[-1].get("event") == "run.done", str(wr))
    check("P2 the run verdict is unaffected (stdout DONE, plus the loud suppression line)",
          "WORKFLOW_DONE a9-e2e-scratch" in cp.stdout
          and "WORKFLOW_WAKE_SUPPRESSED a9-e2e-scratch run.done test_scratch" in cp.stdout,
          cp.stdout[:300])
finally:
    shutil.rmtree(tmp, ignore_errors=True)

print(f"TOTAL {checks} FAIL {failures}")
sys.exit(1 if failures else 0)
