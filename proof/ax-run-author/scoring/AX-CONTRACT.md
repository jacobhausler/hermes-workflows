# AX measurement contract — FROZEN 2026-11-26 (pre-result)

Bead: bd_2026-11-13-s20-ax-contract. Scope: freeze the AX metric definitions,
receipt schema and pressure ladder **before** any ship-2.0 trial produces
results. This contract cites only already-banked numbers from phase-s2
(AX-RECEIPT.md, WAVE6-DESIGN.md, wave.summary.json) as prior art. It adds no
new wave-7 measurement: the in-flight wave-7 readout stays the single pending
mission-rate artifact, consumed as-is, never re-derived here. The gauntlet is
not launched by this node.

Product source under test (pinned, read-only): commit
`9d84714f00b7afd7fb69fdecc96139b956a6f37f`, tree
`8325c0ea531cbd7b74162155eae08cfa98dd8e56` (hermes-workflows main @v1.4.13
prep). The shared checkout at /Users/jacobhausler/code/hermes-workflows has a
dirty working tree; this contract read it exclusively through `git show` /
`git grep` against the pinned tree — zero working-tree reads, writes or runs.

## 1. Attestation (model / provider / API calls)

Every trial receipt carries an `attestation` block; the scorer treats a
missing or zero-attempt attestation as UNCONFIRMED, never as a fallback and
never as model evidence. Grounded in the canonical sessions contract present
in the pinned tree (`sessions(id, title, model, billing_provider,
input_tokens, output_tokens, cache_read_tokens, reasoning_tokens,
api_call_count, tool_call_count, estimated_cost_usd, started_at, ended_at, …)`
— mirrored by tests/fake_hermes.py and stamped by the runner as
`served_model` / `served_billing_provider`):

- `served_model`, `billing_provider`: read from the worker profile's own
  `state.db` sessions row joined on the exact session id (title match
  includes the retry suffix of the attempt it belongs to). Never taken from
  the graph pin — under the creation-override strip lanes ride seat defaults
  and a seat can serve another family on the custom route.
- `api_call_count`: must be > 0 on every billed row considered evidence.
  A row with 0 billed calls is a spawn-shape death: it is quarantined as
  `unattested` (denominator keeps it, numerator excludes it).
- For a named custom route, the billed (provider, model, endpoint) tuple is
  compared against a positive canary recorded in the same wave-day.

## 2. Unique keys (agent / task / workflow / accounting)

Each trial row is one attempt, keyed by four independently-unique fields:

| key | meaning | uniqueness scope |
|---|---|---|
| `agent_key` | seat session id (state.db sessions.id) | unique per attempt; a redrive gets a fresh id |
| `task_key` | fixture/spec id (e.g. `s07`, `cold:amend-resume`) | fixed by plan |
| `workflow_key` | run id (+ node id for rails cells) | unique per attempt-run |
| `accounting_key` | billing join (session id + wave-day) | one billed tuple per agent_key |

The trial identity is `(cell, arm, rep)`. The scorer MUST reject, before any
aggregation:
- duplicate `trial_id` and duplicate `(cell, arm, rep)` slots (each extra
  copy counted at its real count, first copy is the resident), and
- a cell slot with two different `agent_key`s sharing one `accounting_key`
  (billing bleed) or one `agent_key` billing two slots.

Quarantine/replay may refill a missing slot with a fresh identity; it may
never overwrite a resident. Duplicate-slot submissions after the first are
discarded loudly (recorded in the report with counts), not silently folded.

## 3. Per-cell minimums and denominators

Frozen in `cell-plan.json` next to this contract:

- `n_min = 5` adjudicable rows per (cell, arm). Below it the cell reports
  `insufficient` and carries **no median, no percentage** (the AX-RECEIPT
  rule "no percentage claims from n<10" generalized; a 1-rep cell stays a
  mechanism check, not evidence).
- Every reported rate names its denominator explicitly
  (`{numerator, denominator, excluded:{reason→count}}`). The denominator is
  the frozen planned slot count for the cell; quarantined and unattested rows
  stay in the denominator and are itemised by reason — they never shrink it
  silently (denominator drift was a named council defect class).
- Headline distributions are computed ONLY from receipts under the live stage
  root; quarantine dirs and smoke-era ids never join a median. The report
  prints the file count beside every distribution.

## 4. Outcome and process metrics (frozen definitions)

- **success** — fixture-verified mission check (marker artifact on disk +
  run status.json), the wave-6 `calls_to_mission` oracle. Agent self-claims
  are not success.
- **first accepted result** — wall seconds from dispatch_s to the first
  result the harness accepted (TTFW shape); the headline when the
  calls-channel censors (see below).
- **friction** — per-trial `friction.jsonl` lines; tax
  `{blocking:3, workarounded:2, cosmetic:1}`, off-scale severities count 1
  and the weird set is reported, never crashing the readout. A friction rate
  scored as line-count is compliance, not content — score content or rename.
- **retries** — `attempt_no` + `redrive_of` chain per slot; retry storms =
  more than 3 bounded re-drives on one slot (reported, capped).
- **false success** — claimed_success AND NOT mission-verified. Counted at
  real count per arm; an arm's false-success count is a trust metric, never
  folded into success.
- **p50 / p95** — seat wall-seconds and calls_to_mission, per (cell, arm),
  only when the cell clears §3 minimums; report percentile n beside them.
- **censoring** — ceiling-imputed rows (wave-6: 20-call ceiling, 600 s
  envelope; unlaunched and wrong-graph-dies impute at ceiling). If >30% of an
  arm's cells are imputed, the headline metric for that cell is the
  success-rate gap and the medians are labelled censored — never deleted,
  never presented as measured.

## 5. Baseline and interference controls

- **Baseline arm present or no verdict**: a cell is adjudicable only when
  BOTH arms (`incumbent`, `candidate`) clear §3. A PASS without a matched
  incumbent cohort (same tasks, same seat model and concurrency, same frozen
  rules) licenses only UNPROVEN vs incumbent.
- **Interleaving proof**: both arms dispatch in one invocation through the
  same pool; the summary asserts the arms' dispatch_s ranges OVERLAP
  (wave-6 law, carried). Without overlap, order effects contaminate the pair.
- **Pool-position check**: behavioral zeros are grouped by rep index as well
  as arm; clustering at the same batch position is flagged as a possible
  pool-position effect before any treatment attribution.
- **Incumbent freeze**: the incumbent arm tree is sha-pinned at plan time
  (wave-6 `preflight_arms` shape); arm docs overlays mirror A and B
  symmetrically or the content metric is arm-biased.

## 6. Receipt schema (per trial)

`trial.json` (schema `receipt.schema.json` here) fields — the scorer refuses
anything without them: `trial_id, cell, arm, rep, attempt_no, redrive_of,
agent_key, task_key, workflow_key, accounting_key, dispatch_s, seat_s,
attestation{served_model,billing_provider,api_call_count,tool_call_count,
endpoint}, mission_verified, claimed_success, calls_to_mission, imputed,
quarantine_class(null|provider_down|host_oom|seat_crash|unattested),
friction_lines`. Behavioral zeros (`missing_friction_report`,
`seat_wall_timeout`) are outcomes, not quarantines. Environment collisions
quarantine the receipt to an incident file and are recovered by one replay of
the exact ids.

## 7. Pressure ladder (frozen)

Concurrency is earned per wave-day, never carried over:

1. Ramp rungs 3 → 6 → 9 → 12 seats (local Mac pool cap 12). Each rung banks a
   receipt: `{rung, n, p50_s, p95_s, infra_fails, engine_zeros, at}`.
   A rung is CLEAN iff infra_fails == 0 and engine_zeros == 0; the wave may
   only run at the widest consecutive CLEAN prefix. A rung that banks dirty
   caps the wave at the previous clean rung — re-gated every wave-day.
2. Router gate (SGLang): at most 30 Qwen workers in flight (owner direction,
   2026-11-26, supersedes 35); count provider **running plus queued**
   requests, not top-level nodes. At ≥16 outstanding or a growing queue, stop
   admitting new SGLang work; a plan-level `wave_concurrency` cap tighter
   than the pool always wins.
3. Machine gate before admit: prior run's terminal record, zero remaining
   gateway turns from it, free disk, and the engine-zero/queue receipts;
   watchdog beside the wave SIGKILLs on sustained load breach or MemAvailable
   floor and the breach is logged (wave aborts; receipts stay banked).
4. Re-run the ramp ladder after ANY invocation change — smoke numbers from a
   broken path are not baselines.
5. Cool-down law: on a provider-connection failure mid-wave, global ~60 s
   cool-down, requeue each victim exactly once; without it one scheduler
   hiccup banks a burst of fake zeros.

## 8. Freeze and use rules

- This file, `cell-plan.json`, `receipt.schema.json`, `scorer.py` and
  `selftest.py` are the frozen set. Any change after the first result row is
  banked requires a versioned amendment that preserves this text and the old
  verdicts — never an in-place re-baseline.
- Floors refit from the tested wave's own receipts are circular by
  construction: label them regression guards, never headline evidence.
- The scorer is synthetic-tested (`selftest.py`) with real-count duplicate
  and missing negatives before the first trial; a scorer that cannot name the
  duplicate count and the exact missing slot ids does not score a real wave.

## 9. Amendment A1 (versioned per §8; 2026-11-26) — attempt chains vs duplicate slots

Applies to banks scored from adoption onward. All text and verdicts above
§9 are preserved verbatim; this amendment resolves the HOLD flagged at gate
(a bank with durable attempts failed duplicate-slot admission) and is
grounded in §2 ("a redrive gets a fresh id"; a replay "may never overwrite a
resident") read together with §4 ("`attempt_no` + `redrive_of` chain per
slot"), which together already describe multiple durable raw attempts
accumulating on one slot:

- **One canonical slot outcome, many raw attempts.** Rows sharing one
  `(cell, arm, rep)` form an accepted attempt chain iff their `attempt_no`
  values are pairwise distinct, their `agent_key`s are pairwise distinct
  (fresh identity per §2), and every attempt `k` above the lowest banked
  attempt carries `redrive_of` equal to the banked `trial_id` of attempt
  `k-1` (contiguous from the lowest banked attempt). Such rows are attempt
  HISTORY for one slot — one adjudicable outcome — not duplicate-slot
  submissions; they never flip `ok`.
- **First acceptance stays bound to one exact attempt.** The slot's
  canonical row is the FIRST ACCEPTED attempt: the lowest `attempt_no` whose
  row adjudicates (§3: `quarantine_class` null and `api_call_count > 0`);
  if no attempt adjudicates, the lowest accepted `attempt_no`. Success
  numerators, denominators, medians, censoring and n read that one row only
  — a retried slot is never double-counted, and a raw failed attempt is
  neither an excluded denominator row nor a second outcome. The report's
  `attempt_chains` block names, per slot, the raw row count, every attempt
  with its quarantine class and accepted/rejected status, and the canonical
  `trial_id`/`attempt_no`.
- **Duplicate attempt IDs stay red, at real count.** Into `duplicate_slot`
  (with `duplicate_slot_reasons`): two banked rows sharing one `attempt_no`
  on a slot (`duplicate_attempt_id`), a re-drive reusing the slot's
  `agent_key` (`identity_reuse`), and a row whose `redrive_of` does not link
  the banked `k-1` attempt (`unchained`). Rejected rows are never resident
  and never counted in an outcome. Duplicate `trial_id`s, billing bleed,
  the missing-slot check and the `ok` gate (extras == 0, none missing, no
  bleed) are unchanged.
- **Storm check unchanged.** `raw_redrives`/`retried_reps`/`retry_storms`
  still count durable raw rows with `attempt_no > 1` over the whole bank
  before any fold; more than 3 re-drives on one slot is a storm.
- **Frozen control readings preserved.** Clean 6/6 exit 0; the reviewer's
  unattested control 5/6 = 0.8333 (frozen planned denominator, §3); storm
  bank `retry_storms == [5]` with the rep-4 three-re-drive boundary NOT a
  storm; 80-slot e2e success 9/10 and censoring 1/10. The amended delta on
  those banks is only the classification of contract-shaped chains: they
  add NO duplicate-slot extras, the bank scores `ok`, and their raw attempt
  rows appear in `attempt_chains` at real count.
