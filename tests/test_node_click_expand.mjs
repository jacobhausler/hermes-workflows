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

// -- 3. content-bearing gate cards hug their own text instead of overflowing
//    the fixed 96px ordinary-card cap into later graph rows. Ordinary nodes and
//    gates without live/receipt content retain the registered ceiling.
const sizingBase = { runId: 'demo-steer', selected: false, owner: {}, events: [], st: { status: 'done' }, gate: null }
const answeredGate = RealNodeCard({ ...sizingBase,
  def: { id: 'review', type: 'gate', question: 'Review the changed frame-11 tune after its prior attempt.' },
  answered: { answer: 'go' }
})
assert.equal(answeredGate.props.style.maxHeight, 'none', 'an answered gate sizes to contain its full receipt')
assert.equal(answeredGate.props.children[0].props.style.padding, '8px 18px', 'gate receipt uses the compact vertical inset')
const heldGate = RealNodeCard({ ...sizingBase,
  def: { id: 'review', type: 'gate', question: 'Review the changed frame-11 tune after its prior attempt.' },
  st: { status: 'pending' }, gate: { id: 'review', question: 'Review the changed frame-11 tune after its prior attempt.' }, answered: null
})
assert.equal(heldGate.props.style.maxHeight, 'none', 'a live held gate sizes to contain its question and controls')
assert.equal(heldGate.props.children[0].props.style.padding, '8px 18px', 'held gate uses the compact vertical inset')
const ordinaryCard = RealNodeCard({ ...sizingBase, def: { id: 'worker', type: 'agent' }, answered: null })
assert.equal(ordinaryCard.props.style.maxHeight, 96, 'ordinary cards keep the 96px ceiling')
assert.equal(ordinaryCard.props.children[0].props.style.padding, '14px 18px', 'ordinary card keeps its registered inset')
const quietGate = RealNodeCard({ ...sizingBase, def: { id: 'gate', type: 'gate' }, answered: null })
assert.equal(quietGate.props.style.maxHeight, 96, 'a gate without question/receipt content keeps the ceiling')

console.log('ALL PASS: non-stack node click opens the panel; content-bearing gate cards grow without moving the ordinary-card cap')
