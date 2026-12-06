- fix(wake): a busy-owner deferral says DEFERRED, the settle says the outcome
  (est-sy342.22). Every lifecycle notice sent while the owner session was
  mid-turn logged `notice.drop error_class=native_retry` next to
  run.done/run.failed — 'drop' reads as lost, while the redrive law (a
  re-fire, the park cadence, a cascade drain, or the terminal exit ladder)
  had a retry genuinely queued, and after the exit ladder died the ledger's
  last row was still an open `delivered:false` on a run with no boundary
  left. A try-later miss now names itself `notice.deferred` carrying the
  `retry_handle` (the instance id the wake row rides); only a miss with
  nothing left to retry — nowhere-ever at the row — stays `notice.drop`, and
  when the terminal ladder runs out `_notify_terminal_exhausted` appends the
  settle row (`delivered:null`, `error_class:retry_exhausted`), so
  wake.jsonl alone shows the FINAL observed outcome after settlement. The
  marker rows gained `outcome` (deferred -> delivered when the re-drive
  lands; dropped for settled misses) and the finalize-line
  `notice_drop=<class>` suffix skips resolved and still-open deferrals — a
  wake that deferred then landed no longer rides the verdict line as a miss.
  Witnessed by tests/test_notice_deferred_handoff_sy342.py (busy-to-deferred
  with handle, busy-to-delivered resolution, terminal-not-delivered settle,
  nowhere-ever drop unchanged) and the re-taught ledger pins in
  tests/test_wake_exit_502_orcj157.py.
