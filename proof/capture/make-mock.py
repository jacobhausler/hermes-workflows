#!/usr/bin/env python3
"""Capture-fixture generator for the RC11 reskin proof harness.

Builds a representative mock fleet by RUNNING THE REAL ENGINE (wf.py runner +
tests/fake hermes children) under proof/capture/.gen/, lets each run reach its
designed state (held gate, answered receipt via hold_timeout auto-release,
failed node, capped partial, done), then bakes the dashboard read model
(dashboard/plugin_api._view / _list_runs — the exact bytes the desktop half
fetches) into `mock/payloads.mjs` for the static fixture. Frame 11 uses
`--steer-proof-only --proof-out DIR` instead: it generates a fresh same-HEAD run,
proof, exact event log, and current dashboard read model in isolated output without
writing a frame-11 proof into the tracked payload.

The generator work tree is disposable; `mock/payloads.mjs` is only the static
fixture artifact. Regenerate static states with `python3 proof/capture/make-mock.py`.

States covered (names ride the payload ids):
  demo-hold     held gate + answered gate receipt + done fan-out stack (6 items)
  demo-incident failed node + blocked downstream (dead-dashed edges)
  demo-archive  clean finished run, cron-owned
  demo-scan     finished, no owner session (Unowned census)
  demo-budge    closed at budget cap -> partial (INERT badge + interrupted bucket)
  demo-steer    two isolated fake-child attempts on successive graph revisions,
                each with a source-recorded steer queue/bake/consume transition

All session ids / profile names are invented fixture vocabulary (atlas, quill,
chat:demo-*): no private hostnames, engine-neutral, scrub-audit safe.
"""
import importlib.util
import hashlib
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


def load_capture_door():
    tests = str(REPO / "tests")
    if tests not in sys.path:
        sys.path.insert(0, tests)
    iso_spec = importlib.util.spec_from_file_location(
        "rc11_capture_test_isolation", REPO / "tests" / "wf_test_isolation.py")
    if iso_spec is None or iso_spec.loader is None:
        raise SystemExit("could not load the workflow test-isolation pin")
    isolation = importlib.util.module_from_spec(iso_spec)
    iso_spec.loader.exec_module(isolation)
    spec = importlib.util.spec_from_file_location("rc11_capture_door", REPO / "__init__.py")
    if spec is None or spec.loader is None:
        raise SystemExit("could not load the pinned workflow door")
    door = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(door)
    isolation.install(door)
    return door


def source_git_identity():
    """Prove the executing engine/door/dashboard/fake files match HEAD bytes."""
    head = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=REPO, text=True).strip()
    files = ("wf.py", "wfcommon.py", "__init__.py", "dashboard/plugin_api.py",
             "tests/fake", "tests/fake_hermes.py")
    blobs = {}
    for rel in files:
        committed = subprocess.check_output(["git", "rev-parse", f"HEAD:{rel}"],
                                            cwd=REPO, text=True).strip()
        working = subprocess.check_output(["git", "hash-object", str(REPO / rel)],
                                          cwd=REPO, text=True).strip()
        if working != committed:
            raise SystemExit(f"frame-11 engine input changed from HEAD: {rel}")
        blobs[rel] = committed
    return {"engine_head": head, "engine_file_blobs": blobs}


def make_steer_proof(door, owner, env):
    """Run two authentic child attempts on successive graph revisions."""
    source_identity = source_git_identity()
    run_id = "demo-steer"
    # Amend/release restarts inherit os.environ, not the env dict used by mk().
    os.environ["FAKE_MODE"] = "poll_steer"
    r = mk(run_id, [
        {"id": "review", "type": "gate", "question": "Review the frame-11 tune.",
         "options": ["go", "hold"]},
        {"id": "tune", "type": "agent", "after": ["review"],
         "goal": "Tune the frame-11 proof TELEMETRY-EMIT"},
        {"id": "review2", "type": "gate", "after": ["tune"],
         "question": "Keep the frame-11 tune?", "options": ["finish", "hold"]},
    ], dict(env, FAKE_TELEMETRY="5,3,1024,180", FAKE_MODE="poll_steer"))

    def held_at(gate_id, message):
        return wait_for(run_id, lambda st: st["status"] == "held"
                        and (st.get("held_gate") or {}).get("id") == gate_id,
                        timeout=60, msg=message)

    def revise(revision, question, tune_goal=None):
        graph = json.loads((r / "graph.json").read_text(encoding="utf-8"))
        by_id = {node["id"]: node for node in graph["nodes"]}
        by_id["review"]["question"] = question
        if tune_goal is not None:
            by_id["tune"]["goal"] = tune_goal
        result = door.ACTIONS["amend"]({
            "run_id": run_id, "graph": graph, "graph_revision": revision,
        })
        if result.get("ok") is not True:
            raise SystemExit(f"frame-11 revision amend failed: {result}")
        next_revision = result.get("graph_revision")
        if not isinstance(next_revision, str) or next_revision == revision:
            raise SystemExit(f"frame-11 amend did not advance graph revision: {result}")
        held_at("review", "amended frame-11 review gate holds")
        status = door.ACTIONS["status"]({"run_id": run_id})
        if status.get("graph_revision") != next_revision:
            raise SystemExit("frame-11 amend status did not read back its new graph revision")
        return next_revision
    held_at("review", "frame-11 review gate held before attempt 1")
    initial = door.ACTIONS["status"]({"run_id": run_id})
    tune_before = (initial.get("nodes") or {}).get("tune") or {}
    if tune_before.get("status") not in ("pending", "waiting"):
        raise SystemExit(f"frame-11 tune was not pre-spawn before steering: {tune_before}")
    revision_zero = initial.get("graph_revision")
    if not isinstance(revision_zero, str) or not revision_zero.startswith("0:"):
        raise SystemExit(f"frame-11 initial revision is not the engine's fresh graph head: {revision_zero!r}")
    revision_one = revise(revision_zero, "Review the frame-11 tune after amendment one.")
    revision_two = revise(revision_one, "Review the frame-11 tune after amendment two.")
    before_first = door.ACTIONS["status"]({"run_id": run_id})
    if before_first.get("graph_revision") != revision_two:
        raise SystemExit("frame-11 first attempt did not retain revision two")
    if ((before_first.get("nodes") or {}).get("tune") or {}).get("status") not in ("pending", "waiting"):
        raise SystemExit("frame-11 attempt 1 was not pending at the pinned revision")

    prior_cue = "Frame-11 cue recorded for prior attempt."
    current_cue = "Frame-11 cue recorded for current attempt."
    queued_prior = door.ACTIONS["steer"]({
        "run_id": run_id, "node": "tune", "text": prior_cue,
        "graph_revision": revision_two,
    })
    if queued_prior.get("ok") is not True:
        raise SystemExit(f"frame-11 prior-attempt steer was refused: {queued_prior}")
    released = door.ACTIONS["release"]({
        "run_id": run_id, "gate_id": "review", "answer": "go",
        "graph_revision": revision_two,
    })
    if released.get("ok") is not True:
        raise SystemExit(f"frame-11 first review release failed: {released}")
    held_at("review2", "attempt 1 consumes steering and reaches the downstream hold")
    first_details = pa._view(r, full=True)
    first_node = ((first_details or {}).get("nodes") or {}).get("tune") or {}
    first_output = first_node.get("output") or {}
    if (first_node.get("status") != "done" or first_node.get("attempts") != 1
            or first_output.get("pulled") != [prior_cue]
            or first_output.get("repull") != []):
        raise SystemExit("frame-11 fake child did not consume the first cue on actual attempt 1")

    revision_three = revise(
        revision_two,
        "Review the changed frame-11 tune after its prior attempt.",
        "Tune the frame-11 proof after the recorded prior-attempt steer TELEMETRY-EMIT",
    )
    before_second = door.ACTIONS["status"]({"run_id": run_id})
    if before_second.get("graph_revision") != revision_three:
        raise SystemExit("frame-11 second attempt did not retain the amended revision")
    if ((before_second.get("nodes") or {}).get("tune") or {}).get("status") not in ("pending", "waiting"):
        raise SystemExit("frame-11 attempt 2 was not pending after its definition changed")
    queued_current = door.ACTIONS["steer"]({
        "run_id": run_id, "node": "tune", "text": current_cue,
        "graph_revision": revision_three,
    })
    if queued_current.get("ok") is not True:
        raise SystemExit(f"frame-11 current-attempt steer was refused: {queued_current}")
    released = door.ACTIONS["release"]({
        "run_id": run_id, "gate_id": "review", "answer": "go",
        "graph_revision": revision_three,
    })
    if released.get("ok") is not True:
        raise SystemExit(f"frame-11 second review release failed: {released}")
    held_at("review2", "attempt 2 consumes steering and reaches the downstream hold")
    second_details = pa._view(r, full=True)
    second_node = ((second_details or {}).get("nodes") or {}).get("tune") or {}
    child_result = second_node.get("output") or {}
    second_log_name = Path(str(second_node.get("log_path") or "")).name
    if (second_node.get("status") != "done" or second_log_name != "tune.a1.log"
            or child_result.get("pulled") != [prior_cue, current_cue]
            or child_result.get("repull") != []):
        raise SystemExit("frame-11 fake child did not consume the actual attempt-2 bake")
    released = door.ACTIONS["release"]({
        "run_id": run_id, "gate_id": "review2", "answer": "finish",
        "graph_revision": revision_three,
    })
    if released.get("ok") is not True:
        raise SystemExit(f"frame-11 final hold release failed: {released}")
    settled = wait_for(run_id, lambda st: st["status"] == "done" and not st.get("runner_live"),
                       timeout=60, msg="two-attempt steer run finishes")
    set_owner(run_id, owner)
    after = door.ACTIONS["status"]({"run_id": run_id})
    if after.get("graph_revision") != revision_three:
        raise SystemExit("frame-11 settled status does not read back its current graph revision")

    details = pa._view(r, full=True)
    if details is None:
        raise SystemExit("frame-11 dashboard detail view unavailable")
    node = (details.get("nodes") or {}).get("tune") or {}
    steer_fact = node.get("steer") or {}
    child_result = node.get("output") or {}
    if (child_result.get("pulled") != [prior_cue, current_cue]
            or child_result.get("repull") != []):
        raise SystemExit("frame-11 final dashboard does not retain attempt-2 child output")
    event_path = r / "events.jsonl"
    event_bytes = event_path.read_bytes()
    parsed = []
    for line_no, raw in enumerate(event_bytes.decode("utf-8").splitlines(), 1):
        try:
            ev = json.loads(raw)
        except ValueError:
            continue
        if isinstance(ev, dict):
            parsed.append((line_no, ev))
    queue_rows = [(line, ev) for line, ev in parsed
                  if ev.get("event") == "steer.queued" and ev.get("node") == "tune"]
    bake_rows = [(line, ev) for line, ev in parsed
                 if ev.get("event") == "steer.baked" and ev.get("node") == "tune"
                 and type(ev.get("n_lines")) is int and ev["n_lines"] > 0]
    consumed_rows = [(line, ev) for line, ev in parsed
                     if ev.get("event") == "steer.consumed" and ev.get("node") == "tune"
                     and type(ev.get("pulled")) is int and ev["pulled"] > 0]
    inbox_by_id = {}
    for inbox_index, raw in enumerate((r / "inbox.jsonl").read_text(encoding="utf-8").splitlines()):
        try:
            msg = json.loads(raw)
        except ValueError:
            continue
        line_id = msg.get("steer_line_id") if isinstance(msg, dict) else None
        if isinstance(line_id, str):
            inbox_by_id.setdefault(line_id, []).append((inbox_index, msg))
    queue_by_id = {}
    for queue_line, queue_ev in queue_rows:
        queue_by_id.setdefault(queue_ev.get("steer_line_id"), []).append((queue_line, queue_ev))
    consumed_by_id = {}
    for consumed_line, consumed_ev in consumed_rows:
        ids = consumed_ev.get("steer_line_ids")
        pulled = consumed_ev.get("pulled")
        if (type(pulled) is not int or not isinstance(ids, list) or len(ids) != pulled
                or len(ids) > wfcommon.STEER_RECEIPTS_MAX
                or any(not isinstance(value, str) for value in ids)
                or len(set(ids)) != len(ids)):
            continue
        for line_id in ids:
            consumed_by_id.setdefault(line_id, []).append((consumed_line, consumed_ev))
    queue_by_attempt = {}
    for queue_line, queue_ev in queue_rows:
        line_id = queue_ev.get("steer_line_id")
        if (not isinstance(line_id, str) or len(queue_by_id.get(line_id, [])) != 1
                or len(inbox_by_id.get(line_id, [])) != 1):
            continue
        inbox_index, inbox_msg = inbox_by_id[line_id][0]
        if inbox_msg.get("node") != "tune" or inbox_msg.get("text") not in (prior_cue, current_cue):
            continue
        baked_sources = []
        for _bake_line, bake_ev in bake_rows:
            spawn = bake_ev.get("spawn_no")
            if type(spawn) is not int or spawn < 0:
                continue
            bake_path = r / "steer" / f"tune.a{spawn}.jsonl"
            try:
                records = [json.loads(row) for row in bake_path.read_text(encoding="utf-8").splitlines()
                           if row.strip()]
            except (OSError, ValueError):
                continue
            if any(isinstance(record, dict) and record.get("steer_line_id") == line_id
                   and record.get("i") == inbox_index for record in records):
                baked_sources.append(spawn)
        matches = consumed_by_id.get(line_id, [])
        if not matches or not baked_sources:
            continue
        first_line, first_event = min(matches, key=lambda item: item[0])
        spawn = first_event.get("spawn")
        spawn = spawn if type(spawn) is int else int(spawn) if (
            isinstance(spawn, str) and spawn.isdecimal()) else None
        if spawn is None or spawn not in baked_sources:
            continue
        queue_by_attempt.setdefault(spawn + 1, []).append(
            (queue_line, queue_ev, first_line, first_event, line_id))
    attempts = []
    for attempt_no, expected_revision in ((1, revision_two), (2, revision_three)):
        spawn_no = attempt_no - 1
        queued_rows = queue_by_attempt.get(attempt_no, [])
        queued = queued_rows[0] if len(queued_rows) == 1 else None
        baked = next(((line, ev) for line, ev in bake_rows
                      if ev.get("spawn_no") == spawn_no), None)
        consumed = next(((line, ev) for line, ev in consumed_rows
                         if str(ev.get("spawn")) == str(spawn_no)), None)
        if not queued or not baked or not consumed:
            raise SystemExit(f"frame-11 source log lacks the genuine attempt-{attempt_no} steer transition")
        queue_line, queue_ev, first_consumed_line, first_consumed_event, line_id = queued
        if (queue_ev.get("graph_revision") != expected_revision
                or baked[1].get("graph_revision") != expected_revision
                or consumed[1].get("graph_revision") != expected_revision):
            raise SystemExit(f"attempt {attempt_no} queue/bake/consume source revisions are not exact")
        if not (queue_line < baked[0] < consumed[0]) or first_consumed_event is not consumed[1]:
            raise SystemExit(f"attempt {attempt_no} source order or consumed-line binding is inconsistent")
        if str(consumed[1].get("spawn")) != str(baked[1].get("spawn_no")):
            raise SystemExit(f"attempt {attempt_no} consumption is not bound to its baked spawn")
        if line_id not in consumed[1].get("steer_line_ids", []):
            raise SystemExit(f"attempt {attempt_no} consumed event omits its queued line identity")
        if consumed[1].get("pulled") != (1 if attempt_no == 1 else 2):
            raise SystemExit(f"attempt {attempt_no} source pull count differs from its real inbox result")
        started = next(((line, ev) for line, ev in parsed
                        if queue_line < line < baked[0]
                        and ev.get("event") == "node.started" and ev.get("node") == "tune"), None)
        if started is None:
            raise SystemExit(f"attempt {attempt_no} has no node.started source event before its bake")
        attempts.append({
            "attempt": attempt_no,
            "graph_revision": baked[1]["graph_revision"],
            "queue_graph_revision": queue_ev.get("graph_revision"),
            "steer_line_id": line_id,
            "inbox_line": inbox_by_id[line_id][0][0],
            "queue_event_line": queue_line,
            "node_started_event_line": started[0],
            "baked_event_line": baked[0],
            "consumed_event_line": consumed[0],
            "first_consumed_event_line": first_consumed_line,
            "queued_receipt_id": f"e{queue_line}",
            "baked_receipt_id": f"e{baked[0]}",
            "consumed_receipt_id": f"e{consumed[0]}",
            "spawn": spawn_no,
        })

    stage = {"steer.queued": "queued", "steer.delivered": "delivered",
             "steer.baked": "baked", "steer.consumed": "consumed"}
    bake_names = {p.name for p in (r / "steer").glob("*.a*.jsonl")}
    attempt_revisions = {item["attempt"]: item["graph_revision"] for item in attempts}
    queue_attempts = {item["queue_event_line"]: item["attempt"] for item in attempts}
    expected = []
    expected_history = []
    for line_no, ev in parsed:
        if ev.get("node") != "tune" or ev.get("event") not in stage:
            continue
        kind = stage[ev["event"]]
        row = {"id": f"e{line_no}", "stage": kind, "at": ev.get("ts")}
        attempt_no = None
        graph_revision = None
        if kind in ("queued", "delivered"):
            row["n"] = 1
            if kind == "queued":
                attempt_no = queue_attempts.get(line_no)
                graph_revision = attempt_revisions.get(attempt_no)
        else:
            count = ev.get("n_lines" if kind == "baked" else "pulled")
            spawn = ev.get("spawn_no" if kind == "baked" else "spawn")
            spawn = spawn if type(spawn) is int else int(spawn) if (
                isinstance(spawn, str) and spawn.isdecimal()) else None
            if count == 0 or spawn is None or f"tune.a{spawn}.jsonl" not in bake_names:
                continue
            row["n"] = count if type(count) is int else None
            row["spawn"] = spawn
            attempt_no = spawn + 1
            graph_revision = ev.get("graph_revision")
        expected.append((line_no, row))
        if attempt_no is not None:
            history_row = {"id": row["id"], "stage": kind, "attempt": attempt_no}
            if graph_revision:
                history_row["graph_revision"] = graph_revision
            expected_history.append((line_no, history_row))
    expected_receipts = [row for _, row in sorted(expected, reverse=True)]
    expected_attempt_history = [row for _, row in sorted(expected_history, reverse=True)]
    if len(expected_receipts) != 6 or {row["stage"] for row in expected_receipts} != {"baked", "consumed", "queued"}:
        raise SystemExit(f"frame-11 engine did not produce two genuine steer triads: {expected_receipts!r}")
    if len(expected_attempt_history) != 6:
        raise SystemExit(f"frame-11 history attribution is incomplete: {expected_attempt_history!r}")
    projected = steer_fact.get("receipts") or []
    projected_history = steer_fact.get("attempt_history") or []
    if projected != expected_receipts:
        raise SystemExit("frame-11 dashboard receipts differ from source event-line projection: "
                         f"expected={expected_receipts!r} actual={projected!r}")
    if projected_history != expected_attempt_history:
        raise SystemExit("frame-11 dashboard attempt attribution differs from source events: "
                         f"expected={expected_attempt_history!r} actual={projected_history!r}")
    attempts_count = node.get("attempts")
    current_attempt = max((item["attempt"] for item in attempts), default=None)
    node_log_name = Path(str(node.get("log_path") or "")).name
    if node.get("status") != "done" or node_log_name != "tune.a1.log" or current_attempt != 2:
        raise SystemExit(f"frame-11 dashboard lacks the second source-proven spawn: "
                         f"{node.get('status')!r}/{node_log_name!r}/attempt={current_attempt!r}")

    child_pulls = []
    for item in attempts:
        log_path = r / "logs" / f"tune.a{item['spawn']}.log"
        log_text = log_path.read_text(encoding="utf-8")
        def logged_json(prefix):
            line = next((line for line in log_text.splitlines() if line.startswith(prefix)), None)
            if line is None:
                raise SystemExit(f"frame-11 fake child log {log_path.name} omits {prefix}")
            try:
                return json.loads(line[len(prefix):])
            except ValueError as exc:
                raise SystemExit(f"frame-11 fake child log has invalid {prefix} JSON") from exc
        pulled = logged_json("PULLED:")
        repull = logged_json("REPULL:")
        expected_pull = [prior_cue] if item["attempt"] == 1 else [prior_cue, current_cue]
        if pulled != expected_pull or repull != []:
            raise SystemExit(f"frame-11 child attempt {item['attempt']} pull differs from its source bake")
        child_pulls.append({"attempt": item["attempt"], "pulled_count": len(pulled), "repull_count": len(repull)})

    relevant = []
    for line_no, ev in parsed:
        event = ev.get("event")
        if (event in {"graph.amended", "graph.reloaded", "runner.attempt_preamble", "run.reconcile"}
                or (ev.get("node") == "tune" and event in (set(stage) | {"node.started", "node.finished"}))):
            item = {"line": line_no, "event": event}
            for key in ("node", "ts", "spawn_no", "n_lines", "drained_cues", "mechanism",
                        "spawn", "pulled", "steer_line_id", "steer_line_ids",
                        "attempt", "rev", "sha", "graph_revision", "status", "error_class"):
                if key in ev:
                    item[key] = ev[key]
            relevant.append(item)
    proof = {
        "status": "verified_engine_projection",
        **source_identity,
        "run_id": run_id,
        "engine": "pinned wf.py with tests/fake child",
        "dashboard_projection": "dashboard/plugin_api._view(full=True)",
        "graph_revision_before": revision_zero,
        "graph_revision_after": revision_three,
        "pre_transition_node": {"status": tune_before.get("status"),
                                "attempts": tune_before.get("attempts")},
        "post_transition_node": {"status": node.get("status"), "attempts": attempts_count,
                                "spawn": attempts[-1]["spawn"]},
        "current_attempt": current_attempt,
        "attempt_history": attempts,
        "revision_binding": {
            "prior_attempt_revision": revision_two,
            "current_attempt_revision": revision_three,
            "prior_queue_event_line": attempts[0]["queue_event_line"],
            "current_queue_event_line": attempts[1]["queue_event_line"],
        },
        "child_pulls": child_pulls,
        "source_events": relevant,
        "projected_steer": steer_fact,
        "projection_matches_source_lines": True,
        "actual_host": False,
    }
    proof["event_log"] = {
        "file": "frame11-demo-steer-events.jsonl",
        "sha256": hashlib.sha256(event_bytes).hexdigest(),
        "line_count": len(event_bytes.decode("utf-8").splitlines()),
    }
    evidence_dir = os.environ.get("RC11_PROOF_OUT")
    if evidence_dir:
        outdir = Path(evidence_dir)
        outdir.mkdir(parents=True, exist_ok=True)
        (outdir / proof["event_log"]["file"]).write_bytes(event_bytes)
        (outdir / "frame11-demo-steer-proof.json").write_text(
            json.dumps(proof, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return proof


def _generate_steer_only_in_root(proof_out, generator_root):
    global GEN, HOME, RUNS
    GEN = Path(generator_root).resolve()
    HOME = GEN / "home"
    RUNS = HOME / "workflows"
    if GEN.exists() and any(GEN.iterdir()):
        raise SystemExit(f"frame-11 generator root is not empty: {GEN}")
    GEN.mkdir(parents=True, exist_ok=True)
    HOME.mkdir(parents=True)
    outdir = Path(proof_out).resolve()
    if outdir.exists() and any(outdir.iterdir()):
        raise SystemExit(f"frame-11 proof output is not empty: {outdir}")
    outdir.mkdir(parents=True, exist_ok=True)
    os.environ["RC11_PROOF_OUT"] = str(outdir)
    env = dict(os.environ, HERMES_HOME=str(HOME), WF_RUNS_ROOT=str(RUNS),
               FAKE_LOG=str(GEN / "fake.log"))
    os.environ["HERMES_HOME"] = str(HOME)
    os.environ["WF_RUNS_ROOT"] = str(RUNS)

    local_id = "local-" + "a" * 64
    owner = {"session_id": "chat:demo-hold-owner", "ui_session_id": local_id}
    proof = make_steer_proof(load_capture_door(), owner, env)
    details = pa._view(RUNS / "demo-steer", full=True)
    listed = pa._list_runs(offset=0, limit=100)
    run_row = next((row for row in listed.get("runs", [])
                    if row.get("id") == "demo-steer"), None)
    if details is None or run_row is None:
        raise SystemExit("frame-11 fresh run missing from the dashboard read model")

    def neutralize(obj):
        if isinstance(obj, str):
            return obj.replace(str(REPO), "/repo/hermes-workflows").replace(str(HOME), "/demo-home")
        if isinstance(obj, list):
            return [neutralize(item) for item in obj]
        if isinstance(obj, dict):
            return {key: neutralize(value) for key, value in obj.items()}
        return obj

    payload = {"proof": proof, "run": neutralize(run_row), "details": neutralize(details)}
    payload_path = outdir / "frame11-demo-steer-payload.json"
    payload_path.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n",
                            encoding="utf-8")
    print(f"generated frame-11 proof and current read model in {outdir}")


def generate_steer_only(proof_out):
    """Run frame 11 in isolated output without baking tracked payloads."""
    import tempfile

    generator_root = os.environ.get("RC11_GEN_ROOT")
    if generator_root:
        _generate_steer_only_in_root(proof_out, generator_root)
    else:
        with tempfile.TemporaryDirectory(prefix="wf-frame11-gen-") as generator_root:
            _generate_steer_only_in_root(proof_out, generator_root)


def main():
    import argparse
    import shutil

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--steer-proof-only", action="store_true",
                        help="generate only frame-11 proof/read-model artifacts")
    parser.add_argument("--proof-out", type=Path,
                        help="isolated output directory for frame-11 proof artifacts")
    args = parser.parse_args()
    if args.steer_proof_only:
        if args.proof_out is None:
            parser.error("--steer-proof-only requires --proof-out DIR")
        generate_steer_only(args.proof_out)
        return
    if args.proof_out is not None:
        parser.error("--proof-out requires --steer-proof-only")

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

    # -- demo-steer: the source is this head's actual event log and dashboard
    #    projection. Queue to a pending node against revision N, amend to N+1,
    #    then release the gate so the amended spawn bakes the queued line.
    make_steer_proof(load_capture_door(), base_owner, env)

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
    missing = sorted({"demo-hold", "demo-incident", "demo-archive", "demo-scan", "demo-budge", "demo-steer"} - set(ids))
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
