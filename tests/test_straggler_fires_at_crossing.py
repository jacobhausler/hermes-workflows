#!/usr/bin/env python3
"""wfperf/notify lane (Task 2) — the fanout.stragglers wake fires AT the
grace-floor crossing, not up to one poll_s late.

The verdict (wfcommon.straggler_verdict) is a pure function of time and
cohort: it trips the instant oldest_open_age > floor_s. The watchdog used to
sleep a FIXED poll_s between evaluations, so a crossing could sit up to
poll_s before anyone noticed (production default: grace 180 > poll 30, the
fat-tail census shape). The lane replaces the fixed sleep with a wait until
the computed crossing instant — min over launched open items of
max(t0, launch) + floor_s — capped at poll_s so a clock problem can never
strand the thread longer than the poll it replaces. Post-fire cadence, the
once-per-wave latch, the coalescer window and every ledger row stay exactly
as the base writes them; the ONLY observable change is WHEN the first fire
lands.

Pinned here through the REAL engine (fake child, private home): 3 fast items
+ 2 QSLEEP-20 sleepers, grace_s=10, poll_s=8, quorum_mode=all. Geometry is
chosen so the crossing (t0 + 10 ≈ 10.2-14) always falls inside poll cell
(8, 16): the BASE fires at its t=16 poll with lateness (oldest_open_age_s -
floor_s) ≥ 2 for any plausible fast-item drift, while the branch fires at
crossing + ~0.05s with lateness < 1. A 1.5s bound separates them with room
on both sides and is not timing-flaky: lateness is read off the engine's own
reported age, not off wall-clock scheduling.

Also pinned (unchanged from base): exactly ONE fanout.stragglers events line
and ONE wake row (latch + coalescer), the named cohort facts, zero
straggler-watchdog errors, and the run still completes.

Run: cd tests && python3 test_straggler_fires_at_crossing.py   (~25s)
"""
import json, os, shutil, subprocess, sys, tempfile, time
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent

FAKE = str(HERE / "fake")
fails = total = 0
def check(name, ok, detail=""):
    global fails, total
    total += 1
    print(("PASS " if ok else "FAIL " + name) + (f" :: {detail[:300]}" if detail and not ok else ""), flush=True)
    if not ok:
        fails += 1

_scratch = Path(tempfile.mkdtemp(prefix="wfnstrag-"))
BASE_ENV = {k: v for k, v in os.environ.items()
            if not k.startswith(("WF_", "FAKE_", "HERMES_WF_")) and k != "HERMES_HOME"}
BASE_ENV["HERMES_HOME"] = str(_scratch / "home")
BASE_ENV["WF_RUNS_ROOT"] = str(_scratch / "runs")
BASE_ENV["WORKFLOW_MAX_SEATS"] = "0"   # est-waf8y D2: pin launch-all against the seat cap
(Path(BASE_ENV["HERMES_HOME"])).mkdir(parents=True, exist_ok=True)

SCHEMA = {"type": "object", "required": ["result"], "properties": {"result": {"type": "string"}}}
GRACE, POLL, QSLEEP = 10.0, 8.0, 20
RUN_ID = "ntfystrag"

r = Path(BASE_ENV["WF_RUNS_ROOT"]) / RUN_ID
(r / "nodes").mkdir(parents=True)
(r / "gates").mkdir()
goals = ["reply ok"] * 3 + [f"QSLEEP {QSLEEP} reply ok"] * 2
(r / "graph.json").write_text(json.dumps({"name": RUN_ID, "nodes": [
    {"id": "fan", "type": "agent", "timeout": 120,
     "fanout": {"items": [{"goal": g} for g in goals], "schema": SCHEMA,
                "quorum_mode": "all"}}]}))
(r / "run.json").write_text(json.dumps({
    "hermes_bin": FAKE, "item_concurrency": len(goals),
    "owner": {"session_id": "ntfystrag-session"},
    "straggler_grace_s": GRACE, "straggler_poll_s": POLL}))

t0 = time.time()
cp = subprocess.run([sys.executable, str(ROOT / "wf.py"), "run", RUN_ID],
                    env=BASE_ENV, capture_output=True, text=True, timeout=180)
check("engine run exited 0", cp.returncode == 0, (cp.stderr or "")[-300:])

def ev_rows(event):
    p = r / "events.jsonl"
    out = []
    if p.exists():
        for line in p.read_text().splitlines():
            try:
                e = json.loads(line)
            except Exception:
                continue
            if e.get("event") == event:
                out.append(e)
    return out

lines = ev_rows("fanout.stragglers")
check("EXACTLY ONE fanout.stragglers events line (latch unchanged)", len(lines) == 1,
      str(len(lines)))
errs = [e for e in ev_rows("item.commit.error")
        if "straggler-watchdog" in json.dumps(e)]
check("zero straggler-watchdog errors (est-waf8y D1 discipline intact)",
      not errs, json.dumps(errs)[:200])

if lines:
    e = lines[0]
    check("cohort facts named as the base names them",
          e.get("open") == [3, 4] and e.get("done") == 3 and e.get("items") == 5,
          json.dumps({k: e.get(k) for k in ("open", "done", "items")}))
    lateness = e.get("oldest_open_age_s", 0) - e.get("floor_s", 0)
    # Branch: fires at crossing + ~0.05s -> lateness ~0.05-0.6.
    # Base: fires at the t=16 poll -> lateness >= 2 for any t0 in [0.2, 4].
    check(f"the wake fired AT the crossing (lateness {lateness:.2f}s < 1.5s; "
          "the base lands >= 2s late on this geometry)",
          lateness < 1.5, f"age={e.get('oldest_open_age_s')} floor={e.get('floor_s')}")

wp = r / "wake.jsonl"
wakes = ([json.loads(l) for l in wp.read_text().splitlines() if l.strip()]
         if wp.exists() else [])
strag_wakes = [w for w in wakes if w.get("event") == "fanout.stragglers"]
check("EXACTLY ONE straggler wake row (once-per-wave latch + coalescer unchanged)",
      len(strag_wakes) == 1, str(len(strag_wakes)))

node = json.loads((r / "nodes" / "fan.json").read_text())
check("the run still completes (observation, not interference)",
      node.get("status") == "done", str(node.get("status")))

print(f"wall {time.time() - t0:.1f}s")
shutil.rmtree(_scratch, ignore_errors=True)
print(f"EXIT {0 if fails == 0 else 1}  ({total - fails}/{total})")
sys.exit(0 if fails == 0 else 1)
