#!/usr/bin/env python3
"""Capture-fixture generator for the RC11 reskin proof harness.

Builds a representative mock fleet by RUNNING THE REAL ENGINE (wf.py runner +
tests/fake hermes children) under proof/capture/.gen/, lets each run reach its
designed state (held gate, answered receipt via hold_timeout auto-release,
failed node, capped partial, done), then bakes the dashboard read model
(dashboard/plugin_api._view / _list_runs — the exact bytes the desktop half
fetches) into mock/payloads.mjs for the static fixture.

The .gen/ tree is disposable; mock/payloads.mjs is the committed artifact.
Regenerate any time:  python3 proof/capture/make-mock.py

States covered (names ride the payload ids):
  demo-hold     held gate + answered gate receipt + done fan-out stack (6 items)
  demo-incident failed node + blocked downstream (dead-dashed edges)
  demo-archive  clean finished run, cron-owned
  demo-scan     finished, no owner session (Unowned census)
  demo-budge    closed at budget cap -> partial (INERT badge + interrupted bucket)

All session ids / profile names are invented fixture vocabulary (atlas, quill,
chat:demo-*): no private hostnames, engine-neutral, scrub-audit safe.
"""
import importlib.util
import json
import os
import sqlite3
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parent.parent
GEN = HERE / ".gen"
HOME = GEN / "home"
RUNS = HOME / "workflows"

sys.path.insert(0, str(REPO))
_spec = importlib.util.spec_from_file_location("pa_capture", REPO / "dashboard" / "plugin_api.py")
assert _spec is not None and _spec.loader is not None
pa = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(pa)
import wfcommon  # noqa: E402  (repo root on sys.path)
import wf as wfmod  # noqa: E402


def sh_run(run_id, env, timeout=180):
    p = subprocess.run([sys.executable, str(REPO / "wf.py"), "run", run_id],
                       env=env, capture_output=True, text=True, timeout=timeout)
    if p.returncode != 0:
        raise SystemExit(f"wf.py run {run_id} rc={p.returncode}\n{p.stdout}\n{p.stderr}")


def wait_for(run_id, pred, timeout=60, msg=""):
    r = RUNS / run_id
    t0 = time.time()
    while time.time() - t0 < timeout:
        st = wfcommon.run_state(r, telemetry=False)
        if st and pred(st):
            return st
        time.sleep(0.15)
    raise SystemExit(f"{run_id}: state never reached ({msg})")


def kill_runner(run_id):
    p = RUNS / run_id / "wf.pid"
    try:
        os.kill(int(p.read_text()), 9)
    except (FileNotFoundError, ProcessLookupError, ValueError):
        pass
    time.sleep(0.2)


def mk(run_id, nodes, env, extra_cfg=None):
    r = RUNS / run_id
    if r.exists():
        import shutil
        shutil.rmtree(r)
    (r / "nodes").mkdir(parents=True)
    (r / "gates").mkdir()
    (r / "graph.json").write_text(json.dumps(
        {"name": run_id, "description": f"RC11 capture fixture — {run_id.replace('demo-', '')} state",
         "nodes": nodes}))
    cfg = {"hermes_bin": str(REPO / "tests" / "fake"), "concurrency": 4, "node_timeout": 30}
    cfg.update(extra_cfg or {})
    (r / "run.json").write_text(json.dumps(cfg))
    sh_run(run_id, env)
    return r


def set_owner(run_id, owner):
    p = RUNS / run_id / "run.json"
    cfg = json.loads(p.read_text())
    cfg["owner"] = owner
    p.write_text(json.dumps(cfg))


def main():
    import shutil
    if GEN.exists():
        shutil.rmtree(GEN)
    HOME.mkdir(parents=True)
    # In-process reads (bake step) must resolve the SAME sandboxed roots the
    # door and the runner children use — env is the one contract.
    env = dict(os.environ, HERMES_HOME=str(HOME), WF_RUNS_ROOT=str(RUNS),
               FAKE_LOG=str(GEN / "fake.log"))
    os.environ["HERMES_HOME"] = str(HOME)
    os.environ["WF_RUNS_ROOT"] = str(RUNS)

    # A stored-shaped owner session for the focused chat (fixture-shaped local id).
    LOCAL = "local-" + "a" * 64
    base_owner = {"session_id": "chat:demo-hold-owner", "ui_session_id": LOCAL}

    # -- demo-hold: plan -> lanes(6 fan) -> sign(held gate); plan -> summarize
    #    -> ship(gate auto-released with 'ship') -> archive(done)
    mk("demo-hold", [
        {"id": "plan", "type": "agent", "goal": "Outline the batch TELEMETRY-EMIT"},
        {"id": "lanes", "type": "agent", "after": ["plan"],
         "fanout": {"goal": "Review lane {item} TELEMETRY-EMIT",
                    "items": ["alpha", "bravo", "cinder", "delta", "echo", "foxtrot"]}},
        {"id": "summarize", "type": "agent", "after": ["lanes"],
         "goal": "Summarize the lanes TELEMETRY-EMIT"},
        {"id": "ship", "type": "gate", "after": ["summarize"],
         "question": "Publish the summary to the archive?",
         "options": ["ship", "hold"], "hold_timeout": 2, "default_option": "ship"},
        {"id": "archive", "type": "agent", "after": ["ship"],
         "goal": "Archive the artifacts TELEMETRY-EMIT"},
        {"id": "sign", "type": "gate", "after": ["lanes"],
         "question": "Sign off the batch for release?",
         "options": ["approve", "request-changes", "defer"],
         "context": "Round 11 reskin proof fleet. One click answers; the runner resumes on its own."},
    ], dict(env, FAKE_TELEMETRY="14,11,6420,1210"))
    wait_for("demo-hold", lambda st: st["status"] == "held"
             and (st.get("held_gate") or {}).get("id") == "sign",
             msg="sign gate held after ship auto-release")
    kill_runner("demo-hold")
    set_owner("demo-hold", base_owner)

    # -- demo-incident: probe done, harvest FAILED (FAILME), publish blocked
    mk("demo-incident", [
        {"id": "probe", "type": "agent", "goal": "Probe the feed TELEMETRY-EMIT"},
        {"id": "harvest", "type": "agent", "after": ["probe"], "goal": "Harvest FAILME"},
        {"id": "publish", "type": "agent", "after": ["harvest"],
         "goal": "Publish the harvest"},
    ], dict(env, FAKE_TELEMETRY="9,7,3110,480"))
    wait_for("demo-incident", lambda st: st["status"] == "failed", msg="harvest failed")
    kill_runner("demo-incident")
    set_owner("demo-incident", {"session_id": "chat:demo-incident-owner"})

    # -- demo-archive: clean done run, cron-owned
    mk("demo-archive", [
        {"id": "read", "type": "agent", "goal": "Read the ledger TELEMETRY-EMIT"},
        {"id": "write", "type": "agent", "after": ["read"],
         "goal": "Write the receipts TELEMETRY-EMIT"},
    ], dict(env, FAKE_TELEMETRY="6,5,2048,390"))
    wait_for("demo-archive", lambda st: st["status"] == "done", msg="done")
    set_owner("demo-archive", {"session_id": "cron_nightly"})

    # -- demo-scan: finished, no owner at all (Unowned census pill)
    mk("demo-scan", [
        {"id": "sweep", "type": "agent", "goal": "Sweep the shelf TELEMETRY-EMIT"},
    ], dict(env, FAKE_TELEMETRY="4,3,1024,160"))
    wait_for("demo-scan", lambda st: st["status"] == "done", msg="done")

    # -- demo-budge: closed at the budget cap -> partial. Let the fan-out node
    #    take TWO item finishes, SIGKILL the runner (no exit record yet), then
    #    stamp runner_exit.json through the runner's own writer.
    mk("demo-budge", [
        {"id": "open", "type": "agent", "goal": "Open the window TELEMETRY-EMIT"},
        {"id": "crawl", "type": "agent", "after": ["open"],
         "fanout": {"goal": "Crawl pages",
                    "items": [{"label": "p1", "goal": "Crawl page 1 TELEMETRY-EMIT SLEEP 0"},
                              {"label": "p2", "goal": "Crawl page 2 TELEMETRY-EMIT SLEEP 0.2"},
                              {"label": "p3", "goal": "Crawl page 3 TELEMETRY-EMIT SLEEP 40"},
                              {"label": "p4", "goal": "Crawl page 4 TELEMETRY-EMIT SLEEP 40"}]}},
    ], dict(env, FAKE_TELEMETRY="11,8,5300,700"))
    t0 = time.time()
    fin = 0
    while fin < 2 and time.time() - t0 < 60:
        try:
            lines = (RUNS / "demo-budge" / "events.jsonl").read_text().splitlines()
            fin = sum(1 for l in lines if '"item.finished"' in l)
        except FileNotFoundError:
            pass
        time.sleep(0.1)
    kill_runner("demo-budge")
    graph = json.loads((RUNS / "demo-budge" / "graph.json").read_text())
    wfmod.write_runner_exit(RUNS / "demo-budge", "budget_exhausted", graph=graph)
    set_owner("demo-budge", {"session_id": "chat:demo-hold-owner"})

    # -- profile table so owner_profile resolves like production
    con = sqlite3.connect(HOME / "state.db")
    con.execute("CREATE TABLE sessions (id TEXT PRIMARY KEY, profile_name TEXT)")
    con.executemany("INSERT INTO sessions VALUES (?, ?)", [
        ("chat:demo-hold-owner", "atlas"),
        ("chat:demo-incident-owner", "quill"),
    ])
    con.commit()
    con.close()

    # -- bake the payloads (the exact bytes the dashboard routes answer).
    # The scan merges the legacy launch root (real estate runs!), so keep ONLY
    # the demo rows, then recompute the summary over the fixture census itself.
    list_payload = pa._list_runs(offset=0, limit=100)
    list_payload["runs"] = [r for r in list_payload["runs"] if r["id"].startswith("demo-")]
    ids = [r["id"] for r in list_payload["runs"]]
    missing = sorted({"demo-hold", "demo-incident", "demo-archive", "demo-scan", "demo-budge"} - set(ids))
    if missing:
        raise SystemExit(f"fixture rows missing: {missing}")
    details = {}
    for rid in ids:
        v = pa._view(RUNS / rid, full=True)
        if v is None:
            raise SystemExit(f"detail view unavailable for {rid}")
        details[rid] = v
    list_payload.update(wfcommon.run_summary(
        list_payload["runs"],
        executed=sum(1 for rid in ids if pa.run_executed(RUNS / rid)),
        live=sum(1 for r in list_payload["runs"] if r["runner_live"])))

    empty = {"runs": [], "total": 0, "counts": {"running": 0, "done": 0, "held": 0,
            "failed": 0, "partial": 0, "interrupted": 0, "stopped": 0,
            "executed": 0, "live": 0},
             "roots": ["/demo-home/workflows"]}

    def neutralize(obj):
        """No generator-machine paths in shipped fixtures: rewrite the .gen
        root (and the launching repo path) to invented fixture locations."""
        if isinstance(obj, str):
            return (obj.replace(str(REPO), "/repo/hermes-workflows")
                       .replace(str(HOME), "/demo-home"))
        if isinstance(obj, list):
            return [neutralize(x) for x in obj]
        if isinstance(obj, dict):
            return {k: neutralize(v) for k, v in obj.items()}
        return obj

    list_payload = neutralize(list_payload)
    details = neutralize(details)

    out = HERE / "mock" / "payloads.mjs"
    out.parent.mkdir(exist_ok=True)
    stamp = time.strftime("%Y-%m-%dT%H:%M:%S%z")
    out.write_text(
        "// GENERATED by make-mock.py — do not hand-edit. Regenerate:\n"
        "//   python3 proof/capture/make-mock.py\n"
        f"// baked {stamp}; real engine, fake children, invented owner ids.\n"
        "export const LIST = " + json.dumps(list_payload, indent=1) + "\n"
        "export const EMPTY_LIST = " + json.dumps(empty, indent=1) + "\n"
        "export const DETAILS = " + json.dumps(details, indent=1) + "\n"
        "export const FOCUS = " + json.dumps(
            {"sessionId": base_owner["session_id"], "storedId": LOCAL}) + "\n")
    print(f"baked {out} ({out.stat().st_size} bytes; runs={ids})")


if __name__ == "__main__":
    main()
