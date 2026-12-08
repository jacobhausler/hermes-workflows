test(storm): split the 158 s create-storm monolith into its three laws

bump: patch

`tests/test_fan_create_retry_scf34.py` was one case, and a case is indivisible:
no shard split can move it, no faster runner shrinks it, and it is the unit the
suite's per-file hang deadline guards. est-3p1ax measured it at 157-158 s on CI
runners, and est-qz107's rigs took it to 182 s under 2x CPU oversubscription
(8 reps) and 200 s at 3x (6 reps) — so the case sat at 66% of the 240 s deadline,
one slow runner away from red-exiting a green suite (the est-jggzt/#592 failure
mode the deadline comment already documents), while carrying 40% of a 402 s lane
and idling its seven lane-mates at the drain.

It is now three cases cut along the law-seams its own docstring named, with the
shared harness and the incident + law map in `tests/fan_door_lib.py`:

| case | laws | wall |
|---|---|---|
| `test_fan_create_retry_scf34.py` | (0) estimator fixtures, (1) same-item retry, (1b) ledger shape | 52.4 s |
| `test_fan_refill_hold_scf34.py` | (2) refill hold, (2b) hold without the ladder | 53.9 s |
| `test_fan_storm_recovery_scf34.py` | (3) amber pause at the gate, (4) bounded recovery | 55.5 s |

Worst-case exposure to the deadline: 66% -> 23%. Total suite wall +3.5 s (three
sandbox homes, three interpreter boots), which buys a movable weight per law and
one deadline unit per law instead of three laws glued into one.

**No assertion was relaxed.** All 14 checks survive verbatim — the PASS label
sets were extracted from a clean monolith run and from the three new cases and
diffed: identical. Per-drive walls are unchanged within noise (retry 14.0 ->
14.5 s, ledger 37.2 -> 37.4, hold 34.3 -> 34.4, hold0 19.0 -> 19.0, door 15.7 ->
15.8, two-phase 37.6+0.5 -> 37.5+0.5). Each case names a distinct
`HERMES_HOME` (`tests/home*/`, already ignored), so two cases of the family
cannot poison each other's door ledger in either order, in any lane — the
per-leg seats split, lifted to the case.

est-qz107's named brittleness (legs 4a, 1/1b, 2, 2b park-count) did **not**
reproduce after est-3p1ax aged the run's `retry-window.json` alongside the seats
ledger: 14/14 green at 2x and 3x oversubscription. What the rig did expose is
the wall above, and the leg's jitter arithmetic is now written down where a
future red can be read: `park_s` is the hold's remaining time straight through
(child wall 90 s never binds), so the 1.5 s floor on a 6 s second rung permits a
refill to arrive 4.5 s late — and the cure for a red is to widen the base (the
window), never the floor (the claim).

The suite's 240 s cap stays. Its comment records that this witness is
superseded at the source, and `test_shard_weights_3p1ax.py` re-grounds the cap
ratio on each `tests/timing.json` refresh, so the knob cannot drift again. The
refresh for these three rows follows on the pattern #866 established (regenerate
against a cited run, never hand-edit weights).

`scripts/pack.py` gains one line: `tests/fan_door_lib.py` is shipped because the
release ZIP's test glob is `tests/test_*.py` and cannot match a helper — the same
miss `pack.py`'s own comments record at est-jue3 and est-4vnq finding-4 (an
unlisted shared helper ships a package whose suite dies at import).
