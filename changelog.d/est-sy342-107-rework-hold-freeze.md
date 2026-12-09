Rework loop: a downstream node no longer escapes the freeze while the carrier's HOLD commit sits unstamped (est-sy342.107)

bump: patch

`_rework_pass` opened the loop face — and with it the cone freeze — only once the
carrier's lane had left the live ledger (`not live_ids.get(nid)`). `_drive` commits
the record and pops the ledger after, so a scheduler pass whose liveness sample
lands in that gap reads the review DONE-with-HOLD while its lane still reads live:
no face, no freeze, and the same pass's ready pick releases the target's cone onto
the provisional verdict (main CI 48269812388 red exactly this way: a downstream
spawned once during the loop and again at settle). The freeze now applies at the
guard trip, before the face exists. It is self-healing by construction: `states`
re-derives every pass, the face opens when the pop lands, and a standing HOLD
(exhausted stamp) never freezes. `test_rework_loop_459` gains leg 6, which parks
the review lane inside the gap past three scheduler polls — red on the window,
green with the freeze — and legs 1/5 now read the engine's own `node.started`
ledger, so an early release attributes itself on any runner. Closes est-sy342.107.
