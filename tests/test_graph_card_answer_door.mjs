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
// The law this file pins:
//   A  the card's fallback WRITES the answer-door request — the run id and the
//      gate's frozen projection (id, question, every option, context and the
//      declared requester) — and no longer lands on node selection.
//   B  the record route wraps that request with `graphDoorRun`: null for any
//      other run (a door never opens over a record it does not name), and the
//      gate's fields carried verbatim, so the gate identity AND gateReceiptKey's
//      revision (graph:… or the gate signature) are the fleet row's own.
//   C  GateModal over that projection is a real door: role=dialog, the question,
//      'asked by <requester>', every declared option as a labelled button.
//   D  POINTER: choosing each declared option (approve, request-changes, defer)
//      POSTs {gate_id, answer} to /runs/demo-hold/gate and renders the receipt
//      (chosen label + recorded time) with the badge at ✓ Answered.
//   E  KEYBOARD: 1–9 answer by declaration order inside the door, Esc closes,
//      Tab stays trapped inside the door.
//   F  the record root mounts this door on the request and clears it on close —
//      the wiring, read at the source that owns it (the door component and the
//      card are exercised above; this is the mount line, not a second copy).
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
const { graphDoorRun, GateModal } = mod

globalThis.__posts = []
globalThis.__invalidated = []
globalThis.__notifs = []
globalThis.__calls = []
globalThis.__effects = []
globalThis.__detail = null
globalThis.__m = { gen: 0, i: 0, map: new Map() }

const AT = '2026-12-05T19:31:00+00:00'
// demo-hold/sign, the frame-20 gate: three choices, a context, and the declared
// requester the fixture seeds ('isolated review workflow').
const GATE = {
  id: 'sign',
  question: 'Sign off the batch for release?',
  options: ['approve', 'request-changes', 'defer'],
  context: 'Round 11 reskin proof fleet. One click answers; the runner resumes on its own.',
  requester: 'isolated review workflow'
}
const DETAIL = { id: 'demo-hold', owner: { session_id: 'chat:demo-hold-owner' },
  graph_revision: 'grev-frame20', events: [], gate: GATE, held_gate: GATE, nodes: {}, graph: { nodes: [] } }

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
  const card = NodeCard({ runId: 'demo-hold', selected: false, owner: {}, events: [], answered: null,
    def: { id: 'sign', type: 'gate', question: GATE.question, options: GATE.options, context: GATE.context },
    st: { status: 'pending' }, gate: GATE })
  const ctl = walkC(card).find(n => n.type === 'button' && n.props['data-gate-detail'])
  assert.ok(ctl, '(A) the non-fitting hold renders the Answer-in-detail control')
  ctl.props.onClick()
  assert.deepEqual(sets, [], '(A) the control does not land on node selection')
  assert.deepEqual(asks, [{ runId: 'demo-hold', gate: GATE }],
    '(A) the control asks the record root for the door, carrying the frozen gate verbatim')
}

// -- B. graphDoorRun: identity, revision survival, and the run guard ----------
{
  const asked = { runId: 'demo-hold', gate: GATE }
  const run = graphDoorRun(DETAIL, asked)
  assert.ok(run, '(B) a matching request resolves to a door run')
  assert.equal(run.id, 'demo-hold', '(B) the door run is the card\'s run')
  assert.equal(run.held_gate, GATE, '(B) the gate object rides verbatim (no re-derivation)')
  assert.equal(run.held_gate.requester, 'isolated review workflow', '(B) the declared requester survives')
  assert.deepEqual(run.held_gate.options, ['approve', 'request-changes', 'defer'], '(B) every option survives')
  assert.equal(run.graph_revision, 'grev-frame20', '(B) the graph revision rides through (receipt key scope)')
  // The fleet row's own run shape for this gate — same id + gate + revision.
  const fleetRow = { id: 'demo-hold', held_gate: GATE, graph_revision: 'grev-frame20', owner: DETAIL.owner }
  assert.equal(JSON.stringify([run.id, run.held_gate, run.graph_revision]),
    JSON.stringify([fleetRow.id, fleetRow.held_gate, fleetRow.graph_revision]),
    '(B) the record door and the fleet door share one gate identity and revision key')
  assert.equal(graphDoorRun(DETAIL, { runId: 'demo-other', gate: GATE }), null,
    '(B) a request naming another run opens nothing')
  assert.equal(graphDoorRun(DETAIL, null), null, '(B) no request, no door')
  assert.equal(graphDoorRun(DETAIL, { runId: 'demo-hold', gate: {} }), null,
    '(B) a request with no gate id opens nothing')
}

// -- C. the door over that projection: question, requester, every option ------
{
  remount()
  globalThis.__detail = DETAIL
  const tree = renderDoor({ run: graphDoorRun(DETAIL, { runId: 'demo-hold', gate: GATE }), onClose: () => {} })
  flush()
  assert.equal(tree.props.role, 'dialog', '(C) the destination is a dialog')
  assert.equal(tree.props['aria-modal'], true, '(C) it is modal — the list/graph behind is scrimmed')
  const text = textOf(tree)
  assert.ok(text.includes(GATE.question), '(C) the question is the door\'s own text')
  assert.ok(text.includes('asked by isolated review workflow'), '(C) the requester is named')
  assert.ok(text.includes('run demo-hold · gate sign'), '(C) the identity line names run + gate')
  assert.ok(text.includes('Context'), '(C) the context fold exists when the gate carries context')
  assert.deepEqual(optionIds(tree), ['approve', 'request-changes', 'defer'],
    '(C) all three declared options render, in declaration order')
  assert.equal(optionLabel(tree)('approve'), 'Approve', '(C) labels are sentence-case words')
  assert.equal(optionLabel(tree)('request-changes'), 'Request changes', '(C) hyphens become words')
  assert.equal(optionLabel(tree)('defer'), 'Defer', '(C) the third option is answerable too')
}

// -- D. POINTER: every choice answers through the one door, with a receipt ----
for (const choice of ['approve', 'request-changes', 'defer']) {
  remount()
  globalThis.__posts.length = 0
  globalThis.__invalidated.length = 0
  globalThis.__detail = DETAIL
  const props = { run: graphDoorRun(DETAIL, { runId: 'demo-hold', gate: GATE }), onClose: () => {} }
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
  const rec = walk(answered).find(n => n.props && 'data-gate-receipt' in n.props)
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
  globalThis.__detail = DETAIL
  let closed = 0
  const tree = renderDoor({ run: graphDoorRun(DETAIL, { runId: 'demo-hold', gate: GATE }),
    onClose: () => { closed += 1 } })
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
    '(F) the record root reads the card\'s door request')
  assert.ok(record.includes('const doorRun = graphDoorRun(detail, asked)'),
    '(F) the request is wrapped by the ONE projection helper')
  assert.ok(record.includes('jsx(GateModal, { run: doorRun, onClose: () => $askGate.set(null) }'),
    '(F) the record root mounts THE door on the request and clears it on close')
  assert.ok(record.indexOf('doorRun = graphDoorRun') < record.indexOf('jsx(GateModal, { run: doorRun'),
    '(F) the door is mounted after its projection is resolved')
}

console.log('ALL PASS: a non-fitting held gate routes to the real answer door with its gate identity preserved, and every choice answers with a correct receipt')
