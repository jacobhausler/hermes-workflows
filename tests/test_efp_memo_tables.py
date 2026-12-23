#!/usr/bin/env python3
"""efp-memo lane — per-spawn fingerprint reads share ONE memo per graph table,
and the scheduler pass shares ONE memo per pass.

The cost (measured, lane report): the runner recomputed every node's effective
fingerprint from scratch — efp re-walks the whole ancestor chain — at every
scheduler pass head (all nodes, on every settle, >=4x/second while any child
is live) and about six times per spawn (write_spawn_record x2, skey_for,
save_node, _stale_spawn_refusal queued side, active_child). On an 8-layer
diamond one unmemoized efp call is milliseconds; a 400-node sweep cost 262 ms
unmemoized vs 1.24 ms with one shared memo.

The fix's law (this pin):
  * the runner's graph table (wf.Run.reload) is a MemoById: it carries its OWN
    efp memo for its whole life. The memo is born with the table and dies with
    it — an amend/reload builds a NEW table and therefore a NEW memo, so no
    read can ever pair a memo with a different table than the one that filled
    it (the efp docstring's sharing law: pure values of one frozen graph).
  * _stale_spawn_refusal's FRESH graph.json re-read is a separate table: it
    gets its own memo scope, structurally never the runner's — a memoized
    queued side must never mask a mid-wait amend (est-byft8).
  * fingerprints are byte-identical memoized or not, on every shape.

Contracts pinned:
  A saving: repeated per-spawn fingerprint reads (skey_for, save_node,
    write_spawn_record, active_child, _stale_spawn_refusal queued side)
    against the SAME table add (near) zero def_hash after the first — a memo
    hit — while an unmemoized read of the same node re-walks the chain. The
    counting (def_hash, never time) is what FAILS on the unmemoized baseline.
    est-043wk: the memo now keeps EVERY un-tainted ancestor value, so the one
    cold read hashes each node of the closure ONCE (16 for this diamond) while
    the classic walk still hashes once per path (364).
  B table lifetime: reload builds a new table with a fresh empty memo; the old
    table keeps its own memo and its own (still consistent) values; a
    plain-dict table carries no memo at all.
  C staleness boundary: with the runner's memo warm on v1 and graph.json
    amended to v2 WITHOUT reload, _stale_spawn_refusal still refuses with the
    exact v1 -> v2 transition — the fresh side never consults the runner's
    memo (had it done so, the cached v1 would have answered and the refusal
    would never fire).
  D purity: memoized efp == unmemoized efp on chains, diamonds, wide fan-in,
    fan-out, when/on_skip defs, after an ancestor amend, and after a reload.

Run: cd tests && python3 test_efp_memo_tables.py
"""
import json, os, shutil, sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
BUILD = HERE.parent
HOME = HERE / "home-efpmemo"
RUNS = HOME / "workflows"
os.environ["HERMES_HOME"] = str(HOME)
os.environ.pop("WF_RUNS_ROOT", None)   # est-2ek.1.762 pin: HERMES_HOME alone is not a sandbox
sys.path.insert(0, str(BUILD))
import wf  # noqa: E402  (in-process: the wired call sites under direct test)

ok = True
def check(label, cond, detail=""):
    global ok
    print(("PASS " if cond else "FAIL ") + label + ("" if cond or not detail else f"  {detail}"))
    ok = ok and bool(cond)

if HOME.exists():
    shutil.rmtree(HOME)
HOME.mkdir(parents=True)
RUNS.mkdir()

wfcommon = wf.wfcommon   # the private instance the runner binds efp from

# The read-count witness: a memo hit adds ZERO def_hash; a re-walk adds one per
# visited node. Counting def_hash (never time) is the non-flaky shape.
_box = [0]
_real_def_hash = wfcommon.def_hash
def _counting(node, rule=wfcommon.FP_RULE_VERSION):
    _box[0] += 1
    return _real_def_hash(node, rule)
wfcommon.def_hash = _counting
def count(fn):
    _box[0] = 0
    fn()
    return _box[0]

def agent(nid, after):
    return {"id": nid, "type": "agent", "goal": f"goal {nid}", "after": list(after)}

def layered(k, depth, offset=0):
    """K-wide fully-connected layers: every node of layer i+1 depends on ALL
    of layer i (the same builder as tests/test_efp_memo_dag.py) — a stack of
    diamonds; the deepest node's cold walk is exponential in depth."""
    nodes, prev = [], []
    for d in range(depth):
        cur = []
        for j in range(k):
            nid = f"n{offset}_{d}_{j}"
            nodes.append(agent(nid, prev))
            cur.append(nid)
        prev = cur
    return nodes

def make_run(name, nodes):
    run = RUNS / name
    (run / "nodes").mkdir(parents=True)
    (run / "graph.json").write_text(json.dumps({"nodes": nodes}, indent=1))
    return run

# ------------------------------------------------- A: the per-spawn saving
nodes = layered(3, 6)                     # 18 nodes; the deepest cold walk = 364 defs
run = make_run("spawn-diamond", nodes)
rs = wf.Run(run)
byid = rs.byid
deepest = rs.nodes[-1]   # the table's OWN def object — what _drive captures

check("A0 the runner's table is a MemoById carrying an empty memo",
      isinstance(byid, dict) and getattr(byid, "fp_memo", None) == {},
      f"byid={type(byid).__name__}")

warm = count(lambda: wf.skey_for(run, byid, deepest))
plain = count(lambda: wf.efp(byid, deepest))     # classic walk, memo=None
check("A1 the first read hashes each ancestor once, the classic walk once per path",
      warm == 16 and plain == 364 and warm < plain,
      f"memo_cold={warm} classic={plain}")

reps = count(lambda: [wf.skey_for(run, byid, deepest) for _ in range(5)])
check("A2 skey_for repeats hit the table memo",
      reps <= 5, f"def_hash={reps}; an unmemoized baseline re-walks ~{warm} per call")

mid = rs.nodes[-2]
commit = {"status": "done", "output": "x"}
c1 = count(lambda: wf.save_node(run, mid, byid, dict(commit)))
c2 = count(lambda: wf.save_node(run, mid, byid, dict(commit)))
check("A3 save_node: the memoized ancestor closure makes commits free",
      c1 <= 2 and c2 <= 2, f"first={c1} repeat={c2}")

lp = run / "logs" / "child.log"
n3 = rs.nodes[-3]
w1 = count(lambda: wf.write_spawn_record(run, n3, byid, None, 1,
                                         ["fake-hermes"], lp, None, "wf:t:n.aaaaaa"))
w2 = count(lambda: wf.write_spawn_record(run, n3, byid, None, 2,
                                         ["fake-hermes"], lp, None, "wf:t:n.bbbbbb"))
check("A4 write_spawn_record: the memoized ancestor closure makes stamps free",
      w1 <= 2 and w2 <= 2, f"first={w1} repeat={w2}")

# active_child: the running record is written DIRECTLY (a write_spawn_record
# call would warm the memo first and hide the cold read). pid=None -> identity
# None, but the efp half of the ONE verification law is checked first — that
# is the counted read. The record's efp is computed WITHOUT the memo (the
# classic walk) so the runner's table memo stays cold for this node.
n4 = rs.nodes[-4]
efp4 = wf.efp(byid, n4)
(run / "nodes" / f"{n4['id']}.json").write_text(json.dumps(
    {"status": "running", "efp": efp4, "fp_rule_version": wfcommon.FP_RULE_VERSION,
     "pid": None, "skey": "wf:t:n4.cccccc", "started": "t", "attempt": 1,
     "log_path": str(lp)}))
ac1 = count(lambda: wf.active_child(run, n4, byid))
ac2 = count(lambda: wf.active_child(run, n4, byid))
check("A5 active_child: the adoption check is a memo hit, repeats too",
      ac1 <= 2 and ac2 <= 2, f"first={ac1} repeat={ac2}")

# _stale_spawn_refusal: the queued side is the table memo; the FRESH side is
# its own scope and walks every call by construction (one call, nothing to
# prune). nodes[-5] is a layer-4 node: one cold walk = 121 defs. Cold: queued
# + fresh = 2 walks; repeat: queued hits, fresh walks = 1. An unmemoized
# queued side makes every repeat 2 walks — the witness.
n5 = rs.nodes[-5]
s1 = count(lambda: wf._stale_spawn_refusal(run, n5, byid))
s2 = count(lambda: wf._stale_spawn_refusal(run, n5, byid))
check("A6 stale-check queued side hits the memo (fresh side walks its own table)",
      s1 == s2 and s1 < plain and s1 > 0, f"first={s1} repeat={s2} classic={plain}")
check("A6b unchanged graph proceeds (no false refusal)",
      wf._stale_spawn_refusal(run, n5, byid) is None)

# --------------------------------------------- B: the memo's table lifetime
old_byid = rs.byid
old_memo = getattr(old_byid, "fp_memo", None)
v1 = wf.efp(old_byid, deepest)
# amend an ANCESTOR (nodes[0] is an ancestor of every node in the diamond)
nodes2 = [dict(n) for n in nodes]
nodes2[0]["goal"] = "AMENDED ancestor"
(run / "graph.json").write_text(json.dumps({"nodes": nodes2}, indent=1))
rs.reload()
new_byid = rs.byid
check("B1 reload builds a NEW table", new_byid is not old_byid)
check("B2 the new table carries a FRESH empty memo (not the old one's)",
      getattr(new_byid, "fp_memo", None) == {} and new_byid.fp_memo is not old_memo,
      f"memo={getattr(new_byid, 'fp_memo', None)}")
v2 = wf.efp(new_byid, new_byid[deepest["id"]])
check("B3 an amended ancestor moves the efp through the new table", v2 != v1,
      f"{v1} -> {v2}")
check("B4 the old table still answers its OWN graph (in-flight consistency)",
      wf.efp(old_byid, deepest) == v1)
check("B5 the old memo kept the old values, untouched by the new table",
      isinstance(old_memo, dict) and old_memo.get((deepest["id"], wfcommon.FP_RULE_VERSION)) == v1
      and len(old_memo) > 0)
_table_memo = getattr(wfcommon, "table_memo", lambda b: None)
check("B6 a plain-dict table carries no memo (classic walk)",
      _table_memo({n["id"]: n for n in nodes}) is None)

# ------------------------------------------- C: the staleness boundary (C)
nodes_c = layered(2, 4)                   # 8 nodes; small walks keep this fast
run_c = make_run("stale-boundary", nodes_c)
rs_c = wf.Run(run_c)
node_c = rs_c.nodes[-1]   # the table's OWN def object
_ = wf.skey_for(run_c, rs_c.byid, node_c)   # warm the runner's memo with v1
check("C1 unchanged graph proceeds", wf._stale_spawn_refusal(run_c, node_c, rs_c.byid) is None)

# the mid-wait amend: graph.json moves; the runner's table (and memo) do NOT
nodes_c2 = [dict(n) for n in nodes_c]
for n in nodes_c2:
    if n["id"] == node_c["id"]:
        n["goal"] = "AMENDED mid-wait"
(run_c / "graph.json").write_text(json.dumps({"nodes": nodes_c2}, indent=1))
ref = wf._stale_spawn_refusal(run_c, node_c, rs_c.byid)
v1c = wf.efp(rs_c.byid, node_c)              # classic on the runner's table = queued value
cur2 = {n["id"]: n for n in nodes_c2}
v2c = wf.efp(cur2, cur2[node_c["id"]])       # the fresh read of the amended graph
check("C2 a warm memo never masks a mid-wait amend",
      isinstance(ref, dict) and ref.get("error_class") == "stale_graph",
      f"ref={ref}")
check("C3 the refusal names the exact v1 -> v2 transition",
      isinstance(ref, dict) and f"efp {v1c} -> {v2c}" in ref.get("error", ""),
      f"v1={v1c} v2={v2c} error={ref.get('error') if isinstance(ref, dict) else None}")

# deleted-node case: the fresh side finds no nid; the queued efp still comes
# from the runner's memo
nodes_c3 = [n for n in nodes_c2 if n["id"] != node_c["id"]]
(run_c / "graph.json").write_text(json.dumps({"nodes": nodes_c3}, indent=1))
ref2 = wf._stale_spawn_refusal(run_c, node_c, rs_c.byid)
check("C4 a deleted node refuses too (queued efp from the memo)",
      isinstance(ref2, dict) and ref2.get("error_class") == "stale_graph"
      and f"queued efp {v1c}" in ref2.get("error", ""),
      f"ref2={ref2}")

# est-sy342.49: the comparison lives in ONE extracted helper behind BOTH
# doors (_stale_spawn_refusal AND the pump's extend-not-kill guard). Pin its
# memo discipline directly: warm runner memo + amended graph.json (no reload)
# -> the why-string names the transition; unchanged graph -> None.
(run_c / "graph.json").write_text(json.dumps({"nodes": nodes_c2}, indent=1))
why = wf._spawn_def_moved(run_c, node_c, rs_c.byid)
check("C5 _spawn_def_moved: warm memo never masks a mid-wait amend (the pump door)",
      isinstance(why, str) and f"efp {v1c} -> {v2c}" in why, f"why={why}")
(run_c / "graph.json").write_text(json.dumps({"nodes": nodes_c}, indent=1))
check("C5b _spawn_def_moved: unchanged graph -> None",
      wf._spawn_def_moved(run_c, node_c, rs_c.byid) is None)

# ------------------------------------------------------- D: purity (shapes)
def purity(node_list, label):
    byid_p = {n["id"]: n for n in node_list}
    memo_p = {}
    bad = [n["id"] for n in node_list
           if wf.efp(byid_p, n) != wf.efp(byid_p, n, memo=memo_p)]
    check(f"D purity: {label}", not bad, f"mismatched: {bad}")

chain = [agent(f"c{i}", [f"c{i-1}"] if i else []) for i in range(20)]
purity(chain, "chain (20 nodes)")
purity(layered(3, 6), "diamond (3-wide, 6 layers)")
fanin = [agent("src", [])]
fanin += [agent(f"f{i}", ["src"]) for i in range(8)]
fanin += [agent("sink", [f"f{i}" for i in range(8)])]
purity(fanin, "wide fan-in (8 parents)")
fanout = [agent("root", [])]
fanout += [agent(f"k{i}", ["root"]) for i in range(8)]
purity(fanout, "fan-out (8 children)")
gate_graph = chain[:2] + [{"id": "g1", "type": "gate", "question": "q?",
                           "options": ["a", "b"], "when": "c1.output == 'a'",
                           "on_skip": "prune", "after": ["c1"]}]
purity(gate_graph, "when/on_skip gate def")

# purity after an amend that changes an ANCESTOR, and after the reload
run_d = make_run("amend-purity", nodes)
rs_d = wf.Run(run_d)
v_before = {n["id"]: wf.efp(rs_d.byid, n) for n in rs_d.nodes}
nodes_d2 = [dict(n) for n in nodes]
nodes_d2[0]["goal"] = "AMENDED ancestor"
(run_d / "graph.json").write_text(json.dumps({"nodes": nodes_d2}, indent=1))
rs_d.reload()
v_after = {n["id"]: wf.efp(rs_d.byid, n) for n in rs_d.nodes}
# The amended node AND everything below it move; its layer-0 SIBLINGS have no
# ancestors and stand still — the amend reaches exactly the after-closure.
_sibs = {nodes[1]["id"], nodes[2]["id"]}
check("D an ancestor amend moves the after-closure, siblings stand",
      all((v_after[i] != v_before[i]) == (i not in _sibs) for i in v_before),
      f"wrong movers: {[i for i in v_before if (v_after[i] != v_before[i]) == (i in _sibs)]}")
purity(rs_d.nodes, "post-reload table (amended graph)")

wfcommon.def_hash = _real_def_hash
sys.exit(0 if ok else 1)