"""w2-32 (D47) — every "re-invoke to retry" hint names its IN-FLIGHT scope.

Finding: the only retry governor is the lane entry, and it refuses a second
admission only while the incumbent is UNFINISHED
(`_lane_state`: `unfinished = state not in wfcommon.TERMINAL_STATUSES`,
`__init__.py:3749`; the dedupe branch reads that flag at :4487). `start`'s text
says so ("dedupes a double-start while unfinished", :897) but dispatch's two
hints said "the derived lane key makes the retry dedupe-safe" (:941, :7652,
:7661) with no scope — a scheduler re-invoking the batch re-admits every item
whose run has finished.

The law this file pins (reframe R2-15; agent decision D47 keeps readmission and
corrects the hints):
  * the three dispatch hint strings name the scope — dedupe covers an UNFINISHED
    incumbent only, a terminal incumbent re-admits;
  * no "dedupe-safe" claim survives in the module (the unscoped vocabulary is
    deleted, not shadowed);
  * the two facts the hint states are TRUE of the read model: `_lane_state`
    reports unfinished for a live/pending incumbent and finished for a terminal
    one.

Hermetic: isolated HOME/HERMES_HOME/TMPDIR, fixtures only, no children, no network.
Run: python3 tests/test_dispatch_retry_scope_axy.py   (exit code is the verdict)
"""
import fcntl, importlib, json, os, sys, tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
BUILD = HERE.parent
sys.path.insert(0, str(BUILD))

_tmp = tempfile.TemporaryDirectory(
    prefix=".tmp-axy32-", dir=os.environ.get("TMPDIR") or str(HERE))
HOME = Path(_tmp.name)
os.environ["HOME"] = str(HOME)
os.environ["HERMES_HOME"] = str(HOME)
os.environ["WF_RUNS_ROOT"] = str(HOME / "workflows")
(HOME / "config.yaml").write_text("model:\n  default: seat-model-a\n")

door = importlib.import_module("__init__")
import wf_test_isolation as _iso; _iso.install(door)  # pin settings.runs_root

RUNS = Path(os.environ["WF_RUNS_ROOT"])
RUNS.mkdir(parents=True, exist_ok=True)
SRC = (BUILD / "__init__.py").read_text(encoding="utf-8")
FAILS = []


def check(name, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + name
          + (f"  [{detail}]" if detail and not cond else ""))
    if not cond:
        FAILS.append(name)


GRAPH = {"name": "probe-axy32", "nodes": [{"id": "a", "type": "agent", "goal": "g"}]}


WFCOMMON = door._common


def run_dir(rid, exit_reason=None):
    d = RUNS / rid
    (d / "nodes").mkdir(parents=True)
    (d / "graph.json").write_text(json.dumps(GRAPH))
    (d / "run.json").write_text(json.dumps({"name": "probe-axy32"}))
    (d / "events.jsonl").write_text('{"ts":"T0","event":"run.started"}\n')
    if exit_reason is not None:
        # a VALID verdict: the receipt's own fingerprint rule is what makes
        # runner_exit_read promote it over the "interrupted" default
        (d / "runner_exit.json").write_text(json.dumps(
            {"reason": exit_reason, "at": "T0",
             "graph_fingerprint": WFCOMMON.graph_fingerprint(GRAPH),
             "fp_rule_version": WFCOMMON.FP_RULE_VERSION}))
    return d


# ---- T1: the schema names the scope ----------------------------------------
np = (door.WORKFLOW_PARAMS["properties"].get("no_park") or {}).get("description", "")
check("T1 no_park names the in-flight scope (UNFINISHED) and the re-admit",
      "UNFINISHED" in np and "NEW run" in np, np[-260:])
check("T1 no_park still documents the fan-and-report shape it always did",
      "fan-and-report" in np and "never sleeps" in np, np[:200])

# ---- T2: the two held-row hints name it, and the old claim is GONE ----------
_hints = [ln.strip() for ln in SRC.splitlines() if "re-dispatch" in ln and "hint=" in ln]
check("T2 both held-row hints were found", len(_hints) == 2, str(_hints))
check("T2 both name the scope (UNFINISHED incumbent, a finished item re-admits)",
      all("UNFINISHED" in h and "NEW run" in h for h in _hints), str(_hints)[:400])
check("T2 the unscoped 'dedupe-safe' claim is deleted from the module",
      "dedupe-safe" not in SRC, "still present")

# ---- T3: the read model states what the hints now claim ---------------------
done = run_dir("20990101-000060-fixt", exit_reason="done")
st_done = door._lane_state("k-done", {"lane_key": "k-done", "run_id": done.name})
check("T3 a TERMINAL incumbent reads finished => a re-dispatch re-admits",
      st_done.get("state") == "done" and st_done.get("unfinished") is False,
      str(st_done))

live = run_dir("20990101-000061-fixt")
# a HELD admission flock IS the liveness proof (91b9a3de) — hold it for real
_lh = (live / "runner.lock").open("a+b")
fcntl.flock(_lh, fcntl.LOCK_EX)
st_live = door._lane_state("k-live", {"lane_key": "k-live", "run_id": live.name})
fcntl.flock(_lh, fcntl.LOCK_UN)
_lh.close()
check("T3 an in-flight incumbent reads unfinished => the retry dedupes",
      st_live.get("state") == "running" and st_live.get("unfinished") is True,
      str(st_live))

pend = run_dir("20990101-000062-fixture")
st_pend = door._lane_state("k-pend", {"lane_key": "k-pend", "run_id": pend.name})
check("T3 a pending incumbent is unfinished too (the scope is the lane entry)",
      st_pend.get("unfinished") is True, str(st_pend))

check("T3 the dedupe branch still consumes exactly that flag (one governor)",
      'if incumbent["unfinished"]:' in SRC, "the branch moved — re-pin this test")

print()
if FAILS:
    print(f"FAILED {len(FAILS)}: {FAILS}")
    sys.exit(1)
print("ALL PASS")
