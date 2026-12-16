"""est-oochu (BUGHUNT-v203(a)3 / L-4): contract pins for `wfcommon.cited_path_warnings`
and its wiring into the door's validate/launch warnings channel.

The hazard: a model-authored brief (node goal/context/question) names an ABSOLUTE
host path that does not exist at consumption time (a receipts/ file, a fixture, a
doc that never existed in git), and the lane pays a turn proving the path is
fiction. The check settles what it can at model time — an absolute host location
that the process can expand and os.path.exists answers False for — and stays
silent on everything whose root this check may not guess: env-rooted
($HERMES_HOME/...), templated ({run.KEY}, <id>, globs), relative, URLs, bare roots.
Warn, never refuse.

Stdlib, serial, auto-discovered by scripts/suite.py. Temp artifacts live under
tempfile.mkdtemp only; nothing writes to the repo.
"""
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import wfcommon as W  # noqa: E402

F = W.cited_path_warnings
fails = 0


def check(label, cond):
    global fails
    print(("PASS " if cond else "FAIL ") + label)
    fails += 0 if cond else 1


def node(nid, goal=None, **kw):
    d = {"id": nid, "type": "agent"}
    if goal is not None:
        d["goal"] = goal
    d.update(kw)
    return d


def rows(graph):
    return F(graph)


tmp = Path(tempfile.mkdtemp(prefix="oochu-paths-"))
present = tmp / "real" / "receipt.md"
present.parent.mkdir(parents=True, exist_ok=True)
present.write_text("ok\n")
missing = tmp / "gone" / "wave-2-comment-folds.md"      # never created

# (1) a goal citing a missing absolute path -> exactly one {node, field, msg} row
r = rows([node("work", f"Read receipts/{missing.name} at {missing} then report.")])
check("missing absolute path in goal -> one {node, field:goal, msg} row naming it and 'advisory'",
      len(r) == 1 and sorted(r[0]) == ["field", "msg", "node"]
      and r[0]["node"] == "work" and r[0]["field"] == "goal"
      and str(missing) in r[0]["msg"]
      and "advisory" in r[0]["msg"]
      and "cite artifacts as generated" in r[0]["msg"])

# (2) an existing absolute path -> silent
check("an existing absolute path -> []",
      F([node("work", f"Read {present} and summarise it.")]) == [])

# (3) multiple tokens in one goal -> one row, first-seen dedupe order
r = rows([node("w", f"old {missing} then {missing} and {tmp}/also-gone.txt")])
check("two distinct missing tokens + a repeat -> one row, first-seen order, deduped once",
      len(r) == 1 and r[0]["msg"].count(str(missing)) == 1
      and r[0]["msg"].index(str(missing)) < r[0]["msg"].index(f"{tmp}/also-gone.txt"))

# (4) context and question are scanned; one row per offending field
r = rows([node("w", goal="clean", context=f"use {missing}",
               question=f"read {missing} then answer hold", type="gate")])
check("context on an agent and question on a gate are scanned on their own field names",
      len(r) == 2 and {x["field"] for x in r} == {"context", "question"})

# (5) fan-out goal is scanned under its own field name; a fan-out with a clean goal is silent
fo = node("wave", type="agent", fanout={"items": ["a"], "goal": f"Audit {missing}"})
check("a fan-out's per-item goal -> field 'fanout.goal'",
      [x["field"] for x in F([fo])] == ["fanout.goal"])
check("a fan-out with an existing path in its goal -> []",
      F([node("wave", type="agent", fanout={"items": ["a"], "goal": f"Audit {present}"})]) == [])

# (6) silent classes: runtime/env-rooted, templated, relative, URL, bare roots
silent = [
    "Write to $HERMES_HOME/incident-response-example/analysis.md and $HERMES_WF_RUN_DIR/diff.patch.",
    "Write {run.handoff_dir}/ci_check.txt then read it.",
    f"Write {tmp}/<id>/out.json and {tmp}/*.json.",
    "Quote rules/death-table.md and nodes/workers.json in the answer.",
    "See https://example.com/org/repo/blob/main/README.md and https://example.org/a/b.",
    "Split done/partial, n/a, 2/3 and ~15 lines; a lone / or ~ is prose.",
]
check("env-rooted / templated / glob / relative / URL / prose-slash / lone-root tokens are ALL silent",
      F([node("w", goal=s) for s in silent]) == [])

# (7) $HOME expansion: exists under HOME -> silent; missing under HOME -> warns
old_home = os.environ.get("HOME")
os.environ["HOME"] = str(tmp)
try:
    check("$HOME/<missing> expands against HOME and warns", 
          len(F([node("w", goal=f"read $HOME/{missing.name}")])) == 1)
except Exception as exc:  # pragma: no cover
    check(f"$HOME expansion pin raised: {exc}", False)
finally:
    if old_home is None:
        os.environ.pop("HOME", None)
    else:
        os.environ["HOME"] = old_home

# (8) ~/ expansion against a temp HOME: existing silent, missing warns
os.environ["HOME"] = str(tmp)
try:
    check("~/<missing> expands against HOME and warns",
          len(F([node("w", goal=f"read ~/{missing.name}")])) == 1)
finally:
    if old_home is None:
        os.environ.pop("HOME", None)
    else:
        os.environ["HOME"] = old_home

# (9) trailing sentence punctuation is stripped from the token; #fragment ignored
check("trailing punctuation and #anchor are stripped before the existence probe",
      F([node("w", goal=f"(see {present}.) and {present}#section, ...")]) == [])

# (10) graph object equals nodes list; tolerant inputs never raise
g = {"name": "pins", "nodes": [node("w", goal=f"read {missing}")]}
check("graph object rows == nodes-list rows; a dict without 'nodes' is []",
      json.dumps(F(g)) == json.dumps(F(g["nodes"])) and F({"name": "pins"}) == [])
tol = [None, "graph", 7, {"id": "w", "goal": 5}, {"id": "w"}, ["x"], [["x"]],
       {"nodes": {"a": 1}}, []]
check("tolerance, never raises: None/str/int/non-str goal/absent goal/non-dict/nodes-not-list/[] -> []",
      [F(t) for t in tol] == [[]] * len(tol))

# (11) model-time channel: `wf.py validate --json` carries the row in its warnings envelope
gfile = tmp / "graph.json"
gfile.write_text(json.dumps({"name": "pins", "nodes": [
    node("work", f"Read the receipts under {missing} first."),
    node("clean", f"Read {present}."),
]}))
pr = subprocess.run([sys.executable, str(ROOT / "wf.py"), "validate", "--json", str(gfile)],
                    capture_output=True, text=True, cwd=str(ROOT))
env = json.loads(pr.stdout) if pr.stdout.strip().startswith("{") else {}
rows_v = [w for w in (env.get("warnings") or [])
          if isinstance(w, dict) and "cited path(s)" in str(w.get("msg"))]
check("wf.py validate --json: rc 0, ok true, one cited-path row for the missing path only",
      pr.returncode == 0 and env.get("ok") is True and len(rows_v) == 1
      and rows_v[0]["node"] == "work" and str(missing) in rows_v[0]["msg"])

print(f"{'FAILED' if fails else 'OK'}: {fails} failure(s)")
sys.exit(1 if fails else 0)
