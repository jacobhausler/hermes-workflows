#!/usr/bin/env python3
"""est-5eutp: a timer gate longer than the default 3600 s timeout_s always
failed, and validate accepted it.

Field: wait {"wait_s": 20400} validated clean and parked, then died at 3600 s
with "wait: timed out after 3600s (timer, attempt 0)" because the default
deadline was GATE_WAIT_DEFAULTS["timeout_s"] (3600). A plain timer waits as
long as it says; an explicit timeout_s at or below wait_s is refused at the
door with both numbers named; until_argv gates keep the 3600 s default; an
older run's parked timer keeps its persisted deadline on resume.

Run: python3 tests/test_timer_wait_deadline_5eutp.py
"""
import copy
import importlib.util
import json
import os
import shutil
import sys
import tempfile
import time
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))

SCRATCH = Path(tempfile.mkdtemp(prefix="est-5eutp-"))
HOME = SCRATCH / "home"
RUNS = SCRATCH / "runs"
HOME.mkdir()
RUNS.mkdir()
for _k in ("HERMES_WF_RUN_DIR", "HERMES_WF_RUN_ID", "WF_RUN_ID", "WF_RUN_DEPTH",
           "HERMES_SESSION_ID", "HERMES_UI_SESSION_ID", "HERMES_QUIET_TURN_REPORT_FILE",
           "HERMES_WRITE_SAFE_ROOT", "HERMES_WRITE_SAFE_ROOT_EXTRA"):
    os.environ.pop(_k, None)
os.environ.update(HOME=str(HOME), HERMES_HOME=str(HOME), WF_RUNS_ROOT=str(RUNS),
                  TMPDIR=str(SCRATCH), WF_ARGV_STABLE_ROOTS=str(SCRATCH),
                  WORKFLOW_CHILD_MANAGED="0", WORKFLOW_SPAWN_SPACING_S="0")

import wf_caller_scrub  # noqa: E402
wf_caller_scrub.scrub_caller_identity()
import wfcommon as W  # noqa: E402
import wf  # noqa: E402
WC = wf.wfcommon   # wf spec-loads its own private wfcommon copy by path

fails = 0


def check(cond, label, detail=None):
    global fails
    print(("PASS " if cond else "FAIL ") + label + (f" :: {detail}" if detail is not None and not cond else ""))
    if not cond:
        fails += 1


def load_door():
    spec = importlib.util.spec_from_file_location("est5eutp_door", ROOT / "__init__.py")
    door = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(door)
    import wf_test_isolation as _iso
    _iso.install(door)
    door._spawn_runner = lambda r: None
    return door


def timer_graph(wait, name):
    return {"name": name, "nodes": [
        {"id": "seed", "type": "echo", "output": {"ok": True}},
        {"id": "g", "type": "gate", "after": ["seed"], "wait": wait},
    ]}


def mkrun(name, nodes):
    run = RUNS / name
    (run / "nodes").mkdir(parents=True, exist_ok=True)
    (run / "gates").mkdir(parents=True, exist_ok=True)
    graph = {"name": name, "nodes": nodes}
    (run / "graph.json").write_text(json.dumps(graph))
    (run / "run.json").write_text(json.dumps({
        "name": name, "hermes_bin": str(ROOT / "tests" / "fake"),
        "concurrency": 2, "node_timeout": 30,
        "started": "2099-01-01T00:00:00+00:00"}))
    return run, graph


def events(run):
    p = run / "events.jsonl"
    if not p.exists():
        return []
    return [json.loads(x) for x in p.read_text().splitlines() if x.strip()]


class FakeTime:
    def __init__(self, t0):
        self.now = float(t0)

    def time(self):
        return self.now

    def sleep(self, s):
        self.now += max(0.0, float(s))

    def monotonic(self):
        return self.now


def wait_row(wait):
    return next((e for e in W.wait_spec_ok(wait) if e["field"] == "timeout_s"), None)


try:
    # 1. wait_spec_ok: explicit timeout_s at or below wait_s names both numbers
    check(W.wait_spec_ok({"wait_s": 7200}) == [],
          "a long timer with no timeout_s validates clean")
    row = wait_row({"wait_s": 7200, "timeout_s": 3600})
    check(row is not None and "3600" in row["msg"] and "7200" in row["msg"]
          and row["msg"].index("timeout_s") < row["msg"].index("wait_s"),
          "explicit timeout_s below wait_s is refused naming both numbers", row)
    row = wait_row({"wait_s": 3600, "timeout_s": 3600})
    check(row is not None and "timeout_s (3600)" in row["msg"] and "wait_s (3600)" in row["msg"],
          "explicit timeout_s equal to wait_s is refused naming both numbers", row)
    check(W.wait_spec_ok({"wait_s": 3600, "timeout_s": 3601}) == [],
          "explicit timeout_s above wait_s validates clean")
    argv = [sys.executable, "-c", "pass"]
    check(W.wait_spec_ok({"until_argv": argv, "timeout_s": 1}) == [],
          "an until_argv check with no wait_s keeps its own timeout_s")
    row = wait_row({"wait_s": 3600.0002, "timeout_s": 3600.0001})
    check(row is not None
          and "timeout_s (3600.0001)" in row["msg"]
          and "wait_s (3600.0002)" in row["msg"],
          "the pair refusal reports both actual fractional values, not rounded :g", row)
    try:
        huge_errs = W.wait_spec_ok({"wait_s": 10**400, "timeout_s": 1})
        check(any(e["field"] == "wait_s" for e in huge_errs),
              "a huge wait_s keeps the structured range refusal, no OverflowError", huge_errs)
    except Exception as exc:
        check(False, "a huge wait_s keeps the structured range refusal, no OverflowError", repr(exc))

    # 2. validate, run and amend all refuse the bad pair at the door
    bad = timer_graph({"wait_s": 7200, "timeout_s": 3600}, "bad-timer")
    errs = W.validate_graph_errors(copy.deepcopy(bad), admission=True)
    er = next((e for e in errs if e.get("field") == "wait.timeout_s"), None)
    check(er is not None and "3600" in er["msg"] and "7200" in er["msg"],
          "validate_graph_errors (admission) refuses wait.timeout_s naming both numbers", errs)
    check(W.validate_graph_errors(copy.deepcopy(bad)) == [],
          "persisted-graph re-validation (admission=False) does not strand an admitted pair",
          W.validate_graph_errors(copy.deepcopy(bad)))
    door = load_door()
    vout = door.act_validate({"graph": copy.deepcopy(bad)})
    verr = next((e for e in vout.get("errors", []) if e.get("field") == "wait.timeout_s"), None)
    check(vout.get("ok") is False and verr is not None
          and "3600" in verr["msg"] and "7200" in verr["msg"],
          "door validate refuses the pair", vout)
    rout = door.act_run({"graph": copy.deepcopy(bad)})
    rerr = next((e for e in rout.get("errors", []) if e.get("field") == "wait.timeout_s"), None)
    check(rout.get("error_class") == "graph_invalid" and rerr is not None
          and "3600" in rerr["msg"] and "7200" in rerr["msg"],
          "door run refuses the pair", rout)
    good_run = door.act_run({"graph": timer_graph({"wait_s": 10}, "good-timer")})
    rid = good_run.get("run_id")
    check(bool(rid), "a valid timer run arms for the amend leg", good_run)
    if rid:
        before = (RUNS / rid / "graph.json").read_text()
        aout = door.act_amend({"run_id": rid, "graph": copy.deepcopy(bad)})
        aerr = next((e for e in aout.get("errors", []) if e.get("field") == "wait.timeout_s"), None)
        check(aout.get("error_class") == "graph_invalid" and aerr is not None
              and "3600" in aerr["msg"] and "7200" in aerr["msg"],
              "door amend refuses the pair", aout)
        check((RUNS / rid / "graph.json").read_text() == before,
              "refused amend leaves graph.json untouched")
        huge = timer_graph({"wait_s": 10**400, "timeout_s": 1}, "huge-timer")
        for verb, fn, payload in (
                ("validate", door.act_validate, {"graph": copy.deepcopy(huge)}),
                ("run", door.act_run, {"graph": copy.deepcopy(huge)}),
                ("amend", door.act_amend, {"run_id": rid, "graph": copy.deepcopy(huge)})):
            try:
                hout = fn(payload)
                herr = next((e for e in hout.get("errors", []) if e.get("field") == "wait.wait_s"), None)
                crash = None
            except Exception as exc:
                hout, herr, crash = {}, None, repr(exc)
            structured = crash is None and (
                (verb == "validate" and hout.get("ok") is False)
                or (verb != "validate" and hout.get("error_class") == "graph_invalid"))
            check(structured and herr is not None,
                  f"door {verb} returns the structured wait.wait_s range refusal for a huge wait_s",
                  crash or hout)
        check((RUNS / rid / "graph.json").read_text() == before,
              "refused huge-wait amend leaves graph.json untouched")

    # 3. one shared default-deadline helper keeps until_argv at 3600s
    helper = getattr(WC, "gate_wait_timeout_s", None)
    check(callable(helper), "wfcommon exposes the one deadline helper")
    if callable(helper):
        check(helper({"until_argv": argv}) == 3600.0,
              "until_argv keeps the 3600 s default", helper({"until_argv": argv}))
        check(helper({"until_argv": argv, "wait_s": 7200}) == 3600.0,
              "an until_argv gate keeps the 3600 s default even with wait_s",
              helper({"until_argv": argv, "wait_s": 7200}))
        check(helper({"wait_s": 7200}) >= 7200,
              "a long timer default deadline is never earlier than wait_s",
              helper({"wait_s": 7200}))
        check(helper({"wait_s": 30}) == 3600.0,
              "a short timer keeps the 3600 s base default",
              helper({"wait_s": 30}))
        check(helper({"wait_s": 7200, "timeout_s": 8000}) == 8000.0,
              "explicit timeout_s is used verbatim", helper({"wait_s": 7200, "timeout_s": 8000}))

    # 4. park_gate: a timer of 3601 s releases at wait_s (fake clock, no real hour)
    gate = {"id": "g", "type": "gate", "wait": {"wait_s": 3601}}
    run, _g = mkrun("park-long-timer", [gate])
    fake = FakeTime(1000000.0)
    with patch.object(wf, "time", fake):
        outcome = wf.park_gate(run, gate, {"g": gate}, lambda: None)
    ev = events(run)
    check(outcome == "released", "a 3601 s timer finishes released, not failed", outcome)
    check(not any(e.get("event") == "gate.wait_timeout" for e in ev),
          "no gate.wait_timeout row for the long timer", [e.get("event") for e in ev])
    check(any(e.get("event") == "gate.released" and e.get("by") == "timer" for e in ev),
          "the long timer released by timer")
    parks = [e for e in ev if e.get("event") == "gate.parked"]
    check(len(parks) == 1 and parks[0].get("timeout_s", 0) >= 3601,
          "gate.parked names a deadline no earlier than wait_s", parks)
    mir = json.loads((run / "gates" / "g.parked.json").read_text())
    check(mir.get("state") == "released" and float(mir["deadline"]) - float(mir["started"]) >= 3601,
          "parked mirror deadline is never earlier than wait_s", mir)

    # 5. the concurrent timer park (wf.main) uses the same default: shorten the
    # default to 1 s, give the run a 2 s timer; base fails at 1 s, head releases at 2 s.
    orig_timeout = WC.GATE_WAIT_DEFAULTS["timeout_s"]
    WC.GATE_WAIT_DEFAULTS["timeout_s"] = 1
    try:
        armed_name = "armed-long-timer"
        arun, _ag = mkrun(armed_name, [{"id": "g", "type": "gate", "wait": {"wait_s": 2}}])
        if wf._LOCK_FD is not None:
            os.close(wf._LOCK_FD)
            setattr(wf, "_LOCK_FD", None)
        wf._EXIT_WRITTEN[0] = False
        t0 = time.time()
        wf.main(armed_name)
        dt = time.time() - t0
        if wf._LOCK_FD is not None:
            os.close(wf._LOCK_FD)
            setattr(wf, "_LOCK_FD", None)
        aev = events(arun)
        check(any(e.get("event") == "gate.released" and e.get("by") == "timer" for e in aev)
              and not any(e.get("event") == "gate.wait_timeout" for e in aev),
              "concurrent timer park releases at wait_s under the default deadline",
              [e.get("event") for e in aev])
        check(dt >= 1.8, "the concurrent timer actually waited to its wait_s", f"{dt:.2f}s")
        st = W.run_state(arun)
        check(st.get("status") == "done" and st["nodes"]["g"]["status"] == "done",
              "concurrent timer gate commits done", st.get("nodes"))
    finally:
        WC.GATE_WAIT_DEFAULTS["timeout_s"] = orig_timeout

    # 6. an older run's parked timer resumes with its persisted deadline unchanged
    old_gate = {"id": "g", "type": "gate", "wait": {"wait_s": 7200}}
    orun, _og = mkrun("old-parked-timer", [old_gate])
    started = 2000000.0
    persisted_deadline = started + 3600.0
    face = {"_def": W.efp({"g": old_gate}, old_gate),
            "fp_rule_version": W.FP_RULE_VERSION, "kind": "timer", "attempt": 0,
            "started": started, "deadline": persisted_deadline,
            "next_at": started + 7200.0, "owner_routing": {}}
    (orun / "gates" / "g.parked.json").write_text(json.dumps(face))
    ofake = FakeTime(started + 3597.0)
    with patch.object(wf, "time", ofake):
        oout = wf.park_gate(orun, old_gate, {"g": old_gate}, lambda: None)
    oev = events(orun)
    check(oout == "failed", "an older parked timer keeps its persisted wall", oout)
    check(not any(e.get("event") == "gate.parked" for e in oev),
          "resuming an older park does not re-log gate.parked", [e.get("event") for e in oev])
    omir = json.loads((orun / "gates" / "g.parked.json").read_text())
    check(float(omir.get("deadline", -1)) == persisted_deadline,
          "resumed park keeps the persisted deadline byte-for-byte", omir)

    # 7. a main-written run whose admitted graph carries an explicit timeout_s at
    # or below wait_s resumes through the full runner: the persisted gate and its
    # mirror are untouched, the independent sibling completes, and the timer ends
    # at its ORIGINAL persisted 3600 s deadline (admission=False on boot).
    legacy_gate = {"id": "clock_gate", "type": "gate",
                   "wait": {"wait_s": 20400, "timeout_s": 3600}}
    legacy_nodes = [
        {"id": "sibling", "type": "echo", "output": {"sibling": True}},
        legacy_gate,
        {"id": "descendant", "type": "echo", "after": ["clock_gate"],
         "output": {"descendant": True}},
    ]
    lrun, _lg = mkrun("legacy-explicit-timeout", legacy_nodes)
    lstart = 1480000000.0
    ldeadline = lstart + 3600.0
    lface = {"_def": W.efp({"clock_gate": legacy_gate}, legacy_gate),
             "fp_rule_version": W.FP_RULE_VERSION, "kind": "timer", "attempt": 0,
             "started": lstart, "deadline": ldeadline, "next_at": None,
             "owner_routing": {"owner": None, "dispatched_by": None, "conflicts": []}}
    (lrun / "gates" / "clock_gate.parked.json").write_text(json.dumps(lface))

    class ResumeClock(FakeTime):
        def __init__(self, t0, jumps):
            super().__init__(t0)
            self._jumps = iter(jumps)

        def __getattr__(self, key):
            return getattr(time, key)

        def monotonic(self):
            return time.monotonic()

        def sleep(self, s):
            if sys._getframe(1).f_code.co_name in ("park_gate", "_await_any"):
                step = next(self._jumps, None)
                self.now = step if step is not None else self.now + max(float(s), 0.02)
            else:
                time.sleep(s)

    lclock = ResumeClock(lstart + 3598.0, [lstart + 3599.75, ldeadline, lstart + 20400])
    if wf._LOCK_FD is not None:
        os.close(wf._LOCK_FD)
        setattr(wf, "_LOCK_FD", None)
    wf._EXIT_WRITTEN[0] = False
    with patch.object(wf, "time", lclock):
        lout = wf.main(lrun.name)
    if wf._LOCK_FD is not None:
        os.close(wf._LOCK_FD)
        setattr(wf, "_LOCK_FD", None)
    lev = events(lrun)
    _lgp = lrun / "nodes" / "clock_gate.json"
    lgrec = json.loads(_lgp.read_text()) if _lgp.exists() else {}
    lmir = json.loads((lrun / "gates" / "clock_gate.parked.json").read_text())
    lst = W.run_state(lrun)
    check("graph invalid" not in str(lout) and lout == "blocked by failed clock_gate",
          "a legacy explicit-timeout graph boots and blocks on its failed timer", lout)
    check(lst["nodes"]["sibling"]["status"] == "done",
          "the independent sibling completes on resume", lst.get("nodes"))
    check(lst["nodes"]["clock_gate"]["status"] == "failed"
          and "timed out after 3600s" in str(lgrec.get("error", "")),
          "the legacy timer ends at its original persisted 3600 s timeout", lgrec)
    check(lmir.get("state") == "timeout"
          and float(lmir.get("deadline", -1)) == ldeadline
          and float(lmir.get("started", -1)) == lstart,
          "the resumed mirror keeps its original start/deadline wall", lmir)
    check(not any(e.get("event") == "gate.parked" for e in lev),
          "resuming the legacy park does not re-log gate.parked",
          [e.get("event") for e in lev])
    check(any(e.get("event") == "gate.wait_timeout" and e.get("node") == "clock_gate"
              for e in lev),
          "the legacy timer records gate.wait_timeout at 3600 s",
          [e.get("event") for e in lev])
    check(lst["nodes"]["descendant"]["status"] == "pending",
          "the descendant of the failed timer stays pending", lst.get("nodes"))
finally:
    shutil.rmtree(SCRATCH, ignore_errors=True)

print(f"FAILS {fails}")
sys.exit(1 if fails else 0)
