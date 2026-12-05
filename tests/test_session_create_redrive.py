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
later. The engine now runs a dedicated rung (items AND plain nodes) — the
#778-review shape:

  * NARROW attribution: the trailer alone is cause-blind (the core prints it
    after ANY GatewayClientError). Only a capture that also carries the CLI's
    timeout-naming lines feeds ONE transient classification (
    _create_transient_cause) shared by the rung AND the door ledger; an
    unattributed create death (explicit refusal, unknown cause) stays terminal
    on the first attempt — no re-drive, no convoy stamp, no second key;
  * identity reconciliation: the rung additionally refuses when the dead
    attempt's OWN title exists in the session store (the #102 join) — a
    committed create with a lost reply never mints a second session;
  * bounded re-drive — default 4 (create_retry.cap, 0..8; 0 disables), every
    re-drive a FRESH session (fresh skey per respawn, never --continue);
  * jittered exponential backoff from 20 s, ceiling 300 s, ±20 %, clamped
    AFTER the jitter multiplier — a hard ceiling (retuned per run through
    run.json meta `create_retry` — the door's channel);
  * every re-drive draws the ONE shared per-run retry budget;
  * the rung's ONLY wait is the shared abort-aware _park_wait (stop and fan-out
    quorum cancel cut it short); there is deliberately NO second run-local
    pacing poll — the estate-wide admission wait is the door's;
  * fail-closed: a harvest on the record or a dead attempt whose ledger billed
    api/tool calls outranks the rung (terminal as before); past the cap the
    class commits UNRENAMED (never transport_exhausted — the transient ladder
    never saw this class).

Run: cd tests && python3 test_session_create_redrive.py
"""
import json, os, re, shutil, subprocess, sys, time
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

# ---- unit: the ONE narrow transient classification (shared by rung + door) ----
TRIO = ("Gateway connection failed; no local fallback (TimeoutError)\n"
        "Gateway did not answer session.create\n" + MARKER_A)
check("unit: trailer + timeout-naming line = transient timeout",
      wf._create_transient_cause(TRIO) == "timeout")
check("unit: trailer with only ONE timeout line still attributes",
      wf._create_transient_cause("Gateway did not answer session.create\n" + MARKER_A) == "timeout")
check("unit: the trailer ALONE is cause-blind — unknown, not transient",
      wf._create_transient_cause(MARKER_A) is None)
check("unit: an explicit refusal plus the trailer is NOT transient",
      wf._create_transient_cause(
          "Failed to create titled session on the gateway: permission_denied\n"
          + MARKER_A) is None)
check("unit: timeout lines without the trailer attribute nothing",
      wf._create_transient_cause("Gateway did not answer session.create\nsome other death") is None)
check("unit: an embedded cause phrase in prose is NOT the pin",
      wf._create_transient_cause("note: Gateway did not answer session.create, said the CLI\n"
                                 + MARKER_A) is None)

# ---- unit: the documented ceiling is HARD — jitter clamps after the multiplier ----
from types import SimpleNamespace as _NS            # noqa: E402  (stdlib, local to this leg)
from unittest.mock import patch as _patch          # noqa: E402
from threading import Event as _Ev, Lock as _Lk   # noqa: E402
_u = RUNS / "scf-clamp"; _u.mkdir(parents=True, exist_ok=True)
_meta_u = {"_run": _u, "_stop": _Ev(), "_procs_lock": _Lk(),
           "_retries_left": wf._retry_conf_params({})[1],
           "create_retry": {"cap": 1, "base_s": 10.0, "ceiling_s": 11.0, "jitter": 0.9}}
_rec_u = {"status": "failed", "error_class": "session_create_failed",
          "create_cause": "timeout", "skey": "wf:scf-clamp:a:a0", "attempts": 1}
with _patch.object(wf, "random", _NS(uniform=lambda a, b: 1.9)), \
     _patch.object(wf, "_park_wait",
                   lambda m, s, cancel=None: (m.setdefault("_slept", []).append(s), True)[1]), \
     _patch.object(wf, "_isolate_prior", lambda m, r, e, k: None):
    wf._create_retry_rung(_meta_u, dict(_rec_u), lambda: {"status": "failed"},
                          "node", {"node": "a"})
_ue = [json.loads(l) for l in (_u / "events.jsonl").read_text().splitlines()]
_re = [e for e in _ue if e.get("event") == "node.retrying"]
check("unit: a jitter draw of x1.9 on 10 s clamps to the 11.0 s ceiling, not 19.0 "
      "(the wait the rung ACTUALLY parks is the bounded one)",
      len(_re) == 1 and _re[0].get("backoff_s") == 11.0
      and _meta_u.get("_slept") == [11.0], str(_re) + str(_meta_u.get("_slept")))
check("unit: the rung stamps no second pacing deadline (the pace poll is gone)",
      "_create_pace_until" not in _meta_u)
check("unit: _create_pace_wait is deleted, not orphaned",
      not hasattr(wf, "_create_pace_wait"))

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
                                 for e in retrying),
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

# ---- e2e OVERLAPPING FAILURES: two create deaths in one simultaneous wave --
# both re-drive independently and exactly once each, drawing the shared budget
# twice, and the deleted second wait path stays deleted (no spawn.paced event
# exists anywhere in the stream). Shared counter: WHICH two items die is a
# race; that both do, and nothing serializes, is the invariant. ----
r5 = mk("scf-overlap", [{"id": "lanes", "type": "agent",
                         "fanout": {"items": ["o1", "o2", "o3"],
                                    "goal": "REVIEW overlap item {item}", "schema": SCHEMA}}],
       item_concurrency=3, create_retry=dict(FAST))
out5 = wf_run("scf-overlap", {"FAKE_MODE": "create_fail", "FAKE_CREATE_FAILS": "2",
                              "FAKE_CREATE_SHARED": "1",
                              "FAKE_ATTEMPT_DIR": str(HOME / "att5"), "WORKFLOW_DOOR": "off"})
rec5 = rec_of(r5, "lanes")
evs5 = events(r5)
check("e2e overlap: all three items DONE after TWO overlapping create deaths (5 spawns)",
      rec5["status"] == "done" and spawns_of("scf-overlap") == 5, str(rec5)[:200])
_a = sorted(a.get("attempts") for a in (rec5.get("output") or {}).get("all_results") or [])
check("e2e overlap: exactly two items pay attempts 2, one rides attempt 1 — "
      "each death re-drove once, independently", _a == [1, 2, 2], str(_a))
check("e2e overlap: two item.retrying + two item.retry, zero retry_skipped "
      "(two draws on the default shared budget)",
      sum(1 for e in evs5 if e.get("event") == "item.retrying"
          and e.get("error_class") == "session_create_failed") == 2
      and sum(1 for e in evs5 if e.get("event") == "item.retry"
              and e.get("error_class") == "session_create_failed") == 2
      and not any(e.get("event") == "item.retry_skipped" for e in evs5),
      str([e.get("event") for e in evs5]))
check("e2e overlap: the deleted pace seam stayed deleted — no spawn.paced event, "
      "no run ever stamps a second wait deadline",
      not any(e.get("event") == "spawn.paced" for e in evs5))

# ---- e2e STOP: SIGTERM inside the backoff window cuts the rung's ONE wait --
# short (the shared _park_wait path); the promised re-drive never spawns. ----
r6s = mk("scf-stop", [{"id": "a", "type": "agent", "goal": "REVIEW scf stop",
                       "schema": SCHEMA}],
         create_retry={"cap": 4, "base_s": 30.0, "ceiling_s": 60.0, "jitter": 0.0})
env6s = dict(os.environ, HERMES_HOME=str(HOME), WF_RUNS_ROOT=str(RUNS),
             FAKE_LOG=str(HOME / "fake.log"), FAKE_MODE="create_fail",
             FAKE_CREATE_FAILS="99", FAKE_ATTEMPT_DIR=str(HOME / "att6s"),
             WORKFLOW_DOOR="off")
proc6s = subprocess.Popen([sys.executable, str(BUILD / "wf.py"), "run", "scf-stop"],
                          env=env6s, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
_deadline = time.time() + 25
while time.time() < _deadline:
    if any(e.get("event") == "node.retrying" for e in events(r6s)):
        break
    time.sleep(0.1)
evs6s = events(r6s)
check("e2e stop: the rung promised its 30 s backoff BEFORE the wait",
      any(e.get("event") == "node.retrying"
          and e.get("error_class") == "session_create_failed"
          and e.get("backoff_s") == 30.0 for e in evs6s),
      str([e.get("event") for e in evs6s]))
proc6s.terminate()                        # the runner's own SIGTERM path (test-owned child)
proc6s.wait(timeout=30)
evs6s = events(r6s)
cnt6s = [f.read_text() for f in (HOME / "att6s").glob("cf-*")]
# (An external SIGTERM records the death via runner_exit, NOT a run.stopped
# event — cooperative stop is the marker route; the PIN here is the rung's
# wait dying with the process and never respawning.)
check("e2e stop: the wait was cut short — zero re-drive spawns after the promise, "
      "no node.retry event, the run never closed done",
      cnt6s == ["1"]
      and not any(e.get("event") == "node.retry"
                  and e.get("error_class") == "session_create_failed" for e in evs6s)
      and json.loads((Path(r6s) / "run.json").read_text()).get("status")
      not in ("done", "partial"),
      f"counter={cnt6s} " + str([e.get("event") for e in evs6s]))

# ---- e2e QUORUM CANCEL: a satisfied quorum cuts the parked rung the same way.
# Three simultaneous lanes, ONE shared-counter create death, the survivors
# answer instantly — the first commit meets quorum=1 and cancels the rest
# (whether a survivor spawned before the cancel took effect is a race). The
# invariant is race-free: the dead lane NEVER re-spawns (no item.retry, and a
# re-drive would push the shared spawn counter past the lane count). ----
r7s = mk("scf-quorum", [{"id": "lanes", "type": "agent",
                         "fanout": {"items": ["q1", "q2", "q3"],
                                    "goal": "REVIEW quorum item {item}",
                                    "quorum": 1, "schema": SCHEMA}}],
         item_concurrency=3,
         create_retry={"cap": 4, "base_s": 30.0, "ceiling_s": 60.0, "jitter": 0.0})
out7s = wf_run("scf-quorum", {"FAKE_MODE": "create_fail", "FAKE_CREATE_FAILS": "1",
                              "FAKE_CREATE_SHARED": "1",
                              "FAKE_ATTEMPT_DIR": str(HOME / "att7s"), "WORKFLOW_DOOR": "off"})
evs7s = events(r7s)
cnt7s = [f.read_text() for f in (HOME / "att7s").glob("cf-shared")]
check("e2e quorum: run DONE, the wave stayed <=3 spawns, zero create re-drives — "
      "the parked lane's wait was cut, never raced (a re-drive would push the "
      "shared counter past the lane count and add an item.retry)",
      out7s.startswith("WORKFLOW_DONE scf-quorum") and cnt7s and int(cnt7s[0]) <= 3
      and not any(e.get("event") == "item.retry"
                  and e.get("error_class") == "session_create_failed" for e in evs7s),
      f"counter={cnt7s} out={out7s[:80]} " + str([e.get("event") for e in evs7s])[:300])

# ---- e2e PERMANENT REFUSAL: the core prints the same trailer after ANY
# GatewayClientError, so without a timeout-naming cause line the death is
# UNATTRIBUTED — terminal at attempt 1: no re-drive, no key minted. ----
r5a = mk("scf-refusal", [{"id": "a", "type": "agent", "goal": "REVIEW scf refusal",
                          "schema": SCHEMA}], create_retry=dict(FAST))
out5a = wf_run("scf-refusal", {"FAKE_MODE": "create_fail", "FAKE_CREATE_FAILS": "99",
                               "FAKE_CREATE_CAUSE": "refusal",
                               "FAKE_ATTEMPT_DIR": str(HOME / "att5a"), "WORKFLOW_DOOR": "off"})
rec5a = rec_of(r5a, "a")
check("e2e refusal: explicit refusal + trailer dies TERMINAL at attempt 1 "
      "(one spawn, zero retry events, class kept, cause NOT stamped)",
      rec5a["status"] == "failed" and rec5a.get("error_class") == "session_create_failed"
      and rec5a.get("attempts") == 1 and spawns_of("scf-refusal") == 1
      and "create_cause" not in rec5a
      and not any("retry" in str(e.get("event")) for e in events(r5a)), str(rec5a)[:300])

# ---- e2e COMMITTED CREATE (reply lost): timeout-attributed, yet the dead
# attempt's own title row EXISTS in the session store (zero billing — the
# billing row alone was never the proof). Identity reconciliation keeps it
# terminal: no second session, no second key. ----
r5b = mk("scf-committed", [{"id": "a", "type": "agent", "goal": "REVIEW scf committed",
                            "schema": SCHEMA}], create_retry=dict(FAST))
out5b = wf_run("scf-committed", {"FAKE_MODE": "create_fail", "FAKE_CREATE_FAILS": "99",
                                 "FAKE_CREATE_ROW": "1",
                                 "FAKE_ATTEMPT_DIR": str(HOME / "att5b"), "WORKFLOW_DOOR": "off"})
rec5b = rec_of(r5b, "a")
check("e2e committed: timeout-attributed death whose OWN title row is visible "
      "(create committed, reply lost) is NOT re-driven — one spawn, no second key",
      rec5b["status"] == "failed" and rec5b.get("error_class") == "session_create_failed"
      and rec5b.get("attempts") == 1 and spawns_of("scf-committed") == 1
      and rec5b.get("create_cause") == "timeout"
      and not any("retry" in str(e.get("event")) for e in events(r5b)), str(rec5b)[:300])

# ---- e2e door LEDGER: an ATTRIBUTED create timeout stamps convoy; the
# unattributed trailer stamps nothing special (the estate-wide signal and the
# rung share the ONE classification). Door ON for these two runs only: prior
# legs ran door-off so this ledger is pristine. ----
r9 = mk("scf-ledger", [{"id": "a", "type": "agent", "goal": "REVIEW scf ledger",
                        "schema": SCHEMA}], create_retry=dict(FAST))
out9 = wf_run("scf-ledger", {"FAKE_MODE": "create_fail", "FAKE_CREATE_FAILS": "1",
                             "FAKE_ATTEMPT_DIR": str(HOME / "att9"),
                             "WORKFLOW_DOOR": "on"})
r9b = mk("scf-ledger-refusal", [{"id": "a", "type": "agent",
                                 "goal": "REVIEW scf ledger refusal",
                                 "schema": SCHEMA}], create_retry=dict(FAST))
out9b = wf_run("scf-ledger-refusal", {"FAKE_MODE": "create_fail", "FAKE_CREATE_FAILS": "1",
                                      "FAKE_CREATE_CAUSE": "refusal",
                                      "FAKE_ATTEMPT_DIR": str(HOME / "att9b"),
                                      "WORKFLOW_DOOR": "on"})
cand = [p for p in HOME.rglob("door.jsonl")]
dp = cand[0] if cand else None
rows = [json.loads(l) for l in dp.read_text().splitlines()] if dp else []
scf_rows = [r0 for r0 in rows if r0.get("runner") == "scf-ledger"]
ref_rows = [r0 for r0 in rows if r0.get("runner") == "scf-ledger-refusal"]
check("door ledger: an attributed create timeout is stamped outcome=convoy "
      "(pre-fix these deaths landed `other` — invisible to red)",
      dp is not None and len(scf_rows) >= 1
      and any(r0.get("outcome") == "convoy" for r0 in scf_rows)
      and not any(r0.get("outcome") == "other" for r0 in scf_rows),
      str(dp) + " " + str(rows)[:300])
check("door ledger: an unattributed trailer (explicit refusal) is NOT convoy — "
      "permanent denials keep the estate door green",
      len(ref_rows) >= 1 and all(r0.get("outcome") != "convoy" for r0 in ref_rows),
      str(ref_rows)[:300])

# ---- e2e CONTROL: a create death whose ledger row BILLED work stays terminal
# (fail-closed; the visible row is the same identity join, billed or not) ----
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
