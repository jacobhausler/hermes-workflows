- fix(wf): the fan-out budget cue reads the shared state.db child-metrics
  join ONCE per poll period runner-wide instead of once per capped item
  (est-40zxg.17). Every live item thread used to re-run the whole fold every
  BUDGET_CUE_POLL_S — GLOBAL truth multiplied by fan width, no shared reader,
  no backoff; that fold is what ground the field window's state.db under ~11
  concurrent handles. `_shared_poll` fetches at most once per period per key
  with the PEER WAIT BOUNDED TO ONE TREE-WATCH TICK (review #777 round 3):
  the single-flight fold is advisory, the child monitor calling it is not,
  so a waiter whose PROCREE_POLL_S expires rides the last-known value (or
  honest absence) instead of parking on a stalled fold — a slow read can
  never delay the #61 watch, a stop/wall check, or a ceiling sample past the
  cadence the loop already kept, and per-key waiting is backpressure on that
  key's readers only. The cue stays advisory and re-earns itself next period.
  Measured at width 20 on this patch (fixture state.db, cue on, aligned
  all-cooking window, origin/main control legs back-to-back): state.db opens
  18–28/s → 1.0/s, read bytes 142–154 MB/s → 9.4 MB/s, read syscalls
  43–46k/s → 10.7–11.2k/s.
  Runner CPU 228–230% → 198–201% of one core: the #61 tree-watch /proc walk
  is the CPU-dominant half and this patch does NOT coalesce it — review #777
  round 2 removed the first candidate's shared-snapshot ride because a
  descendant can attach at any later tick and a watch consuming an older
  snapshot loses that ancestry forever once the intermediary dies (#61b B1:
  a false-clean `done` beside a live detached descendant). Every watch tick
  reads the table FRESH. A walk-side coalescing that preserves while-attached
  attribution is the remaining half of est-40zxg.17; the bead's
  <20%-CPU-at-width-20 target stays OPEN. Witnessed by
  tests/test_poll_storm_bound_40zxg17.py: primitive single-flight semantics,
  the real cue seam (two spawns share ONE read, each still earns its own
  cue), a width-8 end-to-end leg pinning state.db opens <= 2/s and read
  syscalls <= 15k/s (both red at the old width-proportional rates), a
  same-key exclusive-lock contention leg (ONE bounded grind serves both
  readers; the blocked peer rides honest absence and the next cycle re-earns
  the cue), late-attachment regressions at BOTH real watch seams
  (`_adopt_child` and `run_child`), and a blocked-sibling-monitor leg (a
  delayed fold on the monitored spawn's own key must not make the watch miss
  a mid-hold attach: partial/left_live_descendants with the survivor reaped,
  never `done` beside it alive) — the last legs are red at the
  shared-snapshot / unbounded-wait heads and green here.
