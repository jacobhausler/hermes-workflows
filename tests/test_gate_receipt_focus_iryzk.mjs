// est-iryzk (RC11 r5:gate-focus): the gate receipt's focus CLAIM is owned by
// the answer transition, not by the receipt's existence. The shipped effect
// focused the receipt whenever `saved !== undefined` ran — which includes a
// COLD MOUNT of an already-answered gate and any refetch that re-mounts it.
// focus() implicitly scrolls every scrollable ancestor, so a settled receipt
// inside a graph card yanked the record page and the graph viewport on open
// (measured at 6c5cc55b, 1440x1000 state=panel&run=demo-hold&node=lanes:
// outer 70 / graph 156 at open; 1024: page 120 / graph 156). The law this
// file pins:
//   A/B  a cold-mounted settled receipt does NOT claim focus (card tier)
//   C/D  same at the row and door (modal) tiers
//   G    an `answered` record ARRIVING by refetch into a held mount does NOT
//        claim focus — the receipt replaced options this surface never answered
//   H    a deliberate navigate-to-gate handoff still focuses the QUESTION
//        (markNavFocus/consumeNavFocus path) while the receipt stays silent
//   E/F  an answer submitted HERE (onSuccess -> recorded) still moves focus to
//        the newly rendered receipt, exactly once, and survives the refetch
//   I    the row tier follows the same transition law
// Unlike the older gate suites' shared-ref stub, this file mounts the module
// against per-mount, per-slot hook cells and dependency-aware effects, so
// mount-vs-transition is observable rather than argued.
import assert from 'node:assert/strict'
import { readFileSync, writeFileSync, mkdtempSync } from 'node:fs'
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
// Fixture-grade React, closer than the older gate suites' shared-ref stub:
// hook cells are keyed by (mount epoch, call index); useRef honours its init
// on the mount that creates the slot and persists across re-renders; effects
// run on mount and on dep change only — the exact semantics that make a cold
// mount distinguishable from a transition.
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
const tmp = mkdtempSync(join(tmpdir(), 'wf-iryzk-focus-'))
const sdkPath = join(tmp, 'sdk-stub.mjs')
const reactPath = join(tmp, 'react-stub.mjs')
const jsxPath = join(tmp, 'jsx-stub.mjs')
const modPath = join(tmp, 'plugin-under-test.mjs')
writeFileSync(sdkPath, stubSdk)
writeFileSync(reactPath, stubReact)
writeFileSync(jsxPath, stubJsx)
writeFileSync(modPath, src
  .replaceAll("'@hermes/plugin-sdk'", JSON.stringify(pathToFileURL(sdkPath).href))
  .replaceAll("'react'", JSON.stringify(pathToFileURL(reactPath).href))
  .replaceAll("'react/jsx-runtime'", JSON.stringify(pathToFileURL(jsxPath).href)))
const mod = await import(pathToFileURL(modPath).href)
mod.default.register({ rest: async () => ({ ok: true }), register: () => {} })
const { GateActions, markNavFocus } = mod

globalThis.__calls = []
globalThis.__notifs = []
globalThis.__invalidated = 0
globalThis.__mutated = []
globalThis.__pending = false
globalThis.__effects = []
globalThis.__m = { gen: 0, i: 0, map: new Map() }
globalThis.__m.map = globalThis.__m.map // keep shape explicit

const AT = '2026-11-26T00:00:00+00:00'
const GATE = { id: 'ship', question: 'Publish the summary to the archive?',
  options: ['ship', 'discard'], context: 'Round 11 proof' }
const OWNER = { session_id: 'owner-sess' }
const ANSWERED = { answer: 'ship', at: AT }

const render = props => {
  globalThis.__effects = []
  globalThis.__m.i = 0
  const tree = GateActions(props)
  return tree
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
// A focus/scroll spy that plays the DOM node React would attach. Attaches at
// most once per slot: a slot that already holds a node keeps it (a re-render
// re-attaches the SAME element), so counts accumulate honestly per element.
const spy = () => {
  const el = { focusCount: 0, scrollCount: 0,
    focus () { this.focusCount += 1 },
    scrollIntoView () { this.scrollCount += 1 } }
  el.isReceipt = true
  return el
}
const attach = (node, pred) => {
  if (node == null || typeof node === 'boolean' || typeof node === 'string') return null
  if (Array.isArray(node)) { for (const c of node) { const hit = attach(c, pred); if (hit) return hit } return null }
  if (node && typeof node.type === 'function') return attach(node.type(node.props), pred)
  if (node && node.props && node.props.ref && pred(node)) return node.props.ref.current || (node.props.ref.current = spy())
  if (node && node.props) return attach(node.props.children, pred)
  return null
}
const isReceiptRoot = n => n && n.props && 'data-gate-receipt' in n.props
const isQuestion = n => n && n.props && n.props.tabIndex === -1 && typeof n.props.children === 'string'
  && n.props.children === GATE.question

// -- A. cold mount of an ALREADY-SETTLED gate: the receipt must not claim focus.
{
  remount()
  const tree = render({ runId: 'R1', gate: GATE, owner: OWNER, answered: ANSWERED, events: [] })
  assert.equal(tree.props['data-gate-receipt'], 'ship', '(A) the settled surface is the receipt')
  assert.ok(textOf(tree).includes('Answer saved · nothing will be sent on this path.'), '(A) receipt copy renders')
  const rec = attach(tree, isReceiptRoot)
  assert.ok(rec, '(A) the receipt root carries the focus ref')
  flush()
  assert.equal(rec.focusCount, 0, '(A) a cold-mounted settled receipt takes NO focus (est-iryzk)')
}

// -- B. refetch of the settled gate (new props, same mount, still no local write)
{
  const tree = render({ runId: 'R1', gate: GATE, owner: OWNER,
    answered: { answer: 'ship', at: AT, _ui: true }, events: [] })
  const rec = attach(tree, isReceiptRoot)
  flush()
  assert.equal(rec.focusCount, 0, '(B) a refetch of a settled gate takes NO focus')
}

// -- C. row tier: same law
{
  remount()
  const tree = render({ runId: 'R1', gate: GATE, owner: OWNER, answered: ANSWERED, events: [], row: true })
  const rec = attach(tree, isReceiptRoot)
  assert.ok(rec, '(C) row-tier receipt root located')
  assert.ok('wf-fleet-receipt' in JSON.stringify(tree.props.className || ''), '(C) row tier renders its receipt line')
  flush()
  assert.equal(rec.focusCount, 0, '(C) a cold row-tier receipt takes NO focus')
}

// -- D. door (modal) tier: same law
{
  remount()
  const tree = render({ runId: 'R1', gate: GATE, owner: OWNER, answered: ANSWERED, events: [], modal: true })
  const rec = attach(tree, isReceiptRoot)
  assert.ok(rec, '(D) door-tier receipt root located')
  flush()
  assert.equal(rec.focusCount, 0, '(D) a cold door-tier receipt takes NO focus')
}

// -- E/F/G(here E+F). an answer written HERE replaces the options and claims
//        focus exactly once, before and after the refetch lands.
{
  remount()
  const t0 = render({ runId: 'R1', gate: GATE, owner: OWNER, events: [] })
  assert.ok(textOf(t0).includes('Publish the summary to the archive?'), '(E) mounted held: question shows')
  assert.equal(attach(t0, isReceiptRoot), null, '(E) mounted held: no receipt yet')
  flush()
  globalThis.__mut.onSuccess({ ok: true, at: AT }, 'ship')
  assert.equal(globalThis.__invalidated, 1, '(E) the census invalidated on the answer')
  const t1 = render({ runId: 'R1', gate: GATE, owner: OWNER, events: [] })
  const rec = attach(t1, isReceiptRoot)
  assert.ok(rec, '(E) the answer rendered the receipt in place')
  flush()
  assert.equal(rec.focusCount, 1, '(E) the answer TRANSITION moves focus to the new receipt')
  const t2 = render({ runId: 'R1', gate: GATE, owner: OWNER, answered: ANSWERED, events: [] })
  attach(t2, isReceiptRoot)
  flush()
  assert.equal(rec.focusCount, 1, '(F) the refetch landing on the same receipt does not re-claim')
}

// -- G. an `answered` record ARRIVING by refetch into a held mount (answered
//        elsewhere): options unmount but this surface never wrote — no claim.
{
  remount()
  const t0 = render({ runId: 'R1', gate: GATE, owner: OWNER, events: [] })
  flush()
  const t1 = render({ runId: 'R1', gate: GATE, owner: OWNER, answered: ANSWERED, events: [] })
  const rec = attach(t1, isReceiptRoot)
  assert.ok(rec, '(G) the refetch rendered the receipt')
  flush()
  assert.equal(rec.focusCount, 0, '(G) refetch-arrival of a settled record takes NO focus')
}

// -- H. deliberate navigate-to-gate handoff still focuses the question, and
//        ONLY the question: the handoff is deliberate, the receipt stays mute.
{
  remount()
  markNavFocus('ask:R1:ship')
  const tree = render({ runId: 'R1', gate: GATE, owner: OWNER, answered: ANSWERED, events: [] })
  const rec = attach(tree, isReceiptRoot)
  const q = attach(tree, isQuestion)
  assert.ok(q, '(H) the settled card still renders the question with its handoff ref')
  flush()
  assert.equal(q.focusCount, 1, '(H) the deliberate handoff focuses the question')
  assert.equal(q.scrollCount, 1, '(H) the handoff scrolls the question into view (block: nearest)')
  assert.equal(rec.focusCount, 0, '(H) the receipt does not piggyback on the handoff')
  markNavFocus(null)
}

// -- I. row tier transition: an answer from the held row claims row-receipt
//        focus exactly like the card tier.
{
  remount()
  render({ runId: 'R1', gate: GATE, owner: OWNER, events: [], row: true })
  flush()
  globalThis.__mut.onSuccess({ ok: true, at: AT }, 'ship')
  const t1 = render({ runId: 'R1', gate: GATE, owner: OWNER, events: [], row: true })
  const rec = attach(t1, isReceiptRoot)
  flush()
  assert.equal(rec.focusCount, 1, '(I) the row-tier answer transition moves focus to the row receipt')
}

console.log('ALL PASS gate-receipt-focus — settled receipts never claim focus (cold mount, refetch, row and door tiers); the answer transition still claims focus exactly once at every tier; the navigate-to-gate handoff focuses the question alone')
