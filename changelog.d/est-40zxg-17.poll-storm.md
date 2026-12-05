- fix(wf): one bounded SHARED poll per tick kills the fan-out read storm
  (est-40zxg.17). Every live fan-out item thread ran its OWN liveness poll —
  the est-bbfy budget cue re-read the WHOLE state.db child-metrics fold every
  BUDGET_CUE_POLL_S and the #61 tree watch re-walked the whole /proc table
  every PROCREE_POLL_S — both GLOBAL truth, so N children multiplied the
  identical read with no shared reader and no backoff. Offline repro (fixture
  HOME, tests/fake children, aligned all-cooking window, width 20 vs 1):
  state.db opens 17.0 vs 0.7/s, /proc io read syscalls 41,650 vs 2,419/s,
  runner CPU 219 vs 7 % of one core — the field shape (232 % CPU, ~9k
  reads/s, ~9 MB/s, ~11 concurrent state.db handles, 28/43 item turnovers
  session_create_failed under the same window; the h2 measurement harness and
  rows are evidence, not product — kept outside the repo, linked from the PR).
  Fix: `_shared_poll` holds ONE LOCK PER KEY ACROSS that key's fetch, so
  exactly one thread per period reads and every other rides that identical
  value (staleness capped at the cadence the poller already kept); the budget
  cue rides it keyed (run, home) and the tree-watch leg rides
  `_proc_snapshot_shared()` — but only AFTER a spawn's FIRST observation:
  `_tree_watch_tick` always walks FRESH on tick one, because a shared
  snapshot can be stamped before the descendant exists and the ancestry is
  unrecoverable once the intermediary reparents (#61b B1, review #777 P1 —
  a folded stall is backpressure on its own key's readers, never on process
  monitoring). Read-model truth is byte-identical — same fold, same subtree
  walk (now the ONE `_subtree_from_snap` home) — and judgment/kill paths keep the
  fresh-read `_proc_children_of`/`_proc_snapshot` forms: the bound is cadence,
  never proof. Post-fix width 20 (author's h2 lap): 1.0 opens/s, 3,097 syscr/s,
  10.2 % CPU; fresh-first adds exactly one walk per spawn, at its first tick.
  Witnessed by tests/test_poll_storm_bound_40zxg17.py: primitive semantics
  (one fetch per ttl sequential and concurrent, refetch after expiry, per-key
  isolation), the real cue seam (two spawns share ONE read yet each still
  earns its own cue), an end-to-end width-8 leg pinning state.db opens
  <= 2/s, read syscalls <= 15k/s, /proc table probes <= 24/s in an aligned
  cooking window — all three red at the old width-proportional rates — and
  the two review #777 regressions: a REAL exclusive-lock stall on the metrics
  db must not delay the tree-watch /proc read (leg C), and a shared snapshot
  seeded before a descendant attaches must not suppress its while-attached
  attribution (leg D, at the primitive and at the real `_adopt_child` seam).
