# AX authoring cohort — trial artifacts (proof lane)

Bead: `bd_2026-11-13-s20-ax-run-author` (open). This lane is the write scope
`@ax-seats` (ship-2.0/atomic-slices.tsv row `ax-run-author`) materialized in
the product repo — precedent: the ops sibling lane `proof/ax-run-ops/`.

What this cohort is: the entire frozen authoring matrix on BOTH pins
(incumbent `9d84714f` tree `8325c0ea`, candidate `93701e6` tree `34d75ecd`),
with isolated state, measured actual models, per-trial transcripts/exit and
verbatim feedback. 6 trial cells (AXA-01..06) x 2 arms x 10 reps = 120 slots;
AXA-07 is the case set's own control battery (1 leg per arm) and is validator
evidence, never a trial row (regression-guard law, AX-CONTRACT §8).

## Layout

| file | owns |
|---|---|
| `trial.graph.json` | the launchable hermes-workflows graph (baked 122 fan-out items; `item_concurrency: 16` graph-level; machine `prewarm` gate `wait:{until_argv}` carries no question/options; `result: tally`) |
| `matrix.json` | the slot binding: trial_id -> (cell, arm, rep, pin, receipt path) — single source, generated |
| `build_graph.py` | regenerates both files deterministically from `authoring-plan.json` |
| `authoring-plan.json` | the scorer's `--plan` for this cohort (frozen schema instance of `ax/scoring/cell-plan.json`; NOT an amendment) |
| `run_trial.py` | per-slot driver: `setup` / `validate-legs` / `start` / `status` / `receipt` (paired channels: rail door for candidate, pinned-tree door import for incumbent) |
| `gatecheck.py` | machine-gate probe (§7.3: disk, load, MemAvailable, prior-invocation terminal record) |
| `launch.sh` | materializes this lane at the root given as its one argument (`sh launch.sh <run-root>`; env `AX_TRIAL_ROOT` works too) — ledger skeleton `$L = $R/ledger`, gate entrypoint installed as `<root dir name>-gatecheck.py` under `~/.hermes/scripts` |
| `cases/` | VERBATIM copies of the frozen authoring case set recovered from frontier branch `ax/authoring-cases` @ `229f5fc0` (`cases.json`, `EVIDENCE-SLOTS.md`) — provenance: the closed case-build bead `s20-ax-authoring` |
| `scoring/` | VERBATIM copies of the frozen scoring set from study repo HEAD (`AX-CONTRACT.md`, `cell-plan.json`, `receipt.schema.json`, `scorer.py`, `selftest.py`) |

## How the ops seat launches it

```sh
R=/home/hermes/.hermes/work/ship20-estate-resume/ax-run-author
sh proof/ax-run-author/launch.sh "$R"       # materialize $R, create $L, install the gate entrypoint at ~/.hermes/scripts/ax-run-author-gatecheck.py (stable install root — until_argv residency law)
python3 "$R/build_graph.py"                  # matrix.json + trial.graph.json regenerate in place, $R baked
python3 "$R/scoring/selftest.py"             # frozen scorer is fit (exit 0)
python3 ~/.hermes/scripts/ax-run-author-gatecheck.py --stamp "$R/ledger/gate.json"  # admission refuses nonzero until clean
```

## Re-seal to another root

The kit derives everything from where it sits and `authoring-plan.json`:
`build_graph.py` takes the baked root as `--root` (default: its own directory),
the gate-entrypoint name from the root directory's basename, and every
provenance string in the graph (plan id, incumbent/candidate pin shas,
cell/arm/rep counts, control cell, bead) from the plan — nothing is retyped in
a second file. So a re-seal is: copy the kit dir to the new root (or
`sh launch.sh <new-root>`), run `python3 <new-root>/build_graph.py`, done. A
stale literal in a different file from the pins is the class this removes: the
v2.0.2 re-seal nearly shipped a graph description naming the old candidate.

Then launch the graph (workflow tool `action:"run"`, `graph_path` = `$R/trial.graph.json`).
The ladder (§7.1) rides LAUNCH args, not graph edits: `item_concurrency` is a
run-verb launch argument (`run` accepts `concurrency`/`item_concurrency`; the
graph's 16 is the wide ceiling — the rung receipts 3/6/9/12 re-gate per
wave-day and the widest CLEAN prefix caps the wave; a rung whose receipt
banks `infra_fails>0` or `engine_zeros>0` caps at the previous clean rung).
Cool-down law (§7.5): on a provider-connection death mid-wave, the launcher
waits ~60 s globally and requeues each victim exactly once; the graph's
`retry {transient:3, bounded:2}` is the item-level ladder and the storm cap
(>3 bounded re-drives on one slot) stays frozen.

Per-attempt ceilings are baked (`timeout 600`, `max_turns 20`,
`max_api_calls 20`): a ceiling/wall death is the named behavioral zero
(`seat_wall_timeout` / ceiling-impute at 20 calls per §4) — it can never
launder into a pass or a fail. Attestation comes from the seat's own
accounting row (AX_STATE_DB join in `run_trial.py receipt`), never from the
door's `resolved_routes` echo (§1); a zero-billed row quarantines
`unattested` and keeps the denominator.

## Control batteries and the frozen receipt schema

Control batteries bank under `$L/controls/` — never `$L/receipts/`. The frozen
receipt schema (`scoring/receipt.schema.json`, verbatim from the study repo;
AX-CONTRACT §8) carries no first-class `kind` field and its identity is
`(cell, arm, rep)` unique, so a deterministic battery receipt carrying an
integer `rep` beside an `h1`-style trial_id slot would collide with the wave's
rep-1 row if banked under `receipts/`. The directory carries the kind instead:
controls are validator evidence, never trial rows — `trial_id`
`<control cell>:<arm>:0` (rep 0), receipt `$L/controls/<cell>_<arm>.json`. The
schema stays frozen; no amendment is owed.

## Reporting law

`tally` scores with the FROZEN scorer; `missing_slots` names every gap at
real count — no missing cell is silently converted to failure or success.
The run id, `$L/report/cohort-report.json`, and the banked receipt bundle
under `$R/banked/<run_id>/` are the answer the bead's disposition cites.
Controls green is reported beside the matrix, never folded into it.
