// RC11 HOLD49 #4: the wide inline row must keep GateActions mounted across
// the shared-receipt transition so its answer-owned focus effect can reach the
// surviving receipt. Refetches, other rows/mounts, modal saves, and stale
// revisions must not claim that row's focus.
import assert from 'node:assert/strict'
import { readFileSync, writeFileSync, mkdtempSync, rmSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { pathToFileURL } from 'node:url'

const tmp = mkdtempSync(join(tmpdir(), 'wf-iryzk-rowfocus-'))
try {
  const src = readFileSync(new URL('../desktop/plugin.js', import.meta.url), 'utf8')
  const sdkPath = join(tmp, 'sdk.mjs')
  const reactPath = join(tmp, 'react.mjs')
  const jsxPath = join(tmp, 'jsx.mjs')
  const modPath = join(tmp, 'plugin.mjs')

  writeFileSync(sdkPath, `
const atom = initial => { let value = initial; return { get: () => value, set: next => { value = typeof next === 'function' ? next(value) : next } } }
export { atom }
export const Badge='Badge', Button='Button', cn=()=>'', Codicon='Codicon', COMPOSER_AREAS={},
  EmptyState='EmptyState', PANES_AREA='panes', PanelListRow='PanelListRow', PanelPill='PanelPill',
  PanelSectionLabel='PanelSectionLabel', ROUTES_AREA='routes', ScrollArea='ScrollArea', StatusDot='StatusDot',
  TRANSCRIPT_DIRECTIVE_AREA='transcript.directives'
export const host = { state: { focusedSessionId: atom(''), focusedStoredSessionId: atom('') },
  notify: n => globalThis.__notifs.push(n), navigate: () => {}, composer: { submit: () => true, insertText: async () => true }, openSession: async () => {} }
export const useValue = a => a && typeof a.get === 'function' ? a.get() : null
export const useQuery = () => ({ data: null, error: null, isFetching: false, dataUpdatedAt: Date.now() })
export const useQueryClient = () => ({ invalidateQueries: () => { globalThis.__invalidations++ } })
export const useMutation = options => { globalThis.__lastMutation = options; return { isPending: false, mutate: () => {} } }
`)
  writeFileSync(reactPath, `
const mounts = new Map()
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
export const useRef = initial => {
  const c = cell()
  if (!('current' in c)) c.current = initial ?? null
  globalThis.__refs.push(c)
  return c
}
export const useEffect = (fn, deps) => {
  const c = cell()
  const changed = !c.mounted || !deps || !c.deps || deps.length !== c.deps.length || deps.some((v, i) => !Object.is(v, c.deps[i]))
  if (changed) { c.mounted = true; c.deps = deps && [...deps]; globalThis.__effects.push(fn) }
}
export const useId = () => 'row-focus'
export const withHooks = (name, fn) => {
  const previous = globalThis.__hooks
  let current = mounts.get(name)
  if (!current) { current = { name, index: 0, cells: [] }; mounts.set(name, current) }
  current.index = 0
  globalThis.__hooks = current
  try { return fn() } finally { globalThis.__hooks = previous }
}
`)
  writeFileSync(jsxPath, `
export const jsx = (type, props, key) => ({ type, props: props || {}, key })
export const jsxs = jsx
export const Fragment = 'Fragment'
`)
  writeFileSync(modPath, src
    .replaceAll("'@hermes/plugin-sdk'", JSON.stringify(pathToFileURL(sdkPath).href))
    .replaceAll("'react'", JSON.stringify(pathToFileURL(reactPath).href))
    .replaceAll("'react/jsx-runtime'", JSON.stringify(pathToFileURL(jsxPath).href)))

  globalThis.__hooks = { name: 'bootstrap', index: 0, cells: [] }
  globalThis.__refs = []
  globalThis.__effects = []
  globalThis.__notifs = []
  globalThis.__invalidations = 0
  globalThis.__lastMutation = null
  const mod = await import(pathToFileURL(modPath).href)
  mod.default.register({ rest: async () => ({ ok: true }), register: () => {} })
  const { PaneRow, GateActions } = mod
  const { withHooks } = await import(pathToFileURL(reactPath).href)

  const walk = (node, fn) => {
    if (node == null || typeof node !== 'object') return
    if (Array.isArray(node)) return node.forEach(child => walk(child, fn))
    fn(node)
    walk(node.props?.lead, fn)
    walk(node.props?.title, fn)
    walk(node.props?.meta, fn)
    walk(node.props?.children, fn)
  }
  const find = (tree, pred) => {
    const out = []
    walk(tree, node => { if (pred(node)) out.push(node) })
    return out
  }
  const actionFor = tree => find(tree, node => node.type === GateActions)[0]
  const receiptFor = tree => find(tree, node => node.props && node.props['data-gate-receipt'])[0]
  const run = (id, revision = '0:aaaa') => ({
    id, name: `Review ${id}`, status: 'held', graph_revision: revision,
    owner: { session_id: `owner:${id}` }, origin: `launcher:${id}`, updated: new Date().toISOString(),
    events: [], metrics: {},
    held_gate: { id: 'review', question: 'Approve this workflow?', options: ['approve', 'hold'] }
  })
  const receiptKey = value => `${value.id}:${value.graph_revision}`
  const savedByKey = new Map()
  const rowProps = value => ({
    run: value, thisChat: false, widthTier: 'wide', receipt: savedByKey.get(receiptKey(value)) || null,
    onSaved: (savedRun, saved) => savedByKey.set(receiptKey(savedRun), saved)
  })
  const renderRow = (mount, value) => withHooks(`${mount}:row:${value.id}`, () => PaneRow(rowProps(value)))
  const renderGate = (mount, props) => {
    globalThis.__effects = []
    globalThis.__refs = []
    const tree = withHooks(mount, () => GateActions(props))
    return { tree, refs: [...globalThis.__refs], effects: [...globalThis.__effects], mutation: globalThis.__lastMutation }
  }
  const flush = rendered => rendered.effects.forEach(effect => effect())
  const focusNode = label => ({ label, count: 0, focus() { this.count += 1; globalThis.__activeFocus = label } })
  globalThis.__activeFocus = 'body'

  // Own inline save: stable child identity lets the local-write effect focus the
  // receipt after React has committed the receipt subtree.
  const primary = run('primary')
  const primaryBefore = renderRow('primary', primary)
  const primaryAction = actionFor(primaryBefore)
  assert.ok(primaryAction, 'wide eligible row mounts inline GateActions')
  const primaryMount = `action:${primaryAction.key}`
  const primaryHeld = renderGate(primaryMount, primaryAction.props)
  flush(primaryHeld)
  const primaryMutation = primaryHeld.mutation
  const at = new Date().toISOString()
  primaryMutation.onSuccess({ ok: true, at }, 'approve')
  const primaryAfter = renderRow('primary', primary)
  const primaryReceiptAction = actionFor(primaryAfter)
  assert.ok(primaryReceiptAction, 'GateActions survives the row receipt transition')
  assert.equal(primaryReceiptAction.type, primaryAction.type, 'component type is unchanged across the transition')
  assert.equal(primaryReceiptAction.key, primaryAction.key, 'gate identity key is stable across the transition')
  assert.equal(primaryReceiptAction.props.answered.answer, 'approve', 'the shared receipt reaches the surviving component')
  const primarySaved = renderGate(primaryMount, primaryReceiptAction.props)
  const primaryReceipt = receiptFor(primarySaved.tree)
  assert.ok(primaryReceipt, 'saved GateActions exposes its receipt focus target')
  assert.equal(primaryReceipt.props.ref, primaryHeld.refs[0], 'the receipt keeps the original component ref')
  const primaryFocus = focusNode('primary receipt')
  primaryReceipt.props.ref.current = primaryFocus
  flush(primarySaved)
  assert.equal(primaryFocus.count, 1, 'wide inline save focuses the surviving receipt exactly once')
  assert.equal(globalThis.__activeFocus, 'primary receipt', 'keyboard focus ends on the visible receipt')

  // Same-revision refresh keeps the receipt but cannot replay the answer-owned
  // focus claim.
  const primaryRefetch = renderRow('primary', primary)
  const primaryRefetchAction = actionFor(primaryRefetch)
  assert.equal(primaryRefetchAction.key, primaryAction.key, 'refetch retains the same keyed surface')
  const primaryRefetched = renderGate(primaryMount, primaryRefetchAction.props)
  const refetchedReceipt = receiptFor(primaryRefetched.tree)
  assert.equal(refetchedReceipt.props.ref, primaryHeld.refs[0], 'refetch retains the receipt DOM ref')
  refetchedReceipt.props.ref.current = primaryFocus
  flush(primaryRefetched)
  assert.equal(primaryFocus.count, 1, 'refetch does not steal focus or refocus the receipt')
  assert.equal(globalThis.__activeFocus, 'primary receipt', 'refetch leaves focus where the answer placed it')

  // Unrelated held rows do not inherit this answer's transition ownership.
  const unrelated = run('unrelated')
  const unrelatedBefore = renderRow('unrelated', unrelated)
  const unrelatedAction = actionFor(unrelatedBefore)
  const unrelatedMount = `action:${unrelatedAction.key}`
  const unrelatedHeld = renderGate(unrelatedMount, unrelatedAction.props)
  const unrelatedFocus = focusNode('unrelated receipt')
  unrelatedHeld.refs[0].current = unrelatedFocus
  flush(unrelatedHeld)
  const unrelatedAfter = renderRow('unrelated', unrelated)
  const unrelatedUpdated = renderGate(unrelatedMount, actionFor(unrelatedAfter).props)
  flush(unrelatedUpdated)
  assert.equal(unrelatedFocus.count, 0, 'an unrelated held row never claims focus')
  assert.equal(globalThis.__activeFocus, 'primary receipt', 'unrelated row leaves active focus unchanged')

  // A modal answer may focus its own receipt, but the still-mounted fleet row
  // merely receives shared state and must not steal focus from the modal.
  const modalRun = run('modal')
  const modalRowBefore = renderRow('modal-row', modalRun)
  const modalRowAction = actionFor(modalRowBefore)
  const modalRowMount = `action:${modalRowAction.key}`
  const modalRowHeld = renderGate(modalRowMount, modalRowAction.props)
  const modalRowFocus = focusNode('fleet modal row')
  modalRowHeld.refs[0].current = modalRowFocus
  flush(modalRowHeld)
  const modalProps = {
    runId: modalRun.id, gate: modalRun.held_gate, owner: modalRun.owner,
    answered: null, events: [], modal: true,
    onSaved: saved => savedByKey.set(receiptKey(modalRun), saved)
  }
  const modalMount = 'modal:modal'
  const modalHeld = renderGate(modalMount, modalProps)
  flush(modalHeld)
  const modalMutation = modalHeld.mutation
  modalMutation.onSuccess({ ok: true, at }, 'approve')
  const modalSaved = renderGate(modalMount, { ...modalProps, answered: savedByKey.get(receiptKey(modalRun)) })
  const modalReceipt = receiptFor(modalSaved.tree)
  assert.ok(modalReceipt, 'modal answer produces its own receipt')
  const modalFocus = focusNode('modal receipt')
  modalReceipt.props.ref.current = modalFocus
  flush(modalSaved)
  assert.equal(modalFocus.count, 1, 'the modal answer focuses its own receipt')
  const modalRowAfter = renderRow('modal-row', modalRun)
  const modalRowSaved = renderGate(modalRowMount, actionFor(modalRowAfter).props)
  const fleetReceipt = receiptFor(modalRowSaved.tree)
  assert.ok(fleetReceipt, 'the fleet row receives the modal receipt')
  fleetReceipt.props.ref.current = modalRowFocus
  flush(modalRowSaved)
  assert.equal(modalRowFocus.count, 0, 'modal receipt arrival does not steal focus into the fleet row')
  assert.equal(globalThis.__activeFocus, 'modal receipt', 'focus remains inside the modal')

  // A late response for an older gate revision is keyed to the old row. The
  // new revision remounts GateActions; the detached stale receipt cannot focus.
  const staleOld = run('stale', '0:old')
  const staleBefore = renderRow('stale', staleOld)
  const staleAction = actionFor(staleBefore)
  const staleMount = `action:${staleAction.key}`
  const staleHeld = renderGate(staleMount, staleAction.props)
  const staleFocus = focusNode('stale receipt')
  staleHeld.refs[0].current = staleFocus
  flush(staleHeld)
  const staleMutation = staleHeld.mutation
  const staleNew = { ...staleOld, graph_revision: '1:new', held_gate: { ...staleOld.held_gate } }
  const newRevisionRow = renderRow('stale', staleNew)
  const newRevisionAction = actionFor(newRevisionRow)
  assert.notEqual(newRevisionAction.key, staleAction.key, 'a new graph revision gets a fresh action identity')
  const newRevisionMount = `action:${newRevisionAction.key}`
  const newRevisionHeld = renderGate(newRevisionMount, newRevisionAction.props)
  const newRevisionFocus = focusNode('new revision receipt')
  newRevisionHeld.refs[0].current = newRevisionFocus
  flush(newRevisionHeld)
  staleHeld.refs[0].current = null // React detaches the old row's ref on unmount.
  staleMutation.onSuccess({ ok: true, at }, 'approve')
  const newRevisionAfter = renderRow('stale', staleNew)
  assert.equal(actionFor(newRevisionAfter).props.answered, null,
    'the old receipt is not projected into the new graph revision')
  const newRevisionAfterRender = renderGate(newRevisionMount, actionFor(newRevisionAfter).props)
  flush(newRevisionAfterRender)
  assert.equal(staleFocus.count, 0, 'stale response cannot focus its detached receipt')
  assert.equal(newRevisionFocus.count, 0, 'stale response cannot focus the current revision')
  assert.equal(globalThis.__activeFocus, 'modal receipt', 'stale response leaves focus unchanged')

  console.log('PASS — inline receipt focus once; refetch, unrelated row, modal arrival, and stale revision do not steal focus')
} finally {
  rmSync(tmp, { recursive: true, force: true })
}
