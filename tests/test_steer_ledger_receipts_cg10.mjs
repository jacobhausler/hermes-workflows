// RC11 CG-10 (frame 11): the NodePanel steer ledger paints the RECORDED steer
// receipts the read model projects (facts.steer.receipts, newest first) — one
// row per receipt: stage word | 'n · id' | 'HH:MM:SSZ · honest clause' — and
// keeps the exact stage counts in a footnote. A steer fact without receipts
// (an older backend, a fan item, a run whose log carries no steer rows) keeps
// the counts-only ledger exactly. Nothing is invented: no row without a
// recorded id, no time without a recorded ts, no stage the backend does not
// name, and never a steering body even if a foreign payload carries one.
//
// Extracts the ACTUAL NodePanel from desktop/plugin.js (the test_node_panel
// harness: tiny JSX stubs, no React/SDK).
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
const texts = node => walk(node).flatMap(n =>
  typeof n === 'string' ? [n] : typeof n.props?.children === 'string' ? [n.props.children] : [])

const code = [
  navBlock,
  constGrab('EDGE_TONE'), constGrab('FACT_TONE'), constGrab('UNKNOWN'), constGrab('TAIL_BYTES'),
  constGrab('defaultTabFor'), constGrab('unk'), constGrab('factText'), constGrab('logBase'), constGrab('attemptNo'),
  constGrab('idleS'), grab('activityOf'),
  grab('fanItems'), grab('itemLabel'), grab('renderGoal'),
  constGrab('fanCounts'), constGrab('fanSummary'),
  grab('useNodeLogTail'), grab('modelOf'), grab('modelChip'), grab('NodePanel')
].join('\n')

const EDGE_TONE = { done: 'D', running: 'R', held: 'H', failed: 'F', skipped: 'S', pending: 'P' }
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
const ledger = tree => walk(tree)
  .filter(n => typeof n.props?.className === 'string' && /\bwf-steer\b/.test(n.props.className) && Array.isArray(n.props.children))
  .map(row => row.props.children.map(c => (c && typeof c.props?.children === 'string') ? c.props.children : ''))
const notes = tree => walk(tree)
  .filter(n => typeof n.props?.className === 'string' && /\bwf-steer-note\b/.test(n.props.className))
  .map(n => texts(n).join(''))

let n = 0
const pass = msg => { n++; console.log('PASS', msg) }

// synthetic receipts, shaped exactly like the read model's projection
const RECEIPTS = [
  { id: 'e12', stage: 'delivered', at: '2026-12-10T23:21:00+00:00', n: 1 },
  { id: 'e11', stage: 'consumed', at: '2026-12-10T23:20:00+00:00', n: 1, spawn: 1 },
  { id: 'e7', stage: 'baked', at: '2026-12-10T23:19:00+00:00', n: 2, spawn: 1 },
  { id: 'e6', stage: 'queued', at: '2026-12-10T23:18:30+00:00', n: 1 },
  { id: 'e4', stage: 'queued', at: '2026-12-10T23:18:00+00:00', n: 1 }
]

// ---- receipts mode: one recorded receipt per row, newest first ---------------
{
  const tree = panelFor({ queued: 2, baked: 2, consumed: 1, receipts: RECEIPTS, receipts_total: 5 })
  const rows = ledger(tree)
  assert.deepEqual(rows[0], ['Stage', 'Exact count · ID', 'Evidence and consequence'], 'the header row is unchanged')
  const body = rows.slice(1)
  assert.deepEqual(body.map(r => r[0]), ['delivered', 'consumed', 'prepared', 'queued', 'queued'],
    `one row per receipt, in the projection's newest-first order, stage words (baked reads 'prepared'): ${JSON.stringify(body)}`)
  pass('receipt rows keep the read model order and the stage words')
  assert.deepEqual(body.map(r => r[1]), ['1 · e12', '1 · e11', '2 · e7', '1 · e6', '1 · e4'],
    'the middle cell is the exact count and the recorded receipt id')
  pass("the count cell reads 'n · id' from the receipt")
  assert.deepEqual(body.map(r => r[2].split(' · ')[0]), ['23:21:00Z', '23:20:00Z', '23:19:00Z', '23:18:30Z', '23:18:00Z'],
    'every evidence line opens with the recorded UTC time')
  pass('every evidence line opens with the receipt time (HH:MM:SSZ)')
  assert.ok(/not received or acted on/.test(body[3][2]) && /spawn 1/.test(body[2][2]) && /consumption unknown/.test(body[2][2])
    && /spawn 1/.test(body[1][2]) && /intended result not established/.test(body[1][2])
    && /live turn/.test(body[0][2]) && /reading unknown/.test(body[0][2]),
    `each stage keeps its honest clause: ${JSON.stringify(body.map(r => r[2]))}`)
  pass('queued/prepared/consumed/delivered each keep an honest clause')
  assert.ok(!body.some(r => /\d{4}-\d{2}-\d{2}T/.test(r.join(' '))), 'no raw ISO stamp is painted')
  pass('no raw ISO stamp is painted in the ledger')
  const nt = notes(tree).join(' | ')
  assert.ok(/queued 2/.test(nt) && /prepared 2/.test(nt) && /consumed 1/.test(nt),
    `the exact counts stay on screen with the receipts: ${nt}`)
  pass('the exact stage counts stay on screen beside the receipts')
  assert.ok(/5 receipts/.test(nt) && !/newest \d+ of/.test(nt), `an unclipped ledger names its total once: ${nt}`)
  pass('an unclipped ledger names its receipt total')
  assert.ok(!/counts only/.test(nt), 'a ledger with receipts does not claim to be counts-only')
  pass('receipts mode drops the counts-only footnote')
}

// ---- bounded: never more than six painted rows; the total stays exact -------
{
  const many = Array.from({ length: 9 }, (_, k) => ({ id: `e${40 - k}`, stage: 'queued', at: `2026-12-10T23:3${8 - k}:00+00:00`, n: 1 }))
  const tree = panelFor({ queued: 14, baked: 0, consumed: 0, receipts: many, receipts_total: 14 })
  const body = ledger(tree).slice(1)
  assert.equal(body.length, 6, `the ledger paints at most six receipt rows (got ${body.length})`)
  assert.deepEqual(body.map(r => r[1]), ['1 · e40', '1 · e39', '1 · e38', '1 · e37', '1 · e36', '1 · e35'],
    'the painted rows are the newest ones')
  pass('visible rows are bounded at six, newest kept')
  const nt = notes(tree).join(' | ')
  assert.ok(/newest 6 of 14 receipts/.test(nt) && /queued 14/.test(nt), `the footnote keeps the exact total: ${nt}`)
  pass('a clipped ledger says how many receipts exist beyond the visible rows')
}

// ---- nothing invented: bad rows drop, unknowns read as unknown --------------
{
  const tree = panelFor({ queued: 1, baked: 0, consumed: 0, receipts_total: 5, receipts: [
    { id: 'e9', stage: 'queued', at: 'not-a-time', n: null, text: 'CANARY-BODY', chars: 99, session_id: 'SECRET' },
    { stage: 'queued', at: '2026-12-10T23:00:00+00:00', n: 1 },           // no id: not a receipt
    { id: 'e8', stage: 'acted', at: '2026-12-10T23:00:00+00:00', n: 1 },  // stage the backend never names
    'e7', null
  ] })
  const body = ledger(tree).slice(1)
  assert.deepEqual(body.map(r => [r[0], r[1]]), [['queued', 'unknown · e9']],
    `only rows with a recorded id and a known stage paint; an unrecorded count reads unknown: ${JSON.stringify(body)}`)
  pass('rows without an id or with an unknown stage never paint; a missing count reads unknown')
  assert.ok(/^time not recorded · /.test(body[0][2]), `an unparseable ts is said, not guessed: ${body[0][2]}`)
  pass('an unrecorded time reads "time not recorded"')
  const all = texts(tree).join('|')
  assert.ok(!/CANARY|SECRET|99/.test(all), 'a foreign body/session field never reaches the panel')
  pass('steering bodies and session ids never render, even if a payload carries them')
}

// ---- legacy counts-only: the three count rows exactly, one honest note ------
{
  const tree = panelFor({ queued: 2, baked: 1, consumed: 0 })
  const rows = ledger(tree)
  assert.deepEqual(rows.slice(1).map(r => [r[0], r[1]]), [['queued', '2'], ['prepared', '1'], ['consumed', '0']],
    'a steer fact without receipts keeps the counts-only rows')
  const nt = notes(tree)
  assert.equal(nt.length, 1, 'counts-only says its absence once')
  assert.ok(/no steer receipts recorded/.test(nt[0]) && /counts only/.test(nt[0]), `the note states what is absent: ${nt[0]}`)
  assert.ok(!/in this build/.test(nt[0]), 'the note no longer claims the build lacks receipt ids')
  pass('legacy counts-only ledger is unchanged apart from an accurate note')
  const empty = panelFor({ queued: 2, baked: 1, consumed: 0, receipts: [], receipts_total: 0 })
  assert.deepEqual(ledger(empty).slice(1).map(r => r[0]), ['queued', 'prepared', 'consumed'],
    'an empty receipt list falls back to the counts-only ledger')
  pass('an empty receipt list renders as counts-only')
}

console.log(`ALL PASS: ${n} checks`)
