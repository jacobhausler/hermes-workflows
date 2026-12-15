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
ships the bytes. A terminal answer at or under the budget is byte-for-byte what
origin/main's act_status returned — on the wire, not only in key set.
est-etxzb (this PR): every inter-process handoff wait in this file is a
bounded-deadline poll on the STATE it waits for, and the (d4) exact-fit leg
canonicalizes the run's committed load-history before measuring bytes. The
file's CI wall rose 5.6 -> 19.4 s on est-3p1ax's loaded lanes and leg (d4)
reddened once (delta=39) — the fixed iteration budgets were betting on a
quiet runner. Fix the bet, never the threshold: no assertion was relaxed.
"""
import importlib.util, json, os, shutil, signal, subprocess, sys, time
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
med15, res20 = _blob(15_000), _blob(20_000)
optr_output = {"output_ptr": "artifact.md", "blob": "y" * 90_000}   # ~90.3 KB serialized (leaf under the 100 KB clip): a legit committed output that merely CONTAINS an output_ptr key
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
elif 'F76-M15' in prompt:
    answer = {med15!r}
elif 'F76-R20' in prompt:
    answer = {res20!r}
elif 'F76-S5' in prompt:
    answer = {sm5!r}
elif 'F76-OPTR' in prompt:
    answer = {optr_output!r}
elif 'F76-ADJ' in prompt:
    _t = prompt.split('F76-ADJ', 1)[1].split(':', 1)[1]
    _dig = ''
    for _c in _t:
        if not _c.isdigit():
            break
        _dig += _c
    answer = {{'result': 'ok', 'blob': 'y' * int(_dig)}}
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


def wait_status(pred, rid_, *, deadline_s, poll_s=0.25):
    """est-etxzb: the ONE handoff-wait shape for this file. Re-reads status and
    returns the first read satisfying pred; at the wall-clock deadline it
    returns the last read so the caller's own check reddens with the payload.
    A fixed iteration budget (N polls x sleep) is a bet on the next actor's
    latency and reddens on a loaded runner; a bounded deadline waits on the
    STATE. The bound is generous because it only prices FAILURE latency — the
    success path returns on the first read that sees the state — so a quiet
    lap pays what it paid before."""
    end = time.monotonic() + deadline_s
    while True:
        st = door.act_status({"run_id": rid_})
        if pred(st) or time.monotonic() >= end:
            return st
        time.sleep(poll_s)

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
        # est-etxzb (b)-shape: this wait is already a bounded deadline on the
        # state (the runner's done receipt); what the lap widened is the bound.
        # 20 s bet that the runner's finalize lap fits a quiet machine —
        # est-3p1ax's weighted lanes put eight fat integration cases on one CI
        # runner (this file's own wall tripled against that sharing), and the
        # same sharing stretches this lap. Widening prices only the failure
        # latency; the success path returns on the first read that sees it.
        deadline = time.monotonic() + 60
        while time.monotonic() < deadline:
            if (door._common.runner_exit_read(run) or {}).get("reason") == "done":
                return snap
            time.sleep(.02)
        raise AssertionError("the real runner did not publish its done receipt within 60 s")
    return snap


def overlapping_read(r, *args, **kwargs):
    with patch.object(door._common, "node_rec", let_child_finish_after_snapshot):
        return read_run(r, *args, **kwargs)


try:
    # est-etxzb (a): bounded-deadline wait on the setup state — the old 80 x
    # sleep(.25) budget was an iteration-bet on a quiet runner.
    st = wait_status(lambda s: held.is_file() and live_window(s), rid, deadline_s=60)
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
stt = wait_status(lambda s: s.get("status") == "done", rid, deadline_s=60, poll_s=0.5)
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
try:
    st2 = wait_status(
        lambda s: (s.get("status") == "held" and s.get("nodes", {}).get("a", {}).get("status") == "done"
                   and (s.get("gate") or {}).get("id") == "g1"),
        rid2, deadline_s=60)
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
stt2 = wait_status(lambda s: s.get("status") == "done", rid2, deadline_s=60, poll_s=0.5)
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
st3 = wait_status(
    lambda s: (s.get("status") == "running" and s.get("nodes", {}).get("a2", {}).get("status") == "done"
               and s.get("nodes", {}).get("b2", {}).get("status") == "running"),
    rid3, deadline_s=60)
check("setup: a2 done, b2 running in the live runner",
      st3.get("status") == "running" and st3["nodes"]["a2"]["status"] == "done"
      and st3["nodes"]["b2"]["status"] == "running", json.dumps(st3)[:200])
try:
    os.kill(int((run3 / "wf.pid").read_text()), signal.SIGKILL)
except (ProcessLookupError, ValueError, FileNotFoundError):
    pass
release2.touch()   # let the orphan child retire quickly
st3 = wait_status(lambda s: s.get("status") == "interrupted", rid3, deadline_s=60)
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
# receipt; detail="full" ships the bytes; an answer at or under the budget is
# byte-for-byte what origin/main's act_status returns for the same run, on the
# wire. Every leg goes through the door (act_status / act_wait), never a direct
# run_state read.
# ============================================================================
def door_bytes(x):
    return json.dumps(x, ensure_ascii=False, default=str)   # the door's own serialization (handle())


def quiet_bytes(x):
    """door_bytes minus the additive fields this night's plan REQUIRES and main
    predates. `observed_at` (w2-23) advances by DESIGN on every read — it IS the
    freshness of the runner_live field. `runner_exit.outcome` (w1-12) is the
    typed verdict written once beside the free prose reason; a pre-T09 tree has
    no such key. Both are additive ONLY: the quiet-payload equality below
    compares every other byte, which is what the baseline the wire-byte legs
    need actually claims."""
    out = {k: v for k, v in x.items() if k != "observed_at"}
    rx = out.get("runner_exit")
    if isinstance(rx, dict) and "outcome" in rx:
        out["runner_exit"] = {k: v for k, v in rx.items() if k != "outcome"}
    return door_bytes(out)


def door_ser(x):
    return len(door_bytes(x))


def wait_done(rid_, deadline_s=60):
    return wait_status(lambda s: s.get("status") == "done", rid_, deadline_s=deadline_s)


def settle(rid_, args=None, deadline_s=60):
    """Poll status until the run is done, the runner is dead, and two
    consecutive reads agree — a quieted terminal answer is byte-stable, so the
    wire-byte legs below have a deterministic baseline. est-etxzb: the bound is
    a wall-clock deadline, not an iteration count — a loaded runner pays longer
    wall, not a smaller budget."""
    end = time.monotonic() + deadline_s
    prev = None
    s = {}
    while True:
        s = door.act_status(dict({"run_id": rid_}, **(args or {})))
        cur = door_bytes(s)
        if s.get("status") == "done" and not s.get("runner_live") \
                and quiet_bytes(s) == prev:
            return s, cur
        prev = quiet_bytes(s)
        if time.monotonic() >= end:
            raise AssertionError(f"run {rid_} did not settle: {cur[:200]}")
        time.sleep(0.25)


def unpointed(rid_):
    """The DEFAULT answer with the knob set far above the answer's own size:
    every output inline, no receipt — exactly the bytes the budget pass
    measures as `payload_bytes`."""
    os.environ["WORKFLOW_STATUS_BUDGET"] = "10000000"
    try:
        s, b = settle(rid_)
    finally:
        del os.environ["WORKFLOW_STATUS_BUDGET"]
    assert "output_budget" not in s, "a far-above knob must not point anything"
    return s, b


def _pointed_only(s):
    return [nid for nid, v in s.get("nodes", {}).items()
            if isinstance(v.get("output"), dict) and "output_ptr" in v["output"]]


_BASE_DOOR = []


def base_door():
    """The origin/main door, exec'd from `git show origin/main:<file>` (its
    boot siblings included; the notice spool rides only once main ships it) in
    its own dir under the sandbox home, for a
    wire-byte compare against the SAME run dir. Returns None when the checkout
    cannot resolve origin/main (a shallow CI lane): the pinned wire-position
    check still pins the fold position there."""
    if not _BASE_DOOR:
        d2 = None
        bdir = HOME / "main-door"
        bdir.mkdir(exist_ok=True)
        for f in ("__init__.py", "wfcommon.py", "wfstart.py", "orphan_watch.py",
                  "notice_spool.py"):  # est-i9bn0 H: the post-spool main door binds it at import
            rr = subprocess.run(["git", "-C", str(ROOT), "show", f"origin/main:{f}"],
                                capture_output=True, text=True)
            if rr.returncode != 0:
                if f == "notice_spool.py":
                    continue  # pre-spool main: its door never loads the sibling
                d2 = None
                break
            (bdir / f).write_text(rr.stdout)
        else:
            specb = importlib.util.spec_from_file_location("doorMain76", bdir / "__init__.py")
            d2 = importlib.util.module_from_spec(specb)
            specb.loader.exec_module(d2)
            _iso71.install(d2)
        _BASE_DOOR.append(d2)
    return _BASE_DOOR[0]


os.environ.pop("WORKFLOW_STATUS_BUDGET", None)   # exercise the shipped default

# (a) over-budget terminal run: the big node is pointed, a small verdict stays
#     inline, the whole answer (receipt included) fits, and payload_bytes is
#     the size of the same DEFAULT answer unpointed — NOT the detail="full"
#     size (the full answer never folds, so it may be bigger).
g_a = {"name": "f76-a", "nodes": [
    {"id": "big", "type": "agent", "goal": "F76-BIG"},
    {"id": "ver", "type": "agent", "goal": "F76-VERD", "after": ["big"]},
]}
rid_a = door.act_run({"graph": g_a, "name": "f76-a"})["run_id"]
wait_done(rid_a)
big_a, big_a_bytes = unpointed(rid_a)
full_a = door.act_status({"run_id": rid_a, "detail": "full"})
def_a, def_a_bytes = settle(rid_a)
check("(a) setup: run done, the unpointed default answer alone busts the 80 KB budget",
      def_a.get("status") == "done" and len(big_a_bytes) > 80_000,
      f"status={def_a.get('status')} unpointed={len(big_a_bytes)}")
check("(a) default answer is at or under the budget, receipt included",
      len(def_a_bytes) <= 80_000, f"default={len(def_a_bytes)}")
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
check("(a) payload_bytes == the serialized size of the same default answer with the knob set far above it (unpointed)",
      def_a.get("output_budget", {}).get("payload_bytes") == len(big_a_bytes),
      f"receipt={def_a.get('output_budget', {}).get('payload_bytes')} unpointed={len(big_a_bytes)}")

# (b) detail="full" on the same run carries every output and no receipt.
check("(b) detail=full carries the big output inline",
      full_a["nodes"]["big"].get("output") == big_output,
      json.dumps(full_a["nodes"]["big"].get("output"))[:120])
check("(b) detail=full carries the small output inline",
      full_a["nodes"]["ver"].get("output") == small_verdict,
      json.dumps(full_a["nodes"]["ver"].get("output"))[:120])
check("(b) detail=full ships NO output_budget receipt",
      "output_budget" not in full_a, json.dumps(sorted(full_a))[:200])

# (c) wait on the same terminal run answers as status does — compared WHOLE,
#     apart from the fields only wait can add.
wa = door.act_wait({"run_id": rid_a, "timeout": 0})
wa_cmp = {k: v for k, v in wa.items() if k not in ("timeout_note", "note")}
check("(c) wait on a terminal run == status on that run, whole answer, on the wire"
      " (the liveness stamp excluded: two reads observe at two different instants)",
      wa_cmp.get("status") == "done" and quiet_bytes(wa_cmp) == quiet_bytes(def_a),
      f"wait={len(door_bytes(wa_cmp))} status={len(def_a_bytes)}")

# (d) a declared result node: with a large sibling it stays inline and the echo
#     is unchanged; when the result node itself must be pointed the echo carries
#     the pointer fields (never output:null).
g_d1 = {"name": "f76-d1", "result": "ver", "nodes": [
    {"id": "big", "type": "agent", "goal": "F76-BIG"},
    {"id": "ver", "type": "agent", "goal": "F76-VERD", "after": ["big"]},
]}
rid_d1 = door.act_run({"graph": g_d1, "name": "f76-d1"})["run_id"]
res_d1, _ = settle(rid_d1)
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
res_d2, _ = settle(rid_d2)
check("(d) result node itself pointed: the echo's output IS the node entry's output — the pointer dict, never output:null",
      res_d2["nodes"]["big"].get("output", {}).get("output_ptr", "").startswith("nodes")
      and isinstance(res_d2.get("result", {}).get("output"), dict)
      and res_d2["result"]["output"] == res_d2["nodes"]["big"]["output"]
      and res_d2["result"]["output"].get("output_ptr", "").startswith("nodes")
      and res_d2.get("result", {}).get("node") == "big",
      json.dumps(res_d2.get("result"))[:220])

# (d3) the result node's own output is individually LARGER than its sibling's;
#      pointing the sibling ALONE fits, so the result — pointed LAST by rule —
#      stays inline. (The `result` echo carries a second inline copy of the
#      result output, so the sibling alone must absorb the budget on its own
#      size; an implementation that sorts the result into the size order points
#      it first — two copies gone, sibling left inline — and reddens here.)
g_d3 = {"name": "f76-d3", "result": "res", "nodes": [
    {"id": "sib", "type": "agent", "goal": "F76-M15"},
    {"id": "res", "type": "agent", "goal": "F76-R20", "after": ["sib"]},
]}
rid_d3 = door.act_run({"graph": g_d3, "name": "f76-d3"})["run_id"]
settle(rid_d3)
os.environ["WORKFLOW_STATUS_BUDGET"] = "44000"
res_d3, res_d3_bytes = settle(rid_d3)
del os.environ["WORKFLOW_STATUS_BUDGET"]
check("(d) a result node LARGER than its sibling stays inline when pointing the sibling alone fits",
      door_ser(res20) > door_ser(med15)
      and _pointed_only(res_d3) == ["sib"] and len(res_d3_bytes) <= 44_000
      and res_d3["nodes"]["res"].get("output") == res20
      and res_d3.get("result", {}).get("output") == res20
      and res_d3["output_budget"]["pointed"] == 1,
      f"pointed={_pointed_only(res_d3)} ser={len(res_d3_bytes)}")

# (d4) the receipt-inclusive EXACT-FIT boundary at the shipped default (knob
#      unset, 80,000): when pointing the sibling alone makes the ACTUAL
#      serialized default answer — receipt included — exactly the limit, the
#      answer stops at that one pointer and the declared result stays inline in
#      the node entry and in the result echo (the (d) case above is the
#      below-limit control). The held `_receipt_cost` charged the receipt's
#      separator twice: appending a member to the nonempty `out` object joins it
#      with ", " — two chars — and the singleton's two braces are exactly those
#      two chars under the same default-separator json.dumps, so the singleton's
#      serialized length already IS the incremental cost; the extra +1 reddened
#      precisely this equality (hold 7513382302, item 4(d)). The pointed-1
#      answer = reply overhead + TWO inline copies of the result (the node
#      entry plus the result echo) + the sibling's pointer + the receipt —
#      invariant in the sibling's inline size (pointing removes exactly those
#      bytes), so the inline RESULT's size is what must land the sum on the
#      limit. The result's slope through the answer is 2 (both copies), so an
#      even miss is corrected by moving the blob size half the difference and
#      an odd miss by a one-char pointer shift: the door's pointer prints
#      output_bytes as a decimal width, so the loop flips the sibling across
#      the 100,000 committed-byte digit boundary (whose pointer is exactly one
#      char wider) to absorb the odd remainder — floor division always leaves
#      +1 for an odd difference, and each probe re-derives every number from
#      its own bytes, so the equality is the door's own arithmetic, not an
#      assumed fixture size (clocks shift by bytes between attempts; this is
#      why the loop re-runs the graph rather than editing an assumption, and a
#      correction that diverges from the seed asserts rather than being
#      chased). The 30 KB sibling is pointed as the only shrinkable non-result
#      candidate; the result stays inline because it is pointed LAST, and an
#      implementation that pointed the two-copy result first would leave the
#      sibling inline and redden the pointed-set assertion.
#      est-etxzb: the correction loop assumes the answer's NON-blob bytes are
#      the same on the next attempt as on the last one. Measured on a 12-way
#      oversubscribed rig, the committed load-history digits break that
#      assumption between attempts of the identical graph: the clocks ledger
#      stamps are ISO-seconds, so a child that straddles a second boundary
#      turns `observed_s: 0` into `1.0`, the est-sy342.20 fold flips from the
#      shared clocks_template to per-node clocks, and the node entry's `ms`
#      crosses width — +37 bytes measured between two consecutive attempts,
#      and exactly that shape reddened CI at 85efde5b (delta=39). The loop's
#      algebra is per-attempt exact (the red's own numbers: prediction ==
#      measurement), so it is the CROSS-attempt stability that is canonical-
#      ized, not worked around: once a d4 run is terminal, its spawn-ledger is
#      emptied and its committed attempt ms pinned BEFORE any byte is
#      measured. Load history is not what this leg is about — the budget fold
#      is — and the teeth stay: the pointer and receipt costs are still
#      measured from the live answer bytes, so the +1 double-charge the
#      equality was born to catch still reddens it.
def _d4_quiet(r_):
    """est-etxzb: strip the run's committed load-history after it is terminal
    and dead, so every later read of it is byte-stable regardless of how
    loaded the runner was while the children ran."""
    run_ = door.run_dir(r_)
    (run_ / "spawn-ledger.jsonl").write_text("")
    for p in (run_ / "nodes").glob("*.json"):
        try:
            rec = json.loads(p.read_text())
        except (ValueError, OSError):
            continue
        if isinstance(rec, dict) and isinstance(rec.get("ms"), int):
            rec["ms"] = 1000
            p.write_text(json.dumps(rec))


def _d4_run(n_s, n_r):
    g = {"name": "f76-d4", "result": "res", "nodes": [
        {"id": "sib", "type": "agent", "goal": f"F76-ADJS:{n_s}"},
        {"id": "res", "type": "agent", "goal": f"F76-ADJR:{n_r}", "after": ["sib"]},
    ]}
    r_ = door.act_run({"graph": g, "name": "f76-d4"})["run_id"]
    wait_status(lambda s: s.get("status") == "done" and not s.get("runner_live"),
                r_, deadline_s=60)
    _d4_quiet(r_)
    _, u_ = unpointed(r_)
    d_, db_ = settle(r_)
    return r_, d_, db_, u_

_d4_n_s = 30_000                            # committed bytes: 30,028 (5-digit pointer width)
_d4_n_r = (80_000 - 1_600 - 100 - 76) // 2 - 28   # ~39.1 KB seed; corrected from measured bytes
_d4_delta = None
for _d4_try in range(6):
    rid_d4, res_d4, res_d4_bytes, u_d4 = _d4_run(_d4_n_s, _d4_n_r)
    _d4_ptr = door_ser(res_d4["nodes"]["sib"]["output"])          # the door's own pointer bytes
    _d4_rc = door_ser({"output_budget": {"limit": 80_000,          # the receipt's join cost, post-fix accounting
                                         "payload_bytes": len(u_d4), "pointed": 1}})
    _d4_delta = 80_000 - (len(u_d4) - len(door_bytes(_blob(_d4_n_s))) + _d4_ptr + _d4_rc)
    if _d4_delta == 0:
        break
    if _d4_delta % 2:
        # odd miss: flip the sibling across the pointer's digit boundary.
        _d4_n_s = 99_972 if _d4_n_s == 30_000 else 30_000         # committed bytes: 100,000 (6-digit pointer width)
    _d4_n_r += _d4_delta // 2
    assert 38_000 < _d4_n_r < 42_000, f"d4 correction diverged: delta={_d4_delta} next={_d4_n_r}"
check("(d4) exact fit at the shipped default, receipt included, stops at one pointer with the declared result inline in the node entry and the echo",
      _d4_delta == 0 and len(res_d4_bytes) == 80_000 and len(u_d4) > 80_000
      and res_d4.get("output_budget") == {"limit": 80_000, "payload_bytes": len(u_d4), "pointed": 1}
      and _pointed_only(res_d4) == ["sib"]
      and res_d4["nodes"]["res"].get("output") == _blob(_d4_n_r)
      and res_d4.get("result", {}).get("output") == _blob(_d4_n_r)
      and res_d4.get("result", {}).get("node") == "res",
      f"delta={_d4_delta} default={len(res_d4_bytes)} unpointed={len(u_d4)} "
      f"pointed={_pointed_only(res_d4)} ob={res_d4.get('output_budget')}")

# (e) ordering: three distinct-size outputs where pointing the largest alone
#     fits — and the largest is NOT the first node in graph order, so an
#     implementation that walks the nodes list (or sorts by name where that
#     differs from size) reddens here.
g_e = {"name": "f76-e", "nodes": [
    {"id": "n30", "type": "agent", "goal": "F76-M30"},
    {"id": "n60", "type": "agent", "goal": "F76-B60", "after": ["n30"]},
    {"id": "n05", "type": "agent", "goal": "F76-S5", "after": ["n60"]},
    {"id": "ver", "type": "agent", "goal": "F76-VERD", "after": ["n05"]},
]}
rid_e = door.act_run({"graph": g_e, "name": "f76-e"})["run_id"]
res_e, res_e_bytes = settle(rid_e)
full_e = door.act_status({"run_id": rid_e, "detail": "full"})
check("(e) setup: unpointed answer over budget, default answer fits, and the largest output is NOT first in graph order",
      len(unpointed(rid_e)[1]) > 80_000 and len(res_e_bytes) <= 80_000
      and g_e["nodes"][0]["id"] == "n30"
      and door_ser(big60) > door_ser(med30) > door_ser(sm5) > door_ser(small_verdict),
      f"default={len(res_e_bytes)}")
check("(e) exactly the largest output is pointed; the smaller two stay inline",
      _pointed_only(res_e) == ["n60"]
      and res_e["nodes"]["n30"].get("output") == med30
      and res_e["nodes"]["n05"].get("output") == sm5
      and res_e["nodes"]["ver"].get("output") == small_verdict,
      f"pointed={_pointed_only(res_e)} receipt={res_e.get('output_budget')}")

# (f) the knob: a tiny budget points every shrinkable output and leaves the
#     rest inline with the receipt present (overflow is permitted only after
#     every shrink has been pointed); an invalid value behaves as the shipped
#     default (fail-closed), on the SAME terminal run.
def_e_default = res_e["output_budget"]["pointed"]
os.environ["WORKFLOW_STATUS_BUDGET"] = "1000"
res_e_small, _ = settle(rid_e)
os.environ["WORKFLOW_STATUS_BUDGET"] = "not-a-number"
res_e_bad, _ = settle(rid_e)
os.environ["WORKFLOW_STATUS_BUDGET"] = "-5"
res_e_neg, _ = settle(rid_e)
del os.environ["WORKFLOW_STATUS_BUDGET"]
res_e_unset, _ = settle(rid_e)
check("(f) tiny budget: EVERY output larger than its own pointer is pointed, the smaller verdict stays inline, the receipt is present",
      sorted(_pointed_only(res_e_small)) == ["n05", "n30", "n60"]
      and res_e_small["nodes"]["ver"].get("output") == small_verdict
      and res_e_small["output_budget"] == {"limit": 1000,
                                           "payload_bytes": res_e["output_budget"]["payload_bytes"],
                                           "pointed": 3},
      f"small={res_e_small.get('output_budget')} pointed={_pointed_only(res_e_small)}")
check("(f) an invalid budget value behaves as the shipped default",
      res_e_bad["output_budget"] == res_e_unset["output_budget"] == res_e_neg["output_budget"]
      and res_e_bad["output_budget"]["limit"] == 80_000
      and res_e_bad["output_budget"]["pointed"] == def_e_default,
      f"bad={res_e_bad.get('output_budget')} unset={res_e_unset.get('output_budget')}")

# (f2) the receipt's own bytes are RESERVED in the fit arithmetic: an answer
#      that would bust the budget once the receipt rides ships with one more
#      output pointed. res_e points exactly n60 at the default budget, so the
#      pointed-1 answer without its receipt is s_p1 bytes; a budget between
#      s_p1 and s_p1+receipt must point the next candidate instead of shipping
#      the receipt over the line.
_rc_cost = door_ser({"output_budget": res_e["output_budget"]}) + 1   # the pair plus its comma
_s_p1 = len(res_e_bytes) - _rc_cost
os.environ["WORKFLOW_STATUS_BUDGET"] = str(_s_p1 + _rc_cost // 2)
res_fit, res_fit_bytes = settle(rid_e)
del os.environ["WORKFLOW_STATUS_BUDGET"]
check("(f2) a budget between a pointed answer and that answer plus its receipt points one more output so the returned answer fits",
      res_fit["output_budget"]["pointed"] == 2 and len(res_fit_bytes) <= _s_p1 + _rc_cost // 2,
      f"pointed={res_fit.get('output_budget')} ser={len(res_fit_bytes)} bound={_s_p1 + _rc_cost // 2}")

# (g) a small terminal answer is byte-for-byte what origin/main's act_status
#     returns for the same run — the wire position of the clocks fold included
#     — and carries no output_budget.
g_g = {"name": "f76-g", "nodes": [
    {"id": "a", "type": "agent", "goal": "WAIT-PAYLOAD-PRODUCER"},
    {"id": "ver", "type": "agent", "goal": "F76-VERD", "after": ["a"]},
]}
rid_g = door.act_run({"graph": g_g, "name": "f76-g"})["run_id"]
res_g, res_g_bytes = settle(rid_g)
check("(g) small terminal run has no output_budget and outputs stay inline",
      "output_budget" not in res_g
      and res_g["nodes"]["a"].get("output") == scout_output
      and res_g["nodes"]["ver"].get("output") == small_verdict,
      json.dumps({"ob": res_g.get("output_budget"), "keys": sorted(res_g)})[:220])
_kl = list(res_g)
check("(g) the clocks fold rides at origin/main's wire position (after graph_revision, before accounting/wake/next)",
      "clocks_template" in _kl and _kl.index("clocks_template") > _kl.index("graph_revision")
      and all(_kl.index("clocks_template") < _kl.index(k)
              for k in ("accounting", "wake", "next") if k in _kl),
      json.dumps(_kl)[:220])
_dm = base_door()
if _dm is None:
    print("NOTE (g) wire-byte compare vs origin/main skipped: origin/main unresolvable in this checkout")
else:
    _main_ans = door_bytes(_dm.act_status({"run_id": rid_g}))
    check("(g) small terminal answer is origin/main's act_status answer for the same run,"
          " byte-for-byte apart from the additive liveness stamp (w2-23)",
          _main_ans == quiet_bytes(res_g),
          f"len(main)={len(_main_ans)} len(head)={len(res_g_bytes)}")

# (h) boundary: an answer at or under the budget is returned untouched and
#     knob-invariant; at EXACTLY the budget it carries no receipt.
_g_s, _g_base = unpointed(rid_g)
os.environ["WORKFLOW_STATUS_BUDGET"] = str(len(_g_base))
edge_g, edge_g_bytes = settle(rid_g)
del os.environ["WORKFLOW_STATUS_BUDGET"]
check("(h) an under-budget answer is knob-invariant on the wire, and at exactly the budget it ships untouched with no receipt",
      quiet_bytes(edge_g) == quiet_bytes(_g_s) == quiet_bytes(res_g)
      and "output_budget" not in edge_g,
      f"edge={len(edge_g_bytes)} base={len(_g_base)} receipt={edge_g.get('output_budget')}")

# (i) an over-budget answer with NOTHING pointable (every pointer bigger than
#     its inline output) is returned exactly as origin/main returns it: no
#     receipt, no re-shaping.
g_np = {"name": "f76-np", "nodes": [
    {"id": "pa", "type": "agent", "goal": "F76-VERD"},
    {"id": "pb", "type": "agent", "goal": "F76-VERD", "after": ["pa"]},
]}
rid_np = door.act_run({"graph": g_np, "name": "f76-np"})["run_id"]
np_base, np_base_bytes = unpointed(rid_np)
os.environ["WORKFLOW_STATUS_BUDGET"] = str(len(np_base_bytes) - 5)
np_small, np_small_bytes = settle(rid_np)
del os.environ["WORKFLOW_STATUS_BUDGET"]
check("(i) over budget with nothing to point: no receipt, answer exactly as it ships today",
      "output_budget" not in np_small and quiet_bytes(np_small) == quiet_bytes(np_base),
      json.dumps(np_small.get("output_budget"))[:120])

# (j) item 2: a committed output that is a dict CONTAINING a key named
#     `output_ptr` is agent data, not a pointer — it is pointed like any other
#     oversized output (a reserved-looking key must not shield 120 KB inline).
g_j = {"name": "f76-j", "nodes": [
    {"id": "h", "type": "agent", "goal": "F76-OPTR"},
    {"id": "v2", "type": "agent", "goal": "F76-VERD", "after": ["h"]},
]}
rid_j = door.act_run({"graph": g_j, "name": "f76-j"})["run_id"]
def_j, def_j_bytes = settle(rid_j)
full_j = door.act_status({"run_id": rid_j, "detail": "full"})
check("(j) a large committed output containing an output_ptr KEY is pointed like any other",
      isinstance(def_j["nodes"]["h"].get("output"), dict)
      and def_j["nodes"]["h"]["output"].get("output_ptr") == 'nodes (detail="full")'
      and def_j["nodes"]["h"]["output"].get("output_bytes") == json.dumps(optr_output, ensure_ascii=False).__len__()
      and def_j["nodes"]["h"]["output"].get("output_keys") == sorted(optr_output)
      and def_j.get("output_budget", {}).get("pointed") == 1
      and len(def_j_bytes) <= 80_000,
      json.dumps({"out": def_j["nodes"]["h"].get("output"), "ob": def_j.get("output_budget")})[:260])
check("(j) detail=full still ships that output's bytes inline",
      full_j["nodes"]["h"].get("output") == optr_output,
      json.dumps(full_j["nodes"]["h"].get("output"))[:120])

# (k) item 3: the published grammar must describe the shape the code sends —
#     the echo's `output` is exactly the node entry's `output` (the pointer
#     dict when the result node is pointed), never flattened sibling fields.
_gram = (ROOT / "references" / "grammar.md").read_text()
check("(k) references/grammar.md pins the pointed-result echo to the node entry's own output value (no flattened shape)",
      "the echo's `output` is always exactly the node entry's `output`" in _gram
      and "in place of `output`" not in _gram,
      _gram[_gram.find("(`output` is null"):][:200] if "(`output` is null" in _gram else "anchor phrase missing")

print("ALL PASS" if not fails else "FAILURES PRESENT"); sys.exit(0 if not fails else 1)
