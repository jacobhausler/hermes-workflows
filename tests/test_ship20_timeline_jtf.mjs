// bd_2026-11-13-s20-jtf-timeline (registered regression): the Timeline renders
// the RECORDED spine only — exact selected event, raw refusal/park tones, a
// clock named apart from the header's, and no invented history. Extracts the
// ACTUAL Timeline/timelineTone from desktop/plugin.js with tiny JSX stubs
// (same grab law as tests/test_node_panel.mjs; no React/SDK).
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

const jsx = (type, props) => ({ type, props })
const jsxs = jsx
const walk = node => Array.isArray(node)
  ? node.flatMap(walk)
  : node && typeof node === 'object' ? [node, ...Object.values(node.props || {}).flatMap(walk)] : []

const code = [
  constGrab('EDGE_TONE'), constGrab('NODE_TONE'), constGrab('timelineTone'),
  grab('fmtDur'), grab('parseTime'), grab('formatTimelineOffset'), grab('Timeline')
].join('\n')

function render(detail, sel = null) {
  const picked = []
  const $selNode = { get: () => sel, set(v) { picked.push(v) } }
  const $fanItem = { get: () => null, set() {} }
  const $fanExpanded = { get: () => null, set() {} }
  const Timeline = new Function(
    'useValue', 'useTick', 'cn', 'box', 'label', 'Vitals', 'jsx', 'jsxs',
    '$selNode', '$fanItem', '$fanExpanded', 'ItemChips', 'Fragment',
    'function box(c,...k){return k.length===1?jsx("div",{className:c,children:k[0]}):jsxs("div",{className:c,children:k})} ' +
    'const useState = v => [v, () => {}], useRef = () => ({}), useId = () => "test", useEffect = () => {}, TimelineAxis = () => null; ' +
    code + '; return Timeline'
  )(
    () => sel, () => {},
    (a, ...k) => [a, ...k].filter(Boolean).join(' '),
    undefined, undefined, 'Vitals', jsx, jsxs,
    $selNode, $fanItem, $fanExpanded, 'ItemChips', 'Fragment'
  )
  return { tree: Timeline({ detail }), picked }
}
const TONES = new Function(`
${constGrab('EDGE_TONE')}
${constGrab('NODE_TONE')}; return NODE_TONE`)()
const tones = tree => walk(tree).flatMap(n => Object.values(n.props?.style || {})).filter(v => typeof v === 'string' && Object.values(TONES).some(x => x.color === v))
const titles = tree => walk(tree).map(n => n.props?.title).filter(x => typeof x === 'string')

// ---- no recorded events: the timeline is ABSENT, never a flat invented line --
assert.equal(render({ id: 'r1', status: 'done', events: [], nodes: {} }).tree, null,
  'no recorded history => no invented timeline')

// ---- raw refusal and raw park ride their own tones; closed gate closes done --
const spine = [
  { ts: '2026-11-13T10:00:00Z', event: 'node.started', node: 'a' },
  { ts: '2026-11-13T10:00:10Z', event: 'node.failed', node: 'a', error_class: 'provider_400' },
  { ts: '2026-11-13T10:00:20Z', event: 'gate.held', node: 'g' },
  { ts: '2026-11-13T10:00:30Z', event: 'node.started', node: 'b' },
  { ts: '2026-11-13T10:00:40Z', event: 'gate.released', node: 'g', answer: 'ship' }
]
const frozen = JSON.stringify(spine)
{
  // Park un-settled: the held gate keeps the HELD tone (no softening to running).
  const held = { id: 'r1', status: 'held', held_gate: { id: 'g' }, events: spine.slice(0, 3), nodes: {} }
  const { tree } = render(held)
  assert.ok(tones(tree).includes(TONES.failed.color), 'refusal (node.failed) renders the raw failed tone')
  assert.ok(tones(tree).includes(TONES.held.color), 'park (gate.held, held_gate) renders the held tone')
  // Settled: a released gate CLOSES (the watchdog's heal is observed AS the
  // recorded release — the timeline never paints an inferred 'healed' state).
  const settled = { id: 'r1', status: 'running', events: spine, nodes: { b: { status: 'running' } } }
  const s = render(settled)
  assert.ok(tones(s.tree).includes(TONES.done.color), 'a settled gate closes to its recorded release, not a guessed state')
  // Exact selected event: a row click addresses exactly {runId, nodeId}.
  const row = walk(s.tree).find(n => n.type === 'button' && n.props.children?.[0]?.props?.children?.[0]?.props?.children === 'a')
  assert.ok(row, 'refused node keeps its own row')
  row.props.onClick()
  assert.deepEqual(s.picked, [{ runId: 'r1', nodeId: 'a' }], 'selection carries the exact run+node, nothing inferred')
  // Old recorded rows byte-identical: rendering does not mutate the spine.
  assert.equal(JSON.stringify(spine), frozen, 'the recorded event rows are byte-identical after render')
}

// ---- clocks are named apart: axis = event-spine run wall; rows name the
// span THAT ROW recorded (item 16, 2026-12-11: the blanket child-wall tooltip
// is gone — a refused row says node.failed, a held gate says gate wall) ------
{
  const { tree } = render({ id: 'r1', status: 'held', held_gate: { id: 'g' }, events: spine.slice(0, 3), nodes: {} })
  const ts = titles(tree)
  assert.ok(ts.includes('run wall span (first → last event)'), 'axis total is the event-spine run wall, named so it cannot be the header clock')
  assert.ok(ts.some(t => /^child wall \(node\.started → node\.failed · error_class=provider_400\) · \d\d:\d\d:\d\d → \d\d:\d\d:\d\d$/.test(t)),
    'the refused row names its own close event and error_class — the blanket phrase would have called this a node.finished wall')
  assert.ok(ts.some(t => t.startsWith('gate wall (gate.held → awaiting release)')),
    'the held gate row names the gate span and its open end')
  assert.ok(!ts.includes('child wall (node.started → node.finished)'), 'no blanket tooltip outlives the per-span truth')
}

console.log('ALL PASS: Timeline — recorded spine only, raw refusal/park, settled=recorded release, clocks named apart, selection exact')
