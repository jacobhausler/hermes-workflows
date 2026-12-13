# SHOOT.md — RC11 capture fixture (renders desktop/plugin.js without the app)

A static rig that paints the SHIPPED desktop half — `desktop/plugin.js`, byte-identical,
no bundler, no transpile — against a stubbed `@hermes/plugin-sdk` and a fixture-grade
micro-React, with read-model payloads baked from real engine runs. Its job is screenshot
evidence for the RC11 reskin review: the 27-frame design grammar (canvas, census pills,
gutter-routed edges, receipt-in-place gates, skeleton/error states) from the code, not a
mock-up.

## Layout

| Path | Owns |
|---|---|
| `index.html` | Entry. Import map resolves `@hermes/plugin-sdk` / `react` / `react/jsx-runtime` to `stubs/`; paints module-eval failures into the page so a blank PNG can't lie about why. |
| `boot.mjs` | Registers the real plugin against the stub SDK, mounts pane + page + session-strip, answers ordinary REST reads from `mock/payloads.mjs`, requires the freshly generated source-bound `demo-steer` payload on every view, runs scripted interactions per `?state=`, and compiles plugin.js's Tailwind arbitrary-value tokens at boot. |
| `stubs/sdk.mjs` | Stub of the SDK surface plugin.js imports. Component shapes follow the ratified node-side stubs in `tests/*.mjs`, upgraded with real DOM output. Query layer answers from the baked payloads; `mode:'pending'` simulates a cold census (the skeleton state). |
| `stubs/react.mjs`, `stubs/jsx-runtime.mjs` | Micro-React: path-keyed hook cells + an in-place RECONCILING renderer (replace-the-world detaches the observed nodes and the app's measure→setState loop never converges). Fixture-grade: no memo/context, no unmount teardown. |
| `make-mock.py` | Generator. The full fixture bake uses the REAL engine (wf.py + fake children) for static demo states. `--steer-proof-only --proof-out DIR` runs only the `demo-steer` engine transition in an isolated `RC11_GEN_ROOT` and writes its proof, exact event log, and current dashboard read model outside tracked payload bytes. |
| `fresh-demo-steer.mjs` | Shared capture-time generator and source-proof verifier used by both `shoot-frames.mjs` and the item-14 witness. It validates HEAD, engine blobs, event-log hash/lines, and projection before returning bytes for the local HTTP route. |
| `mock/payloads.mjs` | Static fixture payloads; no `demo-steer` or source proof is embedded. Each `shoot-frames.mjs` invocation supplies a fresh engine-generated `demo-steer` run to all fixture views, including frame 17 and narrow tray scenes. |
| `shell.css` | Fixture shell (the app chrome the stub areas stand in for): host tokens + the curated Tailwind subset the plugin references by class name, restated at the shipped bundle's values (item 16 added `.h-2`, `.px-1\.5`, `.bg-transparent`, `.border-transparent` from the installed dist-webapp CSS — Timeline rows/axis need them; no shoot-time injection). |
| `shoot.py` | Documented state/width driver: generates and verifies a fresh engine-backed frame-11 payload through `fresh-demo-steer.mjs`, serves it at the required route, and accepts a shot only after the CDP helper proves the requested scene is ready and error-free. Writes PNGs, source-proof artifacts, and `manifest.json`. |
| `shoot-one.mjs` | One-shot Node/Chrome CDP helper: waits for the fixture's post-interaction `window.__fxReady` and `data-fx-ready`, verifies rendered content and errors, then captures the viewport. Also retains a screenshot for negative-control failures. |
| `probe-cdp.mjs` | CDP diagnostic: dumps svg presence, edge `d` paths, fixture toasts, `__fxlog` flush counts for one URL — use when a shot looks wrong and the PNG doesn't say why. |

## Shot matrix (`?state=`)

state=empty runs the empty census; the rest name their view. Widths 640 (no-wrap
band) and 1600 (full grammar), heights 900/1000.

| state | shows |
|---|---|
| fleet | record page (held run) + pane fleet + composer strip |
| fleet-expanded | fan-out stack expanded: item cards under the stack |
| panel | NodePanel drawer over the record (lanes selected) |
| gate-answered | held gate answered 'approve' — receipt-in-place + ledger line |
| incident | failed node + blocked downstream, dead-dashed edges |
| budge | partial run closed at the budget cap ('Closed at cap' badge — neutral, not bench copy) |
| empty | empty census: ONE centred landing cluster 'No runs yet.' + roots + 44px Refresh; the docked rail keeps one 44px line |
| skeleton | cold mount: landing header 'Loading workflows…' + 'census unavailable, not zero' line + ONE set of five empty plates (64px landing / 48px narrow); the docked rail keeps 'counting…' |
| directive | `::workflow` directive card in transcript chrome |

## How to shoot

A recent Chrome-family binary with headless and remote-debugging support
(chrome / chromium / chrome-headless-shell):

```sh
CHROME=/path/to/chrome NODE=/path/to/node python3 proof/capture/shoot.py --out <dir>
CHROME=/path/to/chrome NODE=/path/to/node python3 proof/capture/shoot.py --out <dir> --only empty --widths 640
```

`shoot.py` needs Node both to build/verify a fresh source-bound engine payload and to drive Chrome over CDP. It probes `$NODE`, then `node` on `PATH` and the estate Node tool cache; pin `$NODE` when reproducing evidence. Chrome discovery and pinning use `$CHROME` as above.

Without `$CHROME`, the driver probes PATH and `/opt/hermes/tools/chromium-*/chrome-linux*/chrome`; without `$NODE`, it probes PATH and the estate Node tool cache. Pin both for reproducible evidence. The driver exits nonzero if proof generation or any shot fails; `manifest.json` records Chrome/Node versions, source-proof metadata, scene readiness, and each shot's URL, hash, and note.

## Traps (measured here, so the next operator doesn't re-measure)

- file:// DOES load same-origin ESM in Chrome, but keep the http.server path anyway:
  it is what `shoot.py` uses and it matches how the plugin is served by the app.
- Ready barrier: `shoot-one.mjs` polls live CDP for `window.__fxReady` and the exact `data-fx-ready` state set after the rAF interaction ladder. `--budget` is the wall-clock readiness timeout; it does not accept a still-staging scene.
- The fixture paints a red `.wf-fixture-toast.err` banner on bootstrap/module errors. `shoot.py` also requires rendered app content; an empty shot must contain 'No runs yet.' and 'Refresh'. PNG size is only a secondary integrity check.
- Registration shapes ride the REAL contract: the directive's render function lives at
  `reg.data.render({attrs})` (see plugin.js TRANSCRIPT_DIRECTIVE_AREA registration),
  and pane/page renders take no args. If the plugin's register() shape moves, boot.mjs
  is the one place to follow it.
- ResizeObserver "loop completed with undelivered notifications" is a browser-level
  async notice that the measure→setState chain also raises in the real app; index.html
  and boot.mjs both filter it by law (boot.mjs's loud-failure listener runs second and
  once undid the filter — a red plate on 05/07 that belongs to no scene), everything
  else gets painted.
- Skeleton plates are SUPPRESSED CONTRAST by design (`--wf-btn-fill` under
  `--wf-btn-fill-border`, empty interiors, no motion): a vision pass can read them as
  'blank'. The DOM is the receipt — `.wf-fleet-skeleton` × 5 (one set per screen: a
  docked rail beside the landing defers to it) + 'census unavailable, not zero'.
- Regenerating payloads (`make-mock.py`) rewrites `mock/payloads.mjs` timestamps;
  commit it in the same change if you regenerate.

## Frame states (RC11 re-roll, 2026-12-06)

`shoot-frames.mjs` renders the 27 FINALPACK frame counterparts (one named
`?state=` per target frame — see its FRAMES table for the mapping). It drives
Chrome over raw CDP (WebSocket, no deps) because the frames need per-shot
viewport, light-context and reduced-motion EMULATION plus an in-page token
probe before any screenshot — all CDP-only. Fixture-side additions it relies
on: `?theme=light` (RC11 light host vars in shell.css), `?hang=1` (the gate
door never answers → the pending tier is photographable), `?tray=off` (GET
/settings answers the Run Tray setting at its real default — OFF — so a short
band photographs the fleet rows under a dock carrying only the always-on
PillRail; the composer card itself never leaves the scene), and `mock/extra.mjs`
(handwritten runs — 24-item fanstrip, 12-node tone sweep, steer ledger, stale
runner, no-graph specimen — merged over the generated payloads). The stub
toast renders the plugin's notify action row, so the click-through tier is real.

Re-roll fix lap (cause 1): fleet-state frames capture the LANDING with no
selection — `stage()` clicks a pane row only outside `state=fleet`, or when
the shot map opts into deliberate navigation with `open: true` (→ `?open=1`;
frames 13/16/19/26 show a record on purpose). The landing itself is the
plugin's `WorkflowsPane` rendered wide by `WorkflowsPage` when nothing is
selected (rail and landing share one grammar).

r5:tray fix lap (SL-01): the session strip no longer mounts as a full-window
footer. The live host renders it in `composer.underside` — a chrome-free strip
BELOW the composer card, inside the composer dock column, inside the chat
content column (right of the rail). The fixture mirrors that contract:
`composerDock()` mounts a modeled composer card (52px bar, `rounded-2xl`) +
the `.fx-strip` underside inside `.fx-page` / `.fx-chat`, and `shell.css`
carries the host width rule (`min(--composer-width, 100% - 2rem) + 10px`,
`--composer-width: 100%`) with the file:line sources for every clause. The
driver embeds a geometry witness per frame (`tray_geom`: rail / column / dock /
tray / caption / rows / pills rects, the font floor, and the over-rail overlap)
and a `reflowTo` leg re-measures the SAME page after a resize. Frame 17 and the
640 battle tray carry `reflowTo`; the manifest's `chrome_profile` names the
isolated ephemeral Chromium profile the whole lap ran on.

```sh
node proof/capture/shoot-frames.mjs --out <dir>          # all 27 frames
node proof/capture/shoot-frames.mjs --out <dir> --only 22-reduced-motion.png
```

Two measured traps this pass found and fixed: (1) the micro-React wrapped
STRING children in `<span>` hosts — a `<style>` parses only child Text nodes,
so the plugin's token sheet rendered cssRules=0 (the RC11 "inert token layer"
symptom, fixture-side twin of the href poison; see stubs/react.mjs RAW_TEXT);
(2) the Asks-door shot states sort the held run by `updated`, so fixture runs
carry `updated` values OLDER than the generated demo-hold — otherwise the
modal opens on the wrong gate.

Sheets that are not one UI state (fleet-filmstrip) render their labelled CLOSEST STATIC STATE (manifest `closest: true`); anything the fixture
cannot stage gets `shot: null` + the reason — never a cropped or reused stand-in. 21-motion-budget left that list in round 2 (CG-11).

## Identity lap (RC11 p1, 2026-12-10) — no frame is another frame's pixels

The 612947e5 lap delivered 27 identities but 24 distinct images: 09 was a byte
copy of 08 and 21/22 byte copies of 01. Three rules close that here; the manifest
for every frame now carries `browser_product`, and a `motion_probe`
(`reduced`, per-admitted-class `animationName`) measured before the screenshot.

- **09-retry-after is its own scene.** The stub's `invalidateQueries` used to
  notify nobody, so the chip click changed nothing (08≡09). It now performs the
  re-walk the name promises: under `stale-error` the walk re-serves the cached
  bytes, the error tier clears, and the renderers repaint — cache wins, no
  fabricated success. Because a LIVE landing is pixel-equal to a fresh mount
  (frame 01), the frame stages its row (`?open=1`): the retry transition is
  photographed over the held record, where the chip's disappearance is visible.
- **22-reduced-motion renders the RUNNING scene.** Fleet landing under `reduce`
  was a byte copy of 01 (the animation layer is inert — see the finding below —
  so emulation changed no pixels on the landing). The frame now rides the
  demo-steer record (a running run) under `prefers-reduced-motion: reduce`
  emulation, with DOM proof recorded: `motion_probe.reduced=true` and every
  admitted class computing to `animation-name: none` — the calm render, pixels
  of its own (no other frame photographs that record).
- **21-motion-budget is a real frame (CG-11).** It was `unsupported` while RC-19's mangled sheet swallowed every `@keyframes` after the first, so
  the probe could report nothing but `none`. The shorthand now parses, and the manifest's `motion_probe` carries TWO readings per frame:
  `anims` (what the admitted class computes live), `declared` (what the plugin's own sheet states for that class), and `keyframes` (every
  `@keyframes` name the parser kept). A rule the parser rejected and an effect the user suppressed are different facts, and the census now
  says which one it holding. Since RC-19 the admitted CSS sits inside `@media (prefers-reduced-motion: no-preference)`, so the probe's CSSOM
  walk descends grouped rules — a flat scan reads the guard as an empty sheet and reports dropped rules that exist. Round 2 measured: staged
  on the fleet LANDING, 21 was again a byte-copy of 01 (the landing carries no admitted animator), so the frame stages the HELD record — the
  held card's live `wf-attention` pull plus the canvas instrument row stating the budget. Three measured probe facts: the instrument row is
  sticky BELOW the fold of a record taller than the viewport (y1183 in 1000, landing at y866 after the scroll), so the frame flagged
  `instrument` scrolls the PAINTED copy in (a hidden drawer twin sits at rect 0,0 — text match alone scrolls nothing) and the row
  carries `instrument_scrolled` ({y, inView} measured at capture); `declared` reads the `animation` shorthand because CSSOM hides the longhands of a var()-substituted shorthand;
  and the probe runs 1.2 s after `__fxReady`, because the record surface mounts asynchronously after the ladder's row click and probing at the
  ready instant reports an empty DOM on the frames whose screenshot holds the canvas. What one still cannot show is the budget NUMBER
  moving over time — that receipt is round 5's timed two-frame pair.
- **04-gate-answering is the pending tier, not a copy of 03 (CG-5 closed, round 1).** The p1 identity pass proved the collapse: `?hang=1` keeps the POST in flight forever, but `stubs/sdk.mjs`'s `useMutation` returned a hardcoded `isPending: false`, so plugin.js's `disabled: mut.isPending` and its 'Saving answer…' line could never fire at the bench. The stub now holds a per-callsite pending cell (the micro-React `useState`) and flips it around the mutation, so the flag is per surface — the clicked door goes pending, the rows behind it do not — matching the real hook. Measured at this head: `04` differs from `03` inside the modal (the pending line paints below the option grid); the non-hanging answer states (`05`/`06`/`07`) settle back to `false` before the screenshot, so their pixels are unaffected.
- Measured at the p1 head (superseded by RC-19 at this head): the ONE hoisted
  animation sheet (golden bytes) emitted its admitted CSS as one line with
  literal `\n` escapes, so CSS parsed them as the ident 'n' — every admitted
  selector became `n.wf-*` (matching nothing) and every `@keyframes` after the
  first was swallowed, and `animation-name: none` computed under BOTH
  preferences; no PNG at that head could show motion anywhere. That was a
  UI-layer finding, not a fixture bug. RC-19 fixed the shorthand and
  regenerated the golden: at this head the guard parses and live scenes
  animate; the fixture renders plugin.js byte-identical and still faithfully
  shows the still-state wherever no animator is admitted.

## r6 capture gaps (2026-12-12)

Every `shoot-frames.mjs` invocation generates a fresh engine-backed `demo-steer` run
and serves it to every fixture view, not only frame 11. This includes frame 17's
focused-owned tray collection and the 720/640 tray scenes. The item-14 witness uses
the same `fresh-demo-steer.mjs` generator/verifier and serves the same payload shape
from its separate local server; neither rig falls back to the stale tracked fixture.
`make-mock.py --steer-proof-only --proof-out DIR` runs the isolated `demo-steer`
transition in `RC11_GEN_ROOT`: hold the review gate, queue a steer to pending `tune`
at revision N, amend to N+1, then release the gate so the revised spawn bakes the cue.
It writes the exact event log, proof JSON, and current `_list_runs`/`_view(full=True)`
read model to capture output; no proof or run is imported from the tracked payload.
Before Chrome starts, the shared helper checks proof `engine_head` against current HEAD,
compares every actual engine file blob to HEAD and working bytes, hashes and counts the
retained event log, and matches each cited source event to its exact physical log line.
Each rig serves those validated bytes; manifests retain proof/log/payload paths and hashes.
The frame-11 guard still verifies queued → amended attempt/reconcile/reload → tune
start/bake order, revision advance, source-line receipts, and the painted Chrome ledger.
Frame 17 additionally requires the finished `demo-steer` row and its source-bound proof.
All captures remain synthetic (`actual_host: false`): this proves engine/read-model/render
behavior, not installed-app integration or a live session.

The older model-routing specimen is now `demo-model`; it stays separate from the fresh
`demo-steer` payload so model-routing shots cannot stand in for steering evidence.
Frames 17/18 retain the fixture limitations below.

Frame 17 records both branches of the fixture's GET `/settings` gate. The
positive full-frame screenshot must have literal `{tray:true}`, an expanded
tray, and displayed run ids matching the fixture's focused-session owner set.
The same browser lap navigates to `{tray:false}` and asserts the tray and rows
are absent. This is fixture execution, not a live settings endpoint.

Frame 18 runs the byte-identical shipped `desktop/plugin.js` directive renderer
inside fixture transcript chrome, with a clearly modeled composer root/input
slot and source-backed follow-up copy, but no editable input engine. It does
not establish installed-app integration.

## R11 lane-owned high-finding proof changes

Frame 04 expands the shipped GateModal's existing Context fold with fixture copy that is
explicitly mock-only. The fake REST handler counts the one in-process gate call and leaves
it pending; it is not an HTTP transport. The browser driver records `Network.requestWillBeSent`
and requires zero `/runs/*/gate` requests, zero HTTP POSTs, and zero non-loopback HTTP(S)
requests. Local asset and engine-proof GETs are expected and are not described as answer
requests. The manifest states the fixture limitation and does not claim an installed app.

Frame 06 sets the reference-specified synthetic seed requester on `held_gate.requester`;
the browser probe binds that source field to the visible toast heading and rejects the
owner/session fallback. The label is illustrative scenario copy, not a person identity.

Frame 14 omits the empty modeled composer mount because the authored empty scene has only
app bar, rail, and canvas. This is a fixture correction, not a host-composer claim.

Frame 23 selects `fleet=band640`, a named source-row cohort. Its Running/Finished labels
are read back from the shipped pane and checked against raw statuses in the exact fixture
response rows; no count label is injected. The default frame cohort is unchanged.

H6's prior-attempt callout is still not proven: the current engine capture yields one
queued receipt and an attempt-2 runner preamble, but no earlier node-attempt receipt to
attribute. The capture lane does not add a renderer field or fabricate history.

Provenance pinned by the driver itself (not reconstructed after): manifest
`head`, `capture_tree` (the `proof/capture` git tree at that head),
`plugin_sha256`, `browser.product`, and per-frame viewport/theme/motion.

## Not proven by this fixture

Motion (screenshots are stills; the motion sheet needs the live app), real keyboard
traversal, the app's own Tailwind build for the non-arbitrary utility classes the
shell re-declares in `shell.css` (the four Timeline classes — `.h-2`, `.px-1\.5`,
`.bg-transparent`, `.border-transparent` — are now witnessed painting at host values
by the item-16 lane captures, `t/timeline-item16/capture/`), and anything behind
host.navigate routing (the stub records the hash only).
