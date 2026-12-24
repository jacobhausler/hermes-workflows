// Pin: the directive card must never degrade to dead text when a refetch
// fails with cached data, and the never-fetched error card must keep a LIVE
// retry, not inert chrome. Root cause of the original flip-flop: `if (error)`
// ran BEFORE `if (!data)`, so any transient auth/transport blip evicted a good
// pill into `workflow ${id}` dead text — and the error span had no click
// affordance.
//
// RC11 round 4 (RC-11 + RC-18, REVISIONS O-2): the card is a flat card with
// word buttons, and the retry states speak the tri-state law:
//   - a valid id whose first read failed: 'Read failed' + a live 'Retry read'
//     + 'Retry availability unknown' (the old whole-card <button> is replaced);
//   - cached data over a failed refetch: the last good card, the stale phrase,
//     'Last good read retained · no work was retried', and a Retry read;
//   - a read the operator asked for that lands: 'Read restored just now · no
//     work was retried' — never a fabricated success;
//   - ONLY a malformed id is inert: no fetch, no control at all.
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { dirname, join } from 'node:path'
import { fileURLToPath } from 'node:url'
import { loadPlugin } from './lib/plugin_harness.mjs'

const here = dirname(fileURLToPath(import.meta.url))
const plugin = readFileSync(join(here, '..', 'desktop', 'plugin.js'), 'utf8')

// Brace-matched extraction of the REAL functions (house pattern).
function grab(marker) {
  const start = plugin.indexOf(marker)
  assert.notEqual(start, -1, `${marker} exists`)
  let depth = 0, end = start + marker.length - 1 // the body's opening brace
  for (; end < plugin.length; end++) {
    if (plugin[end] === '{') depth++
    else if (plugin[end] === '}' && --depth === 0) { end++; break }
  }
  return plugin.slice(start, end).replace(/^export /, '')
}
const bodySrc = grab('function DirectiveBody({ id }) {')
const cardSrc = grab('function DirectiveCard({ id }) {')
const inertSrc = grab('function DirectiveInert({ id }) {')
const raSrc = grab('export function retryAvailability(run) {')
const retryEvents = plugin.match(/^const RETRY_EVENTS = [^\n]+/m)[0]
// The terminal law is the MODULE's exported predicate — this file declares no
// copy of the vocabulary (w2-03).
const { runIsTerminal } = await loadPlugin()
const retryAvailability = new Function('runIsTerminal', `${retryEvents}\n${raSrc}; return retryAvailability`)(runIsTerminal)

const jsx = (type, props, key) => ({ type, props: props || {}, key })
const jsxs = (type, props, key) => ({ type, props: props || {}, key, many: true })
const walk = (n, fn) => {
  if (n == null || typeof n !== 'object') return
  if (Array.isArray(n)) return n.forEach(x => walk(x, fn))
  fn(n)
  walk(n.props?.children, fn)
}
const textOf = tree => {
  const out = []
  const w = n => {
    if (n == null) return
    if (typeof n === 'string') return out.push(n)
    if (Array.isArray(n)) return n.forEach(w)
    if (typeof n === 'object') w(n.props?.children)
  }
  w(tree)
  return out.join(' | ')
}
const buttons = tree => { const b = []; walk(tree, n => { if (n.type === 'button') b.push(n) }); return b }

function render(queryState, { asked = false } = {}) {
  const invalidated = []
  const sets = []
  let hook = 0
  const overrides = [undefined, asked] // [open, readAsked] in call order
  const useState = init => {
    const i = hook++
    const v = overrides[i] !== undefined ? overrides[i] : (typeof init === 'function' ? init() : init)
    return [v, nv => sets.push([i, nv])]
  }
  const fn = new Function(
    'jsx', 'jsxs', 'useQuery', 'useQueryClient', 'useValue', 'useTick', 'useState', 'useId',
    'host', '$selRun', 'Q', 'runQuery', '$fanOpen', '$fanItem', '$askGate',
    'largeHeldGate', 'graphDoorRun', 'GateModal',
    'directivePhrase', 'retryAvailability', 'directiveMeta', 'displayTitle', 'templateTag',
    'fanOpenFor', 'fanItems', 'fanPickedRow', 'DirectiveStrip', 'FanStrip', 'ThinkingDisclosure',
    `${bodySrc}; return DirectiveBody`
  )(
    jsx, jsxs, q => q, () => ({ invalidateQueries: q => invalidated.push(q) }), () => null, () => {}, useState, () => 'u1',
    { navigate: () => {} }, { set: () => {} }, ['hermes-workflows'], () => queryState, {}, {}, null,
    () => null, () => null, 'GateModal',
    (run, stale) => ({ text: stale ? 'STALE-PHRASE' : 'LIVE-PHRASE', ink: 'x' }), retryAvailability,
    () => ['META-CELL'], run => run.title || run.id, () => null,
    () => null, () => null, () => null, 'DirectiveStrip', 'FanStrip', 'ThinkingDisclosure'
  )
  return { out: fn({ id: 'wf-1' }), invalidated, sets }
}

// 1) data present + error present -> the CARD renders (data wins), not dead text.
{
  const { out } = render({ data: { id: 'wf-1', status: 'done' }, error: new Error('401'), isFetching: false })
  const text = textOf(out)
  assert.ok(!text.includes('workflow…'), 'cached data must not render the loading branch')
  assert.ok(!text.includes('Read failed'), 'cached data must not render the never-loaded error card')
  assert.ok(text.includes('STALE-PHRASE'), 'cached data over a refetch error renders the stale phrase (Cached directive 04: last-good kept, liveness never inferred)')
  assert.ok(text.includes('Last good read retained') && text.includes('no work was retried'),
    'data-wins-over-error is said in words: the read failed, the cache is retained, nothing was retried')
  assert.ok(buttons(out).some(b => b.props.children === 'Retry read'), 'a cached card keeps a live Retry read')
}

// 1b) clean fetch (no error) -> the same card WITHOUT the stale words; word
// buttons, never glyph-only affordances.
{
  const { out } = render({ data: { id: 'wf-1', status: 'done' }, error: null, isFetching: false })
  const text = textOf(out)
  assert.ok(text.includes('LIVE-PHRASE') && text.includes('META-CELL'), 'clean card renders the phrase and the meta line')
  assert.ok(!text.includes('Last good read retained'), 'no cache words without a fetch error')
  const labels = buttons(out).map(b => b.props.children)
  assert.deepEqual(labels, ['Expand', 'Open full view ↗'], `collapsed card: outlined word buttons only (${labels})`)
  const expand = buttons(out).find(b => b.props.children === 'Expand')
  assert.equal(expand.props['aria-label'], 'Expand workflow card')
  assert.equal(expand.props['aria-expanded'], false)
  assert.ok(!labels.some(l => /^[▸▾↗]$/.test(l)), 'no glyph-only control survives')
}

// 2) no data ever + error -> the BEFORE card: id visible, neutral 'Read
// failed', the tri-state 'unknown', and a LIVE Retry read that invalidates.
{
  const { out, invalidated, sets } = render({ data: undefined, error: new Error('401'), isFetching: false })
  assert.notEqual(out.type, 'button', 'the error card is a card with a control, not a whole-card button')
  const text = textOf(out)
  assert.ok(text.includes('wf-1'), 'error card keeps the id visible')
  assert.ok(text.includes('Read failed') && text.includes('No record loaded') && text.includes('401'), 'the card says what failed')
  assert.ok(text.includes('Retry availability unknown'), 'the tri-state answer the record cannot give yet: unknown')
  const retry = buttons(out).find(b => b.props.children === 'Retry read')
  assert.ok(retry, 'the never-loaded card is clickable — never inert chrome')
  retry.props.onClick({})
  assert.equal(invalidated.length, 1, 'click invalidates the run query (re-read)')
  assert.deepEqual(invalidated[0].queryKey, ['hermes-workflows', 'run', 'wf-1'])
  assert.deepEqual(sets, [[1, true]], 'the click records that the operator asked for this read')
}

// 3) no data, no error -> quiet loading span (unchanged copy).
{
  const { out } = render({ data: undefined, error: null, isFetching: false })
  assert.equal(out.type, 'span')
  assert.equal(out.props.children, 'workflow…')
}

// 4) error card while re-reading: the control says so and cannot double-fire.
{
  const { out } = render({ data: undefined, error: new Error('401'), isFetching: true })
  const b = buttons(out).find(x => x.props.children === 'Reading…')
  assert.ok(b && b.props.disabled === true, 'the in-flight read shows Reading… and is disabled')
}

// 5) AFTER (frame 09): the asked read landed — a receipt, never a success claim.
{
  const { out } = render({ data: { id: 'wf-1', status: 'held' }, error: null, isFetching: false }, { asked: true })
  const text = textOf(out)
  assert.ok(text.includes('Read restored just now') && text.includes('no work was retried'), `after-receipt in words: ${text}`)
  assert.doesNotMatch(text, /succe|resumed|retried successfully/i, 'no fabricated success, no resume claim')
}

// 6) the tri-state retry-availability law.
{
  assert.equal(retryAvailability(null).state, 'unknown', 'no record: unknown — a failure alone is not permission')
  assert.equal(retryAvailability({ status: 'done', nodes: { a: { status: 'done' } } }), null, 'nothing failed: the card stays quiet')
  const settled = retryAvailability({ status: 'failed', nodes: { a: { status: 'failed', attempts: 2 } } })
  assert.equal(settled.state, 'ineligible')
  assert.equal(settled.label, 'Retry unavailable')
  assert.match(settled.reason, /^2 recorded attempts$/, 'the exact attempt count')
  const redrive = retryAvailability({ status: 'running', nodes: { h: { status: 'running', attempts: 2 } },
    events: [{ event: 'node.retrying', node: 'h', attempt: 2 }] })
  assert.equal(redrive.state, 'eligible', 'the engine re-drive receipt for a live node is eligible')
  assert.match(redrive.reason, /acceptance is not a result/, 'eligible never claims the new attempt finished')
  assert.equal(retryAvailability({ status: 'running', nodes: { h: { status: 'failed' } } }).state, 'unknown',
    'a failed node in a live run with no receipt: unknown')
  assert.equal(retryAvailability({ status: 'running', nodes: { h: { status: 'failed' } },
    events: [{ event: 'node.retry_refused', node: 'h' }] }).state, 'ineligible', 'a refused re-drive is ineligible')
  assert.equal(retryAvailability({ status: 'running', nodes: { h: { status: 'done' } },
    events: [{ event: 'node.retrying', node: 'h', attempt: 2 }] }), null, 'a re-drive that already settled is no longer pending')
}

// 7) DirectiveCard: the mount root carries the theme remap; ONLY a malformed
// id is inert (ROUND11 contradictions[0]).
{
  const card = new Function('jsx', 'jsxs', 'ID_OK', 'PolishStyles', 'DirectiveBody', 'DirectiveInert', `${cardSrc}; return DirectiveCard`)(
    jsx, jsxs, /^[\w.-]+$/, 'PolishStyles', 'DirectiveBody', 'DirectiveInert')
  const good = card({ id: 'wf-1' })
  assert.match(good.props.className, /\bwf-rc11-root\b/, 'the card mounts inside the plugin root, so no host accent leaks in')
  assert.ok(good.props.children.some(c => c && c.type === 'DirectiveBody'), 'a valid id mounts the live body')
  const bad = card({ id: 'not/a/valid/run' })
  assert.ok(bad.props.children.some(c => c && c.type === 'DirectiveInert'), 'a malformed id mounts the inert card')
  assert.ok(!bad.props.children.some(c => c && c.type === 'DirectiveBody'), 'a malformed id is never fetched')
  const inert = new Function('jsx', 'jsxs', `${inertSrc}; return DirectiveInert`)(jsx, jsxs)({ id: 'not/a/valid/run' })
  assert.equal(buttons(inert).length, 0, 'inert is action ABSENT, not action disabled')
  const t = textOf(inert)
  assert.ok(t.includes('::workflow{id="not/a/valid/run"}'), 'the malformed text is shown back verbatim')
  assert.ok(t.includes('No fetch, retry or execution action is attached to malformed text.'))
}

console.log('ALL PASS: directive card — data wins over error, the never-loaded card retries, tri-state retry law, malformed is inert')
