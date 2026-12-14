# Orphan-held runs

## The state it names

A run is **orphan-held** when it is parked at an operator gate (`gate.held` in
`events.jsonl`, no later release/skip, no `run.stopped`) and the session that
launched it (`run.json` `owner.session_id`) has ended. Nobody is listening for
that gate any more, so without this the run waits silently until it ages out of
the card window.

## Where it surfaces

- `<runs_root>/orphan-held.jsonl` — append-only index. Row:
  `{ts, run_id, gate_id, session_id, hook, since, question}`. A revoke row
  (`revoked: true`, `reason`) cancels the latest row for that `(run_id, gate_id)`.
- `<run>/orphan_at` carries the advisory fact — `{ts, gate_id}`, removed on revoke.
  It is the fact's OWN file, never a `run.json` key: the door writes `run.json`
  (amend metadata under `graph.lock`) and this hook used to read-modify-write the
  same file under a different discipline, so one writer could lose the other's
  update. A legacy `run.json` stamp from an older door is still read; nothing
  writes it again. The marker names the gate it describes, and a revoke row for
  that gate outranks a marker written later — a late hook cannot resurrect a
  revoked status.
- `workflow status` / `wait`: `orphan_held: true`, `waiting_on: {gate_id, since}`,
  and a `{"action":"stop","note":"owner session died; stop or re-attach"}` row
  FIRST in `next`. The `release` row stays: the operator can still answer.
- `/wf orphans` lists unrevoked rows with the gate question.

## How it is detected

Four core hooks, all observers, registered by default:

| Hook | Marks runs owned by |
|---|---|
| `on_session_end` | `session_id`, only when the turn was interrupted / exited abort-shaped (`interrupted`, `turn_exit_reason` containing interrupt/abort/shutdown/cancel). The hook fires after EVERY turn; a normally completed turn of a live session is never marked. |
| `on_session_finalize` | `old_session_id` when present (rotation), else `session_id` |
| `agent_loop_stopped` | the session whose id is the suffix of `session_key` (separator-delimited, id >= 8 chars) |
| `on_session_delete` | `session_id` plus every member of `deleted_ids` (core >= v0.22.5: fires once per committed row delete — single, bulk, empty-sweep, prune, ghost-prune; after a delete no end/finalize signal can ever follow). Floor cores never fire it and the unknown-name registration is ignored, so no `requires_hermes` bump is needed. |

Overlapping `on_session_finalize` calls for the same ordered roots can share one
fresh scan. Calls that arrive after the scan starts need a new scan. Other hooks
scan immediately. The scan reads `run.json` once per run directory and reads the
64-line events tail only for matched owners. The index deduplicates by run and gate.

## Revocation

Appended on `release` (any path, incl. the UI), on `stop`, and when `status`/`wait`
is read by a live session whose id differs from the owner's (a re-attach). Status
reports the flag only while the run is actually `held`, and only for the gate the
marker names. A revoke row is authoritative over any later stamp.

## Why default-on

The failure it prevents is silent. Disable the watcher with the owner setting
`orphan_watch: false`. The hooks read the setting at call time without a restart.

## What it deliberately does NOT do

Never kills, restarts, resumes, re-parents or edits a run or its graph. No
liveness probing beyond the hook payload: a session that is `/stop`-ed but
still alive is marked until it (or any other session) reads status — then it
is revoked only if the reader is a *different* session; the owner answering
via `release` revokes too. Every path is fail-open: unreadable `run.json`,
truncated events, locked files or a read-only runs root produce no row and
no exception. Dead-runner *revival* is a separate authority and does exist:
the self-terminating watchdog tick (`runner_watchdog.py`, est-ip975) re-drives
dead-runner runs on a named `no_agent` cron job while any run is active and
deletes itself at drain. This advisory stays advisory either way.
