#!/usr/bin/env python3
"""est-sy342.86: the asks166 fixture must survive being run twice.

The failure this pins (Dec 7 verdict on est-orcj9.591, reproduced on base
`f8910446`): `tests/test_plugin_asks_166_version_handshake.py` kept its mutable
state at the SHARED path `tests/home_166`. `act_run` daemonizes its runner out of
the caller's tree (the #8 hop), so an armed run can still be writing when the
fixture's own process exits. The next invocation wipes the shared root at import
and the old writer recreates `workflows/<its run>` inside the window before the
first glob — so the fresh run reddens `refused before any run dir was created`,
an accusation about a writer it never armed. The cure is in the fixture: a
per-invocation state root plus a leg that waits for every runner it started.

Legs:
  W1 the reproduction, staged: an EXPLICITLY DELAYED prior writer (detached, like
     a real armed runner) aimed at a shared root. The cleanup-time check goes
     GREEN — the writer is still sleeping — and then the writer lands, so the
     same predicate that just passed now finds a foreign run dir. That flip is
     the whole bug, and it is why the red needed load to appear.
  W2 the shape that cannot be contaminated: the same delayed writer aimed at
     invocation N's root; invocation N+1 checks its OWN root and finds nothing.
  W3 the real fixture, twice back to back: both exit 0, both report a DISTINCT
     state root, both report zero outliving writers, and neither root exists
     after its process leaves. This is the acceptance's literal wording.
  W4 #843's owner fence survives: both invocations report null owner keys, and
     the fixture still pins an empty WF_OWNER_SESSION plus the WF_RUNS_ROOT /
     wf_test_isolation pin pair (test_shelf_isolation_71's S3 audit).

RED at the pre-fix sha: W1/W2 stage the mechanism (base-independent), and W3
reddens on every leg — the old fixture reports no STATE_ROOT, never waits for a
writer, and leaves `tests/home_166` behind with live runners in it.
"""
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
FIXTURE = HERE / "test_plugin_asks_166_version_handshake.py"
SRC = FIXTURE.read_text()
LATE_ID = "20261208-000001-asks166-mixed"   # the prior invocation's second armed run
DELAY_S = 0.6                              # explicit: lands after cleanup, every time

fails = 0


def check(label, cond, detail=""):
    global fails
    print(("PASS " if cond else "FAIL ") + label + (f"  [{detail}]" if detail and not cond else ""))
    fails += 0 if cond else 1


def delayed_writer(target_dir, delay):
    """A prior invocation's armed runner, staged: detached (start_new_session —
    the same escape the door's #8 hop gives a real runner, so the caller's
    process group cannot reach it), asleep, and about to recreate `target_dir`
    as a run dir."""
    return subprocess.Popen(
        [sys.executable, "-c",
         "import os, sys, time; time.sleep(float(sys.argv[1]));"
         " os.makedirs(os.path.join(sys.argv[2], 'nodes'), exist_ok=True);"
         " open(os.path.join(sys.argv[2], 'run.json'), 'w').write('{}')",
         str(delay), str(target_dir)],
        start_new_session=True)


def shared_root_check(root):
    """The pre-fix invocation-open sequence verbatim: wipe the shared root,
    recreate it, then run check (1)'s predicate against it."""
    shutil.rmtree(root, ignore_errors=True)
    root.mkdir(parents=True)
    runs = root / "workflows"
    return not any(runs.glob("*")) if runs.exists() else True


def run_fields(proc):
    """The fixture's machine-readable handoff lines (STATE_ROOT, ...)."""
    out = {}
    for line in proc.stdout.splitlines():
        parts = line.split(None, 1)
        if len(parts) == 2 and parts[0] in ("STATE_ROOT", "OWNER_FENCE_NULL",
                                            "OUTLIVING_WRITERS"):
            out[parts[0]] = parts[1].strip()
    return out


def run_fixture():
    """One invocation, run the way the merge gate runs it: fresh interpreter,
    cwd=repo root, the parent's environment (the suite's own strips included)."""
    p = subprocess.run([sys.executable, str(FIXTURE)], cwd=str(ROOT),
                       env=dict(os.environ), capture_output=True, text=True, timeout=240)
    reds = [l for l in p.stdout.splitlines() if l.startswith("FAIL ")]
    return {"rc": p.returncode, "reds": reds, "fields": run_fields(p),
            "stderr": p.stderr[-400:]}


with tempfile.TemporaryDirectory(prefix="asks166-isolation-") as td:
    tdp = Path(td)

    # ---- W1: shared state + an explicitly delayed prior writer = the bug ----
    shared = tdp / "home_166"
    (shared / "workflows" / "20261208-000000-asks166").mkdir(parents=True)
    prior = delayed_writer(shared / "workflows" / LATE_ID, DELAY_S)
    check("W1 the shared root passes the cleanup check while the writer sleeps",
          shared_root_check(shared))
    prior.wait()
    stray = (sorted(p.name for p in (shared / "workflows").glob("*"))
             if (shared / "workflows").exists() else [])
    check("W1 the delayed prior writer recreates the shared root AFTER cleanup",
          stray == [LATE_ID], f"stray: {stray}")

    # ---- W2: per-invocation roots have nothing to collide with ----
    inv_n = Path(tempfile.mkdtemp(prefix="home_166-n-", dir=tdp))
    inv_x = Path(tempfile.mkdtemp(prefix="home_166-x-", dir=tdp))
    prior2 = delayed_writer(inv_n / "workflows" / LATE_ID, DELAY_S)
    runs_x = inv_x / "workflows"
    clean_x = not any(runs_x.glob("*")) if runs_x.exists() else True
    prior2.wait()
    check("W2 the delayed writer stays inside its own invocation's root",
          (inv_n / "workflows" / LATE_ID).exists() and clean_x
          and not runs_x.exists(), f"stray in N+1: {sorted(p.name for p in runs_x.glob('*')) if runs_x.exists() else []}")

# ---- W3: the real fixture, twice back to back, owns what it started ----
shutil.rmtree(HERE / "home_166", ignore_errors=True)   # a dev tree may still hold one
a = run_fixture()
b = run_fixture()
check("W3 invocation 1 exits green", not a["reds"] and a["rc"] == 0,
      f"rc={a['rc']} reds={a['reds']} err={a['stderr']}")
check("W3 invocation 2 (back to back) exits green", not b["reds"] and b["rc"] == 0,
      f"rc={b['rc']} reds={b['reds']} err={b['stderr']}")
ra = a["fields"].get("STATE_ROOT", "")
rb = b["fields"].get("STATE_ROOT", "")
check("W3 each invocation reports its OWN state root", bool(ra) and bool(rb) and ra != rb,
      f"{ra!r} vs {rb!r}")
check("W3 both invocations report zero outliving writers",
      a["fields"].get("OUTLIVING_WRITERS") == "0" and b["fields"].get("OUTLIVING_WRITERS") == "0",
      f"{a['fields'].get('OUTLIVING_WRITERS')!r} / {b['fields'].get('OUTLIVING_WRITERS')!r}")
check("W3 neither invocation left its state root behind",
      bool(ra) and bool(rb) and not Path(ra).exists() and not Path(rb).exists(),
      f"survived: {[x for x in (ra, rb) if x and Path(x).exists()]}")
check("W3 the shared tests/home_166 path is gone for good",
      not (HERE / "home_166").exists())

# ---- W4: the wake fence #843 installed survives the isolation change ----
check("W4 both invocations carry null owner keys on armed runs (zero live wakes)",
      a["fields"].get("OWNER_FENCE_NULL") == "ok" and b["fields"].get("OWNER_FENCE_NULL") == "ok",
      f"{a['fields'].get('OWNER_FENCE_NULL')!r} / {b['fields'].get('OWNER_FENCE_NULL')!r}")
check("W4 the fixture still pins an empty WF_OWNER_SESSION",
      'os.environ["WF_OWNER_SESSION"] = ""' in SRC)
check("W4 the fixture still pins WF_RUNS_ROOT beside wf_test_isolation (S3 audit)",
      "WF_RUNS_ROOT" in SRC and "wf_test_isolation" in SRC)

print("FAILURES:", fails)
sys.exit(1 if fails else 0)
