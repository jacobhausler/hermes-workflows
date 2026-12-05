#!/usr/bin/env python3
"""Item #76 (verb-roadmap/wait-payload): mid-run status/wait must NOT
re-ship every committed node output (measured 91% of a real wait payload).
Compact default while running/pending (output pointer: keys + bytes + how to
get the bytes); detail="full" opts in; terminal payloads are always full.
"""
import importlib.util, json, os, shutil, sys, time
from pathlib import Path
from unittest.mock import patch

BUILD = Path(os.environ.get("WF_TEST_BUILD") or Path(__file__).parent)
if os.environ.get("WF_TEST_BUILD") and not (BUILD / "fake").exists():
    raise SystemExit("WF_TEST_BUILD names a tests/ dir (this test reads fixtures under it); got " + str(BUILD))

ROOT = BUILD.parent
sys.path.insert(0, str(ROOT))
HOME = BUILD / "home76"
if HOME.exists(): shutil.rmtree(HOME)
HOME.mkdir(parents=True)
# #71: HERMES_HOME alone does NOT sandbox the shelf — the context-local home
# override outranks the env in lane processes; WF_RUNS_ROOT is checked first and
# pins runs/library wherever the door resolves. Without it, saves pollute prod.
os.environ["HERMES_HOME"] = str(HOME)
os.environ["WF_RUNS_ROOT"] = str(HOME / "workflows")
scout_output = {"result": "ok", "goal": "a" * 80,
                "items": [{"i": i, "blob": ("x%d" % i) * 50} for i in range(60)]}
held = HOME / "b.started"
release = HOME / "b.release"
fake = HOME / "fake76"
fake.write_text(f"""#!/usr/bin/env python3
import json, sys, time
from pathlib import Path

args = sys.argv[1:]
if '--query-file' not in args:
    sys.exit(0)
prompt = Path(args[args.index('--query-file') + 1]).read_text()
if 'WAIT-PAYLOAD-PRODUCER' in prompt:
    answer = {scout_output!r}
else:
    assert 'WAIT-PAYLOAD-HOLD' in prompt
    Path({str(held)!r}).touch()
    print('holding the second child', flush=True)
    limit = time.monotonic() + 45
    while not Path({str(release)!r}).is_file() and time.monotonic() < limit:
        time.sleep(.05)
    assert Path({str(release)!r}).is_file()
    answer = {{'result': 'released'}}
print('```json\\n' + json.dumps(answer) + '\\n```', flush=True)
""")
fake.chmod(0o755)
os.environ["HERMES_WF_HERMES_BIN"] = str(fake)

spec = importlib.util.spec_from_file_location("door76", ROOT / "__init__.py")
door = importlib.util.module_from_spec(spec); spec.loader.exec_module(door)
import wf_test_isolation as _iso71; _iso71.install(door)  # #71 r5: pin settings.runs_root alongside WF_RUNS_ROOT

fails = 0
def check(label, cond, detail=""):
    global fails
    print(("PASS " if cond else "FAIL ") + label + (f"  [{detail}]" if detail and not cond else ""))
    fails += 0 if cond else 1

graph = {"name": "f76-payload", "nodes": [
    {"id": "a", "type": "agent", "goal": "WAIT-PAYLOAD-PRODUCER"},
    {"id": "b", "type": "agent", "goal": "WAIT-PAYLOAD-HOLD", "after": ["a"]},
]}
out = door.act_run({"graph": graph,
                    "name": "f76-payload"})
rid = out["run_id"]


def live_window(status):
    return (status.get("status") == "running"
            and status["nodes"]["a"]["status"] == "done"
            and status["nodes"]["b"]["status"] == "running")


st = {}
run = door.run_dir(rid)
read_node = door._common.node_rec
read_run = door.run_state


def let_child_finish_after_snapshot(r, node, *args, **kwargs):
    snap = read_node(r, node, *args, **kwargs)
    if r == run and node["id"] == "b" and snap[0] == "pending" and not release.exists():
        release.touch()
        deadline = time.monotonic() + 20
        while time.monotonic() < deadline:
            if (door._common.runner_exit_read(run) or {}).get("reason") == "done":
                return snap
            time.sleep(.02)
        raise AssertionError("the real runner did not publish its done receipt")
    return snap


def overlapping_read(r, *args, **kwargs):
    with patch.object(door._common, "node_rec", let_child_finish_after_snapshot):
        return read_run(r, *args, **kwargs)


try:
    for _ in range(80):
        st = door.act_status({"run_id": rid})
        if held.is_file() and live_window(st):
            break
        time.sleep(.25)
    check("setup: a done + b held in the live runner", held.is_file() and live_window(st), json.dumps(st)[:200])
    an = st["nodes"]["a"]["output"]
    check("mid-run default carries NO committed output bytes",
          isinstance(an, dict) and an.get("output_ptr", "").startswith("nodes"), json.dumps(an)[:220])
    check("pointer carries keys + bytes so the parent can decide",
          sorted(an.get("output_keys", [])) == sorted(scout_output)
          and isinstance(an.get("output_bytes"), int), json.dumps(an)[:220])
    w = door.act_wait({"run_id": rid, "timeout": 1})
    check("mid-run act_wait stays compact too (same regime)",
          "note" in w and live_window(w)
          and w["nodes"]["a"]["output"].get("output_ptr", "").startswith("nodes"), json.dumps(w)[:220])
    full = [door.act_status({"run_id": rid, "detail": "full"}) for _ in range(2)]
    compact = [door.act_status({"run_id": rid}) for _ in range(2)]
    check("both full views attach the actual committed output while b is held",
          all(live_window(x) and x["nodes"]["a"]["output"] == scout_output for x in full))
    check("both compact views remain in the same running window", all(live_window(x) for x in compact))
    committed_bytes = len(json.dumps(scout_output))
    cmax = max(len(json.dumps(x)) for x in compact)
    fmin = min(len(json.dumps(x)) for x in full)
    check("compact payload sheds the committed bytes during the held window",
          cmax + int(0.8 * committed_bytes) <= fmin,
          f"compact={cmax} full={fmin} committed={committed_bytes}")
    with patch.object(door, "run_state", overlapping_read):
        overlap = door.act_status({"run_id": rid})
    assert release.is_file(), f"did not overlap the read and the final commit: {run}"
    check("a terminal snapshot cannot omit the last child output",
          overlap["status"] != "done" or (
              overlap["nodes"]["b"]["status"] == "done"
              and overlap["nodes"]["b"].get("output") == {"result": "released"}),
          f"status={overlap['status']} b={overlap['nodes']['b']['status']} "
          f"output={overlap['nodes']['b'].get('output')!r}")
finally:
    release.touch()

# terminal payload: always full, pointer gone
stt = {}
for _ in range(120):
    stt = door.act_status({"run_id": rid})
    if stt.get("status") == "done": break
    time.sleep(0.5)
check("terminal run status is done", stt and stt.get("status") == "done", json.dumps(stt)[:160])
check("terminal payload carries outputs without asking for detail",
      stt["nodes"]["a"].get("output") == scout_output
      and stt["nodes"]["b"].get("output") == {"result": "released"}, json.dumps(stt.get("nodes"))[:300])


def reader_without_last_record(r, node, *args, **kwargs):
    if r == run and node["id"] == "b":
        return "pending", None
    return read_node(r, node, *args, **kwargs)


with (patch.object(door._common, "node_rec", reader_without_last_record),
      patch.object(door._common, "runner_alive", return_value=False),
      patch.object(door, "_respawn_runner") as respawn):
    waiting = door.act_wait({"run_id": rid, "timeout": 0})
    check("wait does not respawn a run with a valid done receipt and an unreadable node",
          (waiting.get("runner_exit") or {}).get("reason") == "done" and not respawn.called,
          f"exit={waiting.get('runner_exit')!r} respawns={respawn.call_count}")
print("ALL PASS" if not fails else "FAILURES PRESENT"); sys.exit(0 if not fails else 1)
