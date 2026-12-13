// RC11 H4 lane regression: two live WorkflowsPane mounts must share one
// successful gate receipt, while failure and a new graph revision stay isolated.
import assert from 'node:assert/strict'
import { mkdtempSync, writeFileSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { pathToFileURL } from 'node:url'

const tmp = mkdtempSync(join(tmpdir(), 'rc11-h4-'))
const sdkPath = join(tmp, 'sdk.mjs')
const reactPath = join(tmp, 'react.mjs')
const jsxPath = join(tmp, 'jsx.mjs')
const modPath = join(tmp, 'plugin.mjs')

writeFileSync(sdkPath, `
const atom = initial => {
  let value = initial
  const listeners = new Set()
  return {
    get: () => value,
    set: next => { value = typeof next === 'function' ? next(value) : next; for (const fn of listeners) fn(value) },
    subscribe: fn => { listeners.add(fn); return () => listeners.delete(fn) }
  }
}
export { atom }
export const Badge='Badge', Button='Button', cn=()=>'', Codicon='Codicon', COMPOSER_AREAS={},
  EmptyState='EmptyState', PANES_AREA='panes', PanelListRow='PanelListRow', PanelPill='PanelPill',
  PanelSectionLabel='PanelSectionLabel', ROUTES_AREA='routes', ScrollArea='ScrollArea', StatusDot='StatusDot',
  TRANSCRIPT_DIRECTIVE_AREA='transcript.directives'
export const host = {
  state: { focusedSessionId: atom(''), focusedStoredSessionId: atom('') },
  notify: n => globalThis.__notifs.push(n),
  navigate: p => globalThis.__navigations.push(p),
  composer: { submit: () => true, insertText: async () => true }, openSession: async () => {}
}
export const useValue = a => a && typeof a.get === 'function' ? a.get() : null
export const useQuery = options => {
  const key = options?.queryKey || []
  const data = key[1] === 'run' ? globalThis.__details[key[2]] : globalThis.__queryData
  return { data: data || null, error: null, isFetching: false, dataUpdatedAt: Date.now() }
}
export const useQueryClient = () => ({ invalidateQueries: () => { globalThis.__invalidations++ } })
export const useMutation = options => { globalThis.__mutationOptions = options; return { isPending: false, mutate: () => {} } }
`)
writeFileSync(reactPath, `
const cell = () => {
  const h = globalThis.__hooks
  const i = h.index++
  if (!h.cells[i]) h.cells[i] = {}
  return h.cells[i]
}
export const useState = initial => {
  const c = cell()
  if (!('value' in c)) c.value = typeof initial === 'function' ? initial() : initial
  return [c.value, next => { c.value = typeof next === 'function' ? next(c.value) : next }]
}
export const useRef = initial => { const c = cell(); if (!('current' in c)) c.current = initial ?? null; return c }
export const useEffect = (fn, deps) => {
  const c = cell()
  const changed = !c.mounted || !deps || !c.deps || deps.length !== c.deps.length || deps.some((v, i) => !Object.is(v, c.deps[i]))
  if (changed) { c.cleanup?.(); c.mounted = true; c.deps = deps && [...deps]; c.cleanup = fn() }
}
export const useId = () => 'rc11-h4'
`)
writeFileSync(jsxPath, `
export const jsx = (type, props, key) => ({ type, props: props || {}, key })
export const jsxs = jsx
export const Fragment = 'Fragment'
`)
const src = await (await import('node:fs')).promises.readFile(new URL('../desktop/plugin.js', import.meta.url), 'utf8')
writeFileSync(modPath, src
  .replaceAll("'@hermes/plugin-sdk'", JSON.stringify(pathToFileURL(sdkPath).href))
  .replaceAll("'react'", JSON.stringify(pathToFileURL(reactPath).href))
  .replaceAll("'react/jsx-runtime'", JSON.stringify(pathToFileURL(jsxPath).href)))

let clock = Date.UTC(2026, 11, 13, 12, 0, 0)
const originalNow = Date.now
const originalTimeout = globalThis.setTimeout
const originalClearTimeout = globalThis.clearTimeout
const timers = new Map()
let timerId = 0
Date.now = () => clock
globalThis.setTimeout = (fn, delay = 0) => {
  const id = ++timerId
  timers.set(id, { fn, due: clock + Number(delay), active: true })
  return id
}
globalThis.clearTimeout = id => { const timer = timers.get(id); if (timer) timer.active = false }
globalThis.__notifs = []
globalThis.__navigations = []
globalThis.__invalidations = 0
globalThis.__queryData = null
globalThis.__details = {}
globalThis.__mutationOptions = null
const mounts = new Map()
const withMount = (name, fn) => {
  const previous = globalThis.__hooks
  let current = mounts.get(name)
  if (!current) { current = { name, index: 0, cells: [] }; mounts.set(name, current) }
  current.index = 0
  globalThis.__hooks = current
  try { return fn() } finally { globalThis.__hooks = previous }
}

globalThis.__hooks = { name: 'bootstrap', index: 0, cells: [] }
const mod = await import(pathToFileURL(modPath).href)
mod.default.register({ rest: async () => ({ ok: true }), register: () => {} })
const { WorkflowsPane, GateActions } = mod

const walk = (node, fn) => {
  if (node == null || typeof node !== 'object') return
  if (Array.isArray(node)) return node.forEach(child => walk(child, fn))
  fn(node)
  walk(node.props?.lead, fn)
  walk(node.props?.title, fn)
  walk(node.props?.meta, fn)
  walk(node.props?.children, fn)
}
const find = (tree, predicate) => {
  const hits = []
  walk(tree, node => { if (predicate(node)) hits.push(node) })
  return hits
}
const text = node => {
  if (node == null || typeof node === 'boolean') return ''
  if (typeof node === 'string' || typeof node === 'number') return String(node)
  if (Array.isArray(node)) return node.map(text).join(' ')
  if (typeof node.type === 'function') return ''
  return [node.props?.lead, node.props?.title, node.props?.meta, node.props?.children].map(text).join(' ')
}
const dataFor = runs => ({ runs, loaded: runs.length, total: runs.length,
  counts: { total: runs.length, held: runs.filter(run => run.status === 'held').length } })
const makeRun = (id, revision = '0:aaaa') => ({
  id, name: `Review ${id}`, status: 'held', graph_revision: revision,
  owner: { session_id: 'owner-session' }, updated: new Date(clock - 60_000).toISOString(), events: [], metrics: {},
  held_gate: { id: 'review-gate', question: 'Approve this workflow?', options: ['approve', 'hold'] }
})
const detailFor = run => ({ ...run, graph: { nodes: [] }, nodes: {}, events: [], gates: {} })
const renderPane = (name, landing) => withMount(`${name}:pane`, () => WorkflowsPane({ landing }))
const paneRow = (tree, id) => find(tree, node => typeof node.type === 'function' && node.type.name === 'PaneRow'
  && node.props?.run?.id === id)[0]
const renderRow = (name, element) => withMount(`${name}:row:${element.props.run.id}`, () => element.type(element.props))
const gateAction = tree => find(tree, node => node.type === GateActions)[0]
const renderDialog = (name, tree) => {
  const modal = find(tree, node => typeof node.type === 'function' && node.type.name === 'GateModal')[0]
  assert.ok(modal, `${name}: actual GateModal is mounted`)
  const doorElement = withMount(`${name}:modal`, () => modal.type(modal.props))
  const doorTree = withMount(`${name}:door:${doorElement.key}`, () => doorElement.type(doorElement.props))
  const actionElement = gateAction(doorTree)
  assert.ok(actionElement?.props?.modal, `${name}: actual modal GateActions is mounted`)
  const actionTree = withMount(`${name}:gate-actions:${doorElement.key}`, () => actionElement.type(actionElement.props))
  return { doorTree, actionTree, actionElement }
}
const fireTimers = () => {
  for (const [id, timer] of [...timers]) {
    if (timer.active && timer.due <= clock) { timer.active = false; timer.fn() }
  }
}

const answeredRun = makeRun('answer-run')
const failedRun = makeRun('failure-run')
globalThis.__queryData = dataFor([answeredRun, failedRun])
globalThis.__details[answeredRun.id] = detailFor(answeredRun)
globalThis.__details[failedRun.id] = detailFor(failedRun)

// Two independent component instances represent the docked rail and landing.
const railBefore = renderPane('rail', false)
const landingBefore = renderPane('landing', true)
const landingSourceRow = paneRow(landingBefore, answeredRun.id)
assert.ok(landingSourceRow, 'landing has the held gate before answering')
landingSourceRow.props.onAsk(answeredRun)
const landingWithDoor = renderPane('landing', true)
const initialDialog = renderDialog('landing', landingWithDoor)
assert.ok(find(initialDialog.actionTree, node => node.type === 'button' && node.props['data-gate-opt']).length,
  'the open modal begins with answer options')

// Refusal from the other mount must leave both surfaces answerable and must not
// publish a success receipt.
const failedRow = paneRow(railBefore, failedRun.id)
const failedRowTree = renderRow('rail-failure', failedRow)
const failedAction = gateAction(failedRowTree)
withMount('rail-failure:submit', () => failedAction.type(failedAction.props))
globalThis.__mutationOptions.onError(new Error('owner refused'))
const failureRail = renderPane('rail', false)
const failureLanding = renderPane('landing', true)
const failedReceiptRail = paneRow(failureRail, failedRun.id)?.props.receipt
const failedReceiptLanding = paneRow(failureLanding, failedRun.id)?.props.receipt
assert.equal(failedReceiptRail, null, 'refusal publishes no receipt to the rail')
assert.equal(failedReceiptLanding, null, 'refusal publishes no receipt to the landing')
const failedActionUI = withMount('rail-failure:submit', () => failedAction.type(failedAction.props))
assert.ok(find(failedActionUI, node => node.type === 'button' && node.props.children === 'Approve').length,
  'refusal leaves the rail answer control retryable')

// Success from the rail's inline answer path must reach both mounted rows and
// the already-open modal, even though the list/detail reads still say Held.
const answerRowTree = renderRow('rail-success', paneRow(failureRail, answeredRun.id))
const answerAction = gateAction(answerRowTree)
assert.ok(answerAction, 'rail exposes its real inline GateActions component')
withMount('rail-success:submit', () => answerAction.type(answerAction.props))
const answerAt = new Date(clock).toISOString()
globalThis.__mutationOptions.onSuccess({ at: answerAt }, 'approve')
assert.ok(globalThis.__invalidations > 0, 'success invalidates the shared read model')

let railAfter = renderPane('rail', false)
let landingAfter = renderPane('landing', true)
let railRow = paneRow(railAfter, answeredRun.id)
let landingRow = paneRow(landingAfter, answeredRun.id)
assert.equal(railRow?.props.receipt?.answer, 'approve', 'the answering rail shows the receipt')
assert.equal(landingRow?.props.receipt?.answer, 'approve',
  'the independently mounted landing consumes the same revision-scoped receipt')
const landingReceiptUI = renderRow('landing-after-success', landingRow)
const landingAction = gateAction(landingReceiptUI)
assert.ok(landingAction, 'the independently mounted row retains GateActions for its receipt')
const landingActionTree = withMount('landing-after-success:action', () => landingAction.type(landingAction.props))
assert.equal(landingActionTree.props['data-gate-receipt'], 'review-gate',
  'the other mount renders the shared receipt rather than dropping the answer surface')
assert.equal(find(landingActionTree, node => node.type === 'button' && node.props['data-gate-opt']).length, 0,
  'the other mount cannot render a stale answer option')

let modal = renderDialog('landing', landingAfter)
assert.ok(text(modal.doorTree).includes('✓ Answered'), 'the modal badge shares the successful answer')
assert.equal(modal.actionTree.props['data-gate-receipt'], 'review-gate',
  'the modal consumes the same receipt without submitting it locally')
assert.equal(find(modal.actionTree, node => node.type === 'button' && node.props['data-gate-opt']).length, 0,
  'the modal does not offer a stale second answer')

// A fresh list response with the same graph revision must preserve the receipt.
globalThis.__queryData = dataFor([
  { ...answeredRun, held_gate: { ...answeredRun.held_gate } },
  { ...failedRun, held_gate: { ...failedRun.held_gate } }
])
globalThis.__details[answeredRun.id] = detailFor(globalThis.__queryData.runs[0])
railAfter = renderPane('rail', false)
landingAfter = renderPane('landing', true)
assert.equal(paneRow(railAfter, answeredRun.id)?.props.receipt?.answer, 'approve',
  'same-revision refresh preserves the rail receipt')
assert.equal(paneRow(landingAfter, answeredRun.id)?.props.receipt?.answer, 'approve',
  'same-revision refresh preserves the landing receipt')
modal = renderDialog('landing', landingAfter)
assert.equal(modal.actionTree.props['data-gate-receipt'], 'review-gate',
  'same-revision refresh preserves the modal receipt')

// The shared transition receipt settles at exactly 10 seconds. Stale Held data
// stays suppressed in every mount; the modal no longer displays receipt detail
// but must remain non-answerable until a newer revision is observed.
clock += 10_000
fireTimers()
railAfter = renderPane('rail', false)
landingAfter = renderPane('landing', true)
assert.equal(paneRow(railAfter, answeredRun.id), undefined, 'settled rail row leaves Held')
assert.equal(paneRow(landingAfter, answeredRun.id), undefined, 'settled landing row leaves Held')
modal = renderDialog('landing', landingAfter)
assert.equal(modal.actionTree.props['data-gate-receipt'], undefined,
  'modal receipt detail expires at the 10-second boundary')
assert.equal(find(modal.actionTree, node => node.type === 'button' && node.props['data-gate-opt']).length, 0,
  'settling never restores stale modal answer options')

// Same gate id under a new graph revision is a new decision: the old receipt
// must not paint or suppress its answer controls.
const nextRevisionRun = makeRun(answeredRun.id, '1:bbbb')
nextRevisionRun.held_gate = { ...answeredRun.held_gate }
globalThis.__queryData = dataFor([nextRevisionRun, { ...failedRun }])
globalThis.__details[answeredRun.id] = detailFor(nextRevisionRun)
railAfter = renderPane('rail', false)
landingAfter = renderPane('landing', true)
railRow = paneRow(railAfter, answeredRun.id)
landingRow = paneRow(landingAfter, answeredRun.id)
assert.equal(railRow?.props.receipt, null, 'the rail does not leak a receipt across graph revisions')
assert.equal(landingRow?.props.receipt, null, 'the landing does not leak a receipt across graph revisions')
const landingRevisionRowTree = renderRow('new-revision-row', landingRow)
const revisionAction = gateAction(landingRevisionRowTree)
assert.ok(revisionAction, 'new revision mounts its own answer action')
const revisionActionUI = withMount('new-revision:submit', () => revisionAction.type(revisionAction.props))
assert.ok(find(revisionActionUI, node => node.type === 'button' && node.props.children === 'Approve').length,
  'a new revision exposes its own answer control')
modal = renderDialog('landing', landingAfter)
assert.equal(modal.actionTree.props['data-gate-receipt'], undefined, 'the modal does not leak the old revision receipt')
assert.ok(find(modal.actionTree, node => node.type === 'button' && node.props['data-gate-opt']).length,
  'the new-revision modal exposes its own options')

Date.now = originalNow
globalThis.setTimeout = originalTimeout
globalThis.clearTimeout = originalClearTimeout
console.log('PASS — H4 dual mount, failure, same-revision refresh, 10s expiry, modal, revision isolation')
