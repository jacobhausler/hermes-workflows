// RC11 O-3: every execution surface states the model that RAN for its current
// or settled attempt — never the configured pin posing as observed. Extracts
// the REAL modelOf/modelChip and the real surfaces that call them (NodeCard,
// MiniGraph pill, ItemCard, ItemChips, FanGrid, ItemDetail, NodePanel model
// line) and renders them with inert JSX stubs. Behaviour only:
//   served != configured -> the served id shows; the pin is a labelled aside
//   settled              -> the settled stamp reads `served`, live `serving`
//   unknown / non-agent  -> no model is fabricated (`unknown` never printed)
//   fan parent           -> never promoted to an arm's observed identity
//   separate fan items   -> each arm reads its OWN route
//   long ids             -> compact = last segment + ellipsis, full on title
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { dirname, join } from 'node:path'
import { fileURLToPath } from 'node:url'

const here = dirname(fileURLToPath(import.meta.url))
const src = readFileSync(join(here, '..', 'desktop', 'plugin.js'), 'utf8')
const grab = name => {
  const i = src.indexOf(`function ${name}(`)
  assert.ok(i >= 0, `plugin.js must define ${name}`)
  let depth = 0, j = src.indexOf(') {', i) + 2
  for (; j < src.length; j++) if (src[j] === '{') depth++; else if (src[j] === '}' && --depth === 0) break
  return src.slice(i, j + 1)
}

const jsx = (type, props, key) => ({ type, props: props || {}, key })
const jsxs = jsx
const walk = node => Array.isArray(node) ? node.flatMap(walk)
  : node && typeof node === 'object'
    ? [node, ...Object.values(node.props || {}).flatMap(walk)]
    : []
const texts = node => walk(node).flatMap(n =>
  typeof n === 'string' ? [n] : typeof n.props?.children === 'string' ? [n.props.children] : [])
const chips = tree => walk(tree).filter(n => n.props?.className === 'wf-model')
const chipText = c => texts(c).join(' ')

const { modelOf, modelChip } = new Function('jsx', 'jsxs',
  `${grab('modelOf')}\n${grab('modelChip')}\nreturn { modelOf, modelChip }`)(jsx, jsxs)

const LONG = 'openrouter/anthropic/meridian-reasoner-5-5-20261201-preview-extended-context'
const route = (model, extra = {}) => ({ route: { model, provider: 'anthropic', attempt: 0, phase: 'live', ...extra } })
const agent = extra => ({ id: 'a', type: 'agent', model: 'worker-next', provider: 'local-demo', ...extra })

// The transcript's dependency strip is separate from MiniGraph. The same
// run's tray chain keeps the node's full identity in its accessible name.
{
  const names = ['jsx', 'jsxs', 'modelOf', 'modelChip', 'nodeState', 'fanOpenFor', 'useValue', '$fanOpen',
    'DIRECTIVE_INK', 'capLabel', 'columnGroups', 'depthMap', 'trayInk', 'statusLabel']
  const { DirectiveStrip, TrayChain } = new Function(...names,
    `${grab('DirectiveStrip')}\n${grab('TrayChain')}\nreturn { DirectiveStrip, TrayChain }`)(
    jsx, jsxs, modelOf, modelChip, (def, states) => states[def.id]?.status || 'pending',
    () => null, () => null, {}, {}, s => s, nodes => [[0, nodes]], () => null, () => null, s => s)
  const detail = { graph: { nodes: [agent(), { id: 'b', type: 'gate', model: 'bad-pin' }] },
    nodes: { a: { status: 'running', metrics: route(LONG) }, b: { status: 'held', metrics: route('bad-model') } } }
  const transcript = DirectiveStrip({ detail })
  assert.equal(chips(transcript).length, 1)
  assert.equal(chipText(chips(transcript)[0]), 'serving meridian-reasoner-5-5…')
  assert.ok(texts(transcript).includes('a') && texts(transcript).includes('b'))
  const tray = TrayChain({ runId: 'r', detail })
  const buttons = walk(tray).filter(n => n.type === 'button')
  assert.equal(buttons[0].props['aria-label'], `a · running · serving ${LONG}`)
  assert.equal(buttons[1].props.children, 'b')
  assert.equal(chips(tray).length, 1)
}

// ---- 1. the projection ------------------------------------------------------
{
  // served != configured: the observed id wins; the pin rides as a labelled aside.
  const v = modelOf(agent(), route('anthropic/meridian-reasoner-5-5'))
  assert.equal(v.kind, 'served')
  assert.equal(v.full, 'anthropic/meridian-reasoner-5-5')
  assert.equal(v.short, 'meridian-reasoner-5-5')
  assert.equal(v.provider, 'anthropic')
  assert.equal(v.configured, 'worker-next', 'the differing pin is kept, labelled — never as the served id')
  assert.equal(v.live, true)
  const c = modelChip(v, 'card')
  assert.equal(c.props['data-model'], 'served')
  assert.ok(chipText(c).includes('meridian-reasoner-5-5') && !chipText(c).includes('worker-next'),
    'the compact word is the served model, not the pin')
  assert.match(c.props.title, /^serving anthropic\/meridian-reasoner-5-5 · anthropic · configured worker-next$/)

  // same model served as pinned: no redundant configured aside.
  assert.equal(modelOf(agent({ model: 'anthropic/meridian-reasoner-5-5' }), route('anthropic/meridian-reasoner-5-5')).configured, null)

  // settled: the stamp reads `served`, with its attempt (1-based in words).
  const s = modelOf(agent(), route('anthropic/meridian-reasoner-5-5', { phase: 'settled', attempt: 2 }))
  assert.equal(s.live, false)
  assert.equal(s.attempt, 2)
  const sd = modelChip(s, 'detail')
  assert.equal(sd.props.children, 'served anthropic/meridian-reasoner-5-5 · anthropic · attempt 3 · configured worker-next')
  assert.match(sd.props.title, /^served anthropic\/meridian-reasoner-5-5 · anthropic · attempt 3/)
  // first attempt: no attempt word (attempt 1 is the default, not news).
  assert.ok(!modelChip(modelOf(agent(), route('m/x', { phase: 'settled' })), 'detail').props.children.includes('attempt'))

  // configured-only fallback: labelled, never bare (O-3 est-1wyu9).
  const k = modelOf(agent(), null)
  assert.equal(k.kind, 'configured')
  const kc = modelChip(k, 'card')
  assert.ok(chipText(kc).startsWith('configured worker-next'), `configured label precedes the pin: ${chipText(kc)}`)
  assert.equal(chipText(modelChip(k, 'pill')), 'cfg worker-next')
  assert.equal(modelChip(k, 'detail').props.children, 'configured worker-next · local-demo · not observed')
  assert.match(kc.props.title, /not observed running$/)
  // a tier pin is still a pin.
  assert.equal(modelOf({ id: 'a', type: 'agent', tier: 'fast' }, {}).kind, 'configured')

  // unknown / non-agent: nothing is fabricated.
  assert.equal(modelOf({ id: 'g', type: 'gate', model: 'x' }, route('y')), null, 'a gate has no model')
  assert.equal(modelOf({ id: 's', type: 'shell' }, route('y')), null, 'a non-agent never borrows a route')
  assert.equal(modelOf({ id: 'a', type: 'agent' }, {}), null, 'no route + no pin -> no model')
  assert.equal(modelOf({ id: 'a', type: 'agent', model: 'unknown' }, { route: { model: 'unknown' } }), null,
    'the word `unknown` is absence, never a model')
  assert.equal(modelOf({ id: 'a', type: 'agent' }, { route: { model: '  ' } }), null)
  assert.equal(modelOf(agent(), route('m/x', { provider: 'unknown' })).provider, null)
  assert.equal(modelChip(null), null)

  // fan parent: its fold spans every arm — a route there is never observed identity.
  const fp = modelOf(agent({ fanout: { items_from: 'x' } }), route('anthropic/meridian-reasoner-5-5'))
  assert.equal(fp.kind, 'configured', 'a fan parent shows only its labelled pin')
  // an arm: its OWN route, or nothing (the parent pin only when asked, labelled).
  assert.equal(modelOf({ id: 'f' }, {}, { item: true }), null)
  assert.equal(modelOf(agent({ fanout: {} }), {}, { item: true }), null, 'the parent pin never fills an arm')
  assert.equal(modelOf(agent({ fanout: {} }), {}, { item: true, configured: true }).kind, 'configured')
  assert.equal(modelOf(agent({ fanout: {} }), route('m/arm'), { item: true }).full, 'm/arm')

  // long ids: compact keeps the model family; exact id remains on title + detail.
  const lv = modelOf(agent(), route(LONG))
  assert.equal(lv.short, 'meridian-reasoner-5-5…')
  for (const mode of ['card', 'pill', 'cell']) {
    const ch = modelChip(lv, mode)
    assert.equal(ch.props.style.minWidth, 0, `${mode}: the chip may shrink to nothing`)
    assert.equal(ch.props.style.flex, '0 100 auto', `${mode}: the chip shrinks before its neighbours`)
    assert.equal(ch.props.style.overflow, 'hidden')
    const inner = walk(ch).find(n => n.props?.style?.textOverflow === 'ellipsis')
    assert.ok(inner && inner.props.children === lv.short, `${mode}: the short id ellipsises`)
    assert.ok(ch.props.title.includes(LONG), `${mode}: the full id rides the title`)
    assert.ok(!chipText(ch).includes('openrouter/'), `${mode}: no route prefix on the compact face`)
  }
  assert.equal(modelChip(lv, 'pill').props.style.maxWidth, 120)
  const ld = modelChip(lv, 'detail')
  assert.ok(ld.props.children.startsWith(`serving ${LONG}`), 'detail prints the full id with its observed label')
  assert.equal(ld.props.style.overflowWrap, 'anywhere', 'detail wraps instead of clipping')
}

// ---- 2. surfaces ------------------------------------------------------------
const MODEL = `${grab('modelOf')}\n${grab('modelChip')}\n`
const fmtDur = ms => (ms ? `${Math.round(ms / 1000)}s` : '')
const Vitals = () => null

// ItemChips (in-chat card + NodePanel compact fan) — separate arms, own routes.
{
  const ItemChips = new Function('jsx', 'jsxs', '$fanItem', 'Dot', 'EDGE_TONE', 'idleTone', 'idleS', 'kfmt', 'activityOf', 'countCell',
    `${MODEL}${grab('ItemChips')}; return ItemChips`)(
    jsx, jsxs, { set() {} }, 'Dot', { done: 'd', running: 'r', pending: 'p' }, () => '', () => null, String,
    () => ({ idle: null }), (v, d) => (v == null ? d : String(v)))
  const tree = ItemChips({ runId: 'r', nodeId: 'f', picked: null, rows: [
    { index: 0, status: 'running', label: 'arm-0', metrics: route('anthropic/meridian-reasoner-5-5') },
    { index: 1, status: 'done', label: 'arm-1', metrics: route('local-demo/worker-next', { phase: 'settled', provider: 'local-demo' }) },
    { index: 2, status: 'pending', label: 'arm-2' }
  ] })
  const cs = chips(tree)
  assert.equal(cs.length, 2, 'two arms with routes -> two model words; the pending arm shows none')
  assert.deepEqual(cs.map(chipText), ['serving meridian-reasoner-5-5', 'served worker-next'], 'each arm reads its OWN route')
  assert.ok(texts(tree).includes('arm-2'), 'the arm without a route keeps its name')
}

// FanGrid — the arm's word line carries its status word first, then its model.
{
  const FanGrid = new Function('jsx', 'jsxs', '$fanItem', 'fmtDur',
    `${MODEL}${grab('FanGrid')}; return FanGrid`)(jsx, jsxs, { set() {} }, fmtDur)
  const tree = FanGrid({ runId: 'r', nodeId: 'f', picked: null, rows: [
    { index: 0, status: 'running', label: 'a0', metrics: route(LONG) },
    { index: 1, status: 'failed', label: 'a1', metrics: route('m/other', { phase: 'settled' }) },
    { index: 2, status: 'done', label: 'a2', metrics: {} }
  ] })
  const words = walk(tree).filter(n => n.props?.className === 'wf-fan-cell-word')
  assert.equal(words.length, 3)
  assert.equal(texts(words[0])[0], 'running', 'status word first — the model never displaces it')
  assert.equal(chipText(chips(words[0])[0]), 'serving meridian-reasoner-5-5…')
  assert.equal(chipText(chips(words[1])[0]), 'served other')
  assert.equal(words[2].props.children, 'done', 'no route -> the exact pre-O-3 word span (no model)')
}

// ItemDetail — the arm's full route; with none, the fan pin labelled configured.
{
  const ItemDetail = new Function('jsx', 'jsxs', 'box', 'fmtDur', 'Vitals', 'statusLabel', 'EDGE_TONE', 'Dot', 'fmtOutput',
    `${MODEL}${grab('ItemDetail')}; return ItemDetail`)(
    jsx, jsxs, (className, ...kids) => jsx('div', { className, children: kids }), fmtDur, Vitals, s => s || 'unknown',
    { done: 'd' }, 'Dot', o => (o == null ? '' : String(o)))
  const def = agent({ id: 'f', fanout: {} })
  const seen = ItemDetail({ row: { index: 3, status: 'done', label: 'x', metrics: route('anthropic/meridian-reasoner-5-5', { phase: 'settled', attempt: 1 }) }, compact: true, runId: 'r', nodeId: 'f', def })
  assert.equal(chipText(chips(seen)[0]), 'served anthropic/meridian-reasoner-5-5 · anthropic · attempt 2 · configured worker-next')
  const none = ItemDetail({ row: { index: 4, status: 'done', label: 'y', metrics: {} }, compact: true, runId: 'r', nodeId: 'f', def })
  assert.equal(chipText(chips(none)[0]), 'configured worker-next · local-demo · not observed', 'the pin never poses as the arm\'s observed model')
}

// ItemCard (expanded fan on the canvas) — the arm's own route on its vitals line.
{
  const ItemCard = new Function('jsx', 'jsxs', 'box', 'cn', 'Dot', 'Vitals', '$fanItem', 'statusLabel', 'NODE_TONE', 'activityOf', 'CARD_W', 'fmtDur',
    `${MODEL}${grab('ItemCard')}; return ItemCard`)(
    jsx, jsxs, (className, ...kids) => jsx('div', { className, children: kids }), (...a) => a.filter(Boolean).join(' '),
    'Dot', Vitals, { set() {} }, s => s || 'unknown',
    new Proxy({}, { get: () => ({ color: 'c', borderColor: 'b', ui: 'muted' }) }), () => ({ idle: null }), 168, fmtDur)
  const tree = ItemCard({ runId: 'r', def: { id: 'f' }, row: { index: 0, status: 'running', label: 'arm', metrics: route(LONG) }, picked: null, ms: '3s', nodeSelected: false })
  const cs = chips(tree)
  assert.equal(cs.length, 1)
  assert.equal(cs[0].props['data-model'], 'served')
  const line = walk(tree).find(n => Array.isArray(n.props?.children) && n.props.children.includes(cs[0]))
  assert.equal(line.props.style.flexWrap, 'wrap', 'the arm line wraps: neither model nor vitals is cut')
  const bare = ItemCard({ runId: 'r', def: { id: 'f' }, row: { index: 1, status: 'done', label: 'b', metrics: {} }, picked: null, ms: '3s', nodeSelected: false })
  assert.equal(chips(bare).length, 0, 'an arm with no route prints no model (the parent pin is not borrowed)')
}

// NodeCard — the card's model word is the attempt's observed route; the
// status word and node name stay (fixed dependency list of test_node_click_expand).
{
  const constGrab = name => {
    const i = src.indexOf(`const ${name} =`)
    const rest = src.slice(i + 1)
    const nx = Math.min(...['\nconst ', '\nfunction ', '\n\n'].map(p => { const j = rest.indexOf(p); return j < 0 ? rest.length : j }))
    return src.slice(i, i + 1 + nx)
  }
  const box = (className, ...kids) => jsx('div', { className, children: kids.length === 1 ? kids[0] : kids })
  const fi = new Function(`${grab('fanItems')}\n${grab('itemLabel')}\n${grab('renderGoal')}\n${constGrab('fanCounts')}; return { fanItems, fanCounts }`)()
  const fanSummary = new Function(`${constGrab('fanCounts')}\n${constGrab('fanSummary')}; return fanSummary`)()
  const NodeCard = new Function(
    'jsx', 'jsxs', 'box', 'cn', 'Dot', 'Codicon', 'Vitals', 'GateActions', 'useTick',
    'fanItems', 'fanCounts', 'fanSummary', 'statusLabel', 'fmtDur',
    '$selNode', 'CARD_W', 'NODE_TONE', 'cardMotion', 'activityOf', 'HELD_GLYPH',
    'fanCardCounts', 'hasRecordedActivity',
    `${MODEL}${grab('NodeCard')}\nreturn NodeCard`
  )(jsx, jsxs, box, (...a) => a.filter(Boolean).join(' '), 'Dot', 'Codicon', 'Vitals', 'GateActions', () => {},
    fi.fanItems, fi.fanCounts, fanSummary, s => s || 'unknown', fmtDur, { set() {} }, 168,
    Object.fromEntries(['pending', 'running', 'held', 'done', 'failed', 'stopped', 'skipped'].map(s =>
      [s, { color: s, borderColor: s, shadow: null, shadowHover: null, calm: s !== 'running', ui: 'muted' }])),
    () => ({ cls: '', delay: undefined }), () => ({ idle: null }), '◇',
    new Function(`${constGrab('fanCardCounts')}\nreturn fanCardCounts`)(),
    new Function(`${constGrab('hasRecordedActivity')}\nreturn hasRecordedActivity`)())
  const render = (def, st) => NodeCard({ runId: 'r', def, st, gate: null, owner: {}, events: [], selected: false })
  const live = render(agent({ id: 'score' }), { status: 'running', metrics: route('anthropic/meridian-reasoner-5-5') })
  const cs = chips(live)
  assert.equal(cs.length, 1)
  assert.equal(cs[0].props['data-model'], 'served')
  assert.equal(chipText(cs[0]), 'serving meridian-reasoner-5-5', 'served != configured: the card names the served model')
  assert.ok(!texts(live).some(t => t.includes('worker-next')), 'the pin is not painted as the model that ran')
  assert.ok(texts(live).includes('score'), 'the node name stays')
  const pend = render(agent({ id: 'score' }), { status: 'pending' })
  assert.equal(chips(pend)[0].props['data-model'], 'configured', 'no attempt yet -> the pin, labelled')
  assert.ok(chipText(chips(pend)[0]).startsWith('configured '))
  const fan = render(agent({ id: 'gen', fanout: { items_from: 'x' } }), { status: 'running', metrics: route('anthropic/meridian-reasoner-5-5') })
  assert.ok(chips(fan).every(c => c.props['data-model'] === 'configured'), 'a fan parent is never promoted to an observed identity')
  const gateCard = render({ id: 'ok', type: 'gate', model: 'x' }, { status: 'pending' })
  assert.equal(chips(gateCard).length, 0, 'a gate carries no model')
}

// ---- 3. source law: no surface reads the pin except through modelOf -----------
{
  const outside = src.slice(0, src.indexOf('export function modelOf(')) + src.slice(src.indexOf('export function modelChip('))
  assert.ok(!/def\.(model|tier)\b(?!\/)/.test(outside.replace(/\/\/[^\n]*|\/\*[\s\S]*?\*\//g, '')),
    'only modelOf reads def.model/def.tier — every surface goes through the one projection')
  assert.ok(!/const modelTag\b/.test(src), 'the configured-as-observed modelTag word is gone')
}

console.log('ALL PASS test_model_route_o3 (served != configured, settled, unknown/non-agent, fan parent, separate arms, long ids, surfaces)')
