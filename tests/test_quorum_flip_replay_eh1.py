#!/usr/bin/env python3
"""bd_2026-11-13-eh1 — the 8gx replay as a pinned regression fixture.

The flip ships a LAW measured on production shelf ledgers (bd_2026-11-13-8gx,
W3, independently re-emitted byte-identical by ASTRA REVIEW 2), under the
owner's ZERO-LOSS gate recorded on this bead (2026-11-25): the replay's clamped
median drain would drop 6/81 COMPLETED answers, so the shipped default keeps
the race but omits the in-flight deadline — un-started lanes cancel at the
quorum moment, running lanes always land. This test pins the shipped wave-size
floor against the pinned law, the fixture's internal arithmetic against its own
denominators (a transcription that no longer adds up is a red test, not a quiet
drift), and the gate itself: the shipped default drops a strict SUBSET of what
the measured drain shape would drop — zero completed answers. The behavior side
is pinned end-to-end in test_quorum_default_flip_eh1.py (A1 queue-cancel,
A2 running-lane-never-killed, C/C2 the authored bounded kill).

Run: PYTHONPATH=<repo root> python3 tests/test_quorum_flip_replay_eh1.py
"""
import json, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import wfcommon  # noqa: E402

ok = True
def check(label, cond, detail=""):
    global ok
    print(("PASS " if cond else "FAIL ") + label + ("" if cond or not detail else f"  {detail}"[:300]))
    ok = ok and bool(cond)

fx = json.loads((ROOT / "tests" / "fixtures" / "replay" / "eh1_quorum_flip.json").read_text())
law, m = fx["law"], fx["measurement"]

# ---- 1. the shipped floor IS the pinned floor ------------------------------
check("min race items matches the replay law",
      wfcommon.FANOUT_DEFAULT_RACE_MIN_ITEMS == law["min_race_items"] == 3,
      str(wfcommon.FANOUT_DEFAULT_RACE_MIN_ITEMS))
check("the shipped default keeps the race and omits the in-flight deadline",
      "UN-STARTED" in law["default_race_shape"] and "never auto-cancel" in law["default_race_shape"])
check("no window machinery leaked into wfcommon (zero-loss needs no constant)",
      not hasattr(wfcommon, "AUTO_DRAIN_CLAMP_S")
      and not hasattr(wfcommon, "quorum_auto_drain_window"))

# ---- 2. the fixture adds up against its own denominators -------------------
check("would-cancel partition: late_done + other == total",
      m["would_cancel_late_done"] + m["would_cancel_other"] == m["would_cancel_items_total"] == 8)
check("replayed denominator: 16 waves / 81 items, 0 never-settled",
      m["waves_replayed"] == 16 and m["items_replayed"] == 81 and m["never_settled_waves"] == 0)
_er = m["cancel_after_landing_executor"]
check("executor-definition cal: 0 receipts cancelled after landing over the full 673-item census",
      _er["count"] == 0 and _er["denominator_items"] == 673 and _er["rate"] == round(_er["count"] / _er["denominator_items"], 6))
_rr = m["cancel_after_landing_reissue"]
check("reissue-definition cal: late_done 6/81 = 0.074074 (sensitivity band 0.049383..0.098765)",
      _rr["late_done_count"] == m["would_cancel_late_done"]
      and _rr["denominator_items"] == m["items_replayed"]
      and _rr["rate"] == round(_rr["late_done_count"] / _rr["denominator_items"], 6)
      and _rr["sensitivity_rate_range"][0] <= _rr["rate"] <= _rr["sensitivity_rate_range"][1],
      json.dumps(_rr))
check("time saved is a positive, wave-attributed sum (6 faster waves of 16)",
      m["time_saved_seconds"] > 0 and m["waves_faster"] == 6
      and m["median_faster_seconds"] < m["max_faster_seconds"])

# ---- 3. the owner's zero-loss gate, stated as arithmetic -------------------
g = m["zero_loss_gate"]
check("ZERO-LOSS GATE: the shipped default drops zero completed answers",
      g["completed_answers_dropped_by_shipped_default"] == 0)
check("the gate's counterexample is the measured shape's own late_done count (6)",
      g["would_drop_under_measured_clamped_drain"] == m["would_cancel_late_done"] == 6)
check("the gate is cited by the two owner comment ids on this bead",
      len(g["owner_comments"]) == 2 and all(len(c.split(" ")[0]) == 36 for c in g["owner_comments"]),
      json.dumps(g["owner_comments"])[:160])

# ---- 4. provenance pins (a fixture that forgot its source is a rumor) -------
p = fx["provenance"]
check("provenance names the closed measurement and its result hash",
      p["bead"] == "bd_2026-11-13-8gx"
      and len(p["results_sha256"]) == 64
      and "3ia" in p["owner_ruling"], p.get("owner_ruling", ""))

print(("" if ok else "FAILURES PRESENT ") + "DONE")
sys.exit(0 if ok else 1)
