#!/usr/bin/env python3
"""agent-bytes lane (C): the terminal wake digest — act without a status call.

The failure mode this pins: the run.done wake carried no facts, so the agent
had to pay a whole extra turn for `status` (18.8 KB on a 40-node run — 88%
of journey J1's bytes existed only for that); run.failed named the failed
ids but not their error_class; run.partial carried no run_dir at all (its
body points at a budget ledger the agent could not locate). The fix adds ONE
runner-computed inert `digest` pointer field to the three terminal wakes —
counts by node disposition over the current graph (the ONE validity rule
node_rec: stale/absent records read pending, never as facts) and the
failed/partial node ids with their error_class — bounded to a few hundred
bytes whatever the graph size, plus run_dir on run.partial.

Law pinned here (in-process, crafted run dirs, the 501 idiom; delivery/
identity/dedupe ride the unchanged notify path):
  * run.done carries counts (and never a failed list over clean nodes);
  * run.failed carries counts + the failed ids WITH error_class, and the
    pre-existing failed_delta/failed_set pointers still ride;
  * a partial (harvested) node's death cause rides the same list;
  * run.partial carries run_dir + counts;
  * the digest is BOUNDED: 30 failed nodes out of 40 serialise under the
    byte cap, list at most the cap, and `failed_more` keeps the total exact;
  * STALE records are not facts: a stale failed record reads pending and
    never contributes a failed entry;
  * honest absence: no graph resolvable => no digest field, wake recorded;
  * the template body after the separator stays verbatim for all three;
  * dedupe/identity untouched: a second notify of the SAME decision adds no
    row (the digest is computed after the discriminant and feeds nothing).

RED on base (25edf80c): no digest field exists on any terminal wake and
run.partial carries no run_dir, so every check below fails.
"""
import json
import os
import shutil
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(ROOT))
import wfcommon                      # noqa: E402  (efp stamps, crafted like the door's)
import wf                            # noqa: E402

checks = 0
failures = 0


def check(label, cond, detail=""):
    global checks, failures
    checks += 1
    if cond:
        print(f"PASS {label}")
    else:
        failures += 1
        print(f"FAIL {label}: {detail}")


tmp = Path(tempfile.mkdtemp(prefix="wf-wake-digest-"))
OWNER = {"session_id": "digest-test-session", "ui_session_id": "digest-test-ui",
         "platform": "api_server"}

_saved_env = {}


def hermetic_env():
    """Endpoint pinned to an UNROUTABLE port (the 501 idiom): the notify path
    must still RECORD the attempt (delivered=False) — the text is
    payload-law territory whether or not a sink is reachable."""
    for k in ("WF_RUNS_ROOT", "API_SERVER_KEY", "API_SERVER_HOST", "API_SERVER_PORT",
              "WF_WAKE_SINK_PORT"):
        _saved_env.setdefault(k, os.environ.pop(k, None))
    os.environ["WF_WAKE_SINK_PORT"] = "1"        # connection-refused: recorded, undelivered


def wake(r, event, key=None, graph=None):
    wf.notify(r, event, key=key, graph=graph)
    p = r / "wake.jsonl"
    try:
        return [json.loads(l) for l in p.read_text().splitlines() if l.strip()]
    except FileNotFoundError:
        return []


def mk_run(run_id, nodes, records):
    """A run dir with graph.json(nodes) + committed node records, crafted under
    the door's own efp law (the 501 idiom; `_stale` pins an amend-invalidated
    commit)."""
    r = tmp / run_id
    (r / "nodes").mkdir(parents=True)
    (r / "gates").mkdir()
    graph = {"name": run_id, "nodes": nodes}
    (r / "graph.json").write_text(json.dumps(graph))
    (r / "run.json").write_text(json.dumps(
        {"hermes_bin": "fake", "concurrency": 1, "node_timeout": 60, "owner": OWNER}))
    byid = {n["id"]: n for n in nodes}
    for nid, rec in records.items():
        rec = dict(rec)
        stale = rec.pop("_stale", False)
        stamp = wfcommon.efp(byid, byid[nid])
        if stale:
            last = stamp[-1]
            stamp = stamp[:-1] + ("e" if last != "e" else "f")
        rec["efp"] = stamp
        rec["fp_rule_version"] = wfcommon.FP_RULE_VERSION
        (r / "nodes" / f"{nid}.json").write_text(json.dumps(rec))
    return r, graph


def field(text, name):
    """The raw JSON value that follows `name=` in the protocol segment."""
    proto = text.split(" \u2014 ", 1)[0]
    marker = f" {name}="
    i = proto.find(marker)
    if i < 0:
        return None
    rest = proto[i + len(marker):]
    dec = json.JSONDecoder()
    val, _end = dec.raw_decode(rest)
    return val


def agent(nid, **extra):
    return {"id": nid, "type": "agent", "goal": f"g {nid}", **extra}


try:
    hermetic_env()

    # ---- 1. run.done: counts ride, no failed list over clean nodes ----
    nodes3 = [agent("a"), agent("b"), agent("c")]
    r, g = mk_run("d1", nodes3, {n["id"]: {"status": "done", "output": {"ok": True}, "ms": 5}
                                 for n in nodes3})
    t = wake(r, "run.done", graph=g)[0]["text"]
    dg = field(t, "digest")
    check("run.done carries a digest with counts", isinstance(dg, dict)
          and dg.get("counts") == {"done": 3}, str(dg))
    check("run.done digest carries no failed list over clean nodes",
          isinstance(dg, dict) and "failed" not in dg, str(dg))
    check("run.done body stays template-verbatim",
          t.split(" \u2014 ", 1)[1] == wf._WAKE_TEMPLATES["run.done"], t[:200])
    check("run.done keeps its run_dir", field(t, "run_dir") == str(r), t[:200])

    # ---- 2. run.failed: counts + failed ids WITH error_class; old pointers ride ----
    nodes2 = [agent("ok"), agent("boom"), agent("wreck")]
    r2, g2 = mk_run("d2", nodes2,
                    {"ok": {"status": "done", "output": {}, "ms": 5},
                     "boom": {"status": "failed", "error": "x", "error_class": "transport",
                               "log_path": str(tmp / "b.log")},
                     "wreck": {"status": "failed", "error": "y",
                                "error_class": "route_inexpressible"}})
    t2 = wake(r2, "run.failed", key="aborted by boom", graph=g2)[0]["text"]
    dg2 = field(t2, "digest")
    check("run.failed digest counts every disposition",
          isinstance(dg2, dict) and dg2.get("counts") == {"done": 1, "failed": 2}, str(dg2))
    check("run.failed digest names the failed ids WITH error_class",
          isinstance(dg2, dict) and {e["node"]: e.get("error_class") for e in dg2.get("failed") or []}
          == {"boom": "transport", "wreck": "route_inexpressible"}, str(dg2))
    check("the pre-existing failed_delta/failed_set pointers still ride",
          field(t2, "failed_delta") == ["boom", "wreck"]
          and field(t2, "failed_set") == ["boom", "wreck"], t2[:240])
    check("run.failed body stays template-verbatim",
          t2.split(" \u2014 ", 1)[1] == wf._WAKE_TEMPLATES["run.failed"], t2[:200])

    # ---- 3. a partial (harvested) node's death cause rides the same list ----
    r3, g3 = mk_run("d3", [agent("h")],
                    {"h": {"status": "partial", "error": "died post-answer",
                          "error_class": "cap_exhausted", "output": {"ok": True}}})
    dg3 = field(wake(r3, "run.done", graph=g3)[0]["text"], "digest")
    check("a partial node's error_class rides the digest failed list",
          isinstance(dg3, dict) and dg3.get("counts") == {"partial": 1}
          and (dg3.get("failed") or [{}])[0].get("error_class") == "cap_exhausted", str(dg3))

    # ---- 4. run.partial: run_dir + counts (the keyed render; the unkeyed
    #         finalize shape is identity-skipped on base AND on this branch —
    #         the identity law is untouched, reported not fixed) ----
    r4, g4 = mk_run("d4", [agent("a"), agent("b"), agent("c")],
                   {"a": {"status": "done", "output": {}, "ms": 5},
                    "b": {"status": "done", "output": {}, "ms": 5}})
    t4 = wake(r4, "run.partial", key="budget cap", graph=g4)[0]["text"]
    check("run.partial carries run_dir now", field(t4, "run_dir") == str(r4), t4[:240])
    dg4 = field(t4, "digest")
    check("run.partial digest counts done vs never-launched",
          isinstance(dg4, dict) and dg4.get("counts") == {"done": 2, "pending": 1}, str(dg4))
    check("run.partial body stays template-verbatim",
          t4.split(" \u2014 ", 1)[1] == wf._WAKE_TEMPLATES["run.partial"], t4[:200])

    # ---- 5. the bound: 30 failed of 40 nodes serialise under the cap ----
    big = [agent(f"n{i:02d}") for i in range(40)]
    recs = {n["id"]: {"status": "done", "output": {}, "ms": 5} for n in big[:10]}
    for n in big[10:]:
        recs[n["id"]] = {"status": "failed", "error": "x", "error_class": "transport"}
    r5, g5 = mk_run("d5", big, recs)
    t5 = wake(r5, "run.failed", key="graph stuck", graph=g5)[0]["text"]
    dg5 = field(t5, "digest")
    check("the 30-failed digest is present and bounded",
          isinstance(dg5, dict) and len(json.dumps(dg5)) <= wf._TERMINAL_DIGEST_MAX_BYTES,
          str(len(json.dumps(dg5))) if isinstance(dg5, dict) else "absent")
    check("the list caps and failed_more keeps the total exact",
          isinstance(dg5, dict) and len(dg5.get("failed") or []) <= wf._TERMINAL_DIGEST_MAX_FAILED
          and dg5.get("failed_more") == 30 - len(dg5.get("failed") or [])
          and dg5.get("counts", {}).get("failed") == 30, str(dg5)[:240])

    # ---- 6. stale records are not facts (node_rec law inside the digest) ----
    r6, g6 = mk_run("d6", [agent("boom")],
                    {"boom": {"_stale": True, "status": "failed", "error": "x",
                              "error_class": "transport", "log_path": str(tmp / "s.log")}})
    t6 = wake(r6, "run.failed", key="crash:g6", graph=g6)[0]["text"]
    dg6 = field(t6, "digest")
    check("a stale failed record reads pending and contributes no failed entry",
          isinstance(dg6, dict) and dg6.get("counts") == {"pending": 1}
          and "failed" not in dg6 and "boom" not in json.dumps(dg6), str(dg6))

    # ---- 7. honest absence: no graph resolvable => no digest, wake recorded ----
    r7 = tmp / "d7"
    (r7 / "nodes").mkdir(parents=True)
    (r7 / "run.json").write_text(json.dumps({"hermes_bin": "fake", "owner": OWNER}))
    w7 = wake(r7, "run.failed", key="crash:g7")
    check("keyed crash without graph: wake recorded, digest absent",
          len(w7) == 1 and field(w7[0]["text"], "digest") is None, str(w7[0])[:200])

    # ---- 8. dedupe/identity untouched: a settled instance is never
    #         re-rendered — the digest is computed AFTER the discriminant and
    #         feeds nothing it reads (the forged row carries the tid the
    #         identity law itself mints) ----
    disc = wf._wake_identity(r, "run.done", None, g)
    tid = wf._wake_tid(r.name, "run.done", disc)
    with (r / "wake.jsonl").open("a") as f:
        f.write(json.dumps({"ts": "2026-12-07T00:00:00+00:00", "event": "run.done",
                            "run_id": r.name, "id": tid, "delivered": True}) + "\n")
    n1 = len([x for x in (r / "wake.jsonl").read_text().splitlines() if x.strip()])
    v8 = wf.notify(r, "run.done", graph=g)
    n2 = len([x for x in (r / "wake.jsonl").read_text().splitlines() if x.strip()])
    check("a settled instance writes nothing (no new row, verdict delivered)",
          v8 == "delivered" and n2 == n1, f"{v8} {n1}->{n2}")

finally:
    shutil.rmtree(tmp, ignore_errors=True)

print(f"TOTAL {checks} FAIL {failures}")
sys.exit(1 if failures else 0)
