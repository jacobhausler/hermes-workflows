#!/usr/bin/env python3
"""est-sy342.60 — the spawn-record verification law searches for the title the
child was LAUNCHED WITH, never a title re-derived from the record's `attempt`.

THE DEFECT (dogfood, run 20261206-225715-hw-burndown-003 node fix_f). The runner
launches a child with `--continue <skey>#a<N>`, where N is `run_child`'s attempt
PARAMETER — and a re-drive that mints a FRESH session key (the transient ladder,
the #5 bounded re-drive, an amend re-fire) restarts that parameter at 0. The
spawn record's `attempt` field is the CUMULATIVE per-(node,item) spawn counter
and never resets. `_spawn_rec_identity` — the live-child half of the ONE
spawn-record verification law — rebuilt the title out of `attempt`, so a re-fired
lane was searched for as `<skey>#a2` in the argv of a process launched
`<skey>#a0`: the skey-in-cmdline PID-reuse guard found nothing, the identity came
back None, and a genuinely live child read dead. `status` then showed the node
`pending`, and the amend preview listed the live child under
`will_reset_running`. `_foreign_ns_spawn` carried the same rebuild, so the
cross-namespace display path named a title that never existed.

LAW PINNED HERE:
  (a) THE TITLE IS READ, NOT DERIVED. The value following `--continue` in the
      record's own `spawn_cmd` (list form, or a string form split the way a shell
      would) is the one title the live-child half searches for — the record
      stores the exact argv the runner handed Popen, so no counter arithmetic can
      drift it away from the truth. RED at origin/main for a re-fired record.
  (b) THE FALLBACK SURVIVES for a record with no usable `spawn_cmd` (older run
      directories): today's rebuild — `skey` itself when it already carries the
      `#a` suffix, else `<skey>#a<attempt>`. Green both sides.
  (c) THE GUARD KEEPS ITS TEETH. A record naming a title the live process does
      NOT carry is still no identity: the argv-membership check and the zombie
      check are untouched, and unknown identity is never proof of an active
      child. Green both sides.
  (d) `_active_spawns` keeps the stored key (`ledger_skey`) beside the verified
      title, never in place of it.
  (e) THROUGH THE DOOR: a re-fired live lane is KEPT by a pure-append amend
      (`will_keep_running`, not `will_reset_running`), reads `running` in
      `status` with the launched title in `active_spawn.skey`, and a `steer` to
      it is answered as a steer to a RUNNING child. The preview reply shape and
      the status payload are unchanged except that the node now reads live.

ITEM 3 — would the LIVE runner re-launch such a lane on hot reload? IT WOULD
NOT, and rows (g1a)/(g1b) say so against a real runner subprocess (fake CLI)
that organically produced the incident's record: a transport death with tool
progress, then the one bounded re-drive under a freshly minted skey at `#a0`
while the record counts spawn 2.
  * (g1a) RED at origin/main: the live child reads dead to a reader of that run
    directory (`status` pending, no `active_spawn`) — the incident, reproduced
    from real bytes rather than hand-written.
  * (g1b) GREEN both sides, and that is the answer: the anti-relaunch rule is the
    scheduler's per-process `_live_ids` ledger (a refcount on the lane's own
    DRIVER THREAD, taken at `_launch`, dropped in the driver's `finally`; the
    ready filter's `not _live_ids.get(nid)` and the pass-head pin never read the
    spawn record). So a pure-append hot reload consumed mid-flight does NOT
    re-launch the re-fired lane — it rides the reload and commits its answer on
    one spawn per re-drive.
  * The exposure is therefore NOT a double spawn by the live runner. It is (i) the
    read model (rows a/e/g1a) and (ii) the RECOVERY path's ADOPT-NOT-RESPAWN seam:
    `wf.py`'s fan-out spawn calls `wfcommon.active_child` BEFORE Popen, and that
    seam reads the same title, so at origin/main a FRESH runner re-LAUNCHES a
    re-fired live child instead of adopting it — a second writer on the same work.
    Row (g2) pins that return value (RED at origin/main); stating it needs no
    change to `wf.py`, so `wf.py` stays at origin/main's bytes.

est-sy342.79 item 1 re-founds the cleanup claim below. The bead's finding is
reproduced on fresh origin/main (see the PR receipt): this seat's flock(1) FORKS,
so the `flock <lock> sleep 120` holder left its sleeper alive across teardown —
still holding a lock inside a run directory the fixture had already deleted — and
the recorded child pid was signalled as a bare number with no bound on the walk
that followed it. A numeric pid is not safe to inspect or signal after someone
else may have reaped it: it can be recycled by an unrelated process, and the
signal lands there. The rules the fixture now enforces, in one driver:
  * a fixture child dies through its OWN Popen handle (terminate -> bounded wait
    -> bounded SIGKILL -> bounded wait); an already-reaped handle is never
    signalled at all, because its pid is historical;
  * there is NO whole-table token census and no signal to a discovered number:
    containment is handle-based plus OBSERVED. Before anything is reaped the
    driver walks `task/<tid>/children` of exactly the handles it still owns and
    has not reaped (a FINISHED handle never participates in process discovery —
    its pid is historical), keeps only candidates that pass this fixture's
    exec-token check while that authority is live, and after the reaping waits
    under a bound for those observed pids to be gone. A pid that came from
    private launch evidence (a `test_child_pid` file) is never signalled here —
    the stub's seat child dies BY CONSTRUCTION: it blocks on a stdin pipe whose
    write end dies with the stub, and the stub's own TERM handler kills it
    first on the normal path;
  * lock holders are direct fcntl children, childless by construction, registered
    before their ready gate is waited on and stopped only through that handle.
    Their private lifetime is bounded twice over: they block on a stdin pipe that
    EOFs when this fixture dies (even under SIGKILL), and they self-alarm at
    HOLDER_LIFE_S. After the reaping each holder's ORIGINAL lock must be
    immediately acquirable again — the (i) row proves the property, not a census;
  * no reader thread and no communicate() call shares that ownership — either can
    win the reaper race against the driver — so the real-runner legs redirect the
    runner's stdout/stderr to files inside the private fixture root and the driver
    alone waits, and the file carries no `threading` import at all;
  * no group lookup and no group signal anywhere. The (i) control re-executes THIS
    file over fabricated handles — a FINISHED holder plus a reaped entry carrying
    a recycled foreign pid, beside one real live holder so the walk path is
    exercised — and drives the REAL teardown with os.kill, os.getpgid, os.killpg
    and the children-walk all recorded; the parent asserts the historical numbers
    were never walked and never signalled;
  * every wait carries a bound, and an expired bound is a FAIL row, never a
    silent survivor.
Items 2 and 3 add the triggers the checked-in real-runner case lacked: an APPLIED
door amendment to a FAILED node (the exact revision the runner consumed is named
before the re-fire is read, and the re-fired lane must read LIVE at a fresh #a0,
attempt 1, with no extra launch), and a metrics seed whose two distinct titles
make an empty-database or latest-wins join go red. The door_wait re-drive is
deliberately NOT added here: the earlier closing ruling left that optional case
outside this PR (receipt), because it costs a second real-runner leg and the red
door's retry path already has its own real-runner tests.

Serial, stdlib only. HERMES_HOME and WF_RUNS_ROOT are pinned under tests/
(HERMES_HOME alone is not a sandbox — est-2ek.1.762), so the estate shelf is
never the scratch. The door's route probe is stubbed: no network.
"""
import atexit
import fcntl
import json
import os
import shutil
import signal
import sqlite3
import subprocess
import sys
import tempfile
import time
import uuid
from pathlib import Path

HERE = Path(__file__).resolve().parent
BUILD = HERE.parent
sys.path.insert(0, str(BUILD))
sys.path.insert(0, str(HERE))

_tmp = tempfile.TemporaryDirectory(prefix=".tmp-sy34260-", dir=str(HERE))
HOME = Path(_tmp.name)
os.environ["HERMES_HOME"] = str(HOME / "home")
os.environ["WF_RUNS_ROOT"] = str(HOME / "workflows")
RUNS = Path(os.environ["WF_RUNS_ROOT"])
(RUNS).mkdir(parents=True, exist_ok=True)
(HOME / "home").mkdir(parents=True, exist_ok=True)

import wf_test_isolation as _iso  # noqa: E402
import wfcommon  # noqa: E402
from wfcommon import efp, FP_RULE_VERSION  # noqa: E402

FAILS = []
def check(name, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + name + (f"  [{detail}]" if detail and not cond else ""))
    if not cond:
        FAILS.append(name)

procs = []
def reap(*ps):
    procs.extend(ps)

# ---------------- est-sy342.79 item 1: ONE fixture driver owns every child ----------------
# (See the module docstring for the five rules this block implements.)
FIXTURE_SIGN = uuid.uuid4().hex   # MINTED, never adopted: os.environ does not carry it, so an
WITNESS_SIGN_ENV = ("WF" + "_SY34260_" + "TOKEN")   # exported value can't aim our signals
print(FIXTURE_SIGN, flush=True)                   # the one disclosure channel
CHILD_ENV = {WITNESS_SIGN_ENV: FIXTURE_SIGN}      # merged into every child env below
TEARDOWN_WAIT_S = 5.0
CHILD_EXIT_WAIT_S = 25.0    # bound for OBSERVED children: every fake in this file self-exits at
                            # its own documented lifetime (FAKE_SEAT_HOLD=15 here) plus slack
HOLDER_LIFE_S = 300         # a holder's self-alarm: bounded lifetime even without atexit
HOLDERS: list = []    # the direct fcntl lock holders (live-roots for the child observation)
HOLDER_LOCKS = {}     # holder pid -> lock path (re-acquirable after the reaping)
stubs = []            # (runner Popen, run dir, recorded child pid) — the real helper's rows
_EXPIRED = []         # every bounded wait that ran out, labelled with its seam
_TEARED = False
_NORMAL = False       # set on the happy path just before the explicit teardown

def _ours(pid):
    """Ownership, not liveness: our token must sit in /proc/<pid>/environ. A bare live
    pid proves nothing about whose it is (a recycled pid answers signal 0 too happily),
    and a pid missing from /proc has been reaped — the fact the original code wanted but
    could not tell apart from 'not there'."""
    try:
        raw = Path("/proc", str(pid), "environ").read_bytes()
    except OSError:
        return False
    return (WITNESS_SIGN_ENV + "=" + FIXTURE_SIGN).encode() in raw.split(b"\0")

def _children_of(pid):
    """The kernel's own child list of a LIVE process — read from a root this fixture
    owns and has not reaped, so the pid is current rather than historical."""
    try:
        return sorted({int(x) for p in Path("/proc", str(pid), "task").glob("*/children")
                       for x in p.read_text().split()})
    except (OSError, ValueError):
        return []

def _note_expiry(where):
    """An expired bound is a FAIL row at the seam where it happened — never silent, and
    never hidden behind the summary line. On the forced-unwind replay this row is the
    EXPECTED diagnostic (a SIGSTOPped process cannot honour SIGTERM), which is why it
    names the seam instead of swallowing the bound."""
    _EXPIRED.append(where)
    check("(i) a documented wait expired at " + where + " (reported at its seam, never silent)",
          False, "bounded wait expired at " + where)

def _reap_popen(p_, label):
    """The driver's reap of a process this fixture STARTED. An already-exited handle is
    never signalled: its pid is historical and may already belong to someone else."""
    try:
        if p_.poll() is None:
            p_.terminate()
    except OSError:
        pass
    try:
        p_.wait(timeout=TEARDOWN_WAIT_S)
        return
    except subprocess.TimeoutExpired:
        _note_expiry(label + " terminate wait")
    try:
        p_.kill()
    except OSError:
        pass
    try:
        p_.wait(timeout=TEARDOWN_WAIT_S)
    except subprocess.TimeoutExpired:
        _note_expiry(label + " kill wait")

def wait_runner(proc, label, timeout):
    """The driver's ONLY wait on a real runner: bounded, in this thread, and `poll()` is
    the reap — no reader thread, no communicate(), so nothing else can take the exit
    status behind the driver's back. An expired bound is reported and the leg still
    asserts, so the diagnosis is the failure and not a hang."""
    end = time.time() + timeout
    while time.time() < end:
        if proc.poll() is not None:
            return True
        time.sleep(0.1)
    _note_expiry(label)
    return proc.poll() is not None

def _teardown():
    """atexit, idempotent, no leg state: whatever this fixture started is reaped
    through its own handle, and containment is proved handle-first, observation-
    second — never by a whole-table census. BEFORE any reaping the driver walks
    the kernel's child lists of exactly the handles it still owns and has not
    reaped (a FINISHED handle never participates in process discovery: its pid
    is historical), keeps the candidates that pass this fixture's exec-token
    check while that authority is live, and AFTER the reaping waits under a bound
    for those observed pids to be gone. Registered before the first spawn, so a
    raise anywhere after a registration unwinds through it (the held-head
    cleanup sat at the module tail and leaked)."""
    global _TEARED
    if _TEARED:
        return
    _TEARED = True
    _holder_kids = {}
    _obs = []
    for h_ in list(HOLDERS) + list(procs):
        if h_.poll() is None:                       # owned, unreaped: LIVE discovery root
            kids = _children_of(h_.pid)
            if any(h_ is x for x in HOLDERS):
                _holder_kids[h_.pid] = kids
            _obs += [k for k in kids if _ours(k)]
    _obs = sorted(set(_obs))
    if _obs:
        print("(i) observed live children of owned roots: " + ",".join(map(str, _obs)))
    for p_ in procs:
        _reap_popen(p_, "popen " + str(p_.pid))
    for entry in list(stubs):
        kill_live_runner(entry)
        stubs.remove(entry)
    _surv = []
    _end = time.time() + CHILD_EXIT_WAIT_S
    while time.time() < _end:
        _surv = [pid for pid in _obs if _ours(pid)]
        if not _surv:
            break
        time.sleep(0.05)
    _locks = {}
    _fds = []                                   # kept until exit: the fixture holds the lock back
    for h_ in HOLDERS:                          # every holder is now exited: take the lock back
        try:
            fd = os.open(HOLDER_LOCKS[h_.pid], os.O_RDONLY | os.O_CREAT, 0o666)
        except OSError:
            _locks[h_.pid] = False
            continue
        _fds.append(fd)
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            _locks[h_.pid] = True
        except OSError:
            _locks[h_.pid] = False
    shutil.rmtree(HOME, ignore_errors=True)
    check("(i) cleanup leaves no fixture process standing: every registered handle exited "
          "through its OWN handle (poll() proves it), each holder's ORIGINAL lock is immediately "
          "acquirable again after the reaping, every child OBSERVED under a still-owned live root "
          "(exec-token-validated while that authority was live) is gone inside the bound, and no "
          "finished handle was walked or signalled. Holders are direct childless fcntl children — "
          "the `flock <lock> sleep 120` wrapper this replaces forks a token-less sleeper that no "
          "census could even name, and it held a lock whose run dir had already been deleted — "
          "with their private lifetime bounded by a stdin pipe to this parent and a self-alarm, "
          "so a fixture that dies before atexit still leaves nothing behind",
          bool(HOLDERS) and all(h_.poll() is not None for h_ in HOLDERS)
          and all(_locks.values()) and not _surv
          and all(kids == [] for kids in _holder_kids.values()),
          "survivors=" + str(sorted(_surv)) + " holder_kids=" + str(_holder_kids)
          + " locks=" + str(_locks) + " holders=" + str(len(HOLDERS)))
    print("\n(i) expired bounded waits: " + (", ".join(_EXPIRED) if _EXPIRED else "none"))
    print(f"\n{'ALL PASS' if not FAILS else 'FAILED: ' + ', '.join(FAILS)}  ({len(FAILS)} fail)"
          + ("" if _NORMAL else "   (fixture unwound on an exception — the traceback above stands)"))
    sys.stdout.flush()
    sys.stderr.flush()
    # Proven on this CPython (see the PR receipt): for an uncaught exception the interpreter
    # prints the traceback FIRST and only then runs atexit handlers, so an os._exit here keeps
    # the original error visible while forcing a non-zero code — a green FAILS list must not
    # hide a raise, and `raise SystemExit` inside an atexit handler only prints
    # "Exception ignored" noise instead of setting the code.
    os._exit(0 if (_NORMAL and not FAILS) else 1)

atexit.register(_teardown)
# ---------------------------------------------------------------------------------------------

def live_stub(*tokens):
    """A live, non-zombie process whose argv carries each token as its own word."""
    p = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(120)", *tokens],
                         env=dict(os.environ, **CHILD_ENV))
    reap(p)
    for _ in range(200):
        try:
            cmd = Path(f"/proc/{p.pid}/cmdline").read_bytes().decode(errors="replace").replace("\0", " ")
            if all(t in cmd.split() for t in tokens):
                return p
        except OSError:
            pass
        time.sleep(0.02)
    raise RuntimeError("stub argv never became visible")

def dead_pid():
    p = subprocess.Popen(["true"]); p.wait()
    assert not Path(f"/proc/{p.pid}").exists()
    return p.pid    # reaped: absent from /proc, exactly like a pid in another namespace

SKEY = "wf:t-sy34260:carry:1a2b3c4d.9e26b6"    # a FRESH session key: no #a in it
REFIRE = SKEY + "#a0"                          # the title the re-drive was actually launched with
NODE = {"id": "carry", "type": "agent", "goal": "work", "after": []}
BYID = {"carry": NODE}
FP = {"efp": efp(BYID, NODE), "fp_rule_version": FP_RULE_VERSION}

def rec(**kw):
    return {"status": "running", "started": "2026-12-07T00:00:00+00:00",
            "log_path": "logs/carry.a2.log", **FP, **kw}

def argv(title):
    return ["hermes", "chat", "--query-file", "logs/carry.a2.prompt.md", "--oneshot",
            "-Q", "--source", "workflow", "--continue", title, "--create-if-missing"]

# ---------------- (a) THE RED ROW: record attempt 2, launched #a0, live child carries #a0 ----------------
p = live_stub(REFIRE)
ident = wfcommon._spawn_rec_identity(rec(pid=p.pid, skey=SKEY, attempt=2, spawn_cmd=argv(REFIRE)))
check("(a) a re-fired record verifies against the title it was LAUNCHED with",
      isinstance(ident, dict) and ident.get("skey") == REFIRE and ident.get("pid") == p.pid,
      json.dumps(ident))
check("(a) the adoption law (_verify_spawn_rec) reads that same identity",
      (wfcommon._verify_spawn_rec(NODE, BYID,
                                  rec(pid=p.pid, skey=SKEY, attempt=2, spawn_cmd=argv(REFIRE)))
       or {}).get("skey") == REFIRE, "")
# ---------------- (b) green both sides: the first spawn needs no argv to agree ----------------
p = live_stub(REFIRE)
check("(b) first spawn (attempt 0): the counters coincide and the identity verifies",
      (wfcommon._spawn_rec_identity(rec(pid=p.pid, skey=SKEY, attempt=0, spawn_cmd=argv(REFIRE)))
       or {}).get("skey") == REFIRE, "")

# ---------------- (c) green both sides: no usable spawn_cmd -> the fallback rebuild ----------------
p = live_stub(SKEY + "#a2")
check("(c) an older run dir (no spawn_cmd at all) still verifies through the rebuild",
      (wfcommon._spawn_rec_identity({"status": "running", "pid": p.pid, "skey": SKEY,
                                     "attempt": 2, "started": "2026-12-07T00:00:00+00:00"})
       or {}).get("skey") == SKEY + "#a2", "")
SKEY_T = "wf:t-sy34260:legacy:00112233.aabbcc#a1"    # the pre-2.4 shape: the stored key IS the title
p = live_stub(SKEY_T)
_legacy = wfcommon._spawn_rec_identity(rec(pid=p.pid, skey=SKEY_T, attempt=7, spawn_cmd=["hermes", "chat"]))
check("(c) a record whose skey already carries #a verifies on the stored key "
      "(and a spawn_cmd with no --continue invents no title)",
      (_legacy or {}).get("skey") == SKEY_T, json.dumps(_legacy))
p = live_stub(SKEY + "#a2")
check("(c) an unparseable string spawn_cmd falls back instead of raising",
      (wfcommon._spawn_rec_identity(rec(pid=p.pid, skey=SKEY, attempt=2,
                                        spawn_cmd="--broken \"quote")) or {}).get("skey")
      == SKEY + "#a2", "")

# ---------------- (d) the guard keeps its teeth ----------------
p = live_stub(SKEY + "#a9")
check("(d) spawn_cmd names #a0, the live process carries #a9: NO identity (the PID-reuse guard is intact)",
      wfcommon._spawn_rec_identity(rec(pid=p.pid, skey=SKEY, attempt=2, spawn_cmd=argv(REFIRE))) is None)
p = live_stub("unrelated")
check("(d) a live process that carries no title token at all: NO identity",
      wfcommon._spawn_rec_identity(rec(pid=p.pid, skey=SKEY, attempt=2, spawn_cmd=argv(REFIRE))) is None)
p = live_stub(REFIRE)
check("(d) a live process carrying #a0 does NOT rescue a record that says #a2 "
      "(identity comes from the record; the argv only refutes it)",
      wfcommon._spawn_rec_identity(rec(pid=p.pid, skey=SKEY, attempt=2,
                                       spawn_cmd=argv(SKEY + "#a2"))) is None)

# ---------------- (f) the string argv form is the same law ----------------
p = live_stub(REFIRE)
check("(f) a string-form spawn_cmd yields the launched title too (shell split, not str.split)",
      (wfcommon._spawn_rec_identity(rec(pid=p.pid, skey=SKEY, attempt=2,
                                        spawn_cmd=" ".join(argv(REFIRE))))
       or {}).get("skey") == REFIRE, "")
p = live_stub("/logs/carry.a2.prompt.md", SKEY + "#a2")
check("(f) a quoted prompt path inside a string argv is one token, never mistaken for the title",
      (wfcommon._spawn_rec_identity(rec(pid=p.pid, skey=SKEY, attempt=2,
                                        spawn_cmd="hermes chat --query-file '/logs/carry.a2.prompt.md'"))
       or {}).get("skey") == SKEY + "#a2", "")

# ---------------- (g2) the ADOPT seam: a fresh runner re-launched what it should adopt ----------------
rG = RUNS / "t-sy34260-adopt"
(rG / "nodes").mkdir(parents=True)
(rG / "graph.json").write_text(json.dumps({"name": rG.name, "nodes": [NODE]}))
(rG / "run.json").write_text(json.dumps({"name": rG.name, "hermes_bin": "true"}))
p = live_stub(REFIRE)
(rG / "nodes" / "carry.json").write_text(json.dumps(rec(pid=p.pid, skey=SKEY, attempt=2,
                                                        spawn_cmd=argv(REFIRE))))
check("(g2) a FRESH runner ADOPTS the re-fired live child instead of re-launching it "
      "(wf.py's fan-out ADOPT-NOT-RESPAWN seam reads exactly this return)",
      (wfcommon.active_child(rG, NODE, BYID) or {}).get("skey") == REFIRE, "")

# ---------------- (h) the foreign-namespace DISPLAY path carries the launched title ----------------
def lock_holder(run_dir):
    """est-sy342.79 item 1: the cross-namespace twin needs a live pid holding the run's
    flock — but NOT behind a `flock <lock> sleep 120` wrapper: this seat's flock(1) FORKS
    (red proof in the PR receipt: the child pid is in
    /proc/<flock-pid>/task/<flock-pid>/children, and it was still holding the lock after
    the wrapper was terminated and the run dir deleted). The fixture holds with a direct
    fcntl.flock in ONE child it owns, so terminate is sufficient and the holder is
    childless by construction. Its private lifetime is bounded twice: it blocks on a
    stdin pipe whose write end dies with this fixture (EOF = exit, even under SIGKILL,
    where atexit never runs) and it self-alarms at HOLDER_LIFE_S. The Popen is registered
    — in HOLDERS, in procs, with its lock path — BEFORE the ready gate is waited on, and
    stopped only through that handle. The ready file turns the old blind 0.4 s handoff
    sleep into a bounded wait."""
    ready = run_dir / "lockholder.ready"
    src = ("import fcntl, os, pathlib, signal, sys\n"
           "fd = os.open(sys.argv[1], os.O_RDONLY)\n"
           "fcntl.flock(fd, fcntl.LOCK_EX)\n"
           "pathlib.Path(sys.argv[2]).write_text(str(os.getpid()))\n"
           "signal.alarm(int(sys.argv[3]))\n"
           "os.read(0, 1)\n")
    p = subprocess.Popen([sys.executable, "-c", src,
                          str(run_dir / "runner.lock"), str(ready), str(HOLDER_LIFE_S)],
                         env=dict(os.environ, **CHILD_ENV),
                         stdin=subprocess.PIPE,
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    HOLDERS.append(p)
    HOLDER_LOCKS[p.pid] = str(run_dir / "runner.lock")
    reap(p)
    deadline = time.time() + 10.0
    while not ready.exists():
        if time.time() > deadline or p.poll() is not None:
            raise RuntimeError("lock holder never took the flock (rc=%r)" % p.poll())
        time.sleep(0.02)
    return p

def foreign_dir(rid, pid, recrow, ledger=True, holder=True):
    r = RUNS / rid
    (r / "nodes").mkdir(parents=True)
    (r / "graph.json").write_text(json.dumps({"name": rid, "nodes": [NODE]}))
    (r / "run.json").write_text(json.dumps({"name": rid, "hermes_bin": "true"}))
    (r / "nodes" / "carry.json").write_text(json.dumps(recrow))
    if ledger:
        def row(role, rpid=0, skey=None):
            return {"ts": "2026-12-07T00:00:00+00:00", "pid": rpid, "role": role,
                    "node": None if role == "runner" else "carry", "index": None,
                    "skey": skey, "purpose": "workflow-runner" if role == "runner" else "workflow-child"}
        (r / "spawn-ledger.jsonl").write_text("".join(json.dumps(x) + "\n" for x in
                                                      [row("runner", 1), row("child", pid, SKEY)]))
    (r / "runner.lock").write_text("")
    if holder:   # the runner's flock, held from "another container"
        lock_holder(r)     # est-sy342.79 item 1: one OWNED childless holder, ready-gated
    return r

# ---- est-sy342.79 item 1: the (i) control drives the REAL teardown (see the module
# docstring). When WF_SY34260_CTL_TRACE is set this process is the CONTROL: it ran the
# legs above normally, then fabricates handles —
#   * a FINISHED holder at pid 9999999 (poll() returned 0): its pid is history, and the
#     real teardown must never walk it nor signal it;
#   * an already-REAPED procs entry at the pid of a live FOREIGN process (our parent):
#     the number is real and live, and it too must never be walked nor signalled;
#   * a LIVE entry at our own pid: the owned terminate must land on the registered
#     handle;
#   * one REAL direct fcntl holder, so the walk path runs against a real process too.
# os.kill, os.getpgid, os.killpg and the children-walk are recorded to the trace file
# (a signal is delivered only to a registered handle); the parent-side leg of the test
# asserts exactly what the driver touched and what it never touched.
class _FakePopen:
    """Stand-in for a Popen: poll() reports the recorded state; terminate/kill record."""
    def __init__(self, pid, rc=None):
        self.pid, self.returncode = pid, rc
        self.calls = []
    def poll(self):
        return self.returncode
    def wait(self, timeout=None):
        return self.returncode
    def terminate(self):
        self.calls.append("terminate")
    def kill(self):
        self.calls.append("kill")

_CTL_TRACE = os.environ.get("WF_SY34260_CTL_TRACE")
if _CTL_TRACE:
    _tr_f = open(_CTL_TRACE, "a", encoding="utf-8")
    def _ctl_write(line):
        _tr_f.write(line + "\n"); _tr_f.flush()
    _real_kill, _real_getpgid, _real_killpg = os.kill, os.getpgid, os.killpg
    _real_children = _children_of
    def _spy_children(pid):
        _ctl_write("children %d" % pid)
        return _real_children(pid)
    def _spy_kill(pid, sig):
        _ctl_write("kill %d %d" % (pid, sig))
        if pid in _registry:
            _real_kill(pid, sig)              # a registered handle: the driver's own ladder
    _cd = RUNS / "t-sy34260-ctl"
    _cd.mkdir(parents=True)
    (_cd / "runner.lock").write_text("")
    _live_holder = lock_holder(_cd)
    _registry = {_live_holder.pid} | {p_.pid for p_ in procs}
    os.kill = _spy_kill
    os.getpgid = lambda t: _ctl_write("getpgid %d" % t) or 0
    os.killpg = lambda g, s: _ctl_write("killpg %d %d" % (g, s))
    _children_of = _spy_children
    for p_ in sorted(_registry):
        _ctl_write("reg %d" % p_)
    _ctl_write("holder %d" % _live_holder.pid)
    HOLDERS.append(_FakePopen(9999999, 0))                    # FINISHED holder
    HOLDER_LOCKS[9999999] = str(HOME / "ctl-finished.lock")   # a lock that was never held
    procs.append(_FakePopen(os.getppid(), 0))                 # REAPED entry, recycled foreign pid
    procs.append(_FakePopen(os.getpid()))                     # live entry: the owned terminate
    _NORMAL = True
    _teardown()          # the REAL driver; its os._exit decides the control's exit code

pidH = dead_pid()
# est-sy342.79 item 3 note: the run dir name IS the run id the metrics LIKE guards on
# ('wf:<run_id>:%'), and the record's SKEY carries run slot `t-sy34260` — the fixture
# directory must be named for that slot or a faithful fold correctly sees nothing.
rH = foreign_dir("t-sy34260", pidH, rec(pid=pidH, skey=SKEY, attempt=2, spawn_cmd=argv(REFIRE)))
# ---- est-sy342.79 item 3: seed the metrics DB BEFORE the join runs ----
# The old (h) row (`live == 1` on an empty database) passed whichever title joined: it
# proved liveness, not identity. Two rows, distinct activity, and the #a0 row — the title
# the child was LAUNCHED with — carries the LOWER value, so only a title-exact join reads
# 200. A latest-wins read returns the #a9 row's 300; the reversed claim (rebuild the title
# from the record's attempt -> '#a2') has no row and reads None; an empty DB passed every
# world. The create is the SAME 15-column shape tests/fake_hermes.py uses (its
# retry_progress seed does a columnless `insert or replace into sessions values (?,?,...)`
# — a wider table would crash that leg); without expiry_finalized the fold reads
# never-expired, as _sessions_ro_conn's pragma tail promises.
_c = sqlite3.connect(str(HOME / "home" / "state.db"))
_c.execute("create table if not exists sessions (id text primary key, title text, model text,"
           " billing_provider text, input_tokens int, output_tokens int, cache_read_tokens int,"
           " reasoning_tokens int, api_call_count int, tool_call_count int, estimated_cost_usd real,"
           " last_activity_at real, last_activity_description text, ended_at real, started_at real)")
for _t, _act in ((SKEY + "#a0", 200), (SKEY + "#a9", 300)):
    _c.execute("insert into sessions values (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
               ("s-" + _t, _t, "fake", "fake", 0, 0, 0, 0, 3, 2, 0.0,
                _act, "seed sy34260", _act, _act - 100))
_c.commit()
_c.close()
disp = wfcommon.jload(rH / "nodes" / "carry.json")
check("(h) the cross-namespace display row carries the LAUNCHED title and stays verified:false",
      (wfcommon._foreign_ns_spawn(rH, NODE, BYID, disp) or {}).get("skey") == REFIRE, "")
stH = wfcommon.run_state(rH)
nH = stH["nodes"]["carry"]
check("(h) run_state publishes that title through active_spawn, with the stored key beside it",
      nH.get("status") == "running"
      and (nH.get("active_spawn") or {}).get("skey") == REFIRE
      and (nH.get("active_spawn") or {}).get("ledger_skey") == SKEY
      and (nH.get("active_spawn") or {}).get("verified") is False, json.dumps(nH))
_cmH = wfcommon.child_metrics(rH.name, str(HOME / "home"))
_hbH = wfcommon.current_attempt(_cmH, nH["active_spawns"])
check("(h) the attempt-metrics join names the title the child was LAUNCHED with: the '#a0' row's own "
      "activity 200 — not the higher suffix's newer row (300), and not nothing (the old empty-DB "
      "`live == 1` passed whichever title joined)",
      _hbH.get("live") == 1 and _hbH.get("last_activity") == 200,
      json.dumps({"hb": _hbH, "fold_keys": sorted(_cmH.get(SKEY, {}).get("sessions", {}))}))
check("(h) and the join key is the launch record's own title, never a title rebuilt from the attempt "
      "counter (that record says attempt 2, the child was launched at #a0): the rebuilt '#a2' has no "
      "row, so the leg above would read None",
      wfcommon._launched_title(rec(pid=pidH, skey=SKEY, attempt=2, spawn_cmd=argv(REFIRE))) == REFIRE
      and REFIRE in _cmH.get(SKEY, {}).get("sessions", {}),
      json.dumps(sorted(_cmH.get(SKEY, {}).get("sessions", {}))))
pidI = dead_pid()
rI = foreign_dir("t-sy34260-fns-none", pidI, rec(pid=pidI, skey=SKEY, attempt=2,
                                                 spawn_cmd=argv(SKEY + "#a7")), ledger=False)
check("(h) the display path still refuses to fabricate: no ledger, no relaxation",
      wfcommon.run_state(rI)["nodes"]["carry"]["status"] == "pending", "")

# ================= (e) through the door: preview, status, steer =================
# The sy34238 stub-runner shape: guard argv `wf.py run <id>`, self-stamped wf.pid,
# WF_RUNS_ROOT-pinned env, and a seat child the law can NAME — parented to the
# runner itself, so every KEEP proof is present except the title.
_STUB_SRC = '''\
import os, signal, subprocess, sys, time
from pathlib import Path
run_dir = Path(sys.argv[0]).resolve().parent / sys.argv[2]
(run_dir / "wf.pid").write_text(str(os.getpid()))
tok = os.environ["WF_TEST_SKEY"]
_child = subprocess.Popen([sys.executable, "-c", "import os; os.read(0, 1)", tok],
                          stdin=subprocess.PIPE)
(run_dir / "test_child_pid").write_text(str(_child.pid))
def _done(*_):
    try: _child.kill()
    except Exception: pass
    os._exit(0)
signal.signal(signal.SIGTERM, _done)
signal.signal(signal.SIGINT, _done)
while _child.poll() is None:
    time.sleep(0.2)
os._exit(1)
'''
def spawn_live_runner(r, token):
    shim = r.parent / "wf.py"
    shim.write_text(_STUB_SRC)
    proc = subprocess.Popen([sys.executable, str(shim), "run", r.name],
                            env=dict(os.environ, WF_TEST_SKEY=token, **CHILD_ENV))
    reap(proc)              # est-sy342.79 item 1: OWNED before the readiness wait — a stub
                            # runner that never stamps ready still has a live handler loop
                            # and a real child, and the atexit cleanup must reach both
    for _ in range(200):
        cp = r / "test_child_pid"
        if cp.exists():
            stubs.append((proc, r, int(cp.read_text())))
            return int(cp.read_text())
        time.sleep(0.05)
    raise RuntimeError("stub runner never stamped")

def kill_live_runner(entry):
    """The real helper, now bounded and anchored (est-sy342.79 item 1). The runner
    dies through its OWN Popen; the stub's seat child dies BY CONSTRUCTION — its
    stdin pipe EOFs the moment the stub exits under any death (handler, normal, or
    SIGKILL), and the stub's own TERM handler kills it first on the normal path —
    so there is no reaper race to lose and no signal for anyone to send. The child
    pid this test RECORDED is never signalled (a number in a file is not a handle):
    it is only CONFIRMED gone through the exec-token check, under a bound. The
    original signalled the recorded number on sight and then walked /proc for it
    with no bound and no report."""
    proc, _r, pid = entry
    _reap_popen(proc, "stub runner " + str(proc.pid))
    _end = time.time() + TEARDOWN_WAIT_S
    while time.time() < _end and _ours(pid):
        time.sleep(0.05)
    if _ours(pid):
        _note_expiry("recorded child " + str(pid) + " still answers to our token")

def agent(nid, after=()):
    return {"id": nid, "type": "agent", "after": list(after), "timeout": 30,
            "goal": "say hi", "model": "seat-model", "provider": "p1"}

nodesE = [agent("a"), agent("b"), agent("c", after=["b"])]
rE = RUNS / "t-sy34260-door"
(rE / "nodes").mkdir(parents=True)
(rE / "graph.json").write_text(json.dumps({"name": rE.name, "nodes": nodesE}))
(rE / "run.json").write_text(json.dumps({"name": rE.name, "hermes_bin": "true"}))
(rE / "runner.lock").write_text("")
byidE = {n["id"]: n for n in nodesE}
(rE / "nodes" / "a.json").write_text(json.dumps({"status": "done", "output": {"ok": True}, **FP}))
childE = spawn_live_runner(rE, REFIRE)
(rE / "nodes" / "b.json").write_text(json.dumps(rec(
    pid=childE, skey=SKEY, attempt=2, spawn_cmd=argv(REFIRE),
    efp=efp(byidE, byidE["b"]))))

pv = wfcommon.amend_preview(rE, [dict(n) for n in nodesE] + [agent("x", after=["a"])])
check("(e) a pure append does NOT reset a re-fired live lane: it is named KEPT, not reset",
      pv["will_keep_running"] == ["b"] and pv["will_reset_running"] == []
      and pv.get("runner_live") is True, json.dumps(pv))

door = __import__("__init__")
_iso.install(door)
door._CTX = type("Ctx", (), {"get_config": lambda self, k, d=None:
    {"worker": "seat-model", "manager": "seat-model", "frontier": "seat-model"}
    if k == "models" else d})()
door._ping_route_once = lambda p, m: {"liveness": "unknown"}     # no network in the tests
respawns = []
door._respawn_runner = lambda r: respawns.append(Path(r).name)

node_b = (door.act_status({"run_id": rE.name}).get("nodes") or {}).get("b") or {}
check("(e) status shows the node RUNNING, not pending, and names the launched title",
      node_b.get("status") == "running"
      and (node_b.get("active_spawn") or {}).get("skey") == REFIRE
      and (node_b.get("active_spawn") or {}).get("ledger_skey") == SKEY, json.dumps(node_b))
check("(e) no ghost title anywhere in the row: the rebuilt '#a2' never surfaces",
      SKEY + "#a2" not in json.dumps(node_b), json.dumps(node_b))

outT = door.act_steer({"run_id": rE.name, "node": "b", "text": "steer the re-fired lane"})
check("(e) a steer to the node is answered as a steer to a RUNNING child",
      outT.get("ok") is True and "running child will pull it" in (outT.get("delivery") or ""),
      json.dumps(outT))
check("(e) the line rode the ordinary inbox seam",
      (rE / "inbox.jsonl").exists()
      and json.loads((rE / "inbox.jsonl").read_text().splitlines()[-1]).get("node") == "b", "")

for entry in list(stubs):
    kill_live_runner(entry)
    stubs.remove(entry)

# ================= (g1) a REAL re-fire: the incident's bytes, then a hot reload =================
FAKE = BUILD / "tests" / "fake"
def log_lines(path):
    try:
        return [l for l in Path(path).read_text().splitlines() if l.strip()]
    except OSError:
        return []

def wait_for(pred, timeout=60.0):
    end = time.time() + timeout
    while time.time() < end:
        if pred():
            return True
        time.sleep(0.05)
    return False

def spawn_titles(argv_log, node):
    """The session title of every launch of `node`, in launch order, read from the
    child's OWN argv (--continue's operand) — the witness of what was launched."""
    out = []
    for line in log_lines(argv_log):
        toks = line.split()
        if f"logs/{node}.a" not in line or "--continue" not in toks:
            continue
        out.append(toks[toks.index("--continue") + 1])
    return out

rG1 = RUNS / "t-sy34260-relaunch"
shutil.rmtree(rG1, ignore_errors=True)
(RUNS / f"fake-{rG1.name}.log").unlink(missing_ok=True)
(RUNS / f"argv-{rG1.name}.log").unlink(missing_ok=True)
(rG1 / "nodes").mkdir(parents=True)
(rG1 / "gates").mkdir()
G1 = {"name": rG1.name, "nodes": [{"id": "a", "type": "agent", "timeout": 60, "after": [],
                                    "goal": "RESUME QSLEEP 5 GOAL-A sy34260"}]}
(rG1 / "graph.json").write_text(json.dumps(G1))
(rG1 / "run.json").write_text(json.dumps({"hermes_bin": str(FAKE), "concurrency": 2,
                                          "node_timeout": 60}))
envG = dict(os.environ, HERMES_HOME=str(HOME / "home"), WF_RUNS_ROOT=str(RUNS),
            **CHILD_ENV,
            FAKE_MODE="retry_progress", FAKE_ATTEMPT_DIR=str(HOME / "att-g1"),
            FAKE_LOG=str(RUNS / f"fake-{rG1.name}.log"),
            FAKE_ARGV_LOG=str(RUNS / f"argv-{rG1.name}.log"))
# est-sy342.79 item 1: the driver owns this runner outright. Its stdout/stderr go to a
# NAMED FILE inside the private fixture root — not a PIPE that a reader thread drains,
# because `communicate()` in that thread is a second waiter that can take the exit status
# behind the driver's back, and this leg has raise paths between start and join. The
# driver alone polls and waits; the file is read after that bounded wait.
with open(HOME / f"runner-{rG1.name}.out", "w", encoding="utf-8") as _fhG:
    pG = subprocess.Popen([sys.executable, str(BUILD / "wf.py"), "run", rG1.name],
                          env=envG, stdout=_fhG, stderr=subprocess.STDOUT,
                          text=True, start_new_session=True)
reap(pG)                                    # owned before the first wait

def outG():
    try:
        return (HOME / f"runner-{rG1.name}.out").read_text(encoding="utf-8", errors="replace").strip()
    except OSError:
        return ""

NODE_A = G1["nodes"][0]
recA0 = wait_for(lambda: (wfcommon.jload(rG1 / "nodes" / "a.json") or {}).get("skey")) and \
      (wfcommon.jload(rG1 / "nodes" / "a.json") or {})
titles = lambda: spawn_titles(envG["FAKE_ARGV_LOG"], "a")
refired = wait_for(lambda: len(titles()) == 2, timeout=90)
snap = (wfcommon.jload(rG1 / "nodes" / "a.json") or {})
check("(g1) setup: the transport death with tool progress produced the incident's record — "
      "the SECOND cumulative spawn (record attempt 1) while its argv carries a FRESH skey at #a0",
      refired and snap.get("attempt") == 1 and isinstance(snap.get("skey"), str)
      and snap.get("skey") != (recA0.get("skey") if isinstance(recA0, dict) else None)
      and titles()[1] == snap["skey"] + "#a0"
      and (snap.get("spawn_cmd") or [])[snap["spawn_cmd"].index("--continue") + 1]
          == snap["skey"] + "#a0",
      json.dumps({"titles": titles(), "attempt": snap.get("attempt"),
                  "skey": snap.get("skey"), "first_skey": recA0.get("skey")
                  if isinstance(recA0, dict) else None}))
stG = wfcommon.run_state(rG1)
nA = stG["nodes"]["a"]
check("(g1a) a reader of that live run directory sees the re-fired lane RUNNING, "
      "with the title the child actually carries",
      stG.get("runner_live") is True and nA.get("status") == "running"
      and (nA.get("active_spawn") or {}).get("skey") == snap["skey"] + "#a0"
      and (nA.get("active_spawn") or {}).get("ledger_skey") == snap["skey"], json.dumps(nA))

# Pure-append amend, consumed by the LIVE runner at the next scheduler pass head.
G2 = {"name": rG1.name, "nodes": G1["nodes"] + [{"id": "x", "type": "agent", "timeout": 60,
                                                 "after": [], "goal": "GOAL-X sy34260"}]}
tmpG = rG1 / "graph.json.tmp"
tmpG.write_text(json.dumps(G2))
os.replace(tmpG, rG1 / "graph.json")
(rG1 / "restart.request").write_text("1")
evG = lambda: [json.loads(l) for l in (rG1 / "events.jsonl").read_text().splitlines() if l.strip()] \
    if (rG1 / "events.jsonl").exists() else []
reloaded = wait_for(lambda: any(e.get("event") == "graph.reloaded" for e in evG()), timeout=40)
check("(g1b) the live runner consumed the hot reload (graph.reloaded)", reloaded, str(evG()[-3:]))
rec_mid = wfcommon.jload(rG1 / "nodes" / "a.json") or {}
check("(g1b) the reload was consumed WHILE the re-fired child was live (record still uncommitted)",
      rec_mid.get("status") == "running", json.dumps({k: rec_mid.get(k) for k in
                                                      ("status", "attempt", "error_class")}))
check("(g1b) and the live runner did NOT re-launch the lane: still exactly two launches "
      "(the transport death, then the one re-drive) — the `_live_ids` ledger, not the title "
      "law, is the scheduler's anti-relaunch rule",
      len(titles()) == 2, str(titles()))
check("(g1) the run ended inside the driver's bounded wait — no reader thread, no second waiter, "
      "and the outcome is the driver's own poll() rather than a thread's report",
      wait_runner(pG, "(g1) runner wait", 180), "rc=" + str(pG.returncode))
recA1 = wfcommon.jload(rG1 / "nodes" / "a.json") or {}
check("(g1b) the lane rode the reload through and committed its answer on the ONE adopted "
      "spawn (winner record banks cumulative spawn 2; no third launch, no second writer)",
      recA1.get("status") == "done" and recA1.get("spawn") == 1 and len(titles()) == 2,
      json.dumps({k: recA1.get(k) for k in ("status", "spawn", "error_class")}) + " " + str(titles()))
check("(g1b) the appended node ran on the reloaded graph and the run closed clean",
      any(e.get("event") == "node.finished" and e.get("node") == "x" for e in evG())
      and (wfcommon.jload(rG1 / "nodes" / "x.json") or {}).get("status") == "done"
      and len(spawn_titles(envG["FAKE_ARGV_LOG"], "x")) == 1
      and "WORKFLOW_DONE" in outG(),
      json.dumps({"out": outG()[:120], "x": (wfcommon.jload(rG1 / "nodes" / "x.json") or {}).get("status"),
                  "x_titles": spawn_titles(envG["FAKE_ARGV_LOG"], "x")}))

# ========== (g3) THE SECOND TRIGGER: an APPLIED AMEND to a FAILED node (item 2) ==========
# The checked-in real-runner case above reaches the re-fire through a TRANSPORT re-drive
# only. This adds the ruling's other trigger on the same single real-runner leg: node `a`
# first launches through a prompt-token wrapper that dies rc=1 with prose only (the
# `unknown` verdict — no auto re-drive), while node `hold` keeps both the run and the
# runner alive. The amended graph (a pure append PLUS a goal patch on `a`) is APPLIED with
# act_amend through the door — the operator's path, not a hand-replaced graph.json with a
# hand-written restart marker, which is what the held head did and why it proved the
# runner's consume path but not the door's apply path. The consumed reload (graph.reloaded
# naming THIS reply's revision) is asserted BEFORE the re-fire is read; the re-drive then
# re-fires `a` at #a0 on a fresh skey (that node's cumulative spawn 2, record `attempt: 1`)
# and the lane must read LIVE, not PENDING, with no extra runner launch. The door_wait
# retry trigger stays out of this PR by the earlier closing ruling (item 4).
rG3 = RUNS / "t-sy34260-amend-refire"
shutil.rmtree(rG3, ignore_errors=True)
(RUNS / f"fake-{rG3.name}.log").unlink(missing_ok=True)
(RUNS / f"argv-{rG3.name}.log").unlink(missing_ok=True)
(rG3 / "nodes").mkdir(parents=True)
(rG3 / "gates").mkdir()
BIN3 = HOME / "g3-bin"
# The wrapper matches node `a`'s FIRST spawn by its prompt-file token (`a.a0.prompt.md`;
# fan-out launches children concurrently, so a launch counter would kill whichever child
# wins the race). The re-fire after the amend gets `a.a1.prompt.md` and `hold` never
# carries the token: only the first launch dies.
BIN3.write_text("#!/bin/sh\ncase \"$*\" in\n"
                "  *a.a0.prompt.md*) echo 'G3 first launch: no machine-readable answer'; exit 1;;\nesac\n"
                "exec '" + str(FAKE) + "' \"$@\"\n")
BIN3.chmod(0o755)
G3A = {"id": "a", "type": "agent", "timeout": 60, "after": [], "goal": "GOAL-A3 sy34260"}
G3 = {"name": rG3.name, "nodes": [G3A, {"id": "hold", "type": "agent", "timeout": 60,
                                        "after": [], "goal": "GOAL-HOLD sy34260"}]}
(rG3 / "graph.json").write_text(json.dumps(G3))
(rG3 / "run.json").write_text(json.dumps({"hermes_bin": str(BIN3), "concurrency": 3,
                                          "node_timeout": 60}))
envG3 = dict(os.environ, HERMES_HOME=str(HOME / "home"), WF_RUNS_ROOT=str(RUNS),
             **CHILD_ENV,
             FAKE_MODE="seat_timing", FAKE_SEAT_HOLD="15",
             FAKE_API_CALLS="3",      # the fake registers its --continue row (the metrics
                                      # join below reads the child's OWN row, not a seed)
             FAKE_ATTEMPT_DIR=str(HOME / "att-g3"),
             FAKE_LOG=str(RUNS / f"fake-{rG3.name}.log"),
             FAKE_ARGV_LOG=str(RUNS / f"argv-{rG3.name}.log"))
with open(HOME / f"runner-{rG3.name}.out", "w", encoding="utf-8") as _fh3:
    pG3 = subprocess.Popen([sys.executable, str(BUILD / "wf.py"), "run", rG3.name],
                           env=envG3, stdout=_fh3, stderr=subprocess.STDOUT,
                           text=True, start_new_session=True)
reap(pG3)                                   # owned before the first wait

def outG3():
    try:
        return (HOME / f"runner-{rG3.name}.out").read_text(encoding="utf-8", errors="replace").strip()
    except OSError:
        return ""

led3 = lambda: [json.loads(l) for l in (rG3 / "spawn-ledger.jsonl").read_text().splitlines()
                if l.strip()] if (rG3 / "spawn-ledger.jsonl").exists() else []
_got3 = wait_for(lambda: (wfcommon.jload(rG3 / "nodes" / "a.json") or {}).get("status") == "failed",
                 timeout=60)
recA3_1 = (wfcommon.jload(rG3 / "nodes" / "a.json") or {}) if _got3 else {}
time.sleep(3.0)   # grace for any in-runner auto re-drive of the failed node
a_children_1 = [r for r in led3() if r.get("role") == "child" and r.get("node") == "a"]
check("(g3) setup: the prompt-token wrapper death settled `failed` under the `unknown` class with NO "
      "auto re-drive (exactly one child row for `a` before any amend) — the re-drive below is the "
      "amend's, not the runner's",
      recA3_1 and recA3_1.get("error_class") == "unknown" and len(a_children_1) == 1,
      json.dumps({k: recA3_1.get(k) for k in ("status", "error_class")}) + " rows=" + str(len(a_children_1)))
G3B = {"name": rG3.name,
       "nodes": [dict(G3A, goal="GOAL-A3-AMENDED sy34260"), G3["nodes"][1],
                 {"id": "x", "type": "agent", "timeout": 60, "after": [], "goal": "GOAL-X3 sy34260"}]}
am3 = door.act_amend({"run_id": rG3.name, "graph": G3B})
check("(g3) the amended graph is APPLIED through the production action: act_amend through the door",
      "error" not in am3, json.dumps(am3)[:300])
_rev3 = am3.get("graph_revision")
evG3 = lambda: [json.loads(l) for l in (rG3 / "events.jsonl").read_text().splitlines() if l.strip()] \
    if (rG3 / "events.jsonl").exists() else []
# The runner echoes the consumed marker's own content into graph.reloaded as `amend`:
# matching THIS reply's revision proves the reload the runner consumed is the reload this
# action applied — asserted BEFORE the re-fire is read. A hand-written marker names "1".
reloaded3 = wait_for(lambda: any(e.get("event") == "graph.reloaded" and e.get("amend") == _rev3
                                 for e in evG3()), timeout=40)
check("(g3) the runner CONSUMED that applied amendment before the re-fire is read: graph.reloaded "
      "names this reply's revision " + str(_rev3), reloaded3, str(evG3()[-3:]))
titles3 = lambda: spawn_titles(envG3["FAKE_ARGV_LOG"], "a")
_got3r = wait_for(lambda: (wfcommon.jload(rG3 / "nodes" / "a.json") or {}).get("status") == "running",
                  timeout=30)
snap3 = (wfcommon.jload(rG3 / "nodes" / "a.json") or {}) if _got3r else {}
check("(g3) the applied amend re-fired the failed node: record RUNNING (not pending), cumulative "
      "spawn 2 for that node (`attempt: 1`) on a FRESH skey",
      snap3.get("status") == "running" and snap3.get("attempt") == 1
      and isinstance(snap3.get("skey"), str) and snap3.get("skey") != recA3_1.get("skey"),
      json.dumps({k: snap3.get(k) for k in ("status", "attempt", "skey", "error_class")}))
stG3 = wfcommon.run_state(rG3)
nA3 = stG3["nodes"]["a"]
check("(g3) the re-fired child reads LIVE, at the launched title, through the read model: status "
      "running, active_spawn names #a0 on the fresh key, VERIFIED in-namespace (a verified spawn "
      "carries no `verified` key at all — presence means unverified), and the amendment caused no "
      "extra RUNNER launch (`_respawn_runner`, which the fixture stubs to a recorder, never fired "
      "for this run)",
      stG3.get("runner_live") is True and nA3.get("status") == "running"
      and (nA3.get("active_spawn") or {}).get("skey") == (snap3.get("skey") or "?") + "#a0"
      and (nA3.get("active_spawn") or {}).get("verified", True) is True
      and "ppid" in (nA3.get("active_spawn") or {})
      and "unverified_because" not in (nA3.get("active_spawn") or {})
      and rG3.name not in respawns, json.dumps(nA3))
if os.environ.get("WF_SY34260_G3_STOP"):
    # est-sy342.79 item 1 (the reviewer's forced replay): at the live-read boundary, STOP the
    # fixture runner only — its fake children keep running in their own sessions and the
    # runner can no longer handle TERM — and raise. The atexit teardown must kill the
    # token-anchored fake children, report the terminate bound it legitimately exhausted on
    # a frozen process, and print the (i) rows itself; nothing of the fixture may answer to
    # /proc at the exit, and the original RuntimeError must still reach the terminal.
    os.kill(pG3.pid, signal.SIGSTOP)
    raise RuntimeError(f"WF_SY34260_G3_STOP cleanup demo: frozen runner pid {pG3.pid}")
check("(g3) the amended run ends inside the driver's bounded wait",
      wait_runner(pG3, "(g3) runner wait", 180), "rc=" + str(pG3.returncode))
recA3_2 = wfcommon.jload(rG3 / "nodes" / "a.json") or {}
a_children_2 = [r for r in led3() if r.get("role") == "child" and r.get("node") == "a"]
check("(g3) the lane rode the amend through: node `a` committed done (spawn 1, zero-based) with "
      "exactly TWO launches — the prompt-token death, then the one re-drive at #a0 — and the run "
      "closed clean",
      recA3_2.get("status") == "done" and recA3_2.get("spawn") == 1 and len(a_children_2) == 2
      and titles3() == [(snap3.get("skey") or "?") + "#a0"]
      and "WORKFLOW_DONE" in outG3(),
      json.dumps({k: recA3_2.get(k) for k in ("status", "spawn", "error_class")})
      + " " + str(titles3()) + " rows=" + str(len(a_children_2)))
_t3 = (snap3.get("skey") or "?") + "#a0"          # the RE-FIRE's launched title: the fresh key,
                                                 # not the dead key's REFIRE (#a0 is zero-based
                                                 # for this node's first spawn after the amend)
_m3 = wfcommon.child_metrics(rG3.name, str(HOME / "home"), skey=(snap3.get("skey") or "?"))
_mr3 = (((_m3 or {}).get(snap3.get("skey") or "?") or {}).get("sessions") or {}).get(_t3)
check("(g3) the re-fired child's own metrics row joined at the LAUNCHED title in the run's live "
      "database (not a seed, not a rebuild): the '#a0' title of the fresh key carries a row",
      bool(_mr3) and (_mr3.get("last_activity") or 0) > 0, json.dumps(_m3)[:300])

# ---- (i) control, this time driving the REAL teardown (est-sy342.79 item 1, follow-up
# ruling). Re-executing this file spawns a control that fabricates finished/reaped/live
# handles beside a real live holder, installs recording spies over os.kill, os.getpgid,
# os.killpg and the children-walk, and calls the SAME _teardown that atexit calls — an
# in-memory replay of a helper would not be the driver. The child's exit code is the
# real teardown's verdict; the row below asserts what the driver touched — registered
# handles only, through their own ladders — and what it never touched: the historical
# numbers (a finished holder's pid 9999999, and the reaped entry's pid — this test's own
# parent here: live, foreign, and none of the driver's business).
_ctl_trace = HOME.parent / (".sy34260-ctl-trace-%d.txt" % os.getpid())
_cp = subprocess.run([sys.executable, str(Path(__file__).resolve()), "control"],
                     env=dict(os.environ, WF_SY34260_CTL_TRACE=str(_ctl_trace),
                              PYTHONUNBUFFERED="1"),
                     capture_output=True, text=True, timeout=90)
_walked, _killed, _grps, _reg, _holder = set(), [], [], set(), None
for _ln in (_ctl_trace.read_text(encoding="utf-8").splitlines() if _ctl_trace.exists() else []):
    _t = _ln.split()
    if _t[0] == "children": _walked.add(int(_t[1]))
    elif _t[0] == "kill": _killed.append((int(_t[1]), int(_t[2])))
    elif _t[0] in ("getpgid", "killpg"): _grps.append(int(_t[1]))
    elif _t[0] == "reg": _reg.add(int(_t[1]))
    elif _t[0] == "holder": _holder = int(_t[1])
_ctl_trace.unlink(missing_ok=True)
check("(i) the REAL teardown, driven by a control over fabricated handles, never touches a "
      "historical number: the FINISHED holder (pid 9999999, poll()==0) was neither walked nor "
      "signalled, the REAPED entry carrying a live foreign pid (this test's own parent) was "
      "neither walked nor signalled, the real live holder WAS walked (the walk runs on real "
      "processes) and was signalled only through its own handle's terminate, no os.getpgid/"
      "os.killpg call happened anywhere, every signal targeted a registered handle, and the "
      "control's own real teardown reported no expired bound",
      _cp.returncode == 0 and "expired bounded waits: none" in _cp.stdout
      and _holder is not None and _holder in _walked
      and (_holder, signal.SIGTERM) in _killed
      and 9999999 not in _walked and os.getpid() not in _walked
      and 9999999 not in [p for p, _s in _killed] and os.getpid() not in [p for p, _s in _killed]
      and _grps == [] and all(p_ in _reg for p_, _s in _killed),
      "rc=%s walked=%s killed=%s grps=%s holder=%s child_tail=%s" % (
          _cp.returncode, sorted(_walked), _killed, _grps, _holder, _cp.stdout[-400:]))
_NORMAL = True
_teardown()         # prints the (i) rows and the summary, then exits with the run's status
