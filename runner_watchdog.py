"""Tick BODY of the self-terminating watchdog tick (est-ip975, PR-2 of 3).

PR-1 (cron_bridge.py) landed the job lifecycle: one core cron job keyed BY
NAME (`cron_bridge.TICK_NAME`, no_agent, prompt None), find-then-create arm,
deletion-not-disable teardown, and the bash shim the core scheduler runs
argument-free - which execs `wf.py tick`, the subcommand that reaches this
module. What lands here is the body that shim reaches:

  * TICK   census the door's resolved runs root and re-drive every dead-runner
           run (act_wait's scope: pending/interrupted, runner not verified
           alive) through the door's ONE respawn bridge (`_respawn_runner`;
           flock admission makes a raced spawn a harmless WORKFLOW_BUSY loser).
  * RE-ARM keep the job while any run stays active - a manually deleted job
           comes back on the next tick while work is live.
  * DRAIN  the tick body ITSELF tears the job down once the active set is
           empty (`cron_bridge.teardown_tick`: deletion, never disable). Zero
           idle wakes: between runs there is no job to fire.
  * REAP   a revival that leaves a death scene (a dead `wf.pid` and/or node
           records claiming `running`) wakes the OWNER SESSION in the same
           tick naming the dead pid, the lost lanes and the re-drive plan
           (E23: a SIGKILLed runner recorded nothing and every watcher saw
           silence). A re-drive the tick cannot perform (a wedged-lock heal
           refusal) is SCHEDULED instead: a one-shot `redrive.request`
           continuation carrying an expiry the consumer enforces — an
           expired continuation is dropped with `watchdog.redrive_expired`,
           never re-fired at load (the launchd-treadmill law: an eternal
           one-shot becomes a perpetual boot tax). Corpses are pruned by the
           holders-dead rule: a terminal run with no live runner loses its
           `wf.pid`, and a `lanes/<stem>.json` entry whose run is terminal
           (or whose run dir is gone) is removed.

Named data shapes this tick owns (shapes first, logic below):
  wake.jsonl row   {ts, event: "runner.reaped", run_id, owner,
                    id: "<run>|runner.reaped|<dead pid>", delivered,
                    text, error?, schema, key}  (one row per death scene,
                    deduped by id, persisted through wf._wake_append — the
                    ledger's ONE funnel; text carries the v1.4.10
                    bidirectional notice)
  redrive.request  {at, expires_at, reason, tries}   (run dir; epoch
                    seconds; one-shot, self-expiring)
  events.jsonl     watchdog.redrive_scheduled {at, expires_at, reason}
                    watchdog.redrive_expired  {age_s, reason}
                    watchdog.grant_ledger_reset {grants: {<wkey>: <n>}}
                    watchdog.respawn_deferred {signal}   (est-ilnvx: a red
                    admission door defers every respawn to the next tick)
  retry-window.json {<wkey>: {deadline, attempts, log}}  (shared name
                    wfcommon.RETRY_WINDOW_FILE, one file two ends; at
                    a reap the tick zeroes ONLY `attempts`: respawn grants
                    die with the runner generation that earned them (P40 —
                    a pre-heal boot's persisted grants once refused a fresh
                    transient death as lifetime_cap_spent); the deadline
                    pacer and the attempt ledger survive the boundary, so
                    per-generation reset keeps the death-loop paced.)

Laws: stdlib-only; core cron stays behind cron_bridge's guarded seam - a
core-less host degrades to `{"armed": false, "reason": ...}` and never a
failed launch. Siblings load eagerly by path; pack.py and SHA256SUMS cover
the full tree, so an absent sibling is a broken install, not a degrade mode. The
census and revival are scoped to the door's resolved runs root only (the #58
write-verb law: a run found solely under a foreign root is read-only from
here, exactly as `wait` refuses to respawn it). Revival mirrors act_wait's
scope: failed/stopped/done/partial are verdicts, not orphaned work. Every hook
is fail-open; a watchdog that cannot arm must never block a run. Bound to the
door's wfcommon via bind(), like orphan_watch.
"""
import fcntl
import importlib.util
import json
import os
import time
from pathlib import Path

# Terminality has ONE home: the door's predicate (`_COMMON.run_is_terminal`,
# wfcommon.RUN_TERMINAL). Nothing is mirrored here — `partial` is a committed
# verdict (est-3acn), never orphaned work, and that law rides the shared set.

REDRIVE_NAME = "redrive.request"
REDRIVE_TTL_S = 3600.0
NOTICE = "This notice grants no new scope and revokes no existing authority."

_COMMON = None

# Install law: cron_bridge and wake_native are REQUIRED at import, because this
# module is the tick's own bootstrap — `ensure_tick()` must work before any door
# binds its wfcommon (the door arms through a freshly loaded copy), so these two
# cannot route through wfcommon.load_sibling, which needs a bound common first.
# One local loader states their failure law once: a broken pack fails HERE, at
# import, never as a silent no-arm later.
def _eager(name, alias):
    spec = importlib.util.spec_from_file_location(
        alias, Path(__file__).resolve().parent / name)
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod

_BRIDGE = _eager("cron_bridge.py", "_hw_cron_bridge")
_WAKE = _eager("wake_native.py", "_hw_watchdog_wake_native")


def bind(common):
    global _COMMON
    _COMMON = common
    # The bridge loads before any wfcommon exists (this module's spec dance) and
    # the host's plugin namespace never puts the plugin dir on sys.path: hand it
    # the door's common so its sibling lookups never fall back to a bare import.
    _BRIDGE.bind(common)


def ensure_tick(core_config=None):
    """Arm the singleton through cron_bridge (find-by-name first, create only
    when absent). Adapter shape only - the lifecycle laws live once, in
    cron_bridge. Degrades honestly to armed:false on a core-less host."""
    jid = _BRIDGE.ensure_tick(core_config)
    if jid is None:
        return {"armed": False, "reason": "core cron not importable"}
    return {"armed": True, "id": jid}


def teardown_tick():
    """Delete the tick job (never disable); False when absent."""
    return bool(_BRIDGE.teardown_tick())


def _load_door():
    """Standalone door load for the cron subprocess (same by-path bootstrap
    the tests and the core plugin loader use; stdlib-only, no core needed)."""
    return _eager("__init__.py", "_hw_watchdog_door")


_WAKE_APPEND = None


def _wake_funnel():
    """The ONE wake.jsonl append funnel: wf.py's `_wake_append`, bound lazily
    by-path (the same sibling law as _load_door; lazy so a tick that never
    reaps never pays the runner's import). Routing the reap receipt through
    the funnel gives every ledger row the shared schema stamp, the `key`
    read-compat alias, bearer redaction, and the never-raises record-write
    law — this module must not keep its own slice of the append."""
    global _WAKE_APPEND
    if _WAKE_APPEND is None:
        _WAKE_APPEND = _COMMON.load_sibling(
            Path(__file__).resolve().parent / "wf.py", "_hw_watchdog_wf",
            required=True, memo=False)
    return _WAKE_APPEND._wake_append


# ---------- reap scene ----------

def append_event(r, event, **fields):
    """PUBLIC watchdog event emitter (the door calls it for the watchdog
    ledger rows it consumes: redrive_consumed, grant_ledger_reset). Diagnostics
    only, so an event-write OSError is swallowed at this call site."""
    try:
        _COMMON.append_event(r, event, **fields)
    except OSError:
        pass


def _corpse_pid(r):
    """The dead holder's pid as `wf.pid` still claims it, or None."""
    pid = _COMMON.runner_pid(r)
    return pid if pid is not None and pid > 0 else None


def _lost_lanes(r):
    """The node records claiming a running child - the lanes the death cut
    off. The record is the evidence; its bytes are never rewritten here (the
    door's reaper owns interruption receipts)."""
    out = []
    try:
        for p in sorted((Path(r) / "nodes").glob("*.json")):
            rec = _COMMON.jload(p)
            if isinstance(rec, dict) and rec.get("status") == "running":
                out.append(p.stem)
    except OSError:
        pass
    return out


def _wake_ids(r):
    """tids of SETTLED wake rows — the same law the runner's ledger applies:
    a row settles on an explicit delivered that is True-or-None; a
    delivered:False row is try-later and does NOT dedupe a re-drive
    (bd_2026-11-13-efps). Pre-fix every id settled, so a reap wake whose
    delivery failed wrote its row, was 'deduped' on every later tick, and
    never re-drove — the watchdog had exactly the dead-drop the rail lost.
    Rows predating the delivered field keep deduping (a legacy row settles
    nothing new; re-noticing a landed transition costs one idempotent turn,
    re-noticing a never-attempted one costs a row)."""
    ids = set()
    try:
        for line in (Path(r) / "wake.jsonl").read_text(errors="replace").splitlines():
            try:
                row = json.loads(line)
            except ValueError:
                continue
            if (isinstance(row, dict) and row.get("id")
                    and (row.get("delivered") is not False
                         or "delivered" not in row)):
                ids.add(row["id"])
    except OSError:
        pass
    return ids


def _notify_reap(r, pid, lanes, plan):
    """The owner wake for one death scene (E23). One row per scene, deduped
    by the scene's tid; fail-open everywhere - a watchdog that cannot reach
    the gateway still re-drove the run and said so on the record. Returns
    "delivered" / "recorded" / "deduped" / "failed"."""
    try:
        meta = _COMMON.jload(Path(r) / "run.json") or {}
        owner = meta.get("owner") or {}
        sid = owner.get("session_id")
        tid = f"{Path(r).name}|runner.reaped|{pid}"
        if tid in _wake_ids(r):
            return "deduped"
        text = (f"Workflow `{Path(r).name}`: the runner died (pid {pid}). "
                f"Lanes that lost it: "
                f"{', '.join(lanes) if lanes else 'none claimed a live child'}. "
                f"Re-drive plan: {plan} {NOTICE}")
        rec = {"ts": _COMMON.now_iso(), "event": "runner.reaped", "run_id": Path(r).name,
               "owner": owner, "id": tid, "text": text, "delivered": False}
        if not sid:
            rec["error"] = "no owner session"
        else:
            try:
                home = _COMMON.run_launch_home(r, meta) or _COMMON.hermes_home()
                out = _WAKE.deliver(sid, text, tid, home)
                rec["delivered"] = isinstance(out, dict) and out.get("outcome") == "delivered"
                if not rec["delivered"]:
                    rec["error"] = (f"native {out.get('outcome')}: {out.get('reason', '')}"
                                    if isinstance(out, dict) else "native: bad receipt")
            except Exception as exc:
                rec["error"] = f"wake-prep: {type(exc).__name__}"
        if not _wake_funnel()(Path(r), rec):
            # x112 review: the funnel reports the write outcome — no row, no
            # 'recorded'. Main returned 'failed' here; honest degradation.
            return "failed"
        return "delivered" if rec["delivered"] else "recorded"
    except Exception:
        return "failed"


# ---------- one-shot continuations (self-expiring) ----------

def _epoch_num(x):
    """The bool-excluding epoch predicate, minted once: a JSON epoch is an
    int/float; true/false masquerading as a number is not honoured."""
    return isinstance(x, (int, float)) and not isinstance(x, bool)


def _redrive_ttl_s():
    e = os.environ.get("WF_REDRIVE_TTL_S", "").strip()
    if e:
        try:
            v = float(e)
            if v > 0:
                return v
        except ValueError:
            pass
    return REDRIVE_TTL_S


def _write_json_atomic(p, obj):
    """Publish atomically; watchdog hooks fail open on filesystem errors."""
    try:
        _COMMON.record_io.write(p, json.dumps(obj))
        return True
    except OSError:
        return False


def _schedule_redrive(r, reason):
    """The scheduled re-drive: a one-shot continuation with a fixed expiry.
    A refresh inside the window counts tries only - it never extends the
    deadline, so a continuation cannot outlive its TTL by being patted."""
    p = Path(r) / REDRIVE_NAME
    row = _COMMON.jload(p)
    now = time.time()
    if not (isinstance(row, dict) and _epoch_num(row.get("expires_at"))):
        row = {"at": now, "expires_at": now + _redrive_ttl_s(),
               "reason": reason, "tries": 1}
        append_event(r, "watchdog.redrive_scheduled", at=now,
                      expires_at=row["expires_at"], reason=reason)
    else:
        row["tries"] = int(row.get("tries") or 0) + 1
    _write_json_atomic(p, row)


def _drop_redrive(r):
    try:
        (Path(r) / REDRIVE_NAME).unlink()
    except OSError:
        pass


def _expired_redrive(r):
    """Enforce the expiry the receipt itself carries: past-due means gone,
    with the enforcement on the event record. An unparseable expiry is a
    corrupt receipt - equally not honoured."""
    row = _COMMON.jload(Path(r) / REDRIVE_NAME)
    if not isinstance(row, dict):
        return False
    exp = row.get("expires_at")
    if isinstance(exp, (int, float)) and not isinstance(exp, bool) and exp > time.time():
        return False
    _drop_redrive(r)
    at = row.get("at")
    append_event(r, "watchdog.redrive_expired", reason=row.get("reason"),
                  age_s=round(time.time() - float(at), 1) if isinstance(at, (int, float)) else None)
    return True


# ---------- holders-dead corpse pruning ----------

def _prune_run_corpses(r, st):
    """One run dir, one tick: a terminal verdict over a not-live runner makes
    `wf.pid` a corpse and any pending continuation moot."""
    removed = []
    if _COMMON.run_is_terminal(st["status"]) and not st.get("runner_live"):
        try:
            (Path(r) / "wf.pid").unlink()
            removed.append(str(Path(r) / "wf.pid"))
        except OSError:
            pass
        _drop_redrive(r)
    return removed


def _prune_lanes(states):
    """The holders-dead rule on the lane registry: an entry survives while its
    run can still run. Terminal-over-dead and dir-gone (the door's own
    orphaned class) are pruned; anything else - including a run under a root
    this census does not write to (#58 read-only) - is left for its holder.
    Under the entry's own lock, re-read after claiming it, so a concurrent
    relaunch (which rewrites the entry) is never clobbered."""
    removed = []
    # resolved-first pair from the ONE constructor; a launch-half failure still
    # leaves the resolved root (the tick must not die over the twin).
    primary = Path(_COMMON.runs_root())
    try:
        roots = [Path(r) for r in _COMMON.runs_root_list(primary)]
    except Exception:
        roots = [primary]
    for root in roots:
        for p in sorted((root / "lanes").glob("*.json")):
            lock = p.with_suffix(".lock")
            try:
                fd = os.open(lock, os.O_CREAT | os.O_RDWR, 0o644)
            except OSError:
                continue
            prune = False
            try:
                try:
                    fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
                except OSError:
                    continue                       # a writer holds this entry right now
                entry = _COMMON.jload(p)
                rid = entry.get("run_id") if isinstance(entry, dict) else None
                if not rid:
                    prune = True                   # an entry with no claim is already a corpse
                elif rid in states:
                    prune = (_COMMON.run_is_terminal(states[rid]["status"])
                             and not states[rid].get("runner_live"))
                elif not (root / str(rid)).is_dir() and not (roots[0] / str(rid)).is_dir():
                    prune = True                   # orphaned: a claim whose run dir is gone
                if prune:
                    try:
                        p.unlink()
                        removed.append(str(p))
                    except OSError:
                        pass
            finally:
                try:
                    fcntl.flock(fd, fcntl.LOCK_UN)
                except OSError:
                    pass
                os.close(fd)
    return removed


# ---------- per-generation grant reset (P40) ----------

def _advance_grant_generation(r):
    """P40: expire the old grants without rewriting the runner's journal.

    Serialize the monotone epoch on the existing runner lock. A tick with a
    stale census cannot revoke the grants of a runner already admitted, and
    two door/watchdog revivers cannot race two resets over the same snapshot.
    The lock is released BEFORE spawn (the successor must be able to admit).
    Return the old effective grants for the existing event/response contract.
    """
    r = Path(r)
    window = r / _COMMON.RETRY_WINDOW_FILE
    if not window.is_file():
        return None
    lock = r / "runner.lock"
    try:
        with lock.open("a+b") as guard:
            fcntl.flock(guard, fcntl.LOCK_EX | fcntl.LOCK_NB)
            # A lock heal may have replaced the path between open and flock.
            if not os.path.samestat(os.fstat(guard.fileno()), lock.stat()):
                return None
            generation = _COMMON.retry_window_generation(r)
            rows = _COMMON.jload(window)
            if not isinstance(rows, dict):
                return None
            previous = {}
            for key, raw in rows.items():
                entry = _COMMON.retry_window_entry(raw, generation)
                attempts = entry.get("attempts") if isinstance(entry, dict) else None
                if type(attempts) is int and attempts > 0:
                    previous[key] = attempts
            if previous:
                _COMMON.record_io.write(r / _COMMON.RETRY_WINDOW_GEN, str(generation + 1))
                return previous
    except OSError:
        pass                            # live holder or filesystem fault: don't revoke
    return None


def _admission_broker_signal():
    """The W0 admission-door read at tick time (est-ilnvx): (red?, signal).
    Red means the create rate is convoying — respawns DEFER to the next tick.
    This is the structural fix for the synchronized-respawn class
    (est-7hj8o/est-2o8uo/est-9c5wf): a watchdog that revives every dead runner
    in one tick re-does to the gateway exactly what the fleet night did. Green,
    unknown, and the WORKFLOW_DOOR=off hatch all pass — fail-open, every hook
    in this module."""
    try:
        if str(os.environ.get("WORKFLOW_DOOR", "on")).strip().lower() == "off":
            return False, "off"
        if _COMMON is None:
            return False, "unknown"
        sig = _COMMON.admission_broker_view(_COMMON.admission_broker_ledger_path()).get("signal")
        return sig == "red", sig
    except Exception:
        return False, "unknown"


#: est-pz7hm: the follow-up's own bounded pass per tick (shorter than the
#: door's 12 s — one tick is a beat, the bound is the record's 15 minutes).
TURN_CANCEL_FOLLOW_BUDGET_S = 5.0
_TURN_FOLLOW_DONE = ("settled", "revived_settled", "stale")


def _same_home(a, b):
    """Resolved-home equality for the record owner check (never raises)."""
    try:
        return (os.path.normcase(str(Path(a).expanduser().resolve()))
                == os.path.normcase(str(Path(b).expanduser().resolve())))
    except Exception:
        return os.path.normcase(str(a)) == os.path.normcase(str(b))


def _follow_turn_cancels(r, now=None):
    """One tick's pass over a run's persisted cancel follow-up (est-pz7hm).

    The runner is gone and a bounded cancel pass left turns running (a turn
    inside a long tool call outlives the budget). Every tick asks again, with
    each entry fenced to the EXACT generation the stop saw, until the turn is
    over or the record's bound (15 min from its first write) passes. One event
    per result; a turn that settled, or a session whose generation moved
    (started again for something else), is dropped — never touched again. The
    record is removed when nothing remains, and the cron job stays armed while
    any record is pending (`pending_follow`).

    A tick of another profile (the tick is also armed in profiles whose
    `settings.runs_root` points at the shared root) must NOT mint its ticket
    under that profile's HERMES_HOME — it leaves the record to the profile
    named by `doc["home"]`.

    state.db is read first (one read-only connection): a turn whose admission
    is terminal and has no live admission/worker row is settled without a
    slow gateway `session.resume` each; a moved `runtime_generation` is stale
    without touching the session. Each result is written to the persisted
    report as soon as it is known, so status clears inside the tick, not
    after a whole 24-session pass."""
    doc = _COMMON.turn_cancel_follow(r)
    if not isinstance(doc, dict):
        return None
    doc_home = doc.get("home")
    if doc_home:
        try:
            own_home = _COMMON.hermes_home()
        except Exception:
            own_home = None
        if own_home is not None and not _same_home(doc_home, own_home):
            return None
    now = time.time() if now is None else now
    sessions = [s for s in (doc.get("sessions") or [])
                if isinstance(s, dict) and isinstance(s.get("session_id"), str)
                and s["session_id"] and isinstance(s.get("generation"), int)
                and not isinstance(s.get("generation"), bool)]
    unfenced = [dict(s) for s in (doc.get("unfenceable") or [])
                if isinstance(s, dict) and isinstance(s.get("session_id"), str)
                and s["session_id"]]
    if not sessions and not unfenced:
        _COMMON.drop_turn_cancel_follow(r)
        return None
    exp = doc.get("expires_at")
    if not (_epoch_num(exp) and float(exp) > now):
        _COMMON.drop_turn_cancel_follow(r)
        created = doc.get("created_at")
        append_event(r, "watchdog.turn_cancel_expired", why=doc.get("why"),
                     turns=[s.get("title") or s["session_id"] for s in sessions + unfenced],
                     age_s=round(now - float(created), 1) if _epoch_num(created) else None)
        return {"expired": [s.get("title") or s["session_id"] for s in sessions + unfenced]}
    home = doc.get("home") or _COMMON.hermes_home()
    remaining, results = [], []
    # Cheap truth first: state.db turn state (read-only, one connection).
    try:
        states = _COMMON.session_turn_states(
            [{"session_id": s["session_id"], "generation": s["generation"]}
             for s in sessions], home) or {}
    except Exception:
        states = {}
    to_dial = []
    for s in sessions:
        st = states.get(s["session_id"])
        if st == "moved":
            row = {"title": s.get("title"), "session_id": s["session_id"],
                   "node": s.get("node"), "generation": s["generation"],
                   "outcome": "stale", "reason": "generation_moved"}
        elif st == "done":
            row = {"title": s.get("title"), "session_id": s["session_id"],
                   "node": s.get("node"), "generation": s["generation"],
                   "outcome": "settled", "reason": "state_db_idle"}
        else:
            to_dial.append(s)
            continue
        results.append(row)
        append_event(r, "watchdog.turn_cancel_follow", **row)
        # status reads the persisted report (turn_cancel.json): write each
        # settled session down as soon as it is known.
        _COMMON.turn_cancel_settle(r, [row])
    if to_dial:
        entries = [{"session_id": s["session_id"], "title": s.get("title"),
                    "node": s.get("node"), "generation": s["generation"]} for s in to_dial]
        try:
            reports = _WAKE.cancel_attempts(entries, Path(home),
                                            budget_s=TURN_CANCEL_FOLLOW_BUDGET_S) or {}
        except Exception as exc:
            # Never raises by contract; an import-level fault still says so.
            reports = {"endpoint": None, "sessions": [], "error": type(exc).__name__}
        got = {s.get("session_id"): s for s in (reports.get("sessions") or [])
               if isinstance(s, dict) and s.get("session_id")}
        for s in to_dial:
            rep = got.get(s["session_id"]) or {}
            outcome = rep.get("outcome") or "not_dialled"
            reason = rep.get("reason") or ("no_endpoint" if reports.get("endpoint") is False else None)
            row = {"title": s.get("title"), "session_id": s["session_id"], "node": s.get("node"),
                   "generation": s["generation"], "outcome": outcome, "reason": reason}
            results.append(row)
            append_event(r, "watchdog.turn_cancel_follow", **row)
            # Write each proved outcome as soon as the pass returns it, so a
            # later crash/timeout cannot throw away an earlier settled row.
            _COMMON.turn_cancel_settle(r, [row])
            if outcome not in _TURN_FOLLOW_DONE:
                remaining.append(dict(s))
    # A session that cannot be fenced (no generation on the report, no open
    # state.db row) is NEVER dialled; it is named in an event once and kept,
    # and turn_cancel_done is never written over it (HOLD 2026-12-24).
    for s in unfenced:
        if not s.get("notified"):
            append_event(r, "watchdog.turn_cancel_unfollowed", title=s.get("title"),
                         session_id=s.get("session_id"), node=s.get("node"),
                         reason=s.get("reason") or "no_generation")
            s["notified"] = True
    attempts = int(doc.get("attempts") or 0) + 1
    if not remaining and not unfenced:
        _COMMON.drop_turn_cancel_follow(r)
        append_event(r, "watchdog.turn_cancel_done", why=doc.get("why"), attempts=attempts)
    else:
        new = dict(doc)
        new.update({"sessions": remaining, "unfenceable": unfenced,
                    "attempts": attempts, "last_at": now})
        _COMMON.save_turn_cancel_follow(r, new)
    return {"results": results, "remaining": len(remaining) + len(unfenced),
            "unfollowed": len(unfenced)}


def tick(door=None):
    """One watchdog tick: census the resolved root, revive dead-runner runs
    (loudly: the owner of a death scene wakes naming pid, lanes, plan), prune
    holders-dead corpses, then keep the job iff the active set is non-empty
    (self-delete at drain). A red admission door (est-ilnvx) defers every
    respawn to the next tick — the census and the prune still run."""
    if door is None:
        door = _load_door()
    if _COMMON is None:
        bind(door._common)
    scanned = _COMMON.iter_run_dirs([_COMMON.runs_root()])
    lock_states = _COMMON.runner_lock_states(scanned)
    active, revived, wakes, pruned = 0, [], [], []
    broker_red, broker_sig = _admission_broker_signal()
    deferred = 0
    states = {}
    follows, pending_follow = [], 0
    for r in scanned:
        st = door.run_state(r, telemetry=False, lock_state=lock_states.get(r))
        if not st:
            continue
        # est-pz7hm: a stop/kill whose bounded cancel left a turn running leaves
        # a follow-up; with no live runner, THIS tick is what keeps asking.
        corpse_pid = None
        if not st.get("runner_live"):
            # est-cs51w: the death scene's pid is the one THIS reading names —
            # an amend that boots a new runner rewrites wf.pid, and the wake
            # must name the corpse, never the newcomer.
            corpse_pid = _corpse_pid(r)
            _fol = _follow_turn_cancels(r)
            if _fol:
                pending_follow += 1
                follows.append({"run": r.name, **_fol})
                # est-cs51w: that pass is budget-bound (it dials sessions), so
                # an amend can start a new runner while it runs. Judge the
                # death on a FRESH read with its own lock probe: a live
                # newcomer is not a corpse and must not be respawned,
                # grant-reset or woken over.
                st = door.run_state(r, telemetry=False,
                                    lock_state=_COMMON.runner_lock_state(r))
                if not st:
                    continue
        # One valid state in the map, written after both guards: the fresh read
        # is the only truth, and a run whose directory/graph vanished mid-pass
        # stays out of it (a stored None crashes _prune_lanes; review 1477).
        states[r.name] = st
        if _COMMON.run_is_terminal(st["status"]):
            pruned += _prune_run_corpses(r, st)
            # a terminal run's unsettled end-command claim (settings.end_command)
            # is settled here too: the tick is the sweep a dead end gets when no
            # runner boots again (off setting = the sweep finds nothing).
            try:
                _COMMON.end_command_sweep(r)
            except Exception:
                pass
            continue
        active += 1
        # Revival follows the module's TICK scope (the same as act_wait).
        if not _COMMON.dead_runner_candidate(st):
            continue
        if broker_red:
            # est-ilnvx: red defers the respawn to the next tick. Nothing is
            # consumed — the redrive continuation stays on disk, the death
            # scene receipts stand; the run simply remains honest orphaned
            # work for one more beat. A watchdog that revives everything at
            # once re-creates the fleet-night shape wholesale at the gateway.
            deferred += 1
            append_event(r, "watchdog.respawn_deferred", signal=broker_sig)
            continue
        _expired_redrive(r)                        # the continuation expires itself, receipts enforce
        pid = corpse_pid if corpse_pid is not None else _corpse_pid(r)
        lanes = _lost_lanes(r)
        if st.get("runner_lock") == "wedged":
            # Same single safety authority as the wait path: the heal refuses
            # on a live holder or a legacy lease shape; a refused heal falls
            # through to the honest status answer, never a false respawn.
            if _COMMON.heal_wedged_runner_lock(r).get("reason") != "healed":
                _schedule_redrive(r, "wedged runner lock: heal refused")
                continue
            st = door.run_state(r, telemetry=False)
            if not st:
                # Review 1477 follow-up: same one-valid-state guard as the
                # post-follow read above. The pre-heal reading is superseded;
                # a run whose directory/graph vanished between the heal and
                # this read stays out of the map (a stored None crashes
                # _prune_lanes, and a stale pre-heal state is not the truth
                # this tick acts on).
                states.pop(r.name, None)
                continue
            states[r.name] = st
            if st.get("runner_live") or st.get("status") not in ("pending", "interrupted"):
                continue
        grants = _advance_grant_generation(r)               # P40: grants die with their generation
        door._respawn_runner(r)                       # (before the boot: the fresh runner reads it)
        if grants:
            append_event(r, "watchdog.grant_ledger_reset", grants=grants)
        if pid or lanes:
            wakes.append({"run": r.name, "pid": pid, "lanes": lanes,
                          "wake": _notify_reap(
                              r, pid, lanes,
                              "respawned on this watchdog tick; unfinished lanes "
                              "resume from their durable records")})
        _drop_redrive(r)                           # the scheduled re-drive was consumed here
        revived.append(st["run_id"])
    pruned += _prune_lanes(states)
    out = {"active": active, "revived": revived, "wakes": wakes, "pruned": pruned}
    out["door"] = {"signal": broker_sig, "respawns_deferred": deferred}
    out["turn_cancel_follow"] = follows
    out["watchdog"] = (ensure_tick() if (active or pending_follow)
                       else {"removed": teardown_tick()})
    return out


def main():
    """Cron entry (`wf.py tick`, reached through the PR-1 shim): print the
    tick summary - no_agent stdout is the job's whole record - and exit 0
    whenever the tick itself ran."""
    print(json.dumps(tick()))
    return 0
