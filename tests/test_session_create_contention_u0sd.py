#!/usr/bin/env python3
"""session-create contention (bd_2026-11-13-u0sd field shape): a child that exits
rc=1 carrying the CLI's verbatim titled-create exit notice must be typed
`session_create_contention` — a BOUNDED transient — and re-driven EXACTLY ONCE
under the SAME attempt key / SAME title, because the gateway's create landed
server-side behind the writer convoy and `--continue` of the landed row attaches
it with ZERO new create. This is the deliberate OPPOSITE of lease_busy's
FRESH-session re-drive: a fresh title would re-roll the same convoy dice.

Field evidence: estate incident 2026-11-28/29 (closecrew2 fleet wave 02:04-02:33Z
and the 20261129-192734-closecrew5-wide launch 00:20-00:27Z): errors.log shows
'Gateway did not answer session.create' + 'ws response send failed id=2
method=session.create'; single spawns refused inside the window (not burst-size);
the deployed stopgap absorbed 119 contention deaths on the closecrew5 launch with
typed `node.retrying error_class=session_create_contention` and zero lane loss.
This test is the law the deployed bytes were missing: a repo pin.

Gates pinned:
  * unit: _is_session_create_contention demands BOTH facts (rc==1 AND one of the
    two verbatim create-failure copies IN THE TAIL — last 3 non-blank lines);
    either fact alone keeps the existing classification untouched, and the same
    copy echoed MID-capture (a nested hermes invocation's tool output) is prose,
    not this death.
  * membership: session_create_contention in ERROR_CLASSES; NOT in
    _BOUNDED_RETRY_CLASSES and NOT in _RETRYABLE_CLASSES — the re-drive is the
    inline sealed hatch, one draw, no ladder.
  * e2e: stub child attempt 1 exits 1 on the notice -> node.retrying
    error_class=session_create_contention (backoff_s present) -> exactly ONE
    re-drive -> the SECOND spawn carries the SAME --continue key as the first
    (same-title attach law) -> done, exactly 2 spawns, attempts_log carries the
    contention facts, ms rolled up.
  * e2e chronic: every spawn dies on the notice -> terminal typed record after
    EXACTLY 2 spawns (sealed hatch — no convoy-ticket loop), error mentions the
    spent re-drive.
  * e2e control: rc=1 WITHOUT the notice gets NO scc event and NO scc re-drive
    (existing classification untouched).

Run: cd tests && python3 test_session_create_contention_u0sd.py
"""
import json, os, re, shutil, subprocess, sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
BUILD = HERE.parent
HOME = HERE / "home_scc"
RUNS = HOME / "workflows"
FAKE = str(HERE / "fake")
os.environ["HERMES_HOME"] = str(HOME)
os.environ["WF_RUNS_ROOT"] = str(Path(os.environ["HERMES_HOME"]) / "workflows")
sys.path.insert(0, str(BUILD))
import wf  # noqa: E402

ok = True
def check(label, cond, detail=""):
    global ok
    print(("PASS " if cond else "FAIL ") + label + ("" if cond or not detail else f"  {detail}"))
    ok = ok and bool(cond)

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
               WF_SCC_BACKOFF_S="1",   # test clock: the row-landing wait is a law,
                                        # not a fixture budget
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

SCHEMA = {"type": "object", "properties": {"result": {"type": "string"}}, "required": ["result"]}
REFUSAL = ("No session found matching 'wf:scc' and a new titled session could "
           "not be created.")
WARN = ("2026-11-29 02:26:31,000 WARNING hermes_cli.gateway_session_store: Failed "
        "to create titled session 'wf:scc' on the gateway: Gateway did not answer "
        "session.create")

# ---- unit: the two-fact, tail-scoped pin ----
check("unit: rc=1 + main.py refusal copy in tail classifies contention",
      wf._is_session_create_contention(1, REFUSAL)[0] is True)
check("unit: rc=1 + store-side warning copy classifies contention",
      wf._is_session_create_contention(1, WARN)[0] is True)
check("unit: the back-to-back field shape classifies contention",
      wf._is_session_create_contention(1, WARN + "\n" + REFUSAL)[0] is True)
check("unit: the refusal copy at rc=130 is NOT contention",
      wf._is_session_create_contention(130, REFUSAL) == (False, None))
check("unit: rc=1 WITHOUT either copy is NOT contention",
      wf._is_session_create_contention(1, "plain work chatter, no create marker") == (False, None))
_mid = (["working line %d" % i for i in range(12)] + [REFUSAL]
        + ["later tool output %d" % i for i in range(6)])
check("unit: the copy echoed MID-capture (nested invocation prose) is NOT contention",
      wf._is_session_create_contention(1, "\n".join(_mid)) == (False, None))
check("unit: the returned marker is the verbatim line",
      wf._is_session_create_contention(1, "noise\n" + WARN)[1] == WARN)

# ---- membership: typed, but the re-drive is the inline hatch, not a ladder ----
check("session_create_contention is in ERROR_CLASSES",
      "session_create_contention" in wf.ERROR_CLASSES)
check("it is NOT in _BOUNDED_RETRY_CLASSES (the hatch is inline, sealed per attempt+index)",
      "session_create_contention" not in getattr(wf, "_BOUNDED_RETRY_CLASSES", set()))
check("it is NOT in the Q4 _RETRYABLE_CLASSES (one bounded re-drive only)",
      "session_create_contention" not in wf._RETRYABLE_CLASSES)

# ---- e2e: contention death -> one SAME-TITLE re-drive -> done ----
shutil.rmtree(HOME, ignore_errors=True)
HOME.mkdir(parents=True); RUNS.mkdir()
(HOME / "fake.log").write_text("")

r = mk("scc-recover", [{"id": "a", "type": "agent", "goal": "PLAIN scc-recover",
                        "schema": SCHEMA}])
keys = HOME / "scc_keys.log"
out = wf_run("scc-recover", {"FAKE_MODE": "scc_create",
                             "FAKE_ATTEMPT_DIR": str(HOME / "att_scc"),
                             "FAKE_SCC_KEYS": str(keys)})
rec = rec_of(r, "a")
evs = events(r)
check("e2e: contention death recovers to done via the same-title re-drive",
      rec["status"] == "done" and (rec.get("output") or {}).get("result") == "scc-recovered",
      str(rec)[:300])
check("e2e: retried EXACTLY once (2 spawns, never a convoy-ticket loop)",
      spawns_of("scc-recover") == 2, f"spawns={spawns_of('scc-recover')}")
check("e2e: node.retrying error_class=session_create_contention logged with backoff_s",
      any(e.get("event") == "node.retrying"
          and e.get("error_class") == "session_create_contention"
          and "backoff_s" in e for e in evs), str([e.get("event") for e in evs]))
_ks = [l.strip() for l in keys.read_text().splitlines() if l.strip()] if keys.exists() else []
check("e2e: the re-drive carries the SAME --continue title (attach, zero new create)",
      len(_ks) == 2 and _ks[0] == _ks[1] and _ks[0], f"keys={_ks!r}")
check("e2e: attempts_log carries the contention facts",
      any(a.get("error_class") == "session_create_contention"
          and a.get("same_title_redrive") for a in rec.get("attempts_log") or []),
      str(rec.get("attempts_log")))
check("e2e: run closes done", out.startswith("WORKFLOW_DONE scc-recover"), out[-200:])

# ---- e2e chronic: every spawn contends -> terminal typed after 2 spawns ----
r2 = mk("scc-chronic", [{"id": "a", "type": "agent", "goal": "PLAIN scc-chronic",
                         "schema": SCHEMA}])
out2 = wf_run("scc-chronic", {"FAKE_MODE": "scc_dead"})
rec2 = rec_of(r2, "a")
check("e2e chronic: node ends terminal typed session_create_contention",
      rec2["status"] == "failed" and rec2.get("error_class") == "session_create_contention",
      str(rec2)[:300])
check("e2e chronic: sealed hatch — EXACTLY 2 spawns (no third convoy ticket)",
      spawns_of("scc-chronic") == 2, f"spawns={spawns_of('scc-chronic')}")
check("e2e chronic: the error names the spent same-title re-drive",
      "already spent" in (rec2.get("error") or ""), str(rec2.get("error"))[:200])

# ---- e2e control: rc=1 WITHOUT the notice — no scc events, no scc re-drive ----
r3 = mk("scc-control", [{"id": "a", "type": "agent", "goal": "PLAIN scc-control",
                         "schema": SCHEMA}])
wf_run("scc-control", {"FAKE_MODE": "rc1_quiet"})
rec3 = rec_of(r3, "a")
evs3 = events(r3)
check("e2e control: rc=1 without the notice spawns EXACTLY once (no scc re-drive)",
      spawns_of("scc-control") == 1, f"spawns={spawns_of('scc-control')}")
check("e2e control: no session_create_contention anywhere in the record",
      "session_create_contention" not in json.dumps(rec3)
      and not any("session_create_contention" in json.dumps(e) for e in evs3),
      str(rec3)[:200])

print("ALL PASS" if ok else "FAILURES PRESENT")
sys.exit(0 if ok else 1)
