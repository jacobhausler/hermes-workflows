"""est-orcj9.141 (reworked per the #786 review): the amend ack guard, COLLATERAL-scoped.

The incident shape: an author appends a follow-up node but resubmits the whole
graph with reconstructed defs for two already-done nodes; the efp law then
invalidates both committed receipts, and the door wrote first and reported the
lists only in the response. The reworked boundary (review option 1(a)): a def
edit the amendment itself makes IS the expressed intent — the documented
amended-roster flow ("change a done node's def, it re-runs") lands with NO
token. Only COLLATERAL invalidation (a committed done/partial receipt the
amendment does not edit but destroys via ancestor drift or re-pointing) gates,
and the blast radius is computed on AUTHOR bytes, so defaults re-bake churn
alone yields an empty radius and a defaults-only amend lands. All pins are
door-level on echo/gate nodes (no runner, no model routes), records written with
the efp that def produces (efp-valid):

  1. the preview names the destroyed receipts as invalidate_committed
     [{node, status, ack}] — rows on def-edited nodes ack:"def-edit" (auto),
     collateral rows ack:null — visible through dry_run / diff BEFORE submit;
  2. a real write with un-acked collateral refuses typed
     (amend_invalidate_needs_ack), names the COLLATERAL receipts only, points
     at dry_run, and writes NOTHING (graph.json / amends.jsonl bytes identical,
     no restart.request);
  3. accept_invalidate:true applies; a node-id list applies when it names every
     collateral id (naming ONLY an auto-acked id still refuses);
  4. append-only amends (existing defs byte-identical) apply without ack and
     preserve their receipts;
  5. a committed `failed` record stays freely re-drivable (no ack) — the
     receipt class is exactly done/partial;
  6. aftermath: receipts already stale under the on-disk head (the wake of an
     earlier acked amend) never re-gate a follow-up write;
  7. defaults churn does not gate: resubmitting the same author bytes under
     churned `defaults` lands with no ack even though the baked re-bake will
     re-drive every committed receipt (will_rerun names them — informed, not
     gated); the context preamble reword is the same class;
  8. patch.nodes: the patched node's own receipt is auto-acked (lands), and its
     downstream collateral receipt refuses until accept_invalidate names it.
Stdlib only.
"""
import atexit, importlib, json, os, sys, tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(HERE))
tmp_dir = tempfile.TemporaryDirectory(prefix=".tmp-orcj141-", dir=HERE / "tests", ignore_cleanup_errors=True)
atexit.register(lambda: __import__("shutil").rmtree(tmp_dir.name, ignore_errors=True))
home = Path(tmp_dir.name)
os.environ["HERMES_HOME"] = str(home)
os.environ["WF_RUNS_ROOT"] = str(home / "workflows")
door = importlib.import_module("__init__")
import wf_test_isolation as _iso; _iso.install(door)
door._respawn_runner = lambda r: None   # no runner side effects: the guard is door-side
door._route_liveness_ping = lambda routes: []   # offline: warn-surface only, no pings
import wfcommon

fails = 0
def check(label, cond, detail=""):
    global fails
    print(("PASS " if cond else "FAIL ") + label + (f"  -- {detail}" if detail and not cond else ""))
    fails += 0 if cond else 1

def author():
    return {"name": "probe141",
            "nodes": [{"id": "a", "type": "echo", "output": {"x": 1}},
                      {"id": "b", "type": "echo", "after": ["a"], "output": {"y": 2}},
                      {"id": "c", "type": "echo", "after": ["b"], "output": {"z": 3}}]}

R = home / "workflows" / "r141"

def fresh(commits, graph=None):
    """Run dir at the author graph; `commits` maps node id -> committed
    record status stamped with the efp that def produces (efp-valid)."""
    import shutil
    shutil.rmtree(R, ignore_errors=True)
    for d in ("nodes", "gates", "logs"):
        (R / d).mkdir(parents=True)
    g = graph or author()
    (R / "graph.json").write_text(json.dumps(g))
    (R / "amends.jsonl").write_text("")
    byid = {n["id"]: n for n in g["nodes"]}
    for nid, st in commits.items():
        (R / "nodes" / f"{nid}.json").write_text(json.dumps(
            {"status": st, "efp": wfcommon.efp(byid, byid[nid]), "output": {"ok": True}}))
    return g

def snap():
    return (json.loads((R / "graph.json").read_text()),
            (R / "amends.jsonl").read_bytes(),
            (R / "restart.request").exists())

def drifted():
    """The reconstructed-def resubmission: the whole graph, but a's def was
    drifted — c rides a's efp, so both committed receipts fall inside will_rerun;
    a's is the author's own edit (auto), c's is COLLATERAL (gated)."""
    g = json.loads((R / "graph.json").read_text())
    nodes = [dict(n) for n in g["nodes"]]
    nodes[0] = {**nodes[0], "output": {"x": 9}}
    return {"name": g["name"], "nodes": nodes}

EXPECT = [{"node": "a", "status": "done", "ack": "def-edit"},
          {"node": "c", "status": "partial", "ack": None}]

# 1) read-model: the preview names the intersection, classified
fresh({"a": "done", "c": "partial"})
pv = wfcommon.amend_preview(R, drifted()["nodes"])
check("preview names invalidate_committed, classified",
      pv.get("invalidate_committed") == EXPECT, json.dumps(pv))

# 2) door: refusal before any write, typed, names the COLLATERAL only
before = snap()
out = door.act_amend({"run_id": "r141", "graph": drifted()})
err = out.get("error", "")
check("collateral invalidation refuses", bool(err), json.dumps(out)[:200])
check("refusal is typed", out.get("error_type") == "amend_invalidate_needs_ack", json.dumps(out)[:200])
check("refusal names the collateral receipt with its status",
      "c (partial)" in err, err[:300])
check("refusal does NOT name the auto-acked def-edit receipt",
      "a (done)" not in err, err[:300])
check("refusal points at the preview and the ack key",
      "dry_run" in err + out.get("hint", "") and "accept_invalidate" in err + out.get("hint", ""),
      err[:300])
check("refusal carries the classified set",
      out.get("invalidate_committed") == EXPECT, json.dumps(out)[:200])
check("refusal wrote NOTHING (graph/amends bytes, no restart marker)",
      snap() == (before[0], before[1], False), json.dumps(snap()[2:]))

# 3) dry_run and diff stay writes-free and name the classes
out = door.act_amend({"run_id": "r141", "graph": drifted(), "dry_run": True})
check("dry_run previews without refusing",
      out.get("ok") and out.get("dry_run") and out.get("invalidate_committed") == EXPECT,
      json.dumps(out)[:200])
check("dry_run wrote nothing", snap() == (before[0], before[1], False))
out = door.act_diff({"run_id": "r141", "graph": drifted()})
check("diff names the classes too",
      out.get("ok") and out.get("invalidate_committed") == EXPECT, json.dumps(out)[:200])

# 4) acks: the documented re-run — an EDITED done node's own receipt lands with
#    no token at all (the amended-roster flow the grammar documents)
fresh({"a": "done"})
out = door.act_amend({"run_id": "r141", "graph": drifted()})
check("def-edited done receipt re-runs with no token (documented flow)",
      not out.get("error")
      and out.get("invalidate_committed") == [{"node": "a", "status": "done", "ack": "def-edit"}],
      json.dumps(out)[:200])

fresh({"a": "done", "c": "partial"})
out = door.act_amend({"run_id": "r141", "graph": drifted(), "accept_invalidate": True})
g = json.loads((R / "graph.json").read_text())
check("accept_invalidate:true applies", not out.get("error"), json.dumps(out)[:200])
check("acked apply lands the drifted def",
      g["nodes"][0]["output"] == {"x": 9}
      and len([1 for _ in (R / "amends.jsonl").read_text().splitlines() if _.strip()]) == 1)
check("acked apply echoes the classified set",
      out.get("invalidate_committed") == [{"node": "a", "status": "done", "ack": "def-edit"},
                                         {"node": "c", "status": "partial", "ack": "accept_invalidate"}],
      json.dumps(out)[:200])

fresh({"a": "done", "c": "partial"})
out = door.act_amend({"run_id": "r141", "graph": drifted(), "accept_invalidate": ["c"]})
check("id-list ack naming ONLY the collateral applies (auto-acks need no token)",
      not out.get("error"), json.dumps(out)[:200])

fresh({"a": "done", "c": "partial"})
before = snap()
out = door.act_amend({"run_id": "r141", "graph": drifted(), "accept_invalidate": ["a"]})
err = out.get("error", "")
check("an ack naming only the auto-acked node still refuses, naming the collateral",
      "c (partial)" in err and "name" in err.lower() and snap() == (before[0], before[1], False),
      err[:300])

# 5) append-only amends are unchanged: no ack, receipts preserved
fresh({"a": "done", "c": "partial"})
g = json.loads((R / "graph.json").read_text())
appended = {"name": g["name"], "nodes": [dict(n) for n in g["nodes"]]
                                + [{"id": "d", "type": "echo", "after": ["c"], "output": {"w": 4}}]}
out = door.act_amend({"run_id": "r141", "graph": appended})
check("append-only amend applies without ack", not out.get("error"), json.dumps(out)[:200])
check("append-only amend names no invalidation", out.get("invalidate_committed") == [],
      json.dumps(out)[:200])
check("append-only preview is empty too",
      wfcommon.amend_preview(R, appended["nodes"]).get("invalidate_committed") == [])

# 6) a committed FAILED record stays freely re-drivable (receipt class is done/partial)
fresh({"b": "failed"})
g = json.loads((R / "graph.json").read_text())
nodes = [dict(n) for n in g["nodes"]]
nodes[1] = {**nodes[1], "output": {"y": 8}}
out = door.act_amend({"run_id": "r141", "graph": {"name": g["name"], "nodes": nodes}})
check("failed-record re-drive needs no ack", not out.get("error"), json.dumps(out)[:200])

# 7) aftermath: the guard catches the moment of destruction, not its wake. Once an
# acked amend has stale-ed the receipts, a follow-up write — even one drifting the
# doomed node further — needs no re-ack (otherwise every later annotation would
# re-demand the ack the author already gave).
fresh({"a": "done", "c": "partial"})
out = door.act_amend({"run_id": "r141", "graph": drifted(), "accept_invalidate": True})
check("aftermath setup: acked first drift applies", not out.get("error"), json.dumps(out)[:200])
g = json.loads((R / "graph.json").read_text())
nodes = [dict(n) for n in g["nodes"]]
nodes[1] = {**nodes[1], "output": {"y": 7}}      # inert-looking edit on b
nodes[2] = {**nodes[2], "output": {"z": 4}}      # drifts the already-doomed c
out = door.act_amend({"run_id": "r141", "graph": {"name": g["name"], "nodes": nodes}})
check("aftermath receipts force no re-ack",
      not out.get("error") and out.get("invalidate_committed") == [], json.dumps(out)[:200])

# 8) defaults churn gates on NOTHING: resubmitting the same author bytes under
# churned defaults re-bakes every baked def (the efp law WILL re-drive the
# receipts — will_rerun says so, informed) but names no author edits, so the ack
# radius is empty and a defaults-only amend lands with no token.
DG = {"name": "probe141", "defaults": {"after_partial": True},
      "nodes": [{"id": "a", "type": "echo", "output": {"x": 1}},
                {"id": "g", "type": "gate", "after": ["a"], "question": "ship?"}]}
fresh({"a": "done", "g": "done"}, graph=DG)
dg2 = json.loads(json.dumps(DG)); dg2["defaults"] = {"after_partial": False}
out = door.act_amend({"run_id": "r141", "graph": dg2})
check("defaults-only amend lands with no token", not out.get("error"), json.dumps(out)[:200])
check("defaults churn names no invalidation rows", out.get("invalidate_committed") == [],
      json.dumps(out)[:200])
check("the efp consequence stays visible: churned receipts are in will_rerun",
      sorted(out.get("will_rerun") or []) == ["g"], json.dumps(out.get("will_rerun")))
baked = json.loads((R / "graph.json").read_text())
check("the churned defaults actually re-baked onto the def-bearing nodes",
      all(n.get("after_partial") is False for n in baked["nodes"] if n["type"] == "gate")
      and all("after_partial" not in n for n in baked["nodes"] if n["type"] == "echo"),
      json.dumps(baked["nodes"]))

# 8b) the context preamble is the same class: a defaults.context reword churns
# every baked preamble but touches no author bytes.
CG = {"name": "probe141", "defaults": {"context": "OLD PREAMBLE"},
      "nodes": [{"id": "a", "type": "echo", "output": {"x": 1}},
                {"id": "p", "type": "agent", "goal": "LIST: go", "model": "m1", "provider": "p1"}]}
fresh({"a": "done", "p": "done"}, graph=CG)   # p's on-disk def carries the baked preamble
cg2 = {"name": "probe141", "defaults": {"context": "NEW PREAMBLE"},
       "nodes": [{"id": "a", "type": "echo", "output": {"x": 1}},
                 {"id": "p", "type": "agent", "goal": "LIST: go", "model": "m1", "provider": "p1"}]}
out = door.act_amend({"run_id": "r141", "graph": cg2})
check("defaults.context reword lands with no token", not out.get("error"), json.dumps(out)[:200])
check("context churn names no rows but names the reruns",
      out.get("invalidate_committed") == [] and sorted(out.get("will_rerun") or []) == ["p"],
      json.dumps(out)[:250])

# 9) patch.nodes form: the patched node's own receipt is auto-acked; downstream
# collateral still gates.
fresh({"a": "done", "b": "done", "c": "partial"})
out = door.act_amend({"run_id": "r141",
                      "patch": {"nodes": {"b": {"output": {"y": 7}}}}})
err = out.get("error", "")
check("patch-form amend auto-acks the patched node but refuses its collateral",
      "c (partial)" in err and out.get("error_type") == "amend_invalidate_needs_ack",
      json.dumps(out)[:250])
check("patch-form refusal classifies the patched node auto-ack",
      {"node": "b", "status": "done", "ack": "def-edit"} in (out.get("invalidate_committed") or []),
      json.dumps(out.get("invalidate_committed")))
out = door.act_amend({"run_id": "r141",
                      "patch": {"nodes": {"b": {"output": {"y": 7}}}},
                      "accept_invalidate": ["c"]})
check("patch-form amend lands once the collateral is named", not out.get("error"),
      json.dumps(out)[:200])

print(f"\n{'ALL PASS' if not fails else 'FAILED (' + str(fails) + ')'}")
sys.exit(1 if fails else 0)
