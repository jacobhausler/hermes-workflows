#!/usr/bin/env python3
"""w2N-13: the launch root is the PRIMARY estate root, not dead-compat.

Data shapes: on a shared host `HERMES_HOME` (raw env) is the estate launch root;
a named-profile seat reaches its own home through core's context-local override
(the seam hermes_home()'s own docstring names). `launch_runs_root()` documented
itself as "ONLY for legacy-location lookup ... New runs never land here" while
the live shared library shelf, the lane registry, and the default seat's
current runs ALL sit under it — the label invited a dead-code deletion that
would strand every profile-scoped seat. The fix is the honesty of the docstring;
this test pins the behavior the docstring now states: with resolved != launch,
the dual-read paths still reach the shared shelf.

Contracts (against the exec'd door module, owner settings neutralized):
  C1 the resolvers diverge: runs_root() -> the profile root,
     launch_runs_root() -> the raw launch root (the estate shape).
  C2 a graph shelved under the launch root reads from the scoped seat:
     _library_roots() lists it second; _lib_read resolves to it.
  C3 a lane entry written under the launch root is seen by the dedupe reader.
  C4 a run dir living under the launch root is listed by act_list.
  C5 the retracted claim is gone: launch_runs_root's docstring no longer says
     "New runs never land here" and states the primary-root truth.
"""
import hashlib
import importlib.util
import json
import os
import shutil
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(ROOT))

ok = True
def check(label, cond, detail=""):
    global ok
    print(("PASS " if cond else "FAIL ") + label + ("" if cond or not detail else f"  {detail}"))
    ok = ok and bool(cond)

SCRATCH = Path(tempfile.mkdtemp(prefix="wfn13-"))
LAUNCH = SCRATCH / "launch"                    # raw env home = estate root
PROFILE = LAUNCH / "profiles" / "alpha"        # core-resolved seat home

os.environ["HERMES_HOME"] = str(LAUNCH)
os.environ.pop("WF_RUNS_ROOT", None)
os.environ.pop("HERMES_WF_RUN_DIR", None)

try:
    spec = importlib.util.spec_from_file_location("door_n13", str(ROOT / "__init__.py"))
    door = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(door)
    c = door._common
    c.set_owner_setting_reader(lambda key: None)      # no owner settings in play
    c.hermes_home = lambda: PROFILE                   # core's context override

    resolved = PROFILE / "workflows"
    shared = LAUNCH / "workflows"
    (resolved / "library").mkdir(parents=True)
    (shared / "library").mkdir(parents=True)

    check("C1 resolved root is the scoped profile's",
          str(c.runs_root()) == str(resolved), str(c.runs_root()))
    check("C1 launch root is the raw env home",
          str(c.launch_runs_root()) == str(shared), str(c.launch_runs_root()))
    check("C1 the roots diverge (shared-host, scoped-seat shape)",
          c.runs_root() != c.launch_runs_root())

    graph = {"grammar": "wf/1", "name": "wof", "description": "shared shelf entry",
             "nodes": [{"id": "a", "type": "agent", "goal": "x"}]}
    (shared / "library" / "wof.json").write_text(json.dumps(graph))
    roots = door._library_roots()
    check("C2 _library_roots lists resolved first, launch shelf second",
          len(roots) == 2 and str(roots[0]) == str(resolved / "library")
          and str(roots[1]) == str(shared / "library"), str(roots))
    p = door._lib_read("wof")
    check("C2 the shared-shelf graph reads through the launch root",
          str(p) == str(shared / "library" / "wof.json"), str(p))

    key = "estate/wof-lane"
    stem = hashlib.sha256(key.encode("utf-8")).hexdigest()[:16]
    rid = "20990101-000000-wfn13-shared"
    (shared / "lanes").mkdir()
    (shared / "lanes" / f"{stem}.json").write_text(json.dumps(
        {"lane_key": key, "run_id": rid, "ts": "2099-01-01T00:00:00+00:00"}))
    entry, err = door._lane_entry(key)
    check("C3 the launch-root lane entry dedupes for the scoped seat",
          err is None and entry and entry.get("lane_key") == key, str(err))

    run = shared / rid
    (run / "nodes").mkdir(parents=True)
    (run / "graph.json").write_text(json.dumps(graph))
    (run / "run.json").write_text(json.dumps(
        {"run_id": rid, "name": "wfn13-shared", "started": "2099-01-01T00:00:00+00:00"}))
    (run / "nodes" / "a.json").write_text(json.dumps(
        {"status": "done", "output": {"answer": "ok"}, "efp": "",
         "fp_rule_version": c.FP_RULE_VERSION}))
    out = door.act_list({})
    ids = {r.get("run_id") for r in out.get("runs", [])}
    check("C4 a launch-root run is listed from the scoped seat",
          rid in ids, json.dumps(sorted(ids)))

    src = (ROOT / "wfcommon.py").read_text(encoding="utf-8")
    seg = src[src.index("def launch_runs_root"):]
    doc = seg[:seg.index('"""', seg.index('"""') + 3) + 3]
    check("C5 the retracted claim is gone from the docstring",
          "New runs never land here" not in doc, doc[:200])
    check("C5 the docstring states the primary-root truth",
          "primary" in doc.lower(), doc[:200])
finally:
    shutil.rmtree(SCRATCH, ignore_errors=True)

print("EXIT " + ("0" if ok else "1"))
sys.exit(0 if ok else 1)
