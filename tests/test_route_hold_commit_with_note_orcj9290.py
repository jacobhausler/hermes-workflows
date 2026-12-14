#!/usr/bin/env python3
"""est-orcj9.290: a POST-COMPLETION route-door challenge must not terminalize
artifact-backed completed work (the incident: a policy-verify node completed
with full VERIFIED output — independent.json, logs, a 415-case suite — and the
runner re-wrote it to failed/route_unavailable -> run.failed, discarding the
harvest; est-91sn6 was re-verified by hand anyway).

Law pinned (operator ruling recorded on the row):
  C1  _route_hold with `route_verified` baked, a contradictory billed
      served_model, and NO require_route key: the completed status rides, the
      record carries the challenge note verbatim as `route_challenge`, and the
      proof STAYS on the def — the void is per record, the note (B2).
  C2  a `partial` harvest takes the same commit-with-note (the harvest and its
      death cause ride untouched beside the note).
  C3  the incident shape end-to-end through the REAL runner: the child bills
      another route, the node commits DONE with the note, exactly ONE
      `node.route_challenge` event carries error_class verbatim (the w56
      stale-receipt sweep still sees the route family), and no node.failed.
  C3b at the settle seam the same posture holds over the billing tables: the
      final row on the pin plus an off-route mid-session call commits DONE with
      a note naming BOTH (est-2ek.1.774's billed_models untouched), the settled
      record and its ONE event land together, and a child with NO skey stays
      never-counted (R2 law).
  C4  the pre-completion face is untouched and fail-closed byte-identically: the
      submit refusal (fallback-ladder surprise), the #641 post-admission re-drive
      refusal and the #483 expressibility refusal all still refuse BEFORE the
      child runs; the require_route:false opt-out still simply passes the hold
      and voids the proof, WITHOUT a note.
  C8  (est-orcj9.644) a FAILED record carries the bill too: _route_hold keeps the
      death cause and stamps the note, the settle seam names every main-loop
      model billed and logs ONE node.route_challenge event, the digest flags the
      dead node as route_challenged, and a record with no route proof invents
      nothing.
Stdlib only; fake launcher + fake core; no network, no live seat.
"""
import copy, importlib, json, os, sqlite3, subprocess, sys, tempfile, types
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))

tmp = tempfile.TemporaryDirectory(prefix=".tmp-rh290-", dir=ROOT / "tests")
import atexit; atexit.register(tmp.cleanup)
HOME = Path(tmp.name)
os.environ["HERMES_HOME"] = str(HOME)
os.environ["WF_RUNS_ROOT"] = str(HOME / "runs")

_fake_agent = types.ModuleType("agent"); _fake_agent.__path__ = []
_fake_ru = types.ModuleType("agent.retry_utils")
_fake_ru.parse_retry_after_seconds = lambda x: None
sys.modules.setdefault("agent", _fake_agent)
sys.modules.setdefault("agent.retry_utils", _fake_ru)

door = importlib.import_module("__init__")
import wf_test_isolation; wf_test_isolation.install(door)
door._CTX = None
door._seat_model_cfg = lambda: {"default": "seat-default", "aliases": {}}
door._seat_aliases = lambda: []
door._seat_default = lambda: "seat-default"
# Same stub as test_route_bake_cron_45b038: force the sibling-interpreter ping so
# the fake core on PYTHONPATH answers even on a runner where the pinned core is
# installed and already imported (the setdefault fake is a no-op in that state,
# and the real call_llm never proves 'vendor-a' alive — the hosted-CI red, run
# 48230339824).
door._import_call_llm = lambda: (_ for _ in ()).throw(ModuleNotFoundError("agent"))
_spawned = []
door._spawn_runner = lambda r: _spawned.append(r.name)

import wf

fails = 0
def check(label, cond, detail=""):
    global fails
    print(("PASS " if cond else "FAIL ") + label + (f"  {str(detail)[:300]}" if detail and not cond else ""))
    fails += 0 if cond else 1

PROOF = "vendor-a/model-pinned"
def pinned(**extra):
    n = {"id": "a", "type": "agent", "goal": "x", "provider": "vendor-a",
         "model": "model-pinned", "route_verified": PROOF}
    n.update(extra)
    return n

# ---- C1: commit-time challenge on a done node -> commit WITH the note --------------
node = pinned()
r = wf._route_hold({"status": "done", "output": {"k": "v"}, "served_model": "model-elsewhere"}, node)
check("C1 done harvest survives the challenge (status, artifacts)",
      r.get("status") == "done" and r.get("output") == {"k": "v"}, r)
check("C1 no terminalization fields invented",
      "error_class" not in r and r.get("error") in (None, ""), r)
check("C1 the note carries the #25 challenge text verbatim",
      isinstance(r.get("route_challenge"), str)
      and "route_unavailable: node billed 'model-elsewhere'" in r["route_challenge"]
      and PROOF in r["route_challenge"], r)
check("C1 the contradicted proof STAYS on the def (B2: the void is per record, the note)",
      node.get("route_verified") == PROOF, node)
r2 = wf._route_hold(dict(r), node)
check("C1 stable: a second hold on the same contradiction re-fires the SAME note",
      r2 == r and r2["status"] == "done", r2)

# ---- C2: partial harvest rides too, death cause untouched ---------------------------
node_p = pinned()
rp = wf._route_hold({"status": "partial", "harvest": {"answer": 1}, "error_class": "timeout",
                     "served_model": "model-elsewhere"}, node_p)
check("C2 partial harvest keeps status, harvest and death class, gains the note",
      rp.get("status") == "partial" and rp.get("harvest") == {"answer": 1}
      and rp.get("error_class") == "timeout" and rp.get("route_challenge"), rp)

# ---- C4a: the opt-out is untouched: passes WITHOUT a note, proof voided ------------
node_o = pinned(require_route=False)
ro = wf._route_hold({"status": "done", "served_model": "model-elsewhere"}, node_o)
check("C4a require_route:false opt-out unchanged: silent pass, proof voided",
      ro.get("status") == "done" and "route_challenge" not in ro and "route_verified" not in node_o,
      (ro, node_o))

# ---- C3: the incident shape through the REAL runner ----------------------------------
# Fake core (door ping lane) + fake launcher, same harness shape as
# test_route_bake_cron_45b038: the ping child records the explicit-route call and
# answers with the served route the test asks it to. FAKE_API_CALLS makes the
# fake child register its own --continue session row in state.db (model 'fake'),
# so the billing join — not a hand-seeded title — carries the contradiction: the
# minted skey carries a uuid nonce no test can predict.
bindir = HOME / "venv" / "bin"; bindir.mkdir(parents=True)
(bindir / "python").symlink_to(sys.executable)
launcher = bindir / "hermes"
launcher.write_text("#!/bin/sh\nexit 0\n")
launcher.chmod(0o755)
os.environ["HERMES_WF_HERMES_BIN"] = str(launcher)
core = HOME / "fake-core"
(core / "agent").mkdir(parents=True); (core / "agent" / "__init__.py").write_text("")
(core / "hermes_cli").mkdir(); (core / "hermes_cli" / "__init__.py").write_text("")
(core / "hermes_cli" / "models.py").write_text(
    'import json, os\n\n'
    'def cached_provider_model_ids(provider, **kw):\n'
    '    return json.loads(os.environ.get("WF_FAKE_CATALOG") or \'["model-pinned"]\')\n')
(core / "agent" / "auxiliary_client.py").write_text(
    'import json, os\n\n'
    'def call_llm(*, task, provider, model, messages, max_tokens, timeout, route_info):\n'
    '    route_info.update(json.loads(os.environ.get("WF_FAKE_ROUTE") or\n'
    '                                 json.dumps(dict(provider=provider, model=model))))\n'
    '    return "pong"\n')
os.environ["PYTHONPATH"] = str(core) + os.pathsep + os.environ.get("PYTHONPATH", "")
os.environ["WF_FAKE_ROUTE"] = json.dumps({"provider": "vendor-a", "model": "model-pinned"})

answer = door.act_run({"graph": {"name": "rh290", "nodes": [pinned()]}})
rid = answer.get("run_id")
check("C3 alive pin launches through the door", bool(rid), answer)
run = HOME / "runs" / rid
baked = json.loads((run / "graph.json").read_text())["nodes"][0]
check("C3 the door baked the alive proof", baked.get("route_verified") == PROOF, baked)
fake = HOME / "fake-hermes"
import shutil; shutil.copy(ROOT / "tests" / "fake_hermes.py", fake); fake.chmod(0o755)
run_json = json.loads((run / "run.json").read_text())
run_json["hermes_bin"] = str(fake); run_json["node_timeout"] = 60
(run / "run.json").write_text(json.dumps(run_json))
pr = subprocess.run([sys.executable, str(ROOT / "wf.py"), "run", str(run)],
                    env=dict(os.environ, HERMES_HOME=str(HOME), WF_TEST_SCRATCH="1",
                             WF_FAKE_ROUTE="", FAKE_API_CALLS="2"),
                    capture_output=True, text=True, timeout=180)
rec = json.loads((run / "nodes" / "a.json").read_text())
events = [json.loads(l) for l in (run / "events.jsonl").read_text().splitlines()]
check("C3 the real runner finishes DONE, not FAILED (the incident shape)",
      "WORKFLOW_DONE" in pr.stdout and rec.get("status") == "done",
      f"stdout={pr.stdout[-300:]} rec={ {k: rec.get(k) for k in ('status', 'error_class', 'error')} }")
check("C3 the served contradiction is still the truth of the record",
      rec.get("served_model") == "fake", rec)
check("C3 the committed node record carries the challenge note",
      isinstance(rec.get("route_challenge"), str)
      and "route_unavailable: node billed 'fake'" in rec["route_challenge"], rec)
chal = [e for e in events if e.get("event") == "node.route_challenge"]
check("C3 the challenge is loud ONCE with the route-family error_class verbatim",
      len(chal) == 1 and chal[0].get("node") == "a"
      and chal[0].get("error_class") == "route_unavailable"
      and chal[0].get("error") == rec.get("route_challenge"), chal)
check("C3 the challenged node never produced a node.failed",
      not [e for e in events if e.get("event") == "node.failed"], events[-4:])

# ---- C3b: the settle seam over seeded billing tables (the mid-session face) --------
# The minted skey is unpredictable, so this leg drives the seam with its own
# known title, exactly like test_route_bake_cron_45b038.
answer_b = door.act_run({"graph": {"name": "rh290b", "nodes": [pinned()]}})
rid_b = answer_b.get("run_id")
run_b = HOME / "runs" / rid_b
baked_b = json.loads((run_b / "graph.json").read_text())["nodes"][0]
SESSIONS_DDL = ("create table if not exists sessions (id text primary key, title text, model text, "
                "billing_provider text, input_tokens int, output_tokens int, cache_read_tokens int, "
                "reasoning_tokens int, api_call_count int, tool_call_count int, estimated_cost_usd real, "
                "last_activity_at real, last_activity_description text, ended_at real, started_at real)")
USAGE_DDL = ("create table if not exists session_model_usage (session_id text, model text, "
             "billing_provider text, task text, api_call_count int)")
title_b = f"wf:{rid_b}:a:abc12345#a1"
skey_b = title_b.split("#a", 1)[0]
db = sqlite3.connect(HOME / "state.db")
db.execute(SESSIONS_DDL); db.execute(USAGE_DDL)
db.execute("insert into sessions (id,title,model,billing_provider,api_call_count,started_at) "
           "values (?,?,?,?,?,?)", ("seedb", title_b, "model-pinned", "vendor-x", 2, 1.0))
db.executemany("insert into session_model_usage values (?,?,?,?,?)", [
    ("seedb", "aux-fallback", "vendor-y", "", 1),
    ("seedb", "model-pinned", "vendor-a", "", 1),
    ("seedb", "aux-model", "vendor-y", "aux-task", 1)])
db.commit(); db.close()
# the R2 neighbour: NO billing evidence at all is never a contradiction.
res_noskey = wf._stamp_served({"_run": run_b}, {"status": "done", "skey": None,
                                                "output": {"v": 1}}, copy.deepcopy(baked_b))
check("C3b no skey: unknown served stays never-counted (R2 law untouched)",
      res_noskey.get("status") == "done" and "route_challenge" not in res_noskey
      and "billed_models" not in res_noskey, res_noskey)
node_b = copy.deepcopy(baked_b)
res_b = wf._stamp_served({"_run": run_b}, {"status": "done", "skey": skey_b,
                                           "output": {"v": 1}}, node_b)
check("C3b mid-session contradiction: done, never terminalized",
      res_b.get("status") == "done" and "error_class" not in res_b, res_b)
check("C3b billed_models still ride a challenged record (aux task excluded)",
      sorted(res_b.get("billed_models") or []) == ["aux-fallback", "model-pinned"],
      res_b.get("billed_models"))
check("C3b the note names BOTH the final and the off-route mid-session model",
      "final served_model 'model-pinned'" in res_b.get("route_challenge", "")
      and "mid-session call billed 'aux-fallback'" in res_b.get("route_challenge", ""),
      res_b.get("route_challenge"))
check("C3b the challenge leaves the def's proof intact (B2: per-record void; re-fire = same note)",
      node_b.get("route_verified") == PROOF, node_b)
chal_b = [json.loads(l) for l in (run_b / "events.jsonl").read_text().splitlines()
          if json.loads(l).get("event") == "node.route_challenge"]
check("C3b the settle seam logs ONE event carrying the verbatim note",
      len(chal_b) == 1 and chal_b[0].get("node") == "a"
      and chal_b[0].get("error_class") == "route_unavailable"
      and chal_b[0].get("error") == res_b["route_challenge"], chal_b)

# ---- C5: two fan-out items through ONE shared def (est-orcj9.290 B2) -------------
# Every item of a fan-out commits through the same node def (wf.py 14028), so the
# challenge must void the proof PER ITEM (the note on the record), never on the
# shared def: at the pre-fix head the first item's pop left item 1 a silent clean
# done that was billed off-route (reviewer probe_fanout_shared_def.py).
answer_c = door.act_run({"graph": {"name": "rh290c", "nodes": [pinned()]}})
run_c = HOME / "runs" / answer_c.get("run_id")
def_c = copy.deepcopy(json.loads((run_c / "graph.json").read_text())["nodes"][0])
db = sqlite3.connect(HOME / "state.db")
db.execute(SESSIONS_DDL); db.execute(USAGE_DDL)
db.executemany("insert into sessions (id,title,model,billing_provider,api_call_count,started_at) "
               "values (?,?,?,?,?,?)", [
    ("seedc0", "wf:rh290c:a:aa00aa00", "model-elsewhere", "vendor-x", 1, 1.0),
    ("seedc1", "wf:rh290c:a:bb00bb00", "model-elsewhere", "vendor-x", 1, 2.0)])
db.executemany("insert into session_model_usage values (?,?,?,?,?)", [
    ("seedc0", "model-elsewhere", "vendor-x", "", 1),
    ("seedc1", "model-elsewhere", "vendor-x", "", 1)])
db.commit(); db.close()
item_recs = []
for ix in (0, 1):
    item_recs.append(wf._stamp_served({"_run": run_c}, {"status": "done", "skey": f"wf:rh290c:a:{'aa00aa00' if ix == 0 else 'bb00bb00'}",
                                                       "output": {"v": ix}}, def_c, index=ix))
check("C5 item 0 commits DONE with the note and its billed_models",
      item_recs[0].get("status") == "done"
      and "route_unavailable: node billed 'model-elsewhere'" in (item_recs[0].get("route_challenge") or "")
      and item_recs[0].get("billed_models") == ["model-elsewhere"], item_recs[0])
check("C5 item 1 KEEPS the shared def's proof: its own challenge, same note, own billed_models",
      item_recs[1].get("status") == "done"
      and "route_unavailable: node billed 'model-elsewhere'" in (item_recs[1].get("route_challenge") or "")
      and item_recs[1].get("billed_models") == ["model-elsewhere"]
      and item_recs[1]["route_challenge"] == item_recs[0]["route_challenge"], item_recs[1])
check("C5 the shared def is untouched: the challenge voids per record, never on the def",
      def_c.get("route_verified") == PROOF, def_c)
chal_c = [json.loads(l) for l in (run_c / "events.jsonl").read_text().splitlines()
          if json.loads(l).get("event") == "node.route_challenge"]
check("C5 ONE event per challenged item, each carrying its own index",
      len(chal_c) == 2 and [e.get("index") for e in chal_c] == [0, 1]
      and all(e.get("node") == "a" and e.get("error_class") == "route_unavailable"
              and e.get("error") == item_recs[0]["route_challenge"] for e in chal_c), chal_c)

# ---- C6 (est-sy342.104 F7/F8): the fan-out leg through the REAL runner --------------
# The same contradiction as a two-item fan-out driven end-to-end: every item must
# commit the challenge NOTE on its canonical record (nodes/a.<i>.json — the #907
# whitelist silently dropped it, so the item files read clean done while the note
# only reached the aggregate's output.all_results), and every node.route_challenge
# event must carry its item index FROM THE COMMIT SITE: C5 above pins the
# threading only by calling _stamp_served directly, so deleting index=i at the
# fan-out commit site (wf.py) stayed green — this leg reddens that mutation.
os.environ["WF_FAKE_ROUTE"] = json.dumps({"provider": "vendor-a", "model": "model-pinned"})
answer_f = door.act_run({"graph": {"name": "rh290f", "nodes": [
    pinned(fanout={"items": ["x0", "x1"]})]}})
run_f = HOME / "runs" / answer_f.get("run_id")
run_json_f = json.loads((run_f / "run.json").read_text())
run_json_f["hermes_bin"] = str(fake); run_json_f["node_timeout"] = 60
(run_f / "run.json").write_text(json.dumps(run_json_f))
pr_f = subprocess.run([sys.executable, str(ROOT / "wf.py"), "run", str(run_f)],
                      env=dict(os.environ, HERMES_HOME=str(HOME), WF_TEST_SCRATCH="1",
                               WF_FAKE_ROUTE="", FAKE_API_CALLS="2",
                               WORKFLOW_SPAWN_SPACING_S="0"),
                      capture_output=True, text=True, timeout=180)
ev_f = [json.loads(l) for l in (run_f / "events.jsonl").read_text().splitlines()]
item0 = json.loads((run_f / "nodes" / "a.0.json").read_text())
item1 = json.loads((run_f / "nodes" / "a.1.json").read_text())
check("C6 the real-runner fan-out finishes DONE (the note is never a death)",
      "WORKFLOW_DONE" in pr_f.stdout
      and item0.get("status") == "done" and item1.get("status") == "done"
      and not [e for e in ev_f if e.get("event") == "node.failed"],
      f"stdout={pr_f.stdout[-300:]} i0={ {k: item0.get(k) for k in ('status', 'error_class')} }")
check("C6 F7: both canonical item records carry the challenge note verbatim",
      isinstance(item0.get("route_challenge"), str)
      and "route_unavailable: node billed 'fake'" in item0["route_challenge"]
      and item0.get("route_challenge") == item1.get("route_challenge"),
      {"a.0": item0.get("route_challenge"), "a.1": item1.get("route_challenge")})
chal_f = [e for e in ev_f if e.get("event") == "node.route_challenge"]
check("C6 F8: ONE event per item, index (0, 1) threaded through the fan-out commit site",
      len(chal_f) == 2 and {e.get("index") for e in chal_f} == {0, 1}
      and all(e.get("node") == "a" and e.get("error_class") == "route_unavailable"
              and e.get("error") == item0.get("route_challenge") for e in chal_f), chal_f)

# ---- F1 (est-sy342.104): the challenge is loud on the operator surfaces -----------------
# The operator ruling on hold 7557515997: F1 is a READ-MODEL ask, not a `when:` ask.
# For the C3 incident shape the challenge now rides all three surfaces the run
# operator reads — the status node row, this run's summary.md status line, and the
# run.done digest. The served meta-ref set stays EXACTLY main's (the door keeps
# refusing meta.<node>.route_challenge on both surfaces — pinned in
# tests/test_g6_meta_ref_door_xgop6.py).
_summ_c3 = (run / "summary.md").read_text()
_a_lines = [ln for ln in _summ_c3.splitlines() if ln.startswith("## a ")]
check("F1 summary.md names the challenge on the challenged node's status line",
      _a_lines == ["## a — done (route_challenge)"], _a_lines)
_dg_c3 = wf._terminal_digest(run)
check("F1 the run.done digest names the challenged node",
      _dg_c3 == {"counts": {"done": 1}, "route_challenged": ["a"]}, _dg_c3)
for _det in (None, "full"):
    _args = {"action": "status", "run_id": rid}
    if _det:
        _args["detail"] = _det
    _row = door.act_status(_args).get("nodes", {}).get("a", {})
    check(f"F1 status detail={_det}: the node row carries the verbatim challenge note",
          _row.get("route_challenge") == rec.get("route_challenge"), sorted(_row))

# ---- F1 guard: no challenge = every surface stays byte-identical to main -----------------
# The same pinned shape with NO billing evidence (served unknown, the R2 never-a-
# contradiction face): the new keys must be absent, never empty or always-present —
# digest == main's exact bytes, summary.md line == main's exact line, and no
# route_challenge token anywhere in the status payload.
os.environ["WF_FAKE_ROUTE"] = json.dumps({"provider": "vendor-a", "model": "model-pinned"})
answer_u = door.act_run({"graph": {"name": "rh290clean", "nodes": [pinned()]}})
rid_u = answer_u.get("run_id")
check("F1-guard the unchallenged run launches", bool(rid_u), answer_u)
run_u = HOME / "runs" / rid_u
run_json_u = json.loads((run_u / "run.json").read_text())
run_json_u["hermes_bin"] = str(fake); run_json_u["node_timeout"] = 60
(run_u / "run.json").write_text(json.dumps(run_json_u))
pr_u = subprocess.run([sys.executable, str(ROOT / "wf.py"), "run", str(run_u)],
                      env=dict(os.environ, HERMES_HOME=str(HOME), WF_TEST_SCRATCH="1"),
                      capture_output=True, text=True, timeout=180)
rec_u = json.loads((run_u / "nodes" / "a.json").read_text())
check("F1-guard the unchallenged node commits done with no note",
      "WORKFLOW_DONE" in pr_u.stdout and rec_u.get("status") == "done"
      and "route_challenge" not in rec_u, rec_u)
_summ_u = (run_u / "summary.md").read_text()
check("F1-guard summary.md's status line is main's bytes on an unchallenged run",
      [ln for ln in _summ_u.splitlines() if ln.startswith("## a ")] == ["## a — done"],
      _summ_u)
check("F1-guard the run.done digest carries no challenge key on an unchallenged run",
      wf._terminal_digest(run_u) == {"counts": {"done": 1}}, wf._terminal_digest(run_u))
for _det in (None, "full"):
    _args = {"action": "status", "run_id": rid_u}
    if _det:
        _args["detail"] = _det
    _s = json.dumps(door.act_status(_args), default=str)
    check(f"F1-guard status detail={_det} names no challenge on an unchallenged run",
          "route_challenge" not in _s, _s[:200])

# ---- C7 (est-sy342.104 F2/F3): the hold's own text names the commit-with-note era ----
# #907 replaced the post-completion terminalization; the hold's docstring first
# paragraph still promised "failed, error_class=route_unavailable" and the note's
# remedy clause still advertised the pre-#907 delete-the-record trick (under
# commit-with-note a re-drive re-fires the note, so the remedy never dies).
_note7 = wf._route_hold({"status": "done", "served_model": "model-elsewhere"},
                        pinned())["route_challenge"]
check("C7 F3: the note names the re-fire posture, not the delete-the-record remedy",
      "delete the node record first" not in _note7
      and "re-drive re-fires the same note" in _note7
      and "require_route: false" in _note7, _note7)
_doc7 = wf._route_hold.__doc__ or ""
check("C7 F2: the docstring first paragraph no longer promises a terminalization",
      "means the child billed someone else: failed" not in _doc7
      and "route_challenge" in _doc7, _doc7[:400])
_gram7 = (ROOT / "references" / "grammar.md").read_text(encoding="utf-8")
_dt7 = (ROOT / "references" / "death-table.md").read_text(encoding="utf-8")
_row7 = [ln for ln in _dt7.splitlines() if ln.startswith("| `route_unavailable`")]
check("C7 F4: grammar.md's route-hold line names the note posture, not a commit-time death",
      "a contradiction commits `failed`/`route_unavailable`" not in _gram7
      and "commits the record (done, partial or failed) with a `route_challenge` note" in _gram7)
check("C7 F4: the death-table row surfaces the note, not node.failed at the commit hold",
      len(_row7) == 1 and "node.route_challenge" in _row7[0]
      and "`node.failed` at the commit hold" not in _row7[0], _row7)

# ---- C8 (est-orcj9.644): a FAILED record carries the billing evidence too ----------
# Field shape (29/29 pinned study nodes): a child died declared_failure AFTER the
# host's fallback ladder swapped the main loop mid-session. sessions.model keeps
# the FIRST accounted route (core: one row cannot represent mixed usage), so the
# record read served_model=<pin> with no billed_models and no route_challenge — the
# whole-attempt bill on another model/provider was invisible. The probe's
# done/partial gate was the pre-#907 terminalizing-era guard; the note never
# terminalizes, so every committed record with route evidence owes the bill.
_c8_node = pinned()
_c8 = wf._route_hold({"status": "failed", "error_class": "declared_failure",
                      "error": "child declared failure",
                      "served_model": "model-elsewhere"}, _c8_node)
check("C8a a failed record keeps its death cause and gains the challenge note",
      _c8.get("status") == "failed" and _c8.get("error_class") == "declared_failure"
      and _c8.get("error") == "child declared failure"
      and "route_unavailable: node billed 'model-elsewhere'" in (_c8.get("route_challenge") or ""),
      _c8)
_a8 = door.act_run({"graph": {"name": "rh290dead", "nodes": [pinned()]}})
run_8 = HOME / "runs" / _a8.get("run_id")
def_8 = copy.deepcopy(json.loads((run_8 / "graph.json").read_text())["nodes"][0])
skey_8 = f"wf:{run_8.name}:a:dead8eef"
title_8 = skey_8 + "#a1"
db = sqlite3.connect(HOME / "state.db")
db.execute(SESSIONS_DDL); db.execute(USAGE_DDL)
db.execute("insert into sessions (id,title,model,billing_provider,api_call_count,started_at) "
           "values (?,?,?,?,?,?)", ("seed8fail", title_8, "model-pinned", "vendor-a", 3, 1.0))
db.executemany("insert into session_model_usage values (?,?,?,?,?)", [
    ("seed8fail", "model-pinned", "vendor-a", "", 2),
    ("seed8fail", "model-elsewhere", "vendor-y", "", 1)])
db.commit(); db.close()
res_8 = wf._stamp_served({"_run": run_8},
                         {"status": "failed", "error_class": "declared_failure",
                          "error": "child declared failure", "skey": skey_8},
                         copy.deepcopy(def_8))
check("C8b a dead record keeps its death cause and names every billed model",
      res_8.get("status") == "failed" and res_8.get("error_class") == "declared_failure"
      and res_8.get("error") == "child declared failure"
      and sorted(res_8.get("billed_models") or []) == ["model-elsewhere", "model-pinned"], res_8)
check("C8b the note names the initial-pin final row and the mid-session off-route model",
      "final served_model 'model-pinned'" in (res_8.get("route_challenge") or "")
      and "mid-session call billed 'model-elsewhere'" in res_8.get("route_challenge", ""),
      res_8.get("route_challenge"))
chal_8 = [json.loads(l) for l in (run_8 / "events.jsonl").read_text().splitlines()
          if json.loads(l).get("event") == "node.route_challenge"]
check("C8b the challenge is loud ONCE with the route family verbatim",
      len(chal_8) == 1 and chal_8[0].get("node") == "a"
      and chal_8[0].get("error_class") == "route_unavailable"
      and chal_8[0].get("error") == res_8.get("route_challenge"), chal_8)
import wfcommon as _wc8
res_8["efp"] = _wc8.efp({"a": def_8}, def_8)
(run_8 / "nodes").mkdir(exist_ok=True)
(run_8 / "nodes" / "a.json").write_text(json.dumps(res_8))
_dg8 = wf._terminal_digest(run_8)
check("C8b the digest flags the dead record as route_challenged beside its failure",
      _dg8 == {"counts": {"failed": 1},
               "failed": [{"node": "a", "error_class": "declared_failure"}],
               "route_challenged": ["a"]}, _dg8)
# guard: a dead record whose build never had a route proof stays byte-identical
_leg8 = wf._stamp_served({"_run": run_8},
                         {"status": "failed", "error_class": "declared_failure", "skey": skey_8},
                         {"id": "a", "type": "agent", "goal": "x", "provider": "vendor-a",
                          "model": "model-pinned"})
check("C8-guard a dead record with no route proof invents no billing evidence",
      "billed_models" not in _leg8 and "route_challenge" not in _leg8, _leg8)

# ---- C4b: the pre-spawn face stays fail-closed, byte-identical ----------------------
ref = wf._route_substitution_refusal({"_run": run}, {"id": "a", "type": "agent",
                                                     "provider": "vendor-a", "model": "other-model"}, 5)
check("C4b #641 post-admission re-drive refusal still typed route_substitution_denied",
      isinstance(ref, dict) and ref.get("error_class") == "route_substitution_denied", ref)
bare = wf._spawn_expressibility_refusal({"_run": run},
                                        {"id": "a", "type": "agent", "goal": "x",
                                         "provider": "vendor-a", "model": "model-pinned",
                                         "route_verified": PROOF},
                                        ["/bin/hermes", "chat"], 1)
check("C4b #483 pre-Popen expressibility refusal still typed route_inexpressible",
      bare is not None and bare.get("error_class") == "route_inexpressible", bare)
os.environ["WF_FAKE_ROUTE"] = json.dumps({"provider": "ladder", "model": "surprise"})
_n_before = len(_spawned)
out_dead = door.act_run({"graph": {"name": "rh290-dead", "nodes": [
    {"id": "a", "type": "agent", "goal": "x", "provider": "vendor-a", "model": "model-pinned"}]}})
check("C4b fallback-ladder surprise on an enforced pin still refuses AT SUBMIT, nothing spawned",
      "error" in out_dead and "FALLBACK LADDER" in out_dead.get("error", "").upper()
      and len(_spawned) == _n_before, out_dead)

# ---- F6 (est-sy342.104): the five route-family test files end with a final newline ---
for _f6 in ("test_require_route_25.py", "test_route_bake_cron_45b038.py",
            "test_route_hold_optout_retry_w56.py", "test_route_identity_699.py",
            "test_route_hold_commit_with_note_orcj9290.py"):
    check(f"F6 {_f6} ends with a final newline",
          (ROOT / "tests" / _f6).read_bytes().endswith(b"\n"))

print("ALL PASS" if fails == 0 else f"FAILURES: {fails}")
sys.exit(0 if fails == 0 else 1)
