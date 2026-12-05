- feat(retry,door): `session_create_failed` self-heals — bounded fresh-skey
  re-drive, jittered backoff, run-wide spawn pacing (est-sy342.2, est-orcj9.110).
  The class (typed by #758) was the closed set's only first-attempt dead-letter
  under load: on live v2.3.1 a width-20 fan-out lost 60/104 items in a create
  burst (run 20261205-115318-hw-w2-apply-rung20) that the identical items
  survived minutes later, because the gateway answered `session.create` slower
  than the CLI's 30 s RPC budget and the refusal — the two-sided identity line
  `No session found matching '<key>' and a new titled session could not be
  created.` — was terminal at attempts 1 with an empty `attempts_log`. The
  notice itself proves the create never stuck and no work was billed, so the
  re-drive loses nothing: a dedicated fifth rung in `_drive_retry_ladders`
  (items AND plain nodes, plus `consolidate.batch` cells) respawns ONCE with a
  fresh session key after a jittered exponential backoff (default 4 re-drives,
  20 s base doubling to a 300 s ceiling, ±20 %; the door's `create_retry` run
  arg retunes: `cap` 0..8 — 0 disables, `base_s`/`ceiling_s`/`jitter`), each
  pass drawing the ONE shared `retry_budget` (exhaustion = typed
  `retry_skipped`, never a silent skip), the #61 quarantine re-applying, and
  the whole window stamped as the run's SPAWN-PACE deadline — every NEW spawn
  in that run then holds at a pace seam upstream of the door and the seat
  (`spawn.paced` events) instead of burning the queue into the same storm.
  Fail-closed controls hold: a schema-valid harvest outranks the rung (#4 law,
  `partial` commits), and a dead attempt whose state.db row billed api/tool
  calls is NOT re-driven (positive ledger evidence contradicts the notice;
  honest absence — the timed-out-create shape — passes). Past the cap the
  death commits UNRENAMED: the class stays on the record (never laundered to
  `transport_exhausted` — this ladder never sees it). The door ledger also
  stops reading these deaths as `other`: the verbatim marker is convoy proof
  whatever the wall clock says — the inference alone always missed them (a
  create refusal owns no turn report, so the fast-death shape reads `other`
  inside the window and past it), and a create storm now feeds the admission
  red/amber signal estate-wide — the estate-wide twin of the in-run pace.
  Pinned by `tests/test_session_create_redrive.py` (recovery at K+1 attempts,
  cap-out with the class preserved, budget draw, wall-clock pacing proof, both
  fail-closed controls, `cap: 0` byte-identical yesterday-shape, door-ledger
  convoy stamp).
