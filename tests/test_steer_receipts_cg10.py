"""RC11 CG-10 (frame 11): the steer ledger's receipts come from the run's own
recorded steer events — never invented, never the steering text.

The desktop's read model (dashboard /runs/{id} full view -> node facts ->
`steer`) carries, beside the exact {queued, baked, consumed} counts, a BOUNDED
newest-first list of the node's recorded steer receipts. A receipt is one
`steer.*` row of <run>/events.jsonl addressed to the node; its id is that row's
1-based line in the append-only log. Only identity/time/stage fields ride:
{id, stage, at, n, spawn}. Pinned here, against a synthetic run dir whose
steering bodies are canary strings:

  R1  receipts are newest-first, id = e<line>, at = the event's own ts
  R2  no body/private field ever rides (text, chars, session_id, ack, push_*)
  R3  the counts stay exact and unchanged beside the receipts
  R4  bounded: at most STEER_RECEIPTS_MAX rows, receipts_total counts them all
  R5  a zero-line bake is a spawn receipt, not a steer receipt (dropped)
  R6  a fan-out item's bake/consume rows (logged under the parent id) are never
      attributed to the parent or to an item; items stay counts-only
  R7  legacy: a node with steer files but no steer events stays counts-only,
      byte-identical; a run with no events.jsonl stays counts-only
  R8  a delivered-only node (live push, nothing queued) shows its receipt
  R9  the door's status payload stays counts-only (payload law unchanged)
  R10 one events read per response: the projection's cost does not grow with
      the number of steered nodes
  R11 malformed steer rows (unhashable node/event, bool spawn) are skipped,
      never a crash and never a receipt
"""
import atexit, builtins, importlib.util, json, os, shutil, sys, tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import wfcommon


def _load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


pin_env = _load("wf_spawn_isolation_762",
                Path(__file__).parent / "fixtures" / "wf_spawn_isolation_762.py").pin_env

HOME = Path(tempfile.mkdtemp(prefix="home-steer-cg10-"))
atexit.register(shutil.rmtree, HOME, True)   # remove only this test's private temporary home
os.environ["HERMES_HOME"] = str(HOME)
os.environ.update(pin_env({}, HOME / "workflows", home=HOME))
api = _load("steer_cg10_dashboard", ROOT / "dashboard" / "plugin_api.py")
door = _load("steer_cg10_door", ROOT / "__init__.py")

ok = 0


def check(cond, msg):
    global ok
    assert cond, msg
    ok += 1
    print("PASS", msg)


SAFE_KEYS = {"id", "stage", "at", "n", "spawn"}
CANARY = "CANARY-BODY"


def mkrun(name, graph, records):
    r = HOME / "workflows" / name
    (r / "nodes").mkdir(parents=True)
    (r / "logs").mkdir()
    (r / "steer").mkdir()
    (r / "graph.json").write_text(json.dumps(graph))
    (r / "run.json").write_text(json.dumps({"name": name, "hermes_bin": "/bin/true"}))
    byid = {n["id"]: n for n in graph["nodes"]}
    for nid, rec in records.items():
        base = nid.split(".")[0]
        (r / "nodes" / f"{nid}.json").write_text(json.dumps(
            {**rec, "efp": wfcommon.efp(byid, byid[base]), "fp_rule_version": wfcommon.FP_RULE_VERSION}))
    return r


def jl(path, rows):
    path.write_text("".join((r if isinstance(r, str) else json.dumps(r)) + "\n" for r in rows))


def ev(ts, event, **kw):
    return {"ts": f"2026-12-10T{ts}+00:00", "event": event, **kw}


GRAPH = {"name": "cg10", "nodes": [
    {"id": "tune", "type": "agent", "goal": "tune"},
    {"id": "fan", "type": "agent", "fanout": {"items": ["a", "b"], "goal": "do {item}"}},
    {"id": "legacy", "type": "agent", "goal": "old run shape"},
    {"id": "pushed", "type": "agent", "goal": "live push only"},
    {"id": "busy", "type": "agent", "goal": "many steers"},
    {"id": "quiet", "type": "agent", "goal": "never steered"}]}
RUNNING = {"status": "running", "started": "2026-12-10T23:00:00+00:00", "attempt": 1}
r = mkrun("cg10-run", GRAPH, {
    "tune": RUNNING, "fan": RUNNING, "fan.0": RUNNING, "fan.1": RUNNING,
    "legacy": {"status": "done", "output": {"ok": True}}, "pushed": RUNNING, "busy": RUNNING,
    "quiet": {"status": "done", "output": {"ok": True}}})

jl(r / "inbox.jsonl",
   [{"node": "tune", "text": CANARY + "-1", "at": "2026-12-10T23:18:00+00:00"},
    {"node": "tune", "text": CANARY + "-2", "at": "2026-12-10T23:18:30+00:00"},
    {"node": "fan", "text": CANARY + "-fan"},
    {"node": "legacy", "text": CANARY + "-legacy"},
    {"node": "tune", "cmd": "kill"}]
   + [{"node": "busy", "text": f"{CANARY}-busy-{k}"} for k in range(9)])
jl(r / "steer" / "tune.a0.jsonl", [])
jl(r / "steer" / "tune.a1.jsonl", [{"i": 0, "text": CANARY + "-1"}, {"i": 1, "text": CANARY + "-2"}])
(r / "steer" / "tune.a1.cursor").write_text("1")
jl(r / "steer" / "fan.0.a0.jsonl", [{"i": 2, "text": CANARY + "-fan"}])
jl(r / "steer" / "fan.1.a0.jsonl", [{"i": 2, "text": CANARY + "-fan"}])
jl(r / "steer" / "legacy.a0.jsonl", [{"i": 3, "text": CANARY + "-legacy"}])
(r / "steer" / "legacy.a0.cursor").write_text("0")

EVENTS = [
    ev("23:00:00", "run.started"),                                                   # e1
    ev("23:00:01", "steer.baked", node="tune", spawn_no=0, n_lines=0, drained_cues=0,
       mechanism="bake-at-spawn"),                                                   # e2 zero bake
    ev("23:00:02", "node.started", node="tune"),                                     # e3
    ev("23:18:00", "steer.queued", node="tune", chars=14),                           # e4
    "{not json — a torn line still owns its line number",                            # e5
    ev("23:18:30", "steer.queued", node="tune", chars=14, push_reason="no_live_child"),  # e6
    ev("23:19:00", "steer.baked", node="tune", spawn_no=1, n_lines=2, drained_cues=0,
       mechanism="bake-at-spawn"),                                                   # e7
    ev("23:19:10", "steer.queued", node="fan", chars=16),                            # e8
    ev("23:19:20", "steer.baked", node="fan", spawn_no=0, n_lines=1, drained_cues=0,
       mechanism="bake-at-spawn"),                                                   # e9  item 0's bake
    ev("23:19:21", "steer.baked", node="fan", spawn_no=0, n_lines=1, drained_cues=0,
       mechanism="bake-at-spawn"),                                                   # e10 item 1's bake
    ev("23:20:00", "steer.consumed", node="tune", spawn="1", pulled=1),              # e11
    ev("23:21:00", "steer.delivered", node="tune", chars=9, session_id="SECRET-SESSION",
       ack="queued"),                                                                # e12
    ev("23:21:30", "node.failed", node="quiet", error="quoted \"steer.queued\" text"),  # e13
    ev("23:22:00", "steer.delivered", node="pushed", chars=5, session_id="SECRET-SESSION",
       ack="queued"),                                                                # e14
] + [ev(f"23:3{k}:00", "steer.queued", node="busy", chars=20) for k in range(9)] + [  # e15..e23
    ev("23:40:00", "steer.queued", node=["tune"], chars=1),                          # e24 junk: unhashable node
    ev("23:41:00", {"steer.queued": 1}, node="tune"),                                # e25 junk: unhashable event
    ev("23:42:00", "steer.baked", node="tune", spawn_no=True, n_lines=2),            # e26 junk: bool spawn
]
jl(r / "events.jsonl", EVENTS)

view = api._view(r, full=True)
nodes = view["nodes"]
blob = json.dumps({nid: nodes[nid].get("steer") for nid in nodes})
blob += json.dumps({nid: {i: x.get("steer") for i, x in (nodes[nid].get("item_records") or {}).items()}
                    for nid in nodes})

# ---- R1/R3 the steered node: exact counts + newest-first recorded receipts ----
st = nodes["tune"]["steer"]
check({k: st[k] for k in ("queued", "baked", "consumed")} == {"queued": 2, "baked": 2, "consumed": 1},
      "R3 the exact counts ride unchanged beside the receipts")
check([x["id"] for x in st["receipts"]] == ["e12", "e11", "e7", "e6", "e4"],
      f"R1 receipts are the node's steer rows, newest first by log line: {[x['id'] for x in st['receipts']]}")
check([x["stage"] for x in st["receipts"]] == ["delivered", "consumed", "baked", "queued", "queued"],
      "R1 each receipt names its recorded stage")
check([x["at"] for x in st["receipts"]] == [
    "2026-12-10T23:21:00+00:00", "2026-12-10T23:20:00+00:00", "2026-12-10T23:19:00+00:00",
    "2026-12-10T23:18:30+00:00", "2026-12-10T23:18:00+00:00"],
      "R1 each receipt's time is the event's own recorded ts, verbatim")
check([x.get("n") for x in st["receipts"]] == [1, 1, 2, 1, 1],
      "R1 each receipt carries its exact line count (queued/delivered 1, baked n_lines, consumed pulled)")
check([x.get("spawn") for x in st["receipts"]] == [None, 1, 1, None, None],
      "R1 bake/consume receipts name the spawn they belong to; queue/push receipts carry none")
check(st["receipts_total"] == 5, "R4 receipts_total counts every attributable receipt")

# ---- R2 nothing but identity/time/stage fields, anywhere in the steer fact ----
every = [x for nid in nodes for x in ((nodes[nid].get("steer") or {}).get("receipts") or [])]
check(every and all(set(x) <= SAFE_KEYS for x in every),
      f"R2 every projected receipt carries only {sorted(SAFE_KEYS)}")
check(CANARY not in blob and "SECRET" not in blob,
      "R2 no steering body or session identity rides the steer fact")
check(not any(k in blob for k in ('"chars"', '"session_id"', '"ack"', '"push_reason"', '"text"')),
      "R2 no length/session/ack/push field rides the steer fact")

# ---- R5 a zero-line bake is not a steer receipt ----
check("e2" not in [x["id"] for x in st["receipts"]], "R5 the zero-line spawn bake (e2) is not a receipt")

# ---- R6 fan-out: item rows are never attributed to the parent or an item ----
fs = nodes["fan"]["steer"]
check([x["id"] for x in fs["receipts"]] == ["e8"] and fs["receipts_total"] == 1,
      "R6 the fan parent keeps its own queue receipt; its items' bakes (e9/e10) are not its receipts")
check({k: fs[k] for k in ("queued", "baked", "consumed")} == {"queued": 1, "baked": 0, "consumed": 0},
      "R6 the fan parent's counts are unchanged")
items = nodes["fan"].get("item_records") or {}
check(len(items) == 2 and all(x["steer"] == {"queued": 0, "baked": 1, "consumed": 0} for x in items.values()),
      "R6 fan items stay counts-only (the log names the parent, never the item)")

# ---- R7 legacy shapes stay counts-only, byte-identical ----
check(nodes["legacy"]["steer"] == {"queued": 1, "baked": 1, "consumed": 0},
      "R7 a node with steer files but no steer events reads counts only, no receipts key")
check(wfcommon._steer_state(r, "tune") == {"queued": 2, "baked": 2, "consumed": 1},
      "R7 the standalone counts read stays byte-identical")
check(nodes["quiet"].get("steer") is None, "R7 a node never steered still carries no steer fact")

# ---- R4 bounded projection ----
bs = nodes["busy"]["steer"]
check(len(bs["receipts"]) == wfcommon.STEER_RECEIPTS_MAX == 6,
      f"R4 the projection is bounded at STEER_RECEIPTS_MAX ({len(bs['receipts'])})")
check([x["id"] for x in bs["receipts"]] == [f"e{n}" for n in range(23, 17, -1)],
      "R4 the bounded projection keeps the NEWEST rows")
check(bs["receipts_total"] == 9 and bs["queued"] == 9,
      "R4 the total and the exact queue count still count every row")

# ---- R8 a delivered-only node shows its receipt with honest zero counts ----
ps = nodes["pushed"]["steer"]
check(ps == {"queued": 0, "baked": 0, "consumed": 0, "receipts_total": 1,
             "receipts": [{"id": "e14", "stage": "delivered", "at": "2026-12-10T23:22:00+00:00", "n": 1}]},
      f"R8 a live-push-only node shows its delivered receipt beside recorded zeros: {json.dumps(ps)}")

# ---- R9 the door's status payload stays counts-only ----
sv = door.act_status({"run_id": r.name})
check(sv["nodes"]["tune"].get("steer") == {"queued": 2, "baked": 2, "consumed": 1},
      "R9 status keeps the counts-only steer payload")
check("pushed" not in sv["nodes"] or sv["nodes"]["pushed"].get("steer") is None,
      "R9 status grows no steer fact for a delivered-only node")

# ---- R7b a run with no events.jsonl at all reads counts only ----
r2 = mkrun("cg10-noevents", {"name": "cg10b", "nodes": [{"id": "w", "type": "agent", "goal": "w"}]},
           {"w": RUNNING})
jl(r2 / "inbox.jsonl", [{"node": "w", "text": CANARY}])
check(api._view(r2, full=True)["nodes"]["w"]["steer"] == {"queued": 1, "baked": 0, "consumed": 0},
      "R7 no events.jsonl: counts only, nothing invented")

# ---- R8b live push only, in a run that never queued (no inbox.jsonl) ----
r3 = mkrun("cg10-liveonly", {"name": "cg10c", "nodes": [{"id": "w", "type": "agent", "goal": "w"}]},
           {"w": RUNNING})
jl(r3 / "events.jsonl", [ev("23:00:00", "run.started"),
                         ev("23:05:00", "steer.delivered", node="w", chars=40, session_id="SECRET", ack="queued")])
lv = api._view(r3, full=True)["nodes"]["w"].get("steer")
check(lv == {"receipts": [{"id": "e2", "stage": "delivered", "at": "2026-12-10T23:05:00+00:00", "n": 1}],
             "receipts_total": 1},
      f"R8 no inbox at all: the live-push receipt still shows, the counts stay absent (unknown), never zeros: {json.dumps(lv)}")
check(door.act_status({"run_id": r3.name})["nodes"]["w"].get("steer") is None,
      "R9 status keeps the absent-inbox law (no steer fact)")

# ---- R8c queue-to-consume provenance survives reversed event/bake order ----
line_id = "a" * 32
actual_rev = "2:" + "a" * 16
queue_rev = "3:" + "b" * 16
next_rev = "4:" + "c" * 16
reverse_graph = {"name": "cg10-reversed", "nodes": [
    {"id": "tune", "type": "agent", "goal": "tune"}]}
r4 = mkrun("cg10-reversed", reverse_graph, {"tune": RUNNING})
jl(r4 / "steer" / "tune.a0.jsonl",
   [{"i": 0, "text": "actual first bake", "steer_line_id": line_id}])
jl(r4 / "steer" / "tune.a1.jsonl",
   [{"i": 0, "text": "later rebake", "steer_line_id": line_id}])
jl(r4 / "events.jsonl", [
    ev("23:00:01", "steer.baked", node="tune", spawn_no=0, n_lines=1,
       graph_revision=actual_rev),
    ev("23:00:02", "steer.queued", node="tune", chars=14,
       steer_line_id=line_id, graph_revision=queue_rev),
    ev("23:00:03", "steer.consumed", node="tune", spawn="0", pulled=1,
       steer_line_ids=[line_id], graph_revision=actual_rev),
    ev("23:00:04", "steer.baked", node="tune", spawn_no=1, n_lines=1,
       graph_revision=next_rev),
])
reverse_steer = api._view(r4, full=True)["nodes"]["tune"]["steer"]
reverse_history = {item["id"]: item for item in reverse_steer.get("attempt_history", [])}
check(reverse_history.get("e2", {}).get("attempt") == 1
      and reverse_history["e2"].get("graph_revision") == actual_rev,
      "HOLD49 #3 a queue logged after bake a0 binds to its actual consumed a0 line and revision, not next bake a1")
check(reverse_history.get("e2", {}).get("graph_revision") != queue_rev
      and reverse_history.get("e4", {}).get("attempt") == 2,
      "HOLD49 #3 queue-time revision stays distinct while the following bake remains attempt 2")

# The door writes one opaque line identity into both the inbox row and queue event.
queue_run = mkrun("cg10-queue-id", reverse_graph, {"tune": RUNNING})
queue_revision = wfcommon.graph_revision(queue_run)
queued_result = door.act_steer({"run_id": queue_run.name, "node": "tune",
                                "text": CANARY + "-queued", "graph_revision": queue_revision})
queue_msg = json.loads((queue_run / "inbox.jsonl").read_text(encoding="utf-8").splitlines()[0])
queue_event = json.loads((queue_run / "events.jsonl").read_text(encoding="utf-8").splitlines()[-1])
check(queued_result.get("ok") is True
      and queue_msg.get("steer_line_id") == queue_event.get("steer_line_id")
      and len(queue_msg["steer_line_id"]) == 32,
      "HOLD49 #3 queue action writes one opaque provenance id to the inbox and its event")

# Duplicate queue events for one source token are ambiguous and stay unknown.
r5 = mkrun("cg10-ambiguous", reverse_graph, {"tune": RUNNING})
jl(r5 / "steer" / "tune.a0.jsonl",
   [{"i": 0, "text": "ambiguous", "steer_line_id": line_id}])
jl(r5 / "events.jsonl", [
    ev("23:00:01", "steer.queued", node="tune", chars=1, steer_line_id=line_id),
    ev("23:00:02", "steer.queued", node="tune", chars=1, steer_line_id=line_id),
    ev("23:00:03", "steer.baked", node="tune", spawn_no=0, n_lines=1,
       graph_revision=actual_rev),
    ev("23:00:04", "steer.consumed", node="tune", spawn="0", pulled=1,
       steer_line_ids=[line_id], graph_revision=actual_rev),
])
ambiguous = wfcommon.steer_receipt_index(r5, ["tune"])["tune"]
check(not any(item.get("stage") == "queued" for item in ambiguous.get("attempt_history", [])),
      "HOLD49 #3 duplicate queue identities remain unattributed instead of guessing")

# ---- R8d the child pull event records exact line ids and the pinned spawn revision ----
pull_run = mkrun("cg10-pull", reverse_graph, {"tune": RUNNING})
pull_line_id = "d" * 32
bake = pull_run / "steer" / "tune.a0.jsonl"
cur = pull_run / "steer" / "tune.a0.cursor"
jl(bake, [{"i": 0, "text": CANARY + "-pull", "steer_line_id": pull_line_id}])
cur.write_text("0")
legacy_cursor = pull_run / "steer" / "tune.a0.cursor.legacy"
legacy_cursor.write_text("0")
legacy_return = door._steer_lines(str(bake), str(legacy_cursor), 1)
check(len(legacy_return) == 2 and legacy_return[0] == [CANARY + "-pull"]
      and legacy_return[1] == 1,
      "HOLD49 #3 legacy _steer_lines callers retain the two-value return")
old_env = {key: os.environ.get(key) for key in (
    "HERMES_WF_STEER_FILE", "HERMES_WF_STEER_CURSOR", "HERMES_WF_STEER_HWM",
    "HERMES_WF_STEER_NODE", "HERMES_WF_STEER_SPAWN", "HERMES_WF_RUN_DIR",
    "HERMES_WF_STEER_GRAPH_REVISION")}
os.environ.update({
    "HERMES_WF_STEER_FILE": str(bake), "HERMES_WF_STEER_CURSOR": str(cur),
    "HERMES_WF_STEER_HWM": "1", "HERMES_WF_STEER_NODE": "tune",
    "HERMES_WF_STEER_SPAWN": "0", "HERMES_WF_RUN_DIR": str(pull_run),
    "HERMES_WF_STEER_GRAPH_REVISION": actual_rev,
})
try:
    pulled = door.act_inbox({})
finally:
    for key, value in old_env.items():
        if value is None:
            os.environ.pop(key, None)
        else:
            os.environ[key] = value
pull_events = [json.loads(line) for line in (pull_run / "events.jsonl").read_text().splitlines()]
pull_event = pull_events[-1]
check(pulled["steering"] == [CANARY + "-pull"] and cur.read_text() == "1",
      "HOLD49 #3 pull still returns legacy steering and advances the cursor")
check(pull_event.get("event") == "steer.consumed"
      and pull_event.get("steer_line_ids") == [pull_line_id]
      and pull_event.get("graph_revision") == actual_rev,
      "HOLD49 #3 consumed receipt carries the actual bounded source id and runner revision")

# ---- R10 one events read per response, independent of the steered-node count ----
def events_opens(run):
    seen = []
    real_open = builtins.open

    def spy(file, *a, **kw):
        if str(file).endswith("events.jsonl"):
            seen.append(str(file))
        return real_open(file, *a, **kw)
    builtins.open = spy
    try:
        api._view(run, full=True)
    finally:
        builtins.open = real_open
    return len(seen)


def all_steered(name, k):
    # k nodes, EVERY one steered: a per-node events read would scale with k.
    g = {"name": name, "nodes": [{"id": f"n{j}", "type": "agent", "goal": "g"} for j in range(k)]}
    rr = mkrun(name, g, {f"n{j}": RUNNING for j in range(k)})
    jl(rr / "inbox.jsonl", [{"node": f"n{j}", "text": CANARY} for j in range(k)])
    jl(rr / "events.jsonl", [ev("23:00:00", "run.started")]
       + [ev("23:01:00", "steer.queued", node=f"n{j}", chars=3) for j in range(k)])
    return rr


one, six = events_opens(all_steered("cg10-one", 1)), events_opens(all_steered("cg10-six", 6))
check(one == six, f"R10 events.jsonl opens per view do not grow with steered nodes ({one} vs {six})")

print(f"OK {ok} checks")
