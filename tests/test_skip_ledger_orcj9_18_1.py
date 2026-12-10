#!/usr/bin/env python3
"""est-orcj9.18.1: the run.done skip ledger (enforcement half of the adopted law
`skipped-gate-must-prove-alternate-validation`).

At run.finalize, a when-pruned node (a false `when` committed `skipped` on the
prune arm — never a cascade record, never an on_fail catch) that is an ancestor
of any green-stamped (done) node must either name an `alternate_validation`
node that ran in the SAME run (committed done) or carry an explicit
`skip_ok: true` opt-out. Otherwise the run closes FAILED with the typed reason
`skip_unvalidated`, naming the pruned head and its green consumers — never a
silent done over a skipped validation arm.

The prune default is kept: a pruned arm whose whole subtree dies (no green
descendant) still closes done, byte-identical to the pre-ledger shape. The
ledger is self-cleaning (owner law): it is RECOMPUTED from committed records at
each finalize, carried on the single run.done line (or the run.blocked row that
refuses the done), with per-row and per-run caps — no append file, no unbounded
comment growth.

Run: python3 tests/test_skip_ledger_orcj9_18_1.py   (exit code is the verdict)
"""
import json, os, shutil, subprocess, sys, tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
PLUGIN = HERE.parent
sys.path.insert(0, str(PLUGIN))
import wfcommon  # noqa: E402

HOME = Path(tempfile.mkdtemp(prefix="wf-orcj9-18-1-"))
RUNS = HOME / "workflows"
RUNS.mkdir()
FAKE = HERE / "fake"
ENV = {**os.environ, "HERMES_HOME": str(HOME), "WF_RUNS_ROOT": str(RUNS),
       "WF_HERMES_BIN": str(FAKE),
       "PATH": f"{FAKE.parent}:{os.environ.get('PATH', '')}"}
PY = sys.executable
FAILS = []


def check(name, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + name + (f"  [{detail}]" if detail and not cond else ""))
    if not cond:
        FAILS.append(name)


def fresh(run_id, nodes):
    r = RUNS / run_id
    shutil.rmtree(r, ignore_errors=True)
    for d in ("nodes", "gates", "logs"):
        (r / d).mkdir(parents=True)
    (r / "graph.json").write_text(json.dumps({"name": "t", "nodes": nodes}))
    (r / "run.json").write_text(json.dumps({"name": "t", "hermes_bin": str(FAKE),
                                            "concurrency": 4, "node_timeout": 30,
                                            "retry_backoff": [0.05, 0.05],
                                            "started": "2026-12-09T00:00:00+00:00",
                                            "owner": "test"}))
    return r


def run_runner(r, timeout=120):
    return subprocess.run([PY, str(PLUGIN / "wf.py"), "run", r.name], env=ENV,
                          capture_output=True, text=True, timeout=timeout).stdout.strip()


def gate(id, after, when, **kw):
    n = {"id": id, "type": "gate", "after": list(after), "when": when,
         "on_skip": "prune", "question": "go?", "options": ["yes", "no"]}
    n.update(kw)
    n = {k: v for k, v in n.items() if v is not None}
    return n


def echo(id, output, after=()):
    return {"id": id, "type": "echo", "after": list(after), "output": output}


def events(r):
    p = r / "events.jsonl"
    if not p.exists():
        return []
    return [json.loads(l) for l in p.read_text().splitlines() if l.strip()]


def rec(r, nid):
    p = r / "nodes" / f"{nid}.json"
    return json.loads(p.read_text()) if p.exists() else None


def status(r):
    return wfcommon.run_state(r, telemetry=False)


def blocked(r):
    return [e for e in events(r)
            if e.get("event") == "run.blocked" and e.get("error_class") == "skip_unvalidated"]


def done_line(r):
    return [e for e in events(r) if e.get("event") == "run.done"]


def exit_reason(r):
    p = r / "runner_exit.json"
    return (json.loads(p.read_text()).get("reason") or "") if p.exists() else ""


V = wfcommon.validate_graph
VE = wfcommon.validate_graph_errors


def bad(graph, field, phrase):
    return any(e.get("field") == field and phrase in e.get("msg", "") for e in VE(graph))

# ---------- 1. red-first: when-pruned ancestor of a green consumer, unjustified ----
r = fresh("sl-gap", [
    echo("j", {"verdict": "hold"}),
    gate("go", ["j"], "out.j.verdict == 'ship'"),
    echo("alt", {"checked": True}),
    echo("pub", {"shipped": True}, ["go", "alt"]),
])
out = run_runner(r)
b = blocked(r)
check("gap: the run FAILS closed (typed skip_unvalidated), never a silent done",
      out.startswith("WORKFLOW_FAILED") and bool(b), out[-200:] + str(b))
check("gap: the blocked row names the pruned head and its green consumer",
      bool(b) and b[0].get("skip_ledger") == [
          {"pruned": "go", "consumers": ["pub"], "consumers_total": 1,
           "validated_by": None, "skip_ok": False, "ok": False}],
      str(b))
check("gap: the runner_exit reason is typed and names pruned head and green consumer",
      exit_reason(r).startswith("blocked by skip_unvalidated:")
      and "go" in exit_reason(r) and "pub" in exit_reason(r), exit_reason(r))
check("gap: the read model mirrors the runner (status failed over the same dir)",
      status(r)["status"] == "failed", status(r)["status"])
check("gap: the go gate committed its own when-skip (not a cascade record)",
      (rec(r, "go") or {}).get("status") == "skipped"
      and (rec(r, "go") or {}).get("output", {}).get("gate") == "skipped")

# ---------- 2. alternate_validation that ran in the same run closes done -----------
r = fresh("sl-alt", [
    echo("j", {"verdict": "hold"}),
    gate("go", ["j"], "out.j.verdict == 'ship'", alternate_validation="alt"),
    echo("alt", {"checked": True}),
    echo("pub", {"shipped": True}, ["go", "alt"]),
])
out = run_runner(r)
d = done_line(r)
row = (d[0].get("skip_ledger") or [{}])[0] if d else {}
check("alternate_validation (ran in-run): the run closes DONE",
      out.startswith("WORKFLOW_DONE"), out[-200:])
check("alternate_validation: finalize stamps the ledger on the run.done line",
      bool(d) and row.get("pruned") == "go" and row.get("validated_by") == "alt"
      and row.get("ok") is True and row.get("consumers") == ["pub"], str(d))
check("alternate_validation: status reads done and the view exposes the ledger",
      status(r)["status"] == "done"
      and status(r).get("skip_ledger") and status(r)["skip_ledger"][0]["validated_by"] == "alt",
      str(status(r).get("skip_ledger")))

# ---------- 3. explicit skip_ok opt-out ---------------------------------------------
r = fresh("sl-ok", [
    echo("j", {"verdict": "hold"}),
    gate("go", ["j"], "out.j.verdict == 'ship'", skip_ok=True),
    echo("alt", {"checked": True}),
    echo("pub", {"shipped": True}, ["go", "alt"]),
])
out = run_runner(r)
d = done_line(r)
row = (d[0].get("skip_ledger") or [{}])[0] if d else {}
check("skip_ok opt-out: the run closes DONE", out.startswith("WORKFLOW_DONE"), out[-200:])
check("skip_ok: the ledger row records the opt-out",
      bool(d) and row.get("skip_ok") is True and row.get("ok") is True, str(d))

# ---------- 4. an alternate that never ran green is still a gap ---------------------
# (A third live consumer under j keeps this out of the dead_end class: the fork
# has a satisfied edge, the ledger class owns the pruned arms.)
r = fresh("sl-alt-dead", [
    echo("j", {"verdict": "hold"}),
    echo("alive", {"ran": True}, ["j"]),
    gate("go", ["j"], "out.j.verdict == 'ship'", alternate_validation="no"),
    gate("no", ["j"], "out.j.verdict == 'nope'"),
    echo("live", {"ran": True}),
    echo("pub", {"shipped": True}, ["go", "no", "live"]),
])
out = run_runner(r)
b = blocked(r)
rows = b[0].get("skip_ledger") if b else None
byid = {row_.get("pruned"): row_ for row_ in (rows or [])}
check("named alternate never ran green: still FAILED, both pruned heads listed",
      out.startswith("WORKFLOW_FAILED") and sorted(byid) == ["go", "no"], out[-200:] + str(rows))
check("named alternate never ran green: the row names the dead alternate",
      byid.get("go", {}).get("alt_missing") == "no"
      and byid["go"].get("ok") is False and byid["go"].get("consumers") == ["pub"], str(rows))
check("named alternate never ran green: the reason says the alternate never ran",
      "never ran green" in exit_reason(r), exit_reason(r))

# ---------- 5. prune default kept: a fully-dying arm still closes done --------------
r = fresh("sl-deadarm", [
    echo("j", {"verdict": "hold"}),
    gate("go", ["j"], "out.j.verdict == 'ship'"),
    echo("arm", {"did": "nothing"}, ["go"]),
    echo("other", {"ran": True}),
])
out = run_runner(r)
check("prune default: a pruned arm whose subtree dies stays DONE (no ledger row)",
      out.startswith("WORKFLOW_DONE") and not done_line(r)[0].get("skip_ledger"),
      out[-200:] + str(done_line(r)))

# ---------- 6. no prunes at all: the run.done line is byte-untouched ----------------
r = fresh("sl-plain", [echo("j", {"a": 1}), echo("k", {"b": 2}, ["j"])])
out = run_runner(r)
d = done_line(r)
check("no prunes: run.done carries NO skip_ledger key (honest absence)",
      out.startswith("WORKFLOW_DONE") and d and "skip_ledger" not in d[0], str(d))

# ---------- 7. on_fail:skip catches are not when-prunings ----------------------------
r = fresh("sl-onfail", [
    {"id": "a", "type": "agent", "after": [], "timeout": 30, "goal": "FAILME de-caught",
     "on_fail": "skip"},
    echo("other", {"ran": True}),
    echo("merge", {"ok": True}, ["a", "other"]),
])
out = run_runner(r)
check("on_fail:skip catch feeding a green merge is NOT a ledger gap",
      out.startswith("WORKFLOW_DONE") and not blocked(r), out[-200:] + str(blocked(r)))

# ---------- 8. door grammar: the two new node keys ------------------------------------
_G1 = [echo("j", {"verdict": "hold"}),
       gate("go", ["j"], "out.j.verdict == 'ship'", skip_ok=True),
       echo("alt", {"checked": True}),
       echo("pub", {"shipped": True}, ["go", "alt"])]
check("door accepts skip_ok:true alongside when",
      V(_G1) is None, str(V(_G1)))
_G2 = [echo("j", {"verdict": "hold"}),
       gate("go", ["j"], "out.j.verdict == 'ship'", alternate_validation="alt"),
       echo("alt", {"checked": True}),
       echo("pub", {"shipped": True}, ["go", "alt"])]
check("door accepts alternate_validation naming an existing node",
      V(_G2) is None, str(V(_G2)))
_G3 = [echo("j", {"verdict": "hold"}),
       gate("go", ["j"], "out.j.verdict == 'ship'", skip_ok="yes")]
check("door refuses skip_ok that is not a bool",
      bad(_G3, "skip_ok", "bool"), str(VE(_G3)))
_G4 = [echo("j", {"verdict": "hold"}),
       {"id": "g", "type": "gate", "after": ["j"], "question": "?",
        "options": ["yes", "no"], "skip_ok": True}]
check("door refuses skip_ok without a `when`",
      bad(_G4, "skip_ok", "needs a `when`"), str(VE(_G4)))
_G5 = [echo("j", {"verdict": "hold"}),
       gate("go", ["j"], "out.j.verdict == 'ship'", alternate_validation="ghost"),
       echo("pub", {"x": 1}, ["go"])]
check("door refuses an alternate that names a node outside the graph",
      bad(_G5, "alternate_validation", "existing node"), str(VE(_G5)))
_G6 = [echo("j", {"verdict": "hold"}),
       gate("go", ["j"], "out.j.verdict == 'ship'", alternate_validation="go")]
check("door refuses a self-referential alternate",
      bad(_G6, "alternate_validation", "itself"), str(VE(_G6)))
check("new keys register on agent AND gate closed sets, never echo",
      "skip_ok" in wfcommon.AGENT_KEYS and "alternate_validation" in wfcommon.AGENT_KEYS
      and "skip_ok" in wfcommon.GATE_KEYS
      and "alternate_validation" in wfcommon.GATE_KEYS
      and "skip_ok" not in wfcommon.ECHO_KEYS, "")

# ---------- 9. bounded ledger (self-cleaning): per-row consumer cap + row cap --------
wide = [echo("j", {"verdict": "hold"}),
        gate("go", ["j"], "out.j.verdict == 'ship'")]
for i in range(10):
    wide.append(echo(f"c{i}", {"ran": True}, ["go", "j"]))
r = fresh("sl-cap-consumers", wide)
out = run_runner(r)
b = blocked(r)
row = b[0]["skip_ledger"][0] if b and b[0].get("skip_ledger") else {}
check("consumer cap: row carries the sorted cap slice + the true total",
      out.startswith("WORKFLOW_FAILED") and len(row.get("consumers", [])) <= 8
      and row.get("consumers") == sorted(row.get("consumers", []))[:8]
      and row.get("consumers_total") == 10, str(row))

many = [echo("j", {"verdict": "hold"}), echo("anchor", {"ran": True}),
        echo("alive", {"ran": True}, ["j"])]
for i in range(20):
    many.append(gate(f"g{i}", ["j"], "out.j.verdict == 'ship'"))
for i in range(20):
    many.append(echo(f"p{i}", {"shipped": True}, [f"g{i}", "anchor"]))
r = fresh("sl-cap-rows", many)
out = run_runner(r)
b = blocked(r)
check("row cap: blocked row caps rows at 16 and reports the true total",
      out.startswith("WORKFLOW_FAILED") and len(b[0].get("skip_ledger", [])) == 16
      and b[0].get("skip_ledger_rows_total") == 20
      and b[0]["skip_ledger"][0]["pruned"] == "g0", str(b)[:300])

# ---------- 10. the ledger is recomputed, not appended: one line per finalize --------
check("self-cleaning: a single run writes exactly one run.done line",
      len(done_line(RUNS / "sl-alt")) == 1, str(len(done_line(RUNS / "sl-alt"))))
check("self-cleaning: no ledger file is ever created in the run dir",
      not any(p.name.startswith("skip-ledger") for p in (RUNS / "sl-alt").iterdir()), "")

# ---------- 11. the census is a thin caller of the ledger's own cascade (H1) --------
CEN = PLUGIN / "scripts" / "skip_ledger_census.py"


def census_rows(*args):
    p = subprocess.run([PY, str(CEN), *args], capture_output=True, text=True, timeout=60)
    return p.returncode, [json.loads(l) for l in p.stdout.splitlines() if l.startswith("{")]


# (a) one fixture, two inversions the old hand-rolled check got wrong: `halt`'s only
# direct child (halt-note) cascade-dies but the GRANDCHILD close survives via `land`
# (the old direct-children-only check missed it), and the old parents-from-children
# read only ever REPORTED on_skip:pass arms — the pass arm commits green itself and
# can never owe.
cfx = HOME / "census-shape.json"
cfx.write_text(json.dumps({"nodes": [
    {"id": "v", "type": "echo", "after": [], "output": {"verdict": "clean"}},
    {"id": "halt", "type": "gate", "after": ["v"], "when": "out.v.verdict == 'red'",
     "on_skip": "prune", "question": "?", "options": ["a"]},
    {"id": "halt-note", "type": "echo", "after": ["halt"], "output": {"h": 1}},
    {"id": "land", "type": "echo", "after": ["v"], "output": {"l": 1}},
    {"id": "close", "type": "echo", "after": ["halt-note", "land"], "output": {"c": 1}},
    {"id": "passage", "type": "gate", "after": ["v"], "when": "out.v.verdict == 'nope'",
     "on_skip": "pass", "question": "?", "options": ["a"]},
    {"id": "after-pass", "type": "echo", "after": ["passage", "land"], "output": {"p": 1}},
]}))
rc, rows = census_rows("--graph", str(cfx))
_byid = {r["node"]: r for r in rows if r.get("class") == "AT_RISK"}
check("census: a cascade child hides the debt — the transitive survivor (grandchild "
      "close past halt-note) is AT_RISK on halt",
      rc == 0 and _byid.get("halt", {}).get("consumers") == ["close"], str(rows))
check("census: an on_skip:pass arm never owes and is never reported",
      "passage" not in _byid, str(rows))

# (b) the census of the held example bytes (f20d1974) reports the submit-pr debt
# rows. Stripping the two ledger keys from the shipped graph reproduces those bytes
# for census purposes — they are the ONLY node-level change the declarations made.
held = json.loads((PLUGIN / "examples" / "release" / "submit-pr.workflow.json").read_text())
held["nodes"] = [{k: v for k, v in n.items()
                  if k not in ("alternate_validation", "skip_ok")}
                 for n in held["nodes"]]
hfx = HOME / "census-held-submitpr.json"
hfx.write_text(json.dumps(held))
rc, rows = census_rows("--graph", str(hfx))
_byid = {r["node"]: r for r in rows if r.get("class") == "AT_RISK"}
check("census: the held example bytes report route-preflight-halt owing closeout+verify-pr",
      _byid.get("route-preflight-halt", {}).get("consumers") == ["closeout", "verify-pr"],
      str(rows))
check("census: the held example bytes report route-validate-red owing closeout+verify-pr",
      _byid.get("route-validate-red", {}).get("consumers") == ["closeout", "verify-pr"],
      str(rows))

# (c) the run-dir leg is the engine's own not-ok rows: the sl-gap run above
# materialises exactly the debt the runner refused at finalize (one truth).
rc, rows = census_rows("--run-dir", str(RUNS))
_gap = [r for r in rows if r.get("class") == "MATERIALISED"
        and "/sl-gap/" in r.get("path", "")]
check("census: run-dir leg materialises the sl-gap debt through wfcommon.skip_ledger",
      rc == 0 and len(_gap) == 1 and _gap[0]["node"] == "go"
      and _gap[0]["consumers"] == ["pub"], str(_gap))

# (d) est-sy342.123 FU-A: REWORK-REACHABLE guards. A when-guarded arm that
# cascade-dies on the FIRST pass still owes at runtime when a reviewer below it
# loops `rework.to` back to the guard or above: the re-pass re-evaluates the
# guard while the reviewer's prior-round `done` commit stands, and the run
# closes FAILED skip_unvalidated (hosted cadence run 48411547015 shard 7 on
# 096e23e2; the #927 re-review's FS/SC shapes). The operator ruling keeps the
# runtime law as shipped (graphs declare skip_ok) and teaches the census to
# report these guards AT_RISK — origin/main reports TOTAL 0 for exactly these
# graphs. Reversals pinned below: a loop landing INSIDE the arm (FS2) and no
# loop at all (FS3) cascade-die clean and must NOT be reported.
def _fx(name, nodes):
    p = HOME / name
    p.write_text(json.dumps({"nodes": nodes}))
    return str(p)


_FS_BASE = [
    {"id": "A", "type": "agent", "after": [], "goal": "work", "timeout": 30},
    {"id": "C1", "type": "agent", "after": ["A"], "goal": "review", "timeout": 30,
     "rework": {"to": "A", "when": "out.C1.verdict == 'revise'", "max_rounds": 2,
                "feedback_from": "C1", "note": "re-drive A"}},
    {"id": "T", "type": "agent", "after": ["A"], "goal": "fix", "timeout": 30,
     "when": "out.A.verdict == 'hold'", "on_skip": "prune"},
    {"id": "C2", "type": "agent", "after": ["T"], "goal": "review", "timeout": 30,
     "rework": {"to": "T", "when": "out.C2.verdict == 'revise'", "max_rounds": 3,
                "feedback_from": "C2", "note": "re-drive T"}},
    {"id": "report", "type": "echo", "after": ["C2"], "output": {"done": True}},
]
_f1 = _fx("census-fs.json", _FS_BASE)
_f2 = _fx("census-sc.json", [n for n in _FS_BASE if n["id"] != "C1"])
_f3 = _fx("census-fs-loop-inside.json", [
    {"id": "A", "type": "agent", "after": [], "goal": "work", "timeout": 30},
    {"id": "T", "type": "agent", "after": ["A"], "goal": "fix", "timeout": 30,
     "when": "out.A.verdict == 'hold'", "on_skip": "prune"},
    {"id": "M", "type": "agent", "after": ["T"], "goal": "mid", "timeout": 30},
    {"id": "C2", "type": "agent", "after": ["M"], "goal": "review", "timeout": 30,
     "rework": {"to": "M", "when": "out.C2.verdict == 'revise'", "max_rounds": 3,
                "feedback_from": "C2", "note": "re-drive M only"}},
    {"id": "report", "type": "echo", "after": ["C2"], "output": {"done": True}},
])
_f4 = _fx("census-fs-noloop.json", [
    {k: (v if k != "rework" else None) for k, v in n.items() if k != "rework"}
    for n in _FS_BASE])
# est-sy342.131 FU-1: the loop ABOVE the guard. C2 re-drives A — an ANCESTOR of
# the guard, not the guard itself — so the re-pass re-evaluates T while C2's
# prior-round `done` stands and the debt still materialises. The face the #947
# re-review's mutant M2 (`rework.to == n["id"]`) survives: both legs above loop
# to the guard itself, so only this one separates "loops to the guard" from
# "loops anywhere at/above it".
_f5 = _fx("census-fs-above.json", [
    {**n, "rework": {**n["rework"], "to": "A"}} if n["id"] == "C2" else n
    for n in _FS_BASE])
rc, rows = census_rows("--graph", _f1, _f2, _f3, _f4, _f5)
_by = {(r["path"].rsplit("/", 1)[-1]): r for r in rows if r.get("class") == "AT_RISK"}
check("census rework leg: FS (C1 loops to A above, C2 loops to the guard) reports T AT_RISK",
      rc == 0 and _by.get("census-fs.json", {}).get("node") == "T"
      and _by["census-fs.json"]["consumers"] == ["C2"]
      and _by["census-fs.json"]["rework"] == ["C2"], str(rows))
check("census rework leg: SC (no first-pass reviewer; C2 alone) reports T AT_RISK",
      _by.get("census-sc.json", {}).get("node") == "T"
      and _by["census-sc.json"]["rework"] == ["C2"], str(rows))
check("census rework leg: a loop landing INSIDE the arm (to M, below the guard) "
      "cascade-dies clean and is NOT reported",
      "census-fs-loop-inside.json" not in _by, str(rows))
check("census rework leg: the same guard with NO rework loop is NOT reported "
      "(the prune default kept: a fully-dying arm still closes done)",
      "census-fs-noloop.json" not in _by, str(rows))
check("census rework leg: a loop ABOVE the guard (FS variant, C2.rework.to = A) "
      "reports T AT_RISK with the looping reviewer (est-sy342.131 FU-1 — the face "
      "mutant M2 survives: narrowing the census to `rework.to == n[\"id\"]` reds HERE "
      "and only HERE among the rework legs)",
      _by.get("census-fs-above.json", {}).get("node") == "T"
      and _by["census-fs-above.json"]["consumers"] == ["C2"]
      and _by["census-fs-above.json"]["rework"] == ["C2"], str(rows))

# ---------- 12. a shipped example's happy path reaches WORKFLOW_DONE (H2) ----------
# Drives examples/release/submit-pr.workflow.json through the REAL runner on the
# happy path (preflight ok, validate green). Topology, `when`, `on_skip`,
# `after_partial` and echo outputs stay verbatim; agent goals become fake-child
# JSON answers and operator gates become 1 s wait gates (the only change, so no
# release is needed — the ledger reads topology + states only).
def _submitpr_variant(strip_decls):
    src = json.loads((PLUGIN / "examples" / "release" / "submit-pr.workflow.json").read_text())
    ans = {"preflight": {"ok": True}, "validate": {"verdict": "green"}}
    nodes = []
    for n in src["nodes"]:
        m = {k: v for k, v in n.items()
             if k in ("id", "type", "after", "when", "on_skip", "after_partial",
                      "order_only", "output", "alternate_validation", "skip_ok")
             and not (strip_decls and k in ("alternate_validation", "skip_ok"))}
        if n["type"] == "agent":
            m["goal"] = "JSON:" + json.dumps(ans.get(n["id"], {"ok": True}))
            m["timeout"] = 60
        if n["type"] == "gate":
            m["wait"] = {"wait_s": 1}
        nodes.append(m)
    return nodes


r = fresh("sl-example-held", _submitpr_variant(True))
out = run_runner(r, timeout=180)
_b = blocked(r)
_pruned = sorted(x.get("pruned") for x in (_b[0].get("skip_ledger") or [])) if _b else []
check("example happy path: the PRE-DECLARATION (f20d1974) bytes FAIL the same drive "
      "— this leg has teeth on the bug H2 fixed",
      out.startswith("WORKFLOW_FAILED") and _pruned == ["route-preflight-halt",
                                                        "route-validate-red"],
      out[-300:] + str(_pruned))
r = fresh("sl-example-happy", _submitpr_variant(False))
out = run_runner(r, timeout=180)
_d = done_line(r)
_row = {x.get("pruned"): x for x in ((_d[0].get("skip_ledger") or []) if _d else [])}
check("example happy path: the shipped graph closes WORKFLOW_DONE at the declared bytes",
      out.startswith("WORKFLOW_DONE"), out[-300:])
check("example happy path: both halt arms close their debt via the cross-named complements",
      sorted(_row) == ["route-preflight-halt", "route-validate-red"]
      and _row["route-preflight-halt"]["validated_by"] == "route-preflight"
      and _row["route-validate-red"]["validated_by"] == "route-validated"
      and all(x["ok"] for x in _row.values()), str(_d))
check("example happy path: the read model agrees (status done over the same dir)",
      status(r)["status"] == "done", status(r)["status"])

# ---------- 13. after the declarations the census owes nothing in examples/ --------
rc, rows = census_rows()
check("census: examples/ reports ZERO owing rows once the shipped graphs are declared",
      rc == 0 and not [x for x in rows if "class" in x], str(rows)[:400])

# ---------- 14. est-sy342.123 F1: the ledger applies at the PARTIAL finalize ----
# A RunBudget-capped close owes the SAME debt check the done close runs (the
# est-orcj9.18.1 law has no partial bypass): an unpaid debt refuses the
# graceful partial — no run.partial line, the run.blocked twin carries the
# rows AND the cap facts verbatim, WORKFLOW_FAILED rides the shared
# last-boundary drain; a PAID debt closes partial with the rows on the
# run.partial line. The read model surfaces the ledger on every partial read
# and flips a retained pre-law partial (the old graceful close, unpaid
# records underneath) to failed — the same cold-read direction est-sy342.123
# F2 documents for done. All three legs are RED at origin/main.

# The token-billing child (the est-3acn STUB shape): every spawn lands a
# 1000-token session row under the test HERMES_HOME, so a node-level
# budget:{tokens:1000} with item_concurrency 1 caps items 1-2 AFTER item 0
# bills — the exact _capped boundary the cap hook prices.
_STUB14 = HOME / "bill_stub.py"
_STUB14.write_text(r'''#!/usr/bin/env python3
import sys, os, sqlite3
a = sys.argv[1:]
title = a[a.index('--continue') + 1] if '--continue' in a else ''
db = os.path.join(os.environ['HERMES_HOME'], 'state.db')
c = sqlite3.connect(db)
c.execute('CREATE TABLE IF NOT EXISTS sessions (title TEXT, model TEXT, '
          'input_tokens INTEGER, output_tokens INTEGER, cache_read_tokens INTEGER, '
          'reasoning_tokens INTEGER, api_call_count INTEGER, tool_call_count INTEGER, '
          'estimated_cost_usd REAL, last_activity_at TEXT, last_activity_description TEXT, '
          'ended_at TEXT, started_at TEXT)')
c.execute('INSERT INTO sessions (title, model, input_tokens, output_tokens, '
          'api_call_count, tool_call_count, last_activity_at, started_at) '
          'VALUES (?, ?, ?, ?, 1, 1, ?, ?)',
          (title, 'test-model', 1000, 0, '2026-12-10T00:00:00', '2026-12-10T00:00:00'))
c.commit(); c.close()
print('```json\n{"result": "ok"}\n```')
''')
_STUB14.chmod(0o755)


def _cap14(tag, paid, downstream=False):
    nodes = [
        echo("j", {"verdict": "hold"}),
        echo("alt", {"ran": True}),
        gate("go", ["j"], "out.j.verdict == 'ship'", **({"skip_ok": True} if paid else {})),
        echo("pub", {"shipped": True}, ["go", "alt"]),
        {"id": "fo", "type": "agent", "after": ["j"], "goal": "item {n}",
         "budget": {"tokens": 1000},
         "fanout": {"items": [{"n": 0}, {"n": 1}, {"n": 2}]}},
    ]
    if downstream:
        # est-sy342.123 B1 (HOLD 7572508467): a plain edge OUT of the capped
        # fan-out. `fo` dies `partial`, and a partial blocks a plain edge, so
        # these lanes never launch and are still `pending` at the close — the
        # shape that keeps the all-settled branch out of reach (below).
        nodes += [{"id": "post", "type": "agent", "after": ["fo"], "goal": "post"},
                  {"id": "late", "type": "agent", "after": ["post"], "goal": "late"}]
    r = fresh(f"sl-partial-{tag}", nodes)
    rj = json.loads((r / "run.json").read_text())
    rj["hermes_bin"] = str(_STUB14)
    rj["item_concurrency"] = 1
    (r / "run.json").write_text(json.dumps(rj))
    out = run_runner(r)
    return r, out


r, out = _cap14("debt", False)
b = blocked(r)
_row14 = b[0]["skip_ledger"][0] if b and b[0].get("skip_ledger") else {}
check("F1 runtime: an UNPAID debt refuses the graceful partial — WORKFLOW_FAILED, class skip_unvalidated",
      out.startswith("WORKFLOW_FAILED") and _row14.get("pruned") == "go"
      and _row14.get("consumers") == ["pub"], out[:200] + str(_row14))
check("F1 runtime: the refusing line keeps the cap facts (exhausted/never_launched verbatim)",
      bool(b) and b[0].get("exhausted_nodes") == ["fo"]
      and isinstance(b[0].get("never_launched"), list), str(b)[:300])
check("F1 runtime: a refused close writes NO run.partial line (the grace never happened)",
      not any(e.get("event") == "run.partial" for e in events(r)), "")
st = status(r)
check("F1 read: the debt-refused capped close reads failed with the rows",
      st["status"] == "failed" and bool(st.get("skip_ledger")), str(st.get("status")))

# retained pre-law bytes: the SAME records closed the OLD way — a bare
# run.partial line and the budget_exhausted exit verdict (what #927 shipped
# for a capped run over an unpriced arm). The cold read must flip it.
_p = r / "events.jsonl"
_lines = [l for l in _p.read_text().splitlines() if '"run.blocked"' not in l]
_lines.append(json.dumps({"event": "run.partial", "ts": "2026-12-10T00:00:01+00:00"}))
_p.write_text("\n".join(_lines) + "\n")
_x = json.loads((r / "runner_exit.json").read_text())
_x["reason"] = "budget_exhausted"
(r / "runner_exit.json").write_text(json.dumps(_x))
st = status(r)
check("F1 read: a retained graceful-partial over the unpaid records flips to failed and shows the rows",
      st["status"] == "failed" and bool(st.get("skip_ledger")), str(st.get("status")))

r, out = _cap14("paid", True)
check("F1 runtime: a PAID debt keeps the grace — WORKFLOW_PARTIAL as before",
      out.startswith("WORKFLOW_PARTIAL"), out[:200])
_pe = [e for e in events(r) if e.get("event") == "run.partial"]
check("F1 finalize: the run.partial line carries the paid rows and the true total",
      bool(_pe) and bool(_pe[0].get("skip_ledger"))
      and _pe[0]["skip_ledger"][0]["pruned"] == "go"
      and _pe[0]["skip_ledger"][0]["ok"] is True
      and _pe[0].get("skip_ledger_rows_total") == 1, str(_pe)[:300])
st = status(r)
check("F1 read: the partial read surfaces the paid rows WITHOUT flipping the verdict",
      st["status"] == "partial" and bool(st.get("skip_ledger")), str(st.get("status")))

# ---------- 15. B1 (HOLD 7572508467): the verdict arm is the ONLY reader ------
# In `_cap14`'s shape every node settles (`never_launched == []`), so the read
# model's all-settled branch recomputes the ledger itself and answers `failed`
# with or without the new `blocked by skip_unvalidated` verdict arm — reviewer
# mutation M7 (arm disabled) leaves this file at TOTAL 0 FAILS 0. The arm is
# what an operator actually reaches: give the capped fan-out a downstream lane
# and the refused close journals `never_launched`, the pending lanes keep the
# all-settled branch out of reach, and only the arm turns the cold read into
# `failed` with the rows. Without it (M7, and origin/main's reader over the same
# bytes) the run reads `interrupted` with no rows — a resumable run whose skip
# debt is silently lost.
r, out = _cap14("debt-pending", False, downstream=True)
b = blocked(r)
check("F1 runtime: the refusal over never-launched lanes journals those lanes on the refusing line",
      bool(b) and b[0].get("never_launched") == ["post", "late"]
      and b[0].get("exhausted_nodes") == ["fo"], str(b)[:300])
st = status(r)
check("F1 read: the pending-lane refused close reads failed WITH the rows via the verdict arm, never interrupted",
      exit_reason(r).startswith("blocked by skip_unvalidated")
      and st["status"] == "failed" and bool(st.get("skip_ledger"))
      and [x.get("pruned") for x in st["skip_ledger"]] == ["go"],
      f"{st.get('status')} {str(st.get('skip_ledger'))[:160]}")

# ---------- 17. est-sy342.131 FU-2/FU-3: each ledger arm stands alone ----------
# The #947 re-review's mutant M5 (delete the flip inside the `run.partial` EVENT
# branch) survived this file: every capped leg carries a `budget_exhausted`
# runner_exit verdict, whose own arm flips — and (FU-3) that arm READ a ledger
# the event branch had computed, so its truth was inherited from the last event
# being run.partial. One leg per arm, each with the other arm unreachable.
def _retain(r, trailing=None, keep_exit=True, reason="budget_exhausted"):
    """Rewrite a debt-refused capped close into retained bytes: drop the
    run.blocked line, write the bare `run.partial` line the pre-law runner
    committed, optionally TRAIL that close with a later event (the runner logs
    `run.resumed` when a closed run is re-driven), and keep / rewrite / delete
    runner_exit.json."""
    _p = r / "events.jsonl"
    _lines = [l for l in _p.read_text().splitlines() if '"run.blocked"' not in l]
    _lines.append(json.dumps({"event": "run.partial", "ts": "2026-12-10T00:00:01+00:00"}))
    if trailing:
        _lines.append(json.dumps({"event": trailing, "ts": "2026-12-10T00:00:02+00:00"}))
    _p.write_text("\n".join(_lines) + "\n")
    _xp = r / "runner_exit.json"
    if keep_exit:
        _x = json.loads(_xp.read_text())
        _x["reason"] = reason
        _xp.write_text(json.dumps(_x))
    else:
        _xp.unlink()
    return r


# FU-2: no exit verdict at all, so the EVENT branch is the only code left that
# can turn this cold read into `failed`. The pending `post`/`late` lanes keep the
# all-settled branch (which recomputes the ledger itself) out of reach.
r = _retain(_cap14("nopid", False, downstream=True)[0], keep_exit=False)
st = status(r)
check("FU-2 read: with NO runner_exit.json the run.partial event branch is the only flip — failed WITH the rows, never partial",
      not (r / "runner_exit.json").exists()
      and events(r)[-1].get("event") == "run.partial"
      and st["status"] == "failed"
      and [x.get("pruned") for x in st.get("skip_ledger") or []] == ["go"],
      f"{st.get('status')} {str(st.get('skip_ledger'))[:160]}")

# FU-3: the verdict arm must COMPUTE what it reads. The pre-fix arm reused
# `_skip_ledger`, which only the event branch above fills, so as soon as any
# event trails the close line (the runner logs `run.resumed` when a closed run
# is re-driven) the arm flipped over an empty ledger and the unpaid debt read
# as a graceful `partial` with no rows at all. Same pending lanes keep the
# all-settled branch out of reach, so nothing else can supply the rows.
r = _retain(_cap14("trailing", False, downstream=True)[0], trailing="run.resumed")
st = status(r)
check("FU-3 read: a budget_exhausted verdict whose run.partial is TRAILED by another event still reads failed WITH the rows (RED at origin/main: the inherited ledger is empty, so the arm answers partial)",
      events(r)[-1].get("event") == "run.resumed"
      and exit_reason(r) == "budget_exhausted"
      and st["status"] == "failed"
      and [x.get("pruned") for x in st.get("skip_ledger") or []] == ["go"],
      f"{st.get('status')} {str(st.get('skip_ledger'))[:160]}")

# ---------- 18. est-sy342.131 FU-6: EOF hygiene for the ledger family ----------
# All three skip-ledger test files shipped from #947 with no trailing newline
# (the re-review's FU-6, "the ledger file still has no trailing newline"). A
# missing final newline is cheap to lose again and costs the next editor a
# spurious `\ No newline at end of file` marker on its diff, so pin the bytes:
# one leg per file, and stripping any of them reds HERE.
for _eof in (Path(__file__).resolve(),
             HERE / "test_skip_ledger_examples_light_sy342_123.py",
             HERE / "test_skip_ledger_examples_heavy_sy342_123.py"):
    _tail = _eof.read_bytes()[-24:]
    check(f"FU-6 EOF: {_eof.name} ends with a trailing newline", _tail.endswith(b"\n"),
          _tail.hex())


# ---- est-sy342.142 item 1 (from #958's FU-6 face): the scratch this test makes,
# this test un-makes. FU-6 fixed only the file it named, so a green run of this
# one still left wf-orcj9-18-1-* in TMPDIR forever, one tree per run, on every machine
# that runs the suite. The leg runs AFTER the removal, so a file that stops
# cleaning reds HERE - the fan42 pattern from that PR, at the acceptance the
# bead asks for.
shutil.rmtree(HOME, ignore_errors=True)
check("FU-6 hygiene: the test's own wf-orcj9-18-1-* scratch is gone at exit",
      not HOME.exists(), str(HOME))

print(f"TOTAL {len(FAILS)} FAILS {len(FAILS)}")
sys.exit(1 if FAILS else 0)
