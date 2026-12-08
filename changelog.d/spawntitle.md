- fix(engine): a spawn record is verified against the session title the child was
  LAUNCHED with, never one re-derived from the record's cumulative `attempt`
  (est-sy342.60). The runner launches `--continue <skey>#a<N>` where `N` is
  `run_child`'s attempt parameter, and a re-drive that mints a fresh session key
  (the transient ladder, the bounded re-drive, an amend re-fire) restarts that
  parameter at 0 — while the record's `attempt` counts every spawn and never
  resets. The live-child half of the verification law rebuilt the title from
  `attempt`, so a re-fired lane was searched for as `<skey>#a2` in the argv of a
  process launched `<skey>#a0`: the skey-in-cmdline PID-reuse guard found nothing,
  a genuinely live child read dead, `status` showed the node pending, a pure-append
  amend listed it under `will_reset_running`, `steer` promised the line for a
  future spawn instead of the running child, and the fan-out ADOPT-NOT-RESPAWN seam
  would re-launch the live child instead of adopting it — a second writer on the
  same work. The title is now read out of the record's own `spawn_cmd` (the exact
  argv handed Popen, in list or string form), with the old rebuild kept as the
  fallback for records from run directories that carry no `spawn_cmd`; the
  zombie check and the argv-membership guard are untouched, so a record naming a
  title the live process does not carry is still no identity, and `_active_spawns`
  still publishes the stored key beside the verified title rather than in its
  place. A live runner's own hot reload was never the exposure — the scheduler's
  anti-relaunch rule is its per-process `_live_ids` lane ledger, not the spawn
  record — and a runner-subprocess row states that either way: a re-fired lane
  rides a mid-flight reload on exactly one spawn per re-drive and commits its
  answer. Witnessed by tests/test_spawn_identity_title_sy34260.py.
