#!/usr/bin/env python3
"""est-40zxg.17 h2 split: pre-fix cue-on vs cue-off at widths 8 and 20.

Runs the REAL pre-fix runner (python3 wf.py run <id>) from the f695151e tree
against tests/fake children (QSLEEP hold so every item thread stays in its
poll loop). The probe sitecustomize (outside the repo) counts state.db
opens /proc table probes / sampled per-pid stat reads. Per leg, inside an
aligned all-cooking window, measures:
  syscr/s + rchar/s from /proc/<runner>/io, runner CPU% (utime+stime),
  state.db opens/s, procwalk events/s, proc-stat reads/s (runner pid only),
  plus all-pid event counts (child-side walk check).

Legs: for width in {1,8,20}: cue-on (node max_turns=40) and cue-off (no
max_turns: the first guard in _budget_cue_inject returns True with no read).
Usage: measure_h2.py <out.jsonl> [legs...]   (leg = w<N>:<cue|cueoff>)
"""
import json, os, shutil, subprocess, sys, time
from pathlib import Path

P1 = Path(__file__).resolve().parent
REPO = P1 / "prefix"          # extracted f695151e tree
SCRATCH = P1 / "scratch"
SCRATCH.mkdir(exist_ok=True)
FIXTURE = P1 / "fixture_home"
RUNS = FIXTURE / "workflows"
COOK_S = 7
WINDOW_S = 4
CLK = os.sysconf("SC_CLK_TCK")

out_path = Path(sys.argv[1])
LEG_NAMES = sys.argv[2:] or ["w1:cue", "w8:cue", "w8:cueoff",
                             "w20:cue", "w20:cueoff"]

def io_ticks(pid):
    io = {}
    for line in Path(f"/proc/{pid}/io").read_text().splitlines():
        k, _, v = line.partition(":")
        io[k] = int(v)
    rest = Path(f"/proc/{pid}/stat").read_text().rsplit(")", 1)[1].split()
    return io, int(rest[11]) + int(rest[12])   # utime+stime ticks

for leg in LEG_NAMES:
    width = int(leg.split(":")[0][1:])
    cue = leg.split(":")[1] == "cue"
    n_items = width
    run_id = f"pollstorm-h2-{leg.replace(':', '-').replace('_', '-')}"
    r = RUNS / run_id
    if r.exists():
        shutil.rmtree(r)
    (r / "nodes").mkdir(parents=True)
    (r / "gates").mkdir()
    items = [f"h2{width}{cue}-{i:02d}" for i in range(n_items)]
    node = {"id": "lanes", "type": "agent",
            "goal": f"POLLSTORM probe lane QSLEEP {COOK_S} (return one fenced JSON object)"}
    if cue:
        node["max_turns"] = 40
    node["fanout"] = {"items": items,
                      "goal": "{item} POLLSTORM probe lane QSLEEP " + str(COOK_S) +
                              " (return one fenced JSON object)"}
    (r / "graph.json").write_text(json.dumps({"name": run_id, "nodes": [node]}))
    (r / "run.json").write_text(json.dumps({
        "hermes_bin": str(REPO / "tests" / "fake"),
        "node_timeout": 120, "concurrency": 4, "item_concurrency": width}))
    ev = SCRATCH / f"events-{leg.replace(':', '-')}.jsonl"
    if ev.exists():
        ev.unlink()
    flog = SCRATCH / f"fake-{leg.replace(':', '-')}.log"
    flog.write_text("")
    env = dict(os.environ, HERMES_HOME=str(FIXTURE), WF_RUNS_ROOT=str(RUNS),
               WORKFLOW_DOOR="off", WORKFLOW_MAX_SEATS="0",
               PYTHONPATH=str(P1 / "probe"),
               POLL_EVENT_FILE=str(ev), FAKE_LOG=str(flog))
    p = subprocess.Popen([sys.executable, str(REPO / "wf.py"), "run", run_id],
                         env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    t0 = time.time()
    while time.time() - t0 < 60:
        try:
            if sum(1 for _ in flog.open()) >= n_items:
                break
        except OSError:
            pass
        time.sleep(0.05)
    assert p.poll() is None, f"{leg}: runner died before all children spawned"
    n_now = sum(1 for _ in flog.open())
    t_spawn_all = time.time() - t0
    time.sleep(1.0)                        # settle; every lane still cooking
    w_start = time.time()
    io_a, cpu_a = io_ticks(p.pid)
    time.sleep(WINDOW_S)
    io_b, cpu_b = io_ticks(p.pid)
    w_end = time.time()
    dt = w_end - w_start
    p.wait(timeout=90)
    time.sleep(0.2)

    win_all = []
    if ev.exists():
        for line in ev.read_text().splitlines():
            try:
                e = json.loads(line)
            except ValueError:
                continue
            if e.get("t") and w_start <= e["t"] <= w_end:
                win_all.append(e)
    win = [e for e in win_all if e.get("pid") == p.pid]
    def tally(evs):
        k = {}
        for e in evs:
            k[e["kind"]] = k.get(e["kind"], 0) + (
                e.get("every_n", 1) if e["kind"] == "procstat" else 1)
        return k
    kinds = tally(win)
    kinds_all = tally(win_all)
    rex = json.loads((r / "runner_exit.json").read_text()) \
        if (r / "runner_exit.json").exists() else {}
    rec = {
        "leg": leg, "width": width, "cue": "on" if cue else "off",
        "children_spawned": n_now, "spawn_burst_s": round(t_spawn_all, 2),
        "runner_pid": p.pid, "window_s": round(dt, 3),
        "syscr_per_s": round((io_b["syscr"] - io_a["syscr"]) / dt, 1),
        "rchar_MB_per_s": round((io_b["rchar"] - io_a["rchar"]) / dt / 1e6, 2),
        "cpu_pct_1core": round((cpu_b - cpu_a) / dt / CLK * 100, 1),
        "state.db_opens_per_s": round(kinds.get("sqlite", 0) / dt, 1),
        "procwalk_events_per_s": round(kinds.get("procwalk", 0) / dt, 1),
        "proc_stat_reads_per_s_est": round(kinds.get("procstat", 0) / dt, 1),
        "events_window_runner": kinds,
        "procwalk_all_pids_per_s": round(kinds_all.get("procwalk", 0) / dt, 1),
        "runner_exit": p.returncode, "runner_exit_reason": rex.get("reason"),
    }
    with out_path.open("a") as f:
        f.write(json.dumps(rec) + "\n")
    print(leg, json.dumps(rec))
