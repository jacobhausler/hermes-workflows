#!/usr/bin/env python3
"""est-orcj9.214: a machine gate's polling cadence must not double as a hidden
per-attempt kill budget. wait.check_timeout_s separates the until_argv probe's
execution budget from every_s; the ACTUAL cap surfaces on every face; a
cadence-capped budget under the subprocess floor earns an advisory lint row.
Witnesses are red at base: there the probe always ran under min(every_s, 300),
a slow probe under a fast cadence died mid-run (last_exit -9) every tick, and
the failure text named no budget at all."""
import json
import os
from pathlib import Path
import sys
import tempfile
import time

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import wf  # noqa: E402
import wfcommon as W  # noqa: E402


def check(cond, label, detail=None):
    assert cond, f"FAIL {label}" + (f" :: {detail}" if detail is not None else "")


def wait_rows(w):
    return [r["field"] for r in W.wait_spec_ok(w)]


def validator_case():
    argv = [sys.executable, "-c", "pass"]
    check("check_timeout_s" in W.WAIT_KEYS, "check_timeout_s is an admitted wait key")
    check(wait_rows({"until_argv": argv, "check_timeout_s": 5}) == [],
          "int budget with until_argv validates clean", wait_rows({"until_argv": argv, "check_timeout_s": 5}))
    check(wait_rows({"until_argv": argv, "check_timeout_s": 0.5}) == [],
          "float budget validates clean")
    for bad in (0, -3, 86401, True, "x"):
        rows = W.wait_spec_ok({"until_argv": argv, "check_timeout_s": bad})
        check(any(r["field"] == "check_timeout_s" for r in rows),
              f"non-positive/oversized/bool/str budget {bad!r} is refused at its field", rows)
    rows = W.wait_spec_ok({"wait_s": 10, "check_timeout_s": 5})
    check(any(r["field"] == "check_timeout_s" for r in rows) and "no until_argv" in
          next(r["msg"] for r in rows if r["field"] == "check_timeout_s"),
          "a budget without a probe names the timer-only defect", rows)
    rows = W.wait_spec_ok({"until_argv": argv, "check_timeout": 5})
    check(any(r["field"] == "check_timeout" and "unknown key" in r["msg"] for r in rows),
          "the singular legacy-shaped key still lands as unknown (renamed, not aliased)", rows)
    check("check_budget_s" in W.GATE_OUT_CHECK,
          "the surfaced cap is a member of the closed check-gate output set")
    print("PASS validator admits check_timeout_s, refuses misuse, closed set carries the cap")


def advisory_case():
    def rows(nodes):
        return [r for r in W.validate_graph_warnings(nodes) if r["field"] == "wait.every_s"]
    probe = [sys.executable, "-c", "pass"]
    fast = {"id": "w", "type": "gate", "wait": {"until_argv": probe, "every_s": 10}}
    rs = rows([fast])
    check(len(rs) == 1 and rs[0]["node"] == "w" and "check_timeout_s" in rs[0]["msg"]
          and "10s" in rs[0]["msg"], "cadence-capped budget under the floor earns one advisory row", rs)
    decoupled = {"id": "w", "type": "gate",
                 "wait": {"until_argv": probe, "every_s": 10, "check_timeout_s": 120}}
    check(rows([decoupled]) == [], "an explicit budget quiets the advisory")
    informed = {"id": "w", "type": "gate",
                "wait": {"until_argv": probe, "every_s": 10, "check_timeout_s": 10}}
    check(rows([informed]) == [], "an explicit below-floor budget is an informed choice: quiet")
    slow = {"id": "w", "type": "gate", "wait": {"until_argv": probe, "every_s": 60}}
    check(rows([slow]) == [], "cadence at or above the floor stays quiet")
    defaulted = {"id": "w", "type": "gate", "wait": {"until_argv": probe}}
    check(rows([defaulted]) == [], "default cadence (60s) stays quiet")
    timer = {"id": "w", "type": "gate", "wait": {"wait_s": 5}}
    check(rows([timer]) == [], "a timer gate runs no probe and stays quiet")
    print("PASS advisory fires only for the cadence-capped-under-floor shape")


def park_case(root, name, wait):
    run = root / name
    (run / "gates").mkdir(parents=True)
    (run / "nodes").mkdir()
    (run / "run.json").write_text(json.dumps({"name": name}))
    gate = {"id": "g", "type": "gate", "wait": wait}
    (run / "graph.json").write_text(json.dumps({"name": name, "nodes": [gate]}))
    return run, wf.park_gate(run, gate, {"g": gate}, lambda: None)


def committed_answer(run):
    """The gate's committed answer, read the way wfcommon.gate_answer_valid reads it.

    w2-33 split, not lock: the machine default owns `gates/<id>.machine.json` (never
    the door's `gates/<id>.json`, so an operator release landing between the park's
    pre-empt read and its write can never be replaced by the default); the operator
    slot stays authoritative and pre-split runs carry their auto-release there. Both
    faces are the same record shape, so the case reads the slot that exists instead
    of pinning one of the two.
    """
    for p in (run / "gates" / "g.json", run / "gates" / "g.machine.json"):
        if p.exists():
            return json.loads(p.read_text())
    raise FileNotFoundError(run / "gates" / "g.machine.json")


def engine_case(root):
    # A 0.6s probe under a 0.2s cadence releases ONLY because the budget is
    # decoupled: at base every attempt was SIGKILLed at the cadence wall and
    # the park burned the whole 30s timeout_s as `failed`.
    t0 = time.time()
    run, outcome = park_case(root, "decoupled", {
        "until_argv": [sys.executable, "-c", "import time; time.sleep(0.6)"],
        "every_s": 0.2, "check_timeout_s": 5, "timeout_s": 30})
    check(outcome == "released", "sleep(0.6) probe releases under a 0.2s cadence + 5s budget", outcome)
    check(time.time() - t0 < 10, "the release lands inside a tenth of the park budget (no base-style 30s burn)")
    answ = committed_answer(run)
    check(answ["answer"] == "check" and answ["last_exit"] == 0 and answ["attempt"] == 1,
          "released answer is a genuine first attempt", answ)
    check(answ["check_budget_s"] == 5.0, "the committed record names the actual per-attempt cap", answ)
    mir = json.loads((run / "gates" / "g.parked.json").read_text())
    check(mir["state"] == "released" and mir["check_budget_s"] == 5.0,
          "the park mirror surfaces the cap too", mir)
    print("PASS decoupled budget releases where cadence used to kill every attempt")

    # An explicit budget that is itself too small still kills — and the failure
    # text names the source so the operator reads the fix, not a mystery -9.
    for name, extra, needle in (("explicit-kill", {"check_timeout_s": 0.4}, "wait.check_timeout_s"),
                                ("cadence-kill", {}, "cadence cap min(every_s,300)")):
        wait = {"until_argv": [sys.executable, "-c", "import time; time.sleep(20)"],
                "every_s": 0.2, "timeout_s": 1.5, **extra}
        t0 = time.time()
        run2, outcome2 = park_case(root, name, wait)
        check(outcome2 == "failed", f"{name}: the slow probe never goes green", outcome2)
        check(time.time() - t0 < 25, f"{name}: bounded death, not an orphaned sleep", time.time() - t0)
        rec = json.loads((run2 / "nodes" / "g.json").read_text())
        check(needle in rec["output"]["stderr_tail"],
              f"{name}: timeout text names the budget source", rec["output"])
        check(rec["output"]["check_budget_s"] <= 1.5 + 0.01,
              f"{name}: the surfaced cap is the one that actually killed the attempt", rec["output"])
    print("PASS budget kills surface their source on the failure record")

    # An oversized budget can never outrun the park: it clamps to the remaining
    # deadline, so timeout_s bounds the WHOLE wait (attempt included).
    run3, outcome3 = park_case(root, "clamped", {
        "until_argv": [sys.executable, "-c", "import time; time.sleep(20)"],
        "every_s": 0.2, "check_timeout_s": 300, "timeout_s": 1})
    check(outcome3 == "failed", "clamped case parks to its deadline", outcome3)
    rec3 = json.loads((run3 / "nodes" / "g.json").read_text())
    check(rec3["output"]["check_budget_s"] <= 1.0 + 0.05,
          "the first attempt ran clamped to the remaining deadline, not the 300s request", rec3["output"])
    print("PASS check_timeout_s clamps to the remaining park deadline")


def main():
    with tempfile.TemporaryDirectory(prefix="wf-fb214-") as td:
        os.environ["HERMES_HOME"] = str(Path(td) / "home")
        os.environ["WF_RUNS_ROOT"] = str(Path(td) / "runs")
        validator_case()
        advisory_case()
        engine_case(Path(td))
    print("PASS gate check budget (est-orcj9.214) — all cases")


if __name__ == "__main__":
    main()
