// H3 (frame 19, 19-lifecycle-gallery) — the settled status word must clear the
// sheet's ~7:1 status target ON THE PLATE IT ACTUALLY SITS ON.
//
// The verdict (VERDICT.md, H3): on intake the brightest core of `finished` is
// #709b88 and the modal background of the word crop is #181b25 (the lifted
// --wf-verdict-lift plate), i.e. 5.51:1 — under the sheet's ≈7:1 status
// target. The same word measured 6.15:1 on #0e0f12 in h49. The lift is wanted;
// the contrast loss that came with it is not.
//
// This file computes the contrast — it does not read a comment claiming one.
// It resolves the tone table's `wordLifted` derivation against the REAL token
// maps (WF_STATE_TOKENS / WF_STATE_TOKENS_LIGHT), mixes in sRGB exactly as
// color-mix(in srgb, …) does, and applies the WCAG 2.x relative-luminance
// ratio. Controls:
//   1. baseline reproduces the verdict's failing reading (5.51:1) — the claim
//      being fixed is pinned, so the fix cannot pass by measuring something else
//   2. dark lifted plate ≥ 7:1; the selected plate too (selection outranks lift)
//   3. light mode: the registered light ink is untouched and its lifted plate
//      clears the same target — one derivation, two contexts
//   4. tone held: same hue family, not a new colour (the sage stays sage)
//   5. scope: only the done word on the lift takes it; every flat-tier word and
//      every other verdict word reads its `color` column byte for byte
//   6. no palette rewrite: no token VALUE moved, no new token, the emitted
//      sheet (MOTION_CSS) still carries #709b88 / #276c50 and #181b25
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
const tmp = mkdtempSync(join(tmpdir(), 'wf-h3-word-'))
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

// -- colour maths: WCAG 2.x relative luminance, sRGB color-mix ----------------
const lin = c => { const s = c / 255; return s <= 0.04045 ? s / 12.92 : ((s + 0.055) / 1.055) ** 2.4 }
const rgbOf = hex => {
  const h = String(hex).replace('#', '')
  assert.equal(h.length, 6, `token is a 6-digit hex, got ${hex}`)
  return [0, 2, 4].map(i => parseInt(h.slice(i, i + 2), 16))
}
const lum = hex => { const [r, g, b] = rgbOf(hex); return 0.2126 * lin(r) + 0.7152 * lin(g) + 0.0722 * lin(b) }
const ratio = (a, b) => { const la = lum(a), lb = lum(b); return (Math.max(la, lb) + 0.05) / (Math.min(la, lb) + 0.05) }
// color-mix(in srgb, A p%, B) — gamma-encoded sRGB interpolation, kept as floats
// (the browser composites the float value; the hex below is for the log only).
const mixSrgb = (a, b, p) => {
  const A = rgbOf(a), B = rgbOf(b)
  return A.map((v, i) => v * (1 - p) + B[i] * p)
}
const mixHex = (a, b, p) => '#' + mixSrgb(a, b, p).map(v => Math.round(v).toString(16).padStart(2, '0')).join('')
const mixRatio = (a, b, p, ground) => {
  const L = mixSrgb(a, b, p).map(v => lin(Math.max(0, Math.min(255, v))))
    .reduce((acc, v, i) => acc + [0.2126, 0.7152, 0.0722][i] * v, 0)
  const lg = lum(ground)
  return (Math.max(L, lg) + 0.05) / (Math.min(L, lg) + 0.05)
}
// HSL is lightness-biased (a darker mix reads "less saturated" by construction),
// so tone is judged where hue and chroma are separable: OKLCh.
const oklchOf = hex => {
  const [r, g, b] = rgbOf(hex).map(lin)
  const l = Math.cbrt(0.4122214708 * r + 0.5363325363 * g + 0.0514459929 * b)
  const m = Math.cbrt(0.2119034982 * r + 0.6806995451 * g + 0.1073969566 * b)
  const s = Math.cbrt(0.0883024619 * r + 0.2817188376 * g + 0.6299787005 * b)
  const A = 1.9779984951 * l - 2.4285922050 * m + 0.4505937099 * s
  const B = 0.0259040371 * l + 0.7827717662 * m - 0.8086757660 * s
  return { c: Math.hypot(A, B), h: (Math.atan2(B, A) * 180 / Math.PI + 360) % 360 }
}
const hueDelta = (a, b) => { const d = Math.abs(a - b) % 360; return d > 180 ? 360 - d : d }

// Resolve the tone table's derivation against a token map: the ONLY colour
// function form the word column is allowed to carry here. `p` is the PARTNER
// token's share (mixSrgb(A, B, p) == A*(1-p) + B*p), so a 70/30 row resolves
// to p = 0.30 — the sage carries the colour, the ink carries only the lift.
const resolveMix = (expr, tokens) => {
  const m = /^color-mix\(in srgb, var\((--[\w-]+)\) (\d+)%, var\((--[\w-]+)\)\)$/.exec(String(expr))
  assert.ok(m, `word ink is a sRGB color-mix of two registered tokens, got: ${expr}`)
  const [, a, pct, b] = m
  for (const k of [a, b]) assert.ok(k in tokens, `${k} is a registered token (${k in tokens})`)
  return { a: tokens[a], b: tokens[b], p: 1 - Number(pct) / 100, expr, lead: Number(pct) / 100 }
}

const DARK = mod.WF_STATE_TOKENS
const LIGHT = mod.WF_STATE_TOKENS_LIGHT

let failures = 0
const check = (name, fn) => {
  try { fn(); console.log(`PASS ${name}`) } catch (e) { failures++; console.log(`FAIL ${name}: ${e.message}`) }
}
const log = (label, r) => console.log(`  ${label} ${r.toFixed(2)}:1`)

// =================================================================================
// 1. The failing baseline the verdict measured — pinned, not assumed.
// =================================================================================
check('baseline reproduces H3: the registered sage on the lifted dark plate is 5.51:1 (<7)', () => {
  assert.equal(DARK['--wf-status-finished'], '#709b88', 'the dark finished ink is the frame-measured sage')
  assert.equal(DARK['--wf-verdict-lift'], '#181b25', 'the lifted plate is the frame-measured #181b25')
  const r = ratio(DARK['--wf-status-finished'], DARK['--wf-verdict-lift'])
  assert.ok(Math.abs(r - 5.51) < 0.02, `reproduces the verdict's 5.51:1 (measured ${r.toFixed(3)})`)
  assert.ok(r < 7, 'and it is under the sheet status target — the defect is real on these bytes')
})

// =================================================================================
// 2. The fix: the done word on the LIFTED plate clears 7:1, dark and selected.
// =================================================================================
const word = resolveMix(mod.NODE_TONE.done.wordLifted, DARK)
const WORD_EXPR = mod.NODE_TONE.done.wordLifted

check('dark lifted plate: the settled word reaches >=7:1', () => {
  const r = mixRatio(word.a, word.b, word.p, DARK['--wf-verdict-lift'])
  log('dark #181b25', r)
  assert.ok(r >= 7, `>=7:1 on the actual lifted plate (measured ${r.toFixed(3)})`)
  assert.ok(r >= ratio(DARK['--wf-status-finished'], DARK['--wf-verdict-lift']) + 1,
    'a real lift, not a rounding ack of the failing 5.51 reading')
})

check('dark selected plate: selection outranks the lift, so the same word clears 7:1 there', () => {
  const r = mixRatio(word.a, word.b, word.p, DARK['--wf-selected'])
  log('dark #1a2031 selected', r)
  assert.ok(r >= 7, `>=7:1 on the selected plate (measured ${r.toFixed(3)})`)
})

// =================================================================================
// 3. Light mode: the registered light ink is untouched, and its own lifted plate
//    now clears the same target through the SAME derivation (--wf-ink flips).
// =================================================================================
check('light mode is preserved: registered ink unmoved, same derivation clears 7:1', () => {
  assert.equal(LIGHT['--wf-status-finished'], '#276c50', 'the light finished ink is not rewritten')
  assert.equal(LIGHT['--wf-ink'], '#1f2328', 'the light primary ink is not rewritten')
  const lw = resolveMix(WORD_EXPR, LIGHT)
  const base = ratio(LIGHT['--wf-status-finished'], LIGHT['--wf-verdict-lift'])
  const after = mixRatio(lw.a, lw.b, lw.p, LIGHT['--wf-verdict-lift'])
  log('light #f0f2f8 before', base); log('light #f0f2f8 after', after)
  assert.ok(after >= 7, `>=7:1 on the light lifted plate (measured ${after.toFixed(3)})`)
  assert.ok(after > base, 'light reads better after, never worse (the regression direction is closed)')
  const onCanvas = mixRatio(lw.a, lw.b, lw.p, LIGHT['--wf-canvas'])
  assert.ok(onCanvas >= 7, `light canvas stays >=7:1 too (measured ${onCanvas.toFixed(3)})`)
})

// =================================================================================
// 4. Tone held: the sage stays the sage. Hue within a few degrees, chroma kept,
//    and the saturation the registered token carries is not thrown away.
// =================================================================================
check('tone is preserved: same hue family in both contexts, most of the chroma kept', () => {
  for (const [label, tokens] of [['dark', DARK], ['light', LIGHT]]) {
    const w = resolveMix(WORD_EXPR, tokens)
    const from = oklchOf(w.a), to = oklchOf(mixHex(w.a, w.b, w.p))
    const dh = hueDelta(from.h, to.h), kept = to.c / from.c
    console.log(`  ${label} oklch hue ${from.h.toFixed(1)} -> ${to.h.toFixed(1)} (delta ${dh.toFixed(1)}), chroma kept ${(kept * 100).toFixed(0)}%`)
    assert.ok(to.h >= 150 && to.h <= 185, `${label}: the word is still in the green family (oklch hue ${to.h.toFixed(1)})`)
    // The pull is bounded BY CONSTRUCTION: both endpoints are registered tokens
    // (sage, and the context's primary ink whose own cast carries the mix a few
    // degrees toward teal), and a 30% partner share can only move the hue that
    // far. Pinned so a future row that swaps in a different partner (a rose, a
    // blue) cannot pass as a "tone-preserving nudge".
    assert.ok(dh <= 10, `${label}: hue drift ${dh.toFixed(2)} deg stays a nudge, not a new colour`)
    // A near-neutral partner necessarily spends some chroma; the trade is
    // bounded: >=65% of the registered token's chroma survives (measured 71/74).
    assert.ok(kept >= 0.65, `${label}: chroma kept ${(kept * 100).toFixed(0)}% — the sage does not grey out`)
    // Status words stay distinguishable: the settled green must not drift into
    // the running blue, the held amber or the failed rose.
    for (const name of ['--wf-status-running', '--wf-status-held', '--wf-status-failed']) {
      const d = hueDelta(to.h, oklchOf(tokens[name]).h)
      assert.ok(d >= 45, `${label}: ${to.h.toFixed(1)} deg stays ${d.toFixed(1)} deg from ${name}`)
    }
  }
})

// =================================================================================
// 5. Scope: ONLY the done word on the lift takes the derivation. The registered
//    color column is unchanged for every state, so timeline/edge/table readers
//    (timelineTone, edgeTone, pillModel) see the same bytes as before.
// =================================================================================
check('scope: wordLifted exists on the done row only, and the color column is untouched', () => {
  const carriers = Object.entries(mod.NODE_TONE).filter(([, v]) => v && 'wordLifted' in v).map(([k]) => k)
  assert.deepEqual(carriers, ['done'], 'exactly one row carries the lifted word column')
  assert.equal((src.match(/wordLifted:/g) || []).length, 1, 'the derivation is defined once (one source, no parallel palette)')
  assert.equal(mod.NODE_TONE.done.color, 'var(--wf-status-finished)',
    'the color column still reads the registered token (timelineTone/edgeTone consumers unchanged)')
  const flat = { pending: '--wf-status-neutral', running: '--wf-status-running', held: '--wf-status-held',
    failed: '--wf-status-failed' }
  for (const [st, tok] of Object.entries(flat)) {
    assert.equal(mod.NODE_TONE[st].color, `var(${tok})`, `${st} word keeps its registered token`)
    assert.ok(!('wordLifted' in mod.NODE_TONE[st]), `${st} does not take the lift ink`)
  }
})

check('scope: the card paints wordLifted for done and the color column for every other state', () => {
  const inks = status => {
    const card = mod.NodeCard({ runId: 'r', def: { id: 'n' }, gate: null, events: [], st: { status } })
    const out = []
    const walk = n => {
      if (n == null || typeof n !== 'object') return
      if (Array.isArray(n)) return n.forEach(walk)
      const c = n.props?.style?.color
      if (typeof c === 'string' && typeof n.props?.children === 'string') out.push(c)
      for (const v of Object.values(n.props || {})) if (v && typeof v === 'object') walk(v)
    }
    walk(card)
    return out
  }
  const done = inks('done')
  assert.ok(done.includes(WORD_EXPR), 'the done card paints the lifted ink on its word/glyph')
  assert.ok(!done.includes('var(--wf-status-finished)'),
    'the failing flat reading is gone from the lifted plate (no 5.51:1 word left behind)')
  for (const [status, token] of [['failed', 'var(--wf-status-failed)'], ['running', 'var(--wf-status-running)'],
    ['held', 'var(--wf-status-held)'], ['pending', 'var(--wf-status-neutral)'],
    ['partial', 'var(--wf-status-neutral)']]) {
    const got = inks(status)
    assert.ok(!got.includes(WORD_EXPR), `${status}: the lifted ink is done-only`)
    assert.ok(got.includes(token), `${status}: word still reads ${token}`)
  }
})

// =================================================================================
// 6. No palette rewrite, no sheet drift: no token VALUE moved, no token minted,
//    and the emitted sheet still carries the registered numbers (its byte-golden
//    is pinned by ship20-style-identity.mjs and is not regenerated here).
// =================================================================================
check('no global palette rewrite: token values and the emitted sheet are unchanged', () => {
  assert.ok(mod.MOTION_CSS.includes('--wf-status-finished: #709b88'), 'dark finished token still ships as #709b88')
  assert.ok(mod.MOTION_CSS.includes('--wf-status-finished: #276c50'), 'light finished token still ships as #276c50')
  assert.ok(mod.MOTION_CSS.includes('--wf-verdict-lift: #181b25'), 'the lifted plate itself is NOT darkened to buy contrast')
  assert.ok(!/--wf-status-finished-(lift|lifted|word)/.test(mod.MOTION_CSS), 'no second finished token was minted')
  assert.ok(!/wordLifted/.test(mod.MOTION_CSS), 'the derivation is inline style, not a sheet rule — the golden bytes stand')
})

// =================================================================================
// Residuals, measured and left alone (out of the H3 named word; a tone decision,
// not a lift): the other words that sit on the lifted plate.
// =================================================================================
{
  const plate = DARK['--wf-verdict-lift']
  console.log('residual (unchanged, not claimed as passing):')
  log('  failed #d7677a on #181b25', ratio(DARK['--wf-status-failed'], plate))
  log('  neutral (partial/stopped) #83878b on #181b25', ratio(DARK['--wf-status-neutral'], plate))
}

if (failures) { console.log(`h3 settled word ALL FAIL (${failures})`); process.exit(1) }
console.log('h3 settled word ALL PASS')
