#!/usr/bin/env node
/**
 * s20-motion-core — the bounded motion allocator proven WITHOUT Desktop mounts.
 *
 * The real desktop/plugin.js is loaded against the sibling stub-SDK harness
 * (test_pill_rail / test_tab_polish_48 precedent): plain node, no DOM, no
 * @hermes/plugin-sdk, no react mount. Every temporal decision is driven by an
 * injected clock, so admissions are functions of the supplied schedule, never
 * wall time or timers ("timers cannot evade this limit").
 *
 * Pinned laws under test (the shipped motion contract, "Phase, liveness and hard
 * budget" + the 32i original order):
 *  - ONE global pool for graph AND collection; active+reserved <= 12, always.
 *  - Priority transition > attention > glyph (RC11: edge rank deleted); ties by event timestamp,
 *    then stable ID — one total order (rank, anchorTs, id), smaller wins — so
 *    the winner never depends on arrival order alone.
 *  - Higher priorities preempt lower; rejected/spilled effects settle to the
 *    truthful static state IMMEDIATELY and are never queued for later.
 *  - Recurrent effects re-admitted to the budget retain timestamp phase;
 *    missing/invalid/future timestamps are unknown and anchor to now.
 *  - Failure/done/insertion consume once per event identity (consume-once
 *    keys), never once per render; only a labelled replay resets consumption.
 *  - Insertion is the only stagger: per-arrival gaps clamped to <= 30ms,
 *    total delay capped at 90ms — later arrivals spill to static rather than
 *    extending the queue; reservations count inside N=12.
 *  - Reduced mode: zero animations, zero reservations (reservations drain),
 *    full-opacity static truth; a mid-effect flip settles immediately.
 *  - Only the fifteen DESIGN dur/ease tokens are registered.
 */
import assert from 'node:assert/strict'
import { readFileSync, writeFileSync, mkdtempSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join, dirname } from 'node:path'
import { pathToFileURL } from 'node:url'

const here = dirname(new URL(import.meta.url).pathname)
const src = readFileSync(join(here, '..', 'desktop', 'plugin.js'), 'utf8')

// -- load the real module against a stub SDK (no Desktop mount) ------------------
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
export const useEffect = () => {}, useId = () => 't-0', useRef = () => ({ current: null }), useState = i => [typeof i === 'function' ? i() : i, () => {}]
export default { useEffect, useId, useRef, useState }
`
const stubJsx = `
export const jsx = (type, props, key) => ({ type, props: props || {}, key })
export const jsxs = jsx
export const Fragment = 'Fragment'
`
const tmp = mkdtempSync(join(tmpdir(), 'wf-motion-core-'))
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

// -- deterministic clock ----------------------------------------------------------
const makeClock = (t0 = 1_000) => {
  const c = { t: t0, now: () => c.t, set: t => { c.t = t }, by: d => { c.t += d } }
  return c
}
const { createMotionAllocator, MOTION_TOKENS, MOTION_CLASSES, MOTION_CAP } = mod

let cases = 0
const test = (name, fn) => { fn(); cases++ }

// -- 1. the region exists, is self-contained, and never reaches for a mount or a timer
test('exports exist on the real plugin module', () => {
  assert.equal(typeof createMotionAllocator, 'function', 'createMotionAllocator is exported')
  assert.deepEqual([...MOTION_CLASSES], ['transition', 'attention', 'glyph'],
    'RC11: priority order is transition > attention > glyph — the edge rank is dead code, deleted with the marching flow')
  assert.equal(MOTION_CAP, 12, 'the hard budget is N=12')
})

test('the motion-allocator region is pure: no mount, no wall clock, no timers', () => {
  const begin = src.indexOf('// ==== region motion-allocator @scope begin')
  const end = src.indexOf('// ==== region motion-allocator @scope end ====')
  assert.ok(begin >= 0 && end > begin, 'the @scope motion-allocator region markers exist')
  const region = src.slice(begin, end)
  for (const banned of ['document.', 'window.', 'addEventListener', 'setTimeout',
    'setInterval', 'Date.now', 'performance.', 'requestAnimationFrame']) {
    assert.ok(!region.includes(banned), `region does not use ${banned} (no Desktop mount, timers cannot evade the limit)`)
  }
})

// -- 2. exactly the fifteen DESIGN dur/ease tokens ---------------------------------
test('registers only the fifteen DESIGN dur/ease tokens', () => {
  assert.deepEqual(Object.keys(MOTION_TOKENS).sort(), [
    '--dur-attention', '--dur-collapse', '--dur-done', '--dur-expand', '--dur-failed',
    '--dur-flow', '--dur-insert', '--dur-progress', '--dur-pulse-fresh', '--dur-pulse-quiet',
    '--ease-breathe', '--ease-expand', '--ease-flow', '--ease-settle', '--ease-step',
  ].sort(), 'the registered set is exactly DESIGN fifteen')
  assert.equal(MOTION_TOKENS['--dur-pulse-fresh'], '2000ms')
  assert.equal(MOTION_TOKENS['--dur-pulse-quiet'], '4000ms')
  assert.equal(MOTION_TOKENS['--dur-flow'], '1200ms')
  assert.equal(MOTION_TOKENS['--dur-attention'], '4000ms')
  assert.equal(MOTION_TOKENS['--dur-failed'], '320ms')
  assert.equal(MOTION_TOKENS['--dur-done'], '240ms')
  assert.equal(MOTION_TOKENS['--dur-insert'], '240ms')
  assert.equal(MOTION_TOKENS['--dur-collapse'], '240ms')
  assert.equal(MOTION_TOKENS['--dur-expand'], '0ms')
  assert.equal(MOTION_TOKENS['--dur-progress'], '0ms')
  assert.equal(MOTION_TOKENS['--ease-breathe'], 'cubic-bezier(.4,0,.6,1)')
  assert.equal(MOTION_TOKENS['--ease-flow'], 'linear')
  assert.equal(MOTION_TOKENS['--ease-settle'], 'cubic-bezier(.16,1,.3,1)')
  assert.equal(MOTION_TOKENS['--ease-step'], 'steps(1,end)')
  assert.equal(MOTION_TOKENS['--ease-expand'], 'linear')
  assert.ok(Object.isFrozen(MOTION_TOKENS), 'the token table is frozen')
})

// -- 3. one global pool, active+reserved <= 12 --------------------------------------
test('one global pool: graph AND collection share the same 12 slots', () => {
  const clk = makeClock()
  const al = createMotionAllocator({ clock: clk.now })
  const verdicts = []
  for (let i = 0; i < 13; i++) {
    verdicts.push(al.request({
      id: `e${i}`, cls: 'transition', ts: clk.t - i, // RC11: the edge rank is deleted; the pool law rides transitions
      surface: i % 2 ? 'graph' : 'collection'
    }).verdict)
  }
  assert.equal(verdicts.filter(v => v === 'active').length, 12, 'exactly 12 admitted of 13 mixed-surface requests')
  assert.deepEqual(verdicts.map(v => (v === 'static' ? 'static' : 'active'))
    , ['active', 'active', 'active', 'active', 'active', 'active', 'active', 'active', 'active', 'active', 'active', 'active', 'static'])
  const s = al.stats()
  assert.equal(s.active + s.reserved, 12, 'active+reserved sits on the cap')
  assert.ok(s.active + s.reserved <= MOTION_CAP, 'the budget invariant holds')
})

// -- 4. priority and the stable tie total order -------------------------------------
test('a weaker class never preempts and spills to immediate static', () => {
  const clk = makeClock()
  const al = createMotionAllocator({ clock: clk.now })
  for (let i = 0; i < 12; i++) al.request({ id: `t${i}`, cls: 'transition', ts: clk.t + i })
  const late = al.request({ id: 'late-attention', cls: 'attention', ts: clk.t + 99 })
  assert.equal(late.verdict, 'static', 'a fresh lower class cannot preempt a pool of transitions (RC11: the edge lane is gone; the law rides attention)')
  assert.equal(al.stats().active, 12)
  assert.ok(al.spilledIds().includes('late-attention'), 'the spill is recorded, not queued')
})

test('higher priority preempts the weakest holder deterministically', () => {
  const clk = makeClock()
  const al = createMotionAllocator({ clock: clk.now })
  // fill with attention, then running glyphs so the weakest class is 'glyph'
  for (let i = 0; i < 8; i++) al.request({ id: `a${i}`, cls: 'attention', ts: clk.t + i })
  for (let i = 0; i < 4; i++) al.request({ id: `g${i}`, cls: 'glyph', ts: clk.t + i })
  // weakest = glyph pool; tie among glyphs resolves by (rank, ts, id)
  const t = al.request({ id: 'zoom', cls: 'transition', ts: clk.t + 50 })
  assert.equal(t.verdict, 'active', 'transition preempts the weakest running glyph')
  assert.equal(al.stats().active, 12, 'the slot was carried by preemption, not growth')
  assert.deepEqual(al.spilledIds(), ['g3'],
    'weakest = lowest class, then latest ts, then largest stable id')
})

test('stable ties: identical class+timestamp resolve by stable ID, not arrival order', () => {
  const clk = makeClock()
  const al = createMotionAllocator({ clock: clk.now })
  for (let i = 0; i < 11; i++) al.request({ id: `f${i}`, cls: 'glyph', ts: clk.t + i })
  clk.by(600) // both contenders arrive at now=1600 with a known shared timestamp
  const zzFirst = al.request({ id: 'zz', cls: 'glyph', ts: clk.t })
  const aaSecond = al.request({ id: 'aa', cls: 'glyph', ts: clk.t })
  assert.equal(zzFirst.verdict, 'active', 'zz takes the last slot on arrival')
  assert.equal(aaSecond.verdict, 'active', 'aa preempts zz on the stable-ID tie (smaller id wins)')
  assert.deepEqual(al.spilledIds(), ['zz'])
  // and the mirror order reaches the same state — the winner is ID-determined
  const clk2 = makeClock()
  const al2 = createMotionAllocator({ clock: clk2.now })
  for (let i = 0; i < 11; i++) al2.request({ id: `f${i}`, cls: 'glyph', ts: clk2.t + i })
  clk2.by(600)
  assert.equal(al2.request({ id: 'aa', cls: 'glyph', ts: clk2.t }).verdict, 'active')
  assert.equal(al2.request({ id: 'zz', cls: 'glyph', ts: clk2.t }).verdict, 'static',
    'zz loses the same tie no matter which order they arrived')
})

// -- 5. spill never queues -----------------------------------------------------------
test('spilled effects never come back when budget frees up', () => {
  const clk = makeClock()
  const al = createMotionAllocator({ clock: clk.now })
  for (let i = 0; i < 12; i++) al.request({ id: `p${i}`, cls: 'glyph', ts: clk.t + i })
  assert.equal(al.request({ id: 'extra', cls: 'glyph', ts: clk.t - 50 }).verdict, 'static')
  assert.equal(al.cancel('p0'), true, 'cancel releases the slot')
  clk.by(1_000)
  al.advance(clk.t)
  const s = al.stats()
  assert.equal(s.active, 11, 'the freed slot stays empty — a spill is settled static truth, not a queue')
  assert.equal(al.spilledIds().includes('extra'), true)
  // the id may be truthfully re-requested with a fresh event, and it is admitted
  assert.equal(al.request({ id: 'extra', cls: 'glyph', ts: clk.t + 1 }).verdict, 'active')
})

// -- 6. timestamp phase: remount cannot restart; invalid/future anchor to now --------
test('recurrent re-admission retains the original timestamp phase', () => {
  const clk = makeClock(10_000)
  const al = createMotionAllocator({ clock: clk.now })
  al.request({ id: 'pulse', cls: 'glyph', ts: 5_000, durationMs: 2_000 })
  const before = al.phaseOf('pulse', 11_300)
  al.cancel('pulse')
  al.request({ id: 'pulse', cls: 'glyph', ts: 11_000, durationMs: 2_000 })
  const after = al.phaseOf('pulse', 11_300)
  assert.equal(after, before, 'phase is activity-time-aligned, not remount-aligned')
  assert.equal(after, (11_300 - 5_000) % 2_000, 'phase is (now - anchor) mod duration')
})

test('missing, invalid and future timestamps are unknown and anchor to now', () => {
  const clk = makeClock(50_000)
  const al = createMotionAllocator({ clock: clk.now })
  for (const [id, ts] of [['no-ts', undefined], ['nan', NaN], ['inf', Infinity],
    ['str', 'yesterday'], ['neg', -7], ['future', clk.t + 60_000]]) {
    const r = al.request({ id, cls: 'attention', ts, durationMs: 1_000 })
    assert.equal(r.verdict, 'active', `${id}: request still admits (identity is immediate)`)
    assert.equal(al.phaseOf(id, clk.t + 250), 250,
      `${id}: unknown timestamp anchors to arrival now, never negative or time-travelled`)
  }
  // a known past timestamp keeps its real phase
  al.request({ id: 'known', cls: 'attention', ts: 49_000, durationMs: 1_000 })
  assert.equal(al.phaseOf('known', clk.t), (50_000 - 49_000) % 1_000)
})

// -- 7. consume-once event identity ---------------------------------------------------
test('failure/done/insertion events consume once per key, never once per render', () => {
  const clk = makeClock()
  const al = createMotionAllocator({ clock: clk.now })
  const first = al.request({ id: 'run42', cls: 'transition', ts: clk.t, key: 'failed:run42:e1', oneShot: true })
  assert.equal(first.verdict, 'active')
  const again = al.request({ id: 'run42', cls: 'transition', ts: clk.t, key: 'failed:run42:e1' })
  assert.equal(again.verdict, 'duplicate', 'a re-render of the consumed event key does not re-animate')
  assert.equal(al.stats().active, 1, 'the duplicate claimed no slot')
  // a NEW event identity for the same target is a new consumption
  clk.by(5_000)
  const next = al.request({ id: 'run42', cls: 'transition', ts: clk.t, key: 'failed:run42:e2', oneShot: true })
  assert.equal(next.verdict, 'active', 'a distinct event key is consumed afresh')
})

test('one-shot events settle and release, and a stale cancel is a no-op', () => {
  const clk = makeClock()
  const al = createMotionAllocator({ clock: clk.now })
  al.request({ id: 'done1', cls: 'attention', ts: clk.t, key: 'done:1', oneShot: true, token: '--dur-done' })
  assert.equal(al.stats().active, 1)
  clk.by(239)
  al.advance(clk.t)
  assert.equal(al.stats().active, 1, 'the 240ms dim-settle is still running one ms early')
  clk.by(1)
  al.advance(clk.t)
  assert.equal(al.stats().active, 0, 'the one-shot settled to stillness at ts+duration exactly')
  assert.equal(al.cancel('done1'), false, 'cancel after settle is stale and changes nothing')
  assert.equal(al.cancel('never-existed'), false, 'unknown cancels do not go negative')
  assert.equal(al.stats().active, 0)
})

// -- 8. insertion reservations: <=30ms arrivals, <=90ms total, inside the budget ------
test('insertion batch: gaps clamp to 30ms and the window caps at 90ms', () => {
  const clk = makeClock()
  const al = createMotionAllocator({ clock: clk.now })
  const arrivals = ['n0', 'n1', 'n2', 'n3', 'n4', 'n5'].map((id, i) => ({ id, cls: 'transition', ts: clk.t, key: `insert:${id}` }))
  const batch = al.insert(arrivals, { gap: 40 }) // asks 40ms; the ceiling is 30
  assert.deepEqual(batch.map(b => b.delayMs), [0, 30, 60, 90, 120, 150],
    'delays follow the CLAMPED 30ms gap, not the requested 40ms one')
  assert.deepEqual(batch.map(b => b.verdict),
    ['active', 'reserved', 'reserved', 'reserved', 'static', 'static'],
    'arrivals past the 90ms cap spill to static — the queue is never extended')
  assert.equal(al.stats().reserved, 3, 'delayed insertions reserve slots inside the budget')
  assert.ok(al.stats().active + al.stats().reserved <= MOTION_CAP)
  // reservations promote exactly on their scheduled arrival
  clk.set(1_000 + 30)
  al.advance(clk.t)
  assert.equal(al.stats().reserved, 2, 'n1 fires at +30ms')
  clk.by(30)
  al.advance(clk.t)
  assert.equal(al.stats().reserved, 1, 'n2 fires at +60ms')
  clk.by(30)
  al.advance(clk.t)
  assert.equal(al.stats().reserved, 0, 'n3 fires at +90ms — nobody waits past the total cap')
})

test('insertion spills to static rather than hiding work when the budget is short', () => {
  const clk = makeClock()
  const al = createMotionAllocator({ clock: clk.now })
  for (let i = 0; i < 10; i++) al.request({ id: `h${i}`, cls: 'attention', ts: clk.t + i })
  const batch = al.insert(
    ['a', 'b', 'c', 'd'].map(id => ({ id, cls: 'transition', ts: clk.t })), { gap: 30 })
  assert.deepEqual(batch.map(b => b.verdict), ['active', 'reserved', 'static', 'static'],
    'two slots left: first runs now, second reserves, the rest go static — never hidden')
  assert.equal(al.stats().active + al.stats().reserved, 12)
})

test('a reservation preempted before it fires is spilled, never re-queued', () => {
  const clk = makeClock()
  const al = createMotionAllocator({ clock: clk.now })
  for (let i = 0; i < 10; i++) al.request({ id: `k${i}`, cls: 'attention', ts: clk.t + i })
  const batch = al.insert([
    { id: 'i0', cls: 'transition', ts: clk.t },
    { id: 'i1', cls: 'glyph', ts: clk.t }
  ], { gap: 30 }) // i0 runs at delay 0, i1 reserves its slot for delay 30
  assert.deepEqual(batch.map(b => b.verdict), ['active', 'reserved'])
  const force = al.request({ id: 'zoom', cls: 'transition', ts: clk.t + 1 })
  assert.equal(force.verdict, 'active')
  assert.ok(al.spilledIds().includes('i1'),
    'the reserved slot was preempted while still reserved — spill is final for the event')
  clk.by(100)
  const moves = al.advance(clk.t)
  assert.ok(!moves.some(m => m.to === 'active' && m.id === 'i1'),
    'the preempted reservation did not fire later — spilled effects are never queued')
})

test('missed reservations expire to static rather than animating stale', () => {
  const clk = makeClock()
  const al = createMotionAllocator({ clock: clk.now })
  const batch = al.insert(
    ['a', 'b'].map(id => ({ id, cls: 'transition', ts: clk.t })), { gap: 30 })
  assert.equal(batch[1].verdict, 'reserved')
  clk.set(1_000 + 30 + 90 + 1) // one ms past the total-delay ceiling after its turn
  const moves = al.advance(clk.t)
  assert.deepEqual(moves.find(m => m.id === 'b'), { id: 'b', from: 'reserved', to: 'static', reason: 'stale' },
    'never queue stale animations: an overdue reservation settles to static truth')
})

// -- 9. reduced motion: zero effects, drained reservations, immediate flip -----------
test('reduced mode: zero animations, zero reservations, insertions never delayed', () => {
  const clk = makeClock()
  const al = createMotionAllocator({ clock: clk.now, reduced: true })
  assert.equal(al.request({ id: 'x', cls: 'transition', ts: clk.t, oneShot: true }).verdict, 'static',
    'no slot is taken at all under reduced motion')
  const batch = al.insert(['a', 'b', 'c'].map(id => ({ id, cls: 'transition', ts: clk.t })))
  assert.deepEqual(batch.map(b => b.delayMs), [0, 0, 0], 'reduced mode has no insertion delay')
  const s = al.stats()
  assert.equal(s.active, 0)
  assert.equal(s.reserved, 0)
})

test('a mid-effect reduced flip settles immediately and drains reservations', () => {
  const clk = makeClock()
  const al = createMotionAllocator({ clock: clk.now })
  for (let i = 0; i < 6; i++) al.request({ id: `w${i}`, cls: 'attention', ts: clk.t + i })
  al.insert([
    { id: 'i0', cls: 'transition', ts: clk.t },
    { id: 'i1', cls: 'transition', ts: clk.t },
    { id: 'i2', cls: 'transition', ts: clk.t }
  ], { gap: 30 })
  const drained = al.setReduced(true)
  assert.equal(drained.length, 9, 'every active and reserved effect drains to stillness on the flip')
  const s = al.stats()
  assert.deepEqual([s.active, s.reserved], [0, 0], 'reduced replay reports zero active animations')
  // while reduced, new work is static truth
  assert.equal(al.request({ id: 'late', cls: 'glyph', ts: clk.t }).verdict, 'static')
  // flipping back restores admission capacity
  al.setReduced(false)
  assert.equal(al.request({ id: 'back', cls: 'glyph', ts: clk.t }).verdict, 'active')
})

// -- 10. supersede, cancel and the total-order invariant under a labelled replay -----
test('supersede keeps one slot per target (prefer one effect per target)', () => {
  const clk = makeClock()
  const al = createMotionAllocator({ clock: clk.now })
  al.request({ id: 'node7', cls: 'glyph', ts: clk.t })
  const sup = al.request({ id: 'node7', cls: 'glyph', ts: clk.t })
  assert.equal(sup.verdict, 'active')
  assert.equal(sup.superseded, true, 'same target without a fresh key replaces in place')
  assert.equal(al.stats().active, 1, 'never two slots for one target')
})

test('deterministic clock: the same schedule at any epoch yields the identical trace', () => {
  const epochShifts = [1_000, 1_000 + 86_400_000]
  const traces = epochShifts.map(base => {
    const clk = makeClock(base)
    const al = createMotionAllocator({ clock: clk.now })
    const trace = []
    for (let i = 0; i < 14; i++) trace.push(al.request({ id: `r${i}`, cls: ['edge', 'glyph', 'attention', 'transition'][i % 4], ts: clk.t + i }).verdict)
    trace.push(al.insert(['a', 'b', 'c'].map(id => ({ id, cls: 'transition', ts: clk.t })), { gap: 30 }).map(b => b.verdict))
    clk.by(45)
    trace.push(al.advance(clk.t).map(m => `${m.id}:${m.from}>${m.to}`))
    trace.push(al.stats())
    return JSON.stringify(trace)
  })
  assert.equal(traces[0], traces[1], 'verdicts are a pure function of the injected schedule')
})

// -- 11. r4:motion (RC-19 accounting under O-1): the static census is bounded truth
test('a refused target is ONE static row however often its owner re-asks', () => {
  const clk = makeClock()
  const al = createMotionAllocator({ clock: clk.now })
  // past, distinct anchors: the challenger is strictly later, so no exact tie
  for (let i = 0; i < 12; i++) al.request({ id: `p${i}`, cls: 'glyph', ts: clk.t - 100 + i })
  // a render pass re-requests every candidate; a refused glyph used to push a
  // spill-log row per render, so a saturated screen grew the log forever
  for (let r = 0; r < 50; r++) assert.equal(al.request({ id: 'extra', cls: 'glyph', ts: clk.t - 1 }).verdict, 'static')
  const s = al.stats()
  assert.deepEqual([s.active, s.reserved, s.static, s.spilled], [12, 0, 1, 1],
    '12 active · 0 reserved · 1 static — and one transition into static, not fifty')
  assert.equal(al.cancel('extra'), false, 'cancelling a static target frees no slot')
  assert.equal(al.stats().static, 0, 'the owner dropped it: it leaves the census')
})

test('a refused one-shot is static only until its settle moment', () => {
  const clk = makeClock()
  const al = createMotionAllocator({ clock: clk.now })
  for (let i = 0; i < 12; i++) al.request({ id: `t${i}`, cls: 'transition', ts: clk.t - 100 + i })
  const v = al.request({ id: 'done-card', cls: 'transition', token: '--dur-done', oneShot: true, ts: clk.t, key: 'settle:x' })
  assert.equal(v.verdict, 'static')
  assert.equal(al.stats().static, 1)
  clk.by(239); al.advance(clk.t)
  assert.equal(al.stats().static, 1, 'still inside the 240ms it would have animated')
  clk.by(1); al.advance(clk.t)
  assert.equal(al.stats().static, 0, 'past its settle moment the card withholds no motion')
  assert.equal(al.request({ id: 'done-card', cls: 'transition', token: '--dur-done', oneShot: true, ts: clk.t, key: 'settle:x' }).verdict, 'duplicate',
    'the consumed event never replays')
})

test('admission takes a target out of the census; preemption puts the loser in', () => {
  const clk = makeClock()
  const al = createMotionAllocator({ clock: clk.now })
  for (let i = 0; i < 12; i++) al.request({ id: `g${i}`, cls: 'glyph', ts: clk.t - 100 + i })
  al.request({ id: 'late', cls: 'glyph', ts: clk.t - 1 })
  assert.equal(al.stats().static, 1)
  al.cancel('g0')
  assert.equal(al.request({ id: 'late', cls: 'glyph', ts: clk.t - 1 }).verdict, 'active')
  assert.deepEqual([al.stats().active, al.stats().static], [12, 0], 'admitted: no longer static')
  al.request({ id: 'zoom', cls: 'transition', ts: clk.t })
  const s = al.stats()
  assert.deepEqual([s.active, s.static, s.spilled], [12, 1, 2], 'the preempted glyph renders static and counts as a spill')
})

test('per-id memory is capped: anchors, consumed keys and the census never outgrow MEMORY_CAP', () => {
  const { MEMORY_CAP } = mod
  assert.ok(Number.isSafeInteger(MEMORY_CAP) && MEMORY_CAP >= 64, 'a real ceiling is exported')
  const clk = makeClock()
  const al = createMotionAllocator({ clock: clk.now, reduced: true })
  for (let i = 0; i < MEMORY_CAP * 3; i++) al.request({ id: `n${i}`, cls: 'glyph', ts: clk.t, key: `k${i}` })
  assert.equal(al.stats().static, MEMORY_CAP, 'the census holds the newest MEMORY_CAP targets, never more')
  assert.ok(!al.spilledIds().includes('n0') && al.spilledIds().includes(`n${MEMORY_CAP * 3 - 1}`), 'the oldest untouched id ages out first')
})

test('the reduced flag carries its source; the ledger speaks the census voice', () => {
  const clk = makeClock()
  const al = createMotionAllocator({ clock: clk.now })
  assert.equal(al.stats().reducedSource, null, 'no source until someone sets one')
  al.setReduced(true, 'system')
  assert.deepEqual([al.stats().reduced, al.stats().reducedSource], [true, 'system'])
  al.setReduced(false, 'manual')
  assert.deepEqual([al.stats().reduced, al.stats().reducedSource], [false, 'manual'])
  const { motionLedgerText } = mod
  assert.equal(motionLedgerText({ active: 12, reserved: 0, static: 8, spilled: 8, cap: 12, reduced: false, reducedSource: 'system' }, 'Overview', 1),
    '12 active · 0 reserved · 8 static · 8 spilled · cap 12 · reduced false (system) · level Overview · zoom 100%')
  assert.equal(motionLedgerText(null), 'motion —')
  assert.ok(src.includes('jsx(MotionLedger, { level, scale: cam.scale }'),
    'the canvas instrument renders the ledger COMPONENT (reads after the cards pass), not an inline string built before them')
})

console.log(`tests/test_ui2_motion.mjs: ${cases} behavior groups, all passed`)
