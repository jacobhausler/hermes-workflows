#!/usr/bin/env python3
"""est-orcj9.233: residency re-validation of a gate wait park informs, never kills.

Strict argv residency is a SUBMIT-TIME law (wfcommon.wait_spec_ok). The runner's check
branch must re-validate with the SAME lenient call the door used (allow_templates) and
must never fail an already-accepted park: a nightly plugin bump can respawn the runner
with a repinned env (WF_ARGV_STABLE_ROOTS differing between the submit container and
the respawn env), and a probe may legitimately live under the run's OWN volatile
work_root. A finding logs gate.wait_residency_warned ONCE per park identity (the stamp
rides the parked mirror across respawns) and the park holds; the probe's own exit and
the park deadline own the verdict. Pinned here at the park_gate seam, same shape as the
wake-revalidation block in tests/test_argv_residency_7ncu0.py.
"""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

failures = 0
def check(label, ok, detail: object = ""):
    global failures
    print(("PASS " if ok else "FAIL ") + label + (" " + str(detail) if not ok else ""))
    failures += not ok

os.environ.pop("WF_ARGV_STABLE_ROOTS", None)      # re-measure from the default law
os.environ["WF_PARK_WATCHDOG"] = "off"            # this test owns the park, not the watchdog

def events(run):
    p = run / "events.jsonl"
    return [json.loads(l) for l in p.read_text().splitlines() if l.strip()] if p.exists() else []

def cp(code):
    return subprocess.CompletedProcess([], code, "", "")   # _aux_run is text-mode

with tempfile.TemporaryDirectory(prefix="wf-residency-lenient-") as tdir:
    T = Path(tdir).resolve()  # a TMPDIR behind a symlink still resolves inside itself
    os.environ["HERMES_HOME"] = str(T / "home")
    import wf
    import wfcommon

    # (a) submit parity: a {run.*} template token the submit door accepted must not be
    # refused by the park's first re-validation. The door's own unbound-ref refusal
    # (__init__ _unbound_gate_argv_refs) guards inline run/amend; the residency layer
    # must not be stricter than the door that admitted the bytes.
    runA = T / "home" / "workflows" / "20990101-000001-template"
    (runA / "nodes").mkdir(parents=True)
    argvT = ["/srv/{run.WHAT}/probe.sh"]
    check("submit: template until_argv accepted (law unchanged)",
          wfcommon.wait_spec_ok({"until_argv": argvT}) == [])
    gateA = {"id": "probe", "type": "gate", "wait": {"until_argv": argvT, "every_s": 0.2, "timeout_s": 600}}
    with patch.object(wf, "_aux_run", return_value=cp(0)) as spawned:
        resA = wf.park_gate(runA, gateA, {gateA["id"]: gateA}, lambda: None)
    check("park: submit-accepted template survives the first check tick",
          resA == "released", resA)
    check("park: the probe actually ran", spawned.called)
    check("park: no wait_refused event for a template token",
          not [e for e in events(runA) if e.get("event") == "gate.wait_refused"], events(runA))

    # (b) the roll-forward shape: probe materialized under the run's OWN work_root
    # (volatile segment "workflows"), first pass parks + warns once, respawn keeps the
    # park without re-warning, and nothing ever lands the precondition failure.
    runB = T / "home" / "workflows" / "20990101-000002-workroot"
    (runB / "nodes").mkdir(parents=True)
    probe = runB / "work" / "probe.sh"
    probe.parent.mkdir(parents=True)
    probe.write_text("#!/bin/sh\nexit 1\n")
    check("submit: volatile own-work_root literal still refused at the door (law stays)",
          any("until_argv" in (e.get("field") or "") and "WF_ARGV_STABLE_ROOTS" in e.get("msg", "")
              for e in wfcommon.wait_spec_ok({"until_argv": [str(probe)]})))
    gateB = {"id": "probe", "type": "gate", "wait": {"until_argv": [str(probe)], "every_s": 0.2, "timeout_s": 600}}
    marks = iter([None, "stopped"])
    with patch.object(wf, "_aux_run", return_value=cp(1)):
        resB1 = wf.park_gate(runB, gateB, {gateB["id"]: gateB}, lambda: next(marks))
    check("respawn pass1: findings do not fail the park", resB1 == "stopped", resB1)
    warned = [e for e in events(runB) if e.get("event") == "gate.wait_residency_warned"]
    check("respawn pass1: the volatile finding warned", warned, events(runB))
    check("warn: carries the offender and the migration hint",
          len(warned) == 1 and str(probe) in json.dumps(warned[0])
          and "WF_ARGV_STABLE_ROOTS" in json.dumps(warned[0]), warned)
    check("warn: mirror carries the residency_warned stamp",
          json.loads((runB / "gates" / "probe.parked.json").read_text()).get("residency_warned") is True)
    check("respawn pass1: precondition record never written",
          not (runB / "nodes" / "probe.json").exists())
    started1 = json.loads((runB / "gates" / "probe.parked.json").read_text())["started"]
    with patch.object(wf, "_aux_run", return_value=cp(0)):
        resB2 = wf.park_gate(runB, gateB, {gateB["id"]: gateB}, lambda: None)
    check("respawn pass2: park still held and releases on a clean probe", resB2 == "released", resB2)
    check("respawn pass2: warn stayed at exactly one",
          len([e for e in events(runB) if e.get("event") == "gate.wait_residency_warned"]) == 1,
          events(runB))
    check("respawn pass2: park identity carried (no re-park, original start kept)",
          json.loads((runB / "gates" / "probe.parked.json").read_text())["started"] == started1
          and not [e for e in events(runB) if e.get("event") == "gate.parked"][1:])
    check("respawn: no refusal event anywhere",
          not [e for e in events(runB) if e.get("event") == "gate.wait_refused"], events(runB))

    # (c) a genuinely dead entrypoint: the park keeps its probe cadence (the exit is
    # legible on the park face) and settles at its own deadline — not at a re-derived
    # submit law. (The 7ncu0 wake block pins the same shape; this pins the event.)
    runC = T / "home" / "workflows" / "20990101-000003-dead"
    (runC / "nodes").mkdir(parents=True)
    dead = runC / "work" / "probe.sh"
    dead.parent.mkdir(parents=True)
    dead.write_text("#!/bin/sh\nexit 1\n")
    dead.unlink()
    gateC = {"id": "probe", "type": "gate", "wait": {"until_argv": [str(dead)], "every_s": 0.2, "timeout_s": 600}}
    marks2 = iter([None, "stopped"])
    with patch.object(wf, "_aux_run", return_value=cp(127)) as spawnedC:
        resC = wf.park_gate(runC, gateC, {gateC["id"]: gateC}, lambda: next(marks2))
    check("dead path: park kept, probe ran with the exit legible (no precondition kill)",
          resC == "stopped" and spawnedC.called
          and not (runC / "nodes" / "probe.json").exists(), resC)

sys.exit(1 if failures else 0)
