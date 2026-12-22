#!/usr/bin/env python3
"""#25 — fail-closed pinned routes, default ON.

fb-fix-9c575645: nodes pinned openai-codex/fixture-reasoning-v1-900k while the submit ping had
ALREADY reported "ping answered by a different route (fallback ladder)" — and the
door spawned anyway; three whole nodes silently billed the seat's fallback.
The 1.0.14 served-model stamp caught it post-hoc; this test pins the GATE:
  * dead pin + require_route true (default on pinned nodes) -> launch REFUSED
  * fallback-ladder surprise on a pin                  -> launch REFUSED
  * require_route:false                                 -> the OLD warn-and-surface
    contract (annotated, launched) — the opt-out is byte-the-old-behavior
  * unknown from INFRA absence (core not importable)    -> launches (no false block)
  * alive pin                                           -> launches + bakes
    route_verified, and the runner's commit hold fails a mismatched served_model
    (route_unavailable) while a matching / unknown served_model passes.
Stdlib only; the core seam is stubbed; no network.
"""
import importlib, atexit, json, os, sys, tempfile, types
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(HERE))
tmp_dir = tempfile.TemporaryDirectory(prefix=".tmp-reqroute25-", dir=HERE / "tests")
atexit.register(tmp_dir.cleanup)
# #71: HERMES_HOME alone does NOT sandbox the shelf — the context-local home
# override outranks the env in lane processes; WF_RUNS_ROOT is checked first and
# pins runs/library wherever the door resolves. Without it, saves pollute prod.
os.environ["HERMES_HOME"] = tmp_dir.name
os.environ["WF_RUNS_ROOT"] = str(Path(os.environ["HERMES_HOME"]) / "workflows")  # est-2ek.1.762 pin: HERMES_HOME alone is not a sandbox
os.environ["WF_RUNS_ROOT"] = str(Path(tmp_dir.name) / "workflows")
os.environ["HERMES_WF_HERMES_BIN"] = "offline"

_fake_agent = types.ModuleType("agent"); _fake_agent.__path__ = []
_fake_ru = types.ModuleType("agent.retry_utils")
_fake_ru.parse_retry_after_seconds = lambda x: None
sys.modules["agent"] = _fake_agent
sys.modules["agent.retry_utils"] = _fake_ru

door = importlib.import_module("__init__")
import wf_test_isolation as _iso71; _iso71.install(door)  # #71 r5: pin settings.runs_root alongside WF_RUNS_ROOT
door._CTX = None
door._seat_model_cfg = lambda: {"default": "seat-default", "aliases": {}}
door._seat_aliases = lambda: []
door._seat_default = lambda: "seat-default"
_spawned = []
door._spawn_runner = lambda r: _spawned.append(r.name)

fails = 0
def check(label, cond, detail=""):
    global fails
    print(("PASS " if cond else "FAIL ") + label + (f"  {detail}" if detail and not cond else ""))
    fails += 0 if cond else 1

SERVED25 = []

def set_ping(behavior):
    if behavior is None:
        door._import_call_llm = lambda: (_ for _ in ()).throw(ImportError("No module named 'agent'"))
        return
    def call_llm(task=None, provider=None, model=None, messages=None, max_tokens=None,
                 timeout=None, route_info=None, **kw):
        if route_info is not None:
            route_info.update(behavior.get("record", {"provider": str(provider or ""), "model": str(model or "")}))
        SERVED25.append((str(provider or ""), str((route_info or {}).get("model") or "")))
        exc = behavior.get("raise_")
        if exc is not None:
            raise exc
        return "pong"
    door._import_call_llm = lambda: call_llm
    # est-sy342.3: echo alone is not alive — the fake endpoint's catalog serves exactly
    # the models it answered with (the echo-only TRAP itself is pinned in
    # test_alias_provider_inheritance.py section 7).
    door._provider_listing = lambda p: [m for (pp, m) in SERVED25 if pp == p] or None

class HTTP429(Exception): pass

def pinned_graph(**extra):
    n = {"id": "a", "type": "agent", "goal": "x", "provider": "openai", "model": "m-1"}
    n.update(extra)
    return {"name": "p25", "nodes": [n]}

def rrow(routes, nid):
    """est-sy342.20: the run echo groups by resolved route — one row per distinct
    route listing its `nodes`."""
    if isinstance(routes, dict):
        return routes.get(nid) or {}
    return next((r for r in routes or [] if nid in (r.get("nodes") or [])), {})

# ---- 1. DEAD pin, default (no require_route key at all) -> REFUSE -------------------
set_ping({"raise_": HTTP429("Error code: 429 - rate limited")})
out = door.act_run({"graph": pinned_graph()})
check("dead pin: launch refused, error names the node and the route",
      "error" in out and "'a'" in out.get("error", "") and "openai/m-1" in out.get("error", "")
      and "route_unavailable at submit" in out.get("error", ""), out)
check("dead pin: NOTHING spawned", len(_spawned) == 0, _spawned)

# ---- 2. fallback-ladder surprise on a pin -> REFUSE (the fb-fix-9c575645 shape) ----
set_ping({"record": {"provider": "fallback_chain[0](other)", "model": "qwen-fallback"}})
out = door.act_run({"graph": pinned_graph()})
check("fallback-ladder surprise: launch refused",
      "error" in out and "FALLBACK LADDER" in out.get("error", ""), out)
check("surprise: nothing spawned", len(_spawned) == 0, _spawned)

# ---- 3. opt-out: the OLD warn-and-surface contract, verbatim ------------------------
set_ping({"raise_": HTTP429("Error code: 429 - rate limited")})
n_before = len(_spawned)
out = door.act_run({"graph": pinned_graph(require_route=False)})
check("require_route:false + dead: launches, annotated dead, hint rides",
      out.get("run_id") and rrow(out.get("routes"), "a")["liveness"] == "dead"
      and len(_spawned) == n_before + 1, out)
n_before = len(_spawned)
set_ping({"record": {"provider": "fallback_chain[0](other)", "model": "qwen-fallback"}})
out = door.act_run({"graph": pinned_graph(require_route=False)})
check("require_route:false + surprise: launches, unknown+not-counted",
      out.get("run_id") and rrow(out.get("routes"), "a")["liveness"] == "unknown"
      and "not counted as alive" in rrow(out.get("routes"), "a").get("note", ""), out)

# ---- 4. INFRA absence never false-blocks: core not importable -> unknown -> LAUNCH -
set_ping(None)
n_before = len(_spawned)
out = door.act_run({"graph": pinned_graph()})
check("core not importable: unknown -> launches anyway (no false block)",
      out.get("run_id") and rrow(out.get("routes"), "a")["liveness"] == "unknown"
      and len(_spawned) == n_before + 1, out)

# ---- 5. unpinned node: nothing to hold, ever ---------------------------------------
set_ping({"raise_": HTTP429("Error code: 429 - nope")})
out = door.act_run({"graph": {"name": "u", "nodes": [{"id": "a", "type": "agent", "goal": "x"}]}})
check("unpinned node: launches (no pin, no hold)", bool(out.get("run_id")), out)

# ---- 6. graph defaults.require_route:false opts the whole graph in to the ladder ---
_g = pinned_graph()
_g["defaults"] = {"require_route": False}
out = door.act_run({"graph": _g})
check("defaults.require_route:false respected", bool(out.get("run_id")), out)

# ---- 7. boolean-only validation ------------------------------------------------------
out = door.act_run({"graph": pinned_graph(require_route="yes-please")})
check("require_route must be boolean (rejected pre-write)",
      "error" in out and "boolean" in json.dumps(out), out)
out = door.act_run({"graph": dict(pinned_graph(), defaults={"require_route": "sure"})})
check("defaults.require_route must be boolean",
      "error" in out and "boolean" in json.dumps(out), out)

# ---- 8. alive pin: launches + bakes route_verified into graph.json -------------------
# #709: the creation-override face (-m/--provider) strips at the spawn funnel on
# every host, so an alive-proved pin expresses itself through the PROFILE face.
# The door's profile law applies: the seat dir + consent file must exist.
set_ping({})
_prof = Path(os.environ["HERMES_HOME"]) / "profiles" / "rr25"
_prof.mkdir(parents=True, exist_ok=True)
(_prof / "config.yaml").write_text("model:\n  default: fake-default\n")
(_prof / "workflow_team.json").write_text(json.dumps({"accept_from": ["default"]}))
out = door.act_run({"graph": pinned_graph(profile="rr25")})
rid = out.get("run_id")
check("alive pin launches", bool(rid), out)
if rid:
    gj = json.loads((Path(os.environ["HERMES_HOME"]) / "workflows" / rid / "graph.json").read_text())
    check("alive proof baked: route_verified=openai/m-1",
          gj["nodes"][0].get("route_verified") == "openai/m-1", gj["nodes"][0])
    # F1 REGRESSION (deep review, reproduced): the runner re-validates the committed
    # graph.json with wfcommon.validate_graph — the door bakes route_verified AFTER
    # its own validation, so the key MUST live in AGENT_KEYS or every alive-proved
    # run dies at runner start with `unknown key` (zero nodes run).
    import wfcommon as wc
    errs = wc.validate_graph(gj["nodes"])
    check("baked graph.json passes the RUNNER validator (F1)", not errs, str(errs))
    # F1 (deep review): the validator call alone is not the real path — run the
    # ACTUAL runner (wf.py main) on the baked graph.json with the fake child, the
    # way production spawns it. Without route_verified in AGENT_KEYS this dies at
    # runner start: runner_exit "crashed: graph invalid", zero nodes run.
    import shutil, subprocess
    fake = Path(os.environ["HERMES_HOME"]) / "fake-rr25"
    shutil.copy(HERE / "tests" / "fake_hermes.py", fake)
    os.chmod(fake, 0o755)
    rdir = Path(os.environ["HERMES_HOME"]) / "workflows" / rid
    (rdir / "run.json").write_text(json.dumps(
        {"hermes_bin": str(fake), "concurrency": 1, "node_timeout": 60}))
    flog = Path(os.environ["HERMES_HOME"]) / "f1-runner.log"
    pr = subprocess.run([sys.executable, str(HERE / "wf.py"), "run", str(rdir)],
                        env=dict(os.environ, HERMES_HOME=os.environ["HERMES_HOME"],
                                 FAKE_LOG=str(flog)),
                        capture_output=True, text=True, timeout=120)
    rec = json.loads((rdir / "nodes" / "a.json").read_text())
    check("F1 real runner: baked graph launches, node DONE (no 'crashed: graph invalid')",
          rec.get("status") == "done" and "WORKFLOW_DONE" in pr.stdout,
          f"status={rec.get('status')} err={rec.get('error')} stdout={pr.stdout[:200]}")
    # the proof is still not writable BY AN AUTHOR through the door: pre-validation
    # the door strips it (_resolve_models pops it), so a resubmit can't forge it.
    forged = pinned_graph()
    forged["nodes"][0]["route_verified"] = "evil/route"
    forged["nodes"][0]["require_route"] = False
    set_ping({"raise_": HTTP429("Error code: 429 - rate limited")})
    out_f = door.act_run({"graph": forged})
    if out_f.get("run_id"):
        gj_f = json.loads((Path(os.environ["HERMES_HOME"]) / "workflows" / out_f["run_id"] / "graph.json").read_text())
        check("author-forged route_verified is dropped, never trusted",
              gj_f["nodes"][0].get("route_verified") is None, gj_f["nodes"][0])
    else:
        check("author-forged route_verified resubmit still accepted (launches)", False, out_f)
    set_ping({})

# ---- 9. the runner commit hold: served mismatch CHALLENGES the committed record ------
import wf as wfmod
class Meta(dict): pass
meta = Meta({"_run": Path(tmp_dir.name)})
PROOF = {"model": "fixture-reasoning-v1-900k", "provider": "openai-codex",
         "route_verified": "openai-codex/fixture-reasoning-v1-900k"}
# mismatch: door proved openai/m-1, row says the fallback served it. est-orcj9.290:
# the post-completion challenge keeps the completed record DONE and stamps the
# note (the old terminalization threw artifact-backed work away); the legs below
# ride their own def copies so no check can starve a sibling of its proof.
r = {"status": "done", "served_model": "fixture-worker"}
out2 = wfmod._route_hold(dict(r), dict(PROOF))
check("commit hold: fallback served despite alive-proof -> challenged, record kept DONE",
      out2.get("status") == "done"
      and "route_unavailable: node billed 'fixture-worker'" in (out2.get("route_challenge") or "")
      and "error_class" not in out2, out2)
check("commit hold: the record NEVER carries node_def (golden-solo leak guard)",
      "node_def" not in out2, out2)
# match (literal). est-orcj9.290 B3: under the commit-with-note posture a
# challenge ALSO leaves status done — a positive check must pin the ABSENCE of
# the note, and ride its own def copy so no sibling check can feed it.
_o3 = wfmod._route_hold({"status": "done", "served_model": "fixture-reasoning-v1-900k"}, dict(PROOF))
check("commit hold: matching served_model passes",
      _o3["status"] == "done" and "route_challenge" not in _o3, _o3)
# match (provider/model form recorded by core)
_o4 = wfmod._route_hold({"status": "done", "served_model": "openai-codex/fixture-reasoning-v1-900k"}, dict(PROOF))
check("commit hold: provider-qualified served matches",
      _o4["status"] == "done" and "route_challenge" not in _o4, _o4)
# unknown served (no row): never counted
check("commit hold: unknown served passes (never invents known)",
      wfmod._route_hold({"status": "done", "served_model": None}, PROOF)["status"] == "done")
# no proof key: legacy runs byte-behave (no hold)
check("commit hold: no route_verified -> no hold (legacy identity)",
      wfmod._route_hold({"status": "done", "served_model": "whatever"},
                        {"model": "m-1"})["status"] == "done")
# alias match via seat config
seat = Path(tmp_dir.name) / "seatA"; seat.mkdir(exist_ok=True)
(seat / "config.yaml").write_text("model:\n  aliases:\n    sample: openai-codex/fixture-reasoning-v1-900k\n")
class FRResult(dict):
    def get(self, k, d=None):
        return str(seat) if k == "profile_home" else dict.get(self, k, d)
out5 = wfmod._route_hold(FRResult({"status": "done", "served_model": "sample"}),
                         {"model": "sample", "route_verified": "openai-codex/fixture-reasoning-v1-900k"})
check("commit hold: alias that resolves to the verified route passes",
      out5.get("status") == "done" and "route_challenge" not in out5, out5)

# ---- 10. gate/echo nodes are never gated --------------------------------------------
set_ping({"raise_": HTTP429("Error code: 429 - nope")})
out = door.act_run({"graph": {"name": "g", "nodes": [
    {"id": "a", "type": "agent", "goal": "x"},
    {"id": "g1", "type": "gate", "after": ["a"], "question": "?", "options": ["y"]},
    {"id": "e1", "type": "echo", "after": ["g1"], "output": {}}]}})
check("gate/echo never route-gated", bool(out.get("run_id")), out)

# ---- 11. (A3) policy keys never participate in def_hash / frozen replay -------------
# The door bakes route_verified into graph.json AFTER validation, so the runner's
# efp sees the baked node; and an amend that flips defaults.require_route re-bakes
# the key into every agent node. Both MUST NOT change def_hash or the replay-skip
# law would re-run every committed node.
import wfcommon as wc2
base = {"id": "a", "type": "agent", "goal": "x", "model": "m-1", "provider": "openai"}
h0 = wc2.def_hash(base)
h1 = wc2.def_hash({**base, "route_verified": "openai/m-1"})
h2 = wc2.def_hash({**base, "require_route": False})
check("def_hash ignores route_verified (A3)", h0 == h1, f"{h0} vs {h1}")
check("def_hash ignores require_route (A3)", h0 == h2, f"{h0} vs {h2}")
check("def_hash still sees real work changes",
      wc2.def_hash({**base, "goal": "y"}) != h0)

# (F2) an alive-proved, tier-pinned committed node re-submitted VERBATIM still
# un-bakes (keeps its committed literal, re-resolves the tier) — the proof
# annotation must not disable the idempotence branch.
set_ping({})
out = door.act_run({"graph": {
    "name": "f2re", "nodes": [
        {"id": "a", "type": "agent", "goal": "x", "tier": "worker",
         "model": "fixture-worker", "provider": "openai",
         "route_verified": "openai/fixture-worker"}]}})
check("F2: verbatim committed def WITH proof still accepted",
      "error" not in out, out)

print("ALL PASS" if fails == 0 else f"FAILURES: {fails}")
sys.exit(0 if fails == 0 else 1)
