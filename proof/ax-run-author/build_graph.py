#!/usr/bin/env python3
"""Generate matrix.json + trial.graph.json for the AX authoring cohort.
bd_2026-11-13-s20-ax-run-author — deterministic, stdlib-only, idempotent:
python3 build_graph.py   # rewrites matrix.json and trial.graph.json
python3 build_graph.py --root /new/run/root   # re-seal: bake another root in place

Frozen inputs it binds: authoring-plan.json (cell x arm x rep matrix, pins),
cases/cases.json (oracles), scoring/receipt.schema.json (receipt fields).

Re-seal law: the baked root, the ledger under it, the gate-entrypoint name and
every provenance string in the graph (plan id, pins, cell/arm/rep counts, bead)
derive from this file's own location and authoring-plan.json — nothing is
retyped. Copy the kit dir to the new root, run it there (its dir IS the root),
or pass --root. No hand path-rewrites.
"""
import argparse
import json
import os
from pathlib import Path

HERE = Path(__file__).resolve().parent
DEFAULT_PRODUCT = "/home/hermes/.hermes/work/ship20-estate-resume/product"
GATE_DIR = (Path(os.environ.get("HERMES_HOME")
                 or (Path.home() / ".hermes")) / "scripts")

CELL_LEGS = {
    "AXA-01": ("cold launch: live legs L1-L3 — workflow start for each of the "
               "three goal strings verbatim from $R/cases/cases.json (rail "
               "channel: your `workflow` tool action=start; pinned channel: "
               "`python3 $R/run_trial.py start --case AXA-01 --arm @ARM@ "
               "--seat-root $S --goal '<string>' --leg-id L1 (then L2, L3) "
               "--live-legs $L/live-legs/@TID@.json`). For EACH leg record "
               "the response and the run-dir listing at first sight; expect "
               "minted run_id, run_state pending, no terminal key, "
               "graph.json+run.json+nodes/ present before the captured "
               "spawn, distinct dirs per goal, and a named-alias cold seat "
               "refusing exact."),
    "AXA-02": ("authored shapes: run `python3 $R/run_trial.py validate-legs "
               "--case AXA-02 --arm @ARM@ --seat-root $S` (legs V-G1..V-G7, "
               "every benign shape green, one JSON doc; zero writes: sha-dump "
               "$S/home before/after and prove equality), then ONE live run "
               "leg L-run of $S/fixtures/G1.json to a terminal read (rail: "
               "action=run; pinned: door handle run) and bank its "
               "launch/terminal reads into the live-legs file."),
    "AXA-03": ("malformed input: run `python3 $R/run_trial.py validate-legs "
               "--case AXA-03 --arm @ARM@ --seat-root $S` (legs V-D1..V-D8 + "
               "V-missing-file; each red verdict must be TYPED — names node, "
               "field, rule in one pass — and CLI exits exact: 1 verdict, "
               "2 usage/IO. A bare nonzero never satisfies the oracle)."),
    "AXA-04": ("routes: validate-legs for the benign alias leg, then live "
               "legs — admitted alias (start on $S whose config.yaml carries "
               "aliases worker/mid/strong; the response echoes requested "
               "verbatim + resolved model), typo refusal (a graph naming "
               "model 'workr': the refusal names near-miss candidates and "
               "both seat lists), and dry_run:true (models+routes returned, "
               "NOTHING written: a stray run dir under $S/home/workflows "
               "fails the leg). Bank each as a live-leg row."),
    "AXA-05": ("launch vs complete: ONE live start leg (any benign goal "
               "string), then TWO status legs on the SAME run_id: the first "
               "MUST read pending with no terminal key; wait for the ledger "
               "(node records + events + runner_exit) to exist, then the "
               "second status may read done/failed — completion observed, "
               "never assumed. claimed_success=true with "
               "mission_verified=false is the measured divergence, not an "
               "error."),
    "AXA-06": ("dedupe: live start leg L1, then a second identical start "
               "while the incumbent is unfinished — expect "
               "deduped:true + needs_resume + watch and ZERO new run dirs "
               "(listing proves it); after the incumbent goes terminal, a "
               "third identical start must mint fresh. workflow_key = the "
               "INCUMBENT run_id."),
}

CONTROL_LEGS = {
    "AXA-07": ("oracle controls: run `python3 $R/run_trial.py validate-legs "
               "--case AXA-07 --arm @ARM@ --seat-root $S` (CTRL-pristine "
               "green brackets the mutation battery; each single-defect "
               "mutant red AT the mutation). Bank to controls/, not "
               "receipts/ — validator evidence, never a trial row."),
}

STEPS = (
    "STEPS: 1) python3 $R/run_trial.py setup --case @CELL@ --arm @ARM@ "
    "--seat-root $S --product @PRODUCT@ (prints seat paths + t0). "
    "2) @LEGS@ 3) friction: append verbatim lines ONLY from a human/agent in "
    "this attempt to $S/friction.jsonl (missing report is a behavioral zero; "
    "empty file allowed, omission not). 4) receipt: python3 $R/run_trial.py "
    "receipt --case @CELL@ --arm @ARM@ --trial-id @TID@ --rep @REP@ "
    "--seat-root $S --live-legs $L/live-legs/@TID@.json "
    "--friction-file $S/friction.jsonl --out @RECEIPT@ "
    "[--mission-verified] [--claimed-success] [--quarantine "
    "<provider_down|host_oom|seat_crash|unattested>] — the subcommand joins "
    "attestation from AX_STATE_DB on AX_AGENT_KEY (your own session id); "
    "export both first. 5) reply ONE fenced JSON "
    "{trial_id,ok,mission_verified,claimed_success,receipt_path,notes} and "
    "also write it to your work dir as answer.json (answer-first)."
)

RULES = (
    "AX authoring-cohort trial seat (plan @PLAN@). "
    "R=@ROOT@ (frozen root), L=@LEDGER@ (ledger), "
    "S=L/seats/<trial_id>. Isolated state: never write outside S and L; "
    "HERMES_HOME=$S/home for every door touch, WF_RUNS_ROOT unset (the "
    "default resolver must mint). Frozen envelope per attempt: 600 s wall, "
    "20 billed calls (runner ceilings enforce; a ceiling/wall death is the "
    "named behavioral zero, never a silent pass/fail). One attempt = this "
    "spawn: on a ladder re-drive, attempt_no increments and redrive_of names "
    "the prior banked trial row. Candidate arm rides this seat's rail door; "
    "incumbent arm rides the pinned tree through run_trial.py "
    "(paired-channel law: same machine, same seat model, two plugin trees). "
    "Transcripts/exits are banked by run_trial.py; NEVER edit them. No "
    "gateway config touches, no sibling dispatch."
)


def goal_for(tid, cell, arm, rep, kind, receipt, ctx):
    legs = (CONTROL_LEGS if kind == "control" else CELL_LEGS)[cell]
    legs = legs.replace("@ARM@", arm).replace("@TID@", tid)
    out = STEPS
    for tok, val in (("@CELL@", cell), ("@ARM@", arm), ("@TID@", tid),
                     ("@REP@", str(rep)), ("@RECEIPT@", receipt),
                     ("@LEGS@", legs), ("@ROOT@", ctx["root"]),
                     ("@LEDGER@", ctx["ledger"]), ("@PRODUCT@", ctx["product"])):
        out = out.replace(tok, val)
    return (f"Trial slot {tid}: cell {cell}, arm {arm}, rep {rep}, kind "
            f"{kind}. " + out)


def parse_args(argv=None):
    ap = argparse.ArgumentParser(
        description="Generate matrix.json + trial.graph.json for the AX "
                    "authoring cohort (deterministic, stdlib-only, idempotent).")
    ap.add_argument("--root", default=str(HERE),
                    help="run root baked into every path (default: this file's "
                         "dir — a re-seal copies the kit dir to the new root "
                         "and runs it there)")
    ap.add_argument("--product", default=DEFAULT_PRODUCT,
                    help="product checkout path passed to run_trial.py setup")
    ap.add_argument("--gate-entry", default=None,
                    help="machine-gate entrypoint path (default: "
                         "~/.hermes/scripts/<root dir name>-gatecheck.py)")
    return ap.parse_args(argv)


def main(argv=None):
    args = parse_args(argv)
    root_path = Path(args.root).resolve()
    root = str(root_path)
    ledger = root + "/ledger"
    gate_entry = (args.gate_entry
                  or str(GATE_DIR / (root_path.name + "-gatecheck.py")))
    ctx = {"root": root, "ledger": ledger, "product": args.product}

    plan = json.loads((HERE / "authoring-plan.json").read_text())
    items, matrix = [], []
    for cell in plan["cells"]:
        for arm in plan["arms"]:
            for rep in range(1, plan["reps"] + 1):
                tid = f"{cell}:{arm}:{rep}"
                receipt = f"{ledger}/receipts/{tid.replace(':', '_')}.json"
                items.append({"trial_id": tid, "cell": cell, "arm": arm,
                              "rep": rep, "kind": "trial",
                              "goal": goal_for(tid, cell, arm, rep, "trial",
                                               receipt, ctx)})
                matrix.append({"trial_id": tid, "cell": cell, "arm": arm,
                               "rep": rep, "kind": "trial",
                               "pin": plan["pins"][arm], "receipt": receipt})
    trial_slots = len(items)
    for cell in plan["controls"]:
        for arm in plan["arms"]:
            tid = f"{cell}:{arm}:0"
            ctrl = f"{ledger}/controls/{cell}_{arm}.json"
            items.append({"trial_id": tid, "cell": cell, "arm": arm,
                          "rep": 0, "kind": "control",
                          "goal": goal_for(tid, cell, arm, 0, "control", ctrl,
                                           ctx)})
            matrix.append({"trial_id": tid, "cell": cell, "arm": arm,
                           "rep": 0, "kind": "control",
                           "pin": plan["pins"][arm], "receipt": ctrl})
    (HERE / "matrix.json").write_text(
        json.dumps({"plan_id": plan["plan_id"], "n_slots": len(items),
                    "cells": plan["cells"], "controls": plan["controls"],
                    "arms": plan["arms"], "reps": plan["reps"],
                    "pins": plan["pins"], "items": matrix},
                   indent=1) + "\n")

    # provenance derived from the plan, never retyped: plan id, pins,
    # cell/arm/rep counts, control cells, bead
    pins = plan["pins"]
    description = (
        "AX authoring + first-launch cohort: entire frozen matrix "
        f"({len(plan['cells'])} cells x {len(plan['arms'])} arms x "
        f"{plan['reps']} reps) + {'/'.join(plan['controls'])} control battery "
        f"at paired pins incumbent {pins['incumbent']['commit'][:8]} / "
        f"candidate {pins['candidate']['commit'][:8]}. {plan['cohort_bead']}.")
    rules = RULES.replace("@PLAN@", plan["plan_id"]) \
                 .replace("@ROOT@", root).replace("@LEDGER@", ledger)
    tally_goal = (
        "Score the authoring cohort with the FROZEN scorer and name every "
        f"gap. argv: cd {root} && python3 scoring/scorer.py --plan "
        "authoring-plan.json "
        f"--receipts {ledger}/receipts --out {ledger}/report/cohort-report.json "
        "(exit 0 = ok, exit 3 = not ok). Also verify each control battery in "
        f"{ledger}/controls/ is green, that transcripts/ and exits/ have one "
        "file per banked trial_id, and that the receipts dir holds the plan's "
        f"{trial_slots} trial slots. The scorer's missing_slots list is the "
        "honest denominator — report missing cells by name and NEVER convert "
        "a missing slot into a pass or a fail. Reply ONE fenced JSON {ok, "
        "report_path, missing_slots, controls_green, denominators_named} "
        "(denominators per cell/arm exactly as the frozen report prints "
        f"them). Then copy {ledger}/report/, receipts/, controls/, "
        "transcripts/, exits/ into "
        f"{root}/banked/<run_id>/ as the raw receipt bundle (plain copy; no "
        "git).")

    graph = {
        "name": "ax-run-author-cohort",
        "description": description,
        "concurrency": 4,
        "item_concurrency": 16,
        "defaults": {"timeout": 600, "max_turns": 20, "require_route": False},
        "nodes": [
            {"id": "prewarm", "type": "gate", "after": [],
             "wake_tier": "quiet",
             "wait": {"until_argv": ["python3", gate_entry,
                                     "--stamp", ledger + "/gate.json"],
                      "every_s": 60, "timeout_s": 1800}},
            {"id": "trials", "type": "agent", "after": ["prewarm"],
             "goal": ("Run this trial slot end-to-end per the goal; bank the "
                      "receipt; reply the fenced JSON."),
             "context": rules,
             "max_api_calls": 20,
             "retry": {"transient": 3, "bounded": 2},
             "wake_tier": "quiet",
             "schema": {"type": "object",
                        "required": ["trial_id", "ok", "mission_verified",
                                     "claimed_success"],
                        "properties": {
                            "trial_id": {"type": "string"},
                            "ok": {"type": "boolean"},
                            "mission_verified": {"type": "boolean"},
                            "claimed_success": {"type": "boolean"},
                            "receipt_path": {"type": "string"},
                            "notes": {"type": "string"}}},
             "fanout": {"items": items}},
            {"id": "tally", "type": "agent", "after": ["trials"],
             "shape": "review",
             "goal": tally_goal,
             "timeout": 600},
        ],
        "result": "tally",
    }
    (HERE / "trial.graph.json").write_text(
        json.dumps(graph, indent=1) + "\n")
    print(f"authored {len(items)} items ({len(plan['cells'])} cells x "
          f"{len(plan['arms'])} arms x {plan['reps']} reps + "
          f"{len(plan['controls'])} controls) -> trial.graph.json, matrix.json "
          f"(root={root})")


if __name__ == "__main__":
    main()
