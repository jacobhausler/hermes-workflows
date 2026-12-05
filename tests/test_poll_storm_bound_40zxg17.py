#!/usr/bin/env python3
"""est-40zxg.17: the per-item poll-storm bound (one shared poll per tick).

Field shape (live v2.3.1, fan width 20): runner at 232% CPU, ~9k read
syscalls/s, ~9 MB/s, ~11 concurrent state.db handles; the same window's
session.create pressure killed 28/43 item turnovers. Offline proof at width
20 vs 1 (fixture HOME, tests/fake children, aligned all-cooking window):
state.db opens 17.0 vs 0.7/s, /proc io syscr 41,650 vs 2,419/s, CPU 219% vs
7% of one core. Cause: every fan-out item thread runs its OWN liveness poll
— the budget-cue state.db join every BUDGET_CUE_POLL_S and the #61 tree-watch
/proc walk every PROCREE_POLL_S — and both re-read GLOBAL truth, so N live
children multiply the identical read with no shared reader and no backoff.

The fix (wf.py): _shared_poll bounds each cadence read runner-wide — one
thread per period fetches (ONE LOCK PER KEY, held across that key's fetch, so
a stalled fold never delays an unrelated source — review #777 P1), the rest
ride the same value; staleness is capped at the cadence the poller already
kept. The budget cue rides it keyed (run, home); the tree-watch leg rides it
via _tree_watch_tick: the FIRST observation of a spawn is always a FRESH walk
(a shared snapshot can predate its descendants — review #777 P1), later ticks
ride _proc_snapshot_shared(). Verdict/kill paths keep the FRESH-read
_proc_children_of / _proc_snapshot forms: the bound is cadence, never proof.

This test pins, deterministically:
  A  _shared_poll semantics: one fetch per ttl (sequential + concurrent burst,
     object-identical rides, refetch after expiry, per-key isolation), and the
     REAL seam _budget_cue_inject: two capped spawns in the same window share
     ONE child_metrics read yet EACH earns its own cue (read-model truth
     identical — the fold serves every skey exactly as before).
  B  End-to-end at width 8 through the real runner: inside an aligned
     all-cooking window the runner opens state.db <= 2x per second
     (pre-fix: ~8/s, width-proportional), read syscalls stay <= 15,000/s
     (pre-fix on this host at width 20: 41,650; width-proportional), and
     /proc table probes stay <= 24/s (pre-fix at width 8: ~53/s; the
     post-fix floor is 4 shared walks/s x two probes each, plus ONE fresh
     first-observation walk per spawn at spawn time).
  C  SQLite-contention regression (review #777 P1): a REAL exclusive
     rollback-journal writer holding the fixture state.db must not delay the
     tree-watch /proc read — the fold's stall is backpressure on its own
     key's readers only. The blocked fold still ends honest-absence after
     its BOUNDED retries (3 connects).
  D  Stale-snapshot regression (review #777 P1): at the primitive, the first
     _tree_watch_tick of a spawn sees a descendant that attached AFTER an
     unrelated lane seeded the shared snapshot, and the ride leg still costs
     zero fresh walks; at the real _adopt_child seam, that exact shape —
     parent+intermediary die right after adoption, the descendant detaches
     unregistered — must return partial / left_live_descendants with the
     linked descendant reaped, never a clean done.
"""
import json, os, shutil, sqlite3, subprocess, sys, tempfile, threading, time
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

BUILD = Path(os.environ.get("WF_TEST_BUILD") or Path(__file__).parent)
ROOT = BUILD.parent
sys.path.insert(0, str(ROOT))

import wf  # noqa: E402  (the runner module — loads wfcommon itself)

fails = 0
def check(label, cond, detail=""):
    global fails
    print(("PASS " if cond else "FAIL ") + label + (f"  [{detail}]" if detail and not cond else ""))
    fails += 0 if cond else 1

tmp = Path(tempfile.mkdtemp(prefix="pst40zxg17-"))
try:
    # ---------- A: the shared-poll primitive + the real cue seam ----------
    calls = []
    def _counting_fetch():
        calls.append(time.monotonic())
        return {"v": len(calls)}

    r1 = wf._shared_poll(("pst", "k1"), 0.05, _counting_fetch)
    r2 = wf._shared_poll(("pst", "k1"), 0.05, _counting_fetch)
    check("A1 sequential rides share ONE fetch and return the SAME object",
          len(calls) == 1 and r1 is r2, f"calls={len(calls)}")

    def burst():
        wf._shared_poll(("pst", "k2"), 0.20, _counting_fetch)
    ths = [threading.Thread(target=burst) for _ in range(16)]
    [t.start() for t in ths]
    [burst() for _ in range(10)]        # in-process rides alongside the burst
    [t.join() for t in ths]
    check("A2 16-thread concurrent burst fetches ONCE", len(calls) == 2,
          f"calls={len(calls)}")

    time.sleep(0.12)                    # k1's ttl 0.05 is gone
    wf._shared_poll(("pst", "k1"), 0.05, _counting_fetch)
    check("A3 refetch after ttl expiry", len(calls) == 3, f"calls={len(calls)}")

    _home = []
    wf._shared_poll(("pst", "other"), 30.0, lambda: _home.append(1))
    check("A4 distinct key keeps its own budget", len(_home) == 1)

    # the REAL seam: two capped spawns (different node/index) inside ONE period
    run_dir = tmp / "run"
    run_dir.mkdir(parents=True)
    reads = {"n": 0}
    def _fake_cm(run_id, home=None):
        reads["n"] += 1
        return {"sk-a": {"api_calls": 8, "api_calls_known": True},
                "sk-b": {"api_calls": 9, "api_calls_known": True}}
    real_cm = wf.child_metrics
    wf.child_metrics = _fake_cm
    try:
        got_a = wf._budget_cue_inject(run_dir, {"id": "na"}, None, "sk-a", None,
                                      10, 5, spawn_no=1)
        got_b = wf._budget_cue_inject(run_dir, {"id": "nb"}, None, "sk-b", None,
                                      10, 5, spawn_no=1)
    finally:
        wf.child_metrics = real_cm
    check("A5 two capped spawns share ONE state.db read inside the window",
          reads["n"] == 1, f"reads={reads['n']}")
    check("A6 each spawn still earns its OWN cue (read-model truth identical)",
          got_a and got_b
          and (run_dir / "budget_cue" / "na").is_file()
          and (run_dir / "budget_cue" / "nb").is_file(),
          f"a={got_a} b={got_b}")
    _inbox = run_dir / "inbox.jsonl"
    cue_rows = [json.loads(x) for x in _inbox.read_text().splitlines()] \
        if _inbox.exists() else []
    check("A7 both cue lines carry their own node",
          {c.get("node") for c in cue_rows if c.get("budget_cue")} == {"na", "nb"},
          json.dumps(cue_rows)[:200])

    # ---------- B: end-to-end width-8 leg through the real runner ----------
    home = tmp / "home"
    home.mkdir()
    c = sqlite3.connect(home / "state.db")
    c.execute("create table sessions (id text primary key, title text, model text, billing_provider text,"
              " input_tokens int, output_tokens int, cache_read_tokens int, reasoning_tokens int,"
              " api_call_count int, tool_call_count int, estimated_cost_usd real, last_activity_at real,"
              " last_activity_description text, ended_at real, started_at real, expiry_finalized int)")
    c.execute("create table messages (id integer primary key, session_id text, role text, content text)")
    pad = "x" * 512
    nowt = time.time()
    c.executemany("insert into sessions values (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                  [(f"seed-{i}", f"chat:seed:{i}", "m", "bp", 1, 1, 1, 1, 1, 1, 0.0,
                    nowt - i, pad, nowt, nowt - i, 0) for i in range(12000)])
    c.commit(); c.close()

    # probe: count state.db connects + /proc table probes inside the runner only
    probe = tmp / "probe"
    probe.mkdir()
    (probe / "sitecustomize.py").write_text(
        "import sqlite3, os, time, json, atexit\n"
        "_F=os.environ.get('POLL_EVENT_FILE'); _B=[]\n"
        "def _fl():\n"
        "    try:\n"
        "        with open(_F,'a') as f:\n"
        "            [f.write(json.dumps(e)+chr(10)) for e in _B]\n"
        "        _B.clear()\n"
        "    except OSError: pass\n"
        "_c=sqlite3.connect\n"
        "def _conn(*a,**k):\n"
        "    t=str(a[0]) if a else str(k.get('database',''))\n"
        "    if 'state.db' in t:\n"
        "        _B.append({'t':time.time(),'pid':os.getpid(),'kind':'sqlite'})\n"
        "        if len(_B)>=200: _fl()\n"
        "    return _c(*a,**k)\n"
        "sqlite3.connect=_conn\n"
        "_l=os.listdir\n"
        "def _ld(p=None,*a,**k):\n"
        "    if str(p)=='/proc':\n"
        "        _B.append({'t':time.time(),'pid':os.getpid(),'kind':'procwalk'})\n"
        "        if len(_B)>=200: _fl()\n"
        "    return _l(p,*a,**k)\n"
        "os.listdir=_ld\n"
        "if _F: atexit.register(_fl)\n")

    runs = home / "workflows"
    run_id = "pst-bound-w8"
    r = runs / run_id
    (r / "nodes").mkdir(parents=True)
    (r / "gates").mkdir()
    n_items = 8
    items = [f"i{i:02d}" for i in range(n_items)]
    (r / "graph.json").write_text(json.dumps({"name": run_id, "nodes": [
        {"id": "lanes", "type": "agent", "goal": "pst lane", "max_turns": 40,
         "fanout": {"items": items,
                    "goal": "{item} PST BOUND QSLEEP 8 (return one fenced JSON object)"}}]}))
    (r / "run.json").write_text(json.dumps({
        "hermes_bin": str(BUILD / "fake"),
        "node_timeout": 120, "concurrency": 4, "item_concurrency": n_items}))
    ev = tmp / "events.jsonl"
    flog = tmp / "fake.log"
    flog.write_text("")
    env = dict(os.environ, HERMES_HOME=str(home), WF_RUNS_ROOT=str(runs),
               WORKFLOW_MAX_SEATS="0", PYTHONPATH=str(probe),
               POLL_EVENT_FILE=str(ev), FAKE_LOG=str(flog))
    p = subprocess.Popen([sys.executable, str(ROOT / "wf.py"), "run", run_id],
                         env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    t0 = time.time()
    while time.time() - t0 < 60:
        try:
            if sum(1 for _ in flog.open()) >= n_items:
                break
        except OSError:
            pass
        time.sleep(0.05)
    check("B0 all 8 children spawned", p.poll() is None)
    time.sleep(1.0)                          # settle; every lane still cooking (QSLEEP 8)

    def _io(pid):
        d = {}
        for line in Path(f"/proc/{pid}/io").read_text().splitlines():
            k, _, v = line.partition(":")
            d[k] = int(v)
        return d
    t_a, io_a = time.time(), _io(p.pid)
    time.sleep(4)
    io_b, t_b = _io(p.pid), time.time()
    dt = t_b - t_a
    p.wait(timeout=120)

    syscr_s = (io_b["syscr"] - io_a["syscr"]) / dt
    win = [json.loads(x) for x in ev.read_text().splitlines() if x.strip()] \
        if ev.exists() else []
    win = [e for e in win if t_a <= e["t"] <= t_b and e["pid"] == p.pid]
    opens_s = sum(1 for e in win if e["kind"] == "sqlite") / dt
    walks_s = sum(1 for e in win if e["kind"] == "procwalk") / dt
    print(f"  measured: syscr/s={syscr_s:.0f} state.db_opens/s={opens_s:.1f} "
          f"proc_table_probes/s={walks_s:.1f} (window {dt:.1f}s, width {n_items})")
    check("B1 state.db opens stay <= 2/s at width 8 (pre-fix: ~8/s, width-proportional)",
          opens_s <= 2.0, f"{opens_s:.1f}/s")
    check("B2 read syscalls stay flat vs width: <= 15000/s (pre-fix width 20: 41650/s)",
          syscr_s <= 15000, f"{syscr_s:.0f}/s")
    check("B3 /proc table probes stay <= 24/s (two per shared walk at ~4 walks/s; pre-fix width 8: ~53/s)",
          walks_s <= 24.0, f"{walks_s:.1f}/s")
    # the bound must never change behavior: the fan still settles done
    rec = json.loads((r / "nodes" / "lanes.json").read_text()) \
        if (r / "nodes" / "lanes.json").exists() else {}
    check("B4 fan-out still settles done (the bound is cadence, not verdict)",
          rec.get("status") == "done", str(rec.get("status")))

    # ---------- C: SQLite-contention regression (review #777 P1) ----------
    # A REAL exclusive rollback-journal writer holds the fixture state.db.
    # The budget cue grinds its bounded retries on ITS key's lock; the tree-
    # watch /proc read rides a different key and must not pay for it — with
    # the review's one-global-lock shape this read took ~2 s (0.011 s before
    # the PR; the fold's bound is 3 attempts x 0.5 s busy timeout + 2 x 0.15
    # sleep, so >= 0.3 s of grinding is guaranteed even if the host's SQLite
    # returns BUSY faster than its timeout).
    wf._SHARED_POLL.clear()                    # no cross-leg cache rides
    c_home = tmp / "c-home"
    (c_home / "run").mkdir(parents=True)
    writer = sqlite3.connect(c_home / "state.db")
    writer.execute("create table sessions (id text, title text)")
    writer.commit()
    writer.execute("begin exclusive")
    writer.execute("insert into sessions values ('w','wf:c:hold')")
    reached = threading.Event()
    cue_done = threading.Event()
    cue_out = []
    connects = []
    real_connect = sqlite3.connect
    def _spy_connect(*a, **k):
        connects.append(time.monotonic())
        reached.set()
        return real_connect(*a, **k)
    def _cue():
        try:
            cue_out.append(wf._budget_cue_inject(c_home / "run", {"id": "cnode"}, 0,
                                                 "wf:run:child", c_home, 10, 3,
                                                 spawn_no=1))
        finally:
            cue_done.set()
    with patch.object(sqlite3, "connect", _spy_connect):
        t_cue = threading.Thread(target=_cue, daemon=True)
        t_start = time.monotonic()
        t_cue.start()
        assert reached.wait(3), "the cue never reached SQLite"
        t0 = time.monotonic()
        snap = wf._proc_snapshot_shared()
        proc_read_s = time.monotonic() - t0
        grinding = not cue_done.is_set()
        writer.rollback()
        writer.close()
        t_cue.join(8)
    cue_s = time.monotonic() - t_start
    check("C1 a locked metrics fold does not stall the /proc tree read"
          f" (took {proc_read_s * 1000:.0f} ms; review head: 1968 ms)",
          proc_read_s < 0.4 and grinding and isinstance(snap, dict) and len(snap) > 0,
          f"proc_read_s={proc_read_s:.3f} grinding={grinding}")
    check("C2 the blocked fold still ends honest-absence after its bounded retries",
          cue_out == [False] and len(connects) == 3 and cue_s >= 0.3,
          f"out={cue_out} connects={len(connects)} cue_s={cue_s:.2f}")

    # ---------- D: stale-snapshot fresh-first regression (review #777 P1) ----------
    # D1 at the primitive: an unrelated lane samples the shared /proc table
    # BEFORE this spawn gains a descendant (frozen monotonic keeps the entry
    # alive); the spawn's FIRST watch tick must still see the descendant, and
    # only the SECOND tick may ride the stale value for free.
    wf._SHARED_POLL.clear()
    class _FakeProc:
        pid = 70001
    table = {1: (0, 1), 70001: (1, 70001)}
    walks = []
    def _snap():
        walks.append(1)
        return dict(table)
    clock = SimpleNamespace(**vars(time))
    clock.monotonic = lambda: 10.0
    with patch.object(wf, "_proc_snapshot", _snap), patch.object(wf, "time", clock):
        wf._proc_snapshot_shared()                        # the other lane's sample
        table[70002] = (70001, 70002)                     # descendant attaches
        seen_first = set()
        nxt = wf._tree_watch_tick(_FakeProc(), seen_first, True)
        check("D1 the first watch tick is a fresh observation "
              "(a stale shared snapshot cannot suppress #61b B1)",
              seen_first == {70002} and nxt is False, str(sorted(seen_first)))
        seen_ride = set()
        walks_before = len(walks)
        wf._tree_watch_tick(_FakeProc(), seen_ride, nxt)
        check("D2 later ticks ride the shared walk (the storm bound survives fresh-first)",
              seen_ride == set() and len(walks) == walks_before,
              f"extra_walks={len(walks) - walks_before}")

        # D3 at the real adopt seam (the reviewer's stale-adoption shape):
        # pre-attach shared sample cached; adopted child leader+helper+survivor
        # attach; on the next poll leader and helper die and the survivor
        # reparents, detached and unregistered — ONLY the while-attached
        # observation carries its ancestry. The adoption must clean it up and
        # answer partial/left_live_descendants, never a clean done.
        leader, helper, survivor = 50001, 50002, 50003
        run3 = tmp / "d-adopt"
        (run3 / "nodes").mkdir(parents=True)
        lp3 = run3 / "adopted.log"
        lp3.write_text('```json\n{"result":"ok"}\n```\n')
        table3 = {42000: (1, 42000), leader: (1, leader)}
        def _snap3():
            return dict(table3)
        def _poll3(seconds):
            assert seconds == 0.1
            table3.clear()
            table3.update({42000: (1, 42000), survivor: (1, survivor)})
        reaped = []
        def _quiesce3(known, pid, *args):
            assert pid == leader and survivor in known, \
                f"quiesce lost the linked descendant: known={sorted(known)} pid={pid}"
            reaped.append(survivor)
            table3.pop(survivor)
            return 'dead', []
        meta3 = {'_run': run3, '_procs': {}, '_stop': threading.Event(),
                 '_procs_lock': threading.Lock()}
        clock3 = SimpleNamespace(**vars(time))
        clock3.monotonic = lambda: 10.0
        clock3.sleep = _poll3
        wf._SHARED_POLL.clear()
        with patch.object(wf, "_proc_snapshot", _snap3), \
             patch.object(wf, "_proc_alive", lambda pid: pid in table3), \
             patch.object(wf, "_tree_quiesce", _quiesce3), \
             patch.object(wf, "time", clock3):
            wf._proc_snapshot_shared()                    # unrelated lane, pre-attach
            table3[helper] = (leader, leader)
            table3[survivor] = (helper, survivor)
            reply = wf._adopt_child(meta3, {'id': 'fan', 'timeout': 60}, 0,
                                    {'pid': leader, 'started': datetime.now(timezone.utc).isoformat(),
                                     'log_path': str(lp3), 'attempt': 0},
                                    {'type': 'object',
                                     'properties': {'result': {'type': 'string'}},
                                     'required': ['result']})
        check("D3 adopted spawn keeps while-attached attribution (fresh first observation)",
              (reply['status'], reply.get('error_class'), reaped, survivor in table3) ==
              ('partial', 'left_live_descendants', [survivor], False),
              json.dumps({k: reply.get(k) for k in ('status', 'error_class')})
              + f" reaped={reaped} survivor_live={survivor in table3}")
finally:
    shutil.rmtree(tmp, ignore_errors=True)

print("FAILS", fails)
sys.exit(1 if fails else 0)
