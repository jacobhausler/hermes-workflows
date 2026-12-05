bump: minor
- feat(seats): the validator supports an operator-set pool over 64 —
  `SEAT_CAP_CEILING` widens 64 -> 128 (est-40zxg.3). The band is a sanity
  bracket, not a capacity model, and the 100-session program measured the
  allocator beyond the old top: a probe of the real flock/ticket allocator
  held 100 synthetic tickets, queued the 101st, admitted it on a release, and
  drained clean. A knob naming 4..128 validates through the ONE validator
  (floor 4, default `SEATS_DEFAULT`, and the explicit `0` off-sentinel all
  unchanged); 129 and the malformed shapes keep the typed `seat_cap` refusal
  naming the band, and every band site — death table, operator playbook, seat
  admission, grammar, the runtime seats doc, AGENTS.md — re-pins to [4, 128].
  Mixed generations are pinned by law: a runner still on the old 64 ceiling
  reads an over-64 `.cap` loudly and PRESERVES the bytes (the read path never
  writes), so an old/new runner mix cannot corrupt the pool; a stock acquire
  still re-mints an out-of-band `.cap` down to its own seed, so raise a live
  pool only with every writer on the widened band and restore the cap before
  rollback. Production widths past 64 ride the live qualification ladder
  (est-40zxg.14/.15), not this constant. Witnessed by
  tests/test_seat_cap_override_856.py (100/128 accepted, 129 refused, the door
  admits a 100-seat env) and tests/test_seat_cap_provenance_w2n14.py R6
  (warn-and-preserve across the generation boundary).
