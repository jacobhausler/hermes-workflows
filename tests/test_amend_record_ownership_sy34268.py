#!/usr/bin/env python3
"""est-sy342.68: a record file cannot change owner across amend revisions.

The class (follow-up of the #835 close): #835 refuses, AT THE DOOR, a graph that
holds node `X` beside node `X.3` (the fan item record `nodes/X.3.json` and the
aggregate record of `X.3` are one path, and the filename carries no word about
which one it is). Across REVISIONS the same collision sails through: revision 1
commits fan item `nodes/wave.3.json`, an amend removes the fan, and a later
revision admits node `wave.3` — today the door applies it and the new claimant
reads or overwrites a record it did not write. This file forces both
directions (old item vs new aggregate, old aggregate vs new item) and pins the
refusal contract: ONE clear error naming the stale record, before any write
(graph.json / amends.jsonl / restart.request byte-identical).

The rule (smallest that closes the class): at the amend door, for every
`nodes/*.json` that EXISTS in the run dir, the new graph's claim (aggregate or
fan-item under the ledger name law) must match the identity the file's newest
committing revision attributes it to — the timeline reconstructed from
amends.jsonl plus the on-disk head. Different owner -> refuse; same owner
(a fan keeping its item ledger, a node re-running under its own def edit) or
no file at all -> lands. An orphan the head can no longer attribute is dead
weight, never a claim; deleting a writer without re-admitting a colliding id
is exactly legal (leg E1 — the O-9 amended-away behaviour #835 restored keeps
working: the amend that removes the live child's node lands).

All pins are door-level (no runner, no hosted CI). RED on origin/main: the
old-item-vs-new-aggregate apply legs (A, D) set accept_invalidate:true so the
main control APPLIES the colliding amendment (the stale file silently gains a
new owner) instead of stopping at the unrelated collateral-ack guard (verdict
comment 7527479580 follow-up); the mirror legs (B, C) and G fail on the guard's
absence; the end-to-end H legs fail because the redrive door archives and
unlinks the foreign prior-revision aggregate, losing its error detail. The
benign and #835 legs are green on both sides as the over-refusal / do-not-touch
controls. Stdlib only.
"""
import atexit, importlib, json, os, sys, tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(HERE))
tmp_dir = tempfile.TemporaryDirectory(prefix=".tmp-sy34268-", dir=HERE / "tests", ignore_cleanup_errors=True)
atexit.register(lambda: __import__("shutil").rmtree(tmp_dir.name, ignore_errors=True))
home = Path(tmp_dir.name)
os.environ["HERMES_HOME"] = str(home)
os.environ["WF_RUNS_ROOT"] = str(home / "workflows")
(home / "config.yaml").write_text("model:\n  default: seat-default\n")
door = importlib.import_module("__init__")
import wf_test_isolation as _iso; _iso.install(door)
door._respawn_runner = lambda r: None   # no runner side effects: the gate is door-side
door._route_liveness_ping = lambda routes: []   # offline: warn-surface only, no pings
import wfcommon

fails = 0
def check(label, cond, detail=""):
    global fails
    print(("PASS " if cond else "FAIL ") + label + (f"  -- {detail}" if detail and not cond else ""))
    fails += 0 if cond else 1

R = home / "workflows" / "r68"

# ---------------- fixtures ----------------
A_ECHO = {"id": "a", "type": "echo", "output": {"x": 1}}

def wave_fan(n=4):
    return {"id": "wave", "type": "agent", "goal": "drive wave",
            "fanout": {"items": [f"i{k}" for k in range(n)], "goal": "process {item}"}}

def stamped(g, nid, index=None, status="done"):
    """A committed record at the engine's canonical path, efp-stamped the way
    save_node / commit_item_record stamp it: an ITEM record carries the FAN
    node's efp, an aggregate carries its own."""
    byid = {n["id"]: n for n in g["nodes"]}
    stem = nid if index is None else f"{nid}.{index}"
    return (f"{stem}.json", json.dumps(
        {"status": status, "efp": wfcommon.efp(byid, byid[nid]), "output": {"ok": True}}))

def fresh(files):
    """Run dir at the revision-1 head with the named record files."""
    import shutil
    shutil.rmtree(R, ignore_errors=True)
    for d in ("nodes", "gates", "logs"):
        (R / d).mkdir(parents=True)
    (R / "graph.json").write_text(json.dumps(REV1))
    (R / "amends.jsonl").write_text("")
    for name, body in files:
        (R / "nodes" / name).write_text(body)

def snap():
    return (R / "graph.json").read_bytes(), (R / "amends.jsonl").read_bytes(), (R / "restart.request").exists()

def submit(graph, **kw):
    return door.act_amend(dict({"run_id": "r68", "graph": graph}, **kw))

def refused(out, stale="nodes/wave.3.json"):
    err = str(out.get("error", "")) + json.dumps(out.get("errors", ""))
    return bool(out.get("error")) and stale in err

# revision 1: echo `a` plus fan-out `wave` whose item 3 committed its record.
REV1 = {"name": "g68", "nodes": [A_ECHO, wave_fan()]}
ITEM3 = [stamped(REV1, "wave", index=3)]
# revision 1 (mirror direction): echo `a` plus node `wave.3` whose aggregate committed.
REV1_AGG = {"name": "g68", "nodes": [A_ECHO, {"id": "wave.3", "type": "echo", "output": {"y": 2}}]}
AGG3 = [stamped(REV1_AGG, "wave.3")]

# ---------------- A: old ITEM vs new AGGREGATE — refuse, name the stale record ----------------
fresh(ITEM3)
before = snap()
out = submit({"name": "g68", "nodes": [A_ECHO, {"id": "wave.3", "type": "echo", "output": {"y": 2}}]},
             accept_invalidate=True)
check("A old item vs new aggregate: the amend door REFUSES the colliding claim",
      refused(out), json.dumps(out)[:400])
check("A the refusal names the prior writer and the new claimant",
      "'wave'" in str(out) and "wave.3" in str(out)
      and ("item" in str(out.get("error", ""))), json.dumps(out)[:400])
check("A refusal lands before any write (graph.json / amends.jsonl / no restart marker)",
      snap() == before and not (R / "restart.request").exists())

# ---------------- B: the same refusal rides the dry_run preview ----------------
out = submit({"name": "g68", "nodes": [A_ECHO, {"id": "wave.3", "type": "echo", "output": {"y": 2}}]},
             dry_run=True)
check("B dry_run previews the identical refusal", refused(out) and not out.get("ok"),
      json.dumps(out)[:400])
check("B dry_run still wrote nothing", snap() == before)

# ---------------- C: old AGGREGATE vs new ITEM — the mirror direction ----------------
REV1 = REV1_AGG
fresh(AGG3)
before = snap()
out = submit({"name": "g68", "nodes": [A_ECHO, wave_fan()]})
check("C old aggregate vs new item: the amend door REFUSES the colliding claim",
      refused(out), json.dumps(out)[:400])
check("C the refusal names the prior aggregate writer",
      "wave.3" in str(out.get("error", "")), json.dumps(out)[:400])
check("C refusal lands before any write", snap() == before)

# ---------------- D: the writer removed one revision EARLIER — still refused ----------------
REV1 = {"name": "g68", "nodes": [A_ECHO, wave_fan()]}
fresh(ITEM3)
out = submit({"name": "g68", "nodes": [A_ECHO]})          # the fan-removal amend: lands (E1 law)
check("D an amend that merely removes the fan lands (dead-weight item ledger is legal)",
      not out.get("error"), json.dumps(out)[:400])
out = submit({"name": "g68", "nodes": [A_ECHO, {
    "id": "wave.3", "type": "echo", "output": {"y": 2}}]}, accept_invalidate=True)
check("D the NEXT revision's colliding claim is refused against the timeline",
      refused(out), json.dumps(out)[:400])

# ---------------- E: the benign directions must NOT over-refuse ----------------
REV1 = {"name": "g68", "nodes": [A_ECHO, wave_fan()]}
fresh(ITEM3)
out = submit({"name": "g68", "nodes": [A_ECHO]})
check("E1 removing the fan WITHOUT admitting wave.3 lands (stale file is dead weight)",
      not out.get("error") and (R / "nodes" / "wave.3.json").exists(), json.dumps(out)[:300])

fresh(ITEM3)
out = submit({"name": "g68", "nodes": [A_ECHO, wave_fan(6)]})
check("E2 a fan that keeps its own item ledger lands (same-owner claim)",
      not out.get("error"), json.dumps(out)[:300])

REV1 = REV1_AGG
fresh(AGG3)
out = submit({"name": "g68", "nodes": [A_ECHO, {"id": "wave.3", "type": "echo", "output": {"y": 9}}]})
check("E3 a node re-running under its own def edit lands (documented amend flow)",
      not out.get("error"), json.dumps(out)[:300])

REV1 = {"name": "g68", "nodes": [A_ECHO, wave_fan()]}
fresh([])                                                  # item 3 never committed
out = submit({"name": "g68", "nodes": [A_ECHO, {"id": "wave.3", "type": "echo", "output": {"y": 2}}]})
check("E4 admitting wave.3 with NO file at the path lands (nothing to misread)",
      not out.get("error"), json.dumps(out)[:300])

# ---------------- F: #835's IN-REVISION refusal is untouched ----------------
fresh(ITEM3)
out = submit({"name": "g68", "nodes": [A_ECHO, wave_fan(), {"id": "wave.3", "type": "echo",
                                                            "output": {"y": 2}}]})
check("F #835 in-revision shadowing still refuses with its own wording",
      "share one record path nodes/wave.3.json" in str(out.get("error", ""))
      and out.get("error_class") == "graph_invalid", json.dumps(out)[:400])

# ---------------- G: the gate is run-scoped — a fresh run has no history to collide with ------
_fn = getattr(wfcommon, "amend_record_ownership_errors", None)
check("G the ownership gate exists in wfcommon", _fn is not None)
if _fn is not None:
    check("G run_dir=None contributes no rows (run launch is never gated by history)",
          _fn({"nodes": [A_ECHO, wave_fan()]}, run_dir=None) == [])
    check("G a run dir without a committed graph contributes no rows",
          _fn({"nodes": [A_ECHO, {"id": "wave.3", "type": "echo", "output": {}}]},
              run_dir=str(R.parent / "nope-r68")) == [])

# ---------------- H: end to end — redrive leaves a foreign FAILED aggregate alone ----------------
# The hold at fa076e5b (verdict comment 7527479580), run through the REAL doors:
# node `map.3` commits a FAILED aggregate; an amend removes it; an amend admits a
# static fan `map` with a two-item roster (index 3 is out of it, so the claim is
# honest dead weight and both revisions land on main and at this head). After the
# fan itself fails, an ordinary `redrive` must NOT consume nodes/map.3.json: the
# delete-set that archives-and-unlinks is only ever scoped to the roster whose
# replay claim the door consumed. RED at fa076e5b: the redrive door classified the
# foreign file as a failed leg (the classification sat before any roster check),
# archived it under an orphan stem, unlinked it, and the aggregate's own error
# detail was gone with it.
REV1 = {"name": "g68", "nodes": [A_ECHO,
                                 {"id": "map.3", "type": "echo", "output": {"y": 2}}]}

def fresh_e2e():
    import shutil
    shutil.rmtree(R, ignore_errors=True)
    for d in ("nodes", "gates", "logs"):
        (R / d).mkdir(parents=True)
    (R / "graph.json").write_text(json.dumps(REV1))
    (R / "amends.jsonl").write_text("")
    byid = {n["id"]: n for n in REV1["nodes"]}
    (R / "nodes" / "a.json").write_text(json.dumps(
        {"status": "done", "efp": wfcommon.efp(byid, byid["a"]), "output": {"x": 1}}))
    (R / "nodes" / "map.3.json").write_text(json.dumps(
        {"status": "failed", "efp": wfcommon.efp(byid, byid["map.3"]),
         "error": "ORIGIN-DETAIL: the aggregate's own death"}))
    return byid

fresh_e2e()
FAN2 = {"id": "map", "type": "agent", "goal": "fan two",
        "fanout": {"items": ["i0", "i1"], "goal": "process {item}"}}
out = submit({"name": "g68", "nodes": [A_ECHO]})
check("H1 the amend that removes map.3 lands (real door, dead-weight record law)",
      not out.get("error"), json.dumps(out)[:400])
out = submit({"name": "g68", "nodes": [A_ECHO, FAN2]})
check("H2 the two-item static fan amend lands (index 3 unclaimed by the new roster)",
      not out.get("error"), json.dumps(out)[:400])

_fin_byid = {n["id"]: n for n in [A_ECHO, FAN2]}
(R / "nodes" / "map.json").write_text(json.dumps(
    {"status": "failed", "efp": wfcommon.efp(_fin_byid, FAN2), "error": "fan lane died"}))
(R / "nodes" / "map.0.json").write_text(json.dumps(
    {"status": "failed", "efp": wfcommon.efp(_fin_byid, FAN2), "error": "item 0 died"}))
_foreign_before = (R / "nodes" / "map.3.json").read_bytes()

out = door.act_redrive({"run_id": "r68"})
check("H3 ordinary redrive re-drives the fan (ok, map in re_drive, a preserved)",
      out.get("ok") and "map" in (out.get("re_drive") or [])
      and any(p.get("node") == "a" for p in (out.get("preserved") or [])),
      json.dumps(out)[:400])
check("H4 redrive consumed the fan's OWN failed records (aggregate + in-range leg, archived)",
      not (R / "nodes" / "map.json").exists() and not (R / "nodes" / "map.0.json").exists()
      and (R / "nodes" / "map.redrive-history.jsonl").exists()
      and (R / "nodes" / "map.0.redrive-history.jsonl").exists(),
      json.dumps(out)[:400])
check("H5 redrive LEFT the foreign failed aggregate in place, bytes unchanged "
      "(original error detail survives)",
      (R / "nodes" / "map.3.json").exists()
      and (R / "nodes" / "map.3.json").read_bytes() == _foreign_before)
check("H6 no orphan redrive archive was written for the foreign stem",
      not (R / "nodes" / "map.3.redrive-history.jsonl").exists())

print(f"\n{'ALL PASS' if not fails else 'FAILED (' + str(fails) + ')'}")
sys.exit(1 if fails else 0)
