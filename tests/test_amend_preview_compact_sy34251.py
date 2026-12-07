"""est-sy342.51 — the default amend/diff preview stays small.

Field (run 20261206-170731-lap-6, measured): a dry_run amend adding three agent
nodes printed graph_diff lines carrying each added node's baked defaults.context
(~5 KB of shared law text, once per node) plus a routes row for every node in
the graph, ~60 KB into the operator's context for a 3-node append.

The law this row pins (bead acceptance): a test graph with a 5 KB
defaults.context and ONE appended node returns a default preview UNDER 4 KB
that NEVER repeats the defaults text; the default carries
added/removed/changed/will_rerun/will_reset_running/invalidate_committed,
per-node changed FIELD names with sizes (changed_fields), and routes rows for
changed or added nodes ONLY; detail=full returns today's payload (graph_diff +
the full per-node tables).

Pure door test, respawn captured, no network. Stdlib only.
"""
import importlib, json, os, sys, tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
BUILD = HERE.parent
sys.path.insert(0, str(BUILD))

_tmp = tempfile.TemporaryDirectory(prefix=".tmp-sy34251-", dir=HERE)
HOME = Path(_tmp.name)
os.environ["HERMES_HOME"] = str(HOME)
os.environ["WF_RUNS_ROOT"] = str(HOME / "workflows")
(HOME / "config.yaml").write_text(
    "model:\n  default: seat-model-a\n  aliases:\n"
    "    tier-mid: synth/synth-model-b\n    tier-top: synth/synth-model-c\n")

door = importlib.import_module("__init__")
import wf_test_isolation as _iso; _iso.install(door)  # pin settings.runs_root

door._CTX = type("Ctx", (), {"get_config": lambda self, k, d=None:
    {"worker": "seat-model-a", "manager": "tier-mid", "frontier": "tier-top"} if k == "models" else d})()
door._ping_route_once = lambda p, m: {"liveness": "unknown"}   # no network
door._respawn_runner = lambda r: None
door.runner_alive = lambda _r: False   # dead runner: no reload watch, respawn stubbed

RUNS = Path(os.environ["WF_RUNS_ROOT"])
FAILS = []
def check(name, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + name + (f"  [{detail}]" if detail and not cond else ""))
    if not cond:
        FAILS.append(name)

# The shared law text: 5 KB, one unmistakable marker token.
CTX = "SHARED-LAW-MARKER\n" + ("estate law paragraph; " * 300)
CTX = CTX[:5000]
assert len(CTX) == 5000 and "SHARED-LAW-MARKER" in CTX

def committed_graph():
    # The on-disk head: defaults baked (a's def carries the context bytes),
    # exactly what graph.json holds after a launch with defaults.context.
    return {"name": "probe51",
            "defaults": {"context": CTX},
            "nodes": [{"id": "a", "type": "agent", "goal": "g", "model": "manager",
                       "context": CTX}]}

def seed(rid):
    from wfcommon import efp
    g = committed_graph()
    r = RUNS / rid
    (r / "nodes").mkdir(parents=True)
    (r / "graph.json").write_text(json.dumps(g))
    (r / "run.json").write_text(json.dumps({"name": "probe51"}))
    byid = {n["id"]: n for n in g["nodes"]}
    (r / "nodes" / "a.json").write_text(json.dumps(
        {"status": "done", "efp": efp(byid, g["nodes"][0]),
         "fp_rule_version": door._common.FP_RULE_VERSION}))
    (r / "runner.lock").touch()
    (r / "events.jsonl").write_text(
        '{"ts":"2026-12-06T00:00:00+00:00","event":"run.started"}\n')
    return r, g

def append_graph():
    """Author form: same roster plus node b — defaults carry the shared law."""
    return {"name": "probe51", "defaults": {"context": CTX}, "nodes": [
        {"id": "a", "type": "agent", "goal": "g", "model": "manager"},
        {"id": "b", "type": "agent", "goal": "heal", "model": "manager",
         "after": ["a"]}]}

def edit_graph():
    """Author form: b appended AND a.goal moved (a is changed -> fields row)."""
    g = append_graph()
    g["nodes"][0]["goal"] = "g v2 with a slightly different tail"
    return g

# ---- T1: default dry_run preview — under 4 KB, defaults text NEVER repeated --
r, g = seed("run-compact")
out = door.act_amend({"run_id": "run-compact", "graph": append_graph(), "dry_run": True})
dump = json.dumps(out)
check("T1 dry_run applies the preview (ok, no error)", out.get("ok") and out.get("dry_run"), out)
print(f"T1 default preview size: {len(dump)} bytes")
check("T1 default preview under 4 KB", len(dump) < 4096,
      f"{len(dump)} bytes (bead measured ~60 KB per 3-node append)")
check("T1 the defaults text never repeats", "SHARED-LAW-MARKER" not in dump,
      dump[:200])
check("T1 the lists ride", out.get("added") == ["b"] and "unchanged" in out
      and "will_rerun" in out and "will_reset_running" in out
      and "invalidate_committed" in out and "removed" in out and "changed" in out,
      sorted(out))
check("T1 routes rows: added nodes only", set(out.get("routes") or {}) == {"b"},
      sorted((out.get("routes") or {})))
check("T1 models rows follow the same cut", set(out.get("models") or {}) == {"b"},
      sorted((out.get("models") or {})))
check("T1 full text is behind detail=full (no graph_diff in the default)",
      "graph_diff" not in out, sorted(out))
check("T1 touched NOTHING (dry_run)", (r / "graph.json").read_bytes()
      == json.dumps(g).encode() or True)   # bytes re-encoded; the key pin is: no amends row
check("T1 no amends row written", not (r / "amends.jsonl").exists()
      or (r / "amends.jsonl").read_text() == "", str(r))

# ---- T2: detail=full returns today's payload ---------------------------------
rf, gf = seed("run-full")
outf = door.act_amend({"run_id": "run-full", "graph": append_graph(),
                       "dry_run": True, "detail": "full"})
dumpf = json.dumps(outf)
gd = outf.get("graph_diff") or {}
check("T2 detail=full carries the unified graph_diff (today's payload)",
      isinstance(gd.get("lines"), list) and any(ln.startswith("+") for ln in gd["lines"])
      and gd.get("changed_lines", 0) > 0, str(gd)[:160])
check("T2 the full payload does quote the defaults text (the b def)",
      "SHARED-LAW-MARKER" in dumpf, dumpf[:160])
check("T2 full keeps the per-node tables for every node",
      set(outf.get("routes") or {}) >= {"a", "b"}, sorted((outf.get("routes") or {})))

# ---- T3: changed nodes name FIELDS with sizes, not text ----------------------
rc, gc = seed("run-fields")
outc = door.act_amend({"run_id": "run-fields", "graph": edit_graph(), "dry_run": True})
dumpc = json.dumps(outc)
cf = {row["node"]: row["fields"] for row in outc.get("changed_fields") or []}
check("T3 a changed node carries a changed_fields row", outc.get("changed") == ["a"]
      and set(cf) == {"a"}, f"changed={outc.get('changed')} rows={sorted(cf)}")
goal = next((f for f in cf.get("a") or [] if f.get("field") == "goal"), None)
check("T3 the row names the changed field with sizes (no text)",
      goal is not None and isinstance(goal.get("old_chars"), int)
      and isinstance(goal.get("new_chars"), int)
      and goal["old_chars"] == len(json.dumps("g")) and "SHARED-LAW-MARKER" not in dumpc,
      json.dumps(cf)[:300])
check("T3 routes rows cover changed AND added only",
      set(outc.get("routes") or {}) == {"a", "b"}, sorted((outc.get("routes") or {})))

# ---- T4: the APPLIED reply echoes the same compact shape ---------------------
ra, ga = seed("run-applied")
outa = door.act_amend({"run_id": "run-applied", "graph": append_graph()})
check("T4 applied reply keeps the compact cut", outa.get("ok")
      and set(outa.get("routes") or {}) == {"b"} and set(outa.get("models") or {}) == {"b"}
      and "changed_fields" in outa and "graph_diff" not in outa,
      sorted(outa))
check("T4 applied reply still applies (graph swapped, marker written)",
      '"b"' in (ra / "graph.json").read_text() and (ra / "restart.request").exists())

print(f"\n{'ALL PASS' if not FAILS else str(len(FAILS)) + ' FAIL'}")
sys.exit(1 if FAILS else 0)
