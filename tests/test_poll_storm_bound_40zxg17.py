#!/usr/bin/env python3
"""est-40zxg.17: the fan-out budget-cue fold bound (one shared metrics poll
per tick) — and the #61b B1 freshness law the fold bound may never cross.

Field shape (live v2.3.1, fan width 20): runner at 232% CPU, ~9k read
syscalls/s, ~9 MB/s, ~11 concurrent state.db handles; the same window's
session.create pressure killed 28/43 item turnovers. The width-scaling half
is the state.db fold: every capped item thread re-ran the WHOLE child-metrics
join every BUDGET_CUE_POLL_S (offline, aligned all-cooking window, width 20
vs 1: state.db opens 17.0 vs 0.7/s). Cause: no shared reader, no backoff.

The fix (wf.py, round 4): the fold reads OFF the monitor path entirely — a
demand-gated daemon poller per runner folds the child-metrics join once per
BUDGET_CUE_POLL_S per (run, home) key, and the monitor thread's cue poll is a
pure in-memory ride (last published value, or honest absence; never a fetch,
never a wait, never SQLite). Review #777 round 3 bounded the peer WAIT to one
watch tick and the reviewer still held at round 4: ANY synchronous fold —
however bounded — delays the next fresh tree watch inside a descendant-attach
window and can answer false-clean `done` beside a live reparented survivor
(3/3 at the bounded-wait head; main and the reviewer's no-wait ablation
returned the correct partial verdict). Refining the wait was refused — the
fold itself moved out. Demand decays: a completed cue stops stamping and
the next fold cycle evicts the key (fetcher and published snapshot) — the
poller stops reading and retaining it, bounded and
self-cleaning at every scale. The /proc tree-watch leg rode this same cache
in the first candidate and was REMOVED in review #777 round 2: a spawn's
descendants can attach at ANY later tick, and a watch that consumes a
snapshot predating the attach loses that ancestry forever once the
intermediary dies — false-clean `done` with a live detached descendant. Fresh
reads per watch tick are the correctness floor (#61b B1); coalescing them
needs a design that preserves while-attached attribution and stays open on
the bead. The width-proportional FOLD reads (state.db opens, fold bytes,
concurrent handles) are what this PR closes.

This test pins, deterministically:
  A  the cue-fold primitive off the monitor path: first poll is DEMAND ONLY
     (no fetch, honest absence); one fold cycle per due key with every reader
     riding the object-identical value; a 26-reader burst registers demand
     and fetches nothing on the reader path; a still-demanded key re-folds one
     step per cycle; an un-stamped key past the demand window is NOT folded
     and is EVICTED (self-cleaning); per-key isolation. And the REAL seam
     _budget_cue_inject: the first polls of two capped spawns open ZERO state.db
     connections and share ONE child_metrics fold once the cycle ran, yet EACH
     earns its own cue (read-model truth identical — the fold serves every
     skey exactly as before).
  B  End-to-end at width 8 through the real runner — this leg drives the REAL
     daemon poller (no fake clock): the fake log shows all EIGHT fan launches
     before anything else (est-sy342.24: the leg may not pass on a runner that
     never spawned its fan); inside an aligned all-cooking window the
     runner opens state.db <= 2x per second (pre-fix: ~8/s,
     width-proportional; h2: 24,451 -> 10,039 read syscalls/s once the fold
     stops multiplying), printed with its measured value and margin; the fan
     still settles done, and /proc table probes are REPORTED, not bounded —
     the ride-less watch walks once per spawn per tick on purpose; leg D pins
     that floor. (est-sy342.95: the hosted 3.0-4.0/s reds that flaked this
     leg — five on unrelated heads, two on main, green on rerun — were the
     probe's own buffered flush DUPLICATING ROWS when a slow host widened
     its write-then-clear window, not extra connects; the flush is now
     atomic, so the rate bet rides the real count again.
     PROBE_FLUSH_DELAY / PROBE_ATOMIC=0 re-run both shapes on demand.)
  C  SQLite-contention regression at the REAL seam (review #777 round 4): a
     REAL exclusive rollback-journal writer holds the fixture state.db while
     monitor-path cue polls open ZERO connections (the must_fix: the poll
     neither waits on the fold nor runs it), ONE fold cycle grinds exactly
     child_metrics' own bounded retries (3 connects, never multiplied by
     readers) and ENDS honest-absence — never a hang — and when the lock
     releases the next cycle publishes the fold so each capped spawn earns
     its cue.
  D  Late-attachment regressions at BOTH real watch seams — _adopt_child and
     run_child: a descendant chain that attaches AFTER the first watch tick
     must still be attributed while attached; when the intermediary dies and
     the survivor reparents out of reach, the verdict is partial /
     left_live_descendants with the linked descendant reaped, never a clean
     done. (First-wave shared-snapshot candidates returned done + live
     descendant here.)
  E  Held sibling fold (review #777 round 4 must_fix): the same-key fold is
     held by a SIBLING on a non-monitor thread across the monitored spawn's
     whole run_child watch loop — the chain attaches and detaches inside the
     hold. The monitor path touches no SQLite, so it keeps its fresh-watch
     cadence: the verdict is partial / left_live_descendants with the
     survivor reaped, every fold call ran on the sibling thread exactly
     once, and an aged demand never re-folds. (The bounded-wait head parks
     the monitor inside the cue poll past the attach window and answers
     done — the reviewer's cadence repro: 3/3 false-clean at c1270037 and
     its merge tree, 3/3 correct at main and under the no-wait ablation.)
  F  The /proc READ VOLUME bound (the open walk half of this bead): one
     width-W batch = one watch tick across all W live spawns; a counting
     fake /proc makes the host's live-pid count P a knob and every read is
     tallied by kind. The per-spawn whole-table snapshot (RED here: two
     root listdirs plus one stat row per host pid, EVERY tick, EVERY spawn
     — ~32k reads at width 8 / P=4000) must be bounded by the spawns' own
     subtrees, not by the host table: width×12+60 at P=4000, the same
     bound at width 20, and a P=8000 batch within 4×+100 of a P=200 one.
     Reads/s = batch × 4 at PROCREE_POLL_S = 0.25.
  G  Verdict invariance at the switched source: the leg-D late-attach
     scenario (child forks a grandchild, the pair reparent, the
     intermediary exits) served by the fake /proc THROUGH THE TARGETED
     children files — same partial / left_live_descendants verdict, the
     children files provably read, and a failure-parity battery (unreadable
     children file, zombie child, row vanished mid-pass, vanished leader,
     EIO stat row) whose answers equal the snapshot walk's over the same
     world — #61b B2 fail-closed survives the source switch.
  H  The capability-off fallback keeps origin/main's read shape (review #882
     HOLD): on a kernel without CONFIG_PROC_CHILDREN every watch rides the
     whole-table snapshot, which enumerates the /proc root EXACTLY twice per
     watch (its own #61b B2 state probe plus its listing). The root guard
     ahead of the capability probe made that three — 20 fallback watches:
     40 root listdirs on main, 60 at the held head, every verdict identical.
     Pin: the root enumeration count, zero targeted-file reads on this path,
     unchanged fallback verdicts, and the fail-closed None when the root
     itself is unreadable.
  F4/I  Width-20 runner CPU follow-through (the acceptance target, still the
     bead's open clause after #882): the targeted tick no longer enumerates
     the /proc root at all (the eager branch guard was one listdir('/proc')
     per live spawn per tick), and the per-tick walks serialize behind one
     runner-wide lock while each walk stays its own fresh read — a hermes
     chat child carries ~60-70 tids, so parallel walks across width 20
     multiplied procfs/GIL contention (~2x runner CPU) for no fresh-read
     gain. F4 pins zero root enumerations on the targeted batch; I1 pins
     max walk overlap 1 with every thread's own seen set attributed.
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
    # ---------- A: the cue-fold primitive off the monitor path ----------
    # Round 4 (review #777): the monitor thread does ZERO SQLite on the cue
    # path. _cue_metrics publishes demand and rides the poller's last value.
    # The real daemon thread is pinned end-to-end by leg B — here the fold
    # cycles are driven by hand so every claim is deterministic.
    wf._cue_poller_start = lambda: None       # no real thread in fake worlds
    wf._CUE_FETCHERS.clear(); wf._CUE_PUBLISHED.clear()
    calls = []
    def _counting_fetch():
        calls.append(time.monotonic())
        return {"v": len(calls)}

    r0 = wf._cue_metrics(("pst", "k1"), _counting_fetch)
    check("A1 first poll is demand only: zero fetches, honest absence",
          not calls and r0 == {}, f"calls={len(calls)}")
    wf._cue_fold_due()
    r1 = wf._cue_metrics(("pst", "k1"), _counting_fetch)
    r2 = wf._cue_metrics(("pst", "k1"), _counting_fetch)
    check("A2 one fold cycle per demanded key; readers ride the SAME object",
          len(calls) == 1 and r1 == {"v": 1} and r1 is r2, f"calls={len(calls)}")

    def burst():
        wf._cue_metrics(("pst", "k1"), _counting_fetch)
    ths = [threading.Thread(target=burst) for _ in range(16)]
    [t.start() for t in ths]
    [burst() for _ in range(10)]        # in-process demand alongside the burst
    [t.join() for t in ths]
    check("A3 a 26-reader burst registers demand and fetches NOTHING on the "
          "reader path (a peer never runs the fold itself — review #777 r4)",
          len(calls) == 1, f"calls={len(calls)}")
    wf._cue_fold_due()
    check("A4 a still-demanded key re-folds one step per cycle (staleness "
          "stays bounded by the cadence the poller already kept)",
          len(calls) == 2, f"calls={len(calls)}")
    wf._cue_fold_due(now_p=time.monotonic() + 2 * wf.BUDGET_CUE_POLL_S + 0.5)
    check("A5 demand decays: an un-stamped key past the window is NOT folded "
          "and is EVICTED — fetcher and snapshot gone, so the idle poller "
          "stops scanning expired demand (self-cleaning — completed cues "
          "stop paying for reads)",
          len(calls) == 2 and ("pst", "k1") not in wf._CUE_FETCHERS
          and ("pst", "k1") not in wf._CUE_PUBLISHED,
          f"calls={len(calls)} fetchers={list(wf._CUE_FETCHERS)}")

    _home = []
    wf._cue_metrics(("pst", "other"), lambda: _home.append(1))
    wf._cue_fold_due()
    check("A6 distinct key keeps its own fold budget", len(_home) == 1)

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
        first_a = wf._budget_cue_inject(run_dir, {"id": "na"}, None, "sk-a", None,
                                        10, 5, spawn_no=1)
        first_b = wf._budget_cue_inject(run_dir, {"id": "nb"}, None, "sk-b", None,
                                        10, 5, spawn_no=1)
        check("A7 the first polls of two capped spawns open ZERO state.db reads"
              " (demand only — review #777 round 4)",
              reads["n"] == 0 and not (first_a or first_b), f"reads={reads['n']}")
        wf._cue_fold_due()                 # what the daemon cycle does
        got_a = wf._budget_cue_inject(run_dir, {"id": "na"}, None, "sk-a", None,
                                      10, 5, spawn_no=1)
        got_b = wf._budget_cue_inject(run_dir, {"id": "nb"}, None, "sk-b", None,
                                      10, 5, spawn_no=1)
    finally:
        wf.child_metrics = real_cm
    check("A8 one fold cycle serves EVERY capped spawn (one state.db read) and"
          " each spawn still earns its OWN cue (read-model truth identical)",
          reads["n"] == 1 and got_a and got_b
          and (run_dir / "budget_cue" / "na").is_file()
          and (run_dir / "budget_cue" / "nb").is_file(),
          f"reads={reads['n']} a={got_a} b={got_b}")
    _inbox = run_dir / "inbox.jsonl"
    cue_rows = [json.loads(x) for x in _inbox.read_text().splitlines()] \
        if _inbox.exists() else []
    check("A9 both cue lines carry their own node",
          {c.get("node") for c in cue_rows if c.get("budget_cue")} == {"na", "nb"},
          json.dumps(cue_rows)[:200])

    # (A10 retired, review #777 round: the sole production evictor is this
    # same sequential poller thread — mid-fold demand death cannot happen in
    # production, so the demand-gated publish never fires and its synthetic
    # pop-the-private-map case tested no real caller. A5 pins the eviction.)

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

    # probe: count state.db connects + /proc table probes inside the runner only.
    # est-sy342.95 (review HOLD 7552877831): the flush must write each event
    # EXACTLY ONCE — snapshot+remove the buffer under a lock, write outside it.
    # The pre-fix flush wrote the whole buffer and cleared only after; open and
    # write release the GIL, so on a slow host every concurrent flusher (8
    # monitor threads + the poller) rewrote the same events — the hosted
    # 3.0-4.0/s reds were DUPLICATED ROWS (opens 1.0/2.0/3.0/4.0 per s tracked
    # probes 29/57/81/114 per s: the same integer k on both kinds).
    # Proof seams, inert by default: PROBE_FLUSH_DELAY=SECONDS sleeps inside
    # the flush (between the write and the buffer removal in the old shape);
    # PROBE_ATOMIC=0 selects that pre-fix write-then-clear shape.
    probe = tmp / "probe"
    probe.mkdir()
    (probe / "sitecustomize.py").write_text(
        "import sqlite3, os, time, json, atexit, threading\n"
        "_F=os.environ.get('POLL_EVENT_FILE'); _B=[]; _LK=threading.Lock()\n"
        "_D=float(os.environ.get('PROBE_FLUSH_DELAY') or 0)\n"
        "def _fl0():\n"
        "    try:\n"
        "        with open(_F,'a') as f:\n"
        "            [f.write(json.dumps(e)+chr(10)) for e in _B]\n"
        "        if _D: time.sleep(_D)\n"
        "        _B.clear()\n"
        "    except OSError: pass\n"
        "def _fl():\n"
        "    with _LK:\n"
        "        b=_B[:]; del _B[:len(b)]\n"
        "    try:\n"
        "        with open(_F,'a') as f:\n"
        "            [f.write(json.dumps(e)+chr(10)) for e in b]\n"
        "        if _D: time.sleep(_D)\n"
        "    except OSError: pass\n"
        "if os.environ.get('PROBE_ATOMIC','1')=='0': _fl=_fl0\n"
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
    # est-sy342.24 (review #799 followup): assert the OBSERVED launches, not
    # runner liveness — each fan item's first prompt line (the goal, which the
    # prompt seam always keeps at line 1) lands in the fake log per spawn, so
    # a runner that never spawned its fan fails here instead of idling the
    # 60s window and passing on a still-alive process.
    launches = {ln.split(" ", 1)[0] for ln in flog.read_text().splitlines() if ln.strip()}
    check("B0 all 8 children spawned", p.poll() is None and set(items) <= launches,
          f"alive={p.poll() is None} launches={sorted(launches)}")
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
    n_opens = sum(1 for e in win if e["kind"] == "sqlite")
    opens_s = n_opens / dt
    walks_s = sum(1 for e in win if e["kind"] == "procwalk") / dt
    print(f"  measured: syscr/s={syscr_s:.0f} state.db_opens/s={opens_s:.1f} "
          f"proc_table_probes/s={walks_s:.1f} (window {dt:.1f}s, width {n_items})")
    # est-sy342.95 (review HOLD 7552877831): main's <= 2/s rate bet, restored
    # exactly. The hosted 3.0-4.0/s reds were never extra connects — the
    # probe's non-atomic flush rewrote the whole buffer k times whenever a
    # slow host widened the write-then-clear window, so opens AND /proc
    # probes scaled by the SAME integer (hosted artifacts: opens
    # 1.0/2.0/3.0/4.0 per s tracked probes 29/57/81/114 per s). The atomic
    # flush removes that multiplier; a slow host can no longer move this leg.
    # The bound-15 "fold law ceiling" the first pass shipped with defended a
    # retry-ladder failure this leg never sees (the fan children run QSLEEP 8
    # and never write state.db, so child_metrics' ladder cannot fire here) —
    # dropped, knob and all. PROBE_FLUSH_DELAY/PROBE_ATOMIC=0 re-run the
    # duplicating shape on demand: old flush RED below the restored bound,
    # fixed flush GREEN strictly above the failing delay.
    _b1_bound = 2.0 * dt                      # <= 2/s == 8 connects in a 4 s window
    print(f"  B1: connects={n_opens} over {dt:.2f}s = {opens_s:.1f}/s; bound=2.0/s "
          f"({_b1_bound:.0f} connects in window); margin={_b1_bound - n_opens:.1f} connects")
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

    # ---------- C: SQLite-contention at the real seam (review #777 r4) ----------
    # A REAL exclusive rollback-journal writer holds the fixture state.db.
    # The monitor-path cue polls must open ZERO connections (the must_fix:
    # the poll neither waits on the fold nor runs it); ONE fold cycle grinds
    # exactly child_metrics' bounded retries (3 connects — the retries are
    # the fold's own bound, never multiplied by readers) and ENDS
    # honest-absence, never a hang; when the lock releases the next cycle
    # publishes the fold and every capped spawn earns its cue.
    wf._CUE_FETCHERS.clear(); wf._CUE_PUBLISHED.clear()
    c_home = tmp / "c-home"
    (c_home / "run").mkdir(parents=True)
    writer = sqlite3.connect(c_home / "state.db")
    writer.execute("create table sessions (id text primary key, title text, model text, billing_provider text,"
                   " input_tokens int, output_tokens int, cache_read_tokens int, reasoning_tokens int,"
                   " api_call_count int, tool_call_count int, estimated_cost_usd real, last_activity_at real,"
                   " last_activity_description text, ended_at real, started_at real, expiry_finalized int)")
    wt0 = time.time()
    writer.execute("insert into sessions values ('c1','wf:run:child','m','bp',1,1,1,1,9,1,0.0,?,'',null,?,0)",
                   (wt0, wt0))
    writer.commit()
    writer.execute("begin exclusive")
    writer.execute("insert into sessions values ('c2','wf:c:hold','m','bp',1,1,1,1,1,1,0.0,?,'',null,?,0)",
                   (wt0, wt0))
    connects = []
    real_connect = sqlite3.connect
    def _spy_connect(*a, **k):
        connects.append(time.monotonic())
        return real_connect(*a, **k)
    outs = []
    def _cue(node_id):
        outs.append(wf._budget_cue_inject(c_home / "run", {"id": node_id}, 0,
                                          "wf:run:child", c_home, 10, 3,
                                          spawn_no=1))
    c_key = ("child_metrics", "run", str(c_home))
    with patch.object(sqlite3, "connect", _spy_connect):
        t_start = time.monotonic()
        _cue("cnode-a"); _cue("cnode-b")
        check("C1 monitor-path polls open ZERO state.db connections while the "
              "writer holds (review #777 round 4 must_fix at the real seam: a "
              "stalled fold delays its own poller thread, never a monitor)",
              len(connects) == 0 and outs == [False, False],
              f"connects={len(connects)} out={outs}")
        f1 = threading.Thread(target=wf._cue_fold_due, daemon=True)
        f1.start(); f1.join(8)
        grind_s = time.monotonic() - t_start
        check("C2 ONE fold cycle under the exclusive lock grinds exactly the "
              "bounded retries (3 connects, never doubled by the two peers) "
              "and ENDS honest-absence, never a hang",
              (not f1.is_alive()) and len(connects) == 3 and grind_s >= 0.3
              and wf._CUE_PUBLISHED.get(c_key) == {},
              f"connects={len(connects)} grind_s={grind_s:.2} "
              f"published={wf._CUE_PUBLISHED.get(c_key, '<missing>')!r}")
        _cue("cnode-c")                       # still held: still demand-only
        check("C3 a later poll under the lock adds zero connects and stays "
              "honest-absence",
              len(connects) == 3 and outs == [False, False, False],
              f"connects={len(connects)} out={outs}")
        writer.rollback()                     # the writer lets go
        # A monitor poll re-stamps its demand stamp on EVERY poll. The stamp
        # from C3 was taken before the rollback I/O; the fold window is only
        # 2 * BUDGET_CUE_POLL_S, so a slow release must not decide whether
        # the next fold is due. Re-stamp here exactly as the next monitor
        # poll would, independent of wall time.
        with wf._CUE_LOCK:
            _fn = wf._CUE_FETCHERS.get(c_key, (None, None))[0]
            if _fn is not None:
                wf._CUE_FETCHERS[c_key] = (_fn, time.monotonic())
        f2 = threading.Thread(target=wf._cue_fold_due, daemon=True)
        f2.start(); f2.join(15)
        _cue("cnode-a"); _cue("cnode-b"); _cue("cnode-c")
    cue_s = time.monotonic() - t_start
    writer.close()
    check("C4 once the lock releases the next cycle opens ONE connection, "
          "publishes the fold, and each capped spawn earns its own cue on "
          "its next poll (a blocked cycle costs no storm and loses no cue)",
          (not f2.is_alive()) and len(connects) == 4 and outs == [False] * 3 + [True] * 3
          and all((c_home / "run" / "budget_cue" / f"cnode-{s}.0").is_file()
                  for s in "abc"),
          f"connects={len(connects)} out={outs} cue_s={cue_s:.2}")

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
    # Once the targeted-read head exists, pin these fake-table legs to the
    # snapshot path explicitly: the fake pids have no real /proc row, and
    # the legs pin the watch law against the fresh snapshot walk on every
    # kernel, whatever CONFIG_PROC_CHILDREN says.
    d_extra = {"_PROC_TARGETED_OK": False} if hasattr(wf, "_PROC_TARGETED_OK") else {}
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
                            _tree_quiesce=quiesce, **d_extra):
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

    # ---------- E: held sibling fold — monitor touches no SQLite (r4) ----------
    # Round 3's bounded peer wait (250 ms) still delayed the NEXT fresh tree
    # watch inside the detach window — the reviewer's cadence fixture answered
    # `done` 3/3 beside the live reparented survivor where main answered
    # partial/left_live_descendants 3/3. The remedy is not a better wait: the
    # monitor path touches no SQLite. Here the fold is HELD by a SIBLING (a
    # second capped spawn's fold, on a non-monitor thread) across the whole
    # run of the monitored spawn, attaching the chain late and closing the
    # window inside the hold; the monitored run_child loop must keep its
    # fresh-watch cadence untouched. (The bounded-wait head parks the monitor
    # in its cue poll and answers done — the reviewer's exact repro.)
    wf._CUE_FETCHERS.clear(); wf._CUE_PUBLISHED.clear()
    e_dir = tmp / "e-run"
    (e_dir / "nodes").mkdir(parents=True)
    e_leader, e_helper, e_survivor = 60001, 60002, 60003
    e_table = {e_leader: (1, e_leader)}
    e_lock = threading.Lock()
    e_reaped = []
    e_tick = [0.0]
    e_epoch = time.time()
    fold_calls = []
    fold_entered = threading.Event()           # the sibling HOLDS the fold now
    poll_reached = threading.Event()           # the monitored watch has ticked
    attached = threading.Event()               # the fold attached the chain
    chain_seen = threading.Event()             # a fresh watch saw the chain
    detached = threading.Event()               # the fold closed the window

    def _held_fold(run_id, home=None):
        fold_calls.append(threading.current_thread().name)
        fold_entered.set()
        assert poll_reached.wait(5), "the monitored watch never ticked"
        with e_lock:
            e_table.update({e_helper: (e_leader, e_leader),
                            e_survivor: (e_helper, e_survivor)})   # LATE attach
        attached.set()
        assert chain_seen.wait(5), "no fresh watch saw the attached chain"
        with e_lock:
            e_table.pop(e_leader, None)
            e_table.pop(e_helper, None)
            e_table[e_survivor] = (1, e_survivor)                  # reparented
        detached.set()
        return {}                              # no row yet for either skey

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
            # gate it on the sibling's attach so the monitored monitor faces
            # the same world the reviewer measured: the chain is attached
            # before the next fresh watch comes due.
            assert attached.wait(2), "the held fold never attached the chain"
        if e_tick[0] == 0.4:
            # And the fold's close (intermediary dies, survivor reparents)
            # lands before the next poll: a monitor that kept its cadence is
            # watching when it arrives.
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
    # monotonic stays REAL-based on purpose: demand stamps are real time, and
    # a frozen fake monotonic would measure the harness, not the product (a
    # parked-forever monitor still fails the watch cadence).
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
        with patch.multiple(wf, time=eclock, subprocess=e_sub,
                            _proc_snapshot=e_snapshot,
                            _proc_alive=lambda pid: pid in e_table,
                            _tree_quiesce=e_quiesce, **d_extra):
            with patch.object(wf.os, "kill", lambda *a, **k: (_ for _ in ()).throw(
                    AssertionError("no real process signals allowed"))), \
                 patch.object(wf.os, "killpg", lambda *a, **k: (_ for _ in ()).throw(
                    AssertionError("no real process signals allowed"))):
                # The sibling's cue poll registers demand and returns the
                # honest first-poll absence; the fold ITSELF is handed to the
                # poller's work on a named non-monitor thread, so the fold's
                # thread identity is part of the pin (a monitor thread that
                # ever ran the fold fails E2). Demand and cycles share one
                # clock scale inside the patch.
                sib_out = wf._budget_cue_inject(
                    e_dir, {"id": "sib-e"}, 0, "wf:e-run:sib-e:0", None, 10, 5,
                    spawn_no=1)
                sib = threading.Thread(target=wf._cue_fold_due, name="sib-fold",
                                       daemon=True)
                sib.start()
                assert fold_entered.wait(5), "the sibling fold never started"
                ereply = wf.run_child(emeta, enode, {"fan-e": enode}, "ok", "",
                                      dschema, skey="wf:e-run:fan-e:0", index=0)
            sib.join(10)
        # Demand decays when the watch loop ends: a cycle past the window
        # must add no read (no spin past a completed cue).
        wf._cue_fold_due(now_p=eclock.monotonic() + 3 * wf.BUDGET_CUE_POLL_S)
    finally:
        wf.child_metrics = real_cm
    check("E1: a sibling's held same-key fold never parks the monitored "
          "monitor — late attach/detach inside the hold window still yields "
          "partial/left_live_descendants with the survivor reaped, never "
          "done beside a live reparented survivor",
          (ereply["status"], ereply.get("error_class"), e_reaped,
           e_survivor in e_table) ==
          ("partial", "left_live_descendants", [e_survivor], False),
          json.dumps({k: ereply.get(k) for k in ("status", "error_class")})
          + f" reaped={e_reaped} survivor_live={e_survivor in e_table}")
    check("E2: the sibling poll was demand-only, the fold ran EXACTLY ONCE "
          "and only on the sibling thread, and aged demand added no re-fold "
          "(review #777 round 4: the monitor path touches no SQLite — that "
          "is the whole fix)",
          sib_out is False and fold_calls == ["sib-fold"],
          f"fold_calls={fold_calls} sib_out={sib_out}")

    # ---------- F/G: est-40zxg.17 — targeted subtree reads vs the snapshot storm
    # The open width-scaling half: every live spawn re-walked /proc each
    # PROCREE_POLL_S, and _proc_children_of implemented one walk as a WHOLE
    # TABLE snapshot — two root listdirs plus a stat row per live host pid.
    # The fix swaps the read source (bottom-up over
    # /proc/<pid>/task/<tid>/children) and must preserve every verdict the
    # snapshot walk gave. The counting fake /proc below makes the host's pid
    # count a knob and every read a number; one width-W batch == one watch
    # tick across all W live spawns, so reads/s == batch x 4 at
    # PROCREE_POLL_S = 0.25.
    _REAL_LISTDIR = os.listdir
    _REAL_PATH = Path
    _REAL_PROC_READ = getattr(wf, "_proc_read_text", None)

    class _FakeFile:
        def __init__(self, world, s):
            self._w, self._s = world, s
        def read_text(self, *a, **k):
            return self._w.read(self._s)
        def read_bytes(self, *a, **k):
            return self._w.read(self._s).encode()
        def __str__(self):
            return self._s
        def __fspath__(self):
            return self._s

    class FakeProc:
        """Serves exactly the reads the process-tree helpers make:
        listdir('/proc'), listdir('/proc/<pid>/task'),
        Path('/proc/<pid>/stat').read_text and
        Path('/proc/<pid>/task/<tid>/children').read_text — every read
        tallied by kind. '/proc/self/task/1/children' always answers, so the
        support probe behaves the same whatever the host kernel is
        configured to do."""
        def __init__(self, host_pids=0):
            self.rows = {1: ["S", 0, 1]}          # pid -> [state, ppid, pgid] | OSError
            self.tids = {1: ["1"]}
            self.kids = {(1, "1"): []}            # (pid, tid) -> list[int] | OSError
            self.n = {"root": 0, "task": 0, "row": 0, "child": 0}
            for i in range(host_pids):
                p = 100 + i
                self.rows[p] = ["S", 1, p]
                self.tids[p] = ["1"]
                self.kids[(p, "1")] = []
        def add(self, pid, state, ppid, pgid, tids=("1",)):
            self.rows[pid] = [state, ppid, pgid]
            self.tids[pid] = list(tids)
            for t in tids:
                self.kids[(pid, t)] = []
        def link(self, pid, tid, kids):
            self.kids[(pid, tid)] = list(kids)
        def io_error(self, pid, tid="1"):
            self.kids[(pid, tid)] = OSError("EIO test fault: children file unreadable")
        def row_error(self, pid):
            self.rows[pid] = OSError("EIO test fault: stat row unreadable")
        def total(self):
            return sum(self.n.values())
        def listdir(self, path):
            s = str(path)
            if s == "/proc":
                self.n["root"] += 1
                return [str(p) for p in self.rows] + ["self", "stat", "uptime"]
            if s == "/proc/self/task":
                self.n["task"] += 1
                return ["1"]
            if s.startswith("/proc/") and s.endswith("/task") and s.count("/") == 3:
                pid = int(s[len("/proc/"):-len("/task")])
                self.n["task"] += 1
                if pid not in self.tids:
                    raise FileNotFoundError(s)
                return list(self.tids[pid])
            return _REAL_LISTDIR(s)
        def read(self, s):
            if s == "/proc/self/task/1/children":
                self.n["child"] += 1
                return ""
            if s.startswith("/proc/") and s.endswith("/stat"):
                pid = int(s[len("/proc/"):-len("/stat")])
                self.n["row"] += 1
                if pid not in self.rows:
                    raise FileNotFoundError(s)
                r = self.rows[pid]
                if isinstance(r, OSError):
                    raise r
                st, ppid, pgid = r
                # comm carries a space: the callers must split on the LAST ')'
                return (f"{pid} (wf item {pid}) {st} {ppid} {pgid} "
                        + " ".join(["0"] * 30))
            if s.startswith("/proc/") and s.endswith("/children"):
                pre, tid = s[:-len("/children")].rsplit("/task/", 1)
                pid = int(pre[len("/proc/"):])
                self.n["child"] += 1
                if pid not in self.tids or tid not in self.tids[pid]:
                    raise FileNotFoundError(s)
                v = self.kids.get((pid, tid), [])
                if isinstance(v, OSError):
                    raise v
                return " ".join(str(k) for k in v) + ("\n" if v else "")
            raise KeyError(f"FakeProc: un-served /proc read {s}")
        def path_cls(self):
            w = self
            class _WPath:                     # class, not function: wf's two
                def __new__(cls, *a, **k):    # isinstance(x, Path) seat checks
                    s = str(a[0]) if a else "."   # must keep working (False =
                    if s.startswith("/proc"): # seat ops no-op — same outcome
                        return _FakeFile(w, s)
                    return _REAL_PATH(*a)
            return _WPath
        def text_reader(self):
            w = self
            def _read(path):
                s = str(path)
                if s.startswith("/proc"):
                    return w.read(s)
                if _REAL_PROC_READ is not None:
                    return _REAL_PROC_READ(s)
                return _REAL_PATH(s).read_text()
            return _read
        def patched(self):
            import contextlib
            st = contextlib.ExitStack()
            st.enter_context(patch.object(wf.os, "listdir", self.listdir))
            st.enter_context(patch.object(wf, "Path", self.path_cls()))
            if _REAL_PROC_READ is not None:
                st.enter_context(patch.object(wf, "_proc_read_text", self.text_reader()))
            return st

    def _g3(case_world, expect, label):
        w = case_world()
        with w.patched():
            got = wf._proc_children_of(w.pid_of)
        check(label, got == expect, f"got={got!r} expect={expect!r}")

    def _f_batch(width, host_pids):
        w = FakeProc(host_pids)
        expect = []
        for i in range(width):
            l = 90000 + 30 * i
            c, g = l + 1, l + 2
            w.add(l, "S", 1, l)
            w.add(c, "S", l, l)
            w.add(g, "S", c, l)
            w.link(l, "1", [c])
            w.link(c, "1", [g])
            expect.append((l, [c, g]))
        answers = []
        with w.patched():
            for l, exp in expect:
                answers.append((exp, wf._proc_children_of(l)))
        return w.total(), all(a == sorted(e) for e, a in answers)

    r8, ok8 = _f_batch(8, 4000)
    r20, ok20 = _f_batch(20, 4000)
    r8_small, _ = _f_batch(8, 200)
    r8_huge, _ = _f_batch(8, 8000)
    print(f"  info: F batch reads: W8P4000={r8} W20P4000={r20} "
          f"W8P200={r8_small} W8P8000={r8_huge}")
    check("F1 at width 8 the tick batch is bounded by the spawns' subtrees, NOT by the host table "
          "(whole-table reads every tick: ~width*(P+4); bound width*12+60; RED at the snapshot head)",
          r8 <= 8 * 12 + 60 and ok8, f"reads={r8} verdicts_ok={ok8}")
    check("F2 the same bound holds at width 20 — the cost scales with spawn count x own subtree, "
          "not with live pids on the host (RED at the snapshot head)",
          r20 <= 20 * 12 + 60 and ok20, f"reads={r20} verdicts_ok={ok20}")
    check("F3 host-size independence: the width-8 batch at P=8000 stays within 4x+100 of the "
          "P=200 one (snapshot reads are proportional to P — RED at the snapshot head)",
          r8_huge <= 4 * r8_small + 100, f"P8000={r8_huge} P200={r8_small}")
    # F4 (est-40zxg.17 width-20 CPU): the targeted watch no longer does the eager
    # whole-/proc root enumeration the #61b B2 guard added inside the branch —
    # every bright tick was one listdir('/proc') per live spawn (width x 4/s).
    # The targeted walk's own reads carry the fail-closed law; the snapshot
    # fallback keeps the two-listing guard (leg H).
    w4 = FakeProc(4000)
    for i in range(20):
        l = 90000 + 30 * i
        w4.add(l, "S", 1, l)
        w4.add(l + 1, "S", l, l)
        w4.add(l + 2, "S", l + 1, l)
        w4.link(l, "1", [l + 1])
        w4.link(l + 1, "1", [l + 2])
    with w4.patched():
        f4_answers = [wf._proc_children_of(90000 + 30 * i) for i in range(20)]
    check("F4 targeted tick batch enumerates the /proc root ZERO times (no per-watch "
          "whole-root scan; RED at the guard-in-branch head: 20 root listdirs) while "
          "every subtree answer stays exact",
          w4.n["root"] == 0 and all(f4_answers[i] == [90001 + 30 * i, 90002 + 30 * i]
                                    for i in range(20)),
          f"root={w4.n['root']} answers={f4_answers[:2]}")

    # G: the leg-D late-attach scenario, served BY THE TARGETED SOURCE.
    g_leader, g_helper, g_surv = 70001, 70002, 70003
    gw = FakeProc(0)
    gw.add(g_leader, "S", 1, g_leader)
    g_reaped = []
    def g_live(pid):
        r = gw.rows.get(pid)
        return bool(r) and not isinstance(r, OSError) and r[0] != "Z"
    def g_quiesce(known, pid, *args):
        assert pid == g_leader and g_surv in known, \
            f"quiesce lost the linked descendant: known={sorted(known)} pid={pid}"
        g_reaped.append(g_surv)
        gw.rows.pop(g_surv)
        return "dead", []
    g_tick = [0.0]
    g_epoch = time.time()
    def g_advance(seconds):
        assert seconds == 0.1, seconds
        g_tick[0] = round(g_tick[0] + seconds, 2)
        assert g_tick[0] <= 0.5, f"poll did not terminate at tick {g_tick[0]}"
        if g_tick[0] == 0.3:
            gw.add(g_helper, "S", g_leader, g_leader)       # the chain FORKS IN
            gw.add(g_surv, "S", g_helper, g_surv)
            gw.link(g_leader, "1", [g_helper])
            gw.link(g_helper, "1", [g_surv])
        if g_tick[0] == 0.4:
            gw.rows[g_leader][0] = gw.rows[g_helper][0] = "Z"   # the pair EXITS…
            gw.link(g_leader, "1", [])
            gw.link(g_helper, "1", [])                          # …and REPARENTS
            gw.rows[g_surv][1] = 1
        if g_tick[0] == 0.5:
            raise AssertionError(f"no verdict after the detach: reaped={g_reaped}")
    class GFakeChild:
        pid = g_leader
        def poll(self):
            return None if g_live(g_leader) else 0
        def kill(self, *a):
            raise AssertionError("no real process signals allowed")
    def g_popen(argv, *, stdout, **kw):
        assert "chat" in argv and kw["start_new_session"] is True, argv
        stdout.write(answer)
        stdout.flush()
        return GFakeChild()
    g_dir = tmp / "g-run"
    (g_dir / "nodes").mkdir(parents=True)
    gnode = dict(dnode, id="fan-g")
    gmeta = {"_run": g_dir, "_spawn_n": {}, "_procs": {},
             "_procs_lock": threading.Lock(), "_stop": threading.Event(),
             "hermes_bin": str(BUILD / "fake"), "node_timeout": 60}
    gclock = SimpleNamespace(**vars(time))
    gclock.time = lambda: g_epoch + g_tick[0]
    gclock.monotonic = lambda: 10.0 + g_tick[0]
    gclock.sleep = g_advance
    gsub = SimpleNamespace(**vars(subprocess))
    gsub.Popen = g_popen
    gw.n = {k: 0 for k in gw.n}
    os.environ["WORKFLOW_MAX_SEATS"] = "0"
    os.environ["WORKFLOW_DOOR"] = "off"
    with gw.patched(), \
         patch.multiple(wf, time=gclock, subprocess=gsub,
                        _proc_alive=g_live, _tree_quiesce=g_quiesce), \
         patch.object(wf.os, "kill", lambda *a, **k: (_ for _ in ()).throw(
            AssertionError("no real process signals allowed"))), \
         patch.object(wf.os, "killpg", lambda *a, **k: (_ for _ in ()).throw(
            AssertionError("no real process signals allowed"))):
        grep = wf.run_child(gmeta, gnode, {"fan-g": gnode}, "ok", "",
                            dschema, skey="wf:g-run:fan-g:0", index=0)
    check("G1 late-attached chain, served through the children files: the verdict is leg D's — "
          "partial/left_live_descendants, survivor reaped, never a clean done",
          (grep["status"], grep.get("error_class"), g_reaped, g_live(g_surv)) ==
          ("partial", "left_live_descendants", [g_surv], False),
          json.dumps({k: grep.get(k) for k in ("status", "error_class")})
          + f" reaped={g_reaped} survivor_live={g_live(g_surv)}")
    check("G2 the watch read the spawn's own children files — the targeted source served it "
          "(whole-table reads zero of them: RED at the snapshot head)",
          gw.n["child"] >= 2, f"child_reads={gw.n['child']}")

    # G3: failure parity — answers at the switched source equal the snapshot
    # walk over the same world (honest absence, zombie = dead, unreadable =
    # fail-closed #61b B2), so reaping/kill-tree/left_live_descendants see
    # the identical verdict space.
    def _g3_world():
        w = FakeProc(3)                       # a small host floor to snapshot over
        w.add(71001, "S", 1, 71001)
        w.add(71002, "S", 71001, 71001)
        w.add(71003, "S", 71002, 71002)
        w.link(71001, "1", [71002])
        w.link(71002, "1", [71003])
        w.pid_of = 71001
        return w
    _g3(_g3_world, [71002, 71003], "G3a healthy world: subtree answer exact")
    def _cw_io(w):
        def f():
            x = w()
            x.io_error(71001)
            return x
        return f
    _g3(_cw_io(_g3_world), [71002, 71003],
        "G3b unreadable children file: the snapshot answer rides along, never a fake empty")
    def _cw_zombie():
        x = _g3_world()
        x.rows[71002] = ["Z", 71001, 71001]
        return x
    _g3(_cw_zombie, [],
        "G3c zombie child: dead like the snapshot walk says (excluded, subtree unreachable)")
    def _cw_vanish():
        x = _g3_world()
        del x.rows[71003]
        return x
    _g3(_cw_vanish, [71002],
        "G3d a row vanished mid-pass is honest absence, exactly the snapshot walk's answer")
    def _cw_leader_gone():
        x = _g3_world()
        del x.rows[71001]
        return x
    _g3(_cw_leader_gone, [71002, 71003],
        "G3e vanished leader: the table answer (children still ppid-hanging) unchanged")
    def _cw_row_eio():
        x = _g3_world()
        x.row_error(71002)
        return x
    _g3(_cw_row_eio, None,
        "G3f EIO stat row: UNREADABLE stays None (fail-closed #61b B2), never 'no children'")

    # ---------- H: capability-off fallback keeps main's 2-listing shape ----------
    # (review #882 HOLD) A kernel without CONFIG_PROC_CHILDREN settles the
    # one-shot probe False and EVERY watch rides the whole-table snapshot:
    # origin/main's shape, which enumerates the /proc root exactly TWICE per
    # watch (the snapshot's own #61b B2 state probe, then its listing). The
    # root guard ahead of the capability probe made that THREE — over 20
    # watches on one live tree: 40 root listdirs at main, 60 at the held
    # head, every verdict identical. This pins the read COUNT (a 50% storm
    # on the fallback hot path is arithmetic, not timing), the absence of
    # targeted-file reads on this path, and the fallback verdicts.
    hw = FakeProc(50)
    hw_leaders = [95000 + 3 * i for i in range(20)]
    for l in hw_leaders:
        hw.add(l, "S", 1, l)
    with hw.patched(), patch.object(wf, "_PROC_TARGETED_OK", False):
        hw_answers = [wf._proc_children_of(l) for l in hw_leaders]
    check("H1 capability-off: 20 watches enumerate the /proc root EXACTLY 40 times "
          "and touch no task/children files — origin/main's fallback shape (RED at "
          "the held head: a third root listdir per watch — 60)",
          hw.n["root"] == 40 and hw.n["task"] == 0 and hw.n["child"] == 0,
          f"root={hw.n['root']} task={hw.n['task']} child={hw.n['child']}")
    check("H2 capability-off: fallback verdicts unchanged — every watch answers [] "
          "for a childless leader (the guard move must not shift semantics)",
          all(a == [] for a in hw_answers), f"answers={hw_answers[:3]}…")
    def _root_eio(p):
        if str(p) == "/proc":
            raise OSError(5, "EIO test fault: /proc root unreadable")
        return _REAL_LISTDIR(p)
    with patch.object(wf.os, "listdir", _root_eio), \
         patch.object(wf, "_PROC_TARGETED_OK", False):
        h3 = wf._proc_children_of(95000)
    check("H3 capability-off with an unreadable root: the answer stays None "
          "(#61b B2 fail-closed) — carried by the snapshot's own probe, not by "
          "a guard in front of the capability probe",
          h3 is None, f"got={h3!r}")

    # ---------- I: one runner-wide walk lock (est-40zxg.17 width-20 CPU) ----------
    # A hermes chat child carries ~60-70 tids, so the targeted walk opens one
    # children file per tid each tick; W live spawns walking in parallel
    # multiplied the procfs/GIL contention cost (~2x measured runner CPU at
    # width 20 for no fresh-read gain). The lock serializes walks while every
    # walk stays its own fresh read — never a shared snapshot.
    i_lock = threading.Lock()
    i_live = [0]
    i_max = [0]
    def i_walk(pid):
        with i_lock:
            i_live[0] += 1
            i_max[0] = max(i_max[0], i_live[0])
        time.sleep(0.03)
        with i_lock:
            i_live[0] -= 1
        return [pid + 1]
    class _IP:
        def __init__(self, pid):
            self.pid = pid
    i_seen = {}
    with patch.object(wf, "_proc_children_of", i_walk):
        i_ths = []
        for k in range(6):
            i_seen[k] = set()
            t = threading.Thread(target=wf._tree_watch, args=(_IP(1000 + 100 * k), i_seen[k]))
            i_ths.append(t)
            t.start()
        [t.join(5) for t in i_ths]
    check("I1 _tree_watch serializes concurrent walks behind the runner-wide lock "
          "while every call still reads fresh and updates its own seen set: max "
          "overlap 1, all 6 kids attributed",
          i_max[0] == 1 and all(i_seen[k] == {1001 + 100 * k} for k in range(6)),
          f"max_overlap={i_max[0]} seen={i_seen}")
finally:
    shutil.rmtree(tmp, ignore_errors=True)

print("FAILS", fails)
sys.exit(1 if fails else 0)
