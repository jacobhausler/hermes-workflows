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
absence. The third review (verdict comment 7539021716) re-ruled the end-to-end
shape into ONE admission rule: a static roster claims ANY decimal index of its
ledger name, exactly as a dynamic one already does, so a prior revision's
committed `map.<N>.json` makes an admitting fan REFUSE (H) — the redrive and
rework consuming doors never again meet a foreign record there, and R replays
the reviewer's rework-round repro at the real amend door, stopping at the
second amend with the stale file byte-identical. The benign and #835 legs are
green on both sides as the over-refusal / do-not-touch controls. Stdlib only.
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

fresh(ITEM3)                                        # rev1: four-item fan, item 3 done
out = submit({"name": "g68", "nodes": [A_ECHO, wave_fan(2)]})
check("E5 a fan SHRINKING its own roster keeps its out-of-roster item ledger "
      "(same owner at any index — the claim does not evaporate with the item)",
      not out.get("error") and (R / "nodes" / "wave.3.json").exists(),
      json.dumps(out)[:300])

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

# ---------------- H: end to end — the re-ruled admission of a static fan ----------------
# The same shape as the hold at fa076e5b (verdict comment 7527479580), re-ruled by
# the third review (comment 7539021716): node `map.3` commits a FAILED aggregate;
# an amend removes it; an amend admits a static fan `map` with a two-item roster.
# A static fan claims ANY decimal index of its ledger name — exactly as a dynamic
# fan already does — so the second amend is REFUSED with the same ownership error
# legs A-D pin, and nodes/map.3.json survives with its detail. At the held head
# the roster bound made the claim dead weight, the fan landed, and every ledger
# consumer then needed its own patch: redrive got one (bcd77557) yet a rework
# round's whole-ledger unlink still ate the record (leg R). One admission rule
# replaces patching each consuming door. Unlinking the stale record — the repair
# the refusal's own error text names — makes the same amend land, and an ordinary
# redrive afterwards consumes exactly the fan's own ledger and nothing else.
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
_before = snap()
_rqb = (R / "restart.request").read_bytes() if (R / "restart.request").exists() else None
_foreign_before = (R / "nodes" / "map.3.json").read_bytes()
out = submit({"name": "g68", "nodes": [A_ECHO, FAN2]})
check("H2 the two-item static fan amend is REFUSED beside the foreign map.3 record "
      "(a static fan claims every decimal index of its ledger name)",
      refused(out, "nodes/map.3.json"), json.dumps(out)[:400])
_rqnow = (R / "restart.request").read_bytes() if (R / "restart.request").exists() else None
check("H2b the refusal left the prior aggregate byte-identical and wrote nothing "
      "(H1's restart marker is untouched, not a new one)",
      (R / "nodes" / "map.3.json").read_bytes() == _foreign_before and snap() == _before
      and _rqnow == _rqb)
(R / "nodes" / "map.3.json").unlink()          # the repair the refusal's error text names
out = submit({"name": "g68", "nodes": [A_ECHO, FAN2]})
check("H3 the same fan amend lands once the stale record is unlinked (refusal was precise)",
      not out.get("error"), json.dumps(out)[:400])

_fin_byid = {n["id"]: n for n in [A_ECHO, FAN2]}
(R / "nodes" / "map.json").write_text(json.dumps(
    {"status": "failed", "efp": wfcommon.efp(_fin_byid, FAN2), "error": "fan lane died"}))
(R / "nodes" / "map.0.json").write_text(json.dumps(
    {"status": "failed", "efp": wfcommon.efp(_fin_byid, FAN2), "error": "item 0 died"}))

out = door.act_redrive({"run_id": "r68"})
check("H4 ordinary redrive re-drives the fan (ok, map in re_drive, a preserved)",
      out.get("ok") and "map" in (out.get("re_drive") or [])
      and any(p.get("node") == "a" for p in (out.get("preserved") or [])),
      json.dumps(out)[:400])
check("H5 redrive consumed the fan's OWN failed records (aggregate + in-range leg, archived)",
      not (R / "nodes" / "map.json").exists() and not (R / "nodes" / "map.0.json").exists()
      and (R / "nodes" / "map.redrive-history.jsonl").exists()
      and (R / "nodes" / "map.0.redrive-history.jsonl").exists(),
      json.dumps(out)[:400])
check("H6 the foreign stem left no redrive residue: its bytes ended at the door plus the "
      "operator unlink, never at a consuming door",
      not (R / "nodes" / "map.3.json").exists()
      and not (R / "nodes" / "map.3.redrive-history.jsonl").exists())

# ---------------- R: the rework-round repro, re-ruled — refused at admission ----------------
# The third review's repro (verdict comment 7539021716, script force_rework_r68.py):
# rev1 [fix, map.3] with nodes/map.3.json a FAILED aggregate -> amend [fix] -> amend
# [fix, map (static two-item fan after fix), review (rework->fix, holds once),
# report]. At the held head BOTH amends landed, the run drove done, the rework round
# opened, and the round's whole-ledger unlink (wf._rework_record_unlink, wf.py:4301,
# called at 4335/4396 — a name-law unlink with no roster bound at all, and none
# wanted under one admission rule) deleted the admitted foreign map.3.json with no
# archive. Under the one admission rule the fan-admitting amend is itself refused,
# so a round can never stand beside a foreign ledger row: nodes/map.3.json survives
# byte-identical, refused before any write.
FIX_NODE = {"id": "fix", "type": "agent", "goal": "fix the thing"}
REV1 = {"name": "g68", "nodes": [FIX_NODE,
                                 {"id": "map.3", "type": "echo", "output": {"y": 2}}]}
import shutil as _sh
_sh.rmtree(R, ignore_errors=True)
for _d in ("nodes", "gates", "logs"):
    (R / _d).mkdir(parents=True)
(R / "graph.json").write_text(json.dumps(REV1))
(R / "amends.jsonl").write_text("")
_byid = {n["id"]: n for n in REV1["nodes"]}
(R / "nodes" / "fix.json").write_text(json.dumps(
    {"status": "done", "efp": wfcommon.efp(_byid, _byid["fix"]), "output": {"r": 1}}))
(R / "nodes" / "map.3.json").write_text(json.dumps(
    {"status": "failed", "efp": wfcommon.efp(_byid, _byid["map.3"]),
     "error": "ORIG-REWORK: the aggregate's own death"}))
out = submit({"name": "g68", "nodes": [FIX_NODE]})
check("R1 the amend that removes map.3 lands (dead-weight record law)",
      not out.get("error"), json.dumps(out)[:400])
_before = snap()
_rqb = (R / "restart.request").read_bytes() if (R / "restart.request").exists() else None
_foreign_before = (R / "nodes" / "map.3.json").read_bytes()
REV3 = {"name": "g68", "nodes": [
    FIX_NODE,
    dict(FAN2, after=["fix"]),
    {"id": "review", "type": "agent", "after": ["map"],
     "goal": "REVIEW d VERDICT-SEQ r HOLD=0 MUSTFIX=mf",
     "rework": {"to": "fix", "max_iters": 1}},
    {"id": "report", "type": "echo", "after": ["review"], "output": {"z": 1}}]}
out = submit(REV3)
check("R2 the rework-round revision is REFUSED at the door (the reviewer's repro amend)",
      refused(out, "nodes/map.3.json"), json.dumps(out)[:400])
_rqnow = (R / "restart.request").read_bytes() if (R / "restart.request").exists() else None
check("R3 the refusal leaves nodes/map.3.json byte-identical and wrote nothing "
      "(no rework round can ever open over the foreign record)",
      (R / "nodes" / "map.3.json").read_bytes() == _foreign_before and snap() == _before
      and _rqnow == _rqb)

# ---------------- S: a shrunk fan's own out-of-roster FAILED leg is the fan's row ----------------
# The behaviour delta the second review's FOLLOW-UPS named, settled by the third
# review's revert law (comment 7539021716 item 2): admission now gives a static
# fan every decimal index of its ledger name, so the replay delete-set must
# cover the SAME scope. bcd77557's roster bound there was a per-consumer patch:
# it left the fan's OWN stale failed leg standing as dead weight while every
# other failed row is archived. Red at the held head and at the admission
# commit (the bound survives both): the leg is unlinked and archived under the
# fan's own stem, exactly as origin/main does it.
REV4 = {"name": "g68", "nodes": [A_ECHO, wave_fan(4)]}
import shutil as _sh2
_sh2.rmtree(R, ignore_errors=True)
for _d in ("nodes", "gates", "logs"):
    (R / _d).mkdir(parents=True)
(R / "graph.json").write_text(json.dumps(REV4))
(R / "amends.jsonl").write_text("")
_b4 = {n["id"]: n for n in REV4["nodes"]}
(R / "nodes" / "a.json").write_text(json.dumps(
    {"status": "done", "efp": wfcommon.efp(_b4, _b4["a"]), "output": {"x": 1}}))
out = submit({"name": "g68", "nodes": [A_ECHO, wave_fan(2)]})   # 4->2: same owner lands
check("S1 the roster-shrink amend lands (the fan keeps its own out-of-roster ledger)",
      not out.get("error"), json.dumps(out)[:400])
_b2 = {n["id"]: n for n in [A_ECHO, wave_fan(2)]}               # the FAN FAILED under the
(R / "nodes" / "wave.json").write_text(json.dumps(             # CURRENT def (an out-of-
    {"status": "failed", "efp": wfcommon.efp(_b2, _b2["wave"]), # date efp would read
     "error": "fan died"}))                                     # pending, not failed
(R / "nodes" / "wave.3.json").write_text(json.dumps(           # its OWN stale row from
    {"status": "failed", "efp": wfcommon.efp(_b4, _b4["wave"]), # before the shrink
     "error": "item 3 died"}))
out = door.act_redrive({"run_id": "r68"})
check("S2 redrive consumes the fan's own OUT-OF-ROSTER failed leg exactly as main does: "
      "unlinked and archived under the fan's own stem (admission scope == delete-set scope)",
      out.get("ok")
      and not (R / "nodes" / "wave.json").exists()
      and not (R / "nodes" / "wave.3.json").exists()
      and (R / "nodes" / "wave.redrive-history.jsonl").exists()
      and (R / "nodes" / "wave.3.redrive-history.jsonl").exists(),
      json.dumps(out)[:400])

print(f"\n{'ALL PASS' if not fails else 'FAILED (' + str(fails) + ')'}")
sys.exit(1 if fails else 0)
