"""#459 G6 (est-xgop6): the meta.<node>.<key> record atom — RUNTIME teeth.

Author-test 1 (the divergence branch): a seat pinned to model A whose committed
record stamps served_model B. `when` branches on `meta.gen.served_model`, so the
drift arm runs and the on-family arm skips IN-RUN — the machine-check the board
says was impossible before (the audit was a prose read of run-dir records). The
same ref resolves as an explicit `inputs:` block, an output ref on the same node
still rides resolve_ref (no promotion: out.gen.result works, meta.gen.output is
the door's refusal — see the door test), and a record that never stamped the key
takes the missing-ancestor paths (when -> falsy, inputs -> not resolvable).
The #473 skip-sentinel law holds on the atom (the sentinel head is the NAMED
node, not the head word). Direct-call legs pin the predicate reader and the
sentinel without racing the scheduler.

Run: python3 tests/test_g6_meta_ref_atom_xgop6.py
"""
import json, os, shutil, subprocess, sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
BUILD = HERE.parent
home = HERE / "home-g6a"
if home.exists():
    shutil.rmtree(home)
home.mkdir()
os.environ["HERMES_HOME"] = str(home)
os.environ["WF_RUNS_ROOT"] = str(home / "workflows")  # est-2ek.1.762: HERMES_HOME alone is not a sandbox
sys.path.insert(0, str(BUILD))
import wfcommon  # noqa: E402
import wf  # noqa: E402

ok = 0
def check(cond, msg, detail=""):
    global ok
    assert cond, f"{msg} — {detail}"
    ok += 1; print("PASS", msg)


def run_graph(name, graph, seed=None):
    """Seed pre-committed node records (efp-stamped like the real commit), run
    wf.py to completion; return (run_dir, prompts, output)."""
    runs = home / "workflows"; runs.mkdir(exist_ok=True)
    run = runs / name
    shutil.rmtree(run, ignore_errors=True)
    (run / "nodes").mkdir(parents=True); (run / "gates").mkdir()
    (run / "graph.json").write_text(json.dumps(graph))
    (run / "run.json").write_text(json.dumps({"name": name, "hermes_bin": str(HERE / "fake"),
                                              "concurrency": 4, "node_timeout": 30,
                                              "started": "2099-01-01T00:00:00+00:00"}))
    byid = {n["id"]: n for n in graph["nodes"]}
    for nid, rec in (seed or {}).items():
        (run / "nodes" / f"{nid}.json").write_text(
            json.dumps({**rec, "efp": wfcommon.efp(byid, byid[nid]),
                        "fp_rule_version": wfcommon.FP_RULE_VERSION}))
    plog = home / f"{name}.prompts.log"
    if plog.exists():
        plog.unlink()
    p = subprocess.run([sys.executable, str(BUILD / "wf.py"), "run", name],
                       capture_output=True, text=True, timeout=120,
                       env={**os.environ, "HERMES_HOME": str(home), "WF_RUNS_ROOT": str(runs),
                            "FAKE_LOG": str(home / f"{name}.fake.log"),
                            "FAKE_PROMPT_LOG": str(plog)})
    prompts = plog.read_text().split("\n=====PROMPT=====\n")[1:] if plog.exists() else []
    return run, prompts, p.stdout + p.stderr


def rec_of(run, nid):
    f = run / "nodes" / f"{nid}.json"
    return json.loads(f.read_text()) if f.exists() else None


# pin A, the fake seat served B: drift arm takes, family arm skips, report gets
# the record fact as a labelled input block (alongside the plain output ref).
DIV = {"nodes": [
    {"id": "gen", "type": "agent", "goal": "produce", "model": "model-A"},
    {"id": "drift", "type": "agent", "after": ["gen"], "goal": "drift alarm",
     "when": "meta.gen.served_model != 'model-A'"},
    {"id": "onfam", "type": "agent", "after": ["gen"], "goal": "on-family path",
     "when": "meta.gen.served_model == 'model-A'"},
    {"id": "report", "type": "agent", "after": ["gen"], "goal": "carry the served fact",
     "inputs": ["meta.gen.served_model", "gen.result"]},
]}

# --- (1) divergence: the record stamps B under an A pin ----------------------------
run, prompts, out = run_graph("g6.divB", DIV, seed={
    "gen": {"status": "done", "output": {"result": "planned"}, "served_model": "model-B"}})
check((rec_of(run, "drift") or {}).get("status") == "done",
      "served!=pinned branches the drift arm IN-RUN", json.dumps(rec_of(run, "drift") or {}))
check((rec_of(run, "onfam") or {}).get("status") == "skipped",
      "the complementary family arm prunes on the same atom",
      json.dumps(rec_of(run, "onfam") or {}))
rpr = [p for p in prompts if "carry the served fact" in p]
check(len(rpr) == 1, "report spawned once", str(len(rpr)))
check("meta.gen.served_model" in rpr[0] and '"model-B"' in rpr[0],
      "the inputs block is labelled by the atom ref and carries the record's stamped value",
      rpr[0][:400])
check('"planned"' in rpr[0],
      "the plain output ref on the same node still rides resolve_ref (no promotion, no drift)")

# --- (2) the mirror: served == pinned flips BOTH branches ---------------------------
run2, _, _ = run_graph("g6.divA", DIV, seed={
    "gen": {"status": "done", "output": {"result": "planned"}, "served_model": "model-A"}})
check((rec_of(run2, "drift") or {}).get("status") == "skipped",
      "served==pinned prunes the drift arm (the branch is the record, not a constant)")
check((rec_of(run2, "onfam") or {}).get("status") == "done",
      "and runs the family arm")

# --- (3) the record stamps the key NULL: null is data, not an error -------------------
# No seed: the fake spawns, commits `done`; the commit stamps served_model null
# (no metric evidence). The atom reports the null honestly: falsy in predicates,
# a labelled null input block — never a swallowed empty.
run3, prompts3, out3 = run_graph("g6.noserve", DIV)
check((rec_of(run3, "onfam") or {}).get("status") == "skipped",
      "an unstamped-null record reads None in a == predicate (the missing-field law, unchanged)")
check((rec_of(run3, "drift") or {}).get("status") == "done",
      "None != 'model-A' is True — the drift arm honestly fires")
r3 = rec_of(run3, "report") or {}
check(r3.get("status") == "done",
      "a record-stamped null flows as a value into inputs (the run completes, no swallow)",
      json.dumps(r3)[:300])
r3pr = [p for p in prompts3 if "carry the served fact" in p]
check(r3pr and "meta.gen.served_model" in r3pr[0] and "null" in r3pr[0],
      "the null arrives as a LABELED block naming the atom ref")

# --- (3b) absence is absence: a committed record WITHOUT the key is not resolvable ----
run5 = home / "workflows" / "g6.legacy"
shutil.rmtree(run5, ignore_errors=True)
(run5 / "nodes").mkdir(parents=True)
G5 = {"nodes": [{"id": "gen", "type": "agent", "goal": "g"},
                {"id": "c", "type": "agent", "after": ["gen"], "goal": "g2",
                 "inputs": ["meta.gen.served_model"]}]}
(run5 / "graph.json").write_text(json.dumps(G5))
_byid5 = {n["id"]: n for n in G5["nodes"]}
(run5 / "nodes" / "gen.json").write_text(json.dumps(
    {"status": "done", "output": {"x": 1},
     "efp": wfcommon.efp(_byid5, _byid5["gen"]),
     "fp_rule_version": wfcommon.FP_RULE_VERSION}))
section5, err5 = wf.build_inputs(run5, G5["nodes"][1], {})
check(err5 == "inputs: meta.gen.served_model not resolvable",
      "a committed record that never wrote the key (legacy-era bytes, gate records, "
      "fan-out base reads) takes today's `not resolvable` spawn error, never an "
      "empty injection", str(err5))

# --- (4) the #473 skip-sentinel rides the atom (head = the NAMED node) ----------------
# Direct call: gen committed `skipped`, the atom reads absent, the sentinel hands
# over the death as data instead of a spawn crash.
run4 = home / "workflows" / "g6.sentinel"
shutil.rmtree(run4, ignore_errors=True)
(run4 / "nodes").mkdir(parents=True)
G4 = {"nodes": [{"id": "gen", "type": "agent", "goal": "g"},
                {"id": "c", "type": "agent", "after": ["gen"], "goal": "g2",
                 "inputs": ["meta.gen.served_model"]}]}
(run4 / "graph.json").write_text(json.dumps(G4))
(run4 / "nodes" / "gen.json").write_text(json.dumps(
    {"status": "skipped", "output": {"agent": "skipped"}}))
section, err = wf.build_inputs(run4, G4["nodes"][1], {})
check(err is None and "meta.gen.served_model (skipped:" in section,
      "a meta ref whose named node committed `skipped` resolves to the labelled "
      "skip-sentinel block, not a crash", str(err))

# --- (5) predicate reader bound to a run dir: when_true/records= ----------------------
byid4 = {n["id"]: n for n in G4["nodes"]}
check(wfcommon.when_true({"when": "meta.gen.served_model == 'model-B'"}, {},
                         records=wfcommon.meta_reader_for(run4, byid4)) is False,
      "when_true with the bound reader reads a skipped record's absent key as None")
(run4 / "nodes" / "gen.json").write_text(json.dumps(
    {"status": "done", "served_model": "model-B",
     "efp": wfcommon.efp(byid4, byid4["gen"]),
     "fp_rule_version": wfcommon.FP_RULE_VERSION}))
check(wfcommon.when_true({"when": "meta.gen.served_model == 'model-B'"}, {},
                         records=wfcommon.meta_reader_for(run4, byid4)) is True,
      "the bound reader serves an efp-valid commit's stamped served_model")
check(wfcommon.when_true({"when": "meta.gen.served_model == 'model-B'"}, {},
                         records=wfcommon.meta_reader_for(run4, {})) is False,
      "a ghost node segment reads absent (None), never raises — the door owns refusals")

# --- (6) records= absent: legacy callers keep the pre-atom behaviour ------------------
check(wfcommon.when_true({"when": "meta.gen.served_model == 'model-B'"}, {}) is False,
      "a caller without the reader resolves the atom to None (missing-field law)")

# --- (7) MUTATION CONTROL: the law ships where the runner reads it --------------------
src = (BUILD / "wf.py").read_text()
check("wfcommon.parse_meta_ref(ref, set(gbyid))" in src
      and "wfcommon.meta_ref_value(run, gbyid, ref, _MISSING)" in src,
      "the inputs site classifies through the ONE parser (no hand-rolled head split)")
check(src.count("meta_reader_for(run, rs.byid)") == 2,
      "BOTH when sites (gate pass-head and agent pre-spawn) bind the reader — "
      "one grammar, no half-wired surface")

print(f"{ok} checks passed")
