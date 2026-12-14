"""Orphan-held awareness (docs/orphan-held.md).

A run parked at an operator gate whose OWNER session is dead waits silently forever.
Core fires `on_session_end` / `on_session_finalize` / `agent_loop_stopped` /
`on_session_delete` at the moments "this session will never answer again"; these
observers turn that into a
named state: an index row in `<runs_root>/orphan-held.jsonl`, an advisory
`<run>/orphan_at` marker file, a status flag and `/wf orphans`.

Laws: advisory only (never kills, restarts, resumes or edits a graph); fail-open
everywhere (every public function swallows its own exceptions); stdlib-only.
Overlapping finalizers can share one fresh run.json scan for the same roots.
Only matched owners read the 64-line events tail. No subprocess/network.
Bound to the door's wfcommon via bind() (the door-owned-module hygiene).
"""
import json
import os
import time
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from threading import Event, Lock
from typing import Callable

INDEX_NAME = "orphan-held.jsonl"
TAIL_LINES = 64
_COMMON = None
_RELEASE_EVENTS = {"gate.released", "gate.auto_released", "gate.skipped"}
_COALESCE_S = .008


@dataclass
class _CloseRequest:
    match: Callable
    hook: str
    rows: list = field(default_factory=list)


@dataclass
class _CloseBatch:
    requests: list[_CloseRequest] = field(default_factory=list)
    finished: Event = field(default_factory=Event)


_collect_lock = Lock()
_collecting: dict[tuple[Path, ...], _CloseBatch] = {}


def bind(common):
    global _COMMON
    _COMMON = common


def _now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def enabled():
    """Default ON (`orphan_watch` owner setting; only an explicit false-ish value disables)."""
    if _COMMON is None:
        return True
    try:
        return _COMMON.flag_value(_COMMON.owner_setting("orphan_watch"), default=True)
    except Exception:
        return True


def _roots():
    # resolved-first pair from the ONE constructor; a launch-half failure still
    # leaves the resolved root (this watcher is advisory, never fatal).
    primary = Path(_COMMON.runs_root())
    try:
        return [Path(r) for r in _COMMON.runs_root_list(primary)]
    except Exception:
        return [primary]


def index_path():
    return Path(_COMMON.runs_root()) / INDEX_NAME


# ---------- event tail ----------

def _tail_events(run, n=TAIL_LINES):
    """Last n parseable event dicts of <run>/events.jsonl via the ONE wfcommon
    reader (x222; a truncated/garbled line is skipped)."""
    return _COMMON.tail_events(run, n)


def held_gate(run):
    """The still-open `gate.held` in the events tail -> {gate_id, since, question} or None.
    Open = no later release/auto-release/skip of that gate and no later run.stopped."""
    open_gate = None
    for ev in _tail_events(run):
        name = ev.get("event")
        if name == "gate.held" and ev.get("node"):
            open_gate = {"gate_id": ev["node"], "since": ev.get("ts"), "question": ev.get("question")}
        elif name in _RELEASE_EVENTS and open_gate and ev.get("node") == open_gate["gate_id"]:
            open_gate = None
        elif name == "run.stopped":
            open_gate = None
    return open_gate


# ---------- index ----------

def read_rows(path=None):
    p = Path(path) if path else index_path()
    rows = []
    try:
        text = p.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return rows
    for line in text.splitlines():
        try:
            row = json.loads(line)
        except ValueError:
            continue
        if isinstance(row, dict) and row.get("run_id"):
            rows.append(row)
    return rows


def unrevoked(rows=None):
    """Latest row per (run_id, gate_id) that is not a revoke row, in file order."""
    latest = {}
    for row in (rows if rows is not None else read_rows()):
        latest[(row.get("run_id"), row.get("gate_id"))] = row
    return [r for r in latest.values() if not r.get("revoked")]


def _append(row, path=None):
    p = path if path is not None else index_path()
    p.parent.mkdir(parents=True, exist_ok=True)
    with open(p, "a", encoding="utf-8") as f:
        f.write(json.dumps(row, ensure_ascii=False) + "\n")


MARKER = "orphan_at"


def _marker_path(run):
    return Path(run) / MARKER


def _read_marker(run):
    """The run's orphan fact as {ts, gate_id}, or None.

    Storage (hwsep-tnz w2-34): the fact has its OWN file, never a key inside the
    door's run.json. Two writers with two locking disciplines shared that file —
    the hook took a NON-blocking flock and skipped on contention, the door's amend
    RMW ran outside it — so an amend landing after a stamp dropped the amend's
    metadata and a stamp landing after a revoke resurrected a revoked row. A
    run.json `orphan_at` written by an older door is still READ here (old runs keep
    reporting), but nothing writes it again.
    """
    p = _marker_path(run)
    try:
        raw = p.read_text(encoding="utf-8")
    except OSError:
        raw = None
    if raw is not None:
        try:
            data = json.loads(raw)
        except ValueError:
            data = None
        if isinstance(data, dict):
            return {"ts": data.get("ts"), "gate_id": data.get("gate_id")}
        return {"ts": raw.strip() or None, "gate_id": None}
    common = _COMMON
    if common is None:
        return None
    try:
        meta = common.jload(Path(run) / "run.json", None)
    except Exception:
        meta = None
    if isinstance(meta, dict) and meta.get("orphan_at"):
        return {"ts": meta.get("orphan_at"), "gate_id": None}   # legacy seat
    return None


def _stamp(run, orphan_at, gate_id=None):
    """Write or remove the run's own marker file (orphan_at=None removes).

    No lock and no run.json read-modify-write: the fact owns its path, so a hook
    can never contend with the door's graph lock nor lose the door's metadata.
    `gate_id` binds the fact to the hold it describes — a marker for another gate
    is not this hold (the reader checks).
    """
    run = Path(run)
    p = _marker_path(run)
    if orphan_at is None:
        try:
            p.unlink()
        except OSError:
            pass
        return True
    tmp = run / f"{MARKER}.{os.getpid()}.tmp"
    tmp.write_text(json.dumps({"ts": orphan_at, "gate_id": gate_id}), encoding="utf-8")
    os.replace(tmp, p)
    return True


# ---------- the observers ----------

def session_matches(owner_sid, key):
    """Conservative fuzzy match: equal, or `key` ends with the id after a separator
    (gateway session keys are composite, the id is the suffix). Short ids never suffix-match."""
    if not owner_sid or not key:
        return False
    owner_sid, key = str(owner_sid), str(key)
    if key == owner_sid:
        return True
    return (len(owner_sid) >= 8 and key.endswith(owner_sid)
            and key[-len(owner_sid) - 1] in ":_-/|")


def _mark_batch(roots, requests):
    common = _COMMON
    if common is None:
        return
    path = roots[0] / INDEX_NAME
    existing = {(r.get("run_id"), r.get("gate_id")) for r in unrevoked(read_rows(path))}
    for run in common.iter_run_dirs(roots):
        try:
            meta = common.jload(run / "run.json", None)
            if not isinstance(meta, dict) or meta.get("status") not in (None, "running", "held"):
                continue
            sid = (meta.get("owner") or {}).get("session_id")
            request = next((r for r in requests if sid and r.match(sid)), None)
            if request is None:
                continue
            gate = held_gate(run)
            if not gate or (run.name, gate["gate_id"]) in existing:
                continue
            row = {"ts": _now(), "run_id": run.name, "gate_id": gate["gate_id"],
                   "session_id": sid, "hook": request.hook, "since": gate.get("since"),
                   "question": gate.get("question")}
            _append(row, path)
            existing.add((run.name, gate["gate_id"]))
            _stamp(run, row["ts"], gate["gate_id"])
            request.rows.append(row)
        except Exception:
            continue


def _collect_close(roots, request):
    with _collect_lock:
        batch = _collecting.get(roots)
        leader = batch is None
        if batch is None:
            batch = _collecting[roots] = _CloseBatch()
        batch.requests.append(request)
    if not leader:
        batch.finished.wait()
        return
    try:
        time.sleep(_COALESCE_S)
        with _collect_lock:
            del _collecting[roots]
        # Only calls that arrived before this scan can share it. A late call
        # needs a fresh scan even if the older one is still running.
        _mark_batch(roots, batch.requests)
    finally:
        with _collect_lock:
            if _collecting.get(roots) is batch:
                del _collecting[roots]
        batch.finished.set()


def mark_session(match, hook):
    """Mark orphan-held runs for the matching owner. Returns rows appended; never raises."""
    request = _CloseRequest(match, hook)
    try:
        if enabled():
            roots = tuple(_roots())
            if hook == "on_session_finalize":
                _collect_close(roots, request)
            else:
                _mark_batch(roots, [request])
    except Exception:
        pass
    return request.rows


def _truthy(v):
    return bool(v) and str(v).lower() not in ("0", "false", "none")


def on_session_end(session_id=None, interrupted=None, turn_exit_reason=None, **_):
    """on_session_end fires after EVERY turn, not only at session death: a normally
    completed turn of a live session that parked a gate must NOT be marked. Only an
    interrupted turn (or an abort-shaped exit reason) means the session stopped answering."""
    try:
        reason = str(turn_exit_reason or "").lower()
        if not (_truthy(interrupted) or any(w in reason for w in ("interrupt", "abort", "shutdown", "cancel"))):
            return None
        if session_id:
            mark_session(lambda s: s == session_id, "on_session_end")
    except Exception:
        pass
    return None


def on_session_finalize(session_id=None, old_session_id=None, **_):
    """True session boundary (shutdown, /new, /reset). When a rotation carries old_session_id
    the OLD id is the dead one (session_id is its live successor)."""
    try:
        dead = old_session_id or session_id
        if dead:
            mark_session(lambda s: s == dead, "on_session_finalize")
    except Exception:
        pass
    return None


def on_agent_loop_stopped(session_key=None, **_):
    try:
        if session_key:
            mark_session(lambda s: session_matches(s, session_key), "agent_loop_stopped")
    except Exception:
        pass
    return None


def on_session_delete(session_id=None, deleted_ids=None, **_):
    """on_session_delete (core v0.22.5, upstream ee3ce9a4d9) fires ONCE per committed
    session-row delete: single, bulk (`deleted_ids` carries the full set whenever the
    count differs from 1), empty-sweep, prune and ghost-prune. No end/finalize signal
    ever follows a deleted row, so without this a gateway-deleted owner's parked gates
    hold their claim forever. Mark the deleted id and every deleted_ids member; the
    floor core ignores the unknown-name registration (no requires_hermes bump)."""
    try:
        dead = set()
        if isinstance(session_id, str) and session_id:
            dead.add(session_id)
        if isinstance(deleted_ids, (list, tuple)):
            dead.update(x for x in deleted_ids if isinstance(x, str) and x)
        if dead:
            ids = tuple(sorted(dead))
            mark_session(lambda s: s in ids, "on_session_delete")
    except Exception:
        pass
    return None


HOOKS = {"on_session_end": on_session_end,
         "on_session_finalize": on_session_finalize,
         "agent_loop_stopped": on_agent_loop_stopped,
         "on_session_delete": on_session_delete}


# ---------- read side + revoke ----------

def revoke_run(run_id, reason, by=None):
    """Append revoke rows for every unrevoked orphan row of run_id and drop the marker.

    Returns the number revoked. Never raises. The revoke ROW is the authority: it
    outranks a marker (or a legacy run.json stamp) written later by a hook that was
    already in flight, so a revoked run can never read orphan-held again (w2-34).
    """
    n = 0
    try:
        for row in unrevoked():
            if row.get("run_id") != run_id:
                continue
            _append({"ts": _now(), "run_id": run_id, "gate_id": row.get("gate_id"),
                     "session_id": row.get("session_id"), "revoked": True,
                     "reason": reason, "by": by})
            n += 1
        for root in _roots():
            _stamp(root / run_id, None)
    except Exception:
        pass
    return n


def status_info(run, state, observer_sid=None):
    """For act_status: {gate_id, since} when this run is orphan-held, else None.

    A DIFFERENT live observer session revokes (re-attach) and sees no flag. Three
    guards make the answer bind to the CURRENT hold (w2-34): the marker must name
    this held gate (a marker for another gate describes an earlier hold), a revoke
    row for this gate newer than the marker wins (a late hook cannot resurrect a
    revoked status), and a legacy run.json stamp is honoured only when no revoke
    row exists — old runs keep reporting, revoked ones stay revoked.
    """
    try:
        fact = _read_marker(run)
        if not fact:
            return None
        hg = (state or {}).get("held_gate") or {}
        if (state or {}).get("status") != "held" or not hg.get("id"):
            return None
        if fact.get("gate_id") and fact["gate_id"] != hg.get("id"):
            return None
        meta = None
        if _COMMON is not None:
            meta = _COMMON.jload(Path(run) / "run.json", None)
        owner = ((meta or {}).get("owner") or {}).get("session_id")
        if observer_sid and owner and observer_sid != owner:
            revoke_run(Path(run).name, "reattach", by=observer_sid)
            return None
        name = Path(run).name
        live = [r for r in unrevoked()
                if r.get("run_id") == name and r.get("gate_id") == hg.get("id")]
        if live:
            since = live[0].get("since") or live[0].get("ts") or fact.get("ts")
            return {"gate_id": hg.get("id"), "since": since}
        stamp = str(fact.get("ts") or "")
        for row in read_rows():
            if (row.get("revoked") and row.get("run_id") == name
                    and row.get("gate_id") == hg.get("id")
                    and str(row.get("ts") or "") >= stamp):
                return None
        return {"gate_id": hg.get("id"), "since": fact.get("ts")}
    except Exception:
        return None


def render_orphans():
    """`/wf orphans` text: unrevoked rows still worth showing."""
    try:
        rows = unrevoked()
    except Exception:
        rows = []
    if not rows:
        return "No orphan-held runs."
    lines = [f"Orphan-held runs ({len(rows)}) — owner session ended while the run waits at a gate:"]
    for r in rows:
        q = r.get("question")
        lines.append(f"- {r.get('run_id')} gate `{r.get('gate_id')}` since {r.get('since') or r.get('ts')}"
                     f" (owner {r.get('session_id')}, seen by {r.get('hook')})"
                     + (f": {q}" if q else ""))
    lines.append("Answer: `workflow release run_id=<id> gate_id=<gate> answer=…` · "
                 "or `workflow stop run_id=<id>` · a new session's `wait`/`status` re-attaches.")
    return "\n".join(lines)
