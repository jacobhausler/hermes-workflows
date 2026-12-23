#!/usr/bin/env python3
"""wait-poll gate (perf lane, measured on 2.4.1): `wait` must notice a finished
run within a fraction of a second of its exit receipt landing — not at the next
fixed 2 s tick — WITHOUT deriving the read model more often than the base 2 s
cadence on a quiet wait.

The base loop was `run_state(r)` + `time.sleep(2)`: a completed short run cost
the waiting agent up to 2 s of dead air (measured detection gap median 1.96 s /
worst 2.19 s after runner_exit.json appeared), and a long wait paid ~17 ms +
one lock-probe child per tick inside the gateway. The gate keeps the base
decision block byte-identical (every verdict still stands on ONE full
run_state read — the A2 one-read law) but a tick costs one stat of the run's
exit receipt, a full read happens when the receipt moved or when the 2 s
BACKSTOP (the base loop's own cadence) is due, and the tick gaps back off
0.1 → 0.4 s so the receipt is noticed sub-second at ANY point in the wait.

Pinned here:
  (1) a completed short run is reported by `wait` well under 1 s after its exit
      receipt lands. The leg puts the receipt inside the wait's first full read,
      so the finish has the same phase however long the runner takes; the base
      loop then always owes its whole 2 s sleep before the next read.
  (2) a long wait on a quiet run performs no more full door-level derivations
      than the 2 s cadence would (the ticks are stats, not derivations).

Real runner + fake child, nothing mocked inside the engine; HERMES_HOME and
WF_RUNS_ROOT pinned to a mkdtemp home OUTSIDE the checkout (#651 residency
rule — in a linked worktree every in-repo path is volatile). No owner session
is ever stamped: the runs carry no route, so no wake leaves the machine.
"""
import importlib.util, json, os, shutil, signal, sys, tempfile, time
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(ROOT))
HOME = Path(tempfile.mkdtemp(prefix="wf-home-waitgate-")).resolve()
os.environ["HERMES_HOME"] = str(HOME)
os.environ["WF_RUNS_ROOT"] = str(HOME / "workflows")   # #71: the env pin, with wf_test_isolation below
(HOME / "workflows").mkdir(parents=True, exist_ok=True)

held = HOME / "finish.held"     # the finish child is blocked, waiting for release
release = HOME / "finish.release"
quiet = HOME / "quiet.held"     # the quiet child blocks until cleanup
release2 = HOME / "quiet.release"
fake = HOME / "fake-waitgate"
fake.write_text(f"""#!/usr/bin/env python3
import json, sys, time
from pathlib import Path

args = sys.argv[1:]
if '--query-file' not in args:
    sys.exit(0)
prompt = Path(args[args.index('--query-file') + 1]).read_text()
if 'WAITGATE-FINISH' in prompt:
    Path({str(held)!r}).touch()
    rel = Path({str(release)!r})
    limit = time.monotonic() + 60
    while not rel.is_file() and time.monotonic() < limit:
        time.sleep(.05)
    answer = {{'result': 'released'}}
elif 'WAITGATE-QUIET' in prompt:
    Path({str(quiet)!r}).touch()
    rel = Path({str(release2)!r})
    limit = time.monotonic() + 120
    while not rel.is_file() and time.monotonic() < limit:
        time.sleep(.05)
    answer = {{'result': 'quiet-released'}}
else:
    sys.exit(0)
print('```json\\n' + json.dumps(answer) + '\\n```', flush=True)
""")
fake.chmod(0o755)
os.environ["HERMES_WF_HERMES_BIN"] = str(fake)

spec = importlib.util.spec_from_file_location("doorwg", ROOT / "__init__.py")
door = importlib.util.module_from_spec(spec); spec.loader.exec_module(door)
import wf_test_isolation as _iso71; _iso71.install(door)  # #71 r5: pin settings.runs_root alongside the env

fails = 0
def check(label, cond, detail=""):
    global fails
    print(("PASS " if cond else "FAIL ") + label + (f"  [{detail}]" if detail and not cond else ""))
    fails += 0 if cond else 1

def wait_until(fn, timeout=40, step=0.25):
    """Poll fn() until truthy or the timeout; returns the last value."""
    deadline = time.monotonic() + timeout
    val = None
    while time.monotonic() < deadline:
        val = fn()
        if val:
            return val
        time.sleep(step)
    return val

def runner_is_gone(run):
    """True once the runner process is dead (the door's own liveness primitive);
    SIGKILL the stamped pid as a last resort so the test never leaks a process."""
    for _ in range(120):
        if not door._common.runner_alive(run):
            return True
        time.sleep(0.25)
    try:
        pid = int((run / "wf.pid").read_text().strip())
        os.kill(pid, signal.SIGKILL)
    except (OSError, ValueError):
        pass
    for _ in range(20):
        if not door._common.runner_alive(run):
            return True
        time.sleep(0.25)
    return False

# ---- (1) a completed short run is reported well under 1 s after it finishes ----
graph = {"name": "wg-finish", "nodes": [
    {"id": "a", "type": "agent", "goal": "WAITGATE-FINISH the short run"}]}
rid = door.act_run({"graph": graph, "name": "wg-finish"})["run_id"]
run = door.run_dir(rid)
st = wait_until(lambda: door.act_status({"run_id": rid}).get("status") == "running"
                and held.is_file())
check("setup: the finish child is blocked and the run is running",
      st and held.is_file(), json.dumps(st or {})[:200])

# est-7ub5o: this leg used to release the child 0.25 s into the wait and bet that
# the runner finalizes within 1.2 s; a loaded runner took 6.3 s (red run 2790
# shard 2: C-T=6.50 s against the 1.45 s window, R-T=6.92 s against 1.75 s).
# The order is now the leg's own: the wait's FIRST full read answers "running",
# and before the loop sees that answer the child is released and the exit
# receipt lands. That read provably cannot have seen the finish, and everything
# after it is the polling path only, at one fixed phase of the 2 s cadence on
# any machine. Forced with a 5 s finalize stall: base red, this leg green.
after_receipt = []   # sleeps already asked for when the receipt landed
real_run_state = door.run_state
def finish_behind_first_read(r, *a, **k):
    seen = real_run_state(r, *a, **k)
    if not after_receipt and sys._getframe(1).f_code.co_name == "act_wait":
        release.touch()
        if (seen or {}).get("status") == "running" and wait_until(
                (run / "runner_exit.json").exists, timeout=120, step=0.01):
            after_receipt.append(len(asked))
    return seen
door.run_state = finish_behind_first_read
try:
    with _iso71.asked_sleep(door) as asked:
        res = door.act_wait({"run_id": rid, "timeout": 200})
finally:
    door.run_state = real_run_state
    release.touch()
check("the run completed and wait returned the done payload",
      res.get("status") == "done"
      and (res.get("nodes") or {}).get("a", {}).get("output") == {"result": "released"},
      json.dumps(res)[:300])
check("phase: the exit receipt landed behind the wait's first full read, which said running",
      len(after_receipt) == 1)
if after_receipt:
    # The literal metric, in the seconds the wait itself asked to sleep between
    # the receipt and its return. The gate notices the receipt at the next tick
    # (0.1 s); the base loop, or a gate that lost its receipt trigger, owes 2 s.
    owed = sum(asked[after_receipt[0]:])
    check(f"wait reported the finished run well under 1 s after the receipt landed "
          f"({owed:.2f}s asked < 0.8)", owed < 0.8, f"asked={asked}")
# cleanup: the done verdict lets the runner exit on its own; SIGKILL is the
# last resort so a failing assertion never leaks the process.
check("cleanup: the runner exited on its own after the done verdict",
      runner_is_gone(run))

# ---- (2) a long wait on a quiet run derives no more than the 2 s cadence ----
graph2 = {"name": "wg-quiet", "nodes": [
    {"id": "a", "type": "agent", "goal": "WAITGATE-QUIET the long wait"}]}
rid2 = door.act_run({"graph": graph2, "name": "wg-quiet"})["run_id"]
run2 = door.run_dir(rid2)
st2 = wait_until(lambda: door.act_status({"run_id": rid2}).get("status") == "running"
                 and quiet.is_file())
check("setup: the quiet child is blocked and the run is running",
      st2 and quiet.is_file(), json.dumps(st2 or {})[:200])

# Count EVERY door-level run_state derivation the wait performs (loop reads +
# the entry resolve + the return status read — the same global the loop calls).
# Bound: the base 2 s cadence over an 8 s timeout yields at most
# floor(8/2)+1 = 5 loop reads (reads are >=2 s apart) + 1 entry resolve + 1
# return resolve = 7; the gate adds ZERO on a quiet run because a tick is a
# stat, not a derivation. 9 = 7 + 2 of margin.
calls = []
real_run_state = door.run_state
def counting_run_state(r, *a, **k):
    calls.append(time.monotonic())
    return real_run_state(r, *a, **k)
door.run_state = counting_run_state
try:
    T2 = time.monotonic()
    res2 = door.act_wait({"run_id": rid2, "timeout": 8})
    R2 = time.monotonic()
finally:
    door.run_state = real_run_state
    release2.touch()
check("the long wait yielded the timeout note (it actually waited)",
      res2.get("status") == "running" and "still running" in (res2.get("note") or ""),
      json.dumps(res2)[:200])
check(f"the wait covered its timeout (R2-T2={R2-T2:.1f}s >= 7.5)", R2 - T2 >= 7.5,
      f"R2-T2={R2-T2:.1f}s")
check(f"a quiet 8 s wait performed no more full derivations than the 2 s cadence "
      f"would ({len(calls)} <= 9)", 3 <= len(calls) <= 9, f"derivations={len(calls)}")
check("cleanup: the quiet runner exited after the release", runner_is_gone(run2))

print(f"\n{'ALL PASS' if not fails else str(fails) + ' FAILURES'} "
      f"(test_wait_receipt_gate)")
shutil.rmtree(HOME, ignore_errors=True)
sys.exit(1 if fails else 0)
