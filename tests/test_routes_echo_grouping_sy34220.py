#!/usr/bin/env python3
"""est-sy342.20: the run/validate routes echo GROUPS by resolved route.

Field evidence: a 17-node graph echoed ~7.5 KB at launch because `routes`
repeated one identical ~190-byte object per seat-default node (13 of them in
the field run), and `validate` echoed the same per-node table. The ask: one
row per distinct (provider, model, liveness) listing its node ids, the
seat-default note printed ONCE, pinned routes keeping their own liveness row
— echo size follows distinct routes, not node count, with zero information
loss.

RED-first contract: every node named exactly once across rows, rows equal the
distinct-route count, echo bytes stay near-constant when nodes are added to an
already-echoed route, and rebuilding the per-node dict from the rows is
byte-identical to the ungated pre-grouping dict. Hermetic (sandboxed HOME,
fake launcher, ping stubbed, runner spawn stubbed). Stdlib-only; PASS/FAIL
lines; exit 0 = green.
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
ALIASES = ("  aliases:\n    fable: anthropic/claude-fable-5.1\n    opus: anthropic/claude-opus-5-5\n"
           "    sol: openai-codex/gpt-6-sol\n")
(Path(tmp_dir.name) / "config.yaml").write_text("model:\n  default: qwen38-next\n" + ALIASES)
spec = importlib.util.spec_from_file_location("door_rtg", HERE / "__init__.py")
door = importlib.util.module_from_spec(spec); spec.loader.exec_module(door)
import wf_test_isolation as _iso71; _iso71.install(door)
door._ping_route_once = lambda p, m: {"liveness": "alive"}   # no network
_spawned = []
door._spawn_runner = lambda run: _spawned.append(run)


class Ctx:
    def get_config(self, k, d=None):
        return {"worker": "qwen38-next", "manager": "fable", "frontier": "sol"} if k == "models" else d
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
    """per-node dict rebuilt from grouped rows — the lossless property."""
    return {nid: {k: v for k, v in row.items() if k != "nodes"}
            for row in rows for nid in (row.get("nodes") or [])}


def ungated_routes(g):
    """the pre-grouping per-node dict the door computes internally."""
    g2 = copy.deepcopy(g)
    err, _models, routes = door._resolve_models(g2["nodes"])
    assert err is None, err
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
check("rows rebuild the per-node routes dict byte-identically (lossless)",
      json.dumps(rebuild(rows), sort_keys=True) == json.dumps(pernode, sort_keys=True),
      json.dumps({"got": rebuild(rows), "want": pernode}, sort_keys=True)[:600])

print(f"\n{'ALL PASS' if not fails else f'{fails} FAIL'}")
sys.exit(1 if fails else 0)
