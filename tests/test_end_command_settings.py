#!/usr/bin/env python3
"""Run-end command: `settings.end_command` starts one command per run end.

est-t0pxi.22 — one generic plugin setting. When a run is over (done, failed,
partial, stopped) the runner starts the operator's command once, with one JSON
object of run facts on stdin: {engine, run_id, name, lane_key, team, owner,
state, root, at}. Off when unset. The plugin knows nothing about what the
command does with the facts.

Legs (each drives the real runner over a fixture child CLI, no provider):
  OFF      no setting: no claim dir, no end_command event, the verdict bytes
           and the exit code are what they were before the setting existed
  DONE     one claim for the end; every fact read back against run.json and
           runner_exit.json (at is the verdict's own at); the bytes the
           command read on stdin are the canonical facts object; the command
           runs with the verdict already on disk
  FAILED / STOPPED / PARTIAL   the other three end states, one claim each
  HANG     a command that never exits is killed at the limit; the run still
           finishes inside the bound; the claim records the timeout
  EXIT3    a command that fails: claim failed with rc, the run's verdict and
           exit code untouched, the command's own stderr kept beside the claim
  MISSING  a program that does not exist: claim failed naming the spawn error
  PENDING  the runner reached its end while another process held the run's
           claim lock (the state a runner killed between the end and the call
           leaves): the claim stays pending, the next runner boot settles it
           with the SAME facts bytes, and only once
  KILLED   the runner is SIGKILLed while its command is in flight: the claim
           stays started; the next boot re-drives it with the SAME bytes
  AGAIN    a failed run redriven and ended again: a second claim, a second at
  NOEND    a claim whose runner died before the verdict landed: left alone,
           never called (it was not an end)
  RACE     two processes sweeping one pending claim: one invocation
"""
import fcntl
import json
import os
import signal
import subprocess
import sys
import tempfile
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
BUILD = Path(os.environ.get("WF_TEST_BUILD") or HERE.parent)
sys.path.insert(0, str(BUILD))
import wfcommon  # noqa: E402

ok = True


def check(label, cond, detail=""):
    global ok
    print(("PASS " if cond else "FAIL ") + label
          + ("  " + str(detail)[:400] if not cond and detail else ""))
    ok = ok and bool(cond)


CHILD = r'''
import json, os, sys
a = sys.argv[1:]
if '--query-file' not in a:
    sys.exit(0)
q = open(a[a.index('--query-file') + 1]).read()
ok_file = os.environ.get('STUB_OK_FILE', '')
if 'FAILME' in q and not (ok_file and os.path.exists(ok_file)):
    print("Unknown provider 'invalid_fixture_route'", flush=True)
    sys.exit(1)
print('```json\n{"result":"ok"}\n```', flush=True)
'''

BILLER = r'''
import json, sqlite3, os, sys
a = sys.argv[1:]
title = a[a.index('--continue') + 1] if '--continue' in a else ''
db = os.path.join(os.environ['HERMES_HOME'], 'state.db')
c = sqlite3.connect(db)
c.execute('CREATE TABLE IF NOT EXISTS sessions (title TEXT, model TEXT, '
          'input_tokens INTEGER, output_tokens INTEGER, cache_read_tokens INTEGER, '
          'reasoning_tokens INTEGER, api_call_count INTEGER, tool_call_count INTEGER, '
          'estimated_cost_usd REAL, last_activity_at TEXT, last_activity_description TEXT, '
          'ended_at TEXT, started_at TEXT)')
c.execute('INSERT INTO sessions (title, model, input_tokens, output_tokens, '
          'api_call_count, tool_call_count, started_at) VALUES (?,?,1000,0,1,1,'
          '"2026-12-31T00:00:00")', (title, 'test-model'))
c.commit(); c.close()
print('```json\n{"result":"ok"}\n```', flush=True)
'''

# The end command: appends one JSON line {pid, argv, found: runner_exit.json
# present?, stdin} to the log file named in argv[1]; switches on argv[2]:
#   "" -> exit 0     "sleep" -> never exits (until killed)
#   "exit3" -> stderr + exit 3
CMD = r'''
import json, os, sys, time
log, mode = sys.argv[1], (sys.argv[2] if len(sys.argv) > 2 else "")
run = os.getcwd()
row = {"pid": os.getpid(), "verdict_on_disk": os.path.exists(os.path.join(run, "runner_exit.json")),
       "stdin": sys.stdin.read()}
with open(log, "a") as fh:
    fh.write(json.dumps(row) + "\n")
if mode == "sleep":
    time.sleep(30)
if mode == "exit3":
    print("recorder says no", file=sys.stderr)
    sys.exit(3)
print("recorded")
'''

FIX = None


class Fixture:
    """One temp home + runs root + child stub; a fresh one per leg."""

    def __init__(self, end_command=None, timeout_s=None):
        self.tmp = tempfile.TemporaryDirectory(prefix="wf-endcmd-")
        self.home = Path(self.tmp.name)
        self.runs = self.home / "runs"
        self.runs.mkdir()
        self.stub = self.home / "child.py"
        self.stub.write_text(f"#!{sys.executable}\n" + CHILD)
        self.stub.chmod(0o755)
        self.cmd = self.home / "endcmd.py"
        self.cmd.write_text(f"#!{sys.executable}\n" + CMD)
        self.cmd.chmod(0o755)
        self.log = self.home / "calls.jsonl"
        self.set_command(end_command)
        self.env = {k: v for k, v in os.environ.items()
                    if not k.startswith(("HERMES_WF_", "HERMES_SESSION_", "HERMES_UI_SESSION_"))
                    and k not in ("WF_TEST_BUILD", "HERMES_HOME", "WF_RUNS_ROOT",
                                  "PYTHONPATH", "WF_END_COMMAND_TIMEOUT_S")}
        self.env.update(HERMES_HOME=str(self.home), WF_RUNS_ROOT=str(self.runs),
                        HERMES_WF_HERMES_BIN=str(self.stub), WORKFLOW_MAX_SEATS="0",
                        WORKFLOW_CHILD_MANAGED="0")
        if timeout_s is not None:
            self.env["WF_END_COMMAND_TIMEOUT_S"] = str(timeout_s)

    def set_command(self, argv):
        cfg = self.home / "config.yaml"
        if argv is None:
            cfg.write_text("plugins:\n  entries:\n    hermes-workflows:\n"
                           "      settings: {}\n")
        else:
            cfg.write_text("plugins:\n  entries:\n    hermes-workflows:\n      settings:\n"
                           "        end_command: " + json.dumps(list(argv)) + "\n")

    def make(self, rid, nodes=None, name=None, extra=None):
        r = self.runs / rid
        (r / "nodes").mkdir(parents=True)
        (r / "gates").mkdir()
        nodes = nodes or [{"id": "work", "type": "agent", "goal": "OK", "timeout": 20}]
        (r / "graph.json").write_text(json.dumps({"name": name or rid, "nodes": nodes}))
        meta = {"hermes_bin": str(self.stub), "concurrency": 1, "node_timeout": 20,
                "retry_backoff": [0], "retry_budget": 0, "name": name or rid,
                "team": "team-x", "lane_key": "team-x/lane-y",
                "owner": {"session_id": "local-sess-1", "platform": "local"}}
        meta.update(extra or {})
        (r / "run.json").write_text(json.dumps(meta))
        return r

    def boot(self, rid, timeout=60):
        return subprocess.run([sys.executable, str(BUILD / "wf.py"), "run", rid],
                              env=self.env, capture_output=True, text=True,
                              timeout=timeout)

    def popen(self, rid):
        return subprocess.Popen([sys.executable, str(BUILD / "wf.py"), "run", rid],
                                env=self.env, stdout=subprocess.PIPE,
                                stderr=subprocess.PIPE, text=True)

    def calls(self):
        if not self.log.exists():
            return []
        return [json.loads(x) for x in self.log.read_text().splitlines() if x.strip()]

    def claims(self, r):
        d = r / "end_command"
        return sorted(d.glob("*.json")) if d.is_dir() else []

    def claim(self, r, name=None):
        cs = self.claims(r)
        return wfcommon.jload(cs[0] if name is None else r / "end_command" / name)

    def events(self, r, prefix="end_command"):
        try:
            rows = [json.loads(x) for x in (r / "events.jsonl").read_text().splitlines()]
        except OSError:
            return []
        return [e for e in rows if str(e.get("event", "")).startswith(prefix)]


def payload_of(facts):
    return wfcommon.end_command_payload(facts).decode()


# ---------------- OFF: no setting, nothing changes ----------------
fx = Fixture(end_command=None)
r = fx.make("off-run")
p = fx.boot("off-run")
check("OFF run ends done unchanged", p.returncode == 0 and "WORKFLOW_DONE off-run" in p.stdout,
      p.stdout[-200:] + p.stderr[-200:])
check("OFF no claim directory is created", not (r / "end_command").exists())
check("OFF no end_command event is written", fx.events(r) == [], fx.events(r))
check("OFF no command is invoked", fx.calls() == [])

# ---------------- DONE: one claim, facts read back ----------------
fx = Fixture()
fx.set_command([str(fx.cmd), str(fx.log)])
r = fx.make("done-run", name="done-name")
p = fx.boot("done-run")
check("DONE run ends done", p.returncode == 0 and "WORKFLOW_DONE done-run" in p.stdout,
      p.stdout[-200:] + p.stderr[-200:])
cs = fx.claims(r)
check("DONE exactly one claim file for the end", len(cs) == 1, [c.name for c in cs])
cl = fx.claim(r)
facts = cl.get("facts") or {}
ex = wfcommon.jload(r / "runner_exit.json") or {}
check("DONE claim settled finished rc 0 in one attempt",
      cl.get("phase") == "finished" and cl.get("rc") == 0 and cl.get("attempts") == 1, cl)
check("DONE facts are the contract fields, read back against the run's own records",
      facts == {"engine": "2.9", "run_id": "done-run", "name": "done-name",
                "lane_key": "team-x/lane-y", "team": "team-x", "owner": "local-sess-1",
                "state": "done", "root": str(r), "at": ex.get("at")},
      {"facts": facts, "exit_at": ex.get("at")})
calls = fx.calls()
check("DONE the command ran once", len(calls) == 1, len(calls))
check("DONE the command read the canonical facts bytes on stdin",
      bool(calls) and calls[0]["stdin"] == payload_of(facts), calls[:1])
check("DONE the verdict was already committed when the command ran",
      bool(calls) and calls[0]["verdict_on_disk"] is True, calls[:1])
evs = fx.events(r)
check("DONE end_command.started + end_command.finished logged once each",
      [e["event"] for e in evs] == ["end_command.started", "end_command.finished"], evs)
check("DONE the claim's log keeps the command's output",
      (cs[0].with_suffix(".log")).read_text().strip() == "recorded"
      if cs and cs[0].with_suffix(".log").exists() else False)

# ---------------- FAILED ----------------
fx = Fixture()
fx.set_command([str(fx.cmd), str(fx.log)])
r = fx.make("failed-run", nodes=[{"id": "work", "type": "agent", "goal": "FAILME", "timeout": 20}])
p = fx.boot("failed-run")
cl = fx.claim(r)
check("FAILED run ends failed", "WORKFLOW_FAILED" in p.stdout, p.stdout[-200:])
check("FAILED one finished claim with state failed",
      cl.get("phase") == "finished" and (cl.get("facts") or {}).get("state") == "failed", cl)
check("FAILED the command ran once", len(fx.calls()) == 1, len(fx.calls()))

# ---------------- STOPPED ----------------
fx = Fixture()
fx.set_command([str(fx.cmd), str(fx.log)])
r = fx.make("stopped-run")
(r / "stop.request").write_text("1")
p = fx.boot("stopped-run")
cl = fx.claim(r)
check("STOPPED run ends stopped", "WORKFLOW_STOPPED" in p.stdout, p.stdout[-200:])
check("STOPPED one finished claim with state stopped",
      cl.get("phase") == "finished" and (cl.get("facts") or {}).get("state") == "stopped", cl)

# ---------------- PARTIAL (RunBudget close) ----------------
fx = Fixture()
fx.set_command([str(fx.cmd), str(fx.log)])
biller = fx.home / "biller.py"
biller.write_text(f"#!{sys.executable}\n" + BILLER)
biller.chmod(0o755)
r = fx.make("partial-run", nodes=[
    {"id": "fo", "type": "agent", "goal": "item {n}", "budget": {"tokens": 1000},
     "fanout": {"items": [{"n": 0}, {"n": 1}]}}], extra={"hermes_bin": str(biller),
                                                         "item_concurrency": 1})
p = fx.boot("partial-run")
cl = fx.claim(r)
check("PARTIAL run ends partial", "WORKFLOW_PARTIAL" in p.stdout, p.stdout[-300:])
check("PARTIAL one finished claim with state partial",
      cl.get("phase") == "finished" and (cl.get("facts") or {}).get("state") == "partial", cl)

# ---------------- HANG: killed at the limit, run still ends ----------------
fx = Fixture(timeout_s=1)
fx.set_command([str(fx.cmd), str(fx.log), "sleep"])
r = fx.make("hang-run")
t0 = time.monotonic()
p = fx.boot("hang-run")
took = time.monotonic() - t0
cl = fx.claim(r)
check("HANG the run ends done inside the bound (< 25 s)", "WORKFLOW_DONE hang-run" in p.stdout
      and took < 25, f"took={took:.1f} {p.stdout[-160:]}")
check("HANG the command was killed at the limit: claim failed with timeout",
      cl.get("phase") == "failed" and "timeout" in (cl.get("error") or "")
      and cl.get("rc") is None, cl)
check("HANG the timeout is on the run's event log",
      any(e["event"] == "end_command.failed" and "timeout" in (e.get("error") or "")
          for e in fx.events(r)), fx.events(r))
check("HANG the run's own verdict is untouched",
      (wfcommon.jload(r / "runner_exit.json") or {}).get("outcome") == "done")

# ---------------- EXIT3: a failing command does not fail the run ----------------
fx = Fixture()
fx.set_command([str(fx.cmd), str(fx.log), "exit3"])
r = fx.make("exit3-run")
p = fx.boot("exit3-run")
cl = fx.claim(r)
check("EXIT3 the run still ends done, exit 0", p.returncode == 0
      and "WORKFLOW_DONE exit3-run" in p.stdout, p.stdout[-200:])
check("EXIT3 the claim records rc 3 and the failure",
      cl.get("phase") == "failed" and cl.get("rc") == 3 and cl.get("error") == "exit 3", cl)
logs = list((r / "end_command").glob("*.log"))
check("EXIT3 the command's stderr is kept beside the claim",
      bool(logs) and "recorder says no" in logs[0].read_text(), [str(x) for x in logs])
check("EXIT3 one failed call, no retry", len(fx.calls()) == 1, len(fx.calls()))

# ---------------- MISSING: a program that is not there ----------------
fx = Fixture()
fx.set_command([str(fx.home / "no-such-program"), "--flag"])
r = fx.make("missing-run")
p = fx.boot("missing-run")
cl = fx.claim(r)
check("MISSING the run still ends done, exit 0", p.returncode == 0
      and "WORKFLOW_DONE missing-run" in p.stdout, p.stdout[-200:])
check("MISSING the claim names the spawn failure",
      cl.get("phase") == "failed" and "spawn" in (cl.get("error") or "")
      and "FileNotFoundError" in (cl.get("error") or ""), cl)

# ---------------- PENDING: end reached, lock held elsewhere ----------------
fx = Fixture()
fx.set_command([str(fx.cmd), str(fx.log)])
r = fx.make("pending-run")
d = r / "end_command"
d.mkdir()
lock_fh = open(d / ".lock", "a+")
fcntl.flock(lock_fh.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
p = fx.boot("pending-run")            # the runner ends; its sweep finds the lock held
cl = fx.claim(r)
check("PENDING run ended done", "WORKFLOW_DONE pending-run" in p.stdout, p.stdout[-200:])
check("PENDING claim left pending and no command ran while the lock was held",
      cl.get("phase") == "pending" and fx.calls() == [], cl)
at0 = (cl.get("facts") or {}).get("at")
fcntl.flock(lock_fh.fileno(), fcntl.LOCK_UN)
lock_fh.close()
other = fx.make("other-run", nodes=[{"id": "g", "type": "gate", "question": "go?",
                                     "options": ["yes"]}])
p2 = fx.boot("other-run")             # any runner boot on the host is the sweep
cl = fx.claim(r)
check("PENDING the next runner boot settles it with the SAME facts bytes",
      cl.get("phase") == "finished" and len(fx.calls()) == 1
      and fx.calls()[0]["stdin"] == payload_of(cl.get("facts") or {})
      and (cl.get("facts") or {}).get("at") == at0, {"claim": cl, "calls": fx.calls()[:1]})
p3 = fx.boot("other-run")
check("PENDING settled once: a further boot runs nothing more",
      p3.returncode == 0 and len(fx.calls()) == 1, len(fx.calls()))

# ---------------- KILLED: runner dies while the command is in flight ----------------
fx = Fixture(timeout_s=40)
fx.set_command([str(fx.cmd), str(fx.log), "sleep"])
r = fx.make("killed-run")
proc = fx.popen("killed-run")
deadline = time.monotonic() + 30
started = None
while time.monotonic() < deadline:
    cs = fx.claims(r)
    if cs:
        j = wfcommon.jload(cs[0]) or {}
        if j.get("phase") == "started" and fx.calls():
            started = j
            break
    if proc.poll() is not None:
        break
    time.sleep(0.05)
check("KILLED the runner reached its end and started the command", bool(started), started)
if started:
    os.kill(proc.pid, signal.SIGKILL)
    proc.wait(timeout=10)
cs = fx.claims(r)
first = wfcommon.jload(cs[0]) if cs else {}
check("KILLED the claim stayed started (the runner died before settling it)",
      first.get("phase") == "started", first)
first_bytes = fx.calls()[0]["stdin"] if fx.calls() else ""
fx.set_command([str(fx.cmd), str(fx.log)])      # a fast command for the settle
fx.make("settle-run", nodes=[{"id": "g", "type": "gate", "question": "go?",
                              "options": ["yes"]}])
p = fx.boot("settle-run")
last = wfcommon.jload(cs[0]) if cs else {}
check("KILLED the next boot re-drives it with the SAME facts bytes and settles it",
      last.get("phase") == "finished" and len(fx.calls()) == 2
      and fx.calls()[1]["stdin"] == first_bytes, {"claim": last, "n": len(fx.calls())})
check("KILLED the re-drive is a second attempt on the same claim",
      last.get("attempts") == 2, last)
try:                                   # the killed runner's command outlived it: take it down
    os.kill(int(fx.calls()[0]["pid"]), signal.SIGKILL)
except Exception:
    pass

# ---------------- AGAIN: redriven and ended again -> a second claim ----------------
fx = Fixture()
fx.set_command([str(fx.cmd), str(fx.log)])
okf = fx.home / "child-ok"
fx.env["STUB_OK_FILE"] = str(okf)
fx.make("again-run", nodes=[{"id": "work", "type": "agent", "goal": "FAILME", "timeout": 20}])
r = fx.runs / "again-run"
p = fx.boot("again-run")
check("AGAIN first end is failed with one claim", "WORKFLOW_FAILED" in p.stdout
      and len(fx.claims(r)) == 1, p.stdout[-200:])
time.sleep(1.1)                       # a distinct second of the end time
okf.write_text("go")                  # the same graph, the child now succeeds
cli = subprocess.run([sys.executable, str(BUILD / "wf.py"), "redrive", "again-run"],
                     env=fx.env, capture_output=True, text=True, timeout=120)
deadline = time.monotonic() + 60
status = ""
while time.monotonic() < deadline:      # the redrive runner settles its end in its own process
    st = wfcommon.run_state(r, telemetry=False)
    status = (st or {}).get("status") or ""
    cs_now = fx.claims(r)
    if (status in ("done", "failed") and len(cs_now) >= 2
            and all((wfcommon.jload(c) or {}).get("phase") in ("finished", "failed")
                    for c in cs_now) and len(fx.calls()) >= 2):
        break
    time.sleep(0.2)
cs = fx.claims(r)
ats = sorted((wfcommon.jload(c) or {}).get("facts", {}).get("at") for c in cs)
states = sorted((wfcommon.jload(c) or {}).get("facts", {}).get("state") for c in cs)
check("AGAIN second end is done", cli.returncode == 0 and status == "done",
      cli.stdout[-200:] + cli.stderr[-200:] + status)
check("AGAIN two claims: one per end, with different at and different states",
      len(cs) == 2 and len(set(ats)) == 2 and states == ["done", "failed"], {"ats": ats, "states": states})
check("AGAIN two invocations, one per end", len(fx.calls()) == 2, len(fx.calls()))

# ---------------- NOEND: a claim whose verdict never landed fires nothing ----------------
fx = Fixture()
fx.set_command([str(fx.cmd), str(fx.log)])
r = fx.make("noend-run")
facts = wfcommon.end_command_facts(r, "done", "2026-12-31T06:00:00+00:00")
claim = wfcommon.end_command_claim_write(r, facts)     # the runner died before the verdict
p = fx.boot("noend-run")                               # this boot ends the run for real
first = wfcommon.jload(claim)
other_claims = [c for c in fx.claims(r) if c != claim]
check("NOEND the real end ran its own command once", len(fx.calls()) == 1
      and len(other_claims) == 1, {"calls": len(fx.calls()), "claims": [c.name for c in fx.claims(r)]})
check("NOEND the uncommitted claim is left alone, never called",
      first.get("phase") == "pending", first)

# ---------------- RACE: two processes sweeping one pending claim ----------------
fx = Fixture()
fx.set_command([str(fx.cmd), str(fx.log)])
r = fx.make("race-run")
d = r / "end_command"
d.mkdir()
lock_fh = open(d / ".lock", "a+")
fcntl.flock(lock_fh.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
p = fx.boot("race-run")                # ends; the claim stays pending under the held lock
fcntl.flock(lock_fh.fileno(), fcntl.LOCK_UN)
lock_fh.close()
claim = fx.claims(r)[0]
check("RACE setup: one pending claim matching the verdict, nothing called yet",
      wfcommon.jload(claim).get("phase") == "pending" and fx.calls() == [], wfcommon.jload(claim))
sweep = ("import sys; sys.path.insert(0, sys.argv[1]); import wfcommon; "
         "wfcommon.end_command_sweep(sys.argv[2])")
procs = [subprocess.Popen([sys.executable, "-c", sweep, str(BUILD), str(r)], env=fx.env,
                          stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
         for _ in range(2)]
for pr in procs:
    pr.wait(timeout=60)
cl = wfcommon.jload(claim)
check("RACE two sweeps of one pending claim: one invocation, claim finished",
      cl.get("phase") == "finished" and len(fx.calls()) == 1, {"claim": cl, "n": len(fx.calls())})

print(("PASS" if ok else "FAIL") + " end_command_settings")
sys.exit(0 if ok else 1)
