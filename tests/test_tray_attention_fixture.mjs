// review33 B1 / ruling R1 (PR #33 repair): the composer tray and the pill
// rail are TWO admissions over ONE census.
//
//   rail  = in-play        running|held|pending AND NOT terminal
//   tray  = attention      in-play PLUS ended-but-attention (partial, failed,
//                          interrupted); clean-finished history (done, stopped,
//                          cancelled) never enters
//
// The PR's single filtered list handed to both surfaces deleted `partial` from
// the tray by construction and made the committed browser acceptance witness
// (proof/tray-accept/r5-tray-accept14.mjs:399) unreachable. This is the seam
// pin for that witness: the scene re-states the committed fixture rows
// (proof/capture/mock/fixture-list.mjs -> payloads.mjs + extra.mjs, focus
// chat:demo-hold-owner) and asserts the exact rows and the exact caption the
// witness reads off the live DOM.
//
// The scene is INLINED, not imported: proof/ is source-only (it does not
// travel in the release ZIP) and a shipped suite test may not read it without
// a scripts/pack.py SOURCE_ONLY_TESTS row — outside this lane's file fence.
// The ids, statuses, terminal stamps and owner stamp below are the fixture's.
import assert from 'node:assert/strict'
import { readFileSync, writeFileSync, mkdtempSync, rmSync } from 'node:fs'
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
export const useEffect = () => {}, useId = () => 'ta-0', useRef = () => ({ current: null }), useState = i => [typeof i === 'function' ? i() : i, () => {}]
export const useMemo = f => f(), useCallback = f => f, useLayoutEffect = () => {}
export default { useEffect, useId, useRef, useState, useMemo, useCallback, useLayoutEffect }
`
const stubJsx = `
export const jsx = (type, props, key) => ({ type, props: props || {}, key })
export const jsxs = jsx
export const Fragment = 'Fragment'
`
const tmp = mkdtempSync(join(tmpdir(), 'wf-tray-attention-'))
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

const { SessionStrip, PillRail, RunTray, trayRunningLabel } = mod
for (const [name, fn] of [['SessionStrip', SessionStrip], ['PillRail', PillRail],
  ['RunTray', RunTray], ['trayRunningLabel', trayRunningLabel]]) {
  assert.equal(typeof fn, 'function', `${name} is exported`)
}

// -- the committed fixture scene (proof/capture/mock/, focus chat:demo-hold-owner)
const FOCUS = 'chat:demo-hold-owner'
const T = 1765600000
const run = (id, status, extra = {}) => ({
  id, name: id, status, owner: { session_id: FOCUS },
  started: T - 600, updated: T, ...extra
})
const scene = () => [
  // payloads.mjs demo-steer: terminal clean history (the witness's negative control)
  { id: 'demo-steer', name: 'demo-steer', status: 'done', terminal: true, owner: { session_id: FOCUS },
    nodes_done: 2, nodes_total: 2, started: T - 900, updated: T - 300 },
  // payloads.mjs demo-hold: held at the sign-off gate
  run('demo-hold', 'held', { held_gate: { id: 'merge', question: 'Merge the sweep after review?', options: ['approve', 'hold'] } }),
  // payloads.mjs demo-budge: closed at the budget cap -> partial
  run('demo-budge', 'partial', { terminal: true, error_class: 'budget_exhausted', nodes_done: 2, nodes_total: 4 }),
  // extra.mjs demo-model: the running specimen the witness tabs to
  run('demo-model', 'running', { terminal: false, runner_live: true, nodes_done: 1, nodes_total: 2 }),
  // unrelated chats never enter this collection
  { id: 'demo-incident', status: 'held', owner: { session_id: 'chat:demo-incident-owner' }, started: T, updated: T },
  { id: 'cron-sweep', status: 'running', owner: { session_id: '' }, started: T, updated: T }
]

// -- walk helpers (render function components so nested trees are visible) ------
const findBy = (node, pred, out = []) => {
  if (node == null || typeof node === 'boolean' || typeof node === 'string') return out
  if (Array.isArray(node)) { node.forEach(n => findBy(n, pred, out)); return out }
  if (pred(node)) out.push(node)
  if (typeof node.type === 'function') { findBy(node.type(node.props), pred, out); return out }
  findBy(node.props?.children, pred, out)
  return out
}
const textOf = node => {
  if (node == null || typeof node === 'boolean') return ''
  if (typeof node === 'string' || typeof node === 'number') return String(node)
  if (Array.isArray(node)) return node.map(textOf).join(' ')
  if (typeof node.type === 'function') return textOf(node.type(node.props))
  return textOf(node.props?.children)
}
const captionOf = tree => findBy(tree, n => n.props?.className === 'wf-tray-caption')[0]?.props?.children
const trayRowIds = tree => findBy(tree, n => n.props?.className === 'wf-tray-row').map(n => n.props['data-tray-row'])

const mount = () => {
  sdk.atoms.focusedSessionId.set(FOCUS)
  sdk.atoms.focusedStoredSessionId.set('')
  mod.$trayGate.set(true)
  mod.$trayOpen.set({ expanded: true, openRun: null })
  sdk.queries.list = { runs: scene() }
  return SessionStrip()
}

// -- 1. the two admissions are SEPARATE lists over the one census ---------------
{
  const strip = mount()
  assert.ok(strip, 'the strip mounts for an owned attention row')
  const rails = findBy(strip, n => n.type === PillRail)
  assert.equal(rails.length, 1, 'exactly one PillRail')
  assert.deepEqual(rails[0].props.runs.map(r => r.id).sort(), ['demo-hold', 'demo-model'],
    'the RAIL is the in-play admission: running|held|pending, not terminal — the partial row is absent')
  const trays = findBy(strip, n => n.type === RunTray)
  assert.equal(trays.length, 1, 'exactly one RunTray')
  assert.deepEqual(trays[0].props.runs.map(r => r.id).sort(), ['demo-budge', 'demo-hold', 'demo-model'],
    'the TRAY is the attention admission: the partial row is back, the terminal done row stays out')
  assert.ok(!trays[0].props.runs.some(r => r.id === 'demo-steer'),
    'clean terminal history (demo-steer, done) never reaches the composer tray')
  assert.ok(!trays[0].props.runs.some(r => r.id === 'demo-incident' || r.id === 'cron-sweep'),
    'ownership still gates the collection (another chat, blank-owner cron)')
}

// -- 2. the witness scene: rows and caption, exact ------------------------------
{
  const strip = mount()
  assert.deepEqual(trayRowIds(strip), ['demo-hold', 'demo-budge', 'demo-model'],
    'tray rows in bucket order: held, partial, running')
  const caption = captionOf(strip)
  // proof/tray-accept/r5-tray-accept14.mjs:399 asserts exactly this string
  // against the live DOM; the seam must be able to produce it unchanged.
  assert.equal(caption, '2 of 3 runs need you · 1 held · 1 partial',
    `the committed witness caption is reachable unchanged, got: ${JSON.stringify(caption)}`)
}

// -- 3. the singular verb: 'N of M runs' always reads 'need you' ---------------
{
  sdk.atoms.focusedSessionId.set(FOCUS)
  mod.$trayGate.set(true)
  mod.$trayOpen.set({ expanded: true, openRun: null })
  sdk.queries.list = { runs: scene().filter(r => r.id !== 'demo-hold') }
  const strip = SessionStrip()
  const caption = captionOf(strip)
  assert.equal(caption, '1 of 2 runs need you · 1 partial',
    `the 'of N runs' form agrees with its plural noun (was 'needs you'), got: ${JSON.stringify(caption)}`)
}

// -- 4. the attention vocabulary: failed/interrupted in, clean-finished out -----
{
  const rows = [
    run('f1', 'failed', { terminal: true }),
    run('i1', 'interrupted', { terminal: false }),
    run('d1', 'done', { terminal: true }),
    run('s1', 'stopped', { terminal: true }),
    run('c1', 'cancelled', { terminal: true }),
    run('r1', 'running')
  ]
  sdk.atoms.focusedSessionId.set(FOCUS)
  mod.$trayGate.set(true)
  mod.$trayOpen.set({ expanded: true, openRun: null })
  sdk.queries.list = { runs: rows }
  const strip = SessionStrip()
  assert.deepEqual(trayRowIds(strip), ['f1', 'i1', 'r1'],
    'tray keeps failed + interrupted (ended-but-attention) and the live row; drops done/stopped/cancelled')
  assert.equal(captionOf(strip), '2 of 3 runs need you · 1 failed · 1 interrupted',
    'the caption states the attention clauses it counts')
  const rail = findBy(strip, n => n.type === PillRail)[0]
  assert.deepEqual(rail.props.runs.map(r => r.id), ['r1'],
    'the rail keeps only the live row — interrupted is not in play and failed is terminal')
}

// -- 5. a stamped terminal row is out of play even while its status says running
{
  const rows = [run('settle-race', 'running', { terminal: true }), run('live', 'running')]
  sdk.atoms.focusedSessionId.set(FOCUS)
  mod.$trayGate.set(true)
  mod.$trayOpen.set(null)
  sdk.queries.list = { runs: rows }
  const strip = SessionStrip()
  const rail = findBy(strip, n => n.type === PillRail)[0]
  assert.deepEqual(rail.props.runs.map(r => r.id), ['live'],
    'a settle race (status running, terminal:true) never paints as in play')
  assert.deepEqual(trayRowIds(strip), [],
    'nor does it enter the attention tray: the stamp wins both admissions')
}

console.log('ALL PASS test_tray_attention_fixture (rail in-play vs tray attention on one census, witness rows+caption exact, plural verb, attention vocabulary, terminal stamp)')
rmSync(tmp, { recursive: true, force: true })
