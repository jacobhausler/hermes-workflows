"""#459 G6 (est-xgop6): the meta.<node>.<key> record atom is refused LOUD at the
door, and namespaces in lockstep through the include pass.

Acceptance 2 + 3 in code: an unknown node id, a non-record key (`output` — the
no-promotion law), and a key-less shape each get their OWN typed validate error
on BOTH author surfaces (`when` and `inputs`); the accepting shapes validate
clean; a node literally named `meta` keeps its output-ref meaning (the middle
segment's node-membership is the whole disambiguation, shared by one parser);
and the include rewrite maps the atom's NODE segment — never the head word —
so shelf refs and parent refs namespace in lockstep with the other id-ref
surfaces. The validator and the runtime classify through the same
parse_meta_ref: this file's refusals and the runner's resolutions can never
disagree on which surface a ref took.

Run: python3 tests/test_g6_meta_ref_door_xgop6.py
"""
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
import wfcommon as W  # noqa: E402

fails = total = 0
def check(name, cond, detail=""):
    global total, fails
    total += 1
    print(("PASS " if cond else "FAIL ") + name + (f" :: {str(detail)[:300]}" if detail and not cond else ""))
    if not cond:
        fails += 1


BASE = [{"id": "gen", "type": "agent", "goal": "g", "model": "model-A"},
        {"id": "sib", "type": "agent", "goal": "g2"},
        {"id": "c", "type": "agent", "goal": "g3", "after": ["gen"]}]

def errs_for(mut=lambda nodes: None):
    nodes = [dict(n) for n in BASE]
    mut(nodes)
    return W.validate_graph_errors({"nodes": nodes})

def hits(errs, nid, field):
    return [e["msg"] for e in errs if e["node"] == nid and e["field"] == field]


# --- baseline: the probes below are the only defects in play ------------------------
check("baseline graph validates clean", errs_for() == [], str(errs_for()))

# --- ACCEPTING shapes: clean on both surfaces ---------------------------------------
def ok_all(nodes):
    nodes[2]["when"] = "meta.gen.served_model == 'model-B'"
    nodes[2]["inputs"] = ["meta.gen.status", "meta.gen.metrics.model", "gen.goal"]
check("valid atom validates clean on both surfaces", errs_for(ok_all) == [], str(errs_for(ok_all)))
def ok_closed(nodes):
    nodes[2]["when"] = "meta.gen.status == 'done' and meta.gen.attempts >= 1"
check("the closed served set reads as intended (status/attempts/ms/metrics family)",
      errs_for(ok_closed) == [], str(errs_for(ok_closed)))

# --- typed refusals: the `when` surface ----------------------------------------------
def w(expr):
    return [m for m in hits(errs_for(lambda ns: ns[2].__setitem__("when", expr)), "c", "when")]

check("when: unknown node id names the ancestry defect",
      any("ancestry" in m for m in w("meta.nosuch.served_model == 'x'")),
      str(w("meta.nosuch.served_model == 'x'")))
check("when: a non-ancestor (sibling) node segment is refused",
      any("ancestry" in m for m in w("meta.sib.served_model == 'x'")), str(w("meta.sib.served_model == 'x'")))
check("when: `output` is refused as an unserved key (no output promotion)",
      any("served record key" in m and "output" in m for m in w("meta.gen.output == None")),
      str(w("meta.gen.output == None")))
check("when: a key-less atom shape is refused by name",
      any("meta.<node>.<key>" in m for m in w("meta.gen == None")), str(w("meta.gen == None")))
check("when: the bare head word is refused by name",
      any("meta.<node>.<key>" in m for m in w("meta == None")), str(w("meta == None")))
check("when: ghost node + bad key reports the ancestry defect first (one row, no pile-on)",
      len(w("meta.nosuch.output == None")) == 1 and
      any("ancestry" in m for m in w("meta.nosuch.output == None")),
      str(w("meta.nosuch.output == None")))

# --- typed refusals: the `inputs` surface ---------------------------------------------
def i(nodes_ref):
    return [m for m in hits(errs_for(lambda ns: ns[2].__setitem__("inputs", [nodes_ref])), "c", "inputs")]

check("inputs: unknown node id names the ancestry defect",
      any("ancestry" in m for m in i("meta.nosuch.served_model")), str(i("meta.nosuch.served_model")))
check("inputs: sibling node segment refused",
      any("ancestry" in m for m in i("meta.sib.served_model")), str(i("meta.sib.served_model")))
check("inputs: `output` refused as an unserved key",
      any("served record key" in m and "output" in m for m in i("meta.gen.output")), str(i("meta.gen.output")))
check("inputs: key-less atom shape refused by name (not the old head-word complaint)",
      any("meta.<node>.<key>" in m for m in i("meta.gen")), str(i("meta.gen")))
check("inputs: a dotted continuation under a served key is not re-litigated",
      i("meta.gen.metrics.model") == [], str(i("meta.gen.metrics.model")))
# est-sy342.104 (PR #923 re-fix, hold 7557515997): `route_challenge` is NOT served.
# The commit-with-note key is written only when a challenge fires, while the served
# set's contract is "stamped, null when there is no evidence" — an explicit
# `inputs:` ref to it would hard-fail AFTER the producer spent its turn, where the
# door refused at authoring time. F1 is a read-model ask, not a when/inputs ask.
check("when: `route_challenge` refused as an unserved key (challenge rides the read model)",
      any("served record key" in m and "route_challenge" in m
          for m in w("meta.gen.route_challenge == None")),
      str(w("meta.gen.route_challenge == None")))
check("inputs: `route_challenge` refused as an unserved key (main's typed refusal, unchanged)",
      any("served record key" in m and "route_challenge" in m
          for m in i("meta.gen.route_challenge")),
      str(i("meta.gen.route_challenge")))
check("inputs: an ordinary ref keeps its pre-atom head rule (head `meta` with no such node)",
      any("head 'meta'" in m for m in i("meta.field.sub")), str(i("meta.field.sub")))

# --- precedence: a node literally named `meta ----------------------------------------
PN = [{"id": "meta", "type": "agent", "goal": "g"},
      {"id": "c", "type": "agent", "goal": "g2", "after": ["meta"],
       "inputs": ["meta.field", "meta.meta.status"]}]
check("a node named `meta` keeps `meta.field` as output AND accepts meta.meta.<key> as the atom "
      "(middle-segment membership is the whole disambiguation)",
      W.validate_graph_errors({"nodes": [dict(n) for n in PN]}) == [],
      str(W.validate_graph_errors({"nodes": PN})))
check("parser law: atom only when the middle segment names a node",
      W.parse_meta_ref("meta.meta.status", {"meta"}) == ("meta", "status")
      and W.parse_meta_ref("meta.field.sub", {"meta"}) is None
      and W.parse_meta_ref("meta", {"meta"}) is None
      and W.parse_meta_ref("x.meta.status", {"meta"}) is None)

# --- runtime enforcement of the served set (mutated graph.json cannot promote) --------
import json, tempfile  # noqa: E402
with tempfile.TemporaryDirectory() as td:
    r = Path(td); (r / "nodes").mkdir()
    byid = {"gen": {"id": "gen", "type": "agent", "goal": "g"}}
    (r / "nodes" / "gen.json").write_text(json.dumps(
        {"status": "done", "output": {"x": 1}, "served_model": "m",
         "efp": W.efp(byid, byid["gen"]), "fp_rule_version": W.FP_RULE_VERSION}))
    check("meta_read serves a committed stamp",
          W.meta_read(r, byid, "gen", ["served_model"]) == "m")
    check("meta_read refuses an UNSERVED key even mid-run (door guards authors; this guards bytes)",
          W.meta_read(r, byid, "gen", ["output"], missing="ABSENT") == "ABSENT")
    check("meta_read: a null-valued served key reads null (legitimately-null law)",
          W.meta_read(r, byid, "gen", ["status"]) == "done")
    (r / "nodes" / "gen.json").write_text(json.dumps(
        {"status": "done", "output": {"x": 1}, "served_model": None,
         "efp": W.efp(byid, byid["gen"]), "fp_rule_version": W.FP_RULE_VERSION}))
    check("meta_read: a served key the record stamped as null reads null, not absence "
          "(resolve_ref's legitimately-null law; a key the real commit never wrote is "
          "the absence — pinned in the runtime test)",
          W.meta_read(r, byid, "gen", ["served_model"], missing="ABSENT") is None)

# --- include pass: the atom namespaces its NODE segment in lockstep --------------------
LIB = {"nodes": [{"id": "inner", "type": "agent", "goal": "g"},
                 {"id": "tail", "type": "agent", "goal": "t", "after": ["inner"],
                  "inputs": ["meta.inner.served_model"],
                  "when": "meta.inner.served_model == 'model-B'"}]}
reader = lambda name: LIB
exp, _notes = W.expand_includes({"nodes": [{"id": "p", "type": "agent", "goal": "p"}],
                                 "include": [{"as": "lib", "use": "lib"}]}, reader)
tail = next(n for n in exp["nodes"] if n["id"] == "lib__tail")
check("child-pass lockstep: inputs atom rewrites the node segment, never the head word",
      tail["inputs"] == ["meta.lib__inner.served_model"], str(tail))
check("child-pass lockstep: when atom rewrites the node segment too",
      "meta.lib__inner.served_model" in tail["when"] and "out." not in tail["when"], str(tail))

# parent site: a meta atom naming the exported public name maps to the namespaced id
LIE = {"nodes": [{"id": "inner", "type": "agent", "goal": "g"},
                 {"id": "tail", "type": "agent", "goal": "t", "after": ["inner"]}]}
gpar = {"nodes": [{"id": "p", "type": "agent", "goal": "p", "after": ["lib__tail"],
                   "inputs": ["meta.pub.served_model"]}],
        "include": [{"as": "lib", "use": "lie", "exports": {"inner": "pub"}}]}
expp, _ = W.expand_includes(gpar, lambda name: LIE if name == "lie" else LIB)
pn = next(n for n in expp["nodes"] if n["id"] == "p")
check("parent-site lockstep: an exported public name inside an atom maps to the namespaced id",
      pn["inputs"] == ["meta.lib__inner.served_model"], str(pn))
gbare = {"nodes": [{"id": "p", "type": "agent", "goal": "p", "after": ["lib__tail"],
                    "inputs": ["meta.inner.served_model"]}],
         "include": [{"as": "lib", "use": "lie"}]}
try:
    W.expand_includes(gbare, lambda name: LIE if name == "lie" else LIB)
    bare_refused = False
    msg = ""
except ValueError as e:
    bare_refused = "bare inner id" in str(e)
    msg = str(e)
check("parent-site: a bare inner id inside an atom is the same named refusal as any other surface",
      bare_refused, msg)

# --- existing-graph safety: meta-headed output refs keep their old meaning -------------
OLD = [{"id": "meta", "type": "agent", "goal": "g"},
       {"id": "c", "type": "agent", "goal": "g2", "after": ["meta"], "inputs": ["meta.data.k"]}]
check("forward-only: a 3-part ref on a node named `meta` whose middle segment is NOT a node "
      "still reads as the pre-atom output ref (clean validate)",
      W.validate_graph_errors({"nodes": [dict(n) for n in OLD]}) == [],
      str(W.validate_graph_errors({"nodes": OLD})))

# --- when_expr_ok grammar hint mentions the atom ---------------------------------------
check("the refusal hint teaches the atom (parse-only leg)",
      "meta.<node>" in (W.when_expr_ok("out.a.b ==" ) or ""), str(W.when_expr_ok("out.a.b ==")))

if fails:
    print(f"{fails}/{total} FAILED")
    sys.exit(1)
print(f"{total}/{total} passed")
