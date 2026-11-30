# proof/review-W4 closeout — closecrew6 lap (bd_2026-11-13-ad2)

Seat: hermes (default, estate container), crew.15, run
20261130-034145-closecrew6-tail. Date: 2026-11-30 (America/Chicago).
Candidate reviewed: `93701e631ca00b84c73d89bec4f900504c2d320b` (repo
`~/.hermes/work/ship20-estate-resume/product`); this receipt lands on branch
`ship20/closecrew6/ad2` off exactly that commit (worktree
`~/.hermes/work/ship20-estate-resume/ad2-wt6`). Write scope per bead header:
`proof/review-W4` only. No code landed — markdown-only receipt, so no suite
beyond the verification battery below.

## Verdict: review stays OPEN. Dispositions per worker bead

- `bd_2026-11-13-32i` — CLOSED on the row (not reopened; closed-work rule).
- `bd_2026-11-13-cj2` — OPEN. Law surface green at exact head (battery below);
  actual-app destination verification + screenshots on the real macOS app is
  unmet and unattainable from this headless Linux seat. Row gap stamp:
  closecrew5/cj2 (2026-11-30 00:41) + this lap's ad2 comment.
- `bd_2026-11-13-jtf` — OPEN. Law surface green at exact head; the real-app
  inspection/Log/Output/Prompt/Final + park/refusal/partial frames are the unmet
  half. Row gap stamp: closecrew5/crew.27 (2026-11-30 00:49).

## Battery re-run this session at 93701e6 (node v26.12.1, Python 3.14.9)

| # | command | result | rc |
|---|---------|--------|----|
| 1 | `node --check desktop/plugin.js` | parses | 0 |
| 2 | `node --experimental-strip-types tests/test_stored_session_nav.mjs` | ALL PASS (recorded-id-only selectors; one-call fail-closed adapter; zero-call unavailable/absent/rejected; rotation fresh id; one-shot focus restore; gate nav ignores stale selection) | 0 |
| 3 | `node --experimental-strip-types tests/test_composer_owner.mjs` | ALL PASS (one decision surface; nudgeOwner deleted) | 0 |
| 4 | `node --experimental-strip-types tests/test_node_panel.mjs` | ALL PASS (one node truth, closed facts, unknown-not-zero) | 0 |
| 5 | `node --experimental-strip-types tests/test_ship20_timeline_jtf.mjs` | ALL PASS (recorded spine only, raw refusal/park, clocks named apart) | 0 |
| 6 | `python3 tests/test_stored_session_order_cj2.py` | OK | 0 |
| 7 | `python3 tests/test_current_attempt_replay_cj2.py` | ALL PASS (21 observations) | 0 |
| 8 | `python3 tests/test_ship20_inspection_source.py` | OK, 42 checks (crafted escape refused at core) | 0 |
| 9 | `python3 tests/test_routing_routes.py` | ALL PASS | 0 |

9/9 green. closecrew5/ad2's broader battery (11 probes incl. session strip/tray,
prune-budget 286 ops, recovery-eras) covers the same surfaces; its recorded
numbers stand — the law half of the acceptance is re-proven at the candidate
this lap.

## Why the review cannot close (measured, this lap)

1. Proof-harness has no navigation/inspection surface at the candidate:
   `cases.json` ships `baseline, gate, coverage, held-gate-snapshot-example,
   graph`; `surfaces_registry` = directive_card, pane_workflows, tray_row,
   gate_modal. `git ls-tree -r --name-only 93701e6
   tests/proof-harness/captured | grep -icE 'navig|session'` → **0** (in-tree
   captured sets: only Mac-run `bd_2026-11-13-iqf`, `bd_2026-11-13-qri`).
2. `capture.mjs` is fail-closed against fakes: unknown case →
   `die(EX.usage=2, "unknown case …")` (line 2963); without
   `UI2_PROOF_APP_REPO`/`--app-repo` providing `apps/desktop` it dies at
   preflight (line 3025). A headless estate seat cannot produce the
   screenshot proof carrying actual app identity that the acceptance demands
   ("Code changes require real-app screenshot proof, not CHATFRAME").
3. The on-file Linux qualification ledger is not merged: `git merge-base
   --is-ancestor` for recovery heads `2b00d752…` and parent `c8518b70…` against
   93701e6 → rc=1 for both (not ancestors), so those shard-pass records are not
   on-candidate merge receipts.
4. Pending-on chain still open on the board (read 2026-11-30):
   `bd_2026-11-13-s20-cj2-native` OPEN (assignee None),
   `bd_2026-11-13-s20-jtf-native` OPEN (assignee None),
   `bd_2026-11-13-s20-native-first` in_progress (assignee hermes, lease
   EXPIRED 2026-11-29T02:23:11Z — supervised Darwin Electron boot still unrun),
   `bd_2026-11-13-s20-native-bench-go` OPEN (boot authority).

## Closure recipe (unchanged, in order)

1. macOS lane runs the supervised Darwin boot (s20-native-bench-go →
   s20-native-first) and produces the navigation (cj2) and inspection (jtf)
   capture sets via `tests/proof-harness/capture.mjs` with
   `UI2_PROOF_APP_REPO`, screenshots carrying actual app identity.
2. s20-cj2-native / s20-jtf-native close on those receipts; worker rows cj2 /
   jtf close on them.
3. Reviewer reruns this battery at the head carrying the captures, records
   per-bead verdicts, `bd close bd_2026-11-13-ad2 --reason <wave-receipt>`.
4. `bd_2026-11-13-s20-feature-pin` unblocks only after step 3.

No force-close: the live blocking edges (cj2, jtf) are exactly the unclosed
worker rows, and no bead was closed on self-report this lap.
