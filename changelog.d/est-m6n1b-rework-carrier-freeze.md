- fix(engine): a rework carrier with an OPEN face is exempt from the cone
  freeze, curing the two-carrier livelock the CI shard storm surfaced on
  PR #802 (est-m6n1b). Two always-HOLD carriers on one shared fixer whose
  round-0 commits land inside one scheduler pass (the loaded-shard timing)
  each ran a branch whose freeze masked the OTHER carrier's state to
  `running`: the carrier whose face branch had just set its re-drive to
  `pending` never launched (spawn tally {a:1, b:2}), and the carrier whose
  re-review had completed was read mid-ladder forever and never settled —
  every pass, zero launches, run exits `graph stuck` over two open faces
  and reads `interrupted`, so the durable exhausted fact never lands. The
  freeze now holds position only for non-carriers: a sibling carrier with a
  face on disk is part of THIS round (the per-round fan-out law is exactly
  that both re-reviews run in the window), and its own face branch is the
  single writer of its state that pass. tests/test_rework_bounded_790.py
  leg I pins the same-window commit with a lockstep barrier, so the exact CI
  signature reappears on the base tree WITHOUT load luck (2 reds in the
  first 5 idle runs, and the same 4-check failure set leg A shows under
  shard load); at the fix the signature is gone in every run so far (8 idle
  + 12 CPU-saturated iterations, zero livelock reds).
