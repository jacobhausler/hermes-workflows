# FINDINGS — wp-broker (W0 admission broker, est-ilnvx)

Severity one-liners hit while building this WP. Logged, not fixed, when outside remit.

- (med) Lane-retry paper-cut: a second attempt's `git worktree add -b lane/<wp>` fails with
  "branch already exists" and no guidance; the salvage path (worktree registered, tree dirty
  at base) must be discovered by hand. The lane preamble's "first action" recipe should say:
  check `git worktree list` + `git status` first and SALVAGE vs `git branch -D` to restart cold.
- (med) "door" is a heavily overloaded word in this repo (tool door = `__init__.py`,
  door scan, door lane, `test_door_*` x15) and the admission broker now borrows it as the
  PRIMARY noun (ledger `door.jsonl`, event `door.park`, knob `WORKFLOW_DOOR`). Grep
  discoverability of admission-door code is poor until the test-file names propagate.
- (low) `tests/` has no naming rule that reserves a prefix for the admission door; new door
  tests are forced into `test_admission_door_*` to avoid colliding with the 15 pre-existing
  `test_door_*` files (which are about the TOOL door).
- (low) Lane-preamble env has no `file(1)` (command not found in the gateway-served shell);
  harmless but the recipe docs should not assume coreutils beyond what's there.
- (high) Headless lanes cannot answer the protected-file approval prompt: `patch` on AGENTS.md blocks with "approval prompt timed out; silence is not consent" in a workflow-child session where no user can answer, while the repo's own doc-sync tests MANDATE AGENTS.md edits. Lane children should get a pre-authorized guard mode (or the guard should trust a build-lane preamble that names the file in its remit).
- (low) The sibling-write watchdog fires on files the lane itself edited via terminal python ("modified by sibling subagent ... never read it") — path-level provenance is per-tool, so an in-lane terminal edit reads like a foreign actor mid-session.
- (high) Convoy-stamp blast radius (found by a NEIGHBOR suite, not the door suite): stamping any fast rc!=0 as `convoy` re-armed the door against cap_exhausted/untyped-report deaths — three typed child-side deaths in one suite armed red and the next spawn died `door_wait`. Convoy must key on deaths NO child turn owns (`crashed` shape); pinned by D6. Lesson for any shared-signal writer: one suite's normal deaths are another's storm signal.
