# Release-line pointers (folded out of AGENTS.md §4d)

The catalog entry pins a full 40-char commit SHA
([docs/catalog/entry.yaml](../docs/catalog/entry.yaml)); bump it in a PR to
`NousResearch/hermes-agent` → `plugin-catalog/hermes-workflows.yaml`.

Cross-estate joint eng protocol v1 is the SSOT mirrored publicly at [issue #174](https://github.com/jacobhausler/hermes-workflows/issues/174), sha256 `a7f424c5be3f5d6d1cbeb590f6cd02b6699a60090a3a45646853c67b2360345b` (of the issue body including its trailing newline); private working copy: `jacobhausler/joint-eng-protocol@0bf569a`, file `docs/specs/hermes-workflows-joint-eng-protocol-v1.md`.

## Cut-lap checklist

- **Verified tree == landing tree.** For every leg the cut absorbs, diff the
  author's verified tip against the pushed/merged tip
  (`git diff <verified> <pushed> --stat`; non-empty = unverified code) before it
  reaches the fold, and re-run the docs gates at every merged tip — table-row
  joinery and death-table drift only appear at the merge, never on the lane.
  Rule and measured precedent:
  [development.md](development.md#merge-only-the-tree-that-was-verified).
- **Freeze leg (owed, tracked upstream of this file):** the cut refuses to tag
  while an adjudication ledger is open; `changelog_assemble` checks it wrote the
  versioned heading (v2.0.2 shipped folded content under `## Unreleased`).
