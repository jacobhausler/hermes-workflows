"""est-sy342.62 + est-sy342.63: a timed-out machine gate re-parks FRESH, and the
timeout failure names the probe's own complaint.

Field case (four research rooms, 2026-12-06): a check gate's probe died on a
wrong provider name, the park hit its wall, the operator fixed the spec and
redrove — and every redrive logged `gate.wait_timeout` AGAIN in the same second
with no `gate.parked` and zero probe runs. The cause is the re-park anchor law
(bd_2026-11-13-oaro) reading the parked mirror unconditionally: that law is
written for a park that is still LIVE (a pump pass, a restarted runner), while
the timeout arm's own `state: "timeout"` stamp marks a park that ENDED. Re-entry
over an ended park inherited the expired wall, so the relaunched runner
re-committed the same failure without dispatching anything — and the fresh empty
probe face overwrote the only copy of the stderr tail on the node record, which
is the second half of this pair: the operator could read "timed out" and nothing
else.

Laws pinned here:
  1 [342.62, RED before] real runner, check gate with a short wall whose probe
     fails until a flag file exists: the run ends failed on the timeout; create
     the flag; redrive. A THIRD `gate.parked` row appears (the redrive bought a
     fresh window), the probe runs again after the redrive, and the gate releases
     with the run done — with exactly the two REAL walls journalled.
  B [342.62 control, green before AND after] re-entry over a LIVE mirror keeps the
     original `started`, the original `deadline`, the attempt count and the
     watchdog clock, and logs no second `gate.parked`: the anchor law to the byte.
  G [342.62, RED before] the same ended-mirror decision covers the persisted
     park-watchdog clock: a redrive over a dead park whose elapsed box already
     passed the timebox must PROBE, not settle the fresh park failed before its
     first dispatch.
  W [342.83, RED before] the park watchdog's own settlement ends the park on the
     mirror already stored: `gate.watchdog_settled` stamps `state:
     "watchdog_settled"`, so a same-fingerprint redrive takes the fresh-park
     branch exactly as it does over a mirror stamped `timeout` — probe dispatched
     before any settle, new window, attempt reset, watchdog clock restarted, one
     new `gate.parked` row, no second settle — while live re-entry of a still-open
     park keeps its exact window (leg B).
  L [342.83 close, RED before] the settled mirror the build SHIPPED before this
     stamp exists is normal persisted data, not malformed input: fingerprint-
     valid, with the terminal evidence ONLY inside the watch dict
     (`watch.settled: "timebox"`, no top-level `state`). The ended-park guards
     must read that evidence too, so the FIRST admitted retry after an upgrade
     dispatches — fresh window, watchdog clock restarted, one new `gate.parked`
     row, no second settle — with no record migration and no second record.
  2 [342.63, RED before] a check gate whose probe exits 1 with a known stderr
     line: after the timeout the `status` answer shows that line in the failed
     node's error, as `...; last probe exit 1: <line>`.
  3 [342.63, RED before] a redrive whose fresh park times out again with a
     DIFFERENT stderr line shows the newer line — never the stale one, never an
     empty face.
  4 [342.63, RED before] a multi-line, over-long stderr yields ONE line of at
     most 160 characters with no control characters, and a credential inside
     probe output is redacted by the ONE choke the error text already rides.
     The invisible characters sit INSIDE the first 40 characters of the shown
     line — U+0080 (C1 control), U+202E (bidi override), U+0007, U+2028 (line
     separator) — so a leg whose fold did nothing cannot pass by clipping them
     past character 160; the words on both sides of each must survive, and the
     shown line must equal the folded text cut at 160 (the fold precedes the
     clip, so the clip counts what the operator sees). est-sy342.84: the same
     witnesses also read the DECODED public status answer — the
     `failed_nodes[].error` that the real serialized status door ships must
     carry that identical bounded line and window-exit code, not just the
     node record.
  E [342.63, RED before] re-entry over a LIVE park seeds the last probe's
     evidence from the mirror: the park's own timeout diagnostic names the
     newest probe that ran in it, whichever pass ran it, with the window, the
     attempt and the single `gate.parked` row untouched. est-sy342.84: the
     decoded `failed_nodes[].error` from the real serialized status door must
     give that same bounded line and exit code directly.
  R [342.63 control] nothing is carried across a REDRIVE: a fresh window over a
     mirror stamped `timeout` reports no exit code and no stale line.
  F [342.63] a gate that ran no probe, and a timer (`wait_s`) gate, keep today's
     text byte-for-byte.
  C [342.63] the `gate.wait_timeout` EVENT keeps the tail stripped: the read model
     tails events.jsonl at 64 KiB (`wfcommon._EVENTS_TAIL_WINDOW`), so the fat tail
     belongs on the node record and the event stays a small counter row.

Issue #651 law: the fixture home lives OUTSIDE the checkout.
"""
import importlib.util
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import unicodedata
from datetime import datetime
from pathlib import Path

HERE = Path(__file__).resolve().parent
BUILD = HERE.parent
home = Path(tempfile.mkdtemp(prefix="wf-home-sy34262-")).resolve()
os.environ["HERMES_HOME"] = str(home)
os.environ["WF_RUNS_ROOT"] = str(home / "workflows")
os.environ["WF_ARGV_STABLE_ROOTS"] = str(home)
os.environ["WF_PARK_WATCHDOG"] = "1"          # leg G needs the watchdog; the law is env-override, not off
os.environ.pop("HERMES_SESSION_ID", None)
(home / "config.yaml").write_text("model:\n  default: seat-default\n")
sys.path.insert(0, str(BUILD))
sys.path.insert(0, str(HERE))
import wfcommon  # noqa: E402
sys.modules.pop("hermes_cli.config", None)
spec = importlib.util.spec_from_file_location("door_sy34262", BUILD / "__init__.py")
door = importlib.util.module_from_spec(spec)
spec.loader.exec_module(door)
import wf_test_isolation  # noqa: E402   # #71 writer pin: WF_RUNS_ROOT + this import
wf_test_isolation.install(door)
specw = importlib.util.spec_from_file_location("wf_sy34262", BUILD / "wf.py")
wf = importlib.util.module_from_spec(specw)
specw.loader.exec_module(wf)

fails, passed = [], [0]


def check(cond, msg):
    """Non-raising: one run prints the whole red/green table; the exit code at the
    end is the verdict, so a leg's neighbour never hides its own result."""
    print(("PASS " if cond else "FAIL ") + msg)
    if cond:
        passed[0] += 1
    else:
        fails.append(msg)


def call(**a):
    return json.loads(door.handle(a))


fake = str(HERE / "fake")
runs = home / "workflows"
runs.mkdir()
COUNTER = home / "probe.count"
FLAG = home / "ready.flag"
MSG = home / "probe.msg"
MSG.write_text("seeded-research phase failed: NotFoundError provider=research-fast\n")
(home / "probe.sh").write_text(
    "#!/bin/sh\n"
    "# est-sy342.62/.63 fixture probe: counts its own dispatches, succeeds once the\n"
    "# flag exists, and otherwise prints whatever the message file holds on stderr.\n"
    f"echo x >> '{COUNTER}'\n"
    f"if [ -f '{FLAG}' ]; then exit 0; fi\n"
    f"cat '{MSG}' >&2\n"
    "exit 1\n")
(home / "probe.sh").chmod(0o755)
PROBE = [str(home / "probe.sh")]
ENV = {**os.environ, "HERMES_HOME": str(home), "WF_RUNS_ROOT": str(runs),
       "WF_ARGV_STABLE_ROOTS": str(home), "HERMES_WF_HERMES_BIN": "offline",
       # the fixture's invisible characters ride the probe's stderr as UTF-8: pin
       # the codec on both sides so no leg depends on the seat's locale.
       "PYTHONUTF8": "1",
       "FAKE_LOG": str(home / "fake.log"), "FAKE_PROMPT_LOG": str(home / "prompts.log")}
_seq = [0]


def mkrun(name, wait):
    _seq[0] += 1
    run = runs / f"20990101-1300{_seq[0]:02d}-{name}"
    (run / "nodes").mkdir(parents=True)
    (run / "gates").mkdir()
    (run / "graph.json").write_text(json.dumps(
        {"name": name, "nodes": [{"id": "w", "type": "gate", "wait": wait}]}))
    (run / "run.json").write_text(json.dumps(
        {"name": name, "hermes_bin": fake, "concurrency": 4, "node_timeout": 60,
         "started": "2099-01-01T00:00:00+00:00"}))
    return run


def gate_node(wait):
    return {"id": "w", "type": "gate", "wait": wait}


def boot(run, timeout=90):
    return subprocess.run([sys.executable, str(BUILD / "wf.py"), "run", run.name],
                          capture_output=True, text=True, timeout=timeout, env=ENV).stdout


def drive(run, wait, eats=None):
    """One in-process park pass over `wait`; `eats` is the marker-eater's return
    queue (the first non-None, or the queue running out, ends the pass)."""
    gate = gate_node(wait)
    q = list(eats) if eats is not None else None

    def eat():
        if q is None:
            return None
        return q.pop(0) if q else "stopped"
    return wf.park_gate(run, gate, {gate["id"]: gate}, eat)


def events(run):
    try:
        return [json.loads(l) for l in (run / "events.jsonl").read_text(encoding="utf-8").splitlines()]
    except FileNotFoundError:
        return []


def evts(run, event, node=None):
    out = [e for e in events(run) if e["event"] == event]
    return [e for e in out if node is None or e.get("node") == node]


def ts(run, event, node):
    return [datetime.fromisoformat(r["ts"]).timestamp() for r in evts(run, event, node)]


def mirror(run):
    return json.loads((run / "gates" / "w.parked.json").read_text(encoding="utf-8"))


def rec(run):
    return json.loads((run / "nodes" / "w.json").read_text(encoding="utf-8"))


def probes():
    return len(COUNTER.read_text().splitlines()) if COUNTER.exists() else 0


def wait_terminal(rid, deadline_s=60.0):
    end = time.time() + deadline_s
    st = {}
    while time.time() < end:
        st = call(action="status", run_id=rid, detail="full")
        if st.get("status") in ("done", "failed"):
            return st
        time.sleep(0.2)
    return st


def failing(msg=None):
    """Reset the fixture probe to its failing phase (leg 1's release leg leaves the
    flag behind, and every other leg needs the probe to keep saying no). Written as
    UTF-8 so a leg's invisible characters reach the probe regardless of locale."""
    FLAG.unlink(missing_ok=True)
    if msg is not None:
        MSG.write_text(msg, encoding="utf-8")


def jload(path):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


LEGS = set((os.environ.get("SY34262_LEGS") or "1,B,G,2,3,4,F,C,E,R,W,L").split(","))
# est-1jqs1: a loaded runner killed this leg's probe with SIGKILL at the
# per-attempt budget (the legacy min(every_s, 300) cadence cap clamped to the
# last few milliseconds of the wall), so the timeout error named `exit -9`
# instead of the probe's own line. Each wall now dispatches ONE probe with an
# explicit check_timeout_s (decoupled from the cadence) and a wall long enough
# to let the probe finish; every_s >= timeout_s keeps a retry from starting
# inside the deadline clamp. Forcing: a probe that sleeps 0.35 s on the
# redaction leg (the review-251 diff) reds the old shape and passes this one.
WALL = {"until_argv": PROBE, "every_s": 2.0, "check_timeout_s": 5, "timeout_s": 2.0}

# ---- 1 [342.62] with 2/3 [342.63] riding the same parks --------------------
if {"1", "2", "3"} & LEGS:
    failing("seeded-research phase failed: NotFoundError provider=research-fast\n")
    run = mkrun("gaterepark", WALL)
    boot(run)
    check(wfcommon.run_state(run)["status"] == "failed",
          "the first park ends the run FAILED on the wall")
    check(len(ts(run, "gate.parked", "w")) == 1, "the first park journalled ONE gate.parked row")
    check(len(evts(run, "gate.wait_timeout", "w")) == 1 and probes() >= 1,
          f"the wall was reached after real probes ({probes()} dispatches)")
    err = rec(run).get("error", "")
    if "2" in LEGS:
        fn = (call(action="status", run_id=run.name, detail="full").get("failed_nodes")
              or [{}])[0]
        check(fn.get("id") == "w" and fn.get("error") == err,
              f"status's failed_nodes row carries the node's own error verbatim: {err}")
        check(err.endswith("; last probe exit 1: seeded-research phase failed: "
                           "NotFoundError provider=research-fast"),
              f"the timeout error ENDS with the last probe's exit and stderr line: {err}")
    # a redrive over a still-failing probe re-parks, re-probes, and its own
    # complaint replaces the dead park's
    MSG.write_text("phase-2 complaint: NotFoundError model-lane-down\n")
    call(action="redrive", run_id=run.name)
    st = wait_terminal(run.name)
    check(st.get("status") == "failed",
          "the redriven run reaches a terminal verdict again (the probe still fails)")
    err2 = rec(run).get("error", "")
    if "3" in LEGS:
        check(len(ts(run, "gate.parked", "w")) == 2,
              "the redrive bought a FRESH park: a second gate.parked row")
        tail2 = err2.split("last probe exit 1: ", 1)[-1]
        check(err2.endswith("; last probe exit 1: phase-2 complaint: NotFoundError "
                            "model-lane-down"),
              f"the re-timeout names its OWN newer probe line: {err2}")
        check("research-fast" not in tail2,
              "the dead park's line is gone from the tail (a fresh probe, not a carry-over)")
    n_before = probes()
    FLAG.write_text("spec fixed\n")              # the operator's fix, then a redrive
    call(action="redrive", run_id=run.name)
    st = wait_terminal(run.name)
    check(st.get("status") == "done",
          f"the redrive after the fix reaches DONE: {json.dumps(st.get('status'))}")
    check(len(ts(run, "gate.parked", "w")) == 3,
          "every park journalled itself (three parks, three gate.parked rows)")
    check(probes() > n_before,
          f"the probe RAN after the redrive ({n_before} -> {probes()} dispatches)")
    rel = [r for r in evts(run, "gate.released", "w") if r.get("by") == "check"]
    check(len(rel) == 1, f"the gate released by check (the runner's own release row): {rel}")
    check(len(ts(run, "gate.wait_timeout", "w")) == 2,
          "exactly the two real walls timed out (no same-second zero-probe re-timeout)")
    ans = jload(run / "gates" / "w.json") or jload(run / "gates" / "w.machine.json")   # w2-33: machine slot
    check((ans.get("owner_routing") or {}).get("via") == "callback",
          "the released answer still names HOW the routing was earned")

# ---- B [342.62 control]: re-entry over a LIVE park is untouched ----
if "B" in LEGS:
    failing()
    LIVE = {"until_argv": PROBE, "every_s": 0.2, "timeout_s": 600}
    run = mkrun("livepark", LIVE)
    check(drive(run, LIVE, [None]) == "stopped",
          "the first park polled once, then the marker ended the pass")
    m1 = mirror(run)
    check(m1.get("attempt") == 1 and "state" not in m1,
          f"the live mirror records a probe attempt and NO ended state: {json.dumps(m1)[:140]}")
    n_before = probes()
    check(drive(run, LIVE, []) == "stopped",
          "re-entry over the live mirror returns the marker verdict")
    m2 = mirror(run)
    check(len(ts(run, "gate.parked", "w")) == 1, "a live re-park logs NO second gate.parked")
    check(m2.get("started") == m1.get("started") and m2.get("deadline") == m1.get("deadline"),
          f"the live re-park keeps the ORIGINAL window: started {m1.get('started')} "
          f"deadline {m1.get('deadline')}")
    check(m2.get("attempt") == m1.get("attempt") == 1,
          f"the live re-park keeps the attempt count (no reset, no phantom probe): "
          f"{m2.get('attempt')}")
    check((m2.get("watch") or {}).get("blocked_since")
          == (m1.get("watch") or {}).get("blocked_since"),
          "the live re-park keeps the watchdog clock it already ran")
    check(probes() == n_before,
          "the live re-park dispatched nothing before the marker ended the pass")

# ---- G [342.62]: an ended mirror's stale watchdog clock is not inherited ----
if "G" in LEGS:
    failing()
    run = mkrun("clockpark", WALL)
    LIVE = {"until_argv": PROBE, "every_s": 0.2, "timeout_s": 600}
    check(drive(run, LIVE, [None]) == "stopped", "the first park polled once")
    m1 = mirror(run)
    m1.update(state="timeout", attempt=4)                   # the timeout arm's stamp
    m1["watch"]["blocked_since"] = time.time() - 7 * 3600   # an box the watchdog outlived
    (run / "gates" / "w.parked.json").write_text(json.dumps(m1))
    n_before = probes()
    verdict = drive(run, LIVE, [None])
    check(verdict == "stopped",
          f"re-entry over the ENDED mirror keeps parking (no instant watchdog settle): "
          f"{verdict}")
    check(probes() > n_before,
          f"the fresh park DISPATCHED again ({n_before} -> {probes()} dispatches)")
    check(not evts(run, "gate.watchdog_settled", "w"),
          "the dead park's elapsed box never settled the fresh park")
    check(len(ts(run, "gate.parked", "w")) == 2, "the fresh park journalled its own gate.parked")
    m2 = mirror(run)
    check(m2.get("attempt", 99) < 4
          and (m2.get("watch") or {}).get("blocked_since", 0)
          > m1["watch"]["blocked_since"] + 3600,
          f"the attempt count AND the watchdog clock restarted: {json.dumps(m2)[:200]}")

# ---- W [342.83]: a redrive over a WATCHDOG-settled mirror re-parks fresh ----
if "W" in LEGS:
    failing()
    W_LIVE = {"until_argv": PROBE, "every_s": 0.2, "timeout_s": 600}
    run = mkrun("wdogpark", W_LIVE)
    check(drive(run, W_LIVE, [None]) == "stopped",
          "the first park polled once and the marker ended the pass")
    m1 = mirror(run)
    m1.update(attempt=4)                                    # a park with real history
    m1["watch"]["blocked_since"] = time.time() - 7 * 3600   # its box elapsed for real
    (run / "gates" / "w.parked.json").write_text(json.dumps(m1))
    check(drive(run, W_LIVE, [None]) == "failed",
          "the aged clock settles the park failed through the watchdog")
    rows = evts(run, "gate.watchdog_settled", "w")
    check(len(rows) == 1, f"exactly ONE watchdog-settle row journalled: {len(rows)}")
    n_rec = rec(run)
    check(n_rec.get("status") == "failed"
          and str(n_rec.get("error", "")).startswith("park-watchdog: gate w parked (check)"),
          f"the committed record is the watchdog death: {json.dumps(n_rec)[:160]}")
    m2 = mirror(run)
    check(m2.get("state") == "watchdog_settled"
          and (m2.get("watch") or {}).get("settled") == "timebox"
          and m2.get("started") == m1.get("started"),
          "the ENDED park is decided by the ONE mirror already stored — its own "
          f"terminal stamp, no duplicate record: {json.dumps(m2)[:200]}")
    (run / "nodes" / "w.json").unlink()       # the redrive verb unlinks the record and nothing else
    n_before = probes()
    verdict = drive(run, W_LIVE, [None])
    check(verdict == "stopped",
          f"the redrive keeps parking — it does NOT settle before its first probe: {verdict}")
    check(probes() > n_before,
          f"the redrive DISPATCHED before any settle ({n_before} -> {probes()} dispatches)")
    check(len(evts(run, "gate.watchdog_settled", "w")) == 1,
          "the ended park's elapsed box settled nothing on the redrive")
    check(len(ts(run, "gate.parked", "w")) == 2,
          "the redrive bought its own gate.parked row (the fresh-park branch)")
    m3 = mirror(run)
    check("state" not in m3 and m3.get("attempt", 99) < 4
          and m3.get("started", 0) > m2.get("started", 0)
          and (m3.get("watch") or {}).get("blocked_since", 0)
          > m2["watch"]["blocked_since"] + 3600,
          f"the fresh window restarted the wall AND the watchdog clock: {json.dumps(m3)[:200]}")

# ---- L [342.83 close]: a SHIPPED-format settled mirror ends the park too ----
# The reviewer's repro used the persisted data the build ALREADY shipped
# generates, not this file's settled mirror: no top-level stamp existed, so
# the terminal evidence rides ONLY inside the watch dict as
# `watch.settled: "timebox"`. Downgrading the settled mirror to that exact
# shape (dropping the stamp) makes the FIRST admitted retry after an upgrade
# read the shipped bytes: it must dispatch, not inherit the dead park's
# elapsed clock and re-settle with zero probes.
if "L" in LEGS:
    failing()
    W_LIVE = {"until_argv": PROBE, "every_s": 0.2, "timeout_s": 600}
    run = mkrun("legacywdog", W_LIVE)
    check(drive(run, W_LIVE, [None]) == "stopped",
          "the first park polled once and the marker ended the pass")
    m1 = mirror(run)
    m1.update(attempt=4)                                    # a park with real history
    m1["watch"]["blocked_since"] = time.time() - 7 * 3600   # its box elapsed for real
    (run / "gates" / "w.parked.json").write_text(json.dumps(m1))
    check(drive(run, W_LIVE, [None]) == "failed",
          "the aged clock settles the park failed through the watchdog")
    m2 = mirror(run)
    check(m2.get("state") == "watchdog_settled", "the settle stamped this build's mirror")
    m2.pop("state", None)                     # the shipped build had no stamp to write
    (run / "gates" / "w.parked.json").write_text(json.dumps(m2))
    check("state" not in m2
          and (m2.get("watch") or {}).get("settled") == "timebox"
          and wf.record_efp_valid(m2, {"w": gate_node(W_LIVE)}, gate_node(W_LIVE), "_def"),
          "the fixture is now the shipped format: fingerprint-valid, terminal evidence "
          f"only as watch.settled: {json.dumps(m2)[:200]}")
    (run / "nodes" / "w.json").unlink()       # the redrive verb unlinks the record and nothing else
    n_before = probes()
    verdict = drive(run, W_LIVE, [None])
    check(verdict == "stopped",
          f"the FIRST admitted retry keeps parking — it does NOT settle before its "
          f"first probe: {verdict}")
    check(probes() > n_before,
          f"the FIRST admitted retry DISPATCHED ({n_before} -> {probes()} dispatches)")
    check(len(evts(run, "gate.watchdog_settled", "w")) == 1,
          "the legacy park's elapsed box settled nothing on the retry (no second settle row)")
    check(len(ts(run, "gate.parked", "w")) == 2,
          "the retry bought its own gate.parked row (the fresh-park branch)")
    m3 = mirror(run)
    check("state" not in m3 and m3.get("attempt", 99) < 4
          and m3.get("started", 0) > m2.get("started", 0)
          and (m3.get("watch") or {}).get("blocked_since", 0)
          > m2["watch"]["blocked_since"] + 3600
          and "settled" not in (m3.get("watch") or {}),
          f"the fresh window restarted the wall AND the watchdog clock, un-settled: "
          f"{json.dumps(m3)[:200]}")

# ---- 4 [342.63]: a long multi-line stderr collapses to one clean bounded line ----
if "4" in LEGS:
    # The invisible characters sit WITHIN the first 40 characters of the line, and
    # each is flanked by a visible word: a fold that does nothing cannot pass this
    # leg by clipping the control past character 160 (the shape the first review
    # caught — its only control sat past 200, outside the displayed window).
    STDERR_4 = ("first line\nsecond line\twith tab\n"
                "alpha\u2028beta\x07gamma\x80delta\u202e"
                "epsilon" + "y" * 200 + "\n")
    failing(STDERR_4)
    run = mkrun("longerr", WALL)
    boot(run)
    err = rec(run).get("error", "")
    check("; last probe exit 1: " in err, f"the tail rides the error text: {err[:120]}")
    tail = err.split("; last probe exit 1: ", 1)[1] if "; last probe exit 1: " in err else ""
    check("\n" not in tail and len(tail) <= 160,
          f"ONE line, at most 160 characters (got {len(tail)})")
    _cats = {unicodedata.category(c) for c in tail}
    check(not [c for c in _cats if c[0] == "C" or c in ("Zl", "Zp")],
          f"no control/format/surrogate/private-use/unassigned/line-or-paragraph-"
          f"separator character survives: {tail!r}")
    for _ch, _name in ((("\u2028"), "U+2028"), ("\x07", "U+0007"),
                       ("\x80", "U+0080"), ("\u202e", "U+202E")):
        check(_ch not in err, f"{_name} is absent from the decoded error")
    check(all(w in tail for w in ("alpha", "beta", "gamma", "delta", "epsilon")),
          f"the visible words on BOTH SIDES of every control are present: {tail[:60]}...")
    check(tail == ("alpha beta gamma delta epsilon" + "y" * 200)[:160],
          "the fold happens BEFORE the clip: the shown line is the cleaned text cut "
          f"at 160 (got {tail[-20:]!r} at the cut)")
    # est-sy342.84: the operator's face is the DECODED public status answer, not the
    # on-disk record — the same serialized status door the review crossed must ship
    # this exact bounded line and window-exit code in failed_nodes[].error.
    fn = (call(action="status", run_id=run.name, detail="full").get("failed_nodes")
          or [{}])[0]
    check(fn.get("id") == "w" and fn.get("error") == err,
          f"the status door's failed_nodes row equals the node record byte-for-byte "
          f"(est-sy342.84): {err[:120]}")
    check(str(fn.get("error")).endswith("; last probe exit 1: " + tail),
          "the public answer ITSELF ends with the bounded sanitized line and the "
          "same window's exit code")
    # and the ONE redaction choke the error text already rides covers the tail too
    MSG.write_text("provider rejected the request: Authorization: Bearer ***")
    run = mkrun("redact", WALL)
    boot(run)
    err = rec(run).get("error", "")
    check("SUPERSECRETV" not in err and "[redacted]" in err,
          f"the tail rode save_node's ONE redaction choke (no second pass): {err}")
    fn = (call(action="status", run_id=run.name, detail="full").get("failed_nodes")
          or [{}])[0]
    check(fn.get("error") == err and "SUPERSECRETV" not in str(fn.get("error"))
          and "[redacted]" in str(fn.get("error"))
          and "; last probe exit 1: " in str(fn.get("error")),
          f"the redacted bounded line and the exit code reach the public door identical "
          f"to the record (est-sy342.84): {fn.get('error')}")

# ---- E [342.63]: a live re-park keeps the last probe's evidence for its own wall ----
if "E" in LEGS:
    failing("live-reentry evidence: seeded-research phase failed provider=research-fast\n")
    E_WAIT = {"until_argv": PROBE, "every_s": 60, "timeout_s": 1}
    run = mkrun("liveevid", E_WAIT)
    check(drive(run, E_WAIT, [None]) == "stopped",
          "the first pass dispatched one probe, then the marker ended the pass")
    m1 = mirror(run)
    check(m1.get("last_exit") == 1 and "state" not in m1,
          f"the LIVE mirror already holds the probe's evidence face: {json.dumps(m1)[:170]}")
    n_before = probes()
    check(drive(run, E_WAIT, [None]) == "failed",
          "re-entry over the live mirror reached the ORIGINAL deadline and failed")
    check(probes() == n_before,
          f"no further probe ran before that deadline ({n_before} -> {probes()})")
    err = rec(run).get("error", "")
    check(err.endswith("; last probe exit 1: live-reentry evidence: seeded-research "
                       "phase failed provider=research-fast"),
          f"the wall names the probe that ran in THIS park, from the other pass: {err}")
    # est-sy342.84: and it must say so AT THE DOOR — the decoded public answer,
    # not just the record the reviewer happens to open.
    fn = (call(action="status", run_id=run.name, detail="full").get("failed_nodes")
          or [{}])[0]
    check(fn.get("id") == "w" and fn.get("error") == err,
          f"the status door's failed_nodes row equals this park's node record "
          f"(est-sy342.84): {err}")
    check(str(fn.get("error")).endswith("; last probe exit 1: live-reentry evidence: "
                                        "seeded-research phase failed provider=research-fast"),
          "the public answer itself carries the seeded line and exit code through the "
          "real serialized status door")
    m2 = mirror(run)
    check(m2.get("state") == "timeout" and m2.get("attempt") == m1.get("attempt") == 1
          and m2.get("started") == m1.get("started")
          and m2.get("deadline") == m1.get("deadline"),
          f"the seed touched neither the window nor the attempt: {json.dumps(m2)[:170]}")
    check(m2.get("last_exit") == 1,
          "the ENDED mirror still carries the evidence it seeded")
    check(len(ts(run, "gate.parked", "w")) == 1,
          "the live re-park logged no second gate.parked")

# ---- R [342.63 control]: a REDRIVE carries nothing across the ended mirror ----
if "R" in LEGS:
    failing("dead-park complaint: seeded-research phase failed provider=research-fast\n")
    L_WAIT = {"until_argv": PROBE, "every_s": 30, "timeout_s": 5}      # window that can probe
    R_WAIT = {"until_argv": PROBE, "every_s": 30, "timeout_s": 0}      # window that cannot
    src = mkrun("evidsrc", L_WAIT)
    check(drive(src, L_WAIT, [None]) == "stopped",
          "the source park ran a real probe whose evidence lands in its mirror")
    face = {k: v for k, v in mirror(src).items()
            if k in ("last_exit", "check_budget_s", "stdout_tail", "stderr_tail")}
    check(face.get("last_exit") == 1 and "dead-park complaint" in face.get("stderr_tail", ""),
          f"the source evidence face is real probe bytes: {json.dumps(face)[:170]}")
    run = mkrun("nocarry", R_WAIT)
    check(drive(run, R_WAIT, [None]) == "failed",
          "the wall (timeout_s 0) fires before any probe dispatch")
    m1 = mirror(run)
    check(m1.get("state") == "timeout" and "last_exit" not in m1,
          f"the ended mirror is stamped and carries no evidence yet: {json.dumps(m1)[:170]}")
    m1.update(face, attempt=1)                    # the same park, timed out AFTER a probe
    (run / "gates" / "w.parked.json").write_text(json.dumps(m1))
    check(wf.record_efp_valid(m1, {"w": gate_node(R_WAIT)}, gate_node(R_WAIT), "_def"),
          "the stale evidence rides a mirror that is efp-VALID for the redriven gate: the "
          "timeout stamp, not a stale fingerprint, is what routes this pass to a fresh park")
    n_before = probes()
    check(drive(run, R_WAIT, [None]) == "failed",
          "the redrive re-parks and its own wall fires before any probe")
    err = rec(run).get("error", "")
    check(re.fullmatch(r"wait: timed out after 0s \(check, attempt 0\)", err or "") is not None,
          f"the fresh park names NO exit code and NO stale line: {err}")
    check(probes() == n_before,
          f"no probe ran in that fresh window either ({n_before} -> {probes()})")
    check(len(ts(run, "gate.parked", "w")) == 2,
          "the redrive bought its own gate.parked row (the fresh-park branch)")
    check("last_exit" not in mirror(run),
          "the fresh park's mirror holds no carried-over evidence")

# ---- F [342.63]: the no-probe and timer shapes keep today's text ----
if "F" in LEGS:
    for name, wait, kind in (("timerface", {"wait_s": 30, "timeout_s": 0}, "timer"),
                             ("noprobes", {"until_argv": PROBE, "every_s": 30,
                                           "timeout_s": 0}, "check")):
        run = mkrun(name, wait)
        check(drive(run, wait, [None]) == "failed",
              f"{name}: the wall commits the node failed on the first pass")
        err = rec(run).get("error", "")
        check(re.fullmatch(rf"wait: timed out after \d+s \({kind}, attempt 0\)", err or "")
              is not None,
              f"{name} keeps today's error text byte-for-byte (no probe face invented): {err}")

# ---- C [342.63]: the event row stays a small counter row ----
if "C" in LEGS:
    failing("event-face probe complaint: NotFoundError provider=research-fast\n")
    run = mkrun("eventface", WALL)
    boot(run)
    rows = evts(run, "gate.wait_timeout", "w")
    check(bool(rows), "a gate.wait_timeout row exists to audit")
    row = rows[-1] if rows else {}
    check("stderr_tail" not in row and row.get("last_exit") == 1,
          f"the event keeps the tail STRIPPED and the counters whole: {json.dumps(row)[:200]}")
    check("check_budget_s" in row,
          "the event still carries the budget the probe got (est-orcj9.233 attribution)")
    out = jload(run / "nodes" / "w.json").get("output") or {}
    check(str(out.get("stderr_tail", "")).startswith("event-face probe complaint"),
          f"the RAW tail stays on the node output face (the event is the small row): "
          f"{json.dumps(out.get('stderr_tail'))[:80]}")

shutil.rmtree(home, ignore_errors=True)
if fails:
    print(f"FAILURES ({len(fails)})")
    for f in fails:
        print("  -", f)
    sys.exit(1)
print(f"ALL PASS ({passed[0]})")