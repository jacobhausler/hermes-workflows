# Seat admission — incident history

The live laws (pool-recorded cap, FIFO, identity, watchdog cancel) are in
[operations.md](operations.md) §"Global agent-seat admission (pool-level)" and
the docstrings beside `_seat_acquire`. This file is the field record those
docstrings were trimmed to law-plus-tag for (est-2ek.1.856 onward): the
incidents that bought each rule.

- **est-mg5o2 — the fleet ran at 16 for weeks while `.env` said 48.** The cap
  was resolved per-process, so every nested runner re-seeded from its own
  (inherited, stale, or defaulted) environment; the first admission to a seats
  dir records `<seats>/.cap` and everyone after arbitrates against the RECORDED
  value. One truth per pool; the seed is frozen at first record by design —
  operators change a live pool's cap by removing `.cap` while the pool is idle.
  A corrupt `.cap` is re-seeded, never trusted, never fatal. A per-run
  declaration never sets the pool's global truth (the est-v72m4 finding: one
  author must not negotiate global capacity from a graph — the run.json
  `max_seats` ceiling face that first embodied the UNDER-the-pool-cap rule was
  later itself deleted, A6, for duplicating this very law; a run that wants
  fewer seats simply spawns fewer).
- **est-gxjh6 — a raised cap needed a gateway restart.** Env/config were read
  once at import; the knobs (`WORKFLOW_MAX_SEATS` env > `.env` files read
  fresh > config `workflows.max_seats`) are now re-resolved at every acquire,
  so a config change takes effect on the next node — the same hot-reload law
  as the seat model floor. Only the `.cap` seed stays frozen.
- **est-2ek.1.856 — seat waits were a flock lottery** (first-poller-wins
  starved long waiters behind short-run churn). A waiter that finds the door
  shut registers a marker under `<seats>/queue/`; admission requires live <
  cap AND no strictly-older live marker (order key `(enqueued, uuid)`).
  Markers gate fairness only, never capacity; a waiter's own marker is removed
  at every exit (admit, expiry, abort, unsupported) under the same under-lock
  recheck contract as tickets.
- **est-2ek.1.857 — over-admission: a SINGLE death verdict is never
  load-bearing.** Dropping someone else's ticket or queue marker off one
  verdict line admitted over the cap; a single verdict is not a pool drain,
  and every dropping of a foreign row is LOUD.
- **est-g255 (P255-1..5, r2, r3) — ticket identity.** A ticket holder lives
  only while the SAME process does: the kernel start tick pinned at spawn must
  equal the live occupant's (P255-3); the lending exemption (a parent counted
  through a running child) requires the CHILD's boottime match — a recycled
  start tick is a stranger wearing the ancestor's pid and releases nothing. An
  unreadable ticket is UNCERTAIN and counts LIVE (unknown is never an empty
  set, P255-5); a pool that is full on a host with no ancestry channel is
  `seat_unsupported`. The wait is bounded and cancellable THROUGH lock
  contention (P255-2): the registry lock is a non-blocking poll checking
  deadline/abort between tries, and abort is rechecked under BOTH locks
  atomically with ticket creation — a cancel landing at any earlier moment is
  decided at the creation instant; r3 extended the same poll contract to the
  parent's admit mutex (probe `parent-admit-lock-probes.json`).
- **est-2ek.1.856 — the band.** Cap resolution bounds the knob to [4, 128] (or the `0`
  off-sentinel) through the ONE validator (`wfcommon.seat_max_seats`); an
  invalid value raises typed `seat_cap` before any ticket is written — a
  typo'd cap is never recorded as pool truth and never silently falls back to
  the historical default of 4. Hosts without process-ancestry (`/proc`)
  channels support no semaphore: `WORKFLOW_MAX_SEATS=0` there is an
  acknowledgment, not a preference (`seat_unsupported`).
- **w2N-14 — the unattributed mint (owner incident 2026-11-27).** A
  serve-proc env of 16 beat the fresh `.env` 48: first-writer-wins lets a
  VALID-but-wrong cap live forever, silently. Every mint now publishes its
  provenance — `'<knob> <pid> <iso-ts>'` in `<seats>/.cap.src`, retired
  before a re-seed republishes — and an unrecordable seed prints one
  `WORKFLOW_SEAT_POOL_WARN` line instead of silently forking the in-process
  cap from the pool's. Repair law: read `.cap.src` BEFORE delete-and-reseed
  — an `env` source re-mints the same poison until the seeding serving
  process is restarted or the knob moved. Pinned by
  `tests/test_seat_cap_provenance_w2n14.py`; the mint law itself rides the
  `_seat_pool_cap` docstring, the operator view is
  [06-seats.md](https://github.com/jacobhausler/hermes-workflows/blob/main/docs/runtime/06-seats.md) §Cap law.
