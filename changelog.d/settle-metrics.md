- perf(metrics): a node or fan-out-item settle reads the ONE child it just
  committed through a title-range index seek, not a scan of the whole shared
  session database. `_stamp_served` passed `child_metrics` the run-wide
  `title LIKE 'wf:<run>:%'` fold at EVERY settle — a full-table SCAN linear in
  EVERY run's rows on the estate db that all runs on a home share (recon D4:
  up to 128.5 ms at 100k rows; a width-8 fan-out paid it 8x per fan-out node).
  The settle now passes the exiting child's skey, narrowing the query to a
  case-SENSITIVE title range `[skey, skey#b)` that SEEKS the core's existing
  `idx_sessions_title_unique` — flat ~0.17 ms regardless of table size
  (measured on a synthetic 100k-row db: 16.6 ms -> 0.17 ms per settle, 98x;
  8-item fan-out 133 ms -> 1.4 ms). Provably identical for the settle read: the
  fold keys a row by `title.split("#a")[0]`, and `#a < #b` puts EVERY attempt
  suffix of the skey inside the range and every other key outside, so a
  case-variant or wildcard title — which folds under a DIFFERENT key the
  settle's `.get(skey)` never reads — cannot change the committed metrics,
  served_model, or route verdict. The run-prefix LIKE is kept as a guard (an
  skey from another run still reads {} as the run-wide fold would), and the
  run-wide path (skey=None) keeps the case-insensitive LIKE untouched for its
  iterating consumers (`_budget_refusal`, `run_child_metrics`). The deliberate
  uncached budget-gate read (wf.py:234-237) and the bd_2026-12-25-cj2
  lock-retry loop are unchanged. Witnessed by tests/test_settle_skey_seek.py
  and a base-vs-branch fold differential (1k/10k/100k rows, case variants,
  `%`/`_` titles, prefix run ids).
