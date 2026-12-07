"""est-sy342.50 — the applied-amend reply must OBSERVE the reload it causes.

Field (run 20261206-170731-lap-6, six of six plus a seventh): the runner
hot-reloaded every applied amend within one second (events.jsonl pairs
graph.amended -> graph.reloaded at the same or next second), yet every reply
answered "live-runner consume NOT observed inside the handoff window". The
door's observation only watched runner DEATH; a hot reload keeps the runner
alive, so consumption at the scheduler pass head was never observable.

The law this row pins: the door waits for ITS OWN consumption evidence — a
graph.reloaded event appended at-or-after its graph.amended (file-order, so a
same-second reload counts and a prior cycle's line does not) — bounded by one
scheduler tick plus margin (WORKFLOW_AMEND_RELOAD_WAIT_S retimes the bound);
it answers 'observed' carrying the event's timestamp when it saw the line, and
keeps today's honest not-observed copy only when the bound really passed.

Pure door test, liveness faked by call sequence (the #83v pattern), respawn
captured, no network. Stdlib only.
"""
import importlib, json, os, sys, tempfile, threading, time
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
# head it unlinks restart.request and logs graph.reloaded (same second).
r, g = base_run("run-observed", pre_reloaded=True)   # stale line must not count
ts = datetime.now(timezone.utc).isoformat(timespec="seconds")
def _consume_soon():
    time.sleep(0.15)
    (r / "restart.request").unlink(missing_ok=True)
    with open(r / "events.jsonl", "a", encoding="utf-8") as f:
        f.write(json.dumps({"ts": ts, "event": "graph.reloaded"}) + "\n")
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

print(f"\n{'ALL PASS' if not FAILS else str(len(FAILS)) + ' FAIL'}")
sys.exit(1 if FAILS else 0)
