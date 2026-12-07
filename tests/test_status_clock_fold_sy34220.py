#!/usr/bin/env python3
"""est-sy342.20 (ADD comment 08d9a90b): compact wait/status fold run-constant clocks.

The ADD's evidence: a 10-node re-driven run spent ~7.5 KB in the compact payload
because EVERY node repeated the identical `clocks.work` vocabulary
(basis / coverage / completeness / lower_bound) and the identical
`task_total_ceiling`. A done node needs one line. The door's COMPACT slice now
states each clock field that every clocked node shares once, in a run-level
`clocks_template`, and a node keeps only what differs. `detail:"full"` is the
no-compaction verb and never folds; the read model (`wfcommon.execution_clocks`)
and the dashboard that reads it are untouched.

The rule is UNIFORMITY, not a field list: R1 lifts the whole shared vocabulary,
R2 proves a per-node ceiling is never lifted by an allow-list, R6 proves a node
with extra evidence keeps exactly that evidence inline while the shared
vocabulary still lifts. R3-R5 pin the no-fold shapes.

Hermetic (sandboxed HOME, hand-built run dirs, no runner, no network).
Stdlib-only; PASS/FAIL lines; exit 0 = green.
"""
import importlib.util, json, os, sys, tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(ROOT))

fails = 0


def check(label, cond, detail=""):
    global fails
    note = "" if not detail or cond is True else f"  -- {detail}"
    print(("PASS " if cond else "FAIL ") + label + note)
    fails += 0 if cond else 1


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def deep_merge(base, over):
    """the documented reconstruction: node clocks = template deep-merged over the
    node's folded clocks."""
    out = dict(base or {})
    for k, v in (over or {}).items():
        out[k] = deep_merge(out.get(k), v) if isinstance(v, dict) and isinstance(out.get(k), dict) else v
    return out


with tempfile.TemporaryDirectory(prefix="clkfold-") as td:
    home = Path(td) / "home"
    runs = home / "workflows"
    runs.mkdir(parents=True)
    os.environ["HERMES_HOME"] = str(home)
    os.environ["WF_RUNS_ROOT"] = str(runs)          # #71 env pin
    wfcommon = load("clk_wfcommon", ROOT / "wfcommon.py")
    door = load("clk_door", ROOT / "__init__.py")
    import wf_test_isolation as _iso71; _iso71.install(door)

    def scene(run_id, nodes, records, events=None):
        r = runs / run_id
        (r / "nodes").mkdir(parents=True)
        (r / "graph.json").write_text(json.dumps({"name": run_id, "nodes": nodes}))
        (r / "run.json").write_text("{}")
        byid = {n["id"]: n for n in nodes}
        for nid, rec in records.items():
            rec = dict(rec)
            rec.setdefault("efp", wfcommon.efp(byid, byid[nid]))
            (r / "nodes" / f"{nid}.json").write_text(json.dumps(rec))
        if events:
            (r / "events.jsonl").write_text("".join(json.dumps(e) + "\n" for e in events))
        return r

    DONE = lambda out: {"status": "done", "output": out}
    NODES = [{"id": "a", "type": "agent", "goal": "x"},
             {"id": "b", "type": "agent", "goal": "y", "after": ["a"]}]
    VOCAB = ("basis", "coverage", "completeness", "lower_bound")

    def unfolded(rid):
        st = wfcommon.run_state(runs / rid)
        return {nid: rec.get("clocks") for nid, rec in st["nodes"].items()
                if isinstance(rec.get("clocks"), dict)}

    # --- R1: two done nodes on an uncapped run -> the shared vocabulary lifts -----
    scene("clk-fold", NODES, {"a": DONE({"r": 1}), "b": DONE({"r": 2})},
          events=[{"event": "run.done"}])
    want = unfolded("clk-fold")
    out = door.act_status({"run_id": "clk-fold"})
    tmpl = out.get("clocks_template")
    check("R1: the compact payload carries ONE run-level clocks_template",
          isinstance(tmpl, dict), json.dumps(out)[:300])
    check("R1: the whole clocks.work vocabulary is stated at the run level",
          isinstance(tmpl, dict) and all(k in (tmpl.get("work") or {}) for k in VOCAB),
          json.dumps(tmpl)[:400])
    check("R1: the uncapped ceiling lifts too (it is run-constant here)",
          isinstance(tmpl, dict) and tmpl.get("task_total_ceiling") == "not_enforced",
          json.dumps(tmpl)[:400])
    check("R1: a done node's clocks fold to ONE line",
          all(rec.get("clocks") == {} for rec in out["nodes"].values()),
          json.dumps({k: v.get("clocks") for k, v in out["nodes"].items()})[:300])
    check("R1: LOSSLESS — template deep-merged over each node equals the read model",
          all(deep_merge(tmpl, rec.get("clocks")) == want[nid]
              for nid, rec in out["nodes"].items()),
          json.dumps({"got": {k: v.get("clocks") for k, v in out["nodes"].items()},
                      "want": want})[:600])
    folded_b = len(json.dumps({"clocks_template": tmpl,
                               "nodes": {k: v.get("clocks") for k, v in out["nodes"].items()}}))
    plain_b = len(json.dumps(want))
    check(f"R1: the fold pays for itself ({plain_b} B -> {folded_b} B on 2 nodes)",
          folded_b < plain_b, f"{folded_b} vs {plain_b}")

    # --- R2: a mixed run never lifts a per-node ceiling (rule is uniformity) -----
    mixed = [{"id": "a", "type": "agent", "goal": "x"},
             {"id": "b", "type": "agent", "goal": "y", "after": ["a"], "max_api_calls": 40}]
    scene("clk-mixed", mixed, {"a": DONE({"r": 1}), "b": DONE({"r": 2})},
          events=[{"event": "run.done"}])
    want2 = unfolded("clk-mixed")
    out2 = door.act_status({"run_id": "clk-mixed"})
    tmpl2 = out2.get("clocks_template") or {}
    check("R2: a node-authored ceiling is NOT lifted by an allow-list",
          "task_total_ceiling" not in tmpl2, json.dumps(tmpl2)[:400])
    check("R2: each node keeps its OWN ceiling inline",
          out2["nodes"]["a"]["clocks"].get("task_total_ceiling") == "not_enforced"
          and out2["nodes"]["b"]["clocks"].get("task_total_ceiling") == {"max_api_calls": 40},
          json.dumps({k: v.get("clocks") for k, v in out2["nodes"].items()})[:400])
    check("R2: the shared vocabulary still lifts",
          all(k in (tmpl2.get("work") or {}) for k in VOCAB), json.dumps(tmpl2)[:400])
    check("R2: LOSSLESS on the mixed run",
          all(deep_merge(tmpl2, rec.get("clocks")) == want2[nid]
              for nid, rec in out2["nodes"].items()),
          json.dumps({"got": {k: v.get("clocks") for k, v in out2["nodes"].items()},
                      "want": want2})[:600])

    # --- R3: detail=full is the no-compaction verb -------------------------------
    full = door.act_status({"run_id": "clk-fold", "detail": "full"})
    check("R3: detail=full never folds (no clocks_template key)",
          "clocks_template" not in full, json.dumps(sorted(full))[:300])
    check("R3: detail=full carries the read model's clocks verbatim",
          all((rec.get("clocks") or {}) == want[nid] for nid, rec in full["nodes"].items()),
          json.dumps({k: v.get("clocks") for k, v in full["nodes"].items()})[:400])

    # --- R4: `wait` is the same door slice, so it folds the same way -------------
    w = door.act_wait({"run_id": "clk-fold"})
    check("R4: the compact wait reply folds identically",
          isinstance(w.get("clocks_template"), dict)
          and json.dumps(w["clocks_template"], sort_keys=True)
          == json.dumps(tmpl, sort_keys=True)
          and all(rec.get("clocks") == {} for rec in w["nodes"].values()),
          json.dumps({k: v.get("clocks") for k, v in (w.get("nodes") or {}).items()})[:300])

    # --- R5: fewer than two clocked nodes -> no fold, no key (golden-safe) -------
    scene("clk-solo", [NODES[0]], {"a": DONE({"r": 1})}, events=[{"event": "run.done"}])
    solo = door.act_status({"run_id": "clk-solo"})
    check("R5: a single clocked node is NOT folded (nothing repeats)",
          "clocks_template" not in solo
          and solo["nodes"]["a"]["clocks"] == unfolded("clk-solo")["a"],
          json.dumps(solo.get("nodes"))[:300])

    # --- R6: extra per-node evidence stays inline; the shared part still lifts ---
    fail_nodes = [{"id": "a", "type": "agent", "goal": "x"},
                  {"id": "b", "type": "agent", "goal": "y", "after": ["a"], "timeout": 900}]
    scene("clk-mixedshape", fail_nodes,
          {"a": DONE({"r": 1}),
           "b": {"status": "failed", "error": "wall", "error_class": "timeout", "ms": 900000}},
          events=[{"event": "run.failed"}])
    want6 = unfolded("clk-mixedshape")
    out6 = door.act_status({"run_id": "clk-mixedshape"})
    tmpl6 = out6.get("clocks_template") or {}
    check("R6: the disagreement is kept per node (phase + exhaustion reason)",
          out6["nodes"]["a"]["clocks"].get("phase") == "done"
          and out6["nodes"]["b"]["clocks"].get("phase") == "expired"
          and out6["nodes"]["b"]["clocks"].get("exhaustion_reason") == "work_timeout"
          and "exhaustion_reason" not in out6["nodes"]["a"]["clocks"],
          json.dumps({k: v.get("clocks") for k, v in out6["nodes"].items()})[:400])
    check("R6: the clocks.work vocabulary still lifts (uniformity, per path)",
          all(k in (tmpl6.get("work") or {}) for k in VOCAB), json.dumps(tmpl6)[:400])
    check("R6: LOSSLESS on the mixed-shape run",
          all(deep_merge(tmpl6, rec.get("clocks")) == want6[nid]
              for nid, rec in out6["nodes"].items()),
          json.dumps({"got": {k: v.get("clocks") for k, v in out6["nodes"].items()},
                      "want": want6})[:600])

    # --- R7: the field shape — 10 done nodes, one sentence stated once -----------
    ten = []
    for i in range(10):
        n = {"id": f"n{i}", "type": "agent", "goal": "x"}
        if i:
            n["after"] = [f"n{i - 1}"]
        ten.append(n)
    scene("clk-ten", ten, {f"n{i}": DONE({"r": i}) for i in range(10)},
          events=[{"event": "run.done"}])
    want7 = unfolded("clk-ten")
    out7 = door.act_status({"run_id": "clk-ten"})
    f7 = len(json.dumps({"clocks_template": out7.get("clocks_template"),
                         "nodes": {k: v.get("clocks") for k, v in out7["nodes"].items()}}))
    p7 = len(json.dumps(want7))
    check(f"R7: 10 done nodes — the ADD's field shape ({p7} B of clocks -> {f7} B)",
          all(v.get("clocks") == {} for v in out7["nodes"].values()) and f7 * 4 < p7,
          f"{f7} vs {p7}")
    check("R7: LOSSLESS on the 10-node field shape",
          all(deep_merge(out7["clocks_template"], rec.get("clocks")) == want7[nid]
              for nid, rec in out7["nodes"].items()), "")

print(f"\n{'ALL PASS' if not fails else f'{fails} FAIL'}")
sys.exit(1 if fails else 0)
