#!/usr/bin/env python3
"""RC11 O-3: the read model's per-attempt OBSERVED route (metrics.route).

The desktop shows the model that RAN for a node's / fan arm's current or settled
attempt. The demonstrated sources (receipt: hw-lanes/rc11done/t/r5-model):
  live    = the live spawn's OWN state.db sessions row (title `<skey>#a<n>`)
  settled = the record's top-level served_model stamp (wf.py settle,
            state.db sessions.model / billing_provider)
never def.model / tier, never `metrics.served_model` (which names a node pin
first), never an earlier attempt, never a fan parent's cross-arm fold.

A  child_metrics keeps each sessions row's OWN model (A, B, A attempts: the
   fold's deduped `models` list cannot say which attempt ran what)
B  attempt_route: live newest attempt wins; a live attempt with no row never
   borrows a settled stamp; settled only on a settled verdict; absence = {}
C  node_facts appends the record's served stamp verbatim (absent stays absent)
D  dashboard _view: a node's own route; served != configured; separate fan
   items each with their own route; the fan parent gets none

Standalone (NOT pytest): python3 tests/test_model_route_o3.py
"""
import importlib.util
import json
import os
import sqlite3
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest.mock import patch

_tmp = tempfile.TemporaryDirectory()
# #71 law: pin the runs root beside every home sandbox — the shelf is live production.
os.environ["HERMES_HOME"] = str(Path(_tmp.name) / "home")
os.environ["WF_RUNS_ROOT"] = str(Path(_tmp.name) / "home" / "workflows")
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import wfcommon as WFC  # noqa: E402

RUN = "20261211000000-o3-route"
COLS = ("id TEXT, title TEXT, model TEXT, billing_provider TEXT, input_tokens INTEGER, "
        "output_tokens INTEGER, cache_read_tokens INTEGER, reasoning_tokens INTEGER, "
        "api_call_count INTEGER, tool_call_count INTEGER, estimated_cost_usd REAL, "
        "last_activity_at TEXT, last_activity_description TEXT, ended_at TEXT, started_at TEXT")
LONG = "openrouter/anthropic/meridian-reasoner-5-5-20261201-preview-extended-context"


def _load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


api = _load("o3_dashboard", ROOT / "dashboard" / "plugin_api.py")


def seed(home, rows):
    """state.db with one sessions row per (title, model, provider, started)."""
    home.mkdir(parents=True, exist_ok=True)
    c = sqlite3.connect(home / "state.db")
    c.execute(f"CREATE TABLE sessions ({COLS})")
    for n, (title, model, prov, started) in enumerate(rows):
        c.execute("INSERT INTO sessions (id, title, model, billing_provider, api_call_count, "
                  "tool_call_count, input_tokens, output_tokens, last_activity_at, started_at) "
                  "VALUES (?, ?, ?, ?, 1, 0, 10, 5, ?, ?)",
                  (f"sid{n}", title, model, prov, started, started))
    c.commit()
    c.close()


SK = f"wf:{RUN}:solo:abcd1234.000001"
SK_F0 = f"wf:{RUN}:fan:0:abcd1234.000002"
SK_F1 = f"wf:{RUN}:fan:1:abcd1234.000003"


class ChildMetricsPerRowModel(unittest.TestCase):
    """A: each attempt row keeps its own route; the per-skey fold cannot."""

    def setUp(self):
        self.home = Path(tempfile.mkdtemp(dir=_tmp.name)) / "h"
        seed(self.home, [
            (f"{SK}#a0", "anthropic/meridian-reasoner-5-5", "anthropic", "2026-12-11T01:00:00"),
            (f"{SK}#a1", "local-demo/worker-next", "local-demo", "2026-12-11T01:05:00"),
            (f"{SK}#a2", "anthropic/meridian-reasoner-5-5", "anthropic", "2026-12-11T01:10:00"),
        ])
        self.cm = WFC.child_metrics(RUN, home=self.home)

    def test_sessions_rows_carry_their_own_model(self):
        rows = self.cm[SK]["sessions"]
        self.assertEqual(rows[f"{SK}#a0"]["model"], "anthropic/meridian-reasoner-5-5")
        self.assertEqual(rows[f"{SK}#a1"]["model"], "local-demo/worker-next")
        self.assertEqual(rows[f"{SK}#a1"]["billing_provider"], "local-demo")
        self.assertEqual(rows[f"{SK}#a2"]["model"], "anthropic/meridian-reasoner-5-5")

    def test_live_attempt_reads_its_own_row_not_a_sibling(self):
        r1 = WFC.attempt_route(self.cm, [{"skey": f"{SK}#a1", "attempt": 1}])
        self.assertEqual(r1, {"route": {"model": "local-demo/worker-next", "provider": "local-demo",
                                        "attempt": 1, "phase": "live"}})
        r2 = WFC.attempt_route(self.cm, [{"skey": f"{SK}#a2", "attempt": 2}])
        self.assertEqual(r2["route"]["model"], "anthropic/meridian-reasoner-5-5")

    def test_folded_payload_never_serializes_sessions(self):
        folded = WFC.fold_child_metrics([self.cm[SK]])
        self.assertNotIn("sessions", folded)
        self.assertNotIn("route", folded)


class AttemptRoute(unittest.TestCase):
    """B: the projection, branch by branch."""

    def cm(self, rows):
        out = {}
        for title, model, prov in rows:
            out.setdefault(title.split("#a", 1)[0], {"sessions": {}})["sessions"][title] = (
                {"model": model, "billing_provider": prov} if model else {})
        return out

    def test_newest_live_attempt_wins_total_order(self):
        cm = self.cm([(f"{SK}#a1", "m/one", "p1"), (f"{SK}#a2", "m/two", "p2")])
        for spawns in ([{"skey": f"{SK}#a1", "attempt": 1}, {"skey": f"{SK}#a2", "attempt": 2}],
                       [{"skey": f"{SK}#a2", "attempt": 2}, {"skey": f"{SK}#a1", "attempt": 1}]):
            self.assertEqual(WFC.attempt_route(cm, spawns)["route"]["model"], "m/two")

    def test_live_attempt_without_row_never_borrows_settled_stamp(self):
        cm = self.cm([(f"{SK}#a1", None, None)])
        facts = {"status": "done", "served_model": "m/earlier", "attempts": 1}
        self.assertEqual(WFC.attempt_route(cm, [{"skey": f"{SK}#a1", "attempt": 1}], facts), {})

    def test_live_row_lag_does_not_promote_an_earlier_attempt(self):
        cm = self.cm([(f"{SK}#a0", "m/earlier", "p0")])
        self.assertEqual(WFC.attempt_route(cm, [{"skey": f"{SK}#a0", "attempt": 0},
                                               {"skey": f"{SK}#a1", "attempt": 1}]), {})

    def test_settled_stamp(self):
        facts = {"status": "failed", "served_model": LONG, "served_billing_provider": "openrouter",
                 "attempts": 1, "skey": SK}
        self.assertEqual(WFC.attempt_route({}, [], facts), {"route": {
            "model": LONG, "provider": "openrouter", "attempt": 0, "phase": "settled"}})
        self.assertEqual(WFC.attempt_route({}, [], dict(facts, status="partial"))["route"]["phase"], "settled")

    def test_settled_retry_requires_the_exact_row(self):
        facts = {"status": "failed", "skey": SK, "served_title": f"{SK}#a1", "attempts": 2, "served_model": "m/earlier",
                 "served_billing_provider": "earlier-provider"}
        cm = self.cm([(f"{SK}#a0", "m/earlier", "earlier-provider")])
        self.assertEqual(WFC.attempt_route(cm, [], facts), {})
        cm[SK]["sessions"][f"{SK}#a1"] = {"model": LONG}
        self.assertEqual(WFC.attempt_route(cm, [], facts), {"route": {
            "model": LONG, "provider": None, "attempt": 1, "phase": "settled"}})
        # A fresh skey restarts the title at a0, even on the third lifetime attempt.
        redrive = dict(facts, attempts=3, served_title=f"{SK}#a0")
        self.assertEqual(WFC.attempt_route(cm, [], redrive)["route"]["model"], "m/earlier")
        self.assertEqual(WFC.attempt_route(cm, [], redrive)["route"]["attempt"], 2)
        self.assertEqual(WFC.attempt_route(cm, [], dict(redrive, served_title=None)), {})

    def test_absence_is_empty_never_guessed(self):
        self.assertEqual(WFC.attempt_route({}, [], None), {})
        self.assertEqual(WFC.attempt_route({}, [], {"status": "running", "served_model": "m"}), {},
                         "a running record with no live spawn has no observed route")
        self.assertEqual(WFC.attempt_route({}, [], {"status": "done"}), {}, "pre-stamp record")
        self.assertEqual(WFC.attempt_route({}, [], {"status": "done", "served_model": ""}), {})
        self.assertEqual(WFC.attempt_route({}, [], {"status": "done", "served_model": None}), {})
        self.assertEqual(WFC.attempt_route({}, [], {"status": "done", "served_model": "m", "attempts": True}), {})
        r = WFC.attempt_route({}, [], {"status": "done", "served_model": "m", "attempts": 1})
        self.assertIsNone(r["route"]["provider"])


class NodeFactsStamp(unittest.TestCase):
    """C: node_facts appends the runner's served stamp; absent stays absent."""

    def test_stamp_rides_and_absence_keeps_shape(self):
        r = Path(os.environ["WF_RUNS_ROOT"]) / "o3-facts"
        (r / "nodes").mkdir(parents=True)
        graph = {"name": "o3", "nodes": [{"id": "a", "type": "agent", "goal": "g", "model": "local-demo/worker-next"},
                                         {"id": "b", "type": "agent", "goal": "g"}]}
        byid = {n["id"]: n for n in graph["nodes"]}
        (r / "graph.json").write_text(json.dumps(graph))
        (r / "run.json").write_text(json.dumps({"name": "o3", "hermes_bin": "/bin/true"}))
        for nid, extra in (("a", {"served_model": "anthropic/meridian-reasoner-5-5",
                                  "served_billing_provider": "anthropic", "skey": SK,
                                  "spawn_cmd": ["hermes", "--continue", f"{SK}#a0"]}),
                           ("b", {"served_model": None})):
            (r / "nodes" / f"{nid}.json").write_text(json.dumps({
                "status": "done", "output": {"ok": True}, "ms": 5, "attempts": 1,
                "efp": WFC.efp(byid, byid[nid]), "fp_rule_version": WFC.FP_RULE_VERSION, **extra}))
        fa = WFC.node_facts(r, "a")
        self.assertEqual(fa["served_model"], "anthropic/meridian-reasoner-5-5")
        self.assertEqual(fa["served_billing_provider"], "anthropic")
        self.assertEqual(fa["served_title"], f"{SK}#a0")
        fb = WFC.node_facts(r, "b")
        self.assertNotIn("served_model", fb)
        self.assertNotIn("served_billing_provider", fb)
        self.assertEqual(WFC.attempt_route({}, [], dict(fa))["route"]["model"], "anthropic/meridian-reasoner-5-5")


class DashboardView(unittest.TestCase):
    """D: the dashboard full view publishes each execution's OWN route."""

    def drive(self, cm, st, facts):
        tmp = Path(tempfile.mkdtemp(prefix="o3-", dir=_tmp.name)) / RUN
        (tmp / "nodes").mkdir(parents=True)
        for (nid, idx) in facts:
            (tmp / "nodes" / (f"{nid}.json" if idx is None else f"{nid}.{idx}.json")).write_text("{}")
        st["run_dir"] = tmp
        fake = types.SimpleNamespace(
            graph_revision=WFC.graph_revision,
            run_state=lambda r, lock_state=None, **_: dict(st),
            run_child_metrics=lambda r, graph=None, **_: dict(cm),
            current_attempt=WFC.current_attempt,
            attempt_route=WFC.attempt_route,          # the REAL projection under test
            skey_node_prefixes=WFC.skey_node_prefixes,
            tail_events=WFC.tail_events,
            steer_receipt_index=WFC.steer_receipt_index,
            run_is_terminal=WFC.run_is_terminal,
            failed_run_still_working=WFC.failed_run_still_working,
            held_run_still_working=WFC.held_run_still_working,
            node_metrics_group=WFC.node_metrics_group,
            node_facts=lambda r, nid, index=None, **_: (dict(facts[(nid, index)])
                                                         if (nid, index) in facts else None),
            bind_current_item_claims=lambda *a, **k: 0,
            resolve_item_chat=lambda *a, **k: 0,
            fold_child_metrics=lambda rows: WFC.fold_child_metrics(rows),
            hermes_home=lambda: tmp / "home",
            profiles_root=lambda home: Path(home) / "profiles",
            node_child_home=lambda r, nid, index=None: None)
        with patch.object(api, "_workflow_common", lambda: fake), \
             patch.object(api, "profiles_by_session", lambda: {}):
            return api._view(tmp, full=True)

    def state(self, nodes):
        return {"run_id": RUN, "name": "o3", "status": "running", "runner_live": True,
                "failed_nodes": [], "nodes": nodes, "done": 0, "skipped": 0, "total": len(nodes),
                "held_gate": None, "started": None, "owner": None,
                "graph": {"name": "o3", "nodes": [
                    {"id": "solo", "type": "agent", "goal": "g", "model": "local-demo/worker-next"},
                    {"id": "fan", "type": "agent", "goal": "g", "model": "local-demo/worker-next",
                     "fanout": {"items": ["x", "y"]}},
                    {"id": "set", "type": "agent", "goal": "g", "model": "local-demo/worker-next"}]}}

    def test_routes_per_execution(self):
        home = Path(tempfile.mkdtemp(dir=_tmp.name)) / "h"
        SK_S = f"wf:{RUN}:set:abcd1234.000004"
        seed(home, [
            (f"{SK}#a0", "local-demo/worker-next", "local-demo", "2026-12-11T01:00:00"),
            (f"{SK}#a1", "anthropic/meridian-reasoner-5-5", "anthropic", "2026-12-11T01:05:00"),
            (f"{SK_F0}#a0", "anthropic/meridian-reasoner-5-5", "anthropic", "2026-12-11T01:06:00"),
            (f"{SK_F1}#a0", LONG, "openrouter", "2026-12-11T01:07:00"),
            (f"{SK_S}#a0", "anthropic/cedar-reviewer-5-2", "anthropic", "2026-12-11T00:50:00"),
        ])
        cm = WFC.child_metrics(RUN, home=home)
        node = lambda status, spawns=(), fan=False: {  # noqa: E731
            "type": "agent", "status": status, "after": [], "fanout": fan, "stale_of_amend": None,
            "active_spawns": [dict(s) for s in spawns]}
        st = self.state({
            "solo": node("running", [{"skey": f"{SK}#a1", "attempt": 1}]),
            "fan": node("running", [{"skey": f"{SK_F0}#a0", "attempt": 0},
                                    {"skey": f"{SK_F1}#a0", "attempt": 0}], fan=True),
            "set": node("done"),
        })
        facts = {("solo", None): {"status": "running", "attempts": 2},
                 ("fan", None): {"status": "running"},
                 ("fan", 0): {"status": "running"}, ("fan", 1): {"status": "running"},
                 ("set", None): {"status": "done", "attempts": 1, "served_model": "anthropic/cedar-reviewer-5-2",
                                 "served_billing_provider": "anthropic"}}
        view = self.drive(cm, st, facts)
        n = view["nodes"]
        # served != configured: the LIVE attempt 1 row, not the pin and not attempt 0.
        self.assertEqual(n["solo"]["metrics"]["route"], {"model": "anthropic/meridian-reasoner-5-5",
                         "provider": "anthropic", "attempt": 1, "phase": "live"})
        # settled: the record's stamp.
        self.assertEqual(n["set"]["metrics"]["route"], {"model": "anthropic/cedar-reviewer-5-2",
                         "provider": "anthropic", "attempt": 0, "phase": "settled"})
        # fan parent: no route — its rows span every arm.
        self.assertNotIn("route", n["fan"]["metrics"])
        # separate fan items: each its own route (the long id verbatim).
        im = n["fan"]["item_metrics"]
        self.assertEqual(im[0]["route"]["model"], "anthropic/meridian-reasoner-5-5")
        self.assertEqual(im[1]["route"], {"model": LONG, "provider": "openrouter", "attempt": 0, "phase": "live"})

    def test_records_keep_single_attempt_routes_after_session_expiry(self):
        st = self.state({"set": {"type": "agent", "status": "done"},
                         "fan": {"type": "agent", "status": "partial", "fanout": True}})
        stamp = {"status": "done", "attempts": 1, "served_model": LONG,
                 "served_billing_provider": "openrouter"}
        view = self.drive({}, st, {("set", None): stamp, ("fan", 0): stamp})
        expected = {"model": LONG, "provider": "openrouter", "attempt": 0, "phase": "settled"}
        self.assertEqual(view["nodes"]["set"]["metrics"]["route"], expected)
        self.assertEqual(view["nodes"]["fan"]["item_metrics"][0]["route"], expected)
        self.assertNotIn("route", view["nodes"]["fan"].get("metrics", {}))


if __name__ == "__main__":
    unittest.main(verbosity=1)
