"""est-l2ngj: parked check gates (wait.until_argv) must all be polled.

On main a check gate parks through the synchronous park_gate loop; a second
ready check gate (or one arriving after an amend reload) leaves the first one
unpolled forever. Here every check gate arms concurrently and is serviced at
the pass head with a threaded probe.

Real runner (wf.main) + fake hermes child. Graphs:
  (1) two check gates ready together, plus a ready agent: both gates are
      polled and release when their own marker appears; the agent starts
      before either gate releases.
  (2) a slow check (sleeps within check_timeout_s) beside a fast check: the
      fast one releases while the slow probe is still in flight.
  (3) two check gates where the second parks after an amend reload: the first
      is still polled and releases after the reload.
  (4) a check gate timing out at its deadline, plus the overdue status face.
  (5)-(7) operator release, stop and the deadline kill the in-flight probe
      (and leave no probing_since, with the killed probe's own evidence).
  (8)-(10) amend removal, amend change and a reload mid-probe kill the old
      probe and re-arm cleanly.
  (11) parked-check CPU stays near main's while a probe is in flight.
  (12)-(13) the deadline landing mid-probe records the killed probe as the
      timed-out attempt's evidence: a first attempt, and a second attempt
      after an earlier attempt exited non-zero (never the earlier exit).
  (14) a check that exited 0 before the deadline releases its gate even when
      its probe thread is still alive at the deadline.
  (15) every_s counts from a probe's start, not from its finish.
  (16) a probe child that already exited keeps its own exit when the deadline
      lands while the slow machine still has its thread before the store
      (RED at base: the deadline cancels it and stamps -9 over exit 1).
  (17) a last look cut short by the deadline is no evidence: the last finished
      attempt stays on record (RED at base: attempt 2, exit -9).
  (18) that short last look still releases the gate when the check is green.
"""
import json
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
BUILD = HERE.parent
ROOT = BUILD
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(ROOT))

from wf_caller_scrub import scrub_caller_identity  # noqa: E402

scrub_caller_identity()

ok = 0
fails = 0


def check(cond, msg):
    global ok, fails
    if cond:
        ok += 1
        print("PASS", msg)
    else:
        fails += 1
        print("FAIL", msg)


def load_json(path):
    try:
        return json.loads(Path(path).read_text())
    except Exception:
        return None


def events(run):
    p = Path(run) / "events.jsonl"
    if not p.exists():
        return []
    try:
        return [json.loads(l) for l in p.read_text().splitlines() if l.strip()]
    except Exception:
        return []


def ev_names(ev, event, node=None):
    return [e for e in ev if e.get("event") == event
            and (node is None or e.get("node") == node)]


def parked(run, node):
    return load_json(Path(run) / "gates" / f"{node}.parked.json") or {}


def wait_for(fn, timeout=20.0):
    end = time.time() + timeout
    while time.time() < end:
        if fn():
            return True
        time.sleep(0.05)
    return False


def probe_cmd(marker, sleep_s=0):
    return [sys.executable, "-c",
            "import os,sys,time; time.sleep(float(sys.argv[2])); "
            "sys.exit(0 if os.path.exists(sys.argv[1]) else 1)",
            marker, str(sleep_s)]


def probe_pid(pidfile, marker, sleep_s):
    """A probe that records its own pid in `pidfile` (one line per
    invocation) before sleeping, so a test can tell which child was live and
    whether it was killed."""
    return [sys.executable, "-c",
            "import os,sys,time; open(sys.argv[3],'a').write(str(os.getpid())+'\\n'); "
            "time.sleep(float(sys.argv[2])); "
            "sys.exit(0 if os.path.exists(sys.argv[1]) else 1)",
            str(marker), str(sleep_s), str(pidfile)]


def probe_flaky(counterfile, pidfile, first_rc=1, later_sleep=30.0):
    """A probe whose FIRST invocation exits `first_rc` at once and whose later
    invocations record their pid and sleep `later_sleep` (deadline-landing
    shapes: attempt 1 finishes, attempt 2 is in flight at the deadline)."""
    return [sys.executable, "-c",
            "import os,sys,time; c=sys.argv[1]; "
            "n=int(open(c).read()) if os.path.exists(c) else 0; "
            "open(c,'w').write(str(n+1)); "
            "open(sys.argv[2],'a').write(str(os.getpid())+'\\n'); "
            "sys.exit(int(sys.argv[3])) if n==0 else None; "
            "time.sleep(float(sys.argv[4])); sys.exit(1)",
            str(counterfile), str(pidfile), str(first_rc), str(later_sleep)]


def pids_in(path):
    try:
        return [int(x) for x in Path(path).read_text().split() if x.strip()]
    except Exception:
        return []


def pid_dead(pid):
    """True when the pid is gone or a zombie (not a running child)."""
    try:
        rest = Path(f"/proc/{pid}/stat").read_text().rsplit(")", 1)[1].split()
    except OSError:
        return True
    return rest[0] == "Z"


def cpu_s(pid):
    """utime+stime of the runner process itself (never cutime/cstime: a
    child's CPU is not the scheduler's)."""
    try:
        rest = Path(f"/proc/{pid}/stat").read_text().rsplit(")", 1)[1].split()
        return (int(rest[11]) + int(rest[12])) / os.sysconf("SC_CLK_TCK")
    except Exception:
        return None


def _child_main(run_name):
    scrub_caller_identity()
    import wf
    if getattr(wf, "_LOCK_FD", None) is not None:
        os.close(wf._LOCK_FD)
        wf._LOCK_FD = None
    wf._EXIT_WRITTEN[0] = False
    stall = float(os.environ.get("L2NGJ_STALL_AFTER_STORE_S") or 0)
    if stall:
        # leg (14): hold the probe thread alive after it stored its result and
        # woke the scheduler (never inside its own start-up Event).
        import threading
        real_set = threading.Event.set

        def slow_set(self):
            real_set(self)
            t = threading._active.get(threading.get_ident())
            if t is not None and "_cprobe" in t.name and self is not t._started:
                time.sleep(stall)
        threading.Event.set = slow_set
    stall2 = float(os.environ.get("L2NGJ_STALL_BEFORE_STORE_S") or 0)
    if stall2:
        # leg (16): the probe child has already exited with its own code and
        # the slow machine deschedules the probe thread before it stores that
        # result (a stall after _aux_run returned, before _cprobe stores).
        real_aux = wf._aux_run

        def slow_aux(*a, **k):
            _cp = real_aux(*a, **k)
            time.sleep(stall2)
            return _cp
        wf._aux_run = slow_aux
    wf.main(run_name)
    return 0


def parent_main():
    scratch = Path(tempfile.mkdtemp(prefix="wf-home-l2ngj-")).resolve()
    home = scratch
    (home / "config.yaml").write_text("model:\n  default: seat-default\n")
    runs = home / "workflows"
    runs.mkdir()

    dropped = {"HERMES_SESSION_ID", "HERMES_UI_SESSION_ID", "HERMES_WF_RUN_ID",
               "HERMES_WF_RUN_DIR", "WF_RUN_ID", "WF_RUN_DEPTH",
               "HERMES_WRITE_SAFE_ROOT", "HERMES_WRITE_SAFE_ROOT_EXTRA",
               "HERMES_QUIET_TURN_REPORT_FILE", "PYTHONPATH"}
    child_env = {k: v for k, v in os.environ.items() if k not in dropped}
    child_env.update({"HOME": str(home), "HERMES_HOME": str(home),
                      "TMPDIR": str(scratch), "WF_RUNS_ROOT": str(runs),
                      "WF_ARGV_STABLE_ROOTS": str(home),
                      "FAKE_LOG": str(home / "fake.log"),
                      "FAKE_PROMPT_LOG": str(home / "prompts.log"),
                      "WORKFLOW_CHILD_MANAGED": "0",
                      "WORKFLOW_SPAWN_SPACING_S": "0",
                      "PYTHONDONTWRITEBYTECODE": "1"})

    def mkrun(name, graph):
        run = runs / f"20990101-1500{len(list(runs.iterdir())):02d}-{name}"
        (run / "nodes").mkdir(parents=True)
        (run / "gates").mkdir()
        (run / "graph.json").write_text(json.dumps(graph))
        (run / "run.json").write_text(json.dumps(
            {"name": name, "hermes_bin": str(HERE / "fake"), "concurrency": 4,
             "node_timeout": 30, "started": "2099-01-01T00:00:00+00:00"}))
        return run

    def start_engine(run, **extra_env):
        return subprocess.Popen(
            [sys.executable, str(Path(__file__).resolve()),
             "--run-child", run.name],
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
            env={**child_env, **extra_env})

    def finish(cp, run):
        try:
            out, err = cp.communicate(timeout=60)
        except subprocess.TimeoutExpired:
            cp.kill()
            out, err = cp.communicate()
        check(cp.returncode == 0,
              f"{run.name}: runner exited 0 (rc={cp.returncode})")
        if cp.returncode != 0:
            print("STDOUT", out[-1500:], "STDERR", err[-1500:])
        st = load_json(run / "runner_exit.json") or {}
        return st.get("reason")

    # ---- (1) TWO CHECK GATES + READY AGENT ----
    g = {"name": "two-checks", "nodes": [
        {"id": "chk_a", "type": "gate",
         "wait": {"until_argv": probe_cmd("READY_A"), "every_s": 0.5, "check_timeout_s": 3, "timeout_s": 30}},
        {"id": "chk_b", "type": "gate",
         "wait": {"until_argv": probe_cmd("READY_B"), "every_s": 0.5, "check_timeout_s": 3, "timeout_s": 30}},
        {"id": "worker", "type": "agent", "goal": "OK"},
    ]}
    run = mkrun("two-checks", g)
    cp = start_engine(run)
    both = wait_for(lambda: bool(parked(run, "chk_a")) and bool(parked(run, "chk_b")))
    check(both, "both check gates wrote their parked mirror")
    time.sleep(0.6)
    pwa = parked(run, "chk_a")
    pwb = parked(run, "chk_b")
    check((pwa.get("attempt") or 0) >= 1 and (pwb.get("attempt") or 0) >= 1,
          f"both check gates polled while parked together "
          f"(attempts {pwa.get('attempt')}/{pwb.get('attempt')})")
    (run / "READY_B").write_text("1")
    okb = wait_for(lambda: bool(ev_names(events(run), "gate.released", "chk_b")), 15)
    check(okb, "chk_b released while chk_a still parked")
    ev = events(run)
    i_w = next((i for i, e in enumerate(ev) if e.get("event") == "node.started"
                and e.get("node") == "worker"), None)
    i_b = next((i for i, e in enumerate(ev) if e.get("event") == "gate.released"
                and e.get("node") == "chk_b"), None)
    i_a = next((i for i, e in enumerate(ev) if e.get("event") == "gate.released"
                and e.get("node") == "chk_a"), None)
    check(i_w is not None and i_b is not None and i_w < i_b,
          f"worker started before any check released (start={i_w}, b={i_b})")
    (run / "READY_A").write_text("1")
    reason = finish(cp, run)
    ev = events(run)
    check(sum(1 for e in ev if e.get("event") == "gate.released"
              and e.get("node") == "chk_a" and e.get("by") == "check") == 1
          and sum(1 for e in ev if e.get("event") == "gate.released"
                  and e.get("node") == "chk_b" and e.get("by") == "check") == 1,
          "both check gates released")
    check(reason == "done", f"two-checks run closed done ({reason})")
    fin = parked(run, "chk_a")
    check(fin.get("state") == "released" and fin.get("next_at") is None
          and "every_s" not in fin and "probing_since" not in fin,
          f"released mirror: state=released, next_at null, no every_s/probing_since "
          f"({sorted(fin)})")

    # ---- (2) SLOW CHECK DOES NOT DELAY FAST CHECK ----
    g = {"name": "slow-check", "nodes": [
        {"id": "chk_slow", "type": "gate",
         "wait": {"until_argv": probe_cmd("NEVER_SLOW", 2.0), "every_s": 0.5,
                  "check_timeout_s": 5, "timeout_s": 30}},
        {"id": "chk_fast", "type": "gate",
         "wait": {"until_argv": probe_cmd("NEVER_FAST"), "every_s": 0.5, "check_timeout_s": 3,
                  "timeout_s": 30}},
    ]}
    run = mkrun("slow-check", g)
    t_start = time.time()
    cp = start_engine(run)
    wait_for(lambda: bool(parked(run, "chk_slow")) and bool(parked(run, "chk_fast")))
    (run / "NEVER_FAST").write_text("1")
    okf = wait_for(lambda: bool(ev_names(events(run), "gate.released", "chk_fast")), 15)
    while_fast = parked(run, "chk_slow")
    check(okf and not ev_names(events(run), "gate.released", "chk_slow")
          and (while_fast.get("probing_since") is not None
               or (while_fast.get("attempt") or 0) >= 1),
          f"fast check released while the slow gate was still parked/probing "
          f"(slow mirror probing_since={while_fast.get('probing_since')})")
    (run / "NEVER_SLOW").write_text("1")
    reason = finish(cp, run)
    ev = events(run)
    i_f = next((i for i, e in enumerate(ev) if e.get("event") == "gate.released"
                and e.get("node") == "chk_fast"), None)
    i_s = next((i for i, e in enumerate(ev) if e.get("event") == "gate.released"
                and e.get("node") == "chk_slow"), None)
    check(i_f is not None and i_s is not None and i_f < i_s,
          f"recorded order: fast check released before slow check ({i_f} < {i_s})")
    check(reason == "done", f"slow-check run closed done ({reason})")

    # ---- (3) AMEND RELOAD: first check gate still polled ----
    g = {"name": "amend-checks", "nodes": [
        {"id": "chk_one", "type": "gate",
         "wait": {"until_argv": probe_cmd("ONE_READY"), "every_s": 0.5, "check_timeout_s": 3, "timeout_s": 30}},
        {"id": "chk_late", "type": "gate",
         "wait": {"until_argv": probe_cmd("LATE_READY"), "every_s": 0.5, "check_timeout_s": 3, "timeout_s": 30}},
        {"id": "steps", "type": "echo", "output": {"n": 1}},
    ]}
    run = mkrun("amend-checks", g)
    cp = start_engine(run)
    wait_for(lambda: bool(parked(run, "chk_one")) and bool(parked(run, "chk_late")))
    time.sleep(0.5)
    # rewrite graph.json and request a reload, as an amend does
    g2 = json.loads(json.dumps(g))
    g2["nodes"].append({"id": "extra", "type": "echo", "output": {"n": 2}})
    (run / "graph.json").write_text(json.dumps(g2))
    (run / "restart.request").write_text("amend-test\n")
    time.sleep(0.5)
    a1 = (parked(run, "chk_one").get("attempt") or 0)
    a2 = (parked(run, "chk_late").get("attempt") or 0)
    check(a1 >= 1 and a2 >= 1,
          f"both check gates still polled after reload (attempts {a1}/{a2})")
    (run / "ONE_READY").write_text("1")
    (run / "LATE_READY").write_text("1")
    reason = finish(cp, run)
    ev = events(run)
    check(sum(1 for e in ev if e.get("event") == "gate.released"
              and e.get("node") == "chk_one" and e.get("by") == "check") == 1
          and sum(1 for e in ev if e.get("event") == "gate.released"
                  and e.get("node") == "chk_late" and e.get("by") == "check") == 1,
          "both check gates released after amend reload")
    check(reason == "done", f"amend-checks run closed done ({reason})")


    # ---- (4) CHECK GATE TIMEOUT + OVERDUE STATUS FACE ----
    g = {"name": "check-timeout", "nodes": [
        {"id": "chk_to", "type": "gate",
         "wait": {"until_argv": probe_cmd("TO_READY"), "every_s": 0.5,
                  "check_timeout_s": 3, "timeout_s": 1}},
    ]}
    run = mkrun("check-timeout", g)
    cp = start_engine(run)
    reason = finish(cp, run)
    ev = events(run)
    check(len(ev_names(ev, "gate.wait_timeout", "chk_to")) == 1,
          "check gate timed out at its deadline")
    check(parked(run, "chk_to").get("state") == "timeout",
          "timeout stamped the parked mirror (ended park)")
    check(reason == "blocked by failed chk_to", f"timeout run closed blocked ({reason})")
    import wfcommon as W
    stale = {"next_at": time.time() - 10}
    fresh = {"next_at": time.time() - 0.5}
    prob = {"next_at": time.time() - 10, "probing_since": time.time() - 5}
    check(W._parked_status_face(stale, 1.0).get("overdue") is True
          and "overdue" not in W._parked_status_face(fresh, 1.0)
          and "overdue" not in W._parked_status_face(prob, 1.0)
          and "overdue" not in W._parked_status_face(stale, None),
          "status parked face names a check overdue by > 2 periods, never mid-probe")
    check(parked(run, "chk_to").get("next_at") is None
          and "every_s" not in parked(run, "chk_to"),
          "timeout mirror keeps park_gate's next_at null and carries no every_s")

    # ---- (5) OPERATOR RELEASE KILLS THE IN-FLIGHT PROBE ----
    pf = home / "pid-op"
    g = {"name": "op-release", "nodes": [
        {"id": "chk_op", "type": "gate",
         "wait": {"until_argv": probe_pid(pf, home / "OP_READY", 25), "every_s": 0.5,
                  "check_timeout_s": 30, "timeout_s": 60}},
        # The follow-on node is a gate the test releases only AFTER it has seen the
        # probe die: with an always-ready agent node the close raced the 50 ms pid
        # poll under CI load (run.done landed in the same poll window: hosted red on
        # shard 5 three times); the window is under test control now.
        {"id": "op_worker", "type": "gate", "after": ["chk_op"],
         "wait": {"until_argv": probe_cmd(str(home / "OP_GO"), 0), "every_s": 0.5,
                  "check_timeout_s": 3, "timeout_s": 30}},
    ]}
    run = mkrun("op-release", g)
    cp = start_engine(run)
    got = wait_for(lambda: bool(parked(run, "chk_op").get("probing_since"))
                   and bool(pids_in(pf)), 15)
    check(got, "op-release: slow probe is in flight")
    pm = parked(run, "chk_op")
    check(pm.get("next_at") is None and "every_s" not in pm
          and isinstance(pm.get("probing_since"), (int, float)),
          f"mid-probe mirror: next_at null, probing_since set, no every_s "
          f"(next_at={pm.get('next_at')}, probing_since={pm.get('probing_since')})")
    op_pid = pids_in(pf)[0]
    (run / "gates" / "chk_op.json").write_text(json.dumps(
        {"_def": pm["_def"], "fp_rule_version": pm["fp_rule_version"], "answer": "op"}))
    died = wait_for(lambda: pid_dead(op_pid), 15)
    check(died and not ev_names(events(run), "run.done"),
          f"operator release killed the in-flight probe before the run closed "
          f"(pid {op_pid}, run.done={'run.done' and bool(ev_names(events(run), 'run.done'))})")
    (home / "OP_GO").write_text("1")          # now let the run close
    reason = finish(cp, run)
    check(reason == "done", f"op-release run closed done ({reason})")
    check(pid_dead(op_pid), f"operator release probe stays dead (pid {op_pid})")
    check(sum(1 for e in events(run) if e.get("event") == "gate.parked"
              and e.get("node") == "chk_op") == 1,
          "op-release: one gate.parked row")
    pm = parked(run, "chk_op")
    check("probing_since" not in pm and pm.get("last_exit") == -9
          and "probe killed" in (pm.get("stderr_tail") or ""),
          f"op-release mirror: no probing_since after the killed probe, killed "
          f"evidence stamped (probing_since={pm.get('probing_since')}, "
          f"last_exit={pm.get('last_exit')})")

    # ---- (6) STOP KILLS THE IN-FLIGHT PROBE ----
    pf = home / "pid-stop"
    g = {"name": "stop-kill", "nodes": [
        {"id": "chk_st", "type": "gate",
         "wait": {"until_argv": probe_pid(pf, home / "ST_READY", 25), "every_s": 0.5,
                  "check_timeout_s": 30, "timeout_s": 60}},
    ]}
    run = mkrun("stop-kill", g)
    cp = start_engine(run)
    wait_for(lambda: bool(parked(run, "chk_st").get("probing_since"))
             and bool(pids_in(pf)), 15)
    st_pid = pids_in(pf)[0] if pids_in(pf) else None
    t_stop = time.time()
    (run / "stop.request").write_text("stop\n")
    reason = finish(cp, run)
    stop_s = time.time() - t_stop
    check(reason == "stopped", f"stop-kill run closed stopped ({reason})")
    check(st_pid is not None and pid_dead(st_pid),
          f"stop killed the in-flight probe (pid {st_pid})")
    check(stop_s < 5.0, f"stop verdict did not wait out the 25s probe ({stop_s:.2f}s)")
    pm = parked(run, "chk_st")
    check("probing_since" not in pm and pm.get("last_exit") == -9
          and "probe killed" in (pm.get("stderr_tail") or ""),
          f"stop mirror: no probing_since after the killed probe, killed "
          f"evidence stamped (probing_since={pm.get('probing_since')}, "
          f"last_exit={pm.get('last_exit')})")

    # ---- (7) DEADLINE KILLS THE IN-FLIGHT PROBE, AT THE DEADLINE ----
    pf = home / "pid-to2"
    g = {"name": "deadline-kill", "nodes": [
        {"id": "chk_to2", "type": "gate",
         "wait": {"until_argv": probe_pid(pf, home / "TO2_READY", 25), "every_s": 0.5,
                  "check_timeout_s": 30, "timeout_s": 1.5}},
    ]}
    run = mkrun("deadline-kill", g)
    cp = start_engine(run)
    reason = finish(cp, run)
    ev = events(run)
    to_pid = pids_in(pf)[0] if pids_in(pf) else None
    check(to_pid is not None and pid_dead(to_pid),
          f"timeout killed the in-flight probe (pid {to_pid})")
    i_pk = next((i for i, e in enumerate(ev) if e.get("event") == "gate.parked"
                 and e.get("node") == "chk_to2"), None)
    i_tw = next((i for i, e in enumerate(ev) if e.get("event") == "gate.wait_timeout"
                 and e.get("node") == "chk_to2"), None)
    check(i_pk is not None and i_tw is not None and i_tw > i_pk,
          f"deadline-kill: wait_timeout follows the park in the journal ({i_pk} < {i_tw})")
    check(reason == "blocked by failed chk_to2", f"deadline-kill closed blocked ({reason})")

    # ---- (8) AMEND REMOVAL KILLS THE PROBE AND THE RUN CLOSES ----
    pf = home / "pid-rm"
    g = {"name": "amend-remove", "nodes": [
        {"id": "chk_rm", "type": "gate",
         "wait": {"until_argv": probe_pid(pf, home / "RM_READY", 25), "every_s": 0.5,
                  "check_timeout_s": 30, "timeout_s": 60}},
        {"id": "side", "type": "echo", "output": {"n": 1}},
    ]}
    g2 = {"name": "amend-remove", "nodes": [
        {"id": "side", "type": "echo", "output": {"n": 1}},
        {"id": "side2", "type": "echo", "output": {"n": 2}},
    ]}
    run = mkrun("amend-remove", g)
    cp = start_engine(run)
    wait_for(lambda: bool(parked(run, "chk_rm").get("probing_since"))
             and bool(pids_in(pf)), 15)
    rm_pid = pids_in(pf)[0] if pids_in(pf) else None
    (run / "graph.json").write_text(json.dumps(g2))
    (run / "restart.request").write_text("amend-remove\n")
    reason = finish(cp, run)
    check(reason == "done", f"amend-remove run closed done ({reason})")
    check(rm_pid is not None and pid_dead(rm_pid),
          f"amend removal killed the old probe (pid {rm_pid}) at runner exit")
    pm = parked(run, "chk_rm")
    check("probing_since" not in pm and pm.get("last_exit") == -9
          and "probe killed" in (pm.get("stderr_tail") or ""),
          f"amend-remove mirror: no probing_since after the killed probe, killed "
          f"evidence stamped (probing_since={pm.get('probing_since')}, "
          f"last_exit={pm.get('last_exit')})")

    # ---- (9) AMEND CHANGE: OLD PROBE KILLED, NEW ONE POLLS AND RELEASES ----
    pf_old = home / "pid-chg-old"
    pf_new = home / "pid-chg-new"
    (home / "CH_NEW").write_text("1")
    g = {"name": "amend-change", "nodes": [
        {"id": "chk_ch", "type": "gate",
         "wait": {"until_argv": probe_pid(pf_old, home / "CH_OLD", 25), "every_s": 0.5,
                  "check_timeout_s": 30, "timeout_s": 60}},
    ]}
    g2 = {"name": "amend-change", "nodes": [
        {"id": "chk_ch", "type": "gate",
         "wait": {"until_argv": probe_pid(pf_new, home / "CH_NEW", 0.3), "every_s": 0.5,
                  "check_timeout_s": 5, "timeout_s": 60}},
    ]}
    run = mkrun("amend-change", g)
    cp = start_engine(run)
    wait_for(lambda: bool(parked(run, "chk_ch").get("probing_since"))
             and bool(pids_in(pf_old)), 15)
    ch_pid = pids_in(pf_old)[0] if pids_in(pf_old) else None
    (run / "graph.json").write_text(json.dumps(g2))
    (run / "restart.request").write_text("amend-change\n")
    reason = finish(cp, run)
    ev = events(run)
    check(reason == "done", f"amend-change run closed done ({reason})")
    check(ch_pid is not None and pid_dead(ch_pid),
          f"amend change killed the old-def probe (pid {ch_pid})")
    check(bool(pids_in(pf_new)) and sum(1 for e in ev if e.get("event") == "gate.released"
                                        and e.get("node") == "chk_ch"
                                        and e.get("by") == "check") == 1,
          "amend change polled the new probe and released by check")
    pm = parked(run, "chk_ch")
    check(pm.get("state") == "released" and "probing_since" not in pm,
          f"amend-change mirror: released, no probing_since "
          f"(state={pm.get('state')}, probing_since={pm.get('probing_since')})")

    # ---- (10) RELOAD (UNCHANGED GRAPH) DURING A SLOW PROBE ----
    pf = home / "pid-rl"
    g = {"name": "reload-probe", "nodes": [
        {"id": "chk_rl", "type": "gate",
         "wait": {"until_argv": probe_pid(pf, home / "RL_READY", 4.0), "every_s": 0.5,
                  "check_timeout_s": 20, "timeout_s": 60}},
    ]}
    run = mkrun("reload-probe", g)
    cp = start_engine(run)
    wait_for(lambda: bool(parked(run, "chk_rl").get("probing_since"))
             and bool(pids_in(pf)), 15)
    first = pids_in(pf)[0] if pids_in(pf) else None
    (run / "graph.json").write_text(json.dumps(g))
    (run / "restart.request").write_text("reload-probe\n")
    second = wait_for(lambda: len(pids_in(pf)) >= 2, 15)
    check(second, f"reload re-armed the gate with a fresh probe (invocations {len(pids_in(pf))})")
    check(first is not None and pid_dead(first),
          f"reload killed the replaced probe (pid {first})")
    (home / "RL_READY").write_text("1")
    reason = finish(cp, run)
    ev = events(run)
    check(reason == "done", f"reload-probe run closed done ({reason})")
    check(sum(1 for e in ev if e.get("event") == "gate.released"
              and e.get("node") == "chk_rl" and e.get("by") == "check") == 1,
          "reload-probe: the post-reload probe's result released the gate")

    # ---- (11) PARKED-CHECK CPU: NO SPIN WHILE A PROBE IS IN FLIGHT ----
    pf = home / "pid-cpu"
    (home / "CPU_READY").write_text("1")
    g = {"name": "probe-cpu", "nodes": [
        {"id": "chk_cpu", "type": "gate",
         "wait": {"until_argv": probe_pid(pf, home / "CPU_READY", 5.0), "every_s": 0.5,
                  "check_timeout_s": 10, "timeout_s": 60}},
    ]}
    run = mkrun("probe-cpu", g)
    cp = start_engine(run)
    wait_for(lambda: bool(parked(run, "chk_cpu").get("probing_since")), 15)
    c0 = cpu_s(cp.pid)
    t0 = time.time()
    wait_for(lambda: bool(ev_names(events(run), "gate.released", "chk_cpu")), 20)
    c1 = cpu_s(cp.pid)
    wall = time.time() - t0
    reason = finish(cp, run)
    window = wall if wall > 0.1 else 0.1
    check(reason == "done", f"probe-cpu run closed done ({reason})")
    ratio = (c1 - c0) / window if (c0 is not None and c1 is not None) else None
    check(ratio is not None and ratio <= 0.06 + 0.05 / window,
          f"runner CPU while probing stays near main's ({ratio:.3f} of a core; "
          f"cpu {c0}->{c1} over {wall:.2f}s; budget {0.06 + 0.05 / window:.3f})")

    # ---- (12) MF1: DEADLINE LANDS MID-PROBE — THE KILLED PROBE IS ATTEMPT 1's
    # EVIDENCE (timeout_s 2 / every_s 5 / check_timeout_s 20, probe sleeps 10) ----
    pf = home / "pid-dl1"
    g = {"name": "deadline-ev1", "nodes": [
        {"id": "chk_dl1", "type": "gate",
         "wait": {"until_argv": probe_pid(pf, home / "DL1_READY", 10), "every_s": 5,
                  "check_timeout_s": 20, "timeout_s": 2}},
    ]}
    run = mkrun("deadline-ev1", g)
    cp = start_engine(run)
    reason = finish(cp, run)
    ev = events(run)
    tw = ev_names(ev, "gate.wait_timeout", "chk_dl1")
    check(len(tw) == 1 and tw[0].get("attempt") == 1
          and tw[0].get("last_exit") == -9
          and isinstance(tw[0].get("check_budget_s"), (int, float)),
          f"deadline evidence: wait_timeout names attempt 1 with the killed probe "
          f"(rows={tw})")
    check(reason == "blocked by failed chk_dl1",
          f"deadline-ev1 closed blocked ({reason})")
    pm = parked(run, "chk_dl1")
    check(pm.get("state") == "timeout" and pm.get("last_exit") == -9
          and isinstance(pm.get("check_budget_s"), (int, float))
          and "stdout_tail" in pm and "stderr_tail" in pm
          and "probe killed" in (pm.get("stderr_tail") or "")
          and pm.get("next_at") is None and "probing_since" not in pm,
          f"deadline evidence: mirror carries the killed probe "
          f"(last_exit={pm.get('last_exit')}, budget={pm.get('check_budget_s')}, "
          f"tail={pm.get('stderr_tail')!r})")
    rec = load_json(run / "nodes" / "chk_dl1.json") or {}
    check(rec.get("status") == "failed"
          and "last probe exit -9" in (rec.get("error") or "")
          and (rec.get("output") or {}).get("last_exit") == -9
          and (rec.get("output") or {}).get("attempt") == 1,
          f"deadline evidence: node record names the killed probe "
          f"(error={rec.get('error')!r})")

    # ---- (13) MF1 SHAPE B: attempt 1 exits 1, attempt 2 is in flight at the
    # deadline — the timed-out attempt never carries attempt 1's exit ----
    cf = home / "dl2-count"
    pf = home / "pid-dl2"
    g = {"name": "deadline-ev2", "nodes": [
        {"id": "chk_dl2", "type": "gate",
         "wait": {"until_argv": probe_flaky(cf, pf, 1, 30), "every_s": 0.5,
                  "check_timeout_s": 30, "timeout_s": 5}},
    ]}
    run = mkrun("deadline-ev2", g)
    cp = start_engine(run)
    reason = finish(cp, run)
    ev = events(run)
    tw = ev_names(ev, "gate.wait_timeout", "chk_dl2")
    pm = parked(run, "chk_dl2")
    pids2 = pids_in(pf)
    check(len(tw) == 1 and tw[0].get("attempt") == 2
          and tw[0].get("last_exit") == -9,
          f"deadline evidence B: wait_timeout names attempt 2 with exit -9, "
          f"not attempt 1's 1 (rows={tw})")
    check(pm.get("attempt") == 2 and pm.get("last_exit") == -9
          and "probe killed" in (pm.get("stderr_tail") or "")
          and "probing_since" not in pm,
          f"deadline evidence B: mirror attempt 2 pairs with the killed probe "
          f"(attempt={pm.get('attempt')}, last_exit={pm.get('last_exit')}, "
          f"tail={pm.get('stderr_tail')!r})")
    rec = load_json(run / "nodes" / "chk_dl2.json") or {}
    _e2 = rec.get("error") or ""
    check("last probe exit -9" in _e2 and "last probe exit 1" not in _e2,
          f"deadline evidence B: node error names -9, not attempt 1's exit "
          f"(error={_e2!r})")
    check(len(pids2) >= 2 and pid_dead(pids2[-1]),
          f"deadline evidence B: both probes ran and the second is dead ({pids2})")
    check(reason == "blocked by failed chk_dl2",
          f"deadline-ev2 closed blocked ({reason})")

    # ---- (14) A STORED SUCCESS WINS OVER THE DEADLINE, THREAD ALIVE OR NOT ----
    (home / "ST14_READY").write_text("1")
    g = {"name": "stored-success", "nodes": [
        {"id": "chk_ok", "type": "gate",
         "wait": {"until_argv": probe_cmd(str(home / "ST14_READY")), "every_s": 0.5,
                  "check_timeout_s": 5, "timeout_s": 6}}]}
    run = mkrun("stored-success", g)
    reason = finish(start_engine(run, L2NGJ_STALL_AFTER_STORE_S="20"), run)
    ev = events(run)
    rel = [e for e in ev_names(ev, "gate.released", "chk_ok") if e.get("by") == "check"]
    pm = parked(run, "chk_ok")
    check(reason == "done" and len(rel) == 1 and rel[0].get("attempt") == 1
          and not ev_names(ev, "gate.wait_timeout", "chk_ok"),
          f"stored success: exit 0 before the deadline releases, no timeout "
          f"(reason={reason}, released={rel})")
    check(pm.get("state") == "released" and pm.get("last_exit") == 0,
          f"stored success: mirror released with exit 0 (state={pm.get('state')}, "
          f"last_exit={pm.get('last_exit')})")

    # ---- (15) every_s COUNTS FROM THE PROBE'S START ----
    # Load-free: the runner stamps its start before the child can log its own,
    # so start-based next_at is never later than logged start + every_s, and a
    # finish-based one is always later by at least the probe's own 1 s.
    starts = home / "cadence-starts"
    g = {"name": "cadence", "nodes": [
        {"id": "chk_cad", "type": "gate",
         "wait": {"until_argv": [
             sys.executable, "-c",
             "import sys,time; open(sys.argv[1],'a').write(str(time.time())+'\\n'); "
             "time.sleep(1); sys.exit(1)", str(starts)],
             "every_s": 2, "check_timeout_s": 20, "timeout_s": 60}}]}
    run = mkrun("cadence", g)
    cp = start_engine(run)
    seen = {}

    def polled():
        m = parked(run, "chk_cad")
        if isinstance(m.get("next_at"), (int, float)) and "probing_since" not in m:
            seen.update(m)
        return bool(seen)
    wait_for(polled, 30)
    (run / "stop.request").write_text("stop\n")
    finish(cp, run)
    at = [float(x) for x in starts.read_text().split()] if starts.exists() else []
    n = seen.get("attempt") or 0
    check(0 < n <= len(at) and seen["next_at"] <= at[n - 1] + 2,
          f"cadence: next_at is probe start + every_s, not finish + every_s "
          f"(attempt={n}, next_at - start="
          f"{round(seen['next_at'] - at[n - 1], 2) if 0 < n <= len(at) else None})")

    # ---- (16) est-obiqe: A PROBE THAT ALREADY EXITED KEEPS ITS OWN EXIT ----
    # The probe child exits 1 at once, then the machine stalls its thread
    # before the store; the park deadline lands inside that stall. RED at base:
    # the deadline cancels the arm, throws the exit away and stamps -9 "probe
    # killed by signal 9 at the park deadline" over a healthy probe's result.
    g = {"name": "exited-before-store", "nodes": [
        {"id": "chk_st16", "type": "gate",
         "wait": {"until_argv": probe_cmd(str(home / "NO_SUCH_ST16")),
                  "every_s": 0.5, "check_timeout_s": 0.5, "timeout_s": 1.5}}]}
    run = mkrun("exited-before-store", g)
    reason = finish(start_engine(run, L2NGJ_STALL_BEFORE_STORE_S="2.0"), run)
    ev = events(run)
    tw = ev_names(ev, "gate.wait_timeout", "chk_st16")
    pm = parked(run, "chk_st16")
    check(len(tw) == 1 and tw[0].get("last_exit") == 1,
          f"exited probe: wait_timeout names its own exit 1, not a kill "
          f"(rows={tw})")
    check(pm.get("state") == "timeout" and pm.get("last_exit") == 1
          and "probe killed" not in (pm.get("stderr_tail") or ""),
          f"exited probe: mirror keeps exit 1, no kill text "
          f"(last_exit={pm.get('last_exit')}, tail={pm.get('stderr_tail')!r})")
    check(reason == "blocked by failed chk_st16",
          f"exited probe: closed blocked ({reason})")

    # ---- (17)/(18) est-obiqe: THE SHORT LAST LOOK BEFORE THE DEADLINE ----
    # Attempt 2 starts at 4 s with 2 s left: less than its budget and its cadence.
    for name, probe in (("last-look-cut", probe_flaky(home / "c17", home / "p17", 1, 30)),
                        ("last-look-green", [
                            sys.executable, "-c",
                            "import os,sys; c=sys.argv[1]; seen=os.path.exists(c); "
                            "open(c,'a').close(); sys.exit(0 if seen else 1)",
                            str(home / "c18")])):
        run = mkrun(name, {"name": name, "nodes": [
            {"id": "g", "type": "gate",
             "wait": {"until_argv": probe, "every_s": 4, "timeout_s": 6}}]})
        reason = finish(start_engine(run), run)
        pm = parked(run, "g")
        want = (("timeout", 1, 1) if name == "last-look-cut" else ("released", 2, 0))
        check((pm.get("state"), pm.get("attempt"), pm.get("last_exit")) == want,
              f"{name}: mirror is {want} (state={pm.get('state')}, "
              f"attempt={pm.get('attempt')}, last_exit={pm.get('last_exit')}, {reason})")

    print(f"{'FAILED' if fails else 'ALL'}: {ok} pass, {fails} fail")
    return 1 if fails else 0


if __name__ == "__main__" and len(sys.argv) >= 2 and sys.argv[1] == "--run-child":
    if len(sys.argv) != 3:
        raise SystemExit(2)
    raise SystemExit(_child_main(sys.argv[2]))
if __name__ == "__main__":
    raise SystemExit(parent_main())
