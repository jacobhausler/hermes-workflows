"""est-orcj9.604: a fan-out that takes the IMPLICIT race warns before launch.

Measured victim (operator diagnosis 2026-12-09): two crew-sweep runs launched a
9-item fan (`HA`) declaring NEITHER `quorum` NOR `quorum_mode` — the documented
2.0 default race — so at 5 done the runner cancelled the 4 un-started items as
`stopped before launch`. The engine kept the grammar law; the defect is that the
author got NO signal before launch that a sweep drops its tail.

The cure is advisory, on the engine's existing warnings channel (the one that
already carries the dangling-placeholder and max_turns-below-p95 rows): the row
names the node, says un-started items are cancelled once a majority (n//2+1)
lands, and names the opt-out `quorum_mode:"all"`. Validation and launch still
succeed — the default race and every cancel behaviour are UNCHANGED.

Every leg is written to go RED when the advisory is removed (no row) or when its
condition is inverted (warn-on-n<=2 / silent-on-n>=3 / warn-through-an-authored
policy), so a future edit that swaps the comparison or drops the emitter cannot
pass silently.
"""
import importlib.util
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))
import wf_caller_scrub as _scrub  # caller-scrub: a door launch is a fresh top-level family
_scrub.scrub_caller_identity()

_tmp = tempfile.TemporaryDirectory(prefix=".tmp-orcj9604-", dir=ROOT / "tests")
os.environ["HERMES_HOME"] = str(Path(_tmp.name))
os.environ["WF_RUNS_ROOT"] = str(Path(_tmp.name) / "workflows")
(Path(_tmp.name) / "config.yaml").write_text("model:\n  default: t-default\n")
for _k in list(os.environ):
    if _k.startswith("HERMES_WF_"):
        del os.environ[_k]

_spec = importlib.util.spec_from_file_location("orcj9604_door", ROOT / "__init__.py")
door = importlib.util.module_from_spec(_spec)
sys.modules["orcj9604_door"] = door
_spec.loader.exec_module(door)
import wf_test_isolation as _iso71
_iso71.install(door)
door._ping_route_once = lambda p, m: {"liveness": "unknown"}
door._spawn_runner = lambda r: None

fails = 0


def check(label, cond, detail=""):
    global fails
    print(("PASS " if cond else "FAIL ") + label + (f"  -- {detail}" if detail and not cond else ""))
    fails += 0 if cond else 1


def race_rows(rows):
    """The implicit-fan-race rows out of a mixed warnings list (s12 rows are
    plain strings, p95/quorum rows are dicts — the #256/#421 union)."""
    return [w for w in rows or []
            if isinstance(w, dict) and "implicit majority" in str(w.get("msg", ""))]


def fan(items=None, items_from=None, goal="Sweep {item}", extra=None):
    fo = {}
    if items is not None:
        fo["items"] = items
    if items_from is not None:
        fo["items_from"] = items_from
    fo["goal"] = goal
    fo.update(extra or {})
    return {"id": "HA", "type": "agent", "fanout": fo}


def graph_of(*nodes):
    return {"name": "orcj9604", "nodes": list(nodes)}


def validate(graph):
    return json.loads(door.handle({"action": "validate", "graph": graph}))


# ------------------------------------------------------------------ the unit
_F = getattr(door._common, "fan_default_race_warnings", None)
check("unit: the emitter lives in wfcommon beside the other advisory builders",
      callable(_F))


def F(nodes):
    """The emitter under test, or [] when absent — a missing emitter reddens the
    WARN legs below (and the check above), never the SILENT legs."""
    return _F(nodes) if callable(_F) else []

# (1) LITERAL n>=3 WARNS — the victim shape: a 3-item sweep with no authored policy
rows = F([fan(items=["a", "b", "c"])])
check("literal 3-item fan with no quorum/quorum_mode warns",
      len(rows) == 1, rows)
if rows:
    r = rows[0]
    check("the row names the node id and the fanout field",
          r.get("node") == "HA" and r.get("field") == "fanout", r)
    msg = r.get("msg", "")
    check("the row states the majority arithmetic (2 of 3 = n//2+1)",
          "2 of 3" in msg and "n//2+1" in msg, msg)
    check("the row says UN-STARTED items are cancelled once that majority lands",
          "un-started items are cancelled" in msg, msg)
    check("the row names the opt-out quorum_mode:\"all\" for sweeps, censuses, ledgers",
          '"quorum_mode":"all"' in msg and "sweep" in msg and "census" in msg
          and "ledger" in msg, msg)
    check("the row is advisory, not a refusal",
          "advisory" in msg and "\n" not in msg, msg)

# (2) 9-item sweep (the measured victim): the majority bar is the concrete 5 of 9
rows = F([fan(items=[str(i) for i in range(9)])])
check("9-item fan warns at the 5-of-9 majority (the measured crew-sweep shape)",
      len(rows) == 1 and "5 of 9" in rows[0]["msg"], rows)

# (2b) FU-2 (est-sy342.166, #981 review): the prefix stammered. The wave phrase
# already names the wave ("the 9-item wave …", "items_from sizes the wave …"),
# so composing "fan-out wave {wave}" read "fan-out wave the 9-item wave races".
# Pin the fixed prefix on BOTH wave shapes — RED on the stuttering main, which
# starts the msg with "fan-out wave ".
_rows = F([fan(items=[str(i) for i in range(9)])])
check("FU-2: the literal-wave row reads 'fan-out: the 9-item wave …' (no 'fan-out wave' stutter)",
      len(_rows) == 1 and _rows[0]["msg"].startswith("fan-out: ")
      and not _rows[0]["msg"].startswith("fan-out wave"), _rows)
_rows = F([{"id": "crew", "type": "agent",
            "fanout": {"items_from": "collect.items", "goal": "Sweep {item}"}}])
check("FU-2: the items_from row reads 'fan-out: items_from sizes the wave …' (same stutter face)",
      len(_rows) == 1 and _rows[0]["msg"].startswith("fan-out: ")
      and not _rows[0]["msg"].startswith("fan-out wave"), _rows)

# (3) LITERAL n<=2 is SILENT — the wave waits for every item, nothing can drop
check("2-item fan stays silent (the runner waits for every item)",
      F([fan(items=["a", "b"])]) == [])
check("1-item fan stays silent", F([fan(items=["a"])]) == [])

# (4) AN AUTHORED POLICY IS SILENT — either opt-out, at any size
check("quorum_mode:\"all\" fan stays silent (authored wait-for-every)",
      F([fan(items=[str(i) for i in range(9)], extra={"quorum_mode": "all"})]) == [])
check("numeric quorum fan stays silent (authored bar)",
      F([fan(items=[str(i) for i in range(9)], extra={"quorum": 2})]) == [])
check("a numeric quorum below the item count keeps the ONE existing quorum row "
      "(no second advisory for the same authored bar)",
      len([w for w in door._common.validate_graph_warnings(
          graph_of(fan(items=["a", "b", "c"], extra={"quorum": 2})))
          if w.get("field") == "fanout.quorum"]) == 1
      and race_rows(door._common.validate_graph_warnings(
          graph_of(fan(items=["a", "b", "c"], extra={"quorum": 2})))) == [])

# (4b) FU-3 (est-sy342.166, operator ruling): a fan that authors
# `quorum_drain_s` ALONE is a race with a bounded drain — it KEEPS the row
# (drain is not a wait/bar opt-out), and the row names what the zero-loss
# default omits: lanes still RUNNING are stopped when the drain window ends.
# Probe shape lit9_drain: exactly 1 row.
_rows = F([fan(items=[str(i) for i in range(9)], extra={"quorum_drain_s": 30})])
check("FU-3: a quorum_drain_s-only 9-item fan keeps the race row (probe lit9_drain: 1 row)",
      len(_rows) == 1 and _rows[0]["node"] == "HA"
      and "implicit majority" in _rows[0]["msg"], _rows)
check("FU-3: the row says lanes still RUNNING are stopped when the 30s drain window ends",
      _rows and "still RUNNING are stopped when the 30s drain window ends"
      in _rows[0]["msg"], _rows)
_rows = F([{"id": "crew", "type": "agent",
            "fanout": {"items_from": "collect.items", "goal": "Sweep {item}",
                       "quorum_drain_s": 0}}])
check("FU-3: the drain clause rides the items_from face too (0 = the immediate window)",
      _rows and "still RUNNING are stopped at the quorum moment"
      in _rows[0]["msg"], _rows)

# (5) ITEMS_FROM WARNS — the wave size is unknown at admission
rows = F([{"id": "crew", "type": "agent",
           "fanout": {"items_from": "collect.items", "goal": "Sweep {item}"}}])
check("items_from fan warns (count unknown at submit)",
      len(rows) == 1 and rows[0].get("node") == "crew", rows)
if rows:
    check("the items_from row states the majority bar generically and names the opt-out",
          "n//2+1" in rows[0]["msg"] and '"quorum_mode":"all"' in rows[0]["msg"]
          and "un-started items are cancelled" in rows[0]["msg"], rows[0])
check("items_from WITH an authored bar stays silent",
      F([{"id": "crew", "type": "agent",
          "fanout": {"items_from": "collect.items", "goal": "Sweep {item}",
                     "quorum": 3}}]) == [])

# (6) shape tolerance: a node list, a graph object, and non-fan-out nodes agree
check("graph object and node list answer identically",
      F(graph_of(fan(items=["a", "b", "c"]))) == F([fan(items=["a", "b", "c"])]))
check("non-fan-out nodes and junk shapes never raise and never warn",
      F([{"id": "solo", "type": "agent", "goal": "do it"}]) == []
      and F([{"id": "g", "type": "gate", "question": "q"}]) == []
      and F([None, "junk"]) == [] and F("junk") == [] and F(None) == [])

# ------------------------------------------------------------------ the door
# (7) validate carries the row and NEVER refuses (ok stays True)
res = validate(graph_of(fan(items=["a", "b", "c"])))
check("door validate: ok:true on an implicit-race fan (warn, never refuse)",
      res.get("ok") is True, res)
rows = race_rows(res.get("warnings"))
check("door validate: the warnings channel carries the race row for HA",
      len(rows) == 1 and rows[0]["node"] == "HA", res.get("warnings"))

# (8) the two authored opt-outs validate CLEAN on the same channel
res = validate(graph_of(fan(items=[str(i) for i in range(9)],
                            extra={"quorum_mode": "all"})))
check("door validate: quorum_mode:\"all\" produces no race row",
      res.get("ok") is True and race_rows(res.get("warnings")) == [], res.get("warnings"))
res = validate(graph_of(fan(items=[str(i) for i in range(9)], extra={"quorum": 4})))
check("door validate: an authored numeric quorum produces no race row",
      res.get("ok") is True and race_rows(res.get("warnings")) == [], res.get("warnings"))
res = validate(graph_of(fan(items=["a", "b"])))
check("door validate: a 2-item fan produces no race row",
      res.get("ok") is True and race_rows(res.get("warnings")) == [], res.get("warnings"))

# (9) the launch answers carry it too (run + dry_run share the composer)
out = door.act_run({"graph": graph_of(fan(items=[str(i) for i in range(9)]))})
check("run: launch proceeds (run_id, no error) on an implicit-race fan",
      "run_id" in out and "error" not in out, out)
check("run: run_warnings carries the race row naming HA",
      len(race_rows(out.get("run_warnings"))) == 1
      and race_rows(out["run_warnings"])[0]["node"] == "HA", out.get("run_warnings"))
out = door.act_run({"graph": graph_of(fan(items=["a", "b"])), "dry_run": True})
check("dry_run: a 2-item preview carries NO race row (and still previews ok)",
      out.get("ok") is True and race_rows(out.get("run_warnings")) == [], out)
out = door.act_run({"graph": graph_of(fan(items=[str(i) for i in range(9)],
                                          extra={"quorum_mode": "all"})),
                    "dry_run": True})
check("dry_run: a quorum_mode:\"all\" preview carries NO race row",
      out.get("ok") is True and race_rows(out.get("run_warnings")) == [], out)

# (9b) FU-4 (est-sy342.166): amend and shelf save compose the advisory the
# same way validate and run do. The amend dry_run preview and the applied
# echo carry `amend_warnings` (one row per implicit-race fan in the
# REPLACEMENT graph); a shelved racing wave carries a `save_warnings` row;
# an authored-policy replacement grows no key (#475 no-empty-key law).
door._respawn_runner = lambda r: None   # applied-amend handoff: stub the dead-runner respawn
_r = door.act_run({"graph": graph_of({"id": "solo", "type": "agent", "goal": "do it"})})
check("FU-4 setup: a plain launch gives a run to amend", "run_id" in _r, _r)
am = door.act_amend({"run_id": _r["run_id"], "dry_run": True,
                     "graph": graph_of(fan(items=[str(i) for i in range(9)]))})
check("FU-4: amend dry_run previews the replacement graph's implicit race (one HA row)",
      am.get("ok") is True and len(race_rows(am.get("amend_warnings"))) == 1
      and race_rows(am["amend_warnings"])[0]["node"] == "HA", am)
am = door.act_amend({"run_id": _r["run_id"],
                     "graph": graph_of(fan(items=[str(i) for i in range(9)]))})
check("FU-4: the APPLIED amend echo carries the same row",
      am.get("ok") is True and len(race_rows(am.get("amend_warnings"))) == 1
      and race_rows(am["amend_warnings"])[0]["node"] == "HA", am)
am = door.act_amend({"run_id": _r["run_id"], "dry_run": True,
                     "graph": graph_of(fan(items=[str(i) for i in range(9)],
                                          extra={"quorum_mode": "all"}))})
check("FU-4: an authored-policy replacement grows no amend_warnings key (no-empty-key law)",
      am.get("ok") is True and "amend_warnings" not in am, am)
res = json.loads(door.handle({"action": "save", "name": "orcj9604-sweep",
                              "graph": graph_of(fan(items=[str(i) for i in range(9)]))}))
check("FU-4: shelf save composes one HA row onto save_warnings",
      "saved" in res and len(race_rows(res.get("save_warnings"))) == 1
      and race_rows(res["save_warnings"])[0]["node"] == "HA", res)

# (9c) FU-1 (est-sy342.166): pin the dry_run WARN DIRECTION. The dry_run legs
# the #981 review measured only check silent shapes, so M16 (dry_run refuses
# on a racing shape) and M17 (the dry_run site stops setting run_warnings)
# both stayed 31/31. The preview of the VICTIM shape must answer ok:true with
# exactly one race row for HA — warn, never refuse, on the launch path too.
out = door.act_run({"graph": graph_of(fan(items=[str(i) for i in range(9)])),
                    "dry_run": True})
check("FU-1: dry_run of the 9-item no-policy fan previews ok:true with exactly one HA race row in run_warnings",
      out.get("ok") is True and out.get("dry_run") is True
      and len(race_rows(out.get("run_warnings"))) == 1
      and race_rows(out["run_warnings"])[0]["node"] == "HA", out)

# (10) the CLI carries it and exits 0 — advisory, never a failed validate
with tempfile.TemporaryDirectory() as td:
    gp = Path(td) / "sweep.json"
    gp.write_text(json.dumps(graph_of(fan(items=[str(i) for i in range(9)]))))
    env = {k: v for k, v in os.environ.items()
           if not k.startswith(("HERMES_SESSION", "HERMES_UI_SESSION", "HERMES_WF_",
                                "WF_RUN_", "CALLER_"))}
    env["WF_RUNS_ROOT"] = str(Path(_tmp.name) / "workflows")
    proc = subprocess.run([sys.executable, str(ROOT / "wf.py"), "validate", str(gp)],
                          capture_output=True, text=True, env=env, cwd=td)
    check("wf.py validate: exit 0 on an implicit-race fan (advisory, never a refusal)",
          proc.returncode == 0, (proc.returncode, proc.stdout[-400:], proc.stderr[-400:]))
    check("wf.py validate: the human warn echo names the node and the majority bar",
          "warn node HA" in proc.stdout and "implicit majority" in proc.stdout,
          proc.stdout[-600:])
    proc = subprocess.run([sys.executable, str(ROOT / "wf.py"), "validate", "--json", str(gp)],
                          capture_output=True, text=True, env=env, cwd=td)
    envelope = None
    try:
        envelope = json.loads(proc.stdout)      # #479: JSON mode stays parseable
    except ValueError:
        pass
    check("wf.py validate --json: exit 0, parseable envelope, the row rides 'warnings'",
          proc.returncode == 0 and isinstance(envelope, dict)
          and envelope.get("ok") is True
          and len(race_rows(envelope.get("warnings"))) == 1
          and race_rows(envelope["warnings"])[0]["node"] == "HA",
          (proc.returncode, proc.stdout[-400:]))
    # and the authored opt-out stays silent on the CLI too
    gp2 = Path(td) / "wait-all.json"
    gp2.write_text(json.dumps(graph_of(fan(items=[str(i) for i in range(9)],
                                           extra={"quorum_mode": "all"}))))
    proc = subprocess.run([sys.executable, str(ROOT / "wf.py"), "validate", str(gp2)],
                          capture_output=True, text=True, env=env, cwd=td)
    check("wf.py validate: quorum_mode:\"all\" echo carries no race row",
          proc.returncode == 0 and "implicit majority" not in proc.stdout,
          proc.stdout[-400:])

# -------------------------------------------------------- est-sy342.173 items 1-3
# item 2: quorum_drain_s:0 IS the quorum moment (the runner runs the full cancel
# there), so the row names that instead of a "0s drain window" that "ends".
_rows = F([fan(items=[str(i) for i in range(9)], extra={"quorum_drain_s": 0})])
check("173-2: quorum_drain_s:0 reads 'stopped at the quorum moment' (no 0s window)",
      len(_rows) == 1
      and "lanes still RUNNING are stopped at the quorum moment" in _rows[0]["msg"]
      and "0s drain" not in _rows[0]["msg"], _rows)

# item 3: seconds format without %g's 1e+06 exponent
_rows = F([fan(items=[str(i) for i in range(9)],
               extra={"quorum_drain_s": 1000000})])
check("173-3: a 1e6 s drain window renders '1000000s' (no 1e+06 exponent)",
      len(_rows) == 1 and "when the 1000000s drain window ends" in _rows[0]["msg"]
      and "e+" not in _rows[0]["msg"], _rows)
_rows = F([fan(items=[str(i) for i in range(9)], extra={"quorum_drain_s": 1.5})])
check("173-3: a fractional window keeps its decimal form (1.5s)",
      len(_rows) == 1 and "when the 1.5s drain window ends" in _rows[0]["msg"],
      _rows)

# item 1: the uncelled-fan advisory's wait clause is CONDITIONAL — "waits for
# every item" is claimed only on a wait-all wave (quorum_mode:"all" or n<=2
# with no policy); a racing wave commits at its bar instead.
def _cell_rows(nodes):
    fn = getattr(door, "_fanout_cell_warnings", None)
    return fn({"name": "cell", "nodes": list(nodes)}) if callable(fn) else []

_r = _cell_rows([fan(items=[str(i) for i in range(9)])])
check("173-1: a no-policy 9-item fan's cell row does NOT claim 'waits for every item'",
      len(_r) == 1 and "waits for every item" not in _r[0]
      and "races at the implicit majority (5 of 9 = n//2+1)" in _r[0], _r)
_r = _cell_rows([fan(items=[str(i) for i in range(9)], extra={"quorum": 2})])
check("173-1: an explicit-quorum fan's cell row names its authored bar, not wait-all",
      len(_r) == 1 and "waits for every item" not in _r[0]
      and "commits at its authored quorum (2 of 9)" in _r[0], _r)
_r = _cell_rows([fan(items=[str(i) for i in range(9)],
                     extra={"quorum_mode": "all"})])
check("173-1: a quorum_mode:all fan's cell row DOES say it waits for every item",
      len(_r) == 1 and "waits for every item" in _r[0], _r)
_r = _cell_rows([fan(items=["a", "b"])])
check("173-1: an n<=2 no-policy fan's cell row says it waits for every item",
      len(_r) == 1 and "waits for every item" in _r[0], _r)
_r = _cell_rows([fan(items_from="collect.items")])
check("173-1: an items_from no-policy fan's cell row names the launch-size race",
      len(_r) == 1 and "3+ items" in _r[0]
      and "n<=2 waits for every item" in _r[0], _r)
# the shelved contradiction the bead measured: a 9-item no-policy fan carries
# BOTH the race row and the cell row; they must agree.
res = json.loads(door.handle({"action": "save", "name": "orcj9604-uncelled",
                              "graph": graph_of(fan(items=[str(i) for i in range(9)]))}))
_sw = res.get("save_warnings") or []
_cell = [w for w in _sw if isinstance(w, str) and "consolidate cell" in w]
check("173-1: a shelved 9-item no-policy fan carries BOTH rows and no contradiction",
      "saved" in res and len(_cell) == 1 and len(race_rows(_sw)) == 1
      and "waits for every item" not in _cell[0], _sw)

# ---- review residuals: four runner faces the direct helper probes contradicted
# 1) explicit 3-of-3: a full bar IS every item.
_r = _cell_rows([fan(items=["a", "b", "c"], extra={"quorum": 3})])
check("173-1 review: an explicit 3-of-3 bar says it waits for every item, never 'not at every item'",
      len(_r) == 1 and "waits for every item" in _r[0]
      and "3 of 3" in _r[0] and "not at every item" not in _r[0], _r)
# 2) implicit 2-of-3 with quorum_drain_s=0: runner runs the FULL cancel at the
#    quorum moment, so the cell row must not claim running lanes still land.
_r = _cell_rows([fan(items=["a", "b", "c"], extra={"quorum_drain_s": 0})])
_race = F([fan(items=["a", "b", "c"], extra={"quorum_drain_s": 0})])
check("173-1 review: implicit 2-of-3 with drain=0 — cell names the bar only, race says running lanes stop at the quorum moment",
      len(_r) == 1 and "2 of 3" in _r[0] and "running lanes still land" not in _r[0]
      and len(_race) == 1 and "stopped at the quorum moment" in _race[0]["msg"]
      and "still land" not in _race[0]["msg"], (_r, _race))
# 3) explicit 2-of-3 with drain=5: the cell row has no straggler claim at all,
#    and the implicit-race advisory is silent for an authored quorum.
_r = _cell_rows([fan(items=["a", "b", "c"], extra={"quorum": 2, "quorum_drain_s": 5})])
check("173-1 review: explicit 2-of-3 with drain=5 names the authored bar and makes no straggler claim",
      len(_r) == 1 and "commits at its authored quorum (2 of 3)" in _r[0]
      and "cancel at the quorum moment" not in _r[0]
      and "still land" not in _r[0] and F([fan(items=["a", "b", "c"],
          extra={"quorum": 2, "quorum_drain_s": 5})]) == [], _r)
# 4) implicit 2-of-3 with no authored window: the zero-loss default leaves
#    running lanes in flight, and the race row says so.
_race = F([fan(items=["a", "b", "c"])])
check("173-1 review: implicit 2-of-3 with no drain says running lanes are never auto-cancelled",
      len(_race) == 1 and "never auto-cancelled" in _race[0]["msg"]
      and "land their answers" in _race[0]["msg"], _race)
# seconds: a positive sub-microsecond fraction must not format as '0'.
_rows = F([fan(items=[str(i) for i in range(9)], extra={"quorum_drain_s": 0.0000004})])
check("173-3 review: a positive sub-second window never renders zero (0.0000004s)",
      len(_rows) == 1 and "0.0000004s" in _rows[0]["msg"]
      and "0s drain" not in _rows[0]["msg"], _rows)

print("FAILURES" if fails else "ALL PASS")
sys.exit(1 if fails else 0)
