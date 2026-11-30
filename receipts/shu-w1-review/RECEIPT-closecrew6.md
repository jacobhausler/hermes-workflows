# Receipt — ASTRA REVIEW W1 (bd_2026-11-13-shu), closecrew6-tail re-measurement at 93701e6

Lap: closecrew6-tail crew.18 (run 20261130-034145-closecrew6-tail), 2026-11-30 ~15:57Z.
Branch: ship20/closecrew6/shu off 93701e631ca00b84c73d89bec4f900504c2d320b.
Write scope: receipts/shu-w1-review. Toolchain: node v26.12.1, Python 3.14.9.
Clean worktree (porcelain 0) for every measurement.

## Verdict: remediation side GREEN at these bytes; bead stays OPEN (pends l62)

This lap re-measured every W1 finding that is checkable at the candidate, fresh:

| Finding | Fix commit | Control run now (clean wt @93701e6) | Result |
|---|---|---|---|
| w1-01 (poll census-wide liveness) | 93701e6 + 65ea251 | `node --experimental-strip-types tests/test_poll_census_wide_w1.mjs` | ALL PASS, rc=0 |
| w1-10 (gate-head when-ref lint) | c7dc3a4 | `python3 tests/test_door_typo_lints_w1_10_w1_19.py` | OK: 0 failure(s) across 23 checks, rc=0 |
| w1-19 (after-ref near-miss candidates) | c7dc3a4 | same file as above | included in the 23 checks |
| w1-20 (ops-doc duplicate adoption recipe fold) | e922b39 | `grep -c 'Adopting an external pack' references/operations.md` | exactly 1 heading |
| w1-05 (ratelimit knobs marked non-author) | 9371566 | `grep -c ratelimit_interval AGENTS.md references/operations.md` | 0 + 0 (prose now "engine-fixed ~5-minute (300 s ± 20%; no author knob)") |
| w1-13 (wake-first contract in crew guide) | 9371566 | `python3 tests/test_skill_docs.py` | ALL PASS, rc=0 |
| w1-01 doc row (action-count drift) | 9371566 | AGENTS.md §4a points at the ACTIONS dict as the closed list (line 356) | confirmed |

## What the bead still pends on (why NOT closed)

One acceptance item cannot be produced at these bytes: the real-app proof-driver
receipts tracked by bd_2026-11-13-l62 (A/B/C captures, retention live receipt,
Electron boot witnesses) require a live Darwin bench. The AX acceptance receipt
(proof/ax-accepted/RECEIPT-20261129.md, ship20/closecrew/s20-ax-remedy-milestone)
accepts the landed remediation battery but does not mint those Darwin-app frames.
Prior lap (closecrew5, 09:31Z) posted GAP + GAP-RECHECK comments (4 GAP comments
read back on the bead) naming the same pend; verdict REVIEW.md lives on
origin/ship20/closecrew5/shu (tip 93ddc0da observed at that lap). No close evidence
has appeared since; force-closing would mint a fake receipt.

## Store convoy note

All bd re-reads this window hit "the database is locked by another dolt process"
(sibling crew loops, fleet-wide create congestion 05:32Z cluster). Branch + this
receipt are the durable artifact of this lap; the bead-status re-read is the
runner-up step and its honest result (locked, no drift detected on lock-free
checks) rides in the crew answer JSON.
