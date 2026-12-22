#!/usr/bin/env python3
"""est-6wulk — an amend that re-runs a pruned node revives its prune-skipped
descendants.

Measured shape (run 20990101-000092-fixturexxxxxxxx): rej_p5b_ask and its
siblings committed `skipped` (all deps pruned) at 04:49Z; an amend re-ran
rej_p5b_prep, which finished `done` with `ask` set; the stale prune-skip
receipts stayed on disk (only an efp recomputation refuted them) and every
later preview listed them as changed committed receipts with empty fields.

Pinned here:
  1. amend_preview names the stale prune-skip receipts in `revive_skipped`
     (and keeps them in `will_rerun`), while a valid (current-efp) prune-skip
     receipt is untouched (the control leg);
  2. applying the amend resets them to pending — the receipt files are gone,
     a `node.revived` event names each one, and the done ancestor receipt is
     not touched;
  3. the next runner pass re-evaluates them: A runs and returns `ask`, and
     the requires-gate G emits `gate.held` in that same runner run;
  4. the predicate's shape discipline: cascade / gate-when / agent-when skips
     are prune-skips; an `on_fail: "skip"` catch is not.

Run: python3 tests/test_amend_revive_pruned_skips_6wulk.py
"""
import importlib.util
import json
import os
import shutil
import sys
import tempfile
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))

tmp = Path(tempfile.mkdtemp(prefix="revive-6wulk-"))
for _k in tuple(os.environ):
    if _k.startswith(("HERMES_", "WF_", "FAKE_", "WORKFLOW_")):
        del os.environ[_k]
home = tmp / "home"
runs = tmp / "runs"
home.mkdir()
runs.mkdir()
os.environ.update(HOME=str(home), HERMES_HOME=str(home), WF_RUNS_ROOT=str(runs),
                  TMPDIR=str(tmp))
import wf_caller_scrub
wf_caller_scrub.scrub_caller_identity()   # a test launch is a fresh top-level family
(home / "config.yaml").write_text(
    "model:\n  default: stub-model\n  aliases:\n    stub: stub-model\n")

spec = importlib.util.spec_from_file_location("revive6wulk_door", ROOT / "__init__.py")
assert spec and spec.loader
door = importlib.util.module_from_spec(spec)
spec.loader.exec_module(door)
import wf_test_isolation as _iso
_iso.install(door)
spec_wf = importlib.util.spec_from_file_location("revive6wulk_wf", ROOT / "wf.py")
assert spec_wf and spec_wf.loader
wf = importlib.util.module_from_spec(spec_wf)
spec_wf.loader.exec_module(wf)
WFC = wf.wfcommon
spec_iso = importlib.util.spec_from_file_location(
    "wf_spawn_isolation_762", ROOT / "tests" / "fixtures" / "wf_spawn_isolation_762.py")
_iso762 = importlib.util.module_from_spec(spec_iso)
spec_iso.loader.exec_module(_iso762)
pin_env = _iso762.pin_env


class Ctx:
    def get_config(self, k, d=None):
        t = {"worker": "stub-model", "manager": "stub-model", "frontier": "stub-model"}
        return t if k == "models" else d


door._CTX = Ctx()
door._ping_route_once = lambda provider, model: {"liveness": "unknown"}   # no network
door._hermes_bin = lambda: str(ROOT / "tests" / "fake")
respawns = []
door._respawn_runner = lambda r: respawns.append(Path(r).name)

fails = 0
total = 0


def check(name, ok, detail=""):
    global fails, total
    total += 1
    print(("PASS " if ok else "FAIL ") + name + (f" -- {detail}" if detail and not ok else ""))
    fails += 0 if ok else 1


def graph(go):
    return {"name": "revive6wulk", "nodes": [
        {"id": "s", "type": "echo", "output": {"go": go}},
        {"id": "a", "type": "agent", "after": ["s"], "model": "stub-model",
         "goal": 'JSON:{"ask": "window?"}', "when": "out.s.go == true"},
        {"id": "g", "type": "gate", "after": ["a"], "requires": {"a": ["ask"]},
         "question": "Release?", "options": ["approve", "decline"]},
        {"id": "b", "type": "agent", "after": ["g"], "model": "stub-model",
         "goal": "JSON:{}"},
    ]}


def drive(rid):
    env = pin_env(dict(os.environ, HERMES_HOME=str(home)), runs, home=home)
    env["FAKE_LOG"] = str(tmp / "fake.log")
    if wf._LOCK_FD is not None:
        os.close(wf._LOCK_FD)
        setattr(wf, "_LOCK_FD", None)
    wf._EXIT_WRITTEN[0] = False
    with patch.dict(os.environ, env, clear=True):
        wf.main(rid)
    if wf._LOCK_FD is not None:
        os.close(wf._LOCK_FD)
        setattr(wf, "_LOCK_FD", None)


def states(r):
    return {k: v["status"] for k, v in WFC.run_state(r)["nodes"].items()}


def events(r):
    p = r / "events.jsonl"
    return [json.loads(x) for x in p.read_text().splitlines()] if p.exists() else []


try:
    out = door.act_run({"graph": graph(False), "name": "revive6wulk"})
    rid = out.get("run_id")
    check("act_run admitted the graph", bool(rid) and "error" not in out, str(out)[:300])
    r = runs / rid
    drive(rid)
    st1 = states(r)
    check("run 1: A is skipped by when and G/B cascade-pruned",
          (st1.get("a"), st1.get("g"), st1.get("b")) == ("skipped", "skipped", "skipped"),
          str(st1))
    g_rec = json.loads((r / "nodes" / "g.json").read_text())
    check("G's receipt is a committed prune-skip (all deps pruned)",
          g_rec.get("status") == "skipped"
          and (g_rec.get("output") or {}).get("skipped") == "all deps pruned",
          str(g_rec)[:200])
    check("run 1 never held G", not any(e["event"] == "gate.held" and e.get("node") == "g"
                                        for e in events(r)))

    # control: an unchanged graph revives nothing (a valid prune-skip is left alone)
    same = door.act_amend({"run_id": rid, "graph": graph(False), "dry_run": True})
    check("control: unchanged amend names no revive_skipped and no will_rerun",
          same.get("revive_skipped") == [] and same.get("will_rerun") == [],
          json.dumps({k: same.get(k) for k in ("revive_skipped", "will_rerun")}))

    # the amend that makes A run (s.go flips true -> A's when passes)
    g2 = graph(True)
    dry = door.act_amend({"run_id": rid, "graph": g2, "dry_run": True})
    check("preview lists G in will_rerun", "g" in (dry.get("will_rerun") or []),
          json.dumps(dry.get("will_rerun")))
    check("preview lists the stale prune-skips in revive_skipped",
          set(dry.get("revive_skipped") or []) == {"a", "g", "b"},
          json.dumps(dry.get("revive_skipped")))
    check("dry_run touched nothing (G receipt still on disk)",
          (r / "nodes" / "g.json").exists())

    ap = door.act_amend({"run_id": rid, "graph": g2})
    check("amend applied", ap.get("ok") is True, str(ap)[:300])
    check("applied echo's revive_skipped names A, G and B",
          set(ap.get("revive_skipped") or []) == {"a", "g", "b"},
          json.dumps(ap.get("revive_skipped")))
    check("apply reset the prune-skip receipts to pending (files removed)",
          not (r / "nodes" / "g.json").exists()
          and not (r / "nodes" / "a.json").exists()
          and not (r / "nodes" / "b.json").exists())
    check("apply left the done ancestor receipt alone",
          json.loads((r / "nodes" / "s.json").read_text()).get("status") == "done")
    ev = events(r)
    check("apply logged node.revived for the three revived nodes",
          sorted(e.get("node") for e in ev if e["event"] == "node.revived"
                 and e.get("reason") == "prune-skip") == ["a", "b", "g"],
          str([e for e in ev if e["event"] == "node.revived"]))
    check("G now reads pending and its receipt is gone",
          WFC.run_state(r)["nodes"]["g"]["status"] == "pending"
          and not (r / "nodes" / "g.json").exists())

    drive(rid)
    st2 = states(r)
    ev2 = events(r)
    check("next runner pass re-runs A and returns ask",
          st2.get("a") == "done"
          and json.loads((r / "nodes" / "a.json").read_text()).get("output", {}).get("ask") == "window?",
          str(st2))
    check("G commits as held (gate.held) in the same runner run",
          any(e["event"] == "gate.held" and e.get("node") == "g" for e in ev2),
          str([e["event"] + ":" + str(e.get("node")) for e in ev2[-12:]]))
    fake_lines = (tmp / "fake.log").read_text().splitlines() if (tmp / "fake.log").exists() else []
    check("B never spawned before G is released", len(fake_lines) == 1, str(fake_lines))

    # shape discipline of the predicate
    is_ps = getattr(WFC, "is_prune_skip", lambda _rec: False)
    check("cascade skip is a prune-skip",
          is_ps({"status": "skipped", "output": {"skipped": "all deps pruned"}}))
    check("gate when-false skip is a prune-skip",
          is_ps({"status": "skipped",
                 "output": {"gate": "skipped", "when": "x",
                            "_def": "d", "fp_rule_version": 2}}))
    check("agent when-false skip is a prune-skip",
          is_ps({"status": "skipped", "ms": 0}))
    check("on_fail skip catch is NOT a prune-skip",
          not is_ps({"status": "skipped",
                     "output": {"skipped": "on_fail", "caught_error": "e"}}))
    check("done record is not a prune-skip",
          not is_ps({"status": "done"}))
finally:
    shutil.rmtree(tmp, ignore_errors=True)

print(f"DONE revive_pruned_skips ok={total - fails} red={fails}")
sys.exit(0 if fails == 0 else 1)
