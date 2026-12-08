bump: patch
- docs(release): the cut-lap checklist gains the **fold-merge gate** — every
  merge a cut issues (the release PR and every train PR folded into the cut)
  rides `scripts/release_merge_gate.py`, never a hand-written merge PUT or
  `gh pr merge`. The gate's marker read refuses zero-comment folds at the
  exact head, and its PUT keeps the source branch, making the repo's
  no-delete convention the API default instead of a remembered flag. Bought
  2026-12-08 on the v2.5.0 train: `#855` and `#856` folded twelve seconds
  apart with no peer marker and `--delete-branch` on both (the pf#67 class,
  recurrence on the fold legs after est-clrlx gated the release-PR leg).
