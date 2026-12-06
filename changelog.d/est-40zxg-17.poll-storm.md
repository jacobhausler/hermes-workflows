- fix(wf): the fan-out budget cue reads the shared state.db child-metrics
  join OFF the child monitor path entirely (est-40zxg.17, review #777 round
  4). Every live item thread used to re-run the whole fold every
  BUDGET_CUE_POLL_S — GLOBAL truth multiplied by fan width, no shared
  reader, no backoff; that fold is what ground the field window's state.db
  under ~11 concurrent handles. Round 3's answer — single-flight with the
  peer WAIT bounded to one tree-watch tick — was overruled at round-4 review: ANY
  synchronous fold inside the monitor loop delays the next fresh #61 tree
  watch across a descendant-attach window, and the reviewer's cadence
  fixture answered false-clean `done` beside a live reparented survivor 3/3
  at c1270037 and at its merge tree (main and the no-wait ablation returned
  the correct partial verdict 3/3). Refining the wait was refused; the fold
  moved. The monitor thread now touches ZERO SQLite on the cue path:
  `_cue_metrics` stamps demand and rides the last value a runner-wide
  demand-gated daemon poller published (or honest absence — the cue is
  advisory, once per run, and re-earns itself next cycle; delivery is
  demand-window-scoped — a stalled fold can only delay the poller thread
  and starve the advisory cue, never the #61 watch, a stop/wall check or
  shutdown, and no hard one-period delivery bound is claimed). The poller
  folds each
  demanded key at most once per BUDGET_CUE_POLL_S, publishes without
  holding a lock across the fetch, folds its due list on the one poller
  thread so cycles cannot overlap, and DROPS a key — fetcher and published
  snapshot together — once its demand ages past two periods, so an idle
  poller scans an empty table and retains nothing — bounded and
  self-cleaning at every scale, with no eviction debt (est-sy342.10).
  Measured on this mechanism (leg B, width-8
  fixture state.db, aligned all-cooking window): state.db opens at bound
  <= 2/s (pre-fix ~8/s width-proportional) and read syscalls well under
  the 15k/s bound; the width-20 fixture legs of earlier laps (18–28/s →
  1.0/s opens, 142–154 → 9.4 MB/s, 43–46k → 10.7–11.2k syscalls/s, 228–230%
  → 198–201% CPU) measured the same one-fold-per-period contract the poller
  keeps — the DB win carries, and the runner CPU stays dominated by the
  #61 tree-watch /proc walk, which this patch does NOT coalesce: review
  #777 round 2 removed the first candidate's shared-snapshot ride because a
  descendant can attach at any later tick and a watch consuming an older
  snapshot loses that ancestry forever once the intermediary dies (#61b
  B1). Every watch tick reads the table FRESH. A walk-side coalescing that
  preserves while-attached attribution is the remaining half of
  est-40zxg.17; the bead's <20%-CPU-at-width-20 target stays OPEN.
  Witnessed by tests/test_poll_storm_bound_40zxg17.py: demand-only first
  polls, one fold per cycle per demanded key with object-identical rides,
  demand decay (an un-read key is EVICTED — fetcher and snapshot gone, no
  spin past completed cues), the real cue seam (two spawns' first polls
  open ZERO reads and
  share ONE fold, each still earns its own cue), a width-8 end-to-end leg
  driving the REAL daemon thread and pinning state.db opens <= 2/s and
  read syscalls <= 15k/s (both red at the old width-proportional rates), a
  real-DB exclusive-lock contention leg (monitor polls open ZERO
  connections under the lock; one fold cycle grinds exactly the bounded
  retries and ends honest-absence; the released lock's next cycle
  publishes and no cue is lost), late-attachment regressions at BOTH real
  watch seams (`_adopt_child` and `run_child`), and the held-sibling-fold
  leg (a fold held across the whole monitored run never parks the monitor:
  partial/left_live_descendants with the survivor reaped, every fold call
  on the sibling thread exactly once, aged demand never re-folds) — the
  last legs are red at the shared-snapshot, blocking-ride, and
  bounded-wait heads and green here.
