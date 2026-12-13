// RC11 est-5gq61 (r6:ledger): the steer ledger's compact density, readable
// wraps and keyboard provenance — asserted on the ACTUAL NodePanel and the ONE
// emitted sheet this file ships (no browser, no fixture): the row pitch is a
// 48px MINIMUM with centering cells (a one-line row is the accepted 48, a
// wrapping row grows only by its own lines, never clamped or ellipsised); the
// evidence cell wraps on whole words with text-wrap:pretty; and every receipt
// row that carries a recorded time is a focus stop whose title is the exact ISO
// stamp. The three cells, the header words and every honest clause stay exactly
// as tests/test_steer_ledger_receipts_cg10.mjs pins them.
//
// Extracts NodePanel from desktop/plugin.js with the tiny JSX stubs the
// test_node_panel / cg10 harnesses use.
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { dirname, join } from 'node:path'
import { fileURLToPath } from 'node:url'

const here = dirname(fileURLToPath(import.meta.url))
const src = readFileSync(join(here, '..', 'desktop', 'plugin.js'), 'utf8')
const grab = name => {
  const i = src.indexOf(`function ${name}(`)
  assert.ok(i >= 0, `plugin.js must define ${name}`)
  let depth = 0, j = src.indexOf(') {', i) + 2
  for (; j < src.length; j++) if (src[j] === '{') depth++; else if (src[j] === '}' && --depth === 0) break
  return src.slice(i, j + 1)
}
const constGrab = name => {
  const i = src.indexOf(`const ${name} =`)
  assert.ok(i >= 0, `plugin.js must define const ${name}`)
  const rest = src.slice(i + 1)
  const nx = Math.min(...['\nconst ', '\nfunction ', '\n\n'].map(p => { const j = rest.indexOf(p); return j < 0 ? rest.length : j }))
  return src.slice(i, i + 1 + nx)
}
const navBlock = src.match(/\/\/ BEGIN stored-session-nav\n([\s\S]*?)\/\/ END stored-session-nav/)[0].replace(/^export /gm, '')

const jsx = (type, props) => ({ type, props })
const jsxs = jsx
const walk = node => Array.isArray(node)
  ? node.flatMap(walk)
  : node && typeof node === 'object' ? [node, ...Object.values(node.props || {}).flatMap(walk)] : []

const code = [
  navBlock,
  constGrab('EDGE_TONE'), constGrab('FACT_TONE'), constGrab('UNKNOWN'), constGrab('TAIL_BYTES'),
  constGrab('defaultTabFor'), constGrab('unk'), constGrab('factText'), constGrab('logBase'), constGrab('attemptNo'),
  constGrab('idleS'), grab('activityOf'),
  grab('fanItems'), grab('itemLabel'), grab('renderGoal'),
  constGrab('fanCounts'), constGrab('fanSummary'),
  grab('useNodeLogTail'), grab('modelOf'), grab('modelChip'), grab('NodePanel')
].join('\n')

function render(detail) {
  const sel = { runId: 'r1', nodeId: 'a' }
  const $selNode = { get: () => sel, set() {} }
  const $fanItem = { get: () => null, set() {} }
  const NodePanel = new Function(
    'useValue', 'useState', 'useTick', 'useQuery', 'api', 'ID_OK', 'Q', '$selNode', '$fanItem',
    'ItemChips', 'box', 'label', 'statusLabel', 'fmtOutput',
    'Dot', 'Badge', 'Button', 'Vitals', 'Fragment', 'jsx', 'jsxs',
    'useRef', 'useEffect', 'host',
    code + '; return NodePanel'
  )(
    a => (a === $selNode ? $selNode.get() : $fanItem.get()),
    () => [null, () => {}],
    () => {},
    cfg => ({ data: cfg.enabled ? { content: 'TAIL' } : null, isPending: false }),
    async path => ({ content: 'TAIL', path }),
    /^[\w.-]+$/, ['wf'], $selNode, $fanItem, 'ItemChips',
    (className, ...kids) => kids.length === 1 ? jsx('div', { className, children: kids[0] }) : jsxs('div', { className, children: kids }),
    text => jsx('div', { children: text }),
    s => s || 'unknown',
    o => (o == null ? '' : typeof o === 'string' ? o : JSON.stringify(o, null, 2)),
    'Dot', 'Badge', 'Button', () => null, 'Fragment', jsx, jsxs,
    () => ({ current: null }), () => {}, { openSession: async () => {} }
  )
  return NodePanel({ detail })
}
const panelFor = steer => render({
  id: 'r1', status: 'running', events: [],
  graph: { nodes: [{ id: 'a', type: 'agent', goal: 'tune the deck', model: 'm', provider: 'p' }] },
  nodes: { a: { status: 'running', type: 'agent', error_class: 'unknown', error: null, attempts: 2, attempts_log: null,
    final: null, harvest: null, output: null, ms: 1, started: 1, log_path: null, prompt_path: null,
    efp: 'e', skey: 'k', steer } }
})
const rows = tree => walk(tree)
  .filter(n => typeof n.props?.className === 'string' && /\bwf-steer\b/.test(n.props.className) && Array.isArray(n.props.children))

let n = 0
const pass = msg => { n++; console.log('PASS', msg) }

// ---- the emitted sheet: density, wraps, focus, and no content loss ---------
{
  // The steer block is the contiguous run of emitted rules that names .wf-steer.
  const rules = [...src.matchAll(/`((?:\.wf-rec-drawer )?\.wf-steer[^`]*)` \+/g)].map(m => m[1])
  assert.ok(rules.length >= 6, `the sheet must still emit the steer ledger rules (got ${rules.length})`)
  const sheet = rules.join('\n')
  assert.ok(/\.wf-steer \{ display: grid; grid-template-columns: 84px 124px minmax\(0,1fr\); \}/.test(sheet),
    `the ledger keeps its three aligned tracks (stage 84, count 124 — measured: a narrower stage clips 'consumed', a wider count wraps the header): ${sheet}`)
  pass('three aligned tracks, count track sized for the one-line header')
  assert.ok(/\.wf-steer:not\(\.is-head\) \{ min-height: 48px; \}/.test(sheet),
    'a body row owns a 48px minimum — the accepted pitch, held by the row, not by padding')
  assert.ok(/\.wf-steer > \* \{[^}]*display: flex; align-items: center; padding: 6px 8px;/.test(sheet),
    `cells center their content in the row minimum and carry compact 6px padding: ${sheet}`)
  pass('48px minimum row with centering cells and compact padding')
  assert.ok(!/(^|[^-])line-clamp|text-overflow/.test(sheet),
    'no clamp and no ellipsis on the ledger: a constraining track grows the row instead of cutting the receipt')
  assert.ok(/overflow-wrap: break-word/.test(sheet), 'a token too long for the track still breaks instead of overflowing')
  assert.ok(/\.wf-steer > :nth-child\(3\) \{ text-wrap: pretty; \}/.test(sheet),
    'the evidence cell wraps on whole words and keeps an orphan off its last line')
  pass('readable wraps: whole words, pretty last line, never a clamp')
  assert.ok(/\.wf-steer:focus-visible \{ outline: 2px solid var\(--wf-accent\); outline-offset: -2px;/.test(sheet),
    'a focused receipt row shows the admitted accent ring inside its own box')
  assert.ok(/\.wf-steer\.is-head > \* \{ padding-top: 8px; padding-bottom: 8px; font-weight: 600; \}/.test(sheet),
    'the header row keeps its own compact pitch and weight')
  assert.ok(/\.wf-rec-drawer \.wf-steer\.is-head > \* \{ white-space: nowrap; \}/.test(sheet),
    'the drawer header still holds one line')
  pass('focus ring admitted; header pitch and drawer nowrap unchanged')
}

// ---- behavior: receipt rows are focus stops carrying the exact stamp -------
{
  const RECEIPTS = [
    { id: 'e12', stage: 'delivered', at: '2026-12-10T23:21:00+00:00', n: 1 },
    { id: 'e11', stage: 'consumed', at: '2026-12-10T23:20:00+00:00', n: 1, spawn: 1 },
    { id: 'e7', stage: 'baked', at: '2026-12-10T23:19:00+00:00', n: 2, spawn: 1 },
    { id: 'e6', stage: 'queued', at: 'not-a-time', n: 1 }
  ]
  const all = rows(panelFor({ queued: 2, baked: 2, consumed: 1, receipts: RECEIPTS, receipts_total: 4 }))
  const [head, ...body] = all
  assert.equal(head.props.tabIndex, undefined, 'the header row is not a tab stop')
  assert.equal(body.length, 4, 'one row per receipt')
  assert.deepEqual(body.map(r => r.props.tabIndex), [0, 0, 0, undefined],
    `every row with a recorded time is a focus stop; an unrecorded time is not a dead tab stop: ${JSON.stringify(body.map(r => r.props.tabIndex))}`)
  pass('receipt rows with a recorded time are focus stops; the header and unrecorded rows are not')
  assert.deepEqual(body.map(r => r.props.title), [
    '2026-12-10T23:21:00+00:00 · exact receipt time',
    '2026-12-10T23:20:00+00:00 · exact receipt time',
    '2026-12-10T23:19:00+00:00 · exact receipt time',
    undefined
  ], `the focus stop carries the EXACT recorded stamp, not the painted HH:MM:SSZ: ${JSON.stringify(body.map(r => r.props.title))}`)
  pass('the focused row states the exact ISO stamp; the painted cells still say HH:MM:SSZ')
  // The cells are untouched by the focus work: three strings, pinned order.
  assert.deepEqual(body.map(r => r.props.children.map(c => c.props.children)), [
    ['delivered', '1 · e12', '23:21:00Z · pushed to the live turn · reading unknown'],
    ['consumed', '1 · e11', '23:20:00Z · read by spawn 1 · intended result not established'],
    ['prepared', '2 · e7', '23:19:00Z · baked into spawn 1 · consumption unknown'],
    ['queued', '1 · e6', 'time not recorded · not received or acted on yet']
  ], 'the three cells and every honest clause are byte-identical to the pinned contract')
  pass('three cells, exact counts, honest clauses unchanged by the density work')
}

// ---- legacy counts-only keeps no focus stops and one note ------------------
{
  const all = rows(panelFor({ queued: 2, baked: 1, consumed: 0 }))
  assert.equal(all.length, 4, 'counts-only: header + three stage rows')
  assert.ok(all.every(r => r.props.tabIndex === undefined && r.props.title === undefined),
    'a counts-only ledger has no recorded time to reveal, so it adds no tab stops')
  pass('legacy counts-only rows stay non-focusable (nothing to announce)')
}

console.log(`ALL PASS: ${n} checks`)
