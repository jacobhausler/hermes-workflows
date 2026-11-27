#!/usr/bin/env python3
"""bd_2026-11-13-kwb red control: the drafted escalation kills a stranger.

Reproduces recovery-rev0/stop-escalation-control.log without sending any real
signal: every os.kill/os.killpg/os.getpgid and every liveness/identity probe is
mocked, so nothing outside this process can be touched. The ledger pins pid
424242 at birth 137; the occupant is replaced (birth 138) during the TERM
grace. The ownership law says the escalation must revalidate the exact birth
after the group lookup, immediately before the SIGKILL — a draft that checks
only liveness records (424242, 9, 138), i.e. it attempted to kill a stranger,
and may only report the row once the revalidation says so.
"""
import json
import sys
import tempfile
import threading
from pathlib import Path
from unittest.mock import patch

import importlib.util as _ilu
_SPEC = _ilu.spec_from_file_location(
    "wf", str(Path(__file__).resolve().parent.parent / "wf.py"))
assert _SPEC is not None and _SPEC.loader is not None
wf = _ilu.module_from_spec(_SPEC)
_SPEC.loader.exec_module(wf)

RESULTS = []

def check(name, cond, detail=""):
    RESULTS.append((name, bool(cond)))
    print(("PASS" if cond else "FAIL") + f": {name}" + (f" — {detail}" if detail and not cond else ""))

SCEN = {}   # birth, alive, calls

def scenario(label, birth_after_term):
    """One no-real-signal escalation lap. birth_after_term=138: pid RECYCLED
    during grace; birth_after_term=None: occupant unreadable during grace."""
    global SCEN
    SCEN = {"birth": 137, "alive": True, "calls": [], "flipped": False,
            "next": birth_after_term}

    def record(pid, sig):
        SCEN["calls"].append((pid, int(sig), SCEN["birth"]))
        if int(sig) == 15 and not SCEN["flipped"]:
            SCEN["flipped"] = True
            SCEN["birth"] = SCEN["next"]        # replacement lands mid-grace

    def fake_alive(pid):
        return SCEN["alive"]

    def fake_proof(pid):
        return SCEN["birth"]

    def fake_getpgid(pid):
        return pid                               # leader of its own session

    def fake_kill(pid, sig):
        record(pid, sig)

    def fake_killpg(pid, sig):
        record(pid, sig)

    with tempfile.TemporaryDirectory() as tmp:
        run = Path(tmp) / "run"
        (run / "nodes").mkdir(parents=True)
        wf._sidecar_path(run).write_text(
            json.dumps({"pid": 424242, "token": "t-esc", "boottime": 137,
                        "role": "core"}) + "\n")
        meta = {"_run": run, "_procs": {}, "_procs_lock": threading.Lock(),
                "_spawn_tokens": {}, "proctree_kill_proof_s": 0.2}
        with patch.object(wf, "_core_start_proof", fake_proof), \
             patch.object(wf, "_proc_alive", fake_alive), \
             patch("os.getpgid", fake_getpgid), \
             patch("os.kill", fake_kill), \
             patch("os.killpg", fake_killpg):
            killed = wf._core_handoff_kill(meta, "stop")
        evs = [json.loads(x) for x in (run / "events.jsonl").read_text().splitlines()
               if x.strip()]
        ev = [e for e in evs if e.get("event") == "runner.core_handoff_sweep"][-1]
    return SCEN["calls"], killed, ev


def main():
    # S1: occupant recycled during grace (the control-log shape)
    calls, killed, ev = scenario("recycled", 138)
    print(f"S1 mocked signals (pid, signal, birth): {calls}")
    print(f"S1 event: {ev}")
    check("escalation_revalidates_birth_before_kill",
          not [c for c in calls if c[1] == 9 and c[2] != 137],
          f"SIGKILL attempted on foreign birth: {calls}")
    check("term_still_sent_once",
          [c for c in calls if c[1] == 15] == [(424242, 15, 137)], str(calls))
    check("replacement_counted_as_refused_not_struck",
          ev["refused"] >= 1 and ev["stuck"] == [], str(ev))
    check("proof_never_claims_stranger_killed",
          ev["proof"] in ("dead", "unknown") , str(ev))

    # S2: occupant became UNREADABLE during grace — unknown is never clean
    calls, killed, ev = scenario("unreadable", None)
    print(f"S2 mocked signals (pid, signal, birth): {calls}")
    print(f"S2 event: {ev}")
    check("unreadable_occupant_never_signaled",
          not [c for c in calls if c[1] == 9], str(calls))
    check("unknown_occupant_never_proves_clean",
          ev["unknown"] >= 1 and ev["proof"] != "dead", str(ev))

    bad = [n for n, ok in RESULTS if not ok]
    print(f"SUMMARY: {len(RESULTS) - len(bad)}/{len(RESULTS)} pass"
          + (f"; failures: {bad}" if bad else ""))
    sys.exit(1 if bad else 0)


if __name__ == "__main__":
    main()
