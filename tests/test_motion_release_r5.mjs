#!/usr/bin/env node
/**
 * RC11 round 5 (RC-19, ROUND-4 §6 motion 1-2): the shared motion bridge must
 * not keep slots for animators that left the screen, and a terminal card may
 * only settle on a transition this bridge OBSERVED.
 *
 *  - GHOST SLOTS: an infinite effect (running-glyph pulse, held pull) whose
 *    component unmounts or leaves its animated branch used to keep its slot;
 *    after twelve such ghosts every same-class pulse was refused for the
 *    session and the instrument over-counted `active`.
 *  - Twin mounts of one target (the page card and a hidden drawer copy) share
 *    ONE slot: dropping one copy must not strip the other's motion.
 *  - SETTLE: opening an already-finished record asked a one-shot settle for
 *    every done card at once (`15 spilled` at rest on frame 21). A settle is
 *    an ENTRY effect — first sight of a terminal card is its static truth.
 *  - The bridge's per-card status memory is bounded (MEMORY_CAP), like every
 *    other per-id memory the allocator keeps.
 *
 * Behaviour only: the real desktop/plugin.js is loaded against a stub SDK and
 * a minimal hook harness that runs effects at commit and their cleanups on
 * dep change and unmount (the React contract the bridge relies on). The
 * shared bridge is observed through the exported MotionLedger — the same
 * reading the debug instrument paints.
 */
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
export const atom0 = atom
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
export const useMutation = () => ({ isPending: false, mutate: () => {} })
export const useQuery = () => ({ data: null, error: null })
export const useQueryClient = () => ({ invalidateQueries: () => {} })
export const useValue = a => (a && typeof a.get === 'function' ? a.get() : null)
`
// A hook harness with the two React guarantees the bridge leans on: an
// effect runs after its render commits, and its cleanup runs before the next
// run when a dep changed, and on unmount.
const stubReact = `
const inst = () => globalThis.__hookInst
export function useEffect (fn, deps) {
  const h = inst(); const i = h.i++; const cell = h.cells[i]
  const changed = !cell || !deps || !cell.deps || deps.length !== cell.deps.length || deps.some((d, k) => !Object.is(d, cell.deps[k]))
  if (!cell) h.cells[i] = { deps, cleanup: undefined }
  if (changed) h.pending.push({ i, fn, deps })
}
export const useLayoutEffect = useEffect
export function useState (init) { const h = inst(); h.i++; return [typeof init === 'function' ? init() : init, () => {}] }
export function useRef () { const h = inst(); h.i++; return { current: null } }
export const useId = () => 't-0'
export default { useEffect, useLayoutEffect, useState, useRef, useId }
`
const stubJsx = `
export const jsx = (type, props, key) => ({ type, props: props || {}, key })
export const jsxs = jsx
export const Fragment = 'Fragment'
`
const tmp = mkdtempSync(join(tmpdir(), 'wf-motion-release-'))
const put = (name, body) => { const p = join(tmp, name); writeFileSync(p, body); return pathToFileURL(p).href }
const sdkHref = put('sdk-stub.mjs', stubSdk)
const reactHref = put('react-stub.mjs', stubReact)
const jsxHref = put('jsx-stub.mjs', stubJsx)
const modHref = put('plugin-under-test.mjs', src
  .replaceAll("'@hermes/plugin-sdk'", JSON.stringify(sdkHref))
  .replaceAll("'react'", JSON.stringify(reactHref))
  .replaceAll("'react/jsx-runtime'", JSON.stringify(jsxHref)))
const mod = await import(modHref)
const { Dot, cardMotion, MotionLedger, MEMORY_CAP } = mod

// ---- harness -------------------------------------------------------------------
const instance = () => ({ cells: [], i: 0, pending: [], out: null })
function render (h, fn) {
  globalThis.__hookInst = h
  h.i = 0; h.pending = []
  try { h.out = fn() } finally { globalThis.__hookInst = null }
  for (const p of h.pending) {
    const cell = h.cells[p.i]
    if (cell.cleanup) cell.cleanup()
    cell.deps = p.deps
    cell.cleanup = p.fn() || undefined
  }
  return h.out
}
function unmount (h) { for (const c of h.cells) if (c && c.cleanup) { c.cleanup(); c.cleanup = undefined } }
const ledger = () => {
  const out = render(instance(), () => MotionLedger({ level: 'Overview', scale: 1 }))
  const text = out.props.children
  const n = re => Number((re.exec(text) || [])[1])
  return { text, active: n(/(\d+) active/), static: n(/(\d+) static/), spilled: n(/(\d+) spilled/) }
}
const NOW = () => Date.now()
const runningAct = (id, idle = 2) => ({ id, idle, ts: NOW() - idle * 1000 })
const dot = (h, status, act) => render(h, () => Dot({ status, act }))
const pulsing = out => /\bwf-pulse-(fresh|quiet)\b/.test(String(out && out.props && out.props.className))

// Every group runs even after a failure, so a RED run names each broken law.
// The bridge is one module singleton: a failed group may leave slots behind,
// so later groups assert DELTAS against the ledger, never absolutes.
let cases = 0
const failed = []
const test = (name, fn) => {
  try { fn(); cases++; console.log('PASS ' + name) } catch (e) { failed.push(name); console.log('FAIL ' + name + ' :: ' + String(e.message).split('\n')[0]) }
}

// ---- 1. unmount frees the slot -------------------------------------------------
test('twelve unmounted running glyphs leave no ghosts: the thirteenth pulses', () => {
  const base = ledger()
  const glyphs = Array.from({ length: 12 }, (_, i) => {
    const h = instance()
    assert.ok(pulsing(dot(h, 'running', runningAct(`u${i}`, 3))), `glyph u${i} admitted`)
    return h
  })
  assert.equal(ledger().active, base.active + 12, 'twelve live pulses fill the cap')
  // strictly LATER activity anchor and a larger id: same-class contention
  // never preempts, so the challenger spills (the allocator's own law)
  const late = instance()
  assert.ok(!pulsing(dot(late, 'running', runningAct('zz-late', 1))), 'the thirteenth is refused while twelve are mounted')
  assert.equal(ledger().static, base.static + 1, 'and renders its static truth, counted once')
  for (const h of glyphs) unmount(h)
  assert.equal(ledger().active, base.active, 'unmounting the twelve released their slots (no ghosts)')
  assert.ok(pulsing(dot(late, 'running', runningAct('zz-late', 1))), 'the next pass admits the waiting glyph')
  assert.equal(ledger().active, base.active + 1)
  unmount(late)
  assert.deepEqual([ledger().active, ledger().static], [base.active, base.static], 'nothing left behind')
})

// ---- 2. leaving the animated branch frees the slot -----------------------------
test('a glyph that leaves the running branch releases its slot on the same instance', () => {
  const base = ledger()
  const h = instance()
  dot(h, 'running', runningAct('b1'))
  assert.equal(ledger().active, base.active + 1)
  dot(h, 'done', null)
  assert.equal(ledger().active, base.active, 'running -> done on one mounted Dot frees the slot')
  unmount(h)
  assert.equal(ledger().active, base.active)
})

// ---- 3. twin mounts share one slot ---------------------------------------------
test('twin mounts of one target keep its slot until the LAST copy unmounts', () => {
  const base = ledger()
  const a = instance(), b = instance()
  dot(a, 'running', runningAct('twin'))
  dot(b, 'running', runningAct('twin'))
  assert.equal(ledger().active, base.active + 1, 'one target, one slot')
  unmount(a)
  assert.equal(ledger().active, base.active + 1, 'the surviving copy keeps animating on its slot')
  unmount(b)
  assert.equal(ledger().active, base.active, 'last copy gone: slot released')
})

// ---- 4. a held card's pull is released on unmount -------------------------------
const heldGate = { id: 'sign', held_at: new Date(NOW() - 60_000).toISOString() }
const card = (h, runId, nodeId, status, gate) => render(h, () => cardMotion(runId, { id: nodeId }, status, { status, updated: 7 }, gate))
test('a held card that unmounts releases its attention slot', () => {
  const base = ledger()
  const h = instance()
  card(h, 'r-held', 'sign', 'held', heldGate)
  assert.equal(ledger().active, base.active + 1)
  unmount(h)
  assert.equal(ledger().active, base.active, 'navigating away from a held record leaves no ghost pull')
})

// ---- 5. settle only on an observed transition ----------------------------------
test('first sight of a terminal card is its static truth — no settle, no spill', () => {
  const before = ledger()
  const cards = ['a', 'b', 'c', 'd', 'e'].map(n => {
    const h = instance()
    const done = card(h, 'r-finished', n, n === 'e' ? 'failed' : 'done', null)
    assert.equal(done.cls, '', `card ${n} opened already terminal: nothing to settle`)
    return h
  })
  const after = ledger()
  assert.deepEqual([after.active, after.static, after.spilled], [before.active, before.static, before.spilled],
    'opening a finished record asks the budget for nothing')
  for (const h of cards) unmount(h)
})

test('a transition this bridge watched settles exactly once', () => {
  const base = ledger()
  const h = instance()
  assert.equal(card(h, 'r-live', 'x', 'running', null).cls, '')
  assert.equal(card(h, 'r-live', 'x', 'done', null).cls, 'wf-settle-done', 'running -> done plays the entry settle')
  const f = instance()
  card(f, 'r-live', 'y', 'pending', null)
  assert.equal(card(f, 'r-live', 'y', 'failed', null).cls, 'wf-settle-failed', 'pending -> failed plays the failed settle')
  assert.equal(card(f, 'r-live', 'y', 'failed', null).cls, '', 'the settle never replays on the next pass')
  unmount(h); unmount(f)
  assert.equal(ledger().active, base.active)
})

test('the per-card status memory is bounded by MEMORY_CAP', () => {
  assert.ok(Number.isSafeInteger(MEMORY_CAP) && MEMORY_CAP >= 64)
  const h0 = instance()
  card(h0, 'r-mem', 'first', 'running', null)
  unmount(h0)
  for (let i = 0; i < MEMORY_CAP + 8; i++) { const h = instance(); card(h, 'r-mem', `n${i}`, 'running', null); unmount(h) }
  const h1 = instance()
  assert.equal(card(h1, 'r-mem', 'first', 'done', null).cls, '',
    'the oldest card aged out of the bounded memory: its terminal state reads as first sight')
  unmount(h1)
})

// ---- 6. route draw-in is an entry effect too ----------------------------------
// Measured on frame 21 at f2e03f8a: opening the held record drew in every
// route at once — 11 one-shot draw-ins over the 12-slot cap, which preempted
// the fleet glyph and refused the held card's own pull at mount (all 11 of
// the record's '11 spilled' were edges). A route draws in when its upstream
// state CHANGES under observation; first sight is the static route.
const { MiniGraph } = mod
const findAdmitted = tree => {
  const stack = [tree]
  while (stack.length) {
    const n = stack.pop()
    if (!n || typeof n !== 'object') continue
    if (Array.isArray(n)) { stack.push(...n); continue }
    if (n.props && n.props.admitted instanceof Set) return n.props.admitted
    if (n.props) stack.push(n.props.children)
  }
  return null
}
const fanDetail = up => ({
  id: 'r-routes', status: 'running', events: [], gate: null,
  graph: { name: 'r-routes', nodes: [{ id: 'src', type: 'agent' }, ...['a', 'b', 'c', 'd', 'e', 'f', 'g', 'h', 'i', 'j', 'k', 'l', 'm', 'n']
    .map(id => ({ id, type: 'agent', after: ['src'] }))] },
  nodes: { src: { status: up }, ...Object.fromEntries(['a', 'b', 'c', 'd', 'e', 'f', 'g', 'h', 'i', 'j', 'k', 'l', 'm', 'n'].map(id => [id, { status: 'pending' }])) }
})
test('opening a record draws no route in: fourteen routes cost the budget nothing', () => {
  const before = ledger()
  const h = instance()
  const admitted = findAdmitted(render(h, () => MiniGraph({ detail: fanDetail('done') })))
  assert.ok(admitted instanceof Set, 'MiniGraph hands its Edges the admitted set')
  assert.equal(admitted.size, 0, 'first sight of fourteen settled routes: static, no draw-in')
  const after = ledger()
  assert.deepEqual([after.active, after.static, after.spilled], [before.active, before.static, before.spilled],
    'no burst: nothing admitted, nothing spilled')
  unmount(h)
})
test('a route whose upstream state changes under observation draws in', () => {
  const h = instance()
  render(h, () => MiniGraph({ detail: { ...fanDetail('running'), id: 'r-routes-live' } }))
  const admitted = findAdmitted(render(h, () => MiniGraph({ detail: { ...fanDetail('done'), id: 'r-routes-live' } })))
  assert.ok(admitted.size > 0 && admitted.size <= 12, `src running -> done draws its routes in, inside the cap (got ${admitted.size})`)
  unmount(h)
})

if (failed.length) { console.log(`tests/test_motion_release_r5.mjs: ${failed.length} FAILED, ${cases} passed`); process.exit(1) }
console.log(`tests/test_motion_release_r5.mjs: ${cases} behavior groups, all passed`)
