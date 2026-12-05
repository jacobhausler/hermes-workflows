#!/usr/bin/env python3
"""est-orcj9.27 — wake delivery truth: the registration route stamp and a
run-level delivered tally ride the DOOR payload, and the terminal lifecycle
line carries `wake: N/M delivered`.

#749/E11 already typed every miss path and stated the admission-time route
truth (notice_route.json + notice.route event + WORKFLOW_NOTICE_ROUTE stdout —
pinned in tests/test_notice_drop_mnd.py). What this row still owed: that
truth was per-run-dir archaeology — status/wait showed none of it, and no
face aggregated wake.jsonl into delivered evidence, so wake-first guidance
stayed ungated. Pinned here (observable outcomes):

  * honest absence: a run with no wake ledger and no route stamp carries NO
    'wake' key at all;
  * registration: after the admitted run stamps notice_route.json
    unreachable, status answers wake.route='unreachable' with the typed
    error_class, and the live-row wake note stops promising a push the run
    knows it cannot deliver;
  * tally: status/wait carry {delivered, missed, unsettled, suppressed} —
    the tri-state law (delivered true/false/null = delivered / try-later /
    nowhere-ever), deduped by transition instance id: one id with a timeout
    row that later delivered counts ONCE as delivered; a nowhere-ever row is
    a settled miss; a suppressed row is a recorded decision, not a delivery;
    a row without an instance id names no instance;
  * the terminal line counts its own delivery: finalize emits
    'WORKFLOW_DONE <run> wake: 3/6 delivered' (the run.done row written
    seconds before the emit rides the tally);
  * an unreadable ledger states nothing — no key, no suffix, never a zero
    claim (rule 4c.8: honest degradation).

Run: python3 tests/test_wake_delivery_truth_orcj27.py
"""
import http.server
import importlib.util
import io
import json
import os
import shutil
import sys
import threading
from contextlib import redirect_stdout
from pathlib import Path

HERE = Path(__file__).resolve().parent
BUILD = HERE.parent
HOME = HERE / "home-orcj27"
os.environ["HERMES_HOME"] = str(HOME)          # no config.yaml: no resolvable endpoint
os.environ["WF_RUNS_ROOT"] = str(HOME / "workflows")
os.environ.pop("WF_WAKE_SINK_PORT", None)
os.environ.pop("API_SERVER_KEY", None)
sys.path.insert(0, str(BUILD))
import wf  # noqa: E402
import wfcommon  # noqa: E402

_door_spec = importlib.util.spec_from_file_location("_orcj27_door", BUILD / "__init__.py")
assert _door_spec is not None and _door_spec.loader is not None
door = importlib.util.module_from_spec(_door_spec)
_door_spec.loader.exec_module(door)

ok = True
def check(label, cond, detail=""):
    global ok
    print(("PASS " if cond else "FAIL ") + label + ("" if cond or not detail else f"  {detail}"))
    ok = ok and bool(cond)

if HOME.exists():
    shutil.rmtree(HOME)
RUNS = HOME / "workflows"
RUNS.mkdir(parents=True)

NODES = [{"id": "g1", "type": "gate", "question": "q?", "options": ["y"]},
         {"id": "e", "type": "echo", "output": "x"}]

def mk_run(name, owner={"session_id": "orcj27-owner"}, nodes=None):
    r = RUNS / name
    (r / "nodes").mkdir(parents=True)
    (r / "gates").mkdir()
    (r / "graph.json").write_text(json.dumps({"name": name, "nodes": nodes or NODES}))
    (r / "run.json").write_text(json.dumps({"owner": owner} if owner else {}))
    (r / "wake_protocol").write_text("runner-authored/v1")
    return r

def hand_rows(r, rows):
    with open(r / "wake.jsonl", "a") as f:
        for rec in rows:
            f.write(json.dumps(rec) + "\n")

# ---------------- 1. honest absence, then the registration route on status ----------------
# Echo-only graph: an unfinished node with no live runner reads `interrupted`,
# which is exactly the live-row branch that carries the wake note.
ECHO_ONLY = [{"id": "e", "type": "echo", "output": "x"}]
r = mk_run("orcj27-route", nodes=ECHO_ONLY)
st = door.act_status({"run_id": r.name})
check("honest absence: no ledger and no route stamp => no 'wake' key",
      "wake" not in st, str(st.get("wake")))
with redirect_stdout(io.StringIO()):
    wf._notice_route_check(r)          # admitted runner states its route truth
st = door.act_status({"run_id": r.name})
wk = st.get("wake") or {}
check("status surfaces the registration-time route as wake.route='unreachable' + class",
      wk.get("route") == "unreachable"
      and wk.get("route_error_class") == "missing_endpoint"
      and wk.get("delivered") == 0, str(wk))
waitrow = next((row for row in st.get("next", []) if row.get("action") == "wait"), {})
check("the live-row wake note degrades honestly when push cannot land",
      "unreachable" in str(waitrow.get("wake", "")).lower(), str(waitrow))

# ---------------- 2. the run-level tally: one count per transition instance ----------------
POSTS = []
class Sink200(http.server.BaseHTTPRequestHandler):
    def do_POST(self):
        n = int(self.headers.get("Content-Length", 0))
        self.rfile.read(n)
        POSTS.append(self.headers.get("Idempotency-Key"))
        self.send_response(200)
        self.end_headers()
        self.wfile.write(b'{"choices":[]}')
    def log_message(self, *a):
        pass

SRV = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Sink200)
threading.Thread(target=SRV.serve_forever, daemon=True).start()
os.environ["WF_WAKE_SINK_PORT"] = str(SRV.server_address[1])
try:
    r = mk_run("orcj27-tally")
    with redirect_stdout(io.StringIO()):
        v = wf.notify(r, "gate.held", key="g1:aaa", node="g1")   # delivered:true row
    check("a delivered instance lands a real delivered:true row", v == "delivered", str(v))
    hand_rows(r, [
        # timeout (try-later) later delivered under the SAME instance id: counts ONCE, delivered
        {"ts": "1", "event": "gate.held", "run_id": r.name, "id": "dup-1",
         "delivered": False, "error": "timeout: read window closed before a response (retryable)",
         "error_class": "timeout"},
        {"ts": "2", "event": "gate.held", "run_id": r.name, "id": "dup-1", "delivered": True},
        # timeout with no later row: try-later stays open
        {"ts": "3", "event": "run.partial", "run_id": r.name, "id": "open-1",
         "delivered": False, "error": "timeout: read window closed before a response (retryable)",
         "error_class": "timeout"},
        # nowhere-ever: settled miss
        {"ts": "4", "event": "run.failed", "run_id": r.name, "id": "gone-1",
         "delivered": None, "error": "no reachable api_server", "error_class": "missing_endpoint"},
        # deliberate suppression: recorded decision, neither a delivery nor a miss
        {"ts": "5", "event": "gate.held", "run_id": r.name, "id": "sup-1",
         "delivered": False, "suppressed": "wake_tier:silent"},
        # fail-open prep row WITHOUT an instance id names no instance
        {"ts": "6", "event": "gate.held", "run_id": r.name,
         "delivered": False, "error": "notify-prep: KeyError", "error_class": "notify_prep"},
    ])
    st = door.act_status({"run_id": r.name})
    check("status/wait carry the tri-state tally, deduped by transition instance id",
          st.get("wake") == {"delivered": 2, "missed": 1, "unsettled": 1, "suppressed": 1},
          str(st.get("wake")))

    # ---------------- 3. the terminal line counts its own delivery ----------------
    buf = io.StringIO()
    with redirect_stdout(buf):
        wf.finalize(r, {"name": r.name, "nodes": NODES}, "done")
    out = buf.getvalue()
    check("WORKFLOW_DONE rides 'wake: N/M delivered' and counts its own run.done row",
          f"WORKFLOW_DONE {r.name} wake: 3/6 delivered" in out.splitlines(), out[:400])

    # ---------------- 4. no owner lane => no wake claim ----------------
    r2 = mk_run("orcj27-noowner", owner=None)
    buf = io.StringIO()
    with redirect_stdout(buf):
        wf.finalize(r2, {"name": r2.name, "nodes": NODES}, "done")
    check("a run that recorded no wake emits no wake suffix",
          f"WORKFLOW_DONE {r2.name}" in buf.getvalue().splitlines(), buf.getvalue()[:400])

    # ---------------- 5. unreadable ledger states nothing ----------------
    r3 = mk_run("orcj27-unreadable")
    (r3 / "wake.jsonl").mkdir()
    st = door.act_status({"run_id": r3.name})
    check("an unreadable ledger never fabricates a count: no 'wake' key",
          "wake" not in st, str(st.get("wake")))
finally:
    del os.environ["WF_WAKE_SINK_PORT"]
    SRV.shutdown()

print("EXIT " + ("0" if ok else "1"))
sys.exit(0 if ok else 1)
