#!/usr/bin/env python3
"""est-b9s2o / #692 slice 3 — the `dispatch` door verb: batch launch through
the SAME admission path `run` uses.

Red at origin/main: ACTIONS has no "dispatch" and
`door.handle({"action":"dispatch","graph":...,"items":[...]})` answers
`unknown action 'dispatch'` there; wf.py's CLI refuses the subcommand. The
assertions below therefore all fail on the pre-verb tree (T1 asserts the
registry and CLI arms directly).

Why the tests are shaped this way (laws pinned here):
- A consumed admission must be an ORDINARY run (the whole point of reusing
  run's pipeline): T8 drives a real detached runner through a dispatched item
  and compares every read surface — status key-set, per-node statuses,
  run.json, list rows — against a control run admitted by act_run with the
  same inputs; the ONLY diffs are the lane key and the timestamps, so the
  batch layer adds no distinguishable residue (a copy of an admission law
  would be #692's second scheduler, and this leg is what its absence must
  look like).
- Held rows are DATA with typed reasons (bead acceptance 2): T5 answers
  `seat-wait` from the runner's OWN pool numbers (a real .cap record + a live
  ticket), T7 answers `door-wait` from a red ledger fixture, T3 answers
  `dedup` with the incumbent — the three reasons are distinguishable without
  internal knowledge, and none of them spawns a doomed run directory (the
  runs-root census is asserted unchanged).
- The default park rides the EXISTING gate (bead acceptance 3): T6d lets
  _admission_broker_gate_wait itself do the arithmetic (park slice, ledger-vs-itself
  re-read, probe-pair spacing). Since B1 the park and the pressure reads run
  in a short-lived `wf.py dispatch-gate` child — the door must not import the
  runner — so the gate's spacing is pinned through the CHILD's env
  (WORKFLOW_DOOR_PROBE_SPACING_S) rather than a patch on a module object, and
  the booked probe slot is carried between children on
  <seats>/.dispatch-probe: T6c's first red call parks and PROBE-PASSES (the
  slot is booked in that child), the immediate second call refuses on spacing
  in the NEXT child (the carried slot), and T6e's narrow pin flips the same
  carried slot to an admit — all three verdicts are the GATE's, never the
  batch layer's — the park is ONE per call and its events.jsonl lands under
  runs_root()/dispatch/.
  Seat pressure does not park ("seat-only"): waiting drains the door, the
  runners pace the pool.
- List order is the contract (collapse-to-one law): every row-list assertion
  pins rows[i] corresponds to items[i] IN ORDER (T3, T4, T7), which is why no
  second scheduler can reorder the batch.
- The batch-dir sweep bounds the park scratch surface (owner law for
  append-type mechanisms): T6c backdates a name-shaped batch dir and proves
  the next dispatch call reaps it while keeping the fresh one.

Shelf isolation (#71): every door call happens in-process with WF_RUNS_ROOT
pinned AND wf_test_isolation installed over the door's settings reader, so no
leg can touch the estate home regardless of ordering.
"""
import hashlib
import importlib.util
import json
import os
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tests"))
import wf_test_isolation as _iso  # noqa: E402

_spec = importlib.util.spec_from_file_location("wf_door_b9s2o", ROOT / "__init__.py")
door = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(door)
_iso.install(door)   # pin settings.runs_root alongside WF_RUNS_ROOT (#71 r5)

GRAPH = {"name": "dsp verb", "nodes": [{"id": "x", "type": "echo", "output": {"ok": True}}]}


def _door_leg(s):
    return s.replace(" ", "_").replace("{", "").replace("}", "")[:24]


def _red_ledger(seats, age_s=10.0):
    """Three storm-arm outcomes (the door's own vocabulary: convoy +
    create_failed) one storm: the minimal ledger that arms a red at
    `now - age_s`, well inside ADMISSION_BROKER_STORM_WINDOW_S."""
    lines = []
    for outcome, n in (("convoy", 2), ("create_failed", 1)):
        for i in range(n):
            lines.append(json.dumps({"ts": int(time.time() - age_s) - i,
                                     "leg": "create", "outcome": outcome,
                                     "run": "fixture", "node": "fixture",
                                     "dur_ms": 40}))
    (seats / "door.jsonl").write_text("\n".join(lines) + "\n")


def _live_ticket(seats, pid=None, boottime=None):
    pid = pid if pid is not None else os.getpid()
    (seats / f"ticket-live-{pid}.json").write_text(
        json.dumps({"pid": pid, "boottime": boottime, "session": "b9s2o-fixture"}))


class _Env(unittest.TestCase):
    """Shared sandbox shape: fresh tmp home + WF_RUNS_ROOT + WF_SEATS_DIR per
    test, door default-on, probe spacing pinned for determinism."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)
        self.runs = self.root / "runs"
        self.seats = self.root / "seats"
        self.seats.mkdir()
        env = {"WF_RUNS_ROOT": str(self.runs),
               "HERMES_HOME": str(self.root / "home"),
               "WF_SEATS_DIR": str(self.seats),
               # est-sy342.109 items 1+2: this file pins dispatch-verb law; the
               # pool-wide spacing legs live in tests/test_spawn_spacing_40zxg22.py.
               # The pin belongs HERE, not in scripts/suite.py's base env: Test8
               # compares the two runs' event-name surfaces, and an ambient
               # WORKFLOW_SPAWN_SPACING_S makes `door.spacing` appear in only one
               # of them (red with the knob at 2: 'Items in the second set but not
               # the first: door.spacing'). A case must not inherit its shape from
               # the env it happens to run in.
               "WORKFLOW_SPAWN_SPACING_S": "0"}
        env = {k: v for k, v in env.items() if v is not None}
        patcher = patch.dict(os.environ, env, clear=False)
        patcher.start()
        self.addCleanup(patcher.stop)
        for k in ("WORKFLOW_DOOR", "WF_RUNS_ROOTS", "WF_DISPATCH_TIMING",
                  "FAKE_LOG", "FAKE_SLEEP"):
            patcher = patch.dict(os.environ, {}, clear=False)
            os.environ.pop(k, None)
            self.addCleanup(os.environ.setdefault, k, os.environ.get(k, ""))
        self.spawned = []

    def call(self, **kw):
        kw.setdefault("graph", GRAPH)
        return door.act_dispatch(kw)

    def rows(self, out):
        return out["rows"]

    def expect_row_shape(self, out, n):
        self.assertTrue(out.get("ok"), out)
        self.assertEqual(len(out["rows"]), n)
        self.assertEqual(out["admitted"] + out["held"] + out["refused"], n)
        self.assertEqual(out["dispatched"], n)


class Test1Registry(_Env):
    def test_a_actions_registry_and_schema(self):
        # RED at origin/main: no dispatch key there.
        self.assertIn("dispatch", door.ACTIONS)
        self.assertIs(door.ACTIONS["dispatch"], door.act_dispatch)
        with patch.object(door, "_spawn_runner", lambda r: self.spawned.append(r)):
            out = json.loads(door.handle({"action": "dispatch", "graph": GRAPH,
                                          "items": ["solo"]}))
        self.assertTrue(out.get("ok"), out)   # unknown-action pre-verb, handled now
        self.assertEqual(out["admitted"], 1)
        schema_props = door.WORKFLOW_PARAMS["properties"]
        self.assertIn("dispatch", schema_props["action"]["enum"])
        for k in ("items", "run_context_template", "lane_key_template",
                  "wait_s", "no_park"):
            self.assertIn(k, schema_props)

    def test_b_cli_arm_present(self):
        src = (ROOT / "wf.py").read_text()
        self.assertIn('"dispatch"', src)
        self.assertIn("wf.py dispatch <spec.json>", src)


class Test2Refusals(_Env):
    """Batch-level typed refusals write NOTHING (the runs dir stays empty)."""

    def test_refusals(self):
        with patch.object(door, "_spawn_runner", lambda r: self.spawned.append(r)):
            cases = [
                ({"items": "x"}, "dispatch_items"),
                ({"items": []}, "dispatch_items"),
                ({"run_context_template": ["a"]}, "dispatch_items"),
                ({"items": ["a"], "run_context_template": ["a"]}, "dispatch_template"),
                ({"items": ["a"], "lane_key_template": 5}, "dispatch_template"),
                ({"items": ["a"], "wait_s": "x"}, "dispatch_wait"),
                ({"items": ["a"], "wait_s": -1}, "dispatch_wait"),
                ({"items": ["a"], "wait_s": True}, "dispatch_wait"),
                ({"items": ["a"], "no_park": "yes"}, "dispatch_flags"),
            ]
            for extra, etype in cases:
                out = self.call(**extra)
                self.assertEqual(out.get("error_type"), etype, f"{extra} -> {out}")
                self.assertNotIn("rows", out)
            self.assertEqual(sorted(p.name for p in self.runs.iterdir())
                             if self.runs.exists() else [], [])
            self.assertEqual(self.spawned, [])


class Test3AdmissionDedup(_Env):
    def test_fan_rows_and_lane_dedup(self):
        team = "b9s2o"
        with patch.object(door, "_spawn_runner", lambda r: self.spawned.append(r)):
            out = self.call(team=team, items=["alpha", {"key": "beta"}, "gamma"],
                            run_context_template={"profile": "pr-{item}"})
            self.expect_row_shape(out, 3)
            # LIST ORDER is the contract (collapse-to-one law):
            self.assertEqual([r["item"] for r in self.rows(out)],
                             ["alpha", "beta", "gamma"])
            for row in self.rows(out):
                # LIST ORDER contract again: every admitted row carries its run_id;
                # derived lane key law: <team>/dispatch-<slug>-<sha12(key)>
                self.assertEqual(row["state"], "admitted")
                self.assertIn("run_id", row)
            for row in self.rows(out):
                rid = row["run_id"]
                rj = json.loads((self.runs / rid / "run.json").read_text())
                self.assertEqual(rj["team"], team)
                self.assertEqual(rj["lane_key"], f"{team}/dispatch-"
                                 + door._slug(GRAPH["name"]) + "-"
                                 + hashlib.sha256(row["item"].encode()).hexdigest()[:12])
                # the persisted EFFECTIVE binding is run's own surface, reused whole:
                self.assertEqual(rj["run_context_binding"],
                                 {"profile": "pr-" + row["item"]})
            self.assertEqual(len(self.spawned), 3)
            # re-dispatch the unfinished batch: SAME runs, held-dedup rows
            again = self.call(team=team, items=["alpha", {"key": "beta"}, "gamma"],
                              run_context_template={"profile": "pr-{item}"})
            self.assertEqual([r["state"] + ":" + r["reason"] for r in again["rows"]],
                             ["held:dedup"] * 3)
            for a, b in zip(again["rows"], self.rows(out)):
                self.assertEqual(a["run_id"], b["run_id"])      # SAME run named
                self.assertEqual(a["incumbent"], b["run_id"])
                self.assertIn(a["incumbent_state"], ("pending", "running"))
            self.assertEqual(len(self.spawned), 3)              # zero new spawns
            # lane_key_template="" disables dedup: fresh admissions
            fresh = self.call(team=team, items=["alpha"], lane_key_template="")
            self.assertEqual(fresh["rows"][0]["state"], "admitted")
            self.assertNotEqual(fresh["rows"][0]["run_id"], out["rows"][0]["run_id"])
            # template lane key: the FIRST call on it admits (the derived-key
            # run lives on another lane); the SECOND dedupes on the template key
            tk = self.call(team=team, items=["alpha"], lane_key_template="T/{item}")
            self.assertEqual(tk["rows"][0]["state"], "admitted")
            tk2 = self.call(team=team, items=["alpha"], lane_key_template="T/{item}")
            self.assertEqual(tk2["rows"][0]["state"], "held")
            self.assertEqual(tk2["rows"][0]["reason"], "dedup")
            self.assertEqual(tk2["rows"][0]["run_id"], tk["rows"][0]["run_id"])


class Test4Template(_Env):
    def test_materialize_and_typed_refusals(self):
        with patch.object(door, "_spawn_runner", lambda r: self.spawned.append(r)):
            out = self.call(
                items=["scalar-ask",
                       {"key": "srv", "path": "/srv/x", "n": 7, "meta": {"x": 1}},
                       {"key": "lit", "path": "/p", "n": 1, "meta": {},
                        "run_context": {"lit": ["not-a-string"]}},
                       {"run_context": "not-a-dict"}],
                run_context_template={"p": "{item}", "from": "{item.path}",
                                      "count": "{item.n}", "obj": "{item.meta}"})
            states = [r["state"] for r in out["rows"]]
            self.assertEqual(states, ["refused", "admitted", "refused", "refused"])
            self.assertIn("dispatch_item_template", out["rows"][0]["reason"])
            self.assertIn("unknown item field 'path'", out["rows"][0]["reason"])
            rj = json.loads((self.runs / out["rows"][1]["run_id"] / "run.json").read_text())
            self.assertEqual(rj["run_context_binding"],
                             {"p": "srv", "from": "/srv/x", "count": "7",
                              "obj": '{"x":1}'})
            # run's own map law propagates VERBATIM as a per-item refusal (row 3):
            self.assertIn("must be a non-empty string", out["rows"][2]["reason"])
            self.assertIn("dispatch_item", out["rows"][3]["reason"])
            self.assertEqual(len(self.spawned), 1)

    def test_item_run_context_merges_over_template(self):
        with patch.object(door, "_spawn_runner", lambda r: self.spawned.append(r)):
            out = self.call(items=[{"key": "a", "run_context": {"profile": "explicit"}}],
                            run_context_template={"profile": "pr-{item}", "extra": "x"})
            rj = json.loads((self.runs / out["rows"][0]["run_id"] / "run.json").read_text())
            # merge order: the item's own run_context overrides the materialized
            # template, and template keys the item does not name survive.
            self.assertEqual(rj["run_context_binding"],
                             {"profile": "explicit", "extra": "x"})

    def test_params_contract_binds_like_run(self):
        # dispatch adds no second binder: the materialized ctx rides run's OWN
        # _params_resolve (required-check + {run.KEY} substitution).
        g = {"name": "dsp-params", "params": {"profile": {"kind": "pin"}},
             "nodes": [{"id": "x", "type": "echo", "output": "launch {run.profile}"}]}
        with patch.object(door, "_spawn_runner", lambda r: self.spawned.append(r)):
            miss = self.call(graph=g, items=["m"],
                             run_context_template={"other": "{item}"})
            self.assertEqual(miss["rows"][0]["state"], "refused")
            self.assertIn("required pin is unbound", miss["rows"][0]["reason"])
            hit = self.call(graph=g, items=["m"],
                            run_context_template={"profile": "pr-{item}"})
            self.assertEqual(hit["rows"][0]["state"], "admitted")
            rj = json.loads((self.runs / hit["rows"][0]["run_id"] / "run.json").read_text())
            self.assertEqual(rj["run_context_binding"], {"profile": "pr-m"})


class Test5SeatWaits(_Env):
    def test_low_cap_yields_typed_held_rows(self):
        # the pool's own valid band is [4, 128]: a full pool at the floor.
        (self.seats / ".cap").write_text("4\n")
        for i in range(4):
            (self.seats / f"ticket-live-{i}.json").write_text(json.dumps(
                {"pid": os.getpid(), "boottime": None, "session": f"b9s2o-{i}"}))
        with patch.object(door, "_spawn_runner", lambda r: self.spawned.append(r)):
            out = self.call(items=["one", "two"], no_park=True)
            self.expect_row_shape(out, 2)
            for r in out["rows"]:
                self.assertEqual(r["state"], "held")
                self.assertEqual(r["reason"], "seat-wait")
                self.assertEqual(r["seats"], {"live": 4, "cap": 4})
            self.assertEqual(out["seats"], {"live": 4, "cap": 4})
            self.assertEqual(out["park"]["outcome"], "skipped")
            # held legs spawn and mkdir NOTHING (no doomed run dirs):
            self.assertEqual(self.spawned, [])
            self.assertFalse(any((p / "run.json").exists()
                                 for p in self.runs.glob("*/"))) \
                if self.runs.exists() else None
            # seat pressure alone never parks (parking cannot drain the pool):
            parked = self.call(items=["one"])
            self.assertEqual(parked["park"]["outcome"], "seat-only")
            self.assertEqual(parked["rows"][0]["reason"], "seat-wait")
            self.assertEqual(self.spawned, [])
            # the cap record was READ, never invented: .cap bytes untouched
            self.assertEqual((self.seats / ".cap").read_text().strip(), "4")


class Test6DoorPark(_Env):
    def test_b_no_park_red(self):
        _red_ledger(self.seats)
        with patch.object(door, "_spawn_runner", lambda r: self.spawned.append(r)):
            out = self.call(items=["x1", "x2"], no_park=True)
            self.expect_row_shape(out, 2)
            for r in out["rows"]:
                self.assertEqual(r["state"], "held")
                self.assertEqual(r["reason"], "door-wait")
            self.assertEqual(out["park"]["outcome"], "skipped")
            self.assertEqual(out["door"]["signal"], "red")
            self.assertEqual(self.spawned, [])

    def test_c_park_probe_pass_then_spacing_refusal(self):
        _red_ledger(self.seats)
        # Subprocess seam (B1): the probe slot is booked in the park CHILD and
        # carried to the next child on <seats>/.dispatch-probe, so the gap the
        # second call owes is measured across process launches (~0.4 s each on
        # this file). The gate's spacing is therefore pinned through the child
        # env — the leg tests the GATE's `_fits` arithmetic, and a pin keeps a
        # loaded runner's process launch from deciding the verdict. The pin is
        # 60 s: the inter-call path measures 1.6-3.0 s (H1), so any pin near
        # that range is a launch-latency bet, while 60 s makes the second call
        # owe ~57 s against the 3.0 s budget — it refuses whatever the launch
        # speed. The first call is unaffected: a fresh seats dir has no carried
        # slot, so it is still a first probe and passes. The budget was 0.6 s:
        # the red park spends half the wall and the gate reserves the greater
        # of 15% of it and 0.25 s, leaving 0.05 s of slack, so any sleep
        # overshoot refused the first call. 3.0 s leaves 1.05 s of slack and
        # keeps the carried 60 s pin far beyond the budget. test_e is
        # the same carry with a NARROW pin: the opposite verdict.
        with patch.dict(os.environ, {"WORKFLOW_DOOR_PROBE_SPACING_S": "60"}):
            with patch.object(door, "_spawn_runner", lambda r: self.spawned.append(r)):
                first = self.call(items=["solo"], wait_s=3.0)
                self.assertEqual(first["rows"][0]["state"], "admitted")
                self.assertEqual(first["park"]["outcome"], "cleared")
                self.assertGreaterEqual(first["park"]["waited_s"], 0.25)  # the real slice
                batch = self.runs / "dispatch"
                dirs = sorted(p for p in batch.iterdir())
                self.assertEqual(len(dirs), 1)
                events = [json.loads(l) for l in
                          (dirs[0] / "events.jsonl").read_text().splitlines()]
                self.assertEqual([e["event"] for e in events], ["door.park", "door.probe"])
                self.assertLess(events[0]["park_s"], 3.0)   # ONE park inside the wait
                second = self.call(items=["solo2"], wait_s=3.0)
                self.assertEqual(second["park"]["outcome"], "refused")
                self.assertEqual(second["rows"][0]["reason"], "door-wait")
                self.assertIn("probe spacing", second["rows"][0]["detail"])
                self.assertEqual(second["rows"][0]["state"], "held")
                self.assertEqual(len(self.spawned), 1)      # refusal spawned nothing

    def test_d_batch_dir_sweep(self):
        stale = self.runs / "dispatch" / "d20200101000000-9"
        stale.mkdir(parents=True)
        (stale / "events.jsonl").write_text("")
        old = time.time() - 90000
        os.utime(stale, (old, old))
        _red_ledger(self.seats)
        with patch.object(door, "_spawn_runner", lambda r: self.spawned.append(r)):
            self.call(items=["solo"], wait_s=0.6)
        self.assertFalse(stale.exists())
        self.assertEqual(len(list((self.runs / "dispatch").iterdir())), 1)

    def test_e_fresh_red_with_affordable_spacing_admits(self):
        # A red whose storm outcomes are only 1 s old arms the same park. With
        # the gate's OWN spacing knob widened past the elapsed gap the probe
        # fits inside the wall and the item admits (the ledger-vs-itself
        # re-read never saw a NEW landing — we are the only spawn). Proves the
        # park is gate-law, not fixture age: same call shape as test_c, the
        # opposite spacing verdict.
        #
        # Subprocess seam (B1): the park and the reads happen in a short-lived
        # `wf.py dispatch-gate` child, so the gate's spacing constant is widened
        # through the CHILD's env (WORKFLOW_DOOR_PROBE_SPACING_S) instead of a
        # patch on a module object, and the booked probe slot rides from one
        # child to the next on <seats>/.dispatch-probe. A future-carried slot
        # is seeded (clamped to 0 s elapsed) so the verdict rides the gate's
        # own spacing arithmetic, not the previous child's launch latency: the
        # warm call books .05 s after it, and with the default 1.5 s the same
        # probe refuses. test_c is the same carry seen from the other side (it
        # REFUSES there on a 60 s pin).
        _red_ledger(self.seats, age_s=1.0)
        (self.seats / ".dispatch-probe").write_text(f"{time.time() + 30:.6f}")
        with patch.dict(os.environ, {"WORKFLOW_DOOR_PROBE_SPACING_S": "0.05"}):
            with patch.object(door, "_spawn_runner", lambda r: self.spawned.append(r)):
                # 1.4 s leaves 0.45 s between the red park + the 0.25 s
                # reserve floor and the budget (0.9 s left 0.20 s and refused
                # the probe when a sleep ran late), while the default 1.5 s
                # spacing still refuses the same probe.
                warm = self.call(items=["w"], wait_s=1.4)
                self.assertEqual(warm["park"]["outcome"], "cleared")
                self.assertEqual(warm["rows"][0]["state"], "admitted")
                out = self.call(items=["z"], wait_s=1.4)
        self.assertEqual(out["park"]["outcome"], "cleared")
        self.assertEqual(out["rows"][0]["state"], "admitted")


class Test7RefusedPropagation(_Env):
    def test_refused_rows_are_run_errors(self):
        bad = {"name": "dsp bad", "nodes": [{"id": "x", "type": "echo",
                                             "output": {}, "after": ["nope"]}]}
        with patch.object(door, "_spawn_runner", lambda r: self.spawned.append(r)):
            out = self.call(graph=bad, items=["a", "b"], lane_key_template="")
            self.assertEqual([r["state"] for r in out["rows"]], ["refused", "refused"])
            self.assertIn("after", out["rows"][0]["reason"])
            self.assertEqual(self.spawned, [])
        # team law applies exactly as run enforces it (batch-level typed refusal):
        seg = self.call(graph=GRAPH, items=["a"], team="t" * 65)
        self.assertEqual(seg, {"error": "team must be a non-empty string of "
                                        "at most 64 characters"})


class Test8RunE2E(_Env):
    """Bead acceptance 2's strong half: a CONSUMED admission is an ordinary
    run. Drive a real detached runner (fake hermes bin, real seat pool) from a
    dispatch call and from act_run with the same inputs; every read surface
    must agree except the lane key and the clock."""

    def test_dispatched_run_indistinguishable_from_run_created(self):
        g = {"name": "dsp e2e", "nodes": [{"id": "solo", "type": "agent",
                                             "goal": "say hi"}]}
        ctl_ctx = {"profile": "pr-solo"}
        with patch.object(door, "_hermes_bin",
                          lambda: str(ROOT / "tests" / "fake")):
            ctl = door.act_run({"graph": g, "team": "e2eteam",
                                "lane_key": "e2eteam/ctl",
                                "name": "dsp-e2e", "run_context": ctl_ctx})
            self.assertIn("run_id", ctl)
            out = self.call(team="e2eteam", graph=g,
                            items=[{"key": "solo", "name": "dsp-e2e"}],
                            run_context_template={"profile": "pr-{item}"})
            self.assertEqual(out["rows"][0]["state"], "admitted")
            rid_c, rid_d = ctl["run_id"], out["rows"][0]["run_id"]
            deadline = time.time() + 60
            while time.time() < deadline:
                if all((self.runs / r / "runner_exit.json").exists()
                       for r in (rid_c, rid_d)):
                    break
                time.sleep(0.25)
            else:
                self.fail("e2e runners did not settle within 60 s")
            # the real seat pool saw the spawn: the runner RECORDED the cap
            self.assertTrue((self.seats / ".cap").read_text().strip().isdigit())
            # no ticket survives a settled run (released on child death)
            self.assertEqual([t.name for t in self.seats.glob("*.json")
                              if "ticket" in t.name], [])
            sa, sb = door.act_status({"run_id": rid_c}), door.act_status({"run_id": rid_d})
            # same read-model key-set, both verdict done, node done
            self.assertEqual(sorted(sa.keys()), sorted(sb.keys()))
            self.assertEqual(sa["status"], sb["status"])
            self.assertEqual({k: v["status"] for k, v in sa["nodes"].items()},
                             {k: v["status"] for k, v in sb["nodes"].items()})
            ja = json.loads((self.runs / rid_c / "run.json").read_text())
            jb = json.loads((self.runs / rid_d / "run.json").read_text())
            diff = {k for k in ja if ja.get(k) != jb.get(k)}
            self.assertLessEqual(diff, {"lane_key", "created_at", "started"})
            self.assertIn("lane_key", diff)
            la = next(r for r in door.act_list({})["runs"] if r["run_id"] == rid_c)
            lb = next(r for r in door.act_list({})["runs"] if r["run_id"] == rid_d)
            self.assertEqual(sorted(la.keys()), sorted(lb.keys()))
            # events: same lifecycle shape, both landed
            ea = {json.loads(l)["event"] for l in
                  (self.runs / rid_c / "events.jsonl").read_text().splitlines()}
            eb = {json.loads(l)["event"] for l in
                  (self.runs / rid_d / "events.jsonl").read_text().splitlines()}
            self.assertIn("node.finished", ea)     # the agent lane settled on both
            self.assertEqual(ea, eb)               # identical event-name surface
        # the dispatched lane dedupes exactly like a run-created lane:
        with patch.object(door, "_spawn_runner", lambda r: None):
            again = self.call(team="e2eteam", graph=g,
                              items=[{"key": "solo", "name": "dsp-e2e"}],
                              run_context_template={"profile": "pr-{item}"})
            self.assertEqual(again["rows"][0]["state"], "admitted")
            # a DONE incumbent frees the lane for a fresh admission (run law)


class Test9GateHonesty(_Env):
    """est-sy342.108 (follow-ups from #912): the honesty mapping around the
    `wf.py dispatch-gate` probe child had NO test, so the review's mutants
    M1/M2/M6 (dead probe reported as an admission, refusal that launched,
    absent-vs-dead collapsed) all survived. These legs pin the mapping the
    docstring promises: a DEAD probe refuses the whole call, an ABSENT wf.py
    fails open to the plain fan, the refusal never advises a knob that does
    not bypass this read, and park.waited_s is the GATE's own measurement
    carried out of the child rather than the door-side span."""

    def test_a_dead_probe_refuses_whole_call(self):
        # (None, reason!=absent) -> typed whole-call refusal, nothing
        # launched, and NO WORKFLOW_DOOR=off advice: the probe child spawns
        # unconditionally whenever dispatch runs, so the knob changes what
        # the child REPORTS, never whether the read happens.
        with patch.object(door, "_dispatch_gate_child",
                          lambda req: (None, "crashed: boom")), \
             patch.object(door, "_spawn_runner",
                          lambda r: self.spawned.append(r)):
            out = self.call(items=["a", "b"])
        self.assertEqual(out.get("error_type"), "dispatch_gate")
        self.assertNotIn("rows", out)
        self.assertIn("crashed: boom", out["error"])   # the real cause rides
        self.assertNotIn("WORKFLOW_DOOR", out["error"])  # no misleading knob
        self.assertEqual(self.spawned, [])
        self.assertFalse(self.runs.exists() and any(self.runs.iterdir()))

    def test_b_absent_runner_child_fans_open(self):
        # The two failure kinds stay separated. A partial-tree copy with no
        # wf.py beside the door reports "absent" (detected before any spawn),
        # and act_dispatch fails open to the plain fan — the exact
        # WORKFLOW_DOOR=off meaning — admitting every item with no park.
        empty = self.root / "partial"
        empty.mkdir()
        (empty / "__init__.py").write_text("")   # location only; the probe
        # just stats its sibling, so an empty file stands in for the door
        with patch.object(door, "__file__", str(empty / "__init__.py")):
            probe, why = door._dispatch_gate_child({"wait_s": 0.0})
        self.assertIsNone(probe)
        self.assertEqual(why, "absent")
        with patch.object(door, "_dispatch_gate_child",
                          lambda req: (None, "absent")), \
             patch.object(door, "_spawn_runner",
                          lambda r: self.spawned.append(r)):
            out = self.call(items=["a", "b"], wait_s=0.6)
        self.expect_row_shape(out, 2)
        self.assertEqual([r["state"] for r in out["rows"]],
                         ["admitted", "admitted"])
        self.assertEqual(out["park"], {"waited_s": 0.0, "outcome": None})
        self.assertEqual(len(self.spawned), 2)

    def test_c_park_waited_s_is_the_child_report(self):
        # park.waited_s must be the GATE's number carried out of the child.
        # The door-side monotonic span around the child call folds the child
        # LAUNCH into the waited figure (a ~0.4 s lie per park on this file,
        # test_c of Test6 names the launch cost); the child's own report
        # measures only the admission wait inside the gate. A distinct
        # sentinel value is asserted exactly, so neither the span (which a
        # fake child answers near 0.0) nor a copy of another field passes.
        _red_ledger(self.seats)
        calls = []

        def fake(req):
            calls.append(req)
            if len(calls) == 1:
                return ({"ok": True, "door_enabled": True,
                         "seats": {"live": 0, "cap": 4}, "park": {}}, None)
            return ({"ok": True, "door_enabled": True,
                     "seats": {"live": 0, "cap": 4},
                     "park": {"waited_s": 0.27, "outcome": "cleared",
                              "detail": None}}, None)

        with patch.object(door, "_dispatch_gate_child", fake), \
             patch.object(door, "_spawn_runner",
                          lambda r: self.spawned.append(r)):
            out = self.call(items=["solo"], wait_s=0.6)
        self.assertEqual(out["park"]["outcome"], "cleared")
        self.assertEqual(out["park"]["waited_s"], 0.27)
        self.assertEqual(len(calls), 2)     # initial read + ONE park child;
        # the admission's post-fan view is still fresh (cadence, not per-item)
        self.assertIn("park_dir", calls[1])
        self.assertTrue(calls[1]["park_name"].startswith("dispatch:d"))
        self.assertGreater(calls[1]["wait_s"], 0.5)   # the full budget rides

    def test_d_seat_reread_cadence_bounds_the_probe_children(self):
        # One probe child PER ADMITTED ITEM was an unbounded subprocess tax
        # on the fan (N launches for one pressure picture). The view is now
        # refreshed on a bounded cadence instead: a fast fan of admissions
        # re-reads at most once past the initial probe.
        calls = []

        def fake(req):
            calls.append(req)
            return ({"ok": True, "door_enabled": False,
                     "seats": {"live": 0, "cap": 4}, "park": {}}, None)

        with patch.object(door, "_dispatch_gate_child", fake), \
             patch.object(door, "_spawn_runner",
                          lambda r: self.spawned.append(r)):
            out = self.call(items=["i1", "i2", "i3", "i4"])
        self.assertEqual([r["state"] for r in out["rows"]], ["admitted"] * 4)
        self.assertLessEqual(len(calls), 2)   # origin/main: 5 (one per item)

    def test_e_cadence_zero_refreshes_after_every_admission(self):
        # The cadence knob is real: at zero the re-read runs after every
        # admission, and a pool that filled behind the first item turns the
        # rest into typed seat-wait rows (the old per-item probe's useful
        # half survives as the cadence floor, not as an unbounded rate).
        calls = []

        def fake(req):
            calls.append(req)
            live = 4 if len(calls) >= 2 else 0
            return ({"ok": True, "door_enabled": False,
                     "seats": {"live": live, "cap": 4}, "park": {}}, None)

        with patch.object(door, "_dispatch_gate_child", fake), \
             patch.object(door, "_spawn_runner",
                          lambda r: self.spawned.append(r)), \
             patch.object(door, "DISPATCH_SEAT_REFRESH_S", 0.0):
            out = self.call(items=["i1", "i2", "i3"])
        self.assertEqual([r["state"] for r in out["rows"]],
                         ["admitted", "held", "held"])
        self.assertEqual([r["reason"] for r in out["rows"][1:]],
                         ["seat-wait"] * 2)
        self.assertEqual(len(calls), 2)      # initial + ONE refresh; the
        # held items never re-probe (only admissions used to)

    def test_f_park_child_death_holds_batch_probe_failed(self):
        # The row's M2 (teeth_mut.sh M2-parkdeath-cleared: probe-failed ->
        # cleared + unblocked): a park child that DIES was read as a
        # cleared wait and the fan launched off a door the death proved
        # nothing about. Red ledger, first answer ok with door_enabled
        # true, the PARK call (None, "TimeoutExpired: ..."): the batch
        # stays held (park.outcome probe-failed), every row names the real
        # cause, and nothing launched — the runs root holds only the park
        # scratch, no run dir.
        _red_ledger(self.seats)
        calls = []

        def fake(req):
            calls.append(req)
            if len(calls) == 1:
                return ({"ok": True, "door_enabled": True,
                         "seats": {"live": 0, "cap": 4}, "park": {}}, None)
            return (None, "TimeoutExpired: Command timed out after 15.0 s")

        with patch.object(door, "_dispatch_gate_child", fake), \
             patch.object(door, "_spawn_runner",
                          lambda r: self.spawned.append(r)):
            out = self.call(items=["a", "b"], wait_s=0.6)
        self.assertEqual(out["park"]["outcome"], "probe-failed")
        self.assertEqual([r["state"] for r in out["rows"]], ["held", "held"])
        self.assertEqual([r["reason"] for r in out["rows"]], ["door-wait"] * 2)
        for r in out["rows"]:
            self.assertIn("TimeoutExpired", r["detail"])   # the cause rides
        self.assertEqual(self.spawned, [])
        self.assertEqual(sorted(p.name for p in self.runs.iterdir()),
                         ["dispatch"])          # no run dir was ever made


class Test10DirectDispatchGateLeg(_Env):
    """est-sy342.108 F1: the future-stamp clamp and the child's spacing env,
    proven by spawning `wf.py dispatch-gate` DIRECTLY. The indirect legs
    (Test6) measure their margins across TWO process launches, so their
    verdicts ride launch latency; this arm pre-books <seats>/.dispatch-probe
    30 s in the future and asserts the outcome inside ONE child, where the
    margin depends only on the gate's own arithmetic.
    est-sy342.109 item 3 adds the no-reserve arm (test_c): the gate spawns
    nothing, so it books no titled-create slot."""

    def _spawn_arm(self, spacing_env, extra_env=None, wait_s=0.6):
        park_dir = self.root / "park"
        park_dir.mkdir(exist_ok=True)
        spec = {"wait_s": wait_s, "park_dir": str(park_dir),
                "park_name": "dispatch:f1"}
        env = {**os.environ,
               "WF_RUNS_ROOT": str(self.runs),
               "WF_SEATS_DIR": str(self.seats),
               "HERMES_HOME": str(self.root / "home"),
               "WORKFLOW_DOOR_PROBE_SPACING_S": spacing_env}
        env.pop("WORKFLOW_DOOR", None)
        env.update(extra_env or {})
        cp = subprocess.run([sys.executable, str(ROOT / "wf.py"),
                             "dispatch-gate", json.dumps(spec)],
                            capture_output=True, text=True, timeout=60,
                            env=env, cwd=str(ROOT))
        self.assertEqual(cp.returncode, 0, cp.stderr)
        return json.loads(cp.stdout.strip().splitlines()[-1])

    def test_a_future_stamp_reads_zero_elapsed(self):
        # A wall-clock step may not stretch a park: the carried stamp is
        # clamped at 0 s elapsed, so with the 0.05 s pin the probe passes
        # inside the 3.0 s budget — cleared with launch latency fully out
        # of the picture. Without the clamp the same stamp owes ~30 s and
        # the leg refuses (the receipt's mutation proves the reversal).
        _red_ledger(self.seats)
        (self.seats / ".dispatch-probe").write_text(f"{time.time() + 30:.6f}")
        out = self._spawn_arm("0.05", wait_s=3.0)
        self.assertEqual(out["park"]["outcome"], "cleared")
        self.assertLess(out["park"]["waited_s"], 3.0)   # inside the budget:
        # the number is the CHILD's park, not a door-side span
        self.assertEqual(out["door_enabled"], True)
        carried = float((self.seats / ".dispatch-probe").read_text().strip())
        self.assertLessEqual(carried, time.time() + 1.0)   # the future stamp
        # was OVERWRITTEN by the carry-back — the slot stays bounded

    def test_b_spacing_env_is_honoured_by_the_child(self):
        # The same request with the override blanked runs the gate's OWN
        # default spacing (1.5 s): the future stamp still reads 0 s elapsed,
        # but after the ~0.7 s park the probe owes ~0.8 s plus the 0.25 s
        # reserve floor against the 1.4 s budget — refused on spacing. The park
        # keeps 0.7 s of abort room; the 0.6 s budget left 0.3 s and turned
        # a late sleep into a cancelled park instead of the spacing refusal.
        # That refusal is proof the env was READ (mutant M4 collapsed both
        # halves); the cleared half above is the proof it was honoured. The
        # margin lives inside ONE child.
        _red_ledger(self.seats)
        (self.seats / ".dispatch-probe").write_text(f"{time.time() + 30:.6f}")
        out = self._spawn_arm("", wait_s=1.4)
        self.assertEqual(out["park"]["outcome"], "refused")
        self.assertIn("probe spacing", out["park"]["detail"])

    def test_c_gate_arm_takes_no_spacing_reservation(self):
        # est-sy342.109 item 3 (OPERATOR RULING: the dispatch gate takes no
        # spacing reservation). Three back-to-back PARKED admissions against a
        # fresh seats dir and a green door, with the spawn-spacing knob FORCED
        # to 2.0 — a natural run proves nothing either way, and the door's own
        # probe-spacing is pinned out of the picture by the 0.05 override this
        # class already uses. Red at origin/main 83860f62: the first call books
        # `now + 2.0` and passes (waited_s 0.0), then calls two and three each
        # PAY the interval (measured waited_s 2.0 / 2.0 here) and leave two
        # `door.spacing` rows in the park dir — the gate spawned nothing, yet
        # the pool was charged a titled-create slot for it and the caller paid
        # a wait for that slot, ON TOP of the real reservation the dispatched
        # runner's child books when it actually spawns. Green at this head: the
        # no-reserve arm books nothing, so the seats dir stays EMPTY, the park
        # ledger holds no spacing receipt, and no call pays a spacing wait.
        # est-sy342.130 FU-2: the bound is `< 0.5`, not `== 0.0` —
        # `waited_s` is the child's own `round(monotonic delta, 2)`, so any
        # >= 5 ms stall anywhere in the gate call (GIL handoff, scheduler
        # slice: an injected 8 ms sleep reads exactly 0.01) reddened the
        # exact equality while the door booked and charged nothing. The red
        # value of a paid wait is 1.6-2.0 here (spacing 2.0, wait_s 8.0: the
        # pressure cap leaves >= 1.6), so the bound keeps every tooth with no
        # timing bet. Reversal: `reserve=False` -> `reserve=True` at the arm
        # (one word) reddens all three assertions below (receipt row ITEM 2).
        for i in range(3):
            out = self._spawn_arm("0.05", {"WORKFLOW_SPAWN_SPACING_S": "2.0"},
                                  wait_s=8.0)
            self.assertEqual(out["park"]["outcome"], "cleared", f"call {i}")
            self.assertLess(out["park"]["waited_s"], 0.5,
                            f"call {i} paid {out['park']['waited_s']} s of "
                            f"spacing for a spawn that never happened")
        led = self.root / "park" / "events.jsonl"
        rows = [json.loads(l) for l in led.read_text().splitlines()
                if '"door.spacing"' in l] if led.exists() else []
        self.assertEqual(rows, [])
        self.assertEqual(sorted(p.name for p in self.seats.iterdir()), [])
        # The gate touched NO seats-dir surface at all: no `spawn-stamp.txt`
        # (that is the pool's reservation file, and on origin/main this exact
        # leg leaves one behind), and not even the probe carry — the probe slot
        # books only on the red-door probe path, which a green door never takes.


class Test11ProbeSeam(_Env):
    """est-sy342.108 N1 seam legs: the malformed-answer mapping is tested AT
    THE REAL SEAM — door.subprocess.run is patched, not _dispatch_gate_child
    — so the parsing and error mapping INSIDE the function are under test
    (the Test9 stubs replace it wholesale, which is how the battery's M6,
    M6-no-child-timeout `timeout=timeout,` -> `timeout=None,`, survived).
    Every malformed answer must refuse the whole call with a typed
    dispatch_gate error and 0 run dirs, and the park budget must reach the
    child as its bound: the seam receives
    timeout == wait_s + DISPATCH_GATE_MARGIN_S, tied per call to the
    wait_s riding the same argv — no timing bet anywhere."""

    def _seam(self, impl, **call_kw):
        """One dispatch call with door.subprocess.run replaced by impl for
        dispatch-gate argv (anything else falls through to the real run,
        so the admitted fan behaves normally). Returns (out, calls): the
        payload and the recorded (argv, kwargs) of every probe-child
        launch, in call order."""
        calls = []
        real = subprocess.run

        def fake_run(argv, **kw):
            if isinstance(argv, (list, tuple)) and len(argv) > 2 \
                    and argv[2] == "dispatch-gate":
                calls.append((list(argv), kw))
                return impl(argv, kw)
            return real(argv, **kw)

        with patch.object(door.subprocess, "run", fake_run), \
             patch.object(door, "_spawn_runner",
                          lambda r: self.spawned.append(r)):
            out = self.call(items=["a", "b"], **call_kw)
        return out, calls

    def _assert_whole_call_refusal(self, out, calls):
        self.assertEqual(out.get("error_type"), "dispatch_gate")
        self.assertNotIn("rows", out)
        self.assertEqual(len(calls), 1)          # refused at the first read
        self.assertEqual(self.spawned, [])
        self.assertFalse(self.runs.exists() and any(self.runs.iterdir()))

    def test_a_garbage_stdout_refuses(self):
        out, calls = self._seam(
            lambda argv, kw: subprocess.CompletedProcess(
                argv, 0, "not json at all", ""))
        self._assert_whole_call_refusal(out, calls)
        self.assertIn("no JSON answer", out["error"])

    def test_b_nonzero_rc_refuses(self):
        out, calls = self._seam(
            lambda argv, kw: subprocess.CompletedProcess(
                argv, 3, "", "child-boom"))
        self._assert_whole_call_refusal(out, calls)
        self.assertIn("exit 3", out["error"])
        self.assertIn("child-boom", out["error"])

    def test_c_oserror_refuses(self):
        def boom(argv, kw):
            raise OSError("seam-boom")
        out, calls = self._seam(boom)
        self._assert_whole_call_refusal(out, calls)
        self.assertIn("OSError: seam-boom", out["error"])

    def test_d_timeout_refuses(self):
        def boom(argv, kw):
            raise subprocess.TimeoutExpired(cmd=argv[1], timeout=kw["timeout"])
        out, calls = self._seam(boom)
        self._assert_whole_call_refusal(out, calls)
        self.assertIn("TimeoutExpired", out["error"])

    def test_e_bound_reaches_the_child(self):
        # Red ledger + a well-formed ok answer: the initial read AND the
        # park child both cross the seam, and EACH carries the bound. M6
        # (timeout=None) reddens here while every other leg stays green —
        # the bound is production-internal and no stub can see it.
        _red_ledger(self.seats)

        def ok(argv, kw):
            return subprocess.CompletedProcess(
                argv, 0, json.dumps({"ok": True, "door_enabled": True,
                                     "seats": {"live": 0, "cap": 4},
                                     "park": {"waited_s": 0.1,
                                              "outcome": "cleared"}}), "")

        out, calls = self._seam(ok, wait_s=0.6)
        self.assertGreaterEqual(len(calls), 2)   # initial + ONE park child
        for argv, kw in calls:
            req = json.loads(argv[3])
            self.assertEqual(
                kw["timeout"],
                float(req.get("wait_s") or 0) + door.DISPATCH_GATE_MARGIN_S)
        self.assertEqual(out["park"]["outcome"], "cleared")
        self.assertEqual([r["state"] for r in out["rows"]],
                         ["admitted", "admitted"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
