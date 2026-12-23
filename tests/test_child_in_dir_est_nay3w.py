#!/usr/bin/env python3
"""est-nay3w — a managed child's shell must start in its OWN node directory.

Measured on a local seat 2026-12-20/21 (hermes-workflows 2.8.1): a managed
workflow child's first `pwd` read the seat's work/ directory, not
<run>/work/<node>. The runner pinned Popen cwd, $TERMINAL_CWD and the prompt
line, yet the child CLI's own dotenv reload re-applies config.yaml's
terminal.cwd over the inherited $TERMINAL_CWD
(hermes_cli/env_loader._reapply_terminal_config_bridge restores the config
value onto os.environ for the env=None path), so session.create carried the
seat work dir and the gateway worker's terminal ran there. The CLI's documented
`--in DIR` re-pins the launch dir AFTER that reload (main_resume_args
.apply_in_dir: chdir + $TERMINAL_CWD) — measured: with `--in <dir>` the managed
child's `pwd` printed <dir>.

Contracts proved here (private temp HOME, tests/fake_hermes.py as the child CLI;
no live gateway, no listeners):
  A. help advertises `--in` -> every child argv carries `--in <wd>` where <wd>
     is that child's own <run>/work/<node>, equal to its process cwd and its
     $TERMINAL_CWD;
  B. help does NOT advertise it -> no flag, argv byte-identical to baseline;
  C. probe death (non-zero help) -> no flag, the spawn still runs to done
     (fail OPEN: an old CLI would exit 2 on the flag, a refused spawn is worse
     than today's cwd parity);
  D. near-miss table (`--in-dir` plus the word in prose, no exact token) -> no
     flag: the check is exact-token, never a substring;
  E. combined with --managed (FAKE_MANAGED_CAP=1) both flags ride one argv and
     --in still names the child's own dir;
  F. the runner's `dispatch.plan` event names the decision (in_dir=capable |
     absent | error) and the work_dir it pinned.
"""
import json
import os
import stat
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tests"))
from wf_caller_scrub import scrub_caller_identity  # noqa: E402

scrub_caller_identity()
FAILS = []


def check(name, cond, detail=None):
    print(("PASS " if cond else "FAIL ") + name + ("" if cond else "  ::  " + str(detail)[:500]))
    if not cond:
        FAILS.append(name)


# The fake child appends one JSON line {argv, cwd, terminal_cwd} to FAKE_LOG, then commits.
FAKE = r'''#!/usr/bin/env python3
import json, os, sys
args = sys.argv[1:]
if args[:2] == ["chat", "--help"]:
    if os.environ.get("IN_CAP") == "1":
        print("  --in DIR                change into DIR before starting or resuming")
    if os.environ.get("MANAGED_CAP") == "1":
        print("  --managed               run this turn in a managed out-of-process worker")
    if os.environ.get("NEARLINE") == "1":
        print("  --in-dir DIR            unrelated option")
        print("  Notes: the in-dir switch is discussed in the docs.")
    if os.environ.get("PROBE_FAIL") == "1":
        sys.exit(3)
    sys.exit(0)
with open(os.environ["FAKE_LOG"], "a") as f:
    f.write(json.dumps({"argv": args, "cwd": os.getcwd(),
                        "terminal_cwd": os.environ.get("TERMINAL_CWD")}) + "\n")
print("progress line", flush=True)
print("```json\n" + json.dumps({"result": "ok"}) + "\n```")
'''

SOLO = {"name": "s", "nodes": [{"id": "recon", "type": "agent", "goal": "do it"}]}


def run_graph(tmp, name, graph, extra_env=None):
    home = tmp / "home"
    home.mkdir(parents=True, exist_ok=True)
    fake_bin = tmp / "fake-hermes"
    fake_bin.write_text(FAKE)
    fake_bin.chmod(fake_bin.stat().st_mode | stat.S_IEXEC | stat.S_IXGRP | stat.S_IXOTH)
    run = home / "workflows" / name
    (run / "nodes").mkdir(parents=True)
    (run / "gates").mkdir()
    (run / "graph.json").write_text(json.dumps(graph))
    (run / "run.json").write_text(json.dumps({"hermes_bin": str(fake_bin), "concurrency": 4}))
    fake_log = tmp / (name + ".fake.log")
    env = dict(os.environ, HERMES_HOME=str(home), WF_RUNS_ROOT=str(home / "workflows"),
               FAKE_LOG=str(fake_log))
    env.pop("HERMES_WRITE_SAFE_ROOT", None)
    env.pop("TERMINAL_CWD", None)
    env.pop("WORKFLOW_CHILD_MANAGED", None)
    env.update(extra_env or {})
    p = subprocess.run([sys.executable, str(ROOT / "wf.py"), "run", name],
                       env=env, text=True, capture_output=True, timeout=120, cwd=str(tmp))
    out = p.stdout + p.stderr
    check(f"{name}: lifecycle WORKFLOW_DONE", "WORKFLOW_DONE" in out and p.returncode == 0, out[:300])
    seen = [json.loads(l) for l in fake_log.read_text().splitlines() if l.strip()] \
        if fake_log.exists() else []
    events = []
    ev = run / "events.jsonl"
    if ev.exists():
        for line in ev.read_text().splitlines():
            try:
                events.append(json.loads(line))
            except ValueError:
                pass
    return run, seen, events


def in_value(argv):
    """`--in`'s value from a child argv, or None."""
    if "--in" not in argv:
        return None
    i = argv.index("--in")
    return argv[i + 1] if i + 1 < len(argv) else None


def main():
    # ---------------- A: capable -> --in <child's own wd> ----------------
    with tempfile.TemporaryDirectory(prefix="indir-cap-") as t:
        run, seen, events = run_graph(Path(t), "cap", dict(SOLO, name="cap"), {"IN_CAP": "1"})
        check("A one child spawned", len(seen) == 1, seen)
        c = seen[0] if seen else {}
        want = str((run / "work" / "recon").resolve())
        check("A argv carries --in with the child's own node dir", in_value(c.get("argv", [])) == want,
              (c.get("argv"), want))
        check("A --in value == the child's process cwd", in_value(c.get("argv", [])) == c.get("cwd"), c)
        check("A --in value == TERMINAL_CWD", in_value(c.get("argv", [])) == c.get("terminal_cwd"), c)
        plans = [e for e in events if e.get("event") == "dispatch.plan" and e.get("node") == "recon"]
        check("F dispatch.plan names in_dir=capable and the work_dir",
              any(e.get("in_dir") == "capable" and e.get("work_dir") == want for e in plans), plans)

    # ---------------- B: absent -> no flag, argv baseline ----------------
    with tempfile.TemporaryDirectory(prefix="indir-abs-") as t:
        _run, seen, events = run_graph(Path(t), "abs", dict(SOLO, name="abs"), {})
        check("B one child spawned", len(seen) == 1, seen)
        c = seen[0] if seen else {}
        check("B no --in on a CLI whose help lacks it", in_value(c.get("argv", [])) is None, c.get("argv"))
        plans = [e for e in events if e.get("event") == "dispatch.plan" and e.get("node") == "recon"]
        check("F dispatch.plan names in_dir=absent", any(e.get("in_dir") == "absent" for e in plans), plans)

    # ---------------- C: probe death -> no flag, spawn still done (fail open) ----------------
    with tempfile.TemporaryDirectory(prefix="indir-death-") as t:
        _run, seen, events = run_graph(Path(t), "death", dict(SOLO, name="death"),
                                       {"IN_CAP": "1", "PROBE_FAIL": "1"})
        check("C spawn still completed (fail OPEN)", len(seen) == 1, seen)
        c = seen[0] if seen else {}
        check("C no --in when the help probe died", in_value(c.get("argv", [])) is None, c.get("argv"))
        plans = [e for e in events if e.get("event") == "dispatch.plan" and e.get("node") == "recon"]
        check("F dispatch.plan names in_dir=error on probe death",
              any(e.get("in_dir") == "error" for e in plans), plans)

    # ---------------- D: near-miss table -> no flag (exact token only) ----------------
    with tempfile.TemporaryDirectory(prefix="indir-near-") as t:
        _run, seen, _events = run_graph(Path(t), "near", dict(SOLO, name="near"), {"NEARLINE": "1"})
        check("D one child spawned", len(seen) == 1, seen)
        c = seen[0] if seen else {}
        check("D near-miss table carries no --in flag", in_value(c.get("argv", [])) is None, c.get("argv"))

    # ---------------- E: both flags on one argv ----------------
    with tempfile.TemporaryDirectory(prefix="indir-both-") as t:
        run, seen, _events = run_graph(Path(t), "both", dict(SOLO, name="both"),
                                       {"IN_CAP": "1", "MANAGED_CAP": "1",
                                        "WORKFLOW_CHILD_MANAGED": "1"})
        check("E one child spawned", len(seen) == 1, seen)
        c = seen[0] if seen else {}
        argv = c.get("argv", [])
        want = str((run / "work" / "recon").resolve())
        check("E --managed still rides the argv", "--managed" in argv, argv)
        check("E --in still names the child's own dir beside --managed", in_value(argv) == want, argv)

    if FAILS:
        print("\nFAILED: " + ", ".join(FAILS))
        sys.exit(1)
    print("\nALL PASS")


if __name__ == "__main__":
    main()
