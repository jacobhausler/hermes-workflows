# proof/review-W4 — ASTRA REVIEW W4 (bd_2026-11-13-ad2)

Seat: hermes (default, estate container), closecrew5-wide crew.16, run
20261129-192734-closecrew5-wide. Date: 2026-11-29 (America/Chicago).
Candidate reviewed: `93701e631ca00b84c73d89bec4f900504c2d320b` (product repo
`~/.hermes/work/ship20-estate-resume/product`; commit time 2026-11-28T08:14:47Z; this proof
lands on branch `ship20/closecrew5/ad2` off exactly that commit; worktree
`~/.hermes/work/ship20-estate-resume/ad2-wt`).
Write scope (bead header): `proof/review-W4` only.

## Wave structure

W4 carries three worker beads under this review: `bd_2026-11-13-32i` (shared motion admission
— bounded allocator), `bd_2026-11-13-cj2` (stored-session navigation fail-closed integration —
CJ2 native), `bd_2026-11-13-jtf` (node detail timeline and source-backed absence). The reviewer
closes worker beads only on verified receipts, then closes this review; partial/blocked stays
open with precise failures; closed prototype defects are not reopened. Reviewer launch order is
AFTER merged PR/test receipts for allocator, nav, panel.

## Board rows at review time (`bd show` at sweep start 2026-11-29; store under embeddeddolt lock convoy)

- `bd_2026-11-13-32i` CLOSED (status `✓` read from the dependency list of this bead).
- `bd_2026-11-13-cj2` OPEN, assignee unset (updated 2026-11-26T05:50:19Z).
- `bd_2026-11-13-jtf` OPEN (updated 2026-11-26T05:50:19Z).
- `git branch -a | grep closecrew5` at measurement: `jtf` tip == `93701e6` (zero worker commits
  on top of the candidate); no `cj2` branch. `jtf` is this sweep's sibling crew seat, so its
  receipt may still land during this session — measurement is point-in-time, recorded here.
- `32i` close_reason text not re-readable: every `bd show`/`bd export` attempt during the convoy
  died on `failed to load database "bd_2026_11_13": the database is locked by another dolt
  process` (rc=124 / lock error). The closed status stands on the row; this review does not
  reopen closed work.

## Lineage facts (measured, this repo)

- `git log 93701e6..HEAD(ec792be)` is empty → HEAD (v1.4.13 line incl. #737) is an ANCESTOR of
  the candidate; the candidate adds the census-derived refetch fix (w1-01) on top.
- Proof-harness relocation: `scripts/ui2-proof/capture.mjs` (cj2's written verification path)
  does not exist at the candidate — the driver was moved `scripts/ui2-proof` → `tests/proof-harness`
  in `3ef29cc` (#719, ancestor of candidate; `git ls-tree -r 93701e6 scripts` shows no ui2-proof).
  Slice-A harness cases at candidate are directive,pane,tray — no navigation case.
- `git ls-tree -r --name-only 93701e6 tests/proof-harness/captured | grep -icE 'navig|session'`
  → **0**. Captured sets in-tree exist only for `bd_2026-11-13-iqf` (set-1, set-2) and
  `bd_2026-11-13-qri`. No navigation real-app screenshot exists on the candidate.
- cj2 change surface IS represented in-tree: `changelog.d/` carries `bd-2026-11-13-cj2` and
  `bd-2026-11-25-cj2-{display-authority,display-decision,exact-attempt,item-source}` fragments,
  and `desktop/plugin.js` has the openSession wiring (recorded ID as the `sessions.id`/openSession
  key, `await h.openSession(id, { intent: 'in-place' })`, fail-closed when adapter absent).
- The recovery-qualification heads in `receipts/ship20-recovery/cj2-linux-efec4f28/` (rerun-v2:
  pass=true, expected 492 / executed 492, shard_exits all 0, head `2b00d75255581775f75662c801816022debdcc84`,
  parent `c8518b709850a8bb01bdc729387287738debdc72`, base `9d84714`) exist as git objects here
  but are NOT ancestors of the candidate (`git merge-base --is-ancestor … 93701e6` → NO for both).
  That ledger is therefore not an on-candidate merge receipt.

## Per-bead verdicts

### 32i — bounded allocator: CLOSED on the row; no reviewer action
Status measured `✓` at sweep start. Per acceptance, closure stands on its own receipt; the
reason text was unreadable under the lock convoy and is not grounds to reopen.

### cj2 — stored-session navigation fail-closed: HOLD (cannot close on the candidate as-is)
Law surface re-measured GREEN at the exact candidate (see battery). What the acceptance still
owes: actual-app destination verified against the stored ID, back/focus restoration, session
rotation, screenshots carrying actual app identity — and the bead's own verification command is
unreproducible at the candidate (deleted path, no navigation case; see lineage facts). No
navigation capture exists in-tree; the on-file gate ledger is not merged into the candidate.
Close no bead on self-report. Disposition: open, exact failure = missing actual-app navigation
receipt at exact head (new harness surface or source-backed equivalent posted on the row).

### jtf — node detail timeline + source-backed absence: HOLD (law green; row unclosed)
Law surface re-measured GREEN at the exact candidate (timeline + inspection-source battery below;
registration commits `1b5f8ab`/`d55f108` are ancestors of the candidate). What is missing is the
receipt the row itself must carry at exact head — and at measurement the lane branch had zero
commits on top of the candidate. Disposition: open until the worker row closes on its receipt;
this review then closes per its own verification sequence.

## Measurement battery (clean worktree at 93701e6; all re-run this session; exit codes recorded)

1. `node --check desktop/plugin.js` → rc=0
2. `node --experimental-strip-types tests/test_composer_owner.mjs` → rc=0 — ALL PASS
   (one decision surface; nudgeOwner deleted, zero composer calls; receipt, same-run View
   identity, focus restoration, ok:false-as-error)
3. `node --experimental-strip-types tests/test_stored_session_nav.mjs` → rc=0 — ALL PASS
   (recorded-id-only selectors; one-call fail-closed adapter; unavailable/absent/rejected states
   make zero calls; rotation rides the fresh id; one-shot focus restoration; gate navigation
   ignores the stale selection)
4. `node --experimental-strip-types tests/test_session_strip.mjs` → rc=0 — ALL PASS
5. `node --experimental-strip-types tests/test_session_tray.mjs` → rc=0 — ALL PASS
6. `node --experimental-strip-types tests/test_ship20_timeline_jtf.mjs` → rc=0 — ALL PASS
   (recorded spine only, raw refusal/park, settled=recorded release, clocks named apart,
   selection exact)
7. `python3 tests/test_stored_session_order_cj2.py` → rc=0 — OK
8. `python3 tests/test_ship20_inspection_source.py` → rc=0 — OK 42 checks (crafted escape
   attempt refused at the core)
9. `python3 tests/ship20-cj2-prune-budget.py` → rc=0 — PASS; 286 operations
10. `python3 tests/ship20-cj2-recovery-eras.py` → rc=0 — PASS (zero carrier bytes)
11. `python3 tests/ship20-cj2-compat.py`, `python3 tests/ship20-cj2-faults.py` → harness probes
    requiring `--checkout`/`--out` (gate-ledger inputs from the runner, not standalone verdicts);
    usage-rc only, recorded for completeness.

## Disposition and what closes this review

Leave `bd_2026-11-13-ad2` OPEN with a one-line gap comment (no force-close: the live blocking
edges are exactly the two unclosed worker rows). Closure recipe, in order:
1. cj2 row closed on an actual-app navigation receipt at exact head (tests/proof-harness
   navigation-surface capture or source-backed receipt covering the same acceptance clauses).
2. jtf row closed on its exact-head receipt (law tests already green at 93701e6).
3. Reviewer reruns this battery at the new head, records per-bead verdicts here (or a follow-up
   commit on this branch), then `bd close bd_2026-11-13-ad2 --reason <wave-receipt>`.
4. Only then may `bd_2026-11-13-s20-feature-pin` (blocked by this review) proceed.
