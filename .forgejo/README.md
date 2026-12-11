# Forge CI lane

Scope: the `ci` workflow,
[`.forgejo/workflows/ci.yml`](workflows/ci.yml), and nothing else.
The separate
[`.forgejo/workflows/pr-compliance.yml`](workflows/pr-compliance.yml)
(the PR-event diagram/exemption check, `diagram-check`) and
[`.forgejo/workflows/ci-image.yml`](workflows/ci-image.yml)
(container `build-push` of the `hw-ci` image) have their own jobs;
nothing below describes them. Jobs here execute host-mode inside
the dispatched `hw-ci` image — each running job is one Nomad
allocation, placement and cap economics in the
[`ci.yml`](workflows/ci.yml) header; ledgers travel through the
forge generic package registry (`hw-ci-ledgers`), never host
binds. How the suite is sliced across lanes:
[`scripts/suite.py`](../scripts/suite.py) (`--shard`,
cost-weighted when the timing manifest qualifies, else the
position split).

## Pass shape (est-mwm7b.8)

`preflight` runs first: pack provenance, publish scrub, PR-tag
audit, image-pin equality, then
[`.forgejo/scripts/ci_plan.py`](scripts/ci_plan.py) decides
whether this SHA is still worth a fan-out. The skip classes
(superseded, already-green, docs-only) and their probe routes are
the script's own docstring — not restated here because they move.
The 16 `gates-shard` lanes and `plugin-contract` are `needs`-gated
on preflight with `if: skip_lanes != 'true'`. `gates` is
unconditional (`if: always()`) and is the required check
`ci / gates (pull_request)`; it demands the preflight leg by name
and demands the fan-in only on passes that ran the fan-out. Both
`preflight` and `gates` are therefore on the PR's required-check
path: preflight controls the matrix and plugin-contract, and gates
participates even when they skip.

Counted from the current `jobs:` in [`ci.yml`](workflows/ci.yml):
a successful skip runs 2 jobs (preflight + gates); a full pass runs 19
(preflight, 16 shards, plugin-contract, gates). A docs-only push
to `main` creates no `ci` run at all (`paths-ignore` on the push
trigger); a docs-only PR pays the 2-job skip.

Eager rows are not allocations: a run's whole job-row set exists
in the DB before any of it has a runner (PR run index 22,
forgejo.db census, est-mwm7b.8 PROGRESS note) — while dispatch is
lazy: a lane gets an allocation only when its guards open. On a
successful skip the 17 gated rows (16 shards + plugin-contract)
never dispatch; [`gates`](workflows/ci.yml) is not one of the 17 —
`if: always()` runs it even on a preflight failure, where it fails
explicitly. Rows cost DB bytes, allocs cost compute.

## Fail-open law

A skip needs affirmative evidence; absence of proof cannot suppress
the matrix. But an unavailable probe does not erase affirmative
evidence from another path: a verified docs-only change skips even
when the REST file list and the tip probe are both unreachable,
because the event-payload base diffed against the checkout already
proved it (`ci_plan.py`'s `event_files`). When no path proves
anything — no payload diff, and malformed or dead REST — the
verdict is `skip_lanes=false` and the fan-out runs. Both shapes
replay against the Git-backed fixture repo, its mixed-source
control, and the no-proof control in the est-mwm7b.8 refix
receipt.

## Status ints on this build

Both `action_run.status` and `action_run_job.status` decode on this
build (`/version` → `17.0.0+gitea-1.22.0`) as
`0=unknown 1=success 2=failure 3=cancelled 4=skipped 5=waiting
6=running 7=blocked` — measured on forgejo.db (2026-12-09) and
pinned to the versioned source:
<https://codeberg.org/forgejo/forgejo/src/tag/v17.0.0/models/actions/status.go#L14-L26>
(`ActionRun` and `ActionRunJob` both store this enum). The REST API
returns the strings; the DB the dispatcher and this lane poll
returns the ints. `skipped` (4) is a terminal DoneStatus; `waiting`
(5) is a PendingStatus — read a waiting job as skipped and pending
work is mistaken for a finished verdict.

## Supersession

The veto runs before dispatch, not by cancellation, because of
what was measured. The user-facing run-cancel route answers 404 on
this build (POST `.../cancel`); that proves no working endpoint at
that route, not that in-flight auto-cancellation never fires —
server-side `CancelInProgress` exists in the versioned source, and
its firings are not yet banked here. In the est-mwm7b.8 census the
snapshot's manual repeats of one tree (runs 694/695/698) were
non-overlapping — each arrived only after the prior pass had
finished — so there was nothing left in flight to cancel and those
repeats paid the full pass. The preflight checks therefore run
pre-dispatch, where they can act.
