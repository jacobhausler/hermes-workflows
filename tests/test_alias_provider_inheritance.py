"""est-sy342.3: a tier/seat-alias whose target names a provider must beat a
defaults-INHERITED provider, and an echo-only ping match can never yield 'alive'.

Field shape (run 20261205-121846-bugfix-poll-storm): defaults.provider=haus-...
+ node model 'frontier', seat chain frontier -> sol -> openai-codex/gpt-6.2-sol.
At base the resolver kept provider=haus-.../model=sol (the bake was gated on
`not provider`, the est-55z04 expansion on `not tier`), the sglang-style endpoint
answered the echo, liveness read 'alive', and the judge would have silently run
the wrong model. Stdlib only, no network (core seams stubbed).
"""
import importlib, atexit, os, sys, tempfile, types
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(HERE))
tmp_dir = tempfile.TemporaryDirectory(prefix=".tmp-aliasinh-", dir=HERE / "tests")
atexit.register(tmp_dir.cleanup)
tmp = tmp_dir.name
os.environ["HERMES_HOME"] = tmp
os.environ.setdefault("WF_RUNS_ROOT", str(Path(tmp) / "workflows"))
door = importlib.import_module("__init__")
import wf_test_isolation as _iso71; _iso71.install(door)

fails = 0
def check(label, cond, detail=""):
    global fails
    print(("PASS " if cond else "FAIL ") + label + (f"  -- {detail}" if detail and not cond else ""))
    fails += 0 if cond else 1

class Ctx:
    def __init__(self, tiers): self.t = tiers
    def get_config(self, k, d=None): return self.t if k == "models" else d

# seat config mirroring the field seat: a two-hop tier (frontier -> sol ->
# openai-codex/gpt-6.2-sol), a one-hop prefixed tier (judge2 -> openai-codex/
# gpt-6-luna), and a bare alias target (plain -> plainmodel).
door._CTX = Ctx({"frontier": "sol", "judge2": "openai-codex/gpt-6-luna"})
door._seat_model_cfg = lambda: {"default": "seat-default", "aliases": {
    "sol": "openai-codex/gpt-6.2-sol", "plain": "plainmodel"}}
pinged = []
_REAL_PING = door._ping_route_once   # kept for the liveness-law section below
door._ping_route_once = lambda p, m: (pinged.append((p, m)), {"liveness": "alive"})[1]

DEF = "inherited-prov"   # the graph's defaults.provider (the field's haus-...)

def folded(node):
    # defaults.provider requires a non-empty defaults.model (validator law); the
    # test node names its own model, so only the provider bakes into it.
    g = door._common.apply_graph_defaults(
        {"defaults": {"provider": DEF, "model": "seat-default"}, "nodes": [node]})
    return g["nodes"], (g.get("defaults") or {}).get("provider")

def resolve(nodes, **kw):
    """RED-shape guard: at base the kwarg does not exist — report a FAIL line, not
    a traceback, so the red names the missing law."""
    try:
        return door._resolve_models(nodes, **kw)
    except TypeError as e:
        check(f"_resolve_models accepts {sorted(kw)}", False, repr(e))
        return "TYPEERROR", {}, {}

# ---- 1. two-hop tier under an inherited provider: the target's provider wins --
nodes, dp = folded({"id": "a", "type": "agent", "goal": "x", "model": "frontier"})
err, table, routes = resolve(nodes, default_provider=dp)
check("two-hop tier resolves without error", err is None, err)
check("node def provider is the TARGET's provider (override baked)",
      nodes[0].get("provider") == "openai-codex", nodes[0])
check("node def keeps the tier target (alias) verbatim",
      nodes[0].get("model") == "sol", nodes[0])
res = (routes or {}).get("a", {}).get("resolved", {})
check("routes.resolved speaks the chain-end route",
      res == {"provider": "openai-codex", "model": "gpt-6.2-sol"}, res)
req = (routes or {}).get("a", {}).get("requested", {})
check("routes.requested keeps the author byte + inherited provider",
      req == {"provider": DEF, "model": "frontier"}, req)
ov = (routes or {}).get("a", {}).get("provider_override")
check("routes notes the override (from, to, named_by)",
      ov == {"from": DEF, "to": "openai-codex", "named_by": "frontier"}, ov)
check("models table shows the overridden route",
      table.get("a") == "openai-codex/sol  (frontier)", table)
pinged.clear()
door._route_liveness_ping(routes or {})
check("the ping is handed the chain-end route, not the phantom",
      pinged == [("openai-codex", "gpt-6.2-sol")], pinged)

# ---- 2. one-hop PREFIXED tier target under an inherited provider: split+bake ---
nodes, dp = folded({"id": "b", "type": "agent", "goal": "x", "model": "judge2"})
err, table, routes = resolve(nodes, default_provider=dp)
check("prefixed-tier resolves without error", err is None, err)
check("def provider overridden to the named provider", nodes[0].get("provider") == "openai-codex", nodes[0])
check("redundant prefix stripped from the def model", nodes[0].get("model") == "gpt-6-luna", nodes[0])
check("resolved route is the prefixed target",
      (routes or {}).get("b", {}).get("resolved")
      == {"provider": "openai-codex", "model": "gpt-6-luna"}, routes)
check("override noted", (routes or {}).get("b", {}).get("provider_override")
      == {"from": DEF, "to": "openai-codex", "named_by": "judge2"}, routes)

# ---- 3. direct seat alias under an inherited provider ---------------------------
nodes, dp = folded({"id": "c", "type": "agent", "goal": "x", "model": "sol"})
err, table, routes = resolve(nodes, default_provider=dp)
check("alias resolves without error", err is None, err)
check("def provider overridden; alias verbatim",
      nodes[0].get("provider") == "openai-codex" and nodes[0].get("model") == "sol", nodes[0])
check("resolved speaks the alias target",
      (routes or {}).get("c", {}).get("resolved")
      == {"provider": "openai-codex", "model": "gpt-6.2-sol"}, routes)

# ---- 4. author-node provider EQUAL to the target's: expands, no override -------
nodes = [{"id": "d", "type": "agent", "goal": "x", "provider": "openai-codex", "model": "frontier"}]
err, table, routes = resolve(nodes, default_provider=DEF)
check("author-pin same provider: tier expansion reaches the chain end",
      (routes or {}).get("d", {}).get("resolved")
      == {"provider": "openai-codex", "model": "gpt-6.2-sol"}, routes)
check("same-provider needs no override note",
      "provider_override" not in (routes or {}).get("d", {}), routes)

# ---- 5. author-node provider FOREIGN to the alias target: no guessing (55z04) --
nodes = [{"id": "e", "type": "agent", "goal": "x", "provider": "other-prov", "model": "sol"}]
err, table, routes = resolve(nodes, default_provider=DEF)
check("author pin untouched; alias verbatim (no guessing)",
      nodes[0].get("provider") == "other-prov" and nodes[0].get("model") == "sol", nodes[0])
check("resolved keeps the pinned route verbatim",
      (routes or {}).get("e", {}).get("resolved")
      == {"provider": "other-prov", "model": "sol"}, routes)
check("no override noted on the author-pin conflict",
      "provider_override" not in (routes or {}).get("e", {}), routes)

# ---- 6. no provider anywhere: byte-identical to the legacy bake ----------------
nodes = [{"id": "f", "type": "agent", "goal": "x", "model": "frontier"}]
err, table, routes = door._resolve_models(nodes)
check("provider-less tier unchanged: target verbatim, no provider baked",
      nodes[0].get("model") == "sol" and "provider" not in nodes[0], nodes[0])
check("provider-less resolved unchanged (one hop, provider None)",
      (routes or {}).get("f", {}).get("resolved") == {"provider": None, "model": "sol"}, routes)
check("provider-less display unchanged", table.get("f") == "sol  (frontier)", table)

# ---- 7. the ping law: an echo-only match cannot be 'alive' ---------------------
door._ping_route_once = _REAL_PING  # the capture stub above is for the resolver legs only
_fake_agent = types.ModuleType("agent"); _fake_agent.__path__ = []
sys.modules.setdefault("agent", _fake_agent)

class EchoOk:
    """call_llm double that records the REQUEST labels back (what a name-ignoring
    endpoint's route_info echo always satisfies)."""
    def __enter__(self):
        self.prev = getattr(door, "_import_call_llm", None)
        def call_llm(task=None, provider=None, model=None, messages=None, max_tokens=None,
                     timeout=None, route_info=None, **kw):
            if route_info is not None:
                route_info.update({"provider": str(provider or ""), "model": str(model or "")})
            return "pong"
        door._import_call_llm = lambda: call_llm
        return self
    def __exit__(self, *a):
        door._import_call_llm = self.prev

listings = {}
door._provider_listing = lambda p: listings.get(p)
with EchoOk():
    listings["strict-prov"] = ["m-1", "m-2"]
    ann = door._ping_route_once("strict-prov", "m-1")
    check("catalog admits the model -> alive", ann.get("liveness") == "alive", ann)
    ann = door._ping_route_once("strict-prov", "sol")
    check("catalog omits the echoed model -> NOT alive (unknown + note)",
          ann.get("liveness") == "unknown" and "catalog" in str(ann.get("note", "")), ann)
    listings.pop("strict-prov", None)
    ann = door._ping_route_once("no-catalog-prov", "sol")
    check("no catalog to compare -> NOT alive (unknown)",
          ann.get("liveness") == "unknown" and "catalog" in str(ann.get("note", "")), ann)
    listings["strict-prov"] = ["m-1", "m-2"]

print(f"{'FAILED' if fails else 'OK'}: {fails} failure(s)")
sys.exit(1 if fails else 0)
