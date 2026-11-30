fix(seats): the pool .cap mint records its provenance in <seats>/.cap.src — the record is the audit surface — and a seed that cannot be recorded prints a WORKFLOW_SEAT_POOL_WARN instead of dissolving silently.

The pool's estate-wide truth is minted first-writer-wins by whichever admission
hits the door first, and the env > fresh-.env short-circuit means a
VALID-but-wrong seed lives forever (owner incident 2026-11-27: a serve-proc
env of 16 beat the .env 48; the documented delete-and-reseed repair re-minted
the poison silently while the poisoning env lived). Every mint now records
"<knob> <pid> <iso-ts>" — the knob that spoke (env/.env/config/default, or
unknown for a bare seed) — beside the cap via atomic replacement; the record
is read directly (the seats:true view was cut at SLIM-30 A6), and operations.md teaches the repair
that follows from it: read the provenance before re-seeding, and an `env`
source means the seeding serving process must be restarted or the knob moved,
or the delete re-seeds the same value. The seed write's OSError branch (a
transient FS failure that left the in-process cap forked from the pool's, to
be re-minted differently by the next writer) is no longer silent: it warns
once and still degrades honestly. Provenance is recorded at mint; a pool
seeded before this change has no sidecar until its next re-seed. Re-seeding retires the
previous writer before publishing the new cap, so a failed sidecar write also
reads null rather than attributing the new cap to the previous writer.
Pinned by tests/test_seat_cap_provenance_w2n14.py (knob-attribution through
the real admission seam, first-writer-wins provenance stability, band-invalid
re-seed refreshing attribution, the loud unrecordable branch, unknown and
absent provenance). (The e2e lines this row first shipped in
tests/test_seats_status_read_6og.py went with that surface's SLIM-30 A6
deletion; the file-direct reads above carry those legs.)
