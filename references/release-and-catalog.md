# Release-line pointers (folded out of AGENTS.md §4d)

This checklist is for maintainers in a source checkout. You do not need it
to install the release ZIP.

The catalog entry pins a full 40-character commit SHA. Read the source-only
`docs/catalog/entry.yaml` in the checkout, then update
`plugin-catalog/hermes-workflows.yaml` in a PR to `NousResearch/hermes-agent`.

Cross-estate joint eng protocol v1 is the SSOT mirrored publicly at [issue #174](https://github.com/jacobhausler/hermes-workflows/issues/174), sha256 `a7f424c5be3f5d6d1cbeb590f6cd02b6699a60090a3a45646853c67b2360345b` (of the issue body including its trailing newline). A private working copy of the protocol lives in the joint-eng repository, file `docs/specs/hermes-workflows-joint-eng-protocol-v1.md`.

## Cut-lap checklist

- **Verified tree == landing tree.** For every leg the cut absorbs, diff the
  author's verified tip against the pushed/merged tip
  (`git diff <verified> <pushed> --stat`; non-empty = unverified code) before it
  reaches the fold, and re-run the docs gates at every merged tip — table-row
  joinery and death-table drift only appear at the merge, never on the lane.
  Rule and measured precedent:
  [development.md](development.md#merge-only-the-tree-that-was-verified).
- **Freeze and heading checks.** When the cut has an adjudication ledger, run
  `plan --adjudication-ledger <file>` and refuse to tag on an open row. Run
  `fold --release-version <version>` for the cut: it writes the chosen release
  heading and reads it back before deleting fragments. Plain `fold` only stages
  Unreleased content; it is not a release fold.
- **Fold merges ride the shipped gate.** Every merge the cut issues — the
  release PR and every train PR folded into the cut — goes through
  `python3 scripts/release_merge_gate.py --repo <owner>/<repo> --pr <n>
  --head <exact-reviewed-sha>`, never a hand-written merge PUT and never
  `gh pr merge`: the gate reads the issue thread and refuses (exit 1, zero
  writes) unless the NEWEST `repo-admin reviewed=` marker carries
  `verdict=merge` from a non-author reviewer at the exact head being merged.
  Its PUT sends `merge_method: squash` with no `delete_branch`, so source
  branches survive the cut — the no-delete convention becomes the API
  default once the gate is the only door. Bought 2026-12-08 on the v2.5.0
  train: the fold merged `#855` and `#856` ten seconds apart with zero
  comments on both and `--delete-branch` on both — the est-clrlx gate
  covered the release-PR leg, and the fold legs went free-hand.
