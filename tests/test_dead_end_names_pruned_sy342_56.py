#!/usr/bin/env python3
"""est-sy342.56: a dead_end close must name the PRUNED nodes and the
when-operand owner whose committed output decided each prune — in the wake
line, in runner_exit.reason and in status.next — never an order_only
predecessor of the prunes. failed_set stays empty (nothing failed); the run
still reads failed per est-f1w4u (fail-closed is by design; the REPORT SHAPE
was the defect). The row's decide-and-record: an all-pruned tail after done
work keeps reading failed, and this file pins that reading.

The regression graph mirrors the incident row (run 20261206-170731-lap-6):
a done sibling, a review that returned verdict hold, and two merge agents
with when out.review.verdict == 'merge' + on_skip prune, each carrying the
done sibling as an order_only predecessor. The reviews held, the merges
pruned, and the close blamed the done sibling the prunes merely ordered
after.

Run: python3 tests/test_dead_end_names_pruned_sy342_56.py  (exit code is the verdict)
"""
import importlib.util, json, os, shutil, subprocess, sys, tempfile, threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

HERE = Path(__file__).resolve().parent
PLUGIN = HERE.parent
sys.path.insert(0, str(PLUGIN))
sys.path.insert(0, str(HERE))
import wfcommon  # noqa: E402

HOME = Path(tempfile.mkdtemp(prefix="wf-sy342-56-"))
RUNS = HOME / "workflows"
RUNS.mkdir()
os.environ["HERMES_HOME"] = str(HOME)
os.environ["WF_RUNS_ROOT"] = str(RUNS)
FAKE = HERE / "fake"
ENV = {**os.environ, "WF_HERMES_BIN": str(FAKE),
       "PATH": f"{FAKE.parent}:{os.environ.get('PATH', '')}"}
# A run declaring itself test-scratch suppresses EVERY owner wake; the wake
# leg below needs the transport, so the scratch marker must never leak in.
ENV.pop("WF_TEST_SCRATCH", None)
ENV.pop("WF_TEST_SUITE", None)
PY = sys.executable
FAILS = []

def check(name, cond, detail=""):
    print(("PASS " if cond else "FAIL " ) + name
          + (f"  [{detail}]" if detail and not cond else ""))
    if not cond:
        FAILS.append(name)

# est-sy342.56 hold 2 (review 7525653016) wake capture: the regression must
# assert the ACTUAL rendered/transported run.failed message, so the owner
# stamp is a delivery target (a dict stamp with a session id — the old
# owner: "test" skipped owner notification altogether) and the wake lands on
# a local sink on WF_WAKE_SINK_PORT (the test-only transport hook).
POSTS = []
# est-sy342.88 first-miss/second-success leg: when armed, the NEXT wake POST
# is answered 500 (still recorded, so the witness can inspect the miss). The
# terminal grace must re-drive the same instance — same Idempotency-Key,
# same dead_end pointer — and land on the second attempt.
FAIL_NEXT = {"n": 0}

class _Sink(BaseHTTPRequestHandler):
    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        POSTS.append((self.headers.get("Idempotency-Key"), body))
        if FAIL_NEXT["n"] > 0:
            FAIL_NEXT["n"] -= 1
            self.send_response(500)
            self.end_headers()
            self.wfile.write(b'{"error":"synthetic first-miss (est-sy342.88)"}')
            return
        self.send_response(202)
        self.end_headers()
        self.wfile.write(b"{}")
    def log_message(self, *args):
        pass

SRV = ThreadingHTTPServer(("127.0.0.1", 0), _Sink)
threading.Thread(target=SRV.serve_forever, daemon=True).start()
ENV["WF_WAKE_SINK_PORT"] = str(SRV.server_port)

def _wake_pointer(text, field):
    """Parse the JSON-quoted pointer field `field` out of a rendered wake
    message (None when the field is absent — honest absence, the renderer
    never fabricates)."""
    i = text.find(" " + field + "=")
    if i < 0:
        return None
    try:
        return json.JSONDecoder().raw_decode(text[i + 1 + len(field) + 1:])[0]
    except ValueError:
        return None

def fresh(run_id, nodes, owner="test"):
    r = RUNS / run_id
    shutil.rmtree(r, ignore_errors=True)
    for d in ("nodes", "gates", "logs"):
        (r / d).mkdir(parents=True)
    (r / "graph.json").write_text(json.dumps({"name": "t", "nodes": nodes}))
    (r / "run.json").write_text(json.dumps({"name": "t", "hermes_bin": str(FAKE),
                                            "concurrency": 4, "node_timeout": 30,
                                            "retry_backoff": [0.05, 0.05],
                                            "started": "2026-12-08T00:00:00+00:00",
                                            "owner": owner}))
    return r

def run_runner(r, timeout=120):
    return subprocess.run([PY, str(PLUGIN / "wf.py"), "run", r.name], env=ENV,
                          capture_output=True, text=True, timeout=timeout).stdout.strip()

def events(r):
    p = r / "events.jsonl"
    if not p.exists():
        return []
    return [json.loads(l) for l in p.read_text().splitlines() if l.strip()]

def rec(r, nid):
    p = r / "nodes" / f"{nid}.json"
    return json.loads(p.read_text()) if p.exists() else None

def echo(id, output, after=()):
    return {"id": id, "type": "echo", "after": list(after), "output": output}

def agent(id, after=(), goal=None, **kw):
    n = {"id": id, "type": "agent", "after": list(after), "timeout": 30,
         "goal": goal if goal is not None else 'JSON:{"ok": true}'}
    n.update(kw)
    return n

# ---- 1. unit: the scan returns pruned-node rows with decided_by owners ----
# when-false pair: the operand owner (p) answers for both prunes.
N = [{"id": "p"}, {"id": "c1", "after": ["p"], "when": "out.p.v == 2"},
     {"id": "c2", "after": ["p"], "when": "out.p.v == 3"}]
S = {"p": "done", "c1": "skipped", "c2": "skipped"}
check("unit: when-false prunes name the when-operand owner",
      wfcommon.dead_end_forks(N, S) == [{"pruned": "c1", "decided_by": ["p"]},
                                        {"pruned": "c2", "decided_by": ["p"]}])

# cascade: an all-deps-pruned consumer traces THROUGH its skipped deps to
# the committed output that decided the prune; a failed dep answers directly.
NC = [{"id": "q"}, {"id": "arm", "after": ["q"], "when": "out.q.v == 5"},
      {"id": "F"}, {"id": "x", "after": ["arm", "F"]},
      {"id": "bad"}, {"id": "y", "after": ["bad", "F"]}]
SC = {"q": "done", "arm": "skipped", "F": "done", "x": "skipped",
      "bad": "failed", "y": "skipped"}
def REC_C(i):
    if i in ("x", "y"):
        return {"status": "skipped", "output": {"skipped": "all deps pruned"}}
    if i == "arm":
        return {"status": "skipped", "ms": 0}
    if i == "bad":
        return {"status": "failed", "error_class": "child_died"}
    return {}
_DE_C = wfcommon.dead_end_forks(NC, SC, REC_C)
check("unit: cascade prunes trace to the deciding output (when-owner; failed dep)",
      _DE_C == [{"pruned": "x", "decided_by": ["q"]},
                {"pruned": "y", "decided_by": ["bad"]}], json.dumps(_DE_C))
NFL = [{"id": "root"}, {"id": "arm", "after": ["root"]}, {"id": "f", "after": ["arm"]}]
SFL = {"root": "done", "arm": "failed", "f": "done"}
# A FAILED consumer never marks the fork dead (the run blocks on the death,
# not on a dead end) — the fork leg disqualifies before any naming.
check("unit: a failed consumer edge is not a dead end",
      wfcommon.dead_end_forks(NFL, SFL) == [])

# ---- 1b. hold 2 (review 7525653016): operand heads are PARSED, not raw-text
# searched. A quoted comparison value that merely LOOKS like a ref is a
# string literal, never a reference: merged_prior appears only inside
# 'out.merged_prior.ok' and the node is an order_only done predecessor — it
# must not ride decided_by. Conversely `out.judge_runtime == None` is a
# valid whole-output comparison: the owner is judge_runtime, not the pruned
# node answering for itself. Both legs go RED on the raw-regex head.
NV = [{"id": "judge_docs"}, {"id": "judge_runtime"}, {"id": "merged_prior"},
      {"id": "merge_docs", "after": ["judge_docs", "merged_prior"],
       "when": "out.judge_docs.verdict == 'out.merged_prior.ok'"},
      {"id": "merge_runtime", "after": ["judge_runtime", "merged_prior"],
       "when": "out.judge_runtime == None"}]
SV = {"judge_docs": "done", "judge_runtime": "done", "merged_prior": "done",
      "merge_docs": "skipped", "merge_runtime": "skipped"}
_DE_V = wfcommon.dead_end_forks(NV, SV)
check("unit: a string literal that looks like a ref never adds an owner",
      {"pruned": "merge_docs", "decided_by": ["judge_docs"]} in _DE_V
      and "merged_prior" not in json.dumps(_DE_V), json.dumps(_DE_V))
check("unit: a whole-output comparison names the output's owner, not self",
      {"pruned": "merge_runtime", "decided_by": ["judge_runtime"]} in _DE_V,
      json.dumps(_DE_V))

# ---- 2. runner: the incident row shape closes failed, naming prunes + owner ----
# Owner is a DICT stamp so the terminal run.failed wake is a real delivery
# (hold 2: the first regression's owner "test" skipped notify entirely).
r = fresh("de-names", [
    echo("review", {"verdict": "hold"}),
    echo("sib", {"ok": True}),
    agent("m1", ["review", "sib"], order_only=["sib"],
          when="out.review.verdict == 'merge'", on_skip="prune"),
    agent("m2", ["review", "sib"], order_only=["sib"],
          when="out.review.verdict == 'merge'", on_skip="prune"),
], owner={"session_id": "de-names-owner"})
out = run_runner(r)
check("row: the run FAILS closed dead_end (fail-closed per est-f1w4u)",
      out.startswith("WORKFLOW_FAILED de-names"), out[:160])
_de_line = next((l for l in out.splitlines() if l.startswith("WORKFLOW_FAILED")), "")
check("row: the wake line names both pruned merges",
      "m1" in _de_line and "m2" in _de_line, _de_line)
check("row: the wake line names review as the operand owner",
      "review" in _de_line, _de_line)
check("row: the wake line NEVER names the order_only done sibling",
      "sib" not in _de_line, _de_line)

blocked = [e for e in events(r) if e.get("event") == "run.blocked"
           and e.get("error_class") == "dead_end"]
check("row: run.blocked carries an EMPTY failed set",
      bool(blocked) and blocked[0].get("failed") == [], json.dumps(blocked[:1])[:300])
check("row: run.blocked dead_end rows name prunes + owner, never the order_only sibling",
      bool(blocked) and blocked[0].get("dead_end") == [
          {"pruned": "m1", "decided_by": ["review"]},
          {"pruned": "m2", "decided_by": ["review"]}],
      json.dumps(blocked[:1])[:300])

rx = json.loads((r / "runner_exit.json").read_text()) \
    if (r / "runner_exit.json").exists() else {}
check("row: runner_exit.reason names the pruned merges",
      "m1" in str(rx.get("reason")) and "m2" in str(rx.get("reason")), json.dumps(rx)[:300])
check("row: runner_exit.reason names review as the operand owner",
      "review" in str(rx.get("reason")), json.dumps(rx)[:300])
check("row: runner_exit.reason never names the order_only sibling",
      "sib" not in str(rx.get("reason")), json.dumps(rx)[:300])
check("row: runner_exit.reason stays the terminal dead_end verdict",
      str(rx.get("reason")).startswith("blocked by failed dead_end"), json.dumps(rx)[:300])

check("row: the merges committed skipped (when-false, zero spawns)",
      (rec(r, "m1") or {}).get("status") == "skipped"
      and (rec(r, "m2") or {}).get("status") == "skipped")
check("row: the run NEVER finalizes done", not (r / "summary.md").exists())

# ---- 2b. the TRANSPORTED owner wake carries the cause rows (hold 2) ----
# The runner-authored run.failed message that actually rode the wake
# transport must name each prune and its deciding owner via the structured
# dead_end pointer, with failed_set/failed_delta staying empty.
_de_msgs = [m.get("content", "") for _, b in POSTS
            for m in b.get("messages", [])
            if 'event="run.failed"' in b.get("messages", [{}])[0].get("content", "")]
_wake_msg = _de_msgs[0] if _de_msgs else ""
check("wake: the owner-stamped close actually rode the wake transport",
      bool(_wake_msg), f"posts={len(POSTS)}")
check("wake: the transported run.failed message carries dead_end cause rows",
      _wake_pointer(_wake_msg, "dead_end") == [
          {"pruned": "m1", "decided_by": ["review"]},
          {"pruned": "m2", "decided_by": ["review"]}],
      json.dumps(_wake_pointer(_wake_msg, "dead_end")))
check("wake: the dead_end pointer never names the order_only sibling",
      "sib" not in json.dumps(_wake_pointer(_wake_msg, "dead_end") or ""),
      json.dumps(_wake_pointer(_wake_msg, "dead_end")))
check("wake: the transported wake keeps failed_delta/failed_set EMPTY",
      _wake_pointer(_wake_msg, "failed_delta") == []
      and _wake_pointer(_wake_msg, "failed_set") == [],
      json.dumps([_wake_pointer(_wake_msg, "failed_delta"),
                  _wake_pointer(_wake_msg, "failed_set")]))

# ---- 2c. est-sy342.88: first-miss/second-success. The committed witness
# above covered first-attempt delivery only. The terminal grace must re-drive
# a genuine try-later (HTTP 500) under the SAME instance: assert the sink
# sees two requests for the one terminal wake, both carrying the identical
# non-empty Idempotency-Key and the identical dead_end pointer. The leg goes
# RED if the retry regenerates the key or drops the pointer.
_wake_n0 = len(POSTS)
ENV["WF_WAKE_TERMINAL_DELAYS"] = "1"
FAIL_NEXT["n"] = 1
r2 = fresh("de-retry", [
    echo("review", {"verdict": "hold"}),
    agent("m1", ["review"], when="out.review.verdict == 'merge'", on_skip="prune"),
    agent("m2", ["review"], when="out.review.verdict == 'merge'", on_skip="prune"),
], owner={"session_id": "de-retry-owner"})
out2 = run_runner(r2)
_lines2 = out2.splitlines()
check("retry leg: the run FAILS closed despite the wake's first-attempt miss",
      any(l.startswith("WORKFLOW_FAILED de-retry") for l in _lines2), out2[:160])
check("retry leg: the miss is typed, not swallowed (deferred-notice line names http_status)",
      any(l.startswith("WORKFLOW_NOTICE_DEFERRED de-retry run.failed http_status retry=")
          for l in _lines2), out2[:200])
check("retry leg: the read model reads the run failed after the retry landed",
      wfcommon.run_state(r2, telemetry=False)["status"] == "failed")
_retry_posts = [(k, b) for k, b in POSTS[_wake_n0:]
                if any('event="run.failed"' in m.get("content", "")
                       for m in b.get("messages", [{}]))]
check("retry leg: a first-miss and one re-drive rode the sink for the one terminal wake",
      len(_retry_posts) == 2, f"requests={len(_retry_posts)}")
_retry_keys = {k for k, _ in _retry_posts}
check("retry leg: both requests carry the SAME non-empty Idempotency-Key",
      len(_retry_keys) == 1 and bool(next(iter(_retry_keys), "")),
      json.dumps(sorted(_retry_keys))[:120])
_retry_ptrs = [_wake_pointer(b.get("messages", [{}])[0].get("content", ""), "dead_end")
               for _, b in _retry_posts]
check("retry leg: miss and re-drive carry the identical dead_end cause rows",
      len(_retry_ptrs) == 2
      and _retry_ptrs[0] == _retry_ptrs[1] == [
          {"pruned": "m1", "decided_by": ["review"]},
          {"pruned": "m2", "decided_by": ["review"]}],
      json.dumps(_retry_ptrs)[:300])
ENV.pop("WF_WAKE_TERMINAL_DELAYS", None)
FAIL_NEXT["n"] = 0

st = wfcommon.run_state(r, telemetry=False)
check("row: the read model reads failed", st["status"] == "failed", st["status"])
check("row: the read model keeps an empty failed_nodes set",
      st.get("failed_nodes") == [], json.dumps(st.get("failed_nodes"))[:200])
check("row: the read model publishes the dead_end cause rows",
      st.get("dead_end") == [{"pruned": "m1", "decided_by": ["review"]},
                             {"pruned": "m2", "decided_by": ["review"]}],
      json.dumps(st.get("dead_end"))[:300])

spec = importlib.util.spec_from_file_location("sy56_door", PLUGIN / "__init__.py")
door = importlib.util.module_from_spec(spec)
spec.loader.exec_module(door)
import wf_test_isolation
wf_test_isolation.install(door)
sv = door.act_status({"run_id": "de-names"})
check("row: status failed with nothing failed (the empty failed_set holds)",
      sv.get("status") == "failed" and sv.get("failed_nodes") == [],
      json.dumps({k: sv.get(k) for k in ("status", "failed_nodes")})[:200])
nxt = sv.get("next") or []
check("row: status.next names the pruned merges with error_class dead_end",
      any(row.get("node") == "m1" and row.get("error_class") == "dead_end"
          and row.get("decided_by") == ["review"] for row in nxt)
      and any(row.get("node") == "m2" and row.get("error_class") == "dead_end"
              and row.get("decided_by") == ["review"] for row in nxt),
      json.dumps(nxt)[:400])
check("row: status.next is never the unknown fall-through on a dead end",
      not any(row.get("error_class") == "unknown" for row in nxt), json.dumps(nxt)[:400])
check("row: status.next never names the order_only sibling",
      "sib" not in json.dumps(nxt), json.dumps(nxt)[:400])

shutil.rmtree(HOME, ignore_errors=True)
print("FAILS:", FAILS if FAILS else "none")
sys.exit(1 if FAILS else 0)
