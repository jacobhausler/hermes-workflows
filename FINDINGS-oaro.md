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
- Machine gates (`wait:{wait_s}` / `until_argv`) park ON A THREAD WITH THE
  PUMP (`park_gate(..., pump=_pump)`) and commit at their own deadline via
  `_gate_release_commit` mid-run, while sibling lanes keep running;
  staggered timers therefore release staggered (the closecrew-1129 shape:
  two 2 s gates behind a 6 s sibling release ≥1.5 s apart, BOTH before the
  sibling settles — test scenario (1)).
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
- `changelog.d/bd-2026-11-13-oaro.md` added (bump: minor; assembler
  `check` PASS, `list` floor v2.1.0). The prior attempts left the fragment
  out — a scheduling-semantics change ships with its fragment per 4d.
- Shard-ledger reds at head were taken while the lane tree was dirty mid
  squash (test_packaging names the dirty paths itself); serial suspect-set
  truth at head and base: `ledgers/{head,base}-suspects/exits.json`
  (`oaro-suite/serial_suspects.py`), classification by (name, exit) identity.
