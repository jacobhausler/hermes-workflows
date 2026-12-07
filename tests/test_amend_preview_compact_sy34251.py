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
the full per-node tables). The review round adds two teeth: the sizes are
EXACT (both sides), dry_run touching nothing is a real byte/marker/event pin,
full mode's per-node rows cover every node in BOTH tables — and a
defaults-only context edit must be EXPLAINED: the compact row names the
EFFECTIVE context field with its old/new sizes (no text), because the baked
bytes moving is exactly why the node reruns.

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
    # graph.json holds the door-RESOLVED bytes (model aliases resolved, tier
    # stamped) — same-shape fixture as the .50 test, so the compare rows name
    # only what the amendment really moved.
    err, _, _ = door._resolve_models(g["nodes"])
    assert err is None, err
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
check("T1 touched NOTHING (dry_run: graph bytes byte-equal, no marker, no new event)",
      (r / "graph.json").read_bytes() == json.dumps(g).encode()
      and not (r / "restart.request").exists()
      and (r / "events.jsonl").read_text()
          == '{"ts":"2026-12-06T00:00:00+00:00","event":"run.started"}\n',
      str(r))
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
check("T2 full keeps the per-node tables for every node (routes AND models)",
      set(outf.get("routes") or {}) >= {"a", "b"}
      and set(outf.get("models") or {}) >= {"a", "b"},
      f"routes={sorted((outf.get('routes') or {}))} models={sorted((outf.get('models') or {}))}")

# ---- T3: changed nodes name FIELDS with sizes, not text ----------------------
rc, gc = seed("run-fields")
outc = door.act_amend({"run_id": "run-fields", "graph": edit_graph(), "dry_run": True})
dumpc = json.dumps(outc)
cf = {row["node"]: row["fields"] for row in outc.get("changed_fields") or []}
check("T3 a changed node carries a changed_fields row", outc.get("changed") == ["a"]
      and set(cf) == {"a"}, f"changed={outc.get('changed')} rows={sorted(cf)}")
goal = next((f for f in cf.get("a") or [] if f.get("field") == "goal"), None)
check("T3 the row names the changed field with sizes (no text) — BOTH sizes exact",
      goal is not None and isinstance(goal.get("old_chars"), int)
      and isinstance(goal.get("new_chars"), int)
      and goal["old_chars"] == len(json.dumps("g"))
      and goal["new_chars"] == len(json.dumps("g v2 with a slightly different tail"))
      and "SHARED-LAW-MARKER" not in dumpc,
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

# ---- T5: a defaults.context-only edit EXPLAINS the rerun (effective sizes) ---
# The review round: the compact row reused the ack-specific AUTHOR projection
# (_author_view strips the defaults bake), so a defaults-only context edit
# reran `a` (the baked bytes moved — def_drift) while changed_fields explained
# NO field change. The reply must report the EFFECTIVE context field with its
# old/new sizes — the re-run cause — and never quote the text.
CTX2 = CTX[:4800] + "REBAKED-MARKER-TAIL-" + ("z" * 180)   # 4800+20+180 = 5000
assert len(CTX2) == 5000 and CTX2 != CTX
def context_edit_graph():
    """Author form: same roster, same node defs — only defaults.context moved."""
    return {"name": "probe51", "defaults": {"context": CTX2}, "nodes": [
        {"id": "a", "type": "agent", "goal": "g", "model": "manager"}]}
r5, g5 = seed("run-ctx-edit")
out5 = door.act_amend({"run_id": "run-ctx-edit", "graph": context_edit_graph(),
                       "dry_run": True})
dump5 = json.dumps(out5)
cf5 = {row["node"]: row["fields"] for row in out5.get("changed_fields") or []}
check("T5 the context-only edit changes and reruns a",
      out5.get("changed") == ["a"] and "a" in (out5.get("will_rerun") or []),
      f"changed={out5.get('changed')} will_rerun={out5.get('will_rerun')}")
ctx5 = next((f for f in cf5.get("a") or [] if f.get("field") == "context"), None)
check("T5 the row explains the rerun: EFFECTIVE context with EXACT sizes",
      ctx5 is not None and ctx5.get("old_chars") == len(json.dumps(CTX))
      and ctx5.get("new_chars") == len(json.dumps(CTX2)),
      json.dumps(cf5.get("a"))[:300])
check("T5 sizes only — the reply never quotes either context",
      "SHARED-LAW-MARKER" not in dump5 and "REBAKED-MARKER-TAIL" not in dump5,
      dump5[:200])

# ---- T6: a local edit PLUS a simultaneous defaults re-bake reports the -----
# EFFECTIVE sizes (review round 2). The author row suppressed the effective
# row for the same field, so the operator saw the local tail move (10->17
# chars) while the bytes the runner actually loads moved 69->100: the reply
# understated the change it was explaining, exactly on the leg where BOTH
# projections move the field. One rule: where the fingerprint moves a field,
# the row names the EFFECTIVE (baked, fingerprint-visible) sizes — the
# re-run cause — and the author projection only fills fields the fingerprint
# cannot see. Still sizes only, never text.
TAIL_OLD = "OLD-TAIL-0123"          # 13 chars authored
TAIL_NEW = "NEWER-TAIL-01234567"    # 19 chars authored
def baked(pre, tail):
    return pre + "\n\n" + tail
def seed_ctx(rid):
    from wfcommon import efp
    g = {"name": "probe51", "defaults": {"context": CTX},
         "nodes": [{"id": "a", "type": "agent", "goal": "g", "model": "manager",
                    "context": baked(CTX, TAIL_OLD)}]}
    err, _, _ = door._resolve_models(g["nodes"])
    assert err is None, err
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
r6, g6 = seed_ctx("run-both-edit")
out6 = door.act_amend({"run_id": "run-both-edit", "detail": "none", "graph": {
    "name": "probe51", "defaults": {"context": CTX2}, "nodes": [
        {"id": "a", "type": "agent", "goal": "g", "model": "manager",
         "context": TAIL_NEW}]}, "dry_run": True})
dump6 = json.dumps(out6)
cf6 = {row["node"]: row["fields"] for row in out6.get("changed_fields") or []}
check("T6 the both-sides edit changes and reruns a",
      out6.get("changed") == ["a"] and "a" in (out6.get("will_rerun") or []),
      f"changed={out6.get('changed')} will_rerun={out6.get('will_rerun')}")
ctx6 = next((f for f in cf6.get("a") or [] if f.get("field") == "context"), None)
_bake_old = len(json.dumps(baked(CTX, TAIL_OLD)))
_bake_new = len(json.dumps(baked(CTX2, TAIL_NEW)))
check("T6 the context row reports EFFECTIVE sizes, not the local tail (held head shows tail sizes)",
      ctx6 is not None and ctx6.get("old_chars") == _bake_old
      and ctx6.get("new_chars") == _bake_new, json.dumps(cf6.get("a"))[:300])
check("T6 the effective sizes are NOT the authored-tail sizes (the suppression this closes)",
      ctx6 is not None and (ctx6.get("old_chars"), ctx6.get("new_chars"))
      != (len(json.dumps(TAIL_OLD)), len(json.dumps(TAIL_NEW))),
      json.dumps(cf6.get("a"))[:300])
check("T6 sizes only — neither context (baked or tail) is quoted",
      "SHARED-LAW-MARKER" not in dump6 and "REBAKED-MARKER-TAIL" not in dump6
      and TAIL_OLD not in dump6 and TAIL_NEW not in dump6, dump6[:200])

# ---- T7: a row is sizes-only by SHAPE, so no field's text can leak --------
# The review's surviving mutant: a goal-only text leak passed the committed
# checks because the marker assertions only watched the defaults text. Pin the
# row key-set itself: every changed_fields row carries field/old_chars/new_chars
# and nothing else — no leg (goal, context, or any future field) can grow an
# old/new text value into the compact preview.
_ROWHOKES = {"field", "old_chars", "new_chars"}
_leaks = [f"{row.get('node')}.{f.get('field')}:{sorted(set(f) - _ROWHOKES)}"
          for row in (outc.get("changed_fields") or []) + (out5.get("changed_fields") or [])
                   + (out6.get("changed_fields") or [])
          for f in row.get("fields") or [] if set(f) - _ROWHOKES]
check("T7 every changed_fields row is sizes-only by key-set (kills a goal-only text leak)",
      not _leaks, "; ".join(_leaks))
check("T7 the goal TEXT appears nowhere in the compact changed_fields payload",
      "g v2 with a slightly different tail"
      not in json.dumps(outc.get("changed_fields") or []),
      json.dumps(outc.get("changed_fields") or [])[:300])

# ---- T8: a structurally nested number-vs-boolean edit NAMES the field -------
# Review round 3: native Python equality collapses 1 and True, so an edit of
# fanout.items[0].value from 1 to true moved the effective JSON (the def hash
# hashes canonical JSON and the full diff shows the line) while the compact
# row reported fields []. The compact compare must use the SAME canonical
# JSON the fingerprint sees. Sizes only, no text, exact on both sides.
FO_OLD = {"items": [{"value": 1}], "goal": "GO {item}"}
FO_NEW = {"items": [{"value": True}], "goal": "GO {item}"}
def fanout_head(fan):
    return {"name": "probe51", "defaults": {"context": CTX}, "nodes": [
        {"id": "a", "type": "agent", "model": "manager", "fanout": fan,
         "context": CTX}]}
def seed_fanout(rid):
    from wfcommon import efp
    g = fanout_head(FO_OLD)
    err, _, _ = door._resolve_models(g["nodes"])
    assert err is None, err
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
r8, g8 = seed_fanout("run-nested-bool")
out8 = door.act_amend({"run_id": "run-nested-bool",
                       "graph": fanout_head(FO_NEW), "dry_run": True})
dump8 = json.dumps(out8)
cf8 = {row["node"]: row["fields"] for row in out8.get("changed_fields") or []}
check("T8 the nested 1->true edit changes and reruns a (the fingerprint sees it)",
      out8.get("ok") and out8.get("changed") == ["a"]
      and "a" in (out8.get("will_rerun") or []),
      f"changed={out8.get('changed')} will_rerun={out8.get('will_rerun')} err={out8.get('error')}")
fo8 = next((f for f in cf8.get("a") or [] if f.get("field") == "fanout"), None)
check("T8 the compact row names fanout with EXACT sizes (held head returns fields [])",
      fo8 is not None and fo8.get("old_chars") == len(json.dumps(FO_OLD, ensure_ascii=False))
      and fo8.get("new_chars") == len(json.dumps(FO_NEW, ensure_ascii=False)),
      json.dumps(cf8.get("a"))[:300])
check("T8 the sizes differ only by the literal (1 -> true): the row cannot be a text leak",
      fo8 is not None and fo8["new_chars"] - fo8["old_chars"]
      == len("true") - len("1") and set(fo8) == {"field", "old_chars", "new_chars"},
      json.dumps(fo8))
check("T8 fanout is the ONLY field named (context bytes did not move)",
      [f["field"] for f in cf8.get("a") or []] == ["fanout"],
      json.dumps(cf8.get("a"))[:300])
check("T8 no value text leaks into the compact payload",
      "GO {item}" not in json.dumps(out8.get("changed_fields") or []),
      json.dumps(out8.get("changed_fields") or [])[:300])

print(f"\n{'ALL PASS' if not FAILS else str(len(FAILS)) + ' FAIL'}")
sys.exit(1 if FAILS else 0)
