#!/usr/bin/env python3
"""child-exit (wfperf speed lane): the watch loop notices a finished child in
the KERNEL — within milliseconds, not after the fixed 0.1 s sleep — and every
law around the reap stays intact.

The fixed time.sleep(0.1) at the foot of run_child's watch loop made every
child's exit noticed up to 100 ms late (median ~50 ms; the bench lane
measured a 90-190 ms child-exit -> committed median per spawn — the single
largest serial cost in every graph, per node and per fan-out item). The loop
now blocks in the kernel on the child's exit instead (a pidfd on Linux, a
kqueue EVFILT_PROC/NOTE_EXIT registration on macOS/BSD), bounded by the SAME
0.1 s: prompt detection, unchanged cadence for every periodic duty (tree
watch / heartbeat / ceiling sample / budget cue / silence law / deadline),
and Popen stays the ONE reap owner — the wait only OBSERVES the exit, so the
status is never lost or doubled and a concurrent poll() (the fan-out cancel
scan) still works.

Pinned here, all with REAL children and REAL clocks (the fake-clock world of
test_poll_storm_bound_40zxg17 stays byte-identical: stand-ins get no kernel
channel and the fallback sleeps EXACTLY the cadence timeout — leg A7):
  A  the mechanism: prompt detection; status preserved for a non-zero exit,
     a SIGKILL and a killpg of the session leader's group; a concurrent reap
     first never doubles or loses the status; a live child times out honestly
     and then reports; the no-channel fallback keeps the fixed cadence; the
     handle closes without leaking an fd.
  B  run_child integration: the real watch loop creates the kernel watch for
     its real Popen child, waits with the 0.1 s bound and still commits done
     with the child reaped and the handle closed.
  C  cadence law: with a live 0.7 s child the tree watch keeps its 0.25 s
     cadence (>= 2 fresh watches) and every wait call is bounded by the same
     0.1 s — prompt detection costs no busy loop (wait count bounded).

Fails on the base tree (the _child_exit_* API does not exist); passes here.
"""
import os
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import wf  # noqa: E402  (the runner module — loads wfcommon itself)

fails = 0
def check(label, cond, detail=""):
    global fails
    print(("PASS " if cond else "FAIL ") + label + (f"  [{detail}]" if detail and not cond else ""))
    fails += 0 if cond else 1

PY = sys.executable
HAS_CHANNEL = hasattr(os, "pidfd_open") or hasattr(__import__("select"), "kqueue")

def spawn(code, **kw):
    kw.setdefault("start_new_session", True)   # the runner's own child shape
    return subprocess.Popen([PY, "-c", code], **kw)

# ---------- A: the watch mechanism on real children ----------
# A1: prompt detection + the exit status is NEVER lost (the false-green law:
#     a non-zero rc must not surface as 0).
p = spawn("import time; time.sleep(0.10); raise SystemExit(7)")
w = wf._child_exit_watch(p)
check("A1a the kernel watch exists on this platform", w is not None or not HAS_CHANNEL,
      f"handle={w!r} channels={HAS_CHANNEL}")
t0 = time.monotonic()
got = wf._child_exit_wait(w, p, 3.0)
dt = time.monotonic() - t0
check("A1b the wait wakes on the exit (prompt: the child lived 0.10 s, the "
      "old cadence would add up to 0.10 s MORE)",
      got is True and (w is None or 0.08 <= dt <= 0.50), f"got={got} dt={dt:.3f}")
check("A1c the exit status is preserved (7, never 0)", p.returncode == 7,
      f"rc={p.returncode}")
wf._child_exit_close(w)

# A2: SIGKILL — the runner's own kill shape — wakes the wait, status intact.
p = spawn("import time; time.sleep(30)")
w = wf._child_exit_watch(p)
time.sleep(0.05)
os.kill(p.pid, 9)
got = wf._child_exit_wait(w, p, 3.0)
check("A2 a SIGKILLed child wakes the wait; rc -9 preserved",
      got is True and p.returncode == -9, f"got={got} rc={p.returncode}")
wf._child_exit_close(w)

# A3: killpg of the group (the stop watcher / lane sweep / quorum cancel all
# kill this shape: the child is its own session+group leader).
p = spawn("import time; time.sleep(30)")
w = wf._child_exit_watch(p)
time.sleep(0.05)
os.killpg(os.getpgid(p.pid), 9)
got = wf._child_exit_wait(w, p, 3.0)
check("A3 a killed process GROUP wakes the wait (session leader); rc -9",
      got is True and p.returncode == -9, f"got={got} rc={p.returncode}")
wf._child_exit_close(w)

# A4: a concurrent poll() on another thread reaps FIRST (the fan-out cancel
# scan's shape): the wait must not double-reap, not raise, not lose the rc.
p = spawn("import time; time.sleep(0.10)")
w = wf._child_exit_watch(p)
time.sleep(0.20)                       # child dead, zombie, nobody reaped it
rc_other = p.poll()                    # the OTHER thread's role: reap via Popen
got = wf._child_exit_wait(w, p, 0.5)   # the hint was queued at the exit
check("A4 a concurrent reap first: the wait still answers True, the rc is "
      "the true one (never doubled, never lost)",
      got is True and rc_other == 0 and p.returncode == 0,
      f"got={got} rc_other={rc_other} rc={p.returncode}")
wf._child_exit_close(w)

# A5: a live child times out honestly, then reports the exit.
p = spawn("import time; time.sleep(0.6)")
w = wf._child_exit_watch(p)
got1 = wf._child_exit_wait(w, p, 0.10)
got2 = wf._child_exit_wait(w, p, 3.0)
check("A5 a live child: the bounded wait times out False, then True at exit",
      got1 is False and got2 is True and p.returncode == 0,
      f"{got1},{got2},{p.returncode}")
wf._child_exit_close(w)

# A6: stand-ins (the test seams' fake process objects) get NO kernel channel —
# they keep the fixed cadence, and nothing is ever registered on a fake pid.
class StandIn:
    pid = os.getpid()
    def poll(self):
        return None
check("A6 a stand-in process object gets no kernel channel",
      wf._child_exit_watch(StandIn()) is None)

# A7: the no-channel fallback sleeps EXACTLY the cadence timeout — the
# fake-clock world (a patched wf.time asserting sleep(0.1)) is byte-identical.
class FakeProc:
    def __init__(self):
        self.n = 0
    def poll(self):
        self.n += 1
        return None if self.n < 3 else 0
fp = FakeProc()
slept = []
_real_time = wf.time
class _FakeTime:
    sleep = staticmethod(lambda s: slept.append(s))
    monotonic = staticmethod(time.monotonic)
wf.time = _FakeTime()
try:
    r = wf._child_exit_wait(None, fp, 0.1)
finally:
    wf.time = _real_time
check("A7 the fallback sleeps exactly the timeout and still polls (the old "
      "cadence, byte-identical)", slept == [0.1] and r is False,
      f"slept={slept} r={r}")

# A8: close is None-safe and idempotent; no fd leaks over cycles.
wf._child_exit_close(None)
wf._child_exit_close(w)          # already closed — must not raise
def _fd_count():
    try:
        return len(os.listdir("/proc/self/fd"))
    except OSError:
        return len(os.listdir("/dev/fd"))
p = spawn("import time; time.sleep(5)")
w = wf._child_exit_watch(p)
before = _fd_count()
wf._child_exit_close(w)
p.kill()
p.wait()
after = _fd_count()
check("A8 close is None-safe/idempotent and leaks no fd", after <= before,
      f"{before} -> {after}")

# ---------- B + C: the REAL watch loop (run_child), real children ----------
os.environ["WORKFLOW_MAX_SEATS"] = "0"     # no seat semaphore (runner truth)
os.environ["WORKFLOW_DOOR"] = "off"        # no admission door (runner truth)

CHILD_OK = ('import time\n'
            'time.sleep(0.05)\n'
            'print(\'```json\\n{"result": "ok"}\\n```\')\n')
CHILD_LIVE = ('import time\n'
              'time.sleep(0.7)\n'
              'print(\'```json\\n{"result": "ok"}\\n```\')\n')

tmp = Path(tempfile.mkdtemp(prefix="cexit-", dir=str(ROOT / "tests")))
try:
    bin_dir = tmp / "bin"
    bin_dir.mkdir()
    (bin_dir / "child_ok").write_text("#!" + PY + "\n" + CHILD_OK)
    (bin_dir / "child_ok").chmod(0o755)
    (bin_dir / "child_live").write_text("#!" + PY + "\n" + CHILD_LIVE)
    (bin_dir / "child_live").chmod(0o755)

    real_watch, real_wait, real_close = (wf._child_exit_watch, wf._child_exit_wait,
                                         wf._child_exit_close)
    real_tree_watch = wf._tree_watch
    seen = {"watch": [], "wait": [], "close": 0, "trees": []}

    def spy_watch(proc):
        h = real_watch(proc)
        seen["watch"].append((proc, h))
        return h
    def spy_wait(w_, proc, timeout):
        seen["wait"].append(timeout)
        return real_wait(w_, proc, timeout)
    def spy_close(w_):
        seen["close"] += 1
        return real_close(w_)
    def spy_tree_watch(proc, seen_set):
        seen["trees"].append(time.monotonic())
        return real_tree_watch(proc, seen_set)

    def drive(child_bin, label):
        run = tmp / label
        for sub in ("nodes", "gates", "logs", "work"):
            (run / sub).mkdir(parents=True)
        node = {"id": "work", "type": "agent", "goal": "ok", "timeout": 60}
        meta = {"_run": run, "_spawn_n": {}, "_procs": {},
                "_procs_lock": threading.Lock(), "_stop": threading.Event(),
                "hermes_bin": str(child_bin), "node_timeout": 60}
        seen["watch"].clear(); seen["wait"].clear(); seen["close"] = 0
        seen["trees"].clear()
        wf._child_exit_watch, wf._child_exit_wait = spy_watch, spy_wait
        wf._child_exit_close, wf._tree_watch = spy_close, spy_tree_watch
        try:
            t0 = time.monotonic()
            rec = wf.run_child(meta, node, {"work": node}, "ok", "", None)
            wall = time.monotonic() - t0
        finally:
            wf._child_exit_watch, wf._child_exit_wait = real_watch, real_wait
            wf._child_exit_close, wf._tree_watch = real_close, real_tree_watch
        return rec, wall

    # B: the integration — done, watch created for the REAL Popen, 0.1 s bound,
    #    handle closed, child reaped.
    rec, wall = drive(bin_dir / "child_ok", "run-b")
    procs, handles = zip(*seen["watch"]) if seen["watch"] else ((), ())
    check("B1 run_child still commits done through the kernel watch",
          rec.get("status") == "done", str(rec.get("error") or rec.get("status")))
    check("B2 the watch was created ONCE for a real Popen handle, and closed",
          len(seen["watch"]) == 1
          and all(hasattr(pr, "_waitpid_lock") for pr in procs)
          and seen["close"] >= 1,
          f"n={len(seen['watch'])} closed={seen['close']}")
    check("B3 the handle is a kernel channel on a channel platform",
          handles and (handles[0] is not None or not HAS_CHANNEL),
          f"handle={handles[0] if handles else None!r}")
    check("B4 every wait call is bounded by the SAME 0.1 s cadence",
          seen["wait"] and all(t == 0.1 for t in seen["wait"]),
          f"waits={seen['wait']}")
    check("B5 the child is reaped and the loop did not park",
          not wf._proc_alive(rec["pid"]) and wall < 30, f"wall={wall:.2f}s")

    # C: cadence law — a live 0.7 s child keeps the 0.25 s tree-watch cadence
    # and the 0.1 s wait bound; the wait count is bounded (no busy loop).
    rec, wall = drive(bin_dir / "child_live", "run-c")
    n_waits = len(seen["wait"])
    check("C1 a live child still commits done", rec.get("status") == "done",
          str(rec.get("error") or rec.get("status")))
    check("C2 the tree watch keeps its cadence (>= 2 fresh watches inside a "
          "0.7 s life at PROCREE_POLL_S 0.25)", len(seen["trees"]) >= 2,
          f"watches={len(seen['trees'])}")
    check("C3 every wait call keeps the 0.1 s bound and the count stays "
          "bounded (a busy loop would multiply it; the child lived 0.7 s)",
          n_waits >= 2 and all(t == 0.1 for t in seen["wait"]) and n_waits <= 15,
          f"waits={n_waits}")
    check("C4 the loop did not exit before the child's life ended",
          wall >= 0.65, f"wall={wall:.2f}s")
finally:
    import shutil
    shutil.rmtree(tmp, ignore_errors=True)

print("FAILS", fails)
sys.exit(1 if fails else 0)