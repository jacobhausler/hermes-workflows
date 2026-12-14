// H1 (frame 06, cold mount): the dock-band publisher follows the strip's OWN
// lifetime, not just the pair key.
//
// The open defect (cold-1440/640 runs): the strip renders NULL until a pair
// owns runs. On a cold mount the first commit has no owned rows, railRef is
// null, and an effect keyed on [pairKey] alone exits there — the pair key never
// moves again when the census lands, so the observer never attaches and
// $toastLift stays 0. The held toast then docks at its plain 28px inset and
// paints over the running pill (1440: 308x30; 640: all three pills).
//
// The real desktop/plugin.js SessionStrip runs against SDK/react stubs with a
// dependency-aware effect queue, so the assertions read the shipped effect and
// its real dep array. This file is the cold-lifetime half of
// tests/test_rc11_toast_dock_clear_h1.mjs (which pins placement + copy).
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
export const queries = { list: null, run: null }
export const useMutation = () => ({ isPending: false, mutate: () => {} })
export const useQuery = q => (Array.isArray(q.queryKey) && q.queryKey[1] === 'run'
  ? { data: queries.run, error: null }
  : { data: queries.list, error: null })
export const useQueryClient = () => ({ invalidateQueries: () => {} })
export const useValue = a => (a && typeof a.get === 'function' ? a.get() : null)
export const ctxRestStub = () => Promise.reject(new Error('no backend in test'))
`
// React stub with real dep semantics: an effect whose deps changed runs its
// previous cleanup, then the new body, which may register a fresh cleanup.
// Commit order matches the browser: refs are attached before effects run.
const stubReact = `
let frame
export function render(draw, cells) {
  frame = { cells, index: 0, queue: [] }
  let tree
  try { tree = draw() } finally { const q = frame.queue; frame = null; return { tree, queue: q } }
}
const slot = () => frame ? (frame.cells[frame.index++] ??= {}) : {}
export const useId = () => 't-0'
export const useRef = current => (slot().ref ??= { current })
export function useState(init) {
  const cell = slot()
  if (!('value' in cell)) cell.value = typeof init === 'function' ? init() : init
  return [cell.value, next => { cell.value = typeof next === 'function' ? next(cell.value) : next }]
}
export function useEffect(fn, deps) {
  if (!frame) return
  const cell = slot()
  const changed = !cell.deps || !deps || deps.length !== cell.deps.length
    || deps.some((d, i) => !Object.is(d, cell.deps[i]))
  cell.deps = deps && [...deps]
  if (changed) frame.queue.push({ cell, fn })
}
export const useMemo = f => f(), useCallback = f => f, useLayoutEffect = () => {}
export default { useEffect, useId, useRef, useState, useMemo, useCallback, useLayoutEffect }
`
const stubJsx = `
export const jsx = (type, props, key) => ({ type, props: props || {}, key })
export const jsxs = jsx
export const Fragment = 'Fragment'
`

const tmp = mkdtempSync(join(tmpdir(), 'wf-strip-lifetime-'))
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
const react = await import(pathToFileURL(reactPath).href)

// -- the browser surfaces the effect measures through ------------------------
globalThis.window = { innerHeight: 1000 }
const observers = []
globalThis.ResizeObserver = class {
  constructor(cb) { this.cb = cb; this.targets = []; this.disconnected = false; observers.push(this) }
  observe(el) { this.targets.push(el) }
  disconnect() { this.disconnected = true }
}

let failures = 0
const check = (name, fn) => {
  try { fn(); console.log(`PASS ${name}`) } catch (e) { failures++; console.log(`FAIL ${name}: ${e.message}`) }
}
const commit = queue => { for (const { cell, fn } of queue) { if (cell.cleanup) cell.cleanup(); cell.cleanup = fn() || null } }
const draw = (cells) => react.render(() => mod.SessionStrip(), cells)
const box = (top, height = 107) => () => ({ left: 274, top, width: 1152, height, bottom: top + height, right: 1426 })
const run = (id, extra = {}) => ({ id, name: id, status: 'running', owner: { session_id: 'sess-live' }, ...extra })
const setCensus = runs => { sdk.queries.list = runs === null ? null : { runs } }

sdk.atoms.focusedSessionId.set('sess-live')

check('cold skeleton: no owned rows -> strip renders nothing, band stays 0', () => {
  setCensus(null)
  const cells = []
  const { tree, queue } = draw(cells)
  assert.equal(tree, null, 'the strip renders null before the census lands')
  commit(queue)
  assert.equal(mod.$toastLift.get(), 0, 'nothing mounted publishes no dock band')
  assert.equal(observers.length, 0, 'no observer is armed against an absent element')
})

check('late arrival: the census landing arms the observer and publishes the band', () => {
  const cells = []
  setCensus(null)
  const cold = draw(cells)
  commit(cold.queue)
  assert.equal(mod.$toastLift.get(), 0)

  // skeleton -> running: the same pair key, the strip mounts for the first time
  observers.length = 0
  setCensus([run('demo-hold'), run('demo-incident')])
  const live = draw(cells)
  assert.ok(live.tree && live.tree.props.ref, 'the strip now renders its root with the rail ref')
  const el = { box: box(887), getBoundingClientRect() { return this.box() } }
  live.tree.props.ref.current = el            // refs attach before effects, as in React
  assert.equal(live.queue.length, 1, 'the lifetime flip re-runs the dock-band effect')
  commit(live.queue)
  assert.equal(mod.$toastLift.get(), 113, 'band = viewport height - strip top (1000 - 887)')
  assert.equal(observers.length, 1, 'exactly one observer is armed on arrival')
  assert.deepEqual(observers[0].targets, [el], 'the observer watches the real strip element')
  assert.equal(observers[0].disconnected, false)

  // a reflow (tray expansion, pill wrap) re-publishes from the same element
  el.box = box(800)
  observers[0].cb()
  assert.equal(mod.$toastLift.get(), 200, 'a taller strip publishes the taller band')

  // an unrelated render with unchanged deps never arms a second observer
  const same = draw(cells)
  assert.equal(same.queue.length, 0, 'identical lifetime never re-arms')
  commit(same.queue)
  assert.equal(observers.length, 1, 'still one observer (no leak on re-render)')
})

check('detach: the strip unmounting disconnects its observer and clears the band', () => {
  const cells = []
  setCensus(null)
  commit(draw(cells).queue)
  observers.length = 0
  setCensus([run('demo-hold')])
  const live = draw(cells)
  const el = { box: box(887), getBoundingClientRect() { return this.box() } }
  live.tree.props.ref.current = el
  commit(live.queue)
  assert.equal(mod.$toastLift.get(), 113)
  const ro = observers[0]
  assert.equal(ro.disconnected, false)

  // History stays in the list after settlement, but cannot keep the dock open.
  // review33 R1: only CLEAN-finished history unmounts the strip — an ended-but-
  // attention row (failed/partial/interrupted) keeps the tray mounted, which is
  // exactly the composer-attention law B1 restored.
  setCensus(['stopped', 'done', 'cancelled'].map(status => run(status, { status })))
  const gone = draw(cells)
  assert.equal(gone.tree, null, 'clean-finished history unmounts the strip with its last owned row')
  live.tree.props.ref.current = null          // React detaches the ref before effects
  assert.equal(gone.queue.length, 1, 'the lifetime flip re-runs the effect to release it')
  commit(gone.queue)
  assert.equal(ro.disconnected, true, 'the observer dies with its element (no detached observe)')
  assert.equal(mod.$toastLift.get(), 0, 'the band clears, so the toast returns to its 28px inset')
})

check('an attention-ended ledger keeps the strip mounted (R1)', () => {
  const cells = []
  setCensus(null)
  commit(draw(cells).queue)
  for (const status of ['failed', 'partial', 'interrupted']) {
    setCensus([run(status, { status, terminal: status !== 'interrupted' })])
    const held = draw(cells)
    assert.ok(held.tree && held.tree.props.ref, `a ${status} run is ended-but-attention: the strip stays mounted`)
    commit(held.queue)
  }
})

check('no viewport: the band falls back to the measured strip height', () => {
  const saved = globalThis.window.innerHeight
  globalThis.window.innerHeight = 0
  try {
    const cells = []
    setCensus([run('demo-hold')])
    const live = draw(cells)
    live.tree.props.ref.current = { box: box(887), getBoundingClientRect: function () { return this.box() } }
    commit(live.queue)
    assert.equal(mod.$toastLift.get(), 107, 'height fallback is the measured box, never a constant')
  } finally { globalThis.window.innerHeight = saved }
})

if (failures) {
  console.log(`FAIL rc11 strip late-mount lifetime (${failures} case${failures > 1 ? 's' : ''})`)
  process.exit(1)
}
console.log('PASS rc11 strip late-mount lifetime (H1 cold mount -> running -> held)')
