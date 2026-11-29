# proof/review-W3 — ASTRA REVIEW W3 (bd_2026-11-13-ifn)

Seat: hermes (default, estate container). Date: 2026-11-29 (America/Chicago).
Candidate certified: `93701e631ca00b84c73d89bec4f900504c2d320b` (product repo
`~/.hermes/work/ship20-estate-resume/product`; this proof lands on branch
`ship20/closecrew5/ifn` off exactly that commit; worktree
`~/.hermes/workflows/20261129-192734-closecrew5-wide/work/crew.17/wt-ifn`).
Scope (bead header): the W3 review covers the chat, tray and fleet proof
joins only — not CJ2/motion/detail changes.

Board rows (embeddeddolt lock convoy all evening; snapshot = `bd export --all`
at 2026-11-29 20:45Z into this run's `work/crew.17/board.jsonl`, 221+ rows):
- s20-native-chat OPEN, s20-native-tray OPEN, s20-native-fleet OPEN.
- s20-native-first IN_PROGRESS; s20-fleet-scope OPEN (P0 owner decision);
  4gf (proof-driver slice C: tray + fleet captures) IN_PROGRESS.
- All five product-side split constituents CLOSED: s20-chat-port,
  s20-tray-port, s20-tray-order, s20-fleet-taxonomy, s20-fleet-window.
- s20-feature-pin OPEN (waits on this review). Fresh `bd show` headers
  earlier this session (20:3xZ) independently confirmed
  s20-native-tray/s20-native-fleet OPEN.

Re-ran at the exact candidate this session (fresh clean worktree at 93701e6,
node v26.12.1, `node --experimental-strip-types`):
- tests/test_pane_model_agentfirst.mjs rc=0 (pane model pins: OK)
- tests/test_pane_origin_hardening.mjs rc=0
- tests/test_pane_render_uncapped.mjs rc=0 (12 foreign rows + 2 running, no cap, no fold)
- tests/test_ship20_fleet_window.mjs rc=0; tests/test_ship20_fleet_window_render.mjs rc=0
- tests/test_ship20_tray_order.mjs rc=0 (ALL PASS — held input order,
  started-desc live order, §4c re-feed fixpoint over all 5040 permutations)
- tests/test_run_tray.mjs rc=0; tests/test_session_tray.mjs rc=0 (ALL PASS —
  trayScoping, trayRunModel ledger + splitRuns parity, density)
- tests/test_directive_card_error.mjs rc=0; tests/test_card_frontend_contract.mjs rc=0 (ALL PASS)
- tests/test_ship20_gate_ui.mjs rc=0; tests/test_z717_zero_directive_capture.mjs rc=0
- `node --check desktop/plugin.js` rc=0
= 11/11 rc=0 + syntax gate green. Retirement half of the chat join holds in
bytes: no `card-body`/`cardBody` renderer remains in desktop/plugin.js;
`displayTitle` is the single glance-title resolver (line 771).
`scripts/ui2-proof/capture.mjs` does NOT exist at the candidate (ls rc=2):
the real-app proof driver named in all three workers' verification argv was
never landed on this lineage.

## bd_2026-11-13-e7h — fleet landing taxonomy and live hygiene — OPEN (join; correctly held)
- Constituents CLOSED: s20-fleet-window, s20-fleet-taxonomy (rows above).
- Direct blocker s20-native-fleet OPEN (fresh header this session): live
  Desktop witness on the composed tip, write scope @native-mac; gated by P0
  s20-fleet-scope (OPEN owner decision) + s20-native-first (IN_PROGRESS);
  fleet capture owned by 4gf.
- Owner's own 2026-11-25 comments: bench never produced an accepted frame
  (capture exit 6; Invalid gateway ticket; "Teardown is not readiness");
  stale-control probe "isolates a healthy recovery control ... No Electron".
- Four gap comments today (02:23, 16:48, 17:06, 19:12) all hold it OPEN with
  the same named pend. Disposition: stays OPEN; closes only when
  s20-native-fleet lands.

## bd_2026-11-13-3gh — tray accordion rail sort and clean-finished fold — OPEN (join; correctly held)
- s20-tray-order product work in-tree at candidate and re-fed green (rc=0);
  tray model/parity tests green (test_run_tray, test_session_tray).
- Direct blocker s20-native-tray OPEN (fresh header this session): single
  mount off/on, selection/reset, six/seven/seventeen folds and settings
  frames require the live Desktop (@native-mac); zero captures on any branch.
- Disposition: stays OPEN until s20-native-tray lands with trusted captures.

## bd_2026-11-13-1bm — in-chat pill expansion and legacy-card retirement — OPEN (join; correctly held)
- Migration landed: directive tests green; old card-body renderer deleted
  (byte-level absence verified above); pill renders display-title-first.
- Direct blocker s20-native-chat OPEN: live keyboard/navigation witness;
  chat witness runs 20261124-211107 / -212940 never booted an acceptance
  frame (owner comments 2026-11-25 03:30/03:46).
- Disposition: stays OPEN until s20-native-chat lands.

## Verdict
Every product-side W3 slice is present in the candidate lineage and re-runs
green (11/11 rc=0 this session; fleet-taxonomy pair rc=0 at its merged tip,
per today's sibling laps). The irreducible remainder of this wave review is
the three live-Desktop native witnesses (s20-native-chat / s20-native-tray /
s20-native-fleet), the fleet capture (4gf), the P0 owner decision
s20-fleet-scope, and the real-app capture driver (scripts/ui2-proof/) —
none obtainable from this Linux seat, and all named OPEN by fresh rows today.
Per the bead's own law ("Close worker beads only on verified receipts, then
close this review") no join is verifiable, so no closure is laundered:
ASTRA REVIEW W3 stays OPEN with a gap comment naming the native-witness
chain; the wave exit (unblocking bd_2026-11-13-s20-feature-pin) pends on it.
