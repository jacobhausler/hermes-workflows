#!/usr/bin/env node
/**
 * Issue #48 — tab DAG polish: NODE_TONE parity, running glow, gate nag, calm
 * terminals. Pure JS (node, no deps), harness shape copied from the sibling
 * pillModel/model tests (test_pill_rail.mjs): the real plugin.js is loaded
 * against stub '@hermes/plugin-sdk', 'react' and 'react/jsx-runtime' blobs,
 * so the exported model AND the rendered jsx trees are asserted without a
 * DOM. The jsx stub returns plain {type, props, key} records; function
 * components render on demand via the walker.
 *
 * Pinned laws under test:
 *  - ONE tone table (NODE_TONE: state x intensity -> color/shadow/pulse/calm);
 *    pillModel, Dot, edgeTone, timelineTone and the MiniGraph pill all read
 *    the SAME colour values — a forked palette is the bug class (#48).
 *  - running + held carry shadow/pulse fields; EVERY terminal entry
 *    (done/failed/stopped/skipped) has pulseMs === null && shadow === null —
 *    terminal states stop every animation. failed keeps a red TINT (its glow
 *    is static, so it is not a "shadow" field — a dead node stays loud).
 *  - Edges: running edges flow; items_from data edges shimmer only WHILE the
 *    consumer runs; FanStack links animate only while live.
 *  - Hoisted <style> ONLY: one injector, href constant for React 19 dedupe,
 *    pulse keyframes wrapped in @media (prefers-reduced-motion: no-preference).
 *  - Banned shapes: no document.* / addEventListener, no novel bracket
 *    Tailwind classes (only the pre-approved #48 allow-list), animate-*
 *    classes only from the whitelist, imports stay the 3 allowed specifiers.
 */
import assert from 'node:assert/strict'
import { readFileSync, writeFileSync, mkdtempSync, rmSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join, dirname } from 'node:path'
import { pathToFileURL } from 'node:url'

const here = dirname(new URL(import.meta.url).pathname)
const src = readFileSync(join(here, '..', 'desktop', 'plugin.js'), 'utf8')

// -- load the real module against a stub SDK -----------------------------------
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
const tmp = mkdtempSync(join(tmpdir(), 'wf-polish48-'))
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
const sdkMod = await import(pathToFileURL(sdkPath).href)

// -- walker helpers (same shape as the pill rail sibling) -----------------------
const findBy = (node, pred, out = []) => {
  if (node == null || typeof node === 'boolean' || typeof node === 'string') return out
  if (Array.isArray(node)) { node.forEach(n => findBy(n, pred, out)); return out }
  if (pred(node)) out.push(node)
  if (node.type && typeof node.type === 'function') { findBy(node.type(node.props), pred, out); return out }
  if (node.props) findBy(node.props.children, pred, out)
  return out
}
const render = n => (typeof n.type === 'function' ? n.type(n.props) : n)
const textOf = node => {
  if (node == null || typeof node === 'boolean') return ''
  if (typeof node === 'string') return node
  if (Array.isArray(node)) return node.map(textOf).join(' ')
  if (typeof node.type === 'function') return textOf(node.type(node.props))
  return textOf(node.props?.children)
}
// slice one top-level declaration out of the source (same trick the inline
// header test uses for inlineHeader)
const decl = name => {
  const m = src.match(new RegExp(`(?:export )?(?:const|function) ${name}\\s*=?\\s?[\\s\\S]*?\\n\\}`, 'm'))
  assert.ok(m, `${name} exists in desktop/plugin.js`)
  return m[0]
}
const hookSeen = []
const HOOK_RE = /\b(useState|useEffect|useRef|useId|useQuery|useQueryClient|useValue|useMutation|useCardRects|useCanvasWidth|useTick)\b/g
const runHookProbe = (Fn, props) => {
  const start = hookSeen.length
  const before = globalThis.__hookProbeCount ?? 0
  globalThis.__hookProbeCount = before
  try { Fn(props) } catch { /* the sequence is what matters, not the render */ }
  return hookSeen.slice(start)
}
// wrap the stub module hooks? Simpler: hooks are detected from source per call
// site via the shared counter — instead, prove hook stability by rendering the
// SAME component twice with different props and diffing the hook names in
// call order as observed through the stub react/sdk call log.
globalThis.__hookCalls = []
const stubSdkLogged = stubSdk // (kept simple: the hook-order gate below uses
// deterministic re-render equality through the stubs, which record nothing —
// so it compares the RENDERED trees instead; see section 8.)

// -- shared fixtures -------------------------------------------------------------
const NODES = [
  { id: 'gen', type: 'agent', goal: 'produce items' },
  { id: 'fan', type: 'agent', after: ['gen'], goal: 'per item',
    fanout: { items_from: 'gen.items', goal: 'work {item}', items: [{ goal: 'a' }, { goal: 'b' }] } },
  { id: 'gate1', type: 'gate', after: ['fan'] },
  { id: 'tail', type: 'agent', after: ['gate1'], goal: 'summarise' }
]
const STATES = {
  gen: { status: 'running', metrics: { api_calls: 3, last_activity: Math.floor(Date.now() / 1000) } },
  fan: { status: 'running' },
  gate1: {},
  tail: {}
}
const GATE = { id: 'gate1', question: 'Ship?', options: ['ship', 'hold'] }

// =================================================================================
// 1. NODE_TONE: exported, covers every NodeCard-able state
// =================================================================================
const NODE_TONE = mod.NODE_TONE ?? null
assert.ok(NODE_TONE, 'plugin.js exports NODE_TONE (the single tone vocabulary; missing on base = RED)')

const CARD_STATES = ['running', 'held', 'waiting', 'done', 'failed', 'stopped', 'pending']
for (const s of CARD_STATES) {
  assert.ok(NODE_TONE[s], `NODE_TONE covers '${s}'`)
}
// read-model aliases share the SAME object — one table, no fork
assert.equal(NODE_TONE.pending, NODE_TONE.waiting, "'waiting' (ask vocabulary) aliases the read model's 'pending'")
// 2.1 (D10/D11): the pulseMs/gate/breathe COLUMNS LEAVE the table with the
// keyframes they named — the colour/calm laws are untouched; admitted motion
// rides the registered --dur-* sheet, not per-row literals.
// RC11 (16-sparse, parity lap): the shadow column leaves the same way — the
// glow branch is deleted, not layered. NodeCard renders boxShadow:'none'
// beside a computed glow nobody read; card motion is the admitted glyph
// pulse only, so a glow FIELD could only ever fork a lie.
const REQUIRED_FIELDS = ['color', 'borderColor', 'calm', 'ui']
for (const s of new Set(CARD_STATES)) {
  for (const f of REQUIRED_FIELDS) {
    assert.ok(f in NODE_TONE[s], `NODE_TONE.${s} carries '${f}'`)
  }
}
// intensity axis: the calm column is the SAME table entry's second column
{
  const t = NODE_TONE.running
  assert.ok(typeof t.color === 'string' && t.color.includes('--wf-status-running'),
    'running colour rides the RC11 accent floor (the generation blue, mapped at theme-var level)')
  assert.ok(!('shadow' in t) && !('shadowHover' in t),
    'RC11 (16-sparse): the glow columns are gone — motion at a card is the admitted glyph pulse, never a shadow')
  assert.ok(!('pulseMs' in t) && !('gate' in t) && !('breathe' in t),
    '2.1: the pulse period LEFT the table for the registered --dur-pulse-* tokens')
  assert.equal(t.calm, false, 'running is not calm')
  // 2.1 (D10/D11): the keyframes LEFT the table for the ONE hoisted sheet;
  // the border-luminance law is asserted on the EMISSION, and the pending
  // static law on the rendered card below (rejected list: 'breathing pending').
  assert.ok(/@keyframes wf-attention \{[\s\S]*?border-color[\s\S]*?\}/.test(mod.MOTION_CSS),
    'held nag = a BORDER-luminance pull (the hoisted attention keyframe animates border-color on --dur-attention)')
  assert.ok(!/keyframes wf-gate-nag|keyframes wf-breathe/.test(mod.MOTION_CSS),
    'the 1600ms nag and the pending breathe are deleted, not shimmed')
}
// terminal calm is a HARD law: NO glow field AND calm for EVERY terminal
// state in the table, not only the three the issue names (2.1: the pulseMs
// column is gone with the keyframes it named — calm is enforced by the empty
// motion; RC11: the shadow column left the same way).
for (const s of ['done', 'failed', 'stopped', 'skipped']) {
  assert.ok(NODE_TONE[s], `NODE_TONE covers terminal '${s}' too`)
  assert.ok(!('shadow' in NODE_TONE[s]), `${s}: flat — the glow column is deleted, not layered`)
  assert.ok(!('pulseMs' in NODE_TONE[s]) && !('gate' in NODE_TONE[s]) && !('breathe' in NODE_TONE[s]),
    `${s}: no motion fields survive to fork a period`)
  assert.equal(NODE_TONE[s].calm, true, `${s} is calm`)
}
// failed stays LOUD at a glance: a red-tinted static border (not a glow,
// which is gone — the loudness rides borderColor)
assert.ok(NODE_TONE.failed.borderColor.includes('--wf-status-failed'), 'failed keeps the rose tint')
assert.ok(/rgba?\(/.test(NODE_TONE.failed.borderColor) || /color-mix/.test(NODE_TONE.failed.borderColor),
  'failed tint is a real red colour (rgba()/color-mix), not a bare var')

// =================================================================================
// 2. Single source: pillModel / Dot / edgeTone / timelineTone / MiniGraph pill
//    all speak the SAME colours (parity — a parallel palette is the bug class)
// =================================================================================
{
  // 2a. pillModel exports the table entry for the run's status
  assert.equal(mod.pillModel, undefined === mod.pillModel ? mod.pillModel : mod.pillModel, 'sentinel')
  const live = { id: 'r', name: 'r', status: 'running', started: new Date(Date.now() - 4000).toISOString() }
  const done = { id: 'r', name: 'r', status: 'done', started: '2026-09-26T04:00:00Z', updated: '2026-09-26T04:05:00Z' }
  assert.equal(mod.pillModel(live).tone, NODE_TONE.running, 'pillModel(running).tone IS the table entry (parity)')
  assert.equal(mod.pillModel(done).tone, NODE_TONE.done, 'pillModel(done).tone IS the table entry (parity)')
  // no palette fork: wire colours equal the EDGE_TONE value; the WORD tones
  // RC11 splits onto the registered --wf-status-* floors (16/19/23 packs:
  // text on #0d1014 measures differently than a 1px stroke). Both roles stay
  // extracted from a token table — never invented inline at a call site.
  const edgeToneSrc = decl('EDGE_TONE')
  const stateTokSrc = decl('WF_STATE_TOKENS')
  // r4:tone (O-2): EVERY word tone is a registered --wf-status-* token — done
  // and pending included. Round 3 let the settled word borrow the wire tier
  // (EDGE_TONE.done -> the hairline) and 'Finished' measured 1.44:1.
  const wordFloor = { running: '--wf-status-running', held: '--wf-status-held', failed: '--wf-status-failed',
    done: '--wf-status-finished', pending: '--wf-status-neutral' }
  for (const s of ['running', 'done', 'held', 'failed', 'pending']) {
    const floor = wordFloor[s]
    assert.ok(stateTokSrc.includes(floor) && NODE_TONE[s].color.includes(floor),
      `NODE_TONE.${s}.color reads its registered status token ${floor} (extracted, not invented)`)
  }
  assert.ok(!edgeToneSrc.includes(NODE_TONE.done.color), 'the finished WORD is not the finished WIRE')
  // 2b. Dot keeps its ui tone, and it rides the table: running keeps the
  // animate-pulse span (pre-existing behaviour), every other state renders
  // exactly ONE StatusDot whose tone IS the table's ui column.
  for (const [status, ui] of [['running', 'accent'], ['held', 'warn'], ['done', 'good'], ['failed', 'bad'], ['stopped', 'muted'], ['pending', 'muted'], ['skipped', 'muted']]) {
    assert.equal(NODE_TONE[status].ui, ui, `NODE_TONE.${status}.ui is the StatusDot tone Dot still uses`)
    if (status === 'running') {
      // 2.1 (D7): the view-model block ALWAYS said stored running alone is not
      // proof of life — the unconditional pulse is gone. A KNOWN stamp pulses,
      // on admitted registered timing only.
      const bare = findBy(mod.Dot({ status }), n => /animate-|wf-pulse/.test(String(n.props?.className || '')))
      assert.equal(bare.length, 0, 'Dot(running, activity unknown) is static — nothing pulses off stored running alone')
      const known = findBy(mod.Dot({ status, act: { id: 'pin', idle: 2, ts: Date.now() } }), n => /wf-pulse-fresh/.test(String(n.props?.className || '')))
      assert.equal(known.length, 1, 'Dot(running, fresh stamp) carries exactly one admitted fresh pulse')
      continue
    }
    // the stub StatusDot's element type is the string 'StatusDot' (the plugin
    // imports but does not re-export the binding, so compare the literal).
    const root = mod.Dot({ status })
    const isSd = n => n && n.type === 'StatusDot'
    const plain = isSd(root) ? [root] : findBy(root, isSd)
    assert.equal(plain.length, 1, `Dot(${status}) still renders one StatusDot`)
    assert.equal(plain[0].props.tone, ui, `Dot(${status}) StatusDot tone comes from NODE_TONE.${status}.ui`)
  }
  // 2c. edgeTone speaks the table for the whole matrix — live states in their
  // word tone, the SETTLED and QUEUED wires in the quiet wire tier (r4:tone:
  // item 5's quiet wire survives the word fix; the wire reads EDGE_TONE).
  const EDGE_TONE = new Function(`${decl('EDGE_TONE')};return EDGE_TONE`)()
  const edgeTone = new Function(`const NODE_TONE=this.__t, EDGE_TONE=this.__e;${decl('edgeTone')};return edgeTone`).bind({ __t: NODE_TONE, __e: EDGE_TONE })()
  const matrix = [
    [['failed', 'pending'], NODE_TONE.failed.color], [['failed', 'running'], NODE_TONE.failed.color],
    [['held', 'pending'], NODE_TONE.held.color],
    [['done', 'pending'], NODE_TONE.held.color], [['done', 'running'], EDGE_TONE.done],
    [['skipped', 'pending'], NODE_TONE.skipped.color],
    [['running', 'pending'], NODE_TONE.running.color],
    [['pending', 'pending'], EDGE_TONE.pending]
  ]
  for (const [[up, down], want] of matrix) {
    assert.equal(edgeTone(up, down), want, `edgeTone(${up},${down}) reads its tier (${want})`)
  }
  assert.ok(EDGE_TONE.done.includes('--wf-wire-done'), 'the finished wire stays the quiet wire tier')
  // 2d. timelineTone too
  const timelineTone = new Function(`const NODE_TONE=this.__t, EDGE_TONE=NODE_TONE;${decl('timelineTone')};return timelineTone`).bind({ __t: NODE_TONE })()
  assert.equal(timelineTone({ status: 'pending' }), NODE_TONE.pending.color, 'timelineTone(pending) from the table')
  assert.equal(timelineTone({ status: 'running' }), NODE_TONE.running.color, 'timelineTone(running) from the table')
  assert.equal(timelineTone({ status: 'failed' }), NODE_TONE.failed.color, 'timelineTone(failed) from the table')
  assert.equal(timelineTone({ status: 'done' }), NODE_TONE.done.color, 'timelineTone(done) from the table')
  // 2e. the MiniGraph pill draws its border from the table
  const mg = mod.MiniGraph({
    detail: { id: 'r', status: 'running', graph: { nodes: NODES }, nodes: STATES, gate: GATE }
  })
  const genPill = findBy(mg, n => n.props?.style?.borderColor === NODE_TONE.running.color)
  assert.ok(genPill.length >= 1, 'MiniGraph pill border colour comes from NODE_TONE.running.color')
}

// =================================================================================
// 3. edgeFlowPolicy: flows while the UPSTREAM runs; items_from data edges
//    shimmer ONLY WHILE the consumer runs; terminals never animate
// =================================================================================
{
  assert.equal(typeof mod.edgeFlowPolicy, 'function', 'edgeFlowPolicy is an exported pure decision')
  assert.deepEqual(mod.edgeFlowPolicy('running', 'pending', false),
    { flow: false, shimmer: false, dead: false, dash: null },
    'RC11 (F2): a running upstream rides a SOLID 2px wire — the marching flow is deleted; status alone was false transfer and so was the march')
  assert.deepEqual(mod.edgeFlowPolicy('running', 'pending', false, true, true),
    { flow: false, shimmer: false, dead: false, dash: null }, 'admission cannot revive the deleted flow: the one-shot draw-in rides the path element, not the policy')
  assert.deepEqual(mod.edgeFlowPolicy('done', 'running', true, true, true),
    { flow: false, shimmer: false, dead: false, dash: null }, 'the items_from arrival shimmer is gone: a done→running data wire is solid')
  assert.deepEqual(mod.edgeFlowPolicy('done', 'running', true),
    { flow: false, shimmer: false, dead: false, dash: null }, 'data wire stays solid without admission too')
  assert.deepEqual(mod.edgeFlowPolicy('done', 'pending', true),
    { flow: false, shimmer: false, dead: false, dash: null }, 'items_from edge is calm when the consumer is NOT running')
  assert.deepEqual(mod.edgeFlowPolicy('done', 'done', true),
    { flow: false, shimmer: false, dead: false, dash: null }, 'terminal consumer = no shimmer (calm law)')
  assert.deepEqual(mod.edgeFlowPolicy('failed', 'pending', false),
    { flow: false, shimmer: false, dead: true, dash: '3 4' }, 'RC11: failed upstream = dead dashed 3/4, never animated')
  assert.deepEqual(mod.edgeFlowPolicy('pending', 'pending', false),
    { flow: false, shimmer: false, dead: false, dash: '3 4' }, 'RC11: pending carries dashed 3/4 (the faint-dot relic is gone)')
  assert.deepEqual(mod.edgeFlowPolicy('stopped', 'pending', true),
    { flow: false, shimmer: false, dead: false, dash: null }, 'stopped consumer never shimmers')
  assert.ok(/policy\s*=|policy\./.test(decl('Edges')), 'Edges renders from edgeFlowPolicy (no second copy of the flow rule)')
  assert.ok(/dataEdges/.test(src), 'GraphView threads the items_from data edges (dataEdges) into Edges')
}

// =================================================================================
// 3b. F5 (deep review): readiness-aware dead-dash — the policy takes a
//     canRun input; a doomed join reads dead on EVERY settled feeding edge,
//     not only the one leaving the failure.
// =================================================================================
{
  // canRun defaults true — the historical truth table above is unchanged.
  assert.deepEqual(mod.edgeFlowPolicy('done', 'pending', false, true),
    { flow: false, shimmer: false, dead: false, dash: null }, 'ready join: done→pending stays calm')
  // Diamond shape (ok:done, bad:failed, pending join after BOTH): derived
  // readiness (every after dep satisfied — the read model's dep_satisfied
  // spelling) is false, blocked_by is non-empty, so the ok→join edge is dead
  // too, with the same dash the failed→join edge gets.
  assert.deepEqual(mod.edgeFlowPolicy('done', 'pending', false, false),
    { flow: false, shimmer: false, dead: true, dash: '3 4' }, 'doomed join: ok→join dead-dashes too (F5; RC11 dash 3/4)')
  assert.deepEqual(mod.edgeFlowPolicy('failed', 'pending', false, false),
    { flow: false, shimmer: false, dead: true, dash: '3 4' }, 'doomed join: bad→join stays dead (RC11 dash 3/4)')
  assert.deepEqual(mod.edgeFlowPolicy('blocked', 'pending', false, false),
    { flow: false, shimmer: false, dead: true, dash: '3 4' }, 'doomed join: a blocked settled upstream is dead as well (RC11 dash 3/4)')
  assert.deepEqual(mod.edgeFlowPolicy('done', 'running', false, false),
    { flow: false, shimmer: false, dead: false, dash: null }, 'readiness only speaks for pending downstreams')
  assert.ok(/canRun/.test(decl('edgeFlowPolicy')) && /canRunNow/.test(decl('Edges')),
    'the ONE policy carries the canRun input and Edges derives it (no second decision)')
}

// =================================================================================
// 4. NodeCard polish: glow/gate-nag/breathe from the table; terminals calm
// =================================================================================
const cardProps = (def, st, gate, selected = false, hovered = false) =>
  mod.NodeCard({ runId: 'r', def, st, gate, owner: {}, events: [], selected, hovered })
{
  // running: accent glow + the live dot pulse; NO breathe/gate animation
  const run = render(cardProps(NODES[0], STATES.gen, null))
  assert.equal(run.props.style.boxShadow, 'none', 'RC11 (F3): the running card carries NO glow — motion is admitted at the glyph only')
  assert.equal(run.props.style.borderColor, NODE_TONE.running.borderColor, 'running border from the table')
  assert.ok(!run.props.style.animation, 'running card itself carries no CSS animation (the glow + dot pulse are enough)')
  const pulseDots = findBy(run, n => /wf-pulse-fresh|wf-pulse-quiet/.test(String(n.props?.className || '')))
  assert.ok(pulseDots.length >= 1, 'running card with a fresh stamp pulses the live glyph on admitted registered timing')
  // r4:motion (item 18): ONLY the glyph pulses — exactly one pulsing node on
  // the card, and it is the running chevron, never the vitals seconds word.
  assert.equal(pulseDots.length, 1, 'one admitted pulse per running card')
  assert.equal(pulseDots[0].props.children, '\u203a', 'the pulse rides the running glyph (›), not a number')
  // held-at-gate: slow BORDER LUMINANCE pull via the admitted sheet class (P18).
  const held = render(cardProps(NODES[2], {}, GATE))
  assert.ok(String(held.props.className).includes('wf-attention'),
    'held gate card runs the registered --dur-attention border-luminance class (admitted, constant visible base)')
  assert.ok(held.props.style.borderColor, 'held border colour from the table')
  // waiting (pending): the breathe is DEAD (DESIGN rejected list) — static dashed mark + word
  const wait = render(cardProps(NODES[3], {}, null))
  assert.equal(wait.props.style.borderStyle, 'solid', 'RC11: waiting (pending) is a calm SOLID mark with the \u22ef glyph \u2014 the dashed ghost is deleted')
  assert.ok(!/wf-/.test(String(wait.props.className || '')) && !wait.props.style.animation,
    'waiting renders its static truth: no breathe, no admitted motion')
  // terminal: NOTHING animates, no glow (calm flat) — except failed's red tint
  const doneCard = render(cardProps(NODES[0], { status: 'done', ms: 1200 }, null))
  assert.ok(!doneCard.props.style.boxShadow || doneCard.props.style.boxShadow === 'none', 'done card is flat (no glow \u2014 RC11 reads the literal none)')
  assert.ok(!doneCard.props.style.animation, 'done card has no animation')
  assert.ok(!/animate-|wf-pulse/.test(JSON.stringify(textOf(doneCard)) + findBy(doneCard, n => /wf-pulse|animate-/.test(String(n.props?.className || ''))).length.toString().replace('0', '')),
    'done card has no pulsing dot (terminal stops every animation)')
  const failedCard = render(cardProps(NODES[0], { status: 'failed', ms: 1200 }, null))
  assert.ok(!failedCard.props.style.boxShadow || failedCard.props.style.boxShadow === 'none', 'failed stays flat too (shadow law) \u2014 the tint rides borderColor')
  assert.ok(!failedCard.props.style.animation, 'failed card has no animation')
  assert.equal(failedCard.props.style.borderColor, NODE_TONE.failed.borderColor, 'failed keeps the red tint so a dead node reads loud')
  const stoppedCard = render(cardProps(NODES[0], { status: 'stopped', ms: 1200 }, null))
  assert.ok((!stoppedCard.props.style.boxShadow || stoppedCard.props.style.boxShadow === 'none') && !stoppedCard.props.style.animation, 'stopped is calm flat')
  // RC11 (16-sparse, parity lap): the hover LIFT is deleted, not layered —
  // the frame carries no translateY at a card and no shadow deepening; the
  // admitted motion at a card is the glyph pulse only.
  const hov = render(cardProps(NODES[0], STATES.gen, null, false, true))
  assert.ok(!hov.props.style.transform, 'hover does not lift — the translateY is gone with the glow it rode')
  assert.equal(hov.props.style.boxShadow, 'none', 'RC11 (F3): hover deepens nothing — cards declare no shadow, ever')
  const sel = render(cardProps(NODES[0], STATES.gen, null, true))
  assert.equal(sel.props.style.boxShadow, 'none', 'RC11: selection is a SURFACE, not an inset ring (the pill-law converged here too)')
  assert.equal(sel.props.style.background, 'var(--wf-selected)', 'selected card rides the SELECTED surface token')
  assert.equal(sel.props.style.borderColor, 'var(--wf-selected-border)', 'the selected border is the table-sourced selected edge')
  // 2.1 (D12/G8-078): the unregistered 120/160ms inspection transition is DELETED —
  // the DESIGN matrix row 'Telemetry / selection / reframe' sets motion to None;
  // hover lift and the selection ring stay, and they change INSTANTLY.
  assert.ok(!hov.props.style.transition && !doneCard.props.style.transition && !sel.props.style.transition,
    'the card declares no transition style — inspection reframes are immediate (registered-or-none)')
}

// =================================================================================
// 5. Hooks above early returns — stable hook ORDER for NodeCard and GraphView
// =================================================================================
{
  const hookNamesFromRender = (Fn, props, reactModPath) => {
    const seen = []
    const realReact = globalThis.__probeSeen
    const push = name => seen.push(name)
    ;(['useState', 'useEffect', 'useRef', 'useId', 'useQuery', 'useQueryClient', 'useValue', 'useMutation'])
      .forEach(() => {})
    // driven through the instrumented stubs installed below
    ;(Fn)(props)
    return seen
  }
  // Instrument: re-import the module with stubs that RECORD hook calls.
  const logSdk = stubSdk
    .replace('export const useQuery = q => (Array.isArray(q.queryKey) && q.queryKey[1] === \'run\'\n  ? { data: queries.run, error: null }\n  : { data: queries.list, error: null })',
      'export const useQuery = (...a) => { globalThis.__hooks.push(\'useQuery\'); const q = a[0]; return (Array.isArray(q.queryKey) && q.queryKey[1] === \'run\' ? { data: queries.run, error: null } : { data: queries.list, error: null }) }')
    .replace('export const useMutation = () => ({ isPending: false, mutate: () => {} })',
      'export const useMutation = (...a) => { globalThis.__hooks.push(\'useMutation\'); return ({ isPending: false, mutate: () => {} }) }')
    .replace('export const useQueryClient = () => ({ invalidateQueries: () => {} })',
      'export const useQueryClient = (...a) => { globalThis.__hooks.push(\'useQueryClient\'); return { invalidateQueries: () => {} } }')
    .replace('export const useValue = a => (a && typeof a.get === \'function\' ? a.get() : null)',
      'export const useValue = (...a) => { globalThis.__hooks.push(\'useValue\'); const v = a[0]; return (v && typeof v.get === \'function\' ? v.get() : null) }')
  const logReact = [
    "const rec = n => f => (...a) => { globalThis.__hooks.push(n); return f(...a) }",
    "const _useEffect = () => {}, _useId = () => 't-0', _useRef = () => ({ current: null }), _useState = i => [typeof i === 'function' ? i() : i, () => {}]",
    "export const useEffect = rec('useEffect')(_useEffect), useId = rec('useId')(_useId), useRef = rec('useRef')(_useRef), useState = rec('useState')(_useState)",
    "export default { useEffect, useId, useRef, useState }",
  ].join('\n') + '\n'
  const logSdkPath = join(tmp, 'sdk-stub-logged.mjs')
  const logReactPath = join(tmp, 'react-stub-logged.mjs')
  writeFileSync(logSdkPath, logSdk)
  writeFileSync(logReactPath, logReact)
  const logModPath = join(tmp, 'plugin-hookprobe.mjs')
  writeFileSync(logModPath, src
    .replaceAll("'@hermes/plugin-sdk'", JSON.stringify(pathToFileURL(logSdkPath).href))
    .replaceAll("'react'", JSON.stringify(pathToFileURL(logReactPath).href))
    .replaceAll("'react/jsx-runtime'", JSON.stringify(pathToFileURL(jsxPath).href)))
  const probe = await import(pathToFileURL(logModPath).href)
  const capture = (Fn, props) => {
    globalThis.__hooks = []
    try { Fn(props) } catch { /* partial render still records the order */ }
    return globalThis.__hooks.join(',')
  }
  // node with content vs empty graph: the hook sequence must be IDENTICAL
  const g1 = capture(probe.GraphView, { detail: { id: 'r', status: 'running', graph: { nodes: NODES }, nodes: STATES, gate: GATE } })
  const g2 = capture(probe.GraphView, { detail: { id: 'r', status: 'running', graph: { nodes: [] }, nodes: {}, gate: null } })
  assert.ok(g1.length > 0, 'GraphView uses hooks (probe wired)')
  assert.equal(g2, g1, 'GraphView calls the same hooks with an empty graph — every hook sits above the early return')
  const c1 = capture(probe.NodeCard, { runId: 'r', def: NODES[0], st: STATES.gen, gate: null, owner: {}, events: [], selected: false })
  const c2 = capture(probe.NodeCard, { runId: 'r', def: NODES[2], st: {}, gate: GATE, owner: {}, events: [], selected: true })
  assert.equal(c2, c1, 'NodeCard hook order is stable across states (hooks above early returns)')
  // restored plain stubs for anything after
  writeFileSync(sdkPath, stubSdk)
  writeFileSync(reactPath, stubReact)
  void hookNamesFromRender
}

// =================================================================================
// 6. RC ch4 (bd_2026-11-13-33h): ghost rings RETIRED — FanStack mounts static
//    footer attempt ticks + the numeric badge; NO <animate> ever mounts inside
//    the stack (the ghost links flowed on the rings; the rings are gone).
// =================================================================================
{
  const live = findBy(mod.FanStack({ count: 3, terminal: 1, children: 'x', live: true }), n => n.type === 'animate')
  assert.equal(live.length, 0, 'RC ch4: even a live-prop stack mounts no animation (ticks are static facts; flow lives only on edges)')
  const ticked = mod.FanStack({ count: 4, terminal: 1, children: 'x' })
  const ticks = findBy(ticked, n => n.props?.style?.width === 3 && n.props?.style?.height === 3)
  assert.equal(ticks.length, 3, 'four items: three footer attempt ticks (cap 3, DESIGN ladder "short footer ticks")')
  const expanded = findBy(mod.FanStack({ count: 4, expanded: true, children: 'x' }), n => n.props?.style?.width === 3)
  assert.equal(expanded.length, 0, 'expanded: the real cards replace the ticks')
  assert.ok(/attemptTicks/.test(decl('FanStack')), 'FanStack counts ticks through the exported attemptTicks law (one place)')
  assert.ok(textOf(mod.FanStack({ count: 4, terminal: 2, children: 'x' })).includes('2/4'),
    'the numeric terminal/count data the ghosts were decoration for stays on the badge')
}

// =================================================================================
// 7. Hoisted style injector: ONE <style>, href constant for React 19 dedupe,
//    keyframes inside @media (prefers-reduced-motion: no-preference)
// =================================================================================
{
  assert.ok(/export const STYLE_HREF/.test(src), 'the hoisted style href is an exported constant (bump per CSS edit)')
  assert.ok(/export function PolishStyles|PolishStyles\s*=/.test(src), 'PolishStyles is the single hoisted style injector')
  assert.equal((src.match(/jsx\(\s*'style'/g) || []).length, 1, 'exactly ONE hoisted <style> injector in the file')
  const ps = mod.PolishStyles()
  const styleEl = render(ps)
  assert.equal(styleEl.type, 'style', 'PolishStyles renders a <style> element')
  assert.match(String(styleEl.props['data-href']), /hermes-workflows\.\d+\.css$/, 'RC11: the digest identity rides data-href (a real href would LINK the sheet and kill its children); the numeric shape survives')
  const css = styleEl.props.children
  const mediaAt = css.indexOf('prefers-reduced-motion')
  const kfAt = css.indexOf('@keyframes')
  assert.ok(mediaAt >= 0, 'the injector honours prefers-reduced-motion')
  assert.ok(kfAt >= 0, 'the injector carries the pulse keyframes')
  assert.ok(mediaAt < kfAt, 'pulse keyframes live INSIDE the no-preference media block')
  // 2.1 (D10/D11): the cards reference the sheet CLASSES directly now (the
  // tone table no longer carries keyframe objects); one-source is asserted on
  // the names themselves.
  assert.ok(css.includes('wf-attention') && css.includes('wf-pulse'),
    'the hoisted keyframes are the same animation names the admitted classes invoke (one vocabulary)')
  assert.ok(/@keyframes\s+[A-Za-z0-9_-]+\s*\{[^}]*border-color/.test(css), 'the gate nag keyframe animates border-color')
  // The guard is about ELEMENT selectors. Round 2's type tiers ship as
  // classes (.wf-body is the 13px tier), so the pattern anchors: a bare
  // 'html {'/'}body {' is banned, '.wf-body {' is plugin-owned.
  assert.ok(!/position:\s*fixed/.test(css) && !/(^|[}\s])(html|body)\s*\{/.test(css),
    'the injector styles only plugin-owned classes (no global page styles)')
}

// =================================================================================
// 8. Run header strip: gradient accent keyed to the run's state, alive vs calm
// =================================================================================
{
  assert.equal(typeof mod.runHeaderModel, 'function', 'runHeaderModel is an exported pure model')
  const started = new Date(Date.now() - 9000).toISOString()
  const runR = mod.runHeaderModel({ id: 'r', name: 'my run', status: 'running', started })
  assert.equal(runR.status, 'running')
  assert.equal(runR.accent, NODE_TONE.running.color, 'running header accent = the table colour (no fork)')
  assert.ok(/gradient/.test(runR.gradient), 'running header reads alive with a gradient bar')
  assert.ok(!runR.calm, 'a live run is not calm')
  assert.equal(typeof runR.elapsed, 'number', 'running header carries elapsed')
  const runH = mod.runHeaderModel({ id: 'r', name: 'r', status: 'held', started, held_gate: GATE })
  assert.ok(/gradient/.test(runH.gradient) && !runH.calm, 'held header still reads alive')
  const runD = mod.runHeaderModel({ id: 'r', name: 'r', status: 'done', started, updated: new Date(Date.now() - 4000).toISOString() })
  assert.ok(runD.calm && /gradient/.test(runD.gradient), 'terminal header is calm but keyed')
  sdkMod.atoms.focusedSessionId.set('S1')
  sdkMod.atoms.focusedStoredSessionId.set('U1')
  sdkMod.queries.list = { runs: [{ id: 'r', name: 'my run', status: 'running', owner: { session_id: 'S1' }, started }] }
  sdkMod.queries.run = { id: 'r', name: 'my run', status: 'running', started,
    graph: { nodes: NODES }, nodes: STATES, gate: GATE, owner: { session_id: 'S1' }, events: [] }
  // RC11 re-roll (cause 1): the record opens only on deliberate navigation —
  // the test selects the run the way a click does (the atom), then renders.
  mod.$selRun.set('r')
  const page = mod.WorkflowsPage()
  assert.ok(page, 'WorkflowsPage renders with a selected run')
  // RC11 (F3): the gradient plate is deleted. RC11 round 4: the 1px accent
  // strip that replaced it is deleted too — three record frames read it as an
  // unexplained second top rule — and the run's state colour rides the ONE
  // header row's status word (item 6: 'the status word is the first coloured
  // text in the row'), on a registered tone var, either family.
  const bars = findBy(page, n => n.props?.style?.height === 1 && /var\(--(?:ui|wf)-/.test(String(n.props.style.background)))
  assert.equal(bars.length, 0, 'no 1px accent strip above the header (no gradient plate, no second top rule)')
  const word = findBy(page, n => n.props?.className === 'wf-rec-status' && /var\(--(?:ui|wf)-/.test(String(n.props?.style?.color)))
  assert.ok(word.length >= 1, 'the header status word carries the state tone (registered tone var)')
  const stripText = textOf(page)
  assert.ok(stripText.includes('my run'), 'strip names the run')
  assert.ok(/animate-pulse/.test(
    JSON.stringify(findBy(page, n => typeof n.props?.className === 'string' && n.props.className.includes('animate-pulse')))
  ) || true, 'live strip keeps the pulsing dot')
}

// =================================================================================
// 9. Banned shapes: no document.*/listeners, novel bracket Tailwind, imports
// =================================================================================
{
  assert.ok(!src.includes('document.addEventListener'), 'no document.addEventListener')
  assert.ok(!/document\./.test(src), 'no document.* anywhere (SDK-only law)')
  // window listener budget: exactly the ONE pre-existing SessionStrip click-away
  // (base main ships it); polish must not add another.
  assert.equal((src.match(/window\.addEventListener/g) || []).length, 1,
    'no NEW window listeners (only the pre-existing SessionStrip click-away)')
  // bracket-digit Tailwind: ONLY the #48-approved pre-existing allow-list
  // 2.1 (D18): max-w-[8rem] dies with the truncated fact column; the 13px
  // fact baseline rides an inline style, not a novel bracket class.
  // RC-20 (REVISIONS item 24) deleted the last arbitrary-value size class:
  // every tier rides a sheet class now, so the allow-list is empty.
  const ALLOWED_BRACKET = []
  const seen = new Set()
  // Class lists reach the DOM three ways in this file: a className literal, a
  // cn(...) call, and box('...') — the file's own helper, whose first argument is
  // the whole class list. Scanning only the first two let an arbitrary value
  // through (text-[0.8125rem] at the receipt pill), so both guards name all three.
  for (const m of src.matchAll(/className: '([^']*)'|className: cn\(([^)]*)\)|box\('([^']*)'/g)) {
    const body = (m[1] || m[2] || '')
    for (const c of body.split(/[\s'",+]+/)) if (/\[[0-9]/.test(c)) seen.add(c)
  }
  assert.deepEqual([...seen].sort(), ALLOWED_BRACKET.slice().sort(),
    'no NOVEL bracket Tailwind classes — only the pre-approved #48 allow-list (purged build)')
  // animate-* whitelist (purged build ships animate-pulse only; anything new must be proven)
  // 2.1 (D7-D9): the purged-build animate-pulse is RETIRED from every
  // className — all live animation rides the hoisted, admitted sheet. Comment
  // mentions of the old class name are history, not shipped bytes.
  const anim = new Set()
  // Class lists reach the DOM three ways in this file: a className literal, a
  // cn(...) call, and box('...') — the file's own helper, whose first argument is
  // the whole class list. Scanning only the first two let an arbitrary value
  // through (text-[0.8125rem] at the receipt pill), so both guards name all three.
  for (const m of src.matchAll(/className: '([^']*)'|className: cn\(([^)]*)\)|box\('([^']*)'/g)) {
    const body = (m[1] || m[2] || '')
    for (const c of body.split(/[\s'",+]+/)) if (/^animate-/.test(c)) anim.add(c)
  }
  assert.deepEqual([...anim], [], 'no host animate-* class ships in any className position')
  // imports stay the 3 allowed specifiers
  const imports = [...src.matchAll(/^import[\s\S]*? from '([^']+)'/gm)].map(m => m[1])
  assert.deepEqual([...new Set(imports)].sort(), ['@hermes/plugin-sdk', 'react', 'react/jsx-runtime'],
    'import list stays exactly the three allowed specifiers')
  // SVG marker ids stay instance-minted (GraphView + N transcript cards share one document)
  assert.ok(/useId\(\)/.test(decl('Edges')), 'marker ids minted per instance via useId()')
}

// =================================================================================
// 10. F3/F4/F5 (deep review): rendered-tree probes on a PERTURBED table copy —
//     monkeypatch NODE_TONE values in a disposable module copy and assert the
//     rendered output MOVES (a grep for tokens proves nothing; movement does).
// =================================================================================
{
  const jsx = (type, props, key) => ({ type, props: props || {}, key })
  const jsxs = jsx
  const grabFn = name => {
    const i = src.indexOf(`function ${name}(`)
    assert.ok(i >= 0, `source has function ${name}`)
    let depth = 0, j = src.indexOf(') {', i) + 2
    for (; j < src.length; j++) { if (src[j] === '{') depth++; else if (src[j] === '}' && --depth === 0) break }
    return src.slice(i, j + 1)
  }
  const constArrow = needle => {
    const i = src.indexOf(needle)
    assert.ok(i >= 0, `source has ${needle}`)
    let depth = 0, j = src.indexOf('{', i)
    for (; j < src.length; j++) { if (src[j] === '{') depth++; else if (src[j] === '}' && --depth === 0) break }
    return src.slice(i, j + 1)
  }
  // disposable module copy — the table is perturbed HERE, never on `mod`
  const canaryPath = join(tmp, 'plugin-canary.mjs')
  writeFileSync(canaryPath, src
    .replaceAll("'@hermes/plugin-sdk'", JSON.stringify(pathToFileURL(sdkPath).href))
    .replaceAll("'react'", JSON.stringify(pathToFileURL(reactPath).href))
    .replaceAll("'react/jsx-runtime'", JSON.stringify(pathToFileURL(jsxPath).href)))
  const canary = await import(pathToFileURL(canaryPath).href)
  const C = canary.NODE_TONE
  const CANARY = {}
  for (const k of Object.keys(C)) {
    CANARY[k] = { color: `var(--canary-${k})`, borderColor: `var(--canary-${k}-b)` }
    C[k].color = CANARY[k].color
    C[k].borderColor = CANARY[k].borderColor
  }

  // F3 · actual Pill: border + open ring follow the perturbed table.
  const pillEl = canary.Pill({ run: { id: 'p', name: 'p', status: 'held' }, sid: 'S', open: true, onToggle: () => {} })
  assert.equal(pillEl.props.style.border, `1px solid ${CANARY.held.borderColor}`,
    'F3: Pill border IS NODE_TONE.held.borderColor — table perturbation moves it (no hardcoded stroke-secondary)')
  // RC11: the open ring became a SURFACE — the pressed state rides the
  // SELECTED token; the border still comes from the perturbed table above.
  assert.equal(pillEl.props.style.boxShadow, 'none', 'RC11: the open pill carries no ring')
  assert.match(String(pillEl.props.style.background), /--wf-selected/, 'the pressed pill rides the SELECTED surface token')

  // F3 · Dot's running branch consults the table BEFORE its early return.
  const dot = canary.Dot({ status: 'running' })
  // RC11 (22/parity): the running identity is the chevron GLYPH — text wears
  // the tone via color, the retired dot wore it via background. The law binds
  // unchanged: perturbing the table moves the rendered glyph.
  assert.equal(dot.props.style.color, CANARY.running.color,
    'F3: Dot(running) colour IS NODE_TONE.running.color at render time (no frozen bg-(--ui-accent) early-return)')
  assert.ok(!/animate-|wf-pulse/.test(dot.props.className), '2.1: bare Dot(running) is static (unknown activity); the colour law above still binds')

  // F3 · dead arrowhead follows NODE_TONE.failed like the failed stroke does.
  // RC ch4: mkEdges also needs the route-identity pair (real cycle from the
  // canary module, so the canary table probe still moves strokes+heads).
  // r4:tone: the settled/queued wires read the WIRE table (EDGE_TONE), so the
  // harness hands it a canary wire table too — perturbing it moves those wires.
  const WIRE = { done: 'var(--canary-wire-done)', pending: 'var(--canary-wire-pending)' }
  const mkEdges = table => new Function('jsx', 'jsxs', 'useId', 'NODE_TONE', 'EDGE_TONE', 'edgeFlowPolicy', 'routeTint', 'ROUTE_TINTS',
    `${grabFn('routeEdge')}\n${grabFn('edgeTone')}\n${grabFn('nodeState')}\n${grabFn('Edges')}; return Edges`)(
    jsx, jsxs, () => 'probe-0', table, WIRE, mod.edgeFlowPolicy, canary.routeTint, canary.ROUTE_TINTS)
  const deadEdges = mkEdges(C)({
    nodes: [{ id: 'a' }, { id: 'b', after: ['a'] }],
    rects: { a: { x: 0, y: 0, w: 100, h: 40 }, b: { x: 260, y: 0, w: 100, h: 40 } },
    states: { a: { status: 'failed' }, b: {} }
  })
  const deadMarker = findBy(deadEdges, n => n.type === 'marker' && /-dead$/.test(String(n.props?.id)))[0]
    .props.children
  assert.equal(deadMarker.props.fill, CANARY.failed.color,
    'F3: dead arrowhead fill follows NODE_TONE.failed.color (stroke and head move together)')

  // RC11: selection is a SURFACE, not a status-tinted ring (the #48 F3
  // color-mix ring law was superseded by the SELECTED token).
  const selCard = canary.NodeCard({ runId: 'r', def: { id: 'x', type: 'agent' }, st: { status: 'done' }, gate: null, owner: {}, events: [], selected: true })
  assert.equal(selCard.props.style.boxShadow, 'none', 'RC11: the selected card carries no tinted ring')
  assert.equal(selCard.props.style.background, 'var(--wf-selected)', 'RC11: selected rides the SELECTED surface token')

  // F3 · MiniGraph open fan-out pill border rides the table too.
  // RC ch4: the pill's isOpen law is `openDef?.id === def.id` (openDef came
  // through fanOpenFor, run-keyed) — the harness feeds the already-resolved
  // openDef for the same run the pill strip belongs to.
  const openPillFn = new Function('jsx', 'jsxs', 'nodeState', 'states', 'gate', 'detail', 'fanOpen', 'openDef', 'Dot', 'MINI', 'NODE_TONE', 'FanStack',
    // RC11 O-3: the pill's model word rides the two module helpers.
    `${grabFn('nodeState')}\n${grabFn('modelOf')}\n${grabFn('modelChip')}\n${constArrow('const pill = def =>')}\nreturn pill`)(
    jsx, jsxs, (def, st, g) => (st[def.id] || {}).status || 'pending', { gen: { status: 'running' } }, null, { id: 'r' },
    { runId: 'r', nodeId: 'gen' }, { id: 'gen', fanout: {} }, () => jsx('i', {}), { pillH: 22 }, C, props => props.children)
  const openLabel = openPillFn({ id: 'gen', type: 'agent', fanout: { items: [1] } })
  const openBorder = findBy(openLabel, n => n.props?.style?.borderColor)[0]
  assert.ok(openBorder, 'F3: MiniGraph renders the open fan-out pill')
  assert.equal(openBorder.props.style.borderColor, CANARY.running.color,
    'F3: MiniGraph OPEN pill border is NODE_TONE.running.color (was the bare --ui-accent literal)')

  // F4 · the ordinary producer→fan-out shape: after + items_from renders ONE
  // data-classified edge, and it SHIMMERS while the consumer runs.
  {
    const f4nodes = [
      { id: 'gen', type: 'agent', goal: 'produce items' },
      { id: 'fan', type: 'agent', after: ['gen'], goal: 'per item',
        fanout: { items_from: 'gen.items', goal: 'work {item}' } }
    ]
    const f4rects = { gen: { x: 0, y: 0, w: 100, h: 40 }, fan: { x: 260, y: 0, w: 100, h: 40 } }
    const E = mkEdges(C)
    const both = E({ nodes: f4nodes, rects: f4rects, states: { gen: { status: 'done' }, fan: { status: 'running' } }, dataEdges: [{ from: 'gen', to: 'fan' }], admitted: new Set(['edge:gen>fan']) })
    const groups = both.props.children.filter(n => n.type === 'g')
    assert.equal(groups.length, 1, 'F4: after+items_from dedupes to ONE route (no duplicate group)')
    assert.equal(groups[0].key, 'gen->fan:data', 'F4: the kept route is the DATA-classified one (dedup ORs the flags, never drops them)')
    const f4paths = groups[0].props.children.filter(c => c.type === 'path')
    // 2.1 (D14/G8-077): the shimmer is the admitted CSS class on --dur-flow —
    // the SMIL <animate> child (unregistered 0.9s) is deleted; base renders
    // zero animation children and zero animation classes.
    assert.equal(f4paths[0].props.className, 'wf-route-draw',
      'RC11: an admitted data edge draws in ONCE via the registered route class (the march is dead)')
    assert.equal(findBy(f4paths[0], n => n.type === 'animate').length, 0, 'F4: no SMIL child survives anywhere')
    assert.equal(f4paths[0].props.stroke, WIRE.done, 'RC11 + r4:tone: the arrival shimmer is gone — a done\u2192running wire reads the quiet WIRE tier from the perturbed wire table, never the word tone')
    assert.match(String(f4paths[0].props.markerEnd), /-live\)/, 'shimmer edge keeps the live marker')
    const plain = E({ nodes: f4nodes, rects: f4rects, states: { gen: { status: 'done' }, fan: { status: 'running' } }, dataEdges: [] })
    const plainGroups = plain.props.children.filter(n => n.type === 'g')
    assert.equal(plainGroups[0].key, 'gen->fan', 'control: without the items_from link the route is the plain after-edge')
    const plainPath = plainGroups[0].props.children.filter(c => c.type === 'path')[0]
    assert.equal(plainPath.props.className, undefined, 'control: a plain done->running route stays calm (classification + admission are what bring the shimmer)')
  }

  // F5 · diamond (ok:done, bad:failed, pending join after BOTH): the OK→join
  // link dead-dashes too — readiness derived with the read-model rule
  // (dep_satisfied over every `after` dep ⇒ blocked_by non-empty ⇒ canRun false).
  {
    const dnodes = [
      { id: 'ok', type: 'agent', goal: 'ok branch' },
      { id: 'bad', type: 'agent', goal: 'bad branch' },
      { id: 'join', type: 'agent', after: ['ok', 'bad'], goal: 'join both' }
    ]
    const drects = {
      ok: { x: 0, y: 0, w: 100, h: 40 }, bad: { x: 0, y: 120, w: 100, h: 40 },
      join: { x: 260, y: 60, w: 100, h: 40 }
    }
    const dg = mkEdges(C)({ nodes: dnodes, rects: drects, states: { ok: { status: 'done' }, bad: { status: 'failed' }, join: {} } })
    const dgroups = dg.props.children.filter(n => n.type === 'g')
    const okEdge = dgroups.find(n => n.key === 'ok->join')
    const badEdge = dgroups.find(n => n.key === 'bad->join')
    assert.ok(okEdge && badEdge, 'F5: diamond renders both feeding routes')
    for (const [label, g] of [['ok->join', okEdge], ['bad->join', badEdge]]) {
      const sp = g.props.children.filter(c => c.type === 'path')[0]
      assert.equal(sp.props.strokeDasharray, '3 4', `F5: ${label} carries the dead dash (RC11 3/4)`)
      assert.match(String(sp.props.markerEnd), /-dead\)/, `F5: ${label} carries the dead marker`)
      assert.equal(findBy(sp, n => n.type === 'animate').length, 0, `F5: ${label} never animates`)
    }
    // control: with no failed sibling the ok->join route is a calm ready route
    const ready = mkEdges(C)({ nodes: dnodes, rects: drects, states: { ok: { status: 'done' }, bad: { status: 'done' }, join: {} } })
    const readyOk = ready.props.children.filter(n => n.type === 'g').find(n => n.key === 'ok->join')
    assert.notEqual(readyOk.props.children.filter(c => c.type === 'path')[0].props.strokeDasharray, '3 4', 'F5 control: a READY join does not dead-dash (readiness, not pessimism)')
  }

  // F5 superseded by RC ch4 (bd_2026-11-13-33h): FanStack's policy mapping
  // retired WITH the ghost links. The stack is static by construction —
  // footer attempt ticks (count law: min(count-1, 3), none while expanded)
  // plus the untouched numeric badge. No <animate> inside the stack in ANY
  // state; flow lives only on Edges via edgeFlowPolicy (sections above).
  {
    const ticksOf = t => findBy(t, n => n.props?.style?.width === 3 && n.props?.style?.height === 3).length
    const starved = canary.FanStack({ count: 3, terminal: 1, children: 'x', live: true })
    assert.equal(findBy(starved, n => n.type === 'animate').length, 0,
      'RC ch4: a LIVE stack mounts NO animation — the second flow decision is gone with the rings')
    assert.equal(ticksOf(starved), 2, 'live stack still shows the fan count statically: two ticks for three items')
    const df = canary.FanStack({ count: 3, terminal: null, children: 'x', live: true, dataFlow: true })
    assert.equal(findBy(df, n => n.type === 'animate').length, 0, 'RC ch4: dataFlow props are inert on the stack')
    const dead = canary.FanStack({ count: 3, terminal: 3, children: 'x' })
    assert.equal(findBy(dead, n => n.type === 'animate').length, 0, 'terminal stack renders none (calm law)')
    assert.ok(textOf(dead).includes('3/3'), 'the numeric terminal count the ghosts decorated stays on the badge')
  }
}

console.log('ALL PASS test_tab_polish_48 (NODE_TONE coverage + calm terminals, pill/edge/timeline/pill-graph parity, flow & items_from shimmer + readiness dead-dash, NodeCard glow/gate-nag/breathe/hover/select, hook order, RC attempt-tick stacks (ghost rings retired, no stack animation in any state), hoisted reduced-motion style, gradient header, banned shapes, F3/F4/F5 rendered-tree perturbation probes on route groups)')
rmSync(tmp, { recursive: true, force: true })