#!/usr/bin/env python3
"""est-obiqe: a slow door spawn overlapping the terminal-handoff fence must not
emit run.resumed / run.done twice for one run.

The fence (wf.py main) releases the run's flock and wf.pid so a racing door
action can either respawn a successor or leave durable state for this process to
re-admit. A door action landing in that window calls _resume_after_action, sees
no live runner after its grace, and spawns a successor. When the spawn is SLOW
(python start-up under load; forced here with a latch before acquire_lock) the
original runner is still in its fence: it sees the new action, re-acquires the
flock, resumes itself, releases the gate, finalizes and exits. The successor
then wins the flock, boots onto the already-finalized run, and — without an
admission guard for terminal verdicts — unlinks runner_exit.json, logs a second
run.resumed and finalizes a second run.done.

Forced shapes (both latches, no wall bets):
  A. the fence holds right after _release_terminal_lock until the test sees the
     successor parked before acquire_lock;
  B. a door-spawned successor (HERMES_WF_SPAWNED_BY == run id) holds before
     acquire_lock until the original runner has exited.

Real runner (staged wf.py run), real fake child, real door act_release.
"""
import importlib.util
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

SOURCE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(Path(__file__).resolve().parent))
from wf_caller_scrub import scrub_caller_identity  # noqa: E402

scrub_caller_identity()
work = Path(tempfile.mkdtemp(prefix="wf-handoff-spawn-race-"))
copy = work / "plugin"
(copy / "tests").mkdir(parents=True)
for f in ("__init__.py", "outcome.py", "park_watch.py", "wf.py", "wfcommon.py",
          "wfstart.py", "plugin.yaml", "orphan_watch.py", "notice_spool.py",
          "wf_notice.py"):
    shutil.copy2(SOURCE / f, copy / f)
for f in ("fake", "fake_hermes.py", "wf_test_isolation.py"):
    shutil.copy2(SOURCE / "tests" / f, copy / "tests" / f)

p = copy / "wf.py"
s = p.read_text()

# A. fence latch: hold after the lock release until the test says go.
needle = "            _release_terminal_lock(run)\n            resume_self = False\n"
assert s.count(needle) == 1
s = s.replace(needle,
              "            _release_terminal_lock(run)\n"
              "            (run / 'a-in-fence').write_text(str(os.getpid()))\n"
              "            _fgo = run / 'a-fence-go'\n"
              "            _fdl = time.monotonic() + 60\n"
              "            while not _fgo.exists() and time.monotonic() < _fdl:\n"
              "                time.sleep(0.02)\n"
              "            resume_self = False\n")

# B. successor latch: a door-spawned boot holds before acquire_lock.
needle2 = "    acquire_lock(run)\n    # This run belongs to the home"
assert s.count(needle2) == 1
s = s.replace(needle2,
              "    if _spawned_by == run_id and (run / 'a-slow-boot').exists():\n"
              "        (run / 'a-successor-stalled').write_text(str(os.getpid()))\n"
              "        _sgo = run / 'a-successor-go'\n"
              "        _sdl = time.monotonic() + 60\n"
              "        while not _sgo.exists() and time.monotonic() < _sdl:\n"
              "            time.sleep(0.02)\n"
              "    acquire_lock(run)\n"
              "    # This run belongs to the home")
p.write_text(s)

run = work / "workflows" / "handoff-spawn-race"
run.mkdir(parents=True)
graph = {"name": "probe", "nodes": [
    {"id": "a", "type": "agent", "goal": "R19BOUNDARY step"},
    {"id": "g", "type": "gate", "after": ["a"], "question": "go?",
     "options": ["go", "no"]}]}
(run / "graph.json").write_text(json.dumps(graph))
(run / "run.json").write_text(json.dumps({"hermes_bin": str(copy / "tests" / "fake")}))
(run / "a-slow-boot").write_text("1")   # the door-spawned successor will hold

env = dict(os.environ, HERMES_HOME=str(work), WF_RUNS_ROOT=str(work / "workflows"),
           HERMES_WF_HERMES_BIN=str(copy / "tests" / "fake"),
           FAKE_LOG=str(work / "fake.log"))
for k in ("API_SERVER_KEY", "API_SERVER_HOST", "API_SERVER_PORT",
          "HERMES_WF_RUN_DIR", "HERMES_WF_RUN_ID", "WF_RUN_ID"):
    env.pop(k, None)
proc = subprocess.Popen([sys.executable, str(copy / "wf.py"), "run", run.name],
                        cwd=copy, env=env, stdout=subprocess.PIPE,
                        stderr=subprocess.STDOUT, text=True)


def wait_file(path, timeout=30.0):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if path.exists():
            return True
        if proc.poll() is not None:
            return False
        time.sleep(0.02)
    return False


def dead(pid):
    try:
        st = Path(f"/proc/{pid}/stat").read_text()
    except OSError:
        return True
    return st.rsplit(")", 1)[1].split()[0] == "Z"


checks = {}
try:
    assert wait_file(run / "a-in-fence", 25), (
        "runner never reached the terminal-handoff fence; rc="
        f"{proc.poll()} out={(proc.stdout.read() if proc.poll() is not None else '')[-400:]}")
    os.environ.update({k: env[k] for k in
                       ("HERMES_HOME", "WF_RUNS_ROOT", "HERMES_WF_HERMES_BIN", "FAKE_LOG")})
    sys.path.insert(0, str(copy)); sys.path.insert(0, str(copy / "tests"))
    spec = importlib.util.spec_from_file_location("race_door", copy / "__init__.py")
    assert spec is not None and spec.loader is not None
    door = importlib.util.module_from_spec(spec); spec.loader.exec_module(door)
    import wf_test_isolation
    wf_test_isolation.install(door)

    released = {}

    def _release():
        try:
            released["res"] = door.act_release({"run_id": run.name,
                                                "gate_id": "g", "answer": "go"})
        except Exception as e:      # the reply is checked below
            released["err"] = f"{type(e).__name__}: {e}"

    th = threading.Thread(target=_release, daemon=True)
    th.start()
    # The door's 0.75 s grace expires while the fence is latched; it spawns a
    # successor which parks on a-slow-boot before reaching acquire_lock.
    assert wait_file(run / "a-successor-stalled", 20), (
        f"door never spawned a stalled successor (reply={released})")
    succ_pid = int((run / "a-successor-stalled").read_text().strip())
    # Let the original runner continue: it re-admits on the durable answer.
    (run / "a-fence-go").write_text("go")
    out = proc.communicate(timeout=40)[0]
    # Now release the successor; it boots onto whatever the original left.
    (run / "a-successor-go").write_text("go")
    th.join(30)
    end = time.monotonic() + 30
    while time.monotonic() < end and not dead(succ_pid):
        time.sleep(0.05)

    ev = [json.loads(x)["event"] for x in
          (run / "events.jsonl").read_text().splitlines() if x.strip()]
    rx = json.loads((run / "runner_exit.json").read_text())
    checks = {
        "door release accepted": bool((released.get("res") or {}).get("ok")),
        "run.resumed exactly once": ev.count("run.resumed") == 1,
        "run.done exactly once": ev.count("run.done") == 1,
        "gate released once": ev.count("gate.released") == 1,
        "runner exited done": rx.get("reason") == "done",
        "successor retired": dead(succ_pid),
    }
    for name, ok in checks.items():
        print(("PASS " if ok else "FAIL ") + name)
    if not all(checks.values()):
        print("events", ev)
        print("reply", json.dumps(released)[:400])
        print("runner_exit", rx)
        print("runner tail", out[-500:])
        print("successor log tail",
              (run / "runner.log").read_text()[-1200:] if (run / "runner.log").exists() else "")
        raise SystemExit(1)
    print(f"ALL PASS ({len(checks)})")
finally:
    for nm in ("a-fence-go", "a-successor-go"):
        try: (run / nm).write_text("go")
        except OSError: pass
    if proc.poll() is None:
        proc.kill(); proc.wait(timeout=5)
