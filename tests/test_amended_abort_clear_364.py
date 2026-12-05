#!/usr/bin/env python3
"""est-orcj9.364: an amendment that rewires the abort flag's carrier node
clears the stale abort.json — the run may spawn again.

WF-GRAFT-4 made the run-dir abort.json fail-closed (first flag wins, survives
a runner restart), but the flag outlived the DEFINITION that died: amend the
fan-out that starved (fanout_empty), respawn, and the runner still refused the
repaired spawn — run.spawn_refused error_class=aborted — until a human rm'd
abort.json (field: a crew run of 2026-12-03, the amend rewired the worker's
fanout.items_from and the stale pre-amend flag killed the re-drive).

The law this pin enforces: at amendment-APPLICATION time (the one pass that
ships nodes/<id>/amendment-applied.json + boundary.log — boot and node-fire),
if the revision just applied names the flag's node among its APPLIED nodes
(added + efp-moved, i.e. exactly the nodes that received amendment-applied
.json), unlink abort.json and log `abort.cleared`. First-flag-wins is UNCHANGED
for every other case: an amend that leaves the flagged def standing (unchanged
or removed) keeps the flag, and so does any later flag over an already-
evidenced revision (the same def would die the same death).

Legs:
  (1) unit (seeded run dirs, one per classification bucket):
      a. flag node in the revision's changed set -> abort.json gone,
         abort.cleared {node, source:"graph.amended", rev, trigger} logged;
      b. flag on an UNCHANGED node -> flag stands, evidence still shipped;
      c. flag node REMOVED by the revision -> flag stands (only applied
         defs re-open the run);
      d. no flag -> application uneventful, no abort.cleared;
      e. idempotence: re-running the pass with the revision already evidenced
         writes nothing and clears nothing (re-seeded flag stands);
      f. flag on an ADDED node -> cleared (its def is applied right now).
  (2) integration (the incident shape, real runner generations + fake CLI):
      a zero-item fan-out dies fanout_empty + flag (generation 1 FAILED);
      a door-shaped amend (amends.jsonl row + graph.json + restart.request)
      re-points items_from at a non-empty roster; re-driving the exact runner
      entrypoint must CLEAR the flag (trigger boot), SPAWN the repaired
      fan-out (exactly one fake child), and close the run DONE — with no
      run.spawn_refused anywhere in the event stream.

Run: python3 tests/test_amended_abort_clear_364.py   (exit code is the verdict)
"""
import json, os, shutil, subprocess, sys, tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
PLUGIN = HERE.parent
sys.path.insert(0, str(PLUGIN))
import wf  # noqa: E402
import wfcommon  # noqa: E402

HOME = Path(tempfile.mkdtemp(prefix="wf-364-"))
RUNS = HOME / "workflows"
RUNS.mkdir()
FAKE = HERE / "fake"
ENV = {**os.environ, "HERMES_HOME": str(HOME), "WF_RUNS_ROOT": str(RUNS),
       "WF_HERMES_BIN": str(FAKE), "FAKE_LOG": str(HOME / "fake.log"),
       "PATH": f"{FAKE.parent}:{os.environ.get('PATH', '')}"}
PY = sys.executable
FAILS = []


def check(name, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + name
          + (f"  [{detail}]" if detail and not cond else ""))
    if not cond:
        FAILS.append(name)


def agent(i, after=(), goal="JSON:{\"ok\": true}", **kw):
    n = {"id": i, "type": "agent", "after": list(after), "timeout": 30, "goal": goal}
    n.update(kw)
    return n


def echo(i, output, after=()):
    return {"id": i, "type": "echo", "after": list(after), "output": output}


def seed_run(rid, nodes, amends, flag):
    """A run dir that has already applied `nodes` (events + optional flag),
    with `amends` (list of {old,new} rows) waiting for the application pass."""
    r = RUNS / rid
    shutil.rmtree(r, ignore_errors=True)
    for d in ("nodes", "gates", "logs"):
        (r / d).mkdir(parents=True)
    first = amends[0]["old"]
    (r / "graph.json").write_text(json.dumps(first))
    lines = [json.dumps({"at": f"t{i}", "old": a["old"], "new": a["new"],
                         "base_revision": f"{i}:x", "cas": False})
             for i, a in enumerate(amends)]
    (r / "amends.jsonl").write_text("\n".join(lines) + "\n")
    (r / "events.jsonl").write_text(
        json.dumps({"ts": "t", "event": "run.started"}) + "\n")
    if flag is not None:
        (r / "abort.json").write_text(json.dumps(
            {"node": flag, "source": "fanout_empty",
             "reason": "seeded", "at": "t"}))
    return r


def events(r):
    p = r / "events.jsonl"
    return [json.loads(l) for l in p.read_text().splitlines() if l.strip()]


def ev_of(r, name):
    return [e for e in events(r) if e.get("event") == name]


def rec(r, nid):
    p = r / "nodes" / f"{nid}.json"
    return json.loads(p.read_text()) if p.exists() else None


# ------------------------------------------------------------------ (1) unit
# Independent roots a, b, x: amending b moves b's def ONLY (nothing downstream),
# so each leg targets exactly one classification bucket.
A = agent("a"); B = agent("b"); X = agent("x")
g1 = {"nodes": [A, B, X]}
g1b = json.loads(json.dumps(g1)); g1b["nodes"][1]["goal"] = "GB AMENDED"
g1d = json.loads(json.dumps(g1)); g1d["nodes"].append(agent("d", ["a"]))
g1x = json.loads(json.dumps(g1)); g1x["nodes"].remove(g1x["nodes"][2])

# a. flag on the CHANGED node -> cleared + logged
r = seed_run("u-cleared", g1["nodes"], [{"old": g1, "new": g1b}], flag="b")
wf._evidence_amendments(r, "boot")
check("1a flag carrier amended -> abort.json unlinked", not (r / "abort.json").exists())
cleared = ev_of(r, "abort.cleared")
check("1a abort.cleared names node, source=graph.amended, rev, trigger",
      len(cleared) == 1 and cleared[0]["node"] == "b"
      and cleared[0]["source"] == "graph.amended"
      and cleared[0]["rev"] == 1 and cleared[0]["trigger"] == "boot"
      and cleared[0].get("flag", {}).get("source") == "fanout_empty",
      json.dumps(cleared))
check("1a the application evidence shipped beside the clear",
      (r / "logs" / "boundary.log").exists()
      and (r / "nodes" / "b" / "amendment-applied.json").exists())

# b. flag on an UNCHANGED node -> flag stands (first flag wins otherwise)
r = seed_run("u-unchanged", g1["nodes"], [{"old": g1, "new": g1b}], flag="a")
wf._evidence_amendments(r, "boot")
check("1b unchanged flag carrier -> abort.json STANDS, no event",
      (r / "abort.json").exists() and not ev_of(r, "abort.cleared"))

# c. flag on a node the revision only REMOVES -> flag stands (the amendment
# never applied a def for it; the death the flag records is unaddressed)
r = seed_run("u-removed", g1["nodes"], [{"old": g1, "new": g1x}], flag="x")
wf._evidence_amendments(r, "boot")
check("1c removed flag carrier -> abort.json STANDS (only applied defs re-open)",
      (r / "abort.json").exists() and not ev_of(r, "abort.cleared"))

# d. no flag -> application is uneventful
r = seed_run("u-noflag", g1["nodes"], [{"old": g1, "new": g1b}], flag=None)
wf._evidence_amendments(r, "boot")
check("1d flagless run: evidence ships, no abort.cleared, nothing invented",
      (r / "logs" / "boundary.log").exists() and not ev_of(r, "abort.cleared"))

# e. idempotence: already-evidenced revision never re-clears a re-set flag
r = seed_run("u-again", g1["nodes"], [{"old": g1, "new": g1b}], flag="b")
wf._evidence_amendments(r, "boot")
boundary_before = (r / "logs" / "boundary.log").read_text()
(r / "abort.json").write_text(json.dumps(  # simulate a re-abort over the SAME rev
    {"node": "b", "source": "on_fail_abort", "reason": "again", "at": "t2"}))
wf._evidence_amendments(r, "boot")
check("1e re-run writes no evidence and clears no flag (rev already applied)",
      (r / "abort.json").exists()
      and (r / "logs" / "boundary.log").read_text() == boundary_before
      and len(ev_of(r, "abort.cleared")) == 1)

# f. flag on an ADDED node -> cleared (its def is being applied right now)
r = seed_run("u-added", g1["nodes"], [{"old": g1, "new": g1d}], flag="d")
wf._evidence_amendments(r, "boot")
check("1f added flag carrier -> abort.json unlinked, event names the add",
      not (r / "abort.json").exists()
      and len(ev_of(r, "abort.cleared")) == 1
      and ev_of(r, "abort.cleared")[0]["node"] == "d")

# ---------------------------------------------------------- (2) integration
# The incident shape, end to end: two real runner generations around a door-
# shaped amend. GENERATION 1: prep echoes {worklist: [], items: ["widget"]};
# fan fans out over prep.worklist -> zero items -> fanout_empty + flag -> the
# run FAILS (aborted). AMEND (door markers by hand, exactly what act_amend
# commits): items_from := prep.items. GENERATION 2 (the door's respawn hop IS
# `wf.py run` on the same run dir): the application pass clears the flag and
# the repaired fan-out SPAWNS.
R2 = RUNS / "incident"
shutil.rmtree(R2, ignore_errors=True)
for d in ("nodes", "gates", "logs"):
    (R2 / d).mkdir(parents=True)
P = echo("prep", {"worklist": [], "items": ["widget"]})
F = {"id": "fan", "type": "agent", "after": ["prep"], "timeout": 30,
     "goal": "fan-wrap", "fanout": {"items_from": "prep.worklist",
                                    "goal": "review {item}"}}
GA = {"name": "incident", "nodes": [P, F]}
(R2 / "graph.json").write_text(json.dumps(GA))
(R2 / "run.json").write_text(json.dumps(
    {"name": "incident", "hermes_bin": str(FAKE), "concurrency": 4,
     "node_timeout": 30, "retry_backoff": [0.05, 0.05],
     "started": "2026-12-03T00:00:00+00:00", "owner": "test"}))


def runner(r):
    return subprocess.run([PY, str(PLUGIN / "wf.py"), "run", r.name],
                          env=ENV, capture_output=True, text=True,
                          timeout=120).stdout.strip()


out1 = runner(R2)
check("2 generation 1 dies the documented death (fanout_empty + flag)",
      out1.startswith("WORKFLOW_FAILED incident")
      and (rec(R2, "fan") or {}).get("error_class") == "fanout_empty"
      and (R2 / "abort.json").exists()
      and json.loads((R2 / "abort.json").read_text())["node"] == "fan", out1[:160])

GB = json.loads(json.dumps(GA))
GB["nodes"][1]["fanout"]["items_from"] = "prep.items"
with open(R2 / "amends.jsonl", "a") as f:
    f.write(json.dumps({"at": "t-amend", "old": GA, "new": GB,
                        "base_revision": "0:x", "cas": False}) + "\n")
tmp = R2 / "graph.json.tmp"
tmp.write_text(json.dumps(GB)); os.replace(tmp, R2 / "graph.json")
(R2 / "restart.request").write_text("1")                 # the door's marker
out2 = runner(R2)
check("2 generation 2 closes DONE over the amended fan-out",
      out2.startswith("WORKFLOW_DONE incident"), out2[:160])
check("2 no spawn was ever refused (the defect's signature is gone)",
      not ev_of(R2, "run.spawn_refused"))
cl2 = ev_of(R2, "abort.cleared")
check("2 the application pass logged abort.cleared for the flagged node",
      len(cl2) == 1 and cl2[0]["node"] == "fan"
      and cl2[0]["source"] == "graph.amended" and cl2[0]["rev"] == 1
      and cl2[0]["trigger"] == "boot"
      and cl2[0].get("flag", {}).get("source") == "fanout_empty",
      json.dumps(cl2))
check("2 abort.json is gone for real", not (R2 / "abort.json").exists())
try:
    n_children = len((HOME / "fake.log").read_text().splitlines())
except OSError:
    n_children = 0
check("2 exactly the repaired fan-out spawned (one item, one child)",
      n_children == 1 and (rec(R2, "fan") or {}).get("status") == "done",
      f"children={n_children}")
check("2 the read model now reads done",
      wfcommon.run_state(R2, telemetry=False)["status"] == "done")

shutil.rmtree(HOME, ignore_errors=True)
print("RESULT " + ("PASS" if not FAILS else f"FAIL ({len(FAILS)}: {FAILS})"))
sys.exit(0 if not FAILS else 1)
