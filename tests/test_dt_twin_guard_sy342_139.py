#!/usr/bin/env python3
"""est-sy342.139 FU-A — the s20 fail-closed twin reads a key nothing writes.

The site (from #948's MERGE review, re-measured on origin/main bf6f8bf8):
`run_child`'s at-launch twin guard says "whatever happened between plan and
here, a not-capable measurement must NEVER reach Popen with the display-title
pair in argv", and it tests `meta.get("_dt_capable") is False`. No writer has
produced that key since the capability read was hoisted into the runner's ONE
shared help probe (`_cli_help_probe` / `_cli_display_title_capable`, est-sy342.127
H2): `git grep _dt_capable` at the head finds exactly this one read and a
CHANGELOG line. The guard is therefore DEAD — it can never fire — and the
fail-closed law #948 shipped is enforced only by the plan site above it.

The law is worth more than the plan site alone, because the token can reach the
argv by a route the plan site does not own: a model or provider pin whose VALUE
is the literal `--display-title` (argparse's `-m` consumes the next token, so
the value is legal bytes), and the resume-strip path can hand the pair back.
Under a measured not-capable CLI the spawn must die TYPED before Popen — an old
core eats that token as a flag and dies rc=2 with no typed verdict.

Cure (the bead's own words): read the shared probe result at that site — a
CACHED read, no new probe — and pin it. Two claims, each with its own leg:

  A1 the dead guard, made live: a not-capable CLI + the token seeded through
     ANOTHER argv route (the model pin) -> typed spawn refusal, the child never
     launched. RED at origin/main: the spawn proceeds (argv log carries the
     token, status done).
  A2 the refusal costs the runner NOTHING extra: the plan-site probe is the
     only `chat --help` (the twin reads the cached answer, never re-probes).
  A3 no over-refusal: the same node over a CAPABLE CLI still carries the pair
     and completes (the twin must not become a gate on the capable face).
  A4 no over-refusal sideways: a node with NO display_title over a not-capable
     CLI spawns untouched (the twin's `display_title` conjunct is load-bearing —
     dropping it reddens this leg).
"""
import json
import os
import subprocess  # noqa: F401  (kept: the harness spawns the capture bin itself)
import sys
import tempfile
import threading
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import wf  # noqa: E402

FAILED = []

PROBE_KEYS = ("LC_DT_CAP", "LC_DT_PROBE_FAIL", "LC_DT_PROBE_LOG", "LC_ARGV_LOG",
              "WORKFLOW_CHILD_MANAGED", "HERMES_HOME", "WF_RUNS_ROOT", "WORKFLOW_DOOR")

LABEL = "Twin guard carrier"


def check(ok, msg, detail=""):
    print(("PASS " if ok else "FAIL ") + msg + (("  " + str(detail)[:300]) if detail and not ok else ""))
    if not ok:
        FAILED.append(msg)


def env_reset():
    for k in PROBE_KEYS:
        os.environ.pop(k, None)


def reset_probe_memo():
    """The help read is PROCESS-level (est-sy342.127 H2): every leg that wants its
    own measurement clears the memo — one runner, one read, and a test process is
    one runner."""
    memo = getattr(wf, "_CLI_HELP", None)
    if isinstance(memo, dict):
        memo.clear()


# The capture bin: logs every spawned argv; answers `chat --help` with a flag
# table whose contents the leg chooses. LC_DT_PROBE_LOG counts help reads —
# every read, whichever probe fired it (the same counter law as the shipped
# fake's FAKE_DT_PROBE_LOG, named locally so no other file's leg can move it).
CAPTURE_BIN = """#!/usr/bin/env python3
import json, os, sys
if sys.argv[1:3] == ["chat", "--help"]:
    p = os.environ.get("LC_DT_PROBE_LOG")
    if p:
        with open(p, "a") as f:
            f.write("probe" + chr(10))
    if os.environ.get("LC_DT_PROBE_FAIL") == "1":
        sys.exit(3)
    print("usage: capture-bin chat [-h] [--query-file PATH] [--oneshot] [-Q]")
    if os.environ.get("LC_DT_CAP") == "1":
        print("  --display-title LABEL   display-only session label (creation metadata)")
    sys.exit(0)
with open(os.environ['LC_ARGV_LOG'], 'a') as f:
    f.write(json.dumps(sys.argv[1:]) + chr(10))
print('```json' + chr(10) + '{"result": "ok"}' + chr(10) + '```')
"""


def setup():
    env_reset()
    reset_probe_memo()
    tmp = Path(tempfile.mkdtemp(prefix="wf-dttwin-"))
    home = tmp / "home"
    home.mkdir()
    run = home / "workflows" / "r1"
    (run / "nodes").mkdir(parents=True)
    (run / "gates").mkdir()
    (run / "run.json").write_text(json.dumps({"name": "r1", "node_timeout": 10,
                                              "started": "2099-01-01T00:00:00+00:00"}))
    cap = tmp / "argv.ndjson"
    with open(cap, "w"):
        pass
    pl = tmp / "probe.log"
    binp = tmp / "capture-bin"
    binp.write_text(CAPTURE_BIN)
    binp.chmod(0o755)
    os.environ["HERMES_HOME"] = str(home)
    os.environ["LC_ARGV_LOG"] = str(cap)
    os.environ["LC_DT_PROBE_LOG"] = str(pl)
    os.environ["WORKFLOW_DOOR"] = "off"   # this file pins the argv seam, not admission
    meta = {"_run": run, "hermes_bin": str(binp), "_spawn_n": {},
            "_procs_lock": threading.Lock(), "_procs": {},
            "_stop": threading.Event(), "node_timeout": 10}
    return run, cap, pl, meta


def drive(node, meta):
    old_home = os.environ.get("HERMES_HOME")
    os.environ["HERMES_HOME"] = str(meta["_run"].parents[1])
    try:
        return wf.run_child(meta, node, {node["id"]: node}, "goal", "", None,
                            attempt=0, skey="wf:r1:" + node["id"])
    finally:
        if old_home is not None:
            os.environ["HERMES_HOME"] = old_home


def argv_lines(cap):
    return [json.loads(l) for l in cap.read_text().splitlines() if l.strip()]


def probe_lines(pl):
    return pl.read_text().splitlines() if pl.exists() else []


# The hostile token arriving through a route the plan site does not own: a model
# pin whose VALUE is the literal flag. The graph author writes `model:`; the
# argv builder writes `-m <value>`; the token is now in the spawn.
HOSTILE = {"id": "n1", "type": "agent", "goal": "g", "display_title": LABEL,
           "model": "--display-title"}
# Same token, no label asked for: the twin's `display_title` conjunct is the only
# thing standing between a bare `model: "--display-title"` pin and a refusal.
PLAIN = {"id": "n1", "type": "agent", "goal": "g", "model": "--display-title"}
LABELED = {"id": "n1", "type": "agent", "goal": "g", "display_title": LABEL}

# ---- A1 + A2: the dead twin, made live (RED at origin/main) ----
run, cap, pl, meta = setup()          # NO LC_DT_CAP: the table is a real negative
r = drive(HOSTILE, meta)
lines = argv_lines(cap)
check(r.get("status") == "failed" and r.get("error_class") == "spawn"
      and "not-capable" in json.dumps(r),
      "A1: the token reached the argv under a measured not-capable CLI -> typed "
      "refusal (RED at origin/main: the guard reads a key nothing writes)",
      (r.get("status"), r.get("error_class"), str(r.get("error"))[:160]))
check(lines == [], "A1: the child never launched (argv log empty)",
      [l[-4:] for l in lines])
check(probe_lines(pl) == ["probe"],
      "A2: the refusal cost ONE `chat --help` — the twin read the cached answer, "
      "it did not re-probe", probe_lines(pl))
env_reset()

# ---- A3: the capable face keeps carrying the pair (no over-refusal) ----
run, cap, pl, meta = setup()
os.environ["LC_DT_CAP"] = "1"
r = drive(LABELED, meta)
lines = argv_lines(cap)
check(r.get("status") == "done" and len(lines) == 1
      and lines[0][-2:] == ["--display-title", LABEL],
      "A3: a capable CLI still carries the pair and completes",
      (r.get("status"), [l[-3:] for l in lines]))
env_reset()

# ---- A4: the twin stays silent for a node that never asked for a label ----
run, cap, pl, meta = setup()          # not capable; token in argv, but no label asked
r = drive(PLAIN, meta)
lines = argv_lines(cap)
check(r.get("status") == "done" and len(lines) == 1,
      "A4: an unlabelled node on a not-capable CLI spawns untouched even with the "
      "literal in its pin (the twin's display_title conjunct is load-bearing)",
      (r.get("status"), r.get("error_class"), [l[-3:] for l in lines]))
env_reset()

print("\n" + ("FAILURES: " + ", ".join(FAILED) if FAILED
              else "est-sy342.139 FU-A: all legs green"))
sys.exit(1 if FAILED else 0)
