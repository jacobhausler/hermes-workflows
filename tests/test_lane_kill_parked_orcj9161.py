#!/usr/bin/env python3
"""est-orcj9.161 — a lane killed while PARKED (before its spawn) ends `killed`.

Defect shape (run 20261026-142738-pstack-bug-fix-by266-exe): a field-patch amend
plus action=kill lands on a lane parked at seat admission. Every pre-spawn abort
site in `run_child` classified the abort `cancelled` and appended the prose
`(quorum already met)` whenever `_stop` was unset, so the run-lifetime kill
marker met the resume law's cancelled re-drive (`wfcommon.node_rec`) and every
pump pass re-spent a zero-millisecond attempt (481 re-admissions in 6 s) on a
graph holding no quorum at all.

Corrected acceptance (operator ruling 2026-12-07): a kill of a parked lane
launches ZERO children; with no amendment between park and kill there are ZERO
target `node.started` rows after the kill; with an amendment of the parked lane
there is AT MOST ONE such row per definition revision, it launches nothing, and
the record under the CURRENT definition is `killed` — the first `killed` was
written under the pre-amend definition and does not settle the amended one, so
the scheduler starts the lane once under the new key and the run-lifetime kill
marker refuses it before any spawn (the start row is logged outside `run_child`;
stale-record law). Three legs, all red on the pre-fix bytes:
  L1 seat-park, amend-then-kill (the incident): four blockers hold every seat (pool
     cap 4) and the target — which joins by amendment, so its arrival at an
     already-full pool is deterministic — parks at seat admission; a field-patch
     amend then `action=kill` land while it is parked. Asserted from the run dir:
     at most one post-kill target `node.started` row — the bounded replay the
     invalidate law forces — and that replay LAUNCHED NOTHING (no fake-child
     line, no spawn record, no session key for the target); the final committed
     record is terminal `killed` under the CURRENT definition; a BOUNDED total of
     target events (a fixed ceiling, never a timing); and no record anywhere
     carries the false `(quorum already met)` prose.
  L3 seat-park, kill with NO amend (the exact zero): the same parked lane is
     killed without any field patch. Exactly zero target `node.started` rows
     after the kill marker, nothing launched, terminal `killed` record.
  L2 door-park (the cheaper twin of item (a)): the real `_door_gate_wait` parks
     the spawn on its documented input (a hand-seeded red ledger), the kill
     marker makes the door's own `abort` speak, and `run_child` relabels that
     `cancelled` refusal as `killed` at its return site, keeping the door's real
     park time. Nothing is patched out of the function under test.

est-sy342.78 (test-only follow-up, PR #848 review): the witness must fail FAST
when the defect is present, and must reap what it spawns on every exit path.
  * FAIL FAST: after each kill marker the leg waits for the target's terminal
    `killed` commit with a FAIL_FAST_S bound, and watches the post-kill row tail
    for the re-drive storm signature (L1: a second target `node.started`; L2:
    target rows past the same ceiling the leg later asserts). The pre-fix shape
    cannot reach the killed commit, so the leg reports FAIL in ~1 s under the
    defect instead of sitting out a 90 s wait; the run-settles assertion is
    judged in the same instant (False, fail-fast) rather than after the full
    bound. Only when the terminal commit actually landed does the leg wait the
    run out — and that bound is 30 s, not 90: the green run settles within
    seconds of the blockers' 12 s holds ending.
  * REAP: every runner Popen is tracked and the whole body runs under a
    try/finally. Custody does NOT depend on the runner's spawn ledger: every
    process the witness causes (the runner and every fake child it execs)
    carries an exec-time env token the witness MINTS for itself — never adopted
    from its own environment (est-sy342.80 item 1: under adoption a wrapping
    shell or harness that exported the variable got swept by the witness's own
    finally, a host kill for the crime of existing; a probe that must know the
    token reads the witness's single stdout disclosure line, and the
    wrapper-survival leg at the bottom of this file proves both halves). The
    token rides each child's own environ (env is rewritten at spawn, so
    kernel-visible identity survives the interpreter
    handoff), so the ONLY custody path is the process table: a witness
    finally/except walks /proc, SIGKILLs every pid whose environ carries the
    exact token entry — runner and fake children alike, including a child the
    runner launched but never recorded, which a ledger lookup misses exactly
    when the runner dies between Popen and its ledger write. Each runner's
    group is SIGKILLed and its pipes drained first (runners are started
    start_new_session), then every token-tagged pid is killed and confirmed
    dead inside a bounded window. Success, assertion failure and timeout all
    exit through the same finally — the witness leaves no token-tagged process
    behind on any path.
    Probe (WF_ORCJ9161_PAUSE=1; est-sy342.80 item 2 rework, PR #869 review
    item 1): the self-probe runs its OWN single-node run and enforces the
    launch-before-record interleaving instead of narrating it. The child is a
    latch wrapper that touches a latch file as its first action (the witness
    waits for it under a bound); the run's spawn-ledger.jsonl is a DIRECTORY,
    so the runner's append can never land and the ledger error the runner
    itself reports (spawn.ledger.error) proves the record was owed and lost —
    no post-facto truncation. The order under test is GATED, not observed: the
    probe launches the runner through a launcher of its OWN (a test-side hook
    over `ledger_row` — no production edit) that refuses to attempt the
    child-row append until the child's latch has appeared, under a bounded
    wait (WF_ORCJ9161_GATE_S, default 0.5 s), and records what it saw in
    probe-order.jsonl BEFORE attempting; the leg asserts the order from that
    record, so delaying the latch (WF_ORCJ9161_LATCH_DELAY) inverts the record
    and reddens the leg. The witness then freezes the runner and calls a REAL
    bounded proc.wait that really times out, and the leg asserts the caught
    TimeoutExpired CONSUMED its bound (elapsed >= 0.9 s of the 1.0 s wait), so
    a hand-raised one reddens the leg too. WF_ORCJ9161_EXIT=assert exits
    through the finally on an AssertionError and =timeout propagates that real
    TimeoutExpired verbatim — it is never hand-constructed; PAUSE with no EXIT
    resumes the runner and the legs run to completion. In every mode the
    finally must reap the stopped runner and the launched, unrecorded,
    token-tagged child with no ledger to read.

est-sy342.80 item 3(a) (PR #863 review follow-up, test-only): the sweep reads
/proc, so the platform precondition is DECLARED before anything spawns — where
/proc is absent the witness prints SKIP with the reason and exits 0: no run
dir, no child, no census. WF_ORCJ9161_PROC re-points the sweep (the guard's
test input; point it at a missing path to exercise the skip without a non-Linux
host — unguarded, the same environment dies in the finally's census instead).
Item 3(b): a pid whose environment is token-less at first sight — the
interpreter handoff makes that window real (tests/fake re-execs, and the
reviewer's probe saw exactly this during fake startup) — is RE-LOOKED within
CENSUS_WINDOW_S instead of being skipped, so a process in startup is not
missed. The A3 leg forces the window with a child that sleeps before its
environment carries the token; the leg FAILS under a single-census sweep
(WF_ORCJ9161_HANDOFF_S widens it for the red demo). WF_ORCJ9161_RAISE forces a
raise immediately after the FIRST registered runner: the module-tail finally is
the owned scope for every registered process, so the traceback must leave
nothing of the fixture answering to /proc (est-sy342.80 item 3; the same demo
knob in the title witness is WF_SY34260_RAISE). The A3 finally's fallback kill
carries a bounded wait, and a child that outlives the bound is a FAIL line,
never a silent survivor — the survivor report sits INSIDE the finally, and
WF_ORCJ9161_A3_STOP forces the expiry for real (a child frozen before its
handoff exec), so no unwinding exception can skip the report (PR #869 review
item 3).

Style: stdlib-only serial script, PASS/FAIL lines, exit 0 = green, whole file
well under 40 s wall.
"""
import importlib.util
import json
import os
import shutil
import signal
import subprocess
import sys
import time
import uuid
from pathlib import Path

BUILD = Path(os.environ.get("WF_TEST_BUILD") or Path(__file__).parent)
if os.environ.get("WF_TEST_BUILD") and not (BUILD / "fake").exists():
    raise SystemExit("WF_TEST_BUILD names a tests/ dir (this test reads fixtures under it); got " + str(BUILD))

ROOT = BUILD.parent
sys.path.insert(0, str(ROOT))
HOME = BUILD / "home_orcj9161"
RUNS = HOME / "workflows"
FAKE = str(BUILD / "fake")
os.environ["HERMES_HOME"] = str(HOME)
os.environ["WF_RUNS_ROOT"] = str(RUNS)

fails = 0
def check(label, cond, detail=""):
    global fails
    print(("PASS " if cond else "FAIL ") + label + (f"  [{detail}]" if detail and not cond else ""), flush=True)
    fails += 0 if cond else 1

def load_door():
    spec = importlib.util.spec_from_file_location("killpark_door", ROOT / "__init__.py")
    door = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(door)
    return door

def rows(run_dir):
    p = Path(run_dir) / "events.jsonl"
    try:
        return [json.loads(l) for l in p.read_text(encoding="utf-8").splitlines() if l.strip()]
    except OSError:
        return []

def wait_for(run_dir, pred, timeout):
    """Poll the event log until `pred(row)` is true; returns the row count at
    that instant (the boundary the assertions after a marker measure against)."""
    end = time.time() + timeout
    while time.time() < end:
        rs = rows(run_dir)
        if any(pred(e) for e in rs):
            return len(rs)
        time.sleep(0.05)
    return -1

# ---------------- subprocess custody (est-sy342.78) --------------------------
# Custody must not depend on a ledger write the runner may never reach: every
# process this witness causes (the runner and the fake children it execs)
# carries an identity the test itself dictates — a unique token in the
# exec-time env, which the runner forwards to every child — and the finally
# terminates and reaps by scanning the process table for that token. PROCS is
# appended the instant a runner exists, so an exception anywhere after a spawn
# still finds its pipes to drain.
_env_snap = None   # (kept deliberately: custody reads env at exec time, never a snapshot — see item 1)
WITNESS_SIGN_ENV = ("WF" + "_ORCJ9161_" + "SIGN")
# est-sy342.80 item 1: ALWAYS mint — the witness never adopts a token from its
# environment. Under the old adoption, anything started with the variable set
# (a wrapping shell, an opt-in probe re-run, a CI harness exporting the
# namespace) was needle-matched and SIGKILLed by the witness's own finally.
# Disclosure is the one stdout line below: smaller than a file contract, and
# the opt-in probe already captures stdout.
WITNESS_SIGN = uuid.uuid4().hex
print(WITNESS_SIGN, flush=True)
# Fast custody-only path (used by the item-1 wrapper-survival leg): token
# disclosure above, one dummy child through the same census, then the same
# finally — no door import, no legs, no run dirs.
_FAST_CUSTODY = bool(os.environ.get("WF_ORCJ9161_FAST_CUSTODY"))
PROCS = []          # every runner Popen this witness started
# Interleave probe (opt-in; inert in the normal suite run): see the docstring.
PAUSE_AFTER_LAUNCH = bool(os.environ.get("WF_ORCJ9161_PAUSE"))
PROBE_EXIT = os.environ.get("WF_ORCJ9161_EXIT")
# est-sy342.80 item 3(a): ONE handle for the process table, so the precondition
# guard below and the census read the SAME root. Default /proc; the env override
# exists only to exercise the guard's skip path on a Linux seat.
_PROC_ROOT = os.environ.get("WF_ORCJ9161_PROC") or "/proc"

def start_runner(rid, env):
    proc = subprocess.Popen([sys.executable, str(ROOT / "wf.py"), "run", rid], env=env,
                            stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
                            start_new_session=True)
    PROCS.append(proc)
    return proc

def _drain(proc):
    try:
        proc.communicate(timeout=10)
    except subprocess.TimeoutExpired:
        proc.kill()
        try:
            proc.communicate(timeout=5)
        except Exception:
            pass

def _token_pids():
    """Every live pid whose exec-time env carries this witness's token —
    runner and fake children alike, ledger-recorded or not (children own their
    own groups at spawn, so the group kill alone cannot reach them)."""
    needle = (WITNESS_SIGN_ENV + "=" + WITNESS_SIGN).encode()
    found = []
    for d in os.listdir(_PROC_ROOT):
        if not d.isdigit():
            continue
        pid = int(d)
        if pid == os.getpid():
            continue
        try:
            raw = (Path(_PROC_ROOT) / d / "environ").read_bytes()
        except OSError:
            continue                      # already gone, or not ours to read
        if needle in raw.split(b"\0"):
            found.append(pid)
    return found

CENSUS_WINDOW_S = 2.0            # est-sy342.80 item 3(b): re-look bound for mid-startup children

def _identity_sweep(recheck=True, reapers=()):
    """Token census + kill + confirm. Shared by the finally and the A3.2 leg
    (the leg calls it directly to measure the window it is proving).

    est-sy342.80 item 3(b): a process whose environment is unreadable or
    token-less AT FIRST LOOK is not skipped forever. The fixture interpreter
    handoff (tests/fake is a /bin/sh shim that re-execs into the stamped
    interpreter; the reviewer's own probe saw a tokenless window during fake
    startup) means a mid-startup child can gain the token a moment after the
    census passed it by. Those pids get a SECOND LOOK within a short bound, so
    a process in startup is not missed; a pid that never gains the token (not
    ours to tag) simply ages out of the window. Returns (victims, warns)."""
    victims = set(_token_pids())
    for pid in victims:
        try:
            os.kill(pid, signal.SIGKILL)
        except OSError:
            pass
    if recheck:
        _eligible = {int(d) for d in os.listdir(_PROC_ROOT) if d.isdigit()} - victims
        _eligible.discard(os.getpid())
        _deadline = time.time() + CENSUS_WINDOW_S
        while time.time() < _deadline and _eligible:
            time.sleep(0.1)
            _new = set(_token_pids()) & _eligible
            for pid in _new:
                try:
                    os.kill(pid, signal.SIGKILL)
                except OSError:
                    pass
            victims |= _new
            _eligible -= _new
    warns = []
    end = time.time() + 5.0
    pending = list(victims)
    while pending and time.time() < end:
        for r in reapers:
            try:
                r.poll()                  # OUR OWN children must be reaped to end: a
            except OSError:               # zombie answers signal 0 forever
                pass
        for pid in list(pending):
            try:
                os.kill(pid, 0)
            except ProcessLookupError:
                pending.remove(pid)
            except PermissionError:
                pending.remove(pid)       # dead-but-unstatable is not our zombie
        time.sleep(0.05)
    for pid in pending:
        if _force_kill(pid):
            warns.append("%d(REKILL)" % pid)
    return victims, warns

def _force_kill(pid):
    try:
        os.kill(pid, signal.SIGKILL)
        return True
    except ProcessLookupError:
        return False
    except OSError:
        return True

def _reap_all():
    for p in PROCS:
        try:
            if p.poll() is None:
                os.killpg(os.getpgid(p.pid), signal.SIGKILL)
        except OSError:
            try:
                p.kill()
            except OSError:
                pass
        _drain(p)
    # identity sweep — the ledger is NOT the custody channel: a child the
    # runner launched before it died mid-record is still token-tagged, and so
    # is any runner the group kill above did not reach. est-sy342.80 item 3(b)
    # lives inside _identity_sweep: pids whose env is not readable yet are
    # re-looked within CENSUS_WINDOW_S, not skipped.
    _victims, _warns = _identity_sweep()
    if _warns:
        # PR #869 review item 3: the census's own exhaustion is a FAIL line, not
        # a bare print — it counts against the witness and cannot read as noise.
        check("custody census left token-tagged pids alive after the bounded window "
              "(REAP-WARN; never a silent survivor)", False, ",".join(_warns))

# ---------------- fail-fast verdict watcher (est-sy342.78) -------------------
def wait_killed_or_storm(run_dir, start_idx, node_id, timeout, storm):
    """Judge the post-kill window in one pass: returns
      "killed" — the target committed terminal `killed` (the fix),
      "storm"  — the leg's later ceiling assertion already broke (the pre-fix
                 cancelled re-drive), decided the moment it happens,
      "stall"  — neither inside the bound (no re-drive AND no terminal commit).
    `storm(tail_rows)` is the leg's own ceiling predicate over the rows after
    the kill marker, so the fail-fast detection and the assertion it protects
    are the same measurement."""
    end = time.time() + timeout
    while time.time() < end:
        rs = rows(run_dir)
        tail = rs[start_idx:]
        if any(e.get("event") == "node.failed" and e.get("node") == node_id
               and e.get("error_class") == "killed" for e in tail):
            return "killed"
        if storm(tail):
            return "storm"
        time.sleep(0.05)
    return "stall"

# ---------------- L1 — kill while parked at seat admission -------------------
# The four blockers are launched ALONE and provably hold every seat; the target
# then joins by amendment, so its arrival at the pool is deterministic (the
# first-launch shape races the pool and any of the five lanes may be the parked
# one). BLOCK_HOLD comfortably covers park -> amend -> kill -> commit.
BLOCK_HOLD = "12"
CEIL_TARGET_EVENTS = 12
SETTLE_S = 2.0                  # bounded window after a kill: the pre-fix storm re-admits hundreds per second
QUORUM_PROSE = "(quorum already met)"
FAIL_FAST_S = 15.0              # est-sy342.78: the pre-fix storm outruns this bound in ~1 s; a stall pays at most this
SETTLE_WAIT_S = 30             # post-commit settle bound (green settles within the blockers' 12 s holds; was 90)

if not os.path.isdir(_PROC_ROOT):
    # est-sy342.80 item 3(a): the declared precondition BEFORE anything spawns —
    # the sweep has no portable custody path, so the honest result off Linux is
    # a stated SKIP, not a crash in the finally or a silent half-run.
    print("SKIP est-orcj9161: custody sweep reads " + _PROC_ROOT +
          " — /proc present is a stated platform precondition (Linux only); no spawn was made",
          flush=True)
    sys.exit(0)
if _FAST_CUSTODY:
    # Custody-only witness: disclosure line already printed; push one dummy
    # token-tagged child through the same census and exit through the same
    # finally. Used by the A1 leg to run the real teardown inside a wrapper.
    # est-sy342.80 non-blocking note: the fast path runs BEFORE the fixture-home
    # cleanup, so the nested custody-only child no longer discards the parent
    # run's L1-L3 event logs.
    _dummy = subprocess.Popen([sys.executable, "-c",
                               "import time; time.sleep(float(__import__('os').environ.get('WF_ORCJ9161_FAST_S', '5')) * 2)"],
                              env={**os.environ, WITNESS_SIGN_ENV: WITNESS_SIGN},
                              start_new_session=True)
    PROCS.append(_dummy)
    try:
        time.sleep(float(os.environ.get("WF_ORCJ9161_FAST_S", "5")))
    finally:
        _reap_all()
    print("FAST-CUSTODY census complete", flush=True)
    sys.exit(0)
shutil.rmtree(HOME, ignore_errors=True)
HOME.mkdir(parents=True)
RUNS.mkdir()
door = load_door()
import wf_test_isolation as _iso71; _iso71.install(door)  # #71 r5: pin settings.runs_root alongside WF_RUNS_ROOT

# ------------- custody self-probe (est-sy342.80 item 2; opt-in via PAUSE) -------------
# The probe enforces the interleaving it documents (the reviewer's independent
# replay: stop the runner after Popen, wait on a real bounded timeout). The
# launch-before-record state is STRUCTURAL here: spawn-ledger.jsonl is a
# directory, so the append can only fail, the runner itself reports
# spawn.ledger.error, and no child row can exist anywhere — nothing is truncated
# after the fact. The ORDER is enforced, not observed (PR #869 review item 1):
# the runner is launched through a probe-authored launcher that gates the
# child-row `ledger_row` append on the child's latch under a bounded wait and
# records what it saw before attempting the append; the leg asserts the order
# from that record. The child's wrapper touches the latch file as its first
# action (bounded wait), proving the launch. The frozen runner then times out a
# REAL proc.wait that must consume its bound; the exception reported is that
# real object, never a hand-built one.
def _custody_selfprobe():
    ridp = "orcj9161-probe"
    rp = RUNS / ridp
    (rp / "nodes").mkdir(parents=True)
    (rp / "gates").mkdir()
    (rp / "spawn-ledger.jsonl").mkdir()          # the append can only fail: never a row
    (rp / "graph.json").write_text(json.dumps({"name": ridp, "nodes": [
        {"id": "solo", "type": "agent", "goal": "probe child launched before any ledger record"}]}))
    (rp / "run.json").write_text(json.dumps({"hermes_bin": str(HOME / "probe-bin"),
                                             "concurrency": 1, "node_timeout": 10}))
    latch = HOME / "probe-latch"
    order = HOME / "probe-order.jsonl"
    for _f in (latch, order):
        if _f.exists():
            _f.unlink()
    wrapper = HOME / "probe-bin"
    # WF_ORCJ9161_LATCH_DELAY is the named reversal: a child that touches the
    # latch late must be RECORDED as such (the gate expires, the append is
    # attempted before the latch) and must redden the order check below.
    wrapper.write_text("#!/bin/sh\ncase \"${WF_ORCJ9161_LATCH:-}\" in \"\") echo \"probe: latch path not pinned\" >&2; exit 3;; esac\n"
                       "[ -n \"${WF_ORCJ9161_LATCH_DELAY:-}\" ] && sleep \"$WF_ORCJ9161_LATCH_DELAY\"\n"
                       "echo $$ > \"$WF_ORCJ9161_LATCH\"\nexec " + sys.executable + " -c 'import time; time.sleep(120)'\n")
    wrapper.chmod(0o755)
    # The gate seam is TEST-SIDE (no production edit): this launcher loads
    # wf.py as a module and wraps `ledger_row` — a child-row append cannot be
    # ATTEMPTED until the latch exists (bounded wait; an expired gate attempts
    # anyway and records the miss), and the attempt is recorded before it
    # happens. A runner-role row has no child yet and passes ungated.
    launcher = HOME / "probe-runner.py"
    launcher.write_text(
        "import importlib.util, json, os, sys, time\n"
        "from pathlib import Path\n"
        "sys.path.insert(0, " + repr(str(ROOT.resolve())) + ")\n"
        "_latch = Path(os.environ['WF_ORCJ9161_LATCH'])\n"
        "_order = Path(os.environ['WF_ORCJ9161_ORDER'])\n"
        "_gate_s = float(os.environ.get('WF_ORCJ9161_GATE_S', '0.5'))\n"
        "spec = importlib.util.spec_from_file_location('wf_gate_probe', "
        + repr(str(ROOT.resolve() / "wf.py")) + ")\n"
        "wf = importlib.util.module_from_spec(spec)\n"
        "sys.modules['wf_gate_probe'] = wf\n"
        "spec.loader.exec_module(wf)\n"
        "_real = wf.ledger_row\n"
        "def _gated(meta_or_run, role, pid, node=None, index=None, skey=None, started_ns=None):\n"
        "    if role == 'child':\n"
        "        _end = time.time() + _gate_s\n"
        "        seen = _latch.exists()\n"
        "        while not seen and time.time() < _end:\n"
        "            time.sleep(0.01)\n"
        "            seen = _latch.exists()\n"
        "        _lm = None\n"
        "        if seen:\n"
        "            try:\n"
        "                _lm = _latch.stat().st_mtime\n"
        "            except OSError:\n"
        "                seen = False\n"
        "        try:  # record BEFORE attempting: the leg asserts order from this row\n"
        "            with _order.open('a') as f:\n"
        "                f.write(json.dumps({'ev': 'append_attempted', 'ts': time.time(),\n"
        "                                    'latch_seen': bool(seen), 'latch_mtime': _lm}) + '\\n')\n"
        "        except OSError:\n"
        "            pass\n"
        "    return _real(meta_or_run, role, pid, node=node, index=index, skey=skey,\n"
        "                 started_ns=started_ns)\n"
        "wf.ledger_row = _gated\n"
        "wf.main(sys.argv[2])\n")
    envp = dict(os.environ, HERMES_HOME=str(HOME), WF_RUNS_ROOT=str(RUNS),
                WF_SEATS_DIR=str(HOME / "seats-probe"), WF_ORCJ9161_LATCH=str(latch),
                WF_ORCJ9161_ORDER=str(order),
                **{WITNESS_SIGN_ENV: WITNESS_SIGN})
    procp = subprocess.Popen([sys.executable, str(launcher), "run", ridp], env=envp,
                             stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
                             start_new_session=True)
    PROCS.append(procp)
    _end = time.time() + 10.0
    while time.time() < _end and not latch.exists():
        time.sleep(0.02)
    check("PROBE the fake child tripped the latch after launch, inside the bound",
          latch.exists(), "latch never written")
    # The hook's order row is written BEFORE it attempts the append, so it
    # bounds when SIGSTOP may land: freezing mid-gate would strand the record
    # the leg exists to read. (A boot-time runner-role spawn.ledger.error can
    # satisfy the event poll below long before the child row is attempted —
    # waiting on the row itself is what orders the freeze.)
    _orow = None
    _end = time.time() + 3.0
    while time.time() < _end and _orow is None:
        try:
            _orows = [json.loads(l) for l in order.read_text(encoding="utf-8").splitlines() if l.strip()]
        except (OSError, ValueError):
            _orows = []
        if _orows:
            _orow = _orows[0]
        else:
            time.sleep(0.02)
    _end = time.time() + 1.0
    while time.time() < _end and not any(e.get("event") == "spawn.ledger.error" for e in rows(rp)):
        time.sleep(0.05)
    check("PROBE the launch-before-record interleave is structural, not truncated: "
          "the ledger is a directory and the runner itself reports spawn.ledger.error",
          (rp / "spawn-ledger.jsonl").is_dir()
          and any(e.get("event") == "spawn.ledger.error" for e in rows(rp)),
          json.dumps([e.get("event") for e in rows(rp)][:10]))
    os.kill(procp.pid, signal.SIGSTOP)           # freeze the runner post-Popen
    _wait_t0 = time.time()
    try:
        procp.wait(timeout=1.0)
        check("PROBE the stopped runner really timed out the bounded wait", False,
              "a frozen runner exited (%s)" % procp.returncode)
        raise AssertionError("probe: frozen runner exited instead of timing out")
    except subprocess.TimeoutExpired as exc:
        _real = isinstance(exc.cmd, list) and ridp in exc.cmd
        check("PROBE the timeout is a real bounded wait on the frozen runner "
              "(never a hand-constructed TimeoutExpired)", _real, repr(exc.cmd))
        _elapsed = time.time() - _wait_t0
        check("PROBE the caught timeout CONSUMED its bound (a hand-raised TimeoutExpired "
              "returns at once and fails here)", _elapsed >= 0.9,
              "elapsed %.3f s of the 1.0 s wait" % _elapsed)
        check("PROBE the order under test is real, not manufactured: the probe seam gated the "
              "child-row ledger append on the child's latch and the recorded attempt post-dates "
              "the recorded latch touch (a delayed latch — WF_ORCJ9161_LATCH_DELAY — inverts "
              "this record and must fail here)",
              _orow is not None and _orow.get("latch_seen") is True
              and isinstance(_orow.get("latch_mtime"), (int, float))
              and _orow.get("ts", 0) >= _orow["latch_mtime"],
              json.dumps(_orow))
        if PROBE_EXIT == "assert":
            raise AssertionError("probe: assertion exit with a launched, ledger-unrecorded child")
        if PROBE_EXIT == "timeout":
            raise                                # the REAL exception rides out to the finally
        try:
            os.kill(procp.pid, signal.SIGCONT)   # resume mode: the legs and the run complete
        except OSError:
            pass

try:
    if PAUSE_AFTER_LAUNCH:
        _custody_selfprobe()
    rid = "orcj9161-seatpark"
    r1 = RUNS / rid
    (r1 / "nodes").mkdir(parents=True)
    (r1 / "gates").mkdir()
    BLOCKERS = [{"id": f"blk{i}", "type": "agent", "goal": f"blocker {i}"} for i in range(1, 5)]
    TARGET = {"id": "fix", "type": "agent", "goal": "target parked at seat admission"}
    (r1 / "graph.json").write_text(json.dumps({"name": rid, "nodes": list(BLOCKERS)}))
    (r1 / "run.json").write_text(json.dumps({"hermes_bin": FAKE, "concurrency": 8, "node_timeout": 60}))
    env1 = dict(os.environ, HERMES_HOME=str(HOME), WF_RUNS_ROOT=str(RUNS),
                WF_SEATS_DIR=str(HOME / "seats-l1"), FAKE_LOG=str(HOME / "l1-fake.log"),
                FAKE_MODE="seat_timing", FAKE_SEAT_HOLD=BLOCK_HOLD, WORKFLOW_MAX_SEATS="4",
                **{WITNESS_SIGN_ENV: WITNESS_SIGN})
    proc = start_runner(rid, env1)
    if os.environ.get("WF_ORCJ9161_RAISE"):
        # est-sy342.80 item 3 cleanup demo: raise after the FIRST registered
        # runner. The finally at the module tail owns every registered process
        # (group kill + identity census), so NOTHING of this fixture may answer
        # to /proc once the traceback reaches the operator.
        raise RuntimeError(f"WF_ORCJ9161_RAISE cleanup demo: leaked-check on runner pid {proc.pid}")

    seated = wait_for(r1, lambda e: (e.get("event") == "node.started"
                                     and sum(1 for x in rows(r1) if x.get("event") == "node.started") >= 4), 30)
    check("L1 the four blockers are in flight and hold every seat (cap 4)", seated >= 0,
          json.dumps([e.get("event") for e in rows(r1)][:20]))

    am0 = door.act_amend({"run_id": rid, "graph": {"name": rid, "nodes": list(BLOCKERS) + [TARGET]}})
    check("L1 the target lane joins by amendment while the pool is full",
          "error" not in am0, json.dumps(am0)[:300])
    parked_at = wait_for(r1, lambda e: e.get("event") == "seat.wait" and e.get("node") == "fix", 30)
    check("L1 the target lane parked at seat admission (a seat.wait row exists)", parked_at >= 0,
          json.dumps([e.get("event") for e in rows(r1)][:40]))
    check("L1 nothing was committed for the target while it parked",
          not (r1 / "nodes" / "fix.json").exists())

    am = door.act_amend({"run_id": rid, "patch": {"nodes": {"fix": {"goal": "field-patch amend while parked"}}}})
    check("L1 field-patch amend is accepted while the lane is parked", "error" not in am,
          json.dumps(am)[:300])
    time.sleep(1.0)                     # let the pass head consume restart.request
    after_kill = len(rows(r1))          # anchored BEFORE the request: a row the kill
                                        # commits while act_kill is in flight must not
                                        # land in a gap the observation discards
    kr = door.act_kill({"run_id": rid, "node": "fix"})
    check("L1 act_kill accepts the parked lane", kr.get("ok") is True, json.dumps(kr)[:300])

    def storm1(tail):                   # the pre-fix re-drive: a second bounded replay is already a storm
        return sum(1 for e in tail if e.get("event") == "node.started" and e.get("node") == "fix") > 1
    verdict1 = wait_killed_or_storm(r1, after_kill, "fix", FAIL_FAST_S, storm1)
    check("L1 the killed target commits its terminal `killed` inside the fail-fast bound "
          "(the pre-fix cancelled re-drive never does; the storm signature reports at once)",
          verdict1 == "killed", verdict1)
    _settled1 = False
    if verdict1 == "killed":
        try:
            proc.wait(timeout=SETTLE_WAIT_S)
            _settled1 = True
        except subprocess.TimeoutExpired:
            proc.kill()
    check("L1 the run reached its terminal verdict within the post-commit settle bound"
          + ("" if _settled1 else " (judged fail-fast, not after a full wait)"),
          _settled1, f"verdict={verdict1}")

    rec = json.loads((r1 / "nodes" / "fix.json").read_text()) if (r1 / "nodes" / "fix.json").exists() else {}
    evs = rows(r1)
    tgt_started = [e for e in evs if e.get("event") == "node.started" and e.get("node") == "fix"]
    tgt_events = [e for e in evs if e.get("node") == "fix"]
    post_started = [e for e in evs[after_kill:] if e.get("event") == "node.started" and e.get("node") == "fix"]
    prose = [p for p in list((r1 / "nodes").glob("*.json")) + [r1 / "events.jsonl"]
             if QUORUM_PROSE in p.read_text(encoding="utf-8")]

    check("L1 the committed record is error_class=killed (not cancelled)",
          rec.get("error_class") == "killed", json.dumps({k: rec.get(k) for k in ("status", "error_class", "error")}))
    check("L1 the record names the lane kill and carries no quorum prose",
          "lane kill" in (rec.get("error") or "") and QUORUM_PROSE not in (rec.get("error") or ""),
          str(rec.get("error"))[:200])
    check("L1 at most one post-kill target node.started row — the single bounded replay the "
          "amendment's invalidate law forces, proven below to launch no child",
          len(post_started) <= 1,
          f"{len(post_started)} after the kill, {len(tgt_started)} total")
    fake1 = (HOME / "l1-fake.log").read_text(encoding="utf-8").splitlines()
    led1 = [json.loads(l) for l in (r1 / "spawn-ledger.jsonl").read_text(encoding="utf-8").splitlines() if l.strip()]
    byid1 = {n["id"]: n for n in json.loads((r1 / "graph.json").read_text(encoding="utf-8"))["nodes"]}
    check("L1 the replay launched no child: the fake-child log holds only the four blocker "
          "lines, none for the target",
          len(fake1) == 4 and all(ln.startswith("blocker ") for ln in fake1),
          json.dumps(fake1)[:200])
    check("L1 no spawn record and no session key exist for the target",
          not [x for x in led1 if x.get("node") == "fix"] and "skey" not in rec and "spawn_cmd" not in rec,
          json.dumps([x for x in led1 if x.get("node") == "fix"])[:200] + " rec.skey=" + str(rec.get("skey")))
    check("L1 the final committed record is killed under the CURRENT (amended) definition",
          rec.get("error_class") == "killed" and rec.get("efp") == door._common.efp(byid1, byid1["fix"]),
          json.dumps({"error_class": rec.get("error_class"), "efp": rec.get("efp"),
                      "current_efp": door._common.efp(byid1, byid1["fix"])}))
    check("L1 the target's event count stays bounded (no zero-ms re-admission storm)",
          len(tgt_events) <= CEIL_TARGET_EVENTS,
          f"{len(tgt_events)} target events (ceiling {CEIL_TARGET_EVENTS}); {len(tgt_started)} node.started")
    check("L1 no record or event in the run carries the false quorum prose", not prose,
          ",".join(str(p) for p in prose))
    st = door.act_status({"run_id": rid})
    check("L1 the read model reports the kill as terminal (node failed, not pending)",
          (st.get("nodes") or {}).get("fix", {}).get("status") == "failed",
          json.dumps({"status": st.get("status"), "fix": (st.get("nodes") or {}).get("fix")})[:300])
    blocked = [(i, (st.get("nodes") or {}).get(f"blk{i}", {}).get("status")) for i in range(1, 5)]
    check("L1 the four blockers kept their seats and finished (siblings unaffected)",
          all(s == "done" for _, s in blocked), json.dumps(blocked))
    check("L1 the run settled without a global stop", not (r1 / "stop.request").exists())

    # ---------------- L2 — door-park refusal relabelled at the return site -------
    rid2 = "orcj9161-doorpark"
    r2 = RUNS / rid2
    (r2 / "nodes").mkdir(parents=True)
    (r2 / "gates").mkdir()
    (r2 / "graph.json").write_text(json.dumps({"name": rid2, "nodes": [
        {"id": "solo", "type": "agent", "goal": "target parked at the admission door"}]}))
    (r2 / "run.json").write_text(json.dumps({"hermes_bin": FAKE, "concurrency": 1, "node_timeout": 10}))
    seats2 = HOME / "seats-l2"
    seats2.mkdir(parents=True)
    led = seats2 / door._common.DOOR_FILE_NAME if hasattr(door, "_common") else seats2 / "door.jsonl"
    # the documented input for a red door: >=3 convoy outcomes inside the storm window
    led.write_text("".join(json.dumps({"ts": int(time.time() - i), "runner": "hand", "outcome": "convoy"},
                                      separators=(",", ":")) + "\n" for i in (1, 2, 3)))
    env2 = dict(env1, WF_SEATS_DIR=str(seats2), FAKE_LOG=str(HOME / "l2-fake.log"),
                WORKFLOW_MAX_SEATS="0")
    proc2 = start_runner(rid2, env2)
    parked2 = wait_for(r2, lambda e: e.get("event") == "door.park" and e.get("node") == "solo", 30)
    check("L2 the real door parked the spawn (door.park on the red ledger, unpatched)",
          parked2 >= 0, json.dumps([e.get("event") for e in rows(r2)][:40]))
    after_kill2 = len(rows(r2))         # anchored BEFORE the request (item 2): the old
                                        # max(before2, len(...)) re-sample after the call
                                        # discarded a `killed` row the runner committed
                                        # while act_kill was in flight, and the watcher
                                        # then stalled past its fail-fast bound (2 FAIL)
    kr2 = door.act_kill({"run_id": rid2, "node": "solo"})
    check("L2 act_kill accepts the door-parked lane", kr2.get("ok") is True, json.dumps(kr2)[:300])

    def storm2(tail):                   # same ceiling the leg asserts later: rows past it = the re-drive
        return sum(1 for e in tail if e.get("node") == "solo") > CEIL_TARGET_EVENTS
    verdict2 = wait_killed_or_storm(r2, after_kill2, "solo", FAIL_FAST_S, storm2)
    check("L2 the door-parked kill commits its terminal `killed` inside the fail-fast bound "
          "(the pre-fix cancelled refusal re-drives and never does)",
          verdict2 == "killed", verdict2)
    _settled2 = False
    if verdict2 == "killed":
        try:
            proc2.wait(timeout=SETTLE_WAIT_S)
            _settled2 = True
        except subprocess.TimeoutExpired:
            proc2.kill()
    check("L2 the run reached its terminal verdict within the post-commit settle bound "
          "(no cancelled re-drive; judged fail-fast, not after a full wait)"
          + ("" if _settled2 else " — fail-fast verdict: " + verdict2),
          _settled2, verdict2)

    rec2 = json.loads((r2 / "nodes" / "solo.json").read_text()) if (r2 / "nodes" / "solo.json").exists() else {}
    evs2 = rows(r2)
    tgt2 = [e for e in evs2 if e.get("node") == "solo"]
    check("L2 the door's cancelled refusal reaches the record as error_class=killed",
          rec2.get("error_class") == "killed",
          json.dumps({k: rec2.get(k) for k in ("status", "error_class", "error")}))
    check("L2 the door-parked lane's event surface stays bounded", len(tgt2) <= CEIL_TARGET_EVENTS,
          f"{len(tgt2)} target events")
    check("L2 no door_wait or quorum death was invented on the way",
          QUORUM_PROSE not in (r2 / "events.jsonl").read_text(encoding="utf-8")
          and not [e for e in evs2 if e.get("error_class") == "door_wait"],
          json.dumps([e for e in evs2 if e.get("error_class")])[:300])
    check("L2 the parked broker stamped nothing new (the seeded ledger is untouched)",
          len(led.read_text().splitlines()) == 3, str(len(led.read_text().splitlines())))

    # ---------------- L3 — kill while parked with NO amend: the exact zero ----------
    # The corrected acceptance's zero clause: nothing between park and kill changes
    # the lane's definition, so no replay is owed and not one further node.started
    # row may appear after the kill marker. BLOCK_HOLD=4 only shortens the leg; the
    # parked lane must hold its refusal from park to commit, and 4 s covers it.
    rid3 = "orcj9161-noamend"
    r3 = RUNS / rid3
    (r3 / "nodes").mkdir(parents=True)
    (r3 / "gates").mkdir()
    (r3 / "graph.json").write_text(json.dumps({"name": rid3, "nodes": list(BLOCKERS)}))
    (r3 / "run.json").write_text(json.dumps({"hermes_bin": FAKE, "concurrency": 8, "node_timeout": 60}))
    env3 = dict(env1, WF_SEATS_DIR=str(HOME / "seats-l3"), FAKE_LOG=str(HOME / "l3-fake.log"),
                FAKE_SEAT_HOLD="4")
    proc3 = start_runner(rid3, env3)
    seated3 = wait_for(r3, lambda e: (e.get("event") == "node.started"
                                      and sum(1 for x in rows(r3) if x.get("event") == "node.started") >= 4), 30)
    check("L3 the four blockers are in flight and hold every seat (cap 4)", seated3 >= 0,
          json.dumps([e.get("event") for e in rows(r3)][:20]))
    am3 = door.act_amend({"run_id": rid3, "graph": {"name": rid3, "nodes": list(BLOCKERS) + [TARGET]}})
    check("L3 the target lane joins by amendment while the pool is full", "error" not in am3,
          json.dumps(am3)[:300])
    parked3 = wait_for(r3, lambda e: e.get("event") == "seat.wait" and e.get("node") == "fix", 30)
    check("L3 the target lane parked at seat admission (a seat.wait row exists)", parked3 >= 0,
          json.dumps([e.get("event") for e in rows(r3)][:40]))
    time.sleep(0.5)                     # let the pass head consume the add-amend's restart.request
    after_kill3 = len(rows(r3))         # anchored BEFORE the request (item 2), like L1/L2
    kr3 = door.act_kill({"run_id": rid3, "node": "fix"})
    check("L3 act_kill accepts the parked lane (no field-patch amend before it)",
          kr3.get("ok") is True, json.dumps(kr3)[:300])
    failed3 = wait_for(r3, lambda e: e.get("event") == "node.failed" and e.get("node") == "fix", 15)
    check("L3 the killed parked lane commits within 15 s", failed3 >= 0, "no node.failed row for the target")
    time.sleep(SETTLE_S)
    evs3 = rows(r3)
    post3 = [e for e in evs3[after_kill3:] if e.get("event") == "node.started" and e.get("node") == "fix"]
    rec3 = json.loads((r3 / "nodes" / "fix.json").read_text()) if (r3 / "nodes" / "fix.json").exists() else {}
    byid3 = {n["id"]: n for n in json.loads((r3 / "graph.json").read_text(encoding="utf-8"))["nodes"]}
    fake3 = (HOME / "l3-fake.log").read_text(encoding="utf-8").splitlines() if (HOME / "l3-fake.log").exists() else []
    led3p = r3 / "spawn-ledger.jsonl"
    led3 = [json.loads(l) for l in led3p.read_text(encoding="utf-8").splitlines() if l.strip()] if led3p.exists() else []
    check("L3 zero target node.started rows after the kill (no amendment, so no replay is owed)",
          len(post3) == 0,
          f"{len(post3)} post-kill starts, {len([e for e in evs3 if e.get('event') == 'node.started' and e.get('node') == 'fix'])} total")
    check("L3 the committed record is error_class=killed under the current definition",
          rec3.get("error_class") == "killed" and rec3.get("efp") == door._common.efp(byid3, byid3["fix"]),
          json.dumps({k: rec3.get(k) for k in ("status", "error_class", "efp")}))
    check("L3 the kill launched no child (fake log holds only the blockers; no spawn record for the target)",
          all(ln.startswith("blocker ") for ln in fake3)
          and not [x for x in led3 if x.get("node") == "fix" and x.get("role") != "runner"],
          json.dumps([x for x in led3 if x.get("node") == "fix"])[:200])
    _settled3 = False
    if rec3.get("error_class") == "killed":
        try:
            proc3.wait(timeout=15)
            _settled3 = True
        except subprocess.TimeoutExpired:
            proc3.kill()
    check("L3 the run reached its terminal verdict within 15 s"
          + ("" if _settled3 else " (judged fail-fast: the target never ended `killed`, so the storm is not waited out)"),
          _settled3, f"rec.error_class={rec3.get('error_class')}")

    # ---------------- est-sy342.80 item 1: no inherited token is ever adopted ----------------
    # The SAME witness file runs again through its custody-only path inside a
    # wrapper that presets the token variable to a fixed value. Under the old
    # adoption the witness swept with that inherited value as the needle and
    # SIGKILLed its own host — a wrapper/probe/harness whose only crime was to
    # exist with the variable set. The wrapper carries its witness's exit code
    # through and prints ALIVE only after the witness process fully ended; the
    # parent joins and inspects. The witness must also
    # disclose the value it actually used, on exactly ONE stdout line (line 0 —
    # smaller than a file contract, and the opt-in probe already captures
    # stdout), and its census must still catch the dummy child tagged with that
    # minted value (no REAP-WARN below).
    _fixed = "ORCJ9161-FIXED-INHERITED-TOKEN"
    _wrapper = HOME / "a1-wrapper.sh"   # inside the ignored tests/home* dir — no repo strays
    _wrapper.write_text("#!/bin/sh\n" + sys.executable + " \"" + str(Path(__file__).resolve()) + "\"\n"
                        "_rc=$?\necho ALIVE\nexit $_rc\n")
    _wrapper.chmod(0o755)
    wrapper = subprocess.Popen([str(_wrapper)],
                               env=dict(os.environ, **{WITNESS_SIGN_ENV: _fixed,
                                                        "WF_ORCJ9161_FAST_CUSTODY": "1",
                                                        "WF_ORCJ9161_FAST_S": "4"}),
                               stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                               start_new_session=True)
    PROCS.append(wrapper)                    # the outer finally finishes it on any leg failure
    wrapper.wait(timeout=30)
    _out = wrapper.stdout.read() if wrapper.stdout else ""
    _lines = [ln.strip() for ln in _out.splitlines() if ln.strip()]
    check("A1 the witness discloses its minted token on one stdout line and never adopts the inherited one: "
          "the wrapper that preset the variable completes ALIVE with its witness intact (under adoption the "
          "witness SIGKILLs its own host: rc 137/-9, no intact exit)",
          wrapper.returncode == 0 and len(_lines) >= 3
          and len(_lines[0]) == 32 and _lines[0] != _fixed
          and _lines[1] == "FAST-CUSTODY census complete" and _lines[2] == "ALIVE"
          and "REAP-WARN" not in _out,
          "rc=%s out=%r" % (wrapper.returncode, _out[:300]))

    # -------- est-sy342.80 item 3(b): the census re-looks at mid-startup children --------
    # A child that only gains the token at re-exec — exactly the tests/fake
    # /bin/sh -> stamped-interpreter handoff, widened by WF_ORCJ9161_HANDOFF_S
    # — must not outrun the sweep. The leg launches such a child WITHOUT the
    # token in its environment, runs the identity sweep while the child is
    # pre-handoff, and requires it dead by the re-look bound. Under a
    # single-census sweep the child is missed alive and this FAILS; the sweep
    # must also close clean (no warns).
    _handoff_s = float(os.environ.get("WF_ORCJ9161_HANDOFF_S", "0.5"))
    _a32_src = ("import os,sys,time\n"
                "time.sleep(float(sys.argv[1]))\n"
                "os.environ[" + repr(WITNESS_SIGN_ENV) + "] = " + repr(WITNESS_SIGN) + "\n"
                "os.execv(sys.executable, [sys.executable, '-c', "
                "'import sys,time; time.sleep(float(sys.argv[1]))', "
                "str(float(sys.argv[2]) * 20)])\n")
    _env_no_token = {k: v for k, v in os.environ.items() if k != WITNESS_SIGN_ENV}
    _A32_SURVIVORS = []           # est-sy342.80 item 3: bounded-wait survivors, reported below
    a32 = subprocess.Popen([sys.executable, "-c", _a32_src, str(_handoff_s), str(_handoff_s)],
                           env=_env_no_token, stdout=subprocess.DEVNULL,
                           stderr=subprocess.DEVNULL, start_new_session=True)
    # est-sy342.80 item 3 (reviewer's forced replay, PR #869): WF_ORCJ9161_A3_STOP
    # freezes the child before its handoff exec, so it never gains the token and
    # its wait never completes while frozen — the census re-look misses it, the
    # finally's bounded fallback wait expires for REAL (no hand-raised exception),
    # and the finally's survivor check must print its FAIL line however the leg
    # unwinds. The SIGCONT+SIGKILL re-drive then reaps the child: a red demo is
    # still an owned demo.
    _A32_STOP = bool(os.environ.get("WF_ORCJ9161_A3_STOP"))
    if _A32_STOP:
        time.sleep(0.05)
        os.kill(a32.pid, signal.SIGSTOP)
    try:
        assert (Path(_PROC_ROOT) / str(a32.pid)).exists(), "A3 leg child never appeared in the process table"
        _victims32, _warns32 = _identity_sweep(reapers=(a32,))   # sweep DURING the handoff window
        _gone = False
        _end = time.time() + CENSUS_WINDOW_S + 1.0
        while time.time() < _end:
            if a32.poll() is not None:    # poll reaps: a zombie answers signal 0 forever
                _gone = True
                break
            time.sleep(0.05)
        check("A3 the census re-looks at a token-less-at-first-sight child within the bound: "
              "the handoff child is caught and KILLED (rc -9) before it outruns the sweep "
              "(a single census leaves it ALIVE)",
              _gone and a32.returncode == -9 and not _warns32,
              "handoff child alive past the re-look bound or died un-killed "
              "(rc=%s); warns=%s" % (a32.returncode, _warns32,))
    finally:
        if a32.poll() is None:                        # the leg reaps its own child on any path
            if not _A32_STOP:                         # (never signal a possibly-recycled pid)
                a32.kill()                            # _A32_STOP stands in for a kill that does
            #                                         # not reap (D state, lost signal)
            # est-sy342.80 item 3: the fallback kill carries a bounded wait; a
            # child that outlives the bound is a reported FAIL, never silent.
            # PR #869 review item 3: the survivor check lives INSIDE this finally —
            # at the held head it followed the finally block, so an exception
            # already unwinding skipped the FAIL line and pushed orphan custody
            # onto the reviewer. On expiry the cleanup reports at the seam itself
            # (the original exception keeps unwinding) and then re-drives the kill
            # under a second bound — SIGCONT then SIGKILL, so a merely-stopped
            # target goes down on the re-drive; a target that still outlives it
            # stays a recorded survivor.
            try:
                a32.wait(timeout=5)
            except subprocess.TimeoutExpired:
                _A32_SURVIVORS.append(a32.pid)
                try:
                    os.kill(a32.pid, signal.SIGCONT)
                    os.kill(a32.pid, signal.SIGKILL)
                except OSError:
                    pass
                try:
                    a32.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    pass                              # the FAIL is already on the record
        check("A3 the handoff finally waited out its fallback kill under a bound (a child that "
              "outlives the bound gets a FAIL line, never a silent survivor)",
              not _A32_SURVIVORS, str(_A32_SURVIVORS))
finally:
    # release every subprocess this witness started, on success, on assertion
    # failure and on the timeout paths alike (est-sy342.78).
    _reap_all()

print(f"\n{'ALL PASS' if fails == 0 else str(fails) + ' FAILED'}")
sys.exit(1 if fails else 0)
