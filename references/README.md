# Shipped docs map (generated — do not hand-edit)

Two directories ship prose, never code, and the split is one line:

- `docs/` — the runtime maps and one-topic guides: how a running workflow
  behaves, what an incident looks like, what a measurement found.
- `references/` — the law pages the authoring skill (`SKILL.md`) and the repo
  front door (`AGENTS.md`) route a reader to: one file per subject, each one the
  authority for its own rules.

This list is DERIVED from the directory by `tests/test_docs_link_census.py`
(`--write` regenerates it). A file added without a row, a row without a file, or
a file with no inbound link each fail the build — an orphan doc cannot exist
here, it can only fail.


## docs/

| File | Title |
|---|---|
| [docs/PUBLISH-SCRUB.md](PUBLISH-SCRUB.md) | Publish scrub audit — 2026-09-24 |
| [docs/card-toolresult-hook.md](card-toolresult-hook.md) | Proposed core hook: tool-result card rendering (optional, upstream-shaped) |
| [docs/catalog/disclosure-check.md](catalog/disclosure-check.md) | Disclosure verification — clause-by-clause evidence |
| [docs/catalog/pr-body.md](catalog/pr-body.md) | plugin-catalog: add `hermes-workflows` (community, automation) |
| [docs/event-admission.md](event-admission.md) | Event admission — the wake-route law |
| [docs/manifest-decisions.md](manifest-decisions.md) | Manifest decisions (publish pass, 2026-09-24) |
| [docs/measurements/amend-journal-scan-latency.md](measurements/amend-journal-scan-latency.md) | Amend reload watch: scan-from-zero cost on long journals |
| [docs/notice-ledger.md](notice-ledger.md) | Notice ledger — the funnel's durable facts (est-mnd, E10/E11/E13) |
| [docs/orphan-held.md](orphan-held.md) | Orphan-held runs |
| [docs/patched-core.md](patched-core.md) | Patched core: typed turn-cap deaths (optional) |
| [docs/posture.md](posture.md) | North stars for agent workflow estates |
| [docs/registered-jobs.md](registered-jobs.md) | Registered external jobs |
| [docs/runtime/00-map.md](runtime/00-map.md) | Runtime doc map |
| [docs/runtime/01-quickstart.md](runtime/01-quickstart.md) | Quickstart: your first workflow, end to end |
| [docs/runtime/02-disposition.md](runtime/02-disposition.md) | The disposition table (E15, merged #684) |
| [docs/runtime/03-incidents.md](runtime/03-incidents.md) | Incidents: dead lanes, walls, quarantine, recovery |
| [docs/runtime/04-amendments.md](runtime/04-amendments.md) | Amendment evidence: admission ledger and application proof |
| [docs/runtime/05-steering.md](runtime/05-steering.md) | The live steer mechanism (E14, merged #687) |
| [docs/runtime/06-seats.md](runtime/06-seats.md) | Reading seats (hw-6og lineage; the query view was cut at SLIM-30 WP-21) |
| [docs/showcase.md](showcase.md) | Showcase — four diagrams, four claims |

## references/

| File | Title |
|---|---|
| [budgets.md](budgets.md) | Node budgets |
| [collapse-to-one-law.md](collapse-to-one-law.md) | Collapse-to-one law (est-1n7gx, WF-GRAFT-7) |
| [dashboard-view-laws.md](dashboard-view-laws.md) | Dashboard view laws (SLIM-30 WP-45) |
| [death-table.md](death-table.md) | The death table — every typed `error_class`, indexed |
| [development.md](development.md) | Contributor checks (not ordinary user setup) |
| [example-tour.md](example-tour.md) | Fan-out, gates, branches — the tested tour |
| [grammar.md](grammar.md) | Graph grammar and authoring boundaries |
| [graphify-navigation.md](graphify-navigation.md) | Navigating the repo with the knowledge graph (optional) |
| [mechanic-battle-cards.md](mechanic-battle-cards.md) | Mechanic battle cards (issue #104 admission gate) |
| [operations.md](operations.md) | Run operations and read model |
| [operator-playbook.md](operator-playbook.md) | Operator playbook (measured lessons) |
| [portable.md](portable.md) | Portable workflow files (publish = put the file on git) |
| [posture.md](posture.md) | Posture — why the mechanics are shaped this way |
| [release-and-catalog.md](release-and-catalog.md) | Release-line pointers (folded out of AGENTS.md §4d) |
| [seat-admission.md](seat-admission.md) | Seat admission — incident history |
| [transient-retry-window.md](transient-retry-window.md) | Persisted transient-retry window (est-9ceqc, bounded by est-9qhpf) |
| [wofification.md](wofification.md) | WOFification — converting a way-of-working repo into a shelf pack |
