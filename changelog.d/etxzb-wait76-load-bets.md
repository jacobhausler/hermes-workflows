test(payload76): every load bet in the wait-payload case is now a bounded deadline

bump: patch

`tests/test_wait_payload_76.py` reddened once on main (run at head 85efde5b,
leg (d4)) and its measured CI wall rose 5.6 -> 19.4 s on est-3p1ax's
cost-weighted lanes — the signature of a case whose bounds assume a quiet
runner, now that eight fat integration cases share one CI runner. The row is
est-etxzb; the premise was verified live at 09dbbf87 before touching anything.

Two bets, two fixes — no assertion relaxed:

- **Handoff waits.** Six fixed-iteration poll budgets (80-160 iterations of
  sleep(.25/.5)) across the setup/terminal legs were bets on the next actor's
  latency; the done-receipt wait inside the overlap snapshot bet 20 s on a
  quiet finalize lap. All are now bounded-deadline waits on the STATE via one
  `wait_status` helper, with the receipt bound widened 20 -> 60 s (the wait
  shape was already right; only the price of failure moved). Success-path wall
  is unchanged or cheaper: every loop returns on the first read that sees the
  state.
- **(d4) exact fit.** The receipt-inclusive equality loop assumes the answer's
  non-blob bytes repeat between attempts. Measured on a 12-way oversubscribed
  rig: the clocks ledger stamps are ISO-seconds, so a child straddling a
  second boundary flips `observed_s: 0` -> `1.0` and toggles the est-sy342.20
  clock fold from the shared template to per-node clocks — +37 bytes between
  two attempts of the identical graph (the CI red missed by 39, the same
  shape). The loop's algebra is per-attempt exact, so the cure removes the
  cross-attempt noise where it is born: a d4 run's committed load-history
  (spawn-ledger stamps, attempt `ms`) is canonicalized AFTER it is terminal
  and BEFORE any byte is measured. The pointer and receipt costs still ride
  the live answer bytes — the +1 double-charge this equality was born to
  catch still reddens it.

Verified: 6/6 attempts byte-identical at 12-way oversubscription (was 5/6
with one +37 B drift) and the full case green quiet and under load.
