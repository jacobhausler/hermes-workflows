#!/usr/bin/env python3
"""est-40zxg.17: the fan-out budget-cue fold bound (one shared metrics poll
per tick) — and the #61b B1 freshness law the fold bound may never cross.

Field shape (live v2.3.1, fan width 20): runner at 232% CPU, ~9k read
syscalls/s, ~9 MB/s, ~11 concurrent state.db handles; the same window's
session.create pressure killed 28/43 item turnovers. The width-scaling half
is the state.db fold: every capped item thread re-ran the WHOLE child-metrics
join every BUDGET_CUE_POLL_S (offline, aligned all-cooking window, width 20
vs 1: state.db opens 17.0 vs 0.7/s). Cause: no shared reader, no backoff.

The fix (wf.py): _shared_poll bounds the fold runner-wide — one thread per
period fetches (ONE LOCK PER KEY, held across that key's fetch, so a stalled
fold is backpressure on its own key's readers only — review #777 P1), the
rest ride the same value; staleness is capped at the cadence the poller
already kept, and the cue is advisory once-per-run. The /proc tree-watch leg
rode this same cache in the first candidate and was REMOVED in review #777
round 2: a spawn's descendants can attach at ANY later tick, and a watch
that consumes a snapshot predating the attach loses that ancestry forever
once the intermediary dies — false-clean `done` with a live detached
descendant. Fresh reads per watch tick are the correctness floor (#61b B1);
coalescing them needs a design that preserves while-attached attribution and
stays open on the bead. The width-proportional FOLD reads (state.db opens,
fold bytes, concurrent handles) are what this PR closes.

This test pins, deterministically:
  A  _shared_poll semantics: one fetch per ttl (sequential + concurrent burst,
     object-identical rides, refetch after expiry, per-key isolation), and the
     REAL seam _budget_cue_inject: two capped spawns in the same window share
     ONE child_metrics read yet EACH earns its own cue (read-model truth
     identical — the fold serves every skey exactly as before).
  B  End-to-end at width 8 through the real runner: inside an aligned
     all-cooking window the runner opens state.db <= 2x per second
     (pre-fix: ~8/s, width-proportional; h2: 24,451 -> 10,039 read
     syscalls/s once the fold stops multiplying), the fan still settles done,
     and /proc table probes are REPORTED, not bounded — the ride-less watch
     walks once per spawn per tick on purpose; leg D pins that floor.
  C  SQLite-contention regression (review #777): a REAL exclusive
     rollback-journal writer holds the fixture state.db while TWO cue readers
     hit the same key — the key's lock serializes them onto ONE bounded grind
     (3 connects, not 6), and the blocked fold ends honest-absence, never a
     hang.
  D  Late-attachment regressions (review #777 round 2) at BOTH real watch
     seams — _adopt_child and run_child: a descendant chain that attaches
     AFTER the first watch tick must still be attributed while attached; when
     the intermediary dies and the survivor reparents out of reach, the
     verdict is partial / left_live_descendants with the linked descendant
     reaped, never a clean done. (First-wave shared-snapshot candidates
     returned done + live descendant here.)
  E  Blocked sibling monitor (review #777 round 3 must_fix): a SIBLING's
     monitor holds the same-key fold (delayed by design) while the monitored
     spawn's real run_child watch loop keeps its cadence; the chain attaches
     and detaches inside the held-fold window. The fold is advisory, the
     monitor is not: the verdict must be partial / left_live_descendants,
     never a done beside the live reparented survivor, and the fold runs
     exactly once. (The blocking-ride head parks the monitor on the key lock
     for the whole window and answers done — the reviewer's exact repro.)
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
    print(("PASS " if cond else "FAIL " ) + label + (f"  [{detail}]" if detail and not cond else ""))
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
    check("B2 read syscalls stay flat vs width: <= 15000/s (pre-fix width 8: 24451/s, "
          "width 20: 41650/s — the fold leg; the walk leg h2-measured ~10k/s width-flat)",
          syscr_s <= 15000, f"{syscr_s:.0f}/s")
    # /proc table probes: REPORTED, not bounded. The ride-less watch walks once
    # per spawn per tick BY LAW (#61b B1, leg D) — a rate bound here would pin
    # the removed mechanism, not a correctness property.
    print(f"  info: proc probes/s={walks_s:.1f} — fresh watch floor is width "
          f"{n_items}/PROCREE_POLL_S = {n_items / wf.PROCREE_POLL_S:.0f}/s (GIL saturates below)")
    # the bound must never change behavior: the fan still settles done
    rec = json.loads((r / "nodes" / "lanes.json").read_text()) \
        if (r / "nodes" / "lanes.json").exists() else {}
    check("B4 fan-out still settles done (the bound is cadence, not verdict)",
          rec.get("status") == "done", str(rec.get("status")))

    # ---------- C: SQLite-contention regression (review #777) ----------
    # A REAL exclusive rollback-journal writer holds the fixture state.db while
    # TWO cue readers hit the SAME key: ONE bounded grind (3 connects across
    # BOTH readers, not 6 — the peer never waits on the key lock; it rides
    # honest-absence WITHOUT touching SQLite, review #777 round 3), and the
    # blocked fold ENDS (3 attempts x 0.5 s busy timeout + 2 x 0.15 sleep is
    # child_metrics' own bound), never a hang. With the procsnap key gone,
    # cross-source isolation has no product subject; per-key independence is
    # pinned generically at A4.
    wf._SHARED_POLL.clear()                    # no cross-leg cache rides
    c_home = tmp / "c-home"
    (c_home / "run").mkdir(parents=True)
    writer = sqlite3.connect(c_home / "state.db")
    writer.execute("create table sessions (id text, title text)")
    writer.commit()
    writer.execute("begin exclusive")
    writer.execute("insert into sessions values ('w','wf:c:hold')")
    reached = threading.Event()
    connects = []
    real_connect = sqlite3.connect
    def _spy_connect(*a, **k):
        connects.append(time.monotonic())
        reached.set()
        return real_connect(*a, **k)
    outs = []
    def _cue(node_id):
        outs.append(wf._budget_cue_inject(c_home / "run", {"id": node_id}, 0,
                                          "wf:run:child", c_home, 10, 3,
                                          spawn_no=1))
    with patch.object(sqlite3, "connect", _spy_connect):
        t1 = threading.Thread(target=_cue, args=("cnode-a",), daemon=True)
        t2 = threading.Thread(target=_cue, args=("cnode-b",), daemon=True)
        t_start = time.monotonic()
        t1.start()
        assert reached.wait(3), "the cue never reached SQLite"
        t2.start()                             # arrives MID-grind, on the same key
        t1.join(8)
        t2.join(8)
    cue_s = time.monotonic() - t_start
    writer.rollback()
    writer.close()
    check("C1 ONE bounded grind serves both readers (3 connects, not 6; the "
          "peer rides honest-absence without touching SQLite; review head "
          "shape: each poller its own storm)",
          len(connects) == 3, f"connects={len(connects)}")
    check("C2 the blocked fold still ends honest-absence after its bounded retries "
          "(both readers return False, never a hang)",
          outs == [False, False] and cue_s >= 0.3,
          f"out={outs} cue_s={cue_s:.2f}")

    # ---------- D: late-attachment regressions at both watch seams ----------
    # (review #777 round 2) Deterministic process table + clock; every OS
    # substitute is stubbed so nothing can signal or reap a real process.
    # Timeline (both seams): t=0 the watch sees only the leader; the chain
    # (helper->survivor) ATTACHES AT t=0.29, i.e. after the first watch; the
    # watch due at t>=0.30 must read the table FRESH and attribute it; at
    # t=0.40 leader+helper die and the survivor reparents out of the ppid
    # view. The adoption/spawn must return partial / left_live_descendants
    # with the linked survivor reaped — a shared-snapshot candidate consumed
    # an older table here and answered done while the survivor stayed live.
    leader, helper, survivor = 50001, 50002, 50003
    answer = '```json\n{"result":"ok"}\n```\n'
    dnode = {"id": "fan", "type": "agent", "goal": "ok", "timeout": 60}
    dschema = {"type": "object", "properties": {"result": {"type": "string"}},
               "required": ["result"]}

    def _late_attach_case(seam):
        case_dir = tmp / f"d-{seam}"
        (case_dir / "nodes").mkdir(parents=True)
        table = {leader: (1, leader)}
        tick = [0.0]
        epoch = time.time()
        reaped = []
        def snapshot():
            return dict(table)
        def seed_sibling():
            # Another lane's watch samples the table right before OUR late
            # attach: on a shared-snapshot candidate this stamps the cache
            # with the chain still missing, and our watch would ride that
            # stale value; on the fresh-read tree it is just one more walk.
            getattr(wf, "_proc_snapshot_shared", snapshot)()
        def advance(seconds):
            assert seconds == 0.1, seconds
            tick[0] = round(tick[0] + seconds, 2)
            assert tick[0] <= 0.5, f"poll did not terminate at tick {tick[0]}"
            if tick[0] == 0.3:
                seed_sibling()
                table.update({helper: (leader, leader),
                              survivor: (helper, survivor)})   # LATE attach
            if tick[0] == 0.4:
                for pid in (leader, helper):
                    table.pop(pid, None)                       # intermediary dies
                table[survivor] = (1, survivor)                # reparents away
            if tick[0] == 0.5:
                raise AssertionError(
                    f"no verdict after the detach: status path stuck? reaped={reaped}")
        def quiesce(known, pid, *args):
            assert pid == leader and survivor in known, \
                f"quiesce lost the linked descendant: known={sorted(known)} pid={pid}"
            reaped.append(survivor)
            table.pop(survivor)
            return "dead", []
        class FakeChild:
            pid = leader
            def poll(self):
                return None if leader in table else 0
            def kill(self, *a):
                raise AssertionError("no real process signals allowed")
        def popen(argv, *, stdout, **kw):
            assert "chat" in argv and kw["start_new_session"] is True, argv
            stdout.write(answer)
            stdout.flush()
            return FakeChild()
        meta = {"_run": case_dir, "_spawn_n": {}, "_procs": {},
                "_procs_lock": threading.Lock(), "_stop": threading.Event(),
                "hermes_bin": str(BUILD / "fake"), "node_timeout": 60}
        clock = SimpleNamespace(**vars(time))
        clock.time = lambda: epoch + tick[0]
        clock.monotonic = lambda: 10.0 + tick[0]
        clock.sleep = advance
        fake_subprocess = SimpleNamespace(**vars(subprocess))
        fake_subprocess.Popen = popen
        # The same isolates the reviewer's probe runs with: no seat
        # semaphore, no admission door — both are runner admission truth,
        # not the watch path this leg pins. (Resolved fresh at call time.)
        os.environ["WORKFLOW_MAX_SEATS"] = "0"
        os.environ["WORKFLOW_DOOR"] = "off"
        def run_case():
            if seam == "spawn":
                return wf.run_child(meta, dnode, {"fan": dnode}, "ok", "", dschema,
                                    skey="wf:run:fan:0", index=0)
            log = case_dir / "adopted.log"
            log.write_text(answer)
            return wf._adopt_child(meta, dnode, 0,
                                   {"pid": leader,
                                    "started": datetime.fromtimestamp(epoch, timezone.utc).isoformat(),
                                    "log_path": str(log), "attempt": 0},
                                   dschema)
        with patch.multiple(wf, time=clock, subprocess=fake_subprocess,
                            _proc_snapshot=snapshot,
                            _proc_alive=lambda pid: pid in table,
                            _tree_quiesce=quiesce):
            with patch.object(wf.os, "kill", lambda *a, **k: (_ for _ in ()).throw(
                    AssertionError("no real process signals allowed"))), \
                 patch.object(wf.os, "killpg", lambda *a, **k: (_ for _ in ()).throw(
                    AssertionError("no real process signals allowed"))):
                reply = run_case()
        return reply, reaped, table

    for seam in ("spawn", "adopt"):
        reply, reaped, table = _late_attach_case(seam)
        check(f"D-{seam}: a chain attaching AFTER the first watch tick is still "
              "attributed while attached — partial/left_live_descendants, "
              "survivor reaped, never a clean done",
              (reply["status"], reply.get("error_class"), reaped,
               survivor in table) ==
              ("partial", "left_live_descendants", [survivor], False),
              json.dumps({k: reply.get(k) for k in ("status", "error_class")})
              + f" reaped={reaped} survivor_live={survivor in table}")

    # ---------- E: blocked sibling monitor (review #777 round 3 must_fix) ----------
    # The fold is advisory; the monitor is not. A SIBLING monitor holds the
    # same-key fold — delayed by construction: the helper->survivor chain
    # ATTACHES only after the spawn under test has completed its first fresh
    # watch (the reviewer's late attach rides the park window), and the
    # intermediary dies once the chain has gone a whole held-fold window
    # without a watch seeing it. On the blocking-ride head the monitored
    # monitor parks on the key lock at its first cue poll (cue_next starts at
    # 0.0), sleeps through the entire attach->detach->reparent sequence, and
    # answers done beside the live survivor — the reviewer's exact repro. A
    # bounded-wait fold must instead keep the watch cadence: the verdict is
    # partial / left_live_descendants with the survivor reaped, and the fold
    # still runs exactly once (the read reduction is not paid for in waits).
    wf._SHARED_POLL.clear()                    # no cross-leg cache rides
    e_dir = tmp / "e-run"
    (e_dir / "nodes").mkdir(parents=True)
    e_leader, e_helper, e_survivor = 60001, 60002, 60003
    e_table = {e_leader: (1, e_leader)}
    e_lock = threading.Lock()
    e_reaped = []
    e_tick = [0.0]
    e_epoch = time.time()
    fold_calls = []
    fold_entered = threading.Event()           # sibling HOLDS the key lock now
    poll_reached = threading.Event()           # the monitored watch has ticked
    attached = threading.Event()               # the fold attached the chain
    chain_seen = threading.Event()             # some fresh watch saw the chain
    detached = threading.Event()               # the fold closed the window

    def _held_fold(run_id, home=None):
        fold_calls.append(1)
        fold_entered.set()
        assert poll_reached.wait(5), "the monitored watch never ticked"
        with e_lock:
            e_table.update({e_helper: (e_leader, e_leader),
                            e_survivor: (e_helper, e_survivor)})   # LATE attach
        attached.set()
        chain_seen.wait(1.5)                   # head: the parked monitor never
                                               # watches — the timeout, not
                                               # the cadence, closes the window
        with e_lock:
            e_table.pop(e_leader, None)
            e_table.pop(e_helper, None)
            e_table[e_survivor] = (1, e_survivor)                  # reparented
        detached.set()
        return {}                              # no row for either skey yet

    def e_snapshot():
        with e_lock:
            snap = dict(e_table)
        if snap.get(e_leader) is not None:
            poll_reached.set()
        if snap.get(e_helper, (None,))[0] == e_leader:
            chain_seen.set()                   # seen WHILE attached — attribution
        return snap

    def e_advance(seconds):
        assert seconds == 0.1, seconds
        e_tick[0] = round(e_tick[0] + seconds, 2)
        assert e_tick[0] < 3.0, f"no verdict by tick {e_tick[0]}: watch parked?"
        if e_tick[0] == 0.1:
            # The fake clock would spin to the next watch in microseconds;
            # gate it on the sibling's attach so BOTH heads face the same
            # world: the chain is attached before the next fresh watch due.
            assert attached.wait(2), "the held fold never attached the chain"
        if e_tick[0] == 0.4:
            # And the fold's close (intermediary dies, survivor reparents)
            # lands before the next poll, on BOTH heads: the head that parked
            # arrives here only AFTER the release, the fixed head lets the
            # sibling thread run its detach.
            assert detached.wait(2), "the held fold never closed the window"

    def e_quiesce(known, pid, *args):
        assert pid == e_leader and e_survivor in known, \
            f"quiesce lost the linked descendant: known={sorted(known)} pid={pid}"
        e_reaped.append(e_survivor)
        with e_lock:
            e_table.pop(e_survivor, None)
        return "dead", []

    class EFakeChild:
        pid = e_leader
        def poll(self):
            return None if e_leader in e_table else 0
        def kill(self, *a):
            raise AssertionError("no real process signals allowed")

    def e_popen(argv, *, stdout, **kw):
        assert "chat" in argv and kw["start_new_session"] is True, argv
        stdout.write(answer)
        stdout.flush()
        return EFakeChild()

    enode = dict(dnode, id="fan-e", max_turns=10)
    emeta = {"_run": e_dir, "_spawn_n": {}, "_procs": {},
             "_procs_lock": threading.Lock(), "_stop": threading.Event(),
             "hermes_bin": str(BUILD / "fake"), "node_timeout": 60}
    eclock = SimpleNamespace(**vars(time))
    eclock.time = lambda: e_epoch + e_tick[0]
    # monotonic stays REAL here on purpose: the fold wait's bound is wall
    # time by design, and a frozen fake monotonic would measure the harness,
    # not the product (a parked-forever head still fails the watch cadence).
    e_real0 = time.monotonic()
    eclock.monotonic = lambda: 10.0 + (time.monotonic() - e_real0)
    eclock.sleep = e_advance
    e_sub = SimpleNamespace(**vars(subprocess))
    e_sub.Popen = e_popen
    os.environ["WORKFLOW_MAX_SEATS"] = "0"
    os.environ["WORKFLOW_DOOR"] = "off"
    real_cm = wf.child_metrics
    wf.child_metrics = _held_fold
    try:
        # The sibling earns the key lock FIRST (fold_entered = held-and-fetching),
        # so the monitored monitor's first cue poll is the peer this leg pins.
        sib = threading.Thread(
            target=wf._budget_cue_inject,
            args=(e_dir, {"id": "sib-e"}, 0, "wf:e-run:sib-e:0", None, 10, 5),
            kwargs={"spawn_no": 1}, daemon=True)
        sib.start()
        assert fold_entered.wait(5), "the sibling fold never started"
        with patch.multiple(wf, time=eclock, subprocess=e_sub,
                            _proc_snapshot=e_snapshot,
                            _proc_alive=lambda pid: pid in e_table,
                            _tree_quiesce=e_quiesce):
            with patch.object(wf.os, "kill", lambda *a, **k: (_ for _ in ()).throw(
                    AssertionError("no real process signals allowed"))), \
                 patch.object(wf.os, "killpg", lambda *a, **k: (_ for _ in ()).throw(
                    AssertionError("no real process signals allowed"))):
                ereply = wf.run_child(emeta, enode, {"fan-e": enode}, "ok", "",
                                      dschema, skey="wf:e-run:fan-e:0", index=0)
        sib.join(10)
    finally:
        wf.child_metrics = real_cm
    check("E: a sibling's held same-key fold never parks the monitored "
          "monitor — late attach/detach inside the fold window still yields "
          "partial/left_live_descendants, survivor reaped, fold ran once",
          (ereply["status"], ereply.get("error_class"), e_reaped,
           e_survivor in e_table, len(fold_calls)) ==
          ("partial", "left_live_descendants", [e_survivor], False, 1),
          json.dumps({k: ereply.get(k) for k in ("status", "error_class")})
          + f" reaped={e_reaped} survivor_live={e_survivor in e_table}"
          + f" fold_calls={len(fold_calls)}")
finally:
    shutil.rmtree(tmp, ignore_errors=True)

print("FAILS", fails)
sys.exit(1 if fails else 0)
