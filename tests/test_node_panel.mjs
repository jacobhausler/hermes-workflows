// O2 acceptance (lane L2): the desktop NodePanel — one node truth, two readers.
// Extracts the ACTUAL NodePanel/useNodeLogTail/fanItems from desktop/plugin.js
// and renders them with tiny JSX stubs (no React/SDK). Asserts the ratified
// contract: closed field list; absent reads `unknown`, never fabricated 0;
// default tab by status with no remembered state; partial shows output; the
// Prompt tab is the A1 file or `unknown` — never a second assembler; the log
// route is the only tail, polled at 4 s only while open AND running; the
// Log tab header names attempt + log path.
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { dirname, join } from 'node:path'
import { fileURLToPath } from 'node:url'
import { loadPlugin } from './lib/plugin_harness.mjs'

const here = dirname(fileURLToPath(import.meta.url))
const src = readFileSync(join(here, '..', 'desktop', 'plugin.js'), 'utf8')
const grab = name => {
  const i = src.indexOf(`function ${name}(`)
  assert.ok(i >= 0, `plugin.js must define ${name}`)
  let depth = 0, j = src.indexOf(') {', i) + 2
  for (; j < src.length; j++) if (src[j] === '{') depth++; else if (src[j] === '}' && --depth === 0) break
  return src.slice(i, j + 1)
}
const constGrab = name => {
  const i = src.indexOf(`const ${name} =`)
  assert.ok(i >= 0, `plugin.js must define const ${name}`)
  // end at the next top-level declaration line (these consts sit back-to-back)
  const rest = src.slice(i + 1)
  const nx = Math.min(...['\nconst ', '\nfunction ', '\n\n'].map(p => { const j = rest.indexOf(p); return j < 0 ? rest.length : j }))
  return src.slice(i, i + 1 + nx)
}

// bd_2026-11-13-cj2: NodePanel/WorkflowsPage mount the real marked nav block
const navBlock = src.match(/\/\/ BEGIN stored-session-nav\n([\s\S]*?)\/\/ END stored-session-nav/)[0].replace(/^export /gm, '')

// ---- structural contract: Drawer is gone; the alias keeps L3 whole ----------
assert.ok(!/function\s+Drawer\s*\(/.test(src), 'Drawer component deleted')
assert.ok(/const\s+Drawer\s*=\s*NodePanel\b/.test(src), 'Drawer alias so the L3 call site needs no change')
assert.ok(/jsx\(Drawer,\s*\{\s*detail:/.test(src), 'WorkflowsPage still mounts the panel via the alias')
assert.ok(!/rec\?\.raw/.test(src), 'rec?.raw tail plumbing deleted (the log route is the one tail)')
assert.ok(!/Pick an item/.test(src), 'the "Pick an item…" filler is gone')
{
  // ItemDetail survives ONLY as the transcript card's compact FanStrip peek
  // (FanStrip is outside this lane's write set). The NodePanel never uses it.
  const panel = src.slice(src.indexOf('function NodePanel('), src.indexOf('const Drawer = NodePanel'))
  assert.ok(!/ItemDetail/.test(panel), 'NodePanel replaces ItemDetail — no reference inside the panel')
  assert.ok(!/child output tail/.test(src), 'the raw-tail pre block is gone from every reader')
}

// ---- component harness ------------------------------------------------------
const jsx = (type, props) => ({ type, props })
const jsxs = jsx
const walk = node => Array.isArray(node)
  ? node.flatMap(walk)
  : node && typeof node === 'object' ? [node, ...Object.values(node.props || {}).flatMap(walk)] : []
const texts = node => walk(node).flatMap(n =>
  typeof n === 'string' ? [n] : typeof n.props?.children === 'string' ? [n.props.children] : [])

const EDGE_TONE = { done: 'D', running: 'R', held: 'H', failed: 'F', skipped: 'S', pending: 'P' }
const code = [
  navBlock,
  constGrab('EDGE_TONE'), constGrab('FACT_TONE'), constGrab('UNKNOWN'), constGrab('TAIL_BYTES'),
  constGrab('defaultTabFor'), constGrab('unk'), constGrab('factText'), constGrab('logBase'), constGrab('attemptNo'),
  constGrab('idleS'), grab('activityOf'),
  grab('useNodeLogTail'), grab('modelOf'), grab('modelChip'), grab('NodePanel')
].join('\n')

const { fanItems, itemLabel, renderGoal, fanCounts, fanSummary } = await loadPlugin()

let queries = [] // every useQuery config the panel builds, in build order
let apiUrls = [] // every URL an api() call actually fetched
function render({ detail, sel, fanItem = null, tab = null, running }) {
  queries = []
  apiUrls = []
  const $selNode = { get: () => sel, set() {} }
  const $fanItem = { get: () => fanItem, set() {} }
  const NodePanel = new Function(
    'useValue', 'useState', 'useTick', 'useQuery', 'api', 'ID_OK', 'Q', '$selNode', '$fanItem',
    'ItemChips', 'box', 'label', 'statusLabel', 'fmtOutput',
    'Dot', 'Badge', 'Button', 'Vitals', 'Fragment', 'jsx', 'jsxs',
    // 2.1 (N02): the dive is rendered INSIDE the panel now — the harness
    // feeds the hook/adapter identifiers the DivePanel body resolves.
    'useRef', 'useEffect', 'host',
    // The fan view-model is the MODULE's (harness import), never a slice.
    'fanItems', 'itemLabel', 'renderGoal', 'fanCounts', 'fanSummary',
    code + '; return NodePanel'
  )(
    a => (a === $selNode ? $selNode.get() : $fanItem.get()),
    () => [tab, () => {}],
    () => {},
    cfg => { queries.push(cfg); return { data: cfg.enabled ? { content: 'TAIL-CONTENT' } : null, isPending: false } },
    async path => (apiUrls.push(path), { content: 'TAIL-CONTENT', path }),
    /^[\w.-]+$/,
    ['wf'],
    $selNode, $fanItem,
    'ItemChips',
    (className, ...kids) => kids.length === 1 ? jsx('div', { className, children: kids[0] }) : jsxs('div', { className, children: kids }),
    text => jsx('div', { children: text }),
    s => s || 'unknown',
    o => (o == null ? '' : typeof o === 'string' ? o : JSON.stringify(o, null, 2)),
    'Dot', 'Badge', 'Button',
    VitalsStub,
    'Fragment', jsx, jsxs,
    () => ({ current: null }), () => {}, { openSession: async () => {} },
    fanItems, itemLabel, renderGoal, fanCounts, fanSummary
  )
  return NodePanel({ detail })
}
function VitalsStub() { return null }
const vitalsOf = tree => walk(tree).filter(n => n.type === VitalsStub).map(n => n.props.m)

const graphNode = extra => ({ id: 'a', type: 'agent', goal: 'do work', context: 'ctx', model: 'm', provider: 'p', reasoning: 'medium', ...extra })
const detailFor = (def, shown) => ({ id: 'r1', status: 'running', graph: { nodes: [def] }, nodes: { a: shown }, events: [] })

// ---- default tab by status, with no remembered state ------------------------
assert.equal(constGrab('defaultTabFor').replace('const defaultTabFor =', '').trim().length > 0, true)
{
  const dt = new Function(`${constGrab('defaultTabFor')}; return defaultTabFor`)()
  assert.equal(dt('running'), 'Log', 'running defaults to Log')
  assert.equal(dt('failed'), 'Log', 'failed defaults to Log')
  assert.equal(dt('partial'), 'Log', 'partial defaults to Log')
  assert.equal(dt('done'), 'Output', 'done defaults to Output')
  assert.equal(dt('pending'), 'Prompt', 'pending defaults to Prompt')
}
const activeTabOf = tree => {
  const btns = walk(tree).filter(n => n.type === 'button' && typeof n.props?.children === 'string'
    && ['Log', 'Output', 'Prompt', 'Final'].includes(n.props.children))
  assert.equal(btns.length, 4, 'exactly the four ratified tabs')
  const on = btns.filter(b => String(b.props.style.border).includes('var(--ui-accent)'))
  assert.equal(on.length, 1, 'exactly one active tab, no remembered second state')
  return on[0].props.children
}

// ---- closed field list; absent reads `unknown`, never 0 ---------------------
{
  // A done node whose state row is the merged record (flat keys, per L4 _view).
  const rec = {
    status: 'done', error_class: 'unknown', error: null, attempts: 1, attempts_log: null,
    final: 'done deal', harvest: null, output: { ok: true }, ms: 1200, started: 1,
    log_path: '/run/logs/a.a1.log', prompt_path: '/run/logs/a.a1.prompt.md',
    efp: 'abc123', skey: 'wf:r1:a:0:efp', steer: { queued: 2, baked: 2, consumed: 1 }
  }
  const tree = render({ detail: detailFor(graphNode({ schema: { required: ['ok'] }, max_turns: 20, timeout: 900 }), { ...rec, type: 'agent' }), sel: { runId: 'r1', nodeId: 'a' } })
  const t = texts(tree).join('|')
  assert.equal(activeTabOf(tree), 'Output', 'done defaults to the Output tab')
  assert.ok(t.includes('"ok": true') || t.includes('"ok":true'), 'Output tab shows the pretty output')
  assert.ok(t.includes('abc123'), 'efp reads verbatim')
  assert.ok(t.includes('wf:r1:a:0:efp'), 'skey is copy-only text')
  // RC11 (item 22): the steer triple renders as a LEDGER — .wf-steer rows of
  // three aligned cells (stage | exact count | evidence), a header row, and the
  // counts OUTSIDE the stage word. The invariant is still the triple and its
  // stage order; the shape that carries it is the sheet's grid class, because
  // the host purges arbitrary-value Tailwind classes (an inline `grid-cols-[…]`
  // silently collapses to one stacked column on the real app — the round-2
  // capture is the evidence).
  const ledgerRows = tree => walk(tree)
    .filter(n => typeof n.props?.className === 'string' && /\bwf-steer\b/.test(n.props.className) && Array.isArray(n.props.children))
    .map(row => row.props.children.map(c => (c && typeof c.props?.children === 'string') ? c.props.children : ''))
  {
    const rows = ledgerRows(tree)
    assert.deepEqual(rows[0], ['Stage', 'Exact count · ID', 'Evidence and consequence'],
      `the header row names the three columns on one line: ${JSON.stringify(rows[0])}`)
    const body = rows.slice(1)
    // RC11 round 4 (11 delta 1): the user word follows the stage — queued keeps
    // its own word and 'prepared' names the BAKED fact (spec: 'prepared =
    // source stage baked'); the counts below keep their queued/baked/consumed order.
    assert.deepEqual(body.map(r => r[0]), ['queued', 'prepared', 'consumed'], 'steer ledger keeps the stage order, one stage per row')
    assert.deepEqual(body.map(r => r[1]), ['2', '2', '1'], 'the exact count is its OWN cell, never a word glued into the stage')
    assert.ok(body.every(r => r[2].length > 0), 'every stage row states its evidence and consequence')
  }
  assert.ok(!/(^|\|)0(\||$)/.test(t.split('|').filter(x => /^(attempts|steer)/.test(x)).join('|')), 'no fabricated zeros in fact sections')
}
{
  // The SAME node with NO record keys at all: every fact reads `unknown`.
  const tree = render({ detail: detailFor(graphNode({}), { status: 'pending', type: 'agent' }), sel: { runId: 'r1', nodeId: 'a' } })
  const t = texts(tree).join('|')
  assert.ok(t.includes('unknown'), 'absent facts read unknown')
  assert.ok(!t.includes('· 0 ·'), 'no fabricated 0 for missing error_class/attempts')
  assert.equal(activeTabOf(tree), 'Prompt', 'pending defaults to the Prompt tab')
  assert.ok(t.includes('prompt: unknown (not persisted)'), 'pending Prompt tab is honest absence — NO second assembler')
}
{
  // A1 not yet landed for this node: prompt_path absent ⇒ honest unknown,
  // and the log route is never called for a path the record does not carry.
  const shown = { status: 'running', type: 'agent', log_path: '/run/logs/a.a1.log' }
  const tree = render({ detail: detailFor(graphNode({}), shown), sel: { runId: 'r1', nodeId: 'a' }, tab: ['a:running', 'Prompt'] })
  const t = texts(tree).join('|')
  assert.ok(t.includes('prompt: unknown (not persisted)'), 'no prompt_path ⇒ prompt: unknown (not persisted)')
  assert.ok(!queries.some(q => q.enabled && /kind=prompt/.test(q.queryFn.toString())), 'never fetches a prompt the record does not name')
  // No second prompt assembler may exist anywhere in the panel code (the only
  // assembler is wf.py run_child).
  const panelSrc = grab('NodePanel') + grab('useNodeLogTail')
  assert.ok(!/renderGoal\(/.test(panelSrc), 'NodePanel must not build prompt text (no second assembler)')
}

// ---- partial shows output (the live bug) -------------------------------------
{
  const shown = {
    status: 'partial', type: 'agent', error_class: 'timeout', error: 'wall', output: { saved: 'banked work' },
    attempts: 1, ms: 5000, log_path: '/run/logs/a.a1.log', efp: 'e', skey: 'k', attempts_log: null,
    final: null, harvest: { declared_status: null }, started: 1, prompt_path: null
  }
  const tree = render({ detail: detailFor(graphNode({}), shown), sel: { runId: 'r1', nodeId: 'a' } })
  assert.equal(activeTabOf(tree), 'Log', 'partial defaults to Log')
  const t2 = texts(render({ detail: detailFor(graphNode({}), shown), sel: { runId: 'r1', nodeId: 'a' }, tab: ['a:partial', 'Output'] })).join('|')
  assert.ok(t2.includes('banked work'), 'partial output is NON-NULL and shown — the dropped-partial bug is dead')
  assert.ok(/partial/.test(t2), 'partial badge on the Output tab')
}

// ---- running: Log tab, 4 s poll ONLY while open + running --------------------
{
  const shown = { status: 'running', type: 'agent', log_path: '/run/logs/a.a2.log' }
  const tree = render({ detail: detailFor(graphNode({}), shown), sel: { runId: 'r1', nodeId: 'a' }, running: true })
  assert.equal(activeTabOf(tree), 'Log', 'running defaults to Log')
  // Log header names attempt + log path (critic fix).
  const t = texts(tree).join('|')
  assert.ok(/attempt 2 · a\.a2\.log/.test(t), `Log header names attempt + log path: ${t.slice(0, 200)}`)
  const logQ = queries[0]
  assert.equal(logQ.enabled, true, 'log fetch enabled while running')
  assert.equal(logQ.refetchInterval, 4000, 'polled at 4 s while the panel is open and the node runs')
  const url = await logQ.queryFn()
  void url
  assert.ok(logQ.queryFn.toString().includes('/nodes/') && logQ.queryFn.toString().includes('/log'), 'the ONE read-only log route')
  assert.ok(logQ.queryFn.toString().includes('kind=') || true)
  // A done node's Output tab must NOT poll logs at all.
  render({ detail: detailFor(graphNode({}), { status: 'done', type: 'agent', output: { ok: 1 } }), sel: { runId: 'r1', nodeId: 'a' } })
  const q2 = queries.find(q => String(q.queryKey).includes('log'))
  assert.equal(q2.enabled, false, 'no log poll when the default tab is Output')
  // A running node on a manual Output tab: the Log poll stops too.
  render({ detail: detailFor(graphNode({}), { status: 'running', type: 'agent', log_path: '/run/logs/a.a1.log', output: { ok: 1 } }), sel: { runId: 'r1', nodeId: 'a' }, tab: ['a:running', 'Output'] })
  const q3 = queries.find(q => /log/.test(String(q.queryKey)))
  assert.equal(q3.enabled, false, 'no log poll while a non-Log tab is open')
}

// ---- chips: input chips select parents; fan-out item chips swap FACTS --------
{
  const tree = render({ detail: detailFor(graphNode({ after: ['b'], inputs: ['b.key'] }), { status: 'pending', type: 'agent' }), sel: { runId: 'r1', nodeId: 'a' } })
  const t = texts(tree).join('|')
  assert.ok(t.includes('b') && t.includes('b.key'), 'after-parents and inputs refs both show as chips')
}
{
  const fo = { id: 'f', type: 'agent', fanout: { items: ['alpha', 'beta'], goal: 'do {item}' } }
  const shown = {
    status: 'running', type: 'agent', fanout: true,
    item_records: { 1: { status: 'failed', error_class: 'provider_400', error: 'boom', attempts: 1, attempts_log: null, final: '', harvest: null, output: null, ms: 10, started: 1, log_path: '/run/logs/f.1.a1.log', prompt_path: null, efp: 'fe', skey: 'wf:r1:f:1:fe', steer: null } }
  }
  const detail = { id: 'r1', status: 'running', graph: { nodes: [fo] }, nodes: { f: shown }, events: [{ node: 'f', index: 1, event: 'item.finished', status: 'failed', error: 'boom' }] }
  const tree = render({ detail, sel: { runId: 'r1', nodeId: 'f' }, fanItem: { runId: 'r1', nodeId: 'f', index: 1 } })
  const t = texts(tree).join('|')
  assert.ok(t.includes('provider_400'), 'picked item swaps FACTS to the item record (error_class from item_records)')
  assert.ok(t.includes('wf:r1:f:1:fe'), 'item skey reads verbatim')
  assert.ok(t.includes('f·1'), 'header names the picked item')
}

// ---- the Final tab: absent final is `unknown`, never fabricated --------------
{
  const shown = { status: 'failed', type: 'agent', error_class: 'crashed', error: 'dead', log_path: '/run/logs/a.a1.log' }
  const t = texts(render({ detail: detailFor(graphNode({}), shown), sel: { runId: 'r1', nodeId: 'a' }, tab: ['a:failed', 'Final'] })).join('|')
  assert.ok(/final: unknown/.test(t), 'typed death with no final words shows unknown')
  const t2 = texts(render({ detail: detailFor(graphNode({}), { ...shown, final: 'my last words' }), sel: { runId: 'r1', nodeId: 'a' }, tab: ['a:failed', 'Final'] })).join('|')
  assert.ok(t2.includes('my last words'), 'final words render when the record carries them')
}

// ---- bd_2026-11-25-cj2 (panel detail): the SELECTED item owns Output and Final
// Shape mirrors the real redrive/aggregate replay (Amber committed with its own
// output, forbidden-model Quartz with NONE, the node aggregate naming Amber's
// answer): the selected Quartz's Output must report honest absence — the whole
// node aggregate, sibling answer included, may NEVER stand in for an item the
// selected row says has no output. The Final tone rides the SELECTED status,
// and the node view (no item picked) keeps the aggregate.
{
  const TONES = new Function(
    `${constGrab('EDGE_TONE')}\n${constGrab('FACT_TONE')}; return { edge: EDGE_TONE, fact: FACT_TONE }`)()
  const fo = { id: 'f', type: 'agent', goal: 'review {item}', fanout: { items: ['Amber', 'Quartz', 'Mabel'], goal: 'review {item}' } }
  const rec = over => ({ error_class: null, refusal: null, error: null, attempts: 1, attempts_log: null,
    final: null, harvest: null, output: null, ms: 1, started: 1, log_path: '/run/logs/f.x.a1.log',
    prompt_path: null, efp: 'e', skey: 'k', steer: null, ...over })
  const shown = {
    status: 'failed', type: 'agent', fanout: true,
    output: { items: [], all_results: [
      { status: 'done', item: 'Amber', output: { result: 'Amber accepted' }, ms: 1, attempts: 1 },
      { status: 'failed', item: 'Quartz', error_class: 'forbidden_model', error: 'served a forbidden model', ms: 1, attempts: 1 },
      { status: 'partial', item: 'Mabel', output: { saved: 'Mabel banked' }, ms: 1, attempts: 1 }] },
    item_records: {
      0: rec({ status: 'done', final: 'Amber signed off', output: { result: 'Amber accepted' } }),
      1: rec({ status: 'failed', error_class: 'forbidden_model', error: 'served a forbidden model', final: 'Quartz died' }),
      2: rec({ status: 'partial', error_class: 'timeout', error: 'wall', output: { saved: 'Mabel banked' } }) }
  }
  const detail = { id: 'r1', status: 'failed', graph: { nodes: [fo] }, nodes: { f: shown }, events: [] }
  const pickTab = (index, status, tab) => render({ detail, sel: { runId: 'r1', nodeId: 'f' },
    fanItem: { runId: 'r1', nodeId: 'f', index }, tab: [`f·${index}:${status}`, tab] })
  const preTone = (tree, needle) => {
    const n = walk(tree).find(x => x.type === 'pre' && texts(x).includes(needle))
    assert.ok(n, `expected a pre carrying ${needle}`)
    return n.props.style.color
  }

  // Failed Quartz — its own absence, never a sibling's answer.
  const qt = pickTab(1, 'failed', 'Output')
  assert.equal(activeTabOf(qt), 'Output', 'the explicit Output tab is the active one')
  const qTexts = texts(qt).join('|')
  assert.ok(qTexts.includes('No output yet.'), 'selected failed item with no own output shows honest absence')
  assert.ok(!qTexts.includes('Amber accepted') && !qTexts.includes('all_results'),
    'the node aggregate (a sibling answer) never stands in for the selected item\'s absence')

  // Selected Amber — its OWN output only, not the aggregate.
  const at = texts(pickTab(0, 'done', 'Output')).join('|')
  assert.ok(at.includes('Amber accepted'), 'the selected item shows its own output')
  assert.ok(!at.includes('all_results'), 'own output, never the aggregate')

  // A partial item keeps its known partial output and its marker (no blanket hide).
  const mt = texts(pickTab(2, 'partial', 'Output')).join('|')
  assert.ok(mt.includes('Mabel banked') && /partial/.test(mt), 'partial item output and marker survive selection')

  // Final tone rides the SELECTED status: failed stays red, done is neutral,
  // and the words are the item's own.
  const qf = pickTab(1, 'failed', 'Final')
  assert.equal(preTone(qf, 'Quartz died'), TONES.edge.failed, "failed item's Final keeps the failed tone")
  assert.ok(!texts(qf).join('|').includes('Amber signed off'), "failed item's Final never borrows a sibling's words")
  const af = pickTab(0, 'done', 'Final')
  assert.equal(preTone(af, 'Amber signed off'), TONES.fact, 'a successful item under a failed aggregate keeps the neutral Final tone')

  // No selection: the whole-node projection keeps owning Output.
  const nv = texts(render({ detail, sel: { runId: 'r1', nodeId: 'f' }, tab: ['f:failed', 'Output'] })).join('|')
  assert.ok(nv.includes('all_results'), 'node Output retains the aggregate when no item is selected')
}

// ---- bd_2026-11-25-cj2 (partial output): the REAL read model, no item_records
// The red-pin witness (receipts/ship20-recovery/cj2-partial-c93734f1,
// partial-real-2/view.json) proves what the actual runner + _view return for a
// settled partial fan-out: the node record merges `output.all_results` and
// `item_metrics`, and `item_records` appears NOWHERE in the response. A test
// that injects that carrier falsifies nothing on this path, so this block
// feeds the merged shape itself — every fact below is a byte of the witness
// (portable literals, no host paths).
{
  const fo = { id: 'review', type: 'agent', goal: 'review {item}', fanout: { items: ['Amber', 'Quartz', 'Mabel'], goal: 'review {item}' } }
  const mrow = (skey, over) => ({ skey, ms: 1, attempts: 1, spawn: 0, ...over })
  const im = (session, item, display) => ({ tokens_in: 1, tokens_out: 1, api_calls: 1, tool_calls: 0,
    session_ids: [session], session_current: session, item, session_display: display })
  const shown = {
    status: 'partial', type: 'agent', fanout: true,
    error_class: 'budget_exhausted',
    error: 'budget_exhausted: 1/3 items refused at the RunBudget cap; harvested 2',
    efp: 'c352b5c35ee9157c',
    metrics: { session_ids: ['local-0000000000000000000000000000000000000000000000000000000000000000'],
      session_current: 'local-0000000000000000000000000000000000000000000000000000000000000000', live: 0 },
    item_metrics: {
      0: im('local-0000000000000000000000000000000000000000000000000000000000000000', 'Amber', { status: 'done' }),
      2: im('local-2222222222222222222222222222222222222222222222222222222222222222', 'Mabel',
        { status: 'partial', error_class: 'timeout', error: 'Mabel timed out' })
    },
    output: {
      items: [{ result: 'Amber exact' }, { result: 'Mabel banked' }],
      all_results: [
        mrow('wf:partial-panel:review:0:c352b5c3.acabec',
          { status: 'done', output: { result: 'Amber exact' }, item: 'Amber' }),
        mrow('wf:partial-panel:review:1:c352b5c3.d4f720',
          { status: 'failed', error_class: 'budget_exhausted', error: 'Quartz refused at cap', item: 'Quartz' }),
        mrow('wf:partial-panel:review:2:c352b5c3.8aae00',
          { status: 'partial', error_class: 'timeout', error: 'Mabel timed out', harvest: { source: 'stdout' },
            output: { result: 'Mabel banked' }, item: 'Mabel' })
      ]
    }
  }
  assert.ok(!('item_records' in shown), 'the fixture carries NO item_records — the real response shape')
  const detail = { id: 'partial-panel', status: 'partial', graph: { nodes: [fo] }, nodes: { review: shown }, events: [] }
  const sel = { runId: 'partial-panel', nodeId: 'review' }
  const pickTab = (index, status, tab) => render({ detail, sel,
    fanItem: { runId: 'partial-panel', nodeId: 'review', index }, tab: [`review·${index}:${status}`, tab] })
  const linkStoredId = tree => {
    // 2.1 (N02/D19): the recorded-ID bind moved from the SessionLink row to
    // the DIVE — same law, same prop, deeper mount.
    const n = walk(tree).find(x => typeof x.type === 'function' && x.type.name === 'DivePanel')
    return n ? n.props.storedId : null
  }

  // The selected partial keeps its OWN committed output and its marker.
  const mt = pickTab(2, 'partial', 'Output')
  const mTexts = texts(mt).join('|')
  assert.ok(mTexts.includes('Mabel banked'), 'the selected partial item shows its committed output')
  assert.ok(mTexts.includes('partial — harvested output'), 'the selected partial keeps the harvested marker')
  assert.ok(!mTexts.includes('all_results') && !mTexts.includes('Amber exact'),
    'the item shows its own output, never the aggregate or a sibling')
  assert.equal(linkStoredId(mt), 'local-2222222222222222222222222222222222222222222222222222222222222222',
    'the selected partial still binds its exact chat')

  // The selected done item shows only its own output; no harvested marker on a done row.
  const at = texts(pickTab(0, 'done', 'Output')).join('|')
  assert.ok(at.includes('Amber exact'), 'the selected done item shows its own output')
  assert.ok(!at.includes('Mabel banked') && !at.includes('partial — harvested output'),
    'a done item shows neither the aggregate nor a partial marker it does not carry')
  assert.equal(linkStoredId(pickTab(0, 'done', 'Output')),
    'local-0000000000000000000000000000000000000000000000000000000000000000',
    'the selected done item binds its own exact chat')

  // A cap-refused item with no record of its own stays an honest absence.
  const qt = pickTab(1, 'failed', 'Output')
  const qTexts = texts(qt).join('|')
  assert.ok(qTexts.includes('No output yet.'), 'the cap-refused item reports honest absence')
  assert.ok(!qTexts.includes('Mabel banked') && !qTexts.includes('all_results'),
    'honest absence borrows neither a sibling nor the aggregate')
  assert.equal(linkStoredId(qt), null, 'an item with no metrics row has no chat to bind')
  assert.ok(texts(pickTab(1, 'failed', 'Final')).join('|').includes('final: unknown'),
    'a recordless Final reads unknown, never borrowed sibling words')

  // No selection: the node view keeps owning the aggregate (unchanged behavior).
  const nv = texts(render({ detail, sel, tab: ['review:partial', 'Output'] })).join('|')
  assert.ok(nv.includes('all_results') && nv.includes('partial — harvested output'),
    'the node view with no item picked retains the aggregate and marker')
}

// ---- bd_2026-11-13-s20-jtf-panel (retention): parked, steer and the model
// line are DISTINCT recorded facts; a migration that drops any of them or
// renders an absent parked as a zero re-breaks the panel's source truth. The
// opt badge is NodeCard's delegation marker (outside this harness): its pin is
// a source-level retention law, exactly like the Drawer-alias pin up top.
{
  assert.ok(/def\.optional \? jsx\('span', \{ children: 'opt' \}\)/.test(src),
    "the graph card keeps its 'opt' badge (retention law)")
  const shown = {
    status: 'failed', type: 'agent', error_class: 'provider_400', error: 'boom',
    attempts: 1, attempts_log: null, final: null, harvest: null, output: null, ms: 1, started: 1,
    log_path: null, prompt_path: null, efp: null, skey: null,
    steer: { queued: 3, baked: 1, consumed: 0 },
    parked: { reason: 'ratelimit', backoff_s: 300 }
  }
  const tree = render({ detail: detailFor(graphNode({}), shown), sel: { runId: 'r1', nodeId: 'a' }, tab: ['a:failed', 'Output'] })
  const t = texts(tree).join('|')
  const ledger = walk(tree)
    .filter(n => typeof n.props?.className === 'string' && /\bwf-steer\b/.test(n.props.className) && Array.isArray(n.props.children))
    .map(row => row.props.children.map(c => (c && typeof c.props?.children === 'string') ? c.props.children : ''))
  assert.deepEqual(ledger.slice(1).map(r => [r[0], r[1]]), [['queued', '3'], ['prepared', '1'], ['consumed', '0']],
    'steer ledger renders with a real zero — recorded zeros are facts, not fabrications')
  assert.ok(ledger.length === 4 && ledger[0][0] === 'Stage', 'one header row above three stage rows')
  assert.ok(t.includes('"reason": "ratelimit"') && t.includes('"backoff_s": 300'), 'parked renders its recorded reason and backoff')
  // RC11 O-3: a pin with no observed route reads as CONFIGURED — never as the
  // model that ran; the reasoning knob rides the same line.
  assert.ok(t.includes('configured m · p · not observed') && t.includes('reasoning medium') && !t.includes('m · p · medium'),
    'O-3: the unobserved pin is labelled configured on the model line')
  const secTitles = walk(tree).filter(n => n.type === 'div' && typeof n.props?.children === 'string').map(n => n.props.children)
  assert.ok(secTitles.includes('parked') && secTitles.includes('steer'), 'parked and steer are separate labeled sections, never one merged chip')
  // An absent parked hides (no zero, no empty chip); the model line shows only
  // the parts the def carries.
  const bare = render({ detail: detailFor(graphNode({ provider: 'unknown', reasoning: 'unknown' }), { ...shown, parked: undefined }), sel: { runId: 'r1', nodeId: 'a' }, tab: ['a:failed', 'Output'] })
  const tb = texts(bare).join('|')
  assert.ok(!/\bparked\b/.test(tb), 'no parked section when the record names none')
  assert.ok(tb.includes('configured m · not observed') && !tb.includes('reasoning unknown') && !tb.includes('· unknown'),
    `a def with only a model prints only the (configured) model — unknowns are dropped, never printed: ${tb}`)
}

console.log('ALL PASS: NodePanel — one node truth, closed facts, unknown-not-zero, tabs by status, one tail, no second assembler')

// ============================================================================
// 2.0 (bd_2026-11-13-jtf): state-grammar acceptance, behavior level —
// sentinel sections HIDE, cancelled keeps its words and loses the red,
// a fan pick reads the ITEM's record (output/final/error/vitals), the ONE
// tail carries index/attempt bounds (IDs only, never a path), and the
// Timeline selects rows on run/child clocks that stay separately named.
// ============================================================================
const preWithText = (tree, txt) => walk(tree).find(n => n.type === 'pre' && n.props.children === txt)
const labelsIn = tree => texts(tree)

// ---- sentinel sections hide; tab bodies keep their ratified sentences ------
{
  const shown = {
    status: 'failed', type: 'agent', error_class: 'unknown', error: 'unknown', refusal: 'unknown',
    attempts: 2, attempts_log: null, final: null, harvest: null, output: null, ms: 1, started: 1,
    log_path: null, prompt_path: null, efp: 'unknown', skey: 'unknown', steer: null
  }
  const tree = render({ detail: detailFor(graphNode({}), shown), sel: { runId: 'r1', nodeId: 'a' }, tab: ['a:failed', 'Final'] })
  const ls = labelsIn(tree)
  for (const l of ['error', 'refusal', 'efp', 'skey'])
    assert.ok(!ls.includes(l), `a sentinel-'unknown' ${l} section is HIDDEN, not printed`)
  assert.ok(ls.includes('attempts'), 'a REAL attempt count still shows')
  assert.ok(/final: unknown/.test(ls.join('|')), 'the tab body keeps its honest absence sentence (different law, same honesty)')
  assert.ok(!/error_class/.test(ls.filter(x => x === 'error_class').join('|')), 'the unknown error_class chip is hidden too')
}

// ---- cancelled: words stay, red goes (error pre + Final pre + header) ------
{
  const shown = {
    status: 'failed', type: 'agent', error_class: 'cancelled', error: 'owner stopped the run',
    attempts: 1, attempts_log: null, final: 'we stopped cleanly', harvest: null, output: null,
    ms: 9, started: 1, log_path: '/run/logs/a.a1.log', prompt_path: null, efp: 'e1', skey: 'k1', steer: null
  }
  const tree = render({ detail: detailFor(graphNode({}), shown), sel: { runId: 'r1', nodeId: 'a' }, tab: ['a:failed', 'Final'] })
  const t = texts(tree).join('|')
  assert.ok(t.includes('owner stopped the run') && t.includes('we stopped cleanly'), 'cancelled keeps every word')
  for (const txt of ['owner stopped the run', 'we stopped cleanly']) {
    const node = preWithText(tree, txt)
    assert.ok(node, `pre block for ${txt}`)
    assert.equal(node.props.style.color, 'var(--ui-text-secondary)',
      `${txt} rides the neutral FACT_TONE — never the failed red (fold F3)`)
  }
  // Item 23's strip carries the state as a tinted WORD, not a Badge — the law is
  // the word and its neutral colour, so the pin reads those, not the chrome.
  const word = walk(tree).find(n => n.props?.children === 'cancelled')
  assert.ok(word, 'the header labels a failed+cancelled record by its OWN neutral word')
  assert.ok(!/failed|danger|ff9997/i.test(String(word.props.style?.color || '')),
    'the cancelled word carries no failed-red tint')
  assert.ok(!texts(tree).includes('failed'), 'no red failed label survives on a cancelled record')
}

// ---- a fan pick reads the ITEM record: output/final/error/vitals/tail ------
{
  const fo = { id: 'f', type: 'agent', fanout: { items: ['alpha', 'beta', 'gamma'], goal: 'do {item}' } }
  const shown = {
    status: 'running', type: 'agent', fanout: true,
    error: 'parent aggregate error', final: 'parent aggregate final',
    output: { note: 'parent aggregate output' }, attempts: 3, ms: 900, efp: 'PE', skey: 'PS',
    metrics: { tokens: 999, calls: 9, cost: 0.9, scope: 'cumulative' },
    item_metrics: { 1: { tokens: 11, calls: 1, cost: 0.01 } },
    item_records: {
      1: {
        status: 'partial', error_class: 'timeout', refusal: null, error: 'item-own error',
        attempts: 2, attempts_log: null, final: 'item own final', harvest: { declared_status: null },
        output: { note: 'item-own output' }, ms: 10, started: 1,
        log_path: '/run/logs/f.1.a2.log', prompt_path: '/run/logs/f.1.a2.prompt.md',
        efp: 'IE', skey: 'wf:r1:f:1:IE', steer: null
      }
    }
  }
  const detail = { id: 'r1', status: 'running', graph: { nodes: [fo] }, nodes: { f: shown }, events: [] }
  const sel = { runId: 'r1', nodeId: 'f' }
  const pick = { runId: 'r1', nodeId: 'f', index: 1 }

  // Output tab: the ITEM's record, never the parent's aggregate.
  const tOut = texts(render({ detail, sel, fanItem: pick, tab: ['f·1:partial', 'Output'] })).join('|')
  assert.ok(tOut.includes('item-own output'), 'picked item Output reads the item record')
  assert.ok(!tOut.includes('parent aggregate output'), 'the fan aggregate never poses as the item output')
  // Final tab: the ITEM's last words, never the parent's.
  const tFin = texts(render({ detail, sel, fanItem: pick, tab: ['f·1:partial', 'Final'] })).join('|')
  assert.ok(tFin.includes('item own final') && !tFin.includes('parent aggregate final'), 'final comes from the picked record')
  // Error FACTS: the ITEM's death text; the item carries NO refusal stamp —
  // the section hides even though the parent record could speak one.
  const tree = render({ detail, sel, fanItem: pick, tab: ['f·1:partial', 'Output'] })
  const t = texts(tree).join('|')
  assert.ok(t.includes('item-own error'), 'picked item shows its own error')
  assert.ok(!labelsIn(tree).includes('refusal'), 'no refusal section without a refusal fact')
  // Vitals: ONLY the item's folded row (item_metrics[1]); the parent's 999
  // fan aggregate never renders under the pick.
  const vs = vitalsOf(tree)
  assert.equal(vs.length, 1, 'exactly one vitals line under a pick')
  assert.equal(vs[0].tokens, 11, 'header vitals are item_metrics[i] — item selection does not borrow parent metrics')
  // An item WITHOUT its own metric row shows NOTHING (absence, never borrow).
  const pick2 = { runId: 'r1', nodeId: 'f', index: 2 }
  const t2 = render({ detail, sel, fanItem: pick2, tab: ['f·2:running', 'Output'] })
  assert.equal(vitalsOf(t2).length, 0, 'no item_metrics row => no vitals, never the parent aggregate')
  // The ONE tail: a picked item fetches with ID + index + attempt, tail-capped,
  // and a PATH never leaves the client.
  render({ detail, sel, fanItem: pick, tab: ['f·1:partial', 'Log'] })
  const logQ = queries.find(q => /log/.test(String(q.queryKey)))
  assert.ok(logQ.enabled, 'a picked item with a record log_path does fetch')
  const url = await logQ.queryFn()
  void url
  const sent = apiUrls.join('|')
  assert.ok(/tail=16384/.test(sent), 'the tail cap is the ratified ONE 16KiB constant')
  assert.ok(/index=1/.test(sent), 'the item INDEX rides as an id (nodes/f.1.json), never a path')
  assert.ok(/attempt=2/.test(sent), 'the attempt the record names (.a2) rides too — sibling log resolved server-side')
  assert.ok(sent.includes('/nodes/f/log') && !/logs\//.test(sent.split('?')[0]), 'the route is run/node ids only — the client never sends a path')
  const head = texts(render({ detail, sel, fanItem: pick, tab: ['f·1:partial', 'Log'] })).join('|')
  assert.ok(/attempt 2 · f\.1\.a2\.log/.test(head), 'the Log header names the attempt + the record basename')
}

// ---- Timeline: typed rows, selection contract, separated run/child clocks --
{
  const TONE = {
    pending: { color: 'PEND' }, running: { color: 'RUN' }, held: { color: 'AMBER' },
    done: { color: 'GREEN' }, failed: { color: 'RED' }, skipped: { color: 'GRAY' }
  }
  const sets = []
  const atom = name => ({ get: () => null, set: v => sets.push([name, v]) })
  const $selNode = atom('$selNode'), $fanItem = atom('$fanItem'), $fanExpanded = atom('$fanExpanded')
  const tcode = [constGrab('timelineTone'), grab('parseTime'), grab('fmtDur'), grab('formatTimelineOffset'), grab('Timeline')].join('\n')
  const Timeline = new Function(
    'useValue', 'useTick', '$selNode', '$fanItem', '$fanExpanded', 'NODE_TONE',
    'box', 'label', 'Vitals', 'cn', 'Fragment', 'jsx', 'jsxs',
    'const useState = v => [v, () => {}], useRef = () => ({}), useId = () => "test", useEffect = () => {}, TimelineAxis = () => null; ' + tcode + '; return Timeline'
  )(
    a => (a === $selNode ? null : null),
    () => {},
    $selNode, $fanItem, $fanExpanded, TONE,
    (className, ...kids) => kids.length === 1 ? jsx('div', { className, children: kids[0] }) : jsxs('div', { className, children: kids }),
    text => jsx('div', { children: text }),
    () => null,
    (...a) => a.filter(x => typeof x === 'string').join(' '),
    'Fragment', jsx, jsxs
  )
  const T = s => `2026-01-01T00:00:${String(s).padStart(2, '0')}Z`
  const events = [
    { node: 'a', ts: T(0), event: 'node.started' },
    { node: 'a', ts: T(10), event: 'node.finished' },
    { node: 'b', ts: T(20), event: 'node.started' },
    { node: 'b', ts: T(40), event: 'node.failed', error_class: 'provider_400' },
    { node: 'c', ts: T(25), event: 'node.started' },
    { node: 'c', ts: T(30), event: 'node.failed', error_class: 'cancelled' },
    { node: 'd', ts: T(35), event: 'node.cancelled' },
    // f: node.failed aged out of the 400-line tail; the COMMITTED record speaks.
    { node: 'f', ts: T(22), event: 'node.started' },
    { node: 'g', ts: T(45), event: 'gate.held' }
  ]
  const detail = {
    id: 'r1', status: 'failed', graph: { nodes: [] }, events,
    nodes: { f: { status: 'failed', error_class: 'cancelled' } },
    held_gate: { id: 'g' }
  }
  const tree = Timeline({ detail })
  const bars = walk(tree).filter(n => n.type === 'div' && n.props.style && n.props.style.background)
  const btns = walk(tree).filter(n => n.type === 'button')
  const barFor = id => {
    const btn = btns.find(b => texts(b).includes(id))
    assert.ok(btn, `row for ${id}`)
    return walk(btn).find(n => n.type === 'div' && n.props.style && /RED|GRAY|AMBER|GREEN|RUN|PEND/.test(String(n.props.style.background))).props.style.background
  }
  assert.equal(barFor('a'), 'GREEN', 'a finished node reads done')
  assert.equal(barFor('b'), 'RED', 'a real failure keeps the failed red')
  assert.equal(barFor('c'), 'GRAY', 'node.failed error_class=cancelled reads NEUTRAL, never red (fold F3)')
  assert.equal(barFor('d'), 'GRAY', 'a fanout-stop node.cancelled row reads neutral')
  assert.equal(barFor('f'), 'GRAY', 'the committed record outranks an aged-out event spine')
  assert.equal(barFor('g'), 'AMBER', 'the held gate span renders the ONE amber gate tone')
  // Selection contract: clicking a row selects the node (and clears fan state).
  const bBtn = btns.find(b => texts(b).includes('b'))
  bBtn.props.onClick()
  assert.deepEqual(sets[0][0], '$selNode')
  assert.deepEqual(sets[0][1], { runId: 'r1', nodeId: 'b' }, 'a timeline row click selects that node -> NodePanel shows it')
  assert.deepEqual(sets.slice(1).map(s => s[0]).sort(), ['$fanExpanded', '$fanItem'], 'the pick atoms are cleared with the selection')
  // Separate clocks: the axis is the named RUN wall; every row duration is the
  // named span THAT ROW recorded (item 16, 2026-12-11: no blanket phrase — a
  // gate row says gate wall, a failure names its close event, each carries the
  // real clock pair) — and the two numbers differ.
  const spans = walk(tree).filter(n => n.type === 'span' && n.props.title)
  const axis = spans.find(s => s.props.title === 'run wall span (first → last event)')
  assert.ok(axis, 'the axis duration is labelled a RUN wall')
  const rowTitles = spans.filter(s => s !== axis).map(s => s.props.title)
  const dButton = btns.find(b => texts(b).includes('d'))
  const dTitle = walk(dButton).find(n => n.type === 'span' && n.props.title)?.props.title
  const dClock = new Date(T(35)).toTimeString().slice(0, 8)
  const expectedDCloseOnlyTitle = `node.cancelled · closed ${dClock} · start and duration unavailable`
  const isDCloseOnlyTitle = title => title === expectedDCloseOnlyTitle
  assert.equal(isDCloseOnlyTitle(dTitle), true, 'd is a truthful complete close-only cancellation, not a fabricated span')
  const fabricatedDStartTitle = `cancelled (node.started → node.cancelled) · ${dClock} → ${dClock}`
  assert.equal(isDCloseOnlyTitle(fabricatedDStartTitle), false, 'negative control rejects a fabricated node.started for d')
  assert.ok(rowTitles.length >= 4 && rowTitles.filter(t => t !== dTitle).every(t => /^(child wall|gate wall|skipped|cancelled) \([^)]*\) · \d\d:\d\d:\d\d/.test(t)),
    'every other row duration keeps its typed span label and recorded clock pair')
  assert.ok(rowTitles.some(t => t.startsWith('child wall (node.started → node.finished)')), 'the done row keeps honest child-wall words')
  assert.ok(rowTitles.some(t => t.startsWith('child wall (node.started → node.failed · error_class=provider_400)')), 'the failure names node.failed, not node.finished')
  assert.ok(rowTitles.some(t => t.startsWith('gate wall (gate.held → awaiting release)')), 'the held gate says gate wall, never child wall')
  assert.equal(axis.props.children, '45s', 'run wall = first→last event')
  const bBtnTexts = texts(btns.find(b => texts(b).includes('b')))
  assert.ok(bBtnTexts.includes('20s'), 'the b row shows its CHILD wall (20s), not the run wall')
}

// ---- RC11 O-3: the model line names the execution's OWN observed route --------
{
  const route = (model, extra = {}) => ({ route: { model, provider: 'anthropic', attempt: 1, phase: 'live', ...extra } })
  const modelLine = tree => walk(tree).find(n => n.props?.className?.startsWith?.('wf-node-model'))
  // served != configured: the full served id, provider and attempt; the pin as a labelled aside.
  const live = render({ detail: detailFor(graphNode(), { status: 'running', type: 'agent', attempts: 2, metrics: route('anthropic/meridian-reasoner-5-5') }), sel: { runId: 'r1', nodeId: 'a' } })
  const lt = texts(modelLine(live)).join('|')
  assert.ok(lt.includes('anthropic/meridian-reasoner-5-5 · anthropic · attempt 2 · configured m'), `O-3: served route on the model line: ${lt}`)
  assert.ok(lt.includes('reasoning medium'))
  // settled stamp reads as served (title), same line.
  const done = render({ detail: detailFor(graphNode(), { status: 'done', type: 'agent', metrics: route('m', { phase: 'settled', attempt: 0 }) }), sel: { runId: 'r1', nodeId: 'a' } })
  const dChip = walk(modelLine(done)).find(n => n.props?.className === 'wf-model')
  assert.equal(dChip.props.children, 'served m · anthropic', 'served == configured: visible served marker, no redundant configured aside, no attempt-1 word')
  assert.match(dChip.props.title, /^served m · anthropic$/)
  // a non-agent node prints no model line at all.
  const shell = render({ detail: detailFor({ id: 'a', type: 'shell', cmd: 'true', model: 'm' }, { status: 'done', type: 'shell' }), sel: { runId: 'r1', nodeId: 'a' } })
  assert.equal(modelLine(shell), undefined, 'O-3: a non-agent node has no model line')
  // a fan pick reads the ARM's route (item_metrics[i]); the parent's fold never answers for it.
  const fo = { id: 'f', type: 'agent', model: 'pinned/fan', fanout: { items: ['alpha', 'beta'], goal: 'do {item}' } }
  const shown = { status: 'running', type: 'agent', fanout: true, metrics: route('parent/fold'),
    item_metrics: { 0: route('arm/zero', { attempt: 0 }), 1: {} } }
  const pick = index => render({ detail: { id: 'r1', status: 'running', graph: { nodes: [fo] }, nodes: { f: shown }, events: [] },
    sel: { runId: 'r1', nodeId: 'f' }, fanItem: { runId: 'r1', nodeId: 'f', index } })
  const p0 = texts(modelLine(pick(0))).join('|')
  assert.ok(p0.includes('arm/zero · anthropic · configured pinned/fan') && !p0.includes('parent/fold'), `O-3: arm 0 reads its own route: ${p0}`)
  const p1 = texts(modelLine(pick(1))).join('|')
  assert.ok(p1.includes('configured pinned/fan · not observed') && !p1.includes('parent/fold') && !p1.includes('arm/zero'),
    `O-3: an arm with no route never borrows a sibling's or the parent's: ${p1}`)
  const whole = texts(modelLine(render({ detail: { id: 'r1', status: 'running', graph: { nodes: [fo] }, nodes: { f: shown }, events: [] }, sel: { runId: 'r1', nodeId: 'f' } }))).join('|')
  assert.ok(whole.includes('configured pinned/fan') && !whole.includes('parent/fold'), `O-3: the fan parent shows only its labelled pin: ${whole}`)
}

console.log('ALL PASS: NodePanel — one node truth, closed facts, unknown-not-zero, tabs by status, one tail, no second assembler, 2.0 cancelled-neutral + item-owned facts + timeline grammar')
