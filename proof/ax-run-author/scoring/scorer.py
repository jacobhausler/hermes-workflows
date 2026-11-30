#!/usr/bin/env python3
"""AX cohort scorer — frozen under ax/scoring/AX-CONTRACT.md (2026-11-26).

Deterministic, stdlib-only. Refuses evidence before tallying: duplicate
trial_ids and duplicate-slot submissions (Amendment A1, AX-CONTRACT.md §9:
one attempt_no banked twice, a re-drive reusing the slot's agent_key, or an
unchained redrive_of) are REJECTED at real counts with named reasons;
contract-shaped attempt chains — the same slot carrying distinct durable raw
attempts with fresh identities and intact redrive_of links — are ONE
canonical slot outcome (the first accepted attempt, bound to its exact
trial_id), never duplicate rejects, and never double-counted. Planned slots
absent from the bank are reported MISSING with exact ids. Rates always carry
{numerator, denominator, excluded} and the denominator is the frozen planned
slot count — quarantined and unattested rows stay in it and are itemised by
reason (contract §3). Retried slots and retry storms are counted across
DURABLE RAW ATTEMPT ROWS, before any per-slot canonical fold (contract §4).
Cells below n_min report `insufficient` and carry no median and no
percentage. Environment-collision quarantines never enter a median.

Usage: scorer.py --plan cell-plan.json --receipts DIR [--out report.json]
DIR holds one *.json file per trial receipt (or a receipts.jsonl).
"""
import argparse
import json
import os
import statistics
import sys
from collections import Counter, defaultdict

REQUIRED = ["trial_id", "cell", "arm", "rep", "attempt_no", "agent_key",
            "task_key", "workflow_key", "accounting_key", "dispatch_s",
            "seat_s", "attestation", "mission_verified", "claimed_success",
            "calls_to_mission", "imputed", "quarantine_class",
            "friction_lines"]
ATTEST_REQUIRED = ["served_model", "billing_provider", "api_call_count",
                   "tool_call_count", "endpoint"]
QUARANTINE_CLASSES = {None, "provider_down", "host_oom", "seat_crash",
                      "unattested"}
TAX = {"blocking": 3, "workarounded": 2, "cosmetic": 1}


def _adjudicable(row):
    """§3 exclusion test: adjudicable iff not quarantined and attested."""
    return (row["quarantine_class"] is None
            and row["attestation"]["api_call_count"] > 0)


def load_rows(receipts_dir):
    rows, pathless = [], 0
    for name in sorted(os.listdir(receipts_dir)):
        p = os.path.join(receipts_dir, name)
        if name.endswith(".jsonl"):
            with open(p) as f:
                for i, line in enumerate(f):
                    line = line.strip()
                    if line:
                        rows.append((f"{name}:{i}", json.loads(line)))
        elif name.endswith(".json"):
            with open(p) as f:
                rows.append((name, json.load(f)))
    out = []
    for src, r in rows:
        missing = [k for k in REQUIRED if k not in r]
        if missing:
            raise ValueError(f"row {src}: missing fields {missing}")
        att = r["attestation"]
        amissing = [k for k in ATTEST_REQUIRED if k not in att]
        if amissing:
            raise ValueError(f"row {src}: attestation missing {amissing}")
        if r["quarantine_class"] not in QUARANTINE_CLASSES:
            raise ValueError(f"row {src}: unknown quarantine_class")
        out.append((src, r))
    return out


def expected_slots(plan):
    return {(c, a, r) for c in plan["cells"] for a in plan["arms"]
            for r in range(1, plan["reps"] + 1)}


def pct(values, q):
    """Nearest-rank percentile (frozen: this exact rule, no interpolation)."""
    s = sorted(values)
    idx = max(0, min(len(s) - 1, int(q * len(s) + 0.999999) - 1))
    return s[idx]


def score(plan, rows):
    report = {"rejects": {"duplicate_trial_id": {}, "duplicate_slot": {},
                          "schema_violations": []},
              "missing_slots": [], "billing_bleed": [], "cells": {},
              "controls": {}, "totals": {}}

    # 1. duplicate trial_ids at real counts (first copy resident)
    tid_counts = Counter(r["trial_id"] for _, r in rows)
    report["rejects"]["duplicate_trial_id"] = {
        t: c - 1 for t, c in sorted(tid_counts.items()) if c > 1}

    # 2. (Amendment A1, AX-CONTRACT.md §9) Slot attempt chains: rows sharing
    # one (cell, arm, rep) are ONE canonical slot outcome iff the chain is
    # contract-shaped — pairwise-distinct attempt_no, pairwise-distinct
    # agent_key (a redrive gets a fresh id, §2), and every attempt above the
    # lowest banked one linked by redrive_of to the banked trial_id of
    # attempt k-1. Anything else is a duplicate-slot rejection at REAL
    # count, with reasons named: duplicate_attempt_id (one attempt_no
    # banked twice), identity_reuse (agent_key not fresh on the slot),
    # unchained (redrive_of does not link the banked k-1 attempt). Rejected
    # rows are never resident and never join an outcome. Each accepted chain
    # yields exactly one canonical row — the FIRST ACCEPTED attempt
    # (quarantine_class null and api_call_count > 0, lowest attempt_no
    # first; else the lowest accepted attempt) — so the first accepted
    # result stays bound to one exact attempt even after retries, and no
    # aggregate double-counts a retried slot. The raw attempt history is
    # disclosed in full under `attempt_chains`.
    slot_rows = defaultdict(list)
    for src, r in rows:
        slot_rows[(r["cell"], r["arm"], r["rep"])].append((src, r))
    reasons = Counter()
    chains = {}
    resident = {}
    for key, group in sorted(slot_rows.items()):
        by_atn, extras, seen_agents = {}, [], set()
        for src, r in group:  # bank file order breaks identity ties
            if r["agent_key"] in seen_agents:
                extras.append((src, r, "identity_reuse"))
                continue
            if r["attempt_no"] in by_atn:
                extras.append((src, r, "duplicate_attempt_id"))
                continue
            seen_agents.add(r["agent_key"])
            by_atn[r["attempt_no"]] = (src, r)
        accepted, atns = {}, sorted(by_atn)
        canon_an = None
        if atns:
            accepted[atns[0]] = by_atn[atns[0]]
            for an in atns[1:]:
                src, r = by_atn[an]
                prev = accepted.get(an - 1)
                if prev is not None and r.get("redrive_of") == prev[1]["trial_id"]:
                    accepted[an] = (src, r)
                else:
                    extras.append((src, r, "unchained"))
            canon_an = next((an for an in sorted(accepted)
                             if _adjudicable(accepted[an][1])), min(accepted))
            resident[key] = accepted[canon_an]
        for _, r, why in sorted(extras, key=lambda e: (e[1]["attempt_no"],
                                                       e[1]["trial_id"], e[0])):
            reasons[why] += 1
        if extras:
            report["rejects"]["duplicate_slot"][
                f"{key[0]}|{key[1]}|{key[2]}"] = len(extras)
        if len(group) > 1:
            chains[f"{key[0]}|{key[1]}|{key[2]}"] = {
                "raw_rows": len(group),
                "canonical_trial_id": accepted[canon_an][1]["trial_id"],
                "canonical_attempt_no": canon_an,
                "attempts": (
                    [{"attempt_no": an,
                      "trial_id": accepted[an][1]["trial_id"],
                      "quarantine_class": accepted[an][1]["quarantine_class"],
                      "accepted": True} for an in sorted(accepted)] +
                    [{"attempt_no": r["attempt_no"], "trial_id": r["trial_id"],
                      "quarantine_class": r["quarantine_class"],
                      "accepted": False}
                     for _, r, _ in sorted(
                         extras, key=lambda e: (e[1]["attempt_no"],
                                                e[1]["trial_id"], e[0]))]),
            }
    if reasons:
        report["rejects"]["duplicate_slot_reasons"] = dict(sorted(reasons.items()))
    if chains:
        report["attempt_chains"] = chains

    # 3. billing bleed: one accounting_key claimed by 2+ agent_keys
    acct = defaultdict(set)
    for _, r in rows:
        acct[r["accounting_key"]].add(r["agent_key"])
    report["billing_bleed"] = sorted(
        k for k, agents in acct.items() if len(agents) > 1)

    # 4. missing slots vs the frozen plan
    exp = expected_slots(plan)
    report["missing_slots"] = sorted(f"{c}|{a}|{r}" for (c, a, r)
                                     in exp - set(resident))

    # 4b. retries are counted over the full durable bank BEFORE the
    # one-row-per-slot residency fold: a bounded re-drive is a raw attempt
    # row with attempt_no > 1, and a storm is more than 3 of them on one
    # slot (contract §4). Counting on `usable` would only ever see the
    # single surviving copy and make the >3 check unreachable.
    raw_redrives = Counter((r["cell"], r["arm"], r["rep"])
                           for _, r in rows if r["attempt_no"] > 1)
    missing_by_cell = Counter((c, a) for (c, a, _)
                              in exp - set(resident))

    # 5. per-cell/arm adjudication
    by_cell = defaultdict(list)
    for (c, a, r), (src, row) in resident.items():
        by_cell[(c, a)].append(row)
    for (c, a), rs in sorted(by_cell.items()):
        excluded = Counter()
        usable = []
        for row in rs:
            if row["quarantine_class"] is not None:
                excluded[row["quarantine_class"]] += 1
                continue
            if row["attestation"]["api_call_count"] <= 0:
                excluded["unattested"] += 1
                continue
            usable.append(row)
        n = len(usable)
        planned = plan["reps"]
        denom = {"planned": planned, "adjudicable": n,
                 "excluded": dict(excluded),
                 "missing": missing_by_cell.get((c, a), 0)}
        cell = {"denominator": denom}
        if n < plan["n_min"]:
            cell["verdict"] = "insufficient"
            report["cells"][f"{c}|{a}"] = cell
            continue
        verified = [x for x in usable if x["mission_verified"]]
        imputed = [x for x in usable if x["imputed"]]
        false_success = [x for x in usable
                         if x["claimed_success"] and not x["mission_verified"]]
        wall = [x["seat_s"] for x in usable]
        first_ar = [x["attestation"].get("first_accepted_result_s")
                    for x in usable
                    if x["attestation"].get("first_accepted_result_s")
                    is not None]
        calls = [x["calls_to_mission"] for x in usable]
        tax_total, weird = 0, set()
        for x in usable:
            for line in x["friction_lines"]:
                sev = line.get("severity")
                if sev in TAX:
                    tax_total += TAX[sev]
                else:
                    weird.add(str(sev))
                    tax_total += 1
        cell_redrives = {k[2]: v for k, v in raw_redrives.items()
                         if k[0] == c and k[1] == a}
        cell.update({
            "verdict": "scored",
            "success": {"numerator": len(verified),
                        "denominator": planned,
                        "rate": round(len(verified) / planned, 4)},
            "false_success_count": len(false_success),
            "friction_tax": tax_total,
            "off_scale_severities": sorted(weird),
            "seat_s": {"p50": pct(wall, 0.50), "p95": pct(wall, 0.95),
                       "n": n},
            "calls_to_mission": {"p50": pct(calls, 0.50),
                                 "p95": pct(calls, 0.95), "n": n},
            "first_accepted_result_s": (
                {"p50": pct(first_ar, 0.50), "p95": pct(first_ar, 0.95),
                 "n": len(first_ar)} if first_ar else None),
            "retried_reps": len(cell_redrives),
            "retry_storms": sorted(rep for rep, k in cell_redrives.items()
                                   if k > 3),
            "censoring": {"imputed": len(imputed),
                          "rate": round(len(imputed) / planned, 4),
                          "headline_overridden":
                              len(imputed) / planned > 0.30},
        })
        report["cells"][f"{c}|{a}"] = cell

    # 6. baseline + interference controls
    def v(key):
        cell = report["cells"].get(key)
        return bool(cell) and cell["verdict"] == "scored"

    both = {c for c in {k.split("|")[0] for k in report["cells"]}
            if v(f"{c}|incumbent") and v(f"{c}|candidate")}
    inc = [row_ for (c, a, r), (s, row_) in resident.items() if a == "incumbent"]
    cand = [row_ for (c, a, r), (s, row_) in resident.items() if a == "candidate"]
    overlap = bool(inc) and bool(cand) and not (
        max(x["dispatch_s"] for x in inc) < min(x["dispatch_s"] for x in cand)
        or max(x["dispatch_s"] for x in cand) < min(x["dispatch_s"] for x in inc))
    zero_by_rep = Counter(r["rep"] for _, r in rows
                          if r.get("zero_reason") in
                          ("missing_friction_report", "seat_wall_timeout"))
    report["controls"] = {
        "cells_adjudicable_both_arms": sorted(both),
        "dispatch_overlap": overlap,
        "behavioral_zeros_by_rep": dict(zero_by_rep),
        "pool_position_watch": len(zero_by_rep) > 0 and
        max(zero_by_rep.values(), default=0) >= 3,
    }
    report["totals"] = {
        "planned_slots": len(exp), "resident_slots": len(resident),
        "missing": len(report["missing_slots"]),
        "duplicate_slot_extras": sum(report["rejects"]["duplicate_slot"].values()),
        "duplicate_trial_id_extras": sum(
            report["rejects"]["duplicate_trial_id"].values()),
    }
    if chains:
        report["totals"]["attempt_chains"] = len(chains)
    report["ok"] = (report["totals"]["duplicate_slot_extras"] == 0
                    and report["totals"]["duplicate_trial_id_extras"] == 0
                    and not report["missing_slots"]
                    and not report["billing_bleed"])
    return report


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--plan", required=True)
    ap.add_argument("--receipts", required=True)
    ap.add_argument("--out")
    a = ap.parse_args()
    with open(a.plan) as f:
        plan = json.load(f)
    rows = load_rows(a.receipts)
    rep = score(plan, rows)
    text = json.dumps(rep, indent=1, sort_keys=True)
    if a.out:
        with open(a.out, "w") as f:
            f.write(text + "\n")
    print(text)
    sys.exit(0 if rep["ok"] else 3)


if __name__ == "__main__":
    main()
