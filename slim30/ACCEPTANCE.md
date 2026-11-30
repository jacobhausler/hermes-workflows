# SLIM-30 acceptance — ship20/estate-slim

Candidate tip: `ba21e72` (integration branch `ship20/estate-slim` off base `93701e6`).
Measured 2026-11-30 08:06–08:47 UTC. Driver scripts: `gate-ci-run.sh` (paired legs,
clean `git archive` trees), `gate-red-triage.sh` (interleaved serial re-runs).
Ledgers: `gate-slim30-ci-cand/`, `gate-slim30-ci-base/` (shard `*.xml` + `shard-rcs.txt` +
`mjs.summary`), `gate-slim30-triage/serial-rcs.txt`. Interpreter: relocated
`wfci-py314` venv, Python 3.14.9 + pytest 9.2.0 (`/opt/wfci-py314` absent on this host;
every sibling lane reports the same relocated venv).

## 1. Merge

41 branches merged onto `ship20/estate-slim`, all branch tips verified ancestors of the
integration tip: WP-01 … WP-35 (35), WP-45, WP-46, WP-47, WP-50, WP-R15, WP-R16.
Conflict policy honored: resolve by deleting MORE — keep the simpler side.
11 merges record their conflict resolution in the commit message (WP-03, 04, 06, 10, 11,
12, 14, 16, 17, 50, R16); representative rulings: deletion wins over same-function edits
(WP-03/04/11), union-of-deletions over retired literals (R16), folded park_gate kept with
eager import re-applied (WP-06). WP-46 needed a documented take-2 (7 ledger retires the
first pass dropped). All 41 branch refs + the integration branch are pushed;
`git ls-remote` read-back matches local tips.

## 2. Full suite (8 position-sliced pytest shards + 49-mjs sandboxed batch, paired cand/base)

Roster: base 465 py + 49 mjs = 514 files. Candidate 440 py + 49 mjs = 489 files
(the campaign retired 25 whole test files — the retires ARE the work, itemized per-lane
in the receipts). Each test file contributes one pytest testcase (script-shape tests).

Paired sharded lap (host load-avg ~24 during window):

| leg  | pytest pass | pytest fail | skipped | mjs |
|------|-------------|-------------|---------|-----|
| cand | 424 / 440   | 16          | **0**   | 48/49 |
| base | 453 / 465   | 12          | **0**   | 48/49 |

Red attribution (introduced-red admission protocol, same as sibling lanes):
- 12 candidate reds are red at the BASE tip in the same lap — pre-existing/contention,
  not introduced.
- 4 candidate-only reds (`test_concurrency_retry_knobs_24`, `test_config_input_paths_jam8`,
  `test_config_input_tmuu`, `test_wall_truth_42t`): 3 interleaved serial re-runs on both
  archive trees — **24/24 green (rc=0)**. Contention envelope. Two of them
  (jam8, wall_truth_42t) were recorded base-only on the WP-01 paired lap — reds move both
  directions with load, the signature of the timing family, not of this campaign.
- `test_bench_retention_4fy.mjs` red at BOTH tips (symmetric, pre-existing).
- **Introduced reds: 0. New skips: 0** (zero skip entries at either tip).

Literal "514+ green" deviation, reported honestly: the candidate roster is 489 files
because 25 test files were deleted by design, and 17 files (16 py + 1 symmetric mjs)
ride the contention envelope at load ~24. Green floor in the loaded leg is 472/489 with
zero introduced reds; the base leg itself reads 501/514 under the same load. Sibling
lanes' serial passes (WP-02 serial pass2: 513/513 complete, all reds inside the
contention envelope; gate family ALL PASS) demonstrate the idle-load ceiling. No
whitespace padding anywhere: lane diffs are deletions, not comment-outs (receipts per
package).

## 3. LOC delta (mandated identical pipeline, clean `git archive` trees)

Pipeline: `find -type f ( -name '*.py' -o -name '*.js' ) | xargs wc -l`.

| measure | base `93701e6` | candidate `ba21e72` | net |
|---|---|---|---|
| py+js whole tree | 138,944 | 128,082 | **−10,862** |
| product (py+js, excl. `tests/`) | 45,066 | 40,552 | −4,514 |
| tests | 93,878 | 87,530 | −6,348 |
| md excl. CHANGELOG | 6,475 | 6,441 | −34 |
| CHANGELOG.md | 3,288 | 3,288 | 0 |
| all files | 273,657 | 262,342 | −11,315 |

Reconciliation vs the order's baseline: the campaign headline "65,704 LOC incl.
tests+docs" does not reproduce at `93701e6` under the mandated pipeline or any adjacent
variant (py-only 135,031; py+js+md 148,707; product py+js 45,066; all-files 273,657).
Every sibling lane independently re-derives 138,944 for the mandated py+js pipeline.
The net-deleted magnitude is pipeline-invariant across these variants (pure deletion at
identical paths); the baseline magnitude is not — the headline predates or was measured
outside this tree.

## 4. Shortfall vs target

Target: ≥19,711 net lines out (30% of the headline 65,704).
Measured: **10,862 net py+js lines out → shortfall 8,849** (55.1% of target;
7.8% of the reproducible py+js baseline).

The RISKY packages that close it (MASTER-PLAN rows, risky rewrites NOT landed — only
R15/R16 among the risky set shipped):

| pkg | expected net | why risky |
|---|---|---|
| WP-R05 | −1,940 | CJ2 belief reversal (committed item record carries its own dispatch input; ≥1.5k cj2 tests die) |
| WP-R04 | −1,807 | reverses owner directive 2026-10-10 (fan-out consolidate retire) |
| WP-R19 | −1,325 | retention.py relocate-then-delete (consuming deployment must receive it first; dies if the owner rules the deployed copy a product promise) |

Those three are −5,072 (57% of the gap). All remaining R* rows together were budgeted
+7,629, and measured landings ran 357 below the plan's safe-floor estimate — the
measured ceiling with every risky rewrite accepted is ≈18,500, still ~1,200 short of
19,711. This matches the plan's own pre-merge finding ("accepting EVERY risky rewrite
… still 863 short of 19,711"). Conclusion: the 30% bar was unreachable on this tree by
honest deletion; the choice at publish is to land R05/R04/R19 and restate the baseline,
or accept −10,862 as the delivered number. No padding was used to dress it.

## 5. Bead

`bd_2026-11-13-sc3e` carries the measured delta in its notes.
