#!/usr/bin/env python3
"""Skip-ledger census (est-orcj9.18.1, PR #927 blast-radius item).

Read-only census of every graph that would NEWLY READ FAILED under the run.done
skip ledger: a node that carries a `when`, committed its OWN false-predicate
skip on the prune arm, and is an ancestor (over after-edges) of a DONE node
owes an `alternate_validation` naming a node that went done in the SAME run, or
an explicit `skip_ok: true`, else the run closes FAILED typed `skip_unvalidated`
(wfcommon.skip_ledger; wf.py run.finalize).

Two finding classes:
  * MATERIALISED — a run dir whose committed node records show the debt fired
    (a node skipped by its own false `when` — never an all-deps cascade, never
    an on_fail catch — with a DONE consumer over after-edges, and no author
    key). Cold-reading such a run now yields the ledger gap; a retained run of
    this shape flips done -> failed.
  * AT_RISK — static shape only: a when-guarded node whose after-children can
    SURVIVE its own pruning (each has at least one parent outside the arm's
    subtree, or the guard rides `on_skip: pass`, where children never cascade),
    with neither author key. Whether the debt fires depends on the predicate at
    run time; the graph carries no declaration to catch it. Complementary
    branch PAIRS (ship-arm / hold-arm rejoining at a sink) are the common
    shape; the PR teaches the cross-named pair in branch-on-verdict.json.

Usage:
  python3 scripts/skip_ledger_census.py [--run-dir ROOT ...] [--graph FILE ...]

`--run-dir` roots scan `<root>/*/graph.json` (each entry a run dir, filtered to
directories) against their committed `nodes/*.json` records; `--graph` files
are audited statically. Defaults: the repo's examples/ tree. Nothing is
written; exit 0. Prints one JSON line per finding plus a TOTAL trailer.
"""
import argparse
import json
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent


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
    return ns if isinstance(ns, list) else []


def _consumers(nodes):
    cons = {}
    ids = {n.get("id") for n in nodes if isinstance(n.get("id"), str)}
    for n in nodes:
        nid = n.get("id")
        if not isinstance(nid, str):
            continue
        for a in n.get("after") or []:
            if a in ids:
                cons.setdefault(a, set()).add(nid)
    return cons


def _subtree(cons, root):
    """Everything reachable over after-edges from root (root inclusive)."""
    out, seen, stack = set(), {root}, [root]
    while stack:
        for c in cons.get(stack.pop(), ()):
            if c not in seen:
                seen.add(c)
                stack.append(c)
    return seen


def _declared(n):
    return n.get("skip_ok") is True or isinstance(n.get("alternate_validation"), str)


def audit(g, states=None):
    """states: {id: status} from committed records, or None (static shape)."""
    nodes = _nodes(g)
    cons = _consumers(nodes)
    byid = {n["id"]: n for n in nodes if isinstance(n.get("id"), str)}
    rows = []
    for nid, n in sorted(byid.items()):
        if n.get("when") is None or _declared(n):
            continue
        if states is not None:
            r = states.get(nid)
            if not isinstance(r, dict) or r.get("status") != "skipped":
                continue                       # never skipped here
            out = r.get("output")
            if isinstance(out, dict) and out.get("skipped") in ("all deps pruned", "on_fail"):
                continue                       # cascade / caught death: predicate never fired
            green = sorted(c for c in _subtree(cons, nid) - {nid}
                           if (states.get(c) or {}).get("status") == "done")
            if green:
                rows.append({"node": nid, "class": "MATERIALISED", "consumers": green})
            continue
        # static: would a false predicate strand a live consumer?
        arm = _subtree(cons, nid)
        pas = n.get("on_skip") == "pass"
        survivors = []
        for c in sorted(cons.get(nid, ())):
            parents = [p for p, m in byid.items() if c in (m.get("after") or [])]
            # survives if it has a parent outside the pruned arm (pass never cascades)
            if pas or any(p not in arm for p in parents):
                survivors.append(c)
        if survivors:
            rows.append({"node": nid, "class": "AT_RISK", "consumers": survivors})
    return rows


def run_dir_states(run_dir):
    st = {}
    try:
        for f in sorted((Path(run_dir) / "nodes").glob("*.json")):
            r = _load(f)
            if isinstance(r, dict) and isinstance(r.get("status"), str):
                st[f.stem] = r
    except OSError:
        pass
    return st


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--run-dir", nargs="+", action="extend", default=[],
                    help="root scanned for run dirs (a dir holding graph.json)")
    ap.add_argument("--graph", nargs="+", action="extend", default=[],
                    help="graph file(s), static audit")
    a = ap.parse_args()
    findings = []
    graphs = [Path(p) for p in a.graph] or sorted((REPO / "examples").rglob("*.json"))
    for g in graphs:
        data = _load(g)
        if data is None:
            continue
        for row in audit(data, states=None):
            findings.append({"path": str(g), "kind": "static", **row})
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
            for row in audit(data, states=run_dir_states(rd)):
                findings.append({"path": str(gj), "kind": "run-dir", **row})
    for f in findings:
        print(json.dumps(f, sort_keys=True))
    mat = sum(1 for f in findings if f["class"] == "MATERIALISED")
    print(f"TOTAL {len(findings)}  MATERIALISED {mat}  AT_RISK {len(findings) - mat}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
