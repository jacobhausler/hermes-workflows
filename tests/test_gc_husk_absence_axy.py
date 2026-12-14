"""w2-31 (D45) — a crashed run nobody waits on is REAPABLE: absence is terminal
when the admission lease proves the holder dead.

Finding: gc's deletion gate was "runner_exit.json PRESENT"
(`__init__.py:8246-8250`: no receipt => `live_or_husk`, with no age path out of
it), while the door writes a synthetic exit receipt only on the RESPAWN path
(`_reap_silent_death`). So the exact run shape a crash leaves — a runner killed
out-of-band, nobody calling `wait` — never gains a receipt and is never reaped,
while every respawned crash is. The reap loop's end state ("only live runs
remain") was unreachable for the class crashes create.

The law this file pins (agent decision D45, `remediation-plan.json`; retuned by
SA3-27 in ledger v3):
  * a dir with NO runner_exit.json is TERMINAL by absence only when the
    admission lease proves the holder dead (`wfcommon._lease_state`: pid+boottime
    identity first, then the heartbeat; anything unproven reads live) — then it
    rides the existing archive-then-cut path unchanged;
  * the reason column comes from the death's OWN claim record
    (`interruptions/<run>.json`) when one exists, never from a receipt the door
    fabricates; without it the row states the honest absence;
  * a LEGACY dir (no lease at all) is unproven: reported with its proof, never
    cut. A live holder is reported the same way, never cut;
  * the exit-receipt path itself is untouched (a present receipt still reads
    terminal, reason recorded, never matched).

Hermetic: isolated HOME/HERMES_HOME/TMPDIR, fixtures only, no children.
Run: python3 tests/test_gc_husk_absence_axy.py   (exit code is the verdict)
"""
import importlib, json, os, sys, tempfile, time
from pathlib import Path

HERE = Path(__file__).resolve().parent
BUILD = HERE.parent
sys.path.insert(0, str(BUILD))

_tmp = tempfile.TemporaryDirectory(
    prefix=".tmp-axy31-", dir=os.environ.get("TMPDIR") or str(HERE))
HOME = Path(_tmp.name)
os.environ["HOME"] = str(HOME)
os.environ["HERMES_HOME"] = str(HOME)
os.environ["WF_RUNS_ROOT"] = str(HOME / "workflows")
(HOME / "config.yaml").write_text("model:\n  default: seat-model-a\n")

door = importlib.import_module("__init__")
import wf_test_isolation as _iso; _iso.install(door)  # pin settings.runs_root

RUNS = Path(os.environ["WF_RUNS_ROOT"])
RUNS.mkdir(parents=True, exist_ok=True)
FAILS = []


def check(name, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + name
          + (f"  [{detail}]" if detail and not cond else ""))
    if not cond:
        FAILS.append(name)


GRAPH = {"name": "probe-axy31", "nodes": [
    {"id": "a", "type": "agent", "goal": "g"}]}
DEAD_PID = 999999          # absent from /proc here (kill -0 => ESRCH)
STALE_S = float(door._common.LEASE_STALE_S)


def run_dir(rid, exit_reason=None, lease=None, claim=None):
    d = RUNS / rid
    (d / "nodes").mkdir(parents=True)
    (d / "graph.json").write_text(json.dumps(GRAPH))
    (d / "run.json").write_text(json.dumps({"name": "probe-axy31"}))
    (d / "events.jsonl").write_text('{"ts":"T0","event":"run.started"}\n')
    (d / "wf.pid").write_text(str(DEAD_PID))
    if exit_reason is not None:
        (d / "runner_exit.json").write_text(json.dumps({"reason": exit_reason}))
    if lease is not None:
        (d / "runner.lease").write_text(json.dumps(lease))
    if claim is not None:
        (d / "interruptions").mkdir()
        (d / "interruptions" / f"{rid}.json").write_text(json.dumps(claim))
    return d


# ---- fixtures ---------------------------------------------------------------
hd = run_dir("20261201-000001-huskdead",
             lease={"pid": DEAD_PID, "boottime": 12345, "at": time.time() - 10 * STALE_S})
hc = run_dir("20261201-000002-huskclaim",
             lease={"pid": DEAD_PID, "boottime": 12345, "at": time.time() - 10 * STALE_S},
             claim={"status": "interrupted", "error_class": "crashed",
                    "reason": "crashed (no exit record)"})
hl = run_dir("20261201-000003-husklegacy")                       # no lease at all
hv = run_dir("20261201-000004-husklive",
             lease={"pid": DEAD_PID, "boottime": 12345, "at": time.time()})   # beating
t = run_dir("20261201-000005-terminal", exit_reason="done")

out = door.act_gc({"runs_roots": [str(RUNS)], "grace_days": 0, "age_days": 0})
counts = out.get("counts") or {}
cuts = {row["run_id"]: row for row in (out.get("cuts") or [])}
husk = {row["run_id"]: row for row in ((out.get("report") or {}).get("live_or_husk") or [])}

# ---- dry run: the plan -------------------------------------------------------
check("T1 gc answers ok on the fixture root", out.get("ok") is True, str(out)[:240])
check("T1 a lease-proven-dead husk is CUT CANDIDATE (was: live_or_husk forever)",
      "20261201-000001-huskdead" in cuts, str(sorted(cuts)))
check("T1 its reason states the honest absence",
      cuts.get("20261201-000001-huskdead", {}).get("exit_reason")
      == "husk (no runner exit; lease proven dead)",
      str(cuts.get("20261201-000001-huskdead")))
check("T1 the claim record names the death when one exists",
      cuts.get("20261201-000002-huskclaim", {}).get("exit_reason")
      == "husk (no runner exit): crashed (no exit record)",
      str(cuts.get("20261201-000002-huskclaim")))
check("T1 the husk count is reported as its own row count",
      counts.get("husk_dead") == 2 and counts.get("terminal") == 3, str(counts))
check("T1 a LEGACY dir (no lease) is UNPROVEN: reported, never cut",
      "20261201-000003-husklegacy" not in cuts
      and husk.get("20261201-000003-husklegacy", {}).get("proof") == "absent",
      str(husk.get("20261201-000003-husklegacy")))
check("T1 a LIVE holder is never cut and names its proof",
      "20261201-000004-husklive" not in cuts
      and husk.get("20261201-000004-husklive", {}).get("proof") == "live",
      str(husk.get("20261201-000004-husklive")))
check("T1 the exit-receipt path is unchanged (a present receipt still cuts)",
      cuts.get("20261201-000005-terminal", {}).get("exit_reason") == "done",
      str(cuts.get("20261201-000005-terminal")))
check("T1 the dry run deleted NOTHING",
      all(d.is_dir() for d in (hd, hc, hl, hv, t)), "a fixture vanished before apply")

# ---- apply: the existing archive-then-cut path -------------------------------
out2 = door.act_gc({"runs_roots": [str(RUNS)], "grace_days": 0, "age_days": 0,
                    "apply": True})
check("T2 apply answers ok", out2.get("ok") is True and out2.get("applied") is True,
      str(out2)[:240])
check("T2 the lease-proven-dead husks are gone", not hd.exists() and not hc.exists(),
      f"huskdead={hd.exists()} huskclaim={hc.exists()}")
check("T2 the unproven and the live dirs SURVIVE", hl.is_dir() and hv.is_dir(),
      f"legacy={hl.is_dir()} live={hv.is_dir()}")
check("T2 a metadata archive was sealed before the cut",
      all((RUNS / "gc-archive" / f"{rid}.tar.gz").exists()
          for rid in ("20261201-000001-huskdead", "20261201-000002-huskclaim")),
      str(sorted(p.name for p in (RUNS / "gc-archive").glob("*")) if
          (RUNS / "gc-archive").is_dir() else "no archive dir"))

print()
if FAILS:
    print(f"FAILED {len(FAILS)}: {FAILS}")
    sys.exit(1)
print("ALL PASS")
