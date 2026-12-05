"""est-orcj9.44: the door WARNS (never refuses) when a literal {placeholder}
survives in a NON-fan-out agent goal.

Victim shape (20261016-113029-ra-pr-light, V16): a plain agent goal carrying
'{item}' rode verbatim into a live prompt. The warn-only scan
_dangling_placeholders existed but had exactly one runtime caller — the
fan-out goal render loop — so only fan-out goals self-diagnosed. This test
pins the door calling the SAME scan at validate and at run (after run.*
binding substitution, item=None context), surfacing rows in the existing
warnings / run_warnings channel: advisory dict rows {node, field, msg},
never a refusal (intentional literal braces stay legal and the warning
names them), and fan-out behavior byte-identical (the spawn-side
item.goal_dangling event stays the fan-out channel).
"""
import importlib
import importlib.util
import json
import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
_tmp = tempfile.TemporaryDirectory(prefix=".tmp-orcj944-", dir=ROOT / "tests")
os.environ["HERMES_HOME"] = str(Path(_tmp.name))
os.environ["WF_RUNS_ROOT"] = str(Path(_tmp.name) / "workflows")
(Path(_tmp.name) / "config.yaml").write_text("model:\n  default: t-default\n")
for k in list(os.environ):
    if k.startswith("HERMES_WF_") or k in ("HERMES_SESSION_ID", "HERMES_UI_SESSION_ID",
                                          "HERMES_SESSION_PLATFORM"):
        del os.environ[k]
door = importlib.import_module("__init__")
import wf_test_isolation as _iso; _iso.install(door)
door._ping_route_once = lambda p, m: {"liveness": "unknown"}
door._spawn_runner = lambda r: None

fails = 0
def check(label, cond, detail=""):
    global fails
    print(("PASS " if cond else "FAIL ") + label + (f"  -- {detail}" if detail and not cond else ""))
    fails += 0 if cond else 1

def placeholder_rows(rows):
    out = []
    for w in rows or []:
        if isinstance(w, dict) and "placeholder" in str(w.get("msg", "")):
            out.append(w)
    return out

def goal_node(text, extra=None):
    n = {"id": "work", "type": "agent", "goal": text}
    n.update(extra or {})
    return n

def graph_of(*nodes):
    return {"name": "orcj944", "nodes": list(nodes)}

def validate(graph):
    return json.loads(door.handle({"action": "validate", "graph": graph}))

# ---------------------------------------------------------------- validate
# (1) plain goal with {item} -> advisory row, ok stays True (warn, not refuse)
res = validate(graph_of(goal_node("Fix the {item} bug in repo X.")))
check("validate: ok:true on a plain goal with {item} (warn never refuses)",
      res.get("ok") is True, res)
rows = placeholder_rows(res.get("warnings"))
check("validate: one placeholder row naming {item} on node work",
      len(rows) == 1 and rows[0].get("node") == "work" and rows[0].get("field") == "goal"
      and "{item}" in rows[0].get("msg", ""), res.get("warnings"))

# (2) one row per node, each token named exactly once, first-seen order
res = validate(graph_of(goal_node("Compare {lanex}, {lanex} and {item.name} here.")))
rows = placeholder_rows(res.get("warnings"))
check("validate: one row naming {lanex} then {item.name}, each once",
      len(rows) == 1 and rows[0]["msg"].index("{lanex}") < rows[0]["msg"].index("{item.name}")
      and rows[0]["msg"].count("{lanex}") == 1, res.get("warnings"))

# (3) prose braces never noise-warn
res = validate(graph_of(goal_node("Return one fenced JSON object {ok, findings} when done.")))
check("validate: prose braces {ok, findings} stay silent (no warnings key)",
      res.get("ok") is True and "warnings" not in res, res)

# (4) {run.KEY} refs are the binder's surface, never this lint's
res = validate(graph_of(goal_node("Fix {run.target} now.")))
check("validate: unbound {run.target} stays silent (binder surface)",
      res.get("ok") is True and not placeholder_rows(res.get("warnings")), res)

# (5) fan-out goals are NOT double-served: the door stays silent, the spawn-side
# item.goal_dangling event remains the fan-out channel (behavior unchanged)
_fo = {"id": "wave", "type": "agent",
       "fanout": {"items": ["a", "b"], "goal": "Audit {bogus} for {item}"}}
res = validate(graph_of(_fo))
check("validate: fan-out node gets NO door placeholder row",
      res.get("ok") is True and not placeholder_rows(res.get("warnings")), res)

# ---------------------------------------------------------------- run
# (6) real launch proceeds and carries the row on run_warnings
out = door.act_run({"graph": graph_of(goal_node("Fix the {item} bug in repo X."))})
check("run: launch proceeds (run_id, no error) despite the dangling {item}",
      "run_id" in out and "error" not in out, out)
rows = placeholder_rows(out.get("run_warnings"))
check("run: run_warnings carries the node-scoped placeholder row",
      len(rows) == 1 and rows[0].get("node") == "work" and "{item}" in rows[0]["msg"], out)
rid = out.get("run_id")
if rid:
    committed = json.loads((Path(os.environ["WF_RUNS_ROOT"]) / rid / "graph.json").read_text())
    goal = [n for n in committed["nodes"] if n["id"] == "work"][0]["goal"]
    check("run: the literal braces stay legal — committed goal bytes unchanged",
          goal == "Fix the {item} bug in repo X.", goal)

# (7) dry_run takes the same advisory
out = door.act_run({"graph": graph_of(goal_node("Fix the {item} bug.")), "dry_run": True})
check("run dry_run: ok:true with the placeholder row on run_warnings",
      out.get("ok") is True and len(placeholder_rows(out.get("run_warnings"))) == 1, out)

# (8) a bound run-context token is silent at launch
out = door.act_run({"graph": graph_of(goal_node("Fix {run.target} now.")),
                    "run_context": {"target": "alpha"}})
check("run: bound {run.target} launches silently (no placeholder row)",
      "run_id" in out and not placeholder_rows(out.get("run_warnings")), out)

# (9) fan-out launch: door adds no row (item.goal_dangling stays the only channel)
out = door.act_run({"graph": graph_of(_fo)})
check("run: fan-out launch carries NO door placeholder row",
      "run_id" in out and not placeholder_rows(out.get("run_warnings")), out)

# (10) a brace-free plain goal keeps the launch byte-clean of this channel
out = door.act_run({"graph": graph_of(goal_node("Fix the login bug."))})
check("run: brace-free goal gets no placeholder row",
      "run_id" in out and not placeholder_rows(out.get("run_warnings")), out)

# ---------------------------------------------------------------- unit law
# the moved scan keeps its fan-out answers byte-identical and grows the
# non-render-context law: with no fmt_goal pass, the engine handles
# {item}/{index} resolve to nothing too.
try:
    _dp = door._common._dangling_placeholders
except AttributeError:
    _dp = None
check("unit: _dangling_placeholders lives in wfcommon (shared door+runner scan)", _dp is not None)
if _dp is not None:
    item = {"lane": "x", "cards": "y"}
    check("unit: fan-out context answers byte-identical (default kwarg)",
          _dp("go {lane} {cards} {index} {item}", item) == []
          and _dp("plain goal, no braces", item) == []
          and _dp("go {item.lane} and {item.cards}", item) == []
          and _dp("go {item.lane} and {item.nope}", item) == ["{item.nope}"]
          and _dp("{item.index}", item) == ["{item.index}"]
          and _dp("Return {ok, findings} then {a: 1}", item) == []
          and _dp("{item.nope} {item.nope}", item) == ["{item.nope}"])
    check("unit: non-render context flags the engine handles too",
          _dp("Fix {item} at {index} with {lanex}", None, fanout=False)
          == ["{item}", "{index}", "{lanex}"])
    check("unit: non-render context still skips prose and {run.*}",
          _dp("Return {ok, findings} for {run.target}", None, fanout=False) == [])
    spec = importlib.util.spec_from_file_location("orcj944_wf", ROOT / "wf.py")
    wf = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(wf)
    check("unit: wf re-exports the moved scan — same answers through the runner's private instance",
          wf._dangling_placeholders("go {lane} {index} {item}", item) == []
          and wf._dangling_placeholders("go {item.nope}", item) == ["{item.nope}"]
          and wf._dangling_placeholders("Fix {item} at {index}", None, fanout=False)
              == _dp("Fix {item} at {index}", None, fanout=False))

print("FAILURES" if fails else "ALL PASS")
sys.exit(1 if fails else 0)
