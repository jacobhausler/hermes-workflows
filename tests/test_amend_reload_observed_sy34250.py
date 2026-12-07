"""est-sy342.50 — the applied-amend reply must OBSERVE the reload it causes.

Field (run 20261206-170731-lap-6, six of six plus a seventh): the runner
hot-reloaded every applied amend within one second (events.jsonl pairs
graph.amended -> graph.reloaded at the same or next second), yet every reply
answered "live-runner consume NOT observed inside the handoff window". The
door's observation only watched runner DEATH; a hot reload keeps the runner
alive, so consumption at the scheduler pass head was never observable.

The law this row pins: the door waits for ITS OWN consumption evidence — a
graph.reloaded event appended at-or-after its graph.amended (file-order, so a
same-second reload counts and a prior cycle's line does not) — and the event
must NAME the graph.json bytes the load actually read (sha256[:16], stamped by
the loader): an in-flight reload of pre-amend bytes that logs late is NOT the
reload this amend caused. Bounded by one scheduler tick plus margin
(WORKFLOW_AMEND_RELOAD_WAIT_S retimes the bound; a non-finite value is
parser-rejected — the deadline stays finite). It answers 'observed' carrying
the event's timestamp when it saw its own line — including the consumed path
(runner reloaded, then exited inside the grace) — and keeps today's honest
not-observed copy only when the bound really passed.

Pure door test, liveness faked by call sequence (the #83v pattern), respawn
captured, no network. Stdlib only.
"""
import hashlib, importlib, json, os, sys, tempfile, threading, time
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
BUILD = HERE.parent
sys.path.insert(0, str(BUILD))

_tmp = tempfile.TemporaryDirectory(prefix=".tmp-sy34250-", dir=HERE)
HOME = Path(_tmp.name)
os.environ["HERMES_HOME"] = str(HOME)
os.environ["WF_RUNS_ROOT"] = str(HOME / "workflows")
os.environ["WORKFLOW_AMEND_RELOAD_WAIT_S"] = "0.6"
(HOME / "config.yaml").write_text(
    "model:\n  default: seat-model-a\n  aliases:\n"
    "    tier-mid: synth/synth-model-b\n    tier-top: synth/synth-model-c\n")

door = importlib.import_module("__init__")
import wf_test_isolation as _iso; _iso.install(door)  # pin settings.runs_root

door._CTX = type("Ctx", (), {"get_config": lambda self, k, d=None:
    {"worker": "seat-model-a", "manager": "tier-mid", "frontier": "tier-top"} if k == "models" else d})()
door._ping_route_once = lambda p, m: {"liveness": "unknown"}   # no network
RESPAWN = []
door._respawn_runner = lambda r: RESPAWN.append(Path(r).name)

RUNS = Path(os.environ["WF_RUNS_ROOT"])
FAILS = []
def check(name, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + name + (f"  [{detail}]" if detail and not cond else ""))
    if not cond:
        FAILS.append(name)

def base_run(rid, pre_reloaded=False):
    """A run with node a committed done; an optional pre-amend graph.reloaded
    line (the stale-cycle trap: it must NEVER be credited to a later amend)."""
    author = {"name": "probe50", "nodes": [
        {"id": "a", "type": "agent", "goal": "g", "model": "manager"}]}
    g = door._common.apply_graph_defaults(author)
    err, _, _ = door._resolve_models(g["nodes"])
    assert err is None, err
    r = RUNS / rid
    (r / "nodes").mkdir(parents=True)
    (r / "graph.json").write_text(json.dumps(g))
    (r / "run.json").write_text(json.dumps({"name": "probe50"}))
    byid = {n["id"]: n for n in g["nodes"]}
    from wfcommon import efp
    (r / "nodes" / "a.json").write_text(json.dumps(
        {"status": "done", "efp": efp(byid, g["nodes"][0]),
         "fp_rule_version": door._common.FP_RULE_VERSION}))
    lines = ['{"ts":"2026-12-06T00:00:00+00:00","event":"run.started"}']
    if pre_reloaded:
        lines.append('{"ts":"2026-12-06T00:00:01+00:00","event":"graph.reloaded"}')
    (r / "events.jsonl").write_text("\n".join(lines) + "\n")
    (r / "runner.lock").touch()
    return r, g

def heal_graph(g):
    ng = json.loads(json.dumps(g))
    ng["nodes"].append({"id": "b", "type": "agent", "goal": "heal",
                        "model": "manager", "after": ["a"]})
    return ng

ALIVE = lambda _r: True   # the live fake runner: hot reload keeps the process
_real_alive = door.runner_alive

# ---- T1: live runner consumes at its boundary — the reply must say OBSERVED --
# The fake runner stands in for the measured shape: at its next scheduler pass
# head it unlinks restart.request and logs graph.reloaded (same second). The
# review round adds the identity rule to the fixture: the event names the
# sha256[:16] of the graph.json bytes the load actually read, and the door
# credits only its own head's sha (T4 is the mismatched-bytes leg).
r, g = base_run("run-observed", pre_reloaded=True)   # stale line must not count
ts = datetime.now(timezone.utc).isoformat(timespec="seconds")
def _consume_soon():
    time.sleep(0.15)
    (r / "restart.request").unlink(missing_ok=True)
    sha = hashlib.sha256((r / "graph.json").read_bytes()).hexdigest()[:16]
    with open(r / "events.jsonl", "a", encoding="utf-8") as f:
        f.write(json.dumps({"ts": ts, "event": "graph.reloaded", "sha": sha}) + "\n")
threading.Thread(target=_consume_soon, daemon=True).start()
setattr(door, "runner_alive", ALIVE)
try:
    out = door.act_amend({"run_id": "run-observed", "graph": heal_graph(g)})
finally:
    setattr(door, "runner_alive", _real_alive)
check("T1 ok + will_rerun echo", out.get("ok") and out.get("will_rerun") == ["b"], out)
check("T1 the reply names the reload as observed",
      "observed" in out.get("applies", "").lower()
      and "not observed" not in out.get("applies", "").lower(), out.get("applies"))
check("T1 the reply carries the graph.reloaded event timestamp",
      ts in out.get("applies", ""), f"{ts} !in {out.get('applies')!r}")
check("T1 the observed copy names the event itself (auditable against events.jsonl)",
      "graph.reloaded" in out.get("applies", ""), out.get("applies"))
check("T1 respawn was NOT claimed (the runner never died)", RESPAWN == [], RESPAWN)

# ---- T2: runner paused past the bound — today's honest not-observed copy ----
r2, g2 = base_run("run-paused")
setattr(door, "runner_alive", ALIVE)   # alive, but never consumes inside the bound
try:
    out2 = door.act_amend({"run_id": "run-paused", "graph": heal_graph(g2)})
finally:
    setattr(door, "runner_alive", _real_alive)
check("T2 paused runner keeps the not-observed wording (bound expired, honest)",
      out2.get("ok") and "not observed inside the handoff window" in out2.get("applies", "").lower()
      and "expected, not observed" in out2.get("hint", ""), out2.get("applies"))
check("T2 the durable write stands regardless", (r2 / "restart.request").exists()
      and '"b"' in (r2 / "graph.json").read_text(), str(r2))

# ---- T3: an inert amend (nothing scheduled to re-run) never grows a wait ----
r3, g3 = base_run("run-inert")
(r3 / "restart.request").write_text("1")   # residue; nothing will re-run
os.environ["WORKFLOW_AMEND_RELOAD_WAIT_S"] = "5"   # would bite if the wait ran
t0 = time.monotonic()
setattr(door, "runner_alive", ALIVE)
try:
    out3 = door.act_amend({"run_id": "run-inert", "graph": g3})   # byte-identical
finally:
    setattr(door, "runner_alive", _real_alive)
    os.environ["WORKFLOW_AMEND_RELOAD_WAIT_S"] = "0.6"
dt = time.monotonic() - t0
check("T3 no will_rerun -> no reload watch (reply within the grace window only)",
      dt < 3.0 and out3.get("will_rerun") == [], f"{dt:.2f}s {out3.get('will_rerun')}")
check("T3 inert copy unchanged", "nothing scheduled to re-run" in out3.get("applies", ""),
      out3.get("applies"))

# ---- T4: a reload OF OTHER BYTES logs late and must NOT be credited ---------
# The review's forced-ordering counterexample (wf.py consume_markers): an
# in-flight reload had ALREADY read the pre-amend graph.json ([a]), paused
# between the read and the event, and logs its graph.reloaded AFTER this
# amend's offset — while the graph it loaded never contained b. The event
# names the sha of the bytes loaded; a line that names different bytes than
# the head this reply wrote is observed-but-not-this-amend: the reply keeps
# the honest not-observed copy for it.
r4, g4 = base_run("run-stale-reload")
_stale_sha = hashlib.sha256((r4 / "graph.json").read_bytes()).hexdigest()[:16]
ts4 = datetime.now(timezone.utc).isoformat(timespec="seconds")
def _consume_stale():
    time.sleep(0.15)
    (r4 / "restart.request").unlink(missing_ok=True)   # the marker is really gone
    with open(r4 / "events.jsonl", "a", encoding="utf-8") as f:
        f.write(json.dumps({"ts": ts4, "event": "graph.reloaded",
                            "sha": _stale_sha}) + "\n")
threading.Thread(target=_consume_stale, daemon=True).start()
setattr(door, "runner_alive", ALIVE)
try:
    out4 = door.act_amend({"run_id": "run-stale-reload", "graph": heal_graph(g4)})
finally:
    setattr(door, "runner_alive", _real_alive)
check("T4 a graph.reloaded naming other bytes is NOT credited as observation",
      out4.get("ok") and "not observed inside the handoff window"
      in out4.get("applies", "").lower(), out4.get("applies"))
check("T4 no timestamp is quoted for an uncredited event",
      ts4 not in out4.get("applies", ""), out4.get("applies"))
check("T4 the durable write stands regardless", (r4 / "graph.json").read_text()
      .count('"b"') == 1 and RESPAWN == [], out4.get("applies"))

# ---- T5: reload happens, runner exits inside the grace — consumed carries ts -
# The verdict's dropped-timestamp leg: the new graph REALLY reloads (event
# names this head's sha), then the runner exits within the handoff window. The
# reply is the consumed copy, and it must still carry the recorded
# graph.reloaded timestamp instead of discarding the observation.
r5, g5 = base_run("run-reload-then-exit")
ALIVE5 = {"v": True}
setattr(door, "runner_alive", lambda _r: ALIVE5["v"])
ts5 = datetime.now(timezone.utc).isoformat(timespec="seconds")
def _consume_then_exit():
    time.sleep(0.15)
    (r5 / "restart.request").unlink(missing_ok=True)
    sha = hashlib.sha256((r5 / "graph.json").read_bytes()).hexdigest()[:16]
    with open(r5 / "events.jsonl", "a", encoding="utf-8") as f:
        f.write(json.dumps({"ts": ts5, "event": "graph.reloaded", "sha": sha}) + "\n")
    ALIVE5["v"] = False   # only after the event is durable: exit follows reload
threading.Thread(target=_consume_then_exit, daemon=True).start()
try:
    out5 = door.act_amend({"run_id": "run-reload-then-exit", "graph": heal_graph(g5)})
finally:
    setattr(door, "runner_alive", _real_alive)
check("T5 reload-then-exit: consumed reply carries the graph.reloaded timestamp",
      out5.get("ok") and "consumed" in out5.get("applies", "").lower()
      and ts5 in out5.get("applies", "") and RESPAWN == [], out5.get("applies"))
check("T5 the consumed copy names the event itself",
      "graph.reloaded" in out5.get("applies", ""), out5.get("applies"))

# ---- T6: the bound is a deadline — a non-finite env value never defeats it ---
# WORKFLOW_AMEND_RELOAD_WAIT_S=inf parsed clean and made the deadline
# unreachable (the watch waits forever for an event that may never come). A
# non-finite value is parser-rejected to the shipped default, the same fail
# direction as garbage; end-to-end the paused-runner reply still lands bounded
# and honest.
os.environ["WORKFLOW_AMEND_RELOAD_WAIT_S"] = "inf"
_v = door._amend_reload_wait_s()
check("T6 'inf' is rejected — the bound falls back to the shipped default",
      _v == door.AMEND_RELOAD_WAIT_S, repr(_v))
os.environ["WORKFLOW_AMEND_RELOAD_WAIT_S"] = "nan"
_v = door._amend_reload_wait_s()
check("T6 'nan' is rejected too", _v == door.AMEND_RELOAD_WAIT_S, repr(_v))
os.environ["WORKFLOW_AMEND_RELOAD_WAIT_S"] = "inf"
r6, g6 = base_run("run-inf-bound")
setattr(door, "runner_alive", ALIVE)   # alive, never consumes
t0 = time.monotonic()
try:
    out6 = door.act_amend({"run_id": "run-inf-bound", "graph": heal_graph(g6)})
finally:
    setattr(door, "runner_alive", _real_alive)
    os.environ["WORKFLOW_AMEND_RELOAD_WAIT_S"] = "0.6"
dt6 = time.monotonic() - t0
check("T6 paused runner under env=inf answers bounded with the honest copy "
      "(held head hangs here — the deadline-defeat red)",
      dt6 < 5.0 and "not observed inside the handoff window"
      in out6.get("applies", "").lower(), f"{dt6:.2f}s {out6.get('applies')}")

# ---- T7: a matching event appended in the append/stat gap is INSIDE the ----
# boundary (review round 2). With an earlier restart marker still pending, the
# runner's reload of the NEW bytes can log between the door's own
# graph.amended line and the boundary stat taken right after it — the shipped
# boundary lands past the event and the reply says NOT observed even though the
# journal pairs amended -> reloaded(matching sha) in order. The pause is
# deterministic here: the fake runner reloads SYNCHRONOUSLY inside the door's
# append_event of graph.amended (the reviewer's "pause the door immediately
# after it appends graph.amended", no thread race).
r7, g7 = base_run("run-gap-order")
(r7 / "restart.request").write_text("1")   # the earlier amend's pending marker
ts7 = datetime.now(timezone.utc).isoformat(timespec="seconds")
_real_append_event = door._common.append_event
def _gap_append(_r, _event, **_kw):
    _real_append_event(_r, _event, **_kw)
    if _event == "graph.amended":
        # the runner consumed the pending marker while the door stood between
        # its event line and its boundary stat — it loaded the NEW bytes.
        _sha7 = hashlib.sha256((Path(_r) / "graph.json").read_bytes()).hexdigest()[:16]
        with open(Path(_r) / "events.jsonl", "a", encoding="utf-8") as f:
            f.write(json.dumps({"ts": ts7, "event": "graph.reloaded",
                                "sha": _sha7}) + "\n")
door._common.append_event = _gap_append
setattr(door, "runner_alive", ALIVE)
try:
    out7 = door.act_amend({"run_id": "run-gap-order", "graph": heal_graph(g7)})
finally:
    setattr(door, "runner_alive", _real_alive)
    door._common.append_event = _real_append_event
check("T7 the boundary cannot skip a matching event appended in the append/stat gap",
      out7.get("ok") and "observed" in out7.get("applies", "").lower()
      and "not observed" not in out7.get("applies", "").lower()
      and ts7 in out7.get("applies", ""), out7.get("applies"))
check("T7 the durable write stands regardless",
      (r7 / "graph.json").read_text().count('"b"') == 1
      and (r7 / "restart.request").exists() and RESPAWN == [], out7.get("applies"))

# ---- T8: a runner that stops emitting the sha is never credited -----------
# The review's real-runner control: the door's OBSERVED claim keys on the
# identity the event names. A graph.reloaded with NO sha field proves a reload
# happened but not of WHICH bytes — the reply must keep the honest not-observed
# copy rather than upgrade an identity-less event to an observation. Same
# synchronous injection as T7, minus the sha.
r8, g8 = base_run("run-no-sha")
ts8 = datetime.now(timezone.utc).isoformat(timespec="seconds")
def _noshi_append(_r, _event, **_kw):
    _real_append_event(_r, _event, **_kw)
    if _event == "graph.amended":
        with open(Path(_r) / "events.jsonl", "a", encoding="utf-8") as f:
            f.write(json.dumps({"ts": ts8, "event": "graph.reloaded"}) + "\n")
door._common.append_event = _noshi_append
setattr(door, "runner_alive", ALIVE)
try:
    out8 = door.act_amend({"run_id": "run-no-sha", "graph": heal_graph(g8)})
finally:
    setattr(door, "runner_alive", _real_alive)
    door._common.append_event = _real_append_event
check("T8 a sha-less graph.reloaded is never OBSERVED (identity-less event, honest copy)",
      out8.get("ok") and "not observed inside the handoff window"
      in out8.get("applies", "").lower() and ts8 not in out8.get("applies", ""),
      out8.get("applies"))

# ---- T9: an undecodable journal row never reaches the operator -----------
# Review round 2: one invalid UTF-8 row appended after graph.amended made the
# text-mode scan raise UnicodeDecodeError OUT OF the watch — after graph.json
# and restart.request were already committed — so the durable reply died on an
# advisory observation. Observation is advisory: the reply still lands
# (not-observed wording), and the durable write is intact. The row arrives at
# +0.1 s, inside the door's grace phase, so it is on disk before the watch's
# first poll (deterministic on either head; the held head raises here).
r9, g9 = base_run("run-garbage-row")
def _garbage_soon():
    time.sleep(0.1)
    with open(r9 / "events.jsonl", "ab") as f:
        f.write(b"\xff\xfe\xfd corrupt-row-not-json\n")
threading.Thread(target=_garbage_soon, daemon=True).start()
raised9 = None
setattr(door, "runner_alive", ALIVE)
try:
    try:
        out9 = door.act_amend({"run_id": "run-garbage-row", "graph": heal_graph(g9)})
    except Exception as e9:
        out9, raised9 = {}, e9
finally:
    setattr(door, "runner_alive", _real_alive)
check("T9 a corrupt row costs the observation, never the reply (held head raises here)",
      raised9 is None and out9.get("ok")
      and "not observed inside the handoff window" in out9.get("applies", "").lower(),
      repr(raised9) if raised9 else out9.get("applies"))
check("T9 the durable write stands regardless",
      (r9 / "graph.json").read_text().count('"b"') == 1
      and (r9 / "restart.request").exists(), str(r9))

# ---- U1: the boundary contract of the watch, pinned directly --------------
# The same-SHA negative control the review demanded: an event naming EXACTLY
# the credited sha that sits BEFORE the boundary must not be credited — and the
# identical fixture with the boundary moved before that line IS credited, so
# the rejection can only come from the boundary, never from a scan that starts
# at byte zero. The pair also pins that a corrupt row is SKIPPED (the matching
# row after it still credits) and that a missing events file answers None
# instead of throwing — the watch adds observations, it never invents or loses
# the durable reply.
def _scan(_r, _off, **_kw):
    try:
        return door._await_graph_reloaded(_r, _off, **_kw)
    except Exception as e:
        return ("RAISED", type(e).__name__, str(e)[:60])
_SHA16 = "deadbeefdeadbeef"
rU = RUNS / "unit-boundary"
(rU / "nodes").mkdir(parents=True)
(rU / "run.json").write_text('{"name":"u"}')
_pre = '{"ts":"2026-12-06T00:00:00+00:00","event":"run.started"}\n'
_match = json.dumps({"ts": "2026-12-06T00:00:01+00:00", "event": "graph.reloaded",
                     "sha": _SHA16})
_off_after = (rU / "events.jsonl").write_text(_pre + _match + "\n")
_off_after = (rU / "events.jsonl").stat().st_size   # boundary PAST the matching line
_ev = _scan(rU, _off_after, wait_s=0.0, sha=_SHA16)
check("U1a a matching event BEFORE the boundary is not credited (kills scan-from-byte-zero)",
      _ev is None, str(_ev))
_ev = _scan(rU, len(_pre.encode()), wait_s=0.0, sha=_SHA16)
check("U1b the SAME bytes credit when the boundary precedes the line (teeth of U1a)",
      isinstance(_ev, dict) and _ev.get("sha") == _SHA16, str(_ev))
_ev = _scan(rU, len(_pre.encode()), wait_s=0.0, sha=None)
check("U1c no target sha means no credit, ever", _ev is None, str(_ev))
(rU / "events.jsonl").write_text(
    _pre + _match.replace(_SHA16, "0123456789abcdef") + "\n")
_ev = _scan(rU, len(_pre.encode()), wait_s=0.0, sha=_SHA16)
check("U1d a pre-boundary line naming OTHER bytes cannot leak credit through U1b's shape",
      _ev is None, str(_ev))
(rU / "events.jsonl").write_bytes(
    _pre.encode() + b"\xff\xfe\xfd corrupt-row-not-json\n" + _match.encode() + b"\n")
_ev = _scan(rU, len(_pre.encode()), wait_s=0.0, sha=_SHA16)
check("U1e an undecodable row is SKIPPED — the matching row after it still credits",
      isinstance(_ev, dict) and _ev.get("sha") == _SHA16, str(_ev))
_ev = _scan(RUNS / "run-no-journal", 0, wait_s=0.0, sha=_SHA16)
check("U1f a missing events file answers None (no throw, no invented observation)",
      _ev is None, str(_ev))

print(f"\n{'ALL PASS' if not FAILS else str(len(FAILS)) + ' FAIL'}")
sys.exit(1 if FAILS else 0)
