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

Serial, stdlib only. HERMES_HOME and WF_RUNS_ROOT are pinned under tests/
(HERMES_HOME alone is not a sandbox — est-2ek.1.762), so the estate shelf is
never the scratch. The door's route probe is stubbed: no network.
"""
import atexit
import json
import os
import shutil
import signal
import sqlite3
import subprocess
import sys
import tempfile
import threading
import time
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
stubs = []                       # stub runners (kill_live_runner-owned), defined at the top so
HOLDERS = []                     # the cleanup registry is complete before the first spawn
RUNNER_PG = []                   # stamped runner Popens: reaped as OWNED LEADERS (item 3d
#                                 deleted the group pass that signalled their pids directly)

# est-sy342.80 item 3: ONE owned teardown for every process this fixture starts
# (live stubs, lock holders, stub runners, and the (g1)/(g3) real runners and
# their fake-child trees), registered with atexit so ANY exit path — including
# a raise after a registration or a readiness failure — lands here. Fallback
# kills carry a bounded wait; a child that outlives the bound is a reported
# FAIL line, never a silent survivor. PR #869 review items 3 and 3d: the real
# runners' fake children are separate process-group leaders (wf.py spawns with
# start_new_session), so the runner's own death never reaches them — teardown
# snapshots their pid-reuse-proof identities, only from owners a poll() proves
# are still alive and ours, BEFORE terminating the parent, and kills only
# those. Item 3d deleted the direct runner-GROUP signals: between the group
# lookup and the kill a reaped pid can be reused, so runner leaders die ONLY
# through their owned Popen in _reap_popen — a historical pid is never walked
# and no signal is ever aimed at it or its (reused) group (negative control:
# WF_SY34260_NEGCTL). The (g1)/(g3) reader threads are
# joined under a bound; and the (i) report is emitted FROM the cleanup itself,
# so an unwinding exception can neither skip it nor make an exhausted bound
# silent.
_TEARDOWN_DONE = False
_KIDS_AT_KILL = {}                 # owner pid -> {descendant pid: (starttime, pgid)}
_READERS = []                      # (g1)/(g3) reader threads: joined, bounded, in _teardown
_TEAR = {"kids_alive": [], "holders_alive": [], "survivors": [], "threads_alive": []}
def _proc_stat_tail(pid):
    """(/proc starttime, pgid, state) of a pid — its identity: the starttime is fixed
    at fork (execv does not move it) and differs on reuse, so a captured identity can
    never turn cleanup into signalling an unrelated process."""
    try:
        _parts = Path(f"/proc/{int(pid)}/stat").read_text().rsplit(")", 1)[1].split()
        return _parts[19], int(_parts[2]), _parts[0]
    except (OSError, IndexError, ValueError):
        return None
def _ours(pid, start):
    """Still ours only if PRESENT and carrying the captured starttime. A killed-but-
    unreaped child lingers in /proc as a zombie, so survival checks are bounded on
    reaping (our reaped parents, or init for re-parented ones), not instantaneous."""
    if start is None:
        return False
    _cur = _proc_stat_tail(pid)
    return _cur is not None and _cur[0] == start
def _desc_snap(pid):
    """Transitive descendants of an owner pid, captured BEFORE the parent dies:
    /proc/<pid>/children disappears with it, and a re-parented fake can no longer
    be found by parentage."""
    out = {}
    frontier = [int(pid)]
    while frontier:
        nxt = []
        for _q in frontier:
            _kids = []
            try:
                for _t in Path(f"/proc/{_q}/task").iterdir():
                    try:
                        _kids += [int(x) for x in (_t / "children").read_text().split()]
                    except OSError:
                        pass
            except OSError:
                pass          # owner already exited: nothing can survive it
            for _k in _kids:
                _st = _proc_stat_tail(_k)
                if _st is not None and _k not in out and _k != int(pid):
                    out[_k] = (_st[0], _st[1])
                    nxt.append(_k)
        frontier = nxt
    return out
def _note_expiry(what):
    # PR #869 review item 3: an exhausted bounded wait is a FAIL line AT THE CLEANUP
    # SEAM where it happens — the (i) survivor row alone goes silent when teardown
    # is reached by unwind.
    check("(i) cleanup bounded wait EXPIRED at " + what, False)
def _reap_popen(p_, what):
    """terminate -> bounded wait -> fallback kill -> bounded wait, every bound
    reported and recorded, never raising: one stuck process may not skip the rest
    of the sweep, the joins, or the report."""
    try:
        p_.terminate()
    except OSError:
        pass
    try:
        p_.wait(timeout=5)
        return
    except subprocess.TimeoutExpired:
        _note_expiry(what + ": terminate wait (frozen target: catchables stay pending)")
    except Exception:
        pass        # a reader thread's communicate() may own the reap; the kill and
                    # the bounded thread joins below still complete the cleanup
    try:
        p_.kill()
    except OSError:
        pass
    try:
        p_.wait(timeout=5)
    except subprocess.TimeoutExpired:
        _note_expiry(what + ": kill wait")
        if _r_alive(p_.pid) and p_.pid not in _TEAR["survivors"]:
            _TEAR["survivors"].append(p_.pid)
    except Exception:
        pass
def _teardown():
    global _TEARDOWN_DONE
    if _TEARDOWN_DONE:
        return
    _TEARDOWN_DONE = True
    # Snapshot descendants BEFORE the kill, and only from owners poll() proves
    # are still alive and ours (item 3d: a reaped pid may already be reused, and
    # walking it captures SOMEONE ELSE's tree). Holder children and real-runner
    # fake-child trees, each identity a (starttime, pgid) pair — after
    # re-parenting, parentage alone cannot find them.
    for _h in HOLDERS + RUNNER_PG:
        if _h.poll() is None:
            _KIDS_AT_KILL[_h.pid] = _desc_snap(_h.pid)
    # Runner leaders need no separate group signal (item 3d deleted both the
    # pre-reap SIGTERM pass and the post-reap SIGKILL retry — each called
    # os.getpgid on a possibly-HISTORICAL pid and killed whatever group
    # answered): every registered runner is also in procs and dies through the
    # owned terminate->kill ladder.
    for p_ in procs:
        _reap_popen(p_, "pid %s" % p_.pid)
    # The snapshotted fake-child tree: identity-checked, scoped signals only — a
    # frozen runner never handled its TERM, so its children outlived it and must
    # be reached by the capture (gone or pid-reused: not ours).
    for _snap in _KIDS_AT_KILL.values():
        for _k, (_st_, _pg_) in _snap.items():
            _cur = _proc_stat_tail(_k)
            if _cur is None or _cur[0] != _st_:
                continue
            try:
                if _pg_ == _k:
                    os.killpg(_k, signal.SIGKILL)   # separate group leader (fake child): whole
                else:                               # tree at once; a mere group member is
                    os.kill(_k, signal.SIGKILL)     # killed by pid (holders share OUR group)
            except OSError:
                pass
    _end = time.time() + 5.0
    while time.time() < _end:
        if not any(_ours(_k, _st_) for _snap in _KIDS_AT_KILL.values()
                   for _k, _st_ in _snap.items()):
            break
        time.sleep(0.05)
    for entry in list(stubs):
        kill_live_runner(entry)
    for _t in _READERS:                    # PR #869 review item 3: reader threads are owned
        _t.join(5.0)                       # too — bounded join, an unjoined reader is FAIL
    _TEAR["threads_alive"] = sorted(_t.name for _t in _READERS if _t.is_alive())
    shutil.rmtree(HOME, ignore_errors=True)
    _TEAR["kids_alive"] = sorted({_k for _snap in _KIDS_AT_KILL.values()
                                  for _k, _st_ in _snap.items() if _ours(_k, _st_)})
    _TEAR["holders_alive"] = sorted(_h.pid for _h in HOLDERS
                                    if Path(f"/proc/{_h.pid}").exists())
    check("(i) no fixture child remains after teardown: every holder and every real runner was "
          "CHILDLESS at kill or its snapshotted identities are gone (pid reuse is never signalled; "
          "the `flock ... sleep 120` wrapper forked — terminating it left the sleeper alive holding "
          "the deleted lock), every registered process died within the bounded wait after its "
          "fallback kill, and both reader threads joined within their deadline",
          not _TEAR["kids_alive"] and not _TEAR["holders_alive"] and not _TEAR["survivors"]
          and not _TEAR["threads_alive"], json.dumps(_TEAR))
atexit.register(_teardown)
def _r_alive(pid):
    return Path(f"/proc/{int(pid)}").exists()
def reap(*ps):
    procs.extend(ps)

if os.environ.get("WF_SY34260_NEGCTL"):
    # PR #869 review item 3d — fully in-memory NEGATIVE CONTROL, run as the whole
    # process (this branch exits before the first real spawn): exercise _teardown's
    # body with every /proc tree walk and every signal call INTERCEPTED, over one
    # historical runner entry (a reaped Popen whose pid is simulated as already
    # reused: getpgid answers _STALE_PGID for it) plus one live directly-owned
    # outsider. Even the outsider is only ever signalled through the intercepted
    # seam, so ZERO real signals leave the probe toward anything outside
    # fixture-owned children. Held head RED: the post-reap group pass looks the
    # historical pid up and SIGKILLs the simulated foreign group (and the snapshot
    # pass walks the historical pid at all). Fixed head GREEN: a dead entry is
    # never walked and no signal is aimed at it or at its (reused) group, while
    # the live runner leader still receives the owned terminate->kill ladder.
    _walks, _pgid_calls, _sigs = [], [], []
    _STALE_PGID = 987654                        # simulated new owner of the reaped pid
    _gone = subprocess.Popen(["true"]); _gone.wait()            # reaped: historical
    _out = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"],
                            start_new_session=True)             # live, directly owned
    reap(_gone); reap(_out); RUNNER_PG.append(_gone); RUNNER_PG.append(_out)
    def _spy_walk(pid):
        _walks.append(int(pid))
        return {}                              # nothing captured: no descendant signals at all
    _real_getpgid, _real_killpg, _real_kill = os.getpgid, os.killpg, os.kill
    def _spy_getpgid(pid):
        _pgid_calls.append(int(pid))
        return _STALE_PGID if int(pid) == _gone.pid else _real_getpgid(pid)
    def _spy_killpg(pgid, sig):
        _sigs.append((pgid, sig))
    def _spy_kill(pid, sig):
        _sigs.append((pid, sig))
    _desc_snap, os.getpgid, os.killpg, os.kill = _spy_walk, _spy_getpgid, _spy_killpg, _spy_kill  # type: ignore[assignment]
    _teardown()
    os.getpgid, os.killpg, os.kill = _real_getpgid, _real_killpg, _real_kill
    try:
        _out.kill()
    except OSError:
        pass
    try:
        _out.wait(5)
    except Exception:
        pass
    _viol = []
    if _gone.pid in _walks:
        _viol.append("walked the historical pid %d (process-tree walk of a pid whose "
                     "ownership is not proven)" % _gone.pid)
    if _gone.pid in _pgid_calls:
        _viol.append("os.getpgid on the historical pid %d (PID-reuse window before a "
                     "group signal)" % _gone.pid)
    for _t_, _s_ in _sigs:
        if _t_ in (_STALE_PGID, _gone.pid):
            _viol.append("signal %d aimed at %d: the historical runner's group" % (_s_, _t_))
    if (_out.pid, signal.SIGTERM) not in _sigs:
        _viol.append("live runner leader never received the owned terminate")
    print("NEGCTL PASS" if not _viol else "NEGCTL FAIL — " + "; ".join(_viol))
    sys.exit(0 if not _viol else 1)

def live_stub(*tokens):
    """A live, non-zombie process whose argv carries each token as its own word."""
    p = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(120)", *tokens])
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
if os.environ.get("WF_SY34260_RAISE"):
    # est-sy342.80 item 3 cleanup demo: raise after the FIRST registered child. The
    # held head's teardown sat at the module tail, so this raise leaked the child
    # (pid in the message) through the exit; the atexit-registered cleanup must
    # instead leave NOTHING of the fixture answering to /proc.
    raise RuntimeError(f"WF_SY34260_RAISE cleanup demo: leaked-check on stub pid {p.pid}")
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
# est-sy342.79 item 1 / est-sy342.80 item 3: HOLDERS is the fixture-owned flock-holder
# registry, defined at the top before the first spawn so cleanup can never miss one.

def lock_holder(run_dir):
    """est-sy342.79 item 1: the cross-namespace twin needs a live pid holding the
    run's flock — but NOT behind a `flock <lock> sleep 120` wrapper: this seat's
    flock(1) FORKS, so the sleep is a CHILD of the wrapper and terminating the
    wrapper leaves the sleeper alive, holding the (soon deleted) lock — the
    bead's claim, reproduced on fresh origin/main before this rewrite. The
    fixture instead holds with a direct fcntl.flock in ONE child it owns:
    terminate is sufficient, and the (i) row after teardown proves the holder
    was childless at kill and that no fixture child survives."""
    ready = run_dir / "lockholder.ready"
    src = ("import fcntl, os, pathlib, sys, time\n"
           "fd = os.open(sys.argv[1], os.O_RDONLY)\n"
           "fcntl.flock(fd, fcntl.LOCK_EX)\n"
           "pathlib.Path(sys.argv[2]).write_text(str(os.getpid()))\n"
           "time.sleep(float(sys.argv[3]))\n")
    p = subprocess.Popen([sys.executable, "-c", src,
                          str(run_dir / "runner.lock"), str(ready), "60"],
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    HOLDERS.append(p)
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
        lock_holder(r)          # est-sy342.79 item 1: one OWNED child, ready-gated (was:
                                # `flock ... sleep 120` + a blind sleep — a forker whose
                                # sleeper survived the wrapper and the 0.4 s was flake fuel)
    return r

pidH = dead_pid()
# est-sy342.79 item 3 note: the run-dir name IS the run id the metrics LIKE guards on
# ('wf:<run_id>:%'), and the record's SKEY carries run slot `t-sy34260` — the fixture
# directory must be named for that slot or a faithful fold correctly sees nothing.
rH = foreign_dir("t-sy34260", pidH, rec(pid=pidH, skey=SKEY, attempt=2, spawn_cmd=argv(REFIRE)))
# ---- est-sy342.79 item 3: seed the metrics DB BEFORE any join runs ----
# The old (h) metrics row (`live == 1` on an empty database) passed whichever title
# joined: it proved liveness, not identity. Two rows, distinct activity, and the
# #a0 row — the title the child was LAUNCHED with — carries the LOWER activity:
# only a title-exact join reads 200. A latest-wins read returns the #a9 row's 300;
# the reversed claim (rebuild the title from the record's attempt -> '#a2') has no
# row and returns None; an empty DB passed every world.
_db = HOME / "home" / "state.db"
_c = sqlite3.connect(_db)
# The SAME 15-column shape tests/fake_hermes.py creates (its retry_progress seed does a
# columnless `insert or replace into sessions values (?,?,...)` — a wider table would
# crash that leg; a missing-column table would too). Without expiry_finalized the fold
# reads never-expired, as _sessions_ro_conn's pragma tail promises.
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
      "activity 200 — not the higher suffix's newer row (300), and not nothing (an empty-DB `live == 1` "
      "could not tell which title joined)",
      _hbH.get("live") == 1 and _hbH.get("last_activity") == 200,
      json.dumps({"hb": _hbH, "fold_keys": sorted(_cmH.get(SKEY, {}).get("sessions", {}))}))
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
_child = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(120)", tok])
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
# stubs list: defined at the top (est-sy342.80 item 3) so registrations before
# this point are already owned by the atexit teardown.
def spawn_live_runner(r, token):
    shim = r.parent / "wf.py"
    shim.write_text(_STUB_SRC)
    proc = subprocess.Popen([sys.executable, str(shim), "run", r.name],
                            env=dict(os.environ, WF_TEST_SKEY=token),
                            start_new_session=True)
    # est-sy342.80 item 3: OWNED before the readiness wait — a stub runner that
    # never stamps ready still has a live handler loop and a real child; the
    # owned Popen plus the descendant capture are the cleanup unit (item 3d: no
    # group signal on a runner pid), so no ledger row is needed to reach it.
    reap(proc); RUNNER_PG.append(proc)
    for _ in range(200):
        cp = r / "test_child_pid"
        if cp.exists():
            _cpid = int(cp.read_text())
            _cst = _proc_stat_tail(_cpid)          # captured identity (PR #869 review item 3):
            stubs.append((proc, r, _cpid, _cst[0] if _cst else None))   # cleanup kills it only
            return _cpid                           # while it is provably this child
        time.sleep(0.05)
    raise RuntimeError("stub runner never stamped")

def kill_live_runner(entry):
    proc, _r, pid, start = entry
    _reap_popen(proc, "stub runner %s" % proc.pid)
    _end = time.time() + 5.0
    while time.time() < _end:              # the stub's fake child: the runner's own SIGTERM
        if not _ours(pid, start):          # handler reaps it; belt-and-bounded here, with
            break                          # the captured identity so a recycled pid is
        try:                               # never an unrelated signal
            os.kill(pid, signal.SIGKILL)
        except OSError:
            pass
        time.sleep(0.05)
    # est-sy342.80 item 3: outlived the bounded wait — REPORTED, never silent
    if _ours(pid, start) and pid not in _TEAR["survivors"]:
        _TEAR["survivors"].append(pid)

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
            FAKE_MODE="retry_progress", FAKE_ATTEMPT_DIR=str(HOME / "att-g1"),
            FAKE_LOG=str(RUNS / f"fake-{rG1.name}.log"),
            FAKE_ARGV_LOG=str(RUNS / f"argv-{rG1.name}.log"))
boxG = {}
# est-sy342.80 item 3: the (g1) runner is a REGISTERED session leader, driven to
# EOF by the thread — a raise anywhere in this leg now unwinds to the owned
# bounded reap of its Popen plus identity-scoped kills of the captured fake-child
# tree (item 3d: no group signal aimed at a runner pid) instead of stranding a
# live runner.
# The thread kills on the 180 s wall exactly as the inline subprocess.run did.
pG = subprocess.Popen([sys.executable, str(BUILD / "wf.py"), "run", rG1.name],
                      env=envG, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                      text=True, start_new_session=True)
reap(pG); RUNNER_PG.append(pG)


def _drive_runner(proc, box):
    try:
        box.update(out=proc.communicate(timeout=180)[0].strip())
    except subprocess.TimeoutExpired:
        proc.kill()


tG = threading.Thread(daemon=True, target=_drive_runner, args=(pG, boxG))
tG.start()
_READERS.append(tG)

NODE_A = G1["nodes"][0]
_got0 = wait_for(lambda: (wfcommon.jload(rG1 / "nodes" / "a.json") or {}).get("skey"))
recA0 = (wfcommon.jload(rG1 / "nodes" / "a.json") or {}) if _got0 else {}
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
tG.join(170)
recA1 = wfcommon.jload(rG1 / "nodes" / "a.json") or {}
check("(g1b) the lane rode the reload through and committed its answer on the ONE adopted "
      "spawn (winner record banks cumulative spawn 2; no third launch, no second writer)",
      recA1.get("status") == "done" and recA1.get("spawn") == 1 and len(titles()) == 2,
      json.dumps({k: recA1.get(k) for k in ("status", "spawn", "error_class")}) + " " + str(titles()))
check("(g1b) the appended node ran on the reloaded graph and the run closed clean",
      any(e.get("event") == "node.finished" and e.get("node") == "x" for e in evG())
      and (wfcommon.jload(rG1 / "nodes" / "x.json") or {}).get("status") == "done"
      and len(spawn_titles(envG["FAKE_ARGV_LOG"], "x")) == 1
      and "WORKFLOW_DONE" in boxG.get("out", ""),
      json.dumps({"out": boxG.get("out", "")[:120], "x": (wfcommon.jload(rG1 / "nodes" / "x.json") or {}).get("status"),
                  "x_titles": spawn_titles(envG["FAKE_ARGV_LOG"], "x")}))

# ================= (g3) THE SECOND TRIGGER: an APPLIED AMEND to a failed node =================
# est-sy342.79 item 2 (PR #864 review follow-up): the checked-in real-runner row reached
# the re-fire through a TRANSPORT re-drive only. This adds the ruling's one extra trigger —
# an applied amend to a FAILED node — on the same single real-runner leg: node `a` first
# launches through a prompt-token wrapper that dies rc=1 with prose only (the `unknown` verdict
# — no auto re-drive), while node `hold` keeps both the run and the runner alive. The
# amended graph (pure append PLUS a goal patch on `a`) is APPLIED with act_amend
# through the door — the operator's path (PR #869 review item 2; the held head
# hand-replaced graph.json and hand-wrote restart.request here) — and the consumed
# reload (graph.reloaded naming this reply's graph_revision) is asserted before the
# re-fire is read; the
# re-drive re-fires `a` at #a0 on a fresh skey (that node's cumulative spawn 2, record
# `attempt: 1`) and the lane must read LIVE, not PENDING. The door_wait retry trigger is
# left out BY RULING (receipt): it would cost a second real-runner leg and the red door's
# retry path already has its own real-runner tests.
rG3 = RUNS / "t-sy34260-amend-refire"
shutil.rmtree(rG3, ignore_errors=True)
(RUNS / f"fake-{rG3.name}.log").unlink(missing_ok=True)
(RUNS / f"argv-{rG3.name}.log").unlink(missing_ok=True)
(rG3 / "nodes").mkdir(parents=True)
(rG3 / "gates").mkdir()
BIN3 = HOME / "g3-bin"
# The wrapper matches node `a`'s FIRST spawn by its prompt-file token (`a.a0.prompt.md`;
# fan-out launches children concurrently, so a launch counter kills whichever child wins
# the race — a red run caught it killing `hold`). The re-fire after the amend gets
# `a.a1.prompt.md` and `hold` never carries the token: only the first launch dies.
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
             FAKE_MODE="seat_timing", FAKE_SEAT_HOLD="12",
             FAKE_ATTEMPT_DIR=str(HOME / "att-g3"),
             FAKE_LOG=str(RUNS / f"fake-{rG3.name}.log"),
             FAKE_ARGV_LOG=str(RUNS / f"argv-{rG3.name}.log"))
boxG3 = {}
# est-sy342.80 item 3: same owned session-leader registration as (g1).
pG3 = subprocess.Popen([sys.executable, str(BUILD / "wf.py"), "run", rG3.name],
                       env=envG3, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                       text=True, start_new_session=True)
reap(pG3); RUNNER_PG.append(pG3)
tG3 = threading.Thread(daemon=True, target=_drive_runner, args=(pG3, boxG3))
tG3.start()
_READERS.append(tG3)
_got3 = wait_for(lambda: (wfcommon.jload(rG3 / "nodes" / "a.json") or {}).get("status") == "failed",
                 timeout=60)
recA3_1 = (wfcommon.jload(rG3 / "nodes" / "a.json") or {}) if _got3 else {}
time.sleep(3.0)   # grace for any in-runner auto re-drive of the failed node
led3 = lambda: [json.loads(l) for l in (rG3 / "spawn-ledger.jsonl").read_text().splitlines()
                if l.strip()] if (rG3 / "spawn-ledger.jsonl").exists() else []
a_children_1 = [r for r in led3() if r.get("role") == "child" and r.get("node") == "a"]
check("(g3) setup: the prompt-token wrapper death settled `failed` under the `unknown` class with NO "
      "auto re-drive (exactly one child row for `a` before any amend) — the re-drive below is the "
      "amend's, not the runner's",
      recA3_1 and recA3_1.get("error_class") == "unknown" and len(a_children_1) == 1,
      json.dumps({k: recA3_1.get(k) for k in ("status", "error_class")}) + " rows=" + str(len(a_children_1)))
G3B = {"name": rG3.name,
       "nodes": [dict(G3A, goal="GOAL-A3-AMENDED sy34260"), G3["nodes"][1],
                 {"id": "x", "type": "agent", "timeout": 60, "after": [], "goal": "GOAL-X3 sy34260"}]}
# PR #869 review item 2: drive the reload through the PRODUCTION applied-amend
# action (the operator's path, as the amend tests in tests/ do it). At the held
# head this leg hand-replaced graph.json and hand-wrote restart.request, so it
# proved the runner's consume path but not the door's apply path — and the
# consumed event it matched named the hand-written "1", not an amend revision.
am3 = door.act_amend({"run_id": rG3.name, "graph": G3B})
check("(g3) the amended graph is APPLIED through the production action: act_amend through the door",
      "error" not in am3, json.dumps(am3)[:300])
_rev3 = am3.get("graph_revision")
evG3 = lambda: [json.loads(l) for l in (rG3 / "events.jsonl").read_text().splitlines() if l.strip()] \
    if (rG3 / "events.jsonl").exists() else []
# The runner echoes the consumed marker's own content into graph.reloaded as
# `amend`: matching THIS reply's revision proves the reload consumed by the
# runner is the reload this action applied — asserted BEFORE the re-fire is read.
reloaded3 = wait_for(lambda: any(e.get("event") == "graph.reloaded" and e.get("amend") == _rev3
                                 for e in evG3()), timeout=40)
check("(g3) the runner CONSUMED that reload before the re-fire is read: graph.reloaded names this "
      "amend's revision " + str(_rev3), reloaded3, str(evG3()[-3:]))
titles3 = lambda: spawn_titles(envG3["FAKE_ARGV_LOG"], "a")
_got3r = wait_for(lambda: (wfcommon.jload(rG3 / "nodes" / "a.json") or {}).get("status") == "running",
                  timeout=30)
snap3 = (wfcommon.jload(rG3 / "nodes" / "a.json") or {}) if _got3r else {}
check("(g3) the applied amend re-fired the failed node: record RUNNING (not pending), "
      "cumulative spawn 2 for that node (`attempt: 1`) on a FRESH skey",
      snap3.get("status") == "running" and snap3.get("attempt") == 1
      and isinstance(snap3.get("skey"), str) and snap3.get("skey") != recA3_1.get("skey"),
      json.dumps({k: snap3.get(k) for k in ("status", "attempt", "skey", "error_class")}))
stG3 = wfcommon.run_state(rG3)
nA3 = stG3["nodes"]["a"]
check("(g3) the re-fired child reads LIVE, at the launched title, through the read model: "
      "status running, active_spawn names #a0 on the fresh key, verified in-namespace "
      "(a VERIFIED spawn carries no `verified` key at all — presence means unverified)",
      stG3.get("runner_live") is True and nA3.get("status") == "running"
      and (nA3.get("active_spawn") or {}).get("skey") == (snap3.get("skey") or "?") + "#a0"
      and (nA3.get("active_spawn") or {}).get("verified", True) is True
      and "ppid" in (nA3.get("active_spawn") or {})
      and "unverified_because" not in (nA3.get("active_spawn") or {}), json.dumps(nA3))
if os.environ.get("WF_SY34260_G3_STOP"):
    # est-sy342.80 item 3 (the reviewer's forced replay, PR #869): at the live-read
    # boundary, stop the fixture runner ONLY — its fake children keep running in
    # their own groups and the runner can no longer handle TERM — and raise before
    # any reader-thread join. The atexit teardown must kill the snapshotted
    # fake-child identities, join both reader threads under a bound, and print the
    # (i) report itself; nothing of the fixture may answer to /proc at the exit.
    os.kill(pG3.pid, signal.SIGSTOP)
    raise RuntimeError(f"WF_SY34260_G3_STOP cleanup demo: frozen runner pid {pG3.pid}")
tG3.join(170)
recA3_2 = wfcommon.jload(rG3 / "nodes" / "a.json") or {}
a_children_2 = [r for r in led3() if r.get("role") == "child" and r.get("node") == "a"]
check("(g3) the lane rode the amend through: node `a` committed done (spawn 1, zero-based) with "
      "exactly TWO launches — the prompt-token death, then the one re-drive at #a0 — and the run closed clean",
      recA3_2.get("status") == "done" and recA3_2.get("spawn") == 1 and len(a_children_2) == 2
      and titles3() == [(snap3.get("skey") or "?") + "#a0"]
      and "WORKFLOW_DONE" in boxG3.get("out", ""),
      json.dumps({k: recA3_2.get(k) for k in ("status", "spawn", "error_class")})
      + " " + str(titles3()) + " rows=" + str(len(a_children_2)))

# ---- est-sy342.80 item 3: the ONE owned cleanup pass reports from itself ----
# The held head ran this proof at the module tail, so a raise after a child was
# registered (e.g. a readiness failure) unwound past it and left a real child
# running — the red proof: a forced raise right after the first live_stub leaked
# its `sleep 120` child through the exit. Cleanup lives in _teardown(),
# registered with atexit before the first spawn, and every bounded wait — a
# fallback-kill expiry, an unjoined reader — prints its FAIL from the seam where
# it happens, so an unwinding exception can neither skip the (i) report (emitted
# inside the teardown, once, on every path) nor make an exhausted bound silent.
# The holder-descendant snapshot keeps est-sy342.79 item 1's finding 2 shape and
# now covers the real runners too: descendants are read BEFORE the kill, from a
# still-alive owner (item 3d: never a reaped/historical pid), with starttime
# identities (a frozen runner never handles its TERM; its separately-grouped
# fakes outlive the runner and are reached by the capture), and nothing of the
# fixture may answer to /proc after teardown.
# ---- PR #869 review item 3d: the historical-PID negative control ----
# Re-executes this file in NEGCTL mode (see the intercepted branch above): a
# fully in-memory replay of the cleanup body over a REAPED runner entry whose pid
# is simulated as reused. It proves the two 3d claims — no process-tree walk of a
# historical pid, and no signal aimed at a stale completed entry or its (reused)
# group — with zero real signals to anything outside fixture-owned children.
_ngenv = {k: v for k, v in os.environ.items()
          if k not in ("WF_SY34260_RAISE", "WF_SY34260_G3_STOP")}
_ngenv["WF_SY34260_NEGCTL"] = "1"
_ng = subprocess.run([sys.executable, str(Path(__file__).resolve())], env=_ngenv,
                     capture_output=True, text=True, timeout=120)
check("(3d) negative control: the intercepted teardown walked no historical pid and aimed no "
      "signal at a reaped runner's (reused) group; the live runner leader still takes the "
      "owned terminate->kill ladder; zero real signals outside fixture-owned children",
      _ng.returncode == 0 and "NEGCTL PASS" in _ng.stdout,
      "rc=%s %s" % (_ng.returncode, (_ng.stdout + _ng.stderr)[-400:]))
_teardown()

print(f"\n{'ALL PASS' if not FAILS else 'FAILED: ' + ', '.join(FAILS)}  ({len(FAILS)} fail)")
sys.exit(1 if FAILS else 0)
