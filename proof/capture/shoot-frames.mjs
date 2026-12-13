// RC11 re-roll frame driver — renders the 27 FINALPACK frame counterparts.
//
// Why a second driver beside shoot.py: the frame states need per-frame
// viewport (640/720/792/1440/2560), light-context and prefers-reduced-motion
// EMULATION, and an in-page token probe recorded into the manifest BEFORE any
// screenshot — all CDP-only (old-headless --screenshot cannot emulate media
// and cannot answer getComputedStyle). Pattern follows probe-cdp.mjs: raw
// WebSocket CDP, no dependencies; Node >= 22 for global WebSocket.
//
//   node proof/capture/shoot-frames.mjs --out DIR [--only frame.png ...]
//   CHROME=/path/to/chrome node proof/capture/shoot-frames.mjs --out DIR
//
// Writes one PNG per staged frame + manifest.json (head, plugin sha256,
// browser version, token probe, one row per frame). A frame whose staging
// throws is recorded with shot:null and the reason — never faked.
import { spawn } from 'node:child_process'
import fs from 'node:fs'
import http from 'node:http'
import os from 'node:os'
import path from 'node:path'
import crypto from 'node:crypto'
import { TRAY_GEOM } from './tray-geom.mjs'
import { FRAME11_ENGINE_INPUTS } from './frame11-proof.mjs'
import { FRAME11_PAYLOAD_ROUTE, generateFreshDemoSteer } from './fresh-demo-steer.mjs'
import { DRAWER_MODE, drawerTrackLaw, nearestClearPx, occludedCards } from './ladder-laws.mjs'

const ROOT = process.cwd()
const OUT = (() => {
  const i = process.argv.indexOf('--out')
  if (i < 0 || !process.argv[i + 1]) throw new Error('usage: shoot-frames.mjs --out DIR')
  return path.resolve(process.argv[i + 1])
})()
const ONLY = (() => {
  const i = process.argv.indexOf('--only')
  if (i < 0) return null
  // --only takes every following arg up to the next --flag
  const names = []
  for (const a of process.argv.slice(i + 1)) { if (a.startsWith('--')) break; names.push(a) }
  return new Set(names)
})()
// r5:motion: `--set battle` shoots the round-5 BATTLE scenes instead of the 27
// FINALPACK counterparts (one manifest per lap, `set` names which table ran).
const SET = (() => {
  const i = process.argv.indexOf('--set')
  return i < 0 ? 'frames' : process.argv[i + 1]
})()
const CH = process.env.CHROME || '/opt/hermes/tools/chromium-1254/chrome-linux64/chrome'

// One row per FINALPACK target frame. `state` rides boot.mjs's ?state=
// contract; viewport/theme/motion mirror the frame spec (reskin/specs/*.md).
// Sheets that are not one UI state carry closest:true — the rendered state is
// the closest static truth, labelled in notes, never a composite lie.
const D = { w: 1440, h: 1000 }
export const FRAMES = [
  { frame: '01-fleet-dark.png', state: 'fleet', ...D, theme: 'dark', scrollbars: true,
    notes: 'fleet landing, dark: run-derived counts on the filter chips, held/interrupted/finished '
      + 'groups with a failed row, the held row answering inline, composer tray held collapsed '
      + '(CG-1/CG-2/CG-3/CG-4 fixture lap). est-1wyu9 [00] CLOSED at 64acaefc: tray_geom rows_painted 0 '
      + '\u2014 the tray is collapsed to its caption line plus the always-on pill strip, not the expanded '
      + 'three-row block the r5 frame carried. The deck\u2019s spec \u00a76 \u2018uncapped index truthfully '
      + 'cropped\u2019 clause is TARGET-ONLY: the deck has no composer dock, so it cannot be judged here.' },
  { frame: '02-fleet-light.png', state: 'fleet', ...D, theme: 'light', scrollbars: true,
    notes: 'same fleet state under the RC11 light host vars (theme=light fixture override)' },
  { frame: '03-gate-held.png', state: 'gate-held', run: 'demo-hold', ...D, theme: 'dark',
    notes: 'the held row Answer\u2026 control opens the gate modal OVER THE LANDING (no record '
      + 'navigation): question + enabled options, unanswered (CG-1)' },
  { frame: '04-gate-answering.png', state: 'gate-answering', run: 'demo-hold', ...D, theme: 'dark', hang: true, scene: 'answer-replay',
    notes: 'mock-only in-process pending answer replay: the real GateModal is opened and approved, Context is expanded, CDP proves no answer HTTP request and the local stub holds exactly one pending call; no execution adapter is connected' },
  { frame: '05-gate-answered-receipt.png', state: 'gate-answered', run: 'demo-hold', ...D, theme: 'dark',
    notes: 'approve answered through the held row\u2019s Answer\u2026 door over the landing: the door keeps its receipt in place (\u2713 Answered badge, receipt box, Next held) (CG-1, item 11)' },
  { frame: '06-toast.png', state: 'toast', run: 'demo-hold', ...D, theme: 'dark', scene: 'requester-toast',
    notes: 'fixture-only held arrival toast carries the explicitly seeded requester label, not the run owner/session fallback' },
  { frame: '07-toast-click-through.png', state: 'toast-clicked', run: 'demo-hold', ...D, theme: 'dark',
    notes: 'the arrival toast Answer clicked (CG-6): the door opens over the same landing on the UNANSWERED gate, the toast is consumed (zero toast px), the queue waits while the door is up' },
  { frame: '08-retry-before-inert.png', state: 'retry-before', run: 'demo-hold', ...D, theme: 'dark',
    notes: 'RC-11 BEFORE in a chat (r4): the docked pane under a failed census refetch (neutral read-failure line + 44px Retry read over the last-good rows), and the transcript cards — a valid id whose first read failed (Retry read live, retry availability unknown), a failed run (retry unavailable), a re-driven run (retry eligible), and the malformed directive (inert: no control at all) (CG-7). est-1wyu9 [06] CLOSED at 64acaefc: this IS the CG-7 product state — the read-failure line and 44px Retry read sit over last-good cards that keep their run identity, counts and age, and the malformed directive stays inert. The deck target\u2019s section-7 bench grid is TARGET-ONLY (O-2: ship what the operator sees) and must not be chased.' },
  { frame: '09-retry-after.png', state: 'retry-after', run: 'demo-hold', ...D, theme: 'dark',
    retryWitness: true,
    notes: 'RC-11 AFTER (r4): Retry read lands for demo-hold and the rail; demo-incident remains unreadable, so its valid-id card keeps the genuine unknown retry-capability copy. Both are read-only; no run/work retry is claimed.' },
  { frame: '10-fanstrip-24.png', state: 'fanstrip', run: 'demo-fan24-live', node: 'fan', ...D, theme: 'dark',
    notes: '::workflow directive card expanded in a 1132px content column, the wide fan as ONE mini card '
      + '(24-segment bar, one wire out) clicked open: the 6x4 arm grid in five tones (10 done, 2 failed, '
      + '6 running, 1 cancelled, 5 pending) with the cancelled arm picked (demo-fan24-live, CG-8)' },
  { frame: '11-steer-queued.png', state: 'panel', run: 'demo-steer', node: 'tune', ...D, theme: 'dark',
    scene: 'steer-history',
    notes: 'Capture-time `demo-steer` run uses the real engine with isolated fake children: attempt 1 consumes a source-bound steer under graph revision 2; a normal amend changes the graph and a second genuine attempt consumes a distinct current steer under revision 3. The manifest binds both attempts and every projected receipt to exact append-only event-log lines; Chrome paints only the current triad plus a separate prior-attempt attribution callout using the actual event ID and graph token.' },
  { frame: '12-budget-death.png', state: 'budge', run: 'demo-budge', ...D, theme: 'dark',
    notes: 'partial run closed at the budget cap, INERT \u00b7 budget badge. est-1wyu9 [13]: the product '
      + 'surface is the item-12 neutral ONE-ROW banner (cap / spent / never-launched count) \u2014 no rose '
      + 'tone, no prose columns, no bench rail. FINALPACK-images/12-budget-death.png is SUPERSEDED '
      + '(REVISIONS items 12/6, RunBudget is tokens-only): annotate that target, never chase it.' },
  { frame: '13-stale-runner.png', state: 'fleet', run: 'demo-stale', open: true, ...D, theme: 'dark',
    notes: 'interrupted run whose runner died mid-run (demo-stale selected; row lands in the Interrupted group)' },
  { frame: '14-empty.png', state: 'empty', ...D, theme: 'dark', scene: 'empty-census',
    notes: 'empty census fixture with the authored three-region composition: no modeled composer/dock mount. '
      + 'est-1wyu9 [14] CLOSED at 64acaefc: measured on the PNG \u2014 one header rule at y=33 spanning '
      + 'x=260..1439, rail + landing + empty ground, no bottom composer bar. [15] TARGET-ONLY: the deck\u2019s '
      + 'bench app bar spans the window with the rail below y=34; the fixture mounts no host app bar (the '
      + 'host owns row 1 \u2014 item 2 / RC-14 one-row header law), so a window-spanning rule is inexpressible here.' },
  { frame: '15-skeleton.png', state: 'skeleton', ...D, theme: 'dark',
    notes: 'cold mount: census pending — landing header Loading workflows… + census-unavailable line + ONE set of five empty plates; the docked rail keeps only its counting… line' },
  { frame: '16-sparse-canvas-fixed-12-at-2560.png', state: 'fleet', run: 'demo-sparse12', open: true, w: 2560, h: 1200, theme: 'dark',
    notes: '12-node graph at 2560 viewport (demo-sparse12), whole graph inside the band' },
  { frame: '17-tray-expanded.png', state: 'tray-expanded', run: 'demo-hold', ...D, theme: 'dark', scene: 'tray-gate', verifyTrayGate: true, reflowTo: [640, 900],
    notes: 'Full-frame fixture scene: GET /settings literal true enables the focused-chat owned-run collection; a second browser navigation proves tray=false hides it. The manifest labels this fixture evidence, not installed-app integration. reflowTo: SL-01 is the same-page 640x900 companion. '
      + 'est-1wyu9 [22]: the RUN row is a run-level handoff (item 14: name \u00b7 glyph status \u00b7 facts \u00b7 Open) '
      + 'and carries no model \u2014 a run whose nodes route differently would be overclaimed by one chip. The '
      + 'model rides the O-3 node summary one level down, the 44px chain pill: measured on the same head in '
      + 'r5-o3-tray-640 (plan \u2018served cedar-reviewer-5-2\u2019, tune \u2018serving meridian-reasoner-5-5\u2026\u2019, '
      + 'title \u2018configured local-demo/worker-next\u2019). This frame opens demo-hold, whose nodes carry no '
      + 'model/route, so the absence here is data-absence, not hidden data.' },
  { frame: '18-inchat-expanded.png', state: 'inchat-expanded', run: 'demo-hold', ...D, theme: 'dark', scene: 'inchat-composer',
    notes: 'Fixture renders the shipped plugin’s registered ::workflow cards in transcript context, a modeled composer-root/input slot with source-backed follow-up copy, and the owned-run collection below. Actual host composer/input integration remains unsupported because no app process is available. '
      + 'est-1wyu9 [23] TARGET-ONLY: the modeled composer carries data-fixture-modeled and its own placeholder '
      + '(\u2018Send a follow-up\u2019), never the host\u2019s source-exact string \u2014 with no app process the '
      + 'host placeholder and never-restyle behaviour cannot be witnessed (actual_host=false in scene_probe). '
      + 'What IS witnessed: the plugin collection docks beneath the composer divider, not over it.' },
  { frame: '19-lifecycle-gallery.png', state: 'fleet', run: 'demo-sparse12', open: true, ...D, theme: 'dark',
    notes: 'O-2 product record: visible status words and tones on the 12-node sweep and fleet rail. Not a bench gallery or a full status-token census.' },
  { frame: '20-ladder.png', state: 'panel', run: 'demo-hold', node: 'lanes', ...D, theme: 'dark', ladder: true,
    panelWidths: [640, 720, 792, 1440, 1800, 2560],
    notes: 'O-2 product record: selected lanes panel reflowed on the same run/page at 640, 720, 792, 1440, 1800 (the intermediate xwide column) and 2560px without forced scrolling; each width has a separate PNG and a measured tier, drawer mode, drawer track, canvas reserve and card-occlusion census (R7:169-177: wide is a 380px overlay the canvas reserves, xwide/xxwide are columns at R7\u2019s 420 floor / the exact 520 step; nothing may paint a card under the panel). The 1440 main shot also drives the real answer door: the sign card\u2019s Answer in detail control opens the modal, [data-gate-opt=approve] is pressed by pointer, one fixture POST {gate_id:sign, answer:approve} lands, the receipt takes focus and Back stays visible.' },
  { frame: '21-motion-budget.png', state: 'fleet', run: 'demo-hold', open: true, instrument: 'companion', debug: true, ...D, theme: 'dark',
    notes: 'O-1 product route: the held record under no-preference. motion_probe names the admitted wf-attention animation. The main shot does not scroll the header away (R4-4); instrument_text and the separately hashed instrument shot come from the same record. The timed glyph pair is r5-pulse-pair in --set battle. '
      + 'est-1wyu9 [30]: demo-hold\u2019s nodes carry no model/route in the fixture payload, so the cards\u2019 '
      + 'model absence here is data-absence (O-3: absent-if-unknown, never a fabricated model) \u2014 not '
      + 'hidden data. Model presence on the same head is measured on r5-o3-record-640/792 and in frame 22.' },
  { frame: '22-reduced-motion.png', state: 'fleet', run: 'demo-model', open: true, instrument: 'companion', debug: true, ...D, theme: 'dark', motion: 'reduce',
    notes: 'O-1 product route: the RUNNING model-routing specimen (demo-model) under prefers-reduced-motion: reduce emulation — matchMedia true, admitted classes resolve to none (motion_probe), header chrome intact (not scrolled); the debug instrument footer reads 0 active · 0 reserved · reduced true (system) in instrument_text and on the companion shot 22-reduced-motion.instrument.png: the calm render with identical words. '
      + 'est-1wyu9 [31]: the chips carry their qualifier and a readable short id \u2014 measured on this PNG as '
      + '\u2018served cedar-reviewer-5-2\u2019 (plan) and \u2018serving meridian-reasoner-5-5\u2026\u2019 (tune) \u2014 so '
      + 'no bare model string remains. The configured/served mismatch with the full id, provider and attempt is '
      + 'witnessed on the expanded detail chip in r5-o3-panel-1440 (same head): \u2018serving openrouter/anthropic/'
      + 'meridian-reasoner-5-5-20261201-preview-extended-context · openrouter · attempt 2 · configured local-demo/worker-next\u2019.' },
  { frame: '23-fleet-640.png', state: 'fleet', fleet: 'band640', scene: 'fleet-640-census', w: 640, h: 1024, theme: 'dark', scrollbars: true,
    notes: '640 landing on its named source-row cohort; the panel group labels are checked against counts derived from those same rows. '
      + 'est-1wyu9 [32] NON-BLOCKING: at 640 the rail (260) and the landing (380) both mount and both sit in '
      + 'the narrow tier, so the deck\u2019s tablet anatomy is not readable here; item 13 supersedes the '
      + '<900 arrow/ledger anatomy and the band law rides r5-band-640/720/792 (dark+light). Tray collapsed: '
      + 'scene_probe tray_expanded=false, tray_geom rows_painted 0. No plugin change.' },
  { frame: '24-fleet-720.png', state: 'fleet', w: 720, h: 1024, theme: 'dark', scrollbars: true,
    notes: 'responsive band at 720: compact tier — ledger as one 11px tabular value line, trailing ›, chips on one scroll line. '
      + 'est-1wyu9 [33] CLOSED at 64acaefc: the tray is COLLAPSED at 720 (tray_geom rows_painted 0, tray 46px at '
      + 'y=811 of the 432px content column), so the Finished group is no longer covered by an expanded tray; '
      + 'CG-2 collapse holds on every frame but the tray\u2019s own. Band law rides r5-band-720.' },
  { frame: '25-fleet-792.png', state: 'fleet', w: 792, h: 1024, theme: 'dark', scrollbars: true,
    notes: 'ding-width band at 792: compact tier at the dock width' },
  { frame: '26-graph-empty.png', state: 'fleet', run: 'demo-nograph', open: true, ...D, theme: 'dark',
    notes: 'record page for a run with no published graph: No graph yet' },
  { frame: 'fleet-filmstrip.png', state: 'fleet', w: 2400, h: 300, theme: 'dark', closest: true, chip: 'Running', tray: false,
    notes: 'CLOSEST STATIC STATE: the filmstrip is five frames of the running-row pulse; rendered as the fleet band at 2400x300 with the Running chip pressed (the subject rows of the strip), still. r5 filmstrip repair (VERDICT §4 delta 1, capture_gap): the band carries the settings-gated Run Tray at its DEFAULT-OFF SETTING (tray=off scene setting) — with the tray mounted the composer dock costs 171 px of this 300 px band and clips the 62 px two-baseline subject row at the dock line, while at the default the dock is the composer card + the always-on PillRail strip (117 px) and the row paints whole: status word, pulse glyph and vitals. The composer is never hidden and no scroll is forced; the tray-ON states remain frames 17/20/24/25.' }
]

// r5:motion — the round-5 BATTLE scenes (WORKLIST §5 round 5: saturated-
// allocator fleet with the debug instrument, a timed two-frame pulse pair,
// a keyboard-only flow to the first gate option, the 640/720/792/2560 band
// set and a light set). Product routes only (O-1/O-2): every scene is the
// landing, the record or the gate door the operator has — no bench page.
// `fleet: 'battle'` loads mock/battle.mjs (14 running rows against a 12-slot
// budget); the rest ride the frame census. A scene whose distinction the
// fixture cannot stage says so in `unsupported`, never with a stand-in.
const B = { fleet: 'battle', scrollbars: true }
export const BATTLE = [
  { frame: 'r5-alloc-saturated-landing.png', state: 'fleet', ...B, ...D, theme: 'dark',
    notes: 'battle census on the LANDING: 14 running rows ask the shared allocator for a glyph pulse each (rail + landing copies share one slot per run); glyph_census counts askers, pulsing and static — the cap (12) holds and the overflow renders its static truth' },
  { frame: 'r5-alloc-saturated-record.png', state: 'fleet', run: 'b5-ingest-alpha', open: true, ...B, ...D, theme: 'dark', debug: true, instrument: 'companion',
    notes: 'battle census with the first running row OPEN under ?wfdebug=1: the rail keeps the 14 running rows, the record adds two running node glyphs; the debug instrument states the saturated budget (12 active · … static · … spilled · cap 12) in instrument_text and on the companion shot; glyph_census is the DOM cross-check' },
  { frame: 'r5-pulse-pair.png', state: 'fleet', ...B, ...D, theme: 'dark', pair: 700,
    notes: 'TIMED TWO-FRAME PAIR (REVISIONS item 18 acceptance): shot A, then shot B 700 ms later on the same page, timed off the subject glyph\u2019s own animation clock so the pair straddles its step; pulse_pair.diff names every changed pixel and how many fall OUTSIDE the admitted glyph boxes (law: changed > 0, outside = 0)' },
  { frame: 'r5-pulse-pair-reduce.png', state: 'fleet', ...B, ...D, theme: 'dark', pair: 700, motion: 'reduce',
    notes: 'the same pair under prefers-reduced-motion: reduce — no admitted animation (motion_probe.anims empty), and the 700 ms pair must be pixel-identical (law: changed = 0)' },
  { frame: 'r5-keyboard-gate.png', state: 'fleet', w: 792, h: 1024, theme: 'dark', keys: 'gate',
    notes: 'KEYBOARD-ONLY flow at the 792px compact tier: real CDP Tab reaches the held row, `a` focuses it, two Tab stops reach the separate Answer control, Enter opens the door, and Tab stays in the focus trap at the first option with the focus ring visible' },
  ...[640, 720, 792, 2560].flatMap(w => ['dark', 'light'].map(theme => ({
    frame: `r5-band-${w}${theme === 'light' ? '-light' : ''}.png`, state: 'fleet', ...B, w, h: w === 2560 ? 1440 : 1024, theme,
    notes: `battle census landing at ${w}px, ${theme}: the band tier with 14 running rows, long/unicode names and one row of every other group`
  }))),
  { frame: 'r5-gate-held-light.png', state: 'gate-held', run: 'demo-hold', ...D, theme: 'light',
    notes: 'light set: the held row\u2019s Answer door over the landing, light context (frame 03\u2019s scene)' },
  { frame: 'r5-record-held-light.png', state: 'fleet', run: 'demo-hold', open: true, ...D, theme: 'light', debug: true, instrument: 'companion',
    notes: 'light set: the held record (frame 21\u2019s scene) in the light context — the held pull\u2019s animation-name under no-preference, the instrument on the companion shot' },
  { frame: 'r5-record-held-reduce.png', state: 'fleet', run: 'demo-hold', open: true, ...D, theme: 'dark', debug: true, motion: 'reduce', instrument: 'companion',
    notes: 'Same held product record as frame 21 with only prefers-reduced-motion changed. Checks that attention and glyph animations are absent without changing the fixture.' },
  ...[640, 792].map(w => ({ frame: `r5-o3-record-${w}.png`, state: 'record', run: 'demo-model', w, h: 900,
    theme: 'light', models: 'compact', notes: 'O-3: observed model beside readable node name and status at compact width' })),
  ...[640, 1440].map(w => ({ frame: `r5-o3-panel-${w}.png`, state: 'panel', run: 'demo-model', node: 'tune', w,
    h: w < 1000 ? 900 : 1000, theme: 'light', models: 'detail', notes: 'O-3: expanded retry shows the full served model, provider, and a different configured pin' })),
  { frame: 'r5-o3-fanstrip-1440.png', state: 'fanstrip', run: 'demo-fan24-live', node: 'fan', item: 13, ...D,
    theme: 'light', models: 'fan', notes: 'O-3: Evidence 14 shows its own retry route; frame 10 still picks the cancelled arm' },
  { frame: 'r5-o3-tray-640.png', state: 'tray-expanded', run: 'demo-model', w: 640, h: 900, reflowTo: [1440, 1000],
    theme: 'light', models: 'tray', notes: 'O-3: execution model in the 44px tray target. reflowTo: SL-01 — the same page resized to 1440 re-measures the dock witness (reflow with the column, both directions)' }
]

if (!['frames', 'battle'].includes(SET)) throw new Error('--set must be frames or battle, got ' + SET)
const TABLE = SET === 'battle' ? BATTLE : FRAMES
if (ONLY) {
  if (!ONLY.size) throw new Error('--only requires at least one frame name')
  const unknown = [...ONLY].filter(name => !TABLE.some(f => f.frame === name))
  if (unknown.length) throw new Error(`Unknown --only frame(s) in --set ${SET}: ${unknown.join(', ')}`)
}

const proofDir = path.join(OUT, `frame11-source-proof-${Date.now()}-${process.pid}`)
fs.mkdirSync(OUT, { recursive: true })
const freshDemoSteer = generateFreshDemoSteer({ repoRoot: ROOT, outDir: proofDir })
const frame11PayloadBytes = freshDemoSteer.payloadBytes
const frame11Verified = freshDemoSteer.verified
const frame11ProofMeta = freshDemoSteer.meta

const MIME = { '.html': 'text/html', '.mjs': 'text/javascript', '.js': 'text/javascript', '.css': 'text/css', '.png': 'image/png' }
const srv = http.createServer((req, res) => {
  const url = new URL(req.url, 'http://127.0.0.1')
  if (url.pathname === FRAME11_PAYLOAD_ROUTE && frame11PayloadBytes) {
    res.writeHead(200, { 'content-type': 'application/json', 'cache-control': 'no-store' })
    res.end(frame11PayloadBytes)
    return
  }
  const f = path.join(ROOT, decodeURIComponent(url.pathname))
  fs.readFile(f, (e, b) => e ? (res.writeHead(404), res.end()) : (res.writeHead(200, { 'content-type': MIME[path.extname(f)] || 'text/plain' }), res.end(b)))
})
await new Promise(r => srv.listen(0, '127.0.0.1', r))
const port = srv.address().port

// r4:tone (measured collision): with a fixed 9333 two lanes shooting at once
// share ONE Chrome — the second instance cannot bind, its driver drives the
// first one's tab, and both lanes photograph each other's pixels.
// r5:motion (ROUND-4 §6 pack/harness 3): the port is EPHEMERAL by default —
// Chrome binds port 0 and announces the one it got on stderr, so concurrent
// lanes can never share a browser. CDP_PORT still pins one when asked.
const CDP_PORT = process.env.CDP_PORT || '0'
// r5:tray (SL-01 lane): the browser runs on an EPHEMERAL isolated profile —
// the proof must never read or write a user's real Chrome state, and a lane
// that shares a profile inherits its cache/flags (measured: layout-neutral,
// state-not). The dir is named in the manifest so the lap is re-runnable.
const PROFILE = fs.mkdtempSync(path.join(os.tmpdir(), 'wf-shoot-'))
const chrome = spawn(CH, ['--headless', '--no-sandbox', '--disable-gpu', '--disable-dev-shm-usage',
  '--force-device-scale-factor=1', `--user-data-dir=${PROFILE}`,
  `--remote-debugging-port=${CDP_PORT}`, '--window-size=1440,1000', 'about:blank'])
const browserWs = await new Promise((resolve, reject) => {
  let buf = ''
  const t = setTimeout(() => reject(new Error('chrome never announced its DevTools endpoint')), 15000)
  chrome.stderr.on('data', d => {
    buf += d
    const m = /DevTools listening on (ws:\/\/\S+)/.exec(buf)
    if (m) { clearTimeout(t); resolve(m[1]) }
  })
  chrome.on('exit', c => reject(new Error('chrome exited before DevTools came up: ' + c)))
})
const cdpPort = new URL(browserWs).port
const targets = await (await fetch(`http://127.0.0.1:${cdpPort}/json`)).json()
const page = targets.find(t => t.type === 'page')
const ws = new WebSocket(page.webSocketDebuggerUrl)
await new Promise(r => { ws.onopen = r })
let id = 0
const pend = new Map()
const protocolEvents = []
const send = (m, p = {}) => new Promise((res, rej) => { const i = ++id; pend.set(i, res); ws.send(JSON.stringify({ id: i, method: m, params: p })) })
ws.onmessage = e => {
  const o = JSON.parse(e.data)
  if (o.method) protocolEvents.push(o)
  if (o.id && pend.has(o.id)) { pend.get(o.id)(o.result); pend.delete(o.id) }
}
await send('Network.enable')
const evalJson = async expr => {
  const out = await send('Runtime.evaluate', { expression: expr, returnByValue: true })
  if (out.exceptionDetails) throw new Error('probe threw: ' + JSON.stringify(out.exceptionDetails.exception?.description || out.exceptionDetails.text))
  return out.result?.value
}

const PROBE = `(() => {
  const root = document.querySelector('.wf-rc11-root')
  const cs = root ? getComputedStyle(root) : null
  const pick = n => cs ? (cs.getPropertyValue(n) || '').trim() : null
  const ruleCount = s => { try { return s.cssRules.length } catch (e) { return 'ERR:' + e.name } }
  const sheets = [...document.styleSheets].map(s => ({
    tag: s.ownerNode && s.ownerNode.tagName || null,
    id: s.ownerNode && s.ownerNode.id || null,
    dataHref: s.ownerNode && s.ownerNode.dataset && s.ownerNode.dataset.href || null,
    href: s.href, rules: ruleCount(s) }))
  const pluginSheets = [...document.querySelectorAll('style[data-plugin]')].map(el => ({
    dataHref: el.dataset.href || null, hasHrefAttr: el.hasAttribute('href'), rules: ruleCount(el.sheet) }))
  const toasts = [...document.querySelectorAll('.wf-fixture-toast')].map(t => t.textContent.slice(0, 160))
  // RC11 round 1: the acceptance line is measurable, so the manifest carries
  // the measurements — selection chrome (item 9/S4: the active chip is a slate
  // plate, never an accent border) and the fleet geometry per container tier
  // (item 1/2/13: row pitch, first-row offset, CAPS labels on one line box).
  const lineBoxes = el => {
    const rg = document.createRange(); rg.selectNodeContents(el)
    return rg.getClientRects().length
  }
  const painted = el => {
    if (!el) return false
    const r = el.getBoundingClientRect()
    if (r.width <= 0 || r.height <= 0) return false
    // Ancestor visibility, not just self: a text node under a tier-hidden
    // header reports its own box but is never on the pixels.
    for (let n = el; n; n = n.parentElement) if (getComputedStyle(n).display === 'none') return false
    return true
  }
  const chips = [...document.querySelectorAll('.wf-fleet-pills button')].map(b => {
    const s = getComputedStyle(b)
    return { text: (b.textContent || '').trim().slice(0, 18), pressed: b.getAttribute('aria-pressed'),
      bg: s.backgroundColor, border: s.borderTopColor, opacity: s.opacity }
  })
  // The accent (#5883f6 = rgb(88,131,246)) may not paint a selection border
  // anywhere on the pane (RC-04). String compare, so the probe carries no
  // regex escapes through the template-literal layer.
  const flat = s => String(s || '').split(' ').join('')
  const isAccent = c => { const t = flat(c); return t === 'rgb(88,131,246)' || t.indexOf('rgba(88,131,246,') === 0 }
  // Only elements that PAINT a border count: with border:none the computed
  // border-color resolves to currentColor, and a status word would read as an
  // accent border that is not one.
  const accentBorders = [...document.querySelectorAll('.wf-rc11-root *')]
    .filter(e => {
      const s = getComputedStyle(e)
      const w = px => px && px !== '0px'
      return (w(s.borderTopWidth) && isAccent(s.borderTopColor)) || (w(s.borderBottomWidth) && isAccent(s.borderBottomColor))
    })
    .map(e => (e.className || '').toString().slice(0, 40))
  const fleet = [...document.querySelectorAll('[data-wf-width]')].map(r0 => {
    const rows = [...r0.querySelectorAll('.wf-fleet-row')].filter(painted)
    const labels = [...r0.querySelectorAll('.wf-fleet-ledger-label')].filter(painted)
    // Type floor, measured per NAMED surface rather than by walking the whole
    // tree: the acceptance's rail law is about the words the pane paints, and a
    // text walk also collects the tier-hidden nodes it just excluded.
    const sizeOf = sel => [...new Set([...r0.querySelectorAll(sel)].filter(painted)
      .map(e => Math.round(parseFloat(getComputedStyle(e).fontSize))).filter(Number.isFinite))]
    const sizes = {
      head: sizeOf('.wf-fleet-head span'), chips: sizeOf('.wf-fleet-pills button'),
      search: sizeOf('.wf-fleet-search'), bands: sizeOf('.wf-fleet-band'),
      count: sizeOf('.wf-fleet-count'), match: sizeOf('.wf-fleet-match'),
      titles: sizeOf('.wf-fleet-title'), facts: sizeOf('.wf-fleet-fact'),
      ask: sizeOf('.wf-fleet-ask button')
    }
    return {
      tier: r0.getAttribute('data-wf-width'), x: Math.round(r0.getBoundingClientRect().x),
      width: Math.round(r0.getBoundingClientRect().width),
      rowCount: rows.length,
      rowHeights: rows.map(e => Math.round(e.getBoundingClientRect().height)),
      firstRowY: rows.length ? Math.round(rows[0].getBoundingClientRect().y - r0.getBoundingClientRect().y) : null,
      firstBandY: (() => { const b = [...r0.querySelectorAll('.wf-fleet-band')].filter(painted)[0]
        return b ? Math.round(b.getBoundingClientRect().y - r0.getBoundingClientRect().y) : null })(),
      groupBands: [...r0.querySelectorAll('.wf-fleet-band')].filter(painted)
        .map(e => (e.innerText || '').replace(/\\s+/g, ' ').trim()),
      ledgerLabelLineBoxes: labels.length ? [...new Set(labels.map(lineBoxes))] : [],
      paintedTypeSizes: sizes,
      scrollFade: (() => { const l = r0.querySelector('.wf-fleet-list'); if (!l) return null
        const s = getComputedStyle(l); return { mask: s.maskImage !== 'none' || s.webkitMaskImage !== 'none', overflowY: s.overflowY } })()
    }
  })
  const admitted = ['wf-attention', 'wf-pulse-fresh', 'wf-pulse-quiet', 'wf-route-draw', 'wf-settle-failed', 'wf-settle-done', 'wf-collection-fold']
  const anims = {}
  for (const c of admitted) {
    const els = document.querySelectorAll('.' + c)
    if (els.length) anims[c] = getComputedStyle(els[0]).animationName
  }
  // CG-11 (RC-19): 'none' is ambiguous — reduce suppresses an effect, and a
  // shorthand the parser rejected never existed at all. Read the sheet the same
  // pass the browser compiled: what each admitted class DECLARES, and which
  // @keyframes names survived parsing. 'declared with no parsed keyframe' is
  // the mangled-shorthand signature; 'computed none, keyframe present' is
  // simply a reduced render. Since RC-19 the admitted CSS lives INSIDE the
  // reduced-motion guard, so the walk descends grouped rules — a flat scan
  // reads the guard as an empty sheet and reports dropped rules that exist.
  const declared = {}, keyframes = []
  const walkRules = rules => {
    for (const rule of rules || []) {
      if (rule.type === CSSRule.KEYFRAMES_RULE) { keyframes.push(rule.name); continue }
      // Style rules expose a (usually empty) cssRules list in modern CSSOM —
      // test the leaf shape FIRST or every declaration is skipped into it.
      // Longhands of a var()-substituted shorthand are not exposed by CSSOM
      // (getPropertyValue('animation-name') reads ''), so the declared fact
      // comes from the shorthand serialisation, which carries the name first.
      if (rule.selectorText && rule.style) {
        const nm = rule.style.getPropertyValue('animation-name') || rule.style.getPropertyValue('animation')
        if (nm) for (const c of admitted) if (rule.selectorText.indexOf('.' + c) >= 0) declared[c] = nm
      } else if (rule.cssRules) { walkRules(rule.cssRules) }
    }
  }
  for (const sh of document.styleSheets) {
    let rules = null
    try { rules = sh.cssRules } catch { continue }
    walkRules(rules)
  }
  return JSON.stringify({ pluginRootFound: !!root,
    wf_canvas: pick('--wf-canvas'), wf_recessed: pick('--wf-recessed'), wf_hairline: pick('--wf-hairline'),
    reduced: !!(globalThis.matchMedia && globalThis.matchMedia('(prefers-reduced-motion: reduce)').matches),
    anims, declared, keyframes,
    styleSheetCount: sheets.length, sheets, pluginSheets, toasts,
    selection: { chips, accentBorders }, fleet })
})()`

const MODEL_PROBE = `(() => {
  const models = [...document.querySelectorAll('[data-model]')].flatMap(e => {
    const r = e.getBoundingClientRect()
    if (!r.width || !r.height || r.bottom <= 0 || r.top >= innerHeight || r.right <= 0 || r.left >= innerWidth) return []
    const tray = e.closest('.wf-tray-node')
    return [{ kind: e.dataset.model, text: e.innerText, title: e.title, width: Math.round(r.width),
      context: (e.closest('[data-graph-pill], .wf-node-strip') || e.parentElement).innerText,
      tray: tray ? { text: tray.innerText, label: tray.getAttribute('aria-label'),
        height: tray.getBoundingClientRect().height } : null }]
  })
  const arms = [...document.querySelectorAll('.wf-fan-grid [role="option"]')]
  // The capture JSX stub uses a presence attribute for true, absent for false.
  return JSON.stringify({ models, picked: arms.find(e => e.hasAttribute('aria-selected'))?.innerText || null,
    arms: arms.slice(12, 16).map(e => ({ text: e.innerText, model: e.querySelector('[data-model]')?.innerText || null })) })
})()`
const RETRY_PROBE = `(() => {
  const unknown = document.querySelector('[aria-label="workflow demo-incident: read failed"]')
  const restored = [...document.querySelectorAll('.wf-dcard')]
    .find(e => (e.innerText || '').includes('Read restored just now'))
  const unknownText = unknown ? (unknown.innerText || '').replace(/\\s+/g, ' ').trim() : ''
  const restoredText = restored ? (restored.innerText || '').replace(/\\s+/g, ' ').trim() : ''
  const readReceipt = [...document.querySelectorAll('.wf-readok')]
    .map(e => (e.innerText || '').replace(/\\s+/g, ' ').trim())
  return JSON.stringify({
    unknown_card_present: !!unknown,
    unknown_card_label: unknown?.getAttribute('aria-label') || null,
    unknown_text: unknownText,
    unknown_retry_read_button: [...(unknown?.querySelectorAll('button') || [])]
      .some(b => (b.textContent || '').trim() === 'Retry read'),
    restored_text: restoredText,
    census_read_receipts: readReceipt
  })
})()`
const FAN_PROBE = `(() => {
  const arms = [...document.querySelectorAll('.wf-fan-grid [role="option"]')]
  const counts = {}
  for (const arm of arms) {
    const status = arm.dataset.fanSt || 'missing'
    counts[status] = (counts[status] || 0) + 1
  }
  const picked = arms.flatMap((arm, index) => arm.hasAttribute('aria-selected')
    ? [{ index, status: arm.dataset.fanSt || 'missing', text: (arm.innerText || '').trim() }]
    : [])
  return JSON.stringify({ total: arms.length, counts, picked })
})()`

// Scene-identity receipt for the three r6 capture gaps. All ids and settings
// below are fixture inputs; the page deliberately reports that it is not the
// installed application host.
const SCENE_PROBE = `(() => {
  const fx = window.__fxEvidence || {}
  const input = document.querySelector('.fx-composer-input')
  const gate = document.querySelector('[data-wf-modal="gate"]')
  const head = document.querySelector('[title="Toggle the running-workflow tray"]')
  const owned = (fx.runOwners || []).filter(r => r.ownerSessionId === fx.focus?.sessionId).map(r => r.id).sort()
  const visible = [...document.querySelectorAll('[data-tray-row]')]
    .map(r => r.getAttribute('data-tray-row')).filter(Boolean).sort()
  return JSON.stringify({
    fixture_kind: fx.kind || null,
    actual_host: fx.actualHost === true,
    fleet_source: fx.fleetSource || null,
    focus_session_id: fx.focus?.sessionId || null,
    settings_reads: fx.settingsReads || [],
    gate_requesters: fx.gateRequesters || [],
    toast_texts: [...document.querySelectorAll('[data-wf-toast]')]
      .map(e => (e.innerText || '').replace(/\\s+/g, ' ').trim()),
    focused_owned_run_ids: owned,
    visible_tray_run_ids: visible,
    tray_present: !!document.querySelector('.wf-tray'),
    tray_header_found: !!head,
    // The fixture renderer omits false-valued aria-expanded props; painted
    // collection rows are the browser-measured expansion receipt.
    tray_expanded: visible.length > 0,
    directive_cards: document.querySelectorAll('.wf-dcard-root').length,
    composer: {
      dock: !!document.querySelector('.fx-composer-dock'),
      surface: !!document.querySelector('.fx-composer-surface'),
      input: !!input,
      slot: input?.getAttribute('data-slot') || null,
      placeholder: input?.getAttribute('data-placeholder') || null,
      placeholder_painted: input ? getComputedStyle(input, '::before').content : null,
      ownership: fx.composer?.ownership || null,
      input_engine: fx.composer?.inputEngine ?? null
    },
    census: fx.census || null,
    answering: fx.answering ? {
      ...fx.answering,
      context: gate?.querySelector('.wf-gate-ctx')?.innerText?.trim() || null,
      modal_text: gate?.innerText?.replace(/\\s+/g, ' ').trim() || null,
      pending_control: (() => {
        const b = gate?.querySelector('.wf-gate-cta')
        return b ? { text: (b.innerText || '').trim(), disabled: b.disabled,
          aria_disabled: b.getAttribute('aria-disabled') } : null
      })(),
      option_count: gate?.querySelectorAll('[data-gate-opt]')?.length || 0
    } : null,
    steer: fx.steerEvidence || null,
    demo_steer_status: fx.demoSteerStatus || null,
    demo_steer_proof: fx.demoSteerProof || null
  })
})()`
const STEER_LEDGER_PROBE = `(() => {
  const drawer = document.querySelector('.wf-rec-drawer')
  const painted = el => {
    if (!el) return false
    const r = el.getBoundingClientRect()
    if (!r.width || !r.height || r.bottom <= 0 || r.top >= innerHeight || r.right <= 0 || r.left >= innerWidth) return false
    for (let n = el; n; n = n.parentElement) if (getComputedStyle(n).display === 'none') return false
    return true
  }
  const normalize = s => String(s || '').replace(/\\s+/g, ' ').trim()
  const rows = drawer ? [...drawer.querySelectorAll('.wf-steer:not(.is-head)')]
    .filter(painted).map(e => normalize(e.innerText)) : []
  const attributions = drawer ? [...drawer.querySelectorAll('.wf-steer-attribution')]
    .filter(painted).map(e => normalize(e.innerText)) : []
  return JSON.stringify({ drawer_found: !!drawer, rows, attributions,
    ledger_text: drawer ? normalize(drawer.innerText).slice(0, 2400) : null })
})()`

// ---- head + plugin identity + browser ------------------------------------------
const head = (await import('node:child_process')).execSync('git rev-parse HEAD', { cwd: ROOT }).toString().trim()
// The capture-tree pin (RC11 p1 identity law): the fixture that RAN must be
// named by its tree at the head, not just by the head. Recovered post-hoc at
// the prior lap; pinned at the source from here.
const captureTree = (await import('node:child_process')).execSync('git rev-parse HEAD:proof/capture', { cwd: ROOT }).toString().trim()
const pluginSha = crypto.createHash('sha256').update(fs.readFileSync(path.join(ROOT, 'desktop/plugin.js'))).digest('hex')
const ver = await send('Browser.getVersion')

// ---- token probe BEFORE any screenshot (state=fleet, plain mount) ----------------
const probeUrl = `http://127.0.0.1:${port}/proof/capture/index.html?state=fleet&run=demo-hold`
await send('Emulation.setDeviceMetricsOverride', { width: 1440, height: 1000, deviceScaleFactor: 1, mobile: false })
await send('Emulation.setEmulatedMedia', { features: [{ name: 'prefers-color-scheme', value: 'dark' }, { name: 'prefers-reduced-motion', value: 'no-preference' }] })
await send('Page.navigate', { url: probeUrl })
let readyState = null
for (let i = 0; i < 60; i++) {
  readyState = await evalJson('window.__fxReady || null')
  if (readyState) break
  await new Promise(r => setTimeout(r, 150))
}
const tokenProbe = JSON.parse(await evalJson(PROBE))
tokenProbe.mount_ready = readyState || 'TIMEOUT'
tokenProbe.probe_url = probeUrl.replace(`${port}`, 'PORT')
const tokensLive = !!(tokenProbe.pluginRootFound && tokenProbe.wf_canvas && tokenProbe.wf_recessed &&
  tokenProbe.wf_hairline && tokenProbe.pluginSheets.some(s => typeof s.rules === 'number' && s.rules > 0 && !s.hasHrefAttr))

// ---- frame loop -------------------------------------------------------------------
// r5:motion helpers. Every number below is read from the page or the PNG
// bytes the same pass wrote — the manifest never carries an argued value.
const sleep = ms => new Promise(r => setTimeout(r, ms))
const evalAsync = async expr => {
  const out = await send('Runtime.evaluate', { expression: expr, returnByValue: true, awaitPromise: true })
  if (out.exceptionDetails) throw new Error('probe threw: ' + JSON.stringify(out.exceptionDetails.exception?.description || out.exceptionDetails.text))
  return out.result?.value
}
const shotTo = async file => {
  const shot = await send('Page.captureScreenshot', { format: 'png' })
  fs.writeFileSync(file, Buffer.from(shot.data, 'base64'))
  if (fs.statSync(file).size < 1000) throw new Error('screenshot too small: ' + path.basename(file))
  return { file, sha256: crypto.createHash('sha256').update(fs.readFileSync(file)).digest('hex'), b64: shot.data }
}
const companionName = (frame, tag) => frame.replace(/\.png$/, `.${tag}.png`)
// Shared page-side predicates (no regex: the template-literal layer would eat
// the escapes — the PROBE's own rule).
const PAGE_LIB = `const painted = el => { const r = el.getBoundingClientRect(); if (r.width <= 0 || r.height <= 0) return false; for (let n = el; n; n = n.parentElement) if (getComputedStyle(n).display === 'none') return false; return true };
  const inView = el => { const r = el.getBoundingClientRect(); return r.bottom > 0 && r.top < innerHeight && r.right > 0 && r.left < innerWidth };
  const isPulse = el => el.classList.contains('wf-pulse-fresh') || el.classList.contains('wf-pulse-quiet');`
// The allocator cross-check: who ASKS for a running-glyph pulse on the fleet
// (rail + landing copies of a run share ONE slot, so the unit is the run),
// who got one, and what the debug instrument says the budget holds.
const GLYPHS = `(() => { ${PAGE_LIB}
  const running = [...document.querySelectorAll('.wf-fleet-glyph')].filter(e => (e.textContent || '').trim() === '\u203a')
  const runOf = e => { const r = e.closest('[data-row-key]'); return r ? r.getAttribute('data-row-key') : null }
  const runs = new Set(running.map(runOf).filter(Boolean))
  const pulsingRuns = new Set(running.filter(isPulse).map(runOf).filter(Boolean))
  const containers = {}
  for (const g of running) {
    const root = g.closest('[data-wf-width]')
    const k = root ? root.getAttribute('data-wf-width') + '@x' + Math.round(root.getBoundingClientRect().x) : 'none'
    const c = containers[k] || (containers[k] = { glyphs: 0, pulsing: 0, painted_in_view: 0 })
    c.glyphs++; if (isPulse(g)) c.pulsing++; if (painted(g) && inView(g)) c.painted_in_view++
  }
  const pulses = [...document.querySelectorAll('.wf-pulse-fresh, .wf-pulse-quiet')]
  return JSON.stringify({
    fleet_running_runs: runs.size, fleet_running_runs_pulsing: pulsingRuns.size,
    fleet_running_runs_static: runs.size - pulsingRuns.size,
    fleet_static_runs: [...runs].filter(r => !pulsingRuns.has(r)),
    containers,
    pulse_elements: pulses.length, pulse_elements_painted: pulses.filter(painted).length,
    pulse_fresh: document.querySelectorAll('.wf-pulse-fresh').length, pulse_quiet: document.querySelectorAll('.wf-pulse-quiet').length,
    attention_elements: document.querySelectorAll('.wf-attention').length,
    instrument_lines: [...document.querySelectorAll('.wf-instrument-line')].filter(painted).map(e => (e.textContent || '').trim())
  })
})()`
const GLYPH_RECTS = `(() => { ${PAGE_LIB}
  return JSON.stringify([...document.querySelectorAll('.wf-pulse-fresh, .wf-pulse-quiet')].filter(e => painted(e) && inView(e))
    .map(e => { const r = e.getBoundingClientRect(); return { x: Math.floor(r.x), y: Math.floor(r.y), w: Math.ceil(r.width), h: Math.ceil(r.height) } }))
})()`
// The pair's clock: the FIRST in-view admitted glyph's own CSS animation
// (Web Animations view of it) — its period, and where in the period it is.
const SUBJECT = `(() => { ${PAGE_LIB}
  const e = [...document.querySelectorAll('.wf-pulse-fresh, .wf-pulse-quiet')].find(x => painted(x) && inView(x))
  if (!e) return 'null'
  const an = e.getAnimations()[0]
  if (!an) return JSON.stringify({ cls: e.className, animation: null })
  const ct = an.effect.getComputedTiming(), delay = Number(an.effect.getTiming().delay) || 0, dur = Number(ct.duration)
  const r = e.getBoundingClientRect()
  return JSON.stringify({ cls: e.className, animationName: an.animationName, duration: dur, delay,
    phase: Math.round((((Number(ct.localTime) - delay) % dur) + dur) % dur), opacity: getComputedStyle(e).opacity,
    rect: { x: Math.round(r.x), y: Math.round(r.y), w: Math.round(r.width), h: Math.round(r.height) } })
})()`
const diffExpr = (a, b, rects) => `(async () => {
  const load = s => new Promise((res, rej) => { const im = new Image(); im.onload = () => res(im); im.onerror = () => rej(new Error('png decode')); im.src = 'data:image/png;base64,' + s })
  const [A, B] = await Promise.all([load(${JSON.stringify(a)}), load(${JSON.stringify(b)})])
  const w = A.naturalWidth, h = A.naturalHeight
  const px = im => { const c = new OffscreenCanvas(w, h); const x = c.getContext('2d'); x.drawImage(im, 0, 0); return x.getImageData(0, 0, w, h).data }
  const da = px(A), db = px(B)
  const rects = ${JSON.stringify(rects)}
  const PAD = 2
  const inGlyph = (x, y) => rects.some(r => x >= r.x - PAD && x < r.x + r.w + PAD && y >= r.y - PAD && y < r.y + r.h + PAD)
  const grow = (bb, x, y) => bb ? { x0: Math.min(bb.x0, x), y0: Math.min(bb.y0, y), x1: Math.max(bb.x1, x), y1: Math.max(bb.y1, y) } : { x0: x, y0: y, x1: x, y1: y }
  const differs = i => da[i] !== db[i] || da[i + 1] !== db[i + 1] || da[i + 2] !== db[i + 2]
  let changed = 0, outside = 0, bbox = null, outsideBbox = null
  const touched = new Set()
  for (let y = 0; y < h; y++) for (let x = 0; x < w; x++) {
    if (!differs((y * w + x) * 4)) continue
    changed++; bbox = grow(bbox, x, y)
    const k = rects.findIndex(r => x >= r.x - PAD && x < r.x + r.w + PAD && y >= r.y - PAD && y < r.y + r.h + PAD)
    if (k < 0) { outside++; outsideBbox = grow(outsideBbox, x, y) } else touched.add(k)
  }
  return JSON.stringify({ w, h, changed, bbox, outside, outside_bbox: outsideBbox, glyph_boxes: rects.length, glyph_boxes_changed: touched.size, pad_px: PAD })
})()`
async function pulsePair (f, mainFile) {
  const s0 = JSON.parse(await evalJson(SUBJECT))
  // Aim shot A at (period/2 - gap/2): A and B then straddle the step at the
  // middle of the subject's period (wf-pulse is steps(1,end) at 50%).
  let waited = 0
  if (s0 && s0.duration > 0) {
    const target = s0.duration / 2 - f.pair / 2
    waited = Math.round(((target - s0.phase) % s0.duration + s0.duration) % s0.duration)
    await sleep(waited)
  }
  const rectsA = JSON.parse(await evalJson(GLYPH_RECTS))
  const subjA = JSON.parse(await evalJson(SUBJECT))
  const tA = Date.now()
  const A = await shotTo(mainFile)
  await sleep(Math.max(0, f.pair - (Date.now() - tA)))
  const subjB = JSON.parse(await evalJson(SUBJECT))
  const tB = Date.now()
  const Bshot = await shotTo(path.join(OUT, companionName(f.frame, 'b')))
  const rectsB = JSON.parse(await evalJson(GLYPH_RECTS))
  const seen = new Set()
  const rects = [...rectsA, ...rectsB].filter(r => { const k = `${r.x},${r.y},${r.w},${r.h}`; if (seen.has(k)) return false; seen.add(k); return true })
  const diff = JSON.parse(await evalAsync(diffExpr(A.b64, Bshot.b64, rects)))
  const animated = !!(s0 && s0.duration > 0)
  return {
    A, B: Bshot,
    record: {
      gap_ms_requested: f.pair, gap_ms_measured: tB - tA, waited_ms_for_phase: waited,
      subject_before: s0, subject_at_A: subjA, subject_at_B: subjB,
      diff,
      law: animated ? 'changed > 0 and outside = 0 (only admitted glyph boxes move)' : 'changed = 0 (nothing animates)',
      law_met: animated ? (diff.changed > 0 && diff.outside === 0) : diff.changed === 0
    }
  }
}
// Real key events (CDP Input → Blink's own keyboard path: default actions,
// :focus-visible heuristics and the door's onKeyDown all run as for a human).
const KEYS = { Tab: 9, Enter: 13, a: 65 }
const press = async k => {
  const base = { key: k, code: k === 'a' ? 'KeyA' : k, windowsVirtualKeyCode: KEYS[k], nativeVirtualKeyCode: KEYS[k] }
  const text = k === 'Enter' ? { text: String.fromCharCode(13), unmodifiedText: String.fromCharCode(13) }
    : k === 'a' ? { text: 'a', unmodifiedText: 'a' } : {}
  await send('Input.dispatchKeyEvent', { type: 'keyDown', ...base, ...text })
  await send('Input.dispatchKeyEvent', { type: 'keyUp', ...base })
  await sleep(40)
}
const ACTIVE = `(() => {
  const a = document.activeElement
  if (!a || a === document.body) return JSON.stringify({ tag: a ? a.tagName : null })
  const door = a.closest('[data-wf-modal="gate"]')
  const row = a.closest('.wf-fleet-row')
  const answerVisible = row && [...row.querySelectorAll('.wf-fleet-ask, .wf-fleet-opts button')]
    .some(c => { const b = c.getBoundingClientRect(); return getComputedStyle(c).display !== 'none' && b.width > 0 && b.height > 0 })
  const s = getComputedStyle(a), r = a.getBoundingClientRect()
  return JSON.stringify({ tag: a.tagName, text: (a.textContent || '').trim().slice(0, 48),
    rowTitle: row?.querySelector('.wf-fleet-title')?.textContent?.trim() || null, answerVisible: !!answerVisible,
    aria: a.getAttribute('aria-label'), gateOpt: a.hasAttribute('data-gate-opt'), dataKey: a.getAttribute('data-key'), inDoor: !!door,
    firstOpt: !!door && a === door.querySelector('[data-gate-opt]'),
    focusVisible: a.matches(':focus-visible'), outline: s.outlineStyle + ' ' + s.outlineWidth + ' ' + s.outlineColor + ' offset ' + s.outlineOffset,
    boxShadow: s.boxShadow, rect: { x: Math.round(r.x), y: Math.round(r.y), w: Math.round(r.width), h: Math.round(r.height) } })
})()`
const brief = a => ({ tag: a.tag, text: (a.text || a.aria || '').slice(0, 28), door: a.inDoor || undefined })
async function keyboardGate () {
  const stop = async () => JSON.parse(await evalJson(ACTIVE))
  const toDoor = []
  let a = null
  let tabsToRailRow = 0
  // First focus the docked rail, whose narrow held row has no visible answer
  // action. Its local `a` handler must not steal focus onto that dead-end row.
  for (let i = 0; i < 160; i++) {
    await press('Tab')
    a = await stop(); toDoor.push(brief(a)); tabsToRailRow++
    if (!a.inDoor && a.rowTitle && !a.answerVisible) break
  }
  if (!a || !a.rowTitle || a.answerVisible) {
    return { ok: false, reason: 'Tab never reached a non-answerable narrow rail row', tabs_to_rail_row: tabsToRailRow, trail_to_answer: toDoor }
  }
  const railTitle = a.rowTitle
  await press('a')
  const afterRailA = await stop()
  if (afterRailA.rowTitle !== railTitle || afterRailA.answerVisible) {
    return { ok: false, reason: 'a hijacked focus in the narrow rail', rail_shortcut_focus: afterRailA, trail_to_answer: toDoor }
  }
  toDoor.push({ ...brief(afterRailA), shortcut: 'a-in-nonactionable-rail', ignored: true })

  // Continue real Tab traversal until the main compact list row whose Answer
  // button is visibly painted; A is scoped to that component's list only.
  let tabsToActionRow = 0
  for (let i = 0; i < 160; i++) {
    await press('Tab')
    a = await stop(); toDoor.push(brief(a)); tabsToActionRow++
    if (!a.inDoor && a.rowTitle && a.answerVisible) break
  }
  if (!a || !a.rowTitle || !a.answerVisible) {
    return { ok: false, reason: 'Tab never reached a row with a visible answer surface', tabs_to_action_row: tabsToActionRow, trail_to_answer: toDoor }
  }
  await press('a')
  const shortcutFocus = await stop()
  toDoor.push({ ...brief(shortcutFocus), shortcut: 'a-in-answerable-list' })
  if (!shortcutFocus.rowTitle || !shortcutFocus.answerVisible || !shortcutFocus.focusVisible || !shortcutFocus.rowTitle.includes('Isolated review workflow')) {
    return { ok: false, reason: 'a did not focus the first held answer row', shortcut_a_focus: shortcutFocus, trail_to_answer: toDoor }
  }
  let tabsFromRow = 0
  for (let i = 0; i < 2; i++) {
    await press('Tab')
    a = await stop(); toDoor.push(brief(a)); tabsFromRow++
  }
  if (!a || !/^Answer/.test(a.text || '') || a.inDoor) {
    return { ok: false, reason: 'two Tab presses from A-focused row did not reach Answer…',
      tabs_from_row: tabsFromRow, active: a, trail_to_answer: toDoor }
  }
  const atAnswer = a
  await press('Enter')
  await sleep(400)
  const afterEnter = await stop()
  const doorOpen = await evalJson(`!!document.querySelector('[data-wf-modal="gate"]')`)
  const inDoorTrail = []
  let leftDoor = false, final = null
  for (let i = 0; i < 24; i++) {
    await press('Tab')
    const s = await stop(); inDoorTrail.push(brief(s))
    if (!s.inDoor) leftDoor = true
    if (s.firstOpt) { final = s; break }
  }
  return {
    ok: !!(doorOpen && final && final.firstOpt && !leftDoor),
    tabs_to_answer: tabsToRailRow + tabsToActionRow + tabsFromRow,
    tabs_to_rail_row: tabsToRailRow, a_in_rail_ignored: true, tabs_to_action_row: tabsToActionRow,
    shortcut_a_focus: shortcutFocus, tabs_from_row: tabsFromRow,
    trail_to_answer: toDoor, answer_control: atAnswer,
    enter_opened_door: doorOpen, focus_after_enter: afterEnter,
    door_tabs_to_first_option: inDoorTrail.length, door_trail: inDoorTrail, focus_left_door: leftDoor,
    first_option: final
  }
}
const INSTR = `(() => { ${PAGE_LIB}
  const el = [...document.querySelectorAll('.wf-instrument')].find(painted)
  if (!el) return 'null'
  const r = el.getBoundingClientRect()
  return JSON.stringify({ text: (el.textContent || '').trim().slice(0, 240), y: Math.round(r.y), inView: r.y >= 0 && r.bottom <= innerHeight })
})()`
const RECORD_TOP = `(() => {
  const back = document.querySelector('.fx-page button[aria-label="Back"]')
  if (!back) return null
  // est-iryzk r5:gate-focus: this probe used to zero every ancestor scrollTop
  // before measuring — the shipped answer receipt claimed focus on mount and
  // dragged the record down, and the driver hid it (the comment said so).
  // The claim is transition-owned now, so the still is captured at the
  // position the page actually opened at: scroll is only READ, never forced.
  const r = back.getBoundingClientRect()
  return { y: Math.round(r.top), visible: r.width > 0 && r.top >= 0 && r.bottom <= innerHeight }
})()`
// est-iryzk r5:gate-focus — the 20-ladder still is judged WITH its interaction
// and geometry, and with no forced scroll anywhere: focus ownership, scroll
// positions (read, never written), row geometry against the graph viewport,
// drawer placement and the saved receipts are all read back and asserted
// before the exposure lands.
//
// R7:169-177 geometry: the wide drawer is a 380px OVERLAY that sits INSIDE the
// canvas plate, so "the drawer intersects the canvas box" is the shipped law.
// The probe therefore reports the painted CARD boxes and the canvas reserve,
// and ladder-laws.mjs rules on occlusion — never on box intersection.
const LADDER_PROBE = `(() => {
  const graph = document.querySelector('.wf-rec-canvas')
  const gr = graph.getBoundingClientRect()
  const cam = graph.querySelector('[style*="translate"]')
  const body = document.querySelector('.wf-rec-body')
  const drawer = document.querySelector('.wf-rec-drawer')
  const dr = drawer && drawer.getBoundingClientRect()
  const box = r => ({ x: Math.round(r.left), y: Math.round(r.top), w: Math.round(r.width), h: Math.round(r.height) })
  const rows = {}, cards = []
  for (const n of document.querySelectorAll('[data-node]')) {
    const r = n.getBoundingClientRect()
    const k = n.getAttribute('data-node')
    rows[k] = { x: Math.round(r.x), y: Math.round(r.y), w: Math.round(r.width), h: Math.round(r.height),
      in_graph_viewport: r.bottom > gr.y && r.top < gr.bottom && r.right > gr.x && r.left < gr.right }
    cards.push({ node: k, box: box(r) })
  }
  const a = document.activeElement
  const scrollables = []
  for (let n = a === document.body ? document.documentElement : a; n; n = n.parentElement) {
    const s = getComputedStyle(n)
    if (s.overflowY === 'auto' || s.overflowY === 'scroll') {
      scrollables.push({ cls: String(n.className).split(' ').slice(0, 3).join(' '), scrollTop: n.scrollTop })
    }
  }
  return JSON.stringify({
    viewport: { w: innerWidth, h: innerHeight },
    tier: body ? body.getAttribute('data-wf-width') : null,
    drawer_mode: body ? body.getAttribute('data-wf-drawer') : null,
    active_tag: a ? a.tagName : null,
    active_gate_receipt: a && a.closest ? (a.closest('[data-gate-receipt]')?.getAttribute('data-gate-receipt') ?? null) : null,
    cam_transform: cam ? cam.style.transform : null,
    scrollables, rows, cards,
    canvas: box(gr),
    canvas_reserve_px: graph ? Math.round(parseFloat(getComputedStyle(graph).paddingRight) || 0) : null,
    drawer: dr ? box(dr) : null,
    receipts: [...document.querySelectorAll('[data-gate-receipt]')].map(e => e.getAttribute('data-gate-receipt')),
    toasts: [...document.querySelectorAll('.wf-fixture-toast')].map(t => (t.textContent || '').trim().slice(0, 170))
  })
})()`
// The answer door the card tier opens (plugin :3861-3883 sets the ask; the
// record's GateModal paints it): the probe reads the dialog, its question,
// every declared option with its ANNOUNCED label and painted box, and the
// in-place receipt after an answer.
const LADDER_DOOR = `(() => {
  const door = document.querySelector('[data-wf-modal="gate"]')
  const box = el => { if (!el) return null; const r = el.getBoundingClientRect(); return { x: Math.round(r.x), y: Math.round(r.y), w: Math.round(r.width), h: Math.round(r.height) } }
  const norm = s => String(s || '').replace(/\\s+/g, ' ').trim()
  const receipt = door && door.querySelector('[data-gate-receipt]')
  const a = document.activeElement
  return JSON.stringify({
    present: !!door,
    role: door ? door.getAttribute('role') : null,
    // A true boolean attribute renders as '' in the fixture's micro-React
    // (stubs/react.mjs:134 — HTML boolean-attribute semantics), so presence is
    // normalised to 'true' rather than read as a string payload.
    aria_modal: door && door.hasAttribute('aria-modal') ? (door.getAttribute('aria-modal') || 'true') : null,
    question: door ? norm(door.querySelector('.wf-gate-q')?.textContent) : null,
    options: door ? [...door.querySelectorAll('[data-gate-opt]')].map(e => ({ opt: e.getAttribute('data-gate-opt'), label: norm(e.textContent), box: box(e), disabled: !!e.disabled })) : [],
    receipt: receipt ? { target: receipt.getAttribute('data-gate-receipt'), focused: a === receipt, tab: receipt.tabIndex, text: norm(receipt.textContent).slice(0, 260) } : null
  })
})()`
const PANEL_LAYOUT_PROBE = `(() => {
  const body = document.querySelector('.wf-rec-body')
  const canvas = document.querySelector('.wf-rec-canvas')
  const drawer = document.querySelector('.wf-rec-drawer')
  const strip = document.querySelector('.wf-node-strip')
  const panel = strip && strip.parentElement
  const box = el => {
    if (!el) return null
    const r = el.getBoundingClientRect()
    return { x: Math.round(r.x), y: Math.round(r.y), right: Math.round(r.right),
      bottom: Math.round(r.bottom), width: Math.round(r.width), height: Math.round(r.height) }
  }
  const sr = strip && strip.getBoundingClientRect()
  const active = document.activeElement
  const scrollables = []
  for (let n = panel; n; n = n.parentElement) {
    const s = getComputedStyle(n)
    if (s.overflowY === 'auto' || s.overflowY === 'scroll')
      scrollables.push({ className: String(n.className).split(' ').slice(0, 4).join(' '), scrollTop: n.scrollTop })
  }
  const placement = drawer ? 'drawer-column'
    : panel?.closest('.wf-rec-canvas') ? 'canvas-stack' : 'missing'
  // R7:169-177 — the width sweep rules on CARD occlusion, not on canvas-box
  // intersection: the wide overlay lives inside the plate by design.
  const cards = [...document.querySelectorAll('[data-node]')].map(n => {
    const r = n.getBoundingClientRect()
    return { node: n.getAttribute('data-node'),
      box: { x: Math.round(r.left), y: Math.round(r.top), w: Math.round(r.width), h: Math.round(r.height) } }
  })
  return JSON.stringify({
    viewport: { width: innerWidth, height: innerHeight },
    tier: body?.getAttribute('data-wf-width') || null,
    drawer_mode: body?.getAttribute('data-wf-drawer') || null,
    placement,
    selected_node: strip?.querySelector('.wf-card-name')?.innerText?.trim() || null,
    panel_present: !!panel,
    panel_rect: box(panel),
    panel_header_rect: box(strip),
    panel_header_in_view: !!(sr && sr.width > 0 && sr.height > 0 && sr.top >= 0 && sr.bottom <= innerHeight && sr.left >= 0 && sr.right <= innerWidth),
    panel_top_in_view: !!(sr && sr.width > 0 && sr.height > 0 && sr.bottom > 0 && sr.top < innerHeight && sr.right > 0 && sr.left < innerWidth),
    canvas_rect: box(canvas),
    canvas_padding_right: canvas ? Math.round(parseFloat(getComputedStyle(canvas).paddingRight) || 0) : null,
    drawer_rect: box(drawer),
    cards,
    active_tag: active?.tagName || null,
    scrollables
  })
})()`
async function ladderScene() {
  const fail = m => { throw new Error('ladder: ' + m) }
  // A real pointer press through CDP at the control's own centre, after the
  // hit-test proves the point lands inside it: a synthetic .click() answers
  // even when the control is covered, which is the one thing this ladder is
  // here to rule out.
  const pointerClick = async sel => {
    const loc = await evalJson(`(() => {
      const e = document.querySelector(${JSON.stringify(sel)})
      if (!e) return null
      const b = e.getBoundingClientRect()
      const x = b.x + b.width / 2, y = b.y + b.height / 2
      const hit = document.elementFromPoint(x, y)
      return { x, y, hit: hit ? hit.tagName : null, ok: !!hit && (e === hit || e.contains(hit)) }
    })()`)
    if (!loc || !loc.ok) return loc
    for (const type of ['mousePressed', 'mouseReleased']) {
      await send('Input.dispatchMouseEvent', { type, x: loc.x, y: loc.y, button: 'left', clickCount: 1 })
    }
    await sleep(480)
    return loc
  }
  const fixturePosts = async () => JSON.parse(await evalAsync(
    `(async () => { window.__fxSdk = window.__fxSdk || await import('./stubs/sdk.mjs'); return JSON.stringify(window.__fxSdk.backend.posts || []) })()`))
  const g = JSON.parse(await evalJson(LADDER_PROBE))
  if (g.active_tag !== 'BODY') fail(`open focus owner is ${g.active_tag}/${g.active_gate_receipt} — a settled receipt took focus on mount`)
  if (g.cam_transform !== 'translate(0px, 0px) scale(1)') fail('camera moved: ' + g.cam_transform)
  if (g.scrollables.some(s => s.scrollTop !== 0)) fail('open scroll nonzero: ' + JSON.stringify(g.scrollables))
  // R7:169-177 — at this frame's width the drawer is an OVERLAY painted over
  // the plate's empty right band, so "inside the canvas box" is the law, not a
  // defect. What must hold is the cure: the canvas reserves the drawer's exact
  // width, and no painted CARD is under the panel. The retired
  // `drawer_overlaps_canvas` check failed the shipped geometry itself.
  const trackLaw = drawerTrackLaw(g.tier, { mode: g.drawer_mode, track: g.drawer ? g.drawer.w : null, canvasReserve: g.canvas_reserve_px })
  if (!trackLaw.ok) fail(trackLaw.reason)
  const occluded = occludedCards(g.cards, g.drawer)
  if (occluded.length) fail('cards painted under the drawer: ' + JSON.stringify(occluded))
  const clear = nearestClearPx(g.cards, g.drawer)
  if (!(clear > 0)) fail(`nearest card is ${clear}px from the drawer edge`)
  const need = ['plan', 'lanes', 'lanes.0', 'lanes.1', 'lanes.2', 'lanes.3', 'lanes.4', 'lanes.5']
  const clipped = need.filter(k => !g.rows[k] || !g.rows[k].in_graph_viewport)
  if (clipped.length) fail('clipped above/behind the graph viewport: ' + clipped.join(','))
  // The interaction: OPEN the held sign gate from its card control, then pick
  // the ANNOUNCED approve option in the door that opens. The retired selector
  // matched textContent === 'approve' on the OPEN page; the card tier paints
  // 'Answer in detail ▸' and the door labels its options 'Approve', so that
  // match could never fire and the answer was never driven.
  const postsBefore = (await fixturePosts()).length
  const opened = await pointerClick('[data-gate-detail="sign"]')
  if (!opened) fail('no Answer in detail control painted on the held sign card')
  if (!opened.ok) fail(`sign door control hit-test landed on ${opened.hit}`)
  const door = JSON.parse(await evalJson(LADDER_DOOR))
  if (!door.present) fail('the sign gate door did not open from the card control')
  if (door.role !== 'dialog' || door.aria_modal !== 'true') fail(`door is ${door.role}/aria-modal=${door.aria_modal}, expected a modal dialog`)
  if (!door.question) fail('the open door paints no question')
  const approve = door.options.find(o => o.opt === 'approve')
  if (!approve) fail('door paints no [data-gate-opt=approve]: ' + JSON.stringify(door.options.map(o => o.opt)))
  if (approve.disabled) fail('the approve option is disabled on a held gate')
  if (approve.label !== 'Approve') fail(`approve option is labelled ${JSON.stringify(approve.label)} — the announced label is 'Approve'`)
  const picked = await pointerClick('[data-wf-modal="gate"] [data-gate-opt="approve"]')
  if (!picked || !picked.ok) fail('approve option is not pointer-reachable: ' + JSON.stringify(picked))
  await sleep(240)
  const posts = (await fixturePosts()).slice(postsBefore)
  if (posts.length !== 1) fail(`expected exactly one fixture POST for the answer, saw ${posts.length}: ${JSON.stringify(posts)}`)
  const post = posts[0]
  if (post.path !== '/runs/demo-hold/gate' || post.body?.gate_id !== 'sign' || post.body?.answer !== 'approve') {
    fail('the answer did not release the sign gate: ' + JSON.stringify(post))
  }
  const after = JSON.parse(await evalJson(LADDER_PROBE))
  if (!after.receipts.includes('ship')) fail('seeded ship receipt vanished')
  if (!after.receipts.includes('sign')) fail('answered sign gate rendered no receipt')
  if (!after.toasts.some(t => /Answer saved · Approve/.test(t))) fail('no save toast: ' + JSON.stringify(after.toasts))
  if (after.active_gate_receipt !== 'sign') fail(`answer transition did not focus the new receipt (active ${after.active_tag}/${after.active_gate_receipt})`)
  const answered = JSON.parse(await evalJson(LADDER_DOOR))
  if (!answered.receipt || answered.receipt.target !== 'sign' || !answered.receipt.focused) {
    fail('the door did not focus its own sign receipt: ' + JSON.stringify(answered.receipt))
  }
  const occludedAfter = occludedCards(after.cards, after.drawer)
  if (occludedAfter.length) fail('the answered state paints cards under the drawer: ' + JSON.stringify(occludedAfter))
  const back = await evalJson(RECORD_TOP)
  if (!back || !back.visible) fail('back button not visible without forced scroll')
  return {
    at_open: { viewport: g.viewport, tier: g.tier, drawer_mode: g.drawer_mode, drawer: g.drawer,
      canvas: g.canvas, canvas_reserve_px: g.canvas_reserve_px, drawer_track_law: trackLaw.reason,
      occluded, nearest_clear_px: clear, rows: g.rows },
    door, answered, posts,
    after_answer: { receipts: after.receipts, toasts: after.toasts, active_gate_receipt: after.active_gate_receipt,
      occluded: occludedAfter },
    back_button: back
  }
}
fs.mkdirSync(OUT, { recursive: true })
const rows = []
const manifestBody = () => ({
  set: SET,
  head,
  capture_tree: captureTree,
  plugin_sha256: pluginSha,
  browser: { product: ver.product, userAgent: ver.userAgent },
  cdp: { port: Number(cdpPort), ephemeral: CDP_PORT === '0' },
  chrome_profile: PROFILE,
  tokens_live: tokensLive,
  token_probe: tokenProbe,
  frame11_source_proof: frame11ProofMeta,
  frames: rows
})
// ROUND-2 §0 cure: the manifest is flushed after EVERY frame (atomic
// tmp+rename), so a lap that dies halfway still names every PNG it wrote.
const writeManifest = () => {
  const tmp = path.join(OUT, 'manifest.json.tmp')
  fs.writeFileSync(tmp, JSON.stringify(manifestBody(), null, 1))
  fs.renameSync(tmp, path.join(OUT, 'manifest.json'))
}
for (const f of TABLE) {
  if (ONLY && !ONLY.has(f.frame)) continue
  if (f.unsupported) {
    rows.push({
      frame: f.frame, shot: null, shot_sha256: null, state: f.state, viewport: { w: f.w, h: f.h },
      theme: f.theme, motion: f.motion || 'no-preference', closest: !!f.closest,
      unsupported: f.unsupported, browser_product: ver.product, notes: f.notes || ''
    })
    writeManifest()
    console.log('skip ' + f.frame + '  (unsupported)')
    continue
  }
  const qs = new URLSearchParams({ state: f.state })
  if (f.run) qs.set('run', f.run)
  // RC11 re-roll (cause 1): landing-owned fleet frames pass NO selection; a
  // record-on-purpose frame opts in with open: true.
  if (f.open) qs.set('open', '1')
  if (f.node) qs.set('node', f.node)
  if (f.item != null) qs.set('item', String(f.item))
  if (f.theme === 'light') qs.set('theme', 'light')
  if (f.hang) qs.set('hang', '1')
  // RC11 r5:filmstrip — a row may opt OUT of the settings-gated Run Tray
  // (tray: false) to capture the product's default-off setting; boot.mjs
  // answers GET /settings accordingly. The composer card and the always-on
  // PillRail strip stay mounted either way (no hidden composer, no forced
  // scroll, viewport unchanged).
  if (f.tray === false) qs.set('tray', 'off')
  // r4:motion (frames 21/22, O-1): the budget line is debug chrome (item 15),
  // so the two motion frames light it the way an operator would — ?wfdebug=1.
  if (f.debug) qs.set('wfdebug', '1')
  if (f.fleet) qs.set('fleet', f.fleet)
  const url = `http://127.0.0.1:${port}/proof/capture/index.html?${qs}`
  await send('Emulation.setDeviceMetricsOverride', { width: f.w, height: f.h, deviceScaleFactor: 1, mobile: false })
  await send('Emulation.setEmulatedMedia', { features: [
    { name: 'prefers-color-scheme', value: f.theme },
    { name: 'prefers-reduced-motion', value: f.motion || 'no-preference' }
  ] })
  // CG-13 (r4:tone): scrollbars hide PER FRAME. The --hide-scrollbars process
  // flag cannot be undone by this call (measured: flag + hidden:false paints
  // nothing), so the flag is gone and every frame states its own choice —
  // unflagged frames keep today's hidden pixels, `scrollbars` frames show the
  // plugin's styled thumb.
  await send('Emulation.setScrollbarsHidden', { hidden: !f.scrollbars })
  const networkStart = protocolEvents.length
  await send('Page.navigate', { url })
  let ready = null, probe = null, err = null, png = null, instrumentScrolled = null, shotSha = null
  // r5:tray (SL-01): the dock witness and the same-page resize leg.
  let trayGeom = null, reflow = null, sceneProbe = null, settingsGateProbe = null
  // r5:motion: per-scene evidence (all null unless the row asks for it).
  let instrumentText = null, recordHeader = null, glyphCensus = null, pulseRecord = null, keyboard = null, models = null, ladder = null, fanProbe = null, steerDom = null
  let retryProbe = null, panelWidths = null
  const companions = []
  try {
    for (let i = 0; i < 60 && !ready; i++) {
      ready = await evalJson('window.__fxReady || null')
      if (!ready) await new Promise(r => setTimeout(r, 150))
    }
    if (!ready) throw new Error('fixture never reached __fxReady (staging control missing?)')
    // The record surface mounts asynchronously AFTER the ladder's row-click
    // (query promise + reconcile hop); probing at the ready instant raced it
    // and reported an empty DOM (frame 21 read anims={} on a canvas the very
    // next round-trip photographed full). The measured settle for the demo
    // payloads is under 3 s; 1.2 s is safely past the mount and keeps the
    // whole lap honest. One settle beat aligns the probe with the screenshot.
    await new Promise(r => setTimeout(r, 1200))
    // Frames flagged `instrument` document the canvas motion instrument,
    // whose footer row sits below the fold of a record taller than its
    // column. `instrument: true` (legacy) scrolls the PAINTED copy into view
    // before the shot. r5:motion (ROUND-4 R4-4): that scroll moves the OUTER
    // page column (the record body overflows it under the composer band —
    // measured at 113e6cbb: column 882 px, content 1001 px, instrument y976),
    // so the header chrome left the frame. `instrument: 'companion'` keeps the
    // frame unscrolled (header + canvas as the operator opens it), records the
    // instrument's words from the same page, and photographs the scrolled
    // instrument as a SECOND, separately hashed shot — never a crop or splice.
    if (f.instrument === true) {
      instrumentScrolled = await evalJson(`(() => { const els = [...document.querySelectorAll('.wf-instrument')]; const el = els.find(e => { const b = e.getBoundingClientRect(); return b.width > 0 && b.height > 0 }); if (!el) return null; el.scrollIntoView({ block: 'end' }); const r = el.getBoundingClientRect(); return { y: Math.round(r.y), inView: r.y >= 0 && r.bottom <= window.innerHeight, text: (el.textContent || '').trim().slice(0, 240) } })()`)
      await new Promise(r => setTimeout(r, 150))
    }
    // r4:tone (filmstrip): a frame flagged `chip` presses that landing filter
    // chip first — the filmstrip's subject is the RUNNING rows, not the held
    // band that otherwise owns a 300px strip.
    if (f.chip) {
      // Every pane carries its own chip row (the rail's is hidden at this
      // width), so press the chip in EACH — pressing only the first match
      // filtered the rail and left the landing on All.
      await evalJson(`(() => { const bs = [...document.querySelectorAll('.wf-fleet-pills button')].filter(e => (e.textContent || '').startsWith(${JSON.stringify(f.chip)} + ' ')); bs.forEach(b => b.click()); return JSON.stringify(bs.length) })()`)
      await new Promise(r => setTimeout(r, 300))
    }
    // r5:motion: the keyboard-only flow runs BEFORE the probe and the shot —
    // the frame is the state the keys left behind.
    if (f.keys === 'gate') {
      keyboard = await keyboardGate()
      if (!keyboard.ok) throw new Error('keyboard witness failed: ' + JSON.stringify(keyboard))
    }
    // Frame 20's O-2 witness reflows the SAME selected-node record at each
    // authored width before its interaction; viewport and scroll are never
    // forced to reveal the panel. Each width gets its own measured PNG.
    if (Array.isArray(f.panelWidths)) {
      panelWidths = []
      const heightFor = { 640: 1024, 720: 1024, 792: 1024, 1440: 1000, 1800: 1100, 2560: 1200 }
      const expectedTier = { 640: 'narrow', 720: 'compact', 792: 'compact', 1440: 'wide', 1800: 'xwide', 2560: 'xxwide' }
      for (const width of f.panelWidths) {
        const height = heightFor[width] || f.h
        await send('Emulation.setDeviceMetricsOverride', { width, height, deviceScaleFactor: 1, mobile: false })
        await sleep(400)
        const layout = JSON.parse(await evalJson(PANEL_LAYOUT_PROBE))
        // R7:169-177 — wide OVERLAYS (380px track, the canvas reserves it),
        // xwide/xxwide are columns (R7's 420 floor / the exact 520 step at
        // >=2200), narrow/compact stack the panel under the canvas. 1800 is the
        // INTERMEDIATE column regime (1500-2199): the ladder measures it rather
        // than skipping from 1440 to 2560. No tier may paint a card under the
        // panel — card occlusion, never canvas-box intersection.
        const tier = expectedTier[width]
        const mode = DRAWER_MODE[tier]
        const track = layout.drawer_rect ? layout.drawer_rect.width : null
        const trackLaw = drawerTrackLaw(layout.tier, { mode: layout.drawer_mode, track, canvasReserve: layout.canvas_padding_right })
        const occluded = occludedCards(layout.cards, layout.drawer_rect)
        const checks = {
          selected_node: layout.selected_node === f.node,
          tier_matches_width: layout.tier === tier,
          drawer_placement_matches_tier: layout.drawer_mode === mode &&
            layout.placement === (mode === 'stack' ? 'canvas-stack' : 'drawer-column'),
          drawer_track_matches_law: trackLaw.ok,
          zero_card_occlusion: occluded.length === 0,
          selected_panel_inside_viewport: !!layout.panel_rect &&
            layout.panel_rect.x >= 0 && layout.panel_rect.y >= 0 &&
            layout.panel_rect.right <= width && layout.panel_rect.bottom <= height,
          no_forced_scroll: layout.scrollables.every(s => s.scrollTop === 0)
        }
        const image = path.join(OUT, f.frame.replace(/\.png$/, `.width-${width}.png`))
        const capturedPanel = await shotTo(image)
        panelWidths.push({ width, height, expected_tier: tier, expected_drawer_mode: mode, layout,
          drawer_track_px: track, drawer_track_law: trackLaw.reason, canvas_reserve_px: layout.canvas_padding_right,
          occluded_cards: occluded, checks,
          all_checks_met: Object.values(checks).every(Boolean), shot: image, shot_sha256: capturedPanel.sha256 })
        companions.push({ role: 'selected-panel-width', viewport: { w: width, h: height },
          shot: image, shot_sha256: capturedPanel.sha256 })
      }
      await send('Emulation.setDeviceMetricsOverride', { width: f.w, height: f.h, deviceScaleFactor: 1, mobile: false })
      await sleep(400)
    }
    // est-iryzk r5:gate-focus: the ladder assertions (and its answer
    // interaction) run before the probe and the shot — the frame is the
    // state the interaction left behind, at the position the page opened at.
    if (f.ladder) ladder = await ladderScene()
    if (f.instrument === 'companion') {
      recordHeader = await evalJson(RECORD_TOP)
      if (!recordHeader?.visible) throw new Error('instrument scene: record header not visible before main shot')
      instrumentText = JSON.parse(await evalJson(INSTR))
    }
    probe = JSON.parse(await evalJson(PROBE))
    if (f.retryWitness) {
      retryProbe = JSON.parse(await evalJson(RETRY_PROBE))
      if (!retryProbe.unknown_card_present ||
          retryProbe.unknown_card_label !== 'workflow demo-incident: read failed' ||
          !retryProbe.unknown_text.includes('Retry availability unknown') ||
          !retryProbe.unknown_text.includes('a failure alone is not permission') ||
          !retryProbe.unknown_retry_read_button ||
          !retryProbe.restored_text.includes('Read restored just now') ||
          !retryProbe.restored_text.includes('no work was retried')) {
        throw new Error('frame 09 lacks a live unknown capability card beside the read-only retry receipt: ' + JSON.stringify(retryProbe))
      }
    }
    if (f.frame === '10-fanstrip-24.png') {
      fanProbe = JSON.parse(await evalJson(FAN_PROBE))
      const sixLive = fanProbe.total === 24 && fanProbe.counts.done === 10 && fanProbe.counts.failed === 2 &&
        fanProbe.counts.running === 6 && fanProbe.counts.cancelled === 1 && fanProbe.counts.pending === 5 &&
        fanProbe.picked.length === 1 && fanProbe.picked[0].index === 18 &&
        fanProbe.picked[0].status === 'cancelled' && fanProbe.picked[0].text.includes('Evidence 19')
      if (!sixLive) throw new Error('frame 10 fan census/pick mismatch: ' + JSON.stringify(fanProbe))
    }
    trayGeom = JSON.parse(await evalJson(TRAY_GEOM))
    if (f.scene) {
      sceneProbe = JSON.parse(await evalJson(SCENE_PROBE))
      if (sceneProbe.fixture_kind !== 'RC11 synthetic capture fixture' || sceneProbe.actual_host) {
        throw new Error('scene probe did not identify fixture-only evidence')
      }
      const sameIds = (a, b) => JSON.stringify(a) === JSON.stringify(b)
      const matchesActiveTray = probe => probe.demo_steer_status === 'done' &&
        sameIds(probe.focused_owned_run_ids, ['demo-budge', 'demo-hold', 'demo-model', 'demo-steer']) &&
        sameIds(probe.visible_tray_run_ids, probe.focused_owned_run_ids.filter(id => id !== 'demo-steer'))
      if (f.scene === 'requester-toast') {
        const source = sceneProbe.gate_requesters.find(row => row.runId === f.run)
        const requester = source?.requester || null
        const toast = sceneProbe.toast_texts.find(text => requester && text.includes(`◇ Held · ${requester}`))
        if (requester !== 'isolated review workflow' || !toast || toast.includes('@chat:demo-hold-owner')) {
          throw new Error('frame 06 toast lacks its declared synthetic seed requester: ' +
            JSON.stringify({ requester, toast_texts: sceneProbe.toast_texts }))
        }
        sceneProbe.status = 'fixture_pass'
        sceneProbe.requester_binding = {
          source: 'fixture response runs[].held_gate.requester',
          requester, toast_text: toast
        }
        sceneProbe.actual_host_status = 'unsupported; synthetic requester label only'
      } else if (f.scene === 'answer-replay') {
        const answer = sceneProbe.answering || {}
        const context = answer.context || ''
        const requests = protocolEvents.slice(networkStart)
          .filter(event => event.method === 'Network.requestWillBeSent')
          .map(event => {
            const u = new URL(event.params.request.url)
            return { method: event.params.request.method, origin: u.origin, protocol: u.protocol,
              hostname: u.hostname, pathname: u.pathname }
          })
        const answerRouteRequests = requests.filter(request => request.pathname.startsWith('/runs/') && request.pathname.endsWith('/gate'))
        const httpPosts = requests.filter(request => request.method === 'POST')
        const nonLoopback = requests.filter(request => ['http:', 'https:'].includes(request.protocol) &&
          !['127.0.0.1', 'localhost'].includes(request.hostname))
        const pendingControl = answer.pending_control || {}
        const pendingVisible = pendingControl.disabled === true && pendingControl.aria_disabled !== null &&
          (pendingControl.text || '').includes('Saving') &&
          (pendingControl.text || '').includes('duplicate clicks ignored') && answer.option_count === 0 &&
          (answer.modal_text || '').includes('duplicate clicks ignored')
        if (sceneProbe.fixture_kind !== 'RC11 synthetic capture fixture' || sceneProbe.actual_host ||
            answer.mode !== 'mock-only in-process pending replay' || answer.mock_post_calls !== 1 || !answer.pending ||
            !context.includes('No execution adapter is connected') ||
            !context.includes('mock-only replay of the pending answer state') ||
            !context.includes('no answer network request is sent') || !pendingVisible ||
            answerRouteRequests.length !== 0 || httpPosts.length !== 0 || nonLoopback.length !== 0) {
          throw new Error('frame 04 lacks truthful in-process replay proof or made an answer network request: ' +
            JSON.stringify({ answer, answerRouteRequests, httpPosts, nonLoopback }))
        }
        sceneProbe.answering.network = {
          requests,
          answer_route_requests: answerRouteRequests.length,
          http_post_requests: httpPosts.length,
          non_loopback_requests: nonLoopback.length
        }
        sceneProbe.answering.no_answer_network_request = true
        sceneProbe.status = 'fixture_pass'
        sceneProbe.actual_host_status = 'unsupported; mock-only fixture with no execution adapter'
      } else if (f.scene === 'empty-census') {
        if (sceneProbe.composer.dock || sceneProbe.composer.surface) {
          throw new Error('frame 14 still mounts a modeled composer in the empty three-region scene')
        }
        sceneProbe.status = 'fixture_pass'
        sceneProbe.actual_host_status = 'unsupported; fixture shell only'
      } else if (f.scene === 'fleet-640-census') {
        const counts = sceneProbe.census?.status_counts || {}
        const landing = (probe.fleet || []).filter(surface => surface.x >= 260)
          .sort((a, b) => a.x - b.x)[0]
        const bands = landing?.groupBands || []
        const runningLabel = `Running · ${counts.running ?? 0}`
        const finishedLabel = `Finished · ${counts.done ?? 0}`
        if (sceneProbe.fleet_source !== 'band640' || sceneProbe.census?.source !== 'fixture response runs' ||
            sceneProbe.census.total !== 12 || counts.running !== 2 || counts.done !== 4 ||
            !bands.includes(runningLabel) || !bands.includes(finishedLabel)) {
          throw new Error('frame 23 visible fleet counts differ from the 640 source rows: ' +
            JSON.stringify({ census: sceneProbe.census, landing, runningLabel, finishedLabel }))
        }
        sceneProbe.status = 'fixture_pass'
        sceneProbe.fleet_count_binding = {
          source: 'fixture response runs', total: sceneProbe.census.total,
          running: counts.running, finished: counts.done,
          visible_group_bands: bands.filter(x => x === runningLabel || x === finishedLabel)
        }
        sceneProbe.actual_host_status = 'unsupported; synthetic capture fixture only'
      } else if (f.scene === 'steer-history') {
        const evidence = sceneProbe.steer
        const source = new Map((evidence?.source_events || []).map(row => [row.line, row]))
        const attempts = evidence?.attempt_history || []
        const receipts = evidence?.projected_steer?.receipts || []
        const attribution = evidence?.projected_steer?.attempt_history || []
        const attributionById = new Map(attribution.map(row => [row.id, row]))
        const currentAttempt = evidence?.current_attempt
        const currentReceipts = receipts.filter(row => attributionById.get(row.id)?.attempt === currentAttempt)
        const prior = attempts.find(row => row.attempt === 1)
        const current = attempts.find(row => row.attempt === 2)
        const priorReceipt = receipts.find(row => row.id === prior?.consumed_receipt_id)
        const priorAttribution = attributionById.get(prior?.consumed_receipt_id)
        const enginePinned = frame11Verified?.engine_head === head && evidence?.engine_head === head &&
          FRAME11_ENGINE_INPUTS.every(name =>
            evidence?.engine_file_blobs?.[name] === frame11Verified.engine_file_blobs[name])
        if (!enginePinned || evidence?.status !== 'verified_engine_projection' ||
            evidence?.projection_matches_capture_read_model !== true ||
            evidence?.projection_matches_source_lines !== true || evidence?.actual_host !== false ||
            attempts.length !== 2 || prior?.attempt !== 1 || current?.attempt !== 2 ||
            currentAttempt !== 2 || currentAttempt !== current?.spawn + 1 ||
            evidence.post_transition_node?.spawn !== current?.spawn ||
            receipts.length !== 6 || attribution.length !== 6 ||
            currentReceipts.length !== 3 ||
            !/^\d+:[0-9a-f]{16}$/.test(prior?.graph_revision || '') ||
            !/^\d+:[0-9a-f]{16}$/.test(current?.graph_revision || '') ||
            prior.graph_revision === current.graph_revision ||
            evidence.post_transition_node?.status !== 'done' ||
            evidence.run_id !== 'demo-steer' || evidence.graph_revision_after !== current.graph_revision) {
          throw new Error('frame 11 proof lacks two source-bound attempts and distinct graph revisions')
        }
        for (const attempt of attempts) {
          const queued = source.get(attempt.queue_event_line)
          const started = source.get(attempt.node_started_event_line)
          const baked = source.get(attempt.baked_event_line)
          const consumed = source.get(attempt.consumed_event_line)
          if (attempt.spawn !== attempt.attempt - 1 ||
              !queued || queued.event !== 'steer.queued' || queued.node !== 'tune' ||
              queued.graph_revision !== attempt.queue_graph_revision ||
              queued.steer_line_id !== attempt.steer_line_id ||
              !started || started.event !== 'node.started' || started.node !== 'tune' ||
              !baked || baked.event !== 'steer.baked' || baked.node !== 'tune' ||
              baked.spawn_no !== attempt.spawn || baked.graph_revision !== attempt.graph_revision ||
              !consumed || consumed.event !== 'steer.consumed' || consumed.node !== 'tune' ||
              String(consumed.spawn) !== String(attempt.spawn) ||
              consumed.graph_revision !== attempt.graph_revision ||
              !consumed.steer_line_ids?.includes(attempt.steer_line_id) ||
              !(attempt.queue_event_line < attempt.node_started_event_line &&
                attempt.node_started_event_line < attempt.baked_event_line &&
                attempt.baked_event_line < attempt.consumed_event_line)) {
            throw new Error(`frame 11 attempt ${attempt.attempt} is not bound to queue → start → bake → consume source events`)
          }
          for (const [id, event, line] of [
            [attempt.queued_receipt_id, 'steer.queued', attempt.queue_event_line],
            [attempt.baked_receipt_id, 'steer.baked', attempt.baked_event_line],
            [attempt.consumed_receipt_id, 'steer.consumed', attempt.consumed_event_line],
          ]) {
            const receipt = receipts.find(row => row.id === id)
            const record = attributionById.get(id)
            if (id !== `e${line}` || !receipt || !record || record.attempt !== attempt.attempt ||
                record.graph_revision !== attempt.graph_revision || source.get(line)?.event !== event) {
              throw new Error(`frame 11 receipt ${id} lost its event/attempt/revision attribution`)
            }
            if (event === 'steer.baked' &&
                (receipt.spawn !== attempt.spawn || receipt.n !== baked.n_lines)) {
              throw new Error(`frame 11 prepared receipt ${id} misstates its spawn/count`)
            }
            if (event === 'steer.consumed' &&
                (receipt.spawn !== attempt.spawn || receipt.n !== consumed.pulled)) {
              throw new Error(`frame 11 consumed receipt ${id} misstates its spawn/pull count`)
            }
          }
        }
        steerDom = JSON.parse(await evalJson(STEER_LEDGER_PROBE))
        if (!steerDom.drawer_found || steerDom.rows.length !== 3 || steerDom.attributions.length !== 1) {
          throw new Error('frame 11 does not paint three current receipts and one separate prior-attempt callout')
        }
        for (const receipt of currentReceipts) {
          const word = receipt.stage === 'baked' ? 'prepared' : receipt.stage
          const row = steerDom.rows.find(text => text.includes(word) &&
            text.includes(`${receipt.n} · ${receipt.id}`))
          if (!row || ((receipt.stage === 'baked' || receipt.stage === 'consumed') &&
            (!row.includes('attempt 2') || !row.includes('spawn 1')))) {
            throw new Error(`frame 11 painted current receipt ${receipt.id} without truthful attempt attribution`)
          }
        }
        if (!priorReceipt || priorReceipt.stage !== 'consumed' ||
            priorAttribution?.attempt !== 1 || priorAttribution.graph_revision !== prior.graph_revision ||
            !steerDom.attributions[0].includes(`Prior graph revision ${prior.graph_revision}`) ||
            !steerDom.attributions[0].includes(`${priorReceipt.id} belongs to attempt 1`) ||
            !steerDom.attributions[0].includes('not repainted as current') ||
            /steer-c14|r2 ·/.test(steerDom.attributions[0]) ||
            !steerDom.ledger_text.includes('Counts across attempts')) {
          throw new Error('frame 11 prior-attempt callout is not separately source-grounded')
        }
        sceneProbe.steer.capture_source_binding = {
          verified: true,
          engine_head: frame11Verified.engine_head,
          engine_file_blobs: frame11Verified.engine_file_blobs,
          event_log: frame11ProofMeta.event_log,
          event_log_sha256: frame11Verified.event_log_sha256,
          event_log_line_count: frame11Verified.event_log_line_count,
        }
        sceneProbe.steer.current_attempt_receipts = currentReceipts.map(row => row.id)
        sceneProbe.steer.prior_attempt_attribution = {
          attempt: priorAttribution.attempt,
          graph_revision: priorAttribution.graph_revision,
          receipt_id: priorAttribution.id,
        }
        sceneProbe.status = 'engine_projection_and_chrome_verified'
        sceneProbe.chrome_ledger = steerDom
        sceneProbe.actual_host_status = 'unsupported; synthetic capture host only'
      } else if (f.scene === 'tray-gate') {
        const setting = sceneProbe.settings_reads.at(-1)?.response?.tray
        const proof = sceneProbe.demo_steer_proof
        const eventLog = proof?.event_log || {}
        const sourceBound = frame11Verified?.engine_head === head && proof?.engine_head === head &&
          proof?.status === 'verified_engine_projection' && proof?.actual_host === false &&
          proof?.projection_matches_source_lines === true &&
          FRAME11_ENGINE_INPUTS.every(name =>
            proof?.engine_file_blobs?.[name] === frame11Verified.engine_file_blobs[name]) &&
          eventLog.sha256 === frame11ProofMeta.event_log_sha256 &&
          eventLog.line_count === frame11ProofMeta.event_log_line_count
        if (setting !== true || !sceneProbe.tray_present || sceneProbe.tray_expanded !== true ||
            !sceneProbe.focused_owned_run_ids.length ||
            !matchesActiveTray(sceneProbe) ||
            !sourceBound) {
          throw new Error('frame 17 must retain source-bound finished history outside the active collection')
        }
        sceneProbe.status = 'fixture_pass'
        sceneProbe.actual_host_status = 'unsupported; no running application host'
      } else if (f.scene === 'inchat-composer') {
        if (sceneProbe.directive_cards < 1 || !sceneProbe.composer.dock || !sceneProbe.composer.surface ||
            !sceneProbe.composer.input || sceneProbe.composer.slot !== 'composer-rich-input' ||
            sceneProbe.composer.placeholder !== 'Send a follow-up' ||
            sceneProbe.composer.placeholder_painted !== '"Send a follow-up"' ||
            sceneProbe.composer.ownership !== 'fixture-modeled; no input engine' ||
            !sceneProbe.tray_present || sceneProbe.tray_expanded !== true ||
            !matchesActiveTray(sceneProbe)) {
          throw new Error('frame 18 lacks registered directive cards, modeled composer slot, or owned collection')
        }
        sceneProbe.status = 'fixture_pass'
        sceneProbe.actual_host_status = 'unsupported; no running application host'
      }
    }
    if (f.models) {
      models = JSON.parse(await evalJson(MODEL_PROBE))
      const long = 'meridian-reasoner-5-5-20261201-preview-extended-context'
      const retry = models.models.filter(m => m.kind === 'served' && m.title.includes(long))
      const compactName = 'meridian-reasoner-5-5…'
      const modelText = m => String(m.text || '').split(String.fromCharCode(10)).join(' ').trim()
      const full = retry.some(m => modelText(m).includes(`${long} · openrouter · attempt 2 · configured local-demo/worker-next`))
      const proved = {
        // O-3 compact cards deliberately label the observed phase and shorten
        // the family name; exact identity/provider/attempt/pin stay in detail.
        compact: retry.some(m => modelText(m).includes(`serving ${compactName}`) &&
          !modelText(m).includes('20261201') && m.context.includes('tune') && m.context.toLowerCase().includes('running')) &&
          models.models.some(m => modelText(m).includes('served cedar-reviewer-5-2') && m.context.includes('plan') && m.context.toLowerCase().includes('finished')),
        detail: full,
        fan: full && models.picked?.includes('Evidence 14')
          && models.arms.map(a => modelText({ text:a.model })).join('|') ===
            'serving worker-next|serving meridian-reasoner-5-5…|serving meridian-reasoner-5-5|',
        tray: retry.some(m => /\btune\b/.test(m.tray?.text || '') && m.tray?.label?.includes(long) && m.tray.height >= 44)
      }[f.models]
      if (!proved || probe.toasts.some(t => /fixture error/i.test(t))) throw new Error(`O-3 witness absent: ${f.models}`)
    }
    glyphCensus = JSON.parse(await evalJson(GLYPHS))
    png = path.join(OUT, f.frame)
    if (f.pair) {
      const pp = await pulsePair(f, png)
      shotSha = pp.A.sha256
      pulseRecord = pp.record
      companions.push({ role: 'pair-b', shot: pp.B.file, shot_sha256: pp.B.sha256, after_ms: pp.record.gap_ms_measured })
    } else {
      // ROUND-2 §0 (identity cure): the hash rides the row the moment the PNG
      // lands, computed from the bytes on disk — the scorer's identity gate has
      // something to compare that the driver could not have invented.
      shotSha = (await shotTo(png)).sha256
    }
    if (f.instrument === 'companion') {
      instrumentScrolled = await evalJson(`(() => { const els = [...document.querySelectorAll('.wf-instrument')]; const el = els.find(e => { const b = e.getBoundingClientRect(); return b.width > 0 && b.height > 0 }); if (!el) return null; el.scrollIntoView({ block: 'end' }); const r = el.getBoundingClientRect(); return { y: Math.round(r.y), inView: r.y >= 0 && r.bottom <= window.innerHeight, text: (el.textContent || '').trim().slice(0, 240) } })()`)
      await new Promise(r => setTimeout(r, 150))
      if (!instrumentScrolled) throw new Error('instrument companion: no painted .wf-instrument (debug flag not honoured?)')
      const c = await shotTo(path.join(OUT, companionName(f.frame, 'instrument')))
      companions.push({ role: 'instrument', shot: c.file, shot_sha256: c.sha256, instrument_scrolled: instrumentScrolled })
    }
    // r5:tray (SL-01): the resize leg runs LAST — every original-viewport
    // shot (main, instrument companion) has landed. The same live page is
    // resized, the witness re-measured, and the reflowed page photographed
    // as a separately hashed companion (never a crop, never a reload).
    if (f.reflowTo) {
      const geomBefore = JSON.parse(await evalJson(TRAY_GEOM))
      await send('Emulation.setDeviceMetricsOverride', { width: f.reflowTo[0], height: f.reflowTo[1], deviceScaleFactor: 1, mobile: false })
      await sleep(350)
      const geomAfter = JSON.parse(await evalJson(TRAY_GEOM))
      const c = await shotTo(path.join(OUT, companionName(f.frame, 'reflow-' + f.reflowTo[0])))
      reflow = {
        viewport_from: { w: f.w, h: f.h }, viewport_to: { w: f.reflowTo[0], h: f.reflowTo[1] },
        geom_before: geomBefore, geom_after: geomAfter,
        companion: { role: 'reflow', shot: c.file, shot_sha256: c.sha256 }
      }
    }
    if (f.verifyTrayGate) {
      await send('Emulation.setDeviceMetricsOverride', { width: f.w, height: f.h, deviceScaleFactor: 1, mobile: false })
      const offUrl = `http://127.0.0.1:${port}/proof/capture/index.html?state=fleet&tray=off&theme=${encodeURIComponent(f.theme)}`
      await send('Page.navigate', { url: offUrl })
      let offReady = null
      for (let i = 0; i < 60 && !offReady; i++) {
        offReady = await evalJson('window.__fxReady || null')
        if (!offReady) await sleep(150)
      }
      if (offReady !== 'fleet') throw new Error('settings-off control fixture did not mount')
      await sleep(1200)
      const off = JSON.parse(await evalJson(SCENE_PROBE))
      const offSetting = off.settings_reads.at(-1)?.response?.tray
      if (offSetting !== false || off.tray_present || off.visible_tray_run_ids.length) {
        throw new Error('settings-off control did not fail closed and hide the tray')
      }
      settingsGateProbe = {
        fixture_only: true,
        enabled: { tray_setting: sceneProbe.settings_reads.at(-1)?.response?.tray, tray_present: sceneProbe.tray_present,
          focused_owned_run_ids: sceneProbe.focused_owned_run_ids, visible_run_ids: sceneProbe.visible_tray_run_ids },
        disabled: { tray_setting: offSetting, tray_present: off.tray_present, visible_run_ids: off.visible_tray_run_ids }
      }
    }
  } catch (e) { err = String(e.message || e) }
  rows.push({
    frame: f.frame,
    shot: err || !png ? null : png,
    shot_sha256: err ? null : shotSha,
    state: f.state,
    params: Object.fromEntries(qs),
    viewport: { w: f.w, h: f.h },
    theme: f.theme,
    motion: f.motion || 'no-preference',
    closest: !!f.closest,
    browser_product: ver.product,
    notes: err ? `FAILED: ${err}` : f.notes,
    frame_probe: probe && { toasts: probe.toasts, pluginSheetRules: probe.pluginSheets.map(s => s.rules) },
    tray_geom: trayGeom,
    ...(sceneProbe ? { scene_probe: sceneProbe } : {}),
    ...(retryProbe ? { retry_probe: retryProbe } : {}),
    ...(settingsGateProbe ? { settings_gate_probe: settingsGateProbe } : {}),
    ...(reflow ? { tray_reflow: reflow } : {}),
    instrument_scrolled: f.instrument === true ? instrumentScrolled : null,
    instrument_text: instrumentText,
    ...(f.models ? { model_probe: models } : {}),
    ...(f.instrument === 'companion' ? { record_header: recordHeader } : {}),
    ...(fanProbe ? { fan_probe: fanProbe } : {}),
    companions,
    motion_probe: probe && { reduced: probe.reduced, anims: probe.anims, declared: probe.declared, keyframes: probe.keyframes },
    ...(SET === 'battle' ? { glyph_census: glyphCensus, fleet_geometry: probe && probe.fleet } : {}),
    ...(pulseRecord ? { pulse_pair: pulseRecord } : {}),
    ...(keyboard ? { keyboard } : {}),
    ...(ladder ? { ladder } : {}),
    ...(panelWidths ? { panel_widths: panelWidths,
      panel_widths_all_checks_met: panelWidths.length === f.panelWidths.length && panelWidths.every(x => x.all_checks_met) } : {})
  })
  writeManifest()
  console.log((err ? 'FAIL ' : 'ok   ') + f.frame + (err ? `  ${err}` : ''))
}

writeManifest()
console.log(`manifest: ${path.join(OUT, 'manifest.json')}  (tokens_live=${tokensLive})`)
ws.close(); chrome.kill(); srv.close()
process.exit(rows.some(r => r.frame && (ONLY ? ONLY.has(r.frame) : true) && !r.shot && !r.unsupported && !/skipped/.test(r.notes)) ? 1 : 0)
