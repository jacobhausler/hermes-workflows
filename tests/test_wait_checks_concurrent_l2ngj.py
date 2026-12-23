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


def _child_main(run_name):
    scrub_caller_identity()
    import wf
    if getattr(wf, "_LOCK_FD", None) is not None:
        os.close(wf._LOCK_FD)
        wf._LOCK_FD = None
    wf._EXIT_WRITTEN[0] = False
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

    def start_engine(run):
        return subprocess.Popen(
            [sys.executable, str(Path(__file__).resolve()),
             "--run-child", run.name],
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
            env=child_env)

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
    okf = wait_for(lambda: bool(ev_names(events(run), "gate.released", "chk_fast")), 5)
    rel_t = time.time() - t_start
    check(okf and rel_t < 1.8,
          f"fast check released while slow probe in flight ({rel_t:.2f}s)")
    (run / "NEVER_SLOW").write_text("1")
    reason = finish(cp, run)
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
    stale = {"next_at": time.time() - 10, "every_s": 1.0}
    fresh = {"next_at": time.time() - 0.5, "every_s": 1.0}
    check(W._parked_status_face(stale).get("overdue") is True
          and "overdue" not in W._parked_status_face(fresh),
          "status parked face names a check overdue by > 2 periods")

    print(f"{'FAILED' if fails else 'ALL'}: {ok} pass, {fails} fail")
    return 1 if fails else 0


if __name__ == "__main__" and len(sys.argv) >= 2 and sys.argv[1] == "--run-child":
    if len(sys.argv) != 3:
        raise SystemExit(2)
    raise SystemExit(_child_main(sys.argv[2]))
if __name__ == "__main__":
    raise SystemExit(parent_main())
