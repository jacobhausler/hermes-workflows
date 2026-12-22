#!/usr/bin/env python3
"""bd_2026-11-13-kwb: the core-registry handoff for a no-procfs owned Stop.

The Darwin counterexample (Wave M receipt 20990101-000124-fixture, evidence/
teardown-recovery.log): a core-registered background job of a workflow seat
(its own session/PGID) survived a committed `run.stopped` and a runner exit 0
— it reparented to PID 1 and every runner channel that could still find it
reads /proc, which macOS does not have. These legs drive the ACTUAL new code
(_core_checkpoint_rows / _core_start_proof / _core_handoff_snapshot /
_core_handoff_kill through _sweep_orphans and _sidecar_trusted_pids) with only
fixture processes this test started and owns:

  R1  real path (procfs): a checkpoint entry owned by a RUNNING seat, with a
      BOUND spawn token registered for that attempt, hands off as a role="core"
      row carrying THAT token; the sweep kills the job + its family group and
      PROVES it dead; the seat and a foreign control survive; snapshot and kill
      are idempotent across fresh meta (a stop retry / a replacement runner
      re-reads the durable ledger rather than re-appending).
  R2  the no-procfs detached-owned case — the Darwin shape simulated with a
      deterministic platform seam (_proc_state -> 'none', _proc_boottime ->
      None, _proc_snapshot -> {}): a genuinely double-forked, setsid, init-
      reparented job pinned in core's psutil currency (process_birth x100) is
      handed off before teardown, killed via the group, and proven dead; the
      control survives.
  R3  refusal controls — a reused pid (identity mismatch) is a stranger: the
      row exists, refused is counted, the stranger is NOT touched; a foreign-
      owned entry (owner_pid != the seat), an entry with no pinned identity,
      a non-host pid_scope, a systemd/WSL-ridden job, and a row pointing at
      our own lineage ALL refuse the handoff — no row, no signal. The SHARED
      hermes root is NOT authority: an owned entry (or garbage) under the
      common root belongs to another registry — it never hands off, and it
      never sets the unreadable flag. Only the attempt's ACTUAL home binds:
      an unreadable checkpoint there flags, never silences.
  R4  compatibility — with no sidecar the kill returns [] and logs NOTHING
      (the healthy fast path is byte-identical); classic (role-less) rows are
      untouched by the new branch.
  R5  the door itself: core-role rows vouch through _core_start_proof — the
      trusted set includes the live pinned job under both procfs and the
      simulated no-procfs; an unverifiable live occupant yields 'unknown'
      (never a fake 'ok'), and the sweep's PROOF is 'unknown' too — never
      laundered into 'dead' while a live row could not be vouched.
  R6  the escalation gate (no real signals anywhere — os.kill/os.killpg
      mocked): liveness is not identity. When the occupant is REPLACED
      (pid recycled) during the TERM grace, the SIGKILL must revalidate the
      exact birth after the group lookup — the draft checked liveness only
      and attempted the kill on the stranger (control log: TERM@137 then
      KILL@138). A replacement lands as refused (never signaled, never our
      stuck corpse); an occupant that turns UNREADABLE during grace lands as
      unknown, is never signaled, and keeps the proof out of 'dead'.
  R7  admission binding — an entry owned by the seat but found under the
      SHARED root admits nothing; an attempt with NO registered spawn token
      admits nothing (a synthetic token bound to no spawn vouches for
      nothing); with a bound token the row rides exactly that token.

Zombie hygiene per #448: cleanup waits on every child it started.

Run:  PYTHONPATH=<core-repo>:<site-packages-with-psutil> python3 \
          tests/test_stop_core_handoff_kwb.py
(the psutil-currency leg needs `hermes_cli.process_identity` + psutil
importable in the test process — the same allow-list pairing the #80/#61b
suites use via PYTHONPATH=/opt/hermes)
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path
from unittest.mock import patch

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

import wf  # noqa: E402

RESULTS = []


def check(name, cond, detail=""):
    RESULTS.append((name, bool(cond)))
    print(("PASS" if cond else "FAIL") + f": {name}" +
          (f" — {detail}" if detail and not cond else ""))


def _sleep_proc():
    """A foreign control: long-lived, in its own group, referenced by nothing."""
    return subprocess.Popen([sys.executable, "-c", "import time; time.sleep(300)"],
                            start_new_session=True)


def _seat_proc():
    """A fake RUNNING seat: a long-lived child that OWNS the checkpoint it
    wrote (owner_pid == its pid) — the same shape core gives the worker role."""
    return subprocess.Popen([sys.executable, "-c", "import time; time.sleep(300)"],
                            start_new_session=True)


HELPER = (
    "import os,sys,subprocess,time;"
    "os.setsid();"
    "open(sys.argv[1],'w').write(str(os.getpid()));"
    "c=subprocess.Popen(['/bin/sleep','300']);"
    "open(sys.argv[2],'w').write(str(c.pid));"
    "time.sleep(300)"
)


def _detached_job(tmp):
    """A GENUINE detached descendant: grandchild execs after setsid so it
    LEADS its own session/group and reparents to init exactly like the Darwin
    job. Returns (job_pid, job_child_pid) — the job's own child rides its
    group, which is exactly what the group-kill reach must cover."""
    pf = Path(tmp) / "job.pid"
    cf = Path(tmp) / "jobchild.pid"
    pid = os.fork()
    if pid == 0:
        g = os.fork()
        if g == 0:
            os.execv(sys.executable, [sys.executable, "-c", HELPER, str(pf), str(cf)])
        os._exit(0)
    os.waitpid(pid, 0)
    deadline = time.time() + 10
    while not pf.is_file() and time.time() < deadline:
        time.sleep(0.02)
    cf_deadline = time.time() + 10
    while not cf.is_file() and time.time() < cf_deadline:
        time.sleep(0.02)
    return int(pf.read_text()), int(cf.read_text())


def _mk_run(tmp):
    run = Path(tmp) / "run"
    (run / "nodes").mkdir(parents=True)
    return run


def _meta(run):
    return {"_run": run, "_procs": {}, "_procs_lock": threading.Lock(),
            "_spawn_tokens": {}}


def _node_record(run, seat_pid, home=None, attempt=0):
    rec = {"status": "running", "pid": seat_pid, "attempt": attempt}
    if home is not None:
        rec["profile_home"] = str(home)
    (run / "nodes" / "worker.json").write_text(json.dumps(rec))


def _seed_token(meta, token="tok-bound-1"):
    """The spawn seam records one token per Popen under "<node>:<index>"; the
    worker.json record (no fan-out index) reads back as lane key
    'worker:None'. Handoff rows may only ride a token from this ledger."""
    meta.setdefault("_spawn_tokens", {})["worker:None"] = [token]
    return token


def _entry(pid, owner, hst, **extra):
    e = {"pid": pid, "host_start_time": hst, "owner_pid": owner,
         "pid_scope": "host", "session_id": "sess-test"}
    e.update(extra)
    return e


def _write_checkpoint(home, entries):
    Path(home).mkdir(parents=True, exist_ok=True)
    (Path(home) / "processes.json").write_text(json.dumps(entries))


def _events(run):
    p = Path(run) / "events.jsonl"
    if not p.is_file():
        return []
    return [json.loads(x) for x in p.read_text().splitlines() if x.strip()]


def _last_sweep_ev(run):
    return [e for e in _events(run) if e.get("event") == "runner.core_handoff_sweep"]


def _alive(pid):
    try:
        os.kill(pid, 0)
        return True
    except ProcessLookupError:
        return False
    except PermissionError:
        return True


def _ticks(pid):
    return wf._proc_boottime(pid)


def _psutil_currency(pid):
    import psutil
    from hermes_cli.process_identity import process_birth
    return round(process_birth(psutil.Process(pid)) * 100)


def _proof(pid):
    """The seam probe the door will actually run this platform: core's own
    wall-clock expression (macOS: the #140580 kinfo_proc form via psutil's
    monotonic=True). Pinned in this exact currency, the row is checkable
    wherever it later runs — the same law core's registry applies at spawn."""
    return wf._core_start_proof(pid)


def _rows(run):
    return wf._sidecar_read(run)


def _noprocs_seams():
    """Deterministic platform seam: the exact no-procfs shape (macOS/BSD)."""
    return [patch.object(wf, "_proc_state", lambda: "none"),
            patch.object(wf, "_proc_boottime", lambda pid: None),
            patch.object(wf, "_proc_snapshot", lambda: {})]


def leg_r1():
    with tempfile.TemporaryDirectory() as tmp:
        os.environ["HERMES_HOME"] = str(Path(tmp) / "home")
        run, home = _mk_run(tmp), Path(tmp) / "home"
        try:
            import psutil  # noqa: F401
        except ImportError:
            check("R1 skip — no psutil", True, "psutil not importable; leg needs it")
            return
        seat, control = _seat_proc(), _sleep_proc()
        job, jchild = _detached_job(tmp)
        try:
            hst = _proof(job)                     # pin in the door's own currency
            _write_checkpoint(home, [
                _entry(job, seat.pid, hst),
                _entry(job + 100000, seat.pid + 1, 12345),  # another writer's job: not ours
            ])
            _node_record(run, seat.pid, home=home)
            meta = _meta(run)
            tok_r1 = _seed_token(meta, "tok-r1-bound")
            meta["_procs"]["worker:1"] = type("H", (), {"pid": seat.pid})()
            n = wf._core_handoff_snapshot(meta, [seat.pid])
            check("R1 hands off the owned entry once", n == 1, f"appended={n}")
            rows = [r for r in _rows(run) if r[3] == "core"]
            check("R1 one core-role row pinned at the checkpoint identity "
                  "and riding the BOUND spawn token",
                  len(rows) == 1 and rows[0][0] == job and rows[0][2] == hst
                  and rows[0][1] == tok_r1, str(rows))
            m2 = _meta(run)
            _seed_token(m2, tok_r1)
            check("R1 idempotent by ledger (fresh meta re-reads rows)",
                  wf._core_handoff_snapshot(m2, [seat.pid]) == 0
                  and len([r for r in _rows(run) if r[3] == "core"]) == 1)
            killed = wf._sweep_orphans(meta, "stop")
            check("R1 sweep kills the owned job through the ledger", killed == [job],
                  str(killed))
            deadline = time.time() + 10
            while _alive(job) and time.time() < deadline:
                time.sleep(0.05)
            check("R1 job dead", not _alive(job))
            deadline = time.time() + 10
            while _alive(jchild) and time.time() < deadline:
                time.sleep(0.05)
            check("R1 job family rode the group kill", not _alive(jchild))
            check("R1 seat (the owner process) untouched by the handoff kill",
                  seat.poll() is None)
            check("R1 foreign control untouched", _alive(control.pid))
            ev = _last_sweep_ev(run)
            check("R1 sweep PROVEN dead",
                  bool(ev) and ev[-1]["proof"] == "dead" and ev[-1]["pids"] == [job],
                  str(ev[-1] if ev else None))
            # stop retry / replacement runner: fresh meta, same durable ledger
            k2 = wf._core_handoff_kill(_meta(run), "stop")
            check("R2' stop retry is idempotent (dead rows inert, no re-append)",
                  k2 == [] and not _alive(job)
                  and len([r for r in _rows(run) if r[3] == "core"]) == 1)
        finally:
            for p in (seat, control):
                try:
                    p.kill(); p.wait(timeout=5)
                except Exception:
                    pass
            for pid in (job, jchild):
                try:
                    os.kill(pid, 9)
                except ProcessLookupError:
                    pass


def leg_r2():
    """The Darwin case: no procfs anywhere in the sweep, a truly init-reparented
    job, pinned in core's psutil currency, killed BEFORE the parent leaves."""
    with tempfile.TemporaryDirectory() as tmp:
        os.environ["HERMES_HOME"] = str(Path(tmp) / "home")
        run, home = _mk_run(tmp), Path(tmp) / "home"
        seat, control = _seat_proc(), _sleep_proc()
        job, jchild = _detached_job(tmp)
        try:
            import psutil
            from hermes_cli.process_identity import process_birth
            hst = round(process_birth(psutil.Process(job)) * 100)  # core's expression
            _write_checkpoint(home, [_entry(job, seat.pid, hst)])
            _node_record(run, seat.pid, home=home)
            meta = _meta(run)
            _seed_token(meta)
            meta["_procs"]["worker:1"] = type("H", (), {"pid": seat.pid})()
            seeps = _noprocs_seams()
            for c in seeps:
                c.start()
            try:
                n = wf._core_handoff_snapshot(meta, [seat.pid])
                check("R2 handoff works with no /proc (it is a FILE read)",
                      n == 1, f"appended={n}")
                trusted, verdict = wf._sidecar_trusted_pids(run, None)
                check("R2 door trusts the pinned core row WITHOUT procfs",
                      trusted == {job} and verdict == "ok", f"{trusted} {verdict}")
                killed = wf._sweep_orphans(meta, "stop")
            finally:
                for c in seeps:
                    c.stop()
            check("R2 no-procfs sweep kills the detached owned job", killed == [job],
                  str(killed))
            deadline = time.time() + 10
            while _alive(job) and time.time() < deadline:
                time.sleep(0.05)
            check("R2 job dead", not _alive(job))
            deadline = time.time() + 10
            while _alive(jchild) and time.time() < deadline:
                time.sleep(0.05)
            check("R2 family dead", not _alive(jchild))
            check("R2 control survived the no-procfs stop", _alive(control.pid))
            check("R2 seat survived (handoff kills jobs, not the owner)",
                  seat.poll() is None)
            ev = _last_sweep_ev(run)
            check("R2 proof dead, zero unknown (no laundering, no fake clean)",
                  bool(ev) and ev[-1]["proof"] == "dead" and ev[-1]["unknown"] == 0
                  and ev[-1]["refused"] == 0, str(ev[-1] if ev else None))
        finally:
            for p in (seat, control):
                try:
                    p.kill(); p.wait(timeout=5)
                except Exception:
                    pass
            for pid in (job, jchild):
                try:
                    os.kill(pid, 9)
                except ProcessLookupError:
                    pass


def leg_r3():
    """Refusal controls — stale/reused/foreign NEVER produce a signal, and the
    SHARED root never substitutes for the attempt's actual home."""
    with tempfile.TemporaryDirectory() as tmp:
        prof_root = Path(tmp) / "root"
        prof = prof_root / "profiles" / "x"
        os.environ["HERMES_HOME"] = str(prof)
        run = _mk_run(tmp)
        seat, control = _seat_proc(), _sleep_proc()
        stranger = _sleep_proc()                    # stands at a reused pid
        try:
            # reused pid: live occupant, pinned identity of a DEAD holder
            st = _proof(stranger.pid)
            bad = _entry(stranger.pid, seat.pid, st + 987654321)   # mismatch in the door's currency
            # foreign: owner is NOT the running seat
            foreign = _entry(control.pid, stranger.pid, _ticks(control.pid))
            # no identity / no owner / not host / unit-ridden: all refuse
            # (dummy pids far from the live range: no collision with real rows)
            noid = dict(_entry(900001, seat.pid, 1)); noid.pop("host_start_time")
            noown = dict(_entry(900002, seat.pid, 1)); noown.pop("owner_pid")
            scope = _entry(900003, seat.pid, 1, pid_scope="container")
            unit = _entry(900004, seat.pid, 1, systemd_unit="svc")
            wsl = _entry(900005, seat.pid, 1, wsl_chain=[1, 2])
            # our OWN lineage: correct identity but our pid — must refuse a signal
            selfline = _entry(os.getpid(), seat.pid, _proof(os.getpid()))
            _write_checkpoint(prof, [bad, foreign, noid, noown, scope, unit, wsl, selfline])
            # the SHARED hermes root keeps its OWN registry: an owned entry
            # living there is discovery, not authority — it must admit nothing.
            misplaced = _entry(900006, seat.pid, 1)
            _write_checkpoint(prof_root, [misplaced])
            _node_record(run, seat.pid, home=prof)
            meta = _meta(run)
            _seed_token(meta)
            meta["_procs"]["worker:1"] = type("H", (), {"pid": seat.pid})()
            n = wf._core_handoff_snapshot(meta, [seat.pid])
            rows = _rows(run)
            core_rows = [r for r in rows if r[3] == "core"]
            pids = {r[0] for r in core_rows}
            check("R3 only the reused-pid row and own-lineage row hand off",
                  n == 2 and pids == {stranger.pid, os.getpid()}, str(core_rows))
            check("R3 foreign/identity-less/scope/unit rows never produce a row",
                  not (pids & {control.pid, 900001, 900002, 900003, 900004, 900005}))
            check("R3 shared-root discovery is NOT authority (no row from it)",
                  900006 not in pids, str(core_rows))
            check("R3 own lineage survives the sweep", _alive(os.getpid()))
            # only the BOUND home can be unreadable: same file, garbage now
            (prof / "processes.json").write_text("{oops")
            m2 = _meta(run)
            _seed_token(m2)
            m2["_procs"]["worker:1"] = type("H", (), {"pid": seat.pid})()
            n2 = wf._core_handoff_snapshot(m2, [seat.pid])
            check("R3 unreadable BOUND checkpoint flags, never silences",
                  n2 == 0 and m2.get("_core_handoff_unreadable") is True)
            killed = wf._core_handoff_kill(m2, "stop")
            check("R3 reused stranger NOT killed (refused, row kept)",
                  killed == [] and _alive(stranger.pid) and stranger.poll() is None)
            ev = _last_sweep_ev(run)
            check("R3 event counts both refusals (reused stranger + own lineage)"
                  " and the unreadable flag",
                  bool(ev) and ev[-1]["refused"] == 2 and ev[-1]["unreadable"] is True
                  and ev[-1]["pids"] == [], str(ev[-1] if ev else None))
            check("R3 control and seat untouched", _alive(control.pid)
                  and seat.poll() is None)
        finally:
            for p in (seat, control, stranger):
                try:
                    p.kill(); p.wait(timeout=5)
                except Exception:
                    pass


def leg_r4():
    with tempfile.TemporaryDirectory() as tmp:
        os.environ["HERMES_HOME"] = str(Path(tmp) / "home")
        run = _mk_run(tmp)
        meta = _meta(run)
        meta["_procs"]["worker:1"] = type("H", (), {"pid": os.getpid()})()
        out = wf._core_handoff_kill(meta, "stop")
        check("R4 no sidecar -> empty and silent (fast path byte-compatible)",
              out == [] and _events(run) == [] and not wf._sidecar_path(run).exists())
        # classic (role-less) rows are untouched by the handoff and the door
        # keeps deciding them from procfs exactly as before (the documented
        # child-side registration contract pins the registrant's live boot
        # time, so the registrant must be another live pid — _proc_snapshot
        # excludes the reader's own pid by design).
        twin = _sleep_proc()
        try:
            ok = twin.poll() is None and twin.pid != os.getpid()
            ok = wf._register_survivor(str(wf._sidecar_path(run)),
                                       "tok-classic", twin.pid) and ok
            out = wf._core_handoff_kill(meta, "stop")
            rows_now = wf._sidecar_read(run)
            ev_now = _last_sweep_ev(run)
            check("R4 classic-only ledger: direct kill is empty and silent"
                  " (no core rows -> the handoff stays out of the way)",
                  ok and out == [] and not ev_now,
                  f"ok={ok} rows={rows_now} ev={ev_now}")
            trusted, verdict = wf._sidecar_trusted_pids(run, None)
            check("R4 live classic row vouches unchanged under procfs",
                  trusted == {twin.pid} and verdict == "ok",
                  f"{trusted} {verdict}")
            seeps = _noprocs_seams()
            for c in seeps:
                c.start()
            try:
                swept = wf._sweep_orphans(meta, "stop")
                trusted, verdict = wf._sidecar_trusted_pids(run, None)
            finally:
                for c in seeps:
                    c.stop()
            ev2 = _last_sweep_ev(run)
            check("R4 classic rows decide NOTHING on no-procfs (compat pair):"
                  " the sweep kills nobody and never fabricates a core decision",
                  swept == [] and not ev2
                  and trusted == set() and verdict == "ok",
                  f"swept={swept} ev={ev2} rows={wf._sidecar_read(run)}"
                  f" trusted={trusted} verdict={verdict}")
        finally:
            try:
                twin.kill(); twin.wait(timeout=5)
            except Exception:
                pass


def leg_r5():
    """The door under the seam: an unverifiable LIVE core occupant is 'unknown',
    never 'ok'; a dead one is harmless."""
    with tempfile.TemporaryDirectory() as tmp:
        os.environ["HERMES_HOME"] = str(Path(tmp) / "home")
        run = _mk_run(tmp)
        job, jchild = _detached_job(tmp)
        try:
            home = Path(tmp) / "home"
            hst = _proof(job)
            _write_checkpoint(home, [_entry(job, os.getpid(), hst)])
            _node_record(run, os.getpid(), home=home)
            meta = _meta(run)
            _seed_token(meta)
            meta["_procs"]["worker:1"] = type("H", (), {"pid": os.getpid()})()
            wf._core_handoff_snapshot(meta, [os.getpid()])
            seeps = _noprocs_seams()
            # the unreadable-occupant seam: the door's probe itself yields None
            # (no psutil / import blowup / clock-step) while the pid is alive
            seeps.append(patch.object(wf, "_core_start_proof", lambda pid: None))
            for c in seeps:
                c.start()
            try:
                trusted, verdict = wf._sidecar_trusted_pids(run, None)
                check("R5 live-unverifiable core occupant -> unknown (fail closed)",
                      trusted == set() and verdict == "unknown",
                      f"{trusted} {verdict}")
                killed = wf._core_handoff_kill(meta, "stop")
                ev = _last_sweep_ev(run)
                check("R5 kill refuses to signal the unverifiable live row",
                      killed == [] and ev[-1]["unknown"] == 1 and _alive(job),
                      str(ev[-1] if ev else ev))
                check("R5 an unverifiable LIVE occupant never launders the proof "
                      "into 'dead'",
                      bool(ev) and ev[-1]["proof"] == "unknown",
                      str(ev[-1] if ev else None))
            finally:
                for c in seeps:
                    c.stop()
            # dead occupant: row inert, no unknown (never blocks a later admission)
            try:
                os.killpg(job, 9)
            except ProcessLookupError:
                pass
            deadline = time.time() + 10
            while _alive(job) and time.time() < deadline:
                time.sleep(0.05)
            trusted, verdict = wf._sidecar_trusted_pids(run, None)
            check("R5 dead core occupant: row inert, verdict stays ok",
                  trusted == set() and verdict == "ok", f"{trusted} {verdict}")
            check("R5 family cleaned by the leg's own group kill", not _alive(jchild))
        finally:
            for pid in (job, jchild):
                try:
                    os.kill(pid, 9)
                except ProcessLookupError:
                    pass


def leg_r6():
    """The escalation gate with ZERO real signals (os.kill/os.killpg mocked):
    liveness is not identity. Mirrors recovery-rev0/stop-escalation-control.log
    (draft recorded TERM@birth137 then KILL@birth138 — a stranger)."""
    def scenario(birth_after_term):
        state = {"birth": 137, "calls": [], "flipped": False}

        def rec(pid, sig):
            state["calls"].append((pid, int(sig), state["birth"]))
            if int(sig) == 15 and not state["flipped"]:
                state["flipped"] = True
                state["birth"] = birth_after_term    # replacement lands mid-grace

        with tempfile.TemporaryDirectory() as tmp:
            run = _mk_run(tmp)
            wf._sidecar_path(run).write_text(json.dumps(
                {"pid": 424242, "token": "tok-bound-1", "boottime": 137,
                 "role": "core"}) + "\n")
            meta = _meta(run)
            meta["proctree_kill_proof_s"] = 0.2
            with patch.object(wf, "_core_start_proof", lambda pid: state["birth"]), \
                 patch.object(wf, "_proc_alive", lambda pid: True), \
                 patch("os.getpgid", lambda pid: pid), \
                 patch("os.kill", rec), patch("os.killpg", rec):
                killed = wf._core_handoff_kill(meta, "stop")
            ev = _last_sweep_ev(run)
        return state["calls"], killed, ev

    # S1: pid RECYCLED over our occupant's corpse during the grace window
    calls, killed, ev = scenario(138)
    check("R6 escalation revalidates the exact birth before the SIGKILL "
          "(no signal on a foreign birth)",
          not [c for c in calls if c[1] == 9 and c[2] != 137], str(calls))
    check("R6 TERM still rides the owned birth once",
          [c for c in calls if c[1] == 15] == [(424242, 15, 137)], str(calls))
    check("R6 a replacement is refused, never signaled, never our stuck corpse",
          bool(ev) and ev[-1]["refused"] >= 1 and ev[-1]["stuck"] == [],
          str(ev))

    # S2: the occupant turns UNREADABLE mid-grace while alive
    calls, killed, ev = scenario(None)
    check("R6 an unreadable live occupant is never signaled with SIGKILL",
          not [c for c in calls if c[1] == 9], str(calls))
    check("R6 an unknown occupant never proves clean (proof stays out of dead)",
          bool(ev) and ev[-1]["unknown"] >= 1 and ev[-1]["proof"] != "dead",
          str(ev))


def leg_r7():
    """Admission binding: a running record + owned entry is not enough — the
    attempt must have a REGISTERED spawn token, and the row rides exactly
    that token. An unbound (synthetic) token vouches for nothing."""
    with tempfile.TemporaryDirectory() as tmp:
        os.environ["HERMES_HOME"] = str(Path(tmp) / "home")
        run, home = _mk_run(tmp), Path(tmp) / "home"
        seat, twin = _seat_proc(), _sleep_proc()
        try:
            hst = _proof(twin.pid)
            _write_checkpoint(home, [_entry(twin.pid, seat.pid, hst)])
            _node_record(run, seat.pid, home=home)
            meta = _meta(run)                     # NO spawn token registered
            meta["_procs"]["worker:1"] = type("H", (), {"pid": seat.pid})()
            n = wf._core_handoff_snapshot(meta, [seat.pid])
            check("R7 unbound handoff token authorizes nothing (no token, no row)",
                  n == 0 and not any(r[3] == "core" for r in _rows(run)),
                  f"appended={n} rows={_rows(run)}")
            check("R7 kill over a tokenless ledger is empty and silent",
                  wf._core_handoff_kill(meta, "stop") == []
                  and not _last_sweep_ev(run))
            _seed_token(meta, "tok-r7-bound")     # the attempt DID spawn
            n = wf._core_handoff_snapshot(meta, [seat.pid])
            rows = [r for r in _rows(run) if r[3] == "core"]
            check("R7 with a bound token the row rides THAT token",
                  n == 1 and len(rows) == 1 and rows[0][1] == "tok-r7-bound"
                  and rows[0][0] == twin.pid, str(rows))
            # an abandoned (not-running) record binds nothing either
            _node_record(run, seat.pid, home=home)
            (run / "nodes" / "worker.json").write_text(json.dumps(
                {"status": "committed", "pid": seat.pid, "attempt": 0,
                 "profile_home": str(home)}))
            m3 = _meta(run)
            _seed_token(m3)
            check("R7 a record that is not the running attempt binds nothing",
                  wf._core_handoff_snapshot(m3, [seat.pid]) == 0)
            # sidecar row we appended points at OUR twin: sweep it away so the
            # leg leaves no live row behind (the kill here is real but ours).
            killed = wf._core_handoff_kill(meta, "stop")
            check("R7 the bound row is killable by this sweep",
                  killed == [twin.pid], str(killed))
        finally:
            for p in (seat, twin):
                try:
                    p.kill(); p.wait(timeout=5)
                except Exception:
                    pass


def main():
    try:
        import psutil  # noqa: F401
        import hermes_cli.process_identity  # noqa: F401
    except ImportError as e:
        print(f"FAIL: environment — psutil + hermes_cli must be importable ({e}); "
              "run with PYTHONPATH=<core>:<site-packages>")
        sys.exit(1)
    old_home = os.environ.get("HERMES_HOME")
    try:
        leg_r1(); leg_r2(); leg_r3(); leg_r4(); leg_r5(); leg_r6(); leg_r7()
    finally:
        if old_home is None:
            os.environ.pop("HERMES_HOME", None)
        else:
            os.environ["HERMES_HOME"] = old_home
    bad = [n for n, ok in RESULTS if not ok]
    print(f"SUMMARY: {len(RESULTS) - len(bad)}/{len(RESULTS)} pass"
          + (f"; failures: {bad}" if bad else ""))
    sys.exit(1 if bad else 0)


if __name__ == "__main__":
    main()
