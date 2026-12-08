"""est-sy342.50 — the applied-amend reply must OBSERVE the reload it causes.

Field (run 20261206-170731-lap-6, six of six plus a seventh): the runner
hot-reloaded every applied amend within one second (events.jsonl pairs
graph.amended -> graph.reloaded at the same or next second), yet every reply
answered "live-runner consume NOT observed inside the handoff window". The
door's observation only watched runner DEATH; a hot reload keeps the runner
alive, so consumption at the scheduler pass head was never observable.

The law this row pins (identity-bound, operator ruling 12-07): the door
carries the applied amend's OWN identity — the new graph revision
"<amends_seq>:<sha16>" — in the restart.request content; the runner echoes
that content into graph.reloaded (`amend`) beside the sha256[:16] of the
bytes its load actually read (`sha`), and the door credits ONLY the row
naming both. Content identifies bytes, not an amend: the delayed A->B->A->B
event (a prior cycle's reload of IDENTICAL bytes, logged after the new
amend began) names the same sha and must be rejected — the amend sequence
inside the identity moves even when the bytes come back. Position carries no
weight: a row naming THIS request cannot predate it, so the journal is
scanned from byte zero and a journal absent at entry (created by this apply's
own graph.amended row) never disables observation. A row that does not decode
cleanly is SKIPPED, never repaired-and-credited; a later valid row still
credits. Bounded by one scheduler tick plus margin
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
# head it reads its consumed request's identity out of restart.request, unlinks
# the marker, and logs graph.reloaded naming BOTH that identity and the
# sha256[:16] of the graph.json bytes the load actually read (the real
# consume_markers echo shape). The stale pre-amend line must not count.
r, g = base_run("run-observed", pre_reloaded=True)   # stale line must not count
ts = datetime.now(timezone.utc).isoformat(timespec="seconds")
def _wait_marker(run_dir):
    """The fake runner's consume point: WAIT for the marker, never a blind sleep.
    A fixed sleep raced the door's own write — under load the thread woke before
    act_amend had committed restart.request (ENOENT in the thread, one red case
    per loaded pass, est-3p1ax's own pass caught it) and, at the other end, woke
    after a LATER amend had overwritten the identity the leg pins. Bounded, so a
    missing marker says so instead of hanging.
    """
    p = Path(run_dir) / "restart.request"
    deadline = time.time() + 2.0
    while not p.exists() and time.time() < deadline:
        time.sleep(0.005)
    check("the fake runner found the restart.request it consumes", p.exists(), str(p))
    return p


def _consume_soon():
    p = _wait_marker(r)
    _tok = p.read_text()                                # the identity of the
    p.unlink(missing_ok=True)                           # request it consumed
    sha = hashlib.sha256((r / "graph.json").read_bytes()).hexdigest()[:16]
    with open(r / "events.jsonl", "a", encoding="utf-8") as f:
        f.write(json.dumps({"ts": ts, "event": "graph.reloaded",
                            "sha": sha, "amend": _tok}) + "\n")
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
# An in-flight reload consumed THIS request (the echo names the door's own
# identity) but had ALREADY read the pre-amend graph.json ([a]) and loaded
# bytes that never contained b: the pair rule names the bytes it read, and a
# line naming different bytes than the head this reply wrote is
# observed-but-not-this-amend — the reply keeps the honest not-observed copy.
r4, g4 = base_run("run-stale-reload")
_stale_sha = hashlib.sha256((r4 / "graph.json").read_bytes()).hexdigest()[:16]
ts4 = datetime.now(timezone.utc).isoformat(timespec="seconds")
def _consume_stale():
    time.sleep(0.15)
    _tok = (r4 / "restart.request").read_text()
    (r4 / "restart.request").unlink(missing_ok=True)   # the marker is really gone
    with open(r4 / "events.jsonl", "a", encoding="utf-8") as f:
        f.write(json.dumps({"ts": ts4, "event": "graph.reloaded",
                            "sha": _stale_sha, "amend": _tok}) + "\n")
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
# names this head's identity pair), then the runner exits within the handoff
# window. The reply is the consumed copy, and it must still carry the recorded
# graph.reloaded timestamp instead of discarding the observation.
r5, g5 = base_run("run-reload-then-exit")
ALIVE5 = {"v": True}
setattr(door, "runner_alive", lambda _r: ALIVE5["v"])
ts5 = datetime.now(timezone.utc).isoformat(timespec="seconds")
def _consume_then_exit():
    time.sleep(0.15)
    _tok = (r5 / "restart.request").read_text()
    (r5 / "restart.request").unlink(missing_ok=True)
    sha = hashlib.sha256((r5 / "graph.json").read_bytes()).hexdigest()[:16]
    with open(r5 / "events.jsonl", "a", encoding="utf-8") as f:
        f.write(json.dumps({"ts": ts5, "event": "graph.reloaded",
                            "sha": sha, "amend": _tok}) + "\n")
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

# ---- T7: the reload credited is the one that consumed THIS request -----------
# The former append/stat-gap leg, re-ruled under identity binding. With an
# earlier amend's marker still pending, the runner's reload of the NEW bytes
# can log before this door even writes its own marker. Content-sha matching
# credited that line (same bytes!); it is the reload the PRIOR request caused.
# The fake consumes the pending marker synchronously inside graph.amended
# (echoing the prior identity "1"), then consumes the door's fresh marker at
# +0.2 s (echoing the door's own identity): only the second row may be quoted.
r7, g7 = base_run("run-gap-order")
(r7 / "restart.request").write_text("1")   # the earlier amend's pending marker
_real_append_event = door._common.append_event
ts7a, ts7b = "2026-12-07T00:00:01+00:00", "2026-12-07T00:00:02+00:00"
def _gap_append(_r, _event, **_kw):
    _real_append_event(_r, _event, **_kw)
    if _event == "graph.amended":
        # the runner consumed the PENDING marker while the door stood between
        # its event line and its marker write — it loaded the NEW bytes, but
        # it consumed the OTHER request (content sha alone cannot tell).
        _sha7 = hashlib.sha256((Path(_r) / "graph.json").read_bytes()).hexdigest()[:16]
        with open(Path(_r) / "events.jsonl", "a", encoding="utf-8") as f:
            f.write(json.dumps({"ts": ts7a, "event": "graph.reloaded",
                                "sha": _sha7, "amend": "1"}) + "\n")
def _consume_own():
    time.sleep(0.2)   # after the door's own marker write lands
    _tok = (r7 / "restart.request").read_text()
    (r7 / "restart.request").unlink(missing_ok=True)
    _sha7 = hashlib.sha256((r7 / "graph.json").read_bytes()).hexdigest()[:16]
    with open(r7 / "events.jsonl", "a", encoding="utf-8") as f:
        f.write(json.dumps({"ts": ts7b, "event": "graph.reloaded",
                            "sha": _sha7, "amend": _tok}) + "\n")
door._common.append_event = _gap_append
setattr(door, "runner_alive", ALIVE)
threading.Thread(target=_consume_own, daemon=True).start()
try:
    out7 = door.act_amend({"run_id": "run-gap-order", "graph": heal_graph(g7)})
finally:
    setattr(door, "runner_alive", _real_alive)
    door._common.append_event = _real_append_event
check("T7 the reload credited names THIS request; the prior-request echo does not "
      "(held head quotes the prior echo)",
      out7.get("ok") and "observed" in out7.get("applies", "").lower()
      and "not observed" not in out7.get("applies", "").lower()
      and ts7b in out7.get("applies", "") and ts7a not in out7.get("applies", ""),
      out7.get("applies"))
check("T7 the durable write stands regardless",
      (r7 / "graph.json").read_text().count('"b"') == 1 and RESPAWN == [],
      out7.get("applies"))

# ---- T8: a runner that stops emitting the identity is never credited --------
# The door's OBSERVED claim keys on the pair the event names. A graph.reloaded
# with NO sha and no echoed request identity proves a reload happened but not
# of WHICH bytes nor of WHICH request — the reply must keep the honest
# not-observed copy rather than upgrade an identity-less event to an
# observation. Same synchronous injection as T7, minus both identity fields.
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
check("T8 an identity-less graph.reloaded is never OBSERVED (honest copy)",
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

# ---- T10: the delayed A->B->A->B event names an OLDER amend — rejected -------
# The review's third counterexample, closed by per-amend identity. Apply A->B;
# the runner consumes the marker but DEFERS its graph.reloaded. Apply B->A
# (still no pass). Apply A->B again: the new head's bytes are IDENTICAL to the
# first B's — content sha alone cannot tell the two amends apart. The old
# event releases inside the third amend's graph.amended; it names the FIRST
# amend's request identity, and the third reply must stay honest-not-observed.
# The revision's amend sequence moves even when the bytes come back; neither
# SHA equality nor a later EOF sample can settle both directions.
rX, gX = base_run("run-abab")
BOX = {}
def _consume_defer():
    p = _wait_marker(rX)
    BOX["t1"] = p.read_text()                           # first B's identity
    BOX["sha1"] = hashlib.sha256((rX / "graph.json").read_bytes()).hexdigest()[:16]
    p.unlink(missing_ok=True)                           # consumed; the EVENT defers
tsX = "2026-12-07T00:00:03+00:00"
def _release_on_third(_r, _event, **_kw):
    _real_append_event(_r, _event, **_kw)
    if _event == "graph.amended" and BOX.get("release"):
        with open(Path(_r) / "events.jsonl", "a", encoding="utf-8") as f:
            f.write(json.dumps({"ts": tsX, "event": "graph.reloaded",
                                "sha": BOX["sha1"], "amend": BOX["t1"]}) + "\n")
        BOX["release"] = False
door._common.append_event = _release_on_third
setattr(door, "runner_alive", ALIVE)
try:
    outX1 = door.act_amend({"run_id": "run-abab", "graph": heal_graph(gX)})   # A->B
    _consume_defer()                                    # the runner's pass head
    outX2 = door.act_amend({"run_id": "run-abab", "graph": gX})               # B->A
    BOX["release"] = True
    outX3 = door.act_amend({"run_id": "run-abab", "graph": heal_graph(gX)})   # A->B again
finally:
    setattr(door, "runner_alive", _real_alive)
    door._common.append_event = _real_append_event
check("T10 the third head is the SAME bytes as the first, under a NEWER identity",
      outX3.get("graph_revision", "").split(":", 1)[1]
      == outX1.get("graph_revision", "").split(":", 1)[1]
      and outX3.get("graph_revision") != outX1.get("graph_revision"),
      f"{outX1.get('graph_revision')} vs {outX3.get('graph_revision')}")
check("T10 the delayed event naming the OLDER amend is not credited (held head credits it)",
      outX3.get("ok") and "not observed inside the handoff window"
      in outX3.get("applies", "").lower() and tsX not in outX3.get("applies", ""),
      outX3.get("applies"))
check("T10 the durable write stands regardless (third request still pending)",
      (rX / "restart.request").exists()
      and (rX / "graph.json").read_text().count('"b"') == 1, str(rX))

# ---- T11: a journal absent at entry no longer disables observation ----------
# The review's detached-fake-run counterexample: a valid graph and receipts
# with NO events.jsonl at entry. The door creates the journal via its own
# graph.amended row; the runner then consumes the marker and logs the exact
# identity and timestamp. A pre-write offset made the ENOENT a permanent "no
# observation possible"; the identity-bound scan needs no offset, so journal
# creation and real consumption both land inside ONE applied amend.
rJ, gJ = base_run("run-no-journal-entry")
(rJ / "events.jsonl").unlink()                # the field shape: no journal yet
tsJ = "2026-12-07T00:00:04+00:00"
def _consume_create():
    p = _wait_marker(rJ)                                # the apply's own marker
    _tok = p.read_text()
    p.unlink(missing_ok=True)
    _shaJ = hashlib.sha256((rJ / "graph.json").read_bytes()).hexdigest()[:16]
    with open(rJ / "events.jsonl", "a", encoding="utf-8") as f:
        f.write(json.dumps({"ts": tsJ, "event": "graph.reloaded",
                            "sha": _shaJ, "amend": _tok}) + "\n")
threading.Thread(target=_consume_create, daemon=True).start()
setattr(door, "runner_alive", ALIVE)
try:
    outJ = door.act_amend({"run_id": "run-no-journal-entry", "graph": heal_graph(gJ)})
finally:
    setattr(door, "runner_alive", _real_alive)
check("T11 journal created by THIS apply plus real consumption = OBSERVED "
      "(held head says NOT observed over the same force)",
      outJ.get("ok") and "observed" in outJ.get("applies", "").lower()
      and "not observed" not in outJ.get("applies", "").lower()
      and tsJ in outJ.get("applies", ""), outJ.get("applies"))
check("T11 the created journal holds this amend's graph.amended row and the "
      "request was really consumed",
      '"graph.amended"' in (rJ / "events.jsonl").read_text()
      and not (rJ / "restart.request").exists(), str(rJ))

# ---- T12: an undecodable row is SKIPPED, never repaired-and-credited --------
# Review round 3: the replacement decoder turned an invalid UTF-8 byte INSIDE
# a JSON-shaped graph.reloaded row into U+FFFD and the reply quoted it. An
# OBSERVED built from a row that does not decode cleanly is a repaired
# observation, not a real one: the row is skipped; a later valid row still
# credits (skip, not stop).
rC, gC = base_run("run-corrupt-credit")
def _corrupt_only():
    time.sleep(0.15)
    _tok = (rC / "restart.request").read_text()
    (rC / "restart.request").unlink(missing_ok=True)
    _shaC = hashlib.sha256((rC / "graph.json").read_bytes()).hexdigest()[:16].encode()
    with open(rC / "events.jsonl", "ab") as f:
        f.write(b'{"ts":"2026-12-07T\xff\xff:00:00+00:00","event":"graph.reloaded",'
                b'"sha":"' + _shaC + b'","amend":"' + _tok.encode() + b'"}\n')
threading.Thread(target=_corrupt_only, daemon=True).start()
setattr(door, "runner_alive", ALIVE)
try:
    outC = door.act_amend({"run_id": "run-corrupt-credit", "graph": heal_graph(gC)})
finally:
    setattr(door, "runner_alive", _real_alive)
check("T12a a corrupt-only journal costs the observation, never the reply "
      "(held head credits the repaired row)",
      outC.get("ok") and "not observed inside the handoff window"
      in outC.get("applies", "").lower()
      and "\ufffd" not in outC.get("applies", "")
      and "\ufffd" not in outC.get("hint", ""), outC.get("applies"))
check("T12a the durable write stands regardless",
      (rC / "graph.json").read_text().count('"b"') == 1, str(rC))
rD, gD = base_run("run-corrupt-then-valid")
tsD = "2026-12-07T00:00:06+00:00"
def _corrupt_then_valid():
    time.sleep(0.15)
    _tok = (rD / "restart.request").read_text()
    (rD / "restart.request").unlink(missing_ok=True)
    _shaD = hashlib.sha256((rD / "graph.json").read_bytes()).hexdigest()[:16].encode()
    with open(rD / "events.jsonl", "ab") as f:
        f.write(b'{"ts":"2026-12-07T\xff\xff:00:00+00:00","event":"graph.reloaded",'
                b'"sha":"' + _shaD + b'","amend":"' + _tok.encode() + b'"}\n')
        f.write(json.dumps({"ts": tsD, "event": "graph.reloaded",
                            "sha": _shaD.decode(), "amend": _tok}).encode() + b"\n")
threading.Thread(target=_corrupt_then_valid, daemon=True).start()
setattr(door, "runner_alive", ALIVE)
try:
    outD = door.act_amend({"run_id": "run-corrupt-then-valid", "graph": heal_graph(gD)})
finally:
    setattr(door, "runner_alive", _real_alive)
check("T12b positive control: the corrupt row is skipped and the LATER valid row "
      "credits (held head quotes the repaired ts with U+FFFD)",
      outD.get("ok") and "observed" in outD.get("applies", "").lower()
      and "not observed" not in outD.get("applies", "").lower()
      and tsD in outD.get("applies", "") and "\ufffd" not in outD.get("applies", ""),
      outD.get("applies"))

# ---- U: the identity contract of the watch, pinned directly -----------------
# The credit rule is a PAIR: the row must name the request it consumed (`amend`
# == the identity the door wrote into restart.request) AND the bytes its load
# read (`sha`). Position carries no weight — a row naming this request cannot
# predate it — so there is no ordering boundary any more. Undecodable rows are
# skipped and the valid row after them still credits; a missing journal answers
# None, never a throw.
def _scan(_r, _tok, _sha, **_kw):
    try:
        return door._await_graph_reloaded(_r, _tok, _sha, **_kw)
    except Exception as e:
        return ("RAISED", type(e).__name__, str(e)[:60])
def _row(**kw):
    return json.dumps({"ts": "2026-12-06T00:00:01+00:00",
                       "event": "graph.reloaded", **kw})
_TOK = "3:deadbeefdeadbeef"
_SHA = "deadbeefdeadbeef"
_pre = '{"ts":"2026-12-06T00:00:00+00:00","event":"run.started"}\n'
rU = RUNS / "unit-identity"
(rU / "nodes").mkdir(parents=True)
(rU / "run.json").write_text('{"name":"u"}')
(rU / "events.jsonl").write_text(_row(sha=_SHA, amend=_TOK) + "\n")
_ev = _scan(rU, _TOK, _SHA, wait_s=0.0)
check("U-a the matching row credits at byte zero (kills the offset boundary)",
      isinstance(_ev, dict) and _ev.get("amend") == _TOK, str(_ev))
(rU / "events.jsonl").write_text(_pre + _row(sha=_SHA, amend=_TOK) + "\n")
_ev = _scan(rU, "1:deadbeefdeadbeef", _SHA, wait_s=0.0)
check("U-b the same-SHA row naming an OLDER amend's request is rejected",
      _ev is None, str(_ev))
_ev = _scan(rU, _TOK, "0123456789abcdef", wait_s=0.0)
check("U-c token matches but the bytes do not: rejected", _ev is None, str(_ev))
(rU / "events.jsonl").write_text(_pre + _row(sha=_SHA) + "\n")
_ev = _scan(rU, _TOK, _SHA, wait_s=0.0)
check("U-d a row without the echoed request identity never credits "
      "(the door-side face of the producer pin)", _ev is None, str(_ev))
(rU / "events.jsonl").write_bytes(
    _pre.encode()
    + b'{"ts":"2026-12-07T\xff\xff:00:00+00:00","event":"graph.reloaded",'
      b'"sha":"' + _SHA.encode() + b'","amend":"' + _TOK.encode() + b'"}\n'
    + _row(sha=_SHA, amend=_TOK).encode() + b"\n")
_ev = _scan(rU, _TOK, _SHA, wait_s=0.0)
check("U-e an undecodable row is SKIPPED — the valid row after it still credits",
      isinstance(_ev, dict) and _ev.get("ts") == "2026-12-06T00:00:01+00:00", str(_ev))
_ev = _scan(RUNS / "run-no-journal", _TOK, _SHA, wait_s=0.0)
check("U-f a missing events file answers None (no throw, no invented observation)",
      _ev is None, str(_ev))

# ---- T13: the PRODUCER pin — the committed row comes from the real restart --
# branch (verdict item 5). Every other leg lets the test append the
# graph.reloaded row itself; this one runs a real `wf.py run` subprocess (fake
# worker sleeping on the prompt trigger, the test_stale_queued_spawn_byft8
# pattern), amends THROUGH THE REAL DOOR so the marker bytes come from the
# production write site, and recomputes the credit identity INDEPENDENTLY of
# the door's own strings: the sha half is sha256[:16] of the graph.json bytes
# on disk, the seq half the amend-ledger line count. Deleting `sha=rs.sha` or
# `amend=_amend_id` from wf.py's restart branch — or hardcoding either —
# reddens a committed row here; no simulation can hide a producer regression.
import shutil, subprocess
_PROD = RUNS / "prod-sy34250"
shutil.rmtree(_PROD, ignore_errors=True)
(_PROD / "nodes").mkdir(parents=True); (_PROD / "gates").mkdir()
(_PROD / "graph.json").write_text(json.dumps(
    {"name": "probe50prod", "nodes": [{"id": "slow", "type": "agent",
                                       "goal": "QSLEEP 4", "timeout": 20}]}))
(_PROD / "run.json").write_text(json.dumps(
    {"hermes_bin": str(HERE / "fake"), "concurrency": 4, "node_timeout": 30}))
_prod_env = dict(os.environ, WF_SEATS_DIR=str(HOME / "seats-prod"),
                 WORKFLOW_MAX_SEATS="4",
                 FAKE_LOG=str(HOME / "fake-prod.log"),
                 FAKE_PROMPT_LOG=str(HOME / "prompts-prod.log"))
_prod_out = []
def _prod_run():
    try:
        _prod_out.append(subprocess.run(
            [sys.executable, str(BUILD / "wf.py"), "run", _PROD.name],
            env=_prod_env, capture_output=True, text=True, timeout=120).stdout)
    except subprocess.TimeoutExpired:
        _prod_out.append("TIMEOUT")
_tp = threading.Thread(target=_prod_run, daemon=True); _tp.start()
def _evs(_r):
    try:
        return [json.loads(l) for l in (_r / "events.jsonl").read_text().splitlines()
                if l.strip()]
    except OSError:
        return []
_started = False
_t = time.time() + 30
while time.time() < _t and not _started:
    # the child row in the spawn ledger is the proven live-spawn signal
    # (test_stale_queued_spawn_byft8); node lifecycle event names are not it.
    _led = _PROD / "spawn-ledger.jsonl"
    try:
        _started = '"role": "child"' in _led.read_text()
    except OSError:
        pass
    if not _started:
        time.sleep(0.05)
check("T13 setup: the real runner launched its fake worker", _started)
outP = door.act_amend({"run_id": _PROD.name, "graph": {"nodes": [
    {"id": "slow", "type": "agent", "goal": "QSLEEP 1", "timeout": 20}]}})
check("T13 the real door applied the amend against the live runner",
      outP.get("ok") is True, json.dumps(outP)[:300])
# Recompute the identity the door credits, from the artifacts alone:
_sha16 = hashlib.sha256((_PROD / "graph.json").read_bytes()).hexdigest()[:16]
_seq = sum(1 for line in (_PROD / "amends.jsonl").open("r", encoding="utf-8")
           if line.strip())
_tp.join(120)
check("T13 the real run completed under the amended definition (WORKFLOW_DONE)",
      bool(_prod_out) and "WORKFLOW_DONE" in _prod_out[0], str(_prod_out)[:120])
rowsP = [e for e in _evs(_PROD) if e.get("event") == "graph.reloaded"]
check("T13 the real restart branch logged graph.reloaded", len(rowsP) >= 1,
      json.dumps([e.get("event") for e in _evs(_PROD)])[:300])
check("T13 restart.request was consumed (marker not left dangling)",
      not (_PROD / "restart.request").exists())
if rowsP:
    _rowP = rowsP[-1]
    check("T13 the PRODUCER echoes the identity of the request it consumed "
          "(delete `amend=_amend_id` from wf.py and this leg reddens)",
          _rowP.get("amend") == f"{_seq}:{_sha16}", json.dumps(_rowP))
    _amend_parts = str(_rowP.get("amend") or "").split(":")
    check("T13 the echoed identity is per-amend (seq:sha16, never a constant): "
          "(hardcode the echo and this leg reddens)",
          len(_amend_parts) == 2 and _amend_parts[0] == str(_seq)
          and len(_amend_parts[1]) == 16
          and all(c in "0123456789abcdef" for c in _amend_parts[1]),
          json.dumps(_rowP))
    check("T13 the PRODUCER stamps the sha of the bytes its load actually read "
          "(delete `sha=rs.sha` from wf.py and this leg reddens)",
          _rowP.get("sha") == _sha16, json.dumps(_rowP))

print(f"\n{'ALL PASS' if not FAILS else str(len(FAILS)) + ' FAIL'}")
sys.exit(1 if FAILS else 0)
