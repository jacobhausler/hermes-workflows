// Frame 20 (RC11 close): the held gate's 'Answer in detail' control must reach
// the REAL answer door, not the drawer.
//
// Round 5 wired that control to node selection; the drawer it opened is
// NodePanel — a facts + payload panel with no options and no answer path. The
// frame-20 review reproduced it at the held base (34601cd1): a pointer click on
// 'Answer in detail ▸' selected `sign` and the drawer painted
// 'lanes | Log Output Prompt Final | prompt: unknown (not persisted)'. Zero gate
// choices, zero POST, nothing recordable.
//
// est-iryzk (stale door): the close-52 review then measured the same door under
// a same-run refresh. The request froze the card's OLD gate but graphDoorRun
// grafted the CURRENT detail revision onto it, so the door's own revision check
// compared the new revision to itself and always passed; an amended gate under
// the same id still offered the old choices, and a real pointer click POSTed the
// old prompt's answer to the new gate. The law this file pins now:
//
//   A  the card's fallback WRITES the answer-door request — run id, the gate's
//      frozen projection AND the graph revision the card drew it at.
//   B  the record route wraps that request with `graphDoorRun`: null for any
//      other run, and the gate bytes + revision carried verbatim (never the
//      latest read's revision — that graft was the defect).
//   C  GateModal over that projection is a real door: role=dialog, the question,
//      'asked by <requester>', every declared option as a labelled button.
//   D  POINTER: choosing each declared option POSTs {gate_id, answer} to
//      /runs/demo-hold/gate and renders the receipt (chosen label + recorded
//      time) with the badge at ✓ Answered, as a focus-stop receipt.
//   E  KEYBOARD: 1–9 answer by declaration order inside the door, Esc closes,
//      Tab stays trapped inside the door.
//   F  the record root mounts this door on the request and clears it on close.
//   G  FENCE: an unchanged poll keeps the door answerable (one POST); a same-id
//      amendment, a revision move, a removed hold or a gate answered elsewhere
//      retires every option and posts nothing — and re-opening from the
//      refreshed card binds the amended gate, so the operator always answers
//      the question the card shows.
import assert from 'node:assert/strict'
import { readFileSync, writeFileSync, mkdtempSync, rmSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { pathToFileURL } from 'node:url'

const src = readFileSync(new URL('../desktop/plugin.js', import.meta.url), 'utf8')

const stubSdk = `
export const atom = v => { let x = v; return { get: () => x, set: n => { x = n } } }
export const Badge='Badge', cn=(...a)=>a.filter(Boolean).join(' '), Codicon='Codicon',
  COMPOSER_AREAS={}, EmptyState='EmptyState', PANES_AREA='panes', PanelListRow='PanelListRow',
  PanelPill='PanelPill', PanelSectionLabel='PanelSectionLabel', ROUTES_AREA='routes',
  ScrollArea='ScrollArea', StatusDot='StatusDot',
  TRANSCRIPT_DIRECTIVE_AREA='transcript.directives', Button='button'
// A faithful door mutation: the real hook reports isPending, awaits the POST and
// then runs onSuccess — the receipt is written by onSuccess, never by the click.
export const useMutation = opts => { globalThis.__mut = opts
  return { isPending: false, mutate: async a => {
    const out = await opts.mutationFn(a)
    if (opts.onSuccess) await opts.onSuccess(out, a)
    return out
  } } }
export const useQueryClient = () => ({ invalidateQueries: k => { globalThis.__invalidated.push(k && k.queryKey) } })
export const useQuery = q => ({ data: (q && q.queryKey && q.queryKey[1] === 'run')
  ? globalThis.__detail : null, error: null, isPending: false, isFetching: false })
export const useValue = a => (a && typeof a.get === 'function' ? a.get() : null)
export const host = {
  state: { focusedSessionId: atom(''), focusedStoredSessionId: atom('') },
  navigate: p => { globalThis.__calls.push(['navigate', p]) },
  notify: n => { globalThis.__notifs.push(n) },
  composer: { submit: () => true, insertText: () => Promise.resolve(true) },
  openSession: async () => {}
}
`
// Fixture-grade React: hook cells keyed by (mount epoch, call index), effects
// run on mount and on dep change only — so a re-render (the receipt replacing
// the options) keeps the mount's state and can be observed.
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
const tmp = mkdtempSync(join(tmpdir(), 'wf-card-door-'))
let mod
try {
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
  mod = await import(pathToFileURL(modPath).href)
} finally {
  rmSync(tmp, { recursive: true, force: true })
}
mod.default.register({ rest: async (path, opts = {}) => {
  globalThis.__posts.push({ path, body: opts.body })
  return { ok: true, at: '2026-12-05T19:31:00+00:00' }
}, register: () => {} })
const { graphDoorRun, GateModal, gateAskSignature, liveHeldGate } = mod

globalThis.__posts = []
globalThis.__invalidated = []
globalThis.__notifs = []
globalThis.__calls = []
globalThis.__effects = []
globalThis.__detail = null
globalThis.__m = { gen: 0, i: 0, map: new Map() }

// demo-hold/sign, the frame-20 gate: three choices, a context, and the declared
// requester the fixture seeds ('isolated review workflow').
const GATE = {
  id: 'sign',
  question: 'Sign off the batch for release?',
  options: ['approve', 'request-changes', 'defer'],
  context: 'Round 11 reskin proof fleet. One click answers; the runner resumes on its own.',
  requester: 'isolated review workflow'
}
const AMENDED = {
  id: 'sign',
  question: 'Sign off the AMENDED batch instead?',
  options: ['approve', 'return-for-edits', 'reject'],
  context: 'The lanes were re-cut; this hold replaces the first sign-off.',
  requester: 'isolated review workflow'
}
const DETAIL = { id: 'demo-hold', status: 'held', owner: { session_id: 'chat:demo-hold-owner' },
  graph_revision: '0:d1ae4d8307a60476', events: [], gate: GATE, held_gate: GATE,
  nodes: { sign: { type: 'gate', status: 'pending' } },
  graph: { nodes: [{ id: 'sign', type: 'gate', question: GATE.question, options: GATE.options, context: GATE.context }] } }
const amendedDetail = (over = {}) => ({ ...DETAIL, ...over,
  gate: AMENDED, held_gate: AMENDED,
  graph: { nodes: [{ id: 'sign', type: 'gate', question: AMENDED.question, options: AMENDED.options, context: AMENDED.context }] } })

const remount = () => { globalThis.__m.gen += 1; globalThis.__m.i = 0 }
// GateModal is a thin keyed wrapper; resolve it to the door's own element so
// the tree below is the dialog the operator would see.
const renderDoor = props => {
  globalThis.__m.i = 0
  globalThis.__effects = []
  let n = GateModal(props)
  while (n && typeof n.type === 'function') n = n.type(n.props)
  return n
}
const flush = () => { const q = globalThis.__effects; globalThis.__effects = []; q.forEach(f => f()) }
const textOf = node => {
  if (node == null || typeof node === 'boolean') return ''
  if (typeof node === 'string') return node
  if (Array.isArray(node)) return node.map(textOf).join(' ')
  if (node && typeof node.type === 'function') return textOf(node.type(node.props))
  return textOf(node.props && node.props.children)
}
// Flat walk that also looks INSIDE component elements (they are plain functions
// here), but visits the element itself first.
const walk = (node, out = []) => {
  if (node == null || typeof node === 'boolean' || typeof node === 'string') return out
  if (Array.isArray(node)) { node.forEach(n => walk(n, out)); return out }
  if (typeof node.type === 'function') { walk(node.type(node.props), out); return out }
  out.push(node)
  if (node.props) walk(node.props.children, out)
  return out
}
const optionButtons = tree => walk(tree).filter(n => n.type === 'button' && n.props && 'data-gate-opt' in n.props)
const optionIds = tree => optionButtons(tree).map(n => n.props['data-gate-opt'])
const optionLabel = tree => opt => {
  const b = optionButtons(tree).find(n => n.props['data-gate-opt'] === opt)
  return b && textOf(b)
}
const staleNotice = tree => walk(tree).find(n => n.props && n.props['data-gate-stale'])
const receipts = tree => walk(tree).filter(n => n.props && 'data-gate-receipt' in n.props)
const openDoor = (detail, asked, extra = {}) => {
  globalThis.__detail = detail
  return renderDoor({ run: graphDoorRun(detail, asked), onClose: () => {}, ...extra })
}
const askedFor = (gate, revision = null) => ({ runId: 'demo-hold', gate, revision })

// -- A. the card's fallback requests the DOOR with the gate's frozen identity --
{
  const grab = name => {
    const i = src.indexOf(`function ${name}(`)
    assert.ok(i >= 0, `missing ${name}`)
    let depth = 0, j = src.indexOf(') {', i) + 2
    for (; j < src.length; j++) if (src[j] === '{') depth++; else if (src[j] === '}' && --depth === 0) break
    return src.slice(i, j + 1)
  }
  const asks = []
  const sets = []
  const jsx = (type, props, key) => ({ type, props: props || {}, key })
  const jsxs = jsx
  const box = (className, ...kids) => jsx('div', { className, children: kids.length === 1 ? kids[0] : kids })
  const walkC = node => Array.isArray(node) ? node.flatMap(walkC)
    : node && typeof node === 'object'
      ? typeof node.type === 'function' ? walkC(node.type(node.props))
        : [node, ...Object.values(node.props || {}).flatMap(walkC)]
      : []
  // The card's pure dependencies, instantiated exactly as the card reads them.
  const constGrab = name => {
    const i = src.indexOf(`const ${name} =`)
    assert.ok(i >= 0, `missing const ${name}`)
    const rest = src.slice(i + 1)
    const nx = Math.min(...['\nconst ', '\nfunction ', '\n\n'].map(p => { const j = rest.indexOf(p); return j < 0 ? rest.length : j }))
    return src.slice(i, i + 1 + nx)
  }
  const fan = new Function(`${grab('fanItems')}\n${grab('itemLabel')}\n${grab('renderGoal')}\n${constGrab('fanCounts')}; return { fanItems, fanCounts }`)()
  const fanSummary = new Function(`${constGrab('fanCounts')}\n${constGrab('fanSummary')}; return fanSummary`)()
  const fanCardCounts = new Function(`${constGrab('fanCardCounts')}; return fanCardCounts`)()
  const hasRecordedActivity = new Function(`${constGrab('hasRecordedActivity')}; return hasRecordedActivity`)()
  const { NodeCard } = new Function(
    'jsx', 'jsxs', 'box', 'cn', 'Dot', 'Codicon', 'Vitals', 'GateActions', 'useTick',
    'fanItems', 'fanCounts', 'fanSummary', 'statusLabel', 'fmtDur',
    '$selNode', '$askGate', 'CARD_W', 'NODE_TONE', 'cardMotion', 'activityOf', 'HELD_GLYPH',
    'fanCardCounts', 'hasRecordedActivity',
    `${grab('modelOf')}\n${grab('modelChip')}\n${grab('NodeCard')}\nreturn { NodeCard }`
  )(jsx, jsxs, box, (...a) => a.filter(Boolean).join(' '), 'Dot', 'Codicon', 'Vitals', 'GateActions',
    () => {}, fan.fanItems, fan.fanCounts, fanSummary, s => s || 'unknown',
    ms => (ms ? `${Math.round(ms / 1000)}s` : ''), { set: v => sets.push(v) },
    { set: v => asks.push(v) }, 168,
    Object.fromEntries(['pending', 'running', 'held', 'done', 'failed', 'stopped', 'skipped'].map(s =>
      [s, { color: s, borderColor: s, shadow: null, shadowHover: null, calm: false, ui: 'muted' }])),
    () => ({ cls: '', delay: undefined }), m => ({ idle: null, ts: undefined, m }), '◇',
    fanCardCounts, hasRecordedActivity)
  const cardProps = { runId: 'demo-hold', selected: false, owner: {}, events: [], answered: null,
    def: { id: 'sign', type: 'gate', question: GATE.question, options: GATE.options, context: GATE.context },
    st: { status: 'pending' }, gate: GATE }
  const card = NodeCard(cardProps)
  const ctl = walkC(card).find(n => n.type === 'button' && n.props['data-gate-detail'])
  assert.ok(ctl, '(A) the non-fitting hold renders the Answer-in-detail control')
  ctl.props.onClick()
  assert.deepEqual(sets, [], '(A) the control does not land on node selection')
  assert.deepEqual(asks, [{ runId: 'demo-hold', gate: GATE, revision: null }],
    '(A) the control asks the record root for the door, carrying the frozen gate verbatim (no revision to freeze)')
  asks.length = 0
  const fencedCard = walkC(NodeCard({ ...cardProps, revision: '0:d1ae4d8307a60476' }))
    .find(n => n.type === 'button' && n.props['data-gate-detail'])
  fencedCard.props.onClick()
  assert.equal(asks[0].revision, '0:d1ae4d8307a60476',
    '(A) the request is fenced to the revision the card drew the gate at')
}

// -- B. graphDoorRun: identity, the FENCE, and the run guard -------------------
{
  const asked = { runId: 'demo-hold', gate: GATE, revision: '0:d1ae4d8307a60476' }
  const run = graphDoorRun(DETAIL, asked)
  assert.ok(run, '(B) a matching request resolves to a door run')
  assert.equal(run.id, 'demo-hold', "(B) the door run is the card's run")
  assert.equal(run.held_gate, GATE, '(B) the gate object rides verbatim (no re-derivation)')
  assert.equal(run.held_gate.requester, 'isolated review workflow', '(B) the declared requester survives')
  assert.deepEqual(run.held_gate.options, ['approve', 'request-changes', 'defer'], '(B) every option survives')
  assert.equal(run.graph_revision, '0:d1ae4d8307a60476',
    '(B) the revision is the one the request was MADE at')
  // The defect this pins: a detail that has already moved to a new revision must
  // never be stamped onto the frozen gate.
  const moved = { ...DETAIL, graph_revision: '1:c5c544f7e25daa2a' }
  assert.equal(graphDoorRun(moved, asked).graph_revision, '0:d1ae4d8307a60476',
    '(B) a refreshed detail cannot graft its revision onto the frozen gate bytes')
  assert.equal(graphDoorRun(DETAIL, { runId: 'demo-hold', gate: GATE }).graph_revision, null,
    '(B) a request without a revision binds on the gate signature, not on the latest read')
  // The fleet row's own run shape for this gate — same id + gate + revision.
  const fleetRow = { id: 'demo-hold', held_gate: GATE, graph_revision: '0:d1ae4d8307a60476', owner: DETAIL.owner }
  assert.equal(JSON.stringify([run.id, run.held_gate, run.graph_revision]),
    JSON.stringify([fleetRow.id, fleetRow.held_gate, fleetRow.graph_revision]),
    '(B) the record door and the fleet door share one gate identity and revision key')
  assert.equal(graphDoorRun(DETAIL, { runId: 'demo-other', gate: GATE }), null,
    '(B) a request naming another run opens nothing')
  assert.equal(graphDoorRun(DETAIL, null), null, '(B) no request, no door')
  assert.equal(graphDoorRun(DETAIL, { runId: 'demo-hold', gate: {} }), null,
    '(B) a request with no gate id opens nothing')
  // The fence's two primitives, directly.
  assert.equal(liveHeldGate(DETAIL, 'sign'), GATE, '(B) the live held gate resolves by id')
  assert.equal(liveHeldGate(DETAIL, 'merge'), null, '(B) another id is not the live hold')
  assert.equal(liveHeldGate({ ...DETAIL, held_gate: undefined, gate: undefined }, 'sign'), null,
    '(B) a detail with no held gate resolves to no live hold (the def is not a hold)')
  assert.equal(gateAskSignature(GATE), gateAskSignature({ ...GATE, requester: 'someone else' }),
    '(B) the requester is attribution, not part of the decision')
  assert.notEqual(gateAskSignature(GATE), gateAskSignature(AMENDED),
    '(B) a changed question/options/context is a different decision')
}

// -- C. the door over that projection: question, requester, every option ------
{
  remount()
  const tree = openDoor(DETAIL, askedFor(GATE, '0:d1ae4d8307a60476'))
  flush()
  assert.equal(tree.props.role, 'dialog', '(C) the destination is a dialog')
  assert.equal(tree.props['aria-modal'], true, '(C) it is modal — the list/graph behind is scrimmed')
  const text = textOf(tree)
  assert.ok(text.includes(GATE.question), "(C) the question is the door's own text")
  assert.ok(text.includes('asked by isolated review workflow'), '(C) the requester is named')
  assert.ok(text.includes('run demo-hold · gate sign'), '(C) the identity line names run + gate')
  assert.ok(text.includes('Context'), '(C) the context fold exists when the gate carries context')
  assert.deepEqual(optionIds(tree), ['approve', 'request-changes', 'defer'],
    '(C) all three declared options render, in declaration order')
  assert.equal(optionLabel(tree)('approve'), 'Approve', '(C) labels are sentence-case words')
  assert.equal(optionLabel(tree)('request-changes'), 'Request changes', '(C) hyphens become words')
  assert.equal(optionLabel(tree)('defer'), 'Defer', '(C) the third option is answerable too')
  assert.equal(staleNotice(tree), undefined, '(C) an in-step door is not stale')
}

// -- D. POINTER: every choice answers through the one door, with a receipt ----
for (const choice of ['approve', 'request-changes', 'defer']) {
  remount()
  globalThis.__posts.length = 0
  globalThis.__invalidated.length = 0
  const props = { run: graphDoorRun(DETAIL, askedFor(GATE, '0:d1ae4d8307a60476')), onClose: () => {} }
  globalThis.__detail = DETAIL
  const label = choice === 'request-changes' ? 'Request changes' : choice[0].toUpperCase() + choice.slice(1)
  const held = renderDoor(props)
  flush()
  const btn = optionButtons(held).find(n => n.props['data-gate-opt'] === choice)
  assert.ok(btn, `(D) ${choice}: the option is a real button`)
  btn.props.onClick()
  await new Promise(r => setTimeout(r, 0))
  assert.equal(globalThis.__posts.length, 1, `(D) ${choice}: exactly one answer POST`)
  assert.equal(globalThis.__posts[0].path, '/runs/demo-hold/gate', `(D) ${choice}: the door's answer route`)
  assert.deepEqual(globalThis.__posts[0].body, { gate_id: 'sign', answer: choice },
    `(D) ${choice}: the POST carries THIS gate and THIS choice`)
  assert.deepEqual(globalThis.__invalidated[0], ['hermes-workflows'],
    `(D) ${choice}: the census is invalidated so the hold drops`)
  const answered = renderDoor(props)
  const rec = receipts(answered)[0]
  assert.ok(rec, `(D) ${choice}: the door keeps its receipt in place`)
  assert.equal(rec.props.tabIndex, -1, `(D) ${choice}: the receipt is a focus stop target`)
  assert.equal(rec.props['data-gate-receipt'], 'sign', `(D) ${choice}: the receipt names the gate`)
  const after = textOf(answered)
  assert.ok(after.includes('✓ Answered'), `(D) ${choice}: the badge flips to Answered`)
  assert.ok(after.includes(label), `(D) ${choice}: the receipt names the recorded choice`)
  assert.ok(!/2026-12-05T19:31:00/.test(after), `(D) ${choice}: the raw ISO stamp never reaches a text node`)
  assert.ok(globalThis.__notifs.some(n => String(n.message).includes(`Answer saved · ${label}`)),
    `(D) ${choice}: the saved notice names the choice in door words, not the raw id`)
}

// -- E. KEYBOARD: 1–9 by declaration order, Esc closes, Tab stays inside ------
{
  remount()
  let closed = 0
  const tree = openDoor(DETAIL, askedFor(GATE, '0:d1ae4d8307a60476'), { onClose: () => { closed += 1 } })
  const keydown = tree.props.onKeyDown
  assert.equal(typeof keydown, 'function', '(E) the door owns a scoped keydown (no global listener)')
  const clicked = []
  const opts = optionIds(tree).map(id => ({ disabled: false, click: () => clicked.push(id) }))
  const focusables = [
    { id: 'close', focus: () => clicked.push('focus:close') }, ...opts]
  const root = { querySelectorAll: sel => sel === '[data-gate-opt]' ? opts
    : sel === 'button:not(:disabled), [tabindex="0"]' ? focusables : [] }
  keydown({ key: '2', currentTarget: root, preventDefault: () => {}, stopPropagation: () => {} })
  assert.deepEqual(clicked, ['request-changes'],
    '(E) pressing 2 answers the SECOND declared option (request-changes), not a reordered one')
  clicked.length = 0
  keydown({ key: '3', currentTarget: root, preventDefault: () => {}, stopPropagation: () => {} })
  assert.deepEqual(clicked, ['defer'], '(E) pressing 3 answers defer')
  clicked.length = 0
  keydown({ key: '4', currentTarget: root, preventDefault: () => {}, stopPropagation: () => {} })
  assert.deepEqual(clicked, [], '(E) a key beyond the option set answers nothing (never the last one)')
  keydown({ key: 'Escape', currentTarget: root, preventDefault: () => {}, stopPropagation: () => {} })
  assert.equal(closed, 1, '(E) Esc closes the door')
  clicked.length = 0
  keydown({ key: 'Tab', target: focusables[focusables.length - 1], currentTarget: root,
    preventDefault: () => {}, stopPropagation: () => {} })
  assert.deepEqual(clicked, ['focus:close'], '(E) Tab from the last control wraps to the first (trap)')
}

// -- F. the record root mounts this door on the request ----------------------
{
  const i = src.indexOf('function RecordSurface({ detail }) {')
  assert.ok(i >= 0, '(F) RecordSurface exists')
  const record = src.slice(i, src.indexOf('\nfunction useWidthTier', i))
  assert.ok(record.includes('const asked = useValue($askGate)'),
    "(F) the record root reads the card's door request")
  assert.ok(record.includes('const doorRun = graphDoorRun(detail, asked)'),
    '(F) the request is wrapped by the ONE projection helper')
  assert.ok(record.includes('jsx(GateModal, { run: doorRun, onClose: () => $askGate.set(null) }'),
    '(F) the record root mounts THE door on the request and clears it on close')
  assert.ok(record.indexOf('doorRun = graphDoorRun') < record.indexOf('jsx(GateModal, { run: doorRun'),
    '(F) the door is mounted after its projection is resolved')
}

// -- G. THE FENCE: an unchanged poll answers; every change retires the options -
{
  // G1 unchanged poll: a fresh but byte-identical detail read keeps the door
  // answerable, and the click still posts exactly once.
  remount()
  globalThis.__posts.length = 0
  globalThis.__detail = DETAIL
  let tree = renderDoor({ run: graphDoorRun(DETAIL, askedFor(GATE, '0:d1ae4d8307a60476')), onClose: () => {} })
  flush()
  globalThis.__detail = JSON.parse(JSON.stringify(DETAIL))   // the poll's new object, same bytes
  tree = renderDoor({ run: graphDoorRun(DETAIL, askedFor(GATE, '0:d1ae4d8307a60476')), onClose: () => {} })
  assert.equal(staleNotice(tree), undefined, '(G1) an unchanged poll does not invalidate the door')
  assert.deepEqual(optionIds(tree), ['approve', 'request-changes', 'defer'],
    '(G1) the same three options are still offered')
  const stillThere = optionButtons(tree).find(n => n.props['data-gate-opt'] === 'approve')
  stillThere.props.onClick()
  await new Promise(r => setTimeout(r, 0))
  assert.equal(globalThis.__posts.length, 1, '(G1) the unchanged poll still answers exactly once')
}

{
  // G2 same-id AMENDMENT on a read model without a revision (signature fence):
  // the amended gate keeps its id, so only the definition signature can tell the
  // door it is answering a question the operator never read.
  remount()
  globalThis.__posts.length = 0
  globalThis.__detail = DETAIL
  const asked = askedFor(GATE, null)
  const run = graphDoorRun(DETAIL, asked)
  renderDoor({ run, onClose: () => {} })
  flush()
  globalThis.__detail = amendedDetail()
  // The recall panel behind the door re-labels the card AMENDED; the door must
  // NOT inherit the new question or keep offering the old choices.
  const staleTree = renderDoor({ run, onClose: () => {} })
  assert.deepEqual(optionIds(staleTree), [],
    '(G2) a same-id amendment retires every answer option (no stale choice is clickable)')
  const notice = staleNotice(staleTree)
  assert.ok(notice, '(G2) the door says it is stale instead of silently re-targeting')
  assert.ok(textOf(notice).includes('changed while this door was open'),
    '(G2) the notice states the change and that nothing was sent')
  assert.ok(notice.props.role === 'status', '(G2) the notice is announced, not a silent blank')
  assert.ok(/Nothing was sent/.test(textOf(staleTree)), '(G2) the door states nothing was sent')
  assert.ok(textOf(staleTree).includes(GATE.question),
    '(G2) the door still shows the QUESTION the operator opened (never the amended one)')
  assert.ok(!textOf(staleTree).includes(AMENDED.question),
    '(G2) the amended question is never presented under this door')
  assert.ok(textOf(staleTree).includes('Gate changed'), '(G2) the badge names the state')
  assert.equal(globalThis.__posts.length, 0, '(G2) an amended gate posts nothing')
  // Re-open from the refreshed card: the fresh request binds the amended gate…
  const reopened = (() => {
    const fresh = amendedDetail()
    globalThis.__detail = fresh
    return renderDoor({ run: graphDoorRun(fresh, askedFor(AMENDED, null)), onClose: () => {} })
  })()
  assert.deepEqual(optionIds(reopened), ['approve', 'return-for-edits', 'reject'],
    '(G2b) re-opening from the refreshed card offers the amended options')
  assert.ok(textOf(reopened).includes(AMENDED.question),
    '(G2b) and shows the amended question the operator is answering')
  globalThis.__posts.length = 0
  optionButtons(reopened).find(n => n.props['data-gate-opt'] === 'return-for-edits').props.onClick()
  await new Promise(r => setTimeout(r, 0))
  assert.deepEqual(globalThis.__posts.map(p => p.body),
    [{ gate_id: 'sign', answer: 'return-for-edits' }],
    '(G2b) the amended gate answers its own option, once')
}

{
  // G3 a revision move alone (identical gate bytes) still invalidates: the graph
  // the answer rides was replaced under the door.
  remount()
  globalThis.__posts.length = 0
  const asked = askedFor(GATE, '0:d1ae4d8307a60476')
  globalThis.__detail = DETAIL
  const run = graphDoorRun(DETAIL, asked)
  renderDoor({ run, onClose: () => {} })
  flush()
  globalThis.__detail = { ...DETAIL, graph_revision: '1:c5c544f7e25daa2a' }
  const tree = renderDoor({ run, onClose: () => {} })
  assert.deepEqual(optionIds(tree), [], '(G3) a moved graph revision retires the options')
  assert.ok(staleNotice(tree), '(G3) the revision move is stated')
  assert.equal(globalThis.__posts.length, 0, '(G3) a moved revision posts nothing')
}

{
  // G4 the hold is removed (nothing answered): no gate to answer.
  remount()
  globalThis.__posts.length = 0
  globalThis.__detail = DETAIL
  const run = graphDoorRun(DETAIL, askedFor(GATE, '0:d1ae4d8307a60476'))
  renderDoor({ run, onClose: () => {} })
  flush()
  globalThis.__detail = { ...DETAIL, held_gate: undefined, gate: undefined, status: 'running' }
  const tree = renderDoor({ run, onClose: () => {} })
  assert.deepEqual(optionIds(tree), [], '(G4) a removed hold offers no options')
  assert.ok(/no longer held/.test(textOf(tree)), '(G4) the door says the hold is gone')
  assert.equal(globalThis.__posts.length, 0, '(G4) a removed hold posts nothing')
}

{
  // G5 answered elsewhere while the door stood: the receipt wins, options retire,
  // and nothing is re-posted (a settled gate is never re-answered from here).
  remount()
  globalThis.__posts.length = 0
  globalThis.__detail = DETAIL
  const run = graphDoorRun(DETAIL, askedFor(GATE, '0:d1ae4d8307a60476'))
  renderDoor({ run, onClose: () => {} })
  flush()
  globalThis.__detail = { ...DETAIL, held_gate: undefined, gate: {}, status: 'running',
    gates: { sign: { answer: 'request-changes', at: '2026-12-05T19:31:00+00:00' } },
    nodes: { sign: { type: 'gate', status: 'done', output: { answer: 'request-changes', at: '2026-12-05T19:31:00+00:00' } } } }
  const tree = renderDoor({ run, onClose: () => {} })
  assert.deepEqual(optionIds(tree), [], '(G5) a settled gate offers no second answer')
  assert.ok(textOf(tree).includes('✓ Answered'), '(G5) the settled gate shows the durable receipt')
  assert.ok(textOf(tree).includes('Request changes'), '(G5) the receipt names the recorded choice')
  globalThis.__detail.nodes = DETAIL.nodes
  assert.ok(textOf(renderDoor({ run, onClose: () => {} })).includes('Request changes'),
    '(G5) committed receipt visible before consumption')
  globalThis.__detail.graph_revision = '1:amended'
  assert.ok(staleNotice(renderDoor({ run, onClose: () => {} })), '(G5) refuse another revision’s receipt')
  assert.equal(globalThis.__posts.length, 0, '(G5) a settled gate is never re-posted from the door')
}

{
  // G6 the fleet row's door (no run detail read — the census read carries no id)
  // stays answerable: that surface re-resolves the live row on every census.
  remount()
  globalThis.__posts.length = 0
  globalThis.__detail = { runs: [{ id: 'demo-hold', held_gate: GATE }], loaded: 1, total: 1 }
  const rowRun = { id: 'demo-hold', status: 'held', held_gate: GATE, graph_revision: '0:d1ae4d8307a60476' }
  const tree = renderDoor({ run: rowRun, onClose: () => {} })
  flush()
  assert.deepEqual(optionIds(tree), ['approve', 'request-changes', 'defer'],
    '(G6) without a run detail there is nothing to fence against; the row stays answerable')
  assert.equal(staleNotice(tree), undefined, '(G6) and the row door is not marked stale')
}

console.log('ALL PASS: a non-fitting held gate routes to the real answer door with its gate identity preserved, the door is fenced to the revision it opened at, and an amended/removed/settled gate retires its options with no POST')
