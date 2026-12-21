# `changelog.d/` — one changelog fragment per pull request

**The law:** a contribution never edits `CHANGELOG.md`. It adds one file here.
The release commit is the only one that touches `CHANGELOG.md`, and it does so by
running the assembler, not by hand.

```sh
python3 scripts/changelog_assemble.py check          # what a lane runs before it pushes
python3 scripts/changelog_assemble.py list           # preview the assembled block (+ bump floor on stderr)
python3 scripts/changelog_assemble.py plan           # release commit: the version-law decider
python3 scripts/changelog_assemble.py fold --release-version <version> # cut: write + verify + consume
```

## Why this shape, and not a bigger changelog

`CHANGELOG.md` is a single file whose newest entry always goes in the same place.
Concurrent lanes therefore collide on one hunk no matter what they change, and each
merge invalidates every other open branch. Measured on the merge-assist queue of
2026-10-22 (`git merge-tree --write-tree --name-only origin/main <head>` per PR):
**12 of 15 open PRs read CONFLICTING; `CHANGELOG.md` was among the conflicted files in
11 of those 12; in 8 of them it was the only conflicted file.** The twelfth
(`#490`, one test file) is the counterexample that keeps the claim honest — fragments
fix the changelog collision, not every collision. A PR that merged at 11:55Z flipped a
clean sibling to CONFLICTING by 11:59Z. Every one of those conflicts was rebased away
by an agent re-copying prose that another agent had already written.

Per-PR fragments make the write surface **disjoint**: two lanes cannot choose the same
path, so the collision is not mediated better — it is unconstructible. The cost is one
file per PR and one mechanical fold at release. The `## Unreleased` block a reader sees
is byte-compatible with the hand-written style it replaces.

## Naming

| File | Use it when |
|---|---|
| `changelog.d/531.md` | the PR number exists — number the fragment after your own PR |
| `changelog.d/clgwd.md` | the branch is cut before a number exists — use the lane token |

The number is only known after the PR is opened, so the expected sequence is: push the
lane, open the PR, then add or `git mv` the fragment to the number in a second commit.
Renaming a fragment is free — it is the file's key, not its content.

`README.md` in this directory is documentation, not a fragment: the assembler skips it.

## Ordering

Numeric keys sort first, ascending; lane-token keys follow, by key. The assembled order
is a function of the directory alone, so two runs over the same tree agree byte-for-byte.

## Entry shape

One entry per fragment. Prose only:

* no `##` heading (a fragment is an entry, not a section);
* no nested list — a list marker indented under another line is refused; top-level
  bullet lines are legal because the assembler owns the assembled bullet: it
  re-indents them to the two-space continuation (use `;` clauses if you prefer prose),
  normalizing either indentation style you happen to write;
* no conflict markers (if you are resolving a rebase, resolve the rebase).

`check` refuses the above, refuses an empty fragment, refuses a wrong-extension
file (anything but `.md`, dotfiles excepted — the assembler consumes only `*.md`,
so it would otherwise be silently skipped), and refuses two fragments that render
to the same entry.

## Bump class (the machine-checkable version law)

A fragment's **first line** may declare how its change floors the next release:

```
bump: patch
bump: minor
bump: major
```

The body supplies a minimum class even without a label. `feat:` / `feat(scope):`,
an explicit claim of a new graph key, or a toggle claim such as `are independent
toggles: clicking …` sets a minor floor. `BREAKING CHANGE:` / `type(scope)!:` sets
a major floor. Otherwise the inferred floor is patch. These are recognizable
claims, not a general prose classifier: label changes the assembler cannot infer.
A label may raise, but cannot lower, the body floor. `plan --json` reports the
effective class in `bumps`, even when an under-label makes it exit 1.

* `minor` — any new feature. A new top-level graph key **must** be `minor`: the
  `GRAPH_KEY_MIN_VERSION` precedent floors every new key at the next FEATURE
  release ("never earlier than proven" — a patch door genuinely refuses it).
* `major` — removal or rename of a published contract (see
  `references/operations.md`: consumers read the old names; renaming them is a
  breaking change). Whether the removal ever shipped as a contract is the
  owner's call; the arithmetic is the machine's.
* `check` refuses an unknown class; the header never renders into the entry.
* `check` also refuses the header shape on any line **below** the first (est-sy342.97).
  The class is read from line 1 only, so a title-first fragment with `bump: patch` on
  line 3 folds that literal line into the bullet — the leak that put nine `bump: patch`
  lines into the v2.5.1 entry. Prose that merely mentions a bump (`the bump: patch
  default is fine here`) stays legal: only a line that is exactly the header is refused.

`python3 scripts/changelog_assemble.py plan` is the release DECIDER: it prints
parity (plugin.yaml vs `CODE_VERSION`), tag uniqueness for BOTH the declared
version and the computed floor against `refs/tags` AND `origin` (annotated tags
peeled to their target commit), and the minimum next version
(highest pending class wins). Exit 1 = the cut may not happen as declared —
typically a re-issue (the declared version's tag points at a different commit
than HEAD) or a floor whose tag already exists. The number is fold output, not
opinion; the owner gate ("never self-grant a major") stays on the release ACT.

When a design adjudication names backlog rows, the release commit also passes
`--adjudication-ledger <file>`: the cut refuses while any row (`L-<n>` headers;
closed by a `[x]` checkbox or a "disposition" in the row text) is undisposed —
freeze refuses to tag while the ledger is nonzero. A missing or row-less ledger
refuses too: the strict gate never reads an absent file as a closed one.

## At release

The release commit runs `fold --release-version <version>` with the version
selected using `plan`. This writes the chosen heading in place of `## Unreleased`,
or inserts it above the latest release when no Unreleased section exists. The
assembler validates the fragments, writes the release, then verifies the on-disk
heading and assembled bytes before deleting any fragments. Plain `fold` without
`--release-version` only stages under an existing Unreleased heading.

If killed during deletion, rerun the same command with the same release version.
When all remaining fragments are exact, whole entries under that version's newest
heading, the retry only removes those files and prints `already folded: consumed N`.
A mixed match, a match only in older history, or a retry with `--keep` still refuses.

Before writing, a non-empty release fold checks the selected version's tag.
An unpublished local tag at HEAD only permits resuming publication when there are
no fragments left and the committed release identity matches. In that case it
prints `git push origin refs/tags/v<version>`. A tag on origin or a local tag
pointing away from HEAD refuses the fold. If the origin lookup is unavailable,
`fold` warns and `plan` remains the fail-closed uniqueness gate.

### Rotating released history

At an authorized release, start rotation with `fold --archive`. The command
keeps the latest five released blocks alongside `Unreleased`. Older blocks move
byte-for-byte to the sibling `CHANGELOG-archive.md`, linked once from the main
file. Once the archive exists, later non-empty folds rotate automatically.
The assembler writes the archive before shortening the main file; a retry
recognizes an already archived suffix without copying it twice. Without an
archive or `--archive`, released blocks are left in the main file untouched.
