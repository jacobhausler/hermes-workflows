#!/usr/bin/env python3
"""est-orcj9.161 — a lane killed while PARKED (before its spawn) ends `killed`.

Defect shape (run 20990101-000037-fixturexxxxxxxxxxxxxxxxx): a field-patch amend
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
  L2 door-park (the cheaper twin of item (a)): the real `_admission_broker_gate_wait` parks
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
    carries an exec-time env token the witness MINTS for itself and never
    adopts from its own environment (est-sy342.80 item 1: under adoption, a
    wrapping shell or harness that merely exported the variable was
    needle-matched and SIGKILLed by the witness's own finally; the A1 leg at
    the bottom of this file proves an inherited-token wrapper survives, and the
    witness discloses the value it used on exactly one stdout line). The only
    custody path is the process table: the finally walks /proc/*/environ for
    that token — including a child the runner launched but never recorded,
    which a ledger lookup misses exactly when the runner dies between Popen and
    its ledger write. Each runner's group is SIGKILLed and its pipes drained
    first (runners are started start_new_session), then every token-tagged pid
    is killed and confirmed dead inside a bounded window. Success, assertion
    failure and timeout all exit through the same finally — the witness leaves
    no token-tagged process behind on any path.
    est-sy342.80 item 3(a): the sweep reads /proc, so the platform precondition
    is DECLARED before anything spawns — where the root is absent the witness
    prints SKIP with the reason and exits 0 (no run dir, no child, no census);
    WF_ORCJ9161_REPROC names the root, which is how the guard is exercised on a
    Linux seat. Item 3(b): a pid whose environment is token-less AT FIRST LOOK
    is not skipped forever — the fixture's own interpreter handoff (tests/fake
    is a /bin/sh shim that re-execs into the stamped interpreter) makes that
    window real, so those pids are RE-LOOKED within CENSUS_WINDOW_S. The A3 leg
    forces exactly that window and requires the child dead by the bound.
    Probe (WF_ORCJ9161_PAUSE=1; est-sy342.80 item 2 rework): the self-probe
    ENFORCES the launch-before-record interleave instead of narrating it. The
    probe run's spawn-ledger.jsonl is a DIRECTORY, so a child row can never
    land and the runner's own spawn.ledger.error(child) proves the record was
    owed and lost — nothing is truncated after the fact. The order is GATED,
    not observed: the runner is launched through a launcher of the probe's own
    (a test-side hook over `ledger_row`, no production edit) with ONE deadline
    for the gated child-row append. A missing latch at the deadline is an
    EXPLICIT FAILED WITNESS — the append is never attempted — and the hook
    records what it saw before deciding, so delaying the latch inverts the
    record and reddens the leg. The order row is evidence of ORDER only, never
    the signal that an append happened: the witness WAITS, under a bound, for
    the runner's OWN child-role spawn.ledger.error — the evidence that the
    append executed — and only then freezes the runner; on either missing fact
    it FAILS and unwinds without the freeze (the held head froze on the order
    row and reddened its own claim at a 0.5 s delay between publishing the row
    and calling the real ledger writer). The witness then calls a REAL bounded
    wait that must time out and must CONSUME its bound; WF_ORCJ9161_EXIT=assert
    exits through the finally on an AssertionError and =timeout propagates that
    real TimeoutExpired verbatim (never a hand-constructed one); PAUSE with no
    EXIT resumes the runner and the legs run to completion. In every mode the
    finally must reap the stopped runner and the launched, unrecorded,
    token-tagged child with no ledger.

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
os.environ["WORKFLOW_SPAWN_SPACING_S"] = "0"  # est-40zxg.22: this file pins kill law; the pool-wide spacing legs live in tests/test_spawn_spacing_40zxg22.py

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

def wait_for_path(path, timeout):
    """Bounded wait for a file to appear — the self-probe's latch and order-record
    seams (a bounded wait, never a blind sleep)."""
    end = time.time() + timeout
    while time.time() < end:
        if path.exists():
            return True
        time.sleep(0.02)
    return path.exists()

# ---------------- subprocess custody (est-sy342.78) --------------------------
# Custody must not depend on a ledger write the runner may never reach: every
# process this witness causes (the runner and the fake children it execs)
# carries an identity the test itself dictates — a unique token in the
# exec-time env, which the runner forwards to every child — and the finally
# terminates and reaps by scanning the process table for that token. PROCS is
# appended the instant a runner exists, so an exception anywhere after a spawn
# still finds its pipes to drain.
WITNESS_SIGN_ENV = ("WF" + "_ORCJ9161_" + "SIGN")
# est-sy342.80 item 1: ALWAYS mint — the witness never adopts a token from its own
# environment. Under the old adoption, anything started with the variable set (a
# wrapping shell, a re-run probe, a harness exporting the namespace) was
# needle-matched and SIGKILLed by this witness's own finally. The one disclosure
# channel is the stdout line below: smaller than a file contract, and the A1 leg
# already captures the nested run's stdout.
WITNESS_SIGN = uuid.uuid4().hex
print(WITNESS_SIGN, flush=True)
# Custody-only path (item 1's A1 leg): token disclosure above, one dummy tagged
# child through the SAME census, then the same finally — no door import, no legs,
# no run dirs, so the nested run costs seconds instead of a whole witness.
CUSTODY_ONLY = bool(os.environ.get("WF_ORCJ9161_CUSTODY_ONLY"))
PROCS = []          # every runner Popen this witness started
# Interleave probe (opt-in; inert in the normal suite run): see the docstring.
PAUSE_AFTER_LAUNCH = bool(os.environ.get("WF_ORCJ9161_PAUSE"))
PROBE_EXIT = os.environ.get("WF_ORCJ9161_EXIT")
# est-sy342.80 item 3(a): ONE handle for the process table, so the pre-spawn
# precondition guard and the census read the SAME root. Default /proc; the env
# name exists only to point the guard at a missing path on a Linux seat.
_PROC_ROOT = os.environ.get("WF_ORCJ9161_REPROC") or "/proc"
CENSUS_WINDOW_S = 2.0    # item 3(b): re-look bound for a child mid interpreter-handoff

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

def _identity_sweep(recheck=True, reapers=()):
    """Token census + kill + confirm, shared by the finally and the A3 leg (the
    leg calls it directly to measure the window it is proving).

    est-sy342.80 item 3(b): a pid whose environment is unreadable or token-less
    AT FIRST LOOK is not skipped forever. tests/fake re-execs (shim -> stamped
    interpreter), so a mid-startup child can gain the token a moment after the
    census passed it by; those pids get a SECOND LOOK inside CENSUS_WINDOW_S.
    Only pids that already existed at first look are eligible — a pid minted
    after the census is not this witness's child. `reapers` are OUR OWN Popens:
    a killed child lingers as a zombie and answers signal 0 forever, so they are
    polled (which reaps) while the window runs. Returns (victims, warns)."""
    victims = set(_token_pids())
    for pid in victims:
        try:
            os.kill(pid, signal.SIGKILL)
        except OSError:
            pass
    if recheck:
        eligible = {int(d) for d in os.listdir(_PROC_ROOT) if d.isdigit()} - victims
        eligible.discard(os.getpid())
        deadline = time.time() + CENSUS_WINDOW_S
        while time.time() < deadline and eligible:
            time.sleep(0.1)
            fresh = set(_token_pids()) & eligible
            for pid in fresh:
                try:
                    os.kill(pid, signal.SIGKILL)
                except OSError:
                    pass
            victims |= fresh
            eligible -= fresh
    warns = []
    end = time.time() + 5.0
    pending = list(victims)
    while pending and time.time() < end:
        for r in reapers:
            try:
                r.poll()
            except OSError:
                pass                      # reaping our own child is what ends its wait
        for pid in list(pending):
            try:
                os.kill(pid, 0)
            except ProcessLookupError:
                pending.remove(pid)
            except PermissionError:
                pending.remove(pid)       # dead-but-unstatable is not our zombie
        time.sleep(0.05)
    if pending:
        warns = list(map(str, pending))   # a bounded window that expired: never silent
    return victims, warns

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
    # is any runner the group kill above did not reach. Kill every tagged pid
    # and confirm death inside a bounded window (no waitpid — they are not OUR
    # children once the runner died; the reaper is the OS).
    _victims, warns = _identity_sweep()
    if warns:
        # est-sy342.80 item 3: the census's own exhaustion is a FAIL line, not a
        # bare print — it counts against the witness and cannot read as noise.
        check("custody census left token-tagged pids alive after the bounded window "
              "(REAP-WARN; never a silent survivor)", False, ",".join(warns))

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
    # est-sy342.80 item 3(a): the platform precondition is DECLARED before
    # anything spawns. The sweep has no portable custody path, so off Linux the
    # honest result is a stated SKIP — not a FileNotFoundError from inside the
    # finally's census after the spawns already happened, and not a silent
    # half-run that reaped nothing because it tracked nothing.
    print("SKIP est-orcj9161: custody sweep reads " + _PROC_ROOT +
          " — /proc present is a stated platform precondition (Linux only); no spawn was made",
          flush=True)
    sys.exit(0)
if CUSTODY_ONLY:
    # Item 1's nested custody witness: the disclosure line above, one tagged
    # dummy child pushed through the SAME census, and the SAME finally. The
    # caller (the A1 leg) runs this inside a wrapper that preset the token
    # variable — under adoption the census would SIGKILL that wrapper.
    _dummy = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(6)"],
                              env={**os.environ, WITNESS_SIGN_ENV: WITNESS_SIGN},
                              start_new_session=True)
    PROCS.append(_dummy)
    try:
        time.sleep(3)
    finally:
        _reap_all()
    print("CUSTODY-ONLY census complete", flush=True)
    sys.exit(0)

# ------------- custody self-probe (est-sy342.80 item 2; opt-in via PAUSE) -------------
# The launch-before-record state is STRUCTURAL: spawn-ledger.jsonl is a
# directory, so the child append can only fail and the runner itself reports
# spawn.ledger.error — no post-facto truncation. The ORDER is ENFORCED, not
# observed: the runner is launched through a launcher of the probe's own (this
# test-side hook over `ledger_row` is the only seam; no production edit) with
# ONE deadline for the gated child-row append — no latch by the deadline means
# no attempt, an explicit failed witness — and the hook records what it saw
# before deciding. The child is a /bin/sh wrapper that touches the latch as its
# first action; delaying that touch inverts the record and reddens the order
# check below. The pre-append row proves only the gate's ORDER: the evidence
# that the append EXECUTED is the runner's own child-role spawn.ledger.error,
# which the parent waits for under a bound before freezing. The frozen runner
# then times out a REAL bounded wait; the reported exception is that object.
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
    wrapper.write_text("#!/bin/sh\necho $$ > " + repr(str(latch)) + "\n"
                       "exec " + sys.executable + " -c 'import time; time.sleep(120)'\n")
    wrapper.chmod(0o755)
    launcher = HOME / "probe-runner.py"          # paths baked in: no probe env knobs
    launcher.write_text(
        "import importlib.util, json, os, sys, time\n"
        "from pathlib import Path\n"
        "sys.path.insert(0, " + repr(str(ROOT.resolve())) + ")\n"
        "_latch = Path(" + repr(str(latch)) + ")\n"
        "_order = Path(" + repr(str(order)) + ")\n"
        "spec = importlib.util.spec_from_file_location('wf_gate_probe', "
        + repr(str(ROOT.resolve() / "wf.py")) + ")\n"
        "wf = importlib.util.module_from_spec(spec)\n"
        "sys.modules['wf_gate_probe'] = wf\n"
        "spec.loader.exec_module(wf)\n"
        "_real = wf.ledger_row\n"
        "def _gated(meta_or_run, role, pid, node=None, index=None, skey=None, started_ns=None,\n"
        "           attempt=None):\n"
        "    if role == 'child':                 # a runner-role row has no child yet\n"
        "        _end = time.time() + 5.0        # ONE deadline for the gated append\n"
        "        seen, _lm = False, None\n"
        "        while True:\n"
        "            if _latch.exists():\n"
        "                try:\n"
        "                    _lm = _latch.stat().st_mtime\n"
        "                except OSError:\n"
        "                    pass                # vanished between exists and stat: keep waiting\n"
        "                else:\n"
        "                    seen = True\n"
        "                    break\n"
        "            if time.time() >= _end:\n"
        "                break\n"
        "            time.sleep(0.01)\n"
        "        try:  # the pre-append row: evidence of ORDER only (and of a refusal)\n"
        "            with _order.open('a') as f:\n"
        "                f.write(json.dumps({'ev': 'append_attempted', 'ts': time.time(),\n"
        "                                    'latch_seen': bool(seen), 'latch_mtime': _lm}) + '\\n')\n"
        "        except OSError:\n"
        "            pass\n"
        "        if not seen:\n"
        "            return None    # missing latch = explicit failed witness: the child-row\n"
        "                           # append is never attempted, so no child-role error can exist\n"
        "    return _real(meta_or_run, role, pid, node=node, index=index, skey=skey,\n"
        "                 started_ns=started_ns, attempt=attempt)\n"
        "wf.ledger_row = _gated\n"
        "wf.main(sys.argv[2])\n")
    envp = dict(os.environ, HERMES_HOME=str(HOME), WF_RUNS_ROOT=str(RUNS),
                WF_SEATS_DIR=str(HOME / "seats-probe"),
                **{WITNESS_SIGN_ENV: WITNESS_SIGN})
    procp = subprocess.Popen([sys.executable, str(launcher), "run", ridp], env=envp,
                             stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
                             start_new_session=True)
    PROCS.append(procp)                         # owned before the first wait

    def _ledger_child_error():                  # role-filtered: a boot-time runner-role
        return [e for e in rows(rp) if e.get("event") == "spawn.ledger.error"      # error is
                and e.get("role") == "child"]                                     # not this one
    _latched = wait_for_path(latch, 10.0)
    check("PROBE the child tripped its latch after launch, inside the bound",
          _latched, "latch never written")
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
    if not (_latched and _orow is not None and _orow.get("latch_seen") is True):
        # The hook's ONE deadline expired without the latch (or the decision was
        # never recorded): an explicit failed witness. The append was not attempted
        # — the child-role error count in the detail is that proof — and the runner
        # is NOT frozen.
        check("PROBE a missing latch fails the witness explicitly: the gated child-row "
              "append is never attempted and the runner is not frozen", False,
              "latch=%s row=%s child-role errors=%d" % (
                  _latched, json.dumps(_orow), len(_ledger_child_error())))
        return
    # The order row proves the gate was PASSED, not that the append executed. The
    # evidence is the runner's OWN child-role spawn.ledger.error, waited for under a
    # bound; SIGSTOP may only land once it is in the log. The held head froze on the
    # row itself and reddened its own claim at a 0.5 s delay between publishing the
    # row and calling the real ledger writer.
    wait_for(rp, lambda e: e.get("event") == "spawn.ledger.error" and e.get("role") == "child", 10.0)
    check("PROBE the launch-before-record interleave is structural, not truncated: the ledger is a "
          "directory and the runner's OWN child-role spawn.ledger.error reports the lost record "
          "(waited for under a bound, never inferred from the order row)",
          (rp / "spawn-ledger.jsonl").is_dir() and bool(_ledger_child_error()),
          json.dumps([(e.get("event"), e.get("role")) for e in rows(rp)][:10]))
    if not _ledger_child_error():
        return                                  # failed fact: unwind without freezing
    os.kill(procp.pid, signal.SIGSTOP)          # freeze the runner post-Popen
    _wait_t0 = time.time()
    try:
        procp.wait(timeout=1.0)
        check("PROBE the stopped runner really timed out the bounded wait", False,
              "a frozen runner exited (%s)" % procp.returncode)
        raise AssertionError("probe: frozen runner exited instead of timing out")
    except subprocess.TimeoutExpired as exc:
        check("PROBE the timeout is a real bounded wait on the frozen runner (never a "
              "hand-constructed TimeoutExpired)",
              isinstance(exc.cmd, list) and ridp in exc.cmd, repr(exc.cmd))
        check("PROBE the caught timeout CONSUMED its bound (a hand-raised TimeoutExpired "
              "returns at once and fails here)", time.time() - _wait_t0 >= 0.9,
              "elapsed %.3f s of the 1.0 s wait" % (time.time() - _wait_t0))
        check("PROBE the order under test is real, not manufactured: the seam gated the child-row "
              "append on the child's latch and the recorded attempt post-dates the recorded latch "
              "touch (delaying the child's latch touch inverts this record and must fail here)",
              _orow is not None and _orow.get("latch_seen") is True
              and isinstance(_orow.get("latch_mtime"), (int, float))
              and _orow.get("ts", 0) >= _orow["latch_mtime"],
              json.dumps(_orow))
        if PROBE_EXIT == "assert":
            raise AssertionError("probe: assertion exit with a launched, ledger-unrecorded child")
        if PROBE_EXIT == "timeout":
            raise                              # the REAL exception rides out to the finally
        try:
            os.kill(procp.pid, signal.SIGCONT)   # resume mode: the legs complete
        except OSError:
            pass

shutil.rmtree(HOME, ignore_errors=True)
HOME.mkdir(parents=True)
RUNS.mkdir()
door = load_door()
import wf_test_isolation as _iso71; _iso71.install(door)  # #71 r5: pin settings.runs_root alongside WF_RUNS_ROOT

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
    led = seats2 / door._common.ADMISSION_BROKER_FILE_NAME if hasattr(door, "_common") else seats2 / "door.jsonl"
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

    # ------------- est-sy342.80 item 1: an inherited token is never adopted -------------
    # The SAME witness file, run again through its custody-only path inside a
    # wrapper that presets the token variable to a fixed value. Under adoption the
    # witness swept with that inherited needle and SIGKILLed its own host — a shell
    # whose only crime was to exist with the variable set. The wrapper carries its
    # witness's exit code through and prints ALIVE only once the witness has fully
    # ended, so a killed host reads as rc 137 with no ALIVE and no census line. The
    # witness must also disclose the value it actually used (stdout line 0 — 32 hex,
    # neither the fixed token nor the parent's) and its census must still catch the
    # dummy tagged with that value, which is what "no REAP-WARN below" proves.
    _fixed = "ORCJ9161-FIXED-INHERITED-TOKEN"
    _a1w = HOME / "a1-wrapper.sh"          # inside the fixture HOME: no repo strays
    _a1w.write_text("#!/bin/sh\n" + sys.executable + " " + repr(str(Path(__file__).resolve())) + "\n"
                    "_rc=$?\necho ALIVE\nexit $_rc\n")
    _a1w.chmod(0o755)
    wrapper = subprocess.Popen([str(_a1w)],
                               env=dict(os.environ, **{WITNESS_SIGN_ENV: _fixed,
                                                       "WF_ORCJ9161_CUSTODY_ONLY": "1"}),
                               stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                               start_new_session=True)
    PROCS.append(wrapper)                  # the module finally finishes it on any leg failure
    try:
        wrapper.wait(timeout=40)           # bounded: the custody-only path sleeps 3 s
    except subprocess.TimeoutExpired:
        wrapper.kill()
    _wout = wrapper.stdout.read() if wrapper.stdout else ""
    _wlines = [ln.strip() for ln in _wout.splitlines() if ln.strip()]
    check("A1 the witness MINTS its token and discloses it on one stdout line instead of adopting "
          "the inherited one: the wrapper that preset the variable completes ALIVE with its witness "
          "intact (under adoption the witness SIGKILLs its own host — rc 137/-9, no ALIVE) and the "
          "census still caught the dummy tagged with the minted value",
          wrapper.returncode == 0 and len(_wlines) >= 3
          and len(_wlines[0]) == 32 and _wlines[0] not in (_fixed, WITNESS_SIGN)
          and _wlines[1] == "CUSTODY-ONLY census complete" and _wlines[2] == "ALIVE"
          and "REAP-WARN" not in _wout,
          "rc=%s out=%r" % (wrapper.returncode, _wout[:300]))

    # -------- est-sy342.80 item 3(b): the census re-looks at a mid-handoff child --------
    # A child that only gains the token at re-exec — exactly the tests/fake
    # shim-to-stamped-interpreter handoff — must not outrun the sweep. The leg
    # launches one WITHOUT the token, runs the census while it is pre-handoff, and
    # requires it dead by the re-look bound. Under a single-census sweep it is
    # missed ALIVE, which is the defect this item names.
    _handoff_s = 0.5
    _a3_src = ("import os,sys,time\n"
               "time.sleep(float(sys.argv[1]))\n"
               "os.environ[" + repr(WITNESS_SIGN_ENV) + "] = " + repr(WITNESS_SIGN) + "\n"
               "os.execv(sys.executable, [sys.executable, '-c', "
               "'import sys,time; time.sleep(float(sys.argv[1]))', "
               "str(float(sys.argv[2]) * 40)])\n")
    _env_no_token = {k: v for k, v in os.environ.items() if k != WITNESS_SIGN_ENV}
    a3 = subprocess.Popen([sys.executable, "-c", _a3_src, str(_handoff_s), str(_handoff_s)],
                          env=_env_no_token, stdout=subprocess.DEVNULL,
                          stderr=subprocess.DEVNULL, start_new_session=True)
    _a3_survivors = []
    try:
        assert (Path(_PROC_ROOT) / str(a3.pid)).exists(), "A3 leg child never appeared in the process table"
        _v3, _w3 = _identity_sweep(reapers=(a3,))       # sweep DURING the handoff window
        _gone = False
        _end = time.time() + CENSUS_WINDOW_S + 1.0
        while time.time() < _end:
            if a3.poll() is not None:    # poll reaps: a zombie answers signal 0 forever
                _gone = True
                break
            time.sleep(0.05)
        check("A3 the census re-looks at a token-less-at-first-sight child within the bound: the "
              "handoff child is caught and KILLED (rc -9) before it outruns the sweep (a single "
              "census leaves it ALIVE)",
              _gone and a3.returncode == -9 and not _w3,
              "handoff child alive past the re-look bound or died un-killed "
              "(rc=%s); warns=%s" % (a3.returncode, _w3))
    finally:
        if a3.poll() is None:            # the leg reaps its own child on every path, so a
            a3.kill()                    # red leg still leaves nothing behind
            try:
                a3.wait(timeout=5)       # the fallback kill carries a bound...
            except subprocess.TimeoutExpired:
                _a3_survivors.append(a3.pid)
        check("A3 the handoff finally waited out its fallback kill under a bound (a child that "
              "outlives the bound gets a FAIL line, never a silent survivor)",
              not _a3_survivors, str(_a3_survivors))
finally:
    # release every subprocess this witness started, on success, on assertion
    # failure and on the timeout paths alike (est-sy342.78).
    _reap_all()

print(f"\n{'ALL PASS' if fails == 0 else str(fails) + ' FAILED'}")
sys.exit(1 if fails else 0)
