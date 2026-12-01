# FINDINGS — wp-w401 (event-surface unification)

- [med] events.jsonl had SEVEN ad-hoc writer sites (door ×4 incl. one bulk reaper
  append, wf.log, watchdog._append_event, wfcommon lock-heal) with three subtly
  different shapes: ensure_ascii True at 3 sites vs False at 4, no explicit
  encoding anywhere, ts stamped inline at six places. Fixed by this WP (one
  writer in wfcommon).
- [low] The two sites migrated from json.dumps default escaping (ensure_ascii=True:
  door reaper bulk lines, wfcommon run.lock_healed) now write raw UTF-8. Readers
  json-parse every line so payload VALUES are identical; only the on-disk byte
  form of non-ASCII strings changes. Logged because tests/ship20-cj2-faults-probes.py
  raw-substring-asserts `"event": "item.adopted"` style lines — an event NAME on
  that line is ASCII, so unaffected; a non-ASCII PAYLOAD substring check would be.
- [low] logs/boundary.log (wf.py amendment.applied / amendment.row_torn) is the
  same event shape on a different sink; left out of scope (WP names events.jsonl).
  A future fold can pass the sink path to append_event_lines.
- [low] The door calls the watchdog's PRIVATE `wd._append_event` for
  watchdog.redrive_consumed / watchdog.grant_ledger_reset (cross-module private
  emitter). Left intact (delegation preserves the OSError-swallow law at that
  call site), but the seam invites a later `wd.`-public rename.
- [low] runner_watchdog.py Pyright noise: `_COMMON = None` + bind() pattern types
  every `_COMMON.<attr>` as Optional-member-access (pre-existing; my migrated
  line adds one more instance of the established pattern).
- [low] wf.py `now()` and runner_watchdog `_now_iso()` are the same UTC
  iso-seconds stamper under two names; `now()` now delegates to
  wfcommon.now_iso, `_now_iso` stays (wake.jsonl record is a different sink —
  unify in a follow-up if desired).
- [info] PLAN.json `receipts` pointer for wave 4 names
  domainmill/receipts/wave-4-event-surface.md — the receipts/ dir does not exist
  on disk (plan-time path, not yet materialized). Not a lie, but a cold reader
  looking for the wave contract finds only PLAN.json `contents`.
- [info] Lane preamble `git worktree add` fails (exit 0 pipeline tail) when a
  prior attempt already created the lane; the recovery is silent — a "reuse if
  clean and at base" one-liner in the preamble would make resume obvious.
