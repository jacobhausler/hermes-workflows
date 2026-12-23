#!/usr/bin/env python3
"""est-sy342.127 — children run out of process: `--managed` on the child argv,
capability-gated by a bounded `chat --help` probe, cached once per runner, with
the operator off-switch WORKFLOW_CHILD_MANAGED=0 and a forensic stamp on the
spawn record.

Perf ladder M1 (issue #849 comment 7573250569): managed children held owner
control latency at p50 42-75 ms against 431 ms-3.7 s in process, with ZERO
session.create failures at up to 24 concurrent lanes. The flag is not free to
assume: the estate core's CLI accepts `--managed` (and ignores it against a
gateway that does not advertise the create parameter), but a CLI WITHOUT the
option refuses it at argparse — a blind append would kill every spawn on such
a seat. So the runner MEASURES: probe `<hermes_bin> chat --help` (argparse
prints the table and exits before any connection), look for the exact option
token, cache the answer, and ride the flag only on a positive measurement.
Every probe death (timeout, non-zero, unreadable) means NO flag — the spawn
fails OPEN to today's in-process argv and is never refused for it (the
display-title pair fails CLOSED because its absence changes the LABEL; here
absence changes nothing but the execution mode, which is already the default).

Contracts proved here (private temp HOME, tests/fake as the child CLI; no
live gateway, no listeners):
  A. help advertises --managed  -> the child argv carries --managed, appended
     last; every other argv element byte-identical to the pre-managed shape;
  B. help does not advertise it -> NO flag, argv byte-identical to baseline,
     and the omission is MEASURED (exactly one probe invocation);
  C. WORKFLOW_CHILD_MANAGED=0  -> no flag, no probe subprocess at all (the
     off-switch skips the measurement, not just the flag);
  D. probe death (non-zero) and probe hang (past the bounded timeout) -> no
     flag, spawn still runs to done (fail OPEN, never a refused spawn);
  E. one probe per runner: a real 3-node runner subprocess logs ONE
     `chat --help` and all THREE child argvs carry the flag (the read is
     process-level and lock-guarded; a per-spawn re-probe would log three);
  F. the spawn record carries the verdict: managed true on the capable legs,
     false when omitted — forensics can tell which execution a spawn asked
     for, from the record the read model already ships;
  G. THREE PARALLEL ROOTS (one wave, no dependencies): still exactly ONE
     `chat --help`, all three argvs carry the flag. The check, the probe and
     the cache-set all happen under one lock, so a caller that arrives while a
     read is in flight waits and is handed the same text;
  H. a 3-ITEM FAN-OUT (the other concurrent shape): same law, same single read;
  G2/H2 (est-sy342.139 FU-B). the same two concurrent shapes with
     `display_title` set — the path that takes the ONE read at the PLAN site,
     outside the managed decision's own lock: still ONE `chat --help` for the
     whole runner. These are the pin for the helper's own `_CLI_HELP_LOCK`
     (legs G/H cannot see it: under `lock_probe_only` — the helper's lock
     nullcontext, the decision lock kept — they stay green and G2/H2 read 3/3);
  I. the near-miss table (`--managed-x` plus the word "managed" in prose, no
     exact token) -> NO flag: the check is exact-token, never a substring;
  J. the runner EVENT for the probe (dispatch.managed_probe) is written ONCE
     per runner and names the outcome (capable | absent | timeout | error |
     off), including the off-switch leg, which says `off` without probing.

Red at origin/main 2f2e5211 (no probe, no flag, no stamp): legs A, E and F
FAIL there; B, C and D pass as today's in-process shape and each goes RED
under mutation of the one production line it names (recorded in the PR
receipt): unconditional append kills B and D; dropping the env check kills C;
dropping the try/except or treating a dead probe as capable kills D; dropping
the cache kills E; dropping the append kills A and E; dropping the stamp
kills F. The concurrency legs (G, H) are red at the pre-H2 head 4a4de2aa,
where the memo lived on a dict copy and nothing serialised the read: three
parallel roots log three probes (the hold's item 2). Leg I is red under the
substring mutant (an exact-token check -> `"--managed" in stdout`), and legs
G/H go red when the lock is removed while the memo stays.
"""
import importlib.util
import json
import os
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
spec = importlib.util.spec_from_file_location("runner_cm", ROOT / "wf.py")
wf = importlib.util.module_from_spec(spec)
spec.loader.exec_module(wf)

FAILED = []

SWITCH_KEYS = ("FAKE_MANAGED_CAP", "FAKE_DT_PROBE_FAIL", "FAKE_DT_PROBE_HANG",
               "FAKE_ARGV_LOG", "FAKE_DT_PROBE_LOG", "WORKFLOW_CHILD_MANAGED",
               "HERMES_HOME", "WF_RUNS_ROOT", "FAKE_LOG", "WORKFLOW_DOOR",
               "FAKE_MANAGED_NEARLINE", "FAKE_DT_PROBE_MS", "FAKE_DT_CAP")


def check(ok, msg, detail=""):
    print(("PASS " if ok else "FAIL ") + msg + (("  " + str(detail)[:300]) if detail and not ok else ""))
    if not ok:
        FAILED.append(msg)


def env_reset():
    for k in SWITCH_KEYS:
        os.environ.pop(k, None)
    # est-pz7hm: managed children are opt-in (WORKFLOW_CHILD_MANAGED=1). The
    # capability legs below exercise the probe with the opt-in set.
    os.environ["WORKFLOW_CHILD_MANAGED"] = "1"


def reset_probe_memo():
    """est-sy342.127 (H2): the help read is PROCESS-level, so every leg that wants
    its own measurement has to clear it — one runner, one read, and a test process
    is one runner. At a head that still keeps the answer per-meta there is nothing
    to clear (each leg builds a fresh meta), which is exactly why the legs were
    independent there and dependent on the copy for their race."""
    memo = getattr(wf, "_CLI_HELP", None)
    if isinstance(memo, dict):
        memo.clear()


def setup():
    """Private HOME + run dir + fake seat; probe/argv logs wired via env."""
    env_reset()
    reset_probe_memo()
    tmp = Path(tempfile.mkdtemp(prefix="wf-child-managed-"))
    home = tmp / "home"
    home.mkdir()
    run = home / "workflows" / "r1"
    (run / "nodes").mkdir(parents=True)
    (run / "gates").mkdir()
    (run / "run.json").write_text(json.dumps({"name": "r1", "node_timeout": 30,
                                              "started": "2099-01-01T00:00:00+00:00"}))
    cap = tmp / "argv.log"
    with open(cap, "w"):
        pass
    pl = tmp / "probe.log"
    os.environ["HERMES_HOME"] = str(home)
    os.environ["FAKE_LOG"] = str(tmp / "fake.log")
    os.environ["FAKE_ARGV_LOG"] = str(cap)
    os.environ["FAKE_DT_PROBE_LOG"] = str(pl)
    os.environ["WORKFLOW_DOOR"] = "off"   # this file pins the argv seam, not admission
    meta = {"_run": run, "hermes_bin": str(ROOT / "tests" / "fake"),
            "_spawn_n": {}, "_procs_lock": threading.Lock(), "_procs": {},
            "_stop": threading.Event(), "node_timeout": 30}
    return run, cap, pl, meta


def drive(node, meta):
    old_home = os.environ.get("HERMES_HOME")
    os.environ["HERMES_HOME"] = str(meta["_run"].parents[1])
    try:
        return wf.run_child(meta, node, {node["id"]: node}, "goal", "", None,
                            attempt=0, skey="wf:r1:" + node["id"])
    finally:
        if old_home is not None:
            os.environ["HERMES_HOME"] = old_home


def argv_lines(cap):
    return [l.split() for l in cap.read_text().splitlines() if l.strip()]


def probe_count(pl):
    return len(pl.read_text().splitlines()) if pl.exists() else 0


def node_rec(run, stem):
    return json.loads((run / "nodes" / f"{stem}.json").read_text())


def mask(argv):
    out, skip = [], False
    for a in argv:
        if skip:
            out.append("@PROMPT")
            skip = False
            continue
        if a == "--query-file":
            out.append(a)
            skip = True
            continue
        out.append(a)
    return out


def run_shape(name, nodes, extra_env):
    """A real runner subprocess over `nodes` (the only shape with real spawn
    threads), with the suite's own pacing pin so the wave is genuinely
    concurrent, and its own probe/argv logs. Returns (run_dir, argv_lines,
    probe_lines)."""
    reset_probe_memo()
    tmp = Path(tempfile.mkdtemp(prefix="wf-child-managed-run-"))
    home = tmp / "home"
    runs = home / "workflows"
    runs.mkdir(parents=True)
    rdir = runs / name
    (rdir / "nodes").mkdir(parents=True)
    (rdir / "gates").mkdir()
    (rdir / "graph.json").write_text(json.dumps({"name": name, "nodes": nodes}))
    (rdir / "run.json").write_text(json.dumps(
        {"hermes_bin": str(ROOT / "tests" / "fake"), "concurrency": 4,
         "node_timeout": 60, "retry_backoff": [0.05, 0.05]}))
    cap = tmp / "argv.log"
    with open(cap, "w"):
        pass
    pl = tmp / "probe.log"
    env = dict(os.environ, HERMES_HOME=str(home), WF_RUNS_ROOT=str(runs),
               FAKE_LOG=str(tmp / "fake.log"), FAKE_ARGV_LOG=str(cap),
               FAKE_DT_PROBE_LOG=str(pl), WORKFLOW_DOOR="off",
               WORKFLOW_SPAWN_SPACING_S="0",       # the wave must genuinely overlap
               **extra_env)
    p = subprocess.run([sys.executable, str(ROOT / "wf.py"), "run", name],
                       env=env, capture_output=True, text=True, timeout=180)
    env_reset()
    return rdir, argv_lines(cap), probe_count(pl), p


NODE = {"id": "n1", "type": "agent", "goal": "g"}
BASE = ["chat", "--query-file", "@PROMPT", "--oneshot", "-Q", "--source", "workflow",
        "--continue", "wf:r1:n1#a0", "--create-if-missing"]

# ---- A: help advertises --managed -> the argv carries it, appended last ----
run, cap, pl, meta = setup()
os.environ["FAKE_MANAGED_CAP"] = "1"
r = drive(NODE, meta)
check(r.get("status") == "done", "A: spawn done under a managed-capable CLI", r)
lines = argv_lines(cap)
check(len(lines) == 1 and mask(lines[0]) == BASE + ["--managed"],
      "A: argv == pre-managed shape + --managed appended last", [mask(l) for l in lines])
check(probe_count(pl) == 1, "A: capability measured by exactly one probe before the spawn",
      probe_count(pl))
check(node_rec(run, "n1").get("managed") is True,
      "A/F: the spawn record stamps managed=true on the capable decision",
      node_rec(run, "n1"))
env_reset()

# ---- B: help does NOT advertise it -> omitted, and the omission is measured ----
run, cap, pl, meta = setup()
r = drive(NODE, meta)
check(r.get("status") == "done", "B: spawn done under an incapable CLI", r)
lines = argv_lines(cap)
check(len(lines) == 1 and mask(lines[0]) == BASE,
      "B: not-capable -> argv byte-identical to the pre-managed baseline",
      [mask(l) for l in lines])
check(probe_count(pl) == 1, "B: the omission is MEASURED, not assumed (one probe)",
      probe_count(pl))
check(node_rec(run, "n1").get("managed") is False,
      "B/F: the spawn record stamps managed=false on the omitted decision",
      node_rec(run, "n1"))
env_reset()

# ---- C: the operator off-switch turns the feature off WITHOUT probing ----
run, cap, pl, meta = setup()
os.environ["FAKE_MANAGED_CAP"] = "1"
os.environ["WORKFLOW_CHILD_MANAGED"] = "0"
r = drive(NODE, meta)
lines = argv_lines(cap)
check(r.get("status") == "done" and len(lines) == 1 and mask(lines[0]) == BASE,
      "C: WORKFLOW_CHILD_MANAGED=0 -> no flag even on an advertising CLI",
      [mask(l) for l in lines])
check(probe_count(pl) == 0,
      "C: the off-switch skips the probe subprocess entirely", probe_count(pl))
check(node_rec(run, "n1").get("managed") is False,
      "C/F: the off-switch stamps managed=false (the decision is still legible)",
      node_rec(run, "n1"))
env_reset()

# ---- C2: only the exact "1" opts in; unset or any other value is off ----
for _tag, _env in (("C2-unset", None), ("C2-other", "off")):
    run, cap, pl, meta = setup()
    os.environ["FAKE_MANAGED_CAP"] = "1"
    if _env is None:
        os.environ.pop("WORKFLOW_CHILD_MANAGED", None)
    else:
        os.environ["WORKFLOW_CHILD_MANAGED"] = _env
    r = drive(NODE, meta)
    lines = argv_lines(cap)
    check(r.get("status") == "done" and len(lines) == 1 and mask(lines[0]) == BASE,
          f"{_tag}: in-process by default — no --managed, no probe",
          [mask(l) for l in lines])
    check(node_rec(run, "n1").get("managed") is False,
          f"{_tag}: opt-in only — the managed decision is off and the stamp is false",
          (mask(lines[0]), node_rec(run, "n1").get("managed")))
    env_reset()

# ---- D1: probe exits non-zero -> fail OPEN: no flag, spawn runs ----
run, cap, pl, meta = setup()
os.environ["FAKE_MANAGED_CAP"] = "1"
os.environ["FAKE_DT_PROBE_FAIL"] = "1"
r = drive(NODE, meta)
lines = argv_lines(cap)
check(r.get("status") == "done", "D1: a dead probe never refuses the spawn", r)
check(len(lines) == 1 and mask(lines[0]) == BASE,
      "D1: dead probe -> no flag (in-process argv, today's shape)",
      [mask(l) for l in lines])
check(node_rec(run, "n1").get("managed") is False,
      "D1/F: the probe death is recorded as managed=false, not absent",
      node_rec(run, "n1"))
env_reset()

# ---- D2: probe hangs past the bounded wall -> fail OPEN, bounded, spawn runs ----
run, cap, pl, meta = setup()
os.environ["FAKE_MANAGED_CAP"] = "1"
os.environ["FAKE_DT_PROBE_HANG"] = "30"
_wall_attr = "_CLI_HELP_TIMEOUT_S" if hasattr(wf, "_CLI_HELP_TIMEOUT_S") else "_MANAGED_PROBE_TIMEOUT_S"
_saved_wall = getattr(wf, _wall_attr, None)
if _saved_wall is None:
    check(False, "D2: no bounded probe wall at this head (managed probe absent)")
    env_reset()
else:
    setattr(wf, _wall_attr, 2)
    try:
        t0 = time.time()
        r = drive(NODE, meta)
        spent = time.time() - t0
    finally:
        setattr(wf, _wall_attr, _saved_wall)
    lines = argv_lines(cap)
    check(r.get("status") == "done" and len(lines) == 1 and mask(lines[0]) == BASE,
          "D2: a hanging probe yields no flag and the spawn still runs",
          (r.get("status"), [mask(l) for l in lines]))
    check(spent < 15, "D2: the probe wall is bounded (hang did not ride the spawn)", spent)
    env_reset()

# ---- E + F: one probe per RUNNER across a real 3-node graph; all legs ride it ----
env_reset()
tmp = Path(tempfile.mkdtemp(prefix="wf-child-managed-run-"))
home = tmp / "home"
runs = home / "workflows"
runs.mkdir(parents=True)
rid = "managed71"
rdir = runs / rid
(rdir / "nodes").mkdir(parents=True)
(rdir / "gates").mkdir()
(rdir / "graph.json").write_text(json.dumps(
    {"name": rid, "nodes": [
        {"id": "p1", "type": "agent", "goal": "GOAL-P1"},
        {"id": "p2", "type": "agent", "goal": "GOAL-P2", "after": ["p1"]},
        {"id": "p3", "type": "agent", "goal": "GOAL-P3", "after": ["p2"]}]}))
(rdir / "run.json").write_text(json.dumps(
    {"hermes_bin": str(ROOT / "tests" / "fake"), "concurrency": 4,
     "node_timeout": 60, "retry_backoff": [0.05, 0.05]}))
cap = tmp / "argv.log"
with open(cap, "w"):
    pass
pl = tmp / "probe.log"
env = dict(os.environ, HERMES_HOME=str(home), WF_RUNS_ROOT=str(runs),
           FAKE_LOG=str(tmp / "fake.log"), FAKE_ARGV_LOG=str(cap),
           FAKE_DT_PROBE_LOG=str(pl), FAKE_MANAGED_CAP="1",
           WORKFLOW_DOOR="off")
p = subprocess.run([sys.executable, str(ROOT / "wf.py"), "run", rid],
                   env=env, capture_output=True, text=True, timeout=180)
lines = argv_lines(cap)
check(len(lines) == 3, "E: all three nodes spawned", (p.returncode, len(lines)))
check(all("--managed" in l for l in lines),
      "E: every spawn of the runner carries the flag (cache, not per-spawn gate)",
      [mask(l) for l in lines])
check(probe_count(pl) == 1,
      "E: ONE probe per runner, not per spawn (3 spawns share the cached answer)",
      probe_count(pl))
stamps = []
for stem in ("p1", "p2", "p3"):
    try:
        stamps.append(node_rec(rdir, stem).get("managed"))
    except FileNotFoundError:
        stamps.append("MISSING")
check(stamps == [True, True, True],
      "F: every spawn record carries managed=true (forensics see the ask)", stamps)
done = all(node_rec(rdir, s).get("status") == "done" for s in ("p1", "p2", "p3"))
check(done, "E: the 3-node run committed every node done under the managed argv",
      p.stdout[-300:])
env_reset()

# ---- G: THREE PARALLEL ROOTS — the shape the sequential chain cannot race ----
# Three nodes with no dependencies are one wave, so three spawn threads reach the
# gate at the same instant. The probe sleeps 700 ms (FAKE_DT_PROBE_MS): wide enough
# that an unlocked check-then-set has all three threads inside the window, and a
# memo that rides a per-spawn meta COPY has all three miss it. The law is ONE read
# for the whole runner, so the log stays one line and every argv still carries it.
_rdir, _lines, _probes, _p = run_shape(
    "managed71-parallel",
    [{"id": f"r{i}", "type": "agent", "goal": f"GOAL-R{i}"} for i in (1, 2, 3)],
    {"FAKE_MANAGED_CAP": "1", "FAKE_DT_PROBE_MS": "700"})
check(len(_lines) == 3, "G: all three parallel roots spawned", (_p.returncode, len(_lines)))
check(all("--managed" in l for l in _lines),
      "G: all three concurrent argvs carry the flag", [mask(l) for l in _lines])
check(_probes == 1,
      "G/H2: THREE PARALLEL SPAWNS = ONE `chat --help` (lock-guarded once-per-runner)",
      _probes)

# ---- H: the other concurrent shape — a 3-ITEM FAN-OUT ----
_rdir, _lines, _probes, _p = run_shape(
    "managed71-fan",
    [{"id": "fan", "type": "agent",
      "fanout": {"items": [{"goal": f"GOAL-FAN-{i}"} for i in (1, 2, 3)],
                 "quorum_mode": "all"}}],
    {"FAKE_MANAGED_CAP": "1", "FAKE_DT_PROBE_MS": "700"})
check(len(_lines) == 3, "H: all three fan items spawned", (_p.returncode, len(_lines)))
check(all("--managed" in l for l in _lines),
      "H: all three fan-item argvs carry the flag", [mask(l) for l in _lines])
check(_probes == 1,
      "H/H2: a THREE-ITEM FAN-OUT = ONE `chat --help` (same single read)", _probes)

# ---- G2/H2 (est-sy342.139 FU-B): the SAME shapes on the DISPLAY-TITLE path ----
# G and H pin the ONE read through the managed decision, and that decision owns a
# lock of its own (the check-set-and-stamp at `_child_managed_requested`). The
# display-title answer is taken at the plan site, OUTSIDE that lock, so its only
# serialization is the helper's own `_CLI_HELP_LOCK`. Under the `lock_probe_only`
# mutant — the helper's lock replaced by a nullcontext, the managed-decision lock
# kept — legs G and H stay green (the decision lock still admits one reader) while
# the race probe reads 3/3 here: three threads reach the plan site, each finds the
# memo empty, each starts the 700 ms read. These two legs are the pin for the
# helper's own lock on that path (FAKE_DT_CAP=1 advertises the pair,
# FAKE_DT_PROBE_MS holds the read open across the wave).
_rdir, _lines, _probes, _p = run_shape(
    "managed71-dt-parallel",
    [{"id": f"r{i}", "type": "agent", "goal": f"GOAL-DTR{i}", "display_title": f"label-r{i}"}
     for i in (1, 2, 3)],
    {"FAKE_MANAGED_CAP": "1", "FAKE_DT_CAP": "1", "FAKE_DT_PROBE_MS": "700"})
check(len(_lines) == 3, "G2: all three labelled parallel roots spawned",
      (_p.returncode, len(_lines)))
check(all("--display-title" in l for l in _lines),
      "G2: all three concurrent argvs carry the pair (the cached answer served "
      "every root)", [mask(l)[-4:] for l in _lines])
check(_probes == 1,
      "G2/FU-B: THREE PARALLEL LABELLED SPAWNS = ONE `chat --help` (the helper's "
      "own lock, not the managed decision's)", _probes)

_rdir, _lines, _probes, _p = run_shape(
    "managed71-dt-fan",
    [{"id": "fan", "type": "agent", "goal": "GOAL-DTF", "display_title": "label-fan",
      "fanout": {"items": [{"goal": f"GOAL-DTF-{i}"} for i in (1, 2, 3)],
                 "quorum_mode": "all"}}],
    {"FAKE_MANAGED_CAP": "1", "FAKE_DT_CAP": "1", "FAKE_DT_PROBE_MS": "700"})
check(len(_lines) == 3, "H2: all three labelled fan items spawned",
      (_p.returncode, len(_lines)))
# `display_title` is a NODE field (a fan item carries no label of its own), so
# every item of the labelled fan node rides the same pair — the label law is the
# gateway's fresh-only stamp, the probe-count law is what this leg pins.
check(all("--display-title" in l for l in _lines),
      "H2: all three labelled fan-item argvs carry the pair", [mask(l)[-4:] for l in _lines])
check(_probes == 1,
      "H2/FU-B: a THREE-ITEM LABELLED FAN-OUT = ONE `chat --help` (same lock, "
      "display-title face)", _probes)

# ---- I: the near-miss table — exact token, never a substring ----
run, cap, pl, meta = setup()
os.environ["FAKE_MANAGED_NEARLINE"] = "1"      # `--managed-x` + prose "managed"
r = drive(NODE, meta)
lines = argv_lines(cap)
check(r.get("status") == "done",
      "I: a near-miss help table never refuses the spawn", r)
check(len(lines) == 1 and mask(lines[0]) == BASE,
      "I: `--managed-x` / prose 'managed' is NOT the option — no flag "
      "(red under the substring mutant)", [mask(l) for l in lines])
check(node_rec(run, "n1").get("managed") is False,
      "I: the near-miss measures as absent, not capable", node_rec(run, "n1"))
env_reset()

# ---- J: FU-4 — the probe outcome is a runner event, written ONCE per runner ----
def probe_events(rdir):
    p = rdir / "events.jsonl"
    if not p.exists():
        return []
    return [json.loads(l) for l in p.read_text().splitlines() if l.strip()
            and json.loads(l).get("event") == "dispatch.managed_probe"]


_rdir, _lines, _probes, _p = run_shape(
    "managed71-event",
    [{"id": f"e{i}", "type": "agent", "goal": f"GOAL-E{i}"} for i in (1, 2, 3)],
    {"FAKE_MANAGED_CAP": "1"})
_ev = probe_events(_rdir)
check(len(_ev) == 1, "J: THREE spawns, ONE probe event", [e.get("outcome") for e in _ev])
check(bool(_ev) and _ev[0].get("outcome") == "capable",
      "J: the event names the outcome it measured", _ev[:1])
_rdir, _lines, _probes, _p = run_shape(
    "managed71-event-off",
    [{"id": f"o{i}", "type": "agent", "goal": f"GOAL-O{i}"} for i in (1, 2, 3)],
    {"FAKE_MANAGED_CAP": "1", "WORKFLOW_CHILD_MANAGED": "0"})
_ev = probe_events(_rdir)
check(len(_ev) == 1 and _ev[0].get("outcome") == "off",
      "J: the off-switch says so once, as `off`, without probing", (_ev[:1], _probes))
check(_probes == 0, "J: the off-switch event costs no probe subprocess", _probes)
_rdir, _lines, _probes, _p = run_shape(
    "managed71-event-dead",
    [{"id": "d1", "type": "agent", "goal": "GOAL-D1"}],
    {"FAKE_MANAGED_CAP": "1", "FAKE_DT_PROBE_FAIL": "1"})
_ev = probe_events(_rdir)
check(len(_ev) == 1 and _ev[0].get("outcome") == "error",
      "J: a probe death names `error` (not absent, not silent)", _ev[:1])
env_reset()

print("RESULT", "FAILED " + json.dumps(FAILED) if FAILED else "ok")
sys.exit(1 if FAILED else 0)
