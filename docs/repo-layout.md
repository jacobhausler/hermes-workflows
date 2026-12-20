# Repository layout

`hermes-workflows` is a Hermes plugin, so the repository root is also the plugin
load boundary. Some flat root files are deliberate, not leftovers.

## Root — keep flat

| Path | Why root |
|---|---|
| `plugin.yaml`, `__init__.py`, `SKILL.md` | Hermes loads the plugin manifest, entrypoint, and bundled skill from the plugin directory root. |
| `wf.py`, `wfcommon.py`, `runner_watchdog.py`, `cron_bridge.py`, `wf_notice.py`, `wfstart.py`, `wake_native.py`, `node_telemetry.py`, `notice_spool.py`, `outcome.py`, `park_watch.py`, `orphan_watch.py` | Runtime modules imported by the entrypoint and each other as top-level modules by the plugin loader and the test suite. Moving them is a package refactor, not a file move. |
| `README.md`, `LICENSE`, `CHANGELOG.md`, `CONTRIBUTING.md`, `AGENTS.md`, `SECURITY.md`, `INSTALL.md` | Standard repository entry documents; GitHub and package consumers expect them at the root. |

## Grouped trees

| Directory | Surface |
|---|---|
| `references/` | The portable authoring and operator reference set loaded with the skill. Every file is linked from `SKILL.md` / `AGENTS.md` / the docs map. |
| `examples/` | Minimal primitive teachers, worked examples, and their derived diagrams/QA; source-only examples used by docs and the test suite. |
| `library/general/` | The packaged starter shelf (`from: general/<name>`); these are runnable defaults with seed contracts, not duplicates of the minimal examples. Where a starter and an example share a topic (approve-publish, branch-on-verdict, blind-council, bulk-transform, rubric-repair), the example teaches the primitive and the starter is the packaged composition. |
| `library/` (rest) | Feature/shelf graphs plus shelf metadata. |
| `docs/` | Contributor and operator guides, runtime maps, and source-only design records. |
| `tests/`, `scripts/`, `dashboard/`, `desktop/`, `patches/`, `assets/`, `ci/`, `tools/`, `.forgejo/`, `.github/` | Test suite, release/CI tooling, dashboard routes, desktop half, optional core patches, static assets, CI helpers, developer tools, and CI configuration. |

## Removed in the 2026-12-17 cleanup

`receipts/` (one-off author-run evidence JSON) and `proof/` (old capture harness
and frame proofs) were source-only historical artifacts, denied from the release
ZIP and not used by the shipped runtime. The one still-referenced ledger fixture
now lives at `tests/fixtures/workflow-mechanic-admission-104.json` (source-only) and stays
release-ZIP-denied with its two source-only consuming tests. Two capture assets
still read by shipped tests (`shell.css`, `boot.txt`) moved to
`tests/fixtures/proof-capture/`.

`changelog.d/` keeps only `README.md` plus one fragment per unreleased PR, named
by PR number (`61.md`, `62.md`, `64.md`, `66.md`); lane-token filenames were
renamed, not repurposed.

Ruling records are one-topic docs, not receipts: the desktop overhaul
keep/delete ruling is recorded beside this file (docs/desktop-overhaul-r0-9-ruling.md)
and, like the other decision records, is source-only — not in the release ZIP.
