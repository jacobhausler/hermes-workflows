#!/usr/bin/env python3
"""Item #76 (verb-roadmap/wait-payload): mid-run status/wait must NOT
re-ship every committed node output (measured 91% of a real wait payload).
Compact default while a run is NON-terminal — running, pending, held at a
human gate, interrupted (est-sy342.41: 746 KB shipped at a gate hold) — with
output pointers (keys + bytes + how to get the bytes) deciding the pay-for-
detail call; detail="full" opts in.

est-0k6be: a TERMINAL payload no longer ships unconditionally full. A terminal
answer includes outputs inline UNLESS the whole answer would exceed the status
budget (WORKFLOW_STATUS_BUDGET, default 80,000 — the harness's 100,000-char
tool-result ceiling less headroom); over it the largest node outputs are pointed
(result node last) with a top-level `output_budget` receipt, and detail="full"
ships the bytes. A small terminal run is byte-identical to the old contract.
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
# est-0k6be fixtures: controlled sizes so the budget/ordering legs are exact.
small_verdict = {"verdict": "ship"}                       # 19 B inline — never worth a pointer
def _blob(n): return {"result": "ok", "blob": "y" * n}    # ~n+28 B serialized
big60, med30, sm5 = _blob(60_000), _blob(30_000), _blob(5_000)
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
elif 'F76-VERD' in prompt:
    answer = {small_verdict!r}
elif 'F76-B60' in prompt:
    answer = {big60!r}
elif 'F76-M30' in prompt:
    answer = {med30!r}
elif 'F76-S5' in prompt:
    answer = {sm5!r}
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

# terminal payload of a SMALL run: outputs inline without asking for detail
# (under the est-0k6be budget, so the pre-0k6be contract holds unchanged).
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
# terminal => full UNLESS the whole answer busts the est-0k6be budget. These
# cases have NO live child at the read.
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
# est-0k6be: this run's one committed output is >=100 KB, so the terminal answer
# busts the 80 KB budget — the big output is now pointed by DEFAULT (was: inline).
check("terminal (released) payload points the over-budget output and carries a receipt",
      stt2.get("status") == "done" and stt2.get("terminal") is True
      and isinstance(stt2["nodes"]["a"].get("output"), dict)
      and stt2["nodes"]["a"]["output"].get("output_ptr", "").startswith("nodes")
      and stt2["nodes"]["a"]["output"].get("output_bytes") == len(big_json)
      and stt2.get("output_budget", {}).get("pointed") == 1
      and stt2.get("output_budget", {}).get("limit") == 80_000,
      json.dumps({k: stt2.get(k) for k in ("nodes", "output_budget")})[:260])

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


# ============================================================================
# est-0k6be — the terminal output budget. A terminal run whose answer busts the
# budget points its largest outputs (result node last) with an `output_budget`
# receipt; detail="full" ships the bytes; a small terminal run is byte-identical
# to the pre-0k6be contract. Every leg goes through the door (act_status /
# act_wait), never a direct run_state read.
# ============================================================================
def door_ser(x):
    return len(json.dumps(x, ensure_ascii=False, default=str))   # the door's own serialization (handle())


def wait_done(rid_, tries=120):
    s = {}
    for _ in range(tries):
        s = door.act_status({"run_id": rid_})
        if s.get("status") == "done":
            return s
        time.sleep(0.5)
    return s


os.environ.pop("WORKFLOW_STATUS_BUDGET", None)   # exercise the shipped default

# (a) over-budget terminal run: the big node is pointed, a small verdict stays
#     inline, the whole answer fits, and the receipt's payload_bytes equals the
#     size of the same run's detail="full" answer measured the same way.
g_a = {"name": "f76-a", "nodes": [
    {"id": "big", "type": "agent", "goal": "F76-BIG"},
    {"id": "ver", "type": "agent", "goal": "F76-VERD", "after": ["big"]},
]}
rid_a = door.act_run({"graph": g_a, "name": "f76-a"})["run_id"]
full_a = door.act_status({"run_id": rid_a, "detail": "full"}) if wait_done(rid_a) else {}
full_a = door.act_status({"run_id": rid_a, "detail": "full"})
def_a = door.act_status({"run_id": rid_a})
check("(a) setup: run done, the full answer alone busts the 80 KB budget",
      def_a.get("status") == "done" and door_ser(full_a) > 80_000,
      f"status={def_a.get('status')} full={door_ser(full_a)}")
check("(a) default answer is at or under the budget",
      door_ser(def_a) <= 80_000, f"default={door_ser(def_a)}")
check("(a) the big node carries the pointer fields",
      isinstance(def_a["nodes"]["big"].get("output"), dict)
      and def_a["nodes"]["big"]["output"].get("output_ptr", "").startswith("nodes")
      and def_a["nodes"]["big"]["output"].get("output_bytes") == len(big_json)
      and def_a["nodes"]["big"]["output"].get("output_keys") == sorted(big_output),
      json.dumps(def_a["nodes"]["big"].get("output"))[:220])
check("(a) the small verdict node's output is still inline",
      def_a["nodes"]["ver"].get("output") == small_verdict,
      json.dumps(def_a["nodes"]["ver"].get("output"))[:120])
check("(a) output_budget is present with exactly the three receipt fields",
      set(def_a.get("output_budget", {})) == {"limit", "payload_bytes", "pointed"}
      and def_a["output_budget"]["limit"] == 80_000
      and def_a["output_budget"]["pointed"] == 1,
      json.dumps(def_a.get("output_budget")))
check("(a) payload_bytes == the detail=\"full\" answer size measured the same way",
      def_a.get("output_budget", {}).get("payload_bytes") == door_ser(full_a),
      f"receipt={def_a.get('output_budget',{}).get('payload_bytes')} full={door_ser(full_a)}")

# (b) detail="full" on the same run carries every output and no receipt.
check("(b) detail=full carries the big output inline",
      full_a["nodes"]["big"].get("output") == big_output,
      json.dumps(full_a["nodes"]["big"].get("output"))[:120])
check("(b) detail=full carries the small output inline",
      full_a["nodes"]["ver"].get("output") == small_verdict,
      json.dumps(full_a["nodes"]["ver"].get("output"))[:120])
check("(b) detail=full ships NO output_budget receipt",
      "output_budget" not in full_a, json.dumps(sorted(full_a))[:200])

# (c) wait on the same terminal run answers exactly as status does.
wa = door.act_wait({"run_id": rid_a, "timeout": 0})
check("(c) wait on a terminal run points the big output like status does",
      wa.get("status") == "done"
      and isinstance(wa["nodes"]["big"].get("output"), dict)
      and wa["nodes"]["big"]["output"].get("output_ptr", "").startswith("nodes")
      and wa.get("output_budget", {}).get("pointed") == 1
      and wa["nodes"]["ver"].get("output") == small_verdict,
      json.dumps({k: wa.get(k) for k in ("status", "output_budget")})[:200])

# (d) a declared result node: with a large sibling it stays inline and the echo
#     is unchanged; when the result node itself must be pointed the echo carries
#     the pointer fields (never output:null).
g_d1 = {"name": "f76-d1", "result": "ver", "nodes": [
    {"id": "big", "type": "agent", "goal": "F76-BIG"},
    {"id": "ver", "type": "agent", "goal": "F76-VERD", "after": ["big"]},
]}
rid_d1 = door.act_run({"graph": g_d1, "name": "f76-d1"})["run_id"]
res_d1 = wait_done(rid_d1)
full_d1 = door.act_status({"run_id": rid_d1, "detail": "full"})
check("(d) result node with a large sibling: sibling pointed, result stays inline, echo unchanged",
      isinstance(res_d1["nodes"]["big"].get("output"), dict)
      and res_d1["nodes"]["big"]["output"].get("output_ptr", "").startswith("nodes")
      and res_d1["nodes"]["ver"].get("output") == small_verdict
      and res_d1.get("result") == full_d1.get("result")
      and res_d1.get("result", {}).get("output") == small_verdict,
      json.dumps({"res": res_d1.get("result"), "big": res_d1["nodes"]["big"].get("output")})[:260])
g_d2 = {"name": "f76-d2", "result": "big", "nodes": [
    {"id": "big", "type": "agent", "goal": "F76-BIG"},
    {"id": "ver", "type": "agent", "goal": "F76-VERD", "after": ["big"]},
]}
rid_d2 = door.act_run({"graph": g_d2, "name": "f76-d2"})["run_id"]
res_d2 = wait_done(rid_d2)
check("(d) result node itself pointed: the echo carries the same pointer fields, never output:null",
      res_d2["nodes"]["big"].get("output", {}).get("output_ptr", "").startswith("nodes")
      and isinstance(res_d2.get("result", {}).get("output"), dict)
      and res_d2["result"]["output"].get("output_ptr", "").startswith("nodes")
      and res_d2["result"]["output"] == res_d2["nodes"]["big"]["output"]
      and res_d2.get("result", {}).get("node") == "big",
      json.dumps(res_d2.get("result"))[:220])

# (e) ordering: three distinct-size outputs where pointing the largest alone
#     fits — exactly that one is pointed.
g_e = {"name": "f76-e", "nodes": [
    {"id": "n60", "type": "agent", "goal": "F76-B60"},
    {"id": "n30", "type": "agent", "goal": "F76-M30", "after": ["n60"]},
    {"id": "n05", "type": "agent", "goal": "F76-S5", "after": ["n30"]},
    {"id": "ver", "type": "agent", "goal": "F76-VERD", "after": ["n05"]},
]}
rid_e = door.act_run({"graph": g_e, "name": "f76-e"})["run_id"]
res_e = wait_done(rid_e)
def_ser_e = door_ser(res_e)
full_e = door.act_status({"run_id": rid_e, "detail": "full"})
check("(e) setup: full answer over budget, default answer fits",
      door_ser(full_e) > 80_000 and def_ser_e <= 80_000,
      f"full={door_ser(full_e)} default={def_ser_e}")
def _pointed_only(s):
    return [nid for nid, v in s.get("nodes", {}).items()
            if isinstance(v.get("output"), dict) and "output_ptr" in v["output"]]
check("(e) exactly the largest output is pointed; the smaller two stay inline",
      _pointed_only(res_e) == ["n60"]
      and res_e["nodes"]["n30"].get("output") == med30
      and res_e["nodes"]["n05"].get("output") == sm5
      and res_e["nodes"]["ver"].get("output") == small_verdict,
      f"pointed={_pointed_only(res_e)} receipt={res_e.get('output_budget')}")

# (f) the knob: a smaller budget points more; an invalid value behaves as the
#     shipped default (fail-closed), on the SAME terminal run.
def_e_default = res_e["output_budget"]["pointed"]
os.environ["WORKFLOW_STATUS_BUDGET"] = "1000"
res_e_small = door.act_status({"run_id": rid_e})
os.environ["WORKFLOW_STATUS_BUDGET"] = "not-a-number"
res_e_bad = door.act_status({"run_id": rid_e})
os.environ["WORKFLOW_STATUS_BUDGET"] = "-5"
res_e_neg = door.act_status({"run_id": rid_e})
del os.environ["WORKFLOW_STATUS_BUDGET"]
res_e_unset = door.act_status({"run_id": rid_e})
check("(f) a small budget value points strictly more outputs",
      res_e_small["output_budget"]["pointed"] > def_e_default
      and res_e_small["output_budget"]["limit"] == 1000,
      f"small={res_e_small['output_budget']} default_pointed={def_e_default}")
check("(f) an invalid budget value behaves as the shipped default",
      res_e_bad["output_budget"] == res_e_unset["output_budget"] == res_e_neg["output_budget"]
      and res_e_bad["output_budget"]["limit"] == 80_000
      and res_e_bad["output_budget"]["pointed"] == def_e_default,
      f"bad={res_e_bad.get('output_budget')} unset={res_e_unset.get('output_budget')}")

# (g) a small terminal run: the answer is byte-identical in KEY SET to today's
#     and carries no output_budget (the existing "outputs without asking for
#     detail" check above is the behaviour half).
g_g = {"name": "f76-g", "nodes": [
    {"id": "a", "type": "agent", "goal": "WAIT-PAYLOAD-PRODUCER"},
    {"id": "ver", "type": "agent", "goal": "F76-VERD", "after": ["a"]},
]}
rid_g = door.act_run({"graph": g_g, "name": "f76-g"})["run_id"]
res_g = wait_done(rid_g)
check("(g) small terminal run has no output_budget and outputs stay inline",
      "output_budget" not in res_g
      and res_g["nodes"]["a"].get("output") == scout_output
      and res_g["nodes"]["ver"].get("output") == small_verdict,
      json.dumps({"ob": res_g.get("output_budget"), "keys": sorted(res_g)})[:220])
check("(g) key set matches the terminal answer shape (top-level keys a small run always had)",
      {"status", "nodes", "terminal", "next"} <= set(res_g) and "output_budget" not in res_g,
      json.dumps(sorted(res_g))[:220])

print("ALL PASS" if not fails else "FAILURES PRESENT"); sys.exit(0 if not fails else 1)
