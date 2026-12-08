bump: patch
- perf(wf): the runner no longer re-walks the graph for every fingerprint read.
  The runner's graph table now carries one efp memo for its whole life (an
  amend or reload builds a new table and a new memo, so a memo can never be
  consulted against a different graph), the scheduler pass shares one
  stack-local memo per pass, and the per-spawn sites — spawn-record stamps,
  the staleness comparison's queued side, spawn-key minting, node and item
  commits, adoption checks, the effects-journal stamp — share the table's
  memo. Every memo site checks the def identity first (wfcommon.own_table_memo):
  a queued drive holding a pre-reload def walks unmemoized, so the memo can
  never be filled by a def that is not the table's own either. The staleness
  comparison's freshly re-read graph keeps its own memo scope, so a mid-wait
  amend is still caught (est-byft8). Fingerprints are byte-identical memoized
  or not: a 400-node chain's pass-head sweep drops ~34x (hundreds of ms to
  ~10 ms) and an 8-layer diamond's warm fingerprint reads go from ~10 ms to
  0.000 ms. Witnesses: tests/test_efp_memo_tables.py and
  tests/test_efp_memo_stale_gen.py (the amend-mid-queue livelock), plus a
  17-case baseline-vs-branch differential with identical records, refusals and
  verdicts.