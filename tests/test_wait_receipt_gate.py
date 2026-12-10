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
  (1) a completed short run is reported by `wait` well under 1 s after it
      finishes, with the finish phase controlled by a release-gated fake child
      (generous margins, not flaky); the base loop fails the same assertions
      (its second read lands ~2.05 s after the wait entered).
  (2) a long wait on a quiet run performs no more full door-level derivations
      than the 2 s cadence would (the ticks are stats, not derivations).

Real runner + fake child, nothing mocked inside the engine; HERMES_HOME and
WF_RUNS_ROOT pinned to a mkdtemp home OUTSIDE the checkout (#651 residency
rule — in a linked worktree every in-repo path is volatile). No owner session
is ever stamped: the runs carry no route, so no wake leaves the machine.
"""
import importlib.util, json, os, shutil, signal, sys, tempfile, threading, time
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

# The finish is phase-controlled: the release file lands 0.25 s after the wait
# enters, so the FIRST full read (the base loop's, at ~T+0.03) provably cannot
# have seen the completion — what is measured is the polling path only. The
# receipt lands C ∈ [T+0.25, T+1.45] on any machine that does not add >1.2 s of
# lane-settle sampling + commit + finalize jitter; outside that window the
# phase assertion below fails loudly instead of reporting meaningless numbers.
release_at = time.monotonic() + 0.25
def _releaser():
    while time.monotonic() < release_at:
        time.sleep(0.005)
    release.touch()
threading.Thread(target=_releaser, daemon=True).start()
receipt_seen = []
def _watcher():
    while not receipt_seen:
        if (run / "runner_exit.json").exists():
            receipt_seen.append(time.monotonic())
            return
        time.sleep(0.005)
wt = threading.Thread(target=_watcher, daemon=True)
wt.start()
T = time.monotonic()
res = door.act_wait({"run_id": rid, "timeout": 30})
R = time.monotonic()
release.touch()
try:
    wt.join(timeout=2)
except Exception:
    pass
C = receipt_seen[0] if receipt_seen else None
check("the run completed and wait returned the done payload",
      res.get("status") == "done"
      and (res.get("nodes") or {}).get("a", {}).get("output") == {"result": "released"},
      json.dumps(res)[:300])
check("the exit receipt was observed", C is not None)
if C is not None:
    check("phase: the finish landed AFTER the first full read could have caught it "
          f"(C-T={C-T:.2f}s >= 0.15)", C - T >= 0.15, f"C-T={C-T:.2f}s")
    check("phase: the finish landed inside the pinned window (C-T <= 1.45s — "
          "outside it the machine added >1.2s of sampling+finalize jitter)",
          C - T <= 1.45, f"C-T={C-T:.2f}s")
    # The literal metric: reported well under 1 s after it finished. The gate
    # notices the receipt at the next tick (<=0.4 s) plus the return read;
    # the base loop's second read lands ~2.05 s after entry, i.e. ~1 s+ after
    # the receipt for any C inside the window's lower half.
    check(f"wait reported the finished run well under 1 s after the receipt landed "
          f"(R-C={R-C:.2f}s < 0.8)", R - C < 0.8, f"R-C={R-C:.2f}s")
    # The phase-deterministic bound: with C inside the window the BASE loop can
    # only return at its ~2 s tick (R-T ~ 2.08 s); the gate returns at a tick
    # <=1.5 s after entry (R-T <= ~1.6 s incl. the return read).
    check(f"wait returned before the base loop's second read could have "
          f"(R-T={R-T:.2f}s < 1.75)", R - T < 1.75, f"R-T={R-T:.2f}s")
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
