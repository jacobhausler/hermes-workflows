// WF-06 / RC11 item 16: render the real Timeline clocks and axis with the
// source-grab JSX harness. Controlled label widths drive the selection branch;
// overlap, scroll containment and native keyboard/AX behavior need Chrome.
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'

const src = readFileSync(new URL('../desktop/plugin.js', import.meta.url), 'utf8')
const grab = name => {
  const i = src.indexOf(`function ${name}(`)
  assert.ok(i >= 0, `plugin.js must define ${name}`)
  let depth = 0, j = src.indexOf(') {', i) + 2
  for (; j < src.length; j++) if (src[j] === '{') depth++; else if (src[j] === '}' && --depth === 0) break
  return src.slice(i, j + 1)
}
const jsx = (type, props) => ({ type, props })
const box = (className, ...children) => jsx('div', { className, children })
const walk = node => Array.isArray(node)
  ? node.flatMap(walk)
  : node && typeof node === 'object' && 'type' in node ? [node, ...Object.values(node.props).flatMap(walk)] : []
const T0 = Date.parse('2026-12-11T10:00:00Z')
const event = (ms, event, node, extra) => ({ ts: new Date(T0 + ms).toISOString().replace('.000Z', 'Z'), event, node, ...extra })
const localClock = ms => new Date(T0 + ms).toTimeString().slice(0, 8)
const code = ['fmtDur', 'parseTime', 'formatTimelineOffset', 'TimelineAxis', 'Timeline'].map(grab).join('\n')

function mount(detail, { width = 210, now = T0 + 1400 } = {}) {
  let focus = null, layout = null, measure, axis = false
  const ref = { current: null }
  const { Timeline, TimelineAxis } = new Function(
    'jsx', 'jsxs', 'box', 'Date', 'useValue', 'useTick', 'useState', 'useRef', 'useId', 'useEffect',
    '$selNode', 'timelineTone', 'cn', code + '; return { Timeline, TimelineAxis }'
  )(jsx, jsx, box, class extends Date { static now() { return now } }, () => null, () => {},
    () => axis ? [layout, set => { layout = set(layout) }] : [focus, set => { focus = set }],
    () => ref, () => 'timeline-test', fn => { if (axis) measure = fn }, {}, () => 'tone', (...xs) => xs.join(' '))
  return () => {
    axis = false
    const tree = Timeline({ detail: { id: 'r', nodes: {}, ...detail } })
    const at = tree.props.children.findIndex(n => n.type === TimelineAxis)
    const props = tree.props.children[at].props
    axis = true
    const candidates = walk(TimelineAxis(props)).filter(n => n.props['data-wf-tick-candidate'] != null)
    ref.current = {
      querySelectorAll: () => candidates.map(n => ({ getBoundingClientRect: () => ({ width: n.props.children.length * 8 }) })),
      getBoundingClientRect: () => ({ width })
    }
    measure()
    tree.props.children[at] = TimelineAxis(props)
    return tree
  }
}
const render = (detail, opts) => mount(detail, opts)()
const marks = tree => walk(tree).filter(n => n.props['data-wf-tick'] != null)
const offsets = tree => marks(tree).map(n => Number(n.props['data-wf-tick']))
const labels = tree => walk(tree).filter(n => n.props['data-wf-tick-label'] != null).map(n => n.props.children)
const header = tree => walk(tree).find(n => n.props.title?.startsWith('run wall span')).props
const row = (tree,id) => walk(tree).find(n => n.type === 'button' && n.props.children[0].props.children[0].props.children[0] === id)
const clock = button => walk(button).find(n => n.props.title).props
const desc = button => walk(button).find(n => n.props.id === button.props['aria-describedby']).props
const closed = ms => ({ status: 'done', events: [event(0, 'node.started', 'a'), event(ms, 'node.finished', 'a')] })

// Settled event spine and row wall use separate rendered sources and values.
{
  const tree = render({ status: 'done', events: [event(0, 'run.started'), event(1000, 'node.started', 'a'), event(4000, 'node.finished', 'a')] })
  assert.equal(header(tree).title, 'run wall span (first → last event)')
  assert.equal(header(tree).children, '4s')
  assert.equal(clock(row(tree, 'a')).children, '3s')
  assert.equal(clock(row(tree, 'a')).title, `child wall (node.started → node.finished) · ${localClock(1000)} → ${localClock(4000)}`)
  assert.deepEqual(offsets(tree), [0, 1000, 2000, 3000, 4000])
  assert.deepEqual(labels(tree), ['0', '1s', '2s', '3s', '4s'])
  assert.deepEqual(marks(tree).map(m => m.props.style.left), ['0%', '25%', '50%', '75%', '100%'])
}
{
  const tree = render(closed(0))
  assert.equal(header(tree).children, '0s')
  assert.deepEqual(offsets(tree), [0])
  assert.deepEqual(labels(tree), ['0'])
  assert.deepEqual(offsets(render(closed(1))), [0, 1], 'no fractional-ms mark invented when the entire wall is 1ms')
  assert.deepEqual(labels(render(closed(1))), ['0', '<1s'])
  const shot = render(closed(1785284))
  assert.equal(header(shot).children, '29m 45s')
  assert.equal(labels(shot).at(-1), '29m 45s')
  assert.equal(offsets(shot).at(-1), 1785284)
  assert.equal(header(render(closed(59999))).children, '1m')
}
{
  const tree = render({ status: 'running', events: [event(0, 'node.started', 'a')], nodes: { a: { status: 'running' } } })
  assert.equal(header(tree).title, 'run wall span (first event → now)')
  assert.equal(header(tree).children, '1s live')
  assert.deepEqual(offsets(tree), [0, 1400])
  assert.deepEqual(labels(tree), ['0', '1s'])
  assert.equal(clock(row(tree, 'a')).title, `child wall (node.started → unclosed) · ${localClock(0)} → (open span; duration shown to now)`)
}
{
  const tree = render(closed(22000))
  assert.deepEqual(offsets(tree), [0, 5000, 10000, 15000, 22000], 'retain true end and drop its overlapping neighbor')
  const narrow = render(closed(22000), { width: 36 })
  assert.deepEqual(offsets(narrow), [0, 22000], 'labels outrank a minimum tick count')
  assert.deepEqual(offsets(render(closed(31000))), [0, 10000, 20000, 31000])
  const long = render(closed(3628859000), { width: 320 })
  assert.ok(offsets(long).length >= 3 && offsets(long).length <= 7)
  assert.equal(offsets(long).at(-1), 3628859000)
  assert.equal(labels(long).at(-1), '1008h 59s')
}

// Inputs refusal before node.started is a point; open/closed/pruned spans
// still name exactly their own recorded event kinds and clock readings.
{
  const draw = mount({ status: 'failed', events: [event(0, 'run.started'),
    event(1000, 'node.failed', 'refusal', { error_class: 'inputs' }),
    event(10000, 'node.started', 'a'), event(20000, 'node.failed', 'a', { error_class: 'timeout' }),
    event(20000, 'gate.held', 'g'), event(40000, 'gate.skipped', 'g', { on_skip: 'prune' }),
    event(48000, 'node.started', 'c'), event(50000, 'node.cancelled', 'c'),
    event(55000, 'node.cancelled', 'close-only'), event(60000, 'node.skipped', 's')] })
  const peek = draw()
  const refusal = row(peek, 'refusal')
  const expected = `node.failed · error_class=inputs · closed ${localClock(1000)} · start and duration unavailable`
  assert.equal(clock(refusal).title, expected)
  assert.equal(clock(refusal).children, localClock(1000))
  assert.equal(desc(refusal).children, expected)
  assert.equal(desc(refusal).hidden, true)
  refusal.props.onFocus()
  const focused = row(draw(), 'refusal')
  assert.equal(desc(focused).hidden, false)
  assert.equal(desc(focused).children, expected)
  focused.props.onBlur()
  assert.equal(desc(row(draw(), 'refusal')).hidden, true)
  assert.equal(clock(row(peek, 'a')).title, `child wall (node.started → node.failed · error_class=timeout) · ${localClock(10000)} → ${localClock(20000)}`)
  assert.equal(clock(row(peek, 'g')).title, `gate wall (gate.held → gate.skipped · pruned) · ${localClock(20000)} → ${localClock(40000)}`)
  const startedCancel = row(peek, 'c')
  const startedCancelDescription = `cancelled (node.started → node.cancelled) · ${localClock(48000)} → ${localClock(50000)}`
  assert.equal(clock(startedCancel).children, '2s')
  assert.equal(clock(startedCancel).title, startedCancelDescription)
  assert.equal(desc(startedCancel).children, startedCancelDescription)
  const closeOnlyCancel = row(peek, 'close-only')
  const closeOnlyDescription = `node.cancelled · closed ${localClock(55000)} · start and duration unavailable`
  assert.equal(clock(closeOnlyCancel).children, localClock(55000))
  assert.equal(clock(closeOnlyCancel).title, closeOnlyDescription)
  assert.equal(desc(closeOnlyCancel).children, closeOnlyDescription)
  assert.equal(desc(closeOnlyCancel).hidden, true)
  closeOnlyCancel.props.onFocus()
  const focusedCloseOnlyCancel = row(draw(), 'close-only')
  assert.equal(desc(focusedCloseOnlyCancel).hidden, false)
  assert.equal(desc(focusedCloseOnlyCancel).children, closeOnlyDescription)
  focusedCloseOnlyCancel.props.onBlur()
  assert.equal(desc(row(draw(), 'close-only')).hidden, true)
  assert.match(clock(row(peek, 's')).title, /^skipped \(node\.skipped → node\.skipped\)/)
}
console.log('ALL PASS: WF-06/item 16 — rendered run and row clock sources, truthful fitted ticks, focus disclosure')
