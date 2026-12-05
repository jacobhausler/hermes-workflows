- chore(wf): domain-mill wave 2 applied — an 86-row dead-code/merge/doc-slop sweep across
  the engine surface (`__init__.py`, `wf.py`, `wfcommon.py`, `runner_watchdog.py`,
  `scripts/suite.py`, `scripts/pack.py`, `tools/docs_lint.py` and friends); two rows
  dropped on suite reds (w2-010 fused-preflight signature, w2-101 pack-list pair), one
  superseded by main's #783 (w2-079, the `launcher_profile(home=)` param is live again).
  Net -77 lines by `git diff --shortstat main..w2/apply` at the tip; every row is verified
  by its lane's targeted suites plus the merged 6-shard CI gate.
