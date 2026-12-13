// est-iryzk / est-4nlxw (RC11 frame 16, demo-sparse12/merge, card:true): the
// graph-card gate receipt is the SAME receipt as the row and door tiers — a
// focus target the answer transition can reach, a readable recorded time, and
// a 44px answer row that never grows the 96px plate.
//
// The shipped card branch (8b9eafa1) built its own receipt div without the
// three props the tier contract requires: no `ref` (so the transition effect at
// GateActions had nothing to focus and head-16.json found activeElement BODY),
// no `tabIndex=-1` and no `data-gate-receipt` (so the receipt had no identity
// for the receipt suites). Its single nowrap+ellipsis span also put the option
// word ahead of the recorded time on ONE line, so at a 300px plate the time was
// the token the ellipsis ate: the answered card read "Answered Approve ·…".
//
// The law this file pins:
//   A  card:true cold mount of a settled gate: receipt root carries
//      data-gate-receipt + tabIndex -1, takes NO focus (no theft)
//   B  the receipt states the recorded time in humane form (no raw ISO)
//   C  answer submitted HERE moves focus to the card receipt exactly once and
//      survives the refetch
//   D  an `answered` record arriving by refetch into a held card takes no focus
//   E  the receipt stays ONE 44px row (no third line), the time living on its
//      own non-shrinking line inside that row, and the card plate keeps its
//      96px ceiling
// Unlike the neighbouring gate suites, this file drives the card tier itself
// (the existing focus suite's A/B cases exercise the default/door/row branches)
// and mounts per-mount, per-slot hook cells so cold-mount vs transition is
// observable rather than argued.
import assert from 'node:assert/strict'
import { readFileSync, writeFileSync, mkdtempSync, rmSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { pathToFileURL } from 'node:url'

const src = readFileSync(new URL('../desktop/plugin.js', import.meta.url), 'utf8')

const stubSdk = `
export const atom = v => { let x = v; return { get: () => x, set: n => { x = n } } }
export const Badge='Badge', cn=()=>'', Codicon='Codicon', COMPOSER_AREAS={}, EmptyState='EmptyState',
  PANES_AREA='panes', PanelListRow='PanelListRow', PanelPill='PanelPill', PanelSectionLabel='PanelSectionLabel',
  ROUTES_AREA='routes', ScrollArea='ScrollArea', StatusDot='StatusDot',
  TRANSCRIPT_DIRECTIVE_AREA='transcript.directives', Button='button'
export const useMutation = opts => { globalThis.__mut = opts
  return { isPending: !!globalThis.__pending, mutate: a => { globalThis.__mutated.push(a) } } }
export const useQueryClient = () => ({ invalidateQueries: () => { globalThis.__invalidated++ } })
export const useQuery = () => ({ data: null, error: null })
export const useValue = a => (a && typeof a.get === 'function' ? a.get() : null)
export const host = {
  state: { focusedSessionId: atom(''), focusedStoredSessionId: atom('') },
  navigate: p => { globalThis.__calls.push(['navigate', p]) },
  notify: n => { globalThis.__notifs.push(n) },
  composer: { submit: () => true, insertText: () => Promise.resolve(true) },
  openSession: async () => {}
}
`
// Fixture-grade React: hook cells keyed by (mount epoch, call index) so a cold
// mount is distinguishable from a transition, and effects run on mount and on
// dep change only — the exact semantics the focus claim rides.
const stubReact = `
const nextCell = make => {
  const S = globalThis.__m
  S.i += 1
  const k = S.gen + ':' + S.i
  if (!S.map.has(k)) S.map.set(k, make())
  return S.map.get(k)
}
export const useState = init => {
  const h = nextCell(() => ({ v: typeof init === 'function' ? init() : init }))
  return [h.v, next => { h.v = typeof next === 'function' ? next(h.v) : next }]
}
export const useRef = init => nextCell(() => ({ current: init === undefined ? null : init }))
export const useEffect = (fn, deps) => {
  const h = nextCell(() => ({ mounted: false }))
  if (!h.mounted || !deps || JSON.stringify(deps) !== JSON.stringify(h.deps)) {
    h.mounted = true; h.deps = deps
    globalThis.__effects.push(fn)
  }
}
export const useLayoutEffect = useEffect
export const useId = () => 't-0'
export const useMemo = f => f(), useCallback = f => f
export default { useEffect, useLayoutEffect, useId, useMemo, useCallback, useRef, useState }
`
const stubJsx = `
export const jsx = (type, props, key) => ({ type, props: props || {}, key })
export const jsxs = jsx
export const Fragment = 'Fragment'
`
const tmp = mkdtempSync(join(tmpdir(), 'wf-card-receipt-iryzk-'))
const sdkPath = join(tmp, 'sdk-stub.mjs')
const reactPath = join(tmp, 'react-stub.mjs')
const jsxPath = join(tmp, 'jsx-stub.mjs')
const modPath = join(tmp, 'plugin-under-test.mjs')

globalThis.__calls = []
globalThis.__notifs = []
globalThis.__invalidated = 0
globalThis.__mutated = []
globalThis.__pending = false
globalThis.__effects = []
globalThis.__m = { gen: 0, i: 0, map: new Map() }

try {
  writeFileSync(sdkPath, stubSdk)
  writeFileSync(reactPath, stubReact)
  writeFileSync(jsxPath, stubJsx)
  writeFileSync(modPath, src
    .replaceAll("'@hermes/plugin-sdk'", JSON.stringify(pathToFileURL(sdkPath).href))
    .replaceAll("'react'", JSON.stringify(pathToFileURL(reactPath).href))
    .replaceAll("'react/jsx-runtime'", JSON.stringify(pathToFileURL(jsxPath).href)))
  const mod = await import(pathToFileURL(modPath).href)
  mod.default.register({ rest: async () => ({ ok: true }), register: () => {} })
  const { GateActions } = mod

  const AT = '2026-11-26T00:00:00+00:00'
  const GATE = { id: 'merge', question: 'Merge the sweep after review?',
    options: ['approve', 'hold'], context: 'Sparse-tier remedy specimen.' }
  const OWNER = { session_id: 'owner-sess' }
  const ANSWERED = { answer: 'approve', at: AT }

  const render = props => {
    globalThis.__effects = []
    globalThis.__m.i = 0
    return GateActions(props)
  }
  const flush = () => { const q = globalThis.__effects; globalThis.__effects = []; q.forEach(f => f()) }
  const remount = () => { globalThis.__m.gen += 1; globalThis.__m.i = 0 }
  const textOf = node => {
    if (node == null || typeof node === 'boolean') return ''
    if (typeof node === 'string') return node
    if (Array.isArray(node)) return node.map(textOf).join(' ')
    if (node && typeof node.type === 'function') return textOf(node.type(node.props))
    return textOf(node.props && node.props.children)
  }
  // A focus/scroll spy standing in for the DOM node React would attach.
  const spy = () => {
    const el = { focusCount: 0, scrollCount: 0,
      focus () { this.focusCount += 1 },
      scrollIntoView () { this.scrollCount += 1 } }
    return el
  }
  const attach = node => {
    if (node == null || typeof node === 'boolean' || typeof node === 'string') return null
    if (Array.isArray(node)) { for (const c of node) { const hit = attach(c); if (hit) return hit } return null }
    if (node && typeof node.type === 'function') return attach(node.type(node.props))
    if (node && node.props && node.props.ref) return node.props.ref.current || (node.props.ref.current = spy())
    if (node && node.props) return attach(node.props.children)
    return null
  }
  const isReceipt = n => n && n.props && 'data-gate-receipt' in n.props
  const findNode = (node, pred) => {
    if (node == null || typeof node === 'boolean' || typeof node === 'string') return null
    if (Array.isArray(node)) { for (const c of node) { const hit = findNode(c, pred); if (hit) return hit } return null }
    if (node && typeof node.type === 'function') return findNode(node.type(node.props), pred)
    if (node && node.props) { if (pred(node)) return node; return findNode(node.props.children, pred) }
    return null
  }
  const cardProps = { card: true, runId: 'R1', gate: GATE, owner: OWNER, events: [] }

  // -- A/B. card:true cold mount of an ALREADY-SETTLED gate: the receipt is a
  //        real focus target, states the recorded time, and claims nothing.
  {
    remount()
    const tree = render({ ...cardProps, answered: ANSWERED })
    const root = findNode(tree, isReceipt)
    assert.ok(root, '(A) the card-tier receipt root carries data-gate-receipt')
    assert.equal(root.props['data-gate-receipt'], 'merge', '(A) the receipt names its gate')
    assert.equal(root.props.tabIndex, -1, '(A) the receipt is programmatically focusable')
    assert.ok(root.props.ref && 'current' in root.props.ref, '(A) the receipt root carries the focus ref')
    assert.equal(root.type, 'div', '(A) the card receipt is one row div, not a stack')
    const text = textOf(tree)
    assert.ok(text.includes('Answered Approve'), '(A) the receipt names the chosen option')
    const when = root.props.children[0].props.children[1]
    const whenText = textOf(when)
    assert.ok(/[0-9]/.test(whenText), '(B) the receipt states the recorded time')
    assert.ok(/AM|PM/i.test(whenText), '(B) the recorded time is humane (local clock), not a bare stamp')
    assert.ok(!/\d{4}-\d{2}-\d{2}T/.test(text), '(B) no raw ISO stamp in rendered text')
    assert.equal(when.props.title, AT, '(B) the ISO stamp rides title=, not the text node')
    const rec = attach(tree)
    assert.ok(rec, '(A) the receipt ref materialises')
    flush()
    assert.equal(rec.focusCount, 0, '(A) a cold-mounted settled card receipt takes NO focus (est-iryzk)')
  }

  // -- C. an answer written HERE at the card tier: focus lands on the receipt
  //        exactly once, and the refetch does not re-claim it.
  {
    remount()
    const t0 = render(cardProps)
    assert.equal(findNode(t0, isReceipt), null, '(C) mounted held: the answer row offers options, no receipt')
    assert.ok(findNode(t0, n => n.props && n.props['data-gate-opt'] === 'approve'), '(C) the declared option renders in the row')
    flush()
    globalThis.__mut.onSuccess({ ok: true, at: AT }, 'approve')
    assert.equal(globalThis.__invalidated, 1, '(C) the answer invalidated the census')
    const t1 = render(cardProps)
    const rec = attach(t1)
    assert.ok(rec, '(C) the answer rendered the card receipt in place')
    flush()
    assert.equal(rec.focusCount, 1, '(C) the answer TRANSITION moves focus to the card receipt')
    const t2 = render({ ...cardProps, answered: ANSWERED })
    attach(t2)
    flush()
    assert.equal(rec.focusCount, 1, '(C) the refetch landing on the same receipt does not re-claim focus')
  }

  // -- D. an `answered` record ARRIVING by refetch into a held card (answered
  //        elsewhere): options unmount, this surface never wrote — no claim.
  {
    remount()
    render(cardProps)
    flush()
    const t1 = render({ ...cardProps, answered: ANSWERED })
    const rec = attach(t1)
    assert.ok(rec, '(D) the refetch rendered the card receipt')
    flush()
    assert.equal(rec.focusCount, 0, '(D) refetch-arrival of a settled record takes NO focus')
  }

  // -- E. the plate contract: the receipt is ONE 44px row (the touch height
  //        sets the row, so the second text line costs no height), the time
  //        owns a non-shrinking line of its own, and the card keeps 96px.
  {
    remount()
    const tree = render({ ...cardProps, answered: ANSWERED })
    const root = findNode(tree, isReceipt)
    assert.equal(root.props.style.minHeight, 'var(--wf-touch)', '(E) the receipt row is the 44px touch row')
    assert.equal(root.props.style.height, undefined, '(E) the row has no fixed height of its own')
    assert.equal(root.props.style.maxHeight, undefined, '(E) the row does not clamp the plate')
    const kids = root.props.children
    assert.equal(kids.length, 2, '(E) the row holds exactly the receipt column and the jump control')
    const col = kids[0]
    assert.equal(col.props.style.display, 'flex', '(E) the receipt is a two-line column inside the row')
    assert.equal(col.props.style.flexDirection, 'column', '(E) the column stacks what/when')
    const [what, when] = col.props.children
    assert.ok(textOf(what).startsWith('Answered'), '(E) line 1 is the answered option')
    assert.equal(when.props.style.whiteSpace, 'nowrap', '(E) the time never wraps mid-stamp')
    assert.ok(/tabular-nums/.test(when.props.className || ''), '(E) the time is tabular')
    // The option line yields (ellipsis); the time line keeps its own box, so
    // the plate cannot eat the time the way the single-line receipt did.
    assert.equal(what.props.style.textOverflow, 'ellipsis', '(E) the option line yields first')
    assert.equal(kids[1].props.children, 'View exact gate', '(E) the exact-gate jump keeps its label')
    // The 96px enclosure this row rides inside is unchanged in the card.
    assert.match(src, /maxHeight: 96,/, '(E) the node card still bounds its plate at 96px')
  }

  console.log('ALL PASS card-receipt-focus — the card:true receipt is a focus target with a readable recorded time, claims focus only for an answer submitted here, and stays one 44px row inside the 96px plate')
} finally {
  rmSync(tmp, { recursive: true, force: true })
}
