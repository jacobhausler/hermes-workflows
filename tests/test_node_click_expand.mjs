// Non-stack node cards must open the NodePanel on click (owner report, 09-27:
// "non-stack nodes expand on click" — fan-stacks did, plain cards didn't).
// Root cause was NodeCard's toggle reading $selNode.get(): the SDK atom is
// set/useValue only, so the handler threw before .set() and the click died
// silently. Every working click path (ItemCard, item chips, timeline rows)
// uses bare .set(). This test renders the REAL NodeCard, clicks the head
// button, and asserts the exact $selNode payload — both directions.
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { join, dirname } from 'node:path'
import { loadPlugin } from './lib/plugin_harness.mjs'

const here = dirname(new URL(import.meta.url).pathname)
const src = readFileSync(join(here, '..', 'desktop', 'plugin.js'), 'utf8')

// -- 0. static law: no atom reads via .get() anywhere in the desktop half -------
// (ItemCard/chips/rows all prove .set() is the only surface that works.)
assert.doesNotMatch(src, /\$[A-Za-z0-9_]+\.get\(\)/,
  'atoms are set/useValue only — a .get() call throws inside click handlers')
assert.match(src, /selected: sel\?\.runId === detail\.id && sel\?\.nodeId === def\.id/,
  'GraphView passes `selected` so NodeCard needs no atom read to toggle')

// -- 1. render the REAL NodeCard against strict stubs ---------------------------
const grab = name => {
  const i = src.indexOf(`function ${name}(`)
  assert.ok(i >= 0, `missing ${name}`)
  let depth = 0, j = src.indexOf(') {', i) + 2
  for (; j < src.length; j++) if (src[j] === '{') depth++; else if (src[j] === '}' && --depth === 0) break
  return src.slice(i, j + 1)
}
const constGrab = name => {
  const i = src.indexOf(`const ${name} =`)
  assert.ok(i >= 0, `missing const ${name}`)
  const rest = src.slice(i + 1)
  const nx = Math.min(...['\nconst ', '\nfunction ', '\n\n'].map(p => { const j = rest.indexOf(p); return j < 0 ? rest.length : j }))
  return src.slice(i, i + 1 + nx)
}

const jsx = (type, props, key) => ({ type, props: props || {}, key })
const jsxs = jsx
const box = (className, ...kids) => jsx('div', { className, children: kids.length === 1 ? kids[0] : kids })
const walk = node => Array.isArray(node) ? node.flatMap(walk)
  : node && typeof node === 'object'
    ? typeof node.type === 'function' ? walk(node.type(node.props || {}))
      : [node, ...Object.values(node.props || {}).flatMap(walk)]
    : []

// Local strict atom: records every set; there is NO get (real-SDK shape).
const sets = []
const $selNode = { set: v => sets.push(v) }
// Frame 20: the answer-door request atom — records what the fallback CTA hands
// the door (run id + the gate's frozen projection).
const asks = []
const $askGate = { set: v => asks.push(v) }

// RC11 round 3 (RC-16 item 5): the collapsed fan card reads its counts as a
// SENTENCE, and the vitals line appears only on recorded activity. The fan
// view-model (items, census, sentence, card counts, activity) is imported from
// the MODULE via the harness — this file never re-slices the status vocabulary.
const { fanItems, fanCounts, fanSummary: realFanSummary, fanCardCounts: realFanCardCounts } = await loadPlugin()
// hasRecordedActivity rides the shared-view-model block (the module's one copy);
// take it from that block rather than re-typing the predicate.
const realHasRecordedActivity = new Function(`${src.match(/^const hasRecordedActivity = [^\n]+/m)[0]}; return hasRecordedActivity`)()

// Instantiate the real NodeCard with the real helpers.
const { NodeCard: RealNodeCard } = new Function(
  'jsx', 'jsxs', 'box', 'cn', 'Dot', 'Codicon', 'Vitals', 'GateActions', 'useTick',
  'fanItems', 'fanCounts', 'fanSummary', 'statusLabel', 'fmtDur',
  '$selNode', '$askGate', 'CARD_W', 'NODE_TONE', 'cardMotion', 'activityOf', 'HELD_GLYPH',
  'fanCardCounts', 'hasRecordedActivity',
  // 2.1 (D10/D12): the card's admitted-motion + activity deps ride as inert
  // stubs; the selection/keyboard laws below are untouched.
  // Frame 20: `$askGate` is the answer-door request the fallback CTA writes
  // (the record root mounts the door on it) — a real atom stub, so the payload
  // the click produces is observable.
  `${grab('modelOf')}\n${grab('modelChip')}\n${grab('NodeCard')}\nreturn { NodeCard }`
)(jsx, jsxs, box, (...a) => a.filter(Boolean).join(' '), 'Dot', 'Codicon', 'Vitals', 'GateActions', () => {},
   fanItems, fanCounts, realFanSummary, s => s || 'unknown',
   ms => (ms ? `${Math.round(ms / 1000)}s` : ''), $selNode, $askGate, 168,
   Object.fromEntries(['pending', 'running', 'held', 'done', 'failed', 'stopped', 'skipped'].map(s =>
     [s, { color: s, borderColor: s, shadow: s === 'running' ? 'glow' : null, shadowHover: null,
           calm: s === 'done' || s === 'failed' || s === 'stopped',
           ui: 'muted' }])),
   () => ({ cls: '', delay: undefined }), m => ({ idle: null, ts: undefined, m }), '◇',
   realFanCardCounts, realHasRecordedActivity)

const def = { id: 'plain', after: [] }
const headButton = props => {
  const btn = walk(RealNodeCard(props)).find(n => n.type === 'button' && typeof n.props.onClick === 'function')
  assert.ok(btn, 'plain (non-stack) node card renders a clickable head button')
  return btn
}

// click on a non-selected plain node → selection opens with the exact payload
sets.length = 0
headButton({ runId: 'r', def, st: { status: 'done' }, gate: null, selected: false, owner: {}, events: [] })
  .props.onClick()
assert.deepEqual(sets, [{ runId: 'r', nodeId: 'plain' }],
  `first click selects the node, got ${JSON.stringify(sets)}`)

// re-click while selected → toggles closed (toggle from the prop, not an atom read)
sets.length = 0
headButton({ runId: 'r', def, st: { status: 'done' }, gate: null, selected: true, owner: {}, events: [] })
  .props.onClick()
assert.deepEqual(sets, [null],
  `second click clears the selection, got ${JSON.stringify(sets)}`)

// -- 2. the fan-stack path keeps working: its card body toggles the same way ----
const fanDef = { id: 'fan', after: [], fanout: { goal: 'g {index}', items: [{ id: 'a' }, { id: 'b' }] } }
sets.length = 0
headButton({ runId: 'r', def: fanDef, st: { status: 'done', output: null }, gate: null, selected: false, owner: {}, events: [] })
  .props.onClick()
assert.deepEqual(sets, [{ runId: 'r', nodeId: 'fan' }],
  `fan card body click selects too, got ${JSON.stringify(sets)}`)

// -- 2b. review33 R4: a fan card is NOT a different click class ------------------
// The PR handed the fan card an expand handler (`onClick: onExpand || select`),
// so one card class silently stopped opening its facts while every other card
// still did. Expansion lives on the FanStack badge (and the expanded group's
// `Group details →` control); the card body selects like every card.
{
  let expands = 0
  const btn = headButton({ runId: 'r', def: fanDef, st: { status: 'done', output: null }, gate: null,
    selected: false, owner: {}, events: [], onExpand: () => { expands++ }, fanExpanded: false })
  sets.length = 0
  btn.props.onClick()
  assert.deepEqual(sets, [{ runId: 'r', nodeId: 'fan' }],
    `a fan card click selects the node even when an expand handler is in props, got ${JSON.stringify(sets)}`)
  assert.equal(expands, 0, 'the card body never toggles expansion — the FanStack badge owns that affordance')
  assert.equal(btn.props['aria-expanded'], undefined,
    'the card body does not claim a disclosure state it no longer controls')

  // the real FanStack badge still toggles (the affordance R4 keeps)
  const realFanStack = new Function('jsx', 'jsxs', 'ATTEMPT_TICK', 'NODE_TONE', 'EDGE_TONE',
    'attemptTicks', `${grab('FanStack')}; return FanStack`)(
    jsx, jsxs, { size: 3, gap: 2, max: 3 }, { pending: { color: 'gray' } }, { skipped: 'gray' },
    count => Math.min(Math.max((count | 0) - 1, 0), 3))
  let toggled = 0
  const stack = realFanStack({ count: 2, terminal: 0, expanded: false, onToggleExpand: () => { toggled++ }, children: null })
  const badge = walk(stack).find(n => n.type === 'button' && /Expand fan-out items/.test(n.props['aria-label'] || ''))
  assert.ok(badge, 'the FanStack badge is the expansion control')
  badge.props.onClick({ stopPropagation: () => {} })
  assert.equal(toggled, 1, 'the badge toggles expansion')
}

// -- 3. the 96px enclosure holds for EVERY card, the held merge included ------
// H2: a content-bearing gate used to escape the ceiling (`maxHeight: 'none'`)
// and painted its question and stacked option column through later graph rows —
// measured 298x167 at the 2560 sparse canvas. The bound IS the enclosure: no
// card is taller than 96px, the gate's question rides line 2 with the full
// string in `title=`, options that hold ONE 44px row answer in place, and
// options that cannot route to the drawer through a visible, keyboard-reachable
// control. Nothing is hidden behind an overflow clip.
const QUESTION = 'Review the changed frame-11 tune after its prior attempt.'
const sizingBase = { runId: 'demo-steer', selected: false, owner: {}, events: [], st: { status: 'done' }, gate: null }
const answeredGate = RealNodeCard({ ...sizingBase,
  def: { id: 'review', type: 'gate', question: QUESTION },
  answered: { answer: 'go' }
})
assert.equal(answeredGate.props.style.maxHeight, 96, 'an answered gate stays inside the 96px enclosure')
assert.equal(answeredGate.props.children[0].props.style.padding, '4px 18px 2px', 'gate cards use the compact vertical inset')
const answeredCell = walk(answeredGate).find(n => n.type === 'GateActions')
assert.ok(answeredCell && answeredCell.props.card === true,
  'an answered gate renders the card-tier receipt row, never the stacked receipt')
assert.equal(answeredCell.props.answered, answeredGate.props.children[1].props.answered,
  'the receipt row receives the recorded answer (answer + recorded time live in one 44px row)')
const heldGate = RealNodeCard({ ...sizingBase,
  def: { id: 'review', type: 'gate', question: QUESTION },
  st: { status: 'pending' }, gate: { id: 'review', question: QUESTION }, answered: null
})
assert.equal(heldGate.props.style.maxHeight, 96, 'a live held gate stays inside the 96px enclosure')
assert.equal(heldGate.props.children[0].props.style.padding, '4px 18px 2px', 'held gate uses the compact vertical inset')
// The question survives the bound: it is painted, in full, and carries the
// same string in title= as the drawer renders.
const qNode = walk(heldGate).find(n => n.props && n.props.children === QUESTION)
assert.ok(qNode, 'the held gate still paints its question inside the bounded plate')
assert.equal(qNode.props.title, QUESTION, 'the question keeps its full text in title=')
// Options that cannot hold one row route to the ANSWER DOOR through a visible,
// keyboard-reachable control — the same door the fleet row opens, carrying this
// gate's frozen identity. Round 5 wired it to node SELECTION and the drawer
// (NodePanel) behind it had no options at all: the frame-20 review reproduced a
// pointer click that showed Log/Output/Prompt/Final and zero gate choices.
const detailCtl = walk(heldGate).find(n => n.type === 'button' && n.props['data-gate-detail'])
assert.ok(detailCtl, 'a hold with no one-row option set renders the Answer-in-detail control')
assert.equal(detailCtl.props.children, 'Answer in detail ▸', 'the control is visible, not a glyph-only affordance')
assert.ok(String(detailCtl.props['aria-label']).includes(QUESTION), 'the control names the question it routes to')
sets.length = 0
asks.length = 0
detailCtl.props.onClick()
assert.deepEqual(sets, [], 'the control no longer lands on node selection (the drawer had no options)')
assert.equal(asks.length, 1, 'the control asks the record route for the answer door')
assert.equal(asks[0].runId, 'demo-steer', 'the door request names the run the card belongs to')
assert.equal(asks[0].gate.id, 'review', 'the door request carries the gate id')
assert.equal(asks[0].gate.question, QUESTION, 'the door request carries the verbatim question')
// Frame 20's real shape: demo-hold/sign declares three options and a context,
// and the record's own gate record declares the requester. All of it rides the
// request — nothing is re-derived at the door.
const signGate = {
  id: 'sign', question: 'Sign off the batch for release?',
  options: ['approve', 'request-changes', 'defer'],
  context: 'Round 11 reskin proof fleet. One click answers; the runner resumes on its own.',
  requester: 'isolated review workflow'
}
const signCard = RealNodeCard({ ...sizingBase, runId: 'demo-hold',
  def: { id: 'sign', type: 'gate', question: signGate.question, options: signGate.options, context: signGate.context },
  st: { status: 'pending' }, gate: signGate, answered: null })
const signCtl = walk(signCard).find(n => n.type === 'button' && n.props['data-gate-detail'])
assert.ok(signCtl, 'the three-option sign hold renders the Answer-in-detail control')
asks.length = 0
signCtl.props.onClick()
assert.deepEqual(asks, [{ runId: 'demo-hold', gate: signGate, revision: null }],
  'the request preserves id, question, every option, the context and the declared requester verbatim')
// est-iryzk: the request is fenced to the revision the card DREW the gate at, so
// a later refresh cannot graft a new revision onto these bytes.
const revCard = RealNodeCard({ ...sizingBase, runId: 'demo-hold', revision: '1:c5c544f7e25daa2a',
  def: { id: 'sign', type: 'gate', question: signGate.question, options: signGate.options, context: signGate.context },
  st: { status: 'pending' }, gate: signGate, answered: null })
asks.length = 0
walk(revCard).find(n => n.type === 'button' && n.props['data-gate-detail']).props.onClick()
assert.equal(asks[0].revision, '1:c5c544f7e25daa2a',
  'the door request carries the graph revision the card drew, not the latest read')
// A two-option hold answers in place: one 44px row through the card tier.
const rowGate = RealNodeCard({ ...sizingBase,
  def: { id: 'merge', type: 'gate', question: 'Merge the sweep after review?', options: ['approve', 'hold'] },
  st: { status: 'pending' },
  gate: { id: 'merge', question: 'Merge the sweep after review?', options: ['approve', 'hold'] }, answered: null
})
assert.equal(rowGate.props.style.maxHeight, 96, 'the two-option hold also stays inside the enclosure')
const rowCell = walk(rowGate).find(n => n.type === 'GateActions')
assert.ok(rowCell && rowCell.props.card === true, 'a one-row option set answers in place (card tier)')
// A fourth option is a drawer job, not a taller plate.
const fourGate = RealNodeCard({ ...sizingBase,
  def: { id: 'gate4', type: 'gate', question: 'Ship it?', options: ['a', 'b', 'c', 'd'] },
  st: { status: 'pending' }, gate: { id: 'gate4', question: 'Ship it?', options: ['a', 'b', 'c', 'd'] }, answered: null
})
assert.equal(fourGate.props.style.maxHeight, 96, 'a four-option hold is still bounded')
assert.ok(!walk(fourGate).some(n => n.type === 'GateActions'), 'four options never stack inside the plate')
assert.ok(walk(fourGate).some(n => n.type === 'button' && n.props['data-gate-detail']),
  'four options route to the answer door through the visible control')
// Three long labels do not fit one 44px row either: the row is a fit decision,
// not a cap on how many options a gate may declare.
const wideGate = RealNodeCard({ ...sizingBase,
  def: { id: 'gate3', type: 'gate', question: 'Ship it?', options: ['approve', 'request-changes', 'defer'] },
  st: { status: 'pending' },
  gate: { id: 'gate3', question: 'Ship it?', options: ['approve', 'request-changes', 'defer'] }, answered: null
})
assert.equal(wideGate.props.style.maxHeight, 96, 'a three-long-label hold is still bounded')
assert.ok(!walk(wideGate).some(n => n.type === 'GateActions'), 'long labels never overflow the one-row answer tier')
assert.ok(walk(wideGate).some(n => n.type === 'button' && n.props['data-gate-detail']),
  'long labels route to the answer door through the visible control')
const ordinaryCard = RealNodeCard({ ...sizingBase, def: { id: 'worker', type: 'agent' }, answered: null })
assert.equal(ordinaryCard.props.style.maxHeight, 96, 'ordinary cards keep the 96px ceiling')
assert.equal(ordinaryCard.props.children[0].props.style.padding, '8px 12px', 'compact inset')
assert.equal(ordinaryCard.props.children[0].props.style.minHeight, 44, 'compact header retains its hit target')
const quietGate = RealNodeCard({ ...sizingBase, def: { id: 'gate', type: 'gate' }, answered: null })
assert.equal(quietGate.props.style.maxHeight, 96, 'a gate without question/receipt content keeps the ceiling')

console.log('ALL PASS: non-stack node click opens the panel; the 96px enclosure holds for every card including the held merge, and a non-fitting hold routes to the answer door with its gate identity intact')
