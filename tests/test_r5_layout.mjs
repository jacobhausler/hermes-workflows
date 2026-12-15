// RC11 round 5 (layout lane, est-iryzk): the four ROUND-4 layout readbacks as
// behavior. The real module loads against SDK/react stubs (test_title_resolver
// precedent): JSX atoms are recorded calls, no DOM. Pixel geometry (the
// filmstrip row's second baseline inside the fold, frame 20's 380px drawer
// OVER the canvas with nothing painted under it) is proved in a browser by the
// lane's probe; this file pins the decisions a node harness can observe.
//   R4-1  a running fleet row speaks ONE idle fact (REVISIONS item 18), never
//         the banned adjective plus a second CAPS idle cell.
//   R7    a picked node at the wide record tier (900-1499) opens in a 380px
//         drawer OVERLAYING the canvas behind a hairline, with the canvas
//         reserving that same 380 so no card can be painted under it
//         (O-2:526-533 retires only the bench specimen sheets; it judges frame
//         20 on this route and names no waiver of R7's geometry).
//   wires a band-wrap return leaves through the source's own gutter when that
//         lane is clear — it does not sweep to the far right of the grid.
//   glyph a stale/interrupted node card leads with '!', not the pending '⋯'.
import assert from 'node:assert/strict'
import { readFileSync, writeFileSync, mkdtempSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join, dirname } from 'node:path'
import { pathToFileURL } from 'node:url'
import { loadPlugin } from './lib/plugin_harness.mjs'

const here = dirname(new URL(import.meta.url).pathname)
const src = readFileSync(join(here, '..', 'desktop', 'plugin.js'), 'utf8')

const stubSdk = `
const atom = v => { let x = v; return { get: () => x, set: n => { x = n } } }
export { atom }
export const Badge = 'Badge', Button = 'Button', cn = (...a) => a.filter(Boolean).join(' ')
export const Codicon = 'Codicon', EmptyState = 'EmptyState', ScrollArea = 'ScrollArea'
export const StatusDot = 'StatusDot', PanelListRow = 'PanelListRow', PanelPill = 'PanelPill'
export const PanelSectionLabel = 'PanelSectionLabel'
export const atoms = { focusedSessionId: atom(''), focusedStoredSessionId: atom('') }
export const host = { state: atoms, navigate: () => {}, notify: () => {} }
export const ROUTES_AREA = 'routes', PANES_AREA = 'panes', TRANSCRIPT_DIRECTIVE_AREA = 'transcript.directives'
export const COMPOSER_AREAS = { top: 'composer.top' }
export const Tip = 'Tip'
export const SIDEBAR_NAV_AREA = 'sidebar.nav', STATUSBAR_AREAS = { left: 'statusBar.left', right: 'statusBar.right' }
export const queries = { list: { runs: [] }, run: null }
export const useMutation = () => ({ isPending: false, mutate: () => {} })
export const useQuery = q => (Array.isArray(q.queryKey) && q.queryKey[1] === 'run'
  ? { data: queries.run, error: null }
  : { data: queries.list, error: null })
export const useQueryClient = () => ({ invalidateQueries: () => {} })
export const useValue = a => (a && typeof a.get === 'function' ? a.get() : null)
export const ctxRestStub = () => Promise.reject(new Error('no backend in test'))
`
const stubReact = `
let frame
export function render(draw, cells) {
  frame = { cells, index: 0, effects: [] }
  try {
    const tree = draw(), effects = frame.effects
    return { tree, commit: () => effects.forEach(fn => fn()) }
  } finally { frame = null }
}
const slot = () => frame ? (frame.cells[frame.index++] ??= {}) : {}
export const useId = () => 't-0'
export const useRef = current => slot().ref ??= { current }
export function useState(init) {
  const cell = slot()
  if (!('value' in cell)) cell.value = typeof init === 'function' ? init() : init
  return [cell.value, next => { cell.value = typeof next === 'function' ? next(cell.value) : next }]
}
export function useEffect(fn, deps) {
  if (!frame) return
  const cell = slot()
  if (!deps || !cell.deps || deps.some((d, i) => !Object.is(d, cell.deps[i]))) frame.effects.push(fn)
  cell.deps = deps
}
export const useMemo = f => f(), useCallback = f => f, useLayoutEffect = () => {}
export default { useEffect, useId, useRef, useState, useMemo, useCallback, useLayoutEffect }
`
const stubJsx = `
export const jsx = (type, props, key) => ({ type, props: props || {}, key })
export const jsxs = jsx
export const Fragment = 'Fragment'
`
const tmp = mkdtempSync(join(tmpdir(), 'wf-r5-layout-'))
const sdkPath = join(tmp, 'sdk-stub.mjs')
writeFileSync(sdkPath, stubSdk)
const reactPath = join(tmp, 'react-stub.mjs')
writeFileSync(reactPath, stubReact)
const jsxPath = join(tmp, 'jsx-stub.mjs')
writeFileSync(jsxPath, stubJsx)
const modPath = join(tmp, 'plugin-under-test.mjs')
writeFileSync(modPath, src
  .replaceAll("'@hermes/plugin-sdk'", JSON.stringify(pathToFileURL(sdkPath).href))
  .replaceAll("'react'", JSON.stringify(pathToFileURL(reactPath).href))
  .replaceAll("'react/jsx-runtime'", JSON.stringify(pathToFileURL(jsxPath).href)))
const mod = await import(pathToFileURL(modPath).href)
const sdk = await import(pathToFileURL(sdkPath).href)
const { render } = await import(pathToFileURL(reactPath).href)

// Painted text: children plus every object-valued named slot (PanelListRow
// paints title/meta/lead); primitive props (tooltips, classes) are not text.
const texts = n => {
  if (n == null || n === false) return []
  if (typeof n === 'string' || typeof n === 'number') return [String(n)]
  if (Array.isArray(n)) return n.flatMap(texts)
  if (typeof n === 'object') {
    const p = n.props ?? {}
    return [p.children, ...Object.entries(p).filter(([k, v]) => k !== 'children' && typeof v === 'object').map(([, v]) => v)]
      .flatMap(texts)
  }
  return []
}
const walk = (n, f) => {
  if (n == null || typeof n !== 'object') return
  if (Array.isArray(n)) return n.forEach(c => walk(c, f))
  f(n)
  const p = n.props ?? {}
  for (const [k, v] of Object.entries(p)) if (k === 'children' || (typeof v === 'object' && v && v.props)) walk(v, f)
}
const find = (n, pred) => { const out = []; walk(n, e => { if (pred(e)) out.push(e) }); return out }

let failures = 0
const check = (name, fn) => {
  try { fn(); console.log(`PASS ${name}`) } catch (e) { failures++; console.log(`FAIL ${name}: ${e.message}`) }
}

// -- R4-1 / item 18: one idle fact on a running fleet row ---------------------
const now = Math.floor(Date.now() / 1000)
const runningRow = idleAgo => mod.PaneRow({ run: {
  id: 'r-live', name: 'tpl', status: 'running', updated: '2026-11-24T00:00:00Z', started: '2026-11-24T00:00:00Z',
  nodes_done: 1, nodes_total: 2,
  metrics: idleAgo == null ? { api_calls: 3 } : { last_activity: now - idleAgo, api_calls: 3 } }, thisChat: false })
const idleSpan = row => find(row, e => typeof e.props?.children === 'string' && /(\bidle\b|^just now$)/.test(e.props.children))

check('running row: no banned adjective, no CAPS idle cell', () => {
  for (const ago of [2, 14, 60, 400, null]) {
    const said = texts(runningRow(ago)).join(' ')
    assert.ok(!/quiet, alive|fresh activity|activity unknown/.test(said), `adjective lane still painted (idle ${ago}): ${said}`)
    assert.ok(!/IDLE/.test(said), `CAPS idle cell still painted (idle ${ago}): ${said}`)
    assert.ok(/Running/.test(said), `the status word survives (idle ${ago}): ${said}`)
  }
})
check('running row: exactly one idle fact, item 18 wording', () => {
  // The row reads its own clock, so a second may pass between stamp and render.
  const cases = [[14, /^1[45]s idle$/], [400, /^6m 4[01]s idle$/], [2, /^just now$/], [null, /^idle —$/]]
  for (const [ago, re] of cases) {
    const row = runningRow(ago)
    const spans = idleSpan(row)
    assert.equal(spans.length, 1, `one idle fact (idle ${ago}): ${texts(row).join(' ')}`)
    assert.match(spans[0].props.children, re, `idle ${ago} reads as item 18 says`)
    const said = texts(row).join(' ')
    assert.equal(said.split(/\bidle\b|just now/).length - 1, 1, `idle speaks once (idle ${ago}): ${said}`)
    assert.ok(/ended nodes/.test(said), `the progress fact still rides (idle ${ago}): ${said}`)
  }
})
check('running row: the idle number is the coloured number and follows the idle tone', () => {
  const ink = ago => idleSpan(runningRow(ago))[0].props.style?.color
  const [a, b, c] = [ink(14), ink(60), ink(400)]
  assert.ok(a && b && c, `idle ink set: ${a} / ${b} / ${c}`)
  assert.ok(a !== b && b !== c && a !== c, `cooking / watch / stalled read three tones: ${a} / ${b} / ${c}`)
})
check('held row keeps its single dwell fact', () => {
  const said = texts(mod.PaneRow({ run: { id: 'h', name: 'tpl', status: 'held', updated: '2026-11-24T00:00:00Z',
    held_gate: { id: 'sign', question: 'Sign off?' } }, thisChat: false })).join(' ')
  assert.ok(/Held/.test(said) && /Sign off\?/.test(said), `held row: ${said}`)
  assert.ok(!/\bidle\b/.test(said), `a held row never grows an idle fact: ${said}`)
})

// -- RC11 item 2/3: rail compression without weakening the gate surface -------
check('narrow fleet is two compact text lines inside a 48px row', () => {
  assert.match(mod.MOTION_CSS,
    /\[data-wf-width="narrow"\] \.wf-fleet-row \{[^}]*height: 48px[^}]*max-height: 48px/,
    'the rail row has a real 48px geometry, not only an 80px ceiling')
  assert.match(mod.MOTION_CSS,
    /\[data-wf-width="narrow"\] \.wf-fleet-title \{[^}]*white-space: nowrap[^}]*-webkit-line-clamp: unset/,
    'the run name takes one ellipsized line, leaving line two for status + fact')
})

check('compact census keeps chips in one scroll row and search on its own line', () => {
  const query = `${mod.MOTION_CSS}`
  assert.match(query, /\.wf-fleet-chip-row \{[^}]*flex-wrap: nowrap[^}]*overflow-x: auto/,
    'chip labels stay whole in a horizontally scrollable row')
  assert.match(query, /\[data-wf-width="compact"\] \.wf-fleet-pills \{[^}]*flex-direction: column/,
    'compact census separates chip and search rows')
  assert.match(query, /\[data-wf-width="compact"\] \.wf-fleet-search \{[^}]*width: 100%/,
    'search remains visible at full width under the chip row')
  sdk.queries.list = { runs: [{ id: 'one', name: 'one', status: 'running' }], total: 1 }
  const pane = mod.WorkflowsPane({ landing: true })
  const [band] = find(pane, e => e.props?.className === 'wf-fleet-pills')
  const [chips] = find(band, e => e.props?.className === 'wf-fleet-chip-row')
  assert.ok(chips, 'the census has an explicit chip-row container')
  assert.deepEqual(find(chips, e => e.type === 'button').map(b => b.props.children),
    ['Running 1', 'Held 0', 'Interrupted 0', 'Done 0'])
  assert.equal(find(band, e => e.type === 'input' && e.props?.type === 'search').length, 1,
    'the one search input is separate from the chip scrollport')
  sdk.queries.list = { runs: [] }
})

check('status pills toggle independently without losing counts or history', () => {
  const cells = []
  const paint = () => render(() => mod.WorkflowsPane(), cells).tree
  const pills = () => find(paint(), e => e.type === 'button' && e.props['aria-pressed'] != null)
  const rows = () => find(paint(), e => e.props?.className === 'wf-fleet-row').map(e => e.props.children.props.run.status)
  sdk.queries.list = { runs: [] }
  assert.deepEqual(pills().map(p => p.props.children), ['Running 0', 'Held 0', 'Interrupted 0', 'Done 0'])
  sdk.queries.list = { runs: ['done','held','failed','running'].map(status => ({status,id:status})) }
  assert.deepEqual(rows(), ['running','held','failed','done'])
  pills()[2].props.onClick(); pills()[3].props.onClick()
  assert.deepEqual(rows(), ['running','held'])
  assert.deepEqual(pills().map(p => p.props['aria-pressed']), [true,true,false,false])
  assert.equal(pills()[2].props.children, 'Interrupted 1')
  pills()[2].props.onClick()
  assert.deepEqual(rows(), ['running','held','failed'])
  sdk.queries.list = { runs: [] }
})

check('held question stays primary and complete; fleet gate actions remain live', () => {
  const question = 'Can we release the exact build after the health check and operator review are complete?'
  const row = mod.PaneRow({ run: {
    id: 'h-primary', name: 'Release review', status: 'held', owner: { name: 'mira' },
    held_gate: { id: 'release', question, options: ['approve', 'hold'] }
  }, thisChat: false })
  const asks = find(row, e => String(e.props?.className || '').split(/\s+/).includes('wf-fleet-question-line'))
  assert.equal(asks.length, 1, 'the held question has its own visible-text role')
  assert.equal(asks[0].props.children, question, 'the exact question text reaches the renderer')
  assert.equal(asks[0].props.style.color, 'var(--ui-text-primary, #dbe0e5)', 'question inherits primary theme ink')
  assert.equal(find(row, e => typeof e.type === 'function' && e.type.name === 'GateActions').length, 1,
    'real decision controls stay on the fleet held row')
  assert.match(mod.MOTION_CSS, /\.wf-fleet-question-line\s*\{[^}]*display: block[^}]*white-space: normal[^}]*overflow-wrap: anywhere[^}]*overflow: visible/,
    'the primary question wraps without the secondary fact clamp or clipping')
})

check('rail density: 48px rows keep the pitch, a held question is never cut', () => {
  const css = String(mod.MOTION_CSS)
  // The ordinary rail row keeps the density win: two baselines in 48px.
  assert.match(css, /\[data-wf-width="narrow"\] \.wf-fleet-row \{[^}]*height: 48px[^}]*max-height: 48px[^}]*overflow: hidden/,
    'ordinary rail rows keep the real 48px pitch')
  // A held row's second line IS the question: it may not be chopped by that
  // ceiling (measured at 259px: second baseline clipped, no ellipsis).
  assert.match(css, /\[data-wf-width="narrow"\] \.wf-fleet-row:has\(\.wf-fleet-question-line\) \{[^}]*height: auto[^}]*max-height: none[^}]*overflow: visible/,
    'a held rail row takes its content height instead of clipping the question')
  // Bounded, but honestly: a visible ellipsis at three baselines, never a
  // mid-sentence chop, and the full text still reaches the answer door.
  assert.match(css, /\[data-wf-width="narrow"\] \.wf-fleet-question-line \{[^}]*line-clamp: 3[^}]*overflow: hidden/,
    'the rail question is bounded by an ellipsized clamp')
  const row = mod.PaneRow({ run: {
    id: 'h-rail', name: 'Release review', status: 'held',
    held_gate: { id: 'release', question: 'Ship the exact build?', options: ['approve'] }
  }, thisChat: false, widthTier: 'narrow' })
  const [q] = find(row, e => String(e.props?.className || '').split(/\s+/).includes('wf-fleet-question-line'))
  assert.equal(q.props.children, 'Ship the exact build?', 'the exact question text still reaches the renderer')
})

check('host PanelListRow releases its 28px single-line height for fleet rows', () => {
  const css = String(mod.MOTION_CSS)
  assert.match(css, /\.wf-rc11-root \.wf-fleet-row > \[data-panel-row\] \{[^}]*height: auto[^}]*min-height: 64px/,
    'fleet rows take content height instead of the host h-7 28px pitch')
  assert.match(css, /\.wf-rc11-root \.wf-fleet-row > \[data-panel-row\] > button \{[^}]*height: auto[^}]*min-height: 52px/,
    'the host row button grows with the identity and keeps the open target full-height')
  assert.match(css, /button > span:has\(\.wf-fleet-identity\) \{[^}]*white-space: normal[^}]*overflow: visible/,
    'the host title truncate no longer clips the multi-line fleet identity')
  assert.match(css, /\.wf-rc11-root \.wf-fleet-row > \[data-panel-row\] > span:has\(\.wf-fleet-meta-wrap\) \{[^}]*display: flex[^}]*align-items: center/,
    'the ledger meta stays vertically centered in the grown row')
})

check('continuation fade paints only while content sits below the cut', () => {
  const css = String(mod.MOTION_CSS)
  const listRule = css.match(/\[data-wf-width="narrow"\] \.wf-fleet-list \{[^}]*\}/)
  assert.ok(listRule, 'the narrow list rule exists')
  assert.ok(!/mask-image/.test(listRule[0]), 'the list carries no unconditional mask')
  assert.match(css, /\[data-wf-width="narrow"\] \.wf-fleet-list\.wf-fleet-fade \{[^}]*mask-image: linear-gradient\(180deg, #000 calc\(100% - 28px\), transparent\)/,
    'the fade rides the state class the measurement sets')
  const at = (scrollHeight, clientHeight, scrollTop) => mod.hasContentBelow({ scrollHeight, clientHeight, scrollTop })
  assert.equal(at(500, 500, 0), false, 'a fitted list paints no fade')
  assert.equal(at(600, 520, 80), false, 'a list scrolled to its end paints no fade')
  assert.equal(at(701, 520, 0), true, 'content below the cut paints the fade')
  assert.equal(at(700, 520, 0), true, 'one row below the cut is continuation')
  assert.equal(at(700, 520, 100), true, 'mid-scroll keeps the fade')
  assert.equal(at(null), false, 'no element, no claim')
  // The pane starts with the cue OFF and re-measures on scroll + resize; the
  // 32px band is not the fixed-height column's shock absorber.
  sdk.queries.list = { runs: [{ id: 'h2', name: 'Rel', status: 'held',
    held_gate: { id: 'sign', question: 'Ship it?', options: ['approve'] } }], total: 1 }
  const pane = mod.WorkflowsPane({ landing: false })
  const [list] = find(pane, e => String(e.props?.className || '').includes('wf-fleet-list'))
  assert.ok(list, 'the pane renders its fleet list')
  assert.ok(!String(list.props.className).includes('wf-fleet-fade'),
    'no fade class before the measure reports content below')
  assert.equal(typeof list.props.onScroll, 'function', 'scroll re-measures the continuation cue')
  const [band] = find(pane, e => e.props?.className === 'wf-fleet-band')
  assert.equal(band.props.style?.flex, '0 0 auto', 'the band keeps its 32px height in the fixed-height column')
  sdk.queries.list = { runs: [] }
})

check('same-count polls add and remove the continuation cue without a resize', () => {
  const cells = [], box = { clientHeight: 340, scrollTop: 0 }
  const runs = Array.from({length: 6}, (_, i) => ({ id: 'run' + i, status: 'running' }))
  function paint() {
    const { tree, commit } = render(() => mod.WorkflowsPane({ landing: false }), cells)
    const [list] = find(tree, e => String(e.props?.className || '').includes('wf-fleet-list'))
    const bands = find(tree, e => e.props?.className === 'wf-fleet-band').length
    box.scrollHeight = Math.max(box.clientHeight, 6 * 48 + 32 * bands)
    list.props.ref.current = box
    commit()
    return list.props.className.includes('wf-fleet-fade')
  }
  for (const finished of [0, 1, 6]) {
    sdk.queries.list = { runs: runs.map((r, i) => i < finished ? {...r, status: 'done'} : r) }
    paint()
    assert.equal(paint(), finished === 1, 'only the split list overflows')
  }
  sdk.queries.list = { runs: [] }
})

check('empty graph: one honest zero state, no dash cells, the actual end time survives', () => {
  sdk.queries.list = { runs: [] }
  // Render the record route for one detail and return its RunSummary element.
  const summaryFor = detail => {
    sdk.queries.run = detail
    mod.$selRun.set(detail.id)
    const page = mod.WorkflowsPage()
    const [rec] = find(page, e => typeof e.type === 'function' && e.type.name === 'RecordSurface')
    assert.ok(rec, `${detail.id} record route renders`)
    const surface = rec.type(rec.props)
    const [summaryNode] = find(surface, e => typeof e.type === 'function' && e.type.name === 'RunSummary')
    assert.ok(summaryNode, 'record carries its summary')
    return summaryNode.type(summaryNode.props)
  }
  const cellLabels = s => find(s, e => e.props?.className === 'wf-rec-cell-label').map(e => e.props.children)
  const cellValues = s => find(s, e => e.props?.className === 'wf-rec-cell-value').map(e => e.props.children)
  const empty = summaryFor({ id: 'empty-graph', status: 'interrupted', graph: { nodes: [] }, nodes: {}, nodes_done: 0, nodes_total: 0 })
  const said = texts(empty).join(' ')
  assert.ok(!said.includes('0 / — nodes'), `no malformed progress fraction: ${said}`)
  assert.equal((said.match(/No nodes published/g) || []).length, 1,
    `the zero state states what is absent exactly once: ${said}`)
  assert.ok(!said.includes('No graph yet.'), 'the canvas owns the full empty-state sentence; the summary does not duplicate it')
  assert.ok(!cellLabels(empty).includes('Elapsed') && !cellLabels(empty).includes('Cost'),
    `unavailable Elapsed and Cost cells are OMITTED, never dashed: ${cellLabels(empty)}`)
  assert.ok(!cellValues(empty).includes('—'),
    `no absent-mark dash cell in the zero-node ledger: ${cellValues(empty)}`)
  assert.ok(said.includes('Interrupted — no runner attached'),
    `the actual run state still rides the End cell: ${said}`)
  // A count without published definitions is still no published graph.
  const counted = summaryFor({ id: 'empty-graph', status: 'interrupted', graph: { nodes: [] }, nodes: {}, nodes_done: 0, nodes_total: 3 })
  assert.ok(texts(counted).join(' ').includes('No nodes published'), 'a count without a graph is not presented as a published graph')
  assert.equal(find(counted, e => e.props?.className === 'wf-rec-bar').length, 0,
    'no graph definitions means no fabricated progress segments, even with a nonzero total')
  // A closed zero-node run keeps the one fact it has: when it actually ended.
  const closed = new Date(Date.now() - 3 * 86400e3).toISOString()
  const done = summaryFor({ id: 'empty-done', status: 'done', graph: { nodes: [] }, nodes: {}, nodes_done: 0, nodes_total: 0,
    started: closed, updated: closed })
  const doneSaid = texts(done).join(' ')
  assert.ok(doneSaid.includes('finished 3d ago'), `the actual end time is stated: ${doneSaid}`)
  assert.ok(!doneSaid.includes('Done ·'), `a zero-node run never claims nodes finished: ${doneSaid}`)
  assert.ok(!cellValues(done).includes('—'), `no dash cells on the closed zero-node ledger: ${cellValues(done)}`)
  // Control: a PUBLISHED graph keeps its dash law and both metric cells.
  const graph = summaryFor({ id: 'graph-run', status: 'running', graph: { nodes: [{ id: 'a' }, { id: 'b' }] },
    nodes: { a: { status: 'done' } }, nodes_done: 1, nodes_total: 2 })
  assert.ok(cellLabels(graph).includes('Elapsed') && cellLabels(graph).includes('Cost'),
    `a published graph keeps both metric cells: ${cellLabels(graph)}`)
  assert.ok(cellValues(graph).includes('—'), `an unavailable metric on a published graph still reads the dash: ${cellValues(graph)}`)
  mod.$selRun.set(null); sdk.queries.run = null; sdk.queries.list = { runs: [] }
})

// -- R7 vs O-2: the wide-tier pick is a 380px OVERLAY on the canvas -----------
const recDetail = () => ({ id: 'demo-hold', status: 'held', graph: { nodes: [{ id: 'plan' }, { id: 'lanes', after: ['plan'] }] },
  nodes: { plan: { status: 'done' }, lanes: { status: 'done' } }, events: [] })
const surfaceAt = width => {
  // Drive the record body's measured tier: the harness has no layout, so the
  // ResizeObserver stands in for the browser's contentRect.
  const realRO = globalThis.ResizeObserver
  globalThis.ResizeObserver = class {
    constructor(cb) { this.cb = cb }
    observe() { this.cb([{ contentRect: { width } }]) }
    disconnect() {}
  }
  try {
    sdk.queries.run = recDetail()
    mod.$selRun.set('demo-hold'); mod.$selNode.set({ runId: 'demo-hold', nodeId: 'lanes' })
    const page = mod.WorkflowsPage()
    const [rec] = find(page, e => typeof e.type === 'function' && e.type.name === 'RecordSurface')
    assert.ok(rec, 'the record route renders RecordSurface')
    const cells = []
    const first = render(() => rec.type(rec.props), cells)
    const [firstBody] = find(first.tree, e => e.props?.className === 'wf-rec-body')
    assert.ok(firstBody.props.ref, 'the record body is the measured element')
    firstBody.props.ref.current = { id: 'record-body' }
    first.commit()
    const { tree } = render(() => rec.type(rec.props), cells)
    return tree
  } finally { globalThis.ResizeObserver = realRO }
}
const px = s => (typeof s === 'string' && /px$/.test(s.trim()) ? parseFloat(s) : NaN)

check('wide tier + pick: 380px overlay drawer, canvas reserves exactly 380', () => {
  const surface = surfaceAt(1180) // 1440 window under the 260px host rail
  const [body] = find(surface, e => e.props?.className === 'wf-rec-body')
  assert.ok(body, 'record body present')
  assert.equal(body.props['data-wf-width'], 'wide', 'the harness measures the wide tier (900-1499)')
  assert.equal(body.props['data-wf-drawer'], 'overlay',
    'R7: at the wide tier the panel OVERLAYS the canvas (O-2 names no waiver of the 380px drawer)')
  const style = body.props.style || {}
  assert.equal(style.gridTemplateColumns, 'minmax(0, 1fr) 380px', `the overlay track is R7's 380: ${style.gridTemplateColumns}`)
  const track = px(String(style.gridTemplateColumns).split(' ').at(-1))
  assert.equal(track, 380, `the track parses as 380px: ${style.gridTemplateColumns}`)
  // The canvas plate spans BOTH tracks (nothing is pushed), and it reserves the
  // drawer's exact width so the graph's measured plane is the visible area.
  const [canvas] = find(surface, e => e.props?.className === 'wf-rec-canvas')
  assert.equal(canvas.props.style?.gridColumn, '1 / -1', 'the canvas plate spans both tracks — the panel pushes nothing')
  const reserve = canvas.props.style?.paddingRight
  assert.equal(px(`${reserve}px`), track,
    `NO-OCCLUSION INVARIANT: the canvas reserves exactly the drawer track (${reserve} vs ${track}) — a card cannot be painted under the panel`)
  const isDrawer = e => typeof e.type === 'function' && e.type.name === 'NodePanel' // const Drawer = NodePanel
  assert.equal(find(surface, isDrawer).length, 1, 'exactly one node panel')
  assert.equal(find(canvas, isDrawer).length, 0, 'the panel is not stacked inside the canvas')
  const drawers = find(surface, e => /\bwf-rec-drawer\b/.test(e.props?.className || ''))
  assert.equal(drawers.length, 1, 'one drawer region')
  const d = drawers[0].props.style || {}
  // Track indices are STRINGS: a numeric gridColumn/gridRow is serialized as
  // `2px` by a style writer that appends px to numbers (the capture fixture's
  // does), which silently drops the placement and stacks the panel below.
  assert.equal(d.gridColumn, '2', 'the drawer sits in the reserved right track (string index)')
  assert.equal(canvas.props.style?.gridRow, '1', 'canvas and panel share row 1 (string index, never `1px`)')
  assert.equal(d.position, 'sticky', 'the panel stays in view while the canvas scrolls (same law as the xwide column)')
  assert.equal(d.borderLeft, '1px solid var(--wf-rule)', "R7's one hairline between panel and canvas")
  assert.equal(d.background, 'var(--wf-canvas)', 'the panel is opaque over the plate (no graph ink bleeds through)')
  assert.equal(d.boxSizing, 'border-box', '380 is the painted width, hairline included')
  assert.equal(d.overflowY, 'auto', 'a long node panel scrolls inside itself, never out of the fold')
  assert.equal(d.zIndex, 4, 'the panel paints above the canvas plate')
  mod.$selNode.set(null); mod.$selRun.set(null); sdk.queries.run = null
})
check('wide tier without a pick: no drawer, no reserve (the graph takes the width)', () => {
  sdk.queries.run = recDetail()
  mod.$selRun.set('demo-hold'); mod.$selNode.set(null)
  const page = mod.WorkflowsPage()
  const [rec] = find(page, e => typeof e.type === 'function' && e.type.name === 'RecordSurface')
  const surface = rec.type(rec.props)
  const [body] = find(surface, e => e.props?.className === 'wf-rec-body')
  assert.equal(body.props['data-wf-drawer'], 'stack', 'no pick, no drawer — the record stacks')
  assert.equal(body.props.style, undefined, `an unpicked wide record sets no overlay template: ${JSON.stringify(body.props.style)}`)
  const [canvas] = find(surface, e => e.props?.className === 'wf-rec-canvas')
  assert.equal(canvas.props.style, undefined, `an unpicked canvas reserves nothing: ${JSON.stringify(canvas.props.style)}`)
  assert.equal(find(surface, e => /\bwf-rec-drawer\b/.test(e.props?.className || '')).length, 0, 'no drawer region without a pick')
  mod.$selRun.set(null); sdk.queries.run = null
})
check('xwide/xxwide keep the three-region column — the overlay is 900-1499 only', () => {
  for (const width of [1600, 2300]) {
    const surface = surfaceAt(width)
    const [body] = find(surface, e => e.props?.className === 'wf-rec-body')
    assert.equal(body.props['data-wf-width'], width >= 2200 ? 'xxwide' : 'xwide', `tier at ${width}`)
    assert.equal(body.props['data-wf-drawer'], 'column', `R7's three-region column survives at ${width}`)
    // R7:169-172 — 420 at [1500,2200), 520 at >=2200. The stride is INLINE: the
    // emitted sheet's 460 literal is byte-pinned by the style-identity golden and
    // a layout lane may not edit that golden, so the sheet is a fallback only.
    const want = width >= 2200 ? 520 : 420
    const style = body.props.style || {}
    assert.equal(style.gridTemplateColumns, `minmax(0, 1fr) ${want}px`,
      `R7's ${want}px drawer track at ${width}: ${style.gridTemplateColumns}`)
    assert.equal(px(String(style.gridTemplateColumns).split(' ').at(-1)), want, `the track parses as ${want}px at ${width}`)
    // The column needs no reserve: the drawer is a TRACK, so the canvas's own
    // plane already ends where the drawer begins. A paddingRight here would
    // reserve the drawer twice and hand the graph a narrower plane than it paints.
    const [canvas] = find(surface, e => e.props?.className === 'wf-rec-canvas')
    assert.equal(canvas.props.style, undefined,
      `the column canvas reserves nothing — the track is the separation at ${width}: ${JSON.stringify(canvas.props.style)}`)
    const drawers = find(surface, e => /\bwf-rec-drawer\b/.test(e.props?.className || ''))
    assert.equal(drawers.length, 1, `one drawer region at ${width}`)
    assert.equal(drawers[0].props.style, undefined, `the xwide drawer keeps the sheet's sticky rule at ${width}`)
  }
  mod.$selNode.set(null); mod.$selRun.set(null); sdk.queries.run = null
})
check('R7 drawer stride: the 1500 and 2200 tier boundaries pick 420 then 520', () => {
  // The numbers R7 names, at the two edges — one tier measurement each side.
  for (const [width, tier, stride] of [[1499, 'wide', 380], [1500, 'xwide', 420],
    [2199, 'xwide', 420], [2200, 'xxwide', 520]]) {
    const surface = surfaceAt(width)
    const [body] = find(surface, e => e.props?.className === 'wf-rec-body')
    assert.equal(body.props['data-wf-width'], tier, `tier at ${width} is ${tier}`)
    const style = body.props.style || {}
    const cols = String(style.gridTemplateColumns || '')
    const track = px(cols.split(' ').at(-1))
    assert.equal(track, stride, `R7's drawer track at ${width} is ${stride}px: ${cols || '(sheet fallback)'}`)
    if (tier === 'wide') {
      // At 900-1499 the panel only exists with a pick, and it OVERLAYS: the
      // track and the canvas reserve are one number (380), never 420/520.
      const [canvas] = find(surface, e => e.props?.className === 'wf-rec-canvas')
      assert.equal(px(`${canvas.props.style?.paddingRight}px`), track,
        `the wide overlay reserves exactly its track at ${width} (${canvas.props.style?.paddingRight} vs ${track})`)
    }
  }
  mod.$selNode.set(null); mod.$selRun.set(null); sdk.queries.run = null
})
check('the overlay geometry is inline; the golden-pinned sheet gains no rule', () => {
  assert.ok(!/data-wf-drawer="overlay"/.test(src),
    'no overlay selector was added to the emitted stylesheet (tests/ship20-style-identity.golden.css pins its bytes)')
  assert.match(src, /\.wf-rec-body\[data-wf-drawer="column"\] > \.wf-rec-drawer \{[^}]*border-left: 1px solid var\(--wf-rule\)/,
    'the xwide column rule is untouched')
  // The sheet still carries the round-4 460 literal BECAUSE the golden pins those
  // bytes; the live 420/520 is inline. Both facts are asserted so a later round
  // cannot quietly promote the fallback back to the law (or edit the golden here).
  assert.match(src, /\.wf-rec-body\[data-wf-drawer="column"\] \{ display: grid; grid-template-columns: minmax\(0,1fr\) 460px/,
    'the golden-pinned sheet keeps its literal (byte-pinned; not the live stride)')
  assert.match(src, /const drawerTrack = tier === 'xxwide' \? 520 : 420/,
    "the live column stride is R7's 420 / 520, supplied inline")
  assert.ok(!/data-wf-drawer="column"\][^{]*\{[^}]*420px/.test(src),
    'no 420 literal was added to the emitted sheet (the fix is inline, the golden stays byte-identical)')
})

// -- M6 (frame 20): the compact summary strip must not clip its facts ---------
check('record summary publishes the measured tier to its own subtree', () => {
  // Measured on the real page (probe, 640 under the host rail): every cell
  // clipped — Progress 60/80, Elapsed 34/45, Cost 47/63, End 159/211 — because
  // the tier attribute rode the BODY, a SIBLING of the strip, so the sheet's
  // `[data-wf-width="compact"] .wf-rec-summary` wrap law never matched.
  const detail = { id: 'demo-hold', status: 'held', graph: { nodes: [{ id: 'plan' }, { id: 'lanes', after: ['plan'] }] },
    nodes: { plan: { status: 'done' }, lanes: { status: 'done' } }, events: [] }
  sdk.queries.run = detail
  mod.$selRun.set('demo-hold'); mod.$selNode.set(null)
  // The node harness has no layout: report the 380px record body the 640 ladder
  // width really measures, so useWidthTier lands on 'narrow'.
  const realRO = globalThis.ResizeObserver
  globalThis.ResizeObserver = class {
    constructor(cb) { this.cb = cb }
    observe() { this.cb([{ contentRect: { width: 380 } }]) }
    disconnect() {}
  }
  try {
    // RecordSurface owns the tier hook, and only a top-level draw gets hook
    // cells + a commit — expand the element the page returns, then paint again
    // on the cells the first commit's ResizeObserver wrote.
    const page = mod.WorkflowsPage()
    const [rec] = find(page, e => typeof e.type === 'function' && e.type.name === 'RecordSurface')
    assert.ok(rec, 'the record route renders RecordSurface')
    const cells = []
    const first = render(() => rec.type(rec.props), cells)
    // The stub renderer never mounts nodes, so hand the measured ref a stand-in
    // element: the tier effect only needs something to observe.
    const [firstBody] = find(first.tree, e => e.props?.className === 'wf-rec-body')
    assert.ok(firstBody.props.ref, 'the record body is the measured element')
    firstBody.props.ref.current = { id: 'record-body' }
    first.commit()
    const { tree } = render(() => rec.type(rec.props), cells)
    const [slot] = find(tree, e => e.props?.className === 'wf-rec-summary-slot')
    assert.ok(slot, 'the summary rides a slot that can see the measured tier')
    assert.equal(slot.props['data-wf-width'], 'narrow', `the slot publishes the record tier: ${slot.props['data-wf-width']}`)
    const [summaryNode] = find(slot, e => typeof e.type === 'function' && e.type.name === 'RunSummary')
    assert.ok(summaryNode, 'the strip itself rides inside the slot')
    const strip = summaryNode.type(summaryNode.props)
    const values = find(strip, e => e.props?.className === 'wf-rec-cell-value').map(e => e.props.children)
    assert.equal(values.length, 4, `the four facts still paint: ${values}`)
    assert.equal(values[0], '2 / 2 nodes', `progress is the whole fraction: ${values[0]}`)
    assert.ok(values.every(v => typeof v === 'string' && v && !v.endsWith('\\u2026') && !v.endsWith('…')),
      `no cell carries an ellipsis: ${values}`)
    const [body] = find(tree, e => e.props?.className === 'wf-rec-body')
    assert.equal(body.props['data-wf-width'], 'narrow', 'the body still publishes the same tier')
    // The wrap law the slot makes live is the one that grows the strip instead
    // of shrinking its cells into ellipses.
    assert.match(mod.MOTION_CSS,
      /\[data-wf-width="compact"\] \.wf-rec-summary, \[data-wf-width="narrow"\] \.wf-rec-summary \{[^}]*flex-wrap: wrap/,
      'the compact/narrow summary wraps rather than clipping')
  } finally {
    globalThis.ResizeObserver = realRO
  }
  mod.$selNode.set(null); mod.$selRun.set(null); sdk.queries.run = null
})
check('steer head evidence cell wraps in the narrow drawer, rows unchanged', () => {
  assert.match(src, /steerCell\(ev, undefined, title, head \? \{ whiteSpace: 'normal' \} : undefined\)/,
    'the head evidence cell may take a word-boundary break when the 380 track cannot hold it')
  assert.match(src, /\.wf-rec-drawer \.wf-steer\.is-head > \* \{ white-space: nowrap; \}/,
    'the sheet keeps the 460-track law it was measured on; the 380 break is inline')
  assert.match(src, /\.wf-steer > :nth-child\(-n\+2\) \{ white-space: nowrap; \}/,
    'the two fixed tracks (stage, exact count) never wrap')
})
check('no drawer overlay selector lives in the emitted sheet', () => {
  // The one sheet block that must never exist: an overlay RULE would sit
  // outside the measured tier and outside the reserve. The wide-tier overlay is
  // inline geometry on the record body/canvas/drawer only.
  assert.ok(!/\.wf-rec-body\[data-wf-drawer=.overlay.\]/.test(src), 'no overlay drawer selector in the sheet')
})

// -- band-wrap return wires take the source's own gutter ----------------------
const grab = name => {
  const i = src.indexOf(`function ${name}(`)
  if (i < 0) throw new Error(`no ${name}`)
  let depth = 0, j = src.indexOf(') {', i) + 2
  for (; j < src.length; j++) if (src[j] === '{') depth++; else if (src[j] === '}' && --depth === 0) break
  return src.slice(i, j + 1)
}
// The wire router is the MODULE's export (import-with-stub harness).
const { routeEdge } = await loadPlugin()
const legs = d => {
  const t = d.match(/[MHV]|-?\d+(?:\.\d+)?/g); const out = []; let x = 0, y = 0, i = 0
  while (i < t.length) {
    const op = t[i++]
    if (op === 'M') { x = +t[i++]; y = +t[i++] } else if (op === 'H') { const nx = +t[i++]; out.push({ k: 'H', y, a: Math.min(x, nx), b: Math.max(x, nx) }); x = nx } else if (op === 'V') { const ny = +t[i++]; out.push({ k: 'V', x, a: Math.min(y, ny), b: Math.max(y, ny) }); y = ny }
  }
  return out
}
const pierces = (d, rects, skip) => legs(d).some(s => Object.entries(rects).some(([id, r]) => !skip.includes(id) && (s.k === 'H'
  ? s.y > r.y && s.y < r.y + r.h && s.b > r.x && s.a < r.x + r.w
  : s.x > r.x && s.x < r.x + r.w && s.b > r.y && s.a < r.y + r.h)))
// Two bands at the 20-ladder's 1440 geometry: band 1 = plan | lanes | arms;
// band 2 = summarize | ship | archive. A wrap from the MIDDLE column (lanes)
// back to band 2's first column must not run out past the arms column.
const R = {
  plan: { x: 48, y: 20, w: 300, h: 62 }, lanes: { x: 396, y: 20, w: 300, h: 62 },
  arm0: { x: 744, y: 20, w: 182, h: 66 }, arm1: { x: 744, y: 112, w: 182, h: 66 },
  summarize: { x: 48, y: 260, w: 300, h: 80 }, ship: { x: 396, y: 260, w: 300, h: 62 }, archive: { x: 744, y: 260, w: 300, h: 80 }
}
check('band wrap from a middle column leaves through its own gutter', () => {
  const r = R.lanes, t = R.summarize
  const d = routeEdge(r.x + r.w, r.y + 31, t.x, t.y + 40, R, ['lanes', 'summarize'])
  const maxX = Math.max(...legs(d).map(s => s.k === 'H' ? s.b : s.x))
  assert.ok(maxX <= r.x + r.w + 24, `the return stays in lanes' right gutter (max x ${maxX} <= ${r.x + r.w + 24}): ${d}`)
  assert.ok(!pierces(d, R, ['lanes', 'summarize']), `no unrelated card is pierced: ${d}`)
})
check('band wrap from the last column is no longer than before (16 non-regression)', () => {
  const r = R.archive, t = { x: 48, y: 420, w: 300, h: 62 }
  const rects = { ...R, next: t }
  const d = routeEdge(r.x + r.w, r.y + 40, t.x, t.y + 31, rects, ['archive', 'next'])
  const maxH = Math.max(...legs(d).filter(s => s.k === 'H').map(s => s.b - s.a))
  const gridRight = Math.max(...Object.values(rects).map(q => q.x + q.w))
  assert.ok(maxH <= gridRight + 24 - (t.x - 16), `longest leg ${maxH} never exceeds the old right-gutter sweep: ${d}`)
  assert.ok(!pierces(d, rects, ['archive', 'next']), `no unrelated card is pierced: ${d}`)
})
check('band wrap with a walled gutter still pierces nothing', () => {
  // a card straddling lanes' right gutter below band 1 walls the short lane
  const rects = { ...R, wall: { x: 690, y: 150, w: 60, h: 90 } }
  const r = R.lanes, t = R.summarize
  const d = routeEdge(r.x + r.w, r.y + 31, t.x, t.y + 40, rects, ['lanes', 'summarize'])
  assert.ok(!pierces(d, rects, ['lanes', 'summarize']), `the route pierces nothing: ${d}`)
})

// -- stale/interrupted glyph lookup ------------------------------------------
// est-6zkip (tone table, REVISIONS item 19 / O-2(a)): `!` is licensed to the
// VERDICT alarms (budget/stale) only. An interrupted run is a calm neutral, so
// it leads with the neutral em-dash — and neither may ever fall back to the
// pending ⋯ (the r4 regression this guard was born from).
check('stale leads with ! and interrupted with the neutral em-dash, never the pending ⋯', () => {
  for (const [status, glyph] of [['stale', '!'], ['interrupted', '\u2014']]) {
    const card = mod.NodeCard({ runId: 'r', def: { id: 'embed' }, st: { status }, gate: null, events: [] })
    const glyphs = find(card, e => e.props?.['aria-hidden'] === true && typeof e.props.children === 'string')
      .map(e => e.props.children)
    assert.ok(glyphs.includes(glyph), `${status} card glyphs: ${JSON.stringify(glyphs)}`)
    assert.ok(!glyphs.includes('⋯'), `${status} card never reads pending: ${JSON.stringify(glyphs)}`)
  }
  const pending = mod.NodeCard({ runId: 'r', def: { id: 'later' }, st: { status: 'pending' }, gate: null, events: [] })
  assert.ok(find(pending, e => e.props?.['aria-hidden'] === true && e.props.children === '⋯').length === 1, 'positive control: pending stays ⋯')
})

// -- verdict lift (est-6zkip delta 1) ----------------------------------------
// Tone law (c): verdict-carrying terminations (done/partial/failed) paint the
// LIFTED plate; every other state, and every inspection reframe, stays on the
// flat tier, and selection outranks both. The token existed with zero
// consumers, so the 19-gallery capture measured three verdict cards on the
// same #0e0f12 as non-verdicts.
check('done/partial/failed cards take the verdict-lift plate; other states stay flat', () => {
  const bg = props => mod.NodeCard({ runId: 'r', def: { id: 'n' }, gate: null, events: [], ...props }).props.style.background
  for (const status of ['done', 'partial', 'failed']) {
    assert.equal(bg({ st: { status } }), 'var(--wf-verdict-lift)', `${status} card lifts`)
  }
  for (const status of ['running', 'pending', 'waiting', 'stopped', 'skipped', 'cancelled']) {
    assert.equal(bg({ st: { status } }), 'var(--wf-card-lift)', `${status} card stays flat`)
  }
  assert.equal(bg({ st: { status: 'done' }, selected: true }), 'var(--wf-selected)', 'selection outranks the verdict lift')
})

// -- 26 med: the rail row backing the open record is marked -------------------
check('the open run\'s fleet row carries aria-current (selection plate)', () => {
  const runs = [{ id: 'a', name: 'A', status: 'done', updated: '2026-11-24T00:00:00Z' },
    { id: 'b', name: 'B', status: 'done', updated: '2026-11-24T00:00:00Z' }]
  sdk.queries.list = { runs, total: 2 }
  mod.$selRun.set('b')
  const pane = mod.WorkflowsPane({})
  const rows = find(pane, e => e.props?.className === 'wf-fleet-row')
  assert.equal(rows.length, 2, 'two fleet rows')
  const cur = rows.filter(e => e.props['aria-current'] === 'true').map(e => e.props.children.props.run.id)
  assert.deepEqual(cur, ['b'], 'exactly the open run is current')
  mod.$selRun.set(null)
  const none = find(mod.WorkflowsPane({}), e => e.props?.className === 'wf-fleet-row' && e.props['aria-current'] === 'true')
  assert.equal(none.length, 0, 'no record open, no current row')
  sdk.queries.list = { runs: [] }
})

// -- 20 ladder: a gate card's body (question, ledger line, options) hangs
// below its measured box; a return trunk must not run through it.
check('band wrap clears a gate card\'s overflowing body (hb), ports still on h', () => {
  // the 1440 rig geometry, plane-relative: summarize -> ship wraps band 1 -> 2;
  // sign's box is 96px but its body ink reaches 283px below its top
  const G = {
    'lanes.0': { x: 24, y: 125, w: 182, h: 44 }, 'lanes.1': { x: 24, y: 217, w: 182, h: 44 },
    'lanes.2': { x: 24, y: 309, w: 182, h: 45 },
    'lanes.3': { x: 24, y: 402, w: 182, h: 44 }, 'lanes.4': { x: 24, y: 494, w: 182, h: 44 },
    'lanes.5': { x: 24, y: 586, w: 182, h: 44 },
    summarize: { x: 254, y: 125, w: 300, h: 81 }, sign: { x: 254, y: 254, w: 300, h: 96, hb: 283 },
    ship: { x: 24, y: 654, w: 300, h: 96 }
  }
  const s = G.summarize, t = G.ship
  const d = routeEdge(s.x + s.w, s.y + 40, t.x, t.y + 48, G, ['summarize', 'ship'])
  const body = { sign: { ...G.sign, h: G.sign.hb } }
  assert.ok(!pierces(d, body, []), `the trunk runs under sign's options, not through them: ${d}`)
  assert.ok(!pierces(d, G, ['summarize', 'ship']), `no unrelated box is pierced: ${d}`)
  assert.match(d, /^M 554 165 /, 'the source port stays at the box mid-height')
})

// -- review33 F7/F8/F9 (R5): the narrow rail's bands, the empty-list line and
// the scope copy. The tier is pinned by loading the SAME source with
// useWidthTier's initial state set to 'narrow' (the reviewer's mut8 shape) —
// no ResizeObserver exists under this harness, so the tier can only be pinned
// at the source.
{
  const TIER_INIT = "const [tier, setTier] = useState('wide')"
  assert.equal(src.split(TIER_INIT).length - 1, 1, 'the tier pin has exactly one anchor')
  const narrowSrc = src.replace(TIER_INIT, "const [tier, setTier] = useState('narrow')")
  const narrowModPath = join(tmp, 'plugin-under-test-narrow.mjs')
  writeFileSync(narrowModPath, narrowSrc
    .replaceAll("'@hermes/plugin-sdk'", JSON.stringify(pathToFileURL(sdkPath).href))
    .replaceAll("'react'", JSON.stringify(pathToFileURL(reactPath).href))
    .replaceAll("'react/jsx-runtime'", JSON.stringify(pathToFileURL(jsxPath).href)))
  const narrow = await import(pathToFileURL(narrowModPath).href)

  const bandTexts = tree => find(tree, e => e.props?.className === 'wf-fleet-band').map(e => e.props.children)
  const pills = tree => find(tree, e => e.type === 'button' && e.props['aria-pressed'] != null)

  check('narrow rail scrolls directly and selects through one full-row button', () => {
    sdk.queries.list = { runs: ['stopped', 'held', 'running', 'done'].map(status => ({ id: status, name: status, status })) }
    const tree = narrow.WorkflowsPane({})
    assert.deepEqual(bandTexts(tree), ['Running · 1', 'Held · 1', 'Interrupted · 1', 'Done · 1'])
    assert.equal(find(tree, e => e.type === sdk.ScrollArea).length, 0, 'no second SDK viewport around the scrolling rail')
    const [list] = find(tree, e => e.props?.className?.split(' ').includes('wf-fleet-list'))
    assert.equal(typeof list.props.onScroll, 'function')
    const row = narrow.PaneRow({widthTier: 'narrow', run: {id: 'stop', name: 'A long title', status: 'stopped'}})
    assert.equal(row.type, 'button')
    assert.equal(row.props.style.height, '100%')
    assert.equal(find(row.props.children, e => e.type === 'button').length, 0)
    row.props.onClick()
    assert.equal(narrow.$selRun.get(), 'stop')
    sdk.queries.list = {runs: []}
  })

  check('narrow rail paints no zero-count band (F7)', () => {
    sdk.queries.list = { runs: ['running', 'held', 'done'].map((status, i) => ({ id: `r${i}`, name: `r${i}`, status })) }
    const tree = narrow.WorkflowsPane({})
    const bands = bandTexts(tree)
    assert.ok(bands.includes('Running · 1') && bands.includes('Held · 1') && bands.includes('Done · 1'),
      `non-empty sections keep their bands: ${JSON.stringify(bands)}`)
    assert.ok(!bands.some(b => /· 0$/.test(b)), `no zero-count band is painted at narrow: ${JSON.stringify(bands)}`)
    assert.equal(bands.length, 3, `one band per non-empty section, got ${JSON.stringify(bands)}`)
    sdk.queries.list = { runs: [] }
  })

  check('hiding every pill paints an explicit no-categories line (F8)', () => {
    const cells = []
    sdk.queries.list = { runs: [{ id: 'r0', name: 'r0', status: 'running' }] }
    const paint = () => render(() => narrow.WorkflowsPane(), cells).tree
    assert.equal(bandTexts(paint()).length, 1, 'one band before any pill is hidden')
    for (let i = 0; i < 4; i++) pills(paint())[i].props.onClick()
    const tree = paint()
    assert.equal(bandTexts(tree).length, 0, 'all four categories hidden -> no bands')
    const said = texts(tree).join(' ')
    assert.match(said, /No categories shown/, `an empty column says what happened: ${said}`)
    // the hidden set is spelled out, not a bare ratio
    assert.match(said, /filtered hidden: running, held, interrupted, done/,
      `the scope line names the hidden categories: ${said}`)
    assert.ok(!/3\/4 categories/.test(said), `no bare ratio copy: ${said}`)
    sdk.queries.list = { runs: [] }
  })

  check('the dead narrow hide for the filter band is gone (F9)', () => {
    assert.ok(!/\[data-wf-width="narrow"\] \.wf-fleet-pills/.test(src),
      'the narrow .wf-fleet-pills/.wf-fleet-search hide is deleted (the band never renders there)')
    assert.ok(!/\[data-wf-width="narrow"\] \.wf-fleet-search/.test(src),
      'no narrow search hide survives either')
  })
}

console.log(failures ? `r5 layout FAIL (${failures})` : 'r5 layout ALL PASS')
process.exit(failures ? 1 : 0)