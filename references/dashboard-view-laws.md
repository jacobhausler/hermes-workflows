# Dashboard view laws (SLIM-30 WP-45)

Provenance and law narrative lifted out of `desktop/plugin.js` hot code.
The compact in-code comments remain the enforcement surface; this file is
the CHANGELOG-facing record of WHY, kept beside the code that obeys it.

## Comparator (liveSplit)
`splitRuns`, `railModel` and `trayRunModel` previously spelled the same
partition three times, and their order parity was pinned ONLY by tests
(`test_ship20_tray_order.mjs`). One `liveSplit` now owns the comparator:
held first, then non-held live runs by `started` desc (unparseable starts
sort last), terminal runs in input order, falsy entries dropped. The tray
ledger is uncapped; the rail/pane cap at 3; both read the same split.

## Run clock (runClock)
Five sites computed the elapsed run clock (pill, expanded card header,
tray row, panel row, pane header). One `runClock(run)` returns
`{ms, label}`: a terminal run freezes at `updated`, a live run counts to
now, an unparseable start is honest absence. Behaviour unification: a
terminal run WITHOUT an updated stamp now hides the header clock (the old
`runHeaderModel` counted it to now — a contradiction with the pill law
that hides the same figure).

## Receipt narrative (deleted from the plugin, kept here)
- Fan-item identity (bd_2026-11-25-cj2, frozen-record repair): the
  bind-time decision row owns the item pre-aggregate; the claim row owns
  it once the aggregate is published; only rows no committed source owns
  take the graph def item.
- Display authority (bd_2026-11-25-cj2, complete): `session_display` is
  the ONE bind-time presentation decision (status + error/refusal facts);
  journal fallback ONLY for rows no committed source owns. The red
  witness: a settled partial whose `all_results` rows name distinct
  Finals rendered unknown for both; the panel synthesizes from this row.
- Partial output (bd_2026-11-25-cj2): the row IS the record — its own
  output rides whatever terminal status it carries; the old `done` gate
  (RC ch4) predates the partial harvest and painted 'No output yet.'
  over bytes its own row names.
- Selected Final (bd_2026-11-26-cj2): carry the row's own `final`
  verbatim; present fields never fall to a sibling, an aggregate or a
  card fallback.
- Projection provenance (RC ch4): a recorded row is a committed child
  record, never a live-event guess; only recorded rows project.
- MF1 (RC ch4): `partial` joins the quorum bucket as its OWN terminal
  bucket; the badge counts results, never the child's verdict.
- Set-size law (issue #733): the pill counts the fanItems-produced
  membership the caller carries; widen over the legacy count, never
  shrink — a fanItems blind spot may only ADD to the count.
- Tray settings gate (est-z717): the tray is OPTIONAL until the native
  tray SDK area lands (hermes-agent#133724); gate=true is the only way
  it renders; default OFF, in-memory atom, never localStorage. When the
  area lands, default-on rides that mount.
- Window ownership (bd_2026-11-13-s20-fleet-window): surveyed at
  hermes-agent@8b66a51036c1e20920a17cdd049fdf55c968d683
  (apps/desktop/src/sdk/index.ts): host.state exposes only
  session/gateway/profile/viewport readonly atoms (sdk/index.ts:670-717);
  host.sessions is pin/reorder/reorderPinned/setColour only
  (sdk/sessions.ts); the session-window door resolves to Promise<void>
  (sdk/index.ts:957); the app's window store is app-internal. No window
  enumeration, no window close verb — a plugin-side registry would be
  bookkeeping, not ownership. Unprovable closing predicate named: with no
  close handle and no enumeration, any Close restates bookkeeping. The
  census says 'unavailable' in words; no number is fabricated. Live
  check: bead bd_2026-11-13-s20-native-fleet.
- Census paging (bd_2026-11-13-yjp): one fetch answers the total AND the
  first page; the summary stays global, the slice answers the page.
  The cap (recover-the-four review, #726 HOLD) proves the scan STOPPED,
  not that an unread row exists — the unknown-total disclosure says
  `more unknown (page cap)`, never 'more exist'.
- Stored-session navigation (bd_2026-11-13-cj2, UI-2 RC navigation
  adapter): the read-only law (pinned by tests/test_stored_session_nav.mjs:
  resume-without-side-effects); `openSession` was inspected at wiring
  time — the options union admits intent 'in-place'|'main'|'stack'|'tab'|
  'window' and NO readOnly option, so none is invented. The captain
  missing-current counterexample: a binding whose row was expunged reads
  NULL, never promotes the older survivor. The Wave A bless fell back to
  another session whose click opened the older chat under a rotation
  nobody verified — hence select-before-validate, ABSENT on a flagged
  selection. Wave E: where the read model can, position is replaced by
  the record (`session_current`).
- FanStack (RC ch4 incumbent-replacement ledger): ghost rings/offset
  cards RETIRED; footer ATTEMPT TICKS replace ghost multiplication, not
  graph membership; the numeric terminal/count data stays exactly where
  it was. The retired FanStack mapping was inferred liveness; ticks are
  static facts. Calm by construction: the stack mounts no <animate> in
  any state.
- Wall meter (issue #133): the wall word rides right after the
  heartbeat, one word, tone-coded; absent stays absent; the words are
  the run_state vocabulary verbatim. METER_TONE must sit BELOW EDGE_TONE
  (TDZ at module-eval).
- Motion region (the shipped motion contract "Registered motion vocabulary";
  tests/test_ui2_motion.mjs "Phase, liveness and hard budget"; review R7
  "nothing may pulse forever"): one frozen token table is the single
  source for the emitted sheet and the allocator's clock reads; the
  allocator is the only liveness decider — no setTimeout/interval/rAF in
  the render layer; caps never tween a number that stands for a fact.
  s20-motion-style owns emission identity. Live check: bead
  bd_2026-11-13-s20-motion-policies.
- Ship 2.0 lifecycle table (ui2 FINAL): the table IS the public-label
  law (see the shared view-model block header for the bullets). Where it
  is wrong, it is wrong in ONE direction only.

## Node metrics grouping (issue #114, the rest)
The fold policy moved to `wfcommon.fold_child_metrics` at #114; the
grouping AROUND it (prefix attribution both title forms,
bd_2026-11-13-0ukh; fold; heartbeat `current_attempt`) remained copy #2
of the same join. `wfcommon.node_metrics_group` is that one grouping;
`plugin_api._view` and the door's `act_status` ride it. The old
`_fold_metrics` adapter (a same-body alias for fold_child_metrics) is
deleted — the surfaces call the shared fold directly.
