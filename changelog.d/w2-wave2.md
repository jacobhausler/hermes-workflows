- chore(wf): domain-mill wave 2 applied — 87-row dead-code/merge/doc-slop sweep across
  the engine surface (`__init__.py`, `wf.py`, `wfcommon.py`, `runner_watchdog.py`,
  `scripts/suite.py`, `scripts/pack.py`, `tools/docs_lint.py` and friends); two rows
  dropped on reds (w2-010 fused-preflight signature, w2-101 pack-list pair). Net -78
  lines by `git diff --shortstat main..w2/apply` at the branch tip; all rows verified by
  their lane's targeted suites plus the merged CI gate.
