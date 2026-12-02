# Receipt — wave-oaro-scheduler (bd_2026-11-13-oaro)

Ship artifact for the wave-scheduling-unit deletion. Rulings, per-change
rationale, and preservation proofs: `FINDINGS-oaro.md` (repo root).
Branch `oaro/continuous-scheduler`, base `196789e0` (origin/main at lane
cut), ONE squashed commit; its sha is the branch tip
(`git rev-parse oaro/continuous-scheduler`), pinned here by tree so an
amended ship stays honest: verify the tree digest equals the tip's.

Laps (facts; re-derivable by re-running the exact command):

- lap: targeted proof
  command: `python3 tests/test_continuous_sched_oaro.py`
  verdict: ALL PASS (convoy stagger, hold-mid-run, O-9 kill door,
  steer survival, budget-1 determinism — the five scenario labels print
  one PASS line each; count re-derivable from the file's check() calls)
  run_at: lane tree at ship commit

- lap: adjacent boundary-law regressions
  command: `python3 tests/test_waitgate_0923.py &&
  python3 tests/test_amendment_evidence_e18.py &&
  python3 tests/test_stale_queued_spawn_byft8.py &&
  python3 tests/test_partial_rescue_law_134.py &&
  python3 tests/test_engine.py`
  verdict: each prints its own PASS/ALL PASS tail; see per-test logs in
  the shard ledgers below (same commands, captured)
  run_at: lane tree at ship commit (post de-leak wording flips)

- lap: full suite — base
  command: `scripts/suite.py <base-wt 196789e0> ledgers/base-{0..7}
  --shard i/8` then `--merge`
  verdict: `ledgers/base-merged/exits.json` — case list length and reds
  are in the ledger itself (admission identities: name+exit);
  the 6 base reds are enumerated in FINDINGS-oaro.md §Tests
  ledgers: <estate-work-root>/oaro-suite/ledgers/

- lap: full suite — head (admission vs base)
  command: `scripts/suite.py <lane tip> ledgers/head-{0..7} --shard i/8
  --baseline ledgers/base-merged/exits.json` then `--merge`
  verdict: `ledgers/head-merged/admission.json` — the introduced/
  pre-existing split is computed by suite.py, not by hand
  ledgers: same dir

- lap: scrub audit
  command: `python3 scripts/make_public.py /tmp/pub-oaro`
  verdict: must print `0 scrub hits` — verdict recorded below at ship
  time

- lap: card flip
  command: read `<estate-work-root>/
  domainmill/cards/u038.json` (`verdict`, `flip_oaro`)
  verdict: u038 flipped to merge/delete citing bd_2026-11-13-oaro and
  owner statement msg 607637 (session 20261128_024409_147b3f); the
  per-wave record-memoization re-justifications are marked dead in place

- lap: bead
  command: `bd show bd_2026-11-13-oaro`
  verdict: close comment carries this receipt's path and the ship sha
