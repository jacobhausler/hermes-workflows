# Contributor checks (not ordinary user setup)

These checks require a source checkout, not an installed plugin. Test with
that checkout's Python and a private fixture home. Never point tests at an
active user's home. The plugin uses the Python standard library and imports
host modules lazily.

See the repository's [contributor checklist](https://github.com/jacobhausler/hermes-workflows/blob/main/CONTRIBUTING.md)
for the suite command, required gates, and review rules. Reproduce a bug with
a focused failing check before fixing it.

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

## Doc-lane prose: match the file's own wrapping

A prose lane's line-count delta is only meaningful against the file's own wrapping.
`references/operations.md` is written as paragraph monoliths — one long line per
paragraph, several past 1,000 chars — and re-wrapping its long prose lines to ~90
columns adds 619 lines for byte-identical prose (353 → 972 lines at this tip;
measured by wrapping every non-table, non-list line over 90 chars at width 90),
which eats a net-deletion pass's win. Reflow a paragraph you edit to the file's
existing style; never "improve" its wrapping in the same diff.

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

## Admission-broker naming (est-ud1cl)

The W0 admission door (est-ilnvx, "the admission broker") owns a reserved
namespace so a grep never has to sort it out of the tool-door mass:

- Python surface: `admission_broker_*` / `ADMISSION_BROKER_*` in `wfcommon.py`
  (ledger, estimator, tail, view, stamp, caps), `_admission_broker_*` /
  `_ADMISSION_BROKER_*` / `ADMISSION_BROKER_ENV` in `wf.py` and
  `runner_watchdog._admission_broker_signal`.
- Test files: the admission-broker suites carry the `test_admission_broker_`
  filename prefix, reserved for this surface (a new admission-broker case goes
  beside the ilnvx, stamp-bytes and red-probe suites). Never add `test_door_*`
  cases for this surface — that prefix is the tool/validation door's.
- Bare `door` stays the tool entry point: `__init__.py`, `DOOR_ERROR_CLASSES`,
  `door_reload_note`, `_door_example`, `_door_module`, `test_door_*`.

The WIRE names are contracts, not naming surface: the on-disk ledger
`door.jsonl`, the `WORKFLOW_DOOR` env knob, the `door_wait` error class, the
`door.park` / `door.probe` / `door.spacing` events and the `status seats:true`
key `door`. Renaming an on-disk file or a published error class is a breaking
change (and splits a mixed-version fleet's ledger); leave them as shipped.
