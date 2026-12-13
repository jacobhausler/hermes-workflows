# COVERAGE.md — fixture ↔ reference ledger (RC11 pack)

What each capture frame is allowed to prove, which FINALPACK target clauses the pack has
**superseded** or declared **target-only**, and the standing A3 gap disposition record
(est-1wyu9, reconciled at head `64acaefc`, plugin sha256 `92584925…`).

Read this before scoring a frame against `ref/deck/FINALPACK-images/*` or filing a delta:
a target clause listed here as superseded/target-only is **not** a product defect, and a
clause listed as inexpressible is a harness limit, not evidence of missing chrome.

## 1. Laws the pack is scored under

- **O-1** (REVISIONS): 21/22 are product-route frames. No bench page ships; motion is judged
  by `motion_probe`, the budget-accounting line and the instrument-strip law (item 15/S13).
- **O-2** (REVISIONS): 19/20 are product-route frames (no gallery/specimen surface). 08/09
  carry the real product retry vocabulary; the deck's section-7 bench grid and tri-state
  demo screen do not ship.
- **O-3** (REVISIONS): a node summary that identifies one execution shows its model beside
  status/time. Compact = readable short name + `served`/`serving`/`cfg` marker; detail = full
  id + provider + attempt + `configured` when the pin differs. A run or fan parent never
  presents its pin as a child's observed model; an unknown route gets no chip.
- Every frame is **synthetic fixture evidence** (`actual_host: false`); no frame proves
  installed-app or host-chrome behaviour.

## 2. Reference clauses that are superseded or target-only

| Frames | Target clause | Ruling | Where it is recorded |
|---|---|---|---|
| 01, 02, 23, 24, 25 | deck row pitch 98–110 px, hygiene strip, census note line, 17-card nav rail | superseded by items 1/2/9/13 | frame notes; WORKLIST §3 |
| 01 | spec §6 "uncapped index truthfully cropped" (scroll fold) | **target-only**: the deck has no composer dock, so its clipped bottom row cannot be judged on a product frame | frame 01 note |
| 08, 09 | section-7 bench grid, "INERT demonstration badge", document screen | **target-only / superseded** by item 25 (neutral banner + 44px Retry, last-good rows) | frame 08/09 notes |
| 12, 13 | rose `#d7677a` banner, three prose columns, `INERT` amber badge, `$2.00` cap | **superseded** by item 12 (one neutral banner: cap / spent / never-launched) and item 6; `RunBudget` is tokens-only. `FINALPACK-images/12-budget-death.png` must be annotated, not chased | frame 12 note |
| 14 | bench app bar spanning the window with the rail below y=34; full-width host composer chrome | **target-only**: the host owns row 1 (item 2 / RC-14); the fixture mounts no host app bar or composer on the empty scene | frame 14 note |
| 17 | all-accent tray ink, 470 px illustrative-chain panel, chevron army | superseded by item 14 (one 13 px band per run, caption `N runs need you…`) | frame 17 note |
| 18 | source-exact host placeholder, never-restyle proof | **target-only**: needs an app process; the modeled composer is labelled `data-fixture-modeled` with its own placeholder and is never claimed to be host copy | frame 18 note |
| 19, 20 | lifecycle gallery, three-tier ladder specimen | **target-only** (O-2) | frame 19/20 notes |
| 21, 22 | motion-budget / reduced-motion bench sheets, instrument on the toolbar | **target-only** (O-1, item 15) | frame 21/22 notes |
| 23 | deck tablet anatomy at 640 | **superseded** by item 13; band law rides `r5-band-640/720/792` | frame 23 note |
| fleet-filmstrip | event-study banner | **target-only** (bench-only); the frame scores as the 2400×300 running band | frame note |

## 3. A3 gap disposition record — est-1wyu9 (r5 rescore follow-ups)

`[nn]` is the raw 0-based row in the r5 rescore's `high_medium_deltas.json`. "Disposition" is
what a scorer or fixer may do with the row from now on.

| [nn] | Frame | Disposition | Measured evidence at head `64acaefc` |
|---|---|---|---|
| 00 | 01-fleet-dark | **closed** (recaptured) + target-only clause | `tray_geom.rows_painted: 0`; pixels show caption `3 runs need you · 1 held · 1 partial` + one pill strip, no row cards. §6 scroll-fold clause is target-only (§2). |
| 06 | 08-retry-before-inert | **closed** — the frame *is* the CG-7 product state | pixels: `Read failed` + `Retry read` over `No record loaded · fixture: run read failed / Retry availability unknown`, last-good cards keep run id, counts, age; malformed directive inert. Deck grid target-only. |
| 13 | 12-budget-death | **closed on the product side; target superseded** | pixels: one neutral banner `Budget exhausted · 12M token cap · 2 of 4 tasks never launched · spent 12M`, no rose tone, no prose columns; facts cap/spent/launched present. |
| 14 | 14-empty | **closed** | pixels: rail + landing + empty ground only; no bottom composer bar (the `empty` scene mounts no dock — `boot.mjs composerDock()` returns null). |
| 15 | 14-empty | **target-only / inexpressible** | measured on the PNG: the single header rule sits at y=33 and spans x=260..1439 (rail edge to viewport), not x=0. The deck's window-spanning bar with the rail below y=34 is host chrome the fixture does not mount. |
| 22 | 17-tray-expanded | **closed by witness** — the run row is a run-level handoff, the node pill carries the model | `r5-o3-tray-640` model probe: tray pill `plan · served cedar-reviewer-5-2`, `tune · serving meridian-reasoner-5-5…`, titles `… · configured local-demo/worker-next`. Frame 17 opens demo-hold (no node model/route in the payload) → data-absence. |
| 23 | 18-inchat-expanded | **target-only** (host string + never-restyle) | `scene_probe.composer`: `ownership: fixture-modeled; no input engine`, `input_engine: false`; modeled placeholder is `Send a follow-up`, never claimed as host copy. The plugin collection is witnessed docked beneath the divider. |
| 30 | 21-motion-budget | **closed as sanctioned absence** | demo-hold asserts no node `model`/`route` in `mock/extra.mjs` → cards' model absence is data-absence (O-3 absent-if-unknown). Presence proven on the same head by `r5-o3-record-640/792` and frame 22. |
| 31 | 22-reduced-motion | **closed** | pixels: `served cedar-reviewer-5-2` (plan), `serving meridian-reasoner-5-5…` (tune) — qualifiers, not bare strings. Mismatch specimen: `r5-o3-panel-1440` detail chip `serving openrouter/anthropic/meridian-reasoner-5-5-20261201-preview-extended-context · openrouter · attempt 2 · configured local-demo/worker-next`. |
| 32 | 23-fleet-640 | **non-blocking, annotated** | `tray_geom`: rail 260 + landing 380 both narrow; `scene_probe.tray_expanded: false`; item 13 supersedes the <900 arrow/ledger anatomy, band law rides `r5-band-*`. No plugin change. |
| 33 | 24-fleet-720 | **closed** (CG-2 collapse) | `tray_geom.rows_painted: 0`, tray 46 px at y=811 in a 432 px column — the Finished group is no longer covered by an expanded tray. |

Nothing in this table is a waivered product defect: every row either measured true on the
recaptured frame, is a target-only clause under O-1/O-2, or is a harness limit stated as such.

## 4. Re-verifying a row

```sh
# one frame, exact head, private output dir (never a shared capture tree)
env -i HOME="$HOME" PATH=/usr/local/bin:/usr/bin:/bin TMPDIR="$(mktemp -d)" \
  CHROME=/opt/hermes/tools/chromium-1254/chrome-linux64/chrome \
  node proof/capture/shoot-frames.mjs --out <private-dir> --only 01-fleet-dark.png

# the O-3 witnesses live in the battle set (same driver, same head)
... node proof/capture/shoot-frames.mjs --set battle --out <private-dir> \
  --only r5-o3-tray-640.png r5-o3-panel-1440.png r5-o3-record-640.png
```

Read `tray_geom.rows_painted`, `scene_probe.tray_expanded`, `scene_probe.composer`,
`motion_probe.anims` and `model_probe.models[]` from the manifest — the DOM, not the pixels,
is the receipt for geometry and text; pixels confirm what a reader sees.
