// RC11 item 16 (A4 residual): the Timeline axis carries >=3 readable, correctly
// placed time ticks, and every row tooltip names the span THAT ROW recorded.
// Source-grab render law (same harness as tests/test_node_panel.mjs /
// test_ship20_timeline_jtf.mjs): no React, no SDK, no browser — geometry here
// is the PLACEMENT CONTRACT; the pixel truth lives in the lane captures at
// t/timeline-item16/{repro,capture}/ (real Chromium, real mouse).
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
  grab('fmtDur'), grab('parseTime'), grab('Timeline')
].join('\n')

function render(detail, sel = null) {
  const $selNode = { get: () => sel, set() {} }
  const Timeline = new Function(
    'useValue', 'useTick', 'cn', 'box', 'label', 'Vitals', 'jsx', 'jsxs',
    '$selNode', '$fanItem', '$fanExpanded', 'ItemChips', 'Fragment',
    'function box(c,...k){return k.length===1?jsx("div",{className:c,children:k[0]}):jsxs("div",{className:c,children:k})} ' +
    'function label(s){return jsx("div",{children:s})} ' +
    code + '; return Timeline'
  )(() => sel, () => {}, (a, ...k) => [a, ...k].filter(Boolean).join(' '),
    undefined, undefined, 'Vitals', jsx, jsxs,
    $selNode, { get: () => null, set() {} }, { get: () => null, set() {} }, 'ItemChips', 'Fragment')
  return Timeline({ detail })
}
const ticksOf = tree => {
  const strip = walk(tree).find(n => n.props && n.props['data-wf-ticks'] != null)
  assert.ok(strip, 'the Timeline must carry a tick strip (item 16)')
  const marks = walk(strip).filter(n => n.props && n.props['data-wf-tick'] != null)
  const labels = walk(strip).filter(n => n.props && n.props['data-wf-tick-label'] != null)
  return { count: Number(strip.props['data-wf-ticks']), strip, marks, labels }
}
const pct = (off, total) => `${Math.max(0, Math.min(100, (off / total) * 100))}%`
const T0 = Date.parse('2026-12-11T10:00:00Z')
const spineAt = (sec, event, node, extra) => ({ ts: new Date(T0 + sec * 1000).toISOString().replace('.000Z', 'Z'), event, node, ...extra })

// ---- 1. >=3 placed ticks, on the bar mapping, for the lane's two walls -------
{
  // demo-hold-shaped: 4s wall (plan 0s, lanes 1s, sign gate held at 3s…)
  const ev = [
    spineAt(0, 'node.started', 'lanes'), spineAt(1, 'node.finished', 'lanes'),
    spineAt(1, 'gate.held', 'sign'), spineAt(4, 'node.started', 'ship') // ship never closes its look: spine end 4s
  ]
  const tree = render({ id: 'r', status: 'held', held_gate: { id: 'sign' }, events: ev, nodes: {} })
  const t = ticksOf(tree)
  assert.ok(t.count >= 3, `at least 3 ticks, got ${t.count}`)
  assert.equal(t.marks.length, t.count, 'data-wf-ticks agrees with the painted mark count')
  assert.deepEqual(t.marks.map(m => Number(m.props['data-wf-tick'])), [0, 1000, 2000, 3000, 4000],
    'a 4s wall earns whole-second round steps and the true end')
  t.marks.forEach((m, i) => {
    assert.equal(m.props.style.left, pct(Number(m.props['data-wf-tick']), 4000),
      'tick x rides the SAME (t − t0)/total mapping the bars use (placement is the claim)')
    const lab = t.labels[i]
    assert.equal(Number(lab.props['data-wf-tick-label']), Number(m.props['data-wf-tick']), 'label belongs to its mark')
  })
  assert.deepEqual(t.labels.map(l => l.props.children), ['0', '1s', '2s', '3s', '4s'], 'labels are round, readable offsets')
  const first = t.labels[0].props.style, last = t.labels[t.labels.length - 1].props.style
  assert.equal(first.transform, undefined, 'the first label grows right from x=0 (never clipped)')
  assert.equal(last.transform, 'translateX(-100%)', 'the last label grows left from the axis end (never clipped)')
  // placement honesty: the strip wears the row's own inset — border + px-1.5 —
  // so a tick's x is the x the bar tracks share.
  assert.match(t.strip.props.className, /border border-transparent px-1\.5/, 'strip inset matches the row anatomy')
}
{
  // demo-budge-shaped: 31s wall — the 1s tail sliver folds INTO the end mark
  const ev = [
    spineAt(0, 'node.started', 'plan'), spineAt(1, 'node.finished', 'plan'),
    spineAt(1, 'node.started', 'crawl'), spineAt(31, 'node.failed', 'crawl', { error_class: 'timeout' })
  ]
  const t = ticksOf(render({ id: 'r', status: 'failed', events: ev, nodes: { crawl: { status: 'failed', error_class: 'timeout' } } }))
  assert.deepEqual(t.marks.map(m => Number(m.props['data-wf-tick'])), [0, 10000, 20000, 31000],
    'a sub-quarter-step tail never crowds the axis — the true end IS the last mark')
  assert.deepEqual(t.labels.map(l => l.props.children), ['0', '10s', '20s', '31s'])
}
{
  // short wall: the >=3 law outranks the ladder (midpoint insertion)
  const ev = [spineAt(0, 'node.started', 'a'), spineAt(0, 'node.started', 'b'), spineAt(1, 'gate.held', 'g')] // 1s wall
  const t = ticksOf(render({ id: 'r', status: 'held', held_gate: { id: 'g' }, events: ev, nodes: {} }))
  assert.ok(t.count >= 3 && Number(t.marks[0].props['data-wf-tick']) === 0 &&
    Number(t.marks[t.marks.length - 1].props['data-wf-tick']) === 1000,
    'a 1s wall still shows >=3 ticks ending at the true total')
}
{
  // 6-week wall: the thinning cap keeps first, last and <=5 mids — bounded at every scale
  const far = new Date(Date.parse('2026-12-11T10:00:00Z') + 3628859000).toISOString().replace('.000Z', 'Z')
  const t = ticksOf(render({ id: 'r', status: 'done',
    events: [{ ts: '2026-12-11T10:00:00Z', event: 'node.started', node: 'a' }, { ts: far, event: 'node.finished', node: 'a' }],
    nodes: {} }))
  assert.ok(t.count >= 3 && t.count <= 7, `long walls stay readable: ${t.count} ticks`)
  const offs = t.marks.map(m => Number(m.props['data-wf-tick']))
  assert.equal(offs[0], 0); assert.equal(offs[offs.length - 1], 3628859000, 'last mark is the true wall end')
}

// ---- 2. truthful tooltips: each row names the span IT recorded -----------------
{
  const ev = [
    spineAt(0, 'node.started', 'a'),
    spineAt(10, 'node.failed', 'a', { error_class: 'timeout' }),
    spineAt(20, 'gate.held', 'g'),
    spineAt(40, 'gate.skipped', 'g', { on_skip: 'prune' }),
    spineAt(50, 'node.cancelled', 'c'),
    spineAt(60, 'node.skipped', 's'),
    spineAt(70, 'node.started', 'b'), spineAt(80, 'node.finished', 'b')
  ]
  const tree = render({ id: 'r', status: 'done', events: ev, nodes: {} })
  const rows = walk(tree).filter(n => n.type === 'button')
  const titleFor = id => {
    const row = rows.find(r => JSON.stringify(r.props.children?.[0]).includes(`"${id}"`))
    assert.ok(row, `row for ${id}`)
    return JSON.stringify(row.props.children).match(/"title":"([^"]+)"/)[1]
  }
  const a = titleFor('a'), g = titleFor('g'), c = titleFor('c'), s = titleFor('s'), b = titleFor('b')
  assert.match(a, /^child wall \(node\.started → node\.failed · error_class=timeout\) · \d\d:\d\d:\d\d → \d\d:\d\d:\d\d$/,
    'a timeout refusal names node.failed + error_class=timeout — the blanket tooltip called it node.finished')
  assert.match(g, /^gate wall \(gate\.held → gate\.skipped · pruned\) · \d\d:\d\d:\d\d → \d\d:\d\d:\d\d$/,
    'a pruned gate names the gate span, the recorded close event and the prune')
  assert.match(c, /^cancelled \(node\.cancelled → node\.cancelled\) · \d\d:\d\d:\d\d → \d\d:\d\d:\d\d$/,
    'a cancelled point span names itself')
  assert.match(s, /^skipped \(node\.skipped → node\.skipped\) · \d\d:\d\d:\d\d → \d\d:\d\d:\d\d$/)
  assert.match(b, /^child wall \(node\.started → node\.finished\) · \d\d:\d\d:\d\d → \d\d:\d\d:\d\d$/,
    'an honest done row keeps the child-wall words — with the pair it actually rode')
}
{
  // open spans on a live run: say so, and name what the duration is measured to
  const ev = [spineAt(0, 'node.started', 'a')]
  const tree = render({ id: 'r', status: 'running', events: ev, nodes: { a: { status: 'running' } } })
  const title = JSON.stringify(walk(tree).find(n => n.type === 'button').props.children).match(/"title":"([^"]+)"/)[1]
  assert.match(title, /^child wall \(node\.started → unclosed\) · \d\d:\d\d:\d\d → \(open span; duration shown to now\)$/)
}

console.log('ALL PASS: item 16 — >=3 placed ticks (round steps, folded slivers, bounded thinning), tooltips name the recorded span')
