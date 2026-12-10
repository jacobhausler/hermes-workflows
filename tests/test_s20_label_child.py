#!/usr/bin/env python3
"""s20-label-child: the runner carries a node's display-only `display_title` to
the child session argv — creation-only, gated on MEASURED CLI capability, and
never a second label law.

Red at baseline 647d5b0 (raw exits banked in the lane logs): the door rejected
the node key (`unknown key; allowed: [...]` with no display_title) and
run_child built the child argv without ever consulting it.

Capability is measured, never assumed (the gateway-probe law): run_child probes
`chat --help` on the configured child CLI (argparse exits before any connection
or gateway touch) and checks the exact flag token. The probe runs at most once
per runner and only for labelled nodes. Consequences:
  * not-capable measurement (old core)  -> the pair is OMITTED: argv is
    byte-identical to the pre-label shape and a dispatch.warn names the spawn;
  * probe death (unmeasurable)          -> the node fails typed `spawn`: the
    runner refuses to guess the CLI's shape; an old core never eats the flag.

Contracts proved here (private temp HOME, a capture bin this test starts and
owns; no shared board, no live gateway, no listeners):
  A. capable CLI: display_title spawns argv carrying --display-title <label>
     VERBATIM immediately after --create-if-missing; the probe is measured
     first and is NOT counted as a spawn;
  B. no key: byte-identical baseline argv AND no probe subprocess at all
     (unlabelled runs keep the exact old shape, down to subprocess count);
  C. the pair is not route state: the launch argv carries the label pair
     alongside -m handling (est-2fdpl: the funnel consumes nothing — both
     pairs ride);
  D. the door ADMITS the key (validate clean) and refuses non-string, blank
     and >100-char values naming the field (the gateway title law caps 100 —
     failing at the door names the node instead of dying at the child's create);
  E. a later attempt keys #a3 and carries the same pair — the FRESH-ONLY law
     lives at the gateway seam (the create call resolves the existing session
     and never re-stamps; proved app-side in tests/hermes_cli/
     test_gateway_chat_display_title.py), so the argv may repeat the bytes;
  F. not-capable measurement: labelled node, argv byte-identical to baseline
     (no pair), dispatch.plan display_title=omitted + dispatch.warn
     kind=display_title_unsupported, spawn still completes;
  G. one probe per runner: two labelled spawns share the cached measurement
     (the probe log is live across BOTH spawns — a broken cache would show);
  H. probe death: labelled spawn refused typed error_class=spawn, argv log
     empty (the child never launched — no guessing);
  I. cached UNKNOWN: the refusal verdict itself caches — two labelled spawns
     against a dead probe share ONE `chat --help` invocation (unset vs
     cached-unknown is key membership, est-sy342.12: a None cache re-probed
     on every refusal, so the bounded probe became a per-call 30 s tax);
  J. cached FALSE: an incapable measurement caches the same way — two
     labelled spawns, one probe, both argv omit the pair.
"""
import importlib.util
import json
import os
import sys
import tempfile
import threading
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
spec = importlib.util.spec_from_file_location("runner_lc", ROOT / "wf.py")
wf = importlib.util.module_from_spec(spec)
spec.loader.exec_module(wf)
import wfcommon  # noqa: E402

FAILED = []
PROBE_KEYS = ("LC_DT_CAP", "LC_DT_PROBE_FAIL", "LC_DT_PROBE_LOG")
# est-sy342.127: the managed-execution probe rides the SAME `chat --help` call
# this file counts (its once-per-runner law is pinned by
# tests/test_child_managed_sy342_127.py). The operator off-switch keeps this
# file's exact probe counts and argv bytes at the pre-managed contract.
os.environ["WORKFLOW_CHILD_MANAGED"] = "0"


def check(ok, msg, detail=""):
    print(("PASS " if ok else "FAIL ") + msg + (("  " + str(detail)[:300]) if detail and not ok else ""))
    if not ok:
        FAILED.append(msg)


def env_reset():
    for k in PROBE_KEYS:
        os.environ.pop(k, None)


LABEL = "Review the title carrier"

# The capture bin: logs every spawned argv; answers the capability probe
# (`chat --help`) with a minimal flag table WITHOUT logging it as a spawn and
# counts probes in a separate file when asked. LC_DT_CAP=1 advertises the flag;
# LC_DT_PROBE_FAIL=1 makes the probe die.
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


def setup(probe_log=True):
    env_reset()
    tmp = Path(tempfile.mkdtemp(prefix="wf-label-child-"))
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
    binp = tmp / "capture-bin"
    binp.write_text(CAPTURE_BIN)
    binp.chmod(0o755)
    meta = {"_run": run, "hermes_bin": str(binp), "_spawn_n": {},
            "_procs_lock": threading.Lock(), "_procs": {},
            "_stop": threading.Event(), "node_timeout": 10}
    pl = tmp / "probe.log" if probe_log else None
    if pl:
        os.environ["LC_DT_PROBE_LOG"] = str(pl)
    return run, cap, meta, pl


def drive(node, cap, meta, attempt=0):
    env_reset_on = os.environ.get("LC_DT_PROBE_LOG")
    os.environ["LC_ARGV_LOG"] = str(cap)
    old_home = os.environ.get("HERMES_HOME")
    os.environ["HERMES_HOME"] = str(meta["_run"].parents[1])
    try:
        r = wf.run_child(meta, node, {node["id"]: node}, "goal", "", None,
                         attempt=attempt, skey="wf:r1:" + node["id"])
    finally:
        os.environ.pop("LC_ARGV_LOG", None)
        if old_home is not None:
            os.environ["HERMES_HOME"] = old_home
        else:
            os.environ.pop("HERMES_HOME", None)
        if env_reset_on is None:
            pass
    return r


def argv_lines(cap):
    return [json.loads(l) for l in cap.read_text().splitlines()]


def probe_lines(pl):
    return pl.read_text().splitlines() if pl and pl.exists() else []


def events(run):
    p = run / "events.jsonl"
    return [json.loads(l) for l in p.read_text().splitlines()] if p.exists() else []


def norm(argv):
    """Replace the run-specific prompt path so shapes compare."""
    out, skip = [], False
    for a in argv:
        if skip:
            out.append("@PROMPT")
            skip = False
            continue
        if a == "--query-file":
            out.append(a)
            skip = True
            continue
        out.append(a)
    return out


def base(key="wf:r1:n1#a0"):
    return ["chat", "--query-file", "@PROMPT", "--oneshot", "-Q", "--source", "workflow",
            "--continue", key, "--create-if-missing"]


LABELED = {"id": "n1", "type": "agent", "goal": "g", "display_title": LABEL}
PLAIN = {"id": "n1", "type": "agent", "goal": "g"}


def advertise():
    os.environ["LC_DT_CAP"] = "1"


# A — capable CLI: the label rides verbatim right after the create shape
run, cap, meta, pl = setup()
advertise()
r = drive(LABELED, cap, meta)
check(r.get("status") == "done", "A: spawn done", r)
lines = argv_lines(cap)
check(len(lines) == 1, "A: exactly one spawn captured (the probe is not a spawn)", lines)
check(norm(lines[0]) == base() + ["--display-title", LABEL],
      "A: --display-title <label> verbatim, immediately after --create-if-missing",
      norm(lines[0]) if lines else lines)
check(probe_lines(pl) == ["probe"],
      "A: capability measured by probe exactly once before the labelled spawn",
      probe_lines(pl))
env_reset()

# B — no key: byte-identical baseline argv AND no probe subprocess
run, cap, meta, pl = setup()
advertise()
r = drive(PLAIN, cap, meta)
check(r.get("status") == "done", "B: spawn done", r)
lines = argv_lines(cap)
check(len(lines) == 1 and norm(lines[0]) == base(),
      "B: no display_title -> byte-identical baseline argv (no new pair)", lines)
check(probe_lines(pl) == [],
      "B: unlabelled spawn triggers NO probe (subprocess count unchanged)",
      probe_lines(pl))
env_reset()

# C — not route state: nothing consumes the label pair; the authored route
# pair rides beside it (est-2fdpl removed the funnel strip)
run, cap, meta, pl = setup()
advertise()
r = drive(dict(LABELED, model="some-model", require_route=False), cap, meta)
lines = argv_lines(cap)
check(len(lines) == 1 and norm(lines[0]) == base() + ["--display-title", LABEL,
                                                      "-m", "some-model"],
      "C: display pair and authored route pair both ride argv",
      norm(lines[0]) if lines else lines)
env_reset()

# E — a later attempt keeps the create pair (fresh-only law lives at the gateway seam)
run, cap, meta, pl = setup()
advertise()
r = drive(LABELED, cap, meta, attempt=3)
lines = argv_lines(cap)
check(len(lines) == 1 and norm(lines[0]) == base("wf:r1:n1#a3") + ["--display-title", LABEL],
      "E: attempt a3 keys the create shape and still carries the label pair",
      norm(lines[0]) if lines else lines)
env_reset()

# F — not-capable measurement: old core keeps the byte-identical pre-label argv
run, cap, meta, pl = setup()   # help prints NO --display-title (LC_DT_CAP unset)
r = drive(LABELED, cap, meta)
check(r.get("status") == "done", "F: labelled node still spawns under an old core", r)
lines = argv_lines(cap)
check(len(lines) == 1 and norm(lines[0]) == base(),
      "F: not-capable -> pair omitted, argv byte-identical to baseline",
      norm(lines[0]) if lines else lines)
check(probe_lines(pl) == ["probe"], "F: the omission is MEASURED, not assumed",
      probe_lines(pl))
ev = [e for e in events(run) if e.get("event") == "dispatch.warn"
      and e.get("kind") == "display_title_unsupported"]
check(len(ev) == 1, "F: dispatch.warn display_title_unsupported names the spawn", ev)
plan = [e for e in events(run) if e.get("event") == "dispatch.plan"
        and e.get("display_title") == "omitted"]
check(len(plan) == 1, "F: dispatch.plan stamps display_title=omitted", plan)
env_reset()

# G — one probe per runner: two labelled spawns share the cached measurement
# (LC_DT_PROBE_LOG stays live across both spawns: a broken cache would log twice)
run, cap, meta, pl = setup()
advertise()
r1 = drive(LABELED, cap, meta, attempt=0)
r2 = drive(LABELED, cap, meta, attempt=1)
check(r1.get("status") == "done" and r2.get("status") == "done", "G: both spawns done",
      (r1.get("status"), r2.get("status")))
lines = argv_lines(cap)
check(len(lines) == 2 and all(norm(l)[-2:] == ["--display-title", LABEL] for l in lines),
      "G: both attempts carry the pair", [norm(l) for l in lines])
check(probe_lines(pl) == ["probe"],
      "G: ONE probe subprocess across both labelled spawns (cached in meta)",
      probe_lines(pl))
env_reset()

# H — probe death: refusal typed, no spawn at all
run, cap, meta, pl = setup()
advertise()
os.environ["LC_DT_PROBE_FAIL"] = "1"
r = drive(LABELED, cap, meta)
check(r.get("status") == "failed" and r.get("error_class") == "spawn",
      "H: undecidable capability fails closed as typed spawn", r)
check("display-title" in json.dumps(r), "H: the death names the display-title probe", r)
check(argv_lines(cap) == [], "H: the child never launched (argv log empty)",
      argv_lines(cap))
check(probe_lines(pl) == ["probe"],
      "H: exactly one probe attempt, then refusal (no retry storm)",
      probe_lines(pl))
env_reset()

# I — cached UNKNOWN (est-sy342.12): the refusal verdict must cache like any
# other. A dead probe on TWO labelled spawns: both fail closed on exactly ONE
# `chat --help` invocation. The pre-fix read (meta.get(...) is None = never
# probed) treated cached-unknown as unset and re-ran the bounded probe per
# call — the second spawn logs a second probe line and this leg goes RED.
run, cap, meta, pl = setup()
advertise()
os.environ["LC_DT_PROBE_FAIL"] = "1"
r1 = drive(LABELED, cap, meta, attempt=0)
r2 = drive(LABELED, cap, meta, attempt=1)
check(r1.get("status") == "failed" and r1.get("error_class") == "spawn"
      and r2.get("status") == "failed" and r2.get("error_class") == "spawn",
      "I: both labelled spawns fail closed under the cached UNKNOWN verdict",
      (r1.get("status"), r1.get("error_class"), r2.get("status"), r2.get("error_class")))
check(argv_lines(cap) == [], "I: no child ever launched", argv_lines(cap))
check(probe_lines(pl) == ["probe"],
      "I: UNKNOWN caches — exactly one probe across BOTH refusals",
      probe_lines(pl))
env_reset()

# J — cached FALSE: the measured not-capable verdict caches too (same key-
# membership law). No LC_DT_CAP: help prints without the flag = a real negative.
run, cap, meta, pl = setup()
r1 = drive(LABELED, cap, meta, attempt=0)
r2 = drive(LABELED, cap, meta, attempt=1)
check(r1.get("status") == "done" and r2.get("status") == "done", "J: both spawns done",
      (r1.get("status"), r2.get("status")))
lines = argv_lines(cap)
check(len(lines) == 2 and norm(lines[0]) == base("wf:r1:n1#a0")
      and norm(lines[1]) == base("wf:r1:n1#a1"),
      "J: both attempts omit the pair (byte-identical pre-label argv)",
      [norm(l) for l in lines])
check(probe_lines(pl) == ["probe"],
      "J: NOT-CAPABLE caches — exactly one probe across both spawns",
      probe_lines(pl))
env_reset()

# D — the door
check(wfcommon.validate_graph_errors([{"id": "x", "type": "agent", "goal": "g",
                                       "display_title": LABEL}]) == [],
      "D1: door admits display_title (no errors)")
for bad, why in [(42, "non-string"), ("   ", "blank"), ("t" * 101, ">100 chars")]:
    errs = wfcommon.validate_graph_errors([{"id": "x", "type": "agent", "goal": "g",
                                            "display_title": bad}])
    check(any("display_title" in (e.get("field") or "") + (e.get("msg") or "")
              and e.get("node") == "x" for e in errs),
          f"D: door refuses a {why} label naming display_title on node x", errs)

print("RESULT", "FAILED " + json.dumps(FAILED) if FAILED else "ok")
env_reset()
sys.exit(1 if FAILED else 0)
