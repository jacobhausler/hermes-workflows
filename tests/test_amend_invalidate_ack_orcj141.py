"""est-orcj9.141: an amend whose blast radius would swallow a committed
done/partial receipt must be ACKED before the write.

The incident shape: an author appends a follow-up node but resubmits the whole
graph with reconstructed defs for two already-done nodes; the efp law then
invalidates both committed receipts, and the door wrote first and reported the
lists only in the response. Pins, all door-level on echo nodes (no runner, no
model routes), records written with the efp the runner would write:

  1. the preview names the intersection as `invalidate_committed`
     [{node, status}] — visible through dry_run / diff BEFORE any submit;
  2. a real write that intersects refuses typed (amend_invalidate_needs_ack),
     names every affected receipt, points at dry_run, and writes NOTHING
     (graph.json / amends.jsonl bytes identical, no restart.request);
  3. accept_invalidate:true applies; an id list applies when it covers the
     set and refuses naming the un-acked ids when it does not;
  4. append-only amends (existing defs byte-identical) apply without ack and
     preserve their receipts;
  5. a committed `failed` record stays freely re-drivable (no ack) — the
     receipt class is exactly done/partial.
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

def fresh(commits):
    """Run dir at the author graph; `commits` maps node id -> committed
    record status stamped with the efp that def produces (efp-valid)."""
    import shutil
    shutil.rmtree(R, ignore_errors=True)
    for d in ("nodes", "gates", "logs"):
        (R / d).mkdir(parents=True)
    g = author()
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
    """The author-error resubmission: the whole graph, but a's def was
    reconstructed (drifted) — c's efp rides a's, so both committed receipts
    fall inside will_rerun."""
    g = json.loads((R / "graph.json").read_text())
    nodes = [dict(n) for n in g["nodes"]]
    nodes[0] = {**nodes[0], "output": {"x": 9}}
    return {"name": g["name"], "nodes": nodes}

EXPECT = [{"node": "a", "status": "done"}, {"node": "c", "status": "partial"}]

# 1) read-model: the preview names the intersection
fresh({"a": "done", "c": "partial"})
pv = wfcommon.amend_preview(R, drifted()["nodes"])
check("preview names invalidate_committed",
      pv.get("invalidate_committed") == EXPECT, json.dumps(pv))

# 2) door: refusal before any write, typed, names the receipts, points at dry_run
before = snap()
out = door.act_amend({"run_id": "r141", "graph": drifted()})
err = out.get("error", "")
check("reconstructed def for committed receipts refuses", bool(err), json.dumps(out)[:200])
check("refusal is typed", out.get("error_type") == "amend_invalidate_needs_ack", json.dumps(out)[:200])
check("refusal names both receipts with their statuses",
      "a (done)" in err and "c (partial)" in err, err[:300])
check("refusal points at the preview and the ack key",
      "dry_run" in err + out.get("hint", "") and "accept_invalidate" in err + out.get("hint", ""),
      err[:300])
check("refusal carries the structured set",
      out.get("invalidate_committed") == EXPECT, json.dumps(out)[:200])
check("refusal wrote NOTHING (graph/amends bytes, no restart marker)",
      snap() == (before[0], before[1], False), json.dumps(snap()[2:]))

# 3) dry_run and diff stay writes-free and name the class
out = door.act_amend({"run_id": "r141", "graph": drifted(), "dry_run": True})
check("dry_run previews without refusing",
      out.get("ok") and out.get("dry_run") and out.get("invalidate_committed") == EXPECT,
      json.dumps(out)[:200])
check("dry_run wrote nothing", snap() == (before[0], before[1], False))
out = door.act_diff({"run_id": "r141", "graph": drifted()})
check("diff names the class too",
      out.get("ok") and out.get("invalidate_committed") == EXPECT, json.dumps(out)[:200])

# 4) explicit ack lands
fresh({"a": "done", "c": "partial"})
out = door.act_amend({"run_id": "r141", "graph": drifted(), "accept_invalidate": True})
g = json.loads((R / "graph.json").read_text())
check("accept_invalidate:true applies", not out.get("error"), json.dumps(out)[:200])
check("acked apply lands the drifted def",
      g["nodes"][0]["output"] == {"x": 9}
      and len([1 for _ in (R / "amends.jsonl").read_text().splitlines() if _.strip()]) == 1)
check("acked apply echoes the invalidated set",
      out.get("invalidate_committed") == EXPECT, json.dumps(out)[:200])

out = door.act_amend({"run_id": "r141", "graph": drifted(), "accept_invalidate": ["a", "c"]})
check("id-list ack covering the set applies", not out.get("error"), json.dumps(out)[:200])

fresh({"a": "done", "c": "partial"})
before = snap()
out = door.act_amend({"run_id": "r141", "graph": drifted(), "accept_invalidate": ["a"]})
err = out.get("error", "")
check("partial id-list ack refuses naming the un-acked receipt",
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

print(f"\n{'ALL PASS' if not fails else 'FAILED (' + str(fails) + ')'}")
sys.exit(1 if fails else 0)
