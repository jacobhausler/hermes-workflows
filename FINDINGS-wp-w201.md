# wp-w201 findings

- MED — The W2 recon mixes prose, policy/payload merges, and dead bindings under one wave budget; prose-only savings cannot be compared directly with the full-wave LOC target.
- LOW — `cron_bridge.py` called itself dormant although launch and boot already arm it; corrected as part of the lifecycle comment fold.
- MED — `AGENTS.md` still promises the desktop plugin hot-loads from disk. Desktop rollout is outside this lane; do not use that sentence as deployment verification.
- LOW — The lane skill called `make_public.py` commit-only; it enumerates the index and audits working-tree bytes. Stage new paths before the pre-commit audit.
- LOW — Reversing zero-context hunks applied at repeated blocks and moved code instead of restoring it; the syntax/AST gate caught it. Reconstructed the affected suffix from the base with only the selected prose change retained.
- INFO — The execution kernel restarted between calls, dropping in-memory verification helpers; durable receipts and the worktree survived.
- LOW — `test_daemonize_8.py` initially got `RID` without `READY` in the T1 fixture; the unchanged test passed an immediate isolated serial rerun, including runner survival and commit.
- MED — `test_budget_cue_bbfy.py` passed the first serial run; later runs, including untouched v2.0.2, showed the same five failures after the fake took a wall timeout instead of reaching its turn cap. The base counter reached only 26 turns before the wall timeout. No test or deadline changed.
