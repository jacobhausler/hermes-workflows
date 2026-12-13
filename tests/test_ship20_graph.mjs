// bd_2026-11-13-s20-graph-product (finish bd_2026-11-13-33h on trunk): the
// shared fan-out grammar, pinned focused and behaviour-level.
//
// The landed #733 set-size law (started indices widen rows; only recorded rows
// project) and the accepted #725 at-rest page projection are pinned together
// with the chapter-4 ledger they serve: exact node identities, MF1 raw child
// status, attempt ticks in place of ghost rings, the threshold ladder
// 0/3 -> 2/3 -> ack -> 3/3 with no fabricated intermediate values, the
// incumbent bandRows router untouched, and the frozen historical shelf
// fixture preserved byte-for-byte.
//
// THE REGRESSION this lane fixes (review 20261126-081956, graph_product HOLD):
// the shared MiniGraph pill counted fan membership with its OWN pre-#733
// derivation (all_results / legacy-items length) instead of the shared
// fanItems law, so a running dynamic fan showed '×?' while the page canvas
// counted its started members, and an acked rung showed '×2' while the page
// badge said '2/3' — the same run answered with two memberships on two
// mounts. The pill now reads fanItems (widened over the law, never shrunk),
// and the rung checks below exercise the ACTUAL MiniGraph/FanStrip/GraphView
// mounts across 0/3 -> 2/3 -> ack -> 3/3, asserting the raw attempt
// identities (data-item-identity run/node/index) at every rung.
// The review's off-scope export seam is deleted: fanPageProjection stays
// module-private (GraphView is its only caller); a guard below pins that.
//
// Pure + stub-JSX harness (same grab() style as tests/test_fanout_ui.mjs and
// tests/test_fanout_expand.mjs) — no React, no DOM, no app launch.
import assert from 'node:assert/strict'
import { createHash } from 'node:crypto'
import { readFileSync } from 'node:fs'
import { dirname, join } from 'node:path'
import { fileURLToPath } from 'node:url'

const here = dirname(fileURLToPath(import.meta.url))
const src = readFileSync(join(here, '..', 'desktop', 'plugin.js'), 'utf8')
const grab = name => {
  const i = src.indexOf(`function ${name}(`)
  assert.ok(i >= 0, `missing ${name}`)
  let depth = 0, j = src.indexOf(') {', i) + 2   // body, not the destructured-params brace (test_fanout_expand's grab)
  for (; j < src.length; j++) if (src[j] === '{') depth++; else if (src[j] === '}' && --depth === 0) break
  return src.slice(i, j + 1)
}
const constGrab = name => {   // sibling style (test_fanout_ui.mjs): slice to the next blank line
  const i = src.indexOf(`const ${name} =`)
  assert.ok(i >= 0, `missing const ${name}`)
  const j = src.indexOf('\n\n', i)
  return src.slice(i, j).replace(/^export\s+/gm, '') // no blank line between a const and a following `export function`
}

let fails = 0
const check = (label, cond, detail = '') => {
  console.log((cond ? 'PASS ' : 'FAIL ') + label + (cond ? '' : `  [${detail}]`))
  if (!cond) fails++
}

const pureCode = [grab('fanItems'), grab('itemLabel'), grab('renderGoal'),
  constGrab('fanCounts'), constGrab('fanSummary'),
  grab('fanThreshold'), grab('fanRowPartition'), grab('fanProjection'), grab('fanPageProjection')].join('\n')
const { fanItems, fanCounts, fanSummary, fanThreshold, fanRowPartition, fanProjection, fanPageProjection } =
  new Function(`${pureCode}; return { fanItems, fanCounts, fanSummary, fanThreshold, fanRowPartition, fanProjection, fanPageProjection }`)()

// 1. Scope guard (the review's HOLD): the at-rest page law stays MODULE-
//    PRIVATE. #725's accepted shape moved it via GraphView's own mount, not
//    via an export seam outside the MiniGraph/FanStrip/Edges regions.
check('scope guard: fanPageProjection stays module-private (no export seam)',
  !/export\s+function\s+fanPageProjection\s*\(/.test(src), 'export function fanPageProjection found')

// ---- the Council shape (RC ch4 law: 10 identities, 14 projected deps) --------
const critics6 = extra => ({
  id: 'critics', after: ['charter'],
  fanout: { goal: 'c {index}', items: Array.from({ length: 6 }, (_, i) => ({ id: `c${i}`, ...(extra ? {} : {}) })) },
  ...(extra?.fanout || {})
})
const COUNCIL_IDS = ['charter', 'critics', 'adjudicate', 'report',
  'critics.0', 'critics.1', 'critics.2', 'critics.3', 'critics.4', 'critics.5']
const council = childStatuses => ({
  id: 'council',
  graph: { nodes: [{ id: 'charter', type: 'agent' }, critics6(),
    { id: 'adjudicate', type: 'agent', after: ['critics'] },
    { id: 'report', type: 'agent', after: ['adjudicate'] }] },
  nodes: { charter: { status: 'done' },
    critics: { status: 'done', metrics: { api_calls: 99 }, output: { all_results:
      Array.from({ length: 6 }, (_, i) => ({ status: childStatuses[i] || 'done' })) } },
    adjudicate: { status: 'done' }, report: { status: 'done' } },
  events: []
})

// 2. exact IDs at rest: the ten identities and fourteen dependencies, listed
//    exactly — children ascend by index after the graph order, never a superset.
{
  const proj = fanPageProjection(council([]))
  check('page at rest: ten exact node identities',
    JSON.stringify(proj.nodes.map(n => n.id)) === JSON.stringify(COUNCIL_IDS),
    proj.nodes.map(n => n.id).join(','))
  const deps = proj.nodes.reduce((k, n) => k + (n.after?.length || 0), 0)
  check('page at rest: fourteen projected dependencies (Council law)', deps === 14, String(deps))
  check('page at rest: dependents rewire onto the child identities, not the aggregate',
    JSON.stringify(proj.nodes.find(n => n.id === 'adjudicate').after)
      === JSON.stringify(COUNCIL_IDS.slice(4)),
    JSON.stringify(proj.nodes.find(n => n.id === 'adjudicate').after))
}

// 3. MF1 at the page mount: the parent keeps the aggregate (and its vitals);
//    each child state is EXACTLY its raw row status — never borrowed, never
//    decorated. A raw child PARTIAL is terminal census, not the parent's done.
{
  const proj = fanPageProjection(council(['done', 'partial', 'done', 'done', 'done', 'done']))
  check('mf1 page mount: child state is the raw status, nothing else',
    JSON.stringify(proj.states['critics.1']) === JSON.stringify({ status: 'partial' }),
    JSON.stringify(proj.states['critics.1']))
  check('mf1 page mount: parent keeps its aggregate and its own vitals',
    proj.states.critics?.status === 'done' && proj.states.critics?.metrics?.api_calls === 99)
  const rows = fanItems(critics6(), proj.states.critics, [])
  const c = fanCounts(rows)
  check('mf1 page mount: partial is terminal in its OWN bucket',
    c.terminal === 6 && c.partial === 1 && c.done === 5 && c.failed === 0, JSON.stringify(c))
  check('mf1 page mount: the exact ended census spells the partial out',
    fanSummary(c) === '6/6 ended nodes · 1 partial', fanSummary(c))
}

// 4. unchanged historical files: the frozen shelf fixture is pinned by SHA and
//    projected AS-IS — the source was never rewritten to fit the audit, and the
//    page-mount law still yields the council's ten identities from it.
{
  const fxPath = process.env.SHIP20_COUNCIL_FIXTURE
  const SHA = '8ad015ceb58e0dd8e61d017a279e654c5c33bd70ffcbfcbf159b4e7ae5139922'
  if (fxPath) {
    const buf = readFileSync(fxPath)
    const got = createHash('sha256').update(buf).digest('hex')
    check('historical fixture unchanged: shelf council sha256 matches the ratified pin', got === SHA, got)
    const detail = JSON.parse(buf.toString('utf8'))
    const proj = fanPageProjection(detail)
    const ids = proj.nodes.map(n => n.id)
    check('historical fixture projects through the same law: ten identities',
      JSON.stringify([...ids].sort()) === JSON.stringify([...COUNCIL_IDS].sort()), ids.join(','))
    const deps = proj.nodes.reduce((k, n) => k + (n.after?.length || 0), 0)
    check('historical fixture projects fourteen dependencies', deps === 14, String(deps))
    check('historical fixture: the dynamic items_from fan has six COMMITTED rows',
      fanItems(detail.graph.nodes.find(n => n.id === 'critics'), detail.nodes.critics, detail.events)
        .every(r => r.recorded && r.status === 'done'))
  } else {
    console.log(`SKIP historical fixture: SHIP20_COUNCIL_FIXTURE not set (sha256 ${SHA})`)
  }
}

// 5. the landed #733 law: started indices widen the live set but nothing
//    fabricates a projection — a live fan passes through EXACTLY: the graph
//    itself, the detail's own states object, and an empty childRows.
{
  const dyn = { id: 'f', after: ['prep'], fanout: { goal: 'dyn {index}', items_from: 'prep.out' } }
  const live = {
    id: 'r', graph: { nodes: [{ id: 'prep' }, dyn, { id: 'after', after: ['f'] }, { id: 'solo' }] },
    nodes: { prep: { status: 'done' }, f: { status: 'running', output: null } },
    events: [{ node: 'f', index: 0, event: 'item.started' }, { node: 'f', index: 1, event: 'item.started' }]
  }
  const rows = fanItems(dyn, live.nodes.f, live.events)
  check('#733 law: started indices widen the row set (2 live members, none recorded)',
    rows.length === 2 && rows.every(r => !r.recorded), JSON.stringify(rows.map(r => [r.index, r.status, r.recorded])))
  const proj = fanPageProjection(live)
  check('#733 law: a live fan passes the page through unchanged',
    proj.nodes === live.graph.nodes && proj.states === live.nodes
    && proj.childRows instanceof Map && proj.childRows.size === 0,
    proj.nodes.map(n => n.id).join(','))
  // committed sibling projects; the live fan never gains dotted children.
  const mixed = {
    ...live,
    graph: { nodes: [...live.graph.nodes, { id: 'donefan', fanout: { goal: 'd {index}', items: [{}, {}] } }] },
    nodes: { ...live.nodes, donefan: { status: 'done', output: { all_results: [{ status: 'done' }, { status: 'failed', error_class: 'cancelled', error: 'cancelled: stop' }] } } }
  }
  const mproj = fanPageProjection(mixed)
  const mids = mproj.nodes.map(n => n.id)
  check('mixed fans: only committed children project',
    mids.includes('donefan.0') && mids.includes('donefan.1')
    && !mids.includes('f.0') && !mids.includes('f.1'), mids.join(','))
  check('mixed fans: cancelled child projects its OWN neutral status',
    mproj.states['donefan.1']?.status === 'cancelled', JSON.stringify(mproj.states['donefan.1']))
  // a restart of a finished index keeps its identity and re-renders live.
  const evs = [{ node: 'f', index: 1, event: 'item.finished', status: 'done' }, { node: 'f', index: 1, event: 'item.started' }]
  const rrows = fanItems(dyn, { status: 'running', output: null }, evs)
  check('#733 law: a restart keeps the index and never shows the stale finish',
    rrows.length >= 2 && rrows[1].recorded === false && rrows[1].index === 1, JSON.stringify(rrows.map(r => [r.index, r.status, r.recorded])))
}

// 6. threshold ladder, pure: results count COMMITTED done records only; the
//    ack is a separate static state; no tweened or fabricated intermediate.
{
  const def = { id: 'f', fanout: { goal: 'g {index}', items: [{}, {}, {}] } }
  const rung = (statuses, events = []) => fanThreshold(def,
    fanItems(def, { status: 'running', output: statuses ? { all_results: statuses } : null }, events))
  const a = rung(null, [{ node: 'f', index: 0, event: 'item.started' }])
  check('ladder 0/3: nothing acked, threshold is the implicit majority',
    a.results === 0 && a.total === 3 && a.threshold === 2 && a.acked === false, JSON.stringify(a))
  const b = rung([{ status: 'done' }])
  check('ladder rung 1: the fraction is only ever a COMMITTED count (1/3)',
    b.results === 1 && b.acked === false, JSON.stringify(b))
  const c = rung([{ status: 'done' }, { status: 'done' }])
  check('ladder 2/3 -> ack: results cross the declared line and ack separately',
    c.results === 2 && c.threshold === 2 && c.acked === true, JSON.stringify(c))
  const d = rung([{ status: 'done' }, { status: 'done' }, { status: 'done' }])
  check('ladder 3/3: terminal fraction equals the census',
    d.results === 3 && d.total === 3 && d.acked === true, JSON.stringify(d))
  const e = rung([{ status: 'done' }, { status: 'done' }, { status: 'failed', error_class: 'cancelled', error: 'cancelled: stop' }])
  check('ladder honesty: a cancelled straggler is census, not a result',
    e.results === 2 && e.total === 3 && e.acked === true, JSON.stringify(e))
  const stoppedRows = fanItems(def, { status: 'stopped', output: { all_results:
    [{ status: 'done' }, { status: 'done' }, { status: 'failed', error_class: 'cancelled', error: 'cancelled: stop' }] } }, [])
  check('ladder honesty: the ended census stays a separate sentence',
    fanSummary(fanCounts(stoppedRows)) === '3/3 ended nodes · 1 cancelled', fanSummary(fanCounts(stoppedRows)))
}

// ---- stub-JSX DOM section -----------------------------------------------------
const jsx = (type, props, key) => ({ type, props, key })
const jsxs = jsx
const box = (className, ...kids) => jsx('div', { className, children: kids.length === 1 ? kids[0] : kids })
const walk = node => Array.isArray(node) ? node.flatMap(walk)
  : node && typeof node === 'object'
    ? typeof node.type === 'function' ? walk(node.type(node.props || {}))
      : [node, ...Object.values(node.props || {}).flatMap(walk)]
    : []
const texts = node => walk(node).flatMap(x => {
  const c = x?.props?.children
  const one = v => typeof v === 'string' ? [v] : Array.isArray(v) ? v.flatMap(one) : []
  return one(c)
})

const MB_SHIM = 'const motionBridge = { pass: (owner, cands) => new Set(cands.map(c => c.id)), observe: () => true, phaseDelay: () => undefined }'
const calls = []
const atom = name => ({ set: v => calls.push([name, v]) })
const $selNode = atom('selNode'), $fanItem = atom('fanItem'), $fanExpanded = atom('fanExpanded')
const $fanOpen = atom('fanOpen')

const EDGE_TONE = { done: 'teal', pending: 'gray', failed: 'red', running: 'blue', held: 'orange', skipped: 'gray' }
const NODE_TONE = Object.fromEntries(Object.entries(EDGE_TONE).map(([k, v]) =>
  [k, { color: v, borderColor: v, shadow: null, shadowHover: null, pulseMs: null, calm: true, ui: 'muted', gate: null, breathe: null }]))

// The shared MiniGraph mount: REAL FanStack/attemptTicks/band layout, so the
// pill badge and footer ticks are the shipped surface, not a fixture.
const { MiniGraph } = new Function(
  'jsx', 'jsxs', 'useRef', 'useValue', '$fanOpen', 'Dot', 'NODE_TONE', 'MINI', 'useCanvasWidth', 'Edges', 'useCardRects', 'useState',
  `${[grab('fanItems'), grab('itemLabel'), grab('renderGoal'), constGrab('fanCounts'),
    grab('fanRowPartition'), grab('fanProjection'), grab('fanOpenFor'), grab('nodeState'),
    grab('depthMap'), grab('columnGroups'), grab('bandRows'),
    constGrab('ATTEMPT_TICK'), grab('attemptTicks'), grab('FanStack'), grab('MiniGraph'), grab('modelOf'), grab('modelChip'),
    grab('admitEdgeFlow'), grab('activityOf'), constGrab('idleS'), MB_SHIM].join('\n')}
   return { MiniGraph }`
)(jsx, jsxs, () => ({ current: null }), () => null, { set: () => {} }, 'Dot', NODE_TONE,
  { pillW: 84, pillH: 20, colGap: 34, rowGap: 6, pad: 4 }, () => 4000,
  'Edges', () => ({}), () => [null, () => {}])

// ---- THE SHARED PILL LAW: the ladder on the ACTUAL mounts, raw IDs included --
// One DYNAMIC (items_from) fan walks 0/3 -> 2/3(ack) -> 3/3 exactly as the
// runner materializes it: started indices widen the set, commits arrive as
// all_results, the 3rd member starts before the 2nd result lands. The pill
// badge MUST equal the page-canvas count at every rung (one membership law for
// every mount — the #733 set-size law), the footer ticks follow
// attemptTicks(count + 1) on the pill (its own front pill), and the raw
// attempt identities on the projected ItemCards stay run/node/index.
{
  const dynDef = { id: 'f', after: ['prep'], fanout: { goal: 'dyn {index}', items_from: 'prep.out' } }
  const starts = n => Array.from({ length: n }, (_, i) => ({ node: 'f', index: i, event: 'item.started' }))
  const rungDetail = (recs, startedN) => ({
    id: 'r', graph: { nodes: [{ id: 'prep', after: [] }, dynDef] },
    nodes: { prep: { status: 'done' },
      f: { status: recs && recs.length === startedN && startedN === 3 ? 'done' : 'running',
           output: recs ? { all_results: recs } : null } },
    events: starts(startedN)
  })
  const rungs = [
    // label, committed, started, pill badge, pill ticks, page badge (or null at the live rung: stacked-card badge)
    ['0/3', null, 2, '×2', 2, '0/2'],
    ['1/3', [{ status: 'done' }], 2, '×2', 2, '1/2'],
    ['2/3 ack', [{ status: 'done' }, { status: 'done' }], 3, '×3', 3, '2/3'],
    ['3/3', [{ status: 'done' }, { status: 'done' }, { status: 'done' }], 3, '×3', 3, '3/3']
  ]
  for (const [label, recs, startedN, badge, ticks, pageBadge] of rungs) {
    const detail = rungDetail(recs, startedN)
    const tree = jsx(MiniGraph, { detail })
    const t = texts(tree)
    check(`shared pill ladder ${label}: badge counts the fanItems membership (${badge})`,
      t.includes(badge), JSON.stringify(t.filter(x => /×|\?/.test(x))))
    const tickSpans = walk(tree).filter(x => String(x.key).startsWith('tick-'))
    check(`shared pill ladder ${label}: footer ticks follow the same membership (${ticks})`,
      tickSpans.length === ticks, `${tickSpans.length}`)
    // The page canvas answers the SAME rung: fanMeta is the incumbent law.
    const page = fanThreshold(dynDef, fanItems(dynDef, detail.nodes.f, detail.events))
    const c = fanCounts(fanItems(dynDef, detail.nodes.f, detail.events))
    const expect = `${c.terminal}/${c.total}`
    check(`shared pill ladder ${label}: page-canvas badge agrees with the pill (${pageBadge} ~ ${expect})`,
      pageBadge === expect, expect)
    if (label === '2/3 ack') {
      check('shared pill ladder 2/3: the ack rung is a threshold fact, not a tween',
        page.results === 2 && page.total === 3 && page.acked === true, JSON.stringify(page))
    }
  }
  // Legacy bare-items done fan (no per-item records, no events): fanItems sees
  // 0 rows, the pill keeps the legacy count — widening never SHRINKS a mount.
  const legacy = { id: 'r2', graph: { nodes: [{ id: 'f', fanout: { goal: 'g', items: [{}, {}, {}, {}] } }] },
    nodes: { f: { status: 'done', output: { items: [1, 2, 3, 4], failed_items: 0 } } }, events: [] }
  const lt = texts(jsx(MiniGraph, { detail: legacy }))
  check('shared pill law is widening-only: legacy bare-items count stays intact (×4)',
    lt.includes('×4'), JSON.stringify(lt.filter(x => /×/.test(x))))
}

// Real FanStrip: prints the ladder EXACTLY at the DOM at every rung — the
// fraction, the threshold tick at the recorded ratio, and the ratified words.
const { FanStrip } = new Function(
  'jsx', 'jsxs', 'Fragment', '$fanOpen', '$fanItem', 'ItemChips', 'ItemDetail',
  `${[grab('fanItems'), grab('itemLabel'), grab('renderGoal')].join('\n')}\n${constGrab('fanCounts')}\n${constGrab('fanSummary')}\n${grab('fanThreshold')}\n${grab('FanStrip')}\nreturn { FanStrip }`
)(jsx, jsxs, 'Fragment', $fanOpen, $fanItem, 'ItemChips', 'ItemDetail')
{
  const def = { id: 'f', fanout: { goal: 'g {index}', items: [{}, {}, {}] } }
  const rungRows = statuses => fanItems(def, { status: statuses ? 'done' : 'running', output: statuses ? { all_results: statuses } : null }, [])
  const render = statuses => {
    const tree = jsx(FanStrip, { runId: 'r', def, rows: rungRows(statuses), picked: null })
    return { t: texts(tree), tree }
  }
  const r0 = render(null)
  check('FanStrip rung 0/3 prints the exact fraction with no ack copy',
    r0.t.includes('0/3 results') && !r0.t.some(x => /Enough results/.test(x)), JSON.stringify(r0.t))
  const r2 = render([{ status: 'done' }, { status: 'done' }])
  check('FanStrip rung 2/3 acks with the ratified words',
    r2.t.includes('2/3 results') && r2.t.includes('Enough results to continue')
    && r2.t.includes('Any late results will be added as they arrive.'), JSON.stringify(r2.t))
  check('FanStrip never fabricates an intermediate: rung 1 prints 1/3 only',
    render([{ status: 'done' }]).t.includes('1/3 results'))
  const r3 = render([{ status: 'done' }, { status: 'done' }, { status: 'done' }])
  check('FanStrip rung 3/3 drops the late-results promise once terminal',
    r3.t.includes('3/3 results') && !r3.t.some(x => /late results/i.test(x)), JSON.stringify(r3.t))
  const nodes2 = walk(r2.tree)
  const fill = nodes2.find(x => x.key === 'fill')
  const tick = nodes2.find(x => x.key === 'tick')
  check('FanStrip fill IS the integer count (no tween): width = results/total',
    fill?.props?.style?.width === `${(100 * 2) / 3}%`, fill?.props?.style?.width)
  check('FanStrip threshold tick sits at the recorded threshold ratio',
    tick?.props?.style?.left === `${(100 * 2) / 3}%` && tick?.props?.title === 'threshold 2/3',
    JSON.stringify(tick?.props))
  check('FanStrip labels the badge the FANOUT AGGREGATE (MF1 copy law)',
    r2.t.includes('fanout aggregate'), JSON.stringify(r2.t))
}

const { FanStack, attemptTicks } = new Function(
  'jsx', 'jsxs', 'NODE_TONE', 'EDGE_TONE',
  `${constGrab('ATTEMPT_TICK')}\n${grab('attemptTicks')}\n${grab('FanStack')}\nreturn { FanStack, attemptTicks }`
)(jsx, jsxs, NODE_TONE, EDGE_TONE)

// 8. attempt ticks replace the ghost rings (RC ch4 incumbent-replacement ledger):
//    the count-1 law, 3px footer squares, zero ticks while expanded, and the
//    numeric terminal/count data kept exactly where the ghosts decorated it.
{
  check('attemptTicks law: count-1 clamped to the 3-square budget',
    attemptTicks(0) === 0 && attemptTicks(1) === 0 && attemptTicks(3) === 2 && attemptTicks(9) === 3,
    [0, 1, 3, 9].map(n => attemptTicks(n)).join(','))
  const collapsed = jsx(FanStack, { children: box('card', 'front'), count: 3, terminal: 2, expanded: false, onToggleExpand: () => {} })
  const tickSpans = walk(collapsed).filter(x => String(x.key).startsWith('tick-'))
  check('FanStack collapsed: footer squares, 3px, count-1 of them',
    tickSpans.length === 2 && tickSpans.every(s => s.props.style.width === 3 && s.props.style.height === 3),
    JSON.stringify(tickSpans.map(s => s.props.style)))
  check('FanStack keeps the numeric terminal/count badge the ghosts decorated',
    texts(collapsed).some(x => x === '2/3'), JSON.stringify(texts(collapsed)))
  const expandedTree = jsx(FanStack, { children: box('card', 'front'), count: 3, terminal: 2, expanded: true, onToggleExpand: () => {} })
  check('FanStack expanded: no ticks — the real cards are right there',
    walk(expandedTree).filter(x => String(x.key).startsWith('tick-')).length === 0)
  check('ghost rings are retired from the fan stack source',
    !/ghost/i.test(grab('FanStack') + constGrab('ATTEMPT_TICK')))
}

// 9. router preserved: the incumbent bandRows wrap law still packs exactly —
//    columns left-to-right, a column that does not fit starts a NEW band at
//    x = 0 (left-anchored), never clipped. This lane moves no layout line.
{
  const { columnGroups, bandRows } = new Function(
    `${grab('columnGroups')}\n${grab('bandRows')}; return { columnGroups, bandRows }`)()
  const nodes = [{ id: 'a' }, { id: 'b' }, { id: 'c' }]
  const depths = new Map([['a', 0], ['b', 1], ['c', 2]])
  const cols = columnGroups(nodes, depths)
  const bands = bandRows(cols, 260, () => 100, 60)
  check('bandRows law: two bands, second band left-anchored at x=0',
    bands.length === 2 && bands[0].length === 2 && bands[0][0][2] === 0 && bands[0][1][2] === 160 && bands[1][0][2] === 0,
    JSON.stringify(bands.map(bd => bd.map(([d, , x]) => [d, x]))))
}

// 10. the page mount end-to-end (real GraphView law): the Council page projects
//     at REST, exposes its exact run identity, and a projected child card opens
//     the real parent/item report. An uncommitted fan still mounts chips only.
{
  const state = { selNode: null, fanItem: null, expanded: null }
  const useValue = a => a === $selNode ? state.selNode : a === $fanItem ? state.fanItem : state.expanded
  const fanItemsFn = { fanItems }
  const { GraphView } = new Function(
    'jsx', 'jsxs', 'box', 'cn', 'Dot', 'Vitals', 'statusLabel', 'fmtDur', 'EDGE_TONE',
    'useValue', 'useRef', 'useState', 'useCardRects', 'Edges', 'EmptyState', 'NodeCard',
    'fanItems', 'fanCounts', 'fanRowPartition', 'depthMap', '$selNode', '$fanItem', '$fanExpanded',
    'useCanvasWidth', 'columnGroups', 'bandRows', 'CARD_W', 'NODE_TONE', 'edgeFlowPolicy', 'gateAnswerFor',
    `${['depthMap', 'columnGroups', 'bandRows', 'GraphView', 'ItemCard', 'fanProjection', 'modelOf', 'modelChip', 'marksInView', 'markCueText', 'readMarkCensus', 'useMarkCensus', 'MarkCue'].map(grab).join('\n')}
    const useEffect = () => {}, navRestore = () => null
    ${grab('useGraphCamera')}
     ${grab('fanPageProjection')}
     ${grab('admitEdgeFlow')}\n${grab('nodeState')}\n${grab('activityOf')}\n${constGrab('idleS')}\nconst motionBridge = { pass: (owner, cands) => new Set(cands.map(c => c.id)), observe: () => true, phaseDelay: () => undefined }\nconst MotionLedger = 'MotionLedger' // r4:motion: the instrument's ledger is a component (an element type here)\n
     ${constGrab('ATTEMPT_TICK')}\n${grab('attemptTicks')}\n${grab('FanStack')}\nreturn { GraphView }`
  )(jsx, jsxs, box, (...xs) => xs.filter(Boolean).join(' '), 'Dot', 'Vitals', s => s || 'unknown',
    ms => (ms ? `${Math.round(ms / 1000)}s` : ''), EDGE_TONE,
    useValue, () => ({ current: null }), init => [typeof init === 'function' ? init() : init, () => {}], () => ({}), 'Edges', 'EmptyState',
    props => jsx('div', { 'data-node-stub': props.def.id }),
    fanItemsFn.fanItems, fanCounts,
    rows => ({ committed: (rows || []).filter(r => r.recorded), live: (rows || []).filter(r => !r.recorded) }),
    nodes => new Map(nodes.map(n => [n.id, (n.after || []).length ? 1 : 0])),
    $selNode, $fanItem, $fanExpanded,
    () => 4000, new Function(`${grab('columnGroups')}; return columnGroups`)(),
    new Function(`${grab('bandRows')}; return bandRows`)(), 168,
    NODE_TONE,
    new Function(`${grab('edgeFlowPolicy')}\nreturn edgeFlowPolicy`)(),
    () => null)
  const view = (exp, detail) => { state.expanded = exp; return GraphView({ detail }) }

  const page = view(null, council(['done', 'partial', 'done', 'done', 'done', 'done']))
  check('page mount: the canvas carries its exact run identity',
    page.props['data-graph-run'] === 'council')
  const edges = walk(page).find(x => x.type === 'Edges').props
  check('page mount: Edges receive the ten identities before any expansion',
    JSON.stringify(edges.nodes.map(n => n.id)) === JSON.stringify(COUNCIL_IDS),
    edges.nodes.map(n => n.id).join(','))
  check('page mount: fourteen dependencies ride the incumbent router',
    edges.nodes.reduce((k, n) => k + (n.after?.length || 0), 0) === 14)
  const child = walk(page).find(x => x.props?.['data-node'] === 'critics.1')
  check('page mount: the projected child card renders its RAW status',
    !!child && /partial/.test(JSON.stringify(child)))
  calls.length = 0
  const btn = walk(child).find(x => x.type === 'button')
  btn.props.onClick({ stopPropagation: () => {} })
  check('page mount: the child card opens the real parent/item report',
    JSON.stringify(calls) === JSON.stringify([
      ['fanItem', { runId: 'council', nodeId: 'critics', index: 1 }],
      ['selNode', { runId: 'council', nodeId: 'critics' }]]),
    JSON.stringify(calls))
  check('page mount: data-item-identity is the exact run/node/index triple',
    btn.props['data-item-identity'] === 'council/critics/1', String(btn.props['data-item-identity']))

  // Raw attempt identities through the DYNAMIC ladder on the real mount: at
  // rest a live fan has no dotted cards; once rows commit, every projected
  // card carries the raw r/f/<index> identity — at the ack rung exactly the
  // committed two, at 3/3 all three.
  const dynDef = { id: 'f', after: ['prep'], fanout: { goal: 'dyn {index}', items_from: 'prep.out' } }
  const dynGraph = (recs, startedN, fstatus) => ({
    id: 'r', graph: { nodes: [{ id: 'prep' }, { ...dynDef }] },
    nodes: { prep: { status: 'done' }, f: { status: fstatus, output: recs ? { all_results: recs } : null } },
    events: Array.from({ length: startedN }, (_, i) => ({ node: 'f', index: i, event: 'item.started' }))
  })
  const idsOf = tree => walk(tree).map(x => x.props?.['data-item-identity']).filter(Boolean)
  const live0 = view(null, dynGraph(null, 2, 'running'))
  check('ladder mount 0/3: a live fan has NO projected child cards (chips stay under the stack)',
    idsOf(live0).length === 0, JSON.stringify(idsOf(live0)))
  const ack = view(null, dynGraph([{ status: 'done' }, { status: 'done' }], 3, 'running'))
  check('ladder mount 2/3 ack: raw attempt identities are exactly the committed pair',
    JSON.stringify([...idsOf(ack)].sort()) === JSON.stringify(['r/f/0', 'r/f/1']), JSON.stringify(idsOf(ack)))
  const done3 = view(null, dynGraph([{ status: 'done' }, { status: 'done' }, { status: 'done' }], 3, 'done'))
  check('ladder mount 3/3: every attempt keeps its raw identity to the end',
    JSON.stringify([...idsOf(done3)].sort()) === JSON.stringify(['r/f/0', 'r/f/1', 'r/f/2']), JSON.stringify(idsOf(done3)))

  const liveDetail = {
    id: 'live', graph: { nodes: [{ id: 'prep' }, { id: 'f', fanout: { goal: 'g {index}', items: [{}, {}] } }] },
    nodes: { prep: { status: 'done' }, f: { status: 'running' } }, events: []
  }
  const lpage = view(null, liveDetail)
  const projected = walk(lpage).map(x => x.props?.['data-node']).filter(id => String(id).includes('.'))
  check('page mount: an uncommitted fan has NO projected child cards (chips stay under the stack)',
    projected.length === 0, String(projected))
}

console.log(fails ? `\nship20-graph: ${fails} FAILURE(S)` : '\nship20-graph PASS: private page-projection law, shared pill membership 0/3->2/3->ack->3/3 with raw attempt identities, exact identities, MF1 raw child status, unchanged shelf fixture, #733 live membership, attempt ticks, bandRows router intact')
process.exit(fails ? 1 : 0)
