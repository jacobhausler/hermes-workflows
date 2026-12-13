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

const fanItemsFn = new Function(`${grab('fanItems')}\n${grab('itemLabel')}\n${grab('renderGoal')}\n${constGrab('fanCounts')}; return { fanItems, fanCounts }`)()
const realFanSummary = new Function(`${constGrab('fanCounts')}\n${constGrab('fanSummary')}; return fanSummary`)()
// RC11 round 3 (RC-16 item 5): the collapsed fan card reads its counts as a
// SENTENCE, and the vitals line appears only on recorded activity — two new
// module-level deps the fixed injection list has to carry.
const realFanCardCounts = new Function(`${constGrab('fanCardCounts')}; return fanCardCounts`)()
const realHasRecordedActivity = new Function(`${constGrab('hasRecordedActivity')}; return hasRecordedActivity`)()

// Instantiate the real NodeCard with the real helpers.
const { NodeCard: RealNodeCard } = new Function(
  'jsx', 'jsxs', 'box', 'cn', 'Dot', 'Codicon', 'Vitals', 'GateActions', 'useTick',
  'fanItems', 'fanCounts', 'fanSummary', 'statusLabel', 'fmtDur',
  '$selNode', 'CARD_W', 'NODE_TONE', 'cardMotion', 'activityOf', 'HELD_GLYPH',
  'fanCardCounts', 'hasRecordedActivity',
  // 2.1 (D10/D12): the card's admitted-motion + activity deps ride as inert
  // stubs; the selection/keyboard laws below are untouched.
  `${grab('modelOf')}\n${grab('modelChip')}\n${grab('NodeCard')}\nreturn { NodeCard }`
)(jsx, jsxs, box, (...a) => a.filter(Boolean).join(' '), 'Dot', 'Codicon', 'Vitals', 'GateActions', () => {},
   fanItemsFn.fanItems, fanItemsFn.fanCounts, realFanSummary, s => s || 'unknown',
   ms => (ms ? `${Math.round(ms / 1000)}s` : ''), $selNode, 168,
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
// Options that cannot hold one row route to the drawer through a visible,
// keyboard-reachable control that selects THIS node (never a toggle).
const detailCtl = walk(heldGate).find(n => n.type === 'button' && n.props['data-gate-detail'])
assert.ok(detailCtl, 'a hold with no one-row option set renders the Answer-in-detail control')
assert.equal(detailCtl.props.children, 'Answer in detail ▸', 'the control is visible, not a glyph-only affordance')
assert.ok(String(detailCtl.props['aria-label']).includes(QUESTION), 'the control names the question it routes to')
sets.length = 0
detailCtl.props.onClick()
assert.deepEqual(sets, [{ runId: 'demo-steer', nodeId: 'review' }],
  'the control opens the detail drawer by selection')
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
  'four options route to the drawer through the visible control')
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
  'long labels route to the drawer through the visible control')
const ordinaryCard = RealNodeCard({ ...sizingBase, def: { id: 'worker', type: 'agent' }, answered: null })
assert.equal(ordinaryCard.props.style.maxHeight, 96, 'ordinary cards keep the 96px ceiling')
assert.equal(ordinaryCard.props.children[0].props.style.padding, '14px 18px', 'ordinary card keeps its registered inset')
const quietGate = RealNodeCard({ ...sizingBase, def: { id: 'gate', type: 'gate' }, answered: null })
assert.equal(quietGate.props.style.maxHeight, 96, 'a gate without question/receipt content keeps the ceiling')

console.log('ALL PASS: non-stack node click opens the panel; the 96px enclosure holds for every card including the held merge, with the question and the answer route intact')
