#!/usr/bin/env node
/**
 * motion_pair regression control (bd_2026-11-13-s20-motion-core +
 * bd_2026-11-13-s20-motion-style, single-writer composition).
 *
 * The reviewed regression: replaying both bead changes onto the fixed base
 * registers MOTION_TOKENS twice in desktop/plugin.js, so the module dies at
 * parse time ("Identifier 'MOTION_TOKENS' has already been declared"). The
 * resolution must keep ONE source of truth while preserving both exact
 * behavioral contracts: motion-core (frozen fifteen-token table) and
 * motion-style (DESIGN Round 10 table verbatim, in emitted order).
 *
 * Loading uses the same stub-SDK shape as the sibling motion tests — no
 * Desktop mounts, no timers, deterministic clock only.
 */
import assert from 'node:assert/strict'
import { readFileSync, writeFileSync, mkdtempSync, rmSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join, dirname } from 'node:path'
import { pathToFileURL } from 'node:url'

const here = dirname(new URL(import.meta.url).pathname)
const src = readFileSync(join(here, '..', 'desktop', 'plugin.js'), 'utf8')

// -- 1. one declaration, no competing export ------------------------------------
const decls = src.match(/export const MOTION_TOKENS\b/g) || []
assert.equal(decls.length, 1,
  'MOTION_TOKENS is declared exactly once in plugin.js — the duplicate registration that made the composed module unparseable stays fixed')

// -- load the real module against a stub SDK (sibling-test shape) ---------------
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
const tmp = mkdtempSync(join(tmpdir(), 'wf-motion-pairing-'))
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
let mod
try {
  mod = await import(pathToFileURL(modPath).href)
} finally {
  rmSync(tmp, { recursive: true, force: true })
}

// -- 2. motion-core contract survives: frozen table ------------------------------
assert.ok(Object.isFrozen(mod.MOTION_TOKENS),
  'the single shared token table is frozen (the motion-core registration-as-data contract holds on the survivor)')

// -- 3. motion-style contract survives: table == golden emission, order exact ----
const golden = readFileSync(join(here, 'ship20-style-identity.golden.css'), 'utf8')
const emitted = [...golden.matchAll(/^\s+(--(?:dur|ease)-[a-z-]+):\s*(.+);$/gm)].map(m => [m[1], m[2]])
assert.equal(emitted.length, 15, 'the golden emission declares exactly fifteen tokens')
assert.deepEqual(Object.entries(mod.MOTION_TOKENS), emitted,
  'the surviving table equals the golden emitted bytes verbatim, in emitted order (Round 10 vocabulary, single source of truth)')

// -- 4. the allocator consumes the single table through tokenMs ------------------
let t = 1000
const al = mod.createMotionAllocator({ clock: () => t })
assert.equal(al.request({ id: 's', cls: 'attention', ts: t, oneShot: true, token: '--dur-done' }).verdict, 'active')
t += 239
assert.deepEqual(al.advance(t), [], 'the 240ms --dur-done settle is still running one ms early — the duration came from the shared table')
t += 1
assert.deepEqual(al.advance(t).map(m => `${m.id}:${m.to}:${m.reason}`), ['s:static:settled'],
  'the one-shot settles at anchor+duration exactly (allocator reads the one registered vocabulary)')
assert.equal(al.stats().active, 0)

console.log(`pairing control OK: single frozen MOTION_TOKENS table feeds both the digest sheet (${mod.STYLE_HREF}) and the allocator`)
