#!/usr/bin/env python3
"""est-sy342.20: the run/validate routes echo GROUPS by RESOLVED route.

Field evidence: a 17-node graph echoed ~7.5 KB at launch because `routes`
repeated one identical ~190-byte object per seat-default node (13 of them in
the field run), and `validate` echoed the same per-node table. The ask: one
row per distinct (provider, model, liveness) listing its node ids, the
seat-default note printed ONCE, pinned routes keeping their own liveness row
— echo size follows distinct routes, not node count, with zero information
loss.

RED-first contract, in the order the 12-07 hold named it:
  S1-S4  rows follow distinct routes, every node named exactly once, echo bytes
         near-constant when nodes join an already-echoed route, and the per-node
         dict rebuilds byte-identically from the rows (lossless).
  S5     the group key is the RESOLVED tuple, not the authored entry: two valid
         pins that resolve to one route (a bare model id and the same id with its
         redundant `provider/` prefix — a pair the ping layer already bills ONCE)
         echo ONE row that still carries BOTH authored spellings.
  S6     the seat-default note is stated once across the whole echo even when two
         distinct un-pinnable rows share it (an implicit node and a node naming
         the configured default model); `note_ref` names the row that states the
         text, and validate stays offline.
  S7     a REFUSED launch echoes the same grouped rows — the hold's mutation that
         returned the UNGROUPED per-node dict on the refusal path passed the old
         test.
  S8     echo bytes follow the distinct-resolved-route count, not the number of
         authored spellings.
Hermetic (sandboxed HOME, fake launcher, ping stubbed, runner spawn stubbed).
Stdlib-only; PASS/FAIL lines; exit 0 = green.
"""
import copy
import importlib.util, json, os, sys, tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE / "tests"))
tmp_dir = tempfile.TemporaryDirectory(prefix=".tmp-rtg-", dir=HERE / "tests")
os.environ["HERMES_HOME"] = str(tmp_dir.name)
os.environ["WF_RUNS_ROOT"] = str(Path(tmp_dir.name) / "workflows")
os.environ["HERMES_WF_HERMES_BIN"] = str(HERE / "tests" / "fake")
os.environ["WF_QUOTA_CACHE"] = str(Path(tmp_dir.name) / "quota-cache.json")
ALIASES = ("  aliases:\n    alias-a: prov-a/model-a\n")
(Path(tmp_dir.name) / "config.yaml").write_text("model:\n  default: seat-default\n" + ALIASES)
spec = importlib.util.spec_from_file_location("door_rtg", HERE / "__init__.py")
door = importlib.util.module_from_spec(spec); spec.loader.exec_module(door)
import wf_test_isolation as _iso71; _iso71.install(door)
door._ping_route_once = lambda p, m: {"liveness": "alive"}   # no network
_spawned = []
door._spawn_runner = lambda run: _spawned.append(run)


class Ctx:
    def get_config(self, k, d=None):
        return {"worker": "tier-w", "manager": "tier-m", "frontier": "tier-f"} if k == "models" else d
door._CTX = Ctx()

fails = 0
def check(label, cond, detail=""):
    global fails
    print(("PASS " if cond else "FAIL ") + label + (f"  -- {detail}" if detail and cond is not True else ""))
    fails += 0 if cond else 1

NOTE = "ping skipped"


def graph(n_default):
    """n_default seat-default nodes (identical route entries) + ONE pinned
    node (distinct resolved route, own liveness row)."""
    nodes = [{"id": f"d{(i + 1):02d}", "type": "agent", "goal": "x"} for i in range(n_default)]
    nodes.append({"id": "pin", "type": "agent", "goal": "x",
                  "provider": "openai", "model": "m-1", "require_route": False})
    return {"name": "rtg", "nodes": nodes}


def row_for(rows, nid):
    for row in rows if isinstance(rows, list) else []:
        if nid in (row.get("nodes") or []):
            return row
    return {}


def named_ids(rows):
    out = []
    for row in rows if isinstance(rows, list) else []:
        out.extend(row.get("nodes") or [])
    return sorted(out)


def rebuild(rows):
    """per-node dict rebuilt from grouped rows — the lossless property, over the
    documented row shape: a field identical across the row's nodes rides inline, a
    field the nodes disagree on (or that only some carry) rides `<field>_variants`,
    and a note an earlier statement already carries rides `note_ref`."""
    rows = rows if isinstance(rows, list) else []
    anchors = {}                       # anchoring node id -> the stated note text
    for row in rows:
        if "note" in row:
            anchors[row["nodes"][0]] = row["note"]
        for el in row.get("note_variants") or []:
            if "value" in el:
                anchors[el["nodes"][0]] = el["value"]
    out = {}
    for row in rows:
        variants = {k[:-len("_variants")]: v for k, v in row.items()
                    if k.endswith("_variants")}
        shared = {k: v for k, v in row.items()
                  if k not in ("nodes", "note", "note_ref") and not k.endswith("_variants")}
        for nid in row.get("nodes") or []:
            ent = dict(shared)
            for field, els in variants.items():
                for el in els:
                    if nid in el["nodes"]:
                        ent[field] = el["value"] if "value" in el else anchors[el["note_ref"]]
            if "note" in row:
                ent["note"] = row["note"]
            elif "note_ref" in row:
                ent["note"] = anchors[row["note_ref"]]
            out[nid] = ent
    return out


def same_dict(got, want, label):
    check(label, json.dumps(got, sort_keys=True) == json.dumps(want, sort_keys=True),
          json.dumps({"got": got, "want": want}, sort_keys=True)[:700])


def ungated_routes(g, ping=True):
    """the pre-grouping per-node dict the door computes internally (validate's
    copy stops before the ping — it stays offline)."""
    g2 = copy.deepcopy(g)
    err, _models, routes = door._resolve_models(g2["nodes"])
    assert err is None, err
    if ping:
        door._route_liveness_ping(routes)
    return routes


ALL17 = {f"d{(i + 1):02d}" for i in range(16)} | {"pin"}

# --- 1. run launch echo: rows follow distinct routes, every node named once -----
out = door.act_run({"graph": graph(16)})
check("launch still returns run_id", bool(out.get("run_id")), out.get("error", out))
rows = out.get("routes")
check("launch echo is a LIST of grouped rows", isinstance(rows, list), type(rows).__name__)
check("rows == distinct routes (17 nodes -> 2 rows)",
      isinstance(rows, list) and len(rows) == 2, json.dumps(rows)[:400])
check("every node named exactly once across rows",
      isinstance(rows, list) and named_ids(rows) == sorted(ALL17),
      named_ids(rows) if isinstance(rows, list) else rows)
seat = row_for(rows, "d01")
pinned = row_for(rows, "pin")
check("seat-default row: unknown + the note ONCE for all 16 nodes",
      seat.get("liveness") == "unknown" and len(seat.get("nodes") or []) == 16, seat)
check("seat-default note appears exactly once in the whole echo",
      json.dumps(rows).count(NOTE) == 1, json.dumps(rows)[:400])
check("pinned route keeps its own alive row",
      pinned.get("liveness") == "alive"
      and pinned.get("resolved") == {"provider": "openai", "model": "m-1"}
      and pinned.get("nodes") == ["pin"], pinned)

# --- 2. dry_run and validate echoes group the same way --------------------------
dry = json.loads(door.handle({"action": "run", "graph": graph(16), "dry_run": True}))
check("dry_run echo grouped (2 rows, every node named)",
      isinstance(dry.get("routes"), list) and len(dry["routes"]) == 2
      and named_ids(dry["routes"]) == sorted(ALL17), json.dumps(dry.get("routes"))[:300])
val = door.act_validate({"graph": graph(16)})
check("validate resolved_routes echo grouped (2 rows, every node named)",
      isinstance(val.get("resolved_routes"), list) and len(val["resolved_routes"]) == 2
      and named_ids(val["resolved_routes"]) == sorted(ALL17),
      json.dumps(val.get("resolved_routes"))[:300])

# --- 3. SIZE follows distinct routes, not node count -----------------------------
rows4 = door.act_run({"graph": graph(3)})["routes"]
b17, b4 = len(json.dumps(rows)), len(json.dumps(rows4))
check("echo size is near-constant in node count (13 more default nodes add only id bytes)",
      b17 - b4 <= 13 * 20, f"d17-d4={b17 - b4}")
pernode = ungated_routes(graph(16))
bpn = len(json.dumps(pernode))
check(f"grouped echo beats the per-node table ({b17} B vs {bpn} B)", b17 * 2 < bpn,
      f"{b17} vs {bpn}")

# --- 4. NO INFORMATION LOST: rebuild the per-node dict from the rows -------------
same_dict(rebuild(rows), pernode,
          "rows rebuild the per-node routes dict byte-identically (lossless)")

# --- 5. the group key is the RESOLVED tuple, not the authored entry --------------
# Two valid pins on provider `openai`: the bare model id and the same id carrying
# its own redundant provider prefix. Resolution strips the prefix, so BOTH obey
# `openai/m-1` and the ping layer already bills that pair ONCE; two rows would
# re-inflate the table per authored spelling and misreport the work done.
def alias_graph(n_prefixed=1, opt_out=True):
    def node(nid, model):
        n = {"id": nid, "type": "agent", "goal": "x", "provider": "openai", "model": model}
        if opt_out:
            n["require_route"] = False
        return n
    nodes = [node("bare", "m-1")]
    nodes += [node(f"pref{i}", "openai/m-1") for i in range(n_prefixed)]
    return {"name": "alias", "nodes": nodes}


pings = []
door._ping_route_once = lambda p, m: (pings.append((p, str(m))), {"liveness": "alive"})[1]
alias_dry = json.loads(door.handle({"action": "run", "graph": alias_graph(),
                                    "dry_run": True}))
arows = alias_dry.get("routes")
check("two authored spellings of one resolved route echo ONE row",
      isinstance(arows, list) and len(arows) == 1
      and (arows[0].get("nodes") or []) == ["bare", "pref0"]
      and arows[0].get("resolved") == {"provider": "openai", "model": "m-1"},
      json.dumps(arows)[:400])
check("that one route was pinged exactly once", pings == [("openai", "m-1")], pings)
check("BOTH authored spellings survive the collapse (no coalescing loss)",
      isinstance(arows, list) and arows and arows[0].get("requested_variants") == [
          {"value": {"provider": "openai", "model": "m-1"}, "nodes": ["bare"]},
          {"value": {"provider": "openai", "model": "openai/m-1"}, "nodes": ["pref0"]}],
      json.dumps(arows)[:400])
same_dict(rebuild(arows) if isinstance(arows, list) else None,
          ungated_routes(alias_graph()),
          "alias row rebuilds the per-node dict byte-identically (both spellings)")
aval = door.act_validate({"graph": alias_graph()})
check("validate groups the alias pair too (liveness absent by design)",
      isinstance(aval.get("resolved_routes"), list) and len(aval["resolved_routes"]) == 1
      and (aval["resolved_routes"][0].get("nodes") or []) == ["bare", "pref0"],
      json.dumps(aval.get("resolved_routes"))[:400])
same_dict(rebuild(aval["resolved_routes"]) if isinstance(aval.get("resolved_routes"), list) else None,
          ungated_routes(alias_graph(), ping=False),
          "validate alias row rebuilds the per-node dict byte-identically (offline)")

# --- 6. the seat-default note is stated ONCE across distinct default rows --------
# A fully implicit node resolves to (None, None); a node naming the CONFIGURED
# default model resolves to (None, 'seat-default'). Two distinct un-pinnable rows,
# ONE identical explanation — printing the note twice is the same spam the row does
# across 13 nodes.
def default_pair_graph():
    return {"name": "defpair", "nodes": [
        {"id": "implicit", "type": "agent", "goal": "x"},
        {"id": "dflt", "type": "agent", "goal": "x", "model": "seat-default"},
    ]}


dpair = json.loads(door.handle({"action": "run", "graph": default_pair_graph(),
                                "dry_run": True}))
drows = dpair.get("routes") or []
stating = [r for r in drows if "note" in r]
referring = [r for r in drows if "note_ref" in r]
check("two distinct un-pinnable rows (the resolved models differ)",
      len(drows) == 2
      and {json.dumps(r.get("resolved"), sort_keys=True) for r in drows} ==
      {json.dumps({"provider": None, "model": None}, sort_keys=True),
       json.dumps({"provider": None, "model": "seat-default"}, sort_keys=True)},
      json.dumps(drows)[:400])
check("the ping-skipped text is stated exactly once in the echo",
      json.dumps(drows).count(NOTE) == 1, json.dumps(drows)[:400])
check("exactly one row states it and the other points at it",
      len(stating) == 1 and len(referring) == 1, json.dumps(drows)[:400])
check("note_ref names the stating row's own node id",
      len(stating) == 1 and len(referring) == 1
      and referring[0]["note_ref"] in stating[0].get("nodes", []), json.dumps(drows)[:400])
same_dict(rebuild(drows), ungated_routes(default_pair_graph()),
          "default-pair rows rebuild the per-node dict byte-identically (note recovered)")
_before = len(pings)
door.act_validate({"graph": default_pair_graph()})
check("validate stayed offline (no ping was issued)", len(pings) == _before, pings[_before:])

# --- 7. a REFUSED launch echoes the same grouped rows ---------------------------
# The hold named this as a gap: a mutation returning the UNGROUPED per-node dict on
# the refusal path passed the old test. Dead pins refuse the submit; the reply must
# still group, still name every failing node, and keep the dead-route evidence
# (verdict, note, retry_after_s) once per route.
door._ping_route_once = lambda p, m: {"liveness": "dead", "retry_after_s": 61}
ref = door.act_run({"graph": alias_graph(2, opt_out=False)})
check("refusal keeps its error", bool(ref.get("error")), ref.get("error"))
check("the refusal error names every failing node",
      "'bare'" in ref.get("error", "") and "'pref0'" in ref.get("error", "")
      and "'pref1'" in ref.get("error", ""), ref.get("error", ""))
rrows = ref.get("routes")
check("the refusal echo is grouped rows, one per resolved tuple (not a per-node dict)",
      isinstance(rrows, list) and len(rrows) == 1
      and (rrows[0].get("nodes") or []) == ["bare", "pref0", "pref1"],
      json.dumps(rrows)[:400])
check("dead verdict + retry_after_s ride the ROUTE once, not per node",
      isinstance(rrows, list) and rrows and rrows[0].get("liveness") == "dead"
      and json.dumps(rrows).count('"retry_after_s"') == 1
      and rrows[0].get("retry_after_s") == 61, json.dumps(rrows)[:400])
dead_ungated = ungated_routes(alias_graph(2, opt_out=False))
door._ping_route_once = lambda p, m: {"liveness": "alive"}
same_dict(rebuild(rrows) if isinstance(rrows, list) else None, dead_ungated,
          "refusal rows rebuild the per-node dict byte-identically (dead route)")

# --- 8. bytes follow distinct routes, not authored spellings --------------------
b_nine = len(json.dumps(json.loads(door.handle({"action": "run", "graph": alias_graph(8),
                                                "dry_run": True}))["routes"]))
check("9 spellings of one route still echo one row (near-constant bytes)",
      0 <= b_nine - len(json.dumps(arows)) <= 9 * 20, f"d9-d2={b_nine - len(json.dumps(arows))}")

print(f"\n{'ALL PASS' if not fails else f'{fails} FAIL'}")
sys.exit(1 if fails else 0)
