"""est-7o1pw: direct contract pins for `wfcommon.agent_goal_placeholder_warnings` — the non-fan-out goal lint whose ONLY coverage was end-to-end through the door (tests/test_goal_placeholder_door_warn.py: HERMES_HOME fixtures, act_run); zero direct references under tests/ at shipped tip 21c21a16 (git grep census), so the row shape, the first-seen dedupe, the fan-out skip and the never-raises tolerance could regress with no test naming them. Every expectation MEASURED against that tip; the pointer lives here rather than in AGENTS.md because that file rides the 32,000-char subdirectory-hint cap test_docs_hint_cap_73c.py enforces (25,565 chars at tip — the batch convention is that a test-only PR spends no line there); house shape per merged #620/#624/#635/#639/#640/#641. Stdlib, serial, auto-discovered by scripts/suite.py; zero production lines touched."""
import json, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1])); import wfcommon as W
F = W.agent_goal_placeholder_warnings
PRE, SUF = "dangling placeholder(s) ", " in a plain agent goal"   # the ordered token run is delimited exactly
fails = 0
def check(label, cond):
    global fails; print(("PASS " if cond else "FAIL ") + label); fails += 0 if cond else 1
def node(nid, goal, **kw):
    d = {"id": nid, "goal": goal}; d.update(kw); return d
def rows(graph):
    return [[r["node"], r["field"], r["msg"][len(PRE):r["msg"].index(SUF)]] for r in F(graph)]
def advisory(rs):
    return all("advisory" in r["msg"] and "literal ships to the prompt" in r["msg"] for r in rs)
r = F([node("work", "Fix the {thing} bug.", type="agent")])
check("one plain agent goal carrying {thing} -> exactly one {node, field, msg} row naming the token and 'advisory'",
      len(r) == 1 and sorted(r[0]) == ["field", "msg", "node"] and r[0]["node"] == "work"
      and r[0]["field"] == "goal" and rows([node("work", "Fix the {thing} bug.", type="agent")]) == [["work", "goal", "{thing}"]]
      and advisory(r))
check("an untyped node is the implicit-agent default and is scanned just like type 'agent'",
      F([node("work", "Fix {thing}.")]) == r)
check("multiple tokens in ONE goal -> one row, first-seen dedupe order ({lanex} once, then {item.name})",
      rows([node("w", "a {lanex}, {lanex} and {item.name} b", type="agent")]) == [["w", "goal", "{lanex}, {item.name}"]]
      and F([node("w", "a {lanex}, {lanex} and {item.name} b", type="agent")])[0]["msg"].count("{lanex}") == 1)
check("fanout=False is the non-render context: engine handles {item}/{index} resolve to NOTHING too, both flagged in order",
      rows([node("w", "Fix {item} at {index}.", type="agent")]) == [["w", "goal", "{item}, {index}"]])
check("one row per offending node in input order; a brace-free sibling adds nothing",
      rows([node("a", "x {one} y", type="agent"), node("b", "p {two} q", type="agent"), node("c", "clean", type="agent")])
      == [["a", "goal", "{one}"], ["b", "goal", "{two}"]])
check("a goal with no brace token -> []",
      F([node("work", "Fix the login bug.", type="agent")]) == [])
check("prose braces that cannot name a field ({ok, findings}) stay silent",
      F([node("work", "Return one fenced JSON object {ok, findings}.", type="agent")]) == [])
check("the binder surface {run.KEY} stays silent — dotted names are not field tokens",
      F([node("work", "Fix {run.target} now.", type="agent")]) == [])
fo = node("wave", "Audit {bogus} for {item}", type="agent", fanout={"items": ["a"], "goal": "Audit {bogus}"})
check("a node carrying a fanout dict is SKIPPED even when its own goal carries braces — the wave self-diagnoses via the spawn-side item.goal_dangling event",
      F([fo]) == [] and F([node("wave", "Audit {bogus}", type="agent", fanout={"items": ["a"]})]) == [])
check("non-spawning kinds are skipped even with a brace goal: gate, echo, and the unknown type 'join' (kind()'s non-spawning fallback)",
      F([node("g", "Hold {thing}", type="gate"), node("e", "Say {thing}", type="echo"),
         node("j", "Merge {thing}", type="join"), node("u", "Do {thing}", type="bogus")]) == [])
g = {"name": "pins", "nodes": [node("work", "Fix {thing}.", type="agent")]}
check("a graph object returns rows identical to passing its nodes list; a dict without 'nodes' is []",
      json.dumps(F(g)) == json.dumps(F(g["nodes"])) and F({"name": "pins"}) == [])
tol = [None, "graph", 7, {"id": "w", "goal": 5}, {"id": "w"}, ["x"], [["x"]], {"nodes": {"a": 1}}, []]
check("tolerance, never raises: None, a str, an int, a non-str goal, an absent goal, a non-dict element, a bare list element, nodes-not-list and [] all return []",
      [F(t) for t in tol] == [[]] * len(tol))
print(f"{'FAILED' if fails else 'OK'}: {fails} failure(s)")
sys.exit(1 if fails else 0)
