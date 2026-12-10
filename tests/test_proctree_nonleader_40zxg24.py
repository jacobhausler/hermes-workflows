#!/usr/bin/env python3
"""est-40zxg.24 (#882 follow-up): the /proc subtree walk must fan out over EVERY
tid of a scanned pid, not just the leader thread's.

The gap this closes: the spawn-only subtree walk tests (test_reap_proof_pin_40zxg5,
test_kill_tree_cgroup_ceiling_40zxg9, test_poll_storm_bound_40zxg17) serve fake
task lists with ONE tid each — task dir "1" containing "1" — and answer only
/proc/self/task/1/children. A walk that read only the LEADER's children file
(/proc/<pid>/task/<pid>/children, dropping the os.listdir("/proc/<pid>/task")
fan-out) passes every one of them. The only thing that can catch the drop is a
REAL process whose child was forked by a NON-leader thread: the child appears
in that thread's children file and in NO other tid's file, so a leader-only
walk returns an answer (not a fallback) that simply lacks it.

Native Linux, hermetic: one helper process, one grandchild, /proc reads, zero
files written. Hosts without /proc/<pid>/task/<tid>/children (CONFIG_PROC_CHILDREN
off, macOS/BSD) SKIP — this test must never fail-closed onto such a host; the
whole-table snapshot path those hosts take is tested by its own walks.

Red-first is the acceptance's own mutation: leader-tid-only traversal turns
the third leg red while the fixture leg and everything else stay green.
"""
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
if os.environ.get("HERMES_ROOT"):
    sys.path.insert(0, os.environ["HERMES_ROOT"])
if Path("/opt/hermes").is_dir():
    sys.path.insert(0, "/opt/hermes")
import wf  # noqa: E402

# Helper: spawns the grandchild from a NON-leader thread and keeps that thread
# alive (the child stays attached to the spawning tid only while the parent
# task exists — a joined/exited thread's tid vanishes from /proc). Prints the
# two pids the test needs, then parks.
_HELPER = """
import os, subprocess, sys, threading, time
holder = {}
ev = threading.Event()
def spawn():
    p = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(120)"])
    holder["pid"] = p.pid
    ev.wait(130)                      # keep the spawning thread ALIVE
t = threading.Thread(target=spawn)
t.start()
while "pid" not in holder:
    time.sleep(0.01)
print(os.getpid(), flush=True)        # helper pid == its leader tid
print(holder["pid"], flush=True)      # child spawned by a NON-leader thread
time.sleep(150)                       # park: stay alive while the test reads /proc
"""


def _read_two_pids(fh, secs):
    """Blocking readline under a SIGALRM bound. Text-mode + select is the trap:
    the first readline can pull BOTH lines into the wrapper buffer, and the
    second select then sees an empty fd and times out on data already read."""
    import signal

    def _boom(signum, frame):
        raise TimeoutError("helper stdout")
    old = signal.signal(signal.SIGALRM, _boom)
    signal.setitimer(signal.ITIMER_REAL, secs)
    try:
        return fh.readline(), fh.readline()
    except TimeoutError:
        return None, None
    finally:
        signal.setitimer(signal.ITIMER_REAL, 0)
        signal.signal(signal.SIGALRM, old)


def _reap(proc):
    try:
        proc.terminate()
    except OSError:
        pass


def _kill_pid(pid):
    try:
        os.kill(pid, 15)
    except (ProcessLookupError, PermissionError):
        pass


print("TEST est-40zxg.24: proctree walk finds a child spawned by a non-leader thread")
fails = []


def check(name, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + name + (("  " + detail) if detail else ""))
    if not cond:
        fails.append(name)


if sys.platform != "linux" or not Path("/proc/self/task").is_dir():
    print("SKIP: no /proc/<pid>/task — the targeted walk is not available here")
elif not wf._proc_targeted_supported():
    print("SKIP: /proc/<pid>/task/<tid>/children unsupported (CONFIG_PROC_CHILDREN) — "
          "snapshot walk covers this host and is tested by its own legs")
else:
    helper = subprocess.Popen([sys.executable, "-c", _HELPER], stdout=subprocess.PIPE,
                              text=True, cwd=str(ROOT))
    # est-sy342.100: the finally clause reads ok_setup, and _read_two_pids only
    # swallows TimeoutExpired — any other raise (an OSError reading the pipe, a
    # ValueError on a closed stream) reached the finally with the name UNBOUND and
    # the diagnostic came out as a NameError instead of the real one. Initialize
    # it False so "setup did not complete" is the answer the finally acts on.
    ok_setup = False
    try:
        l1, l2 = _read_two_pids(helper.stdout, 30)
        ok_setup = (l1 is not None and l2 is not None
                    and l1.strip().isdigit() and l2.strip().isdigit())
        check("setup: the helper reported its pid and its non-leader-spawned child",
              ok_setup, repr(l1) + repr(l2))
        if ok_setup:
            hp, gp = int(l1.strip()), int(l2.strip())
            # (fixture) the child is NOT on the leader's children file — this is
            # what a leader-only walk would read and miss.
            leader_kids = ""
            try:
                leader_kids = Path(f"/proc/{hp}/task/{hp}/children").read_text(errors="replace")
            except OSError:
                pass
            check("fixture: the non-leader-spawned child is absent from the "
                  "leader tid's children file (a leader-only walk sees nothing)",
                  str(gp) not in leader_kids.split(),
                  f"leader children: {leader_kids.strip()!r}")
            # (regression) the shipped walk — task listdir + per-tid children
            # fan-out — finds it while both processes are alive.
            kids = wf._proc_children_of(hp)
            check("walk: _proc_children_of(helper) contains the child spawned by "
                  "the NON-leader thread (drop the tid fan-out and this goes red)",
                  isinstance(kids, list) and gp in kids,
                  f"walk returned {kids!r}, wanted pid {gp} inside it")
    finally:
        _reap(helper)
        try:
            helper.wait(timeout=10)
        except subprocess.TimeoutExpired:
            helper.kill()
            helper.wait(timeout=10)
        if ok_setup:
            _kill_pid(gp)

print(("ALL PASS" if not fails else "FAILURES: " + str(len(fails))))
sys.exit(1 if fails else 0)
