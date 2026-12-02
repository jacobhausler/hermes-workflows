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
  re-admission at the amended ship commit: `ledgers/head-oaro-{0..3}`
  (4-way, clean tree) fused in `ledgers/head-oaro-merged/admission.json`;
  per-red adjudication (base-control runs, isolation repeats, one
  deterministic g255 re-pin) in FINDINGS-oaro.md §Final-gate lap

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

- lap: adversarial-review fixpass (2026-12-02, review at c04fa44e -> rework)
  command: re-review the lane tip after the fixpass amend
  verdict: machine/hold parks moved ONTO per-gate daemon threads (the
  reviewed interim parked inline and its pump launch arm was dead — EXP-A
  measured a sibling stalled the full 8 s window); pump_mode plumbing
  deleted; convoy case strengthened to absolute readiness-anchored windows
  + launch-during-park (24 checks, was 22); wave-boundary comment residue
  swept (wfcommon.py x6, operator-playbook stale_graph row); marker
  consumption and terminal verdicts stay scheduler-thread-only, parks only
  detect; re-park anchoring + #134 law untouched. Battery 41/41 GREEN at
  this tree (<run>/work/fixpass/battery.txt), skill_docs/scrub/validate
  GREEN; full-suite admission re-run recorded at the ship tip.

- lap: census-cadence rework (2026-12-02, owner field evidence after the
  fixpass push; tip a0454469)
  command: `node tests/test_poll_census_wide_w1.mjs` and the full desktop
  `.mjs` sweep, plus `python3 tests/test_census_pages_full_yjp.py
  tests/test_runs_offloop_ey31s.py`, `scripts/changelog_assemble.py check`,
  `python3 tests/test_release_identity_crew2a.py`,
  `hermes plugins validate .`, `python3 scripts/make_public.py /tmp/pub4`
  verdict: the reviewed census-blindness red is CLOSED at the client root —
  `listQuery().refetchInterval` now answers census-wide (liveness fact ->
  status histogram -> window only where the census cannot answer), two tiers
  only, pure, co-sizing and query shape untouched; the whole desktop `.mjs`
  case set is GREEN (the one bare-file red, `observe_outcome_cj2.mjs`, is a
  CLI-argv harness, not a suite case — absent from the suite ledger); cheap
  gates GREEN; `test_pack_provenance_w2n05.py` stays red with its BASE
  identity (missing pack member, #739 bytes-vs-rev lineage). Full detail:
  FINDINGS-oaro.md §Census lap.
