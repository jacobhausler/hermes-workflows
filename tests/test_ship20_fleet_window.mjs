// Fleet-window hygiene model pins (bd_2026-11-13-s20-fleet-window repair,
// @scope window-ownership). The independent review held the first candidate:
// a plugin-side registry is NOT ownership, and `host.windows.list` was a
// guessed capability the pinned SDK never surveyed into existence. This lane
// therefore ships what the pinned SDK actually supports — nothing, explicitly.
// Laws pinned here, over a recording double of the pinned host surface
// (hermes-agent@8b66a51036c1e20920a17cdd049fdf55c968d683,
// apps/desktop/src/sdk/index.ts):
//  1. Window ownership is UNAVAILABLE on this SDK and the census says so in
//     words — Live / Done / Unowned shown, zero numbers fabricated.
//  2. No synthetic registry stands in for ownership: plugin.js carries no
//     window-list atom and no door call this file alone invents.
//  3. The closing predicate is named unprovable: no close handle to instruct
//     a close, no enumeration to observe one. The close verb therefore
//     touches nothing: zero host calls, zero REST, zero state writes — so
//     conversation history and every window (user or otherwise) provably
//     never change.
// All external effects are test doubles: no real app, no REST.
import assert from 'node:assert/strict'
import { readFileSync, writeFileSync, mkdtempSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join, dirname } from 'node:path'
import { pathToFileURL } from 'node:url'

const here = dirname(new URL(import.meta.url).pathname)
const src = readFileSync(join(here, '..', 'desktop', 'plugin.js'), 'utf8')

// Host double shaped like the pinned SDK surface (sdk/index.ts:669-1660):
// state/settings/notify/navigate/sessions/openSession/request/composer — and
// NO window enumeration, NO close handle, exactly like the real pin. Every
// mutator door records its call; a census or close that ever reaches one of
// them shows up in HOST_CALLS.
const tmp = mkdtempSync(join(tmpdir(), 'wf-fleetwin-r2-'))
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
  // host.state at the pin exposes ONLY session/gateway/profile/viewport
  // readonly atoms (sdk/index.ts:670-717) — nothing window-shaped.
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
  // The session door returns Promise<void> at the pin (sdk/index.ts:957):
  // a handle-less open cannot seed an owned set.
  openSession: async (...args) => { HOST_CALLS.push(['openSession', ...args]) },
  sessions: {
    pin: door('sessions.pin'), reorder: door('sessions.reorder'),
    reorderPinned: door('sessions.reorderPinned'), setColor: door('sessions.setColor')
  },
  composer: { submit: door('composer.submit'), insertText: door('composer.insertText') },
  request: async (...args) => { HOST_CALLS.push(['request', ...args]); return {} }
}
export const useValue = a => (a && typeof a.get === 'function' ? a.get() : null)
export const useQuery = () => ({ data: undefined })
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
const {
  WINDOW_CENSUS_LABELS, WINDOW_CENSUS_STATE, WINDOW_CLOSE_STATE,
  WINDOW_CLOSE_PREDICATE, windowCensusLine, closeOwnedWindows
} = mod

// -- 1. the double is the pin: a faithful host surface with NO window door.
// The prior candidate's sin was feature-detecting `host.windows.list`, a key
// that exists nowhere in the SDK; this pin keeps that lie from returning in
// either direction: the double has no windows key (matching the pin), and
// the module never consults a host at all — ownership is a surveyed
// constant, not a runtime guess.
assert.equal('windows' in sdk.host, false, 'the pinned host double carries no windows surface (matches the SDK survey)')

// -- 2. explicit unavailable census, no fabricated numbers.
assert.deepEqual(WINDOW_CENSUS_LABELS, ['Live', 'Done', 'Unowned'],
  'the hygiene labels are the study set (ui2 FINAL.md copy audit)')
assert.equal(WINDOW_CENSUS_STATE, 'unavailable', 'unavailable stays explicit')
assert.equal(windowCensusLine(), 'Live · Done · Unowned · unavailable',
  'the mounted reading is words, never a number the plugin fabricated')
assert.equal(windowCensusLine.length, 0,
  'the census sentence is zero-arity BY LAW: it cannot read run rows or run ' +
  'counts, so Live/Done/Unowned is independent of run counts structurally, not by discipline')
assert.doesNotMatch(windowCensusLine(), /\d/, 'no digits: never a duplicate run count wearing a census costume')

// -- 3. no synthetic registry masquerading as ownership.
assert.equal('$windows' in mod, false, 'no plugin-side window atom — the rejected candidate registry stays dead')
assert.equal('$closeReceipt' in mod, false, 'no close receipt — nothing closes, so nothing may claim it did')
assert.doesNotMatch(src, /\$windows\b/, 'plugin.js carries no window-list atom')
assert.doesNotMatch(src, /windows\.list|host\.windows/, 'no guessed SDK capability survives in source')
assert.doesNotMatch(src, /\$closeReceipt/, 'no bookkeeping-only close receipt state')

// -- 4. the closing predicate is named, and named unprovable.
assert.equal(WINDOW_CLOSE_STATE, 'unavailable', 'close is explicit unavailable, not a silent no-op')
assert.equal(WINDOW_CLOSE_PREDICATE, 'unprovable',
  'the closing predicate is named: without a close handle the plugin cannot ' +
  'instruct a Desktop window to close, and without enumeration it cannot ' +
  'observe one closed — any Close here would restate bookkeeping')
assert.match(src, /cannot instruct[\s\S]*cannot observe|without a close handle[\s\S]*without enumeration/,
  'the region comment states both unprovability clauses')

// -- 5. zero-touch close: no host call of any kind — hence no
// conversation-history write (request/composer/sessions never fire) and no
// other window reached (no door names one). With ctxRest unregistered, any
// api() use would also throw, and it does not.
sdk.HOST_CALLS.length = 0
const r1 = closeOwnedWindows()
assert.deepEqual(r1, { closed: 0, closeState: 'unavailable', predicate: 'unprovable' },
  'the verb closes nothing, claims nothing, and says which two ways it is unavailable')
assert.deepEqual(sdk.HOST_CALLS, [], 'census + close issue zero host door calls')
windowCensusLine()
assert.deepEqual(sdk.HOST_CALLS, [], 'reading the census is side-effect free too')

// -- 6. independence under load: any run data the pane can hold leaves the
// census byte-identical (the render leg repeats this through the mounted
// component; here it is the pure sentence against noise anyway).
for (const n of [0, 1, 8, 60, 3000]) {
  assert.equal(windowCensusLine(), 'Live · Done · Unowned · unavailable',
    `census invariant with ${n} runs in flight`)
}

console.log('ship20 fleet-window model pins: OK')
