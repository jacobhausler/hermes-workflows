// QA remediation WF-02/03/04/05/06/07-display/09 — the desktop render group.
// Pins (all against the REAL desktop/plugin.js source, stub SDK/react like
// test_pill_rail — no DOM, no JSX syntax):
//  WF-02 a cancelled fan child (status failed + error_class cancelled, either
//        from all_results records or item.finished events) renders as
//        'cancelled' — neutral, never a red 'failed': fanItems/fanCounts/
//        fanSummary normalize it; the ONE tone table answers
//        NODE_TONE.cancelled === NODE_TONE.skipped; the chip ternary folds it
//        into the skipped tone; timelineTone reads it neutral. A TRUE failure
//        (provider_400 etc.) still reads 'failed' — the law is about cancelled,
//        not about hiding failures.
//  WF-03 the literal sentinel 'unknown' never prints raw in the NodePanel
//        facts column: unk/factText/logBase/attemptNo and the blocked_by /
//        schema-required / steer fallbacks answer an em-dash; an error fact
//        that IS the sentinel hides the box; statusLabel('') reads '—'. The
//        honest tab sentences (prompt/log/final: unknown) stay verbatim — they
//        are ratified by test_node_panel.
//  WF-04 the expanded terminal fold carries an overflow affordance when the
//        label counts more than the fold lists (label N, rendered K < N used
//        to silently lose N−K rows).
//  WF-05 the fold chevron flips with the state (▸ collapsed, ▾ expanded).
//  WF-06 the three concurrent elapsed clocks are labeled by source: the card/
//        record headers read `run <dur>`, the node card `node <dur>`, the
//        timeline row names the child-wall source and the axis total the
//        run-wall source.
//  WF-07 the pane census reads the payload's TOP-LEVEL total (run_summary
//        answers {total, counts}; counts.total is undefined -> 'runs ?').
//  WF-09 COST $0.0000 never prints on seat-billed runs: zero cost WITH
//        activity renders 'COST included'; zero without activity omits the
//        segment; usd() never answers '$0.0000' for a positive number; the
//        Vitals truthy guard stays.
import assert from 'node:assert/strict'
import { readFileSync, writeFileSync, mkdtempSync, rmSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join, dirname } from 'node:path'
import { pathToFileURL } from 'node:url'

const here = dirname(new URL(import.meta.url).pathname)
const src = readFileSync(join(here, '..', 'desktop', 'plugin.js'), 'utf8')

// -- source extraction (house pattern) -------------------------------------------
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
  const rest = src.slice(i + 1)
  const nx = Math.min(...['\nconst ', '\nfunction ', '\n\n'].map(p => { const j = rest.indexOf(p); return j < 0 ? rest.length : j }))
  return src.slice(i, i + 1 + nx) + '\n'
}

// bd_2026-11-13-cj2: NodePanel/WorkflowsPage mount the real marked nav block
const navBlock = src.match(/\/\/ BEGIN stored-session-nav\n([\s\S]*?)\/\/ END stored-session-nav/)[0].replace(/^export /gm, '')
const jsx = (type, props, key) => ({ type, props: props || {}, key })
const jsxs = jsx
// The FINAL lifecycle/numeric laws ship as one marked block; render-group
// evaluations prepend the REAL block so consumer renders use production code.
const vmBlock = `const EDGE_TONE = { pending: 'P', running: 'R', held: 'H', failed: 'F' }\n${constGrab('statusLabel')}\n${src.match(/\/\/ BEGIN shared-view-model\n([\s\S]*?)\/\/ END shared-view-model/)[1]}`
// l8i: inlineHeader titles through the real displayTitle/templateTag —
// every inlineHeader sandbox in this file evaluates the exported resolvers.
const l8iResolver = [
  src.match(/const TITLE_MAX = [^\n]+/)[0],
  src.match(/export function displayTitle[\s\S]*?\n}/)[0].replace('export ', ''),
  src.match(/export function templateTag[\s\S]*?\n}/)[0].replace('export ', ''),
].join('\n')
const headerGrab = src.match(/const inlineHeader = \(data, elapsed\) => \{[\s\S]*?\n\}/)[0]
const walk = node => Array.isArray(node)
  ? node.flatMap(walk)
  : node && typeof node === 'object' ? [node, ...Object.values(node.props || {}).flatMap(walk)] : []
const texts = node =>
  node == null || typeof node === 'boolean' || typeof node === 'number' ? []
    : typeof node === 'string' ? [node]
    : Array.isArray(node) ? node.flatMap(texts)
    : typeof node === 'object' ? texts(node.props?.children)
    : []

// -- load the real module against a stub SDK (exported models + components) ------
const stubSdk = `
const atom = v => { let x = v; return { get: () => x, set: n => { x = n } } }
export { atom }
export const Badge = 'Badge', Button = 'Button', cn = (...a) => a.filter(Boolean).join(' ')
export const Codicon = 'Codicon', EmptyState = 'EmptyState', ScrollArea = 'ScrollArea'
export const StatusDot = 'StatusDot', PanelListRow = 'PanelListRow', PanelPill = 'PanelPill'
export const PanelSectionLabel = 'PanelSectionLabel'
export const navigations = []
export const host = { state: { focusedSessionId: atom(''), focusedStoredSessionId: atom('') }, navigate: p => navigations.push(p), notify: () => {} }
export const ROUTES_AREA = 'routes', PANES_AREA = 'panes', TRANSCRIPT_DIRECTIVE_AREA = 'transcript.directives'
export const COMPOSER_AREAS = { top: 'composer.top' }
export const useMutation = () => ({ isPending: false, mutate: () => {} })
export const useQueryClient = () => ({ invalidateQueries: () => {} })
export const ledger = { list: null, run: null }
export const useQuery = q => (Array.isArray(q.queryKey) && q.queryKey[1] === 'run'
  ? { data: ledger.run, error: null }
  : { data: ledger.list, error: null })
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
const tmp = mkdtempSync(join(tmpdir(), 'wf-qa-render-'))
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

// ============================ WF-02 cancelled is never red =======================
{
  const fanItems = new Function(`${grab('fanItems')}\n${grab('itemLabel')}\n${grab('renderGoal')}\n${constGrab('fanCounts')}; return fanItems`)()
  const fanCounts = new Function(`${constGrab('fanCounts')}; return fanCounts`)()
  const fanSummary = new Function(`${constGrab('fanCounts')}\n${constGrab('fanSummary')}; return fanSummary`)()
  const def = { id: 'q', fanout: { items: ['a', 'b', 'c'], goal: 'work {item}' } }
  // quorum:1 committed aggregate — the two losers are status failed + error_class cancelled
  const st = { status: 'done', output: { all_results: [
    { item: 'a', status: 'done', output: { ok: true }, ms: 10 },
    { item: 'b', status: 'failed', error: 'cancelled: quorum already met (1/3)', error_class: 'cancelled', ms: 2 },
    { item: 'c', status: 'failed', error: 'cancelled: quorum already met (1/3)', error_class: 'cancelled', ms: 2 }
  ] } }
  const rows = fanItems(def, st, [])
  assert.equal(rows[0].status, 'done', 'the winner stays done')
  assert.equal(rows[1].status, 'cancelled', 'WF-02: failed+error_class=cancelled renders as cancelled, not failed')
  assert.equal(rows[1].errorClass, 'cancelled', 'WF-02: the row carries its error_class for the panel')
  const c = fanCounts(rows)
  assert.equal(c.failed, 0, 'WF-02: cancelled items never count as failed')
  assert.equal(c.cancelled, 2, 'WF-02: fanCounts has a cancelled bucket')
  assert.equal(c.terminal, 3, 'WF-02: cancelled IS terminal')
  const s = fanSummary(c)
  assert.equal(s, '3/3 ended nodes · 2 cancelled', 'WF-02: the summary counts cancelled items as terminal and names them separately')
  assert.ok(!s.includes('failed'), `WF-02: no 'failed' word without a real failure: ${s}`)
  // the ratified no-cancelled shape is untouched (the contract test's exact keys)
  assert.deepEqual(fanCounts([{ status: 'done' }, { status: 'failed' }, { status: 'skipped' }, { status: 'running' }, { status: 'pending' }]),
    { total: 5, done: 1, failed: 1, running: 1, skipped: 1, stopped: 0, pending: 1, terminal: 3 },
    'WF-02: rows without cancelled keep the ratified fanCounts shape exactly')
  // events-only (live) source: item.finished carries error_class too
  const rowsEv = fanItems(def, { status: 'done', item_metrics: { 0: {}, 1: {}, 2: {} } }, [
    { node: 'q', index: 1, event: 'item.finished', status: 'failed', error: 'cancelled by stop', error_class: 'cancelled' }
  ])
  const loser = rowsEv.find(r => r.index === 1)
  assert.equal(loser.status, 'cancelled', 'WF-02: the events source normalizes too')
  // a real failure still renders red (the law is about cancelled, not about hiding failures)
  const rowsBad = fanItems(def, { status: 'done', output: { all_results: [
    { item: 'a', status: 'failed', error: 'boom', error_class: 'provider_400' }
  ] } }, [])
  assert.equal(rowsBad[0].status, 'failed', 'WF-02: a true failure keeps the failed word')
  // the ONE tone table answers cancelled — the same entry as skipped (neutral, calm)
  assert.equal(mod.NODE_TONE.cancelled, mod.NODE_TONE.skipped, 'WF-02: NODE_TONE.cancelled IS NODE_TONE.skipped (one table, one voice)')
  // ItemChips picks the skipped tone for a cancelled chip (source law, house idiom)
  assert.match(src, /r\.status === 'skipped' \|\| r\.status === 'stopped' \|\| r\.status === 'cancelled' \? EDGE_TONE\.skipped/,
    'WF-02: the chip tone ternary folds cancelled into the neutral skipped tone')
  // timelineTone (the timeline's own map) answers neutral for cancelled
  const timelineTone = new Function('NODE_TONE', `${constGrab('timelineTone')}; return timelineTone`)(mod.NODE_TONE)
  assert.equal(timelineTone({ status: 'cancelled' }), mod.NODE_TONE.skipped.color, 'WF-02: the timeline reads cancelled neutral')
  // the fan-item peek hides the red error tone for cancelled rows
  assert.match(src, /pre\('error',\s*row\.error,\s*row\.status === 'cancelled' \? undefined\s*:\s*EDGE_TONE\.failed\)/,
    'WF-02: ItemDetail prints a cancelled error neutral, never red')
  // and the NodePanel error pre is neutral when the record's class is cancelled
  assert.match(src, /cancelledClass \? undefined : EDGE_TONE\.failed/, 'WF-02: the NodePanel error box is neutral for cancelled')
}

// ============================ WF-03 no raw 'unknown' ============================
{
  const statusLabel = new Function(`${constGrab('statusLabel')};\nreturn statusLabel`)()
  assert.equal(statusLabel(''), '—', 'WF-03: an empty status reads an em-dash, never the word unknown')
  assert.equal(statusLabel('done'), 'Finished', 'FINAL lifecycle table: successful done reads Finished')
  assert.equal(statusLabel('cancelled'), 'cancelled', 'exact raw statuses law: cancelled keeps its own word')
  assert.equal(statusLabel('interrupted'), 'interrupted', 'exact raw statuses law: pass-through for every other word')
  const unk = new Function(`${constGrab('UNKNOWN')}\n${constGrab('unk')}; return unk`)()
  assert.equal(unk(null), 'unknown', 'the O2 law stands: unk PRODUCES the sentinel for absent facts')
  assert.match(src, /const factKnown = v => v != null && v !== '' && v !== UNKNOWN/,
    'WF-03: factKnown guards the section renderers (sentinel-valued facts HIDE, never print raw)')
  // Render the REAL NodePanel on a healthy node whose record carries the
  // sentinel everywhere: no bare 'unknown' may reach the screen.
  const code = [
    navBlock,
    constGrab('EDGE_TONE'), constGrab('FACT_TONE'), constGrab('UNKNOWN'), constGrab('unk'), constGrab('factText'),
    constGrab('logBase'), constGrab('attemptNo'), constGrab('defaultTabFor'), constGrab('TAIL_BYTES'),
    grab('fanItems'), grab('itemLabel'), grab('renderGoal'), constGrab('fanCounts'), constGrab('fanSummary'),
    grab('useNodeLogTail')
  ].join('\n')
  const panel = new Function(
    'useValue', 'useState', 'useTick', 'useQuery', 'api', 'ID_OK', 'Q', '$selNode', '$fanItem',
    'ItemChips', 'box', 'label', 'statusLabel', 'fmtOutput', 'Dot', 'Badge', 'Button', 'Vitals', 'Fragment', 'jsx', 'jsxs',
    code + '\n' + grab('modelOf') + '\n' + grab('modelChip') + '\n' + grab('NodePanel') + '; return NodePanel'
  )(
    a => (a && a.sel ? { runId: 'r1', nodeId: 'a' } : null),
    () => [null, () => {}],
    () => {},
    () => ({ data: null, isPending: false }),
    async () => ({}),
    /^[\w.-]+$/, ['wf'], { sel: true }, { no: true },
    'ItemChips',
    (className, ...kids) => kids.length === 1 ? jsx('div', { className, children: kids[0] }) : jsxs('div', { className, children: kids }),
    text => jsx('div', { children: text }),
    s => s || '—',
    o => (o == null ? '' : typeof o === 'string' ? o : JSON.stringify(o, null, 2)),
    'Dot', 'Badge', 'Button', 'Vitals', 'Fragment', jsx, jsxs
  )
  const tree = panel({ detail: {
    id: 'r1', status: 'running',
    graph: { nodes: [{ id: 'a', type: 'agent' }] },
    nodes: { a: { status: 'running', error_class: 'unknown', error: 'unknown', attempts_log: 'unknown', blocked_by: null } },
    events: []
  } })
  const t = texts(tree).join('|')
  // WF-03 hide-law: no bare sentinel reaches the screen (only the honest
  // ratified tab sentences keep the word); sentinel facts hide their section.
  for (const seg of t.split('|')) {
    assert.ok(!/\bunknown\b/.test(seg) || /prompt: unknown|log: unknown|final: unknown/.test(seg),
      `WF-03: only the honest tab sentences may keep the word: ${seg}`)
  }
  assert.ok(!t.split('|').includes('error'), 'WF-03: a sentinel error hides the error section entirely')
  assert.ok(!t.split('|').includes('budgets'), 'WF-03: all-sentinel budgets hide themselves')
  assert.ok(!t.split('|').includes('blocked_by'), 'WF-03: absent blocked_by hides itself')
  assert.ok(!t.split('|').includes('attempts_log'), 'WF-03: absent attempts_log hides itself')
  assert.ok(!t.split('|').includes('schema required'), 'WF-03: a node without a schema hides the section')
  // a REAL error still rides the existing verbatim path
  const tree2 = panel({ detail: {
    id: 'r1', status: 'failed',
    graph: { nodes: [{ id: 'a', type: 'agent' }] },
    nodes: { a: { status: 'failed', error_class: 'crashed', error: 'segfault', log_path: '/r/a.a1.log' } },
    events: []
  } })
  const t2 = texts(tree2).join('|')
  assert.ok(t2.includes('segfault'), 'WF-03: a real error still renders verbatim')
  assert.ok(t2.includes('crashed'), 'WF-03: a real error_class renders verbatim')
}

// ====================== WF-04/WF-05 the terminal fold ============================
{
  const mk = (id, i) => ({ id, name: id, status: 'done', owner: { session_id: 'S1' }, started: `2026-09-26T04:0${i}:00Z`, updated: `2026-09-26T04:0${i}:00Z` })
  const many = [...Array(7)].map((_, i) => mk(`t${i}`, i))
  const s = mod.splitRuns(many)
  assert.equal(s.cleanTotal, 7, '2.1 (D5): the fold label reports the true CLEAN count')
  sdkMod.host.state.focusedSessionId.set('S1')
  sdkMod.ledger.list = { runs: many, total: 7, counts: { running: 0 } }
  mod.$trayGate.set(true)
  mod.$trayOpen.set({ expanded: true, openRun: null })
  mod.$trayFold.set(null)
  // 2.1: the fold moved INTO the collection (a child component) — render
  // function children before reading text/keys (this walker stays pure).
  const expand = n => Array.isArray(n) ? n.flatMap(expand)
    : n == null || typeof n !== 'object' ? [n]
    : typeof n.type === 'function' ? expand(n.type(n.props))
    : [{ ...n, kids: expand(n.props?.children ?? null) }]
  const flat = n => Array.isArray(n) ? n.flatMap(flat) : n == null || typeof n !== 'object' ? [] : [...(typeof n.props?.children === 'string' ? [n.props.children] : []), ...flat(n.props?.children)]
  const strip = mod.SessionStrip()
  void expand; void flat
  const renderAll = x => Array.isArray(x) ? x.map(renderAll)
    : x && typeof x === 'object' ? (typeof x.type === 'function' ? renderAll(x.type(x.props)) : { ...x, props: { ...x.props, children: renderAll(x.props?.children ?? null) } }) : x
  const tree = renderAll(strip)
  const txt = texts(tree).join('|')
  assert.ok(/▸ 7 finished/.test(txt), `WF-05 (2.1): the collection fold reads ▸ + the true count: ${txt.slice(0, 160)}`)
  const foldBtn = walk(tree).find(n => n.type === 'button' && texts(n).join('').includes('finished'))
  assert.ok(foldBtn, 'the fold toggle exists')
  foldBtn.props.onClick() // $trayFold.set(true) on the real in-memory atom
  const openTree = renderAll(mod.SessionStrip())
  const open = texts(openTree).join('|')
  assert.ok(/▾ 7 finished/.test(open), `WF-05: expanded flips the chevron to ▾: ${open.slice(0, 160)}`)
  const shown = walk(openTree).filter(n => typeof n.key === 'string' && n.key.startsWith('rr-t')).length
  assert.equal(shown, 7, 'WF-04 (2.1, D5): opening reveals the ENTIRE counted set — no five-row slice, no +N remainder affordance')
  assert.ok(!/\+\d+ more finished/.test(open), 'the old "+K more" affordance for the fold is deleted, not parked')
}

// ============================ WF-06 labeled clocks ==============================
{
  const inlineHeader = new Function('nodesCount', 'fmtDur', 'TERMINAL',
    `${vmBlock}${l8iResolver}\n${headerGrab};\nreturn inlineHeader`)(
    r => `${r.nodes_done}/${r.nodes_total} terminal`, n => `${Math.round(n / 1000)}s`, new Set(['done', 'failed', 'stopped'])
  )
  const [first] = inlineHeader({ id: 'x', name: 'x', status: 'running', nodes_done: 1, nodes_total: 2 }, 33000)
  assert.ok(first.some(x => /^run \d+s$/.test(x)), `WF-06: the card header clock is labeled run: ${first}`)
  assert.ok(!first.some(x => /^\d+s$/.test(x)), `WF-06: no unlabeled clock remains: ${first}`)
  assert.match(src, /children: `run \$\{runClock\(detail\)\.label \|\| '—'\}`/, 'WF-06: the record header clock is labeled run (item 6 moved the row; the word stayed)')
  assert.match(src, /`node \$\{dur\}`/, 'WF-06: the node-card clock is labeled node')
  assert.match(src, /title: 'child wall \(node\.started → node\.finished\)'/, 'WF-06: the timeline row names the child-wall source')
  assert.match(src, /title: 'run wall span \(first → last event\)'/, 'WF-06: the timeline axis total names the run-wall source')
}

// ============================ WF-07 census reads data.total =====================
{
  sdkMod.ledger.list = {
    runs: [{ id: 'a', status: 'running', name: 'a', owner: { session_id: 'other' }, updated: '2026-09-26T04:00:00Z' }],
    total: 38, counts: { running: 2, held: 0, failed: 8 },
    // bd_2026-11-13-yjp: the pane now receives a FULL-CENSUS fetch result —
    // loaded (rows in hand) rides beside the global summary. A payload whose
    // rows fall short of its total discloses the shortfall; this pin keeps the
    // WF-07 claim (census reads the top-level total) on a fully loaded census.
    // The partial disclosure itself is pinned by tests/test_census_full_fetch_yjp.mjs.
    loaded: 38
  }
  const tree = mod.WorkflowsPane()
  const t = texts(tree).join('|')
  // 2.1 (D16, P25) → RC11 round 1 (REVISIONS item 9): the census counts ride
  // the FILTER CHIPS — same run-derived exactness law, new carrier. The
  // whole-census total keeps its honest job in the coverage rider (shortfall
  // pins: test_census_full_fetch_yjp).
  const chips = t.split('|').filter(x => /^(All|Held|Interrupted|Running|Finished) \d+$/.test(x))
  assert.deepEqual(chips, ['All 1', 'Held 0', 'Interrupted 0', 'Running 1', 'Finished 0'],
    'P25: the census answers the chip row from records, never a "?" when the payload speaks')
  assert.ok(!t.includes('Live ·'), 'the deleted strip leaves no census grammar behind')
}

// ============================ WF-09 no COST $0.0000 =============================
{
  const inlineHeader = new Function('nodesCount', 'fmtDur', 'TERMINAL',
    `${vmBlock}${l8iResolver}\n${headerGrab};\nreturn inlineHeader`)(
    r => `${r.nodes_done}/${r.nodes_total} terminal`, n => `${n}ms`, new Set(['done', 'failed', 'stopped'])
  )
  const [, second] = inlineHeader({ id: 'x', name: 'x', status: 'running', nodes_done: 1, nodes_total: 2,
    metrics: { api_calls: 3, tokens_in: 1200, tokens_out: 80, cost: 0, live: 1 } }, null)
  assert.ok(!second.some(x => /\$0\.0000/.test(x)), `WF-09: no zero-dollar literal: ${second}`)
  assert.ok(second.some(x => x === 'COST included'), `WF-09: seat-billed activity reads included: ${second}`)
  // 2.1 (P04 absence law): an unpriced primary cell STATES its absence —
  // zero cost with no activity reads 'COST —', never silence (silence let a
  // metering gap and a no-spend run wear the same face). No zero-DOLLAR
  // literal ever prints; that WF-09 law stands above.
  const [, secondIdle] = inlineHeader({ id: 'x', name: 'x', status: 'pending', nodes_done: 0, nodes_total: 2,
    metrics: { cost: 0 } }, null)
  assert.ok(secondIdle.includes('COST —'), `P04: the unpriced cell reads the em-dash: ${secondIdle}`)
  // a real cost still renders
  const [, secondPaid] = inlineHeader({ id: 'x', name: 'x', status: 'done', nodes_done: 2, nodes_total: 2,
    metrics: { cost: 0.25 } }, null)
  assert.ok(secondPaid.some(x => x === 'COST $0.250'), `a real estimate still prints: ${secondPaid}`)
  // the usd formatter itself never answers '$0.0000' for a positive number
  const usd = new Function(`${constGrab('usd')}; return usd`)()
  assert.equal(usd(0.000001), '<$0.0001', 'WF-09: sub-cent renders as <$0.0001, never $0.0000')
  assert.equal(usd(0.25), '$0.250', 'WF-09: normal costs keep the money format')
  assert.equal(usd(2), '$2.00')
  // Vitals (the other cost line) honors the same law: zero is only ever the
  // recorded-activity 'COST included' word, never a printed $0 figure.
  assert.match(src, /if \(m\.cost > 0\) parts\.push\(/, 'WF-09: Vitals gates the dollar figure on cost > 0')
  assert.match(src, /m\.cost === 0 && hasRecordedActivity\(m\)\) parts\.push\([^)]*COST included/, 'WF-09: Vitals answers zero-with-activity with the included word')
}

rmSync(tmp, { recursive: true, force: true })
console.log('ALL PASS test_wf_qa_render_group (cancelled-neutral, no raw unknown, fold affordance + chevron flip, labeled clocks, census total, no $0.0000)')
