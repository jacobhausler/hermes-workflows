#!/usr/bin/env python3
"""agent-bytes lane (B): the seat-default models-table collapse — one summary row.

The failure mode this pins: the run answers echoed the resolved
{node: model} table row-per-node, and on the common graph where NO node pins
a model every row was the same "(seat default)" string — ~26 B/node of
repetition (measured on 25edf80c: 1,040 B of a 2,116 B run answer at 40
nodes, 10,400 B at 400; agent-cost recon). The fix collapses the table to
ONE summarising row {"*": "(seat default)"} only when EVERY row is the
seat-default row; `*` can never collide with a node id (ids validate
alnum-start [A-Za-z0-9_.-]), and the node membership stays recoverable from
the same answer's grouped `routes` echo, which names every node on its route
row. Any differing row keeps the FULL per-node table verbatim. The resolved
table behind the wire (enforcement, billing, the committed graph) is
untouched — a wire-only collapse at the two RUN answer sites (run, run
dry_run). The amend/diff surfaces are deliberately not folded: est-sy342.51
(#840) already scales the default preview with the amendment, and
detail:"full" is the no-compaction verb.

RED on base (25edf80c): no _models_echo helper exists and both wire answers
below carry N per-node rows, so each check fails.
"""
import importlib.util
import json
import os
import sys
import tempfile
from pathlib import Path
from types import ModuleType
from unittest.mock import patch

HERE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(HERE))
tmp_dir = tempfile.TemporaryDirectory(prefix=".tmp-modelscollapse-", dir=HERE / "tests")
os.environ["HERMES_HOME"] = str(tmp_dir.name)
os.environ["WF_RUNS_ROOT"] = str(Path(tmp_dir.name) / "workflows")
os.environ["HERMES_WF_HERMES_BIN"] = str(HERE / "tests" / "fake")   # the suite's fake hermes
os.environ["WF_QUOTA_CACHE"] = str(Path(tmp_dir.name) / "quota-cache.json")  # test-seated: pings nothing
(Path(tmp_dir.name) / "config.yaml").write_text(
    "model:\n  default: seat-test-model\n  aliases:\n    testalias: example-provider/example-model-1\n")

spec = importlib.util.spec_from_file_location("door_mc", HERE / "__init__.py")
door = importlib.util.module_from_spec(spec)
spec.loader.exec_module(door)
import wf_test_isolation as _iso71
_iso71.install(door)
door._ping_route_once = lambda p, m: {"liveness": "unknown"}   # no network
door._spawn_runner = lambda r: None                            # measure the answer, not the launch


class Ctx:
    def get_config(self, k, d=None):
        return {} if k == "models" else d      # no tiers: the alias path only


door._CTX = Ctx()

checks = 0
failures = 0


def check(label, cond, detail=""):
    global checks, failures
    checks += 1
    if cond:
        print(f"PASS {label}")
    else:
        failures += 1
        print(f"FAIL {label}: {detail}")


def call(**a):
    return json.loads(door.handle(a))


def seat_default_graph():
    return {"name": "mc-seat", "nodes": [
        {"id": "a", "type": "agent", "goal": "a"},
        {"id": "b", "type": "agent", "goal": "b", "after": ["a"]}]}


def mixed_graph():
    return {"name": "mc-mixed", "nodes": [
        {"id": "pinned", "type": "agent", "goal": "p", "model": "testalias",
         "require_route": False},
        {"id": "free", "type": "agent", "goal": "f", "after": ["pinned"]}]}


try:
    # ---- 1. the collapse rule itself (unit) ----
    echo = getattr(door, "_models_echo", None)
    check("the collapse helper exists", echo is not None,
          "base has no _models_echo — the wire checks below carry the RED")
    if echo is not None:
        check("a uniform seat-default table collapses to one row",
              echo({"a": "(seat default)", "b": "(seat default)"}) == {"*": "(seat default)"},
              str(echo({"a": "(seat default)", "b": "(seat default)"})))
        check("any differing row keeps the FULL per-node table",
              echo({"a": "(seat default)", "b": "testalias"}) == {"a": "(seat default)", "b": "testalias"},
              str(echo({"a": "(seat default)", "b": "testalias"})))
        check("an empty table stays empty (honest absence)", echo({}) == {},
              str(echo({})))

    # ---- 2. run dry_run (a preview surface): seat-default graph collapses ----
    out = call(action="run", graph=seat_default_graph(), dry_run=True)
    check("dry_run ok", out.get("ok") is True and out.get("dry_run") is True, str(out)[:200])
    check("dry_run seat-default models collapse to the one summary row",
          out.get("models") == {"*": "(seat default)"}, str(out.get("models"))[:200])
    check("the routes echo still names EVERY node (membership stays recoverable)",
          {nid for row in out.get("routes") or [] for nid in row.get("nodes") or []}
          == {"a", "b"}, str(out.get("routes"))[:200])

    # The live door read used to preview an unpinned shelf as (null, null).
    # Exercise the door's existing config reader, not a second test resolver.
    cfg_module = ModuleType("hermes_cli.config")
    cfg = {"model": {"default": "seat-test-model", "provider": "seat-test-provider",
                     "base_url": "https://fixture.invalid/v1"}}
    cfg_module.__dict__["load_config_readonly"] = lambda: cfg
    graph = seat_default_graph()
    graph["nodes"].append({"id": "profiled", "type": "agent", "goal": "p", "profile": "peer"})
    profiles = Path(tmp_dir.name) / "profiles"
    (profiles / "peer").mkdir(parents=True)
    (profiles / "peer" / "workflow_team.json").write_text('{"accept_from":["default"]}')
    (profiles / "peer" / "config.yaml").write_text("model:\n  default: peer-model\n  provider: peer-provider\n")
    with patch.dict(sys.modules, {"hermes_cli.config": cfg_module}), \
         patch.object(door, "_ping_route_once", side_effect=AssertionError("an unpinned route must not ping")) as ping:
        preview = call(action="run", graph=graph, dry_run=True)
        row = next((r for r in preview.get("routes", []) if "a" in r.get("nodes", [])), {})
        variants = row.get("configured_default_variants", [])
        check("one configured triple, attributed only to implicitly routed launcher nodes",
              variants == [{"nodes": ["a", "b"], "value": {"model": "seat-test-model",
                            "provider": "seat-test-provider", "base_url": "https://fixture.invalid/v1"}}],
              str(preview)[:800])
        check("preview configuration is not a resolved pin or a liveness claim",
              row.get("resolved") == {"provider": None, "model": None}
              and row.get("liveness") == "unknown" and ping.call_count == 0 and "run_id" not in preview,
              str(preview)[:800])
        launched = call(action="run", graph=seat_default_graph())
        stored = door.jload(door.runs_root() / launched.get("run_id", "_missing") / "graph.json") or {}
        check("the normal run stays unpinned and does not echo the preview-only tuple",
              len(stored.get("nodes", [])) == 2
              and all(not ({"model", "provider", "route_verified"} & n.keys()) for n in stored["nodes"])
              and "configured_default" not in json.dumps(launched), str(launched)[:800])
        for url in ("https://name:fixture-secret@fixture.invalid/v1",
                    "https://fixture.invalid/v1?key=fixture-secret",
                    "https://fixture.invalid/api/fixture-secret", "https://[broken"):
            cfg["model"]["base_url"] = url
            redacted = call(action="run", graph=seat_default_graph(), dry_run=True)
            reported = next((r.get("configured_default") for r in redacted.get("routes", [])
                             if "a" in r.get("nodes", [])), None)
            check("unsafe or malformed endpoint remains undisclosed",
                  reported == {"model": "seat-test-model", "provider": "seat-test-provider", "base_url": None}
                  and "fixture-secret" not in json.dumps(redacted), str(redacted)[:800])
        cfg["model"]["provider"] = "auto"
        auto = call(action="run", graph=seat_default_graph(), dry_run=True)
        check("auto is not asserted as a concrete configured provider",
              auto.get("ok") is True and "configured_default" not in json.dumps(auto), str(auto)[:800])

    # ---- 3. a differing node keeps the full table on the same surface ----
    out2 = call(action="run", graph=mixed_graph(), dry_run=True)
    models2 = out2.get("models") or {}
    check("mixed graph keeps a per-node table (no summary row)",
          set(models2) == {"pinned", "free"} and "*" not in models2, str(models2)[:200])
    check("the pinned row is its own model, the free row stays seat-default",
          models2.get("free") == "(seat default)"
          and isinstance(models2.get("pinned"), str)
          and models2["pinned"] != "(seat default)", str(models2)[:200])

    # ---- 4. the real run answer collapses the same way ----
    out3 = call(action="run", graph=seat_default_graph())
    check("run answer carries a run_id (launch path exercised)", bool(out3.get("run_id")),
          str(out3)[:200])
    check("run answer seat-default models collapse to the one summary row",
          out3.get("models") == {"*": "(seat default)"}, str(out3.get("models"))[:200])

    # ---- 5. the amend surfaces are NOT this lane's: est-sy342.51 (#840)
    #         owns them (default preview echoes touched nodes only,
    #         detail:"full" echoes every node's row on purpose) — pinned by
    #         tests/test_amend_preview_compact_sy34251.py, not here ----

finally:
    tmp_dir.cleanup()

print(f"TOTAL {checks} FAIL {failures}")
sys.exit(1 if failures else 0)
