# Notice ledger — the funnel's durable facts (est-mnd, E10/E11/E13)

Law in one sentence: an OWNER NOTICE must carry a delta of state over the last
delivered one. A transition with no delta costs an audit row in `wake.jsonl`,
never an owner turn. The settled-instance dedupe (B3 law) stays the first net
(a redrive of one delivered instance writes zero rows); the funnel is the net
for the SAME state reached over a DIFFERENT instance (a new call-site reason
string, a bumped crash generation, a re-observed commit at a scheduler pass).

Every file below lives in the run dir, is written tmp+`os.replace` atomic, and
fail-OPEN on read: a store that cannot be read passes the transition through
— the funnel never eats a transition it cannot adjudicate.

## Named data shapes

`StateIdentity` — `sha256(json([skey, efp, attempts, rev]))[:16]`. The committed
record's `attempts` int is the size of the 0..N-1 attempt ladder, so the count
IS the attempts-set; `rev` is the durable amendment generation (the #610
amend-re-arm law: a re-notice after a genuine amendment is new state, while
the same generation under a different reason string is the zero-info re-notice
the funnel cuts). Computed by `_notice_state_identity` from the key payload
when present, else from the efp-valid committed record — the same facts
wake-observe/v2 already exposes, never a fresh guess.

`FailedSetBaseline` — `notices/failed_set.json`:

```json
{"state": {"ids": ["<sorted committed failed node ids>"],
           "efps": {"<id>": "<record efp or null>"},
           "rev": <int amendment generation>, "crash_gen": <int|str|null>},
 "at": "<iso now()>"}
```

The per-node efp is part of the state: a re-failure after an amend is a NEW
failure of a DIFFERENT node (its definition moved) — the FAILED->DONE->FAILED
wake-matrix law stays whole under the delta law. The amendment `rev` is part
of the state for the same reason: an amend RE-DECIDES the run (B3 law — a
reverted definition still lives at a rev the first notice never saw), so a
rev bump re-arms the delta. A later crash generation (`crash:gN`) likewise
re-arms: a new runner-process death is new state even at an unchanged failed
set (the wake-matrix catchable-crash pin). The baseline moves only when a
delivery SETTLES (delivered true or nowhere-ever null); a try-later False
leaves it stale so the retry re-notices.
Retry CADENCE (bd_2026-11-13-efps): a retry verdict re-drives INSIDE one
notify() call under the same tid (`wake_attempts` on the row counts the
attempts; `WF_WAKE_NATIVE_ATTEMPTS`, default 3), and the terminal wake gets
an exit-cadence re-notify grace (`WF_WAKE_TERMINAL_DELAYS`) — a last event
has no next event to piggyback. A named admission refusal rides its code
(`session_busy`, `runtime_coordination_required`, `session_locked`); only an
un-named exception keeps `transport_error`. The watchdog's reap-wake dedupe
follows the same
settle law: a `delivered:false` row does not dedupe a re-drive.

`StateIdentityLedger` — `notices/state_seen.json`:
`{"ids": ["<hashes>", newest first, capped at NOTICE_SEEN_CAP=200]}`. A
`node.action_required` over an already-seen identity is suppressed
(`suppressed=state_identity_delivered`).

`CascadeRecord` — `notices/cascade.json`, keyed by root node id:

```json
{"<root id>": {"root": "<id>", "error_class": "<str|null>",
               "first_at": <epoch>, "members": ["<folded ids>"],
               "notified": <bool>, "key": "<wake key>"}}
```

The cascade LEAD is noticed IMMEDIATELY when its commit is observed (the 610
actionable-transition law: a committed failure wakes the owner while
independent siblings still run) and opens the record marked notified; a
delivery miss REOPENS it, and the next drain point (scheduler pass,
terminal flush — including the last-boundary drain every failed-close verdict
runs before returning: aborted, blocked-by-failed, dead end, effect receipt,
graph stuck — and any other runner exit that shares that code path; runner
boot) re-notifies it once, naming the root AND the members folded so far
(`cascade_root`, `cascade_members`, `cascade_member_ids` pointer fields).
Folded members never fire their own notice: one audit row names the root.
Fold order: a causal `after`-ancestor with a committed failed record wins over
the same-error-class window (CASCADE_COALESCE_S = 120 s, the measured fan:
9 notices over 74 s). Redrives of an already-accounted commit are silent.

`NoticeDropRow` / drop store — `notice_drop.json`:
`{"rows": [{"event": ..., "class": ..., "at": ..., "tid": ..., "outcome": ...,
"retry_handle": ...?}, ...]}` (last 200). One row per delivery miss. `class`
is the typed wake-row `error_class` closed set: `missing_endpoint | http_status
| redirect | timeout | transport | native_retry | native_<outcome> |
notify_prep` (`_wake_deliver` classes every miss; `_notice_class_of_error`
derives the class for any pre-typing row).
Est-sy342.22 names a miss by the retry obligation actually held over it, not
by the transport verdict (`retryable` is not `scheduled`): a `delivered:false`
miss whose instance a re-drive machinery holds — a remaining terminal exit
ladder rung, an open cascade record, or a trailing re-check armed on the
coalescer marker FOR THIS EXACT WAKE KEY (est-sy342.45: the marker is one slot
per event carrying the latest suppressed key, so a re-check armed by a sibling
wave under another key re-drives THAT instance and promises nothing to this
miss; finalize's own last-boundary drains excepted) — names
itself `notice.deferred` and carries the `retry_handle` (the instance id the
wake row rides, same value as the Idempotency-Key); the marker row's
`outcome` is `deferred` until the instance resolves — `delivered` when a
re-drive lands, `dropped` when the last attempt dies, and never later than
the runner itself: a deferral is armed by a FUTURE pass, so a runner return
that schedules no further pass settles every open deferral at that same
last-boundary drain (a `_recheck_or` reload re-pass keeps it armed instead). Any other undelivered
miss (nowhere-ever at the row, or a try-later with no re-drive armed — e.g.
the once-per-wave straggler send) is `notice.drop` with `outcome:"dropped"`,
exactly the loss reporting v2.3.1 gave. A reported drop is a report AT WRITE
TIME, not a seal (est-sy342.48): a boundary drain marks its miss `dropped` on a
`delivered:false` wake row, which the dedupe law leaves re-drivable, so a
cross-restart re-drive can land on that same id — and when it does, every row
under the id resolves to `delivered`. A delivery already ON DISK outranks the
report the same way: the ledger read that feeds the settled-id dedupe settles
marker rows against the EXPLICIT `delivered:true` rows it already carries (a
pre-upgrade runner, or a runner killed between the append and the settle, left
the settle leg unrung), so a replay of a delivered instance costs zero POSTs
and no verdict line carries a stale `notice_drop=` for an instance the tally
counts delivered. A `delivered:null` (nowhere-ever) row flips nothing: its
drop is the dead-ladder loss. `events.jsonl` keeps the append-time
`notice.drop` as history. EVERY terminal exit — not only the ladder
that ran out — settles the ids it carried: each gains a wake-ledger settle row
(`delivered:null`, `error_class:"retry_exhausted"`, the id the last send carried —
handed across
the delivery-RESULT boundary: only an attempt whose send call returned a
disposition rides, and a raise in preparation or inside the adapter settles
nothing; never scanned back
out of the ledger or recomputed: a dead
append erases the attempted row and a scan would settle some older open row,
while a recompute would stamp a generation an amend minted mid-send, so the
amended generation still gets its own wake). One row per carried id, and the
instance the exit itself settled is exempted BY IDENTITY (`carried["tid"]`), never
by position: a mid-ladder amend whose `events.jsonl` read fails open recomputes the
id BACKWARD, so the delivered generation need not ride last, and a slice would
tombstone an accepted delivery — the read model reporting a wake that landed as a
miss — while the superseded id stayed deferred. A `skipped` exit (the `[SILENT]`
marker, a wake tier, the funnel) returned before that boundary: it attempted
nothing, so it exempts nothing and every id the ladder carried closes. The settle
is also the marker's
last boundary for every deferral that ladder carried: any row still `deferred`
under an id the send handed across the delivery-RESULT boundary — an earlier
tid a mid-ladder amend recomputed included — flips to `dropped`
with it (`_notice_abandon`); a deferral another arm holds (a cascade record, a
trailing re-check) rides an id the ladder never carried, and the
last-boundary drain owns its final re-drive. An id-less later miss can
never name it to flip, and a deferral may not outlive the runner. That flip
names itself like any other loss (`notice.drop` event, field-loud
`WORKFLOW_NOTICE_DROP` stdout line, the flipped row's own fields; the naming
is isolated per row and per channel — a faulted report line forfeits only its
own line, never a later row's event). Every miss writes an
`events.jsonl` row (`notice.deferred`/
`notice.drop`; subject under `notice_event` — never `event=`, which `log()`
would spread over the row's own event name into a lifecycle duplicate) and a
field-loud stdout line `WORKFLOW_NOTICE_DROP`/`WORKFLOW_NOTICE_DEFERRED <run>
<event> <class>`, and the runner's TERMINAL lifecycle line — finalize's, and
every failed-close verdict that shares its last-boundary drain — carries the
wake tally and the LAST UNRESOLVED loss class next to the verdict, computed
AFTER that drain (open and resolved deferrals are skipped — a wake that
deferred then landed is not a miss):
`WORKFLOW_DONE <run> wake: 1/2 delivered notice_drop=<class>` and
`WORKFLOW_FAILED <run> (root) wake: 0/2 delivered notice_drop=<class>`
(E11: a run that could not tell its owner never looks silently done, or
silently blocked, from outside). STOP PRECEDENCE (r807c): when the recheck
before that drain consumed an accepted stop, `WORKFLOW_STOPPED` has already
printed, the run did not end failed, and the failed-close line is not
printed — the drain still settles every open deferral, but the last
lifecycle line on stdout stays `WORKFLOW_STOPPED` (a stale failure line
after the true verdict contradicts `runner_exit.json`).

`NoticeRouteStamp` — `notice_route.json`:
`{"reachable": <bool>, "error_class": <str|null>, "at": "<iso>"}` — written ONCE
at runner admission, before anything spawns (E11: the accepted run states its
drop risk). When unreachable, the boot also shouts
`WORKFLOW_NOTICE_ROUTE <run> drop_risk=<class> ...` on stdout. A
platform-native lane (non-local platform) has no legacy endpoint to probe and
stamps reachable; a local lane is reachable iff the native adapter file or a
resolvable api_server endpoint exists.

## Suppression audit rows

Every funnel suppression appends ONE row to `wake.jsonl`:

```json
{"ts": ..., "event": "<event>", "run_id": ...,
 "funnel": "suppressed", "suppressed": "<reason>", "delivered": false,
 "skey": ..., "rev": ..., "attempts": ...}
```

Reasons: `failed_set_unchanged`, `state_identity_delivered`,
`cascade_of=<root id>`. The row is the receipt of a decision — the difference
between a suppression and a hole — and the run also prints
`WORKFLOW_WAKE_SUPPRESSED <run> <event> <reason>`.

## Gate-hold payload (E13)

A `gate.held` notice renders, in the inert JSON-quoted pointer position
(before the em-dash separator, AUTHORITY LAW r5 intact — the call site passes
no text and a graph string can only speak from inside its quotes, the #501
precedent extended by the E13 owner ruling):

* `gate_id` — the holding gate;
* `gate_hold_diff` — diff-FIRST verdict over question/options/context
  (`new_hold` on first hold; else per-field `unchanged|added|removed|changed`
  against the previous non-suppressed gate.held ledger row's 12-char digests);
* `gate_hold_timeout_s` — the declared hold timeout, when the gate has one;
* `gate_hold_dwell_s` — age since the hold marker's `since`
  (`gates/<id>.held.json`), else since the previous hold notice;
* `gate_question` / `gate_options` / `gate_context` — the rendered question,
  options and context, read AT THE NOTIFY POINT from the run's COMMITTED
  `graph.json` (never a call-site string); the two text fields are clamped at
  GATE_HOLD_TEXT_CLAMP=2000 chars, the options list rides as authored — the
  full text always stays in `status`/`events.jsonl`.

The ledger row itself carries `gate` and `gate_fields` (the digests) so the
diff verdict is durable and the re-fire adjudication never re-reads the wire.
