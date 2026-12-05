- chore(wf): domain-mill wave 2 applied — an 86-row dead-code/merge/doc-slop sweep across
  the engine surface (`__init__.py`, `wf.py`, `wfcommon.py`, `runner_watchdog.py`,
  `scripts/suite.py`, `scripts/pack.py`, `tools/docs_lint.py` and friends); two rows
  dropped on suite reds (w2-010 fused-preflight signature, w2-101 pack-list pair), one
  superseded by main's #783 (w2-079, the `launcher_profile(home=)` param is live again).
  Net -35 lines across 23 files by `git diff --shortstat 351442f4 ed52d73c` — the
  landed squash's main parent and the landed commit, a pair a cold reader can re-derive
  from the merge record (re-measured after the #789 review: two rows reverted — the
  door's shelf unwrap and the `runner_exit` fp-rule stamp guard — and main's #787
  deletes the unreleased `create_retry` knob, so the wave's deletion is smaller than
  the -77 it first measured); every row is verified by its lane's targeted suites plus
  the merged 8-shard CI gate.
