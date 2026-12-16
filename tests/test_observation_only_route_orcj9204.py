#!/usr/bin/env python3
"""est-orcj9.204 — observation-only remediation-template submit must not require
mutation-route availability.

2026-10-30: the observation-only submit was refused before any run because the
diagnose and gated-fix nodes pinned Anthropic and both answered 429, even though
the PARK review needed fix_commands=[] (no mutation). The local workaround was a
hand-cut diagnosis-only graph.

Law pinned here:
  O1  a `params` tune `mode` with `where: {param: mode, in: [remediate]}` on the
      mutation gate prunes the mutation lane (cascade) at the door BEFORE route
      resolution. With mode=observe the pinned dead mutation route is never
      resolved or pinged and the run submits.
  O2  the observation-only run's committed graph carries only the diagnosis /
      read-only branch; its routes echo never names the dead mutation node.
  O3  the same graph with mode=remediate (and the default, which stays
      remediation) stays FAIL-CLOSED on the now-reachable pinned dead mutation
      node: route_unavailable at submit, nothing spawned, mutation route pinged.
  O4  route intent also skips `where`-pruned nodes: an unroutable provider pin
      on an unreachable mutation branch cannot refuse an observation-only
      submit, while the same pin on a kept branch still refuses.
Stdlib only; the core seam is stubbed; no network.
"""
import atexit, copy, importlib, json, os, sys, tempfile, types
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE / "tests"))
tmp_dir = tempfile.TemporaryDirectory(prefix=".tmp-obs204-", dir=HERE / "tests")
atexit.register(tmp_dir.cleanup)
os.environ["HERMES_HOME"] = tmp_dir.name
os.environ["WF_RUNS_ROOT"] = str(Path(tmp_dir.name) / "workflows")
os.environ["HERMES_WF_HERMES_BIN"] = "offline"

_fake_agent = types.ModuleType("agent"); _fake_agent.__path__ = []
_fake_ru = types.ModuleType("agent.retry_utils")
_fake_ru.parse_retry_after_seconds = lambda x: None
sys.modules["agent"] = _fake_agent
sys.modules["agent.retry_utils"] = _fake_ru

door = importlib.import_module("__init__")
import wf_test_isolation as _iso
_iso.install(door)
door._CTX = None
door._seat_model_cfg = lambda: {"default": "seat-default", "aliases": {}}
door._seat_aliases = lambda: []
door._seat_default = lambda: "seat-default"
_spawned = []
door._spawn_runner = lambda r: _spawned.append(r.name)

fails = 0

def check(label, cond, detail=""):
    global fails
    print(("PASS " if cond else "FAIL ") + label
          + (f"  {str(detail)[:400]}" if detail and not cond else ""))
    fails += 0 if cond else 1

PINGS = []

def set_ping(dead_models=()):
    """Ping fake: dead_models raise HTTP 429, every other route answers alive."""
    PINGS.clear()

    class HTTP429(Exception):
        pass

    def call_llm(task=None, provider=None, model=None, messages=None, max_tokens=None,
                 timeout=None, route_info=None, **kw):
        p, m = str(provider or ""), str(model or "")
        PINGS.append((p, m))
        if route_info is not None:
            route_info.update({"provider": p, "model": m})
        if m in dead_models:
            raise HTTP429("Error code: 429 - rate limited")
        return "pong"

    door._import_call_llm = lambda: call_llm
    door._provider_listing = lambda p: [m for (pp, m) in PINGS if pp == p] or None


OBSERVE_GRAPH = {
    "name": "remediation-observe-probe",
    "params": {
        "mode": {
            "kind": "tune",
            "domain": ["observe", "remediate"],
            "default": "remediate",
        }
    },
    "nodes": [
        {"id": "diagnose", "type": "agent", "goal": "read-only diagnosis",
         "provider": "openai", "model": "live-1"},
        {"id": "needs_fix", "type": "gate", "after": ["diagnose"],
         "when": "out.diagnose.fix_commands", "on_skip": "prune",
         "where": {"param": "mode", "in": ["remediate"]},
         "wait": {"wait_s": 1}},
        {"id": "fix", "type": "agent", "after": ["needs_fix"], "goal": "mutate",
         "provider": "openai", "model": "dead-1"},
        {"id": "verify", "type": "agent", "after": ["fix"], "goal": "verify mutation",
         "provider": "openai", "model": "dead-2"},
        {"id": "recovered_verify", "type": "agent", "after": ["diagnose"],
         "when": "not out.diagnose.fix_commands", "goal": "read-only recovery proof",
         "provider": "openai", "model": "live-1"},
    ],
}

def route_nodes(res):
    routes = res.get("routes") or []
    ids = set()
    if isinstance(routes, list):
        for r in routes:
            ids.update(r.get("nodes") or [])
    return ids

# ---- unit: the prune mirror used by route intent --------------------------------
pruned_obs = door._where_pruned_ids(OBSERVE_GRAPH, {"mode": "observe"})
pruned_rem = door._where_pruned_ids(OBSERVE_GRAPH, {"mode": "remediate"})
check("where bridge prunes mutation gate + descendants for mode=observe",
      {"needs_fix", "fix", "verify"} <= set(pruned_obs)
      and "diagnose" not in pruned_obs and "recovered_verify" not in pruned_obs,
      sorted(pruned_obs))
check("where bridge keeps everything for mode=remediate", not pruned_rem,
      sorted(pruned_rem))

# ---- O1/O2: observation-only submit ignores dead pinned mutation routes ---------
set_ping(dead_models={"dead-1", "dead-2"})
spawn_before = len(_spawned)
out = door.act_run({"graph": copy.deepcopy(OBSERVE_GRAPH),
                    "run_context": {"mode": "observe"}})
check("observe: submits despite dead pinned mutation branch",
      out.get("run_id") and not out.get("error"), out)
check("observe: diagnosis route pinged, mutation routes NEVER pinged",
      ("openai", "live-1") in PINGS
      and ("openai", "dead-1") not in PINGS
      and ("openai", "dead-2") not in PINGS, PINGS)
check("observe: exactly the read-only branch survives",
      route_nodes(out) == {"diagnose", "recovered_verify"},
      route_nodes(out))
check("observe: spawned once, mutation nodes pruned from committed graph",
      len(_spawned) == spawn_before + 1, _spawned)
rid = out.get("run_id")
if rid:
    rdir = Path(tmp_dir.name) / "workflows" / rid
    gj = json.loads((rdir / "graph.json").read_text())
    ids = [n["id"] for n in gj.get("nodes", [])]
    check("observe: graph.json carries no mutation node and no where seam",
          ids == ["diagnose", "recovered_verify"]
          and all("where" not in n for n in gj["nodes"]), ids)
    rj = json.loads((rdir / "run.json").read_text())
    check("observe: run.json binding stamps effective mode=observe",
          (rj.get("binding") or {}).get("params") == {"mode": "observe"},
          rj.get("binding"))

# ---- O3a: reachable mutation branch stays fail-closed (mode=remediate) ----------
set_ping(dead_models={"dead-1", "dead-2"})
spawn_before = len(_spawned)
out = door.act_run({"graph": copy.deepcopy(OBSERVE_GRAPH),
                    "run_context": {"mode": "remediate"}})
check("remediate: dead pinned mutation route refused fail-closed",
      "route_unavailable at submit" in (out.get("error") or "")
      and "'fix'" in (out.get("error") or "")
      and "openai/dead-1" in (out.get("error") or ""), out)
check("remediate: mutation route was pinged and nothing spawned",
      ("openai", "dead-1") in PINGS and len(_spawned) == spawn_before,
      {"pings": PINGS, "spawned": _spawned})

# ---- O3b: default remains remediation, fail-closed ------------------------------
set_ping(dead_models={"dead-1", "dead-2"})
spawn_before = len(_spawned)
out = door.act_run({"graph": copy.deepcopy(OBSERVE_GRAPH)})
check("default (no mode binding) keeps remediation path and fails closed",
      "route_unavailable at submit" in (out.get("error") or "")
      and "'fix'" in (out.get("error") or "")
      and len(_spawned) == spawn_before, out)

# ---- O4: route intent skips where-pruned nodes' provider claims -----------------
# Build a seat surface that WOULD refuse provider 'nowhere' if measured.
saved = (door._seat_provider_ids, door._configured_provider_ids,
         door._credentialed_provider_catalog)
try:
    door._seat_provider_ids = lambda *a, **k: {"openai"}
    door._configured_provider_ids = lambda: {"openai"}
    door._credentialed_provider_catalog = lambda: (
        {"openai"}, set(), {"source": "test", "as_of": "2026-12-16T00:00:00Z"})
    unroutable = copy.deepcopy(OBSERVE_GRAPH)
    for n in unroutable["nodes"]:
        if n["id"] == "fix":
            n["provider"] = "nowhere"
    obs_rows = door._route_intent_rows(
        unroutable, skip=door._where_pruned_ids(unroutable, {"mode": "observe"}))
    rem_rows = door._route_intent_rows(
        unroutable, skip=door._where_pruned_ids(unroutable, {"mode": "remediate"}))
    check("route intent ignores unroutable provider pin on pruned mutation branch",
          not obs_rows, obs_rows)
    check("route intent still refuses unroutable provider pin on reachable branch",
          any(r.get("field") == "provider" and "nowhere" in r.get("msg", "")
              for r in rem_rows), rem_rows)
finally:
    (door._seat_provider_ids, door._configured_provider_ids,
     door._credentialed_provider_catalog) = saved

# ---- O5: malformed where shapes fall through to the validator, never TypeError ----
bad_where = copy.deepcopy(OBSERVE_GRAPH)
bad_where["nodes"][1]["where"] = {"param": ["mode"], "in": ["observe"]}
check("malformed where param list is left to validation, not raised",
      door._where_pruned_ids(bad_where, {"mode": "observe"}) == frozenset())
bad_where["nodes"][1]["where"] = {"param": "mode", "in": None}
check("malformed where in:null is left to validation, not raised",
      door._where_pruned_ids(bad_where, {"mode": "observe"}) == frozenset())
set_ping(dead_models={"dead-1", "dead-2"})
spawn_before = len(_spawned)
bad_where["nodes"][1]["where"] = {"param": ["mode"], "in": ["observe"]}
out = door.act_run({"graph": bad_where, "run_context": {"mode": "observe"}})
check("act_run returns a structured refusal for malformed where",
      bool(out.get("error")) and "trace" not in out
      and len(_spawned) == spawn_before, out)

print("FAILS", fails)
sys.exit(1 if fails else 0)
