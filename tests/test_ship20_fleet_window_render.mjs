// Fleet-census RENDER pins (2.1 rewrite of the window-census render test;
// RC11 round 1 re-pinned to REVISIONS item 9 + item 3). The tab title carries
// the ONE global run count (unchanged law); the census renders as run-derived
// COUNTS ON THE FILTER CHIPS; the ask door is the held ROW's own control, not
// a pill that navigates away; no window numbers are fabricated on a cold
// mount; the rider discloses partial coverage (loaded-of-total / page cap)
// exactly as the fetcher measured it.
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
  // RC11 round 1: the row's anatomy lives in the list row's SLOTS, not in a
  // children array (PanelListRow takes title/meta/lead props) — walk them so
  // the row's answer door is visible to a render pin.
  if (n.props && (n.props.title || n.props.meta)) { walk(n.props.title, f); walk(n.props.meta, f) }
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
  // A hold WITH context: REVISIONS item 3 keeps the answer in the row as one
  // door control rather than stacking options it cannot weigh inline.
  { ...row('h1', 'held', { session_id: 'S1' }, '2026-01-01T00:04:00Z'),
    held_gate: { id: 'review', question: 'Ship the census rework?', options: ['approve', 'defer'],
      context: 'Two lanes are waiting on this call.' } },
  row('d1', 'done', { session_id: 'S2' }, '2026-01-01T00:03:00Z'),
  row('u1', 'failed', {}, '2026-01-01T00:02:00Z'),
]
const pane = mod.WorkflowsPane()
const t = textsOf(pane)
// RC11 round 1 (REVISIONS item 9): the hygiene strip is deleted — the census
// rides the FILTER CHIPS, one chip per section, the count welded to the label.
const chipText = buttons(pane).map(b => String(b.props.children)).filter(x => /^(All|Held|Interrupted|Running|Finished) \d+$/.test(x))
assert.deepEqual(chipText, ['All 4', 'Held 1', 'Interrupted 1', 'Running 1', 'Finished 1'],
  'the chip row answers the run-derived census in section order (RC11 chip-count law)')
assert.ok(!/\bUnowned\b|\bLive ·|\bAsks ·/.test(t), 'no second census grammar survives the strip deletion')
// Item 9's zero tier: a bucket with no runs keeps its chip, dimmed and live.
// (The capture fixture has no empty bucket, so the law is pinned here.)
globalThis.__stubRuns = [
  { ...row('h9', 'held', { session_id: 'S1' }, '2026-01-01T00:04:00Z'),
    held_gate: { id: 'g', question: 'Ship it?', options: ['approve'] } }
]
const pane9 = mod.WorkflowsPane()
const chips9 = buttons(pane9).filter(b => /^(All|Held|Interrupted|Running|Finished) \d+$/.test(String(b.props.children)))
assert.deepEqual(chips9.map(b => String(b.props.children)),
  ['All 1', 'Held 1', 'Interrupted 0', 'Running 0', 'Finished 0'],
  'a zero bucket still answers its chip with a zero, not a gap in the row')
assert.deepEqual(chips9.map(b => b.props.style.opacity), [1, 1, 0.55, 0.55, 0.55],
  'zero-count chips ride at .55 opacity')
assert.ok(chips9.every(b => typeof b.props.onClick === 'function'),
  'and every one of them is still clickable (a zero filter is a filter you can select)')
globalThis.__stubRuns = [
  row('r1', 'running', { session_id: 'S1' }, '2026-01-01T00:05:00Z'),
  { ...row('h1', 'held', { session_id: 'S1' }, '2026-01-01T00:04:00Z'),
    held_gate: { id: 'review', question: 'Ship the census rework?', options: ['approve', 'defer'],
      context: 'Two lanes are waiting on this call.' } },
  row('d1', 'done', { session_id: 'S2' }, '2026-01-01T00:03:00Z'),
  row('u1', 'failed', {}, '2026-01-01T00:02:00Z'),
]
// Item 3: the ask door is the ROW's own answer control, not a pill that
// navigates away — a gate with context answers through the door.
const door = buttons(pane).find(b => String(b.props.children) === 'Answer…')
assert.ok(door, 'the held row carries its answer door (one click, in the row)')
door.props.onClick({ stopPropagation: () => {} })
assert.deepEqual(sdkMod.NAVIGATIONS, [], 'the row door opens OVER THE LANDING — no record navigation (item 3)')
assert.match(t, /Held · 1/, 'RC11 (01/23 band law): the held decision renders under the sentence-case group band (pills 1:1 with sections)')

// -- 3. cold mount: unknown data answers 'counting…', zero fabricated --------
// r4:landing (REVISIONS item 25): the pending count line says 'counting…'
// (the old 'runs unknown' read like a failed read); the law is unchanged —
// no payload, no number.
globalThis.__stubRuns = undefined
const cold = textsOf(mod.WorkflowsPane())
assert.match(cold, /counting…/, 'no payload — the census says it is counting, never 0-in-costume')
assert.doesNotMatch(cold, /\b0 (held|running|interrupted|done)\b|\b(All|Held|Running|Finished) (0|\?)(?!\d)/,
  'a pending census paints no zero and no chip row')

rmSync(tmp, { recursive: true, force: true })
console.log('ship20 fleet-census render pins: OK (title, chip census, row answer door, cold-mount honesty)')
