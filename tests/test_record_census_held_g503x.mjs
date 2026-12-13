// est-g503x / RC11 frame 16 (16-sparse-canvas-fixed-12-at-2560): ONE status
// vocabulary on the record. The canvas card paints a live gate `held` (nodeState)
// and the End cell says 'gate merge — awaiting answer'; the drawer's node census
// and progress bar used to count the same gate as a raw `pending` row, so one
// screen carried two vocabularies ("2 pending" beside a `held` card).
//
// Pinned here: the drawer census and the progress bar derive every status
// through nodeState, so a live gate is counted `held` and leaves `pending`.
// The negative control (same graph, no live gate) still reads '2 pending' and
// never says 'held' — the assertion measures the hold, not the word.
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
export const useMemo = f => f(), useCallback = f => f, useLayoutEffect = () => {}
export default { useEffect, useId, useRef, useState, useMemo, useCallback, useLayoutEffect }
`
const stubJsx = `
export const jsx = (type, props, key) => ({ type, props: props || {}, key })
export const jsxs = jsx
export const Fragment = 'Fragment'
`
const tmp = mkdtempSync(join(tmpdir(), 'wf-g503x-census-'))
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

// Painted text: children plus every object-valued named slot.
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
const find = (n, pred, out = []) => {
  if (n == null || typeof n !== 'object') return out
  if (pred(n)) out.push(n)
  const p = n.props ?? {}
  for (const v of [p.children, ...Object.values(p)]) {
    if (Array.isArray(v)) v.forEach(x => find(x, pred, out))
    else if (v && typeof v === 'object') find(v, pred, out)
  }
  return out
}

// The frame-16 graph: twelve nodes, six finished, one running, one waiting,
// one gate (merge) held by the live gate, one pending, one skipped, one cancelled.
const DEFS = [
  { id: 'intake' }, { id: 'triage', after: ['intake'] }, { id: 'enrich', after: ['triage'] },
  { id: 'value', after: ['triage'] }, { id: 'reconcile', after: ['enrich', 'value'] },
  { id: 'archive', after: ['reconcile'] }, { id: 'publish', after: ['reconcile'] },
  { id: 'notify', after: ['publish'] }, { id: 'merge', type: 'gate', after: ['publish'] },
  { id: 'audit', after: ['merge'] }, { id: 'sweep', after: ['merge'] }, { id: 'report', after: ['audit', 'sweep'] }
]
const NODES = {
  intake: { status: 'done' }, triage: { status: 'done' }, enrich: { status: 'done' }, value: { status: 'done' },
  reconcile: { status: 'done' }, archive: { status: 'done' }, publish: { status: 'running' },
  notify: { status: 'waiting' }, merge: { type: 'gate', status: 'pending' },
  audit: { status: 'pending' }, sweep: { status: 'skipped' }, report: { status: 'cancelled' }
}
const GATE = { id: 'merge', question: 'Merge the sweep after review?', options: ['approve', 'hold'] }

function drawerSummary (gate) {
  sdk.queries.list = { runs: [{ id: 'demo-sparse12', name: 'demo-sparse12', status: 'held' }], total: 1 }
  sdk.queries.run = {
    id: 'demo-sparse12', name: 'demo-sparse12', status: 'held', runner_live: true,
    graph: { nodes: DEFS }, nodes: NODES, nodes_done: 6, nodes_total: 12,
    held_gate: gate, gate,
    metrics: { tokens_in: 4100000, tokens_out: 210000, api_calls: 63, tool_calls: 31, cost: 0 }
  }
  mod.$selRun.set('demo-sparse12')
  mod.$selNode.set(null)
  const page = mod.WorkflowsPage()
  const [rec] = find(page, e => typeof e.type === 'function' && e.type.name === 'RecordSurface')
  assert.ok(rec, 'the record route renders RecordSurface')
  const surface = rec.type(rec.props)
  const [summaryNode] = find(surface, e => typeof e.type === 'function' && e.type.name === 'RunSummary')
  assert.ok(summaryNode, 'the record carries its run summary')
  // The drawer tier (>=1500) is chosen by a measured container width the node
  // harness cannot produce (no ResizeObserver); the DRAWER variant is the unit
  // under test, so it is rendered directly from the same component.
  return summaryNode.type({ detail: summaryNode.props.detail, variant: 'drawer' })
}

let fails = 0
const check = (label, fn) => {
  try { fn(); console.log('PASS ' + label) } catch (e) { fails++; console.log('FAIL ' + label + ' :: ' + e.message) }
}

// -- the fix: the live gate is counted `held`, and `pending` loses it ----------
check('drawer census counts a live gate as held, not as a raw pending row', () => {
  const summary = drawerSummary(GATE)
  const census = find(summary, e => e.props?.className === 'wf-rec-census')[0]
  assert.ok(census, 'the drawer census renders')
  const said = texts(census)
  assert.ok(said.includes('1 held'), `census names the hold: ${said.join(' | ')}`)
  assert.ok(!said.includes('2 pending'), `the held gate is not also counted pending: ${said.join(' | ')}`)
  assert.ok(said.includes('1 pending'), `the one genuinely pending node stays pending: ${said.join(' | ')}`)
  for (const w of ['6 finished', '1 running', '1 waiting', '1 skipped', '1 cancelled']) {
    assert.ok(said.includes(w), `census keeps '${w}': ${said.join(' | ')}`)
  }
})

// -- the progress bar reads the same derivation -------------------------------
check('progress bar segment takes the held tone for the live gate', () => {
  const summary = drawerSummary(GATE)
  const bar = find(summary, e => e.props?.className === 'wf-rec-bar')[0]
  assert.ok(bar, 'the progress bar renders')
  const segs = bar.props.children
  const byId = new Map(segs.map(s => [s.key, s]))
  const held = byId.get('merge')
  const pending = byId.get('audit')
  assert.equal(held.props.style.background, 'var(--wf-status-held)',
    'the gate segment reads the held ink the card uses')
  assert.equal(pending.props.style.background, 'var(--ui-stroke-secondary, #1d263c)',
    'a genuinely pending node keeps its hairline segment tier (EDGE_TONE.pending)')
})

// -- negative control: with no live gate the same graph is '2 pending' --------
check('negative control: no live gate ⇒ no held word and two pending nodes', () => {
  const summary = drawerSummary(null)
  const census = find(summary, e => e.props?.className === 'wf-rec-census')[0]
  const said = texts(census)
  assert.ok(said.includes('2 pending'), `without a gate the census is two pending: ${said.join(' | ')}`)
  assert.ok(!said.some(s => /\bheld\b/.test(s)), `no held word without a hold: ${said.join(' | ')}`)
  const bar = find(summary, e => e.props?.className === 'wf-rec-bar')[0]
  const merge = bar.props.children.find(s => s.key === 'merge')
  assert.equal(merge.props.style.background, 'var(--ui-stroke-secondary, #1d263c)',
    'the gate node falls back to its own pending row when nothing holds it')
})

mod.$selRun.set(null)
mod.$selNode.set(null)
sdk.queries.run = null
sdk.queries.list = { runs: [] }
console.log(fails ? `FAIL ${fails} check(s)` : 'ALL PASS g503x record census')
process.exit(fails ? 1 : 0)
