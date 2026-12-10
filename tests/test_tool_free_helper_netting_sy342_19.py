#!/usr/bin/env python3
"""est-sy342.19 — a tool-free answer must not demote over its CLI's exit helpers.

Field (run 20261206-005639-door-canary-1206): a one-node tool-free canary
answered correctly in 7.6 s, yet the node committed PARTIAL
(error_class=left_live_descendants). node.tree_kill fired at child_end+3 s with
seven pids and proof=dead — but nothing was ever KILLED: the pids were the
child CLI's own startup/exit helpers, and they exited on their own INSIDE the
#61 hold window. The judgment bug: _tree_quiesce returned 'dead' for a tree that
drained naturally after the liveness sample (not the dead-or-empty ''), so the
completeness law demoted a clean answer — and the event carried only numbers, so
the seven ghosts were unattributable.

Contracts proven here (RED at origin/main):
 U1  quiesce of a live tree that drains naturally inside the hold window (no
     signal was ever sent) returns the NEW 'settled' proof, not 'dead'.
 U2  a genuinely live tree that must be signaled still returns ('dead', []) —
     the #61 fail-closed law is untouched.
 U3  a pid already reaped-class at the first pass keeps the '' dead-or-empty
     verdict (#448).
 E-A an exit-0 tool-free answer whose CLI spawns one same-session helper that
     exits ~1-2 s AFTER the CLI's death: the node commits DONE (not partial,
     no left_live_descendants, no tree_* keys on the record — the healthy
     record stays byte-clean), and ONE node.tree_kill event records the drain
     with proof='settled' AND per-pid argv (the diagnostic ships regardless).
 E-B a fenced answer whose tree is GENUINELY live at judgment (600 s
     grandchild, longer than the hold): still demoted to partial +
     left_live_descendants, tree proven dead by kill — and the tree_kill event
     now names WHAT was killed via argv.

Run: python3 tests/test_tool_free_helper_netting_sy342_19.py
"""
import json, os, shutil, signal, subprocess, sys, time
from pathlib import Path

HERE = Path(__file__).resolve().parent
BUILD = Path(os.environ.get("WF_TEST_BUILD") or HERE.parent)
sys.path.insert(0, str(BUILD))
import wf  # noqa: E402

ok = True
def check(label, cond, detail=""):
    global ok
    print(("PASS " if cond else "FAIL " + label + (f"  {detail}" if detail else "")))
    if not cond:
        ok = False

HOME = BUILD / "home-tfhn19"
RUNS = HOME / "workflows"
FAKE = str(HERE / "fake")
HELPERS = HOME / "helper_pids.txt"
GC_PIDS = HOME / "gc_pids.txt"

def mk(run_id, nodes, **meta):
    r = RUNS / run_id
    shutil.rmtree(r, ignore_errors=True)
    (r / "nodes").mkdir(parents=True); (r / "gates").mkdir()
    (r / "graph.json").write_text(json.dumps({"name": run_id, "nodes": nodes}))
    m = {"hermes_bin": FAKE, "concurrency": 2, "node_timeout": 30,
         "retry_backoff": [0.05, 0.05], "retry_budget": 10,
         "proctree_hold_s": 3.0, "proctree_kill_proof_s": 4.0}
    m.update(meta)
    (r / "run.json").write_text(json.dumps(m))
    return r

def wfrun(run_id, extra_env=None, timeout=180):
    # WF_RUNS_ROOT pinned: an inherited shared-team root would hide this test's
    # run dirs (same isolation the proctree harnesses practice).
    env = dict(os.environ, HERMES_HOME=str(HOME), WF_RUNS_ROOT=str(RUNS),
               FAKE_LOG=str(HOME / "fake.log"),
               FAKE_HELPER_PIDS=str(HELPERS), FAKE_GC_PIDS=str(GC_PIDS),
               **(extra_env or {}))
    return subprocess.run([sys.executable, str(BUILD / "wf.py"), "run", run_id],
                          env=env, capture_output=True, text=True, timeout=timeout).stdout.strip()

def rec_of(r, nid):
    return json.loads((r / "nodes" / f"{nid}.json").read_text())

def events(r):
    return [json.loads(l) for l in (r / "events.jsonl").read_text().splitlines()]

def alive(pid):
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    try:
        st = Path(f"/proc/{pid}/stat").read_text().rsplit(")", 1)[1].split()[0]
    except (OSError, IndexError):
        return False
    return not st.startswith("Z")

def pids_of(path):
    try:
        return [int(x) for x in path.read_text().split() if x.strip()]
    except OSError:
        return []

def proc_state(pid):
    try:
        return Path(f"/proc/{pid}/stat").read_text().rsplit(")", 1)[1].split()[0]
    except (OSError, IndexError):
        return "?"

shutil.rmtree(HOME, ignore_errors=True)
HOME.mkdir(parents=True); RUNS.mkdir()
(HOME / "fake.log").write_text("")
HELPERS.write_text(""); GC_PIDS.write_text("")

# ============ U1/U2/U3: the _tree_quiesce proof ladder itself ==============
# children run in their OWN session (start_new_session) so quiesce's killpg
# reaches the fixture and never the test process (mirrors the spawn contract).
short = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(0.4)"],
                         start_new_session=True)
proof, stuck = wf._tree_quiesce({short.pid}, short.pid, 3.0, 2.0)
try:
    short.wait(timeout=10)
except Exception:
    os.killpg(short.pid, signal.SIGKILL); short.wait(timeout=10)
check("U1 natural drain inside the hold window is 'settled', not 'dead'",
      proof == "settled" and stuck == [], f"proof={proof!r} stuck={stuck}")

longc = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(300)"],
                         start_new_session=True)
proof2, stuck2 = wf._tree_quiesce({longc.pid}, longc.pid, 0.0, 3.0)
try:
    longc.wait(timeout=10)
except Exception:
    os.killpg(longc.pid, signal.SIGKILL); longc.wait(timeout=10)
check("U2 a signaled tree still proves 'dead' (#61 fail-closed intact)",
      proof2 == "dead" and stuck2 == [] and not alive(longc.pid),
      f"proof={proof2!r} stuck={stuck2}")

# U3: reaped-class at the first pass stays the '' dead-or-empty verdict (#448).
# Our OWN child in its OWN session (so a signaling race can never SIGTERM the
# test's own group) goes zombie and stays there until we reap.
z = subprocess.Popen([sys.executable, "-c", "pass"], start_new_session=True)
deadline = time.time() + 3
while proc_state(z.pid) != "Z" and time.time() < deadline:
    time.sleep(0.02)
if proc_state(z.pid) == "Z":
    proof3, stuck3 = wf._tree_quiesce({z.pid}, z.pid, 0.0, 1.0)
    check("U3 a zombie at the first pass keeps '' dead-or-empty (#448)",
          proof3 == "" and stuck3 == [], f"proof={proof3!r} stuck={stuck3}")
else:
    check("U3 zombie fixture came up (skipped under this kernel)", True, "state never Z")
try:
    z.wait(timeout=10)
except Exception:
    pass

# ============ E-A: helper exits on its own after CLI death -> DONE ==========
HELPERS.write_text("")
(HOME / "fake.log").write_text("")
r = mk("tf19-settled", [{"id": "s", "type": "agent", "goal": "HELPER-NETTING tf19-settled"}])
wfrun("tf19-settled", {"FAKE_HELPER_SLEEP": "2.6"})
rec = rec_of(r, "s")
hp = pids_of(HELPERS)
n_spawns = (HOME / "fake.log").read_text().count("tf19-settled")
check("E-A the answer is a tool-free correct one: exactly one spawn", n_spawns == 1,
      f"spawns={n_spawns}")
check("E-A node commits DONE (no left_live_descendants on a self-draining tree)",
      rec.get("status") == "done" and "error_class" not in rec,
      json.dumps({k: rec.get(k) for k in ("status", "error_class", "error")})[:300])
check("E-A the healthy record carries no tree_* contamination",
      "tree_descendants" not in rec and "tree_proof" not in rec,
      json.dumps(sorted(k for k in rec if k.startswith("tree_"))))
evs = [e for e in events(r) if e.get("event") == "node.tree_kill"]
check("E-A one tree_kill event records the natural drain with proof 'settled'",
      len(evs) == 1 and evs[0].get("proof") == "settled",
      json.dumps(evs)[:300])
argv = (evs[0].get("argv") or {}) if evs else {}
check("E-A the tree_kill event carries per-pid argv (the incident's seven ghosts, named)",
      bool(hp) and str(hp[0]) in argv and "sleep" in (argv.get(str(hp[0])) or ""),
      json.dumps({"pids": evs[0].get("pids") if evs else None, "argv": argv})[:400])
t_end = time.time() + 5
while hp and any(alive(p) for p in hp) and time.time() < t_end:
    time.sleep(0.05)
check("E-A the helper exited on its own (runner never had to signal it) and is gone",
      bool(hp) and not any(alive(p) for p in hp), f"hp={hp}")

# ============ E-B: genuinely live tree still demotes (fail-closed law) ======
GC_PIDS.write_text("")
(HOME / "fake.log").write_text("")
r = mk("tf19-live", [{"id": "t", "type": "agent", "goal": "TREEJUDGE tf19-live"}],
       proctree_hold_s=0.5)
wfrun("tf19-live", {"FAKE_MODE": "treejudge", "FAKE_GC": "1"})   # GC carries the live tree
gcs = pids_of(GC_PIDS)
rec = rec_of(r, "t")
check("E-B answer + genuinely live tree at judgment: partial, fail-closed stands",
      rec.get("status") == "partial" and rec.get("error_class") == "left_live_descendants"
      and rec.get("tree_proof") == "dead",
      json.dumps({k: rec.get(k) for k in ("status", "error_class", "tree_proof")})[:300])
evs = [e for e in events(r) if e.get("event") == "node.tree_kill"]
argv = (evs[0].get("argv") or {}) if evs else {}
check("E-B the kill-leg tree_kill event names what it killed via argv",
      evs and evs[0].get("proof") == "dead"
      and bool(gcs) and str(gcs[0]) in argv and "sleep" in (argv.get(str(gcs[0])) or ""),
      json.dumps({"proof": evs[0].get("proof") if evs else None, "argv": argv})[:400])
check("E-B the killed descendant is dead at run end",
      bool(gcs) and not any(alive(p) for p in gcs), f"gcs={gcs}")

print("RESULT", "PASS" if ok else "FAIL")
sys.exit(0 if ok else 1)
