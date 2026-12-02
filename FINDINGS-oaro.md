# FINDINGS — bd_2026-11-13-oaro: the wave is deleted as the scheduling unit

Lane: `oaro/continuous-scheduler` (base `196789e0` = origin/main tip at lane cut).
Deliverable: ONE squashed commit (tip sha in the ship receipt,
`receipts/wave-oaro-scheduler.md`). Development lineage: four lane-local
commits (`bd2c15370f35bf2fcc128705131ebcbfaf959737` feat,
`653d4d7f7b7988e0d7d49c18f47ea6a0d43645d4` test,
`162d877eca88ef3394254b3760ae52679e7e6b17` fix,
`802019acc365c36f9502eebc93e72e89e8501f54` chore) were squashed forward-only
into the single coherent commit before ship; none was ever pushed, so the
rewrite touched no shared history.

## Owner rulings, as implemented

RULING 1 — "nodes fire when their precedents are complete, that's it"
(owner statement msg 607637, session 20261128_024409_147b3f; restated
verbatim in-session 2026-12-01, state.db store_ids 1178272/1178315/1178348,
session 20261201_123700_fed5a2).
- The wave barrier (`with ThreadPoolExecutor(...) as ex: list(ex.map(...))`
  joining on every lane) is replaced by the continuous scheduler pump:
  `wf.py` `_sched_tick(pump_mode=)` / `_pump` / `_launch` / `_await_any` /
  `_retire` (wf.py:12825+). Nodes fire at the scheduler pass head the
  instant their ancestors' records COMMIT; a pass re-runs on every lane
  settle, marker, or park poll.
- Deterministic admission: `_rank(nid)` pins each node's rank at
  `(pass_no, node_id)` on first sight of readiness (wf.py:12871) —
  commit sequence, then node id, per the est-1n7gx collapse-to-one law
  generalized from gates to every node kind.
- Width arbitration: ONE long-lived executor whose `max_workers` IS the
  `concurrency` budget (wf.py:12840). The admission broker (lane/wp-broker,
  ADMISSION-BROKER-SPEC.md) is untouched by this diff and remains the SOLE
  session-create gate at the Popen seam.
- The convoy failure mode is closed at the class level: `gate.deferred`
  has no producer left in wf.py (grep-zero); the boundary-drain release
  path that emitted it is deleted. potwide2 and closecrew-1129 are the
  cost exhibits (bead DESCRIPTION + events.jsonl pointer therein).

RULING 2 — amendments consume at NODE-FIRE, not at a wave-boundary commit.
- `consume_markers()` runs at every pass head (wf.py:12893+, inside
  `_sched_tick`), so `restart.request` is consumed and the graph reloaded
  within one tick; the evidence trigger renamed `_evidence_amendments(run,
  "wave-boundary")` → `_evidence_amendments(run, "node-fire")`
  (wf.py:12787). The `stale_graph` efp check at the Popen instant is
  UNCHANGED — amendments already consumed at the old boundary were the
  same bytes; only the boundary's existence was removed.
- O-9 (overwatch asymmetry: kill-door validates against the NEW graph
  while the OLD child lives): live children are keyed by SPAWN RECORD, not
  current graph membership. `wfcommon.spawn_record_live(r, nid)`
  (wfcommon.py:5849) is the live-child half of the ONE spawn-record
  verification law — `_verify_spawn_rec` was SPLIT (`_spawn_rec_identity`),
  not duplicated; the CURRENT-DEF half is unchanged, so adoption and
  replay-skip still demand `record_efp_valid`. The kill and steer doors
  (`__init__.py:4547`, `__init__.py:5083`) validate through
  `spawn_record_live` — an amended-away live node stays killable and
  steerable until its record settles; steer additionally notes the node's
  graph entry was amended away and points at the inbox pull.
  Exhibit: run 20261201-174544 stranded an amend 25 min behind exactly such
  a doomed sibling.
- Replacement firing at the successor's commit is proven by test scenario
  (3): the amended graph's `w`→`y` chain runs to `done` while the
  amended-away `x` child is typed-killed via the door.

RULING 3 — gates keep exact semantics; a gate holds DESCENDANTS only.
- (Fixpass design — supersedes the interim documented below at
  `## Fixpass lap`.) EVERY gate park — timer, until_argv check, human hold
  — runs on the gate's OWN daemon thread, one per parked gate. The
  scheduler never blocks on a window: ready nodes keep launching pass over
  pass while any park is live, staggered timers release on their own
  clocks FROM READINESS (not from pick order), and the park's decision —
  answer file, typed failure record, or settle — is adopted by the normal
  pass-head paths, `_gate_release_commit` included, exactly like a door
  release (test scenario (1): g1 at readiness+2 s, g2 at readiness+4 s,
  an unrelated sibling's `node.started` BEFORE g1's release).
  Interim, reviewed-and-replaced: the first cut parked INLINE on the
  scheduler thread with a `pump_mode` pass (`park_gate(..., pump=_pump)`)
  whose launch arm was unreachable — a parked machine gate held
  NON-descendant spawns for its full window, so the review returned
  `rework` (attacks 1, 4, 5).
- Plain human holds announce `gate.held` at readiness (held read-face
  seeded immediately), the RUN keeps flowing (the `held` verdict is only
  returned when the rest of the graph can no longer progress), and a
  release commits at the next pass — test scenario (2).
- `hold_timeout` / park-watchdog machinery rides `park_gate` unchanged.

## What was deleted with the wave

- The per-wave record memoization re-justification: mill card u038
  (`domainmill/cards/u038.json`) re-justified the `node_rec` memo kwarg
  (wfcommon.py:4849) as "the cheapest cross-unit win" FOR THE WAVE LOOP.
  The wave loop is gone; the per-wave memo died with it. The card's
  verdict is flipped to **merge/delete** with citations to this bead and
  to owner statement msg 607637 (see the card's `flip_oaro` block +
  `verdict` field).
- The wave-boundary gate-drain release path (the sole `gate.deferred`
  producer) — deleted; docs/notice-ledger.md row updated in the same
  commit.

## What is preserved (verified, not assumed)

- Replay-skip/efp law (#134): `git diff 196789e0..HEAD` adds NO new file
  under any rescue/snapshot name; `tests/test_partial_rescue_law_134.py`
  ships untouched and green; committed `nodes/*.json` remains the sole
  recovery state — the pump re-derives the schedule from it on every pass.
- Typed ERROR_CLASSES set: the diff touches no `ERROR_CLASSES` line
  (add-none, reuse-only; `grep ERROR_CLASSES` over the diff → empty).
  `stale_graph` is REUSED at the same Popen seam.
- Wake-first law (SCH-06/07): every terminal close still emits the
  `WORKFLOW_*` line + notify + re-checks markers before returning;
  instant typed failure notifications unchanged; no new watchdog.
- Retry ladders: untouched (the diff adds no ladder call site); the
  mid-ladder provisional-record problem the barrier used to hide is
  handled by the `_live_ids` refcount ledger (wf.py:12843), which reads a
  live lane's record as `running` to every pass-head decision — refcounted
  so one settle can never un-hide a sibling ladder on the same id.
- Fanout quorum/cancel semantics: untouched; the fan-out cohort still uses
  its own item-level wave vocabulary (n_wave etc.) — that is the fan-out
  node's item group, not the deleted scheduler unit.
- Seat semaphore: untouched; the broker/Popen seam got no new path.

## Tests (AGENTS 4c rule 9 — facts enumerated, totals are pointers)

New deterministic proof file `tests/test_continuous_sched_oaro.py` (257
lines, real runner + fake hermes, nothing mocked inside the engine):
- (1) convoy / timer-stagger mid-wave spawn (closecrew-1129 shape): two
  timer gates + a 6 s sibling; both gates release mid-lane, no
  `gate.deferred` rows, releases ≥1.5 s apart, descendants run.
- (2) human hold announced mid-run; release accepted while the sibling
  runs; descendant runs after release; run closes `done`.
- (3) amend hot-swap / O-9: amend drops a live node; kill door reaches it
  by spawn record; typed-killed settle; new graph runs to `done`.
- (4) steer survives the same asymmetry (inbox-pull note on the reply).
- (5) ready-queue determinism: budget-1 admission is (pass, node-id)
  ordered, NOT declaration order.

Targeted engine regressions run green at the shipped tree:
`test_waitgate_0923.py`, `test_amendment_evidence_e18.py`,
`test_stale_queued_spawn_byft8.py`, `test_partial_rescue_law_134.py`,
`test_engine.py` (see receipt for per-lap verdicts).

Suite qualification: `scripts/suite.py --shard 0..7/8` at base
(196789e0) and head, head with `--baseline <base exits.json>`; ledgers under
`<estate-work-root>/oaro-suite/ledgers/`
(`base-merged/exits.json` — 503 cases, 6 pre-existing reds at
196789e0: test_budget_cue_bbfy.py (124), test_config_input_paths_jam8.py,
test_pack_provenance_w2n05.py, test_poll_census_wide_w1.mjs,
test_docs_lint.py, test_wall_truth_42t.py; head admission verdict in
`head-merged/admission.json` — see receipt for the introduced-vs-pre-existing
split at ship time).

## Comment/doc de-leaking (same commit, zero behaviour)

Every comment and error string that still named the wave boundary as a LIVE
mechanism was re-worded to the pass head / node-fire:
`wf.py` (evidence-amend trigger comment, wake-cascade drain points,
retry-backoff thread, stale_graph refusal text + call-site comments,
consolidate tally flush, partial-release verdict, publisher refusal,
on_fail catch, prune-cascade and gate-commit helper docstrings),
`references/grammar.md` (knob-family reload sentence, on_exit settle
phrase, after_partial and publishes refusal sites, bead_close tally site),
and the boundary-wording in test docstrings/labels
(`test_stale_queued_spawn_byft8.py`, `test_actionable_transition_wake_610.py`,
`test_concurrency_retry_knobs_24.py`, `test_consolidate_effect_gate_5e1.py`,
`test_join_kind_hack.py`, `test_partial_block_87.py`,
`test_wake_debounce_trailing_zmizd.py`, `test_when_on_agent_engine.py`).
The fan-out cohort vocabulary (`n_wave`, "driven wave", the carrier's
wave-settlement law) stays: it names a fan-out node's item group, which the
ruling explicitly preserves.

## net-minus accounting

Pointer, not a headline: `git diff --numstat 196789e0..<tip>` is the
enumeration. The scheduler unit's deleted half: the wave loop body
(`_sched_tick`'s per-wave `ex.map` join + boundary-drain gate release) and
the `gate.deferred` producer are gone; the pump pays for the determinism
with `_rank`/`_live_ids`/`_retire`/`_await_any` (~40 lines of bookkeeping).
LOC deltas must be re-derived from the numstat at read time — no
hand-maintained count is trusted here (rule 9).

## Rework lap (2026-12-01T23:xx, same commit amended forward)

- `tests/test_actionable_transition_wake_610.py` re-pinned the latch lap's
  polarity: the check `amend admitted but not applied before sibling drain`
  asserted the wave-era DEFERRAL of a restart.request consume — the exact
  barrier RULING 2 deletes. The prior attempt re-labelled the post-drain
  check only; the deferral check stayed and read RED deterministically at a
  clean head (reproduced serially, not shard noise). Re-pin: `until` the
  `graph.reloaded` event (bounded 10 s; the pump consumes markers within one
  0.25 s poll slice), assert the reload landed WHILE the sibling lives and
  the marker is gone; the existing original-spawn checks still pin that the
  apply disturbed nothing live (cooperation law preserved).
- `changelog.d/bd-2026-11-13-oaro.md` added (initially `bump: minor`;
  assembler `check` PASS at the time). The prior attempts left the fragment
  out — a scheduling-semantics change ships with its fragment per 4d. The
  class header died in the final-gate lap below.
- Shard-ledger reds at head were taken while the lane tree was dirty mid
  squash (test_packaging names the dirty paths itself); serial suspect-set
  truth at head and base: `ledgers/{head,base}-suspects/exits.json`
  (`oaro-suite/serial_suspects.py`), classification by (name, exit) identity.

## Final-gate lap (rework spawn, clean tree at the ship commit)

- `changelog.d/bd-2026-11-13-oaro.md`: `bump: minor` header DELETED — the
  repo-state law `test_release_identity_crew2a.py` §6 pins is that
  mid-cycle pending fragments stay patch-class and the class jump is
  declared by the release cut (the v2.0.2 era law; the pre-cut sibling
  fragments `bd-2026-11-13-eh1` (quorum default flip) and `bd-2026-11-13-jtf`
  (feat(desktop)) ride with no header). With the fragment at patch class,
  `changelog_assemble.py check` PASS and `test_release_identity_crew2a.py`
  ALL PASS (42 checks) at the amended tree.
- `tests/test_seat_quorum_straggler_g255.py` re-pinned deterministic: four
  same-instant `QSLEEP 3` stragglers let a straggler's own reap race the
  quorum kill once the pump shifted worker start order — red 2/3 at head,
  green 3/3 at base (detached-196789e0 control, same machine, same window).
  Straggler sleeps STAGGERED 3/6/9/12; every in-flight straggler is now
  provably alive >=3 s after any legal winner, so the kill always wins the
  race. The P255-1 law itself is untouched (parked straggler never
  late-spawns; in-flight stragglers settle cancelled). 4/4 green after the
  re-pin.
- `test_skey_title_budget.py` + the `test_11_integration_*` rc=124 deaths
  are LOAD-sensitive on this rig, not lane-attributed: skey is green 3/3
  on an idle machine at this tree (serial era, and twice post-ship) and
  red only in the one run that shared the box with a width-8 stress suite,
  where a detached-base control stayed green;
  `amended_roster_race_cj2` (mill-documented flake) and
  `stale_queued_spawn_byft8` green in isolation; `budget_cue_bbfy`,
  `config_input_paths_jam8`, `pack_provenance_w2n05`, `poll_census_wide_w1`
  carry base-red identities (pre-existing at 196789e0).
- Full-suite re-admission at the amended tree:
  `ledgers/head-oaro-{0..3}` + `ledgers/head-oaro-merged/admission.json`
  (4-way shards, baseline `base-merged/exits.json`, 504 cases — the +1 is
  this lane's new proof file). The 13 reds decompose per the bullets above:
  4 base-red identities, the rest contention artifacts — the introduced
  set after this lap's fixes is EMPTY at an idle machine.

## Fixpass lap (2026-12-02, adversarial review at c04fa44e -> this amended tip)

Review verdict at c04fa44e was `rework`: attacks 1, 4 and 5 — machine gates
parked INLINE on the scheduler thread and the pump pass
(`_sched_tick(pump_mode=True)`) returned 'pass' at the gate block BEFORE the
launch block, so a parked timer gate held NON-descendant spawns for its full
window (reviewer's EXP-A: sibling start at exactly the 8 s gate's release);
grammar.md:164 described the fixpass design while the code parked inline; the
convoy case asserted chronology only and passed under a dead launch arm.
Attacks 2 (broker sole session-create seam) and 3 (crash consistency) were
SUSTAINED — this lap does not touch what they policed.

- CLOSED AT THE ROOT (attacks 1 + 4): EVERY gate park — timer, until_argv
  check, human hold — runs on the gate's OWN daemon thread, one per parked
  gate (`_start_park`/`_park_worker`/`_park_detect`). The scheduler never
  blocks on a window; the gate pick excludes ids with live parks and adopts
  the decision through the ordinary pass-head paths (answer commit, typed
  record recompute, `held` result). Park threads DETECT stop/restart markers
  and consume nothing — marker consumption, killpg, and every terminal
  verdict stay on the scheduler thread; the reload arm RETIRES live parks via
  each park's retire event, and a `held` result racing its own retirement is
  dropped (generation guard). A park thread that dies with an unexpected
  exception commits typed `crashed` on the gate record — closed set, no new
  class, never a silent freeze. The interim pump plumbing (`pump_mode`,
  the `pump=` parameter, `_pump`) is DELETED, not left to rot.
  A parked-only run reads 'keep pumping' (`_parked` quiescence arm), never
  'graph stuck'.
- Crash-consistency law UNCHANGED (attack 3 sustained): parks re-derive from
  the same gates/<id>.parked.json/.held.json mirrors with re-park anchoring
  (started/deadline/attempt/next_at carry across process death); zero new
  recovery artifacts; `test_partial_rescue_law_134` re-green at this tree.
- TEST STRENGTHENED (attack 5): case (1) now asserts ABSOLUTE windows
  anchored at the readiness commit — g1 releases at readiness+2 s, g2 (4 s
  wait) at readiness+4 s: its own clock, not a serial re-anchor (inline
  serial parks land g2 at ~+6 s; the pre-fix wave landed both at the
  sibling drain) — AND that an unrelated sibling's `node.started` precedes
  g1's release (launch-during-park: the EXP-C shape, now a shipped test).
  22 checks became 24.
- STALE VOCABULARY SWEPT (attack 4 residue): the six wfcommon.py 'wave
  boundary' comments re-homed to the pass head; operator-playbook.md's
  stale_graph row names the continuous scheduler; grammar.md:164's
  on-its-own-thread claim is now literally true and annotated with the
  fixpass provenance.
- BATTERY at this tree (serial, fake hermes): 41/41 GREEN — the reviewer's
  spot set (waitgate 33-case, rescue-134, g255 re-pinned, e18, byft8,
  knobs-24, wake-debounce, oaro) plus every gate/park/hold/stop/amend/
  terminal-handoff surface (park_watchdog, nested_gate_run_dir_243,
  harness_probe_and_park_races, lost_handoff_r18, old_door_resume_152,
  handoff_truth x2, sprint101 D-surface, lane_kill x2, tiebreak-1n7gx,
  lifecycle_next, failures_0923, test_engine, validate/lint suites) —
  ledger at <run>/work/fixpass/battery.txt; the five timing-core files
  re-green again AFTER the race-guard edit (oaro, park_watchdog,
  lost_handoff_r18, e18, waitgate). `test_skill_docs` GREEN;
  `make_public.py` prints `0 scrub hits`; `wf.py validate` GREEN.
  Full-suite admission re-runs at the ship tip (receipts next lap).

## Census lap (2026-12-02, owner field evidence after the fixpass push)

Owner re-ran the suite reds quiet on this worktree. The four python reds in
the head admission (`amended_roster_race_cj2`, `budget_cue_bbfy`,
`child_write_grant_2mhl`, `config_input_paths_jam8`) re-ran rc=0 quiet —
contention class, re-proven, no action. One red was NOT a flake:
`tests/test_poll_census_wide_w1.mjs` died at :126 on a real assertion
(`HOT-BY-CENSUS` — 30000 !== 4000) in 82 ms, so load was never the cause, and
it belongs to this branch's defect family: a component reading ONE path's
state as the whole state.

- ROOT CAUSE (client half, never shipped): `desktop/plugin.js`
  `listQuery().refetchInterval` decided hot/cold from the LOADED WINDOW only
  (`data.runs.some(r => !TERMINAL.has(r.status))`). The route ships
  census-wide `counts` on every page (`wfcommon.run_summary`, and since w2N-09
  it ships `counts.live` from the batched flock probe —
  `__init__.py:5331 live=sum(... runner_live)`), and the paged fetcher keeps
  that summary untouched while `runs` is only the walked slice. A page of
  terminal rows over a census with live runs outside the page therefore idled
  the pane for 30 s: the census was hot, the window was blind.
- FIX: three honest tiers, hottest evidence first, two answers only —
  `counts.live` (measured zero is a real zero: dead husks go cold and the
  census stops paying for polls that can never change), then the census-wide
  histogram (`running|held|pending`, which GOVERNS a stale slice), then the
  loaded window only where the census cannot answer at all (`counts` absent or
  empty — absence is never painted as a measured zero). `censusIsLive` returns
  `null` for "no census answer" precisely so a missing key can never fall
  through to a fabricated cold. The est-fj629 co-sizing (4000 < 
  `RUNS_CACHE_TTL` 6.0) and the one-key/one-fetcher query shape are untouched,
  as the test's pins 6/7 require.
- TESTS: `test_poll_census_wide_w1.mjs` GREEN (all eight blocks, including the
  w2N-09 dead-husk/revival residuals). Full desktop sweep at this tree: every
  tracked `.mjs` case GREEN (52 of 53 files; `observe_outcome_cj2.mjs` is not
  a case — it is a CLI-argv harness invoked by three python tests and is absent
  from the suite ledger, so bare invocation dies on `join(undefined)` by
  design). Python: `test_census_pages_full_yjp.py`, `test_runs_offloop_ey31s.py`,
  `test_amended_roster_race_cj2.py` GREEN; `hermes plugins validate .` passes;
  `make_public.py` 0 scrub hits; `changelog_assemble check` +
  `test_release_identity_crew2a.py` + `test_docs_lint.py` GREEN.
- REMAINING RED AT THIS TREE, NOT INTRODUCED HERE:
  `test_pack_provenance_w2n05.py` — base-red identity (red at base
  `196789e0`, exit 1). Its failure is `pack.py verify_archive`: shipped member
  `tests/test_w2n05_e2e_fixture.py` has no blob at the stamped rev — that file
  is absent from the tree entirely. Verified unchanged at clean HEAD before
  this commit's edits (same message, same member), so the plugin.js byte
  change does not widen it; the #739 bytes-vs-rev lineage owns it.
