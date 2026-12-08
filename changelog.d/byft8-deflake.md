bump: patch
- test(spawn): `test_stale_queued_spawn_byft8` leg E1 no longer races its own
  setup. The leg needs the victim spawn to queue on a fully held seat pool
  before the amend lands, but it gated on the first ledger row, which is
  written after tickets are taken one by one, so the victim was sometimes
  admitted without queueing and the leg failed with the old prompt launched
  (measured 4 of 37 runs on main under load). The setup now waits for all
  four tickets and the blocker holds them for 15 s. No assertion changed.
