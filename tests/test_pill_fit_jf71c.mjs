// Pill-name whole-word fit (est-jf71c, REVISIONS item 14 pill-name law):
// the 28-char clamp is a cap; at 13px a name can still overrun the pill's
// min(360px,100%) cap and the browser's CSS ellipsis then cuts INSIDE a word
// (measured at e3f260c8: 'Isolated review workflow…' overran its 182px slot by
// 15px and painted 'Isolated review workflo…'). pillFitLabel steps the label
// back to the longest WHOLE-WORD prefix that fits the measured slot; the
// Pill effect applies it only when the rendered label is actually clipped.
// Pure + JSX-tree asserts only (no DOM under node --experimental-strip-types).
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
export const useEffect = () => {}, useId = () => 't-0', useRef = () => ({ current: null }), useState = i => [typeof i === 'function' ? i() : i, () => {}]
export default { useEffect, useId, useRef, useState }
`
const stubJsx = `
export const jsx = (type, props, key) => ({ type, props: props || {}, key })
export const jsxs = jsx
export const Fragment = 'Fragment'
`
const tmp = mkdtempSync(join(tmpdir(), 'wf-pillfit-'))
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
rmSync(tmp, { recursive: true, force: true })

const { pillFitLabel, pillFitName, Pill } = mod
assert.equal(typeof pillFitLabel, 'function', 'pillFitLabel is an exported pure fit decision')
assert.equal(typeof pillFitName, 'function', 'pillFitName is exported')

// A deterministic stand-in for the canvas measurement: 8px per character.
const em8 = s => s.length * 8

// -- 1. the measured defect: 25-char label in a 182px slot ----------------------
{
  const fitted = pillFitLabel('Isolated review workflow…', 182, em8)
  assert.equal(fitted, 'Isolated review…', 'clipped label steps back to the previous WHOLE word')
  assert.ok(!fitted.includes('workflo'), 'never a mid-word fragment')
  assert.equal(em8(fitted), 128, 'fitted label is measurably inside the slot')
}

// -- 2. a label that already fits is returned whole (no needless shrink) --------
{
  assert.equal(pillFitLabel('Isolated review workflow…', 300, em8), 'Isolated review workflow…',
    'longest whole-word candidate wins when it fits')
}

// -- 3. the dash that introduced a dropped clause never rides the ellipsis ------
{
  const fitted = pillFitLabel('ship — hold the line…', 60, em8)
  assert.ok(fitted && !/—…$/.test(fitted) && !/—\s*…$/.test(fitted), 'no dangling dash before the ellipsis')
  assert.equal(fitted, 'ship…', 'a dash word is stripped, not carried')
  assert.equal(pillFitLabel('ship — hold the line…', 120, em8), 'ship — hold…',
    'a dash INSIDE the visible label is honest copy, not a dangling separator')
}

// -- 4. honest degradation: no measurable host / no slot => leave the label -----
{
  assert.equal(pillFitLabel('Isolated review workflow…', 182, () => null), null, 'unmeasurable host keeps the clamped label')
  assert.equal(pillFitLabel('Isolated review workflow…', 0, em8), null, 'no slot width -> no fit claim')
  assert.equal(pillFitLabel('Supercalifragilistic…', 40, em8), null, 'a single word wider than the slot cannot be word-cut')
  assert.equal(pillFitName(null, 'x'), null, 'no element -> null')
  assert.equal(pillFitName({ clientWidth: 0, scrollWidth: 0 }, 'x'), null, 'unlaid-out element -> null')
  assert.equal(pillFitName({ clientWidth: 300, scrollWidth: 200 }, 'x'), null, 'unclipped element -> null')
  assert.equal(pillFitName({ clientWidth: 100, scrollWidth: 200 }, 'x'), null, 'clipped but no text node -> null (no guessed width)')
}

// -- 5. measurement rides the element's OWN rendered text (no canvas host) ------
// The SDK-only law forbids constructing a measuring host, so the width comes
// from the pill's own text node read through a Range: 8px per laid-out char
// here. Building an element is a law break, never a fallback.
const laidOut = (text, clientWidth) => {
  const node = { nodeType: 3, nodeValue: text }
  const span = { start: 0, end: 0 }
  return {
    firstChild: node,
    clientWidth,
    get scrollWidth() { return node.nodeValue.length * 8 },
    ownerDocument: {
      createRange: () => ({
        setStart: (_n, i) => { span.start = i },
        setEnd: (_n, i) => { span.end = i },
        getBoundingClientRect: () => ({ width: (span.end - span.start) * 8 })
      }),
      createElement: () => { throw new Error('SDK-only law: pill measurement must not build a host') }
    }
  }
}
{
  const label = 'Isolated review workflow…'
  const el = laidOut(label, 182)
  assert.equal(pillFitName(el, label), 'Isolated review…', 'a clipped pill fits through its own text node')
  assert.equal(el.firstChild.nodeValue, label, 'the live text node is restored: measuring leaves the render untouched')
  // A short label whose CSS ellipsis lands mid-word: the CANDIDATE carries the
  // ellipsis (the DOM string does not), and it fits the same way.
  const short = 'Fix the sign-off gate'
  const el2 = laidOut(short, 90)
  assert.equal(pillFitName(el2, short), 'Fix the…', 'a short clipped label also steps back to a whole word')
  assert.equal(el2.firstChild.nodeValue, short, 'restored after the short-label fit')
  // A slot that already holds the clamped label claims no fit (no needless shrink).
  assert.equal(pillFitName(laidOut(label, 400), label), null, 'unclipped: no fit claim')
  // A host that reports zero laid-out width (jsdom, detached) is unmeasurable,
  // never "everything fits".
  const flat = laidOut(label, 100)
  flat.ownerDocument.createRange = () => ({ setStart() {}, setEnd() {}, getBoundingClientRect: () => ({ width: 0 }) })
  assert.equal(pillFitName(flat, label), null, 'zero-width layout -> null (no guessed fit)')
}

// -- 6. the rendered pill still clamps at 28 chars on a whole word --------------
{
  const run = { id: 'r1', name: 'Isolated review workflow — held at the sign-off gate', status: 'running' }
  const tree = Pill({ run, sid: 'S1', open: false, onToggle: () => {} })
  const nameOf = n => {
    if (n == null || typeof n === 'boolean') return null
    if (Array.isArray(n)) { for (const k of n) { const v = nameOf(k); if (v != null) return v } return null }
    if (typeof n.type === 'function') return nameOf(n.type(n.props))
    if (n.props?.className === 'wf-pill-name') return n.props.children
    return nameOf(n.props?.children)
  }
  assert.equal(nameOf(tree), 'Isolated review workflow…',
    'initial label is the 28-char word-boundary clamp (the measured fit refines it in a browser)')
}

console.log('ALL PASS test_pill_fit_jf71c (whole-word fit decision, dash law, honest degradation, 28-char clamp)')
