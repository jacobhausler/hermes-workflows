#!/usr/bin/env python3
"""Item #76 (verb-roadmap/wait-payload): mid-run status/wait must NOT
re-ship every committed node output (measured 91% of a real wait payload).
Compact default while a run is NON-terminal — running, pending, held at a
human gate, interrupted (est-sy342.41: 746 KB shipped at a gate hold) — with
output pointers (keys + bytes + how to get the bytes) deciding the pay-for-
detail call; detail="full" opts in; terminal payloads are always full.
"""
import importlib.util, json, os, shutil, signal, sys, time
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
# est-sy342.41: the field shape — one node commits a LARGE output (>=100 KB,
# string leaves under the 100 KB clip) and the run then holds at a human gate.
big_output = {"result": "ok",
              "items": [{"i": i, "blob": ("y%d" % (i % 97)) * 60} for i in range(800)]}
big_json = json.dumps(big_output)
assert len(big_json) >= 100_000, f"fixture too small: {len(big_json)} bytes"
held = HOME / "b.started"
release = HOME / "b.release"
held2 = HOME / "b2.started"
release2 = HOME / "b2.release"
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
elif 'F76-BIG' in prompt and 'F76-SLOW' not in prompt and 'WAIT-PAYLOAD-HOLD' not in prompt:
    answer = {big_output!r}
else:
    assert 'WAIT-PAYLOAD-HOLD' in prompt or 'F76-SLOW' in prompt
    second = 'F76-SLOW' in prompt
    Path({str(held2)!r} if second else {str(held)!r}).touch()
    print('holding the second child', flush=True)
    rel = Path({str(release2)!r} if second else {str(release)!r})
    limit = time.monotonic() + 45
    while not rel.is_file() and time.monotonic() < limit:
        time.sleep(.05)
    assert rel.is_file()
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
    # The wsr one-derivation fix moved the status read's derivation into
    # wfcommon.find_run_state (the pick law's view check IS the derivation) —
    # the overlap forge rides the seam the derivation now runs through.
    with patch.object(door._common, "run_state", overlapping_read):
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

# ---- est-sy342.41: held and interrupted are NON-terminal: compact too ----
# The field failure: a run HELD at a human gate shipped every committed output
# on a default status read (746,231 bytes measured on the routing gauntlet;
# 98.7% committed bytes). The compaction above only ever covered running/pending
# while a child was in flight. The rule is now the read model's ONE terminal
# truth (wfcommon.run_is_terminal / RUN_TERMINAL): non-terminal => compact,
# terminal => full. These cases have NO live child at the read.
gate_graph = {"name": "f76-held", "nodes": [
    {"id": "a", "type": "agent", "goal": "F76-BIG"},
    {"id": "g1", "type": "gate", "after": ["a"], "question": "Ship the report?",
     "options": ["ship", "hold"], "context": "the big lane is done"},
]}
rid2 = door.act_run({"graph": gate_graph, "name": "f76-held"})["run_id"]
st2 = {}
try:
    for _ in range(160):
        st2 = door.act_status({"run_id": rid2})
        if (st2.get("status") == "held" and st2.get("nodes", {}).get("a", {}).get("status") == "done"
                and (st2.get("gate") or {}).get("id") == "g1"):
            break
        time.sleep(.25)
    check("setup: run held at the human gate after a committed the big output",
          st2.get("status") == "held" and st2["nodes"]["a"]["status"] == "done"
          and st2["gate"]["id"] == "g1", json.dumps(st2)[:200])
    check("held is non-terminal on the read model's own truth",
          st2.get("terminal") is False and st2.get("status") == "held", str(st2.get("terminal")))
    ptr2 = st2["nodes"]["a"].get("output")
    check("held default carries NO committed output bytes — pointer only",
          isinstance(ptr2, dict) and ptr2.get("output_ptr", "").startswith("nodes")
          and ptr2.get("output_bytes") == len(big_json)
          and ptr2.get("output_keys") == sorted(big_output), json.dumps(ptr2)[:200])
    held_bytes = len(json.dumps(st2))
    check("held default payload is under 20 KB despite a >=100 KB committed output",
          held_bytes < 20_000, f"payload={held_bytes} committed={len(big_json)}")
    check("the gate block rides the compact payload unchanged",
          st2["gate"]["question"] == "Ship the report?"
          and st2["gate"]["options"] == ["ship", "hold"]
          and st2["gate"]["context"] == "the big lane is done", json.dumps(st2.get("gate")))
    w2 = door.act_wait({"run_id": rid2, "timeout": 1})
    check("act_wait at the hold boundary shares the compact shaping (same code path)",
          w2.get("status") == "held" and "output_ptr" in json.dumps(w2["nodes"]["a"].get("output"))
          and w2["gate"]["question"] == "Ship the report?"
          and len(json.dumps(w2)) < 20_000, json.dumps(w2.get("nodes", {}).get("a"))[:200])
    full2 = door.act_status({"run_id": rid2, "detail": "full"})
    check("held detail=full still attaches the bytes",
          full2["nodes"]["a"].get("output") == big_output,
          json.dumps(full2["nodes"]["a"].get("output"))[:120])
    check("held detail=full ships the big bytes (> the compact cap)",
          len(json.dumps(full2)) > 100_000, str(len(json.dumps(full2))))
    print(f"INFO est-sy342.41: held default payload={held_bytes}B vs full="
          f"{len(json.dumps(full2))}B (committed output={len(big_json)}B)")
finally:
    door.act_release({"run_id": rid2, "gate_id": "g1", "answer": "ship"})
stt2 = {}
for _ in range(120):
    stt2 = door.act_status({"run_id": rid2})
    if stt2.get("status") == "done":
        break
    time.sleep(0.5)
check("terminal (released) payload stays full — the existing contract",
      stt2.get("status") == "done" and stt2.get("terminal") is True
      and stt2["nodes"]["a"].get("output") == big_output, json.dumps(stt2)[:200])

# interrupted: unfinished work, runner SIGKILLed, nothing live.
int_graph = {"name": "f76-int", "nodes": [
    {"id": "a2", "type": "agent", "goal": "F76-BIG"},
    {"id": "b2", "type": "agent", "goal": "F76-SLOW", "after": ["a2"]},
]}
rid3 = door.act_run({"graph": int_graph, "name": "f76-int"})["run_id"]
run3 = door.run_dir(rid3)
st3 = {}
for _ in range(160):
    st3 = door.act_status({"run_id": rid3})
    if (st3.get("status") == "running" and st3["nodes"]["a2"]["status"] == "done"
            and st3["nodes"]["b2"]["status"] == "running"):
        break
    time.sleep(.25)
check("setup: a2 done, b2 running in the live runner",
      st3.get("status") == "running" and st3["nodes"]["a2"]["status"] == "done"
      and st3["nodes"]["b2"]["status"] == "running", json.dumps(st3)[:200])
try:
    os.kill(int((run3 / "wf.pid").read_text()), signal.SIGKILL)
except (ProcessLookupError, ValueError, FileNotFoundError):
    pass
release2.touch()   # let the orphan child retire quickly
st3 = {}
for _ in range(80):
    st3 = door.act_status({"run_id": rid3})
    if st3.get("status") == "interrupted":
        break
    time.sleep(.25)
check("setup: dead runner + unfinished work reads interrupted",
      st3.get("status") == "interrupted" and st3.get("terminal") is False, json.dumps(st3)[:200])
ptr3 = st3["nodes"]["a2"].get("output")
check("interrupted default is compact: pointer, no bytes, under 20 KB",
      isinstance(ptr3, dict) and ptr3.get("output_ptr", "").startswith("nodes")
      and ptr3.get("output_bytes") == len(big_json) and len(json.dumps(st3)) < 20_000,
      f"ptr={json.dumps(ptr3)[:160]} payload={len(json.dumps(st3))}")
full3 = door.act_status({"run_id": rid3, "detail": "full"})
check("interrupted detail=full attaches the bytes (the pre-wait inspection path)",
      full3["nodes"]["a2"].get("output") == big_output,
      json.dumps(full3["nodes"]["a2"].get("output"))[:120])

print("ALL PASS" if not fails else "FAILURES PRESENT"); sys.exit(0 if not fails else 1)
