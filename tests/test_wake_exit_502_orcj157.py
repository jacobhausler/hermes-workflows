#!/usr/bin/env python3
"""Persistent wake-delivery failure must TERMINATE the runner, not trap it (est-orcj9.157).

The estate failure mode this pins (run 20261026-050222-supervisor-manifest-writer-b):
a run finalized, every owner-session wake POST died at HTTP 502, the runner pid
slept on after its final WORKFLOW_DONE with no children and no sockets, and the
ops census (external supervisor) — which reads `<run>/runner_exit.json` and defaults to `running`
when the marker is absent — pinned the run at exit=running forever, re-waking
the supervisor on every tick. The failed notice was also at risk of being talked
into looking like success.

Laws pinned here, as ONE real runner subprocess against a sink that answers
every POST with 502 (est-orcj9.157):
  L1 RUNNER EXIT — the terminal wake ladder is bounded (WF_WAKE_TERMINAL_DELAYS):
     after finalize the runner must exit inside the ladder budget + slack, NOT
     hang. A hang fails this leg by timeout.
  L2 CENSUS CLASSIFICATION — runner_exit.json exists with a terminal reason, so
     the supervisor's marker-read yields that reason, never `running`. The exact
     marker-read logic of estate supervisor's RUN block is replicated below
     (negative control: a dir without the marker still classifies `running`).
  L3 WAKE TRUTH — the failed notice stays an undelivered row: every attempt
     re-POSTs the SAME Idempotency-Key (Idempotency-Key law) and every
     wake.jsonl attempt row for run.done carries delivered:false with the
     typed http_status class; when the ladder runs out the instance ends on
     the est-sy342.22 settle row (delivered:null, error_class
     retry_exhausted) so one file shows the final observed outcome. A
     persistent 502 must never reclassify the notice as
     delivered, and the terminal exit marker must not be treated as delivery.
     BOTH terminal verdicts ride the ladder: run.failed closes must re-drive
     to AT LEAST 2 attempts under the armed delays (zap review B2 on #749 —
     pre-fix every failed-close site one-shot notify() and the grace covered
     only run.done/run.partial).
  L4 ENTRY-POINT CRASH NET — a BOOT crash that reaches the __main__
     `except BaseException` net must ride the SAME _notify_terminal ladder as
     an ordinary failed close: one POST per armed attempt (first + ladder
     delays, exactly 3 here) on the ONE crash-generation Idempotency-Key,
     every row undelivered, the non-zero re-raise intact (zap review B2 round
     2 on #749 — the net's bare notify() one-shot while ordinary closes got
     the ladder).
  L5 ONE LADDER PER CRASH GENERATION — a crash INSIDE the scheduler (the
     inner `except BaseException` in main()) must spend exactly the
     configured attempts too: the inner net records the crash verdict and
     re-raises, and the __main__ net is the SOLE owner of the crash-
     generation retry ladder. Pre-fix both nets ran their own _notify_terminal
     ladder for the same key, so a persistent 502 doubled the budget: 6 POSTs
     / 6 undelivered rows against a 3-attempt ladder (zap review B2 round 3 on
     #749). The delete-the-duplicate law: no guard flag, one call site.
"""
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

OWNER = {"session_id": "orcj157-session", "ui_session_id": "orcj157-ui",
         "platform": "api_server"}

posts = []

class _Sink502(BaseHTTPRequestHandler):
    """Every POST is a hard 502 — a dead owner session behind a proxy."""
    def do_POST(self):
        n = int(self.headers.get("Content-Length", "0"))
        self.rfile.read(n)
        posts.append({"idem": self.headers.get("Idempotency-Key", ""),
                      "session": self.headers.get("X-Hermes-Session-Id", "")})
        self.send_response(502)
        self.end_headers()
        self.wfile.write(b"<html>bad gateway</html>")
    def log_message(self, *a):
        pass

srv = ThreadingHTTPServer(("127.0.0.1", 0), _Sink502)
threading.Thread(target=srv.serve_forever, daemon=True).start()
SINK_PORT = srv.server_address[1]

tmp = Path(tempfile.mkdtemp(prefix="wf-orcj157-"))
RUNS = tmp / "workflows"
FAKE = str(HERE / "fake")
LADDER = "1,2"   # short real ladder: 3 attempts, 3 s of sleep (budget leg L1)

def env():
    # hermeticity law (test_session_wake_101 env()): HERMES_HOME alone is NOT a
    # sandbox — strip inherited endpoint/root vars, pin our own.
    e = dict(os.environ)
    for k in ("WF_RUNS_ROOT", "API_SERVER_KEY", "API_SERVER_HOST", "API_SERVER_PORT",
              "WF_WAKE_SINK_PORT", "WF_WAKE_TERMINAL_DELAYS", "WF_WAKE_NATIVE_ATTEMPTS",
              "WF_TEST_SCRATCH"):
        e.pop(k, None)
    e.update(HERMES_HOME=str(tmp), WF_RUNS_ROOT=str(RUNS),
             WF_WAKE_SINK_PORT=str(SINK_PORT), WF_WAKE_TERMINAL_DELAYS=LADDER,
             FAKE_LOG=str(tmp / "fake.log"))
    return e

(tmp / "fake.log").write_text("")

def mk(run_id, nodes, owner):
    r = RUNS / run_id
    (r / "nodes").mkdir(parents=True)
    (r / "gates").mkdir(parents=True)
    (r / "graph.json").write_text(json.dumps({"name": run_id, "nodes": nodes}))
    meta = {"hermes_bin": FAKE, "concurrency": 1, "node_timeout": 60}
    if owner is not None:
        meta["owner"] = owner
    (r / "run.json").write_text(json.dumps(meta))
    return r

def spawn(r, extra_env=None):
    """Runner as a live child process (the door redirects stdout to runner.log);
    returns Popen + the log path so we can watch the lifecycle, not just verdict."""
    e = env()
    e.update(extra_env or {})
    log = open(tmp / f"{r.name}.runner.log", "w")
    p = subprocess.Popen([sys.executable, str(ROOT / "wf.py"), "run", r.name],
                         stdout=log, stderr=subprocess.STDOUT, env=e, cwd=str(ROOT))
    return p, log

def wait_until(fn, timeout):
    end = time.time() + timeout
    while time.time() < end:
        v = fn()
        if v:
            return v
        time.sleep(0.1)
    return None

def wakes(r):
    p = r / "wake.jsonl"
    try:
        return [json.loads(l) for l in p.read_text().splitlines() if l.strip()]
    except FileNotFoundError:
        return []

# ---- supervisor's classification, verbatim in shape from estate supervisor's RUN block ----
def supervisor_classify(run_dir):
    try:
        return json.loads((run_dir / "runner_exit.json").read_text()).get("reason", "?")
    except (OSError, ValueError):
        return "running"

try:
    # ---------- L1+L2+L3: a DONE run whose terminal wake can never deliver ----------
    r = mk("orcj157-done", [{"id": "n1", "type": "agent", "goal": "LIST: go"}], OWNER)
    t0 = time.time()
    p, log = spawn(r)
    seen_done = wait_until(
        lambda: (tmp / f"{r.name}.runner.log").read_text().find(f"WORKFLOW_DONE {r.name}") >= 0
        if (tmp / f"{r.name}.runner.log").exists() else None, timeout=60)
    check("L0 stdout vocabulary intact (WORKFLOW_DONE emitted)", bool(seen_done))
    # L1: the runner must EXIT after its final emit — the October pid slept (minutes).
    # Budget: the 502 POSTs are immediate, the ladder sleeps exactly 1+2 s; 20 s is
    # generous slack. A hang makes wait() raise -> FAIL below, never a silent pass.
    exit_rc = None
    try:
        exit_rc = p.wait(timeout=20)
    except subprocess.TimeoutExpired:
        p.kill()
    check("L1 runner exits bounded after finalize when every terminal wake 502s",
          exit_rc is not None, f"pid alive 20s past WORKFLOW_DONE (the est-orcj9.157 hang)")
    dt = time.time() - t0
    check("L1b exit cost at least the armed ladder (retries actually slept)", dt >= 3.0,
          f"runner finished in {dt:.1f}s — the terminal ladder never ran?")

    # L3: wake truth — same-instance re-POSTs, rows stay undelivered.
    done_posts = [s for s in posts if s["session"] == OWNER["session_id"]]
    check("L3 sink saw the terminal wake re-driven (>1 attempt under persistent 502)",
          len(done_posts) >= 3, str(posts))
    check("L3 every attempt carried the SAME Idempotency-Key (one instance, no re-mint)",
          len(done_posts) >= 3 and len({s["idem"] for s in done_posts}) == 1, str(posts))
    w = wakes(r)
    done_rows = [x for x in w if x.get("event") == "run.done"]
    check("L3 run.done ledger rows exist and NONE is stamped delivered "
          "(try-later False plus the est-sy342.22 settle row only)",
          done_rows and all(x.get("delivered") is not True for x in done_rows)
          and any(x.get("delivered") is False for x in done_rows)
          and done_rows[-1].get("error_class") == "retry_exhausted", str(w))
    check("L3 the miss is typed, not blanked: every attempt row carries the 502 "
          "class and the settle row names retry_exhausted",
          all(x.get("error_class") == "http_status" and "502" in str(x.get("error", ""))
              for x in done_rows if x.get("delivered") is False)
          and done_rows[-1].get("error_class") == "retry_exhausted", str(w))

    # L2: census classification — marker present, terminal, the supervisor would skip the run.
    ex = supervisor_classify(r)
    check("L2 runner_exit.json exists and census reads a terminal reason, not running",
          ex == "done", f"the supervisor would classify exit={ex!r}")
    check("L2b a skipped classification is exactly the supervisor's skip set",
          ex in ("done", "stopped"), str(ex))

    # negative control: the absence shape must STILL classify running (this is the
    # hook's point: it is the HANG that produced that shape in October, not the 502).
    ghost = tmp / "ghost-run"
    (ghost / "nodes").mkdir(parents=True)
    check("L2c negative control: a dir with no exit marker classifies 'running'",
          supervisor_classify(ghost) == "running")

    # ---------- a FAILED run under the same persistent 502 ----------
    posts.clear()
    r2 = mk("orcj157-failed", [{"id": "boom", "type": "agent", "goal": "FAILME"}], OWNER)
    p2, log2 = spawn(r2)
    seen_failed = wait_until(
        lambda: (tmp / f"{r2.name}.runner.log").read_text().find(f"WORKFLOW_FAILED {r2.name}") >= 0
        if (tmp / f"{r2.name}.runner.log").exists() else None, timeout=60)
    rc2 = None
    try:
        rc2 = p2.wait(timeout=20)
    except subprocess.TimeoutExpired:
        p2.kill()
    check("L1d a run.failed whose terminal wake 502s also exits bounded",
          bool(seen_failed) and rc2 is not None)
    ex2 = supervisor_classify(r2)
    check("L2d census reads the failed run's terminal verdict (not running)",
          ex2 != "running" and ex2 != "?", f"exit={ex2!r}")
    w2 = [x for x in wakes(r2) if x.get("event") == "run.failed"
          and x.get("id")]
    check("L3d the failed notice on a failed run stays undelivered (no success "
          "laundering; only the settle row may read nowhere-now)",
          w2 and all(x.get("delivered") is not True for x in w2)
          and any(x.get("delivered") is False for x in w2), str(w2))
    # B2 (zap review on #749): the exit grace must cover run.failed too. Under
    # the armed ladder ("1,2") ONE instance is driven to 3 attempts; the pin
    # floor is >= 2 — a failed-close that still one-shots notify() lands
    # exactly 1 row and fails here (pre-fix shape the e2e could not see).
    fail_ids = {x.get("id") for x in w2}
    fail_posts = [s for s in posts if s["session"] == OWNER["session_id"]
                  and s["idem"] in fail_ids]
    check("L3d2 failed-run attempts >= 2 under the armed ladder (grace covers run.failed)",
          len(w2) >= 2 and len(fail_posts) >= 2,
          f"rows={len(w2)} posts={fail_posts}")
    check("L3d3 the failed-run grace re-drives the SAME instance (one id, one key)",
          len(fail_ids) == 1 and len({s["idem"] for s in fail_posts}) == 1,
          f"ids={fail_ids} posts={fail_posts}")

    # ---------- L4 __main__ crash net: a BOOT crash rides the same ladder ----------
    # zap review B2 round 2 on #749: the entry-point net (wf.py, the
    # `except BaseException` around main()) one-shot notify() while every
    # ordinary failed close went through _notify_terminal — so a crash at
    # boot against a persistent 502 died with exactly ONE POST and left the
    # owner deaf. The crash-generation key must survive the ladder (one
    # instance, no re-mint) and the retry count must match the armed ladder.
    # The boot crasher is the established fixture from
    # test_session_wake_matrix_101.py: run.json meta `concurrency: "abc"`
    # makes main() raise a TypeError OUTSIDE its own try, at __main__.
    posts.clear()
    r3 = mk("orcj157-bootcrash", [{"id": "boom", "type": "agent", "goal": "FAILME"}], OWNER)
    meta3 = json.loads((r3 / "run.json").read_text())
    meta3["concurrency"] = "abc"
    (r3 / "run.json").write_text(json.dumps(meta3))
    p3, log3 = spawn(r3)
    rc3 = None
    try:
        rc3 = p3.wait(timeout=30)
    except subprocess.TimeoutExpired:
        p3.kill()
    check("L4 the boot crash exits bounded and non-zero (the net still re-raises)",
          rc3 is not None and rc3 != 0, f"rc={rc3}")
    ex3 = supervisor_classify(r3)
    check("L4 census reads the crash verdict from runner_exit.json, not running",
          str(ex3).startswith("crashed: TypeError:"), f"exit={ex3!r}")
    w3 = [x for x in wakes(r3) if x.get("event") == "run.failed" and x.get("id")]
    crash_ids = {x.get("id") for x in w3}
    crash_posts = [s for s in posts if s["session"] == OWNER["session_id"]]
    check("L4 the crash wake rode the FULL armed ladder: exactly 3 attempts "
          "(1 + the two '1,2' delays), never a one-shot",
          len(crash_posts) == 3, f"posts={crash_posts}")
    check("L4 every attempt carried the SAME Idempotency-Key — one crash-generation key",
          len(crash_ids) == 1 and len({s["idem"] for s in crash_posts}) == 1
          and crash_posts[0]["idem"] in crash_ids,
          f"ids={crash_ids} posts={crash_posts}")
    check("L4 crash ledger: 3 attempt rows undelivered with the typed 502 class, "
          "then the settle row closes the instance (est-sy342.22)",
          len(w3) == 4 and all(x.get("delivered") is False
                               and x.get("error_class") == "http_status"
                               and "502" in str(x.get("error", "")) for x in w3[:3])
          and w3[-1].get("delivered") is None
          and w3[-1].get("error_class") == "retry_exhausted",
          str(w3))

    # ---------- L5 inner scheduler crash: ONE ladder per crash generation ----------
    # zap review B2 round 3 on #749: the inner `except BaseException` net in
    # main() ran its OWN _notify_terminal ladder and re-raised; the __main__
    # net then ran the ladder AGAIN for the same crash-generation key, so a
    # persistent 502 spent 6 POSTs against a 3-attempt budget. The fault is
    # injected on entry to the scheduler loop (before any dispatch) while the
    # runner executes under runpy as __main__ — both nets in play, exactly the
    # production shape (established by the round-2 reviewer probe).
    posts.clear()
    r5 = mk("orcj157-innercrash", [{"id": "never", "type": "agent",
                                    "goal": "not dispatched"}], OWNER)
    child = (
        "import runpy, sys\n"
        "src = sys.argv[1]\n"
        "def trace(frame, event, arg):\n"
        "    if (event == 'call' and frame.f_code.co_name == 'loop'\n"
        "            and frame.f_code.co_filename == src):\n"
        "        sys.settrace(None)\n"
        "        raise RuntimeError('L5 synthetic scheduler fault')\n"
        "    return None\n"
        "sys.argv = [src, 'run', sys.argv[2]]\n"
        "sys.settrace(trace)\n"
        "runpy.run_path(src, run_name='__main__')\n")
    log5 = open(tmp / "innercrash.runner.log", "w")
    p5 = subprocess.Popen([sys.executable, "-c", child, str(ROOT / "wf.py"), r5.name],
                          stdout=log5, stderr=subprocess.STDOUT, env=env(), cwd=str(ROOT))
    rc5 = None
    try:
        rc5 = p5.wait(timeout=30)
    except subprocess.TimeoutExpired:
        p5.kill()
    check("L5 the inner crash exits bounded and non-zero (the re-raise still reaches the caller)",
          rc5 is not None and rc5 != 0, f"rc={rc5}")
    ex5 = supervisor_classify(r5)
    check("L5 census reads the inner crash verdict from runner_exit.json",
          ex5 == "crashed: RuntimeError: L5 synthetic scheduler fault", f"exit={ex5!r}")
    w5 = [x for x in wakes(r5) if x.get("event") == "run.failed" and x.get("id")]
    crash_ids5 = {x.get("id") for x in w5}
    crash_posts5 = [s for s in posts if s["session"] == OWNER["session_id"]]
    check("L5 the crash generation rode exactly the CONFIGURED ladder: 3 POSTs "
          "(1 + the two '1,2' delays) — one net, not inner+outer doubled",
          len(crash_posts5) == 3, f"posts={crash_posts5}")
    check("L5 all attempts share the SAME crash-generation Idempotency-Key, matching the row set",
          len(crash_ids5) == 1 and len({s["idem"] for s in crash_posts5}) == 1
          and crash_posts5[0]["idem"] in crash_ids5,
          f"ids={crash_ids5} posts={crash_posts5}")
    check("L5 ONE ledger row set: 3 attempt rows undelivered with the typed 502 "
          "class, then ONE settle row (est-sy342.22)",
          len(w5) == 4 and all(x.get("delivered") is False
                               and x.get("error_class") == "http_status"
                               and "502" in str(x.get("error", "")) for x in w5[:3])
          and w5[-1].get("delivered") is None
          and w5[-1].get("error_class") == "retry_exhausted",
          str(w5))
    check("L5 the fault preceded dispatch: no node records",
          not list((r5 / "nodes").glob("*.json")))

    # ---------- L1 config legs: the DEFAULT ladder is bounded too ----------
    e_save = os.environ.pop("WF_WAKE_TERMINAL_DELAYS", None)
    try:
        import wf
        d = wf._wake_terminal_retry_delays()
        check("L1e default terminal ladder is (1,3,10,30) — 44 s total sleep cap",
              d == (1.0, 3.0, 10.0, 30.0), str(d))
        os.environ["WF_WAKE_TERMINAL_DELAYS"] = "none"
        check("L1f 'none' disables the grace (single attempt, immediate exit)",
              wf._wake_terminal_retry_delays() == ())
        os.environ["WF_WAKE_TERMINAL_DELAYS"] = "0.5,1"
        check("L1g env ladder parses (comma seconds)",
              wf._wake_terminal_retry_delays() == (0.5, 1.0))
    finally:
        os.environ.pop("WF_WAKE_TERMINAL_DELAYS", None)
        if e_save:
            os.environ["WF_WAKE_TERMINAL_DELAYS"] = e_save
finally:
    shutil.rmtree(tmp, ignore_errors=True)

print(f"\n{checks} checks, {failures} failures")
sys.exit(1 if failures else 0)
