#!/usr/bin/env python3
"""bd_2026-11-13-0w8m — the #483 guard's OWN remedy must actually remediate.

The spawn-time expressibility gate refuses a pinned lane whose route the argv
cannot express and tells the author to amend {require_route: false}. But
require_route is a POLICY key — deliberately excluded from def_hash/efp (an
amend flipping defaults.require_route must not un-freeze every committed node).
Consequence at 93701e6 (field: run 20261128-093253-potwide3, amends rev1-3 at
09:35/09:37/09:39, WORKFLOW_FAILED re-emitted while the generation respawns,
stop no-ops 'already: failed'): the committed refusal replays forever, the
remedy is inert, and recovery is manual surgery (stop + kill the leased
generation + explicit redrive).

Law pinned (fix direction (b) from the bead — self-remediating records):
  A1  a pinned lane with no profile refuses typed at spawn; the run reads failed.
  A2  THE REMEDY WORKS: amend the node to {require_route: false} (the exact
      patch the refusal names) and the run recovers on its own — the next
      runner generation re-evaluates the guard against the LIVE def, finds the
      refusal spent, retires it (node.route_guard_remediated, the failed record
      archived to nodes/<stem>.redrive-history.jsonl), re-drives, and the run
      reaches done. Zero stop/kill/redrive surgery.
  A3  the same recovery via a full-graph amend adding defaults.require_route:
      false (the guard's #25 precedence re-checked live).
  A4  FAIL-CLOSED: without any amend the refusal STANDS — a redrive re-dies
      typed route_inexpressible (the remediation never swallows a live refusal).
  A5  per-item replay-skip (the bead's notes FINDING SETTLED: redrive re-ran
      done fanout items although the verb listed them preserved): after a
      fanout node fails with two done and two failed legs, redrive re-spawns
      ONLY the failed legs — the efp-valid done receipts replay as committed
      facts (item.finished replayed:true, no new item.started for those
      indices, spawn ledger grows by exactly the failed count).

Harness: 692's shape — hand-built run dir, subprocess `wf.py run`, the door
for amend/redrive, a recording stub hermes (every launch appends its first
prompt line to the ledger). #709 truth: the -m/--provider strip is
unconditional, so a profile-less pin is inexpressible on every host here.
"""
import importlib.util, json, os, shutil, subprocess, sys, time
from pathlib import Path

HERE = Path(__file__).resolve().parent
BUILD = Path(os.environ.get("WF_TEST_BUILD") or HERE.parent)
os.environ["WF_TEST_BUILD"] = str(BUILD)
HOME = HERE / "home0w8m"
RUNS = HOME / "workflows"
shutil.rmtree(HOME, ignore_errors=True); HOME.mkdir(); RUNS.mkdir()
os.environ["HERMES_HOME"] = str(HOME)
os.environ["WF_RUNS_ROOT"] = str(RUNS)
LEDGER = HOME / "launches.ledger"
os.environ["WF_0W8M_LEDGER"] = str(LEDGER)
sys.path.insert(0, str(BUILD))

STUB = HOME / "hermes"
STUB_SRC = (
    "#!/usr/bin/env python3\n"
    "import sys, os\n"
    "a = sys.argv[1:]\n"
    "q = open(a[a.index('--query-file') + 1]).read() if '--query-file' in a else ''\n"
    "with open(os.environ['WF_0W8M_LEDGER'], 'a') as f:\n"
    "    f.write((q.splitlines() or [''])[0] + chr(10))\n"
    "if 'FAILME' in q and not os.path.exists(os.environ.get('WF_0W8M_OK', 'nope')):\n"
    "    sys.exit(0)\n"
    "print('```json' + chr(10) + '{\"result\": \"ok\"}' + chr(10) + '```')\n")
STUB.write_text(STUB_SRC)
STUB.chmod(0o755)

ok = True
def check(label, cond, detail=None):
    global ok
    print(("PASS " if cond else "FAIL ") + label + ("" if cond or not detail else f"  {detail}"))
    ok = ok and bool(cond)

def mk(rid, graph_nodes, defaults=None):
    r = RUNS / rid
    shutil.rmtree(r, ignore_errors=True)
    (r / "nodes").mkdir(parents=True); (r / "gates").mkdir()
    g = {"name": rid, "nodes": graph_nodes}
    if defaults:
        g["defaults"] = defaults
    (r / "graph.json").write_text(json.dumps(g))
    (r / "run.json").write_text(json.dumps(
        {"hermes_bin": str(STUB), "concurrency": 2, "node_timeout": 30,
         "retry_backoff": [0.05, 0.05]}))
    return r

def boot(rid, timeout=120):
    return subprocess.run([sys.executable, str(BUILD / "wf.py"), "run", rid],
                          env=dict(os.environ, HERMES_HOME=str(HOME)),
                          capture_output=True, text=True, timeout=timeout).stdout

def status(rid):
    return json.loads(door.handle({"action": "status", "run_id": rid}))

def wait_for(rid, want, timeout=90):
    t0 = time.time()
    while time.time() - t0 < timeout:
        st = status(rid)
        if st.get("status") in (want if isinstance(want, (list, tuple)) else (want,)):
            return st
        time.sleep(0.5)
    return status(rid)

def events(r, name=None):
    try:
        out = [json.loads(l) for l in (r / "events.jsonl").read_text().splitlines()]
    except FileNotFoundError:
        out = []
    return [e for e in out if name is None or e.get("event") == name]

def ledger(tag=""):
    try:
        return [l for l in LEDGER.read_text().splitlines() if tag in l]
    except FileNotFoundError:
        return []

def rec(r, stem):
    try:
        return json.loads((r / "nodes" / f"{stem}.json").read_text())
    except FileNotFoundError:
        return {}

specd = importlib.util.spec_from_file_location("hw0w8m_door", BUILD / "__init__.py")
door = importlib.util.module_from_spec(specd); specd.loader.exec_module(door)
try:
    import wf_test_isolation as _iso; _iso.install(door)   # #71 writer pin
except Exception:
    pass
def call(**a):
    return json.loads(door.handle(a))

PROV, MODEL = "example-provider", "example-model-7"

# ---- A1: pinned lane, no profile -> typed refusal, run failed ----------------
LEDGER.write_text("")
RA = mk("w08ma", [{"id": "pin", "type": "agent", "goal": "A1GOAL do it",
                   "provider": PROV, "model": MODEL}])
out_a = boot("w08ma")
check("A1 run reads failed", "WORKFLOW_FAILED" in out_a and status("w08ma")["status"] == "failed", out_a)
na = rec(RA, "pin")
check("A1 node record carries the typed refusal",
      na.get("status") == "failed" and na.get("error_class") == "route_inexpressible", na)
check("A1 the refusal is pre-Popen: ZERO launches billed", ledger("A1GOAL") == [], ledger())
check("A1 the error names the remedy (the patch shape the law re-checks)",
      "require_route" in (na.get("error") or ""), (na.get("error") or "")[:200])

# ---- A2: the named remedy WORKS: patch require_route:false on the node -------
am = call(action="amend", run_id="w08ma",
          patch={"nodes": {"pin": {"require_route": False}}})
check("A2 amend accepted", am.get("ok") is True, am)
st = wait_for("w08ma", "done")
check("A2 the run recovers WITHOUT stop/kill/redrive surgery", st.get("status") == "done", st)
check("A2 the spent refusal is announced",
      len(events(RA, "node.route_guard_remediated")) == 1, events(RA))
check("A2 the spent record was archived (redrive-history fold law)",
      (RA / "nodes" / "pin.redrive-history.jsonl").exists(),
      sorted(p.name for p in (RA / "nodes").iterdir()))
check("A2 the archived line names the spent refusal",
      (RA / "nodes" / "pin.redrive-history.jsonl").exists() and
      any(json.loads(l).get("error_class") == "route_inexpressible"
          for l in (RA / "nodes" / "pin.redrive-history.jsonl").read_text().splitlines()),
      (RA / "nodes" / "pin.redrive-history.jsonl").read_text() if (RA / "nodes" / "pin.redrive-history.jsonl").exists() else "")
check("A2 exactly one launch after remediation (seat default, no -m on the ledger)",
      len(ledger("A1GOAL")) == 1, ledger("A1GOAL"))
na2 = rec(RA, "pin")
check("A2 the re-driven lane commits done", na2.get("status") == "done", na2)

# ---- A3: same recovery via graph defaults.require_route:false ---------------
LEDGER.write_text("")
RB = mk("w08mb", [{"id": "pin", "type": "agent", "goal": "A3GOAL do it",
                   "provider": PROV, "model": MODEL}])
check("A3 refuses identically before the remedy",
      "WORKFLOW_FAILED" in boot("w08mb") and status("w08mb")["status"] == "failed")
g3 = json.loads((RB / "graph.json").read_text())
g3["defaults"] = {"require_route": False}
am3 = call(action="amend", run_id="w08mb", graph=g3)
check("A3 full-graph amend accepted", am3.get("ok") is True, am3)
st3 = wait_for("w08mb", "done")
check("A3 defaults precedence re-checked live: run recovers", st3.get("status") == "done", st3)
check("A3 remediation announced", len(events(RB, "node.route_guard_remediated")) == 1, events(RB))

# ---- A4: fail-closed — with no amend the refusal STANDS ----------------------
LEDGER.write_text("")
RC = mk("w08mc", [{"id": "pin", "type": "agent", "goal": "A4GOAL do it",
                   "provider": PROV, "model": MODEL}])
boot("w08mc")
rd = call(action="redrive", run_id="w08mc")
check("A4 redrive accepted on the failed run", rd.get("ok") is True, rd)
st4 = wait_for("w08mc", ["failed", "done"], timeout=60)
check("A4 still-inexpressible lane re-dies typed (never swallowed)",
      st4.get("status") == "failed"
      and rec(RC, "pin").get("error_class") == "route_inexpressible",
      (st4, rec(RC, "pin")))
check("A4 no remediation event on an un-amended lane",
      events(RC, "node.route_guard_remediated") == [], events(RC))
check("A4 zero launches — the stand is again pre-Popen", ledger("A4GOAL") == [], ledger("A4GOAL"))

# ---- A5: redrive honors done fanout item receipts (per-item replay-skip) ----
LEDGER.write_text("")
RE = mk("w08me", [{"id": "fan", "type": "agent",
                   "fanout": {"items": ["a0", "FAILME-a1", "a2", "FAILME-a3"],
                              "goal": "A5GOAL work {item}"}}])
out_e = boot("w08me")
st5 = status("w08me")
check("A5 fanout node dies with two done and two failed legs",
      "WORKFLOW_FAILED" in out_e and st5.get("status") == "failed"
      and "2/4 items failed" in (rec(RE, "fan").get("error") or ""),
      (out_e, (rec(RE, "fan").get("error") or "")[:160]))
# first wave: the two clean legs launch once each; each FAILME leg burns its
# full 2-attempt ladder (empty answer -> schema repair attempt) = 6 launches.
check("A5 first wave launched 6 times (4 legs, 2 schema-repair retries)",
      len(ledger("A5GOAL")) == 6, ledger("A5GOAL"))
n_before = len([e for e in events(RE, "item.started") if e.get("index") in (0, 2)])
check("A5 done legs .0/.2 committed done",
      rec(RE, "fan.0").get("status") == "done" and rec(RE, "fan.2").get("status") == "done",
      (rec(RE, "fan.0").get("status"), rec(RE, "fan.2").get("status")))
(HOME / "a5-ok").write_text("flip")   # the stub answers FAILME goals once this file exists
os.environ["WF_0W8M_OK"] = str(HOME / "a5-ok")
rd5 = call(action="redrive", run_id="w08me")
check("A5 redrive accepted", rd5.get("ok") is True, rd5)
pres = {(p.get("node"), p.get("item")) for p in (rd5.get("preserved") or [])}
check("A5 the verb preserved the done receipts .0/.2",
      ("fan", "0") in pres and ("fan", "2") in pres, rd5.get("preserved"))
st5b = wait_for("w08me", ["done", "failed"], timeout=90)
check("A5 the run reaches done", st5b.get("status") == "done", st5b)
launched5 = ledger("A5GOAL")
check("A5 ONLY the two failed legs re-spawned (done legs replay, no token burn)",
      len(launched5) == 8 and launched5.count("A5GOAL work a0") == 1
      and launched5.count("A5GOAL work a2") == 1
      and launched5.count("A5GOAL work FAILME-a1") == 3
      and launched5.count("A5GOAL work FAILME-a3") == 3, launched5)
n_after = [e for e in events(RE, "item.started") if e.get("index") in (0, 2)]
check("A5 no new item.started for the replayed done legs",
      len(n_after) == n_before, (n_before, len(n_after)))
replay = [e for e in events(RE, "item.finished") if e.get("replayed")
          and e.get("index") in (0, 2)]
check("A5 the replayed legs emit item.finished replayed:true",
      len(replay) == 2, [e.get("index") for e in replay])
check("A5 the replayed receipts kept their committed bytes",
      rec(RE, "fan.0").get("status") == "done" and rec(RE, "fan.2").get("status") == "done",
      (rec(RE, "fan.0").get("status"), rec(RE, "fan.2").get("status")))

# ---- A6: roster round trip B->A' under a STATIC roster ------------------------
# The review-narrowing leg: after A5's redrive leaves fan.redrive-history
# standing, the B drive OVERWRITES receipts .0/.1 (era-B bytes) while .2/.3
# (era-A, untouched) stand efp-valid. Amending back to A: the drifted legs
# re-spawn (their receipts no longer match the current fingerprint), the
# intact legs replay — and the cj2 counterexample itself (a GENERATED roster
# whose identity moves under efp-stable receipts) stays re-spawn-everything,
# pinned by the untouched test_fanout_input_generation_cj2.
am6b = call(action="amend", run_id="w08me",
            patch={"nodes": {"fan": {"fanout": {"items": ["b0", "b1"],
                                                "goal": "A6GOAL-B work {item}"}}}})
check("A6 roster-B amend accepted", am6b.get("ok") is True, am6b)
st6b = wait_for("w08me", "done", timeout=90)
check("A6 roster B completes", st6b.get("status") == "done", st6b)
am6a = call(action="amend", run_id="w08me",
            patch={"nodes": {"fan": {"fanout": {
                "items": ["a0", "FAILME-a1", "a2", "FAILME-a3"],
                "goal": "A5GOAL work {item}"}}}})
check("A6 roster restored (A') amend accepted", am6a.get("ok") is True, am6a)
st6a = wait_for("w08me", "done", timeout=90)
check("A6 the restored lane completes", st6a.get("status") == "done", st6a)
launched6 = ledger("A5GOAL")
check("A6 the drifted legs (.0/.1, B-era receipts under A' efp) re-spawn",
      launched6.count("A5GOAL work a0") == 2
      and launched6.count("A5GOAL work FAILME-a1") == 4, launched6)
check("A6 the intact legs (.2/.3, era-A receipts untouched by B) replay",
      launched6.count("A5GOAL work a2") == 1
      and launched6.count("A5GOAL work FAILME-a3") == 3, launched6)
check("A6 the A' wave replays exactly the two intact legs",
      sum(1 for e in events(RE, "item.finished") if e.get("replayed")) == 4,
      len([e for e in events(RE, "item.finished") if e.get("replayed")]))

print("EXIT", 0 if ok else 1)
sys.exit(0 if ok else 1)
