#!/usr/bin/env python3
"""Synthetic scorer self-test for scorer.py (AX contract 2026-11-26).

Fixtures are REAL banks written to disk: the duplicate and missing negatives
carry real records at real counts, and every assertion names the count the
scorer must rediscover (never a bare "rejected"). Rates must keep the frozen
planned denominator under exclusions (contract §3), and retries/storms must
be counted across DURABLE RAW ATTEMPTS, not the de-duplicated resident copy
(contract §4). Amendment A1 (AX-CONTRACT.md §9): distinct durable raw
attempts on one slot are ONE canonical slot outcome (first accepted
attempt, bound to its exact trial_id), NOT duplicate-slot rejects;
duplicate attempt IDs, reused agent_keys and unchained re-drives stay red
at real count, and no raw attempt row may double-count an aggregate.
Exit 0 = frozen scorer is fit to score a real wave.
"""
import json
import math
import os
import shutil
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import scorer  # noqa: E402

PLAN = {"plan_id": "selftest", "arms": ["incumbent", "candidate"],
        "cells": ["x:alpha", "x:beta"], "reps": 4, "n_min": 3,
        "ceiling_calls": 20, "envelope_s": 600}

FAILS = []


def check(name, cond, detail=""):
    status = "PASS" if cond else "FAIL"
    print(f"[{status}] {name} {detail}")
    if not cond:
        FAILS.append(name)


def row(cell, arm, rep, **kw):
    tid = kw.pop("trial_id", f"{cell}-{arm}-r{rep}")
    seat_s = kw.pop("seat_s", 100 + rep * 10)
    calls = kw.pop("calls_to_mission", 3 + rep)
    return {"trial_id": tid, "cell": cell, "arm": arm, "rep": rep,
            "attempt_no": 1, "redrive_of": None,
            "agent_key": kw.pop("agent_key", f"sess-{cell}-{arm}-{rep}"),
            "task_key": cell, "workflow_key": f"run-{cell}-{arm}-{rep}",
            "accounting_key": kw.pop("accounting_key",
                                     f"acct-{cell}-{arm}-{rep}"),
            "dispatch_s": 1000 + rep, "seat_s": seat_s,
            "attestation": {"served_model": "qwen38-next",
                            "billing_provider": "custom",
                            "api_call_count": 5, "tool_call_count": calls,
                            "endpoint": "http://seat/v1",
                            "first_accepted_result_s": seat_s - 20},
            "mission_verified": True, "claimed_success": True,
            "calls_to_mission": calls, "imputed": False,
            "quarantine_class": None,
            "friction_lines": [{"category": "docs", "severity": "cosmetic"}],
            **kw}


def bank(rows, sub):
    d = os.path.join(tempdir, sub)
    os.makedirs(d, exist_ok=True)
    for i, r in enumerate(rows):  # index-prefixed: duplicate ids stay real files
        with open(os.path.join(d, f"{i:03d}-{r['trial_id']}.json"), "w") as f:
            json.dump(r, f)
    return d


def run(rows, sub):
    return scorer.score(PLAN, scorer.load_rows(bank(rows, sub)))


def pct(values, q):  # independent oracle of the frozen nearest-rank rule
    s = sorted(values)
    return s[max(0, min(len(s) - 1, math.ceil(q * len(s)) - 1))]


tempdir = tempfile.mkdtemp(prefix="ax-selftest-")
ALL = [(c, a, r) for c in PLAN["cells"] for a in PLAN["arms"]
       for r in range(1, PLAN["reps"] + 1)]

# ---- A. clean bank: all 16 planned slots resident, no dupes, none missing
clean = []
for i, (c, a, r) in enumerate(ALL):
    fails = (c, a, r) in {("x:alpha", "incumbent", 2)}
    clean.append(row(c, a, r, mission_verified=not fails,
                     claimed_success=True,
                     friction_lines=[{"category": "gate",
                                      "severity": "blocking"}] if r == 1 else
                     [{"category": "docs", "severity": "low"}]))
rep = run(clean, "clean")
check("clean: ok", rep["ok"], str(rep["totals"]))
check("clean: zero duplicate counts",
      rep["totals"]["duplicate_slot_extras"] == 0
      and rep["totals"]["duplicate_trial_id_extras"] == 0)
check("clean: zero missing", rep["totals"]["missing"] == 0
      and rep["missing_slots"] == [])
cell = rep["cells"]["x:alpha|incumbent"]
check("clean: denominator names itself", cell["denominator"] ==
      {"planned": 4, "adjudicable": 4, "excluded": {}, "missing": 0},
      str(cell["denominator"]))
check("clean: success numerator 3/4",
      cell["success"] == {"numerator": 3, "denominator": 4, "rate": 0.75})
check("clean: false success counted separately",
      cell["false_success_count"] == 1)
seats = [r["seat_s"] for r in clean
         if (r["cell"], r["arm"]) == ("x:alpha", "incumbent")]
check("clean: p50/p95 match the oracle",
      cell["seat_s"] == {"p50": pct(seats, 0.50), "p95": pct(seats, 0.95),
                         "n": 4}, str(cell["seat_s"]))
check("clean: off-scale severity counted at 1 and named",
      cell["off_scale_severities"] == ["low"] and cell["friction_tax"] == 6,
      f'tax={cell["friction_tax"]}')
check("clean: both-arm adjudicable", rep["controls"][
    "cells_adjudicable_both_arms"] == ["x:alpha", "x:beta"])

# ---- B. DUPLICATE negative at REAL count: 3 extra records over 2 slots
dup = list(clean)
dup.append(row("x:alpha", "incumbent", 1))                      # copy 2
dup.append(row("x:alpha", "incumbent", 1, trial_id="x:alpha-incumbent-r1.b",
               agent_key="sess-dup-b"))                         # copy 3
dup.append(row("x:beta", "candidate", 3, trial_id="x:beta-candidate-r3.b",
               agent_key="sess-dup-c"))                          # copy 2
rep = run(dup, "dup")
check("dup: not ok", rep["ok"] is False)
check("dup: real counts rediscovered (2 over slot a1, 1 over slot b3)",
      rep["rejects"]["duplicate_slot"] ==
      {"x:alpha|incumbent|1": 2, "x:beta|candidate|3": 1},
      str(rep["rejects"]["duplicate_slot"]))
check("dup: duplicate trial_ids named with counts",
      rep["rejects"]["duplicate_trial_id"] ==
      {"x:alpha-incumbent-r1": 1}, str(rep["rejects"]["duplicate_trial_id"]))
check("dup: total extras = 3", rep["totals"]["duplicate_slot_extras"] == 3)

# ---- C. MISSING negative at REAL count: exactly 3 planned slots absent
miss = [r for r in clean
        if (r["cell"], r["arm"], r["rep"]) not in
        {("x:alpha", "incumbent", 1), ("x:alpha", "incumbent", 2),
         ("x:beta", "candidate", 4)}]
rep = run(miss, "miss")
check("missing: not ok", rep["ok"] is False)
check("missing: exactly 3 slot ids named",
      rep["missing_slots"] == ["x:alpha|incumbent|1", "x:alpha|incumbent|2",
                               "x:beta|candidate|4"],
      str(rep["missing_slots"]))
check("missing: total = 3", rep["totals"]["missing"] == 3)
thin = rep["cells"]["x:alpha|incumbent"]
check("missing: starved cell is insufficient, keeps its real denominator",
      thin["verdict"] == "insufficient"
      and thin["denominator"]["adjudicable"] == 2, str(thin))
check("missing: absent slots itemised as missing, distinct from excluded",
      thin["denominator"].get("missing") == 2
      and thin["denominator"]["excluded"] == {}, str(thin["denominator"]))
check("missing: insufficient cell carries no median",
      "seat_s" not in thin)

# ---- D. UNATTESTED negative: api_call_count = 0 stays in denominator
una = list(clean)
una[0] = dict(una[0], attestation={**una[0]["attestation"],
                                   "api_call_count": 0})
rep = run(una, "una")
c0 = rep["cells"]["x:alpha|incumbent"]
check("unattested: excluded as unattested, denominator planned stays 4",
      c0["denominator"] == {"planned": 4, "adjudicable": 3,
                            "excluded": {"unattested": 1}, "missing": 0},
      str(c0["denominator"]))
check("unattested: success rate uses the PLANNED denominator (2/4, not 2/3)",
      c0["success"] == {"numerator": 2, "denominator": 4, "rate": 0.5},
      str(c0["success"]))

# ---- E. QUARANTINE negative: env collision never enters a median
qua = list(clean)
qua[1] = dict(qua[1], quarantine_class="provider_down")
rep = run(qua, "qua")
cq = rep["cells"]["x:alpha|incumbent"]
check("quarantine: excluded by reason",
      cq["denominator"]["excluded"] == {"provider_down": 1})
check("quarantine: success rate uses the PLANNED denominator (3/4, not 3/3)",
      cq["success"] == {"numerator": 3, "denominator": 4, "rate": 0.75},
      str(cq["success"]))

# ---- F. CENSORING: >30% imputed overrides the headline label
cen = list(clean)
for i, r in enumerate(cen):
    if (r["cell"], r["arm"]) == ("x:alpha", "incumbent"):
        cen[i] = dict(r, imputed=True, calls_to_mission=20)
rep = run(cen, "cen")
check("censoring: headline_overridden true at 4/4 imputed",
      rep["cells"]["x:alpha|incumbent"]["censoring"] ==
      {"imputed": 4, "rate": 1.0, "headline_overridden": True})
# censoring rate also keeps the planned denominator: 3 of 4 usable imputed
# (one row unattested) is 0.75 over planned, NOT 1.0 over the shrunken base.
cen2 = [dict(r, attestation={**r["attestation"], "api_call_count": 0})
        if (r["cell"], r["arm"], r["rep"]) == ("x:alpha", "incumbent", 1)
        else r for r in cen]
rep = run(cen2, "cen2")
check("censoring: rate over planned denominator under exclusion (3/4)",
      rep["cells"]["x:alpha|incumbent"]["censoring"] ==
      {"imputed": 3, "rate": 0.75, "headline_overridden": True},
      str(rep["cells"]["x:alpha|incumbent"]["censoring"]))

# ---- G. BILLING BLEED: one accounting_key, two agent_keys
bleed = list(clean)
bleed[4] = dict(bleed[4], accounting_key=bleed[3]["accounting_key"])
rep = run(bleed, "bleed")
check("bleed: named and not ok",
      rep["billing_bleed"] == [clean[3]["accounting_key"]]
      and rep["ok"] is False, str(rep["billing_bleed"]))

# ---- H. schema refusal: a row without attestation is rejected loudly
try:
    bad = dict(clean[0])
    del bad["attestation"]
    run([bad], "bad")
    check("schema: missing attestation raises", False)
except ValueError as e:
    check("schema: missing attestation raises", "attestation" in str(e),
          str(e))

# ---- I. retry chain: retried reps and STORMS are counted across durable
# raw attempt rows, before the one-row-per-slot residency fold. A redrive is
# a fresh identity per contract §2 (new agent/task-run/accounting keys).
stor = list(clean)
stor[0] = dict(stor[0], attempt_no=2, redrive_of=stor[0]["trial_id"])
rep = run(stor, "stor")
check("retries: retried_reps = 1",
      rep["cells"]["x:alpha|incumbent"]["retried_reps"] == 1)

chain = list(clean)


def attempt_chain(cell, arm, rep_no, attempts):
    """Durable raw redrive rows attempt_no=2..attempts on one resident slot."""
    base = next(r for r in chain
                if (r["cell"], r["arm"], r["rep"]) == (cell, arm, rep_no))
    prev, extra = base["trial_id"], []
    for k in range(2, attempts + 1):
        tid = f"{base['trial_id']}-a{k}"
        extra.append(dict(base, trial_id=tid, attempt_no=k, redrive_of=prev,
                          agent_key=f"sess-{tid}",
                          accounting_key=f"acct-{tid}",
                          workflow_key=f"run-{tid}"))
        prev = tid
    return extra


# (x:alpha,incumbent,1): 5 durable raw attempts = 4 re-drives > 3 -> storm.
# (x:beta,candidate,3): 4 durable raw attempts = 3 re-drives -> boundary, no.
stormy = chain + attempt_chain("x:alpha", "incumbent", 1, 5) \
                  + attempt_chain("x:beta", "candidate", 3, 4)
rep = run(stormy, "stormy")
cs, cb = rep["cells"]["x:alpha|incumbent"], rep["cells"]["x:beta|candidate"]
check("storm: 4 durable re-drives on one slot named (rep 1)",
      cs["retry_storms"] == [1] and cs["retried_reps"] == 1,
      str(cs.get("retry_storms")))
check("storm boundary: 3 durable re-drives is NOT a storm (rep 3)",
      cb["retry_storms"] == [] and cb["retried_reps"] == 1,
      str(cb.get("retry_storms")))
check("storm A1 (amendment §9): contract-shaped chains are ONE canonical "
      "slot outcome — no duplicate-slot extras, bank scores ok",
      rep["rejects"]["duplicate_slot"] == {} and rep["ok"] is True,
      f'dup={rep["rejects"]["duplicate_slot"]} ok={rep["ok"]}')
ch = rep.get("attempt_chains") or {}
c1 = ch.get("x:alpha|incumbent|1") or {}
c3 = ch.get("x:beta|candidate|3") or {}
check("storm A1: attempt history disclosed at real count (5 and 4 raw rows, "
      "canonical bound to first accepted attempt)",
      c1.get("raw_rows") == 5 and c1.get("canonical_attempt_no") == 1
      and c1.get("canonical_trial_id") == "x:alpha-incumbent-r1"
      and len(c1.get("attempts") or ()) == 5 and c3.get("raw_rows") == 4,
      str(rep.get("attempt_chains")))
check("storm A1: no double count — 16 slots, cell sees one outcome per slot",
      rep["totals"]["resident_slots"] == 16 and cs["denominator"] ==
      {"planned": 4, "adjudicable": 4, "excluded": {}, "missing": 0}
      and rep["totals"].get("attempt_chains") == 2,
      str(rep["totals"]))
check("storm: success rate over planned, unmoved by raw attempt rows",
      cs["success"] == {"numerator": 3, "denominator": 4, "rate": 0.75},
      str(cs["success"]))

# ---- J. Amendment A1 RED negative: duplicate ATTEMPT ID (same attempt_no
# on one slot with fresh trial/agent keys) stays red at real count.
slot_j = next(r for r in clean
              if (r["cell"], r["arm"], r["rep"]) == ("x:beta", "incumbent", 2))
jdup = list(clean)
jdup.append(dict(slot_j, trial_id=slot_j["trial_id"] + ".j",
                 agent_key="sess-j-dup", accounting_key="acct-j-dup",
                 workflow_key="run-j-dup"))
rep = run(jdup, "j")
check("J duplicate attempt id: red at real count, reason named, not ok",
      rep["rejects"]["duplicate_slot"] == {"x:beta|incumbent|2": 1}
      and rep["rejects"].get("duplicate_slot_reasons") ==
          {"duplicate_attempt_id": 1} and rep["ok"] is False
      and (rep.get("attempt_chains") or {}).get("x:beta|incumbent|2", {}).get(
          "attempts") ==
          [{"attempt_no": 1, "trial_id": slot_j["trial_id"],
            "quarantine_class": None, "accepted": True},
           {"attempt_no": 1, "trial_id": slot_j["trial_id"] + ".j",
            "quarantine_class": None, "accepted": False}],
      str(rep["rejects"]))

# ---- K. RED negative: an attempt whose redrive_of does not link the
# banked k-1 attempt is unchained — rejected, disclosed, never resident.
slot_k = next(r for r in clean
              if (r["cell"], r["arm"], r["rep"]) == ("x:alpha", "incumbent", 3))
kdup = list(clean)
kdup.append(dict(slot_k, trial_id=slot_k["trial_id"] + ".a3", attempt_no=3,
                 redrive_of=slot_k["trial_id"],  # skips banked attempt 2
                 agent_key="sess-k-a3", accounting_key="acct-k-a3",
                 workflow_key="run-k-a3"))
rep = run(kdup, "k")
check("K unchained attempt: red with reason, accepted base stays resident",
      rep["rejects"]["duplicate_slot"] == {"x:alpha|incumbent|3": 1}
      and rep["rejects"].get("duplicate_slot_reasons") == {"unchained": 1}
      and rep["ok"] is False
      and (rep.get("attempt_chains") or {}).get(
          "x:alpha|incumbent|3", {}).get("canonical_trial_id")
          == slot_k["trial_id"]
      and rep["cells"]["x:alpha|incumbent"]["denominator"]["adjudicable"] == 4
      and rep["missing_slots"] == [], str(rep["rejects"]))

# ---- L. RED negative: a chain row reusing the slot's agent_key violates
# the fresh-identity rule (§2 "a redrive gets a fresh id") — red.
slot_l = next(r for r in clean
              if (r["cell"], r["arm"], r["rep"]) == ("x:alpha", "incumbent", 4))
ldup = list(clean)
ldup.append(dict(slot_l, trial_id=slot_l["trial_id"] + ".a2", attempt_no=2,
                 redrive_of=slot_l["trial_id"],  # agent_key NOT fresh
                 accounting_key="acct-l-a2", workflow_key="run-l-a2"))
rep = run(ldup, "l")
check("L reused agent_key on re-drive: red with reason identity_reuse",
      rep["rejects"]["duplicate_slot"] == {"x:alpha|incumbent|4": 1}
      and rep["rejects"].get("duplicate_slot_reasons") == {"identity_reuse": 1}
      and rep["ok"] is False, str(rep["rejects"]))

# ---- M. First accepted result stays bound to ONE exact attempt even after
# retry: attempt 1 quarantined (raw history, first_ar 999), linked attempt
# 2 accepted (first_ar 777) — the slot's outcome and metrics use attempt 2
# exactly once; the raw failed attempt is neither an excluded row nor a
# second outcome.
slot_m = next(r for r in clean
              if (r["cell"], r["arm"], r["rep"]) == ("x:alpha", "incumbent", 4))
m1 = dict(slot_m, quarantine_class="provider_down", seat_s=999,
          attestation={**slot_m["attestation"], "first_accepted_result_s": 999})
m2 = dict(slot_m, trial_id=slot_m["trial_id"] + ".a2", attempt_no=2,
          redrive_of=slot_m["trial_id"], seat_s=140,
          agent_key="sess-m-a2", accounting_key="acct-m-a2",
          workflow_key="run-m-a2",
          attestation={**slot_m["attestation"], "first_accepted_result_s": 777})
mand = [m1 if r is slot_m else r for r in clean] + [m2]
rep = run(mand, "m")
cm = rep["cells"]["x:alpha|incumbent"]
check("M canonical = first ACCEPTED attempt; bank ok, no duplicate reject",
      rep["ok"] is True and rep["rejects"]["duplicate_slot"] == {}
      and (rep.get("attempt_chains") or {}).get(
          "x:alpha|incumbent|4", {}).get("canonical_trial_id") == m2["trial_id"]
      and (rep.get("attempt_chains") or {}).get(
          "x:alpha|incumbent|4", {}).get("canonical_attempt_no") == 2
      and (rep.get("attempt_chains") or {}).get(
          "x:alpha|incumbent|4", {}).get("raw_rows") == 2,
      str(rep.get("attempt_chains")))
check("M one outcome only: adjudicable 4, no excluded row for raw failed attempt",
      cm["denominator"] == {"planned": 4, "adjudicable": 4,
                            "excluded": {}, "missing": 0},
      str(cm["denominator"]))
check("M metrics bound to canonical attempt (first_ar 777 in, 999 out)",
      cm["first_accepted_result_s"] ==
      {"p50": pct([90, 100, 110, 777], 0.50),
       "p95": pct([90, 100, 110, 777], 0.95), "n": 4}
      and 999 not in (cm["seat_s"]["p50"], cm["seat_s"]["p95"]),
      str(cm["first_accepted_result_s"]))
check("M retried but no storm (1 durable re-drive)",
      cm["retried_reps"] == 1 and cm["retry_storms"] == [])

# ---- N. Chain where NO attempt adjudicates: canonical falls back to the
# lowest accepted attempt; exactly one exclusion row, denominator reconciles.
slot_n = next(r for r in clean
              if (r["cell"], r["arm"], r["rep"]) == ("x:beta", "candidate", 2))
n1 = dict(slot_n, quarantine_class="provider_down")
n2 = dict(slot_n, trial_id=slot_n["trial_id"] + ".a2", attempt_no=2,
          redrive_of=slot_n["trial_id"], quarantine_class="seat_crash",
          agent_key="sess-n-a2", accounting_key="acct-n-a2",
          workflow_key="run-n-a2")
nand = [n1 if r is slot_n else r for r in clean] + [n2]
rep = run(nand, "n")
cn = rep["cells"]["x:beta|candidate"]
check("N all-attempts-quarantined: one canonical (attempt 1), one exclusion",
      rep["ok"] is True
      and cn["denominator"] == {"planned": 4, "adjudicable": 3,
                                "excluded": {"provider_down": 1}, "missing": 0}
      and (rep.get("attempt_chains") or {}).get(
          "x:beta|candidate|2", {}).get("canonical_attempt_no") == 1
      and [a["quarantine_class"] for a in
           (rep.get("attempt_chains") or {}).get(
               "x:beta|candidate|2", {}).get("attempts") or ()] ==
          ["provider_down", "seat_crash"],
      str(cn["denominator"]))
check("N planned = adjudicable + excluded + missing reconciles per cell",
      cn["denominator"]["planned"] ==
      cn["denominator"]["adjudicable"] + sum(cn["denominator"]["excluded"].values())
      + cn["denominator"]["missing"])

# ---- O. Amendment A1 within ONE receipt file: a chain carried in a single
# receipts.jsonl is admitted as one slot outcome, not duplicate submissions.
obase = [r for r in clean
         if (r["cell"], r["arm"], r["rep"]) != ("x:beta", "candidate", 1)]
oc1 = next(r for r in clean
           if (r["cell"], r["arm"], r["rep"]) == ("x:beta", "candidate", 1))
oc2 = dict(oc1, trial_id=oc1["trial_id"] + ".a2", attempt_no=2,
           redrive_of=oc1["trial_id"], agent_key="sess-o-a2",
           accounting_key="acct-o-a2", workflow_key="run-o-a2")
oc3 = dict(oc2, trial_id=oc1["trial_id"] + ".a3", attempt_no=3,
           redrive_of=oc2["trial_id"], agent_key="sess-o-a3",
           accounting_key="acct-o-a3", workflow_key="run-o-a3")
d_o = os.path.join(tempdir, "o")
os.makedirs(d_o)
for i, r in enumerate(obase):
    with open(os.path.join(d_o, f"{i:03d}-{r['trial_id']}.json"), "w") as f:
        json.dump(r, f)
with open(os.path.join(d_o, "receipts.jsonl"), "w") as f:
    for r in (oc1, oc2, oc3):
        f.write(json.dumps(r) + "\n")
rep = scorer.score(PLAN, scorer.load_rows(d_o))
check("O chain inside one receipts.jsonl admitted, disclosed, bank ok",
      rep["ok"] is True and rep["rejects"]["duplicate_slot"] == {}
      and (rep.get("attempt_chains") or {}).get(
          "x:beta|candidate|1", {}).get("raw_rows") == 3
      and (rep.get("attempt_chains") or {}).get(
          "x:beta|candidate|1", {}).get("canonical_attempt_no") == 1
      and rep["cells"]["x:beta|candidate"]["retried_reps"] == 1,
      str(rep["rejects"]))

shutil.rmtree(tempdir, ignore_errors=True)
print("SELFTEST", "PASS" if not FAILS else f"FAIL {FAILS}")
sys.exit(0 if not FAILS else 1)
