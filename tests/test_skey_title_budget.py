#!/usr/bin/env python3
"""bd_2026-11-13-0ukh: skey session-title budget (the w2 gateway-failure shape).

A child's machine session title IS its persisted session reference: the spawn
carries `--continue <skey>#a<attempt> --create-if-missing`, and the core
persistence title law (MAX_TITLE_LENGTH = 100) raises at create past that
width — the w2 incident died with a 106-char title ("a new titled session
could not be created", rc=1, error_class unknown). This file drives the REAL
runner spawn seam through the ACTUAL production argv (fake child CLI, isolated
home) and pins the budget fix:

  * every captured `--continue` title fits the core budget;
  * a node-level identity that cannot fit gets the `~<digest>` NODE-SEGMENT
    alias: the run segment stays verbatim (the child_metrics LIKE
    `wf:<run_id>:%` keeps seeing every row), the node segment carries a
    FULL-node-id sha256 — never a truncation, so shared-prefix nodes and
    shared-prefix runs cannot collide; `~` is outside the node-id grammar,
    so an alias can never impersonate a literal node;
  * short titles are byte-preserved: an identity that fits mints exactly the
    pre-budget bytes (same formula, fresh 6-hex nonce per spawn);
  * fresh-nonce policy survives: a bounded/transient retry respawn of one
    node/item mints a fresh key under the same alias prefix and opens at
    generation #a0 (the `#a<attempt>` advance is the schema-correction
    ladder's own law — same skey, attempt+1 — never a cross-ladder rule),
    and the committed record's stored skey replays the exact title bytes of
    its own adopted attempt;
  * both formats are reader-safe: a node whose rows mix natural and alias
    forms (an upgrade flips a working pre-fix row) still folds through the
    child_metrics join, the dashboard view, the door status line and the
    RunBudget spent view — and the Stop-notification title regex accepts
    the alias shape;
  * logical ids never shorten: node records, logs and the fan-out capture
    artifact keep the FULL node id on disk even when the session key aliases.

The core boundary is PROBED against the real `persistence` module when the
host provides one (PYTHONPATH=/path/to/core — the gateway refusal proven on
live bytes); without a core import the 100-char law stays pinned by constant.

Run: python3 tests/test_skey_title_budget.py
"""
import hashlib
import importlib.util
import json
import os
import re
import shutil
import sqlite3
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
BUILD = HERE.parent
HOME = HERE / "home-skey-budget"
if HOME.exists():
    shutil.rmtree(HOME)
HOME.mkdir()
os.environ["HERMES_HOME"] = str(HOME)
os.environ["WF_RUNS_ROOT"] = str(HOME / "workflows")  # est-2ek.1.762: HERMES_HOME alone is not a sandbox
(HOME / "config.yaml").write_text("model:\n  default: test-model\n")
sys.path.insert(0, str(BUILD))
import wfcommon  # noqa: E402
sys.modules.pop("hermes_cli.config", None)
_spec = importlib.util.spec_from_file_location("door_skey_budget", BUILD / "__init__.py")
door = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(door)

fails = 0


def check(label, cond, detail=None):
    global fails
    if not cond:
        fails += 1
    print(("PASS " if cond else "FAIL ") + label + ("" if cond else f"  {detail}"))


def jload(p, d=None):
    try:
        return json.loads(Path(p).read_text())
    except Exception:
        return d


# ---- identities -------------------------------------------------------------
INCIDENT_RUN = "20261127-185833-ship20-poteto-runner-rec"       # 40 chars, verbatim incident
INCIDENT_NODE = "w2_separate_before_serializing_shared_state"   # 43 chars, verbatim incident
INCIDENT_TITLE = f"wf:{INCIDENT_RUN}:{INCIDENT_NODE}:87e427ae.d9c50f#a0"
MIX_RUN = "20990101-000000-mix00"                              # 21 chars
MIX_NODE = "mixer" + "x" * 44                                  # 49: natural title fits index 0..9 ONLY
LABEL_NODE = "l" + "a" * 63                                    # 64 = max-legal node id
DYN_NODE = "d" + "y" * 63                                      # 64, dynamic fan-out (input capture lane)
FAKE = str(HERE / "fake")
RUNS = HOME / "workflows"


def mkrun(name, graph, budget=None, retry_backoff=None):
    run = RUNS / name
    (run / "nodes").mkdir(parents=True)
    (run / "gates").mkdir()
    (run / "graph.json").write_text(json.dumps(graph))
    meta = {"name": graph["name"], "hermes_bin": FAKE, "concurrency": 4,
            "node_timeout": 150, "started": "2099-01-01T00:00:00+00:00",
            "retry_backoff": retry_backoff or [0.05, 0.05]}
    if budget:
        meta["budget"] = {"tokens": budget}
    (run / "run.json").write_text(json.dumps(meta))
    return run


def drive(run, extra_env=None, timeout=180):
    argv_log = HOME / f"argv-{run.name}.log"
    env = {**os.environ, "FAKE_LOG": str(HOME / "fake.log"),
           "FAKE_DT_CAP": "1",
           "FAKE_ARGV_LOG": str(argv_log), "FAKE_DT_PROBE_LOG": str(HOME / "dt-probe.log")}
    if extra_env:
        env.update(extra_env)
    p = subprocess.run([sys.executable, str(BUILD / "wf.py"), "run", run.name],
                       capture_output=True, text=True, timeout=timeout, env=env)
    titles = []
    if argv_log.exists():
        for line in argv_log.read_text().splitlines():
            toks = line.split()
            if "--continue" in toks:
                titles.append(toks[toks.index("--continue") + 1])
    return p, titles


# ---- run 1: incident-shaped ids + short control + display pair + dyn capture
byid = {}
graph1 = {"name": "sb1", "nodes": [
    {"id": "solo", "type": "agent", "goal": "OK"},
    {"id": INCIDENT_NODE, "type": "agent", "goal": "OK"},
    {"id": LABEL_NODE, "type": "agent", "goal": "OK", "display_title": "Lane label"},
    {"id": "producer", "type": "echo", "after": [],
     "output": {"items": ["i1", "i2", "i3"]}},
    {"id": DYN_NODE, "type": "agent", "after": ["producer"],
     "fanout": {"items_from": "producer.items", "goal": "OK {item}", "quorum_mode": "all"}},
]}
byid = {n["id"]: n for n in graph1["nodes"]}
run1 = mkrun(INCIDENT_RUN, graph1)
p1, t1 = drive(run1)
check("run 1 completed (fake children answered)", (run1 / "events.jsonl").exists(), p1.stdout + p1.stderr[-500:])

ev1 = [json.loads(l) for l in (run1 / "events.jsonl").read_text().splitlines()]
recs1 = {f[:-5]: jload(run1 / "nodes" / f, {}) for f in os.listdir(run1 / "nodes") if f.endswith(".json")}
solo_skey = recs1["solo"].get("skey", "")
inc_skey = recs1[INCIDENT_NODE].get("skey", "")
lab_skeys = [e["skey"] for e in ev1 if e.get("event") == "node.started" and e.get("node") == LABEL_NODE]
dyn_items = sorted((e for e in ev1 if e.get("event") == "item.started"), key=lambda e: e["index"])

# (A) every captured production-argv title fits the core budget
check("captured titles: run 1 non-empty", len(t1) >= 5, t1)
check("every run-1 title <= 100", all(len(x) <= 100 for x in t1), [len(x) for x in t1])
check("incident-shaped node aliased in argv", len(inc_skey) <= 90 and f":{INCIDENT_NODE}:" not in inc_skey,
      f"inc_skey={inc_skey!r} len={len(inc_skey)}")

# (B) short-title bytes given identical inputs are preserved (legacy formula verbatim)
efp_solo = wfcommon.efp(byid, byid["solo"])[:8]
check("solo key byte-identical to the pre-budget formula",
      re.fullmatch(re.escape(f"wf:{run1.name}:solo:{efp_solo}.") + r"[0-9a-f]{6}", solo_skey or "") is not None,
      solo_skey)
check("solo argv title is <skey>#a0", f"{solo_skey}#a0" in t1, solo_skey)
argv1 = (HOME / f"argv-{run1.name}.log").read_text()
_solo_line = [ln for ln in argv1.splitlines() if f"{solo_skey}#a0" in ln]
check("unlabelled spawn carries no --display-title (pair bytes unchanged)",
      bool(_solo_line) and "--display-title" not in _solo_line[0] and ("--display-title Lane label" in argv1),
      _solo_line)
check("labelled alias spawn carries the display pair",
      any(f"{s}#a0 --create-if-missing --display-title Lane label" in argv1 for s in lab_skeys), lab_skeys)

# (C) the alias is the full-node digest rule, and logical ids never shortened
if lab_skeys:
    _dg = hashlib.sha256(("wf-skey-node\0" + str(LABEL_NODE)).encode("utf-8")).hexdigest()[:12]
    check("label key carries the sha256 alias of the FULL node id", f":~{_dg}:" in lab_skeys[0], lab_skeys[0])
check("node record keeps the FULL logical id (alias is title-only)",
      (run1 / "nodes" / f"{INCIDENT_NODE}.json").exists() and recs1[INCIDENT_NODE].get("status") == "done")
_cap_art = jload(run1 / "fanout-inputs" / f"{DYN_NODE}.json")
_dyn_bases = {e["skey"] for e in dyn_items}
check("dynamic fan-out under an aliased id captures under the ALIAS key (artifact path keeps the full id)",
      isinstance(_cap_art, dict) and _dyn_bases and all(b in json.dumps(_cap_art) for b in _dyn_bases),
      _dyn_bases)
check("all three dynamic items aliased", len(dyn_items) == 3 and
      all(f":{DYN_NODE}:" not in e["skey"] for e in dyn_items), [e["skey"] for e in dyn_items])

# ---- run 3: incident node under a progressed malformed_turn death. The bounded
# (tool-progress) ladder's re-drive is a FRESH SESSION — law #5/#102: "the fresh
# skey keeps it a fresh session" — so it mints a FRESH NONCE under the same alias
# base and opens at generation #a0, exactly as it did pre-budget (edge receipt E2:
# the `#a<attempt>` advance belongs to the schema-correction ladder alone, the one
# suffix-advancing path — guard `attempt < 1`, SAME skey; lease-busy/transient/
# amend re-drives all stay #a0). Different ladders carry different suffix rules;
# the budget law over ALL of them: every title <= 100, the fresh-nonce policy
# survives (distinct full titles per spawn), and the committed record replays the
# EXACT adopted reference — its stored skey plus that attempt's own suffix bytes.
graph3 = {"name": "sb3", "nodes": [{"id": INCIDENT_NODE, "type": "agent", "goal": "TOOLCALL541"}]}
run3 = mkrun("20990101-000001-ship20-poteto-runner-retry", graph3)
p3, t3 = drive(run3, extra_env={"FAKE_MODE": "toolcall_text_541", "FAKE_RC": "1",
                                "FAKE_ATTEMPT_DIR": str(HOME / "att3")})
rec3 = jload(run3 / "nodes" / f"{INCIDENT_NODE}.json", {})
check("progressed malformed death re-drove (2 spawns)", len(t3) == 2, t3)
check("every respawned title <= 100", all(len(x) <= 100 for x in t3), [len(x) for x in t3])
_fam3 = {x.rsplit("#a", 1)[0].rsplit(".", 1)[0] for x in t3}
check("bounded re-drive keeps the fresh-nonce law: distinct full titles, one key "
      "family, every spawn opens at #a0",
      len(set(t3)) == 2 and len(_fam3) == 1
      and all(x.rsplit("#a", 1)[1] == "0" for x in t3)
      and all(re.fullmatch(r"wf:[^:]+:~[0-9a-f]{12}:[0-9a-f]{8}\.[0-9a-f]{6}#a0", x) for x in t3), t3)
check("record replays the exact adopted reference of its own attempt (resume bytes)",
      bool(rec3.get("skey")) and t3[-1] == f"{rec3['skey']}#a0" and len(rec3["skey"]) <= 90
      and rec3.get("attempts") == 2
      and (rec3.get("attempts_log") or [{}])[0].get("error_class") == "malformed_turn",
      (rec3.get("skey"), t3))
# the OTHER ladder, same over-budget identity: a schema-correction re-drive (rc=0,
# schema-invalid fence) is the path that ADVANCES the suffix — same skey, #a0 then
# #a1 — and it too lands inside the budget. Requiring the bounded ladder to copy
# this rule would confuse the ladders; pinning it here proves the advance survives
# aliasing (retry/amend attempt law holds byte-for-byte, changelog pin).
graph3c = {"name": "sb3c", "nodes": [{"id": INCIDENT_NODE, "type": "agent", "goal": "qh6-budget",
                                      "schema": {"type": "object",
                                                 "properties": {"result": {"type": "string"}},
                                                 "required": ["result"]},
                                      "resume_hint": True}]}
run3c = mkrun("20990101-000003-ship20-poteto-runner-retry", graph3c)
p3c, t3c = drive(run3c, extra_env={"FAKE_MODE": "seed_schema_qh6", "FAKE_API_CALLS": "0",
                                   "FAKE_ATTEMPT_DIR": str(HOME / "att3c")})
rec3c = jload(run3c / "nodes" / f"{INCIDENT_NODE}.json", {})
check("schema-correction ladder advances #a0 -> #a1 under the SAME aliased key, every title <= 100",
      len(t3c) == 2 and t3c[1] == t3c[0][:-1] + "1"
      and all(len(x) <= 100 and f":{INCIDENT_NODE}:" not in x for x in t3c)
      and rec3c.get("status") == "done", (t3c, rec3c.get("status")))
check("correction record replays the advanced reference it adopted",
      bool(rec3c.get("skey")) and t3c[1] == f"{rec3c['skey']}#a1", rec3c.get("skey"))
# ---- run 4: zero-progress transport deaths — the transient ladder's FRESH
# skey per respawn (fresh-nonce policy), all under one alias key family, all #a0
run4 = mkrun("20990101-000002-ship20-poteto-runner-retr", graph3)
p4, t4 = drive(run4, extra_env={"FAKE_MODE": "transport", "FAKE_API_CALLS": "0"})
uniq4 = sorted(set(t4))
_bases4 = sorted({x.split("#a")[0].rsplit(":", 1)[0] for x in uniq4})
check("transient lane respawned >= 2 fresh keys", len(uniq4) >= 2 and len(t4) == len(uniq4), t4)
check("every transient respawn title <= 100", all(len(x) <= 100 for x in uniq4), [len(x) for x in uniq4])
check("respawns share ONE key family with fresh nonce tails (nonce policy survives budgeting)",
      len(_bases4) == 1 and all(x.endswith("#a0") for x in uniq4) and len(uniq4) >= 2, uniq4)

# Stop-notification: the ledger row corroborates the ALIAS skey, stop.request drops.
(run3 / "stop.request").write_text("")
_drop = wfcommon.stopped_process_notification(session_title=t3[-1])
check("stopped_process_notification accepts the alias title (regex + ledger corroboration)",
      _drop == {"action": "drop"}, (_drop, t3[-1]))

# ---- run 2: one fan-out node whose item rows MIX formats (upgrade straddle) --
graph2 = {"name": "sb2", "nodes": [
    {"id": MIX_NODE, "type": "agent", "goal": "OK {item}", "budget": {"tokens": 999999},
     "fanout": {"items": [f"i{n}" for n in range(13)], "goal": "OK {item}", "quorum_mode": "all"}},
]}
run2 = mkrun(MIX_RUN, graph2, budget=999999)
p2, t2 = drive(run2)
ev2 = [json.loads(l) for l in (run2 / "events.jsonl").read_text().splitlines()]
it2 = {e["index"]: e["skey"] for e in ev2 if e.get("event") == "item.started"}
efp_mix = wfcommon.efp({MIX_NODE: graph2["nodes"][0]}, graph2["nodes"][0])[:8]
nat_pfx = f"wf:{run2.name}:{MIX_NODE}"
dg_mix = hashlib.sha256(("wf-skey-node\0" + MIX_NODE).encode("utf-8")).hexdigest()[:12]
ali_pfx = f"wf:{run2.name}:~{dg_mix}"
check("boundary identity: items 0..9 keep natural bytes (title exactly 100 worst-case)",
      all((it2.get(i) or "").startswith(f"{nat_pfx}:{i}:{efp_mix}.") for i in range(10)), it2)
check("boundary identity: items 10..12 alias (worst-case natural title is 101)",
      all((it2.get(i) or "").startswith(f"{ali_pfx}:{i}:{efp_mix}.") for i in (10, 11, 12)), it2)
check("every run-2 title <= 100 in argv", all(len(x) <= 100 for x in t2), [len(x) for x in t2])

# Seed state.db: pre-upgrade NATURAL rows (old runner minted natural bytes for
# item 10 at a0) beside the run's real ALIAS rows (a1) and a natural item 0 row.
db = HOME / "state.db"
c = sqlite3.connect(db)
c.execute("create table if not exists sessions (id text primary key, title text, model text, billing_provider text,"
          " input_tokens int, output_tokens int, cache_read_tokens int, reasoning_tokens int,"
          " api_call_count int, tool_call_count int, estimated_cost_usd real, last_activity_at real,"
          " last_activity_description text, ended_at real, started_at real)")
now = time.time()


def srow(sid, title, ti):
    c.execute("insert into sessions values (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
              (sid, title, "test-model", "provider-a", ti, 0, 0, 0, 1, 0, 0.0, now, "", now, now - 5))


old_nat_10 = f"{nat_pfx}:10:{efp_mix}.0dead10"      # pre-fix bytes for item 10 (fits at a0: 97)
srow("x1", old_nat_10 + "#a0", 1000)
srow("x2", it2[0] + "#a0", 55)                       # natural row for item 0 (run's real key)
srow("x3", it2[10] + "#a1", 110)                     # post-fix alias row for item 10 (run's real key)
srow("x4", "wf:OTHER-RUN:solo:deadbeef.aaaaaa#a0", 4242)  # foreign run — never folds
c.commit()
c.close()

cm = wfcommon.child_metrics(run2.name, HOME)
check("child_metrics folds BOTH forms under the run prefix (LIKE keeps the run segment verbatim)",
      set(cm) == {nat_pfx + ":0:" + efp_mix + "." + it2[0].rsplit(".", 1)[1],
                  old_nat_10,
                  ali_pfx + ":10:" + efp_mix + "." + it2[10].rsplit(".", 1)[1]}, sorted(cm))

sys.path.insert(0, str(BUILD / "dashboard"))
import plugin_api  # noqa: E402
view = plugin_api._view(run2, full=True)
mix_items = (view["nodes"][MIX_NODE].get("item_metrics") or {})
check("dashboard: item 0 (natural) folds", mix_items.get("0", mix_items.get(0, {}).get("tokens_in")) == 55,
      mix_items)
_fold10 = (mix_items.get("10") or mix_items.get(10) or {}).get("tokens_in")
check("dashboard: item 10 sums the pre-fix natural row AND the alias row across formats", _fold10 == 1110,
      mix_items)
check("dashboard: node fold spans both formats",
      view["nodes"][MIX_NODE]["metrics"]["tokens_in"] == 1165, view["nodes"][MIX_NODE]["metrics"])
st = door.act_status({"run_id": run2.name})
check("door status folds both formats into the node line", "1165\u25b80" in json.dumps(st, ensure_ascii=False),
      json.dumps(st)[:400])
state = wfcommon.run_state(run2)
_bd = (state.get("budget") or {}).get("per_node", {}).get(MIX_NODE)
expect_spent = wfcommon.budget_tokens(cm[old_nat_10]) + sum(
    wfcommon.budget_tokens(cm[k]) for k in cm if k in (nat_pfx + ":0:" + efp_mix + "." + it2[0].rsplit(".", 1)[1],
                                                       ali_pfx + ":10:" + efp_mix + "." + it2[10].rsplit(".", 1)[1]))
check("RunBudget spent view folds both formats", _bd and _bd.get("spent_tokens") == expect_spent, (_bd, expect_spent))

# ---- core-validator boundary (probed on the real implementation when present)
try:
    from persistence.conversation.sessions import MAX_TITLE_LENGTH as CORE_MAX, sanitize_title as core_sanitize
except Exception:
    core_sanitize = None
    check("core persistence importable (PYTHONPATH unset: law pinned by constant)", True)
if core_sanitize:
    check("pinned budget == core MAX_TITLE_LENGTH",
          CORE_MAX == getattr(wfcommon, "SKEY_TITLE_BUDGET", 100), CORE_MAX)
    _bad = []
    for _t in t1 + t2 + t3 + t4:
        try:
            if core_sanitize(_t) != _t:
                _bad.append(_t)
        except ValueError as exc:            # the exact incident refusal, on production argv bytes
            _bad.append(f"{_t} (len {len(_t)}): {exc}")
    check("core sanitize_title ACCEPTS every captured production-argv title (no refusal, bytes unchanged)",
          not _bad, _bad)
    try:
        core_sanitize(INCIDENT_TITLE)
        check("core refuses the 106-char incident title", False, "no ValueError")
    except ValueError as exc:
        check("core refuses the 106-char incident title (live reproduction)", "Title too long" in str(exc), exc)

# ---- helper/unit phase --------------------------------------------------------
_bases = getattr(wfcommon, "skey_bases", None)
_base_for = getattr(wfcommon, "skey_base_for", None)
check("wfcommon exports skey_bases/skey_base_for (budget rule in the shared reader module)",
      callable(_bases) and callable(_base_for))
if callable(_bases) and callable(_base_for):
    n1 = "prefix-node-" + "a" * 52                   # 64: shares 62 leading chars with n2
    n2 = "prefix-node-" + "a" * 51 + "b"             # 64: differs ONLY in the last char
    a1, a2 = _bases("some-run", n1)[1], _bases("some-run", n2)[1]
    check("shared-prefix nodes cannot collide under the alias (full digest, no truncation)", a1 != a2, (a1, a2))
    check("shared-prefix RUNS cannot collide under the alias",
          _bases("run-share-1", n1)[1] != _bases("run-share-2", n1)[1])
    check("siblings differ by the literal index segment, not the digest",
          _base_for(MIX_RUN, MIX_NODE, 10) == _base_for(MIX_RUN, MIX_NODE, 11))
    check("index segments stay decimal", _base_for(MIX_RUN, MIX_NODE, 10) == ali_pfx
          and _base_for(MIX_RUN, MIX_NODE, 3) == nat_pfx)
    seg = _bases("r", n1)[1].split(":")[-1]
    check("alias segment: `~` + lowercase hex, outside the node-id grammar",
          re.fullmatch(r"~[0-9a-f]{12}", seg) is not None, seg)
    max_run = "20990101-235959-" + "z" * 24 + "-9"   # door-minted max: ts + slug(24) + a collision suffix
    worst = len(_bases(max_run, n1)[1]) + len(":999999") + wfcommon.SKEY_TAIL_LEN + wfcommon.SKEY_SUFFIX_HEADROOM
    check("max-legal identity (run 42, node 64, index 999999, attempt 999999) titles <= 100",
          worst <= wfcommon.SKEY_TITLE_BUDGET, worst)
    check("fit decision depends only on (run, node): the same node indexes the same alias base",
          _bases(MIX_RUN, MIX_NODE)[1] == ali_pfx)
    import node_telemetry
    check("telemetry join key survives the alias (tail segment keeps its position)",
          node_telemetry.node_key(ali_pfx + ":10:" + efp_mix + ".abcdef") == ali_pfx + ":10")

print("\n" + ("FAILURES: %d" % fails if fails else "ALL GREEN"))
sys.exit(1 if fails else 0)
