#!/usr/bin/env python3
"""Papercuts 2026-09-22 round 2 (owner feedback drain, sibling seat):
  3. item.finished carried status only — no reason, no tail, no log path (blind babysitting).
  4. wait timeout=1700 died client-side at the harness's 420s tool deadline — wait must
     self-yield a clean status+note before it.
  5. quorum failure committed nothing recoverable — survivors + per-index reasons now saved.
Engine-driven with the fake hermes, plus source guards.
"""
import json, os, shutil, subprocess, sys, time
from pathlib import Path

BUILD = Path(os.environ.get("WF_TEST_BUILD") or Path(__file__).parent)
if os.environ.get("WF_TEST_BUILD") and not (BUILD / "fake").exists():
    raise SystemExit("WF_TEST_BUILD names a tests/ dir (this test reads fixtures under it); got " + str(BUILD))

sys.path.insert(0, str(BUILD.parent))
import wfcommon   # est-sy342.42: fan `items` read-time view
HOME = BUILD / "home6"
os.environ["HERMES_HOME"] = str(HOME)  # door's run_dir()/act_wait() resolve home in-process
os.environ["WF_RUNS_ROOT"] = str(Path(os.environ["HERMES_HOME"]) / "workflows")  # est-2ek.1.762 pin: HERMES_HOME alone is not a sandbox
os.environ["WORKFLOW_SPAWN_SPACING_S"] = "0"  # est-40zxg.22: this file pins papercut law AND produces tests/home6 fixtures for test_fanout_ui.mjs — those bytes must stay spacing-free
RUNS = HOME / "workflows"
env = dict(os.environ, HERMES_HOME=str(HOME), WF_RUNS_ROOT=str(RUNS), FAKE_LOG=str(BUILD / "fake6.log"))
FAKE = str(BUILD / "fake")

fails = 0
def check(label, cond, detail=""):
    global fails
    print(("PASS " if cond else "FAIL ") + label + (f"  [{detail}]" if detail and not cond else ""))
    fails += 0 if cond else 1

def mk(run_id, nodes, extra=None):
    r = RUNS / run_id
    if r.exists(): shutil.rmtree(r)
    (r / "nodes").mkdir(parents=True)
    (r / "gates").mkdir()
    (r / "graph.json").write_text(json.dumps({"name": run_id, "nodes": nodes}))
    cfg = {"hermes_bin": FAKE, "concurrency": 4, "node_timeout": 30}
    cfg.update(extra or {})
    (r / "run.json").write_text(json.dumps(cfg))
    return r

def wf(run_id):
    p = subprocess.run([sys.executable, str(BUILD.parent / "wf.py"), "run", run_id],
                       env=env, capture_output=True, text=True, timeout=120)
    return p.stdout.strip()

# ---- 3+5: mixed fan-out (1 crash, 1 ok) — events and node rec must carry the truth ----
r = mk("pc2-mixed", [{"id": "f", "type": "agent",
                      "fanout": {"goal": "template", "items": [{"goal": "CRASHME now"}, {"goal": "fine task"}]}}])
out = wf("pc2-mixed")
evs = [json.loads(l) for l in (r / "events.jsonl").read_text().splitlines()]
itm = [e for e in evs if e["event"] == "item.finished"]
check("item.finished x2", len(itm) == 2, str(itm))
bad = next((e for e in itm if e["status"] == "failed"), {})
check("failed item carries error reason", "rc=2" in (bad.get("error") or ""), str(bad))
check("failed item carries output tail", "segfault" in (bad.get("tail") or ""), str(bad))
check("item carries log_path", (bad.get("log_path") or "").endswith("runner.log"), str(bad))
nf = next((e for e in evs if e["event"] == "node.failed"), {})
check("node.failed carries failed_detail", isinstance(nf.get("failed_detail"), list) and nf["failed_detail"][0]["index"] == 0, str(nf))

rec = json.loads((r / "nodes" / "f.json").read_text())
check("failed node names each failure by index", rec["error"].startswith("1/2 items failed: [0]"), rec["error"][:80])
_harvest = wfcommon.fan_items_view(rec["output"])   # est-sy342.42: the items view is derived
check("survivor output committed on FAILED node (partial credit)",
      len(_harvest) == 1 and _harvest[0]["result"] == "ok",
      str(_harvest))
check("all_results kept for postmortem", len(rec["output"]["all_results"]) == 2)

# ---- 5b: quorum slack commits the node with survivors ----
# est-sy342.93: this wave used to carry a timing bet. Both fake legs share the
# same 0.15s model latency, so which one settled FIRST was a coin flip: crash-
# first books failed_items=1 (the intent), but success-first fires the
# explicit-quorum SIGKILL (drain 0 — the pre-flip verbatim law: kill in-flight
# stragglers the moment quorum commits), and a crash child that had not crashed
# yet is by law a CANCELLED lane (sprint101 #7: cancelled counts as neither a
# failure nor a quorum miss) — same done node, failed_items=0 + cancelled_items=1,
# and the single-bet check reads RED. That is the recorded hosted flake: forge
# ledger 708/shard-13 (this file, `FAIL quorum:1 commits node despite 1 crash
# [done]`) and — first sighting — forge run 686/shard-12, whose job 769 task log
# exits 1 on `test_fanout_ui.mjs` INSTEAD. Same bet, one hop away: this fixture
# is absent there, so the .mjs regenerates THIS producer with stdio:'inherit'
# (tests/test_fanout_ui.mjs:40), and plugin.js fanItems maps a failed row whose
# error_class is 'cancelled' to status 'cancelled', so the consumer's own
# `quorum: node done still shows failed item` leg reads red beside the producer's
# inherited FAIL line. Both sightings are this one line of test code.
# The engine is coherent under BOTH interleavings (forcing crash-first on the
# unmodified assertion turns it green with no production hunk — see the receipt
# probe), so the cure is to force each interleaving deterministically — no
# test-process sleeps, no rerun loops — and to state the schedule-invariant law
# the old bet was aiming at.
#
# Forced interleave A (crash settles first — the papercut-5b intent):
# item_concurrency=1 makes the ordering STRUCTURAL, not raced (the eh1 serial-
# admission trick) — the crash leg spawns, dies, and BOOKS alone before the
# success leg can even start, so the done commit finds no open lane and the
# cancel branch never fires.
r = mk("pc2-quorum", [{"id": "f", "type": "agent",
                       "fanout": {"goal": "template", "quorum": 1,
                                  "items": [{"goal": "CRASHME now"}, {"goal": "fine task"}]}}],
       {"item_concurrency": 1})
wf("pc2-quorum")
rec = json.loads((r / "nodes" / "f.json").read_text())
check("quorum:1 commits node despite 1 crash [forced interleave: crash-first, serial admission]",
      rec["status"] == "done" and rec["output"]["failed_items"] == 1
      and not rec["output"].get("cancelled_items"),
      f'status={rec["status"]} failed_items={rec["output"].get("failed_items")} '
      f'cancelled_items={rec["output"].get("cancelled_items")}')
check("quorum:1 keeps all_results too", len(rec["output"]["all_results"]) == 2)
_crash_row = rec["output"]["all_results"][0]
check("crash-first row keeps its own cause (rc=2, not a cancel)",
      _crash_row["status"] == "failed" and "rc=2" in (_crash_row.get("error") or "")
      and _crash_row.get("error_class") != "cancelled", str(_crash_row)[:160])

# Forced interleave B (success settles first — the hosted-red ordering): the
# crash child dwells 12 s inside QSLEEP before it crashes, so at the success
# commit it is PROVABLY still in flight and the drain-0 SIGKILL lands. The 12 s
# is a bound, not a bet: the worst success-leg wall measured with the WHOLE file
# pinned to one core and 8 spinners on that core is 708 ms (receipt probe), so
# the crash child self-settling first would need the runner to stall ~17x beyond
# what that rig can impose. The wave must still commit done, with the killed
# crash booked as a quorum cancel — never silently as a crash.
r = mk("pc2-quorum-kill", [{"id": "f", "type": "agent",
                            "fanout": {"goal": "template", "quorum": 1,
                                       "items": [{"goal": "CRASHME QSLEEP 12 now"},
                                                {"goal": "fine task"}]}}])
wf("pc2-quorum-kill")
rec_b = json.loads((r / "nodes" / "f.json").read_text())
_kill_row = rec_b["output"]["all_results"][0]
check("quorum:1 SIGKILL at the majority moment books an in-flight crash as cancelled [forced interleave: success-first]",
      rec_b["status"] == "done" and rec_b["output"]["failed_items"] == 0
      and rec_b["output"].get("cancelled_items") == 1
      and _kill_row.get("error_class") == "cancelled"
      and "quorum already met" in (_kill_row.get("error") or ""),
      f'status={rec_b["status"]} failed_items={rec_b["output"].get("failed_items")} '
      f'cancelled_items={rec_b["output"].get("cancelled_items")} row0={_kill_row.get("error_class")}')

# Negative control on B, so the cancel arm cannot pass for the wrong reason: the
# SAME schedule with an authored drain window (quorum_drain_s) lets the in-flight
# crash child LAND inside the window (it dies at ~1.2 s, ~50x inside the 60 s
# deadline), so the row books failed with its own rc=2 and NOTHING is cancelled.
# If the drain-0 kill ever stops firing, arm B goes red and this arm goes green —
# the pair cannot both drift.
# est-sy342.97: the window is 5 s -> 60 s, and the cost of the raise is ZERO
# wall. The window is held by ONE daemon threading.Timer armed at the quorum
# moment whose callback no-ops the instant every item has resolved (wf.py
# `_arm_drain_once`: `if all(x is not None for x in results): return`), and
# nothing joins it — the wave finalizes and the process exits with the timer
# still pending. So the deadline is a pure ceiling on a cancel that this arm
# never wants, and at 5 s it was a live risk: the crash child self-settles at
# ~1.2 s, a margin of ~4x on a host where the leg's own dwell is being starved,
# and a squeezed window does not fail — it FLIPS the row to `cancelled`, which
# books a quorum kill that never happened and points the reader at arm B.
r = mk("pc2-quorum-drain", [{"id": "f", "type": "agent",
                             "fanout": {"goal": "template", "quorum": 1, "quorum_drain_s": 60,
                                        "items": [{"goal": "CRASHME QSLEEP 1 now"},
                                                 {"goal": "fine task"}]}}])
wf("pc2-quorum-drain")
rec_c = json.loads((r / "nodes" / "f.json").read_text())
_land_row = rec_c["output"]["all_results"][0]
check("quorum:1 with an authored drain window lands the in-flight crash as failed [negative control on the cancel arm]",
      rec_c["status"] == "done" and rec_c["output"]["failed_items"] == 1
      and not rec_c["output"].get("cancelled_items")
      and _land_row.get("error_class") != "cancelled"
      and "rc=2" in (_land_row.get("error") or ""),
      f'status={rec_c["status"]} failed_items={rec_c["output"].get("failed_items")} '
      f'cancelled_items={rec_c["output"].get("cancelled_items")} row0={_land_row.get("error_class")}')

# Forced interleave D (est-sy342.97 item 4): the crash completes BETWEEN the
# scan's alive check and its killpg — the one interleave no schedule can name.
# A's crash is already reaped when the scan runs (nothing is killed); B dwells
# 12 s so the SIGKILL always wins the race; C's window never kills at all. In the
# missed shape the child self-exits with its OWN rc=2 one instant before our
# SIGKILL, the kill still lands (SIGKILL on a zombie succeeds), so
# `_wf_quorum_cancel` rides a child we never killed — and only the classifier's
# `rc == -SIGKILL` conjunct keeps the crash from being laundered into a cancel.
# Nothing on this tree referenced that symbol, so nothing pinned it.
#
# The interleave is BUILT, not timed: the runner is driven in-process (the
# est-sy342.40 shim precedent) with `os.killpg` wrapped — `os` is patched WHERE
# wf USES IT, never `wf.os`, because `import wf` rebinds the shared module. The
# wrapper fires at the kill instant, knocks the child's own crash trigger so it
# exits 2 with its diagnostic prose, watches it settle, and only then performs
# the real kill. The crash child's completion is therefore PROVEN to sit after
# the alive check (the wrapper is called only once the scan decided to kill) and
# before the kill. The success child likewise waits on a file for the crash child
# to report itself parked, so it can never commit against an UNREGISTERED sibling.
#
# Both children go through a test-owned seat in front of the real fake, so no
# marker moves into fake_hermes.py and every leg above keeps its own seat: the
# seat stamps the crash leg's pid, parks it on the knock, and answers the crash
# itself (the reviewed diagnostic prose, exit 2, so the row's tail matches arm
# A's byte-for-byte); every other prompt is EXEC'd through to the untouched fake,
# so the success row and $FAKE_LOG are still the shipped fake's own.
_ARMD = HOME / "arm-d"
if _ARMD.exists():
    shutil.rmtree(_ARMD)
_ARMD.mkdir(parents=True)
_ARMD_PARK, _ARMD_KNOCK = _ARMD / "parked", _ARMD / "knock"
_ARMD_PROOF = _ARMD / "proof.json"
# The seat: crash leg parks -> knocks -> crashes; every other prompt is the real
# fake, verbatim.
(_ARMD / "child.py").write_text(
    "import os, sys, time\n"
    "_a = sys.argv[1:]\n"
    "_q = open(_a[_a.index('--query-file') + 1]).read() if '--query-file' in _a else ''\n"
    "if 'ARMD-CRASH' in _q:\n"
    "    # the park file IS the identity: it carries the crash child's own pid, so\n"
    "    # the kill witness matches on pid, never on a cmdline substring.\n"
    "    open(os.environ['PC2_ARM_D_PARK'], 'w').write(str(os.getpid()))\n"
    "    _t0 = time.time()\n"
    "    while not os.path.exists(os.environ['PC2_ARM_D_KNOCK']) and time.time() - _t0 < 30:\n"
    "        time.sleep(0.01)\n"
    "    print('segfault-ish diagnostic prose, NO json')\n"
    "    sys.exit(2)\n"
    "if 'ARMD-WIN' in _q:\n"
    "    _t0 = time.time()\n"
    "    while not os.path.exists(os.environ['PC2_ARM_D_PARK']) and time.time() - _t0 < 30:\n"
    "        time.sleep(0.01)\n"
    # the seat's tail is the REAL fake, invoked as a program: tests/fake is the
    # sh shim that picks HERMES_WF_PYTHON itself, so handing it to sys.executable
    # would feed shell to a python parser (rc=1, SyntaxError on `exec`).
    "_fake = os.environ['PC2_ARM_D_FAKE']\n"
    "os.execv(_fake, [_fake] + _a)\n")
(_ARMD / "seat").write_text('#!/bin/sh\nexec "${HERMES_WF_PYTHON:-/usr/bin/python3}" '
                            '"' + str(_ARMD / "child.py") + '" "$@"\n')
os.chmod(_ARMD / "seat", 0o755)
(_ARMD / "shim.py").write_text(
    "import json, os, signal, subprocess, sys, time\n"
    "sys.path.insert(0, os.environ['PC2_ARM_D_BUILD'])\n"
    "import wf\n"
    "_proof, _knock = os.environ['PC2_ARM_D_PROOF'], os.environ['PC2_ARM_D_KNOCK']\n"
    "_real_killpg, _log, _marks, _seen = os.killpg, [], [], set()\n"
    "_park_file = os.environ['PC2_ARM_D_PARK']\n"
    "def _park_pid():\n"
    "    try:\n"
    "        with open(_park_file) as f:\n"
    "            return int(f.read().strip())\n"
    "    except (OSError, ValueError):\n"
    "        return None\n"
    "def _flush():\n"
    "    with open(_proof, 'w') as f:\n"
    "        json.dump({'calls': _log, 'marks': _marks}, f)\n"
    "def _stat(pid):\n"
    "    try:\n"
    "        with open('/proc/%d/stat' % pid) as f:\n"
    "            _raw = f.read()\n"
    "    except OSError:\n"
    "        return 'gone'\n"
    "    try:\n"
    "        return _raw.rsplit(') ', 1)[1].split()[0]\n"
    "    except IndexError:\n"
    "        return 'unreadable'\n"
    "def _cmdline(pid):\n"
    "    try:\n"
    "        with open('/proc/%d/cmdline' % pid, 'rb') as f:\n"
    "            return f.read().decode('utf-8', 'replace')\n"
    "    except OSError:\n"
    "        return ''\n"
    "def _handles(target):\n"
    "    # The handle the scan is about to mark lives in the CALLER's frame, so walk\n"
    "    # the stack for any pid-matching handle: a VALUE search, not a name lookup —\n"
    "    # renaming the loop variable must redden the leg, not un-observe it silently.\n"
    "    # Duck-typed on pid+kill so an adopted handle counts exactly like a fresh one.\n"
    "    out, fr = [], sys._getframe(1)\n"
    "    while fr is not None:\n"
    "        for v in list(fr.f_locals.values()):\n"
    "            if getattr(v, 'pid', None) == target and hasattr(v, 'kill'):\n"
    "                out.append(v)\n"
    "        fr = fr.f_back\n"
    "    return out\n"
    "def _watch(h):\n"
    "    # The scan sets `_wf_quorum_cancel` on the statement AFTER the kill returns,\n"
    "    # on THIS thread, so no post-hoc read inside the hook can see it: swap the\n"
    "    # handle for a subclass that logs the setattr as it happens.\n"
    "    if id(h) in _seen:\n"
    "        return\n"
    "    _seen.add(id(h))\n"
    "    def _sa(self, name, value):\n"
    "        if name == '_wf_quorum_cancel':\n"
    "            _marks.append(bool(value))\n"
    "            _flush()\n"
    "        object.__setattr__(self, name, value)\n"
    "    object.__setattr__(h, '__class__', type('ArmDWatched', (type(h),), {'__setattr__': _sa}))\n"
    "def _hook(pgid, sig):\n"
    "    ent = {'pgid': pgid, 'sig': int(sig), 'state_at_entry': _stat(pgid),\n"
    "           'cmd': _cmdline(pgid).replace('\\0', ' ').strip()}\n"
    "    ent['is_parked_crash'] = (pgid == _park_pid())\n"
    "    if (sig == signal.SIGKILL and ent['state_at_entry'] in ('R', 'S', 'D')\n"
    "            and ent['is_parked_crash'] and not os.path.exists(_knock)):\n"
    "        with open(_knock, 'w') as f:\n"
    "            f.write('kill-attempted')\n"
    "        _t0, ent['settled_in_window'] = time.time(), 'timeout'\n"
    "        while time.time() - _t0 < 20:\n"
    "            _st = _stat(pgid)\n"
    "            if _st in ('Z', 'gone'):\n"
    "                ent['settled_in_window'] = _st\n"
    "                break\n"
    "            time.sleep(0.005)\n"
    "        ent['window_s'] = round(time.time() - _t0, 3)\n"
    "    _log.append(ent)\n"
    "    _flush()\n"
    "    if ent['is_parked_crash']:\n"
    "        for _h in _handles(pgid):\n"
    "            _watch(_h)\n"
    "    try:\n"
    "        _real_killpg(pgid, sig)\n"
    "    except OSError as _e:\n"
    "        ent['killpg_raised'] = type(_e).__name__\n"
    "        _flush()\n"
    "        raise\n"
    "os.killpg = _hook\n"
    "try:\n"
    "    wf.main(os.environ['PC2_ARM_D_RUN'])\n"
    "finally:\n"
    "    os.killpg = _real_killpg\n"
    "    _flush()\n")
r_d = mk("pc2-quorum-crash-in-window",
         [{"id": "f", "type": "agent",
           "fanout": {"goal": "template", "quorum": 1,
                      "items": [{"goal": "ARMD-CRASH now"}, {"goal": "ARMD-WIN fine task"}]}}],
         extra={"hermes_bin": str(_ARMD / "seat")})
# A fresh handshake per run: the seat parks on `parked`, the hook knocks `knock`.
for _f in (_ARMD_PARK, _ARMD_KNOCK):
    if _f.exists():
        _f.unlink()
_p_d = subprocess.run([sys.executable, str(_ARMD / "shim.py"), "pc2-quorum-crash-in-window"],
                      env=dict(env, PC2_ARM_D_BUILD=str(BUILD.parent),
                               PC2_ARM_D_RUN="pc2-quorum-crash-in-window",
                               PC2_ARM_D_PROOF=str(_ARMD_PROOF),
                               PC2_ARM_D_PARK=str(_ARMD_PARK), PC2_ARM_D_KNOCK=str(_ARMD_KNOCK),
                               PC2_ARM_D_FAKE=FAKE),
                      capture_output=True, text=True, timeout=180)
rec_d = json.loads((r_d / "nodes" / "f.json").read_text())
_win_row = rec_d["output"]["all_results"][0]
_proof = json.loads(_ARMD_PROOF.read_text()) if _ARMD_PROOF.exists() else {"calls": [], "marks": []}
_killed = [c for c in _proof["calls"]
           if c.get("sig") == 9 and c.get("settled_in_window")]
check("forced interleave: the quorum kill reached a LIVE crash child and its own crash completed "
      "inside the alive-check -> killpg window (setup, not the law under test)",
      _p_d.returncode == 0 and len(_killed) == 1
      and _killed[0]["state_at_entry"] in ("R", "S", "D")
      and _killed[0]["is_parked_crash"]
      and _killed[0]["settled_in_window"] in ("Z", "gone"),
      f"rc={_p_d.returncode} calls={_proof['calls']} out={_p_d.stdout[:120]}")
check("the already-dead child STILL took the quorum mark (`_wf_quorum_cancel`) — the flag rides a "
      "child this kill did not cause (either the SIGKILL hit the zombie, or the silent "
      "Popen.kill fallback no-op'd and the mark landed anyway)",
      _proof["marks"] == [True], f"marks={_proof['marks']} calls={_proof['calls']}")
check("quorum:1 with the crash inside the kill window keeps its own rc=2 [forced interleave: "
      "settle-then-kill; drop the `rc == -SIGKILL` conjunct and ONLY this leg reddens]",
      rec_d["status"] == "done" and rec_d["output"]["failed_items"] == 1
      and not rec_d["output"].get("cancelled_items")
      and _win_row.get("error_class") != "cancelled"
      and "rc=2" in (_win_row.get("error") or ""),
      f'status={rec_d["status"]} failed_items={rec_d["output"].get("failed_items")} '
      f'cancelled_items={rec_d["output"].get("cancelled_items")} row0={_win_row.get("error_class")}'
      f' error={_win_row.get("error")!r}')

# The schedule-invariant law (what the single bet actually wanted): on a
# quorum-slack wave the node commits done with every row kept, and EXACTLY ONE
# loss is booked — as a failure or as a quorum cancel, per which lane settled
# first and per the authored drain policy. The four waves above are the census: A
# kills nothing, B kills a live child, C waits it out, D kills one that had already
# crashed itself.
for _tag, _rec in (("crash-first", rec), ("success-first", rec_b),
                   ("drain-window", rec_c), ("settle-inside-the-kill-window", rec_d)):
    check(f"quorum:1 invariant [{_tag}]: done node, 2 rows, exactly one loss booked",
          _rec["status"] == "done" and len(_rec["output"]["all_results"]) == 2
          and (_rec["output"].get("failed_items") or 0)
          + (_rec["output"].get("cancelled_items") or 0) == 1)

# ---- 4: wait self-yields under the harness deadline ----
src = (BUILD.parent / "__init__.py").read_text()
check("wait self-yields at a segment below the harness deadline", "seg = min(cap, 330)" in src and "self-yield" in src)
sch = json.loads(json.dumps(__import__("importlib").import_module("__init__").WORKFLOW_SCHEMA))
check("schema documents the self-yield contract", "self-yield" in sch["parameters"]["properties"]["timeout"]["description"].lower())

# functional: REAL wf runner (wf.py subprocess) with a slow child (fake SLEEP) ->
# wait must block to its cap and return a clean status + "wait again" note.
r = mk("pc2-wait", [{"id": "a", "type": "agent", "goal": "SLEEP 30 slow task"}])
runner = subprocess.Popen([sys.executable, str(BUILD.parent / "wf.py"), "run", "pc2-wait"],
                          env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
time.sleep(1.5)  # let it claim the node and spawn the child
door = __import__("importlib").import_module("__init__")
t0 = time.time()
res = door.act_wait({"run_id": "pc2-wait", "timeout": 3})
dt = time.time() - t0
runner.kill()
check("wait blocks while the real runner is live", isinstance(res, dict) and "status" in res and dt >= 2.5, str(res)[:120] + f" dt={dt:.1f}")
check("wait note tells the parent to call again", "wait again" in (res.get("note") or ""), str(res)[:160])

print(f"\n{'ALL PASS' if not fails else f'{fails} FAILED'}")
sys.exit(1 if fails else 0)
