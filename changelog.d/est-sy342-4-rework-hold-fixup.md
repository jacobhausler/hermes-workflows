- fix(engine): the post-merge HOLD on #790's bounded rework loop is fixed
  forward — five must-fix items, witnessed by tests/test_rework_bounded_790.py
  (six executable legs, 27 checks). (MF1) The `max_iters` bound is now honest
  for SHARED fixers: settle's invalidation pass never unlinks a node that
  declares its OWN `rework` — a second carrier's cap record (`rework_exhausted`)
  is that carrier's durable fact, so two reviewers bonded to one fixer each
  spend their own budget instead of refilling each other's rounds forever
  (the probe reopened A,B,A,B,A; it now settles both faces at the bound).
  (MF2) Face storage moved to its own namespace: `<run>/rework/<carrier>.json`
  (was `nodes/<carrier>.rework.json`). A node id is a filename stem, so a legal
  id like `review.rework` aliased `review`'s loop state and the two writers
  overwrote each other (65 reopen cycles at max_iters=1); no id can address a
  directory. Existing ids keep working — only the face path moved.
  (MF3) Terminal status honors the open face: a run with an open round is
  `interrupted`, never `done` (the wait-return read `done` over an open face and
  a resumed run replayed a version-1 check against a version-2 fix), and
  settlement INVALIDATES FIRST — superseded cone records are unlinked before
  the carrier's record is stamped and the face dropped, so no crash window
  leaves a stale downstream commit reading done under a settled record; the
  downstream chain re-drives exactly once against the final outputs.
  (MF4) The round re-drives its own prerequisite CHAIN: nodes between target
  and carrier (fan-outs included — the admitted fix->fan->review shape) are
  invalidated when the phase flips and run INSIDE the round before the
  re-review, instead of the reviewer waiting forever on a prerequisite the
  freeze had frozen (#459 G3's per-round fan-out requirement). A chain link
  that dies or skips ends the loop typed. In-loop commits of everything else
  downstream — fresh pendings included — stay frozen while the round is open.
  (MF5) A carrier whose own `when` prunes the re-drive ends the loop TYPED
  (`node.rework_aborted`, face dropped, run closes on the honest board) —
  previously the prune left the face open while the runner wrote `graph stuck`
  and the public status said `done`. Transitions carry staleness in the
  RECORDS (unlink), not in pass memory — a pass-state pending dies with its
  pass, an unlinked node reads pending from disk forever — and an open round
  keeps the superseded carrier commit in the face (`snapshot`) while its
  record is unlinked, so recovery re-derives the same law from bytes. The
  dead `REWORK_FACE_KEYS` declaration (followup) is deleted; `grammar.md`
  rework law rewritten to the shipped behavior. No knob changes:
  `max_iters` [1,8] default 1, validator door unchanged.
