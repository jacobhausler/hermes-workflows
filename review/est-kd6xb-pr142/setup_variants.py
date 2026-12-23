#!/usr/bin/env python3
"""Create per-variant worktrees at head cebfaf05 with one hand mutation or one 2 s stall."""
import subprocess, pathlib, sys

HEAD = "cebfaf05209b320522abc4ac6d2df349166fb7e5"
BASE = pathlib.Path("/home/hermes/.hermes/workflows/20261223-085807-living48-release-292/work/timing_review")
REPO = BASE / "repo"
VAR = BASE / "var"
VAR.mkdir(exist_ok=True)

def wt(name):
    p = VAR / name
    if p.exists():
        subprocess.run(["git", "-C", str(REPO), "worktree", "remove", "--force", str(p)], check=False)
        subprocess.run(["rm", "-rf", str(p)], check=False)
    subprocess.run(["git", "-C", str(REPO), "worktree", "add", "--detach", str(p), HEAD], check=True, capture_output=True)
    return p

def sub(p, old, new):
    s = p.read_text()
    assert s.count(old) == 1, (p, s.count(old), old[:60])
    p.write_text(s.replace(old, new, 1))

# 1 R19 mutant: consume_markers ignores restart.request
p = wt("r19_mut")
sub(p / "wf.py",
    '        if (run / "restart.request").exists():\n            g2 = jload(run / "graph.json")',
    '        if False and (run / "restart.request").exists():\n            g2 = jload(run / "graph.json")')

# 2 R19 stall: slow machine on the door side of the critical seam (+2 s before act_amend)
p = wt("r19_stall")
sub(p / "tests/test_terminal_handoff_boundary_r19.py",
    '    res = door.act_amend({"run_id": run.name, "graph": new})',
    '    time.sleep(2)  # REVIEW STALL: slow machine on the door side of the critical seam\n    res = door.act_amend({"run_id": run.name, "graph": new})')

# 3 C1 mutant: extension ratio 50% -> 25%
p = wt("c1_mut")
sub(p / "wf.py",
    '                extra_s = round(timeout_s * 0.5) or 1\n                _ext_basis = "log" if _log_recent(lp, log_created) else "session"',
    '                extra_s = round(timeout_s * 0.25) or 1\n                _ext_basis = "log" if _log_recent(lp, log_created) else "session"')

# 4 C1 stall: +2 s child startup (fake writes its early log after a slow interpreter start)
p = wt("c1_stall")
sub(p / "tests/fake_hermes.py",
    'import sys, os, json, time\n\nargs = sys.argv[1:]',
    'import sys, os, json, time\n\nif os.environ.get("FAKE_STARTUP_STALL_S"):\n    time.sleep(float(os.environ["FAKE_STARTUP_STALL_S"]))\n\nargs = sys.argv[1:]')

# 5 poll C4 mutant: fold cycle never publishes
p = wt("poll_mut")
sub(p / "wf.py",
    '        if val is not None:\n            with _CUE_LOCK:\n                _CUE_PUBLISHED[key] = val',
    '        if False and val is not None:\n            with _CUE_LOCK:\n                _CUE_PUBLISHED[key] = val')

# 6 poll C4 stall: +2 s slow release right after rollback, before the re-stamp
p = wt("poll_stall")
sub(p / "tests/test_poll_storm_bound_40zxg17.py",
    '        writer.rollback()                     # the writer lets go\n',
    '        writer.rollback()                     # the writer lets go\n        time.sleep(2)                         # REVIEW STALL: slow lock release\n')

# 7 wallkill R3 mutant: no-delta window not paid (waited_s -> 0)
p = wt("wk_mut")
sub(p / "wf.py",
    '    deadline = t0 + _owner_turn_proof_s(meta)',
    '    deadline = t0  # REVIEW MUTANT: pay no proof window')

# 8 wallkill R3 stall: +2 s driver/harness overhead after the engine work, R3 only
p = wt("wk_stall")
sub(p / "tests/test_wallkill_owner_turn_sy3425.py",
    '        out = wf._bounded_retry(meta, rec, respawn, "node",\n                                {"node": "w", "index": None}, node=node or {"id": "w"})\n    return out, calls, meta, r',
    '        out = wf._bounded_retry(meta, rec, respawn, "node",\n                                {"node": "w", "index": None}, node=node or {"id": "w"})\n        if tag == "r3":\n            time.sleep(2)  # REVIEW STALL: slow machine overhead in the R3 driver wall\n    return out, calls, meta, r')

# 9 sched legK mutant: settle of a skip-anchored rework face disabled
p = wt("sc_mut")
sub(p / "wf.py",
    '            if st_t == "skipped" and _h is not None:\n',
    '            if False and st_t == "skipped" and _h is not None:\n')

# 10 sched legK stall: +2 s settle stall, legK run only
p = wt("sc_stall")
sub(p / "tests/test_sched_live_before_record_sy342_29.py",
    '_spec_wf.loader.exec_module(wf)\nWFC = wf.wfcommon\n',
    '_spec_wf.loader.exec_module(wf)\n'
    '_orig_rework_settle_review = wf._rework_settle\n'
    'def _stalled_rework_settle(run, *a, **kw):\n'
    '    if "face_stuck_57" in str(run):\n'
    '        time.sleep(2)  # REVIEW STALL: slow machine at the settle critical point\n'
    '    return _orig_rework_settle_review(run, *a, **kw)\n'
    'wf._rework_settle = _stalled_rework_settle\n'
    'WFC = wf.wfcommon\n')

print("variants ready")
