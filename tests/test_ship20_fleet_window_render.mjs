// Fleet-census RENDER pins (2.1 rewrite of the window-census render test).
// The tab title carries the ONE global run count (unchanged law); the pane
// row renders Live/Done/Unowned/Asks as run-derived counts with the Asks
// jump a real button; no window numbers are fabricated on a cold mount; the
// rider discloses partial coverage (loaded-of-total / page cap) exactly as
// the fetcher measured it.
import assert from 'node:assert/strict'
import { readFileSync, writeFileSync, mkdtempSync, rmSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join, dirname } from 'node:path'
import { pathToFileURL } from 'node:url'

const here = dirname(new URL(import.meta.url).pathname)
const src = readFileSync(join(here, '..', 'desktop', 'plugin.js'), 'utf8')
const tmp = mkdtempSync(join(tmpdir(), 'wf-fleet-census-'))
const jsxPath = join(tmp, 'jsx-stub.mjs')
writeFileSync(jsxPath, `
export const jsx = (type, props, key) => ({ type, props: props || {}, key })
export const jsxs = jsx
export const Fragment = 'Fragment'
`)
const reactPath = join(tmp, 'react-stub.mjs')
writeFileSync(reactPath, `
export const useEffect = () => {}, useId = () => 't-0', useRef = () => ({ current: null }), useState = i => [typeof i === 'function' ? i() : i, () => {}]
export default { useEffect, useId, useRef, useState }
`)
const sdkPath = join(tmp, 'sdk-stub.mjs')
writeFileSync(sdkPath, `
const atom = v => { let x = v; return { get: () => x, set: n => { x = n } } }
export { atom }
export const Badge = 'Badge', Button = 'Button', cn = (...a) => a.filter(Boolean).join(' ')
export const Codicon = 'Codicon', EmptyState = 'EmptyState', ScrollArea = 'ScrollArea'
export const StatusDot = 'StatusDot', PanelListRow = 'PanelListRow', PanelPill = 'PanelPill'
export const PanelSectionLabel = 'PanelSectionLabel'
export const HOST_CALLS = []
export const NAVIGATIONS = []
export const host = { state: { focusedSessionId: atom(''), focusedStoredSessionId: atom('') }, navigate: p => NAVIGATIONS.push(p), notify: () => {}, openSession: async () => {} }
export const ROUTES_AREA = 'routes', PANES_AREA = 'panes', TRANSCRIPT_DIRECTIVE_AREA = 'transcript.directives'
export const COMPOSER_AREAS = { top: 'composer.top' }
export const useMutation = () => ({ isPending: false, mutate: () => {} })
export const useQueryClient = () => ({ invalidateQueries: () => {} })
export const useQuery = q => {
  const key = q && q.queryKey
  if (key && key[1] === 'run') return { data: globalThis.__stubDetail }
  return { data: globalThis.__stubRuns ? { runs: globalThis.__stubRuns } : undefined, error: null }
}
export const useValue = a => (a && typeof a.get === 'function' ? a.get() : null)
`)
const modPath = join(tmp, 'plugin-under-test.mjs')
writeFileSync(modPath, src
  .replaceAll("'@hermes/plugin-sdk'", JSON.stringify(pathToFileURL(sdkPath).href))
  .replaceAll("'react'", JSON.stringify(pathToFileURL(reactPath).href))
  .replaceAll("'react/jsx-runtime'", JSON.stringify(pathToFileURL(jsxPath).href)))
const mod = await import(pathToFileURL(modPath).href)
const sdkMod = await import(pathToFileURL(sdkPath).href)

const walk = (n, f) => {
  if (n == null || typeof n === 'boolean' || typeof n === 'string') return
  if (Array.isArray(n)) return n.forEach(x => walk(x, f))
  f(n)
  if (typeof n.type === 'function') walk(n.type(n.props || {}), f)
  else walk(n.props?.children, f)
}
const textsOf = tree => { const t = []; walk(tree, n => { if (typeof n.props?.children === 'string') t.push(n.props.children) }); return t.join(' | ') }
const buttons = tree => { const b = []; walk(tree, n => { if (n.type === 'button') b.push(n) }); return b }

// -- 1. the tab title: ONE global count, the census rider deleted (D17) -------
globalThis.__stubRuns = [{ id: 'a', status: 'running', name: 'a', owner: { session_id: 'x' } }, { id: 'b', status: 'running', name: 'b', owner: { session_id: 'x' } }]
const title = mod.PaneTabTitle()
assert.equal(title.props.children, 'WORKFLOWS · 2', 'the ONE global run count rides unchanged')
assert.ok(!JSON.stringify(title).includes('unavailable'), 'the permanent unavailable string is deleted with its stub')

// -- 2. the pane census row renders honest counts + the Asks jump ------------
const row = (id, status, owner, updated) => ({ id, name: id, status, owner, started: updated, updated })
globalThis.__stubRuns = [
  row('r1', 'running', { session_id: 'S1' }, '2026-01-01T00:05:00Z'),
  row('h1', 'held', { session_id: 'S1' }, '2026-01-01T00:04:00Z'),
  row('d1', 'done', { session_id: 'S2' }, '2026-01-01T00:03:00Z'),
  row('u1', 'failed', {}, '2026-01-01T00:02:00Z'),
]
const pane = mod.WorkflowsPane()
const t = textsOf(pane)
assert.match(t, /Live · 2 \| Done · 1 \| Unowned · 1/, 'the census pill bar answers run-derived counts (RC11 middot law)')
const asks = buttons(pane).find(b => String(b.props.children).startsWith('Asks'))
assert.ok(asks, 'Asks is a real affordance (the designed jump), not a sentence')
assert.equal(String(asks.props.children), 'Asks · 1', 'Asks counts unresolved decisions only')
asks.props.onClick()
assert.deepEqual(sdkMod.NAVIGATIONS, ['/workflows'], 'Asks jumps to the record where the decision lives')
assert.match(t, /Held · 1/, 'RC11 (01/23 band law): the held decision renders under the sentence-case group band (pills 1:1 with sections)')

// -- 3. cold mount: unknown data answers 'runs unknown', zero fabricated ------
globalThis.__stubRuns = undefined
const cold = textsOf(mod.WorkflowsPane())
assert.match(cold, /runs unknown/, 'no payload — the census says unknown, never 0-in-costume')

rmSync(tmp, { recursive: true, force: true })
console.log('ship20 fleet-census render pins: OK (title, census row, Asks jump, cold-mount honesty)')
