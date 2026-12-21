#!/usr/bin/env python3
"""Composite graphs: include[].after, rework.to lockstep, seeded bead_close, node-cap knob.

est-h2pna acceptance:
  (0) rework.to is namespaced inside included subtrees and rewritten at parent ref
      sites (a shelf row with a bonded rework loop composes at all);
  (a) parent node A + include X after [A]: X's roots carry after [A]; at runtime
      X's first node commits only after A commits;
  (b) two includes chained (Y after [X__closeout]);
  (c) unknown ref, self-subtree ref, malformed list each refused pre-write with
      an errors[] row naming include:<alias>;
  (d) absent `after` = byte-identical expansion (frozen golden);
  (e) seeded bead_close renders and the runner's read-back probes the seeded id;
      unbound key refused fail-closed; run_context map mode renders direct
      from= launches too;
  (f) WORKFLOW_INCLUDE_NODES_MAX clamps to [64, 1024], default stays 256, and the
      refusal text carries the effective value;
  (g) review-225 follow-up pins: rendered bead_close shape refusals, direct
      from= unbound bead_close refusal + _run_contract_refer_keys scan, parent
      rework.to exported public name, non-library graph= bead_close render.
"""
import importlib.util, json, os, sys, tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
BUILD = HERE.parent
HOME = Path(tempfile.mkdtemp(prefix="wf-inc-after-"))
os.environ["HERMES_HOME"] = str(HOME)
os.environ["WF_RUNS_ROOT"] = str(HOME / "runs")
os.environ["HERMES_WF_HERMES_BIN"] = str(BUILD / "tests" / "fake")
spec = importlib.util.spec_from_file_location("hw_door_inc_after", BUILD / "__init__.py")
hw = importlib.util.module_from_spec(spec)
spec.loader.exec_module(hw)
sys.path.insert(0, str(HERE))
import wf_test_isolation as _iso71
_iso71.install(hw)

ok = True
_nchecks = 0


def check(label, cond, detail=""):
    global ok, _nchecks
    _nchecks += 1
    print(("PASS " if cond else "FAIL ") + label + ("" if cond or not detail else f"  {detail}"))
    ok = ok and bool(cond)


def call(**a):
    return json.loads(hw.handle(a))


ROOT = Path(os.environ["WF_RUNS_ROOT"])
LIB = ROOT / "library"
LIB.mkdir(parents=True, exist_ok=True)


def dirs():
    return set(p.name for p in ROOT.glob("*")) if ROOT.exists() else set()


def put_lib(name, entry):
    (LIB / f"{name}.json").write_text(json.dumps(entry))


# ---------- library fixtures ------------------------------------------------
put_lib("alib", {"name": "alib", "nodes": [
    {"id": "root", "type": "echo", "output": "x-root"},
    {"id": "closeout", "type": "echo", "after": ["root"], "output": "x-close"}]})
put_lib("ylib", {"name": "ylib", "nodes": [
    {"id": "yroot", "type": "echo", "output": "y-root"}]})
# shelf-shaped rework rows (bead-verify-close / estate-bead-crew shape)
put_lib("rw-vc", {"name": "rw-vc", "nodes": [
    {"id": "verify", "type": "agent", "goal": "verify {run.BEAD}"},
    {"id": "fixer", "type": "agent", "after": ["verify"], "goal": "fix {run.BEAD}"},
    {"id": "closeout", "type": "agent", "after": ["fixer"], "goal": "close {run.BEAD}",
     "rework": {"to": "fixer", "max_iters": 2}}]})
put_lib("rw-crew", {"name": "rw-crew", "nodes": [
    {"id": "orders", "type": "agent", "goal": "orders {run.BEAD}"},
    {"id": "beadworker", "type": "agent", "after": ["orders"], "goal": "work {run.BEAD}"},
    {"id": "verify", "type": "agent", "after": ["beadworker"], "goal": "verify {run.BEAD}"},
    {"id": "fixer", "type": "agent", "after": ["verify"], "goal": "fix {run.BEAD}"},
    {"id": "closeout", "type": "agent", "after": ["fixer"], "goal": "close {run.BEAD}",
     "rework": {"to": "fixer", "max_iters": 2}}]})
put_lib("bc-seeded", {"name": "bc-seeded", "nodes": [
    {"id": "rec", "type": "agent",
     "goal": 'CLOSE-CLAIM {"result":"done","note":"seeded bead closed"} post the verdict',
     "bead_close": {"store": "{run.STORE}", "id": "{run.BEAD}", "actor": "{run.ACTOR}"}}]})

# ---------- (0) rework.to lockstep ------------------------------------------
for alias, use, seed_bead in (("vc", "rw-vc", "est-rwvc1"), ("crew", "rw-crew", "est-rwcrew1")):
    r = call(action="validate", graph={
        "name": f"rw-{alias}", "include": [{"as": alias, "use": use, "seeds": {"BEAD": seed_bead}}],
        "nodes": []})
    check(f"(0) include of {use} (rework loop) validates",
          r.get("ok") is True, json.dumps(r)[:400])
    # expand pure and read rework.to directly
    exp, _notes = hw._common.expand_includes(
        {"name": f"rw-{alias}", "include": [{"as": alias, "use": use, "seeds": {"BEAD": seed_bead}}],
         "nodes": []},
        lambda n: json.loads((LIB / f"{n}.json").read_text()))
    byid = {n["id"]: n for n in exp["nodes"]}
    check(f"(0) {use} rework.to namespaced to {alias}__fixer",
          byid[f"{alias}__closeout"].get("rework", {}).get("to") == f"{alias}__fixer",
          json.dumps(byid.get(f"{alias}__closeout")))

# ---------- (d) absent after = byte-identical expansion ---------------------
GOLDEN = ('{"name":"golden","nodes":[{"id":"p","output":"p","type":"echo"},'
          '{"id":"x__root","output":"r","type":"echo"},'
          '{"after":["x__root"],"goal":"g","id":"x__tail","type":"agent"}]}')
put_lib("plainlib", {"name": "plainlib", "nodes": [
    {"id": "root", "type": "echo", "output": "r"},
    {"id": "tail", "type": "agent", "after": ["root"], "goal": "g"}]})
exp, _ = hw._common.expand_includes(
    {"name": "golden", "include": [{"as": "x", "use": "plainlib", "seeds": {"K": "v"}}],
     "nodes": [{"id": "p", "type": "echo", "output": "p"}]},
    lambda n: json.loads((LIB / f"{n}.json").read_text()))
check("(d) absent `after` is byte-identical to the frozen golden expansion",
      json.dumps(exp, sort_keys=True, separators=(",", ":")) == GOLDEN,
      json.dumps(exp, sort_keys=True, separators=(",", ":")))

# ---------- (a) parent node A + include X after [A] -------------------------
r = call(action="run", graph={
    "name": "inc-after-a",
    "nodes": [{"id": "A", "type": "agent", "goal": "say A done"}],
    "include": [{"as": "x", "use": "alib", "after": ["A"]}]})
rid = r.get("run_id")
check("(a) include after [A] launches", bool(rid), json.dumps(r)[:400])
if rid:
    rd = ROOT / rid
    g = json.loads((rd / "graph.json").read_text())
    byid = {n["id"]: n for n in g["nodes"]}
    check("(a) X root carries after [A] in graph.json",
          byid["x__root"].get("after") == ["A"], json.dumps(byid.get("x__root")))
    check("(a) X non-root keeps its internal after",
          byid["x__closeout"].get("after") == ["x__root"],
          json.dumps(byid.get("x__closeout")))
    meta = json.loads((rd / "run.json").read_text())
    check("(a) run.json includes provenance records after",
          meta.get("includes", [{}])[0].get("after") == ["A"],
          json.dumps(meta.get("includes")))
    st = call(action="wait", run_id=rid, timeout=90)
    check("(a) include-after run reaches done", st.get("status") == "done",
          json.dumps(st)[:300])
    ev = [json.loads(l) for l in (rd / "events.jsonl").read_text().splitlines() if l.strip()]
    done_order = [e.get("node") for e in ev
                  if e.get("event") in ("node.done", "node.finished")]
    check("(a) runtime: A commits before X's first node",
          "A" in done_order and "x__root" in done_order
          and done_order.index("A") < done_order.index("x__root"),
          json.dumps(done_order))
    call(action="stop", run_id=rid)

# ---------- (b) two includes chained Y after [X__closeout] ------------------
r = call(action="run", graph={
    "name": "inc-after-chain",
    "nodes": [],
    "include": [{"as": "x", "use": "alib"},
                {"as": "y", "use": "ylib", "after": ["x__closeout"]}]})
rid = r.get("run_id")
check("(b) chained includes launch", bool(rid), json.dumps(r)[:400])
if rid:
    rd = ROOT / rid
    g = json.loads((rd / "graph.json").read_text())
    byid = {n["id"]: n for n in g["nodes"]}
    check("(b) Y root carries after [x__closeout]",
          byid["y__yroot"].get("after") == ["x__closeout"],
          json.dumps(byid.get("y__yroot")))
    st = call(action="wait", run_id=rid, timeout=90)
    check("(b) chained run reaches done", st.get("status") == "done",
          json.dumps(st)[:300])
    ev = [json.loads(l) for l in (rd / "events.jsonl").read_text().splitlines() if l.strip()]
    done_order = [e.get("node") for e in ev if e.get("event") == "node.done"]
    check("(b) runtime: X closeout commits before Y's first node",
          "x__closeout" in done_order and "y__yroot" in done_order
          and done_order.index("x__closeout") < done_order.index("y__yroot"),
          json.dumps(done_order))
    call(action="stop", run_id=rid)

# ---------- (c) refusals pre-write, naming include:<alias> ------------------
def refused(label, graph, alias):
    before = dirs()
    r = call(action="run", graph=graph)
    after = dirs()
    rows = r.get("errors") or []
    check(label,
          "error" in r and not r.get("run_id") and before == after
          and any(e.get("node") == f"include:{alias}" and e.get("field") == "include"
                  for e in rows),
          json.dumps(r)[:500])


refused("(c) include.after unknown ref refused",
        {"name": "ca1", "include": [{"as": "x", "use": "alib", "after": ["nope"]}], "nodes": []},
        "x")
refused("(c) include.after into own subtree refused (literal alias__id)",
        {"name": "ca2", "include": [{"as": "x", "use": "alib", "after": ["x__root"]}], "nodes": []},
        "x")
refused("(c) include.after into own subtree refused (own exported public name)",
        {"name": "ca3", "include": [{"as": "x", "use": "alib",
                                     "exports": {"root": "pubroot"},
                                     "after": ["pubroot"]}], "nodes": []},
        "x")
refused("(c) include.after non-list refused",
        {"name": "ca4", "include": [{"as": "x", "use": "alib", "after": "A"}], "nodes": []},
        "x")
refused("(c) include.after empty list refused",
        {"name": "ca5", "include": [{"as": "x", "use": "alib", "after": []}], "nodes": []},
        "x")
refused("(c) include.after non-string entry refused",
        {"name": "ca6", "include": [{"as": "x", "use": "alib", "after": [7]}], "nodes": []},
        "x")

# exported public name of ANOTHER include resolves
r = call(action="validate", graph={
    "name": "ca-ok",
    "include": [{"as": "x", "use": "alib", "exports": {"closeout": "xdone"}},
                {"as": "y", "use": "ylib", "after": ["xdone"]}], "nodes": []})
check("(c) include.after resolves another include's exported public name",
      r.get("ok") is True, json.dumps(r)[:400])

# ---------- (e) seeded bead_close -------------------------------------------
store_path = HOME / "bd-store.json"
bdlog = HOME / "bd.log"
bin_dir = HOME / "bin"
bin_dir.mkdir(exist_ok=True)
bdp = bin_dir / "bd"
bdp.write_text("#!/bin/sh\nexec /usr/bin/python3 %s \"$@\"\n"
               % (BUILD / "tests" / "fake_bd_close_13z1.py"))
bdp.chmod(0o755)
os.environ["PATH"] = str(bin_dir) + os.pathsep + os.environ["PATH"]
os.environ["FAKE_BD_STORE"] = str(store_path)
os.environ["FAKE_BD_LOG"] = str(bdlog)
store_path.write_text(json.dumps({"est-seeded9": {"status": "closed", "assignee": "hermes"}}))

r = call(action="run", graph={
    "name": "inc-bc-seeded",
    "include": [{"as": "bc", "use": "bc-seeded",
                 "seeds": {"STORE": str(store_path), "BEAD": "est-seeded9", "ACTOR": "hermes"}}],
    "nodes": []})
rid = r.get("run_id")
check("(e) seeded bead_close include launches", bool(rid), json.dumps(r)[:400])
if rid:
    rd = ROOT / rid
    g = json.loads((rd / "graph.json").read_text())
    bc = next(n for n in g["nodes"] if n["id"] == "bc__rec")["bead_close"]
    check("(e) seeded bead_close fields rendered into graph.json",
          bc.get("id") == "est-seeded9" and bc.get("store") == str(store_path)
          and bc.get("actor") == "hermes", json.dumps(bc))
    st = call(action="wait", run_id=rid, timeout=90)
    check("(e) seeded bead_close run reaches done", st.get("status") == "done",
          json.dumps(st)[:300])
    rec = json.loads((rd / "nodes" / "bc__rec.json").read_text())
    row = rec.get("bead_close_receipt") or {}
    check("(e) runner read-back probed the seeded id and store",
          row.get("ok") is True and row.get("id") == "est-seeded9"
          and row.get("store") == str(store_path), json.dumps(row))
    argvs = bdlog.read_text().splitlines() if bdlog.exists() else []
    check("(e) bd argv carries the seeded store+id",
          any(a.startswith(f"-C {store_path} show est-seeded9 --json") for a in argvs),
          json.dumps(argvs))
    call(action="stop", run_id=rid)

# unbound seed refused fail-closed (no seeds key at all -> survivor refusal)
before = dirs()
r = call(action="run", graph={
    "name": "inc-bc-unbound", "include": [{"as": "bc", "use": "bc-seeded"}], "nodes": []})
check("(e) unbound bead_close seed refused pre-write",
      "error" in r and not r.get("run_id") and dirs() == before,
      json.dumps(r)[:400])
# missing one seed key -> include render refusal names alias
before = dirs()
r = call(action="run", graph={
    "name": "inc-bc-missing",
    "include": [{"as": "bc", "use": "bc-seeded",
                 "seeds": {"STORE": str(store_path), "BEAD": "est-seeded9"}}],
    "nodes": []})
rows = r.get("errors") or []
check("(e) partial seeds refuse unbound {run.ACTOR} naming include:bc",
      "error" in r and not r.get("run_id") and dirs() == before
      and any(e.get("node") == "include:bc" for e in rows), json.dumps(r)[:400])

# direct from= launch with run_context map mode renders bead_close too
put_lib("bc-ctx", {"name": "bc-ctx", "nodes": [
    {"id": "rec", "type": "agent",
     "goal": 'CLOSE-CLAIM {"result":"done","note":"ctx bead closed"} post the verdict',
     "bead_close": {"store": "{run.STORE}", "id": "{run.BEAD}", "actor": "{run.ACTOR}"}}]})
r = call(action="run", **{"from": "bc-ctx"},
         run_context={"STORE": str(store_path), "BEAD": "est-seeded9", "ACTOR": "hermes"})
rid = r.get("run_id")
check("(e) from= run_context map launch with bead_close starts", bool(rid), json.dumps(r)[:400])
if rid:
    rd = ROOT / rid
    g = json.loads((rd / "graph.json").read_text())
    bc = next(n for n in g["nodes"] if n["id"] == "rec")["bead_close"]
    check("(e) from= run_context rendered bead_close fields",
          bc.get("id") == "est-seeded9" and bc.get("store") == str(store_path)
          and bc.get("actor") == "hermes", json.dumps(bc))
    st = call(action="wait", run_id=rid, timeout=90)
    check("(e) from= bead_close run reaches done", st.get("status") == "done",
          json.dumps(st)[:300])
    call(action="stop", run_id=rid)
# unbound run_context key refuses fail-closed
before = dirs()
r = call(action="run", **{"from": "bc-ctx"},
         run_context={"STORE": str(store_path), "BEAD": "est-seeded9"})
check("(e) run_context map missing actor key refused",
      "error" in r and not r.get("run_id") and dirs() == before,
      json.dumps(r)[:400])

# ---------- (f) WORKFLOW_INCLUDE_NODES_MAX knob -----------------------------
def big_lib(name, n):
    put_lib(name, {"name": name, "nodes": [
        {"id": f"e{i}", "type": "echo", "output": i} for i in range(n)]})


big_lib("big70", 70)
big_lib("big300", 300)
big_lib("big1100", 1100)


def knob_expand(envv, libname="big70"):
    old = os.environ.get("WORKFLOW_INCLUDE_NODES_MAX")
    try:
        if envv is None:
            os.environ.pop("WORKFLOW_INCLUDE_NODES_MAX", None)
        else:
            os.environ["WORKFLOW_INCLUDE_NODES_MAX"] = envv
        try:
            return hw._common.expand_includes(
                {"name": "cap", "include": [{"as": "b", "use": libname}], "nodes": []},
                lambda n: json.loads((LIB / f"{n}.json").read_text()))
        except ValueError:
            return None
    finally:
        if old is None:
            os.environ.pop("WORKFLOW_INCLUDE_NODES_MAX", None)
        else:
            os.environ["WORKFLOW_INCLUDE_NODES_MAX"] = old


def knob_msg(envv, libname):
    old = os.environ.get("WORKFLOW_INCLUDE_NODES_MAX")
    try:
        if envv is None:
            os.environ.pop("WORKFLOW_INCLUDE_NODES_MAX", None)
        else:
            os.environ["WORKFLOW_INCLUDE_NODES_MAX"] = envv
        try:
            hw._common.expand_includes(
                {"name": "cap", "include": [{"as": "b", "use": libname}], "nodes": []},
                lambda n: json.loads((LIB / f"{n}.json").read_text()))
        except ValueError as e:
            return str(e)
        return ""
    finally:
        if old is None:
            os.environ.pop("WORKFLOW_INCLUDE_NODES_MAX", None)
        else:
            os.environ["WORKFLOW_INCLUDE_NODES_MAX"] = old


check("(f) default cap 256 allows 70 nodes and refuses 300 naming (256)",
      bool(knob_expand(None, "big70")) and "(256)" in knob_msg(None, "big300"),
      knob_msg(None, "big300"))
check("(f) env 64 allows 70? no: refuses 70 naming effective (64)",
      "(64)" in knob_msg("64", "big70"), knob_msg("64", "big70"))
check("(f) env 1 clamps up to 64 (refusal names effective 64)",
      "(64)" in knob_msg("1", "big70"), knob_msg("1", "big70"))
check("(f) env 300 raises the cap (300-node include accepted)",
      bool(knob_expand("300", "big300")))
check("(f) env 99999 clamps down to 1024 (1100-node refusal names 1024)",
      "(1024)" in knob_msg("99999", "big1100"), knob_msg("99999", "big1100"))
check("(f) malformed env falls back to default 256",
      "(256)" in knob_msg("notanint", "big300"), knob_msg("notanint", "big300"))

# ---------- (g) review-225 follow-up pins ------------------------------------
# (g1) run_context map mode rendering an invalid bead_close is refused pre-write
# by _bc_rendered_check with no run dir written.
for label, store_v, bead_v in (
        ("(g1) run_context bead_close.id whitespace refused pre-write",
         str(store_path), "est seeded"),
        ("(g1) run_context bead_close.store newline refused pre-write",
         str(store_path) + "\n", "est-seeded9"),
        ("(g1) run_context bead_close.store NUL refused pre-write",
         str(store_path) + "\x00", "est-seeded9")):
    before = dirs()
    r = call(action="run", **{"from": "bc-ctx"},
             run_context={"STORE": store_v, "BEAD": bead_v, "ACTOR": "hermes"})
    check(label, "error" in r and not r.get("run_id") and dirs() == before,
          json.dumps(r)[:400])

# (g2) direct from= launch of a library row whose bead_close carries {run.KEY}
# with no run_context is refused fail-closed; _run_contract_refer_keys scans the
# bead_close store/id/actor surface.
before = dirs()
r = call(action="run", **{"from": "bc-ctx"})
check("(g2) direct from= bead_close {run.KEY} with no run_context refused fail-closed",
      "error" in r and not r.get("run_id") and dirs() == before,
      json.dumps(r)[:400])
_keys = hw._common._run_contract_refer_keys({"nodes": [
    {"id": "n", "type": "agent",
     "bead_close": {"store": "{run.STORE}", "id": "{run.BEAD}", "actor": "{run.ACTOR}"}}]})
check("(g2) _run_contract_refer_keys scans bead_close store/id/actor",
      {"STORE", "BEAD", "ACTOR"} <= _keys, json.dumps(sorted(_keys)))

# (g3) parent node whose rework.to names an include's exported public name
# resolves to the namespaced id at the parent map_site.
put_lib("agentlib", {"name": "agentlib", "nodes": [
    {"id": "root", "type": "agent", "goal": "r"},
    {"id": "fixer", "type": "agent", "after": ["root"], "goal": "f"}]})
gpub = {"name": "rw-pub",
        "include": [{"as": "x", "use": "agentlib", "exports": {"fixer": "xfix"}}],
        "nodes": [{"id": "p", "type": "agent", "goal": "g", "after": ["xfix"],
                   "rework": {"to": "xfix", "max_iters": 2}}]}
r = call(action="validate", graph=gpub)
check("(g3) parent rework.to exported public name validates",
      r.get("ok") is True, json.dumps(r)[:400])
exp, _ = hw._common.expand_includes(
    gpub, lambda n: json.loads((LIB / f"{n}.json").read_text()))
byid = {n["id"]: n for n in exp["nodes"]}
check("(g3) parent rework.to exported public name resolves to namespaced id",
      byid["p"].get("rework", {}).get("to") == "x__fixer",
      json.dumps(byid.get("p")))

# (g4) non-library graph= with run_context map mode renders bead_close
# store/id/actor through the __init__._render_bc non-library branch.
r = call(action="run", graph={
    "name": "inc-bc-inline",
    "nodes": [{"id": "rec", "type": "agent",
               "goal": 'CLOSE-CLAIM {"result":"done","note":"inline ctx bead closed"} post the verdict',
               "bead_close": {"store": "{run.STORE}", "id": "{run.BEAD}",
                              "actor": "{run.ACTOR}"}}]},
    run_context={"STORE": str(store_path), "BEAD": "est-seeded9", "ACTOR": "hermes"})
rid = r.get("run_id")
check("(g4) inline graph= run_context map launch with bead_close starts",
      bool(rid), json.dumps(r)[:400])
if rid:
    rd = ROOT / rid
    g = json.loads((rd / "graph.json").read_text())
    bc = next(n for n in g["nodes"] if n["id"] == "rec")["bead_close"]
    check("(g4) non-library graph= rendered bead_close store/id/actor",
          bc.get("id") == "est-seeded9" and bc.get("store") == str(store_path)
          and bc.get("actor") == "hermes", json.dumps(bc))
    st = call(action="wait", run_id=rid, timeout=90)
    check("(g4) inline bead_close run reaches done",
          st.get("status") == "done", json.dumps(st)[:300])
    call(action="stop", run_id=rid)

print("TOTAL", _nchecks, "FAILS", 0 if ok else 1)
sys.exit(0 if ok else 1)
