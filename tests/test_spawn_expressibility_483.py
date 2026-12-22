#!/usr/bin/env python3
"""hermes-workflows#483 (est-8cs1o): a node whose pinned provider/model CANNOT be
expressed in the spawn argv must refuse BEFORE the child starts, never spawn bare,
silently serve the seat default, and die post-work at the _route_hold billing gate.

est-2fdpl TRUTH-REWRITE: the est-yq2xq funnel strip of the creation overrides
(-m/--provider) is DELETED — the gateway ships the session.create flag-freeze,
so an authored pin RIDES the launch argv and both faces are expressible (the
creation-override face and the PROFILE face). The guard is judged on the FINAL
argv at the call site: what the builder carries, the door honors; what it does
not, the door refuses typed (the loud-drop law — a refusal, never a silent
seat-default billing). An unpinned node is auto-route by contract; nothing is
dropped silently anywhere in the funnel (SLIM-30 WP-13 + est-2fdpl: no journal
exists because no drop exists).

Law pinned:
  E1  provider/model pin, no profile: the authored pairs RIDE argv — the child
      spawns and the seat stub bills the PIN. RED under the strip era.
  E2  the door is argv-honest both directions: argv carrying the pairs admits
      (returns None); a bare argv with an enforced pin refuses and names the
      exact gaps (model, provider) — the law E1's byte-identical spawn rides on.
  E3  require_route: false ON THE NODE with a bare argv: runs unrefused
      (author accepted fallback — est-yq2xq behavior preserved at the door).
  E4  graph `defaults.require_route: false` (door #25 precedence): same, via
      apply_graph_defaults baking the fill into the def (ONE home).
  E5  provider-only pin under require_route: true: the provider pair rides, the
      child spawns and bills the provider (the pin the argv carries is honored).
  E6  NO pin at all: runs (nothing pinned, nothing held).
  E7  the typed class is a member of the closed ERROR_CLASSES set.
  E8  PROFILE-carried pin (the estate shape): `-p` rides and the creation pairs
      ride beside it; the child spawns, the pin is billed, and served-route
      truth stays policed downstream by _profile_evidence + the billing hold.

Harness: the repo's own in-process run_child harness with a recording seat
stub (test_alias_receipt_respawn_318 shape), stdlib only, no network.
"""
import json, os, sys, tempfile, threading
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import wf  # noqa: E402

ok = True
def check(label, cond, detail=""):
    global ok
    print(("PASS " if cond else "FAIL ") + label
          + (("" if cond else "  ") + str(detail)[:400] if detail and not cond else ""))
    ok = ok and bool(cond)

HOME = Path(tempfile.mkdtemp(prefix="wf-483-"))
RUNS = HOME / "runs"
STUB = HOME / "hermes_stub.py"
STUB.write_text(
    "#!/usr/bin/env python3\n"
    "import sys, os\n"
    "a = sys.argv[1:]\n"
    "m = a[a.index('-m') + 1] if '-m' in a else 'seat-default'\n"
    "p = a[a.index('--provider') + 1] if '--provider' in a else ''\n"
    "with open(os.environ['HERMES_WF_483_LEDGER'], 'a') as f:\n"  # HERMES_WF_ prefix survives the profile-spawn env scrub
    "    f.write(p + '/' + m + '\\n')\n"
    "print('```json\\n{\"result\": \"ok\"}\\n```')\n"
)
STUB.chmod(0o755)
LEDGER = HOME / "attempts.ledger"
os.environ["HERMES_WF_483_LEDGER"] = str(LEDGER)
# est-sy342.127 (H1): this stub counts ANY invocation as a child, so the
# `chat --help` capability probe lands as a phantom spawn (and the probe's
# own grandchild never gets the runner-pid pin). The operator off-switch
# keeps this file's ledger at the pre-managed contract; the probe's
# once-per-runner law is pinned by tests/test_child_managed_sy342_127.py.
os.environ["WORKFLOW_CHILD_MANAGED"] = "0"
os.environ["HERMES_HOME"] = str(HOME)
os.environ["WF_RUNS_ROOT"] = str(RUNS)

def mkrun(name, graph_defaults=None):
    run = RUNS / name
    (run / "nodes").mkdir(parents=True)
    (run / "gates").mkdir()
    graph = {"name": name, "nodes": []}
    if graph_defaults:
        graph["defaults"] = graph_defaults
    (run / "graph.json").write_text(json.dumps(graph))
    return run

META = lambda run: {"_run": run, "hermes_bin": str(STUB), "_spawn_n": {},
                    "_procs_lock": threading.Lock(), "_procs": {},
                    "_stop": threading.Event(), "node_timeout": 15}

RUN_A, RUN_B = mkrun("ex483a"), mkrun("ex483b", {"require_route": False})
def node(nid, **f):
    return {"id": nid, "type": "agent", "goal": "do the work", **f}

def events(run):
    return [json.loads(l) for l in (run / "events.jsonl").read_text().splitlines()]

def ledger_lines():
    try:
        return LEDGER.read_text().splitlines()
    except OSError:
        return []

PROV, MODEL = "example-provider", "example-model-7"
PINNED = [PROV + "/" + MODEL]

# ---- E1 (#709-era law FLIPPED by est-2fdpl): pinned lane, no profile -------
# The creation pairs ride the launch argv; the child spawns and bills the PIN.
LEDGER.write_text("")
n1 = node("pinned", provider=PROV, model=MODEL)
r1 = wf.run_child(META(RUN_A), n1, {"pinned": n1}, "do the work", "", None,
                  skey="wf:ex483a:pinned")
check("E1 pinned lane rides its authored pairs: done, PIN billed",
      r1.get("status") == "done" and ledger_lines() == PINNED, (r1, ledger_lines()))
check("E1 no dispatch.refused for the riding lane",
      not [e for e in events(RUN_A) if e.get("event") == "dispatch.refused"],
      events(RUN_A)[-3:])

# ---- E2: the door is argv-honest BOTH directions (behavior law for the      ----
# byte-identical spawn above and the loud-drop refusal below).
n2 = node("gate", provider=PROV, model=MODEL)
meta2 = {"_run": RUN_A}
FULL = ["/bin/hermes", "chat", "--query-file", "/tmp/q", "--oneshot",
        "-m", MODEL, "--provider", PROV]
check("E2 argv bearing the pairs admits (door returns None)",
      wf._spawn_expressibility_refusal(meta2, n2, list(FULL), 1) is None)
ref = wf._spawn_expressibility_refusal(meta2, n2, ["/bin/hermes", "chat"], 1)
check("E2 bare argv under an enforced pin refuses typed",
      ref and ref.get("error_class") == "route_inexpressible", str(ref)[:200])
check("E2 the refusal names BOTH gaps verbatim",
      "model 'example-model-7' (-m)" in ref.get("error", "")
      and "provider 'example-provider' (--provider)" in ref.get("error", ""),
      ref.get("error", "")[:300])

# ---- E3: require_route:false on the node — fallback stays unrefused --------
LEDGER.write_text("")
n3 = node("optout", provider=PROV, model=MODEL, require_route=False)
r3 = wf.run_child(META(RUN_A), n3, {"optout": n3}, "do the work", "", None,
                  skey="wf:ex483a:optout")
check("E3 opt-out runs — and rides the same argv (the builder carries the pin)",
      r3.get("status") == "done" and ledger_lines() == PINNED, (r3, ledger_lines()))
check("E3 the door still exempts a bare argv under opt-out",
      wf._spawn_expressibility_refusal({"_run": RUN_A}, n3,
                                       ["/bin/hermes", "chat"], 1) is None)

# ---- E4: graph defaults require_route:false -> precedence honored ----------
# (door write path: apply_graph_defaults bakes the fill into the def — ONE home)
LEDGER.write_text("")
n4 = wf.wfcommon.apply_graph_defaults({"defaults": {"require_route": False},
    "nodes": [node("graphopt", provider=PROV, model=MODEL)]})["nodes"][0]
r4 = wf.run_child(META(RUN_B), n4, {"graphopt": n4}, "do the work", "", None,
                  skey="wf:ex483b:graphopt")
check("E4 graph-defaults opt-out runs (door #25 precedence verbatim)",
      r4.get("status") == "done"
      and wf._spawn_expressibility_refusal({"_run": RUN_B}, n4,
                                           ["/bin/hermes", "chat"], 1) is None,
      r4)

# ---- E5: provider-only pin, explicit require_route: the pair rides ---------
LEDGER.write_text("")
n5 = node("provonly", provider=PROV, require_route=True)
r5 = wf.run_child(META(RUN_A), n5, {"provonly": n5}, "do the work", "", None,
                  skey="wf:ex483a:provonly")
check("E5 provider-only pin rides --provider; child bills the provider",
      r5.get("status") == "done" and ledger_lines() == [PROV + "/seat-default"],
      (r5, ledger_lines()))

# ---- E6: nothing pinned -> auto-route untouched ------------------------------
LEDGER.write_text("")
n6 = node("bare")
r6 = wf.run_child(META(RUN_A), n6, {"bare": n6}, "do the work", "", None,
                  skey="wf:ex483a:bare")
check("E6 no pin at all: runs unchanged (auto-route is the ask)",
      r6.get("status") == "done", r6)

# ---- E7: the closed set carries the class -----------------------------------
check("E7 route_inexpressible is in ERROR_CLASSES",
      "route_inexpressible" in wf.ERROR_CLASSES)

# ---- E8: a PROFILE-carried pin is expressible — and the creation pairs ride
# beside it (est-2fdpl: the funnel consumes nothing). The profile face stays
# policed downstream by _profile_evidence + the route billing hold.
LEDGER.write_text("")
(HOME / "profiles" / "seat-a").mkdir(parents=True, exist_ok=True)
(HOME / "profiles" / "seat-a" / "config.yaml").write_text("model:\n  default: seat-a-default\n")
n8 = node("seataleg", profile="seat-a", provider=PROV, model=MODEL)
r8 = wf.run_child(META(RUN_A), n8, {"seataleg": n8}, "do the work", "", None,
                  skey="wf:ex483a:seataleg")
check("E8 profile lane spawns with -p AND the pin billed through argv",
      r8.get("status") == "done" and ledger_lines() == PINNED, (r8, ledger_lines()))
check("E8 the profile lane is NOT refused (no dispatch.refused for this node)",
      not [e for e in events(RUN_A) if e.get("event") == "dispatch.refused"
           and e.get("node") == "seataleg"], events(RUN_A)[-3:])

print(f"{'FAILED' if not ok else 'OK'}: spawn-expressibility #483 suite")
sys.exit(1 if not ok else 0)
