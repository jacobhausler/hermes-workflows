// RC11 lane regression: held question hierarchy, compact action, answer receipt,
// and requester identity. Mounts the shipped component functions through the
// same jsx/React-hook seams as the neighboring focused UI tests.
import assert from 'node:assert/strict'
import { mkdtempSync, writeFileSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { pathToFileURL } from 'node:url'

const tmp = mkdtempSync(join(tmpdir(), 'r11-gates-iryzk-'))
const sdkPath = join(tmp, 'sdk-stub.mjs')
const reactPath = join(tmp, 'react-stub.mjs')
const jsxPath = join(tmp, 'jsx-stub.mjs')
const modPath = join(tmp, 'plugin-under-test.mjs')

writeFileSync(sdkPath, `
const atom = value => { let v = value; return { get: () => v, set: n => { v = n } } }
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
export const useQuery = () => ({ data: globalThis.__queryData, error: null, isFetching: false, dataUpdatedAt: Date.now() })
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
export const useId = () => 'lane-test'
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
globalThis.__mutationOptions = null
globalThis.__hooks = { index: 0, cells: [] }

const mod = await import(pathToFileURL(modPath).href)
mod.default.register({ rest: async () => ({ ok: true }), register: () => {} })
const { PaneRow, WorkflowsPane, GateActions, gateRequester, gateReceiptPhase, GATE_RECEIPT_DWELL_MS } = mod

const walk = (node, fn) => {
  if (node == null || typeof node !== 'object') return
  if (Array.isArray(node)) return node.forEach(n => walk(n, fn))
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
const startHooks = () => { globalThis.__hooks = { index: 0, cells: [] } }
const dataFor = runs => ({ runs, loaded: runs.length, total: runs.length, counts: { total: runs.length, held: runs.filter(r => r.status === 'held').length } })
const makeRun = (id = 'lane-run', requester = '@reviewer') => ({
  id, name: 'Review the prepared workflow', status: 'held', origin: 'launcher-profile',
  owner: { session_id: 'owner-session' }, updated: new Date(clock - 60_000).toISOString(), events: [], metrics: {},
  held_gate: { id: 'review-gate', question: 'Approve this workflow for release?', options: ['approve', 'hold'], requester }
})
const renderPane = () => { globalThis.__hooks.index = 0; return WorkflowsPane({ landing: true }) }
const paneRows = tree => find(tree, node => typeof node.type === 'function' && node.type.name === 'PaneRow')
const gateActions = tree => find(tree, node => node.type === GateActions)

// H1: status is not part of the question line; the question remains the primary
// 15px/600 decision line in the shared dark/light token system.
const run = makeRun()
const compactRow = PaneRow({ run, thisChat: false, widthTier: 'compact', onAsk: r => { globalThis.__asked = r } })
const qline = find(compactRow, node => String(node.props?.className || '').includes('wf-fleet-question-line'))[0]
assert.equal(qline?.props.children, run.held_gate.question, 'the primary question is a standalone line')
assert.equal(qline?.props.style.fontSize, 'var(--wf-gate-question-size, var(--wf-card-title))', 'question uses the primary question token')
assert.ok(text(compactRow).includes('◇ Held'), 'held status remains separately labeled')

// H14: the 420–899px container tier exposes a visible, labeled action. It opens
// the existing answer door and does not fall through to the row navigation.
const answerButton = find(compactRow, node => node.type === 'button' && node.props.children === 'Answer…')[0]
assert.ok(answerButton, 'compact held rows expose Answer…')
assert.equal(find(compactRow.props.title, node => node === answerButton).length, 0,
  'the compact action is outside PanelListRow’s row-select button content')
assert.equal(find(compactRow.props.meta, node => node === answerButton).length, 1,
  'the compact action uses the sibling meta action slot')
let keyPrevented = false
let keyStopped = false
globalThis.__asked = null
answerButton.props.onKeyDown({ key: 'Enter', preventDefault: () => { keyPrevented = true }, stopPropagation: () => { keyStopped = true } })
assert.equal(globalThis.__asked, run, 'Enter opens the exact held run from the action button')
assert.equal(keyPrevented, true, 'Enter suppresses duplicate native activation')
assert.equal(keyStopped, true, 'Enter does not bubble to row selection')
let stopped = false
globalThis.__asked = null
answerButton.props.onClick({ stopPropagation: () => { stopped = true } })
assert.equal(globalThis.__asked, run, 'Answer… opens the exact held run')
assert.equal(stopped, true, 'answer click does not trigger row navigation')

// Requester attribution is explicit only. The owner/session and origin cannot
// become a requester when the gate has no requester field.
assert.equal(gateRequester({ requester: '  @actual-requester  ' }), '@actual-requester')
assert.equal(gateRequester({ context: 'not an actor' }), null)
assert.equal(gateRequester({}, { session_id: 'owner-session' }), null)
assert.equal(GATE_RECEIPT_DWELL_MS, 10_000)
assert.equal(gateReceiptPhase({ answer: 'approve', receivedAt: clock }, clock + 9_999), 'visible')
assert.equal(gateReceiptPhase({ answer: 'approve', receivedAt: clock }, clock + 10_000), 'settled')
assert.equal(gateReceiptPhase({ answer: 'approve' }, clock), 'none')

// The actual held-arrival toast component reads only the declared requester.
// Exercise it from the component element mounted by WorkflowsPane, then with a
// no-requester record whose launcher differs from the requester slot.
startHooks()
globalThis.__queryData = dataFor([])
renderPane(); renderPane()
globalThis.__queryData = dataFor([run])
renderPane(); renderPane()
const toastElement = find(renderPane(), node => typeof node.type === 'function' && node.type.name === 'HeldToast')[0]
assert.ok(toastElement, 'a newly held run renders the held-arrival toast')
const toastWithRequester = toastElement.type({ ...toastElement.props, run })
assert.ok(text(toastWithRequester).includes('@reviewer'), 'toast names the requester declared on the gate')
const noRequesterRun = makeRun('lane-run-missing-requester', null)
noRequesterRun.origin = 'launcher-is-not-requester'
const toastWithoutRequester = toastElement.type({ ...toastElement.props, run: noRequesterRun })
assert.ok(text(toastWithoutRequester).includes('requester not recorded'), 'toast labels absent requester data honestly')
assert.ok(!text(toastWithoutRequester).includes('launcher-is-not-requester'), 'toast never presents launcher as requester')

// H4: parent-owned receipt survives an unchanged/stale held refetch, but only
// the successful mutation callback creates it. Refusal leaves the action intact.
const initialTree = renderPane()
const parentRow = paneRows(initialTree).find(row => row.props.run.id === run.id)
assert.ok(parentRow, 'held row is present before the answer')
const rowTree = PaneRow(parentRow.props)
const actionEl = gateActions(rowTree)[0]
assert.ok(actionEl, 'wide eligible row still uses its inline answer path')
const refusalHooks = globalThis.__hooks
startHooks()
GateActions(actionEl.props)
globalThis.__mutationOptions.onError(new Error('owner refused'))
globalThis.__hooks = refusalHooks
let afterRefusal = renderPane()
let refusalRow = paneRows(afterRefusal).find(row => row.props.run.id === run.id)
assert.ok(refusalRow, 'the held row remains present after refusal')
assert.equal(refusalRow.props.receipt, null, 'refusal does not create a fleet receipt')

// A success calls the actual row callback; the next render carries the receipt
// even though the read model still says Held, then the stale row is removed at
// the ten-second boundary.
const successHooks = globalThis.__hooks
startHooks()
GateActions(actionEl.props)
const answerAt = new Date(clock).toISOString()
globalThis.__mutationOptions.onSuccess({ at: answerAt }, 'approve')
globalThis.__hooks = successHooks
assert.equal(globalThis.__invalidations > 0, true, 'successful answer invalidates the read model')
assert.ok(globalThis.__notifs.at(-1).message.includes('@reviewer'), 'success toast uses the genuine requester')
assert.ok(!globalThis.__notifs.at(-1).message.includes('owner-session'), 'success toast does not use the owner')
let receiptTree = renderPane()
let receiptRow = paneRows(receiptTree).find(row => row.props.run.id === run.id)
assert.equal(receiptRow?.props.receipt?.answer, 'approve', 'success receipt reaches the fleet row')
const receiptUI = PaneRow(receiptRow.props)
assert.ok(text(receiptUI).includes('✓ Answered · Approve · just now'), 'row temporarily replaces Held with the answer receipt')
assert.ok(!text(receiptUI).includes('Answer…'), 'answered row no longer offers the stale action')

// Simulate a refetch whose bytes still say Held; the run+gate receipt wins.
globalThis.__queryData = dataFor([{ ...run, held_gate: { ...run.held_gate } }])
receiptTree = renderPane()
receiptRow = paneRows(receiptTree).find(row => row.props.run.id === run.id)
assert.equal(receiptRow?.props.receipt?.answer, 'approve', 'stale refetch cannot erase the local success receipt')

// The receipt expires once; stale held data cannot resurrect the row/action.
clock += GATE_RECEIPT_DWELL_MS
for (const timer of timers.values()) if (timer.active && timer.due <= clock) { timer.active = false; timer.fn() }
receiptTree = renderPane()
assert.equal(paneRows(receiptTree).some(row => row.props.run.id === run.id), false, 'after dwell the stale run leaves Held instead of reverting')

// The dialog path uses the same parent receipt owner. Opening Answer… then
// accepting through GateDoor must update the fleet even when the modal and
// census are both still mounted on stale Held data.
globalThis.__queryData = dataFor([])
renderPane(); renderPane()
const modalRun = makeRun('lane-modal-run', '@modal-requester')
modalRun.held_gate.context = 'Review context belongs in the door, not the requester line.'
globalThis.__queryData = dataFor([modalRun])
let modalSourceTree = renderPane()
let modalSourceRow = paneRows(modalSourceTree).find(row => row.props.run.id === modalRun.id)
assert.ok(modalSourceRow, 'modal-path held row is available')
modalSourceRow.props.onAsk(modalRun)
modalSourceTree = renderPane()
const modalElement = find(modalSourceTree, node => typeof node.type === 'function' && node.type.name === 'GateModal')[0]
assert.ok(modalElement, 'Answer… opens the real gate dialog component')
const parentHooks = globalThis.__hooks
startHooks()
const gateDoorElement = modalElement.type(modalElement.props)
const doorTree = gateDoorElement.type(gateDoorElement.props)
globalThis.__hooks = parentHooks
const modalAction = gateActions(doorTree).find(node => node.props.modal)
assert.ok(modalAction, 'the dialog keeps the guarded GateActions submission path')
assert.equal(modalAction.props.gate.requester, '@modal-requester',
  'GateDoor preserves the gate-declared requester in its GateActions projection')
const modalActionHooks = globalThis.__hooks
startHooks()
GateActions(modalAction.props)
globalThis.__mutationOptions.onSuccess({ at: answerAt }, 'approve')
assert.ok(globalThis.__notifs.at(-1).message.includes('requester @modal-requester'),
  'the success toast carries the modal gate requester through GateDoor')
assert.ok(!globalThis.__notifs.at(-1).message.includes('launcher-profile') &&
  !globalThis.__notifs.at(-1).message.includes('owner-session'),
  'the modal toast does not substitute launcher or owner identity')
globalThis.__hooks = modalActionHooks
let modalReceiptTree = renderPane()
let modalReceiptRow = paneRows(modalReceiptTree).find(row => row.props.run.id === modalRun.id)
assert.equal(modalReceiptRow?.props.receipt?.answer, 'approve', 'dialog success reaches the fleet receipt owner')
globalThis.__queryData = dataFor([{ ...modalRun, held_gate: { ...modalRun.held_gate } }])
modalReceiptTree = renderPane()
modalReceiptRow = paneRows(modalReceiptTree).find(row => row.props.run.id === modalRun.id)
assert.equal(modalReceiptRow?.props.receipt?.answer, 'approve', 'dialog receipt survives a stale held refetch')

// Missing requester is explicit in the successful mutation toast too; no owner
// or origin fallback is allowed through the action callback.
const missingRun = makeRun('lane-run-no-requester', null)
const missingProps = { runId: missingRun.id, gate: missingRun.held_gate, owner: missingRun.owner, answered: null, events: [], row: true }
startHooks()
GateActions(missingProps)
globalThis.__mutationOptions.onSuccess({ at: answerAt }, 'approve')
const missingNotice = globalThis.__notifs.at(-1).message
assert.ok(missingNotice.includes('requester not recorded'))
assert.ok(!missingNotice.includes(missingRun.origin) && !missingNotice.includes('owner-session'))

Date.now = originalNow
globalThis.setTimeout = originalTimeout
globalThis.clearTimeout = originalClearTimeout
console.log('OK — H1/H4/H5/H14 fleet gate lane behavior')
