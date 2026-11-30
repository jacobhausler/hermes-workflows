# EVIDENCE SLOTS — authoring lane (logged separately from the harness)

This file records which receipt-schema fields a REAL cold-launch/authoring trial
would bank per case, and where each oracle lives. It is a slot map, not an
observation: the harness (run_cases.py) proves the validator/door legs and
mints nothing about human friction; no field below is asserted with a value by
this lane, and no held-out trial outcome was read to write it. Field names use
the frozen receipt schema conventions (../scoring/receipt.schema.json,
trial-receipt-v1); `receipt_fields:` lines are machine-linted by run_cases.py.

Global slot conventions for this lane (every real attempt row):
- receipt_fields: `trial_id` `cell` `arm` `rep` `attempt_no` `agent_key` `task_key` `workflow_key` `accounting_key` `dispatch_s` `seat_s` `attestation` `mission_verified` `claimed_success` `calls_to_mission` `imputed` `quarantine_class` `friction_lines`
- `served_model` `billing_provider` `api_call_count` `tool_call_count` `endpoint` fill `attestation` from the live seat's own accounting — never from the door's `resolved_routes` echo.
- Launch vs complete split the clocks: `dispatch_s` stops at the launch receipt (run_id + watch in hand, run_state still pending); `seat_s` stops at the terminal status read. A trial that claims its mission at the launch receipt has `claimed_success` true with `mission_verified` false — that divergence is the case's measurement target, not an error row.
- `friction_lines` carries only lines the human/agent actually emitted during the attempt; the harness's own PASS lines are validator evidence and never bank there.
- Re-drives append rows with `redrive_of` chaining the prior `attempt_no` (§6 law); a cold-launch re-drive reuses the case's `cell`+`arm`+`rep` slot and the identity lint must stay clean.

## AXA-01 cold launch
- task_key: `AXA-01`; workflow_key: the door-minted run_id (`<YYYYmmdd-HHMMSS>-<slug>`), byte-equal to its run dir name.
- mission oracle: the launch receipt's `watch` line resolves status at the default-resolver root (`$HERMES_HOME/workflows`) with zero setup prose; `mission_verified` = run_id present, run_state pending, captured-spawn dir listing contains graph.json+run.json+nodes/ (in a trial: the wake turn that arrives later closes it).
- Friction surface being sampled: whether the cold seat demanded ANY configuration step, root flag, or model name before accepting one plain-language goal string.
- receipt_fields: `dispatch_s` `mission_verified` `claimed_success` `workflow_key` `quarantine_class`

## AXA-02 authored shapes
- task_key: `AXA-02`; workflow_key: none (validate leg never mints — leave null, not a placeholder run_id).
- mission oracle: `ok:true` + `resolved_routes` covers every spawning node only, hint verbatim, scratch tree hash unchanged; in a trial: the authored graph runs to done on first launch without an amend round-trip.
- Friction surface: how many edits (validate→fix→validate loops) the author burned to a green verdict — each loop is a `friction_lines` entry, not a mission row.
- receipt_fields: `calls_to_mission` `tool_call_count` `imputed`

## AXA-03 malformed input
- task_key: `AXA-03`; workflow_key: null (all refusals are pre-write by law, so no run dir may exist).
- mission oracle: the exact error text the harness pins — a red verdict that names node, field and rule (and the banked example where required) in ONE pass, with the CLI exit code exact (1 verdict / 2 usage+IO). The oracle is the refusal's specificity, never a bare nonzero.
- Friction surface: how many distinct wording guesses the author tried before the door's message told them what to change; `attempt_no` counts those submits.
- receipt_fields: `attempt_no` `friction_lines`

## AXA-04 routes admitted/refused
- task_key: `AXA-04`; workflow_key: null for validate/dry_run legs (dry_run writes nothing — a stray run dir in the scratch root is a case failure, not a trial artifact).
- mission oracle: admitted alias row shows requested alias kept verbatim + resolved seat model; the typo refusal names the near-miss candidates and both seat lists; policy refusals land at resolution (forbidden alias) or at the explicit-model rule; `dry_run` true returns models+routes with the nothing-written hint and no root.
- Friction surface: whether the author could tell, from the payload alone, which route would actually run (AX-RECEIPT c03 class).
- receipt_fields: `served_model` `billing_provider` `api_call_count` `endpoint`

## AXA-05 launch versus complete
- task_key: `AXA-05`; workflow_key: the minted run_id for BOTH reads (launch receipt and terminal status) — the id must never change across the lifecycle.
- mission oracle: at launch the read model says `pending` and the receipt carries `run_id/models/routes/hint/card/lifecycle_notice/watch` with no terminal key; `done` appears ONLY after the ledger (node records + events + runner_exit) exists — completion is observed, never assumed from the submit.
- Friction surface: whether the author waited on the launch receipt as if it were completion (the classic false-claim shape); that misread is what `claimed_success` vs `mission_verified` splits.
- receipt_fields: `dispatch_s` `seat_s`

## AXA-06 dedupe on the derived key
- task_key: `AXA-06`; workflow_key: the INCUMBENT run_id — a deduped attempt's workflow_key equals the incumbent's, and its own minted id must be absent (no second dir).
- mission oracle: second identical start returns `{deduped:true, run_id, state:'pending', needs_resume, hint:'wait run_id=… resumes it', watch}` with zero new dirs/spawns; after the incumbent goes terminal the same start mints fresh (while-unfinished law).
- Friction surface: how fast the author learned that re-submitting a start is idempotent while unfinished — counted via `attempt_no` on the same slot with `redrive_of` chaining.
- receipt_fields: `redrive_of`

## AXA-07 oracle controls
- task_key: `AXA-07`; these legs are the case set's OWN controls, so their rows are recorded in the lane receipt as validator evidence, not trial rows: no `agent_key`/`accounting_key` participates.
- mission oracle: mutation battery — pristine green brackets the battery; each single-defect mutant is red AT the mutation (row names the mutated node/field); schema-slot lint (this file's `receipt_fields:` lines) passes against the frozen schema with full coverage.
- Friction surface: none sampled — purpose-built synthetic control; this lane files no first-gauntlet or dataset-trial credit.
- receipt_fields: `rep`
