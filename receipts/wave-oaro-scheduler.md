# Receipt — wave-oaro-scheduler (bd_2026-11-13-oaro)

Ship artifact for the wave-scheduling-unit deletion. Rulings, per-change
rationale, and preservation proofs: the campaign FINDINGS ledger, harvested
at a52f58bb into the estate BUGHUNT report (dropped from the published tree
per campaign convention 6f5d0ee7).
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
  verdict: must print `0 scrub hits` — the verdict is recorded by the
  census-tail lap below (0 hits at the tail tree, 920 files)

- lap: card flip
  command: read `<estate-work-root>/
  domainmill/cards/u038.json` (`verdict`, `flip_oaro`)
  verdict: u038 flipped to merge/delete citing bd_2026-11-13-oaro and
  owner statement msg 607637 (session 20261128_024409_147b3f); the
  per-wave record-memoization re-justifications are marked dead in place

- lap: bead
  command: `bd show bd_2026-11-13-oaro`
  verdict: close comment carries this receipt's path and the ship sha

- lap: census-cadence tail (2026-12-02, ship/oaro-census-tail, PR #<<PR>>)
  command: `node --experimental-strip-types
  tests/test_poll_census_wide_w1.mjs` and the listQuery-region `.mjs` set
  (`test_census_full_fetch_yjp`, `test_metrics_missing_ui`,
  `test_pane_render_uncapped`, `test_pill_rail`,
  `test_proof_harness_runs_paging`, `test_terminal_partial_w2n08`), plus
  `python3 tests/test_census_pages_full_yjp.py &&
  python3 tests/test_runs_offloop_ey31s.py &&
  python3 tests/test_docs_lint.py && python3 tests/test_examples.py &&
  python3 tests/test_examples_bundle_ypx.py &&
  python3 tests/test_skill_docs.py &&
  python3 tests/test_release_identity_crew2a.py`,
  `python3 scripts/changelog_assemble.py check`, `hermes plugins validate .`,
  `python3 scripts/make_public.py <audit-dir>`
  verdict: the census ladder is GREEN at the authoritative plugin.js —
  ef84a247 re-derived the cadence onto the desktop-2.1 rewrite (the rewrite
  had regressed it to the window key; the existing test reproduced the cold
  pane in 82 ms), this tail carries the changelog record the v2.2.0 fold
  never carried plus the last wave-boundary-as-live-mechanism strings
  (operator-playbook stale_graph row, bead-to-prod publisher narrative,
  docs_lint fixture narrative) and no plugin.js edit. test_poll_census_wide
  ALL PASS (all 8 blocks); region .mjs 6/6 PASS; docs_lint RESULT PASS;
  examples 6/6 + bundle 16/16 + skill_docs + census/offloop ALL PASS;
  crew2a ALL PASS (42 checks, no bump exception — fragment is patch class);
  changelog check PASS (2 fragments); plugins validate PASS; make_public
  0 scrub hits (920 files). test_pack_provenance_w2n05 holds its base-red
  class at the merged tip only (missing pack member at the stamped rev,
  #739 bytes-vs-rev lineage; E5 skips on a dirty pack surface).
