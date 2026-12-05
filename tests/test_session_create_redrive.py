#!/usr/bin/env python3
"""est-sy342.2 / est-orcj9.110 — session_create_failed self-heals.

Field shape (live v2.3.1, run 20261205-115318-hw-w2-apply-rung20, width 20):
under a launch burst the gateway answers session.create slower than the CLI's
30 s RPC budget; the child dies rc=1 printing

    Gateway connection failed; no local fallback (TimeoutError)
    Gateway did not answer session.create
    No session found matching 'wf:...#a0' and a new titled session could not be created.

Before this change the class was ladder-TERMINAL: attempts 1, no retry event,
60 of 104 items dead-lettered in a storm the identical items survived minutes
later. The engine now runs a dedicated rung (items AND plain nodes):

  * bounded re-drive — default 4 (create_retry.cap, 0..8; 0 disables), every
    re-drive a FRESH session (fresh skey per respawn, never --continue);
  * jittered exponential backoff from 20 s, ceiling 300 s, ±20 % (retuned per
    run through run.json meta `create_retry` — the door's channel);
  * every re-drive draws the ONE shared per-run retry budget;
  * door-aware pacing: the whole backoff window is stamped as the run's
    spawn-pace deadline — further NEW spawns hold at the pace seam (before
    door and seat) instead of burning the queue;
  * fail-closed: a harvest on the record or a dead attempt whose ledger billed
    api/tool calls outranks the rung (terminal as before); past the cap the
    class commits UNRENAMED (never transport_exhausted — the transient ladder
    never saw this class).

Run: cd tests && python3 test_session_create_redrive.py
"""
import json, os, re, shutil, subprocess, sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
BUILD = HERE.parent
HOME = HERE / "home_scf"
RUNS = HOME / "workflows"
FAKE = str(HERE / "fake")
os.environ["HERMES_HOME"] = str(HOME)
os.environ["WF_RUNS_ROOT"] = str(RUNS)
sys.path.insert(0, str(BUILD))
import wf  # noqa: E402
wfcommon = wf.wfcommon

ok = True
def check(label, cond, detail=""):
    global ok
    print(("PASS " if cond else "FAIL ") + label + ("" if cond or not detail else f"  {detail}"))
    ok = ok and bool(cond)

MARKER_A = "No session found matching 'wf:r:n:0:x.y#a0' and a new titled session could not be created."

def mk(run_id, nodes, **meta):
    r = RUNS / run_id
    shutil.rmtree(r, ignore_errors=True)
    (r / "nodes").mkdir(parents=True); (r / "gates").mkdir()
    (r / "graph.json").write_text(json.dumps({"name": run_id, "nodes": nodes}))
    m = {"hermes_bin": FAKE, "concurrency": 4, "node_timeout": 30}; m.update(meta)
    (r / "run.json").write_text(json.dumps(m))
    return r

def wf_run(run_id, extra_env=None, timeout=180):
    env = dict(os.environ, HERMES_HOME=str(HOME), WF_RUNS_ROOT=str(RUNS),
               FAKE_LOG=str(HOME / "fake.log"), **(extra_env or {}))
    return subprocess.run([sys.executable, str(BUILD / "wf.py"), "run", run_id],
                          env=env, capture_output=True, text=True, timeout=timeout).stdout.strip()

def rec_of(r, nid):
    return json.loads((r / "nodes" / f"{nid}.json").read_text())

def spawns_of(run_id):
    return len(list((RUNS / run_id / "logs").glob("*.log")))

def events(r):
    try:
        return [json.loads(l) for l in (r / "events.jsonl").read_text().splitlines()]
    except FileNotFoundError:
        return []

def cont_keys(argv_log):
    lines = [l for l in argv_log.read_text().splitlines() if l.strip()] if argv_log.exists() else []
    return [re.search(r"--continue (\S+)", l).group(1)
            for l in lines if re.search(r"--continue (\S+)", l)]

SCHEMA = {"type": "object", "properties": {"result": {"type": "string"}}, "required": ["result"]}
FAST = {"cap": 4, "base_s": 0.2, "ceiling_s": 0.4, "jitter": 0.0}   # test-sized schedule

# ---- unit: the two-sided identity pin ----
check("unit: verbatim refusal line pins the class", wf._is_session_create_line(MARKER_A) is True)
check("unit: prefix without the closing phrase is NOT the pin",
      wf._is_session_create_line("No session found matching 'wf:x#a0' and prose") is False)
check("unit: closing phrase without the quoted wf: opening is NOT the pin",
      wf._is_session_create_line("No session found matching xx and a new titled session could not be created.") is False)
check("unit: prose carrying the phrase inside a sentence is NOT the pin",
      wf._is_session_create_line("The CLI previously said: " + MARKER_A) is False)
check("unit: the pin still drives _classify_rc_output",
      wf._classify_rc_output("banner\n" + MARKER_A) == ("session_create_failed", MARKER_A))

# ---- unit: the create_retry config (door channel, validated, defaulted) ----
check("unit: defaults are 4 re-drives, 20 s base, 300 s ceiling, ±20 %",
      wf._create_retry_conf({}) == (4, 20.0, 300.0, 0.2), str(wf._create_retry_conf({})))
check("unit: a partial block keeps per-key defaults",
      wf._create_retry_conf({"create_retry": {"cap": 0}}) == (0, 20.0, 300.0, 0.2))
check("unit: out-of-range / wrong-type values fall to defaults, valid ones ride",
      wf._create_retry_conf({"create_retry": {"cap": 9, "base_s": True, "jitter": 0.0}})
      == (4, 20.0, 300.0, 0.0))

# ---- membership: its own rung, not the other ladders ----
check("session_create_failed is in ERROR_CLASSES", "session_create_failed" in wf.ERROR_CLASSES)
check("it is NOT in the Q4 _RETRYABLE_CLASSES (no ladder burn)",
      "session_create_failed" not in wf._RETRYABLE_CLASSES)
check("it is NOT in _BOUNDED_RETRY_CLASSES (the create rung owns it, its own schedule)",
      "session_create_failed" not in wf._BOUNDED_RETRY_CLASSES)

shutil.rmtree(HOME, ignore_errors=True)
HOME.mkdir(parents=True); RUNS.mkdir()
(HOME / "fake.log").write_text("")

# ---- e2e ITEM shape: K=2 create deaths per item, then success -> done at K+1 ----
argv1 = HOME / "argv1.log"
r = mk("scf-recover", [{"id": "lanes", "type": "agent",
                        "fanout": {"items": ["i1", "i2"], "goal": "REVIEW scf item {item}",
                                   "schema": SCHEMA}}],
       create_retry=dict(FAST))
out = wf_run("scf-recover", {"FAKE_MODE": "create_fail", "FAKE_CREATE_FAILS": "2",
                             "FAKE_ATTEMPT_DIR": str(HOME / "att1"),
                             "FAKE_ARGV_LOG": str(argv1), "WORKFLOW_DOOR": "off"})
rec = rec_of(r, "lanes")
evs = events(r)
allres = (rec.get("output") or {}).get("all_results") or []
check("e2e item: K=2 create deaths heal — node DONE",
      rec["status"] == "done" and len(allres) == 2
      and all(a["status"] == "done" for a in allres), str(rec)[:400])
check("e2e item: every item committed attempts K+1 = 3",
      sorted(a["attempts"] for a in allres) == [3, 3],
      str([a.get("attempts") for a in allres]))
check("e2e item: attempts_log carries both create deaths per item (fresh_session)",
      all(len(a.get("attempts_log") or []) == 2
          and all(x["error_class"] == "session_create_failed" and x.get("fresh_session")
                  for x in a["attempts_log"]) for a in allres),
      str([a.get("attempts_log") for a in allres]))
retrying = [e for e in evs if e.get("event") == "item.retrying"
            and e.get("error_class") == "session_create_failed"]
check("e2e item: item.retrying error_class=session_create_failed with backoff (before the wait)",
      len(retrying) == 4 and all(e.get("backoff_s", 0) > 0 and e.get("fresh_session")
                                 and e.get("paced_run") for e in retrying),
      str(retrying)[:300])
check("e2e item: item.retry logged the fresh-session re-drive reason",
      sum(1 for e in evs if e.get("event") == "item.retry"
          and e.get("error_class") == "session_create_failed"
          and e.get("fresh_session") is True
          and "re-drive" in (e.get("reason") or "")) == 4)
keys = cont_keys(argv1)
check("e2e item: every re-drive is a FRESH session key (no --continue reuse: all a0, "
      "distinct suffixes)",
      len(keys) >= 4 and len(set(keys)) == len(keys)
      and all(k.endswith("#a0") for k in keys), str(keys))
check("e2e item: run closes done", out.startswith("WORKFLOW_DONE scf-recover"), out[-200:])

# ---- e2e PLAIN-NODE shape: one death, one re-drive, done at 2 ----
r2 = mk("scf-solo", [{"id": "a", "type": "agent", "goal": "REVIEW scf solo",
                      "schema": SCHEMA}], create_retry=dict(FAST))
out2 = wf_run("scf-solo", {"FAKE_MODE": "create_fail", "FAKE_CREATE_FAILS": "1",
                           "FAKE_ATTEMPT_DIR": str(HOME / "att2"), "WORKFLOW_DOOR": "off"})
rec2 = rec_of(r2, "a")
evs2 = events(r2)
check("e2e plain node: create death heals to done, attempts 2",
      rec2["status"] == "done" and rec2["attempts"] == 2
      and (rec2.get("output") or {}).get("result") == "created-on-redrive", str(rec2)[:300])
check("e2e plain node: node.retrying + node.retry both carry the class",
      any(e.get("event") == "node.retrying" and e.get("error_class") == "session_create_failed"
          and e.get("backoff_s", 0) > 0 for e in evs2)
      and any(e.get("event") == "node.retry" and e.get("error_class") == "session_create_failed"
              and e.get("fresh_session") is True for e in evs2))

# ---- e2e: K over cap -> failed, class PRESERVED (never transport_exhausted) ----
r3 = mk("scf-capout", [{"id": "a", "type": "agent", "goal": "REVIEW scf capout",
                        "schema": SCHEMA}],
       create_retry={"cap": 2, "base_s": 0.05, "ceiling_s": 0.1, "jitter": 0.0})
out3 = wf_run("scf-capout", {"FAKE_MODE": "create_fail", "FAKE_CREATE_FAILS": "99",
                             "FAKE_ATTEMPT_DIR": str(HOME / "att3"), "WORKFLOW_DOOR": "off"})
rec3 = rec_of(r3, "a")
check("e2e cap: K over cap stays FAILED with the class preserved, attempts = cap+1",
      rec3["status"] == "failed" and rec3.get("error_class") == "session_create_failed"
      and rec3.get("attempts") == 3 and len(rec3.get("attempts_log") or []) == 2,
      str(rec3)[:400])
check("e2e cap: exactly cap+1 spawns (the rung is bounded)", spawns_of("scf-capout") == 3,
      f"spawns={spawns_of('scf-capout')}")
check("e2e cap: the class is never laundered to transport_exhausted",
      "transport_exhausted" not in json.dumps(rec3))

# ---- e2e: the shared retry budget is respected (one draw, refusal typed) ----
r4 = mk("scf-budget", [{"id": "a", "type": "agent", "goal": "REVIEW scf budget",
                        "schema": SCHEMA}],
       create_retry=dict(FAST), retry_budget=1)
out4 = wf_run("scf-budget", {"FAKE_MODE": "create_fail", "FAKE_CREATE_FAILS": "99",
                             "FAKE_ATTEMPT_DIR": str(HOME / "att4"), "WORKFLOW_DOOR": "off"})
rec4 = rec_of(r4, "a")
evs4 = events(r4)
check("e2e budget: budget=1 -> ONE re-drive, then typed retry_skipped, class kept",
      rec4["status"] == "failed" and rec4.get("error_class") == "session_create_failed"
      and spawns_of("scf-budget") == 2
      and any(e.get("event") == "node.retry_skipped"
              and "session-create" in (e.get("reason") or "") for e in evs4),
      str(rec4)[:300] + " | " + str([e.get("event") for e in evs4]))

# ---- e2e PACING: a create failure must hold FUTURE NEW SPAWNS in the run ------
# Shape (field-faithful at bench scale): fan-out width 3, item_concurrency=2,
# ONE shared create-failing counter (FAILS=1). i0 and i1 launch together; one
# dies at create (the counter race decides which — never index 2), its rung
# stamps a 10 s run-wide pace window BEFORE sleeping. The survivor finishes
# instantly and frees its slot at ~0.3 s — INSIDE the window — so i2's FIRST
# spawn (the third launch, deterministic by construction) must wait at the pace
# seam (spawn.paced, ~9+ s) instead of burning into the storm. Then the re-drive
# lands on the deadline and the storm has passed. Deterministic by shape, not
# by timing luck: whichever of i0/i1 died, i2 always launches mid-window.
pace_log = HOME / "pace.log"
r5 = mk("scf-pace", [{"id": "lanes", "type": "agent",
                      "fanout": {"items": ["p1", "p2", "p3"],
                                 "goal": "REVIEW pace item {item}", "schema": SCHEMA}}],
       item_concurrency=2,
       create_retry={"cap": 4, "base_s": 10.0, "ceiling_s": 40.0, "jitter": 0.0})
out5 = wf_run("scf-pace", {"FAKE_MODE": "create_fail", "FAKE_CREATE_FAILS": "1",
                           "FAKE_CREATE_SHARED": "1",
                           "FAKE_ATTEMPT_DIR": str(HOME / "att5"),
                           "FAKE_PACE_LOG": str(pace_log), "WORKFLOW_DOOR": "off"})
rec5 = rec_of(r5, "lanes")
evs5 = events(r5)
stamps = [float(l) for l in pace_log.read_text().splitlines() if l.strip()] \
    if pace_log.exists() else []
check("e2e pace: all three items DONE after ONE create death (4 spawns)",
      rec5["status"] == "done" and len(stamps) == 4 and spawns_of("scf-pace") == 4,
      str(rec5)[:200] + f" stamps={len(stamps)}")
paced_evts = [e for e in evs5 if e.get("event") == "spawn.paced"]
check("e2e pace: the third launch (item 2 — the slot-freed NEW spawn) was held "
      "by the window: spawn.paced index=2, waited_s >= 5",
      any(e.get("index") == 2 and e.get("waited_s", 0) >= 5.0 for e in paced_evts),
      str([(e.get("index"), e.get("waited_s")) for e in paced_evts]))
check("e2e pace: spawn.paced names the held launch (node/index/waited_s)",
      bool(paced_evts) and all(set(e) >= {"node", "index", "waited_s"} for e in paced_evts))
_a = sorted(a.get("attempts") for a in (rec5.get("output") or {}).get("all_results") or [])
check("e2e pace: exactly ONE item pays attempts 2 (the create death); the paced "
      "item and the survivor ride attempt 1 — pacing costs the window, not the queue",
      _a == [1, 1, 2], str(_a))
check("e2e pace: the paced launch landed on the window edge, not at slot-free "
      "(both post-death stamps are >= 8 s after the first spawn)",
      len(stamps) == 4
      and sorted(s - stamps[0] for s in stamps[2:])[0] >= 8.0,
      f"spans={[round(s - min(stamps), 2) for s in stamps]}")

# ---- e2e door LEDGER: a create death stamps convoy (the estate-wide signal) ----
# Door ON for this run only: prior legs ran door-off so this ledger is pristine.
# The CLI's verbatim refusal IS convoy proof (the create never stuck at the
# gateway), so the stamp is `convoy`, never `other` — pre-fix these deaths were
# INVISIBLE to the door's red signal.
r9 = mk("scf-ledger", [{"id": "a", "type": "agent", "goal": "REVIEW scf ledger",
                        "schema": SCHEMA}], create_retry=dict(FAST))
out9 = wf_run("scf-ledger", {"FAKE_MODE": "create_fail", "FAKE_CREATE_FAILS": "1",
                             "FAKE_ATTEMPT_DIR": str(HOME / "att9"),
                             "WORKFLOW_DOOR": "on"})
cand = [p for p in HOME.rglob("door.jsonl")]
dp = cand[0] if cand else None
rows = [json.loads(l) for l in dp.read_text().splitlines()] if dp else []
scf_rows = [r0 for r0 in rows if r0.get("runner") == "scf-ledger"]
check("door ledger: create deaths are stamped outcome=convoy (the marker IS convoy "
      "proof; pre-fix they landed `other` — invisible to red)",
      dp is not None and len(scf_rows) >= 1
      and any(r0.get("outcome") == "convoy" for r0 in scf_rows)
      and not any(r0.get("outcome") == "other" for r0 in scf_rows),
      str(dp) + " " + str(rows)[:300])

# ---- e2e CONTROL: a create death that BILLED work stays terminal (fail-closed) ----
r6 = mk("scf-api", [{"id": "a", "type": "agent", "goal": "REVIEW scf api",
                     "schema": SCHEMA}], create_retry=dict(FAST))
out6 = wf_run("scf-api", {"FAKE_MODE": "create_fail", "FAKE_CREATE_FAILS": "99",
                          "FAKE_CREATE_API": "1", "FAKE_ATTEMPT_DIR": str(HOME / "att6"),
                          "WORKFLOW_DOOR": "off"})
rec6 = rec_of(r6, "a")
check("e2e control: positive api_calls on the dead attempt outranks the rung "
      "(1 spawn, no re-drive, class kept)",
      rec6["status"] == "failed" and rec6.get("error_class") == "session_create_failed"
      and spawns_of("scf-api") == 1
      and not any("retry" in str(e.get("event")) for e in events(r6)), str(rec6)[:300])

# ---- e2e CONTROL: a harvest outranks the class (partial, never re-driven) ----
r7 = mk("scf-harvest", [{"id": "a", "type": "agent", "goal": "REVIEW scf harvest",
                         "schema": SCHEMA}], create_retry=dict(FAST))
out7 = wf_run("scf-harvest", {"FAKE_MODE": "create_fail", "FAKE_CREATE_FAILS": "99",
                              "FAKE_CREATE_FENCED": "1", "FAKE_ATTEMPT_DIR": str(HOME / "att7"),
                              "WORKFLOW_DOOR": "off"})
rec7 = rec_of(r7, "a")
check("e2e control: a schema-valid fence on a create death commits partial, "
      "never re-driven (#4 harvest law outranks the rung)",
      rec7["status"] == "partial" and spawns_of("scf-harvest") == 1
      and not any("retry" in str(e.get("event")) for e in events(r7)), str(rec7)[:300])

# ---- e2e CONTROL: cap 0 disables the rung (yesterday's shape, byte-visible) ----
r8 = mk("scf-capoff", [{"id": "a", "type": "agent", "goal": "REVIEW scf capoff",
                        "schema": SCHEMA}],
       create_retry={"cap": 0})
out8 = wf_run("scf-capoff", {"FAKE_MODE": "create_fail", "FAKE_CREATE_FAILS": "99",
                             "FAKE_ATTEMPT_DIR": str(HOME / "att8"), "WORKFLOW_DOOR": "off"})
rec8 = rec_of(r8, "a")
check("e2e control: create_retry.cap=0 keeps the pre-rung terminal behavior "
      "(1 spawn, attempts 1)",
      rec8["status"] == "failed" and rec8.get("error_class") == "session_create_failed"
      and rec8.get("attempts") == 1 and spawns_of("scf-capoff") == 1, str(rec8)[:300])

print(f"TOTAL {'PASS' if ok else 'FAIL'}")
raise SystemExit(0 if ok else 1)
