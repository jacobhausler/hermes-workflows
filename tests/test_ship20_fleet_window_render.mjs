// Render-level fleet-window pins (bd_2026-11-13-s20-fleet-window repair,
// @scope PaneTabTitle). Mounts the ACTUAL tab-title component over the
// faithful pinned-SDK double and walks the emitted tree. Laws pinned here:
//  1. The mounted control shows WITHOUT injected owned history: nothing
//     seeds a window list first (the rejected candidate's registry had to be
//     hand-fed before its title showed anything); the title renders the
//     explicit unavailable census from a cold mount.
//  2. The run count stays the ONE number in the title; the window census is
//     separately defined — byte-identical under 0/1/8/60/3000 runs, so it is
//     never a duplicate run count (ui2 tab-count law).
//  3. No Close button and no close receipt render: a click could only
//     restate bookkeeping (closing is unprovable on this SDK), so the
//     control states 'unavailable' instead of faking a door.
//  4. Zero host calls across every mount and the close verb: no
//     conversation-history write of any kind, and no window — user or
//     otherwise — is reached. All external effects are test doubles.
import assert from 'node:assert/strict'
import { readFileSync, writeFileSync, mkdtempSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join, dirname } from 'node:path'
import { pathToFileURL } from 'node:url'

const here = dirname(new URL(import.meta.url).pathname)
const src = readFileSync(join(here, '..', 'desktop', 'plugin.js'), 'utf8')

const now = Date.now()
const iso = min => new Date(now - min * 60000).toISOString()
const run = (id, status) => ({ id, status, updated: iso(3), name: id, owner: { session_id: `20260101_000000_${id}` } })
const censusData = n => ({
  runs: Array.from({ length: n }, (_, i) => run(`r${i}`, i < 2 ? 'running' : 'done')),
  counts: { running: Math.min(n, 2), held: 0, failed: 0, total: n },
  total: n
})

const tmp = mkdtempSync(join(tmpdir(), 'wf-fleetwin-r2-render-'))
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
export const atom0 = atom
export const Badge = 'Badge', Button = 'Button', cn = (...a) => a.filter(Boolean).join(' ')
export const Codicon = 'Codicon', EmptyState = 'EmptyState', ScrollArea = 'ScrollArea'
export const StatusDot = 'StatusDot', PanelListRow = 'PanelListRow', PanelPill = 'PanelPill'
export const PanelSectionLabel = 'PanelSectionLabel'
export const HOST_CALLS = []
const door = name => (...args) => { HOST_CALLS.push([name, ...args]) }
export const host = {
  // Mirrors the pinned SDK surface (hermes-agent@8b66a51036): session /
  // gateway / profile / viewport state atoms, handle-less session door,
  // sessions pin/reorder/colour only — and NO window enumeration, NO close.
  state: {
    activeSessionId: atom(''), awaitingResponse: atom(false), busy: atom(false),
    busyBySession: atom({}), connectionId: atom(null), cwd: atom(''),
    focusedSessionId: atom(''), focusedSessionOwner: atom(null),
    focusedSessionProfile: atom(''), focusedStoredSessionId: atom(''),
    focusedUsage: atom(null), gateway: atom('idle'), model: atom('m'),
    profile: atom('default'), viewport: atom({ width: 0, height: 0, narrow: false })
  },
  settings: { get: door('settings.get'), set: door('settings.set') },
  notify: door('notify'),
  notifyError: door('notifyError'),
  navigate: door('navigate'),
  openSession: async (...args) => { HOST_CALLS.push(['openSession', ...args]) },
  sessions: {
    pin: door('sessions.pin'), reorder: door('sessions.reorder'),
    reorderPinned: door('sessions.reorderPinned'), setColor: door('sessions.setColor')
  },
  composer: { submit: door('composer.submit'), insertText: door('composer.insertText') },
  request: async (...args) => { HOST_CALLS.push(['request', ...args]); return {} }
}
export const useValue = a => (a && typeof a.get === 'function' ? a.get() : null)
export const useQuery = () => ({ data: globalThis.__WF_STUB_DATA })
export const ROUTES_AREA = 'routes', PANES_AREA = 'panes', TRANSCRIPT_DIRECTIVE_AREA = 'transcript.directives'
export const COMPOSER_AREAS = { top: 'composer.top' }
export const useMutation = () => ({})
export const useQueryClient = () => ({})
`)
const modPath = join(tmp, 'plugin-under-test.mjs')
writeFileSync(modPath, src
  .replaceAll("'@hermes/plugin-sdk'", JSON.stringify(pathToFileURL(sdkPath).href))
  .replaceAll("'react'", JSON.stringify(pathToFileURL(reactPath).href))
  .replaceAll("'react/jsx-runtime'", JSON.stringify(pathToFileURL(jsxPath).href)))
const mod = await import(pathToFileURL(modPath).href)
const sdk = await import(pathToFileURL(sdkPath).href)
const { PaneTabTitle, windowCensusLine, closeOwnedWindows } = mod

// -- 0. this component is the one the pane registers (real caller, not a
// private copy the test could puppeteer).
assert.match(src, /tabTitle:\s*\(\)\s*=>\s*jsx\(PaneTabTitle, \{\}\)/,
  'the mounted control is the pane registration site itself')

// -- 1. cold mount, no injected owned history: nothing was seeded, so any
// rendered window state can only be the explicit unavailable reading.
globalThis.__WF_STUB_DATA = censusData(3)
sdk.HOST_CALLS.length = 0
const tree = PaneTabTitle()
const text = JSON.stringify(tree)
assert.equal(tree.type, 'span')
assert.equal(tree.props.children[0], 'WORKFLOWS · 2', 'the ONE global run count rides unchanged')
const CENSUS = ` · ${windowCensusLine()}`
assert.equal(tree.props.children[1].props.children, CENSUS,
  'the census rides beside the count as words over a cold mount')
assert.doesNotMatch(text, /w-live|w-done|w-orphan|Local window record closed/,
  'no invented records and no close-receipt copy — nothing closed to receipt')

// -- 2. no fake close: zero Button nodes, the close control's state is the
// unavailable census reading itself.
const countType = (el, t) => {
  if (!el || typeof el !== 'object') return 0
  let hits = el.type === t ? 1 : 0
  const kids = Array.isArray(el.props?.children) ? el.props.children : [el.props?.children]
  for (const k of kids) hits += countType(k, t)
  return hits
}
assert.equal(countType(tree, 'Button'), 0,
  'Close never renders as a door the plugin cannot walk (unprovable closing predicate)')
assert.match(String(tree.props.children[1].props.title), /unavailable/,
  'the tooltip names why: no ownership or close handle on the pinned SDK')

// -- 3. independence from run counts: the run count moves, the census does
// not, byte for byte — including a zero-run fleet and an absurd one.
for (const n of [0, 1, 8, 60, 3000]) {
  globalThis.__WF_STUB_DATA = censusData(n)
  const t = PaneTabTitle()
  assert.equal(t.props.children[0], `WORKFLOWS · ${Math.min(n, 2)}`, `run count reads ${n}-row data`)
  assert.equal(t.props.children[1].props.children, CENSUS, 'census invariant under load')
  assert.doesNotMatch(t.props.children[1].props.children, /\d/, 'the census can never echo a run count')
}

// -- 4. zero host calls: mount reads nothing, the close verb touches
// nothing (no conversation-history write: no request, no composer, no
// sessions mutation), so every window — the user's and any other — is
// byte-identically unreachable.
const r = closeOwnedWindows()
assert.deepEqual(r, { closed: 0, closeState: 'unavailable', predicate: 'unprovable' })
assert.deepEqual(sdk.HOST_CALLS, [], 'mount + census + close issued zero host door calls')

console.log('ship20 fleet-window render pins: OK')
