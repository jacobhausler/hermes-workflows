# Forge CI lane

This tree's CI runs on the estate Forgejo (`.forgejo/workflows/`). Jobs
execute host-mode inside the dispatched `hw-ci` image (no job containers);
shard ledgers travel through the forge generic package registry
(`hw-ci-ledgers`), never host binds.

## Pass shape (est-mwm7b.8)

`preflight` runs first and is the only job that always runs on a PR: it
verifies the pack provenance, the publish scrub, and the open-PR doc-tag
audit, then asks `scripts`-free stdlib `ci_plan.py` whether the 16-lane
fan-out can say anything new. The matrix and `plugin-contract` are gated
on its `skip_lanes` output; `gates` always runs so the required check
exists on every PR head. A skipped pass costs two allocs instead of
eighteen. Docs-only pushes to `main` never create a run at all
(`paths-ignore` on the push trigger).

Fail-open law: if any probe is unreachable or answers with a shape
`ci_plan.py` does not understand, the fan-out runs. A dead API costs a
pass; it never hides a red.

## Status ints on this build

Both `action_run.status` and `action_run_job.status` decode as
`1=success 2=failure 3=cancelled 4=waiting 5=skipped 6=running
7=blocked` (measured on forgejo.db, 2026-12-09). The REST API returns the
strings; the DB the dispatcher and this lane poll returns these ints.

## Supersession

`cancel-in-progress` works server-side for runs still in flight, but this
build's user-facing cancel route answers 404, and the measured duplicate
passes arrived minutes after their twins finished — so the veto happens
before dispatch instead of by cancellation.
