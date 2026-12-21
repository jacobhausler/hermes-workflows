#!/usr/bin/env python3
"""est-ei6zk: tools-free single-call agent mode (`mode: "single_call"`).

The /swarm Stage 0 reducer and cheap structured extraction need ONE model call
with a reply contract and ZERO tools — not a full agent spawn. This pins the
new agent mode end to end:

  A. door validation admits `mode: "single_call"` (schema, no model pin) and
     refuses an unknown mode value, naming the allowed set;
  B. single_call refusals are typed and named: fanout / repo / publishes /
     bead_close / shape / max_turns > 2; gate and echo still refuse the key;
  C. apply_graph_defaults bakes SINGLE_CALL_PRESET (max_turns 2, timeout 300)
     and never inherits a wide graph default; a plain agent node stays
     byte-identical (build preset 65 / 1500);
  D. the spawn argv carries the CLI's explicit empty toolset selection
     (`-t ,` -> toolsets: []) BEFORE the --continue pair; a plain agent spawn
     carries no `-t` token at all (byte-identical baseline argv);
  E. the single_call child answers one schema-validated JSON object and the
     node commits done with that output (child-boundary zero-tool argv, not
     prompt prose);
  F. dispatch.plan records mode=single_call toolsets=none and the node still
     carries the small baked budget;
  G. a schema miss on the single_call node takes exactly ONE correction
     re-drive and then fails typed error_class=schema (bounded, no tool loop).

Live child-boundary proof (estate core, 2026-12-21, recorded in the PR body):
`hermes chat --query-file F --oneshot -Q --source workflow -t , --continue K
--create-if-missing` created a session whose tool pin is {"tools": []} with
api_call_count 1 and tool_call_count 0, while a normal workflow child pin held
55 tools. This test pins the argv face and the door/runner behaviour locally.
"""
import importlib.util
import json
import os
import sys
import tempfile
import threading
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
spec = importlib.util.spec_from_file_location("runner_sc", ROOT / "wf.py")
wf = importlib.util.module_from_spec(spec)
spec.loader.exec_module(wf)
import wfcommon  # noqa: E402

os.environ["WORKFLOW_CHILD_MANAGED"] = "0"
FAILED = []


def check(ok, msg, detail=""):
    print(("PASS " if ok else "FAIL ") + msg + (("  " + str(detail)[:400]) if detail and not ok else ""))
    if not ok:
        FAILED.append(msg)


CAPTURE_BIN = """#!/usr/bin/env python3
import json, os, sys
if sys.argv[1:3] == ["chat", "--help"]:
    print("usage: capture-bin chat [-h] [--query-file PATH] [--oneshot] [-Q]")
    sys.exit(0)
with open(os.environ['LC_ARGV_LOG'], 'a') as f:
    f.write(json.dumps(sys.argv[1:]) + chr(10))
if os.environ.get('LC_BAD'):
    print('```json' + chr(10) + '{"ok": "nope", "tracks": "not-a-list"}' + chr(10) + '```')
else:
    print('```json' + chr(10) + '{"ok": true, "tracks": ["a", "b"]}' + chr(10) + '```')
"""


def setup():
    tmp = Path(tempfile.mkdtemp(prefix="wf-single-call-"))
    home = tmp / "home"
    home.mkdir()
    run = home / "workflows" / "r1"
    (run / "nodes").mkdir(parents=True)
    (run / "gates").mkdir()
    (run / "run.json").write_text(json.dumps({"name": "r1", "node_timeout": 10,
                                              "started": "2099-01-01T00:00:00+00:00"}))
    cap = tmp / "argv.ndjson"
    cap.write_text("")
    binp = tmp / "capture-bin"
    binp.write_text(CAPTURE_BIN)
    binp.chmod(0o755)
    meta = {"_run": run, "hermes_bin": str(binp), "_spawn_n": {},
            "_procs_lock": threading.Lock(), "_procs": {},
            "_stop": threading.Event(), "node_timeout": 10}
    return run, cap, meta


def drive(node, cap, meta):
    os.environ["LC_ARGV_LOG"] = str(cap)
    old_home = os.environ.get("HERMES_HOME")
    os.environ["HERMES_HOME"] = str(meta["_run"].parents[1])
    try:
        return wf.run_child(meta, node, {node["id"]: node}, node.get("goal", "g"), "",
                            node.get("schema"), attempt=0, skey="wf:r1:" + node["id"])
    finally:
        os.environ.pop("LC_ARGV_LOG", None)
        if old_home is not None:
            os.environ["HERMES_HOME"] = old_home
        else:
            os.environ.pop("HERMES_HOME", None)


def argv_lines(cap):
    return [json.loads(l) for l in cap.read_text().splitlines()]


def events(run):
    p = run / "events.jsonl"
    return [json.loads(l) for l in p.read_text().splitlines()] if p.exists() else []


def norm(argv):
    out, skip = [], False
    for a in argv:
        if skip:
            out.append("@PROMPT")
            skip = False
            continue
        if a == "--query-file":
            out.append(a)
            skip = True
            continue
        out.append(a)
    return out


BASE = ["chat", "--query-file", "@PROMPT", "--oneshot", "-Q", "--source", "workflow",
        "--continue", "wf:r1:n1#a0", "--create-if-missing"]

SCHEMA = {"type": "object",
          "properties": {"ok": {"type": "boolean"}, "tracks": {"type": "array"}},
          "required": ["ok", "tracks"]}

# ---------- A: door validation admits the mode ----------
SC = {"id": "n1", "type": "agent", "mode": "single_call",
      "goal": "Reduce the tracks.", "schema": SCHEMA}
errs = wfcommon.validate_graph_errors([SC])
check(errs == [], "A1: single_call node validates clean (schema, unpinned model)", errs)
errs = wfcommon.validate_graph_errors([dict(SC, mode="agent")])
check(errs == [], "A2: explicit mode=agent validates clean", errs)
errs = wfcommon.validate_graph_errors([dict(SC, mode="fast")])
check(any(e.get("field") == "mode" and "allowed" in e["msg"]
          and "single_call" in e["msg"] for e in errs),
      "A3: unknown mode refused naming the allowed set", errs)

# ---------- B: typed refusals ----------
for key, val in (("fanout", {"items": ["a"], "goal": "{item}"}),
                 ("repo", "/tmp/lane"),
                 ("publishes", True),
                 ("bead_close", {"store": "/tmp/b", "id": "x"}),
                 ("shape", "recon")):
    bad = dict(SC, **{key: val})
    errs = wfcommon.validate_graph_errors([bad])
    check(any(e.get("field") == key for e in errs),
          f"B: single_call refuses {key} with a named error", errs)
errs = wfcommon.validate_graph_errors([dict(SC, max_turns=3)])
check(any(e.get("field") == "max_turns" and "<= 2" in e["msg"] for e in errs),
      "B: single_call max_turns > 2 refused", errs)
errs = wfcommon.validate_graph_errors([dict(SC, max_turns=1)])
check(errs == [], "B: single_call max_turns 1 admitted", errs)
errs = wfcommon.validate_graph_errors([{"id": "g1", "type": "gate", "question": "q",
                                        "after": [], "mode": "single_call"}])
check(any(e.get("field") == "mode" and "unknown key" in e["msg"] for e in errs),
      "B: gate refuses mode as an unknown key", errs)
errs = wfcommon.validate_graph_errors([{"id": "e1", "type": "echo", "output": "x",
                                        "after": [], "mode": "single_call"}])
check(any(e.get("field") == "mode" and "unknown key" in e["msg"] for e in errs),
      "B: echo refuses mode as an unknown key", errs)

# ---------- C: defaults bake, plain agent unchanged ----------
g = wfcommon.apply_graph_defaults({"defaults": {"max_turns": 65, "timeout": 1500},
                                   "nodes": [dict(SC)]})
n = g["nodes"][0]
check(n.get("max_turns") == 2 and n.get("timeout") == 300,
      "C1: single_call bakes SINGLE_CALL_PRESET over wide graph defaults", n)
g = wfcommon.apply_graph_defaults({"nodes": [dict(SC, timeout=120)]})
n = g["nodes"][0]
check(n.get("timeout") == 120 and n.get("max_turns") == 2,
      "C2: explicit single_call timeout wins, max_turns default stays 2", n)
PLAIN = {"id": "n1", "type": "agent", "goal": "g"}
g = wfcommon.apply_graph_defaults({"nodes": [dict(PLAIN)]})
n = g["nodes"][0]
check(n.get("max_turns") == 65 and n.get("timeout") == 1500 and "mode" not in n,
      "C3: plain agent node is byte-identical (build preset, no mode key)", n)
g = wfcommon.apply_graph_defaults({"defaults": {"max_turns": 30, "timeout": 900},
                                   "nodes": [dict(PLAIN)]})
n = g["nodes"][0]
check(n.get("max_turns") == 30 and n.get("timeout") == 900,
      "C4: plain agent still inherits graph defaults", n)

# ---------- D/E/F: spawn argv + done commit + plan event ----------
run, cap, meta = setup()
node = dict(SC, max_turns=2, timeout=300)
r = drive(node, cap, meta)
check(r.get("status") == "done", "E: single_call spawn committed done", r)
lines = argv_lines(cap)
check(len(lines) == 1, "D: exactly one child spawn", lines)
got = norm(lines[0]) if lines else []
check(got == ["chat", "--query-file", "@PROMPT", "--oneshot", "-Q", "--source", "workflow",
              "-t", ",", "--continue", "wf:r1:n1#a0", "--create-if-missing"],
      "D1: argv carries the explicit empty toolset selection -t , before --continue", got)
check(got.count("-t") == 1 and got[got.index("-t") + 1] == ",",
      "D2: the only toolset selection is the empty value (zero tools)", got)
out = r.get("output") or {}
check(out.get("ok") is True and out.get("tracks") == ["a", "b"],
      "E: schema-validated JSON answer committed as the node output", out)
plan = [e for e in events(run) if e.get("event") == "dispatch.plan"
        and e.get("mode") == "single_call"]
check(len(plan) == 1 and plan[0].get("toolsets") == "none",
      "F: dispatch.plan records mode=single_call toolsets=none", plan)

run, cap, meta = setup()
r = drive(dict(PLAIN, schema=SCHEMA), cap, meta)
lines = argv_lines(cap)
got = norm(lines[0]) if lines else []
check(got == BASE, "D3: plain agent argv is the byte-identical baseline (no -t token)", got)
check("-t" not in got, "D4: plain agent carries no tools flag", got)

# ---------- G: typed bounded failure — schema miss takes ONE correction, then fails typed ----------
run, cap, meta = setup()
os.environ["LC_BAD"] = "1"
try:
    r = drive(dict(SC, max_turns=2, timeout=300), cap, meta)
finally:
    os.environ.pop("LC_BAD", None)
check(r.get("status") == "failed" and r.get("error_class") == "schema",
      "G1: a single_call schema miss fails typed error_class=schema (never a tool loop)", r)
lines = argv_lines(cap)
check(len(lines) == 2, "G2: bounded — exactly one correction re-drive (2 spawns, no more)", len(lines))
check(all(norm(l)[7:9] == ["-t", ","] for l in lines),
      "G3: both attempts carry the zero-tool selection", [norm(l) for l in lines])
print("ALL PASS" if not FAILED else f"FAILURES: {FAILED}")
sys.exit(1 if FAILED else 0)
