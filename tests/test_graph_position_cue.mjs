// M5 (frame 16): the whole-graph POSITION cue, focused.
//   P-1  the census is measured off the LIVE card boxes against the scroller's
//        viewport — 12 / 12 with everything on screen, a smaller count after a
//        pan, one bigger-than-screen card at Pill still counted.
//   P-2  it is POSITION, not progress: the copy names "visible marks" and the
//        progress fraction (nodes_done / nodes_total) is not an input.
//   P-3  it is inert chrome: no tabindex, no key/click handler, no live region,
//        pointer events pass through — and the canvas still answers '+'/'-'
//        (keyboard zoom) with the cue mounted.
// The real desktop/plugin.js loads against the test_r5_layout stub set (SDK +
// react with a dependency-aware effect queue) and a hand-built rAF/ResizeObserver
// shim, so the assertions read the shipped mechanism, not a copy of it.
import assert from 'node:assert/strict'
import { readFileSync, writeFileSync, mkdtempSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join, dirname } from 'node:path'
import { pathToFileURL } from 'node:url'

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
export const SIDEBAR_NAV_AREA = 'sidebar.nav', STATUSBAR_AREAS = { statusBar: { left: 'a', right: 'b' } }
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
  cell.deps = deps && [...deps]
}
export const useMemo = f => f(), useCallback = f => f, useLayoutEffect = () => {}
export default { useEffect, useId, useRef, useState, useMemo, useCallback, useLayoutEffect }
`
const stubJsx = `
export const jsx = (type, props, key) => ({ type, props: props || {}, key })
export const jsxs = jsx
export const Fragment = 'Fragment'
`
const tmp = mkdtempSync(join(tmpdir(), 'wf-position-cue-'))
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

// The desktop half measures in the browser; node needs the two globals it
// reaches for. rAF runs eagerly so a scheduled re-read lands in the same commit.
const queue = []
globalThis.requestAnimationFrame = fn => { fn(); return ++queue.length }
globalThis.cancelAnimationFrame = () => {}
globalThis.ResizeObserver = class { observe() {} unobserve() {} disconnect() {} }

const mod = await import(pathToFileURL(modPath).href)
const { render } = await import(pathToFileURL(reactPath).href)

// -- tiny tree helpers (test_r5_layout shape) ---------------------------------
const texts = n => {
  if (n == null || n === false) return []
  if (typeof n === 'string' || typeof n === 'number') return [String(n)]
  if (Array.isArray(n)) return n.flatMap(texts)
  if (typeof n === 'object') {
    const p = n.props ?? {}
    return [p.children].flatMap(texts)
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

// -- fake DOM: a scroller, a transformed plane, and its [data-node] cards -----
const rect = (left, top, right, bottom) => ({ left, top, right, bottom, width: right - left, height: bottom - top })
const card = (id, r) => ({ dataset: { node: id }, getBoundingClientRect: () => r, querySelectorAll: () => [] })
function planeOf(cards, planeRect, viewRect) {
  const outer = {
    clientWidth: viewRect.width, clientHeight: viewRect.height,
    getBoundingClientRect: () => viewRect,
    addEventListener() {}, removeEventListener() {}
  }
  const plane = {
    getBoundingClientRect: () => planeRect,
    querySelectorAll: sel => (sel === '[data-node]' ? cards : []),
    addEventListener() {}, removeEventListener() {},
    parentElement: outer
  }
  return plane
}

// P-1: the geometry contract on pure boxes ------------------------------------
check('P-1 census counts live marks: whole graph, panned, Pill, threshold', () => {
  const view = rect(0, 0, 1200, 800)
  const grid = []
  for (let i = 0; i < 12; i++) {
    grid.push({ id: `n${i}`, left: 20 + (i % 3) * 320, top: 20 + Math.floor(i / 3) * 120,
      right: 20 + (i % 3) * 320 + 300, bottom: 20 + Math.floor(i / 3) * 120 + 96 })
  }
  assert.deepEqual(mod.marksInView(grid, view), { seen: 12, total: 12, whole: true },
    'twelve cards inside the viewport read as the whole graph')
  // Pan right: the third column falls past the 700px edge (40px sliver = 13%).
  assert.deepEqual(mod.marksInView(grid, rect(0, 0, 700, 800)), { seen: 8, total: 12, whole: false },
    'a panned viewport counts only what it shows')
  // Pill: one card bigger than the whole screen still reads as a visible mark.
  const pill = [{ id: 'p', left: -200, top: -100, right: 1100, bottom: 900 },
    ...grid.slice(1).map(b => ({ ...b, left: b.left + 9000, right: b.right + 9000 }))]
  const atPill = mod.marksInView(pill, rect(0, 0, 700, 500))
  assert.equal(atPill.seen, 1, `a card larger than the viewport is still one visible mark (${atPill.seen})`)
  assert.equal(atPill.total, 12, 'the graph total never shrinks to the visible count')
  assert.equal(atPill.whole, false, 'a card cut off by the viewport is not the whole graph')
  // The 50% rule: exactly half keeps the mark, 49.7% drops it.
  assert.equal(mod.marksInView([{ id: 'h', left: 550, right: 850, top: 0, bottom: 100 }], rect(0, 0, 700, 500)).seen, 1)
  assert.equal(mod.marksInView([{ id: 'h', left: 551, right: 851, top: 0, bottom: 100 }], rect(0, 0, 700, 500)).seen, 0)
  // One node painting several boxes (fan arms) is one mark; zero-area boxes are none.
  const dup = [{ id: 'a', left: 0, top: 0, right: 50, bottom: 50 },
    { id: 'a', left: 5000, top: 5000, right: 5050, bottom: 5050 },
    { id: 'z', left: 10, top: 10, right: 10, bottom: 10 }]
  assert.deepEqual(mod.marksInView(dup, view), { seen: 1, total: 1, whole: false },
    'duplicate arm boxes dedupe by node id; a zero-area box is not a mark')
})

// P-2: the copy is position, never progress ----------------------------------
check('P-2 cue copy names visible marks and never the progress fraction', () => {
  assert.equal(mod.markCueText({ seen: 12, total: 12, whole: true }), '12 / 12 visible marks · Whole graph')
  assert.equal(mod.markCueText({ seen: 7, total: 12, whole: false }), '7 / 12 visible marks · part of graph')
  // A 6/12-complete run whose twelve marks are all on screen reads 12 / 12.
  const cue = mod.markCueText({ seen: 12, total: 12, whole: true })
  assert.ok(!/\b(done|complete|completed|finished|failed)\b/.test(cue), `no progress vocabulary: ${cue}`)
  // Source: the cue's plumbing never reads the run's completion counters.
  const block = src.slice(src.indexOf('function useMarkCensus('), src.indexOf('export function GraphView('))
  assert.ok(block.length > 0, 'position-cue block located')
  assert.ok(!/nodes_done|nodes_total|nodes_completed/.test(block), 'progress counters are not an input to the cue')
  const gv = src.slice(src.indexOf('export function GraphView('), src.indexOf('const cols = columnGroups('))
  assert.ok(!/nodes_done/.test(gv), 'GraphView does not feed nodes_done into the census')
})

// P-3: inert chrome + live pipeline, rendered through the real module ---------
const detail = {
  id: 'cue-run', status: 'running', updated: '2026-12-13T00:00:00Z', owner: 'hermes',
  nodes_done: 6, nodes_total: 12,
  graph: {
    nodes: Array.from({ length: 12 }, (_, i) => ({ id: `n${i}`, after: i ? [`n${i - 1}`] : [] })),
    edges: []
  },
  nodes: {}, events: [], metrics: {}
}
const draw = () => mod.GraphView({ detail })
const planeRect = rect(0, 0, 1920, 900)
const viewRect = rect(0, 0, 1200, 800)
const cards = Array.from({ length: 12 }, (_, i) => card(`n${i}`,
  rect(20 + (i % 3) * 320, 20 + Math.floor(i / 3) * 120, 20 + (i % 3) * 320 + 300, 20 + Math.floor(i / 3) * 120 + 96)))
const cells = []
const first = render(draw, cells)
const planeEl = find(first.tree, e => e.props?.ref && String(e.props?.className || '').includes('items-start flex-col'))[0]
check('P-3 the canvas plane still hands GraphView its ref (measurement seam)', () => {
  assert.ok(planeEl, 'the transformed plane element is reachable')
  planeEl.props.ref.current = planeOf(cards, planeRect, viewRect)
})
first.commit()
const second = render(draw, cells)
// The cue is a component element in the stub tree; render it the way React
// would so the assertions read MarkCue's own output.
const cueEl = n => find(n, e => e.props?.census !== undefined)[0]
const cue = () => { const el = cueEl(second.tree); return el ? el.type(el.props) : null }

check('P-3 the cue renders the measured census in the chip strip', () => {
  const el = cueEl(second.tree)
  const c = cue()
  assert.ok(el, 'the position cue is mounted in the rendered tree')
  assert.ok(c, 'the cue component renders')
  assert.equal(c.props['data-wf-marks'], '12')
  assert.equal(c.props['data-wf-marks-total'], '12')
  assert.equal(c.props['data-wf-marks-whole'], '1')
  assert.equal(texts(c).join(' '), '● 12 / 12 visible marks · Whole graph')
  const strip = find(second.tree, e => e.props?.style?.position === 'sticky' && e.props?.style?.display === 'flex')[0]
  assert.ok(strip, 'the cue lives in the existing sticky chip row')
  assert.equal(strip.props.children.filter(Boolean)[0], el, 'the cue leads the strip, left of the level chips')
  assert.equal(strip.props.children.filter(Boolean).length, 4, 'three level chips still follow the cue')
})

check('P-3 the cue is inert: no focus, no keys, no live region, clicks pass through', () => {
  const c = cue()
  const style = c.props.style
  assert.equal(style.pointerEvents, 'none', 'pointer events pass through the cue')
  assert.equal(style.userSelect, 'none', 'the cue is not text to select')
  assert.ok(!('tabIndex' in c.props), 'the cue is not focusable')
  for (const k of ['onKeyDown', 'onClick', 'onFocus', 'role', 'aria-live']) {
    assert.ok(!(k in c.props), `the cue carries no ${k}`)
  }
  assert.equal(c.props.children[0].props['aria-hidden'], 'true', 'the dot is decorative')
})

check('P-3 keyboard zoom still works with the cue mounted', () => {
  const outer = find(second.tree, e => e.props?.['data-graph-run'] === 'cue-run')[0]
  assert.ok(outer, 'the scrolling canvas wrapper renders')
  assert.equal(typeof outer.props.onKeyDown, 'function', 'the canvas keeps its key handler')
  assert.equal(outer.props.tabIndex, 0, 'the canvas stays keyboard reachable')
  outer.props.onKeyDown({ key: '+', target: { tagName: 'DIV' }, preventDefault() {} })
  const third = render(draw, cells)
  const plane = find(third.tree, e => e.props?.ref && String(e.props?.className || '').includes('items-start flex-col'))[0]
  assert.ok(plane, 'the plane re-renders after the key')
  const transform = plane.props.style.transform
  assert.match(transform, /scale\(1\.2\)/, `'+' still zooms the plane (${transform})`)
  assert.ok(cueEl(third.tree), 'the cue survives the camera change')
})

check('P-3 an empty graph renders the honest empty block, never a 0/0 cue', () => {
  const empty = mod.GraphView({ detail: { ...detail, graph: { nodes: [], edges: [] } } })
  assert.ok(texts(empty).includes('No graph yet'), 'the empty block still renders')
  assert.equal(find(empty, e => e.props?.census !== undefined).length, 0, 'no census is measured without marks')
  assert.equal(find(empty, e => e.props?.['data-wf-marks'] !== undefined).length, 0, 'no 0 / 0 claim')
})

console.log(failures ? `position cue FAIL (${failures})` : 'position cue ALL PASS')
process.exit(failures ? 1 : 0)
