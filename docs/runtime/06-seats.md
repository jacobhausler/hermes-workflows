# Reading seats (hw-6og lineage; the query view was cut at SLIM-30 WP-21)

Seat-pool occupancy was a door QUERY (`status` + `seats:true`). SLIM-30 WP-21
deleted the zero-consumer read view (its holder-liveness law duplicated the
runner's occupant probe); the ledger files it derived from remain the truth
and are read directly — the same files admission itself writes:

| Ledger file | Meaning |
|---|---|
| `<seats>/<name>.<pid>.<uuid>.json` | one held-seat ticket per spawn — `name` is the waiter label `<run>.<node>` sanitized (`[^A-Za-z0-9_.-]` → `_`, first 60 chars); the JSON carries the holder pid + boot time, and the bound child pid (with its boot time) once the child exists |
| `<seats>/.cap` | the pool's recorded cap — first-writer-wins |
| `<seats>/.cap.src` | the cap's provenance: `'<knob> <pid> <iso-ts>'` — which operator knob seeded the mint (w2N-14) |
| `<seats>/queue/<name>.<pid>.<uuid>.json` | FIFO wait markers (same name shape) with owner heartbeat; the queue position is the pair `(enqueued, uuid)` — fairness only, never capacity |

Where the pool lives: `WF_SEATS_DIR` if set, else `<runs_root>/.seats`.

Cap law: the pool truth comes from `WORKFLOW_MAX_SEATS` (env or `.env`, read
fresh at every use — never cached) or config `workflows.max_seats` — an
integer in [4, 128], or `0` to disable the semaphore. There is no per-run graph
cap key: capacity is the operator's knobs, one pool truth, first-writer-wins
per seats dir; a malformed knob refuses the launch (`seat_cap`). A
VALID-but-wrong cap lives forever behind first-writer-wins, so every mint
records its provenance beside the cap: read `.cap.src` BEFORE
delete-and-reseed — an `env` source means the seeding serving process must be
restarted or the knob moved, or the delete re-mints the same poison (owner
incident 2026-11-27: a serve-proc env of 16 beat the .env 48). A cap above an
older runner's band survives that runner's reads (it warns and preserves the
bytes; the read path never writes), but its next acquire re-mints the `.cap`
down to its own seed — identify every writer before raising a live pool's cap,
and restore the cap inside the old band before rolling back (est-40zxg.3). Seat deaths
type as `seat_wait` (queue starved past the node wall — zero tokens spent,
`exhaustion_reason: queue_timeout`) and `seat_unsupported` (no /proc and no
`ps` to prove ancestor identity); both rows are in
`references/death-table.md`, and the fan-out wait math is in
`references/grammar.md` §concurrency.

## Citations

- `wf.py` — `_seat_pool_cap(seats, seed=None, source=None)` (the mint law:
  first-writer-wins under `.lock`, band-checked via the ONE validator, corrupt
  values re-seeded loudly, provenance written with the mint and retired BEFORE
  the cap is re-published) and `_seat_pool_seed()` (returns `(cap, source)` —
  the knob that spoke rides to the record, w2N-14).
- `wfcommon.py` — `seat_max_seats(dotenv_reader=None, with_source=False)` (the
  ONE knob precedence: env > fresh `.env` > config > default; `with_source=True`
  names the decider), `seat_cap_error`, `config_lite_lookup`.
- `references/operations.md` — §"Global agent-seat admission (pool-level)".
- `references/grammar.md` / `references/death-table.md` — cap knob law,
  `seat_cap` / `seat_unsupported` / `seat_wait` rows (merged trunk).
- Pinned by `tests/test_seat_cap_provenance_w2n14.py` (knob attribution through
  the real admission seam, first-writer-wins provenance stability, band-invalid
  re-seed refreshing attribution, the loud unrecordable branch) and
  `tests/test_pool_seat_cap_mg5o2.py` / `tests/test_pool_seat_cap_fifo_mg5o2.py`
  (cross-process FIFO + the single validated resolution).
