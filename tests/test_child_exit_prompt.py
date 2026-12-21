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
     with the child reaped and the handle closed. The 0.1 s cadence is
     asserted over the waits that were actually observed (leg C's live child
     always takes the wait path; a short child can legally be reaped by the
     first poll before the wait is reached), and that already-exited arm is
     pinned deterministically as B6.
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
# Observe the exit WITHOUT reaping (waitid WNOWAIT where available) instead of
# betting a fixed sleep beats the child's interpreter startup under load.
p = spawn("import time; time.sleep(0.10)")
w = wf._child_exit_watch(p)
if hasattr(os, "waitid"):
    _wn = getattr(os, "WNOWAIT", 0x01000000)
    while True:
        try:
            si = os.waitid(os.P_PID, p.pid, os.WEXITED | _wn | os.WNOHANG)
        except ChildProcessError:
            break
        if si is not None:
            break
        time.sleep(0.01)
else:
    time.sleep(0.20)                   # fallback platform without waitid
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

    def drive(child_bin, label, late_first_poll=False):
        run = tmp / label
        for sub in ("nodes", "gates", "logs", "work"):
            (run / sub).mkdir(parents=True)
        node = {"id": "work", "type": "agent", "goal": "ok", "timeout": 60}
        meta = {"_run": run, "_spawn_n": {}, "_procs": {},
                "_procs_lock": threading.Lock(), "_stop": threading.Event(),
                "hermes_bin": str(child_bin), "node_timeout": 60}
        seen["watch"].clear(); seen["wait"].clear(); seen["close"] = 0
        seen["trees"].clear()
        # Deterministic already-exited arm: the first poll reaps the child
        # before run_child reaches _child_exit_wait (the hosted-run 807 order).
        real_popen = wf.subprocess.Popen
        if late_first_poll:
            def _late_popen(*a, **k):
                _p = real_popen(*a, **k)
                _st = {"first": True, "poll": _p.poll}
                def _poll():
                    if _st["first"]:
                        _st["first"] = False
                        return _p.wait()
                    return _st["poll"]()
                _p.poll = _poll
                return _p
            wf.subprocess.Popen = _late_popen
        wf._child_exit_watch, wf._child_exit_wait = spy_watch, spy_wait
        wf._child_exit_close, wf._tree_watch = spy_close, spy_tree_watch
        try:
            t0 = time.monotonic()
            rec = wf.run_child(meta, node, {"work": node}, "ok", "", None)
            wall = time.monotonic() - t0
        finally:
            wf.subprocess.Popen = real_popen
            wf._child_exit_watch, wf._child_exit_wait = real_watch, real_wait
            wf._child_exit_close, wf._tree_watch = real_close, real_tree_watch
        return rec, wall

    # B: the integration — done, watch created for the REAL Popen, handle
    #    closed, child reaped. The short child may legally be reaped by its
    #    first poll (no wait call in this leg); B4 therefore asserts the
    #    cadence over every wait actually observed across B and C.
    rec_b, wall_b = drive(bin_dir / "child_ok", "run-b")
    b_wait = list(seen["wait"])
    procs, handles = zip(*seen["watch"]) if seen["watch"] else ((), ())
    check("B1 run_child still commits done through the kernel watch",
          rec_b.get("status") == "done", str(rec_b.get("error") or rec_b.get("status")))
    check("B2 the watch was created ONCE for a real Popen handle, and closed",
          len(seen["watch"]) == 1
          and all(hasattr(pr, "_waitpid_lock") for pr in procs)
          and seen["close"] >= 1,
          f"n={len(seen['watch'])} closed={seen['close']}")
    check("B3 the handle is a kernel channel on a channel platform",
          handles and (handles[0] is not None or not HAS_CHANNEL),
          f"handle={handles[0] if handles else None!r}")
    check("B5 the child is reaped and the loop did not park",
          not wf._proc_alive(rec_b["pid"]) and wall_b < 30, f"wall={wall_b:.2f}s")

    # B6: the already-exited legal arm, deterministic — the first poll reaps
    # the child before the loop reaches _child_exit_wait (the hosted-run 807
    # order). It must stay green: done, watch created/closed, child reaped,
    # and no wait call needed.
    rec_x, wall_x = drive(bin_dir / "child_ok", "run-b-exited", late_first_poll=True)
    check("B6 an already-exited child at the first poll stays a legal arm",
          rec_x.get("status") == "done" and len(seen["watch"]) == 1
          and seen["close"] >= 1 and seen["wait"] == []
          and not wf._proc_alive(rec_x["pid"]) and wall_x < 30,
          f"status={rec_x.get('status')} n={len(seen['watch'])} "
          f"closed={seen['close']} waits={seen['wait']}")

    # C: cadence law — a live 0.7 s child keeps the 0.25 s tree-watch cadence
    # and the 0.1 s wait bound; the wait count is bounded (no busy loop).
    rec_c, wall_c = drive(bin_dir / "child_live", "run-c")
    c_wait = list(seen["wait"])
    n_waits = len(c_wait)
    all_waits = b_wait + c_wait
    check("B4 every wait call is bounded by the SAME 0.1 s cadence",
          all_waits and all(t == 0.1 for t in all_waits),
          f"waits={all_waits}")
    check("C1 a live child still commits done", rec_c.get("status") == "done",
          str(rec_c.get("error") or rec_c.get("status")))
    check("C2 the tree watch keeps its cadence (>= 2 fresh watches inside a "
          "0.7 s life at PROCREE_POLL_S 0.25)", len(seen["trees"]) >= 2,
          f"watches={len(seen['trees'])}")
    check("C3 every wait call keeps the 0.1 s bound and the count stays "
          "bounded (a busy loop would multiply it; the child lived 0.7 s)",
          n_waits >= 2 and all(t == 0.1 for t in c_wait) and n_waits <= 15,
          f"waits={n_waits}")
    check("C4 the loop did not exit before the child's life ended",
          wall_c >= 0.65, f"wall={wall_c:.2f}s")
finally:
    import shutil
    shutil.rmtree(tmp, ignore_errors=True)

print("FAILS", fails)
sys.exit(1 if fails else 0)