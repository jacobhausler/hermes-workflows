#!/usr/bin/env node
/**
 * bd_2026-11-13-s20-motion-style — the emitted motion stylesheet identifies
 * its FULL content. The real desktop/plugin.js is loaded against stub
 * '@hermes/plugin-sdk', 'react' and 'react/jsx-runtime' blobs (same shape as
 * test_tab_polish_48), so the assertions read the actual emitted bytes of the
 * actual exported mechanism — no string-match-only acceptance, no allocator
 * required (the 32i motion-core pool is a separate bead).
 *
 * Controls pinned here:
 *  1. token-set: MOTION_TOKENS is EXACTLY the 15 approved Round 10 dur/ease
 *     tokens (the shipped motion contract "Registered motion tokens") — names,
 *     values and table order byte-exact, in both directions; no other
 *     --dur-* or --ease-* custom property may appear in the emitted bytes.
 *  2. golden-byte: the sheet PolishStyles emits equals ship20-style-identity.
 *     golden.css byte-for-byte (full emitted bytes, fixture included).
 *  3. full-byte identity: STYLE_HREF is styleHrefFor over the WHOLE children
 *     string the injector mounts — head, middle and tail mutations (even
 *     trailing whitespace) each change the digest, so identity is the full
 *     emission, never a prefix or a lane fragment.
 *  4. single sheet + duplicate registration: ONE jsx('style' call site, ONE
 *     PolishStyles mount, two mounts yield byte-identical elements (React 19
 *     href dedupe collapses them), and the href keeps the numeric shape the
 *     incumbent test_tab_polish_48 dedupe pin expects.
 *  5. no build/runtime shim: the digest is plain JS computed at module-eval
 *     (a string, not a promise/URL), the sheet carries no @import and no
 *     url() — single-file SDK packaging untouched.
 */
import assert from 'node:assert/strict'
import { readFileSync, writeFileSync, mkdtempSync, rmSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join, dirname } from 'node:path'
import { pathToFileURL } from 'node:url'

const here = dirname(new URL(import.meta.url).pathname)
const src = readFileSync(join(here, '..', 'desktop', 'plugin.js'), 'utf8')

// -- load the real module against a stub SDK (test_tab_polish_48 shape) --------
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
const tmp = mkdtempSync(join(tmpdir(), 'wf-styleidentity-'))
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

// =================================================================================
// 1. Token-set control — exactly the 15 approved Round 10 dur/ease tokens.
// =================================================================================
const APPROVED = [
  ['--dur-pulse-fresh', '2000ms'],
  ['--dur-pulse-quiet', '4000ms'],
  ['--dur-flow', '1200ms'],
  ['--dur-attention', '4000ms'],
  ['--dur-failed', '320ms'],
  ['--dur-done', '240ms'],
  ['--dur-insert', '240ms'],
  ['--dur-collapse', '240ms'],
  ['--dur-expand', '0ms'],
  ['--dur-progress', '0ms'],
  ['--ease-breathe', 'cubic-bezier(.4,0,.6,1)'],
  ['--ease-flow', 'linear'],
  ['--ease-settle', 'cubic-bezier(.16,1,.3,1)'],
  ['--ease-step', 'steps(1,end)'],
  ['--ease-expand', 'linear']
]
assert.equal(typeof mod.MOTION_TOKENS, 'object', 'MOTION_TOKENS is exported (the registered motion vocabulary)')
assert.deepEqual(Object.entries(mod.MOTION_TOKENS), APPROVED,
  'MOTION_TOKENS is the DESIGN Round 10 table verbatim: 10 dur + 5 ease tokens, names, values and order exact')
assert.equal(APPROVED.length, 15, 'the approved vocabulary is fifteen tokens')

// =================================================================================
// 2. Golden-byte control — the emitted sheet equals the golden fixture byte-for-byte.
// =================================================================================
const goldenPath = join(here, 'ship20-style-identity.golden.css')
// RC-19: the golden is the emission's shadow, not a second source. A round that
// INTENDS a sheet change regenerates the fixture instead of hand-editing bytes:
//   UPDATE_GOLDEN=1 node tests/ship20-style-identity.mjs
if (process.env.UPDATE_GOLDEN) writeFileSync(goldenPath, mod.MOTION_CSS)
const golden = readFileSync(goldenPath, 'utf8')
assert.equal(typeof mod.MOTION_CSS, 'string', 'MOTION_CSS is exported (the ONE consolidated sheet)')
assert.equal(mod.MOTION_CSS, golden, 'the consolidated sheet matches the golden bytes: token block, then both keyframes inside the reduced-motion guard, nothing else')
const el = mod.PolishStyles()
assert.equal(el.type, 'style', 'PolishStyles renders a <style> element')
assert.equal(el.props.children, golden, 'PolishStyles emits the golden bytes as its children — the fixture pins the FULL emission the identity digests')

// The full sheet (not just the table) carries no 16th timing token: every
// --dur-*/--ease-* custom property in the emitted bytes is one of the 15.
const declared = [...golden.matchAll(/(--(?:dur|ease)-[a-z-]+)\s*:/g)].map(m => m[1])
assert.deepEqual([...new Set(declared)].sort(), APPROVED.map(([k]) => k).sort(),
  'no --dur-*/--ease-* custom property beyond the fifteen registered tokens appears anywhere in the emission')
assert.equal(declared.length, 15, 'each registered token is declared exactly once in the emission (dupes would double-version the vocabulary)')

// =================================================================================
// 3. Full-byte identity control — the href digests the WHOLE children string.
// =================================================================================
assert.equal(typeof mod.styleHrefFor, 'function', 'styleHrefFor is exported (content-addressed href)')
assert.equal(typeof mod.STYLE_HREF, 'string', 'STYLE_HREF is a plain string at module-eval — no fetch, no promise, no runtime shim')
assert.equal(mod.STYLE_HREF, mod.styleHrefFor(golden), 'STYLE_HREF is styleHrefFor over the golden bytes')
// RC11 parity lap: the digest rides data-href — a real href on a <style>
// makes it a LINKED sheet whose children Chromium never parses (the poisoned-
// sheet root cause); data-* keeps the byte-exact identity without the link.
assert.equal(el.props['data-href'], mod.STYLE_HREF, 'the mounted element carries the content digest — identity is the exact children the injector mounts')
assert.match(String(mod.STYLE_HREF), /^hermes-workflows\.\d+\.css$/,
  'href stays the numeric shape React 19 href-precedence dedupe expects (incumbent test_tab_polish_48 pin survives without a re-pin)')
assert.ok(!/@import/.test(golden) && !/url\(/.test(golden),
  'the sheet is self-contained — no @import, no url(): nothing to fetch at build time or runtime')
// Mutations at head, middle and tail ALL change the digest: the identity is
// the full emitted bytes, not a prefix, not a fragment, not the parsed rules.
for (const [label, mutant] of [
  ['head byte prepended', ' ' + golden],
  ['middle token value', golden.replace('2000ms', '2001ms')],
  ['a different middle token', golden.replace('steps(1,end)', 'steps(1, end)')],
  ['tail byte appended', golden + '\n'],
  ['trailing whitespace only', golden + ' '],
  ['tail byte removed', golden.slice(0, -1)]
]) {
  assert.notEqual(mod.styleHrefFor(mutant), mod.STYLE_HREF, `mutating the emission (${label}) re-versions the href — full bytes determine identity`)
}
assert.equal(mod.styleHrefFor(golden), mod.styleHrefFor(golden), 'styleHrefFor is pure and deterministic (stable across reloads, no clock, no random)')

// =================================================================================
// 4. Single sheet + duplicate registration control.
// =================================================================================
assert.equal((src.match(/jsx\(\s*'style'/g) || []).length, 1, "exactly ONE hoisted <style> call site in plugin.js — a second sheet would fork the vocabulary")
// RC11 re-roll (cause 14): the sheet mounts at EVERY plugin root — record page
// root, pane root, directive card — so loading/empty/in-chat surfaces paint;
// the mounts are call sites of the SAME injector and React's href-precedence
// dedupe collapses them to the one sheet (byte-identity pinned below).
assert.equal((src.match(/jsx\(PolishStyles\b/g) || []).length, 3, 'PolishStyles mounts at the page root, the pane root and the directive card (3 call sites of the ONE injector)')
const dup = mod.PolishStyles()
assert.deepEqual(dup, el, 'duplicate registration is idempotent: two mounts emit byte-identical elements, so React 19 href dedupe collapses them to the ONE sheet')
assert.equal(mod.STYLE_HREF, 'hermes-workflows.' + mod.styleHrefFor(mod.MOTION_CSS).slice('hermes-workflows.'.length), 'the exported href is recomputable from the exported sheet at any time')

// =================================================================================
// 5. Reduced-motion containment — keyframes live INSIDE the guard.
// =================================================================================
const mediaAt = golden.indexOf('@media (prefers-reduced-motion: no-preference) {')
// 2.1 (D10/D11, P18/N06/G8-075…077): the retired 1600ms gate-nag and the
// pending breathe are GONE from the sheet with their tone-table columns; the
// admitted keyframe set replaces them, every animation citing ONLY the
// registered --dur-*/--ease-* vocabulary.
for (const name of ['@keyframes wf-pulse', '@keyframes wf-attention', '@keyframes wf-route-in',
  '@keyframes wf-settle-failed', '@keyframes wf-settle-done']) {
  assert.ok(golden.indexOf(name) > mediaAt, `${name} is hoisted and sits INSIDE the no-preference media block`)
}
assert.ok(!/keyframes wf-gate-nag|wf-breathe/.test(golden),
  'the retired 1600ms whole-border nag and the breathing pending state are deleted, not shimmed (the luminance-floor TOKEN keeps its name by design)')
assert.ok(!/animation[^;]*\d+m?s/.test(golden.slice(mediaAt)),
  'no raw duration literal inside any animation — admitted effects ride registered tokens only')
assert.ok(golden.slice(0, mediaAt).trimEnd().endsWith('}'),
  'the token block closes before the media guard opens (the :root vocabulary is not motion-guarded, the animations are)')
// The :root block also carries the 2.1 state tokens (wave 1a) — non-timing,
// so the 15-token timing census above stays exact.
for (const t of ['--wf-fold-min-clean: 6', '--wf-touch: 44px', '--wf-held-glyph'])
  assert.ok(golden.includes(t), `${t} is registered in the ONE sheet`)

console.log('ALL PASS: emitted motion stylesheet identifies its full content (15 tokens + 2.1 state rows, golden bytes, full-byte identity, single sheet, admitted keyframes, no shim)')
