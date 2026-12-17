# Shipped docs map (generated — do not hand-edit)

Two directories ship prose, never code, and the split is one line:

- `docs/` — the runtime maps and one-topic guides: how a running workflow
  behaves, what an incident looks like, what a measurement found.
- `references/` — the law pages the authoring skill (`SKILL.md`) and the repo
  front door (`AGENTS.md`) route a reader to: one file per subject, each one the
  authority for its own rules.

This list is DERIVED from the shipped directory by `tests/test_docs_link_census.py`
(`--write` regenerates it). A shipped file added without a row, a row without a
file, or a file with no inbound link each fail the build — an orphan doc cannot
exist here, it can only fail. Source-only docs (the pack denylist) are not
members and get no row: the map ships, so every link in it must resolve inside
the package.


## docs/

| File | Title |
|---|---|
| [docs/card-toolresult-hook.md](../docs/card-toolresult-hook.md) | Proposed core hook: tool-result card rendering (optional, upstream-shaped) |
| [docs/getting-started.md](../docs/getting-started.md) | Getting started with Hermes Workflows |
| [docs/orphan-held.md](../docs/orphan-held.md) | Orphan-held runs |
| [docs/press-kit.md](../docs/press-kit.md) | Hermes Workflows — press and media kit |
| [docs/registered-jobs.md](../docs/registered-jobs.md) | Registered external jobs |
| [docs/repo-layout.md](../docs/repo-layout.md) | Repository layout |
| [docs/stock-seams.md](../docs/stock-seams.md) | What needs configuration? |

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
