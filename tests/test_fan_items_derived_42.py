#!/usr/bin/env python3
"""est-sy342.42 (fan double-ship): a fan-out node's committed record stores each
done item's output EXACTLY ONCE — in its certified `all_results` row. The old
second copy (`output.items`, verbatim) is retired; the `<fan>.items` read path
(both `inputs` refs and `fanout.items_from`) answers from the derived view
inside resolve_ref, the ONE reference law.

Red at 4dbbb916 (the aggregate shipped both copies); green at the fix.
Engine-driven with the fake hermes child; no LLM.

Run: env -u WF_RUNS_ROOT -u HERMES_HOME python3 tests/test_fan_items_derived_42.py
"""
import importlib.util
import json, os, shutil, subprocess, sys, tempfile
from pathlib import Path

BUILD = Path(os.environ.get("WF_TEST_BUILD") or Path(__file__).parent)
sys.path.insert(0, str(BUILD.parent))
import wfcommon

# est-sy342.123 F4: every artifact this test WRITES lives in its own temp
# scratch, never inside the tree (the run dirs, the fake logs and the
# HERMES_HOME all sat under tests/ on the tree-writing shape).
HOME = Path(tempfile.mkdtemp(prefix="wf-fan42-"))
os.environ["HERMES_HOME"] = str(HOME)
os.environ["WF_RUNS_ROOT"] = str(HOME / "workflows")   # est-2ek.1.762 pin
RUNS = HOME / "workflows"
PLOG = HOME / "fake42-prompts.log"
env = dict(os.environ, HERMES_HOME=str(HOME), WF_RUNS_ROOT=str(RUNS),
           FAKE_LOG=str(HOME / "fake42.log"), FAKE_PROMPT_LOG=str(PLOG))
FAKE = str(BUILD / "fake")

fails = 0
def check(label, cond, detail=""):
    global fails
    print(("PASS " if cond else "FAIL ") + label + (f"  [{detail}]" if detail and not cond else ""))
    fails += 0 if cond else 1

def mk(run_id, nodes):
    r = RUNS / run_id
    if r.exists(): shutil.rmtree(r)
    (r / "nodes").mkdir(parents=True)
    (r / "gates").mkdir()
    (r / "graph.json").write_text(json.dumps({"name": run_id, "nodes": nodes}))
    (r / "run.json").write_text(json.dumps(
        {"hermes_bin": FAKE, "concurrency": 4, "node_timeout": 30}))
    return r

def wf(run_id):
    p = subprocess.run([sys.executable, str(BUILD.parent / "wf.py"), "run", run_id],
                       env=env, capture_output=True, text=True, timeout=120)
    return p.stdout.strip()

def rec(r, nid):
    return json.loads((r / "nodes" / f"{nid}.json").read_text())

for f in (PLOG, Path(env["FAKE_LOG"])):
    f.write_text("")

GOALS = [f"ACT-DEDUP-0{i} task" for i in range(4)]
nodes = [
    # every item carries its own goal (node goal omitted -> item goals are the prompt first lines)
    {"id": "fan", "type": "agent",
     "fanout": {"items": [{"goal": g} for g in GOALS], "quorum_mode": "all"}},
    # read path B: a dynamic roster DERIVED from the fan's `items` view; the
    # node goal prefixes the chained children with a unique exact line
    {"id": "chain", "type": "agent", "after": ["fan"],
     "fanout": {"items_from": "fan.items", "quorum_mode": "all"},
     "goal": "CHAINED"},
    # read path A: an explicit dotted input ref into the fan's `items` view
    {"id": "reader", "type": "agent", "after": ["chain"],
     "inputs": ["fan.items"], "goal": "report on"},
]
r = mk("fid42-wave", nodes)
out = wf("fid42-wave")
check("run done", out.startswith("WORKFLOW_DONE"), out[:160])

rec_f = rec(r, "fan")
o = rec_f.get("output") or {}
rows = o.get("all_results") or []
check("aggregate commits done over 4 rows",
      rec_f.get("status") == "done" and len(rows) == 4, str(rec_f)[:200])

# ---- the law: ONE stored copy ----
check("aggregate output has NO stored `items` key",
      "items" not in o, sorted(o.keys()))
def blob(v):
    return len(json.dumps(v, ensure_ascii=False).encode())
row_output_bytes = sum(blob(x.get("output")) for x in rows
                       if isinstance(x, dict) and x.get("status") in ("done", "partial"))
check("every done row carries its output (the ONE copy)",
      row_output_bytes > 0 and all(isinstance(x.get("output"), dict) for x in rows), row_output_bytes)
stored_twice = ("items" in o and blob(o.get("items")) >= row_output_bytes - 16)
check("no second verbatim copy inside the record",
      not stored_twice, f"items={blob(o.get('items')) if 'items' in o else 0} rows={row_output_bytes}")

# ---- read path A/B: the derived view ----
view = wfcommon.fan_items_view(o)
check("fan_items_view derives the harvest in dispatch order",
      isinstance(view, list) and len(view) == 4
      and [v.get("goal") for v in view] == GOALS, str(view)[:200])
FANDEF = {"fan": {"id": "fan", "type": "agent", "fanout": {"items": []}},
          "solo": {"id": "solo", "type": "agent"}}
NO_CHANNEL = object()
def _rr(outputs, ref, byid=None):
    """resolve_ref through the PROVENANCE CHANNEL. A reader with no such channel
    (the held head) is the absence this lane exists to close, so it reports
    NO_CHANNEL and the check FAILs instead of crashing the file before the
    behavioural guards below can print."""
    try:
        return wfcommon.resolve_ref(outputs, ref, byid=byid)
    except TypeError:
        return NO_CHANNEL
def _wt(expr, outputs, byid=None):
    try:
        return wfcommon.when_true({"when": expr}, outputs, byid=byid)
    except TypeError:
        return NO_CHANNEL
check("resolve_ref answers `<fan>.items` from the derived view (graph-declared fan head)",
      _rr({"fan": o}, "fan.items", FANDEF) == view, str(view)[:120])
check("resolve_ref indexes into it (`fan.items.0.goal`)",
      _rr({"fan": o}, "fan.items.0.goal", FANDEF) == GOALS[0],
      str(_rr({"fan": o}, "fan.items.0.goal", FANDEF))[:80])
check("the derived view is keyed to FAN PROVENANCE, never to payload shape: the same "
      "`all_results` bytes under a node the graph does not declare as a fan stay absent",
      _rr({"solo": o}, "solo.items", FANDEF) is None
      and _rr({"solo": o}, "solo.items") is None, str(_rr({"solo": o}, "solo.items", FANDEF))[:120])
check("the derivation is a FIRST-SEGMENT rule: a nested payload `items` is user bytes",
      _rr({"solo": {"result": {"items": [1]}}}, "solo.result.items", FANDEF) == [1]
      and _rr({"fan": {"result": {}}}, "fan.result.items", FANDEF) is None, "")
check("node_declares_fanout answers from the node definition alone",
      getattr(wfcommon, "node_declares_fanout", lambda _b, _n: None)(FANDEF, "fan") is True
      and getattr(wfcommon, "node_declares_fanout", lambda _b, _n: None)(FANDEF, "solo") is False
      and getattr(wfcommon, "node_declares_fanout", lambda _b, _n: None)(None, "fan") is False, "")
check("the `when` reader rides the same lookup: a fan's derived view answers, a solo "
      "payload with `all_results` bytes does not, and an out-of-range index stays absent",
      _wt("out.fan.items.0.result == 'ok'", {"fan": o}, FANDEF) is True
      and _wt("out.fan.items.9.result == 'ok'", {"fan": o}, FANDEF) is False
      and _wt("out.solo.items.0.result == 'ok'", {"solo": o}, FANDEF) is False, "")

prompts = PLOG.read_text()
# one FAKE_LOG line per spawn (the prompt's first line): an exact 'chained ok'
# line is one dispatched child; blob echoes cannot fake it.
spawn_lines = Path(env["FAKE_LOG"]).read_text().splitlines()
chained = sum(1 for l in spawn_lines if l == "CHAINED")
check("items_from: fan.items DERIVED ROSTER dispatched 4 children",
      chained == 4, f"exact 'CHAINED' spawn lines={chained} of {len(spawn_lines)}")
_blocks = prompts.split("=====PROMPT=====")
# The reader (last spawned) auto-injects only its DIRECT parent (chain), whose
# rows carry 'chained ok'; the DEDUP goal blobs can reach its prompt solely
# through the explicit `inputs: ["fan.items"]` ref resolving via the view.
check("explicit inputs ['fan.items'] shipped the derived list",
      all(f'"goal": "{g}"' in _blocks[-1] for g in GOALS),
      "derived JSON block missing from reader prompt")

# ---- detail=full still ships rows, no stored items ----
_spec = importlib.util.spec_from_file_location("door42", BUILD.parent / "__init__.py")
door = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(door)
full = door.act_status({"run_id": "fid42-wave", "detail": "full"})
blob_f = json.dumps(full, ensure_ascii=False, default=str)
check("status detail=full ships all_results rows", '"all_results"' in blob_f, blob_f[:120])
fan_view = ((full.get("nodes") or {}).get("fan") or {}).get("output")
check("detail=full carries the ONE copy (no stored items on the wire)",
      isinstance(fan_view, dict) and "items" not in fan_view,
      sorted((fan_view or {}).keys()) if isinstance(fan_view, dict) else str(fan_view)[:80])

# ---- legacy: a stored key still wins (history is never rewritten) ----
legacy = {"items": [{"legacy": True}],
          "all_results": [{"status": "done", "output": {"fresh": True}}]}
check("legacy record answers from its STORED bytes byte-identically",
      wfcommon.fan_items_view(legacy) == [{"legacy": True}]
      and wfcommon.resolve_ref({"fan": legacy}, "fan.items") == [{"legacy": True}], "")
check("non-fan dicts with an `items` key are untouched by the law",
      wfcommon.fan_items_view({"items": [1]}) == [1]
      and wfcommon.fan_items_view({"result": "x"}) is None, "")

# ---- est-sy342.42 hold 1 (review 7500425847): `when` over the DERIVED view ----
# The review's guard as behaviour: `when: "out.fan.items.3.key == 'ROW-3'"`
# launches its child EXACTLY once. At the held head `_when_atom` walked raw
# stored keys, a fan record ships no second copy there, and the branch was
# silently SKIPPED — behaviour removed by the shrink, not preserved by it.
WHEN_NODES = [
    # each item's goal carries the fake's CLOSE-CLAIM marker, so the item's
    # committed output is exactly {"key": "ROW-<index>"} — the review's shape.
    {"id": "fan", "type": "agent",
     "fanout": {"items": [{"goal": f'CLOSE-CLAIM {{"key": "ROW-{i}"}}'} for i in range(4)],
                "quorum_mode": "all"}},
    {"id": "branch3", "type": "agent", "after": ["fan"], "order_only": ["fan"],
     "when": "out.fan.items.3.key == 'ROW-3'", "goal": "WHEN-FIRE-3"},
    # the same law at its boundary: an out-of-range index invents no value and
    # no launch.
    # est-orcj9.18.1: the SKIP itself is the behaviour under test here (an
    # invented ROW-9 must spawn nothing and stay skipped), so the arm opts out
    # explicitly — no other validation in this run covers it.
    {"id": "branch9", "type": "agent", "after": ["fan"], "order_only": ["fan"],
     "when": "out.fan.items.9.key == 'ROW-9'", "goal": "WHEN-FIRE-9",
     "skip_ok": True},
    {"id": "sink", "type": "echo", "output": {"s": 1}, "after": ["branch3", "branch9"]},
]
r4 = mk("fid42-when", WHEN_NODES)
out4 = wf("fid42-when")
check("when-guarded wave closed done", out4.startswith("WORKFLOW_DONE"), out4[:160])
_sp = Path(env["FAKE_LOG"]).read_text().splitlines()
check("hold 1: a `when` over the derived items view launches its child EXACTLY once",
      _sp.count("WHEN-FIRE-3") == 1 and rec(r4, "branch3").get("status") == "done",
      f"spawns={_sp.count('WHEN-FIRE-3')} rec={json.dumps(rec(r4, 'branch3'))[:160]}")
check("hold 1 boundary: an out-of-range derived index stays absent (skipped, zero spawns)",
      _sp.count("WHEN-FIRE-9") == 0 and rec(r4, "branch9").get("status") == "skipped",
      f"spawns={_sp.count('WHEN-FIRE-9')} rec={json.dumps(rec(r4, 'branch9'))[:160]}")

# ---- est-orcj9.18.1: the declaration is load-bearing, not decoration ----
# The same wave with branch9's `skip_ok` stripped: the when-pruned arm under a
# green sink owes a justification, and without one the run closes FAILED typed
# `skip_unvalidated`, the error face naming the pruned head and its consumer
# (stdout face and the run.blocked event both checked — one truth, two views).
UNDECLARED_NODES = [({k: v for k, v in n.items() if k != "skip_ok"}
                     if n.get("id") == "branch9" else n) for n in WHEN_NODES]
r6 = mk("fid42-when-undeclared", UNDECLARED_NODES)
out6 = wf("fid42-when-undeclared")
_ev6 = [json.loads(l) for l in (r6 / "events.jsonl").read_text().splitlines() if l]
_blk6 = [e for e in _ev6 if e.get("event") == "run.blocked"]
check("est-orcj9.18.1: the undeclared shape closes FAILED typed — face names the pruned head and its green consumer",
      out6.startswith("WORKFLOW_FAILED")
      and "skip unvalidated: branch9 -> sink" in out6
      and "no alternate_validation, no skip_ok" in out6
      and any(e.get("error_class") == "skip_unvalidated"
              and [g["pruned"] for g in e.get("skip_ledger", [])] == ["branch9"]
              and e["skip_ledger"][0]["consumers"] == ["sink"]
              and e["skip_ledger"][0]["ok"] is False for e in _blk6),
      f"stdout={out6[:160]} blocked={json.dumps(_blk6)[:200]}")

# ---- est-sy342.42 hold 2 (review 7500425847): no invented input on a NON-fan ----
# A SOLO report whose whole answer happens to be an object carrying
# `all_results` is NOT a fan aggregate. At the held head `_ref_walk` decided
# fan-ness by that SHAPE, so `report.items.0.key` resolved to `phantom` and the
# dependent launched on an input that was never an input; origin/main fails it
# typed `inputs` before launch — that is the behaviour being restored.
PHANTOM_NODES = [
    {"id": "report", "type": "echo",
     "output": {"all_results": [{"status": "done", "output": {"key": "phantom"}}]}},
    {"id": "dep-input", "type": "agent", "after": ["report"],
     "inputs": ["report.items.0.key"], "goal": "PHANTOM-DEPENDENT"},
    # BOTH readers: the `when` reader must refuse the same invented path.
    {"id": "dep-when", "type": "agent", "after": ["report"],
     "when": "out.report.items.0.key == 'phantom'", "goal": "PHANTOM-WHEN"},
]
r5 = mk("fid42-phantom", PHANTOM_NODES)
out5 = wf("fid42-phantom")
_sp5 = Path(env["FAKE_LOG"]).read_text().splitlines()
check("hold 2: a solo `all_results` payload is not a fan — the dependent fails typed "
      "`inputs` BEFORE launch (zero spawns), exactly as on origin/main",
      _sp5.count("PHANTOM-DEPENDENT") == 0
      and rec(r5, "dep-input").get("status") == "failed"
      and rec(r5, "dep-input").get("error_class") == "inputs",
      f"spawns={_sp5.count('PHANTOM-DEPENDENT')} rec={json.dumps(rec(r5, 'dep-input'))[:200]}")
check("hold 2 in the `when` reader too: the same path stays absent, so the branch is skipped",
      _sp5.count("PHANTOM-WHEN") == 0 and rec(r5, "dep-when").get("status") == "skipped",
      f"spawns={_sp5.count('PHANTOM-WHEN')} rec={json.dumps(rec(r5, 'dep-when'))[:200]}")

# ---- item 4's fact, pinned in code: `output` is not a served meta key ----
check("`output` is NOT in the closed meta record-key set, so `meta.<fan>.output.items` is "
      "not a served compatibility path on any pin (the meta contract stays closed here)",
      "output" not in wfcommon.META_RECORD_KEYS, str(sorted(wfcommon.META_RECORD_KEYS)))
# ---- est-sy342.131 FU-6: the scratch this test makes, this test un-makes ----
# Every artifact the file writes lives under HOME (HERMES_HOME with its
# state.db, WF_RUNS_ROOT's run dirs, both fake logs), so HOME's removal is this
# file's own duty: the origin/main bytes left one `wf-fan42-*` tree per run in
# TMPDIR forever (measured: `wf-fan42-zoyurhsi` left behind by a green run).
# The leg below runs AFTER the removal, so a file that stops cleaning reds.
shutil.rmtree(HOME, ignore_errors=True)
check("FU-6 hygiene: the test's own wf-fan42-* scratch is gone at exit",
      not HOME.exists(), str(HOME))

print(f"\n{'ALL PASS' if not fails else f'{fails} FAILED'}")
sys.exit(1 if fails else 0)
