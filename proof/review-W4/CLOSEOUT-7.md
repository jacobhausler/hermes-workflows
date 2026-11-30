# CLOSEOUT-7 — bd_2026-11-13-ad2 (ASTRA REVIEW W4) — closecrew5-wide lap 2026-11-30

Verdict: **HOLD OPEN** — no force-close. Fresh re-verification at candidate
`93701e631ca00b84c73d89bec4f900504c2d320b` (detached worktree
`/home/hermes/.hermes/cache/scratch/ad2-lap7`), this lap, 2026-11-30 ~12:42–12:44Z.

## Law battery — 9/9 rc=0 (all measured this lap at 93701e6)

| command | rc |
|---|---|
| `python3 tests/test_stored_session_order_cj2.py` | 0 |
| `python3 tests/test_current_attempt_replay_cj2.py` | 0 |
| `python3 tests/test_ship20_inspection_source.py` | 0 |
| `python3 tests/test_routing_routes.py` | 0 |
| `node --check desktop/plugin.js` | 0 |
| `node --experimental-strip-types tests/test_stored_session_nav.mjs` | 0 |
| `node --experimental-strip-types tests/test_composer_owner.mjs` | 0 |
| `node --experimental-strip-types tests/test_node_panel.mjs` | 0 |
| `node --experimental-strip-types tests/test_ship20_timeline_jtf.mjs` | 0 |

Laws honored; behavior tests green. Same conclusion as CLOSEOUT (627069b) and
closecrew6 (316e6ff): the missing acceptance evidence is the ACTUAL-APP receipt,
not anything a Linux seat can produce inside this review bead.

## Why the real-app receipt cannot be faked or forged here

1. `tests/proof-harness/cases.json` at the candidate ships cases
   `baseline, gate, coverage, held-gate-snapshot-example, graph` — **no**
   navigation (cj2) or inspection/timeline (jtf) case; `capture.mjs` exits 2 on
   an unknown case (`git show 93701e6:tests/proof-harness/cases.json`;
   `grep -c proof/W4` over the candidate tree = 0 hits).
2. `tests/proof-harness/captured/` holds only the Mac-run
   `bd_2026-11-13-iqf` / `bd_2026-11-13-qri` identity sets — 0 in-tree
   navigation/session captures.
3. Authoring the navigation+inspection cases is **worker-lane** work owned by
   `bd_2026-11-13-s20-cj2-native` / `bd_2026-11-13-s20-jtf-native` (both OPEN,
   unassigned). This bead is `kind:review`, `captain-launch-only`,
   `do-not-fan-out`, write scope `proof/review-W4`: the reviewer verifies
   receipts, it does not author the worker's proof under its own identity.

## Dependency chain, re-read live this lap (2026-11-30 ~12:36–12:45Z)

- `bd_2026-11-13-cj2` — OPEN, unassigned (reviewer closes on receipt).
- `bd_2026-11-13-jtf` — OPEN, unassigned (reviewer closes on receipt).
- `bd_2026-11-13-32i` — CLOSED (motion admission; verified at candidate, unchanged).
- `bd_2026-11-13-s20-native-first` — IN_PROGRESS, assignee `hermes`, lease
  **EXPIRED** (row reads `Lease: expires expired (heartbeat 1 day ago)`); own
  GAP note: "supervised Darwin Electron boot unrun; blocked on
  s20-native-bench-go".
- `bd_2026-11-13-s20-native-bench-go` — **the root wait**: `type: decision`,
  P0, `assignee: owner`, labels `owner-decision`, due 2026-11-28, updated
  2026-11-28. Acceptance requires "attributable owner authorization" for one
  supervised isolated Electron boot at admitted pins; the row carries **no
  comment** → no waiver/approval ruling exists. BLOCKS s20-native-first,
  s20-jtf-native, s20-stop-qualify.
- `bd_2026-11-13-s20-cj2-native` / `bd_2026-11-13-s20-jtf-native` — OPEN,
  unassigned; both BLOCKED behind s20-native-first.

So the honest one-line dependency: **AD2 pends on the owner boot-authority
decision (s20-native-bench-go) → supervised Darwin boot (s20-native-first) →
worker capture receipts (s20-cj2-native / s20-jtf-native)**; when the
navigation+inspection capture receipts land, the reviewer closes cj2, jtf, then
this row, and `s20-feature-pin` unblocks behind it.

## Disclosures

- Two byte-identical GAP comments from 2026-11-29 (author `bd-unattributed`,
  21:01:18Z and 21:07:22Z) — convoy double-post on a prior lap; append-only
  store, disclosed not deleted.
- Store lock convoys observed this lap (`failed to load database
  "bd_2026_11_13": the database is locked by another dolt process`); reads were
  retried to success — every status cited above was read from the live store
  this lap.
- No code landed this lap (docs artifact under `proof/review-W4/` only), so no
  full-suite obligation beyond the targeted law battery above, which is the
  exact set the review's acceptance names for cj2/jtf behavior.
