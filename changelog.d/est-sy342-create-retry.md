- feat(retry,door): `session_create_failed` self-heals — bounded fresh-skey
  re-drive of ATTRIBUTED create timeouts (est-sy342.2, est-orcj9.110).
  The class (typed by #758) was the closed set's only first-attempt dead-letter
  under load: on live v2.3.1 a width-20 fan-out lost 60/104 items in a create
  burst (run 20261205-115318-hw-w2-apply-rung20) that the identical items
  survived minutes later, because the gateway answered `session.create` slower
  than the CLI's 30 s RPC budget and the refusal — the two-sided identity line
  `No session found matching '<key>' and a new titled session could not be
  created.` — was terminal at attempts 1 with an empty `attempts_log`. The
  trailer alone is CAUSE-BLIND: the core prints it after ANY
  `GatewayClientError`, so a permanent refusal (e.g. permission_denied) rides
  the same line, and a timed-out reply does not prove the create did not
  commit (the gateway writes before replying). The re-drive is therefore gated
  on ONE narrow transient classification shared by the retry rung AND the door
  ledger (`_create_transient_cause`): the death must ALSO carry the CLI's
  timeout-naming lines, AND the dead attempt's own title must be invisible in
  the session store (the #102 join — a visible row, billed or not, means the
  create committed and only the reply was lost). Anything else — explicit
  refusal, unknown cause, committed create — stays TERMINAL on the first
  attempt: no re-drive, no convoy stamp, no second key minted. For an
  attributed, uncommitted timeout a dedicated fifth rung in
  `_drive_retry_ladders` (items AND plain nodes, plus `consolidate.batch`
  cells) respawns ONCE with a fresh session key after a jittered exponential
  backoff (default 4 re-drives, 20 s base doubling to a hard 300 s ceiling —
  jitter clamps after the multiplier; the door's `create_retry` run arg
  retunes: `cap` 0..8 — 0 disables, `base_s`/`ceiling_s`/`jitter`), each pass
  drawing the ONE shared `retry_budget` (exhaustion = typed `retry_skipped`,
  never a silent skip) and the #61 quarantine re-applying. The rung's ONLY
  wait is the shared abort-aware `_park_wait`: stop and fan-out quorum cancel
  cut it short; a create death no longer holds sibling spawns at a second
  run-local pace seam (the pacing poll added with this fragment's first cut
  was DELETED — it snapshot one wall-clock deadline, ignored sibling
  extensions, and had no monotonic elapsed bound; the estate-wide admission
  wait is the door's alone). A schema-valid harvest outranks the rung (#4 law,
  `partial` commits); past the cap the death commits UNRENAMED (the class
  stays on the record, never laundered to `transport_exhausted` — this ladder
  never sees it). The door ledger reads an ATTRIBUTED create timeout as
  `convoy` whatever the wall clock says (pre-fix these deaths were invisible
  to red — a create refusal owns no turn report, so the fast-death inference
  always missed them); an unattributed trailer stamps nothing special, keeping
  permanent denials out of the estate-wide storm signal. SCOPE OF THE PROMISE:
  this is bounded recovery of attributed create deaths, NOT a fix for gateway
  create contention under burst — an offline width-20 wave (one attributed
  refusal per lane, default shared budget) recovered 6 lanes and terminally
  skipped 14; the burst envelope stays open in #782. Pinned by
  `tests/test_session_create_redrive.py` (unit classification incl. refusal
  and prose cases, hard-ceiling clamp, recovery at K+1 attempts, all attempts
  fresh keys on `#a0` with distinct suffixes, cap-out class-preserved, budget
  draw, overlapping simultaneous failures, stop- and quorum-cut backoff,
  refusal and committed-identity fail-closed controls, `cap: 0` byte-identical
  yesterday-shape, both door-ledger outcomes).
