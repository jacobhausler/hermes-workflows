# ASTRA REVIEW W1 — estate-side re-check at candidate 93701e6 (2026-11-29, crew seat crew.19)

Candidate: `93701e6` (v1.4.13+48; main@ec792be is its ancestor, candidate 47 commits ahead).
Branch: `ship20/closecrew5/shu` @ this commit. No code changes landed — review artifact only.

## Per-bead disposition (W1 worker beads = the live blocking edges on bd_2026-11-13-shu)

| bead | title-slice | board status | estate-side re-check at 93701e6 | disposition |
|---|---|---|---|---|
| bd_2026-11-13-ah9 | shared lifecycle + numeric view models (model) | closed (2026-11-24) | PR #714 merge head `db405cf` verified `git merge-base --is-ancestor db405cf 93701e6` = true; close reason carries independent verify-node receipt (tests rc=0 at 50f02d47, 11 capture sha256s re-computed) | retain closed |
| bd_2026-11-13-5mc | install-target + forge preflight (harness) | closed (2026-11-24) | close receipt re-verified by crew 20261123-205135 verify node; validator + `estate-targets.json` artifacts live on the owner's research host (Mac-side research tree), not present on the estate container — not re-runnable here | retain closed (owner-host artifacts accepted per review2 ruling "ah9/5mc/8gx retained closed") |
| bd_2026-11-13-8gx | quorum shelf-ledger counterfactual replay | closed (2026-11-24) | same as 5mc: `replay.py --verify-inputs` receipt lives in the research repo (head 45913aa — not an object in the product repo); review2 already ruled it retained-closed | retain closed (owner-host) |
| bd_2026-11-13-l62 | real-app proof driver (estate) | **in_progress** (updated 2026-11-29T02:50:30Z, assignee hermes) | driver branch `feat/ui2-proof-driver` tip `1019a36` is 22 commits ahead of the candidate (37 files, +2800/−1414) and NOT merged into 93701e6; bead notes: "driver/observer/preboot/cli/yfk closed; A/B/C captures + retention live receipt + Electron boot witnesses remain"; candidate carries `tests/proof-harness/` + iqf captures only | REMAINS OPEN — review cannot close |

## Wave-gate measurement at the candidate (during this write)

Full serial suite (`python3 scripts/suite.py . ci-out`) executed on a machine concurrently
carrying the closecrew5-wide sweep (~60 sibling worktrees, 28+ live bd processes):
3 exits recorded among the first 25 cases (`test_11_integration_crash_resume.py` rc=124,
`test_11_integration_lane_supervisor.py` rc=124, `test_11_integration_team.py` rc=1) —
load-induced timeouts under convoy; a full-suite green cannot be certified at the candidate
during the sweep window and is NOT part of this review's evidence.

## Ledger tail + re-check at 2026-11-29 23:30Z (same branch, later lap of crew.19)

Suite ledger grew to 215 recorded entries (of 484 test files) before the run died with the
sweep window — `ci-out/exits.json`, no `done.json`. Reds: 8 total, all convoy-load classes
(rc=124 timeouts: `test_11_integration_crash_resume`, `test_11_integration_lane_supervisor`,
`test_budget_cue_bbfy`; rc=1 spawn-path failures: `test_11_integration_team`,
`test_amended_roster_race_cj2`, `test_config_input_paths_jam8`, `test_config_input_tmuu`,
`test_model_law_dad50be0`). Same conclusion, firmer numbers: suite-green not certifiable
at the candidate during the sweep.

Fresh board/repo re-check at 23:30Z (verdict UNCHANGED):
- `git fetch origin feat/ui2-proof-driver; git rev-list --count 93701e6..FETCH_HEAD` = 22;
  `git diff --stat 93701e6...FETCH_HEAD` = 37 files +2800/−1414; tip still `1019a368`
  (ls-remote). New remote refs `feat/ui2-proof-driver-slice-b` @ `dcfd7cd6` and
  `...slice-b-waveb` @ `cf6d7030` — slice-B work not yet merged into the candidate either.
- l62 `IN_PROGRESS` (assignee hermes, lease expired, heartbeat 21 h stale); its sub-slices
  4fy/4gf/iqf in_progress (4gf read-back confirms `in_progress hermes`), xow open —
  l62's A/B/C + retention + boot-witness gate unmet.
- Gap comment on bd_2026-11-13-shu posted 2026-11-29 21:06Z read back via
  `bd comments bd_2026-11-13-shu` — 4 comments, tail = the hermes GAP stamp.

shu stays OPEN: no force-close while l62 blocks; no fake close without the driver receipts.

## Re-check at 2026-11-30 08:31Z (crew.19 re-drive lap; verdict UNCHANGED)

Session died on gateway session-boot failures (crew.19.a9/a10 logs: "No session found
matching 'wf:...crew:19:...' and a new titled session could not be created") after
committing `6283e7f` but BEFORE pushing the branch. This lap re-measured every gate and
published the branch.

Fresh measurements (2026-11-30 08:31Z, estate):
- `git ls-remote origin feat/ui2-proof-driver` → tip still `1019a368`;
  `git fetch origin feat/ui2-proof-driver; git rev-list --count 93701e6..FETCH_HEAD` = 22;
  `git diff --stat 93701e6...FETCH_HEAD` = 37 files +2800/−1414 (identical to 23:30Z lap).
- slice-b refs unchanged: `feat/ui2-proof-driver-slice-b` @ `dcfd7cd6`,
  `...slice-b-waveb` @ `cf6d7030` (ls-remote).
- Driver not merged anywhere on origin: `git fetch origin main` then
  `git merge-base --is-ancestor 1019a368 origin/main` = false.
- `bd dep list bd_2026-11-13-shu`: 5mc/8gx/ah9 closed; sole open blocker = l62
  `IN_PROGRESS` (assignee hermes). Sub-slices re-read: 4fy/4gf/iqf `IN_PROGRESS`,
  xow `OPEN` — A/B/C + retention + boot-witness gate still unmet.
- This branch published: `git push -u origin ship20/closecrew5/shu` (tip = this
  commit); read back via `git ls-remote origin ship20/closecrew5/shu`.

No code changes on this branch — review artifact only (REVIEW.md under
proof/review-W1, the bead's declared write scope), so no suite obligation; prior laps'
measured suite-ledger numbers (215/484 entries, 8 convoy-class reds, no done.json)
stand as recorded above.

## Verdict

NOT READY to close. W1 review pends on exactly one thing: the l62 real-app proof-driver
receipts (A/B/C captures + retention live receipt + Electron boot witnesses) landing on the
candidate (driver branch merged), then per-bead verification of that final head and closure
of l62 followed by this review. Original review1/review2 evidence trees exist only on the
owner's Mac (owner-side `~/.hermes/workflows/20261123-*`) and were not re-runnable from this
estate host; the estate-side checks above are the re-verification this seat could honestly
perform.

Commands run (estate): `git merge-base --is-ancestor db405cf 93701e6` (true);
`git log --oneline 93701e6..FETCH_HEAD | wc -l` (22);
`git diff --stat 93701e6...FETCH_HEAD` (37 files +2800/−1414);
`bd` board reads via crew.18 store export (251 rows, 2026-11-29T20:36 local) —
shu open/0 new comments since 2026-11-26, l62 in_progress.

## Re-check at 2026-11-30 12:58Z (closecrew5-wide lap; verdict UNCHANGED — still OPEN on l62)

Fresh measurements (estate, 2026-11-30 12:58Z):
- ah9 receipt re-verified: `git merge-base --is-ancestor db405cf 93701e6` rc=0.
- Driver unchanged and still unmerged everywhere: tip `1019a368`;
  `git rev-list --count 93701e6..origin/feat/ui2-proof-driver` = 22;
  `git diff --stat 93701e6...origin/feat/ui2-proof-driver` = 37 files +2800/−1414
  (byte-identical to the 08:31Z lap); `--is-ancestor` into origin/main rc=1,
  driver ahead of main = 22.
- NEW since last lap: origin/main advanced ec792be→`b40f431` (5 commits: #739 pack
  dirty-tree guard, #740 dashboard TTL co-size, #741 contract sentence pin, #742 CI
  re-pin v0.23.5, #744 quorum-default flip = closed 3ia's landing). Candidate and main
  have diverged: candidate ahead of main = 46, main ahead of candidate = 5. Pin bead
  (s20-feature-pin, blocked by this review) will need a re-cut or merge decision at
  sign-off; not this review's gate.
- Board: l62 `in_progress` (updated 2026-11-29T02:50:30Z, lease expired — no new
  receipt comment since the 09:31Z recheck), iqf `in_progress`, xow `open`;
  4gf/4fy reads starved by store lock convoy this lap (5 retries each), last-known
  in_progress per the 08:31Z lap. No l62 receipt is producible on this estate Linux
  box — A/B/C captures + retention live receipt + Electron boot witnesses need the
  owner's Darwin bench running the real desktop app.
- Candidate carries `tests/proof-harness/` incl. iqf set-1 captures and
  `tests/test_ui2_proof_driver.mjs` — unit-level driver scaffolding only; l62's own
  acceptance (green A/B/C + retention + boot witnesses on the merged head) unmet.

No code changes this lap (review artifact only → no suite obligation; prior laps'
suite-ledger numbers stand). shu stays OPEN: sole pend = l62 driver receipts.

## Re-check at 2026-11-30 17:12–18:05Z (crew.19 lap3; verdict UNCHANGED — OPEN on l62)

Git-side re-verification (all fresh this lap):
- `git ls-remote origin` @17:12Z: `feat/ui2-proof-driver` @ `1019a3684` (unchanged);
  `feat/ui2-proof-driver-slice-b` @ `dcfd7cd6`, `...slice-b-waveb` @ `cf6d7030`
  (unchanged); `main` @ `b40f431` (unchanged); `ship20/closecrew5/shu` @
  `93ddc0daae281b1cede353ab33ac1a933cfc8fd0` (published; head of this commit lineage).
- fetch + `git rev-list --count 93701e6..FETCH_HEAD` = 22;
  `git diff --stat 93701e6...FETCH_HEAD` = 37 files +2800/−1414 (byte-identical to
  the 08:31Z/12:58Z laps); `git merge-base --is-ancestor` driver→candidate rc=1
  (driver not merged anywhere). Candidate vs main: 46 ahead / 5 behind (unchanged).

Store side — lock convoy persists (17:17–18:02Z, closecrew6-tail active on this
store: crew.12 sweep4 reads, s20-launch-site close loop, ad2 chain reads):
- 12 `bd show` retries across three invocation shapes (210 s / 240 s
  `--include-comments --brief-deps`; 150–200 s single-row `--json`) all refused:
  `failed to load database "bd_2026_11_13": the database is locked by another dolt
  process`. Intermittent `Issue bd_2026-11-13-l62 not found` is the empty-fallback
  artifact (`embeddeddolt/beads/` exists beside the real DB; `bd history` errored on
  database "beads") — NOT a purge. Lock-holder sighting 17:24Z via /proc/fd match:
  sibling `bd-real show bd_2026-11-13-kve` (PID 309066, 1:02 elapsed).
- l62 re-read succeeded at 18:08Z (5552 bytes committed before exit-hang): `status
  in_progress`, assignee hermes, `updated_at 2026-11-29T02:50:30Z` — byte-identical
  to the 12:58Z lap, i.e. no new receipt since. Driver tip static for 5 consecutive
  laps corroborates: no bench receipts have landed.
- Lap3 gap comment attempt died at 18:02Z in the resolve phase (`locked` before any
  staging). Follow-up `bd comments bd_2026-11-13-shu --json` at 18:05Z rc=0 read
  back 8 comments: the 12:58Z-lap gap stamp LANDED as a single copy
  (2026-11-30T13:17:58Z author hermes, marker 'closecrew5-wide: review stays open')
  — no late-commit duplicates were minted; trail also carries closecrew6 GAP stamps
  at 09:15Z/09:31Z (independent lane, same verdict). Disclosure resolved.

Verdict UNCHANGED: shu stays OPEN, sole pend = l62 proof-driver receipts (A/B/C
captures + retention live receipt + Electron boot witnesses on the merged head —
owner Darwin bench, not producible on this estate Linux crew). No code changes this
lap (review artifact only); prior suite-ledger numbers stand (215/484 entries,
8 convoy-class reds, no done.json).

## Lap 4 — 2026-12-01T04:39Z c5-skinny-harvest (crew.13, run 20261201-034411-c5-skinny-harvest)

Git gates re-verified at candidate 93701e6 (post `git fetch origin`):
- driver tip `1019a3684e2c8e01df334738978d99a23821b510` (`git ls-remote origin
  refs/heads/feat/ui2-proof-driver`): `git merge-base --is-ancestor 1019a368
  origin/main` rc=1 and `... 1019a368 93701e6` rc=1 — unmerged anywhere, static
  6 consecutive laps. Candidate vs main: 46 ahead / 5 behind (unchanged).
- foundation ah9: `git merge-base --is-ancestor db405cf 93701e6` rc=0 — PR#714
  merge stands in candidate; ah9/5mc/8gx closed-on-receipt.

Store side — convoy gone, all reads succeeded this lap:
- `bd show bd_2026-11-13-l62`: `in_progress`, assignee hermes, lease expired
  (heartbeat 2 days ago), last comment 2026-11-29 12:39Z — no new receipt.
- gate beads: iqf in_progress (2026-11-29T02:47:36Z), xow open
  (2026-11-29T14:25:21Z), 4gf in_progress (2026-11-29T02:48:34Z), 4fy
  in_progress (2026-11-29T02:49:09Z) — all unchanged since the 11-30 laps.

Verdict UNCHANGED: shu stays OPEN, sole pend = l62 proof-driver receipts (A/B/C
captures + retention live receipt + Electron boot witnesses on the merged head —
owner Darwin bench, not producible on this estate Linux crew). No code changes
this lap (review artifact only); nothing code-side shippable while the pend is
bench captures. Gap stamp re-posted on bd_2026-11-13-shu this lap.


## Lap 4b — 2026-12-01T06:31:14Z c5-skinny-harvest REDRIVE (crew.13, run 20261201-034411-c5-skinny-harvest)

This session (redrive after this item's prior attempts died at session_create_contention;
lap 4 itself was banked by an earlier session of the same run at 0ccf5fc) independently
re-measured everything before judging. Ground truth beats orders.

Git side — at candidate 93701e6 after `git fetch origin`:
- `git merge-base --is-ancestor db405cf 93701e6` rc=0 — ah9 PR#714 merge stands in
  candidate; ah9/5mc/8gx read `✓ CLOSED` in the live store.
- `git merge-base --is-ancestor 1019a368 93701e6` rc=1 and `... 1019a368 origin/main`
  rc=1 — driver tip still unmerged anywhere, static 7th consecutive lap.
- `git rev-list --left-right --count 93701e6...origin/main` → 46 ahead / 5 behind (unchanged).

Store side — all reads succeeded this lap:
- `bd show bd_2026-11-13-l62`: ◐ IN_PROGRESS, lease expired (heartbeat 2 days ago),
  updated 2026-11-29, last comment 2026-11-29 12:39Z — no new receipt.
- gate beads: iqf ◐, 4gf ◐, 4fy ◐, xow ○ — none carries an exact-green A/B/C or
  retention receipt; l62 close law ("close only on exact green A/B/C and retention
  receipts") unmet.
- shu comment trail: lap-4 gap stamp present as a single copy (2026-12-01 04:40Z,
  author hermes, marker 'c5-skinny-harvest: shu stays OPEN'); per the closecrew6
  re-drive precedent (2026-11-30 09:31Z) this re-drive does NOT re-post a duplicate
  stamp — this ledger append is the re-drive's artifact.

Verdict UNCHANGED: shu stays OPEN; sole pend = l62 proof-driver receipts (A/B/C
captures + retention live receipt + Electron boot witnesses on the merged head —
owner Darwin bench, not producible on this estate Linux crew). No code shipped
(write scope is proof/review-W1; nothing code-side is shippable while the pend is
bench captures).
