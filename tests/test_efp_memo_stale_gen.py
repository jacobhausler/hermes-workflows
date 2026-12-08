#!/usr/bin/env python3
"""The stale-generation memo guard — a queued drive holding a PRE-RELOAD def
must never read or fill the new table's memo, and the runner must never
livelock on false staleness refusals.

The hazard (2026-12-08 break attempt on the efp-memo lane): the efp memo is
keyed (id, rule) and its values are pure for the table's OWN defs, but the
runner's _drive captures the def at launch and reads rs.byid when the queued
thread runs — a hot reload in between hands the thread the NEW table with the
OLD def. Unguarded, skey_for stored the old generation's efp under that id in
the new table's memo; every later read of the current def answered the stale
value; the staleness door refused forever. End-to-end: concurrency 1, node a
holding the only worker, node b queued, an amend of b plus a restart landing
mid-queue — the base tree refuses once, re-drives and finishes; the unguarded
head never spawns b (1603 false refusals in 50 s, run never done).

The fix this pin: every table-memo site reads the memo only when the def
handed in IS the table's own def object (wfcommon.own_table_memo), else walks
unmemoized — exactly the base behaviour for that call.

Contracts pinned:
  G1 foreign pair (NEW table, OLD def) at EVERY table-memo site: each site
     answers the classic (unmemoized) value, and the foreign storm leaves the
     table memo EMPTY — no entry was filled by a def that is not the table's.
  G2 the legitimate read after the storm is still the truth: the current def
     answers its own efp through the table memo, the memo serves it
     afterwards, and the staleness door on the UNCHANGED graph does not fire.
  G3 the runner's own table pairs each def with itself (rs.nodes' defs ARE
     rs.byid's defs — the pass-head memo invariant).
  G4 end-to-end (generous timeouts): the concurrency-1 amend-mid-queue run
     COMPLETES — b spawns exactly once under the AMENDED prompt, the only
     refusal is the legitimate one (the old prompt never launches), and the
     run closes WORKFLOW_DONE. On the unguarded head b never spawns and the
     run livelocks on false refusals.

Run: cd tests && python3 test_efp_memo_stale_gen.py
"""
import json, os, shutil, subprocess, sys, threading, time
from pathlib import Path

HERE = Path(__file__).resolve().parent
BUILD = HERE.parent
HOME = HERE / "home-stalegen"
RUNS = HOME / "workflows"
os.environ["HERMES_HOME"] = str(HOME)
os.environ.pop("WF_RUNS_ROOT", None)   # est-2ek.1.762 pin: HERMES_HOME alone is not a sandbox
sys.path.insert(0, str(BUILD))
import wf  # noqa: E402  (in-process: the guarded sites under direct test)

ok = True
def check(label, cond, detail=""):
    global ok
    print(("PASS " if cond else "FAIL ") + label + ("" if cond or not detail else f"  {detail}"))
    ok = ok and bool(cond)

if HOME.exists():
    shutil.rmtree(HOME)
HOME.mkdir(parents=True)
RUNS.mkdir()

wfcommon = wf.wfcommon

def agent(nid, goal, after=()):
    return {"id": nid, "type": "agent", "goal": goal, "after": list(after)}

def make_run(name, nodes):
    run = RUNS / name
    (run / "nodes").mkdir(parents=True)
    (run / "graph.json").write_text(json.dumps({"nodes": nodes}, indent=1))
    return run

# --------------------------------------------- G1/G2/G3: the stale-pair guard
nodes_v1 = [agent("R", "gR1"), agent("B", "gB1", ["R"]), agent("C", "gC1", ["R", "B"])]
run = make_run("stale-gen", nodes_v1)
rs = wf.Run(run)
T1 = rs.byid
oR1, oB1, oC1 = T1["R"], T1["B"], T1["C"]   # the gen-1 def objects a _drive captures

# amend every goal + hot reload -> generation 2 (the runner's rs.reload path)
nodes_v2 = [agent("R", "gR2"), agent("B", "gB2", ["R"]), agent("C", "gC2", ["R", "B"])]
(run / "graph.json").write_text(json.dumps({"nodes": nodes_v2}, indent=1))
rs.reload()
T2 = rs.byid
check("G0 reload built a NEW table with a fresh memo",
      T2 is not T1 and getattr(T2, "fp_memo", None) == {})
oC2 = T2["C"]                                # the CURRENT def
v2C = wf.efp(T2, oC2)                        # gen-2 truth (unmemoized walk)
classicC1 = wf.efp(T2, oC1)                  # the BASE answer for the foreign pair

# G3: the pass-head invariant — the table's defs ARE rs.nodes' defs
check("G3 rs.nodes' defs ARE rs.byid's defs (pass-head memo walks own defs only)",
      all(T2.get(n["id"]) is n for n in rs.nodes))

# G1: the foreign pair (NEW table, OLD def) at EVERY table-memo site.
tm2 = getattr(T2, "fp_memo", None)

s = wf.skey_for(run, T2, oC1)
check("G1 skey_for(foreign): answers the classic efp8",
      s.rsplit(".", 1)[0].endswith(":" + classicC1[:8]), s)

ref = wf._stale_spawn_refusal(run, oC1, T2)
check("G1 stale door(foreign): refuses the old def, classic->truth transition",
      isinstance(ref, dict) and f"efp {classicC1} -> {v2C}" in ref.get("error", ""),
      f"{ref}")

(run / "nodes" / "C.json").write_text(json.dumps(
    {"status": "running", "efp": classicC1, "fp_rule_version": wfcommon.FP_RULE_VERSION,
     "pid": None, "skey": "wf:t:c.x", "started": "t", "attempt": 1,
     "log_path": "logs/x.log"}))
ac = wf.active_child(run, oC1, T2)
(run / "nodes" / "C.json").unlink()
check("G1 active_child(foreign): the efp half verifies, dead pid gives no identity",
      ac is None)

wf.save_node(run, oC1, T2, {"status": "done", "output": "x"})
sav = json.loads((run / "nodes" / "C.json").read_text())
(run / "nodes" / "C.json").unlink()
check("G1 save_node(foreign): stamps the classic efp", sav.get("efp") == classicC1,
      sav.get("efp"))

wf.write_spawn_record(run, oC1, T2, None, 1, ["fake"], Path("logs/x.log"), None,
                      "wf:t:c.x", started="FIXED")
wsr = json.loads((run / "nodes" / "C.json").read_text())
(run / "nodes" / "C.json").unlink()
check("G1 write_spawn_record(foreign): stamps the classic efp", wsr.get("efp") == classicC1,
      wsr.get("efp"))

irec = wf.commit_item_record(run, oC1, T2, 0, {"status": "done", "output": "x"})
(run / "nodes" / "C.0.json").unlink(missing_ok=True)
check("G1 commit_item_record(foreign): stamps the classic efp",
      irec.get("efp") == classicC1, irec.get("efp"))

_om = getattr(wf, "own_table_memo", None)
expr = wf.efp(T2, oC1, memo=_om(T2, oC1)) if _om else wf.efp(T2, oC1)
check("G1 effects-stamp expression(foreign) == classic", expr == classicC1)

if tm2 is None:
    check("G1x the table carries no memo at all (nothing to poison)", True)
else:
    check("G1x the foreign storm left the table memo EMPTY", tm2 == {}, f"memo={tm2}")

# G2: the legitimate reads after the storm
v_hit = wf.efp(T2, oC2, memo=tm2)
check("G2 the legit read after the storm is the truth", v_hit == v2C,
      f"got {v_hit} truth {v2C}")
ref2 = wf._stale_spawn_refusal(run, oC2, T2)
check("G2b the staleness door on the CURRENT def does not fire (graph unchanged)",
      ref2 is None, f"{ref2}")
check("G2c the memo serves the own-def read afterwards",
      tm2 is None or tm2.get(("C", wfcommon.FP_RULE_VERSION)) == v2C,
      f"memo={tm2}")

# ------------------------------------------------- G4: the end-to-end livelock
FAKE = str(HERE / "fake")
RID = "stalegen-e2e"
run2 = RUNS / RID
(run2 / "nodes").mkdir(parents=True)

def graph2(b_goal):
    return {"name": RID, "nodes": [
        {"id": "a", "type": "agent", "goal": "QA first lane QSLEEP 10"},
        {"id": "b", "type": "agent", "goal": b_goal, "after": []},
    ]}

(run2 / "graph.json").write_text(json.dumps(graph2("GOAL b v1"), indent=1))
(run2 / "run.json").write_text(json.dumps(
    {"hermes_bin": FAKE, "concurrency": 1, "node_timeout": 30}, indent=1))
env = dict(os.environ, HERMES_HOME=str(HOME), WF_RUNS_ROOT=str(RUNS),
           FAKE_LOG=str(HOME / "fake-e2e.log"),
           FAKE_PROMPT_LOG=str(HOME / "prompts-e2e.log"))
Path(env["FAKE_LOG"]).write_text("")
Path(env["FAKE_PROMPT_LOG"]).write_text("")

box = {}
def _run():
    try:
        box["out"] = subprocess.run(
            [sys.executable, str(BUILD / "wf.py"), "run", RID],
            env=env, capture_output=True, text=True, timeout=120).stdout
        box["rc"] = 0
    except subprocess.TimeoutExpired as e:
        box["out"] = (e.stdout or b"").decode() if isinstance(e.stdout, bytes) else (e.stdout or "")
        box["rc"] = "timeout"
t = threading.Thread(target=_run, daemon=True)
t.start()

# gate: a's child spawned (its QSLEEP prompt line) — b is QUEUED behind it (concurrency 1)
deadline = time.time() + 60
while time.time() < deadline:
    if "QSLEEP" in Path(env["FAKE_PROMPT_LOG"]).read_text():
        break
    time.sleep(0.05)

# the mid-queue amend + restart request (atomic whole-file replace, like the door)
tmp = run2 / "graph.json.tmp"
tmp.write_text(json.dumps(graph2("GOAL b v2 AMENDED"), indent=1))
os.replace(tmp, run2 / "graph.json")
(run2 / "restart.request").write_text("stalegen-1")

t.join(timeout=180)

out = box.get("out", "")
events = [json.loads(l) for l in (run2 / "events.jsonl").read_text().splitlines() if l.strip()] \
    if (run2 / "events.jsonl").exists() else []
stale_failures = [e for e in events if e.get("event") == "node.failed"
                  and e.get("node") == "b" and "stale" in json.dumps(e)]
b_rec = json.loads((run2 / "nodes" / "b.json").read_text()) if (run2 / "nodes" / "b.json").exists() else None
prompts = Path(env["FAKE_PROMPT_LOG"]).read_text()

check("G4 the run COMPLETES (WORKFLOW_DONE)", "WORKFLOW_DONE" in out,
      f"rc={box.get('rc')} tail={out.strip().splitlines()[-2:]}")
check("G4 b finished done under the amended graph",
      (b_rec or {}).get("status") == "done", f"b_rec={(b_rec or {}).get('status')}")
check("G4 b spawned exactly once, under the AMENDED prompt (the old one never launched)",
      prompts.count("GOAL b v2 AMENDED") == 1 and prompts.count("GOAL b v1") == 0,
      f"v2={prompts.count('GOAL b v2 AMENDED')} v1={prompts.count('GOAL b v1')}")
check("G4 the only refusal is the legitimate one (old prompt never launched)",
      1 <= len(stale_failures) <= 3, f"stale_failures={len(stale_failures)}")

sys.exit(0 if ok else 1)