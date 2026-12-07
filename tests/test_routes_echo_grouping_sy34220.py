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
         test — AND keeps the recovery instruction (the knob the operator turns).
  S8     echo bytes follow the distinct-resolved-route count, not the number of
         authored spellings, with EXACT row/node/variant membership over three
         spellings (a nine-node fixture that silently lost one id passed the
         byte-only check).
The 12-07 re-review's blocker B (six mutants survived this file) is answered by
the guards below, each pinned against the mutation named on it:
  S9  validate issues NO ping on routes it COULD ping (the old offline check used
      an un-pinnable pair, so "validate pings a copy of the pinned routes" lived).
  S10 liveness is IN the group key (one resolved route observed dead by a warn-only
      node and alive by a #116-substituted node is TWO rows), and per-node partial
      evidence (`provider_override`, `substituted_from`, `note`) survives the
      collapse — asserted against a snapshot of the exact dict the gates produced.
  S11 the plain CLI prints each authored value under its OWN label: joining
      `provider + "/" + model` re-fuses a prefix the resolver just stripped, so an
      author of `provider: openai, model: openai/m-1` was shown the route
      `openai/openai/m-1` — a route nobody wrote and no resolver emits. A spelling
      a whole group wrote names the whole group, not one representative id.
Hermetic (sandboxed HOME, fake launcher, ping stubbed, runner spawn stubbed).
Stdlib-only; PASS/FAIL lines; exit 0 = green.
"""
import copy
import importlib.util, json, os, subprocess, sys, tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE / "tests"))
tmp_dir = tempfile.TemporaryDirectory(prefix=".tmp-rtg-", dir=HERE / "tests")
os.environ["HERMES_HOME"] = str(tmp_dir.name)
os.environ["WF_RUNS_ROOT"] = str(Path(tmp_dir.name) / "workflows")
os.environ["HERMES_WF_HERMES_BIN"] = str(HERE / "tests" / "fake")
os.environ["WF_QUOTA_CACHE"] = str(Path(tmp_dir.name) / "quota-cache.json")
ALIASES = ("  aliases:\n    alias-a: prov-a/model-a\n    alias-m: openai/m-1\n")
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
def alias_graph(n_prefixed=1, opt_out=True, alx=0):
    def node(nid, model, provider="openai"):
        n = {"id": nid, "type": "agent", "goal": "x", "model": model}
        if provider:
            n["provider"] = provider
        if opt_out:
            n["require_route"] = False
        return n
    nodes = [node("bare", "m-1")]
    nodes += [node(f"pref{i}", "openai/m-1") for i in range(n_prefixed)]
    # A third authored spelling of the SAME resolved route: a seat alias whose
    # target names that pair, authored with no provider byte at all.
    nodes += [node(f"alx{i}", "alias-m", provider=None) for i in range(alx)]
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
check("the refusal states the recovery KNOB, not only the dead fact",
      "require_route: false ON THAT NODE" in ref.get("error", "")
      and "repoint it" in ref.get("error", ""), ref.get("error", ""))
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

# The other refusal branch makes a DIFFERENT operator decision (accept a ladder
# answer rather than repoint), so its copy is pinned separately: a mutation that
# dropped the knob from either branch left a refusal with no instruction.
door._ping_route_once = lambda p, m: {"liveness": "unknown", "wrong_route": True,
                                      "note": "answered model=seat-default"}
wref = door.act_run({"graph": alias_graph(1, opt_out=False)})
check("a fallback-ladder surprise refuses and states ITS recovery instruction",
      "FALLBACK LADDER" in wref.get("error", "")
      and "accept fallback with require_route: false ON THAT NODE" in wref.get("error", ""),
      wref.get("error", ""))
check("the surprise refusal echoes grouped rows carrying its own liveness",
      isinstance(wref.get("routes"), list) and len(wref["routes"]) == 1
      and wref["routes"][0].get("liveness") == "unknown"
      and wref["routes"][0].get("nodes") == ["bare", "pref0"],
      json.dumps(wref.get("routes"))[:400])
door._ping_route_once = lambda p, m: (pings.append((p, str(m))), {"liveness": "alive"})[1]

# --- 8. bytes follow distinct routes, not authored spellings --------------------
# The held check kept this fixture at TWO spellings and compared ONLY bytes, so a
# projection that lost one node's id never moved the number. Pin exact membership
# over THREE spellings of one route — a bare id, that id carrying its redundant
# prefix, and a seat alias naming the pair — then price the scaling separately.
SPELLED = alias_graph(8, alx=1)
SPELL_IDS = sorted(n["id"] for n in SPELLED["nodes"])
srows = json.loads(door.handle({"action": "run", "graph": SPELLED,
                                "dry_run": True}))["routes"]
check("10 nodes across THREE spellings of one route echo exactly ONE row",
      isinstance(srows, list) and len(srows) == 1, json.dumps(srows)[:400])
check("the row names every node exactly once (a dropped id FAILS, not a byte delta)",
      named_ids(srows) == SPELL_IDS and (srows or [{}])[0].get("nodes") == SPELL_IDS,
      json.dumps(srows)[:400])
check("all three authored spellings survive, each naming the ids that wrote it",
      (srows or [{}])[0].get("requested_variants") == [
          {"value": {"provider": None, "model": "alias-m"}, "nodes": ["alx0"]},
          {"value": {"provider": "openai", "model": "m-1"}, "nodes": ["bare"]},
          {"value": {"provider": "openai", "model": "openai/m-1"},
           "nodes": [f"pref{i}" for i in range(8)]}],
      json.dumps(srows)[:700])
WIDE = alias_graph(18, alx=2)
wide_rows = json.loads(door.handle({"action": "run", "graph": WIDE,
                                    "dry_run": True}))["routes"]
check("20 spellings of one route still echo ONE row naming all 20 ids",
      len(wide_rows or []) == 1
      and (wide_rows or [{}])[0].get("nodes") == sorted(n["id"] for n in WIDE["nodes"]),
      json.dumps(wide_rows)[:300])
b_spelled = len(json.dumps(srows))
_wide_nodes = len(WIDE["nodes"]) - len(SPELLED["nodes"])
_wide_d = len(json.dumps(wide_rows)) - b_spelled
check(f"a node joining an echoed route costs its id, not a row copy"
      f" ({_wide_d} B / {_wide_nodes} nodes)",
      0 <= _wide_d <= _wide_nodes * 25,
      f"d={_wide_d} over {_wide_nodes} nodes = {_wide_d / _wide_nodes:.1f} B/node")

# --- 9. validate's offline guarantee, measured on routes it COULD ping ----------
# The held guard measured the no-ping claim on `default_pair_graph()`, whose pairs
# are UNPINNABLE, so a mutation that made validate ping a COPY of the pinned
# routes moved no number. Measure the seam where the claim actually matters.
door._ping_route_once = lambda p, m: (pings.append((p, str(m))), {"liveness": "alive"})[1]
pings.clear()
door.act_validate({"graph": alias_graph(4)})
check("validate issues ZERO pings even when every node pins a real provider+model",
      pings == [], pings)
_vrows = door.act_validate({"graph": alias_graph(4)})["resolved_routes"]
check("and its rows carry no ping partial at all (nothing was observed)",
      all("liveness" not in r and "retry_after_s" not in r for r in _vrows),
      json.dumps(_vrows)[:400])

# --- 10. liveness is IN the group key; per-node evidence is not aggregate --------
# One resolved route can honestly carry TWO rows at the same instant: a warn-only
# node that watched the preflight call the route dead (retry 61), and a node whose
# own dead pin the #116 substrate walked to a LATER rung that pinged alive onto
# that same route (the ladder law — a rung serves only on its own ping). Keying
# on the resolved pair alone merges them and rewrites the substituted node as dead.
# The 12-07 re-review's survivor: every row here was single-member, so each of
# `provider_override`, `substituted_from`, `note`, `retry_after_s` was trivially
# "carried by every node of its row" — and a projection that drops a field some
# member lacks (skipping any field where its carrier count differs from the row's
# node count) lost the fact and passed. Every partial field now rides a row with an
# EQUAL-LIVENESS peer that carries none of it, and the checks are per member: the
# fact must surface as a `<field>_variants` naming exactly its carrier, the peer's
# rebuild must not gain it, and the post-gate dict must rebuild exactly.
os.environ["WF_CONFIDENCE_SUBSTRATE"] = "alt/live-model,alt/dead-model"
_SEQ = {("alt", "dead-model"): [{"liveness": "dead", "retry_after_s": 61,
                                 "note": "HTTP 404"},
                                {"liveness": "alive"}],
        ("alt", "live-model"): [{"liveness": "alive"}, {"liveness": "alive"},
                                {"liveness": "dead", "note": "HTTP 418"}],
        ("alt", "dead2-model"): [{"liveness": "dead", "retry_after_s": 77,
                                  "note": "HTTP 403"}],
        ("prov-a", "model-a"): [{"liveness": "alive"}]}


def mixed_graph():
    return {"name": "mixed",
            "defaults": {"provider": "inherited-prov", "model": "seat-default"},
            "nodes": [
                {"id": "a-deadpin", "type": "agent", "goal": "x", "provider": "alt",
                 "model": "dead-model", "require_route": False},
                {"id": "c-subs", "type": "agent", "goal": "x", "provider": "alt",
                 "model": "dead-model"},
                {"id": "b-flapper", "type": "agent", "goal": "x", "provider": "alt",
                 "model": "dead2-model"},
                {"id": "d-alias", "type": "agent", "goal": "x", "model": "alias-a"},
                {"id": "f-direct", "type": "agent", "goal": "x", "provider": "prov-a",
                 "model": "model-a", "require_route": False},
                {"id": "g-direct", "type": "agent", "goal": "x", "provider": "alt",
                 "model": "live-model", "require_route": False},
            ]}


def _scripted(p, m):
    seq = _SEQ[(p, str(m))]
    pings.append((p, str(m)))
    return dict(seq.pop(0) if len(seq) > 1 else seq[0])


door._ping_route_once = _scripted
pings.clear()
snap = {}
_real_echo = door._routes_echo
door._routes_echo = lambda r: (snap.update(routes=copy.deepcopy(r)), _real_echo(r))[1]
mrows = json.loads(door.handle({"action": "run", "graph": mixed_graph(),
                                "dry_run": True}))["routes"]
door._routes_echo = _real_echo
door._ping_route_once = lambda p, m: (pings.append((p, str(m))), {"liveness": "alive"})[1]
os.environ.pop("WF_CONFIDENCE_SUBSTRATE", None)

check("one resolved route observed two ways echoes TWO rows (liveness is a key)",
      isinstance(mrows, list) and len(mrows) == 4, json.dumps(mrows)[:800])
rb = rebuild(mrows)
dead_row = row_for(mrows, "a-deadpin")
check("the warn-only node keeps its own DEAD row on the route a rung later pinged alive",
      dead_row.get("liveness") == "dead"
      and dead_row.get("resolved") == {"provider": "alt", "model": "dead-model"}
      and dead_row.get("retry_after_s") == 61
      and dead_row.get("nodes") == ["a-deadpin"], json.dumps(dead_row)[:400])
back_row = row_for(mrows, "b-flapper")
check("the node rung back onto the preflight-dead route owns the ALIVE row of that SAME route",
      back_row.get("liveness") == "alive"
      and back_row.get("resolved") == {"provider": "alt", "model": "dead-model"}
      and back_row.get("nodes") == ["b-flapper"]
      and back_row.get("substituted_from") == "alt/dead2-model"
      and back_row.get("retry_after_s") == 77, json.dumps(back_row)[:400])
check("liveness itself is never a variant field (it cannot disagree inside a row)",
      not any("liveness_variants" in r for r in mrows), json.dumps(mrows)[:600])
pair_row = row_for(mrows, "g-direct")
check("a substituted node shares its ALIVE row with an equal-liveness direct pin",
      pair_row.get("liveness") == "alive"
      and pair_row.get("resolved") == {"provider": "alt", "model": "live-model"}
      and pair_row.get("nodes") == ["c-subs", "g-direct"], json.dumps(pair_row)[:400])
check("every substitution fact on the shared row names ONLY its carrier",
      pair_row.get("substituted_from_variants") == [
          {"value": "alt/dead-model", "nodes": ["c-subs"]}]
      and pair_row.get("retry_after_s_variants") == [{"value": 61, "nodes": ["c-subs"]}]
      and [(el.get("nodes"), "confidence_substrate" in el.get("value", ""))
           for el in pair_row.get("note_variants") or []] == [(["c-subs"], True)],
      json.dumps(pair_row)[:600])
check("the shared row carries no inline copy of a field one member lacks",
      not any(k in pair_row for k in ("substituted_from", "note", "retry_after_s")),
      json.dumps(pair_row)[:400])
check("the peer rebuilds without the substitution evidence",
      all(k not in rb["g-direct"] for k in ("substituted_from", "note", "retry_after_s")),
      json.dumps(rb.get("g-direct"), sort_keys=True)[:400])
check("the carrier rebuilds with all three facts",
      rb["c-subs"].get("substituted_from") == "alt/dead-model"
      and rb["c-subs"].get("retry_after_s") == 61
      and "confidence_substrate" in rb["c-subs"].get("note", ""),
      json.dumps(rb.get("c-subs"), sort_keys=True)[:400])
_ovr_row = row_for(mrows, "d-alias")
check("a provider_override names ONLY the alias node on the row it shares with a plain pin",
      _ovr_row.get("nodes") == ["d-alias", "f-direct"]
      and _ovr_row.get("provider_override_variants") == [
          {"value": {"from": "inherited-prov", "to": "prov-a", "named_by": "alias-a"},
           "nodes": ["d-alias"]}],
      json.dumps(_ovr_row)[:400])
check("the alias byte the author wrote survives the override it expanded through",
      {"value": {"provider": "inherited-prov", "model": "alias-a"},
       "nodes": ["d-alias"]} in (_ovr_row.get("requested_variants") or []),
      json.dumps(_ovr_row)[:400])
check("the peer pinning the route directly rebuilds with no override",
      "provider_override" not in rb["f-direct"],
      json.dumps(rb.get("f-direct"), sort_keys=True)[:400])
check("preflight pings each distinct pair once and each substrate rung answers on its own ping",
      pings == [("alt", "dead-model"), ("alt", "dead2-model"),
                ("prov-a", "model-a"), ("alt", "live-model"),
                ("alt", "live-model"), ("alt", "live-model"),
                ("alt", "dead-model")], pings)
same_dict(rebuild(mrows), snap.get("routes"),
          "the echo rebuilds the POST-GATE per-node dict (override, substitution, notes)")

# --- 11. the plain CLI restates each authored VALUE, never a re-fused token -------
# The JSON echo separates `provider` from `model` because the author's model byte
# may ALREADY carry the prefix (openai/openai/m-1 resolves to openai/m-1). The
# human surface must print each field the author wrote under its OWN label: the
# held printer concatenated them again and reported a token that resolves to a
# THIRD, unroutable provider/model pair.
def cli_validate(gname, gdict):
    gpath = Path(tmp_dir.name) / gname
    gpath.write_text(json.dumps(gdict))
    cp = subprocess.run([sys.executable, str(HERE / "wf.py"), "validate", str(gpath)],
                        cwd=str(HERE), capture_output=True, text=True, timeout=180,
                        env=dict(os.environ, HOME=str(tmp_dir.name)))
    return cp.returncode, cp.stdout.splitlines(), cp.stderr


_rc, _out, _err = cli_validate("cli-alias.json", alias_graph(1, alx=1))
check("CLI validate exits 0 on a valid graph", _rc == 0,
      f"rc={_rc} {_err[-400:]} {_out[-3:]}")
check("CLI states the resolved route once for the group",
      "  alx0, bare, pref0 -> openai/m-1" in _out, _out)
check("CLI prints an authored model that carries its prefix WITHOUT re-fusing it",
      "      pref0 authored provider=openai model=openai/m-1" in _out, _out)
check("CLI prints an omitted provider as absent, not as a guessed prefix",
      "      alx0 authored model=alias-m" in _out, _out)
check("CLI never prints a route token it did not resolve to",
      not any("openai/openai/" in ln for ln in _out), _out)
check("CLI stays silent on the spelling that IS the resolved route",
      not any("bare authored" in ln for ln in _out), _out)
_rc2, _out2, _err2 = cli_validate("cli-mixed.json", mixed_graph())
check("CLI prints an inherited provider as the byte the author wrote, labeled",
      _rc2 == 0 and "      d-alias authored provider=inherited-prov model=alias-a" in _out2,
      f"rc={_rc2} {_out2[-6:]} {_err2[-300:]}")
check("a labeled provider cannot be read as the resolved provider",
      not any("inherited-prov/prov-a" in ln for ln in _out2), _out2)
_UNIFORM = {"name": "cli-uniform",
            "defaults": {"provider": "inherited-prov", "model": "seat-default"},
            "nodes": [{"id": f"al{i}", "type": "agent", "goal": "x", "model": "alias-a"}
                      for i in (1, 2, 3)]}
_rc3, _out3, _err3 = cli_validate("cli-uniform.json", _UNIFORM)
check("a spelling the WHOLE group wrote names the whole group, not one id",
      _rc3 == 0 and "  al1, al2, al3 -> prov-a/model-a" in _out3
      and "      al1, al2, al3 authored provider=inherited-prov model=alias-a" in _out3,
      f"rc={_rc3} {_out3} {_err3[-300:]}")

print(f"\n{'ALL PASS' if not fails else f'{fails} FAIL'}")
sys.exit(1 if fails else 0)
