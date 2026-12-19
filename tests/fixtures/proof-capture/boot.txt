// RC11 capture fixture boot: registers the real plugin against the stub SDK,
// mounts the registered surfaces into the fixture shell, answers the baked
// read-model payloads, and performs the scripted interactions per ?state=.
// See index.html for the query-parameter contract and SHOOT.md for the shot
// matrix. Any module error is painted into the page (screenshots are evidence;
// silent breakage would lie).
import * as sdk from './stubs/sdk.mjs'
import { mount, schedule } from './stubs/react.mjs'
import { jsx, jsxs } from 'react/jsx-runtime'
import plugin from '../../desktop/plugin.js'
import { EMPTY_LIST, DETAILS as GEN_DETAILS, FOCUS } from './mock/payloads.mjs'
import { ANSWER_REPLAY_CONTEXT, DETAILS_EXTRA, NODE_PATCH } from './mock/extra.mjs'
import { composeFixtureRuns, fixtureStatusCounts, patchFixtureRow } from './mock/fixture-list.mjs'
import { BATTLE_LIST, BATTLE_DETAILS } from './mock/battle.mjs'

const q = new URLSearchParams(location.search)
const frame11Payload = await (async () => {
  const response = await fetch('/__frame11-steer-payload.json', { cache: 'no-store' })
  if (!response.ok) throw new Error(`frame 11 source proof unavailable: HTTP ${response.status}`)
  const payload = await response.json()
  if (payload?.proof?.run_id !== 'demo-steer' || payload?.run?.id !== 'demo-steer' ||
      payload?.run?.status !== 'done' || payload?.proof?.status !== 'verified_engine_projection' ||
      payload?.proof?.actual_host !== false || !payload?.details?.nodes?.tune?.steer ||
      JSON.stringify(payload.details.nodes.tune.steer) !== JSON.stringify(payload.proof.projected_steer)) {
    throw new Error('frame 11 source proof/read-model projection mismatch')
  }
  return payload
})()
const FRAME11_PROOF = frame11Payload?.proof || null

// Handwritten runs (mock/extra.mjs) ride beside the generated ones so the
// frame states (24-item fanstrip, 12-node sweep, steer ledger, stale runner,
// no-graph specimen) render against the shipped read-model shapes.
//
// CG-4 (WORKLIST §4): the bake ships an empty metric block, so the ledger's
// value tier never renders. LIST_PATCH overlays seeded magnitudes onto the
// generated rows by id — payloads.mjs is a baked artifact and stays byte-exact;
// the patch is the fixture's own seam.
//
// r5:motion (round-5 battle scenes): ?fleet=battle swaps the census for the
// synthetic BATTLE census (mock/battle.mjs — 14 running rows that saturate
// the 12-slot motion budget, long and unicode names, one row per other
// group). Opt-in per URL, so the 27 frame states keep their census.
const fleetSource = q.get('fleet') || 'frames'
const BATTLE = fleetSource === 'battle'
const staticDetails = Object.fromEntries(Object.entries(GEN_DETAILS)
  .filter(([id]) => id !== 'demo-steer').map(([k, v]) => [k, patchFixtureRow(v)]))
const LIST = BATTLE ? BATTLE_LIST : {
  runs: composeFixtureRuns({ frame11Run: frame11Payload?.run || null, fleet: fleetSource })
}
const DETAILS = {
  ...staticDetails,
  ...DETAILS_EXTRA,
  ...(frame11Payload ? { 'demo-steer': frame11Payload.details } : {}),
  ...(BATTLE ? BATTLE_DETAILS : {})
}
// CG-8: per-NODE patches (see mock/extra.mjs NODE_PATCH) — a budget specimen
// that launched every arm cannot express 'never launched'.
for (const [runId, nodes] of Object.entries(NODE_PATCH)) {
  if (!DETAILS[runId]) continue
  DETAILS[runId] = { ...DETAILS[runId], nodes: { ...(DETAILS[runId].nodes || {}), ...nodes } }
}

const state = q.get('state') || 'fleet'
const runId = q.get('run') || 'demo-hold'
const nodeSel = q.get('node') || ''
const responseRuns = state === 'empty' ? EMPTY_LIST.runs : LIST.runs
// theme=light flips the fixture shell's host vars to the RC11 light
// counterparts (the deck's second registered context); hang=1 makes the gate
// door answer never, so the pending ('answering') tier is photographable.
const theme = q.get('theme') || ''
if (theme) document.documentElement.setAttribute('data-theme', theme)
const hang = q.get('hang') === '1'
// RC11 r5 filmstrip (VERDICT §4 delta 1, capture_gap): the Run Tray is a
// product SETTING (default OFF — plugin.js F2 law: trayEnabled is literal
// true only). tray=off captures that default so a short band can photograph
// the fleet rows under a dock that carries only the always-on PillRail;
// the composer card stays visible and the dock stays in-flow (SL-01/CG-14
// untouched). Tray-on remains the subject of frames 17/20/24/25.
const traySetting = q.get('tray') !== 'off'
if (state === 'gate-answering') {
  const held = LIST.runs.find(r => r?.id === runId)
  if (!held?.held_gate) throw new Error('fixture: answering replay has no recorded held gate')
  held.held_gate = { ...held.held_gate, context: ANSWER_REPLAY_CONTEXT }
  DETAILS[runId].held_gate = { ...DETAILS[runId].held_gate, context: ANSWER_REPLAY_CONTEXT }
}
// Evidence metadata is intentionally fixture-scoped. The browser lap uses the
// shipped plugin.js, but its REST, focused-session, transcript and composer
// hosts are modeled here; this must never be relabeled as an installed-app shot.
const fixtureEvidence = {
  kind: 'RC11 synthetic capture fixture',
  actualHost: false,
  state,
  fleetSource,
  focus: { sessionId: FOCUS.sessionId, storedId: FOCUS.storedId },
  settingsReads: [],
  census: { source: 'fixture response runs', total: responseRuns.length,
    status_counts: fixtureStatusCounts(responseRuns) },
  runOwners: responseRuns.map(r => ({ id: r.id, ownerSessionId: r.owner?.session_id || null })),
  gateRequesters: responseRuns.filter(r => r?.held_gate)
    .map(r => ({ runId: r.id, requester: r.held_gate.requester || null })),
  answering: state === 'gate-answering'
    ? { mode: 'mock-only in-process pending replay', mock_post_calls: 0, pending: false }
    : null,
  demoSteerStatus: frame11Payload?.run?.status || null,
  demoSteerProof: FRAME11_PROOF ? {
    status: FRAME11_PROOF.status,
    run_id: FRAME11_PROOF.run_id,
    engine_head: FRAME11_PROOF.engine_head,
    engine_file_blobs: FRAME11_PROOF.engine_file_blobs,
    actual_host: FRAME11_PROOF.actual_host,
    projection_matches_source_lines: FRAME11_PROOF.projection_matches_source_lines,
    event_log: FRAME11_PROOF.event_log,
  } : null,
  composer: {
    slot: 'composer.underside',
    ownership: 'fixture-modeled; no input engine',
    inputEngine: false,
    placeholder: 'Send a follow-up'
  },
  steerEvidence: runId === 'demo-steer' ? (() => {
    const projection = DETAILS[runId]?.nodes?.tune?.steer || null
    const projectionMatches = JSON.stringify(projection) === JSON.stringify(FRAME11_PROOF?.projected_steer || null)
    const sourceMatches = FRAME11_PROOF?.projection_matches_source_lines === true
    return {
      ...FRAME11_PROOF,
      status: projectionMatches && sourceMatches ? 'verified_engine_projection' : 'projection_mismatch',
      projection,
      projection_matches_capture_read_model: projectionMatches
    }
  })() : null
}
window.__fxEvidence = fixtureEvidence
// Item 15: the motion instrument is debug chrome. The plugin may not read
// browser storage (SDK-only law), so the fixture resolves its two channels
// here — a persistent wf.debug=1 in storage, or ?wfdebug=1 on the shot URL —
// and hands the plugin a single flag.
try { if (localStorage.getItem('wf.debug') === '1') globalThis.__WF_DEBUG = '1' } catch { /* storage off */ }
if (q.get('wfdebug') === '1') globalThis.__WF_DEBUG = '1'

// ---- fake ctx (exactly the two members register() touches) ----------------
async function rest (path, opts = {}) {
  if (path.startsWith('/settings')) {
    const response = { tray: traySetting }
    fixtureEvidence.settingsReads.push({ path: '/settings', response })
    return response
  }
  if ((opts.method || '').toUpperCase() === 'POST' && /^\/runs\/[\w.-]+\/gate$/.test(path)) {
    sdk.backend.posts.push({ path, body: opts.body })
    if (fixtureEvidence.answering) {
      if (path !== `/runs/${runId}/gate` || opts.body?.gate_id !== 'sign' || opts.body?.answer !== 'approve') {
        throw new Error('fixture: replay answered the wrong gate or option')
      }
      fixtureEvidence.answering.mock_post_calls++
      fixtureEvidence.answering.pending = hang
    }
    if (hang) return new Promise(() => {}) // the pending tier: the door has not answered
    // The real door stamps `at` on the release response (receipt contract):
    // answer-in-place must show the durable timestamp, not a client guess.
    return { ok: true, at: '2026-12-05T19:31:00+00:00' }
  }
  if (path === '/runs' || path.startsWith('/runs?')) {
    return state === 'empty' ? EMPTY_LIST : LIST
  }
  const m = /^\/runs\/([\w.-]+)$/.exec(path)
  if (m && DETAILS[m[1]]) return DETAILS[m[1]]
  throw new Error('fixture rest: unmapped ' + path)
}
const regs = {}
plugin.register({ rest, register: reg => { regs[reg.id] = reg } })

// ---- fixture host state -----------------------------------------------------
sdk.setRenderHook(schedule)
sdk.host.state.focusedSessionId.set(FOCUS.sessionId)
sdk.host.state.focusedStoredSessionId.set(FOCUS.storedId)
// r4:chat: the in-chat frames (08/09/18) — their ids, in transcript order.
const CHAT_STATES = {
  'retry-before': ['demo-hold', 'demo-incident', 'demo-redrive', 'not/a/valid/run'],
  'retry-after': ['demo-hold', 'demo-incident', 'demo-redrive', 'not/a/valid/run'],
  'inchat-expanded': ['demo-hold', 'demo-model', 'demo-archive']
}
const RETRY_STATES = ['error', 'error-retry', 'retry-before', 'retry-after']
sdk.setBackend({
  mode: state === 'skeleton' ? 'pending'
    : RETRY_STATES.includes(state) ? 'stale-error' : 'live',
  list: state === 'empty' ? EMPTY_LIST : LIST,
  details: DETAILS,
  // RC-11 BEFORE (08/09): the first card's run answers its first read with an
  // error — the valid-id 'unknown' card; its Retry read lets the read land.
  failRuns: new Set(state === 'retry-before' ? ['demo-hold']
    : state === 'retry-after' ? ['demo-hold', 'demo-incident'] : [])
})
// CG-6 (frames 06/07): the held-ARRIVAL toast fires only on a FRESH hold —
// a cold mount never toasts holds the census already shows. The toast states
// therefore mount the census with every held run still RUNNING (no gate yet),
// and the `arrive` step below swaps in the real census as a NEW object (an
// in-place mutation would leave the plugin's `runs` dep identical): two gates
// arrive at once, so the toast shows its '+1 more held' tail.
const TOAST_STATES = ['toast', 'toast-clicked']
if (TOAST_STATES.includes(state)) {
  sdk.setBackend({ list: { runs: LIST.runs.map(r => r && r.status === 'held'
    ? { ...r, status: 'running', held_gate: undefined } : r) } })
}


// ---- arbitrary-value class repair -------------------------------------------
// plugin.js carries a handful of Tailwind arbitrary-value tokens whose var()
// fallbacks contain SPACES ('text-(--ui-danger, var(--ui-text-secondary))'),
// which the class attribute splits into fragments; and the host app's Tailwind
// build is the thing that would normally compile them. The fixture compiles
// them at boot instead: rebalance the parentheses, mint a rule per token.
const ARB = { 'text-': v => `color:${v};`, 'border-': v => `border-color:${v};`, 'bg-': v => `background:${v};` }
let arbSheet = null
const arbSeen = new Set()
const mint = tok => {
  let h = 5381
  for (let i = 0; i < tok.length; i++) h = ((h << 5) + h + tok.charCodeAt(i)) >>> 0
  return 'fxk' + h.toString(36)
}
const valueFor = tok => {
  const open = tok.indexOf('(')
  const close = tok.lastIndexOf(')')
  const inner = tok.slice(open + 1, close)
  let value = inner.startsWith('--') ? `var(${inner})` : inner
  const alpha = /\/(\d{1,3})$/.exec(inner)
  if (alpha) {
    value = `color-mix(in srgb, ${value} ${alpha[1]}%, transparent)`
  }
  const prefix = tok.slice(0, tok.indexOf('('))
  for (const p of Object.keys(ARB)) if (prefix.startsWith(p)) return ARB[p](value)
  return null
}
function repairClasses (root) {
  arbSheet ||= (() => {
    const s = document.createElement('style')
    s.id = 'fx-arb'
    document.head.appendChild(s)
    return s.sheet
  })()
  for (const el of [root, ...root.querySelectorAll('[class]')]) {
    const raw = el.getAttribute('class') || ''
    const toks = raw.split(' ')
    const out = []
    for (let i = 0; i < toks.length; i++) {
      let tok = toks[i]
      const opens = (tok.match(/\(/g) || []).length
      const closes = (tok.match(/\)/g) || []).length
      while (opens > closes && i + 1 < toks.length) {
        i++
        tok += ' ' + toks[i]
      }
      if ((tok.includes('(') || tok.includes(')')) && /^(text|border|bg)-\(/.test(tok)) {
        if (!arbSeen.has(tok)) {
          arbSeen.add(tok)
          const decl = valueFor(tok)
          if (decl) arbSheet.insertRule('.' + mint(tok) + '{' + decl + '}', arbSheet.cssRules.length)
        }
        out.push(mint(tok))
      } else if (tok.includes('(') || tok.includes(')')) {
        // leftover fragment of a broken token — drop, the joined twin owns it
        continue
      } else out.push(tok)
    }
    const joined = out.filter(Boolean).join(' ')
    if (joined !== raw) el.setAttribute('class', joined)
  }
}

// ---- mount ------------------------------------------------------------------
// r5:tray (SL-01): the session strip mounts where the HOST mounts it — the
// composer's UNDERSIDE slot inside the composer dock column, which lives in
// the chat content column (right of the rail), never as a full-window footer.
// Modeled from the live contract, one source per clause (see shell.css for the
// CSS anchors; contrib.ts COMPOSER_AREAS.underside; plugin.js:1968
// sessionStripArea → underside ?? top; plugin.js:7424 registers 'session-strip'
// with that area). The fixture has no input engine, so the composer card is a
// documented MODELED chrome bar; the strip renders the REAL plugin surface,
// so the real triplet of tray data still paints.
function composerDock () {
  // Frame 14's authored empty composition has three regions and no composer.
  // Do not leave an empty modeled mount in this fixture-only scene.
  if (state === 'empty') return null
  return jsx('div', {
    className: 'fx-composer-dock', 'data-slot': 'composer-dock',
    children: [
      jsx('div', { className: 'fx-composer-surface', 'data-slot': 'composer-root',
        'data-fixture-modeled': 'true', title: 'fixture-modeled composer card (no input engine)',
        children: state === 'inchat-expanded'
          ? jsx('div', {
              className: 'fx-composer-input',
              'data-slot': 'composer-rich-input',
              'data-placeholder': 'Send a follow-up',
              role: 'textbox',
              'aria-label': 'Composer input (fixture model)',
              'aria-placeholder': 'Send a follow-up',
              'aria-disabled': true
            })
          : null }),
      jsx('div', { className: 'fx-strip', children: regs['session-strip'].render() }, 'underside')
    ]
  })
}
// Frame 10 (v52 close): the deck measures the fan strip in a 1132px CONTENT
// column — SIX 182px cells over five 8px gutters (the sheet's six-track cap).
// The card that carries it spends 54px of chrome before the grid starts: the
// M4 open-card inset (8px each side, the `wf-dcard is-open` inline style), the
// card's 18px padding and its 1px rule. The transcript pads 24px each side.
// So the column that actually DELIVERS 1132 to the grid is
// 1132 + 2*(8+18+1) + 2*24 = 1234. The old 1202 stood for "1132 + 22 chrome +
// 48", i.e. 22px of card chrome — the open card has been 18+1+8 = 27 per side
// since M4, which starved the grid of 32px and drew 6 x 176.66 tiles instead
// of the deck's 6 x 182. tests/test_fan_grid_frame10_column.mjs re-derives all
// four numbers from the shipped plugin/shell bytes, so this constant cannot go
// stale again without going red.
const FAN_GRID_SIX_ACROSS = 6 * 182 + 5 * 8          // 1132: six 182px tracks + five 8px gutters
const FAN_CARD_CHROME = 2 * (8 + 18 + 1)             // 54: M4 inset + card padding + card rule
const FANSTRIP_COLUMN = FAN_GRID_SIX_ACROSS + FAN_CARD_CHROME + 2 * 24  // 1234

function tree () {
  // r4:chat (08/09/18): the screen an operator actually has in a chat — the
  // WORKFLOWS pane docked left, the transcript's ::workflow cards in the main
  // column, the composer dock at the foot of that column. Several cards, so
  // the expanded and the collapsed baselines (and the tri-state retry words)
  // share one image.
  if (CHAT_STATES[state]) {
    const directive = regs.directive.data
    return jsx('div', {
      className: 'fx-app',
      children: [
        jsx('div', {
          className: 'fx-row',
          children: [
            jsx('div', { className: 'fx-pane', children: regs.pane.render() }),
            jsx('div', {
              className: 'fx-chat',
              children: [
                jsx('div', {
                  className: 'fx-chat-scroll',
                  children: CHAT_STATES[state].map(id => jsx('div', { className: 'fx-chat-turn', children: directive.render({ attrs: { id } }) }, id))
                }, 'scroll'),
                composerDock()
              ]
            })
          ]
        })
      ]
    })
  }
  if (state === 'directive' || state === 'fanstrip') {
    return jsx('div', {
      className: 'fx-transcript',
      // Frame 10 (round 4, v52 close): the target measures the strip in a
      // 1132px content column; the fixture's 720px transcript is a fixture
      // constant, not a host value. fanstrip gives the card that column
      // (1132 + 54 card chrome + 48 transcript pad = FANSTRIP_COLUMN above);
      // ?tw=<px> overrides it, so the same state also proves the grid law at a
      // narrow transcript (tw=720 -> 618 content -> six 96px tracks).
      style: state === 'fanstrip' ? { maxWidth: `${Number(q.get('tw')) || FANSTRIP_COLUMN}px` } : undefined,
      children: regs.directive.data.name === 'workflow'
        ? regs.directive.data.render({ attrs: { id: runId } })
        : null
    })
  }
  return jsx('div', {
    className: 'fx-app',
    children: [
      jsx('div', {
        className: 'fx-row',
        children: [
          jsx('div', { className: 'fx-pane', children: regs.pane.render() }),
          jsx('div', {
            className: 'fx-page',
            children: [
              jsx('div', { className: 'fx-col-main', children: regs.page.render() }, 'main'),
              composerDock()
            ]
          }, 'page')
        ]
      })
    ]
  })
}

const app = document.getElementById('app')
mount(tree(), app)
new MutationObserver(() => requestAnimationFrame(() => repairClasses(app))).observe(app, {
  attributes: true, attributeFilter: ['class'], subtree: true, childList: true
})
repairClasses(app)
document.documentElement.setAttribute('data-fx-state', state)

// ---- scripted interactions (the surfaces a payload alone can't reach) --------
// Everything below is driven through real UI affordances — row click, node
// click, option click — never by poking plugin internals: the capture proves
// the flow a human sees. PaneRow.open() calls host.navigate(), and the stub
// re-renders synchronously, so each step waits a frame before the next.
function afterPaint (fn) { requestAnimationFrame(() => requestAnimationFrame(fn)) }
const rowFor = id => app.querySelector(`[data-row-key="${id}"]`)
const btnLabeled = txt => [...app.querySelectorAll('button')].find(b => b.textContent.trim() === txt)
const btnMatching = re => [...app.querySelectorAll('button')].find(b => re.test(b.textContent.trim()))
const nodeEl = id => app.querySelector(`[data-node="${id}"]`)
const nodePill = id => app.querySelector(`[data-node="${id}"] button[data-graph-pill]`)

// Census rows are the fleet half of every frame; these states carry no row.
// 'error' stays a landing (the BEFORE half shows its chip wide). 'error-retry'
// carries one: the retry AFTER half re-serves the same cache, so a landing-only
// after renders pixel-equal to a fresh mount (frame 01) — a lookalike with no
// pixels of its own. The retry transition rides the record (the driver sends
// ?open=1 for that frame), where the chip's disappearance is a visible delta.
const NO_ROW = ['empty', 'skeleton', 'error', 'directive', 'inchat-expanded', 'fanstrip', 'retry-before', 'retry-after']
// CG-1: the gate/toast frames are LANDING frames with a door over them (their
// targets show the fleet behind the scrim, not a record). The row click that
// opens a record belongs to the frames whose target IS a record.
const DOOR_STATES = ['gate-held', 'gate-answering', 'toast', 'toast-clicked']
function stage () {
  if (NO_ROW.includes(state)) return
  if (DOOR_STATES.includes(state)) return
  // r4:gate (CG-1, REVISIONS item 11): 05 answers THROUGH the door over the
  // landing, so its receipt-in-place is the door's — no record navigation.
  if (state === 'gate-answered') return
  // Frame 17: the tray is the subject, over the RESTING landing — the record
  // page put its held-header amber rule and a wire-dense canvas behind it.
  if (state === 'tray-expanded') return
  // RC11 re-roll (cause 1): fleet-state frames capture the LANDING with no
  // selection — the record is opened only by deliberate navigation, which the
  // shot map marks with ?open=1 (frames 13/16/19/26 show a record on purpose).
  if (state === 'fleet' && q.get('open') !== '1') return
  const row = rowFor(runId)
  if (!row) throw new Error('fixture: no pane row for ' + runId)
  row.click()
}
function expandFan () {
  // Expand when folded; a visible 'Collapse fan-out items' means the stack
  // is already open — the shot state is reached either way (idempotent).
  const b = app.querySelector('button[aria-label="Expand fan-out items"]')
  if (b) b.click()
  else if (!app.querySelector('button[aria-label="Collapse fan-out items"]')) {
    throw new Error('fixture: no fan-out disclosure control')
  }
}
// CG-1 (WORKLIST §4): the Asks pill is gone (REVISIONS item 9 deleted the
// hygiene strip) and the answer surface moved INTO the held row. The driver
// therefore opens the door the operator uses: a gate with context or a 4th
// option answers through the row's 'Answer…' control; a ≤3-option gate without
// context answers on its inline option buttons.
function openAskDoor () {
  const door = btnMatching(/^Answer\b/)
  if (!door) throw new Error('fixture: no answer door on the held row')
  door.click()
}
function clickAnswer () {
  // Option labels are the recorded strings on the door/record tiers, and the
  // row tier sentence-cases them (item 3): match either shape. Prefer the
  // CONTROL INSIDE THE DOOR when a door is open — a second held row may carry
  // its own inline 'Approve' earlier in the DOM, and answering that one instead
  // would photograph the wrong gate.
  const isApprove = x => /^approve\b/i.test(x.textContent.trim()) || /\bApprove\b/.test(x.textContent.trim())
  const door = app.querySelector('[data-wf-modal="gate"]')
  if (door) {
    const b = [...door.querySelectorAll('button')].find(isApprove)
    if (!b || b.disabled) throw new Error('fixture: no live Approve in the open door')
    return b.click()
  }
  // No door open: the answer belongs to the RECORD surface. The rail rows sit
  // earlier in the DOM and carry their own inline options, so prefer the
  // candidate that is NOT inside a fleet row.
  const all = [...app.querySelectorAll('button')].filter(isApprove)
  const b = all.find(x => !x.closest('.wf-fleet-row')) || all[0]
  if (!b) throw new Error('fixture: approve option not on screen')
  b.click()
}
function expandGateContext () {
  const door = app.querySelector('[data-wf-modal="gate"]')
  const toggle = door && door.querySelector('.wf-gate-ctx-toggle')
  if (!toggle) throw new Error('fixture: replay context control is absent')
  if (toggle.getAttribute('aria-expanded') !== 'true') toggle.click()
}
// CG-9 / CG-2: the TRAY header disclosure is the tray. The old step hit the
// Pill disclosure ('Expand the node strip'), which never opened the tray, so
// frame 17 proved nothing and the fleet frames kept the strip in whatever
// state the mount left it.
// The disclosure is a role=button DIV (RunTrayRow), not a <button> — CG-9's
// original miss was reaching for the Pill disclosure in the rail instead.
const trayHeader = () => app.querySelector('[role="button"][title="Toggle the running-workflow tray"]')
function openTray () {
  const b = trayHeader()
  if (!b) throw new Error('fixture: no tray header in the composer strip')
  if (b.getAttribute('aria-expanded') !== 'true') b.click()
}
// CG-2: tray parity belongs to 17/20. Every other frame holds it COLLAPSED,
// through the same disclosure a human would use, so the landing gets its
// height back instead of spending ~90px on an open tray it never shows.
function holdTrayCollapsed () {
  const b = trayHeader()
  if (b && b.getAttribute('aria-expanded') === 'true') b.click()
}
function expandCard () {
  const b = app.querySelector('button[aria-label="Expand workflow card"]')
  if (!b) throw new Error('fixture: no directive expand control on the card')
  b.click()
}
// r4:chat (09): the AFTER half presses BOTH reads a human would — the
// failed demo-hold card's Retry read, then the rail's. demo-incident remains
// unreadable, so its real unknown-capability branch stays visible beside the
// successful read receipt; no run/work retry is implied.
function clickReadIn (sel) {
  const scope = app.querySelector(sel)
  const b = scope && [...scope.querySelectorAll('button')].find(x => /^Retry read$/.test(x.textContent.trim()))
  if (!b) throw new Error('fixture: no Retry read control in ' + sel)
  b.click()
}
function clickRetryChip () {
  const b = btnMatching(/retry/i)
  if (!b) throw new Error('fixture: no census retry affordance in the error branch')
  b.click()
}
// CG-6: frame 07 consumes the PLUGIN's arrival toast (its 'Answer'), on an
// UNANSWERED gate — not the answer-success notify stand-in.
function arrive () {
  sdk.setBackend({ list: { runs: LIST.runs.slice() } })
  sdk.useQueryClient().invalidateQueries({ queryKey: ['arrival'] })
}
function clickToastAction () {
  const b = [...document.querySelectorAll('[data-wf-toast] button')].find(x => x.textContent.trim() === 'Answer')
  if (!b) throw new Error('fixture: the arrival toast carries no Answer control')
  b.click()
}
// Frame 17's subject is the held run's open block: the row's name is its
// native disclosure (aria-expanded), clicked the way a human opens it.
function openTrayRow () {
  // (The micro renderer drops a false aria-expanded, so the open state is read
  // off the panel the disclosure controls, not the attribute.)
  const b = app.querySelector(`[data-tray-row="${runId}"] .wf-tray-name`)
  if (!b) throw new Error('fixture: no tray row for ' + runId)
  if (!document.getElementById(`wf-tray-panel-${runId}`)) b.click()
}

// One step per paint boundary: the ladder lands every staged interaction the
// frame states need, and window.__fxReady names the state ONLY after the
// deepest step settles (the driver waits on it before probing and shooting).
const STEPS = []
// CG-2: every frame but the tray's own holds the composer tray collapsed.
if (state !== 'tray-expanded') STEPS.push(holdTrayCollapsed)
if (!NO_ROW.includes(state)) STEPS.push(stage)
switch (state) {
  case 'panel': STEPS.push(() => (nodePill(nodeSel) || nodeEl(nodeSel))?.click()); break
  case 'fleet-expanded': STEPS.push(expandFan); break
  case 'gate-answered': STEPS.push(openAskDoor, clickAnswer); break
  case 'gate-held': STEPS.push(openAskDoor); break
  case 'gate-answering': STEPS.push(openAskDoor, clickAnswer, expandGateContext); break
  // CG-6: 06 is the arrival over the resting landing; 07 clicks the toast's
  // 'Answer', which opens the door over the same list (toast consumed).
  case 'toast': STEPS.push(arrive); break
  case 'toast-clicked': STEPS.push(arrive, clickToastAction); break
  case 'tray-expanded': STEPS.push(openTray, openTrayRow); break
  case 'inchat-expanded': STEPS.push(expandCard, openTray); break
  case 'fanstrip': STEPS.push(expandCard, () => (nodePill(nodeSel) || nodeEl(nodeSel))?.click(), () => {
    const b = app.querySelector('button[aria-label="Expand fan-out items"]')
    if (b) b.click()
  }, () => {
    // CG-8: one arm picked (?item=<index>, default the cancelled arm 18 — the
    // target's picked card), so the neutral ring + lift and the ItemDetail
    // swap are photographed, not argued from CSS.
    const idx = q.has('item') ? Number(q.get('item')) : 18
    const cell = app.querySelectorAll('.wf-fan-grid [role="option"]')[idx]
    if (cell) cell.click()
  }); break
  case 'error-retry': STEPS.push(clickRetryChip); break
  case 'retry-after': STEPS.push(() => clickReadIn('.fx-chat'), () => clickReadIn('.fx-pane')); break
}
STEPS.push(() => {
  repairClasses(app)
  window.__fxReady = state
  // Expose the completed, post-interaction scene to the documented CDP driver.
  document.documentElement.setAttribute('data-fx-ready', state)
})
;(function ladder (i) {
  if (i >= STEPS.length) return
  afterPaint(() => { STEPS[i](); ladder(i + 1) })
})(0)

// ---- loud failures ------------------------------------------------------------
addEventListener('error', e => {
  // Same law as index.html: the ResizeObserver notice is browser-level noise
  // the measure→setState chain also raises in the real app — filtered, never
  // painted as a red plate (this listener runs second and used to undo the
  // index.html filter).
  if (/ResizeObserver loop/.test(String(e.message || ''))) return
  const d = document.createElement('div')
  d.className = 'wf-fixture-toast err'
  d.textContent = 'fixture error: ' + (e.message || e.error)
  document.body.appendChild(d)
})
