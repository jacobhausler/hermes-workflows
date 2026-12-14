# Contributor checks (not ordinary user setup)

The plugin code is stdlib-only and imports host modules lazily. Test from an isolated
checkout, with fixture homes under the checkout or unique temporary directories
there; never point tests at an active user's home, and use that checkout's own Python.
The canonical suite command, the full gate block, the strict-admission rules, and the
review checklist live **once** in
[CONTRIBUTING.md](https://github.com/jacobhausler/hermes-workflows/blob/main/CONTRIBUTING.md)
— read them there; this file keeps only the one recovery command that has no other
home. An apparent bug gets a reproduction and a focused failing (RED) check before
any fix.

## Build-lane hygiene and lane recovery

When a workflow build lane runs under this plugin's own runner: never check a base
ref out over a dirty tree to produce a failing run (that overwrites uncommitted work
in place). Commit tests first, use a throwaway detached worktree or a named stash
for the failing state, and bank a work-in-progress commit before the child hits its
turn cap. If a lane still dies with work uncommitted, recovery exists:

```sh
python3 scripts/lane_recover.py --run <id> --node <node> [--out <dir>]   # source-only: repo checkout
```

It replays the lane's journaled file writes from the profile's session database
(opened read-only) into a restore directory — a triage list by default, files plus
an unmatched-patch report with `--out`. The replay and the prompt-side hygiene
preamble are pinned by their tests under `tests/`. The re-add exits for a lane
branch a dead attempt left behind are on the same one page as the rest of the
wreckage drill: `scripts/lane-recovery.md` in the source checkout (source-only).

## AGENTS.md hint cap (the 32,000-char trap)

`AGENTS.md` is re-loaded through core's subdirectory-hint path on every touch of
this repo, and that path caps ONE file at `_MAX_HINT_CHARS = 32_000` **decoded
characters** (`tests/test_docs_hint_cap_73c.py` mirrors the constant and the
0.7/0.2 head/tail ratios). Over the cap the MIDDLE of the file is dropped and the
only trace is a `Context file AGENTS.md TRUNCATED` log line — the reader silently
loses whole sections. Two consequences for any lane editing this file:

- `test_docs_hint_cap_73c.py` belongs in the lane's case list whenever the diff
  touches `AGENTS.md`; run it rather than measuring by eye.
- `wc -c` is not the measure: the file is UTF-8, so bytes exceed chars (measured at the
  tip that taught this rule: 32,133 bytes = 31,976 chars — 24 chars of headroom,
  invisible to `wc -c`, which reads 133 over). Use the test, or
  `python3 -c "import pathlib;print(len(pathlib.Path('AGENTS.md').read_text()))"`.

Because the headroom is tens of chars, **new law text defaults to `references/`
with a one-line pointer in `AGENTS.md`** (the file's own rule 5), and folds move
content rather than deleting it — the cap guard also pins that the folded tour
still exists in `references/` and stays linked from the front door.

## Merge only the tree that was verified

A lane's gates prove the tree THEY ran on. Before a merge or a cut, diff the
verified local tip against the tip that is landing:

```sh
git diff <verified-local-tip> <pushed-tip> --stat     # non-empty = unverified code
```

A squash that dropped the author's post-verify fixes lands red exactly along the
delta nobody ran: a campaign squash omitted six final-gate fixes present on the
local tip and the merged result was red eleven ways, each one inside the missing
hunks. The cut-lap item in
[release-and-catalog.md](release-and-catalog.md) is the same law seen from the
release side; a lane whose verify lap amends after the push pushes again.
