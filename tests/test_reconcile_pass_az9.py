#!/usr/bin/env python3
"""bd_2026-11-13-az9 — the reconcile-pass law, re-driven as the notice
funnel's law (SLIM-30 WP-R15: the per-run stamp was a second store of one
law; the stamp, its identity math, and the pass's `run.reconciled` notice are
gone — both call sites passed notice=False, so the loud path was exercised
nowhere).

The evidence that killed the stamp: a 4,343-row quorum storm and 16 provably
zero-info owner re-notices, all traced to reconcile passes (respawn boot
scans, settled-failed re-entries) re-firing on SETTLED states. The surviving
law is the funnel's, over the same committed records:

  F1             — every reconcile pass writes exactly ONE run.reconcile
                   audit row and ZERO notices, on first sight and ever after
                   (the pass is stateless: no store to seed, converge, or
                   drift).
  F2             — the pass never mints an owner wake, not even when the
                   state moves between passes: the commit edge and the
                   call site's own transition own every narration.
  F3 (funnel)    — a re-fired owner notice over an already-settled identity
                   (delivered or nowhere-ever) costs ZERO rows and ZERO POSTs
                   (notify's settled-instance net — the engine-level law the
                   stamp used to pre-empt at the settled-failed boundary).
  F4 (engine)    — the s34 storm fixture: the straggler cohort is noticed
                   EXACTLY once, no reconcile notice rides the storm, and a
                   settled re-drive adds NO new owner wake, re-EMITS the
                   lifecycle line (spawner contract), and appends audit rows
                   only (run.blocked may re-log: rows are cheap, wakes are
                   transitions).

Run: python3 tests/test_reconcile_pass_az9.py
"""
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
HOME = HERE / "home-az9"
os.environ["HERMES_HOME"] = str(HOME)
os.environ["WF_RUNS_ROOT"] = str(HOME / "workflows")
sys.path.insert(0, str(ROOT))
import wf  # noqa: E402
import wfcommon  # noqa: E402

ok = True
def check(label, cond, detail=""):
    global ok
    print(("PASS " if cond else "FAIL " ) + label + ("" if cond or not detail else f"  {detail}"))
    ok = ok and bool(cond)

if HOME.exists():
    shutil.rmtree(HOME)
RUNS = HOME / "workflows"
RUNS.mkdir(parents=True)

NODES = [{"id": "a", "type": "agent", "goal": "ga"},
         {"id": "b", "type": "agent", "goal": "gb"}]
BYID = {n["id"]: n for n in NODES}


def mkrun(name, records):
    """A settled run dir: committed graph, owner stamp, the named node records."""
    run = RUNS / name
    (run / "nodes").mkdir(parents=True)
    (run / "gates").mkdir()
    (run / "graph.json").write_text(json.dumps({"name": name, "nodes": NODES}))
    (run / "run.json").write_text(json.dumps({"owner": {"session_id": "az9-session"}}))
    (run / "wake_protocol").write_text("runner-authored/v1")
    for nid, rec in records.items():
        rec = dict(rec)
        rec["efp"] = wfcommon.efp(BYID, BYID[nid])
        rec["fp_rule_version"] = wfcommon.FP_RULE_VERSION
        (run / "nodes" / f"{nid}.json").write_text(json.dumps(rec))
    return run


def events(run, ev):
    p = run / "events.jsonl"
    if not p.exists():
        return []
    out = []
    for line in p.read_text().splitlines():
        try:
            e = json.loads(line)
        except Exception:
            continue
        if isinstance(e, dict) and e.get("event") == ev:
            out.append(e)
    return out


def wakes(run, ev=None):
    p = run / "wake.jsonl"
    if not p.exists():
        return []
    out = []
    for line in p.read_text().splitlines():
        try:
            e = json.loads(line)
        except Exception:
            continue
        if isinstance(e, dict) and (ev is None or e.get("event") == ev):
            out.append(e)
    return out


SETTLED = {"a": {"status": "failed", "error": "boom", "error_class": "timeout"},
           "b": {"status": "done", "output": {"result": "ok"}}}

# ---- F1: stateless pass — one audit row, zero notices, ever ------------------------
r1 = mkrun("az9-settled", json.loads(json.dumps(SETTLED)))
wf.reconcile_pass(r1)
check("F1 first pass writes exactly one run.reconcile audit row",
      len(events(r1, "run.reconcile")) == 1, str(events(r1, "run.reconcile")))
check("F1 the row names the durable amendment generation the pass read",
      events(r1, "run.reconcile")[0].get("rev") == 0,
      str(events(r1, "run.reconcile")))
check("F1 first pass mints ZERO notices", len(wakes(r1)) == 0, str(wakes(r1)))
check("F1 no stamp store is created (one law, one store)",
      not (r1 / "reconcile.stamp.json").exists())
wf.reconcile_pass(r1)
check("F1 second pass: one more audit row, still ZERO notices (stateless: nothing "
      "to seed, converge, or drift)",
      len(events(r1, "run.reconcile")) == 2 and len(wakes(r1)) == 0,
      f"rows={len(events(r1, 'run.reconcile'))} wakes={len(wakes(r1))}")

# ---- F2: a move between passes narrates nothing from the pass ----------------------
rec_b = json.loads((r1 / "nodes" / "b.json").read_text())
rec_b.update({"status": "failed", "error": "boom2", "error_class": "timeout"})
rec_b.pop("output", None)
(r1 / "nodes" / "b.json").write_text(json.dumps(rec_b))
with open(r1 / "events.jsonl", "a") as f:
    f.write(json.dumps({"event": "graph.amended", "at": "2026-11-19T00:00:00+00:00"}) + "\n")
wf.reconcile_pass(r1)
check("F2 pass over moved state + an amendment step: audit row only, ZERO notices "
      "(the commit edge and the call site own the narration)",
      len(events(r1, "run.reconcile")) == 3 and len(wakes(r1)) == 0,
      f"rows={len(events(r1, 'run.reconcile'))} wakes={len(wakes(r1))}")
check("F2 the row follows the durable rev (graph.amended counted)",
      events(r1, "run.reconcile")[-1].get("rev") == 1,
      str(events(r1, "run.reconcile")[-1]))

# ---- F3: the funnel's settled-instance net (the law that subsumed the stamp) -------
verdict = wf.notify(r1, "run.failed", graph={"nodes": NODES})
w_after_first = wakes(r1, "run.failed")
check("F3 first re-fired run.failed lands exactly one wake row (settled as a "
      "nowhere-ever miss with no reachable endpoint)",
      len(w_after_first) == 1, str(w_after_first))
verdict2 = wf.notify(r1, "run.failed", graph={"nodes": NODES})
check("F3 a re-fire over the same identity settles at the ledger tail: the same "
      "tid yields no second row (zero-delta re-notice IS 'tid settled')",
      len(wakes(r1, "run.failed")) == len(w_after_first),
      str(wakes(r1, "run.failed")))
check("F3 `run.reconciled` is no longer a wake class (registry + template gone)",
      "run.reconciled" not in wf._WAKE_EVENTS and "run.reconciled" not in wf._WAKE_TEMPLATES)

# ---- F4: the s34 storm fixture (s-family re-run under the funnel law) --------------
# Geometry from the incident: a fan-out fat tail where the stragglers RETRY (their
# launch stamps get overwritten while the open pair holds — the re-stamp class that
# re-armed the old latch into the 4,343-row / 16-re-notice storm). The straggler
# cohort is one transition: EXACTLY ONE wake; the retry re-stamp class writes audit
# rows only. Then a settled re-drive: the boundary pass writes its audit row, the
# branch re-narrates the ledger (run.blocked re-logs — rows are cheap), and the
# funnel settles the run.failed re-fire silently: the owner sees NOTHING new.
FAKE = str(HERE / "fake")
storm = RUNS / "az9-s34-storm"
(storm / "nodes").mkdir(parents=True)
(storm / "gates").mkdir()
items = [{"goal": "reply ok"}] * 4 + [{"goal": "QSLEEP 6 FAILME reply ok"}] * 2
(storm / "graph.json").write_text(json.dumps({"name": storm.name, "nodes": [
    {"id": "fan", "type": "agent", "timeout": 120,
     "fanout": {"items": items, "quorum_mode": "all",
                "schema": {"type": "object", "properties": {"result": {"type": "string"}},
                           "required": ["result"]}}},
    # the storm run's tail: a join that dies, so the fixture lands the run in
    # the settled-failed state the boundary-pass law owns (the re-run below
    # re-enters exactly that branch).
    {"id": "join", "type": "agent", "after": ["fan"], "goal": "FAILME join"}]}))
(storm / "run.json").write_text(json.dumps({
    "hermes_bin": FAKE, "item_concurrency": 6,
    "owner": {"session_id": "az9-storm-session"},
    "straggler_grace_s": 2, "straggler_poll_s": 0.5}))
env = dict(os.environ, WF_SEATS_DIR=str(HOME / "seats"), FAKE_LOG=str(HOME / "fake.log"),
           WORKFLOW_MAX_SEATS="0")
cp = subprocess.run([sys.executable, str(ROOT / "wf.py"), "run", storm.name],
                    env=env, capture_output=True, text=True, timeout=300)
storm_events = [json.loads(l) for l in
                (storm / "events.jsonl").read_text().splitlines() if l.strip()]
storm_lines = [e for e in storm_events if e.get("event") == "fanout.stragglers"]
straggler_spawns = sum(1 for l in (HOME / "fake.log").read_text().splitlines()
                       if "QSLEEP" in l)
check("F4 non-vacual: the storm shape ran (4 straggler spawns = 2 items x 1 retry) "
      "and the cohort tripped", straggler_spawns >= 4 and len(storm_lines) >= 1,
      f"spawns={straggler_spawns} lines={len(storm_lines)} out={cp.stdout[:200]}")
check("F4 the straggler cohort is noticed EXACTLY once (storm's single alarm)",
      len(wakes(storm, "fanout.stragglers")) == 1,
      str(len(wakes(storm, "fanout.stragglers"))))
check("F4 no reconcile-notice rode the storm itself (the pass mints no notices)",
      len(wakes(storm, "run.reconciled")) == 0,
      str(wakes(storm, "run.reconciled")))
if len(storm_lines) >= 2:
    check("F4 the retry re-stamp class writes audit-only rows (noticed:false) "
          "— the 4,343-row storm re-run silent on the wake channel",
          storm_lines[0].get("noticed") is True
          and all(e.get("noticed") is False for e in storm_lines[1:]),
          json.dumps([(e.get("done"), e.get("open"), e.get("noticed"))
                      for e in storm_lines]))
check("F4 audit rows keep the full cohort record (rows were NOT cut, wakes were)",
      all("noticed" in e for e in storm_lines), json.dumps(storm_lines[:1]))
# s-family RE-RUN: re-drive the settled fixture — the boundary pass re-enters,
# the funnel settles the run.failed re-fire (engine-level AC-A re-driven as the
# funnel's law: zero new owner turns, audit rows only).
before_wakes = len(wakes(storm))
before_audits = len(events(storm, "run.reconcile"))
cp2 = subprocess.run([sys.executable, str(ROOT / "wf.py"), "run", storm.name],
                     env=env, capture_output=True, text=True, timeout=120)
check("F4 re-run of the settled fixture: ZERO new owner notices (settled tid: "
      "zero rows, zero POSTs)",
      len(wakes(storm)) == before_wakes,
      f"before={before_wakes} after={len(wakes(storm))} out={cp2.stdout[:200]}")
check("F4 re-run added pass audit rows and nothing louder — the boundary pass "
      "re-checked and stayed quiet on the wake channel (the run.blocked re-log "
      "is audit: rows are cheap, wakes are transitions)",
      len(events(storm, "run.reconcile")) >= before_audits + 1
      and all(e.get("rev") is not None for e in events(storm, "run.reconcile")),
      f"before={before_audits} after={len(events(storm, 'run.reconcile'))}")
check("F4 re-run still re-EMITS the lifecycle line (spawner contract untouched)",
      "WORKFLOW_FAILED" in cp2.stdout, cp2.stdout[:200] + cp2.stderr[:200])

print("EXIT " + ("0" if ok else "1"))
sys.exit(0 if ok else 1)
