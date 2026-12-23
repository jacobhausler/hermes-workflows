"""w2-29 (D44) — amend's two-file commit is RECONCILED, never left half-landed.

Finding: `act_amend` appends its amends.jsonl row (:6804-6810) BEFORE it
atomically replaces graph.json (:6811-6813). A crash between the two leaves a
ledger row naming a graph that never landed; nothing re-reads the pair, and the
derived revision token's seq half is the ledger's LINE COUNT
(`wfcommon.graph_revision`), so the head moves for an amendment that did not
happen and a retry appends a second row for one intent.

The law this file pins (agent decision D44, `remediation-plan.json`):
  * at the door, BEFORE any read of graph.json, the last COMPLETE amends row's
    `new` is re-applied through tmp+os.replace when it differs from the on-disk
    bytes — completion, never rollback;
  * the repair is idempotent (a reconciled pair is a byte-equal no-op and writes
    nothing) and forward-only: a TORN tail is never reconciled, because the line
    it swallowed may carry a LATER graph and "repairing" from the row before it
    would roll that graph back;
  * one serializer owns graph.json bytes, in the write and in the comparison;
  * an appended row is always a LINE (an unterminated tail is closed first), so a
    torn write can never merge two intents into one unparseable record;
  * the applied reply names the repair (`graph_commit_repaired`), and the amend's
    own ledger row then records the repaired graph as its `old`.

Hermetic: isolated HOME/HERMES_HOME/TMPDIR, no network, respawn stubbed.
Run: python3 tests/test_amend_commit_repair_axy.py   (exit code is the verdict)
"""
import hashlib, importlib, json, os, sys, tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
BUILD = HERE.parent
sys.path.insert(0, str(BUILD))

_tmp = tempfile.TemporaryDirectory(
    prefix=".tmp-axy29-", dir=os.environ.get("TMPDIR") or str(HERE))
HOME = Path(_tmp.name)
os.environ["HOME"] = str(HOME)
os.environ["HERMES_HOME"] = str(HOME)
os.environ["WF_RUNS_ROOT"] = str(HOME / "workflows")
os.environ["WORKFLOW_AMEND_RELOAD_WAIT_S"] = "0.2"
(HOME / "config.yaml").write_text(
    "model:\n  default: seat-model-a\n  aliases:\n"
    "    tier-mid: synth/synth-model-b\n    tier-top: synth/synth-model-c\n")

door = importlib.import_module("__init__")
import wf_test_isolation as _iso; _iso.install(door)  # pin settings.runs_root

door._CTX = type("Ctx", (), {"get_config": lambda self, k, d=None:
    {"worker": "seat-model-a", "manager": "tier-mid", "frontier": "tier-top"} if k == "models" else d})()
door._ping_route_once = lambda p, m: {"liveness": "unknown"}   # no network
RESPAWN = []
door._respawn_runner = lambda r: RESPAWN.append(Path(r).name)

RUNS = Path(os.environ["WF_RUNS_ROOT"])
FAILS = []


def check(name, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + name
          + (f"  [{detail}]" if detail and not cond else ""))
    if not cond:
        FAILS.append(name)


def sha16(data):
    return hashlib.sha256(data).hexdigest()[:16]


def node(nid, goal):
    return {"id": nid, "type": "agent", "goal": goal, "model": "manager"}


def G0():
    return {"name": "probe-axy29", "nodes": [node("a", "v0")]}


def G1():
    # the phantom amend's graph: one node ADDED
    return {"name": "probe-axy29", "nodes": [node("a", "v0"), node("b", "v0b")]}


def G2():
    # the amendment this test submits: a's goal moves, roster unchanged from G1
    return {"name": "probe-axy29", "nodes": [node("a", "v2"), node("b", "v0b")]}


def seed(rid):
    r = RUNS / rid
    (r / "nodes").mkdir(parents=True)
    (r / "graph.json").write_bytes(json.dumps(G0()).encode())
    (r / "run.json").write_text(json.dumps({"name": "probe-axy29"}))
    (r / "runner.lock").touch()
    (r / "events.jsonl").write_text('{"ts":"T0","event":"run.started"}\n')
    return r


def phantom_row():
    return {"at": "T1", "old": G0(), "new": G1(), "base_revision": "0:x", "cas": False}


def landed(r):
    return json.dumps(G1(), ensure_ascii=False, indent=2).encode()


def rows(r):
    p = r / "amends.jsonl"
    return p.read_text().splitlines() if p.exists() else []


# ---- T1: a phantom row is COMPLETED before any read of the graph -------------
r = seed("20990101-000085-fixture")
(r / "amends.jsonl").write_text(json.dumps(phantom_row()) + "\n")
g1 = landed(r)
out = door.act_amend({"run_id": r.name, "graph": G2(), "dry_run": True})
check("T1 dry_run answers ok", out.get("ok") is True and out.get("dry_run"), str(out)[:240])
check("T1 graph.json now holds the ledger row's `new` bytes, byte-exact",
      (r / "graph.json").read_bytes() == g1,
      (r / "graph.json").read_text()[:160])
check("T1 the reply names the repaired revision",
      out.get("graph_commit_repaired") == f"1:{sha16(g1)}",
      str(out.get("graph_commit_repaired")))
# the discriminator: b is in the phantom row's graph. A preview over the
# UN-repaired base would report b as ADDED — the base read is the repaired one.
check("T1 the PREVIEW read the repaired graph (b already landed: never 'added')",
      out.get("added") == [], f"added={out.get('added')}")
check("T1 the dry_run wrote nothing else (no restart marker, ledger untouched)",
      not (r / "restart.request").exists() and len(rows(r)) == 1, str(rows(r))[:200])

# ---- T2: the repair is IDEMPOTENT -------------------------------------------
out2 = door.act_amend({"run_id": r.name, "graph": G2(), "dry_run": True})
check("T2 a reconciled pair is a byte-equal no-op",
      (r / "graph.json").read_bytes() == g1 and "graph_commit_repaired" not in out2,
      str(out2)[:200])
check("T2 and it appended no ledger row", len(rows(r)) == 1, str(rows(r))[:200])

# ---- T3: the applied amend records the REPAIRED graph as its own base -------
out3 = door.act_amend({"run_id": r.name, "graph": G2()})
check("T3 the applied amend answers ok", out3.get("ok") is True, str(out3)[:240])
_lines = rows(r)
check("T3 two rows: one phantom (completed), one real", len(_lines) == 2, str(len(_lines)))
_row2 = json.loads(_lines[-1]) if _lines else {}
_c = door._common
_old2, _new2 = _c.amend_row_graphs(_row2, G1())
# est-043wk: after the first (whole-graph) row, an amend row is a delta-v1 row
# — its base is named by old_sha and resolves against the REPAIRED graph.
check("T3 the new row's base is the REPAIRED graph (delta row against it)",
      _row2.get("fmt") == "delta-v1" and _row2.get("old_sha") == _c.graph_content_sha(G1())
      and _old2 == G1(), str(_row2)[:200])
_landed2 = (r / "graph.json").read_bytes()
check("T3 graph.json holds the RESOLVED bytes the row records, head reads 2:<sha>",
      json.loads(_landed2) == _new2
      and _new2["nodes"][0]["goal"] == "v2" and len(_new2["nodes"]) == 2
      and out3.get("graph_revision") == f"2:{sha16(_landed2)}",
      str(out3.get("graph_revision")))

# ---- T4: a TORN tail is never reconciled (forward-only, no rollback) --------
rt = seed("20990101-000086-fixt")
(rt / "amends.jsonl").write_text(
    json.dumps(phantom_row()) + "\n" + '{"at": "T2", "old": ')
outt = door.act_amend({"run_id": rt.name, "graph": G2(), "dry_run": True})
check("T4 a torn ledger is not repaired (graph bytes still the pre-amend graph)",
      (rt / "graph.json").read_bytes() == json.dumps(G0()).encode()
      and "graph_commit_repaired" not in outt, str(outt)[:200])
# the torn row must not swallow the NEXT row: the append closes the tail first
outt2 = door.act_amend({"run_id": rt.name, "graph": G2()})
_lines = rows(rt)
_parsed = []
for line in _lines:
    try:
        _parsed.append(json.loads(line))
    except ValueError:
        _parsed.append(None)
check("T4 the append closed the torn tail: every later row is its own LINE",
      len(_lines) == 3 and _parsed[0] is not None and _parsed[1] is None
      and _parsed[2] is not None, str([type(x).__name__ for x in _parsed]))
check("T4 the applied graph is the SUBMITTED one — never a rollback",
      json.loads((rt / "graph.json").read_text()) == _parsed[2].get("new"),
      (rt / "graph.json").read_text()[:160])
check("T4 and the surviving row's `old` records what actually landed before it",
      (_parsed[2] or {}).get("old") == G0(), str((_parsed[2] or {}).get("old"))[:160])

# ---- T5: the append primitive on its own -----------------------------------
r5 = seed("20990101-000087-fixtur")
(r5 / "amends.jsonl").write_bytes(b'{"half": tru')      # an unterminated row
door._append_amend_row(r5, {"at": "T3", "new": G0()})
_l5 = (r5 / "amends.jsonl").read_bytes().split(b"\n")
check("T5 an unterminated tail is closed, and the new row lands on its own line",
      len(_l5) == 3 and _l5[0] == b'{"half": tru' and json.loads(_l5[1])["at"] == "T3"
      and _l5[2] == b"", str(_l5)[:200])
check("T5 the same primitive on a well-formed ledger adds exactly one line",
      (lambda: (door._append_amend_row(r5, {"at": "T4", "new": G0()}),
                len((r5 / "amends.jsonl").read_text().splitlines()) == 3)[1])(),
      (r5 / "amends.jsonl").read_text()[-120:])

# ---- T6: no ledger / no graph = nothing to reconcile ------------------------
r6 = seed("20990101-000088-fixtu")
check("T6 a run with no amends ledger is left untouched",
      door._amend_commit_repair(r6) is None
      and (r6 / "graph.json").read_bytes() == json.dumps(G0()).encode())

print()
if FAILS:
    print(f"FAILED {len(FAILS)}: {FAILS}")
    sys.exit(1)
print("ALL PASS")
