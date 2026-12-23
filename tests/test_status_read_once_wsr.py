#!/usr/bin/env python3
"""wsr — the status/wait read path derives each file ONCE per call.

The read verbs used to re-derive the same run inside ONE status call:
find_run's view-check run_state PLUS _resolve_read_run's second run_state
(2 lock-probe spawns, 2 whole events.jsonl reads), a whole-runs-root scandir
per read, every node record read 6x, graph.json parsed 7x and inbox.jsonl
re-read per node. The fix hands the winner's derived state back from
find_run_state (same pick law, same winner — pinned by test_findrun_twin_t1kk
and test_tiebreak_law_1n7gx S8, re-checked here in find_run_state's own
shape), passes the published graph + the ONE record map down
(run_child_metrics graph=/records=, bd_2026-11-25-cj2's one-revision law),
reads AND parses inbox.jsonl once (an absent inbox is probed once per call
by sentinel), and reads events.jsonl whole exactly once per call — the base
read it twice through the double derivation; a bounded tail was tried and
dropped: it answered verdicts from byte shapes no writer emits.

RED at base on every count check below (the counts ARE the saving, observable
as behaviour — no timing): base answers this fixture with graph.json x7,
node records x6 each, inbox xN, events x2, 2 probe spawns, 1 runs-root
scandir. GREEN at wsr head: 2 / 2 / 1 / 1 / 1 / 0. The payload itself is
byte-identical (the differential harness compares it case by case); C9 pins
the wait->status hand-off inside one call.

Run: env -u HERMES_HOME -u WF_RUNS_ROOT python3 tests/test_status_read_once_wsr.py
"""
import importlib.util, json, os, sys, tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
# system temp (the test_findrun_twin_t1kk fixture pattern): never litter the
# checkout with fixture homes.
BASE = Path(tempfile.mkdtemp(prefix="wsr-"))
HOME = BASE / "home"
(HOME / "workflows").mkdir(parents=True)
# hermetic env: single-root shape (WF_RUNS_ROOT == HERMES_HOME/workflows),
# inherited lane roots scrubbed, never a real hermes binary.
for k in [k for k in os.environ if k.startswith(("WF_", "HERMES_WF_"))]:
    os.environ.pop(k)
os.environ["HERMES_HOME"] = str(HOME)
os.environ["WF_RUNS_ROOT"] = str(HOME / "workflows")
os.environ["HERMES_WF_HERMES_BIN"] = "/nonexistent-hermes-bin"
sys.path.insert(0, str(ROOT))
spec = importlib.util.spec_from_file_location("wsr_door", ROOT / "__init__.py")
door = importlib.util.module_from_spec(spec)
spec.loader.exec_module(door)
wfcommon = door._common
wfcommon.set_owner_setting_reader(lambda key: None)

checks, fails = 0, []
def check(label, cond, detail=""):
    global checks
    checks += 1
    print(("PASS " if cond else "FAIL ") + label + ("" if cond or not detail else "  ::  " + str(detail)[:300]))
    if not cond:
        fails.append(label)

# ------------------------------------------------------------------ fixture
R = HOME / "workflows" / "20990101-000000-wsr"
(R / "nodes").mkdir(parents=True)
graph = {"name": "wsr", "nodes": [{"id": f"n{i}", "type": "agent", "goal": "g"} for i in range(3)]}
(R / "graph.json").write_text(json.dumps(graph))
(R / "run.json").write_text(json.dumps({"run_id": R.name, "name": "wsr",
                                        "started": "2099-01-01T00:00:00+00:00"}))
byid = {n["id"]: n for n in graph["nodes"]}
for i in range(3):
    nid = f"n{i}"
    (R / "nodes" / f"{nid}.json").write_text(json.dumps(
        {"status": "done", "output": {"answer": "ok"}, "ms": 100,
         "efp": wfcommon.efp(byid, byid[nid]),
         "fp_rule_version": wfcommon.FP_RULE_VERSION}))
(R / "events.jsonl").write_text(
    "".join(json.dumps({"ts": f"2099-01-01T00:00:0{i}+00:00", "event": f"e{i}"}) + "\n"
            for i in range(5))
    + json.dumps({"ts": "2099-01-01T00:00:09+00:00", "event": "run.done"}) + "\n")
(R / "runner_exit.json").write_text(json.dumps(
    {"reason": "done", "at": "2099-01-01T00:00:10+00:00",
     "graph_fingerprint": wfcommon.graph_fingerprint(graph),
     "fp_rule_version": wfcommon.FP_RULE_VERSION}))
(R / "inbox.jsonl").write_text(json.dumps({"node": "n0", "text": "hello", "cmd": "steer"}) + "\n")

# ------------------------------------------------------- counting the reads
opens, scandirs, spawns = [], [], []
def hook(event, args):
    if event == "open":
        try:
            opens.append(str(args[0]))
        except Exception:
            pass
    elif event == "os.scandir":
        try:
            scandirs.append(str(args[0]))
        except Exception:
            pass
    elif event == "subprocess.Popen":
        spawns.append(str(args[0])[:80])
sys.addaudithook(hook)

# est-043wk: the stamp's hot-file content witness re-reads recently written
# bytes (only while the write can share a filesystem clock tick). C2/C3 count
# the read model's DERIVATION parses/reads, so measure with the witness off
# (stat-only stamp); test_read_side_043wk C8-C10 pins the witness itself.
_orig_fs_stamp = wfcommon._fs_stamp


def _stat_only_stamp(p):
    try:
        st = os.stat(p)
    except OSError:
        return None
    return (st.st_size, st.st_mtime_ns)


wfcommon._fs_stamp = _stat_only_stamp
lock_observations = 0
_orig_lock_state = wfcommon.runner_lock_state


def _counting_lock_state(r):
    global lock_observations
    lock_observations += 1
    return _orig_lock_state(r)


wfcommon.runner_lock_state = _counting_lock_state
out = door.act_status({"run_id": R.name})
wfcommon.runner_lock_state = _orig_lock_state
wfcommon._fs_stamp = _orig_fs_stamp
n_graph = sum(1 for o in opens if o.endswith("graph.json"))
n_nodes = sum(1 for o in opens if f"{os.sep}nodes{os.sep}" in o and o.endswith(".json"))
n_inbox = sum(1 for o in opens if o.endswith("inbox.jsonl"))
n_events = sum(1 for o in opens if o.endswith("events.jsonl"))
# the runs root may come back resolved (settings_runs_root resolves; macOS
# system temp is a /var -> /private/var symlink) — compare resolved forms
n_root_scan = sum(1 for s in scandirs if s == str((HOME / "workflows").resolve()))

check("C1 the fixture answers done with the inbox steer fact",
      out.get("status") == "done" and (out["nodes"]["n0"].get("steer") or {}).get("queued") == 1,
      json.dumps(out)[:200])
check("C2 graph.json is read twice per status (parse + revision bytes), not seven times",
      n_graph == 2, n_graph)
check("C3 every node record is read twice per status (run_state + the ONE map), not six times",
      n_nodes == 6, n_nodes)
check("C4 inbox.jsonl is read once per status call, not once per node",
      n_inbox == 1, n_inbox)
check("C5 events.jsonl is read whole once per status call, not twice through the double derivation",
      n_events == 1, n_events)
check("C6 the runs root is never enumerated to find one run (single-root shape)",
      n_root_scan == 0, n_root_scan)
# est-043wk rework: the lock probe answers IN PROCESS now (_lock_probe_word —
# the same O_RDWR + flock EX|NB + close word, 24 us instead of a 40-80 ms
# interpreter spawn on every status read), so a status call spawns NO child; the
# law C7 pins — one lock observation per status call, never one per derivation —
# is counted on runner_lock_state itself.
check("C7 no lock-probe child; ONE lock observation per status call",
      len(spawns) == 0 and lock_observations == 1,
      (len(spawns), lock_observations))

# ------------------------------------------- C8: find_run_state keeps the pick law
# (the twin winners are pinned at base by test_findrun_twin_t1kk / tiebreak S8
# through find_run; this re-pins them through find_run_state AND its state leg)
# two-root shape: runs_root via the owner-settings reader (RES), launch root via
# the WF_RUNS_ROOT pin (HOME/workflows — the fixture run's own root).
RES = BASE / "resolved"
RES.mkdir()
def seed(root, name, valid):
    r = root / name
    (r / "nodes").mkdir(parents=True)
    if valid:
        (r / "graph.json").write_text(json.dumps(
            {"name": name, "nodes": [{"id": "a", "type": "agent", "goal": "x"}]}))
        (r / "run.json").write_text(json.dumps({"run_id": name, "name": name,
                                                "started": "2099-01-01T00:00:00+00:00"}))
    else:
        (r / "run.json").write_text("{not json")
TWIN = "20990102-000000-twin"     # torn resolved, valid legacy (launch root)
seed(RES, TWIN, False)
seed(HOME / "workflows", TWIN, True)
wfcommon.set_owner_setting_reader(lambda key: (str(RES) if key == "runs_root" else None))
if not hasattr(wfcommon, "find_run_state"):
    check("C8a torn-resolved twin: find_run_state opens the VALID launch-root twin WITH its view",
          False, "find_run_state absent at this head")
    check("C8b unknown id: resolved path, state None (the create/resume shape)",
          False, "find_run_state absent at this head")
else:
    d, st = wfcommon.find_run_state(TWIN)
    check("C8a torn-resolved twin: find_run_state opens the VALID launch-root twin WITH its view",
          d.resolve() == (HOME / "workflows" / TWIN).resolve()
          and st is not None and st.get("status") == "pending",
          (str(d), st is not None))
    d2, st2 = wfcommon.find_run_state("20990102-000000-ghost")
    check("C8b unknown id: resolved path, state None (the create/resume shape)",
          d2.resolve() == (RES / "20990102-000000-ghost").resolve() and st2 is None, str(d2))
wfcommon.set_owner_setting_reader(lambda key: None)

# ------------------------------- C9: wait hands its ONE derivation to the final status
w = door.act_wait({"run_id": R.name, "timeout": 0})
s = door.act_status({"run_id": R.name})
def _quiet(x):
    """The door's payload minus `observed_at` (w2-23): it is int(time.time()) of
    the read itself, advances by DESIGN on every call, and is the freshness of
    the runner_live field — two reads that straddle a second boundary differ in
    that one stamp alone (the sanction other payload-equality legs take:
    tests/11-golden-solo.py:175, tests/test_wait_payload_76.py quiet_bytes).
    Every other byte is still compared."""
    return {k: v for k, v in x.items() if k != "observed_at"}


check("C9 wait's terminal status rides the tick's derivation, byte-identical to a direct read",
      json.dumps(_quiet(w), sort_keys=True, default=str)
      == json.dumps(_quiet(s), sort_keys=True, default=str),
      json.dumps(w)[:200])

# ------------- C10: an absent inbox is probed ONCE per call (the sentinel)
R2 = HOME / "workflows" / "20990106-000000-noinbox"
(R2 / "nodes").mkdir(parents=True)
graph2 = {"name": "noinbox", "nodes": [{"id": "m0", "type": "agent", "goal": "g"},
                                       {"id": "m1", "type": "agent", "goal": "g"}]}
(R2 / "graph.json").write_text(json.dumps(graph2))
(R2 / "run.json").write_text(json.dumps({"run_id": R2.name, "name": "noinbox",
                                         "started": "2099-01-01T00:00:00+00:00"}))
byid2 = {n["id"]: n for n in graph2["nodes"]}
for nid in ("m0", "m1"):
    (R2 / "nodes" / f"{nid}.json").write_text(json.dumps(
        {"status": "done", "output": {"answer": "ok"}, "ms": 5,
         "efp": wfcommon.efp(byid2, byid2[nid]),
         "fp_rule_version": wfcommon.FP_RULE_VERSION}))
# no inbox.jsonl, no events.jsonl, no runner_exit
opens.clear(); scandirs.clear(); spawns.clear()
out2 = door.act_status({"run_id": R2.name})
n_inbox2 = sum(1 for o in opens if o.endswith("inbox.jsonl"))
check("C10 an absent inbox is probed once per call, not once per node plus the door's probe",
      out2.get("status") == "done" and n_inbox2 == 1, (out2.get("status"), n_inbox2))

print(f"TOTAL {checks} FAIL {len(fails)}")
if fails:
    print("RED: " + "; ".join(fails))
raise SystemExit(1 if fails else 0)