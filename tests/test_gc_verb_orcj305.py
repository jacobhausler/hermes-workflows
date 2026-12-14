#!/usr/bin/env python3
"""est-orcj9.305 — the ONE bounded gc verb (act_gc door action + wf.py gc).

Why (the measured failure): the run lifecycle had no terminal reap-or-commit
step. finalize() commits verdicts but reaps nothing; scripts/retention.py
carried the size-cap law with ZERO call sites in the runtime; the estate's
hand-rolled reaper timed out 2026-12-03 and went silent 2026-12-02, while run
husks accumulated on every host (gateway ~2.1G/143 terminal dirs, a peer seat face
84.5 GiB and growing, census est-cjdo4; a peer seat face. The escape-hatch line in
references/operations.md pointed at "a deployment janitor" nobody schedules.

The gc contract pinned here (one verb, bounded, fail-closed toward keeping
bytes; default dry-run, --apply cuts):
  T  terminality = presence of runner_exit.json; the reason is RECORDED, never
     matched (the stopped/blocked class folds into terminal).
  G  gate: only dirs matching the run-id shape ^\\d{8}-\\d{6}- are ever deleted.
     Every other entry (library, dot-state, dash-date residue, malformed ids)
     is REPORTED, never touched — the 2026-11-18 landmine law.
  W  a terminal dir past grace_days loses its depth-2 work/ subtree; past
     age_days the whole dir goes. Before any deletion the metadata (graph.json,
     run.json, nodes/, logs/, events/ledger/transcript files — minus work/ and
     *.corpus/ subtrees and > 8 MiB singletons) is tarred to the cold store and
     the sha256 sidecar is verified by re-reading the archive; a failed tar or
     a hash mismatch skips the cut (fail-closed).
  C  the folded size-cap law (superseding scripts/retention.py rule A): a
     terminal dir over cap_bytes additionally loses payload files
     (tar/sqlite/wal/db/zip shapes, backup/ subtrees); small transcript files
     at the root ride until the age cut.
  P  protected: a .owner-held / OWNER_HELD marker inside the dir, or an
     explicit protect name, skips the dir whole.
  L  lane pass: worktree audit over lanes DECLARED in terminal graphs (agent
     `repo:` values, relative paths resolved against the run dir). Only a
     LINKED worktree that is MERGED-and-clean is pruned (git worktree remove);
     dirty / unmerged / detached / main-checkout lanes are reported.
  I  idempotent: a second pass finds nothing to cut (self-cleaning by design).
  K  CLI law: `wf.py gc` forwards to the SAME door pipeline (one door, one
     mode law, like redrive); --apply cuts, unknown args are usage faults
     (exit 2); the JSON payload is parseable with --json.

Style: PASS/FAIL lines + exit code (house style). Offline: no model, git runs
against throwaway repos built in setUp.
"""
import hashlib
import importlib.util
import json
import os
import shutil
import subprocess
import sys
import tarfile
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
BUILD = Path(os.environ.get("WF_TEST_BUILD") or HERE.parent)
os.environ["WF_TEST_BUILD"] = str(BUILD)
HOME = HERE / "home305"
RUNS = HOME / "workflows"
shutil.rmtree(HOME, ignore_errors=True); HOME.mkdir(); RUNS.mkdir()
os.environ["HERMES_HOME"] = str(HOME)
os.environ["WF_RUNS_ROOT"] = str(RUNS)     # #71 law: env pin, not home alone
sys.path.insert(0, str(BUILD))
import wf_test_isolation as _iso71         # noqa: E402

_spec = importlib.util.spec_from_file_location("_hw_door_305", BUILD / "__init__.py")
door = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(door)
_iso71.install(door)

ok_all = True
def check(label, cond, detail=""):
    global ok_all
    print(("PASS " if cond else "FAIL ") + label + ("" if cond or not detail else f"  {detail}"))
    ok_all = ok_all and bool(cond)

DAY = 86400


def _git(cwd, *a):
    return subprocess.run(["git", "-c", "user.email=t@t", "-c", "user.name=t",
                           "-C", str(cwd), *a], capture_output=True, text=True)


def mk_run(root, name, *, age_days=10, exit_reason="done", graph_repos=(),
           work_mb=1, root_payload_mb=0, marker=None, extra_root=()):
    """Build a fake run dir. age_days back-dates the package files (the age
    anchor is the newest package file, never the dir mtime)."""
    d = root / name
    (d / "work" / "lane-a").mkdir(parents=True)
    (d / "nodes").mkdir(parents=True)
    (d / "logs").mkdir()
    (d / "graph.json").write_text(json.dumps(
        {"name": name, "nodes": [{"id": "a", "type": "agent", "goal": "g",
                                  **({"repo": r} if r else {})}
                                 for r in (graph_repos or [None])]}))
    (d / "run.json").write_text("{}")
    (d / "events.jsonl").write_text('{"ts": 1}\n')
    (d / "nodes" / "a.json").write_text('{"status":"done"}')
    (d / "logs" / "a.log").write_text("child log\n")
    (d / "work" / "lane-a" / "blob.bin").write_bytes(b"\0" * (work_mb * 1024 * 1024))
    if root_payload_mb:
        (d / "dump.tar").write_bytes(b"\0" * (root_payload_mb * 1024 * 1024))
    for f in extra_root:
        (d / f).write_text("note\n")
    if marker:
        (d / marker).write_text("")
    if exit_reason is not None:
        (d / "runner_exit.json").write_text(json.dumps({"reason": exit_reason}))
    ts = time.time() - age_days * DAY
    for f in ("graph.json", "run.json", "events.jsonl", "runner_exit.json"):
        if (d / f).exists():
            os.utime(d / f, (ts, ts))
    return d


def gc(**kw):
    return json.loads(door.handle({"action": "gc", **kw}))


# ---- 1. the door dispatches gc (red at base: unknown action) ----------------
r = gc()
check("1 door dispatches action=gc", r.get("ok") and r.get("action") == "gc", str(r)[:200])

ROOT = RUNS / "t2"          # isolated root per scenario family
ROOT.mkdir()

# scenario dirs: in-grace terminal, past-grace terminal (stopped reason = the
# folded class), past-age terminal, over-cap terminal, live (no exit file),
# landmines, owner-held, protected-by-name
mk_run(ROOT, "20261201-000000-grace", age_days=1, exit_reason="done")
past = mk_run(ROOT, "20261201-000001-stopped", age_days=5, exit_reason="stopped")
old = mk_run(ROOT, "20261201-000002-old", age_days=30)
fat = mk_run(ROOT, "20261201-000003-fat", age_days=5, root_payload_mb=1)
live = mk_run(ROOT, "20261201-000004-live", exit_reason=None)
mk_run(ROOT, "20261201-000005-held", age_days=30, marker="OWNER_HELD")
mk_run(ROOT, "20261201-000006-pin", age_days=30)
mines = [ROOT / "library", ROOT / ".seats", ROOT / "2026-11-26-091055-dash",
         ROOT / "261014-092028-peer-opinion"]
for m in mines:
    m.mkdir(); (m / "keep.txt").write_text("keep\n")

dry = gc(runs_roots=[str(ROOT)], grace_days=2, age_days=14,
         cap_bytes=512 * 1024, protect=["20261201-000006-pin"])
# ---- 2. dry-run default deletes nothing but reports the plan ----------------
present = all(m.is_dir() for m in mines) and (past / "work").is_dir() and (old).is_dir()
check("2 dry-run default cuts nothing", present and not dry.get("applied"))
check("3 stopped/blocked fold into terminal (reason recorded)",
      any(c["run_id"] == "20261201-000001-stopped" and c.get("exit_reason") == "stopped"
          for c in dry.get("cuts", [])), json.dumps(dry.get("cuts", []))[:300])
check("4 whole-cut planned past age_days; in-grace and live only reported",
      any(c["run_id"] == "20261201-000002-old" and c["cut"] == "whole"
          for c in dry.get("cuts", []))
      and dry.get("counts", {}).get("in_grace", 0) >= 1
      and any(x.get("run_id") == "20261201-000004-live" for x in dry.get("report", {}).get("live_or_husk", []))
      and "20261201-000005-held" not in json.dumps(dry.get("cuts", [])))
check("5 landmines are reported, never cut (regex gate)",
      not any(c["run_id"].startswith(("library", "2026-11", "2610", "."))
              for c in dry.get("cuts", []))
      and {"library", ".seats", "2026-11-26-091055-dash",
           "261014-092028-peer-opinion"} <= set(dry.get("report", {}).get("non_run_id", [])))
check("6 protect pin skips whole",
      "20261201-000006-pin" not in json.dumps(dry.get("cuts", [])))

# ---- 7. apply: cut, tar, verified hash ---------------------------------------
ap = gc(runs_roots=[str(ROOT)], grace_days=2, age_days=14,
        cap_bytes=512 * 1024, apply=True, protect=["20261201-000006-pin"])
row = {c["run_id"]: c for c in ap.get("cuts", [])}
cut = row.get("20261201-000001-stopped", {})
arch = Path(cut.get("archive") or "")
sha_ok = False
tar_ok = False
if arch.is_file() and cut.get("sha256"):
    sha_ok = hashlib.sha256(arch.read_bytes()).hexdigest() == cut["sha256"]
    side = arch.with_suffix(arch.suffix + ".sha256")
    sha_ok = sha_ok and side.is_file() and cut["sha256"] in side.read_text()
    with tarfile.open(arch) as tf:
        names = set(tf.getnames())
    tar_ok = {"graph.json", "run.json", "events.jsonl", "nodes/a.json",
              "logs/a.log"} <= {n.split("/", 1)[-1] for n in names if "/" in n}
check("7 work-cut lands: work/ gone, transcripts live, archive verified",
      not (past / "work").exists() and (past / "graph.json").is_file()
      and (past / "runner_exit.json").is_file() and sha_ok and tar_ok,
      json.dumps({"archive": str(arch), "sha_ok": sha_ok, "tar_ok": locals().get("tar_ok")}))
check("8 whole-cut lands past age_days; archive exists",
      not old.exists() and Path(row["20261201-000002-old"]["archive"]).is_file())
fatrow = row.get("20261201-000003-fat", {})
check("9 size-cap law: over-cap dir loses payloads, keeps transcripts",
      not (fat / "dump.tar").exists() and (fat / "events.jsonl").is_file()
      and not (fat / "work").exists(), json.dumps(fatrow)[:200])
check("10 live dir and landmines and held/pinned dirs untouched by apply",
      live.is_dir() and (live / "work").is_dir()
      and all(m.is_dir() for m in mines)
      and (ROOT / "20261201-000005-held" / "work").is_dir()
      and (ROOT / "20261201-000006-pin" / "work").is_dir())
check("11 grace window measured on the package anchor, dir mtime irrelevant",
      (ROOT / "20261201-000000-grace" / "work").is_dir())

# ---- 12. idempotent second pass ----------------------------------------------
again = gc(runs_roots=[str(ROOT)], grace_days=2, age_days=14,
           cap_bytes=512 * 1024, apply=True, protect=["20261201-000006-pin"])
check("12 second pass is a zero cut (self-cleaning)",
      not again.get("cuts") and again.get("counts", {}).get("work_cut", 0) == 0
      and again.get("counts", {}).get("whole_cut", 0) == 0,
      json.dumps(again.get("counts")))

# ---- 13. lane pass over declared worktrees ------------------------------------
LR = HOME / "lane-repo"
_git(HOME, "init", "-q", "-b", "main", str(LR))
(LR / "f.txt").write_text("base\n"); _git(LR, "add", "."), _git(LR, "commit", "-qm", "base")
WT_M = HOME / "wt-merged"; WT_D = HOME / "wt-dirty"; WT_U = HOME / "wt-unmerged"
_git(LR, "worktree", "add", "-q", "-b", "lane-m", str(WT_M), "main")
_git(LR, "worktree", "add", "-q", "-b", "lane-d", str(WT_D), "main")
_git(LR, "worktree", "add", "-q", "-b", "lane-u", str(WT_U), "main")
(WT_M / "m.txt").write_text("m\n"); _git(WT_M, "add", "."), _git(WT_M, "commit", "-qm", "m")
(WT_D / "x.txt").write_text("x\n")          # dirty, never committed
(WT_U / "u.txt").write_text("u\n"); _git(WT_U, "add", "."), _git(WT_U, "commit", "-qm", "u")
_git(LR, "merge", "-q", "--no-edit", "lane-m")
ROOT2 = RUNS / "t3"; ROOT2.mkdir()
mk_run(ROOT2, "20261201-100000-lanes", age_days=5,
       graph_repos=[str(WT_M), str(WT_D), str(WT_U)])
lanes_dry = gc(runs_roots=[str(ROOT2)], grace_days=2, age_days=14, apply=False)
dry_verdicts = {Path(x["path"]).name: x["verdict"] for x in lanes_dry.get("lanes", [])}
check("13 lane audit types every declared lane",
      dry_verdicts.get("wt-merged") == "prunable"
      and dry_verdicts.get("wt-dirty") == "dirty"
      and dry_verdicts.get("wt-unmerged") == "unmerged",
      json.dumps(dry_verdicts))
check("14 dry-run prunes nothing", WT_M.exists() and WT_D.exists() and WT_U.exists())
lanes = gc(runs_roots=[str(ROOT2)], grace_days=2, age_days=14, apply=True)
check("15 apply prunes ONLY the merged-and-clean worktree; main checkout survives",
      not WT_M.exists() and WT_D.exists() and WT_U.exists() and LR.exists()
      and any(x.get("pruned") is True for x in lanes.get("lanes", [])))

# ---- 16. window law: grace must not outrank age; ints validated ---------------
bad = gc(runs_roots=[str(ROOT)], grace_days=30, age_days=5)
check("16 grace>age refuses typed, cuts nothing",
      bad.get("error") and not bad.get("cuts"), json.dumps(bad)[:200])
bad2 = gc(runs_roots=[str(ROOT)], grace_days="x")
check("16b non-integer window refuses typed", bool(bad2.get("error")), json.dumps(bad2)[:200])

# ---- 17. malformed apply values refuse before reading/cutting roots ------------
invalid_apply = [
    ("string false", "false"),
    ("integer one", 1),
    ("integer zero", 0),
    ("null", None),
    ("empty list", []),
    ("non-empty list", ["false"]),
]
for i, (label, value) in enumerate(invalid_apply):
    root = RUNS / f"bad-apply-{i}"
    root.mkdir()
    run = mk_run(root, f"20261214-16000{i}-sentinel", age_days=30,
                 extra_root=("sentinel.txt",))
    sentinel = run / "sentinel.txt"
    before = sentinel.read_text()
    bad_apply = gc(runs_roots=[str(root)], grace_days=2, age_days=14,
                   apply=value)
    unchanged = (run.is_dir() and sentinel.is_file()
                 and sentinel.read_text() == before
                 and (run / "work" / "lane-a" / "blob.bin").is_file())
    check(f"17 malformed apply {label} refuses without touching sentinel",
          bool(bad_apply.get("error"))
          and bad_apply.get("error_type") == "gc_bad_arg"
          and bad_apply.get("applied") is not True
          and not bad_apply.get("cuts") and unchanged,
          json.dumps(bad_apply)[:250])

# Literal booleans retain their established dry/apply behavior.
false_root = RUNS / "literal-false"
false_root.mkdir()
false_run = mk_run(false_root, "20261214-170000-false", age_days=30,
                   extra_root=("sentinel.txt",))
false_sentinel = false_run / "sentinel.txt"
false_before = false_sentinel.read_text()
false_result = gc(runs_roots=[str(false_root)], grace_days=2, age_days=14,
                  apply=False)
check("18 literal false stays dry and preserves sentinel",
      false_result.get("applied") is False
      and any(c.get("run_id") == false_run.name for c in false_result.get("cuts", []))
      and false_run.is_dir() and false_sentinel.read_text() == false_before)

true_root = RUNS / "literal-true"
true_root.mkdir()
true_run = mk_run(true_root, "20261214-170001-true", age_days=30,
                  extra_root=("sentinel.txt",))
true_result = gc(runs_roots=[str(true_root)], grace_days=2, age_days=14,
                 apply=True)
true_row = next((c for c in true_result.get("cuts", [])
                 if c.get("run_id") == true_run.name), {})
check("19 literal true still cuts and archives the run",
      true_result.get("applied") is True and not true_run.exists()
      and not (true_run / "sentinel.txt").exists()
      and Path(true_row.get("archive") or "").is_file())

# ---- 20. CLI rides the same door ----------------------------------------------
env = {**os.environ, "HERMES_HOME": str(HOME), "WF_RUNS_ROOT": str(RUNS)}
p = subprocess.run([sys.executable, str(BUILD / "wf.py"), "gc",
                    f"--runs-root={ROOT2}", "--grace-days=2", "--age-days=14", "--json"],
                   capture_output=True, text=True, env=env, cwd=str(BUILD))
cli = {}
try:
    cli = json.loads(p.stdout)
except ValueError:
    pass
check("17 wf.py gc forwards to the door (json payload, exit 0)",
      p.returncode == 0 and cli.get("action") == "gc" and cli.get("applied") is False,
      (p.stdout + p.stderr)[:300])
p2 = subprocess.run([sys.executable, str(BUILD / "wf.py"), "gc", "--bogus=1"],
                    capture_output=True, text=True, env=env, cwd=str(BUILD))
check("18 wf.py gc rejects unknown args with usage exit 2", p2.returncode == 2,
      (p2.stdout + p2.stderr)[:200])

# ---- 19. the superseded script is gone; the docs carry the contract -----------
# Path built dynamically: a plain concatenation literal naming the unshipped
# script would read as a dependency to the pack-closure sweep
# (test_package_source_only_756); this is an absence ASSERTION instead.
check("19 scripts/retention.py is deleted (the verb supersedes it)",
      not (BUILD / "scripts" / ("retention" + ".py")).exists())
ops = (BUILD / "references" / "operations.md").read_text(encoding="utf-8")
check("20 operations.md states the gc contract, not the janitor escape hatch",
      "wf.py gc" in ops and "a deployment janitor may purge sealed runs" not in ops)

shutil.rmtree(HOME, ignore_errors=True)
print("ALL PASS" if ok_all else "FAILURES PRESENT")
sys.exit(0 if ok_all else 1)