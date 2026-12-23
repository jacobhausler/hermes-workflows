"""est-m4ep3: a second ready wait gate starves every spawn while another wait
gate is parked (hermes-workflows 2.8.1, _sched_tick wait-gate branch).

Field: run 20990101-000091-fixturexxxxxxxx (4 root wait gates) parked one wait
gate and then started NO root agent; a pump pass kept picking the next pending
wait gate and returning 'pass' before the spawn stage. Rebuilt here as the two
probe graphs the bead spec names, plus the N-concurrent leg its acceptance
sentence requires:

  (1) TWO-GATES PROBE: gate_long (wait_s 8) and gate_short (wait_s 2) are both
      root-ready alongside an echo that commits in the same instant; worker_a
      runs after that echo. gate_short must release at its OWN 2 s deadline and
      worker_a must start WHILE gate_long is still parked (its deadline 8 s).
  (2) CONTROL: one root wait gate plus one ready agent — the agent starts
      while the gate parks its own deadline.
  (3) N CONCURRENT ROOT WAIT GATES (wait_s 3, 1, 2 declared out of order):
      every timer arms on the same pass and each releases at its own deadline,
      never before it, never behind its siblings' clocks.

At origin/main (pre-fix): the pick parks gate_long synchronously; every pump
pass meets gate_short, returns 'pass' ahead of the spawn stage, and neither
gate_short nor worker_a moves until gate_long ends — (1) and (3) go RED.
Real runner (wf.main in-process) + fake hermes child; no engine byte mocked.

LOAD-SAFE JUDGING (est-og0o8, main push run 3149 shard 5/16 red): runner event
`ts` is SECOND-granularity (wfcommon.now_iso timespec="seconds"), so two
releases one wait apart that both land after a busy-runner stall floor to the
same second and a strict `<` between them went red with the engine correct.
This test therefore drives the real scheduler against a fixture clock that
only the scheduler's own sleep advances:
  - all timers arm on the same pass  -> their parked-mirror `started` (the
    engine's own float clock) values are IDENTICAL;
  - each timer releases AT its own deadline -> the clock reading at the
    by-timer `gate.released` row equals `started + wait_s` exactly (never
    before, never late, no wall-clock window), and the committed machine
    answer's `waited_s` equals wait_s;
  - releases follow deadline order in the event journal regardless of
    declaration order;
  - a ready agent starts while a gate is parked: the clock never advances
    while an executor lane is live, so real worker-thread latency cannot move
    a deadline; the worker's `node.started` journal row precedes every
    release row, and the scheduler submitted it while the timers were armed.
Deadlines are separated (1/2/3 s, 2/8 s) and the controlled clock wakes only
at the nearest next_check, so co-due gate service never enters this leg: when
several armed timers are overdue in one pass after an external stall, the
scheduler's declaration-order enumeration law (references/grammar.md, the
est-1n7gx pick law) governs that tie, not this test.
Issue #651 law: the fixture home lives OUTSIDE the checkout (linked worktree
residency rule).
"""
import json
import os
import sys
import tempfile
import threading
import time as real_time
from pathlib import Path

HERE = Path(__file__).resolve().parent
BUILD = HERE.parent
ROOT = BUILD
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(ROOT))

SCRATCH = Path(tempfile.mkdtemp(prefix="wf-home-m4ep3-")).resolve()
home = SCRATCH
(home / "config.yaml").write_text("model:\n  default: seat-default\n")
runs = home / "workflows"
runs.mkdir()

for _k in ("HERMES_SESSION_ID", "HERMES_UI_SESSION_ID", "HERMES_WF_RUN_ID",
           "HERMES_WF_RUN_DIR", "WF_RUN_ID", "WF_RUN_DEPTH",
           "HERMES_WRITE_SAFE_ROOT", "HERMES_WRITE_SAFE_ROOT_EXTRA",
           "HERMES_QUIET_TURN_REPORT_FILE", "PYTHONPATH"):
    os.environ.pop(_k, None)
os.environ.update({"HOME": str(home), "HERMES_HOME": str(home),
                   "TMPDIR": str(SCRATCH), "WF_RUNS_ROOT": str(runs),
                   "WF_ARGV_STABLE_ROOTS": str(home),
                   "FAKE_LOG": str(home / "fake.log"),
                   "FAKE_PROMPT_LOG": str(home / "prompts.log"),
                   "WORKFLOW_CHILD_MANAGED": "0",
                   "WORKFLOW_SPAWN_SPACING_S": "0"})

from wf_caller_scrub import scrub_caller_identity  # noqa: E402

scrub_caller_identity()
import wf  # noqa: E402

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


def one(lst):
    return lst[0] if isinstance(lst, list) and len(lst) == 1 else None


class FakeClock:
    """Controllable engine clock: only the scheduler thread moves time, and
    only through its own time.sleep() calls. Worker threads read the frozen
    value and real-sleep their (short) polls, so real CPU/thread latency can
    never move a timer deadline."""

    def __init__(self, t0):
        self.now = float(t0)
        self._scheduler_tid = threading.get_ident()

    def time(self):
        return self.now

    def monotonic(self):
        return self.now

    def time_ns(self):
        return int(self.now * 1_000_000_000)

    def monotonic_ns(self):
        return int(self.now * 1_000_000_000)

    def sleep(self, seconds):
        s = max(0.0, float(seconds))
        if threading.get_ident() == self._scheduler_tid:
            self.now += s
        else:
            real_time.sleep(min(s, 0.05))

    def __getattr__(self, name):
        return getattr(real_time, name)


def mkrun(name, graph):
    run = runs / f"20990101-1400{len(list(runs.iterdir())):02d}-{name}"
    (run / "nodes").mkdir(parents=True)
    (run / "gates").mkdir()
    (run / "graph.json").write_text(json.dumps(graph))
    (run / "run.json").write_text(json.dumps(
        {"name": name, "hermes_bin": str(HERE / "fake"), "concurrency": 4,
         "node_timeout": 30, "started": "2099-01-01T00:00:00+00:00"}))
    return run


def run_engine(run, t0=1_700_000_000.0):
    """Run the real wf.main(run) under FakeClock; capture the clock reading
    at each gate.parked / gate.released journal row (the wrapper only records,
    it calls the engine's own log verbatim)."""
    clock = FakeClock(t0)
    marks = []
    old_time, old_log = wf.time, wf.log

    def mark_log(run_dir, ev, **kw):
        if ev in ("gate.parked", "gate.released"):
            marks.append({"event": ev, "node": kw.get("node"),
                          "by": kw.get("by"), "t": clock.time()})
        return old_log(run_dir, ev, **kw)

    if wf._LOCK_FD is not None:
        os.close(wf._LOCK_FD)
        wf._LOCK_FD = None
    wf._EXIT_WRITTEN[0] = False
    wf.time = clock
    wf.log = mark_log
    try:
        outcome = wf.main(run.name)
    finally:
        wf.log = old_log
        wf.time = old_time
        if wf._LOCK_FD is not None:
            os.close(wf._LOCK_FD)
            wf._LOCK_FD = None
    return outcome, clock, marks


def events(run):
    return [json.loads(l) for l in (run / "events.jsonl").read_text().splitlines()]


def ev_index(ev, event, node, by=None):
    for i, e in enumerate(ev):
        if (e["event"] == event and e.get("node") == node
                and (by is None or e.get("by") == by)):
            return i
    return None


def park_started(run, node):
    pk = json.loads((run / "gates" / f"{node}.parked.json").read_text())
    return pk.get("started")


def machine_answer(run, node):
    p = run / "gates" / f"{node}.machine.json"
    return json.loads(p.read_text()) if p.exists() else {}


def release_marks(marks, node):
    return [m["t"] for m in marks
            if m["event"] == "gate.released" and m["node"] == node
            and m["by"] == "timer"]


def release_rows(ev, node):
    return [e for e in ev if e["event"] == "gate.released"
            and e.get("node") == node and e.get("by") == "timer"]


def own_deadline_ok(run, marks, node, wait_s):
    """True iff the timer released AT its engine-recorded deadline: the parked
    mirror's float `started` + the declared wait_s, compared exactly against
    the fixture clock reading at the by-timer release row. Also requires the
    committed machine answer's waited_s == wait_s. No wall-clock window."""
    started = park_started(run, node)
    ans = machine_answer(run, node)
    rel_ts = release_marks(marks, node)
    rel = one(rel_ts)
    deadline = started + wait_s if isinstance(started, (int, float)) else None
    passed = (deadline is not None and rel is not None
              and abs(rel - deadline) <= 1e-6
              and ans.get("answer") == "timer"
              and ans.get("waited_s") == int(wait_s)
              and json.loads((run / "gates" / f"{node}.parked.json").read_text()).get("state") == "released")
    return passed, {"started": started, "deadline": deadline,
                    "release_t": rel, "waited_s": ans.get("waited_s")}


# ---- (1) TWO-GATES PROBE: short gate + worker_a move while long gate parks ----
g = {"name": "two-gates", "nodes": [
    {"id": "seed", "type": "echo", "output": {"tick": 1}},
    {"id": "gate_long", "type": "gate", "wait": {"wait_s": 8}},
    {"id": "gate_short", "type": "gate", "wait": {"wait_s": 2}},
    {"id": "worker_a", "type": "agent", "after": ["seed"], "goal": "A OK"},
]}
run = mkrun("two-gates", g)
outcome, clock, marks = run_engine(run)
ev = events(run)
check(len(release_rows(ev, "gate_long")) == 1 and len(release_rows(ev, "gate_short")) == 1,
      f"both timer gates released by timer (long={release_rows(ev, 'gate_long')}, "
      f"short={release_rows(ev, 'gate_short')})")
st = json.loads((run / "runner_exit.json").read_text())
check(st.get("reason") == "done", f"two-gates run closed done: {st.get('reason')}")
_ok, _d = own_deadline_ok(run, marks, "gate_long", 8)
check(_ok, f"gate_long released AT its recorded 8 s deadline "
           f"(start={_d['started']}, deadline={_d['deadline']}, "
           f"release_t={_d['release_t']}, waited_s={_d['waited_s']})")
_ok, _d = own_deadline_ok(run, marks, "gate_short", 2)
check(_ok, f"gate_short released AT its recorded 2 s deadline "
           f"(start={_d['started']}, deadline={_d['deadline']}, "
           f"release_t={_d['release_t']}, waited_s={_d['waited_s']})")
i_w = ev_index(ev, "node.started", "worker_a")
i_long = ev_index(ev, "gate.released", "gate_long", by="timer")
i_short = ev_index(ev, "gate.released", "gate_short", by="timer")
check(i_w is not None, "worker_a started")
check(i_w is not None and i_long is not None and i_w < i_long,
      f"worker_a started WHILE gate_long was still parked "
      f"(start idx={i_w}, long release idx={i_long})")
check(i_w is not None and i_short is not None and i_w < i_short,
      f"worker_a started without waiting behind either gate "
      f"(start idx={i_w}, short release idx={i_short})")
check(i_short is not None and i_long is not None and i_short < i_long,
      f"the short gate's release precedes the long gate's "
      f"(indices {i_short} < {i_long})")

# ---- (2) CONTROL: one wait gate + one ready agent ----
g = {"name": "one-gate", "nodes": [
    {"id": "gate", "type": "gate", "wait": {"wait_s": 2}},
    {"id": "worker", "type": "agent", "goal": "OK"},
]}
run = mkrun("one-gate", g)
outcome, clock, marks = run_engine(run)
ev = events(run)
grel = release_rows(ev, "gate")
_g = one(grel)
ws_ev = ev_index(ev, "node.started", "worker")
i_g = ev_index(ev, "gate.released", "gate", by="timer")
check(_g is not None and ws_ev is not None and i_g is not None and ws_ev < i_g,
      f"control: the ready agent starts while the single gate parks "
      f"(start idx={ws_ev}, gate release idx={i_g})")
_ok, _d = own_deadline_ok(run, marks, "gate", 2)
check(_ok, f"control: the gate released AT its recorded 2 s deadline "
           f"(start={_d['started']}, deadline={_d['deadline']}, "
           f"release_t={_d['release_t']}, waited_s={_d['waited_s']})")
st = json.loads((run / "runner_exit.json").read_text())
check(st.get("reason") == "done", "control: run closed done")

# ---- (3) N CONCURRENT ROOT WAIT GATES, declared out of deadline order ----
g = {"name": "n-gates", "nodes": [
    {"id": "g3", "type": "gate", "wait": {"wait_s": 3}},
    {"id": "g1", "type": "gate", "wait": {"wait_s": 1}},
    {"id": "g2", "type": "gate", "wait": {"wait_s": 2}},
]}
run = mkrun("n-gates", g)
outcome, clock, marks = run_engine(run)
ev = events(run)
parks = {n: ev_index(ev, "gate.parked", n) for n in ("g1", "g2", "g3")}
rels = {n: release_rows(ev, n) for n in ("g1", "g2", "g3")}
rel_idx = {n: ev_index(ev, "gate.released", n, by="timer") for n in ("g1", "g2", "g3")}
check(all(parks[n] is not None for n in parks), "all three timers journalled gate.parked")
check(all(len(rels[n]) == 1 for n in rels), "all three timers released by timer")
starts = {n: park_started(run, n) for n in ("g1", "g2", "g3")}
check(all(isinstance(v, (int, float)) for v in starts.values())
      and len(set(starts.values())) == 1,
      f"all three timers armed on the same scheduler pass: identical recorded "
      f"start clock ({starts})")
check(all(parks[n] is not None and rel_idx[n] is not None for n in parks)
      and max(parks.values()) < min(rel_idx.values()),
      f"every gate.parked journal row precedes every timer release "
      f"(parks={parks}, releases={rel_idx})")
_deadlines = {n: (starts[n] + want if isinstance(starts[n], (int, float)) else None)
              for n, want in (("g1", 1.0), ("g2", 2.0), ("g3", 3.0))}
check(all(isinstance(v, float) for v in _deadlines.values())
      and _deadlines["g1"] < _deadlines["g2"] < _deadlines["g3"],
      f"engine-recorded deadlines follow wait_s regardless of declaration order "
      f"({_deadlines})")
check(all(rel_idx[n] is not None for n in rel_idx)
      and rel_idx["g1"] < rel_idx["g2"] < rel_idx["g3"],
      f"timer releases follow deadline order regardless of declaration order "
      f"(indices g1={rel_idx['g1']}, g2={rel_idx['g2']}, g3={rel_idx['g3']})")
for n, want in (("g1", 1.0), ("g2", 2.0), ("g3", 3.0)):
    _ok, _d = own_deadline_ok(run, marks, n, want)
    check(_ok, f"{n} released AT its recorded {want:.0f} s deadline "
               f"(start={_d['started']}, deadline={_d['deadline']}, "
               f"release_t={_d['release_t']}, waited_s={_d['waited_s']})")
st = json.loads((run / "runner_exit.json").read_text())
check(st.get("reason") == "done", "n-gates run closed done")

print(f"{'FAILED' if fails else 'ALL'}: {ok} pass, {fails} fail")
raise SystemExit(1 if fails else 0)
