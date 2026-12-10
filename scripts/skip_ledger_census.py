#!/usr/bin/env python3
"""Skip-ledger census (est-orcj9.18.1, PR #927 blast-radius item).

Read-only census of every graph that would NEWLY READ FAILED under the run.done
skip ledger. ONE TRUTH: this script holds no cascade logic of its own — the
static leg prunes each undeclared when-guarded arm head ALONE through the
engine's own `wfcommon.prune_states` and reports every after-descendant that
survives (would run, could go done); the run-dir leg feeds committed
`nodes/*.json` statuses to the exact function the runner and the read model
call, `wfcommon.skip_ledger`, and reports its not-ok rows.

Two finding classes:
  * AT_RISK — static shape only: a `when`-guarded gate|agent on the prune arm
    (never `on_skip: pass` — the pass arm commits green itself and can never
    owe) with neither `alternate_validation` nor `skip_ok`, whose pruning
    leaves a transitive after-descendant alive. Whether the debt MATERIALISES
    depends on the predicate at run time; the graph carries no declaration.
    Complementary branch PAIRS (ship-arm / hold-arm rejoining at a sink) are
    the common shape; the PR teaches the cross-named pair in
    examples/basics/branch-on-verdict.json. A guard whose arm cascade-dies
    entirely but that a `rework` loop below RE-ENTERS (a reviewer whose
    `rework.to` names the guard or a node at/above it) is AT_RISK too — on a
    re-pass the guard re-evaluates while that reviewer's prior-round `done`
    commit stands, so the debt materialises at runtime; those rows carry
    `rework` (the looping reviewer ids) beside `consumers` (est-sy342.123
    FU-A).
  * MATERIALISED — a run dir whose committed node records show the debt fired
    (the ledger's own not-ok row). Cold-reading such a run flips done -> failed.

Usage:
  python3 scripts/skip_ledger_census.py [--run-dir ROOT ...] [--graph FILE ...]

`--run-dir` roots scan `<root>/*/graph.json` (each entry a run dir, filtered to
directories) against their committed `nodes/*.json` records; `--graph` files
are audited statically. Defaults: the repo's examples/ tree. Nothing is
written; exit 0. Prints one JSON line per finding plus a TOTAL trailer; graphs
carrying node types outside {agent, gate, echo, join} also print a
`non_core_node_types` disclosure line (those types are outside this census —
informational, not counted in TOTAL).
"""
import argparse
import json
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO))
import wfcommon  # noqa: E402  (one truth: the ledger's own cascade + ledger)


def _load(p):
    try:
        d = json.loads(Path(p).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    # shelf rows wrap the graph under "graph" (a meta+graph record); run
    # graphs and plain examples carry "nodes" at top level. Both are graphs
    # for census purposes — reading only the bare shape misses the shelf class.
    if isinstance(d, dict) and "nodes" not in d and isinstance(d.get("graph"), dict):
        return d["graph"]
    return d


def _nodes(g):
    if not isinstance(g, dict):
        return []
    ns = g.get("nodes")
    return [n for n in ns if isinstance(n, dict) and isinstance(n.get("id"), str)] \
        if isinstance(ns, list) else []


def _declared(n):
    return n.get("skip_ok") is True or isinstance(n.get("alternate_validation"), str)


def _descendants(consumers, root):
    """Everything reachable over after-edges from root (root inclusive)."""
    out, stack = {root}, [root]
    while stack:
        for c in consumers.get(stack.pop()) or []:
            if c not in out:
                out.add(c)
                stack.append(c)
    return out


def _consumers_map(nodes):
    ids = {n["id"] for n in nodes}
    cons = {}
    for n in nodes:
        for a in n.get("after") or []:
            if a in ids:
                cons.setdefault(a, set()).add(n["id"])
    return cons


def audit_static(g):
    """(rows, non_core_node_types): prune each undeclared arm head ALONE through
    wfcommon.prune_states (the engine's own cascade, on_fail fallbacks included)
    and report transitive survivors. Sorted by node id — TOTAL order."""
    nodes = _nodes(g)
    ids = {n["id"] for n in nodes}
    cons = _consumers_map(nodes)
    byid = {n["id"]: n for n in nodes}
    non_core = sorted({str(n.get("type")) for n in nodes
                       if n.get("type") not in ("agent", "gate", "echo", "join")})
    rows = []
    for n in sorted(nodes, key=lambda n: n["id"]):
        if n.get("when") is None or n.get("type") not in ("gate", "agent") \
                or _declared(n):
            continue
        if str(n.get("on_skip", "prune")).lower() == "pass":
            continue   # the pass arm commits green itself — it can never owe
        states = {i: "pending" for i in ids}
        states[n["id"]] = "skipped"
        wfcommon.prune_states(nodes, states)
        surv = sorted(c for c in _descendants(cons, n["id"]) - {n["id"]}
                      if states.get(c) != "skipped")
        if surv:
            rows.append({"node": n["id"], "class": "AT_RISK", "consumers": surv})
            continue
        # est-sy342.123 FU-A: REWORK-REACHABLE guards. The cascade above prices
        # only the first pass — it kills the guard's whole arm, survivors none.
        # A reviewer below the guard whose `rework.to` loops back to the guard
        # or above it re-enters the guard on a later pass: the guard is
        # re-evaluated while the reviewer's PRIOR-round `done` commit stands, so
        # the arm goes green-over-skipped at runtime and the ledger closes the
        # run FAILED skip_unvalidated (the #927 re-review's FS/SC shape). Same
        # AT_RISK class; the looping reviewers are the would-be green consumers.
        d_excl = _descendants(cons, n["id"]) - {n["id"]}
        rw = sorted(k for k in d_excl
                    if isinstance(byid[k].get("rework"), dict)
                    and byid[k]["rework"].get("to") not in d_excl)
        if rw:
            rows.append({"node": n["id"], "class": "AT_RISK", "consumers": rw,
                         "rework": rw})
    return rows, non_core


def audit_run_dir(g, recs):
    """The engine's own ledger over the committed records: every not-ok row is a
    materialised debt (skip_ledger itself filters cascade and on_fail-catch
    skips — no second derivation here)."""
    nodes = _nodes(g)
    states = {n["id"]: (recs.get(n["id"]) or {}).get("status", "pending")
              for n in nodes}
    sl = wfcommon.skip_ledger(nodes, states, lambda c: recs.get(c) or {})
    rows = []
    for r in sl["rows"]:
        if not r["ok"]:
            row = {"node": r["pruned"], "class": "MATERIALISED",
                   "consumers": r["consumers"]}
            if r.get("alt_missing"):
                row["alt_missing"] = r["alt_missing"]
            rows.append(row)
    return rows


def run_dir_records(run_dir):
    recs = {}
    try:
        for f in sorted((Path(run_dir) / "nodes").glob("*.json")):
            r = _load(f)
            if isinstance(r, dict) and isinstance(r.get("status"), str):
                recs[f.stem] = r
    except OSError:
        pass
    return recs


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--run-dir", nargs="+", action="extend", default=[],
                    help="root scanned for run dirs (a dir holding graph.json)")
    ap.add_argument("--graph", nargs="+", action="extend", default=[],
                    help="graph file(s), static audit")
    a = ap.parse_args()
    findings, disclosures = [], []
    graphs = [Path(p) for p in a.graph] or sorted((REPO / "examples").rglob("*.json"))
    for g in graphs:
        data = _load(g)
        if data is None:
            continue
        rows, non_core = audit_static(data)
        for row in rows:
            findings.append({"path": str(g), "kind": "static", **row})
        if non_core:
            disclosures.append({"path": str(g), "non_core_node_types": non_core})
    for root in a.run_dir:
        root = Path(root)
        if not root.is_dir():
            print(f"skip (no such dir): {root}", file=sys.stderr)
            continue
        for gj in sorted(root.glob("*/graph.json")):
            rd = gj.parent
            if not rd.is_dir():
                continue
            data = _load(gj)
            if data is None:
                continue
            for row in audit_run_dir(data, run_dir_records(rd)):
                findings.append({"path": str(gj), "kind": "run-dir", **row})
    for f in findings + disclosures:
        print(json.dumps(f, sort_keys=True))
    mat = sum(1 for f in findings if f["class"] == "MATERIALISED")
    print(f"TOTAL {len(findings)}  MATERIALISED {mat}  AT_RISK {len(findings) - mat}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
