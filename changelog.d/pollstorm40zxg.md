- perf(wf): `child_metrics` gains an opt-in snapshot window — the budget-cue
  watch leg reads state.db per tick, not per item thread (est-40zxg.17). A
  width-20 capped fan on a 3.2 GB co-resident state.db paid one fresh sqlite
  open + schema read + run fold PER ITEM per second (measured ~9k read
  syscalls/s, ~11 concurrent fold handles), starving the gateway's
  session.create: 31 unanswered creates, 28/43 item turnovers died
  `session_create_failed` with no retry. `child_metrics(run, home, cache=S)`
  serves every caller inside an S-second window from ONE fetch (single-flight:
  a caller racing an in-flight fold shares the prior snapshot or folds its own
  read — never queues, never blocks), bounded in count (64 entries,
  evict-oldest) and in age (30 s absolute — an expired-old snapshot is never
  served, so a watch leg cannot steer off a stale counter). STRICTLY opt-in:
  the default `cache=False` keeps the historical every-call fold byte-identical
  where the no-staleness law lives (the pre-dispatch budget meter reads
  spend-growing between dispatches). The budget-cue leg — the sole per-item
  poller — opts in at `cache=BUDGET_CUE_POLL_S`. Witnessed by
  tests/test_poll_storm_bound_40zxg.py: value-identical snapshots, 20-thread
  fetch bound per window, the age cap, the uncached default path, and the
  call-site opt-in; the DB-read witness (`metrics_cache_reads`) counts real
  folds. Synthetic 20-thread bench: 21 DB folds -> 1 with byte-identical fold
  truth (21x).
