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
  * stale records are not facts: a stale failed record reads pending and
    never contributes a failed entry;
  * honest absence: no graph resolvable => no digest field, wake recorded;
  * the template body after the separator stays verbatim for all three;
  * dedupe/identity untouched: a second notify of the SAME decision adds no
    row (the digest is computed after the discriminant and feeds nothing).

PARITY LAW (review M1/M2 — the digest must never disagree with what `status`
reports for the same final state, because acting on the wake without a
status call is the whole point): the counts ride the read model's OWN
derivation through its shared helpers — the graph from disk, `workflow_nodes`
(the verdict filter: an `on_exit` agent is diagnostics, never verdict math —
M1), `node_rec` (the ONE validity rule), `prune_states` (the derived view:
pruned-but-UNCOMMITTED nodes read skipped — M2) — and the battery below
asserts digest counts == the `run_state` node-status histogram for done,
partial, failed, skipped-via-`when`, on_exit, the abort path, pruned-
uncommitted, a fan-out with a failed item, and a redriven run. The digest is
also computed ONCE PER WAKE INSTANCE (memo on the instance identity), not
once per retry-ladder attempt.

RED on base (25edf80c): no digest field exists on any terminal wake and
run.partial carries no run_dir, so every check below fails. The M1/M2
repro checks additionally fail at 7e7375c1 (the pre-fix digest counted the
stored graph verbatim and never derived prune-skips).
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


def mk_run(run_id, nodes, records, events=None, on_exit=None):
    """A run dir with graph.json(nodes) + committed node records, crafted under
    the door's own efp law (the 501 idiom; `_stale` pins an amend-invalidated
    commit). `events` writes an events.jsonl; `on_exit` declares the terminal
    postmortem agent (the M1 repro shape)."""
    r = tmp / run_id
    (r / "nodes").mkdir(parents=True)
    (r / "gates").mkdir()
    graph = {"name": run_id, "nodes": nodes}
    if on_exit:
        graph["on_exit"] = on_exit
    (r / "graph.json").write_text(json.dumps(graph))
    if events:
        (r / "events.jsonl").write_text(
            "".join(json.dumps(e) + "\n" for e in events))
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

    # ---- 9. REVIEWER REPRO M1: on_exit is diagnostics, never verdict math ----
    # The abort/crash paths hand notify the STORED graph (on_exit included);
    # the digest must count exactly what run_state counts: 7e7375c1 gave
    # {done:2} against a status total of 1 (the postmortem agent counted).
    nodes9 = [agent("a"), agent("bye", after=["a"])]
    r9, g9 = mk_run("d9", nodes9,
                     {"a": {"status": "done", "output": {}, "ms": 5},
                      "bye": {"status": "done", "output": {}, "ms": 5}},
                     events=[{"event": "run.failed"}], on_exit="bye")
    t9 = wake(r9, "run.failed", graph=g9)[-1]["text"]
    dg9 = field(t9, "digest")
    st9 = wfcommon.run_state(r9, telemetry=False)
    hist9 = {}
    for v in st9["nodes"].values():
        hist9[v["status"]] = hist9.get(v["status"], 0) + 1
    check("M1 repro: on_exit excluded — digest counts == status histogram",
          dg9 and dg9.get("counts") == hist9 == {"done": 1},
          f"digest={dg9} hist={hist9}")
    check("M1 repro: digest total == status total",
          dg9 and sum(dg9["counts"].values()) == st9["total"] == 1,
          f"{dg9} total={st9['total']}")

    # ---- 10. REVIEWER REPRO M2: pruned-but-UNCOMMITTED reads skipped ----
    # The runner died before committing the prune-skips; run_state derives
    # them, the digest must derive them through the SAME shared helper.
    # 7e7375c1 gave {skipped:1, pending:2} against state {skipped:3}.
    nodes10 = [agent("a"), agent("b", after=["a"]), agent("c", after=["b"])]
    r10, g10 = mk_run("d10", nodes10,
                      {"a": {"status": "skipped", "output": {"skipped": "when false"}}})
    t10 = wake(r10, "run.failed", graph=g10)[-1]["text"]
    dg10 = field(t10, "digest")
    st10 = wfcommon.run_state(r10, telemetry=False)
    hist10 = {}
    for v in st10["nodes"].values():
        hist10[v["status"]] = hist10.get(v["status"], 0) + 1
    check("M2 repro: prune derivation — digest counts == status histogram",
          dg10 and dg10.get("counts") == hist10 == {"skipped": 3},
          f"digest={dg10} hist={hist10}")

    # ---- 11. the PARITY battery: digest counts == run_state for every shape ----
    def parity(label, rid, nodes, records, event, key=None, **mkw):
        r, g = mk_run(rid, nodes, records, **mkw)
        t = wake(r, event, key=key, graph=g)[-1]["text"]
        dg = field(t, "digest")
        st = wfcommon.run_state(r, telemetry=False)
        hist = {}
        for v in st["nodes"].values():
            hist[v["status"]] = hist.get(v["status"], 0) + 1
        check(f"parity/{label}: digest counts == status histogram",
              dg is not None and dg.get("counts") == hist,
              f"digest={dg} hist={hist}")
        check(f"parity/{label}: digest total == status total",
              dg is not None and sum(dg["counts"].values()) == st["total"],
              f"{dg} total={st['total']}")

    parity("done", "dp1", [agent("a"), agent("b")],
           {"a": {"status": "done", "output": {}, "ms": 5},
            "b": {"status": "done", "output": {}, "ms": 5}}, "run.done")
    parity("partial", "dp2", [agent("a"), agent("h")],
           {"a": {"status": "done", "output": {}, "ms": 5},
            "h": {"status": "partial", "error": "died post-answer",
                  "error_class": "cap_exhausted", "output": {"ok": True}}}, "run.done")
    parity("failed node", "dp3", [agent("a"), agent("b")],
           {"a": {"status": "done", "output": {}, "ms": 5},
            "b": {"status": "failed", "error": "x", "error_class": "transport"}},
           "run.failed", key="aborted by b")
    parity("skipped via when", "dp4", [agent("a"), agent("b")],
           {"a": {"status": "skipped", "output": {"skipped": "when false"}},
            "b": {"status": "done", "output": {}, "ms": 5}}, "run.done")
    parity("on_exit present", "dp5", [agent("a"), agent("bye", after=["a"])],
           {"a": {"status": "done", "output": {}, "ms": 5},
            "bye": {"status": "done", "output": {}, "ms": 5}},
           "run.failed", on_exit="bye", events=[{"event": "run.failed"}])
    parity("abort path", "dp6", [agent("a"), agent("b"), agent("c")],
           {"a": {"status": "done", "output": {}, "ms": 5},
            "b": {"status": "failed", "error": "x", "error_class": "transport"}},
           # c: NO record (a node that never committed reads pending on both sides)
           "run.failed", key="aborted by b")
    parity("pruned-uncommitted", "dp7", [agent("a"), agent("b", after=["a"]),
                                          agent("c", after=["b"])],
           {"a": {"status": "skipped", "output": {"skipped": "when false"}}},
           "run.failed")
    parity("fan-out failed item", "dp8",
           [{"id": "lanes", "type": "agent", "goal": "audit {item}",
             "fanout": {"items": ["x", "y"]}}, agent("tail", after=["lanes"])],
           {"lanes": {"status": "failed", "error": "quorum not met",
                      "error_class": "quorum",
                      "output": {"all_results": [
                          {"item": "x", "status": "done"},
                          {"item": "y", "status": "failed", "error_class": "timeout"}]}}},
           # tail: NO record (its fan-out parent failed, so it never committed)
           "run.failed", key="graph stuck")
    parity("redriven run", "dp9", [agent("a"), agent("b")],
           {"a": {"status": "done", "output": {}, "ms": 5, "attempts": 2},
            "b": {"status": "done", "output": {}, "ms": 5, "attempts": 2}},
           "run.done", events=[{"event": "node.failed", "node": "a"},
                               {"event": "node.retry", "node": "a",
                                "error_class": "transport"}])

    # ---- 12. once per WAKE INSTANCE: the memo, keyed on the identity ----
    from unittest.mock import patch as _patch
    calls = {"n": 0}
    real_dg = wf._terminal_digest

    def counting(run, graph=None):
        calls["n"] += 1
        return real_dg(run, graph)

    r12, g12 = mk_run("d12", [agent("a")], {"a": {"status": "done", "output": {}, "ms": 5}})
    disc12 = wf._wake_identity(r12, "run.done", None, g12)
    tid12 = wf._wake_tid(r12.name, "run.done", disc12)
    with _patch.object(wf, "_terminal_digest", counting):
        d_a = wf._terminal_digest_for_wake(r12, "run.done", tid12)
        d_b = wf._terminal_digest_for_wake(r12, "run.done", tid12)   # a ladder retry
        check("one instance returns the SAME digest object (memo hit)",
              d_a is d_b and d_a is not None, f"{d_a}")
        check("the digest is computed ONCE per instance, not per attempt",
              calls["n"] == 1, str(calls["n"]))
        d_c = wf._terminal_digest_for_wake(r12, "run.done", tid12 + "x")
        check("a NEW instance identity recomputes (no frozen digest across re-decisions)",
              calls["n"] == 2 and d_c is not d_a, str(calls["n"]))

finally:
    shutil.rmtree(tmp, ignore_errors=True)

print(f"TOTAL {checks} FAIL {failures}")
sys.exit(1 if failures else 0)
