#!/usr/bin/env python3
"""est-043wk: one shared efp memo per read — diamond graphs stay linear.

Pinned here:
  A. Read model: a diamond graph with 6 status=running spawn records (the
     17:37 dashboard outage shape) costs at most linear def_hash calls in
     run_state and run_overview, and finishes within a fixed multiple of a
     locally measured def_hash unit (a machine-speed-independent time bound).
  B. Runner graph.lock site: wf._notify_node_failure's node_rec walk on a
     failed heavy node is linear def_hash calls too, and releases graph.lock.
  C. Dashboard worker slots: one slow census scan never occupies every worker
     thread — a probe submitted to the same small thread pool answers while the
     scan is still blocked and RUNS_CACHE_MAX_WAITERS cold readers wait; warm
     readers get the previous snapshot at once.

Standalone, stdlib only: python3 tests/test_shared_fp_memo_043wk.py
"""
import fcntl
import importlib.util
import json
import os
import shutil
import sys
import tempfile
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

HERE = Path(__file__).resolve().parent
BUILD = HERE.parent
sys.path.insert(0, str(BUILD))

_tmp = tempfile.TemporaryDirectory(prefix=".tmp-memo043-", dir=HERE)
HOME = Path(_tmp.name)
os.environ["HERMES_HOME"] = str(HOME)
os.environ["WF_RUNS_ROOT"] = str(HOME / "workflows")
(HOME / "config.yaml").write_text("model:\n  default: test-model\n")
RUNS = Path(os.environ["WF_RUNS_ROOT"])
RUNS.mkdir(parents=True, exist_ok=True)

import wfcommon as c   # noqa: E402
import wf              # noqa: E402

FAILS = []


def check(name, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + name + (f"  [{detail}]" if detail and not cond else ""))
    if not cond:
        FAILS.append(name)


def diamond_graph(layers=10):
    """s -> (p_i, q_i) -> j_i -> ... -> f: 2^layers ancestor paths."""
    nodes = [{"id": "s", "type": "agent", "goal": "start", "after": [], "timeout": 600}]
    prev = "s"
    for i in range(layers):
        for side in ("p", "q"):
            nodes.append({"id": f"{side}{i}", "type": "agent", "goal": f"{side}{i}",
                          "after": [prev], "timeout": 600})
        nodes.append({"id": f"j{i}", "type": "agent", "goal": f"join {i}",
                      "after": [f"p{i}", f"q{i}"], "timeout": 600})
        prev = f"j{i}"
    nodes.append({"id": "f", "type": "agent", "goal": "final", "after": [prev], "timeout": 600})
    return {"name": "diamond", "nodes": nodes}


def efp_of(graph, nid):
    byid = {n["id"]: n for n in graph["nodes"]}
    return c.efp(byid, byid[nid], memo={})


def pt():
    """Parent-process CPU clock: machine speed cancels in a CPU-time ratio and
    a subprocess wait (the runner-lock probe) is excluded."""
    return time.process_time()


class counter:
    def __enter__(self):
        self.stats = {"calls": 0}
        self._mods, self._real = [], []
        stats = self.stats
        for mod in (c, getattr(wf, "wfcommon", c)):
            if mod in self._mods:
                continue
            real = mod.def_hash

            def counted(node, rule=c.FP_RULE_VERSION, real=real, stats=stats):
                stats["calls"] += 1
                return real(node, rule)
            self._mods.append(mod)
            self._real.append(real)
            mod.def_hash = counted
        return self.stats

    def __exit__(self, *a):
        for mod, real in zip(self._mods, self._real):
            mod.def_hash = real


def chain_graph(n_nodes):
    """A linear chain of the same node count (the speed reference read)."""
    nodes = [{"id": "n0", "type": "agent", "goal": "n0", "after": [], "timeout": 600}]
    for i in range(1, n_nodes):
        nodes.append({"id": f"n{i}", "type": "agent", "goal": f"n{i}",
                      "after": [f"n{i - 1}"], "timeout": 600})
    return {"name": "chain", "nodes": nodes}


def write_run(rid, graph, records, ledger=None):
    d = RUNS / rid
    if d.exists():
        shutil.rmtree(d)
    (d / "nodes").mkdir(parents=True)
    (d / "gates").mkdir()
    (d / "graph.json").write_text(json.dumps(graph))
    (d / "run.json").write_text(json.dumps({"run_id": rid, "name": rid,
                                            "started": "2026-12-23T00:00:00+00:00"}))
    for nid, rec in records.items():
        (d / "nodes" / f"{nid}.json").write_text(json.dumps(rec))
    if ledger is not None:
        (d / "spawn-ledger.jsonl").write_text(
            "".join(json.dumps(r) + "\n" for r in ledger))
    return d


# ---- A. read model: diamond + running spawn records stays linear ------------
def t_read_model():
    g = diamond_graph(10)
    # six status=running records on the heaviest nodes, valid efp; the
    # spawn-ledger proves them as a foreign-namespace child of the live runner
    heavy = ["f", "j9", "p9", "q9", "j8", "p8"]
    recs = {nid: {"status": "running", "efp": efp_of(g, nid),
                  "fp_rule_version": c.FP_RULE_VERSION, "pid": 2000000,
                  "skey": f"skey-{nid}", "attempt": 1}
            for nid in heavy}
    ledger = [{"role": "runner", "pid": 1}] + [
        {"role": "child", "pid": 2000000, "skey": f"skey-{nid}"} for nid in heavy]
    d = write_run("diamond-run", g, recs, ledger=ledger)
    lock = (d / "runner.lock").open("a+b")
    fcntl.flock(lock, fcntl.LOCK_EX)          # live runner: _active_spawns runs

    # speed reference: a linear chain with the same node count and the same
    # number of running spawn records; machine speed cancels in the ratio.
    cg = chain_graph(len(g["nodes"]))
    heavychain = [f"n{len(cg['nodes']) - 1 - i}" for i in range(6)]
    crecs = {nid: {"status": "running", "efp": efp_of(cg, nid),
                   "fp_rule_version": c.FP_RULE_VERSION, "pid": 2000000,
                   "skey": f"skey-{nid}", "attempt": 1}
             for nid in heavychain}
    cledger = [{"role": "runner", "pid": 1}] + [
        {"role": "child", "pid": 2000000, "skey": f"skey-{nid}"} for nid in heavychain]
    cd = write_run("chain-run", cg, crecs, ledger=cledger)
    clock = (cd / "runner.lock").open("a+b")
    fcntl.flock(clock, fcntl.LOCK_EX)
    try:
        c._READ_CACHE.clear()
        t0 = pt()
        c.run_state(cd)
        t_ref = max(pt() - t0, 1e-6)
        c._READ_CACHE.clear()
        with counter() as st:
            t0 = pt()
            state = c.run_state(d)
            el_state = pt() - t0
        check("A1 run_state sees the live running shape with active spawns",
              isinstance(state, dict) and state.get("runner_live") is True
              and state["nodes"]["f"].get("active_spawns"),
              str(state and {"live": state.get("runner_live"),
                             "f": state["nodes"]["f"].get("active_spawns")}))
        check("A2 run_state def_hash calls at most linear in the steps",
              0 < st["calls"] <= 2 * len(g["nodes"]) + 16,
              f"calls={st['calls']} nodes={len(g['nodes'])}")
        check("A3 run_state CPU time within a small multiple of the linear chain read",
              el_state <= 8 * t_ref,
              f"diamond={el_state:.3f}s chain_ref={t_ref:.3f}s")
        c._READ_CACHE.clear()
        with counter() as st:
            t0 = pt()
            ov = c.run_overview(d)
            el_ov = pt() - t0
        with counter() as st_warm:
            c.run_overview(d)
        c._READ_CACHE.clear()
        t0 = pt()
        c.run_overview(cd)
        ov_ref = max(pt() - t0, 1e-6)
        check("A4 run_overview cold def_hash calls at most linear in the steps",
              0 < st["calls"] <= 2 * len(g["nodes"]) + 16,
              f"calls={st['calls']} nodes={len(g['nodes'])}")
        check("A5 run_overview carries the graph",
              isinstance(ov, dict) and len(ov.get("nodes") or []) == len(g["nodes"]),
              str(len((ov or {}).get("nodes") or [])))
        check("A6 run_overview CPU time within a small multiple of the linear chain read",
              el_ov <= 8 * ov_ref, f"diamond={el_ov:.3f}s chain_ref={ov_ref:.3f}s")
        check("A7 warm run_overview re-hashes nothing", st_warm["calls"] == 0,
              f"calls={st_warm['calls']}")
    finally:
        fcntl.flock(lock, fcntl.LOCK_UN)
        lock.close()
        fcntl.flock(clock, fcntl.LOCK_UN)
        clock.close()


# ---- B. runner graph.lock site is linear and releases the lock --------------
def t_runner_notification_site():
    g = diamond_graph(10)
    recs = {"f": {"status": "failed", "error_class": "stale_graph",
                  "efp": efp_of(g, "f"), "fp_rule_version": c.FP_RULE_VERSION}}
    d = write_run("diamond-failed", g, recs)
    # speed reference: a failed heavy node on a linear chain of the same size
    cg = chain_graph(len(g["nodes"]))
    leaf = cg["nodes"][-1]["id"]
    cd = write_run("chain-failed", cg, {leaf: {
        "status": "failed", "error_class": "stale_graph",
        "efp": efp_of(cg, leaf), "fp_rule_version": c.FP_RULE_VERSION}})
    wf._notify_node_failure(cd, leaf)   # warm-up (imports/caches)
    t0 = pt()
    wf._notify_node_failure(cd, leaf)
    t_ref = max(pt() - t0, 1e-6)
    with counter() as st:
        t0 = pt()
        wf._notify_node_failure(d, "f")
        el = pt() - t0
    check("B1 _notify_node_failure node_rec def_hash calls at most linear",
          0 < st["calls"] <= 2 * len(g["nodes"]) + 16,
          f"calls={st['calls']} nodes={len(g['nodes'])}")
    check("B2 _notify_node_failure CPU time within a small multiple of the linear chain read",
          el <= 8 * t_ref, f"diamond={el:.3f}s chain_ref={t_ref:.3f}s")
    with (d / "graph.lock").open("a+b") as lk:
        try:
            fcntl.flock(lk, fcntl.LOCK_EX | fcntl.LOCK_NB)
            released = True
            fcntl.flock(lk, fcntl.LOCK_UN)
        except OSError:
            released = False
    check("B3 graph.lock is free after the observation", released)


# ---- C. one slow census scan never takes every worker slot ------------------
def t_dashboard_slots():
    spec = importlib.util.spec_from_file_location(
        "dash_fp_memo_043wk", str(BUILD / "dashboard" / "plugin_api.py"))
    dash = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(dash)
    if dash.router is None:
        print("SKIP dashboard slots — fastapi unavailable in this interpreter")
        return
    dash._workflow_common().set_owner_setting_reader(lambda key: None)

    # seed one small run so the census has truth after the scan
    g = {"name": "one", "nodes": [{"id": "a", "type": "agent", "goal": "x"}]}
    write_run("one-run", g, {})
    real_scan = dash._scan_runs
    started, release = threading.Event(), threading.Event()
    scans = {"n": 0}

    def blocked_scan():
        scans["n"] += 1
        started.set()
        release.wait(10)
        return real_scan()

    dash._scan_runs = blocked_scan
    dash._runs_cache_invalidate()
    try:
        # 16 worker slots: the scanner blocks inside the scan; 15 pollers hit
        # the snapshot. Only the scanner + RUNS_CACHE_MAX_WAITERS may block;
        # the probe must still get a worker.
        pool = ThreadPoolExecutor(max_workers=16)

        def probe():
            return time.monotonic()

        def poll(i):
            rec = dash._runs_snapshot()
            return {"warming": bool(rec.get("warming")), "total": rec.get("total")}

        fut_scan = pool.submit(dash._runs_snapshot)
        started.wait(5)
        pollers = [pool.submit(poll, i) for i in range(15)]
        probe_done = threading.Event()
        box = {}

        def run_probe():
            box["t"] = probe()
            probe_done.set()
        pool.submit(run_probe)
        check("C1 a probe worker answers while the slow scan is blocked",
              probe_done.wait(5), "probe queued behind blocked pollers")
        check("C2 the scan is still blocked when the probe answered",
              started.is_set() and not release.is_set())
        release.set()
        real_total = fut_scan.result(timeout=10)["total"]
        results = [f.result(timeout=10) for f in pollers]
        warnings = sum(1 for r in results if r["warming"])
        totals = [r["total"] for r in results if not r["warming"]]
        check("C3 exactly one census scan ran", scans["n"] == 1, f"scans={scans['n']}")
        cap = getattr(dash, "RUNS_CACHE_MAX_WAITERS", 0)
        check("C4 cold overflow readers answered a warming record, not a lie of zero rows",
              warnings >= 15 - cap and warnings > 0,
              f"warnings={warnings} cap={cap}")
        check("C5 waiters that got a worker answered the real census",
              totals and all(t == real_total for t in totals),
              f"totals={totals[:5]} real={real_total}")
        pool.shutdown(wait=True)

        # warm cache, TTL expired: a slow rescan serves the previous snapshot at
        # once to every reader (stale-while-revalidate), no worker is parked.
        old = dash._RUNS_CACHE["data"]
        dash._RUNS_CACHE["ts"] = dash._monotonic() - dash.RUNS_CACHE_TTL - 1.0
        started.clear()
        release.clear()
        pool2 = ThreadPoolExecutor(max_workers=16)
        fut2 = pool2.submit(dash._runs_snapshot)
        started.wait(5)
        t0 = time.perf_counter()
        got = [pool2.submit(dash._runs_snapshot) for _ in range(15)]
        try:
            vals = [f.result(timeout=2) for f in got]
            warm_ok = all(v is old or v.get("total") == 1 for v in vals) and \
                (time.perf_counter() - t0) < 2.0
            warm_detail = f"elapsed={time.perf_counter() - t0:.3f}s"
        except Exception as e:                # base: readers queue behind the scan
            warm_ok, warm_detail = False, repr(e)
        finally:
            release.set()
            fut2.result(timeout=10)
        check("C6 warm readers are served the previous snapshot while rescanning",
              warm_ok, warm_detail)
        pool2.shutdown(wait=True)
    finally:
        release.set()
        dash._scan_runs = real_scan
        dash._runs_cache_invalidate()


t_read_model()
t_runner_notification_site()
t_dashboard_slots()

print("FAILS", len(FAILS), *(FAILS or ()))
sys.exit(1 if FAILS else 0)
