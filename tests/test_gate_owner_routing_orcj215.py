#!/usr/bin/env python3
"""est-orcj9.215: machine-gate callbacks get validated owner routing from the run.

The until_argv probe is a CALLBACK: it acts in the run's name. Incident shape
(run 20990101-000112-fixture-*): a fresh-state probe passed but its consumer refused
`Missing actual requester binding` — the spawn carried run-identity pins only,
the ambient env passed unfiltered, and the callback could not tell the run's
native owner from inherited process residue. The platform half of that
consumer contract, pinned here at the park_gate seam (same harness shape as
tests/test_gate_park_residency_lenient_orcj9233.py and the #243 re-pin law):

  * the probe env bakes HERMES_WF_OWNER / HERMES_WF_DISPATCHED_BY from the
    run's own run.json; run-derived, always present, always override ambient;
    an empty pin means the run claims nobody (the consumer's refuse-unbound
    binding), never "inherit whatever the ambient env says";
  * HERMES_HOME is never overridden by the bake, KEEPER_INTERNAL is never set;
  * an ambient identity pin (HERMES_WF_OWNER / HERMES_WF_DISPATCHED_BY) that
    DISAGREES with a run claim logs gate.wait_owner_conflict ONCE per park
    identity (the owner_warned stamp rides the parked mirror) and is disclosed,
    never silently trusted. An ambient HERMES_SESSION_ID does NOT vote: the
    runner pops the name at boot (est-sy342.118 item 1) and the only
    production caller is park_gate in that runner, so the leg was deleted
    (est-sy342.133 FU-2) and scenario 2 pins the silence;
  * the routing echoes on every face: parked mirror (wfcommon copies mirror
    keys into nodes[<id>].parked for status/wait), the committed machine
    answer, and the failed wait outputs.

Seven original scenarios, one per law, ported from the consumer-side binding
tests banked at incident day (7/7 OK; the estate source paths ride the PR
body), plus two review followups: an eighth (est-sy342.17) pinning the
provenance-separation `via` tag on the committed answer face and the closed-set
advisory's acceptance of `owner_routing` on every kind, and a ninth
(est-sy342.18) that trades the stub's captured env dicts for a REAL python3
child under park_gate's own spawn — the pin bake and the clean mirror echo are
witnessed from inside the child. The stub layer keeps only what a real probe
cannot script: exit-code sequences, exhaustion, timeout bounds, and the
conflicted re-park mirror's exact owner and conflicts.

Run: python3 tests/test_gate_owner_routing_orcj215.py
"""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
from itertools import chain, repeat
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

failures = 0
def check(label, ok, detail: object = ""):
    global failures
    print(("PASS " if ok else "FAIL ") + label + (" " + str(detail) if not ok else ""))
    failures += not ok

os.environ["WF_PARK_WATCHDOG"] = "off"           # this test owns the park, not the watchdog
ID_KEYS = ("HERMES_SESSION_ID", "HERMES_SESSION_PROFILE", "HERMES_SESSION_PLATFORM",
           "HERMES_WF_OWNER", "HERMES_WF_DISPATCHED_BY", "KEEPER_INTERNAL")
for _k in ID_KEYS:
    os.environ.pop(_k, None)                     # conflicts are only ever what the test planted

import wf                                         # noqa: E402

def cp(code):
    return subprocess.CompletedProcess([], code, "", "")   # _aux_run is text-mode

def events(run, name=None):
    p = run / "events.jsonl"
    rows = [json.loads(l) for l in p.read_text().splitlines() if l.strip()] if p.exists() else []
    return [e for e in rows if name is None or e.get("event") == name]

def park(run_dir, codes, ambient, marks=None, timeout_s=600.0, until=None,
         gate=None, kind=None, real=False):
    """One park pass over a fresh-or-existing run dir with a stubbed probe.
    codes = the probe exits, in attempt order. Returns (verdict, [probe envs]).
    gate/kind let a scenario park a timer wait or a hold; the default is the
    check gate every scenario was written against. real=True skips the stub
    and lets the gate's own until_argv run as a REAL child (est-sy342.18)."""
    envs = []
    it = chain(codes, repeat(1))   # red after the scripted exits: the deadline is the only terminator that matters
    def aux(cmd, timeout=None, cwd=None, env=None, **kw):
        envs.append(env)
        return cp(next(it))
    gate = gate or {"id": "probe", "type": "gate",
                    "wait": {"until_argv": until or ["/bin/true"], "every_s": 0.2, "timeout_s": timeout_s}}
    old = {k: os.environ.get(k) for k in ID_KEYS}
    for k in ID_KEYS:
        os.environ.pop(k, None)
    os.environ.update(ambient)
    _mk = (lambda: next(marks)) if marks else (lambda: None)
    try:
        if real:
            res = wf.park_gate(run_dir, gate, {gate["id"]: gate}, _mk, kind=kind)
        else:
            with patch.object(wf, "_aux_run", side_effect=aux):
                res = wf.park_gate(run_dir, gate, {gate["id"]: gate}, _mk, kind=kind)
    finally:
        for k in ID_KEYS:
            os.environ.pop(k, None)
            if old[k] is not None:
                os.environ[k] = old[k]
    return res, envs

def mkrun(tmp, name, meta):
    run = tmp / name
    (run / "nodes").mkdir(parents=True)
    (run / "run.json").write_text(json.dumps(meta))
    return run

def mirror(run):
    return json.loads((run / "gates" / "probe.parked.json").read_text())

def answer(run):
    # w2-33: a machine-released gate writes its OWN slot beside the operator
    # file, which stays authoritative when both exist.
    p = run / "gates" / "probe.json"
    return json.loads((p if p.exists() else run / "gates" / "probe.machine.json").read_text())

def pins(env):
    """Failure detail: only the routing-relevant keys of a captured probe env."""
    return {k: env.get(k, "<absent>") for k in
            ("HERMES_WF_OWNER", "HERMES_WF_DISPATCHED_BY", "HERMES_HOME", "KEEPER_INTERNAL",
             "HERMES_SESSION_ID", "HERMES_WF_RUN_DIR", "HERMES_WF_RUN_ID")}

META_BOUND = {"owner": {"session_id": "sess-a", "ui_session_id": None, "platform": "cli"},
              "dispatched_by": "duty"}

with tempfile.TemporaryDirectory(prefix="wf-owner-routing-") as tdir:
    T = Path(tdir).resolve()
    os.environ["HERMES_HOME"] = str(T / "home")   # ambient HERMES_HOME the bake must not touch

    # 1. (consumer law: forward the observed native owner, only it) A bound
    #    run's probe sees exactly the run's routing as dedicated pins;
    #    HERMES_HOME rides ambient untouched; KEEPER_INTERNAL is never set;
    #    the committed answer carries the provenance record.
    run = mkrun(T, "20990101-000001-bound", META_BOUND)
    res, _ = park(run, [0], {})
    check("bound run: releases on the clean probe", res == "released", res)
    # (est-sy342.18) the env-capture pin-baking/HERMES_HOME/KEEPER_INTERNAL
    # checks were dropped: the real-child scenario below witnesses them from
    # inside the probe process; this stub keeps the answer-face and
    # no-conflict laws.
    check("bound run: committed answer carries owner_routing provenance",
          answer(run).get("owner_routing", {}).get("owner") == "sess-a"
          and answer(run)["owner_routing"].get("dispatched_by") == "duty",
          answer(run).get("owner_routing", "<absent>"))
    check("bound run: the committed routing names its origin (via=callback)",
          answer(run)["owner_routing"].get("via") == "callback",
          answer(run).get("owner_routing", "<absent>"))
    check("bound run: no conflict event when ambient claims nothing",
          not events(run, "gate.wait_owner_conflict"), events(run))

    # 2. (est-sy342.133 FU-2 operator ruling: the ambient session id does NOT
    #    vote) The HERMES_SESSION_ID conflict leg is deleted: the only
    #    production caller of gate_owner_routing is park_gate, which runs in
    #    the runner, and the runner pops HERMES_SESSION_ID at boot
    #    (est-sy342.118 item 1) before any park — no runner or in-process
    #    production path reaches the routing with the name still set. So an
    #    ambient session id that DISAGREES with the run owner must bake the
    #    run's pin unchanged, add NO conflict row and emit NO
    #    gate.wait_owner_conflict event, and the probe env must not carry the
    #    ambient id at all (the #945 seam strip stays).
    run = mkrun(T, "20990101-000002-ambient", META_BOUND)
    res, envs = park(run, [0], {"HERMES_SESSION_ID": "sess-foreign",
                                "HERMES_SESSION_PLATFORM": "discord"})
    P = pins(envs[0]) if envs else {}
    check("ambient session: run claim still owns the pin",
          res == "released" and envs[0].get("HERMES_WF_OWNER") == "sess-a", (res, P))
    check("ambient session: no conflict warn — the name cannot vote (FU-2 leg deleted)",
          not events(run, "gate.wait_owner_conflict"), events(run))
    check("ambient session: stripped from the probe env at the #945 seam",
          "HERMES_SESSION_ID" not in envs[0], pins(envs[0]))
    check("ambient session: park keeps its verdict (silence never fails the park)",
          ((run / "gates" / "probe.json").exists()
           or (run / "gates" / "probe.machine.json").exists()))   # w2-33: machine slot

    # 3. (consumer law: unbound machine gate refused) A run that claims no owner
    #    bakes an EMPTY pin — explicit honest absence — so the consumer gets
    #    its refuse-unbound binding instead of ambient residue; an ambient
    #    session id on an unbound run is not a conflict, only an empty pin is
    #    the truth the consumer binds to.
    run = mkrun(T, "20990101-000003-unbound",
                {"owner": {"session_id": None, "ui_session_id": None, "platform": None}})
    res, envs = park(run, [0], {"HERMES_SESSION_ID": "dispatcher-sess"})
    check("unbound run: pin is the empty string, never absent",
          res == "released" and envs[0].get("HERMES_WF_OWNER", "ABSENT") == "", pins(envs[0]))
    check("unbound run: ambient session without a run claim is not a conflict",
          not events(run, "gate.wait_owner_conflict"), events(run))
    check("unbound run: answer records the null owner",
          isinstance(answer(run).get("owner_routing"), dict)
          and answer(run)["owner_routing"].get("owner") is None,
          answer(run).get("owner_routing", "<absent>"))

    # 4. (consumer law: foreign native owner refused) A probe env inheriting another
    #    run's owner pin (nested-runner re-pin shape, #243 family) is OVERRIDDEN
    #    by this run's claim and the stale inheritance is disclosed.
    run = mkrun(T, "20990101-000004-inherited", META_BOUND)
    res, envs = park(run, [0], {"HERMES_WF_OWNER": "sess-ancestor"})
    check("inherited pin: run claim overrides the ambient owner pin",
          res == "released" and envs[0].get("HERMES_WF_OWNER") == "sess-a", pins(envs[0]))
    wc = events(run, "gate.wait_owner_conflict")
    check("inherited pin: stale inheritance disclosed once",
          len(wc) == 1 and any(c.get("ambient_key") == "HERMES_WF_OWNER"
                               and c.get("ambient") == "sess-ancestor" for c in wc[0]["conflicts"]), wc)

    # 5. (consumer law: foreign observed profile refused) A run launched by the
    #    default profile stamps no dispatched_by; an inherited
    #    HERMES_WF_DISPATCHED_BY must not impersonate a dispatcher the run
    #    never had: the pin bakes empty and the conflict is named.
    run = mkrun(T, "20990101-000005-nodisp",
                {"owner": {"session_id": "sess-a", "ui_session_id": None, "platform": "cli"}})
    res, envs = park(run, [0], {"HERMES_WF_DISPATCHED_BY": "duty"})
    check("no dispatcher run: pin bakes the empty string over the inherited claim",
          res == "released" and envs[0].get("HERMES_WF_DISPATCHED_BY", "ABSENT") == "", pins(envs[0]))
    wc = events(run, "gate.wait_owner_conflict")
    check("no dispatcher run: the impersonating pin is named",
          len(wc) == 1 and any(c.get("ambient_key") == "HERMES_WF_DISPATCHED_BY"
                               and c.get("run_value") == "" for c in wc[0]["conflicts"]), wc)

    # 6. (consumer law: ambiguity refused BEFORE registration — the warn-count law)
    #    A conflicted park (inherited owner pin disagreeing; FU-2 moved the
    #    conflict source off the dead session leg) that dies and re-parks warns
    #    exactly once across the park identity: the owner_warned stamp rides the
    #    mirror, a respawn neither re-warns nor strands.
    run = mkrun(T, "20990101-000006-once", META_BOUND)
    res1, _ = park(run, [1], {"HERMES_WF_OWNER": "sess-foreign"}, marks=iter([None, "stopped"]))
    check("conflicted park pass1: probe red keeps the park (marker owns the exit)",
          res1 == "stopped", res1)
    check("conflicted park pass1: mirror carries the owner_warned stamp",
          mirror(run).get("owner_warned") is True, mirror(run))
    res2, envs2 = park(run, [0], {"HERMES_WF_OWNER": "sess-foreign"})
    check("conflicted park pass2: clean probe releases", res2 == "released", res2)
    wc = events(run, "gate.wait_owner_conflict")
    check("conflicted park: warn stayed at exactly one across the re-park",
          len(wc) == 1, events(run, "gate.wait_owner_conflict"))
    check("conflicted park: parked face echoed owner_routing",
          mirror(run).get("owner_routing", {}).get("owner") == "sess-a"
          and bool(mirror(run)["owner_routing"].get("conflicts")), mirror(run))

    # 7. (consumer law: unknown registration never replayed — the verdict-owns-the-
    #    record law) A conflicted check gate that times out commits its death
    #    with the provenance attached; the conflict warn does not outrank the
    #    probe/deadline verdict, and the failed record keeps owner_routing.
    run = mkrun(T, "20990101-000007-timeout", META_BOUND)
    res, _ = park(run, [1], {"HERMES_WF_OWNER": "sess-foreign"}, timeout_s=1.2)
    rec = json.loads((run / "nodes" / "probe.json").read_text())
    check("timeout park: red probe dies at its own deadline",
          res == "failed" and rec.get("status") == "failed"
          and rec.get("output", {}).get("wait") == "timeout", (res, rec))
    check("timeout park: failed record carries owner_routing provenance",
          rec.get("output", {}).get("owner_routing", {}).get("owner") == "sess-a", rec)
    check("timeout park: the failure face separates by kind, not by a tag",
          rec.get("output", {}).get("kind") == "check"
          and "via" not in rec["output"]["owner_routing"], rec)
    check("timeout park: conflict warned, timeout verdict owns the death",
          len(events(run, "gate.wait_owner_conflict")) == 1
          and events(run, "gate.wait_timeout"), events(run))

    # 8. (est-sy342.17 — review followup: separate callback provenance from
    #    timer/auto-release metadata) The run-owner record is SHARED across every
    #    machine release, so the committed answer face — the one face without a
    #    `kind` key — names its own origin: `via` is "callback" iff a probe
    #    actually ran (pinned in scenario 1), "timer" for a wait-s ride, and
    #    "auto_release" for a hold's default_option expiry arm. A consumer never
    #    infers a callback from routing bytes alone.
    run = mkrun(T, "20990101-000008-timer", META_BOUND)
    res, _ = park(run, [], {}, gate={"id": "probe", "type": "gate",
                                     "wait": {"wait_s": 0, "timeout_s": 600}})
    check("timer release: committed answer still carries the routing record",
          res == "released" and answer(run).get("owner_routing", {}).get("owner") == "sess-a",
          (res, answer(run).get("owner_routing", "<absent>")))
    check("timer release: via names the timer ride, not a callback",
          answer(run)["owner_routing"].get("via") == "timer",
          answer(run).get("owner_routing", "<absent>"))
    run = mkrun(T, "20990101-000009-autorelease", META_BOUND)
    res, _ = park(run, [], {}, gate={"id": "probe", "type": "gate",
                                     "hold_timeout": 0, "default_option": "approve"},
                  kind="hold")
    check("hold auto-release: record stays machine-stamped and keeps the routing",
          res == "released" and answer(run).get("_machine") == "auto_release"
          and answer(run).get("owner_routing", {}).get("owner") == "sess-a",
          (res, answer(run)))
    check("hold auto-release: via names the expiry arm, not a callback",
          answer(run)["owner_routing"].get("via") == "auto_release",
          answer(run).get("owner_routing", "<absent>"))
    # The advisory agrees: out.<gate>.owner_routing is live on EVERY kind face
    # (human hold via auto_release, timer, check), so the closed-set lint must
    # not call it dead — while a sibling typo still warns.
    _faces = {"hold": {"id": "g", "type": "gate"},
              "timer": {"id": "g", "type": "gate", "wait": {"wait_s": 60}},
              "check": {"id": "g", "type": "gate", "wait": {"until_argv": ["/bin/true"]}}}
    check("advisory aligned: owner_routing is a live field on all three kind faces (est-sy342.17)",
          all(wf.wfcommon.gate_committed_fields(n) is not None
              and "owner_routing" in wf.wfcommon.gate_committed_fields(n)
              for n in _faces.values()),
          {k: sorted(wf.wfcommon.gate_committed_fields(v)) for k, v in _faces.items()})

    # 9. (est-sy342.18 — review followup: the witness is the CHILD, not a
    #    captured stub) park_gate with wf._aux_run NOT patched: a python3 probe
    #    materialized under the run dir reports the env it actually received.
    #    A stub records what the runner meant to pass; this records what a live
    #    child got. No sleeps — the probe writes its report and exits 0 at once.
    run = mkrun(T, "20990101-000010-realprobe", META_BOUND)
    (run / "child_probe.py").write_text(
        "import json, os\n"
        "k = ('HERMES_WF_OWNER', 'HERMES_WF_DISPATCHED_BY', 'HERMES_HOME', 'KEEPER_INTERNAL')\n"
        "p = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'child-env.json')\n"
        "open(p, 'w').write(json.dumps({x: os.environ.get(x) for x in k}))\n")
    res, _ = park(run, [], {}, real=True,
                  gate={"id": "probe", "type": "gate",
                        "wait": {"until_argv": [sys.executable, str(run / "child_probe.py")],
                                 "every_s": 0.2, "timeout_s": 10, "check_timeout_s": 30}})
    kid = json.loads((run / "child-env.json").read_text()) if (run / "child-env.json").exists() else {}
    check("real probe: released on the child's own clean exit", res == "released", res)
    check("real probe: the child observed this run's routing pins",
          kid.get("HERMES_WF_OWNER") == "sess-a"
          and kid.get("HERMES_WF_DISPATCHED_BY") == "duty", kid)
    check("real probe: HERMES_HOME rode through untouched, KEEPER_INTERNAL unset",
          kid.get("HERMES_HOME") == str(T / "home") and kid.get("KEEPER_INTERNAL") is None, kid)
    check("real probe: committed answer carries owner_routing with via=callback",
          answer(run).get("owner_routing", {}).get("owner") == "sess-a"
          and answer(run)["owner_routing"].get("via") == "callback",
          answer(run).get("owner_routing", "<absent>"))
    check("real probe: parked mirror carries the owner_routing echo",
          mirror(run).get("owner_routing", {}).get("owner") == "sess-a"
          and mirror(run)["owner_routing"].get("dispatched_by") == "duty",
          mirror(run).get("owner_routing", "<absent>"))
    check("real probe: the parked mirror carries no via (the tag belongs to the answer)",
          "via" not in mirror(run).get("owner_routing", {}),
          mirror(run).get("owner_routing", "<absent>"))

sys.exit(1 if failures else 0)
