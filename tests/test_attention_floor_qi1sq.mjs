#!/usr/bin/env node
/**
 * attention_floor_qi1sq — est-qi1sq [04]: the held door border's breathe trough
 * must remain LEGIBLE AMBER, not fade to a near-canvas wash, and reduced-motion
 * users must keep the static held border.
 *
 * The defect (review #51 / wide29 evidence, [04]): @keyframes wf-attention dipped
 * the 1px held border 30% toward --wf-canvas. Sampled OKLab L fell 0.824 -> 0.393
 * (dark) and the light context washed to ~1.6:1 — under the WCAG 1.4.11
 * non-text floor of 3:1 at the low phase twice per 4000ms cycle.
 *
 * Pinned here, from the REAL module (sibling test_r5_layout / test_ui2_motion
 * stub-SDK harness: plain node, no DOM, no timers):
 *   1. FLOOR: the trough weight is the plugin's own --wf-gate-nag-luminance and
 *      its value keeps contrast >= 3:1 against BOTH adjacent grounds (the canvas
 *      behind the veil and the recessed door fill) in BOTH registered contexts.
 *   2. AMBER: the trough stays in the held hue family (OKLCH hue within 12 deg,
 *      chroma still coloured) — a legible amber, never a neutral.
 *   3. ONE CONTROL: the keyframe reads the token; nothing else registers a second
 *      nag/dip variable, and the trough never mixes toward transparent.
 *   4. REDUCED MOTION: every wf-attention keyframe + class rule sits INSIDE the
 *      `prefers-reduced-motion: no-preference` guard, and the static door border
 *      (outside the guard) is the held token at the same floor weight — a
 *      reduced-motion render keeps the amber border, motion simply never starts.
 *   5. REGRESSION: the historical 30% dip still measures under 3:1 in both
 *      contexts — this test fails if anyone restores it.
 *
 * Exit 0 = every control matched. PASS lines carry the measured numbers.
 */
import assert from 'node:assert/strict'
import { readFileSync, writeFileSync, mkdtempSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join, dirname } from 'node:path'
import { pathToFileURL } from 'node:url'

const here = dirname(new URL(import.meta.url).pathname)
const src = readFileSync(join(here, '..', 'desktop', 'plugin.js'), 'utf8')

// -- load the real module against a stub SDK (no Desktop mount) -----------------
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
const tmp = mkdtempSync(join(tmpdir(), 'wf-qi1sq-attn-'))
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

// -- colour math (sRGB -> WCAG relative luminance, sRGB -> OKLab) ----------------
const hex2rgb = h => {
  const s = h.replace('#', '')
  return [0, 2, 4].map(i => parseInt(s.slice(i, i + 2), 16) / 255)
}
const lin = c => (c <= 0.04045 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4)
const relL = rgb => 0.2126 * lin(rgb[0]) + 0.7152 * lin(rgb[1]) + 0.0722 * lin(rgb[2])
const contrast = (a, b) => {
  const la = relL(a), lb = relL(b), hi = Math.max(la, lb), lo = Math.min(la, lb)
  return (hi + 0.05) / (lo + 0.05)
}
const mix = (fg, bg, pct) => { const w = pct / 100; return fg.map((f, i) => w * f + (1 - w) * bg[i]) }
const oklab = rgb => {
  const [r, g, b] = rgb.map(lin)
  const l = 0.4122214708 * r + 0.5363325363 * g + 0.0514459929 * b
  const m = 0.2119034982 * r + 0.6806995451 * g + 0.1073969566 * b
  const s = 0.0883024619 * r + 0.2817188376 * g + 0.6299787005 * b
  const [l_, m_, s_] = [l, m, s].map(x => Math.cbrt(x))
  return {
    L: 0.2104542553 * l_ + 0.7936177850 * m_ - 0.0040720468 * s_,
    A: 1.9779984951 * l_ - 2.4285922050 * m_ + 0.4505937099 * s_,
    B: 0.0259040371 * l_ + 0.7827717662 * m_ - 0.8086757660 * s_
  }
}
const oklch = rgb => {
  const { L, A, B } = oklab(rgb)
  return { L, C: Math.hypot(A, B), h: ((Math.atan2(B, A) * 180) / Math.PI + 360) % 360 }
}
const hueGap = (a, b) => { const d = Math.abs(a - b) % 360; return d > 180 ? 360 - d : d }

// -- the two registered contexts read from the module, not retyped -----------------
const TOKENS = mod.WF_STATE_TOKENS
const LIGHT = mod.WF_STATE_TOKENS_LIGHT
assert.equal(typeof TOKENS, 'object', 'WF_STATE_TOKENS is exported')
assert.equal(typeof LIGHT, 'object', 'WF_STATE_TOKENS_LIGHT is exported')
const WEIGHT = Number(String(TOKENS['--wf-gate-nag-luminance']).replace('%', ''))
const CONTEXTS = [
  { name: 'dark', held: TOKENS['--wf-status-held'], canvas: TOKENS['--wf-canvas'], recessed: TOKENS['--wf-recessed'] },
  { name: 'light', held: LIGHT['--wf-status-held'], canvas: LIGHT['--wf-canvas'], recessed: LIGHT['--wf-recessed'] }
]

let failures = 0
const check = (name, fn) => {
  try { fn(); console.log(`PASS ${name}`) } catch (e) { failures++; console.log(`FAIL ${name}: ${e.message}`) }
}

// -- 1 + 2: the floor holds, and it stays amber ----------------------------------
check('trough floor >= 3:1 on canvas and recessed, both contexts (measured)', () => {
  assert.ok(Number.isFinite(WEIGHT) && WEIGHT > 0 && WEIGHT <= 100,
    `--wf-gate-nag-luminance parses as a percentage (got ${JSON.stringify(TOKENS['--wf-gate-nag-luminance'])})`)
  for (const c of CONTEXTS) {
    const held = hex2rgb(c.held)
    const trough = mix(held, hex2rgb(c.canvas), WEIGHT)
    for (const [groundName, ground] of [['canvas', c.canvas], ['recessed', c.recessed]]) {
      const ratio = contrast(trough, hex2rgb(ground))
      console.log(`  ${c.name}/${groundName}: trough ${c.held} @ ${WEIGHT}% -> `
        + `rgb(${trough.map(v => Math.round(v * 255)).join(',')}) `
        + `contrast ${ratio.toFixed(2)}:1  OKLab L ${oklch(trough).L.toFixed(3)}`)
      assert.ok(ratio >= 3.0, `${c.name} trough on ${groundName} is ${ratio.toFixed(2)}:1, under the 1.4.11 3:1 floor`)
    }
  }
})

check('trough stays in the held amber hue family (never a neutral wash)', () => {
  for (const c of CONTEXTS) {
    const held = oklch(hex2rgb(c.held))
    const trough = oklch(mix(hex2rgb(c.held), hex2rgb(c.canvas), WEIGHT))
    console.log(`  ${c.name}: hue ${held.h.toFixed(1)} -> ${trough.h.toFixed(1)} deg, chroma ${held.C.toFixed(3)} -> ${trough.C.toFixed(3)}`)
    assert.ok(hueGap(held.h, trough.h) <= 12, `${c.name} trough hue drifted ${hueGap(held.h, trough.h).toFixed(1)} deg off held`)
    assert.ok(trough.C >= 0.03, `${c.name} trough chroma ${trough.C.toFixed(3)} reads as neutral, not amber`)
  }
})

// -- 3: one control, no second variable, no fade to transparent -------------------
check('keyframe reads the floor token; no twin nag variable; never transparent', () => {
  const block = src.match(/@keyframes wf-attention \{[\s\S]*?\n\}/)
  assert.ok(block, '@keyframes wf-attention is present in the source')
  const body = block[0]
  assert.match(body, /0%,\s*100%\s*\{\s*border-color:\s*var\(--wf-status-held\);\s*\}/,
    'the cycle opens and closes at the static held border')
  assert.match(body, /50%\s*\{\s*border-color:\s*color-mix\(in srgb,\s*var\(--wf-status-held\)\s+var\(--wf-gate-nag-luminance\),\s*var\(--wf-canvas\)\);\s*\}/,
    'the trough is the single registered floor token over the canvas token')
  assert.ok(!/transparent|opacity/.test(body), 'the trough never fades through transparent/opacity')
  const uses = src.split('\n').filter(l => l.includes('--wf-gate-nag-luminance') && !l.trim().startsWith('//'))
  assert.equal(uses.length, 2, `the token is registered once and consumed once (got ${uses.length} live lines)`)
})

// -- 4: reduced motion preserved ---------------------------------------------------
check('keyframes and the attention class sit inside the no-preference guard', () => {
  const css = mod.MOTION_CSS
  const guard = '@media (prefers-reduced-motion: no-preference)'
  const at = css.indexOf(guard)
  assert.ok(at >= 0, 'the sheet carries the reduced-motion guard')
  const before = css.slice(0, at)
  assert.ok(!/wf-attention/.test(before), 'no wf-attention bytes escape the guard')
  assert.ok(css.indexOf('@keyframes wf-attention') > at, 'the attention keyframes are inside the guard')
  assert.ok(css.indexOf('.wf-attention {') > at, 'the admitted class is inside the guard')
  assert.ok((css.match(/@media \(prefers-reduced-motion/g) || []).length === 1,
    'exactly one reduced-motion query — no reduce override re-enabling motion')
  assert.match(css, /\.wf-attention \{ animation: wf-attention var\(--dur-attention\) var\(--ease-breathe\) infinite; \}/,
    'the admitted animation still names the registered duration/easing tokens')
})

check('static door border is the same held token at the same floor (reduced-motion render)', () => {
  const door = src.match(/\.wf-gate-door \{[^`]*/)
  assert.ok(door, 'the static .wf-gate-door rule is present')
  assert.match(door[0], /border: 1px solid color-mix\(in srgb, var\(--ui-warning, var\(--wf-status-held\)\) 75%, var\(--wf-recessed\)\)/,
    'the motionless door border is the held token at 75% — the floor weight the breathe now shares')
  assert.equal(WEIGHT, 75, 'the registered floor weight matches the static border weight')
})

// -- 5: the historical dip still fails, so this test can never be green by accident --
check('regression: the 30% dip measures under 3:1 in both contexts', () => {
  for (const c of CONTEXTS) {
    const old = contrast(mix(hex2rgb(c.held), hex2rgb(c.canvas), 30), hex2rgb(c.canvas))
    console.log(`  30% dip ${c.name}/canvas: ${old.toFixed(2)}:1`)
    assert.ok(old < 3.0, `${c.name} 30% dip now clears 3:1 (${old.toFixed(2)}) — measurement drifted; re-derive the floor`)
  }
})

if (failures) { console.log(`\n${failures} FAILED`); process.exit(1) }
console.log('\nPASS attention floor qi1sq: trough floored at legible amber, amber hue held, reduced motion intact')
