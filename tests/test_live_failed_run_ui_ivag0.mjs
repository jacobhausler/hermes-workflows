// est-ivag0 acceptance 2: the desktop shows a live failed rollup as RUNNING.
//
// The read model stamps status=failed with terminal=false while the runner is
// still working (one failed node, live siblings). desktop/plugin.js translates
// that once where run rows and run detail enter from the API: shown status
// running, failed count beside it ("4 failed"). The node that failed keeps its
// failed status inside the graph; the clock moves; the retry line is not
// "unavailable" for a live run.
//
// RED on main: no translation exists, failed rows sort into the failed group,
// the clock freezes at `updated`, and the retry line reads unavailable.
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { dirname, join } from 'node:path'
import { fileURLToPath } from 'node:url'
import { loadPlugin, readPluginSource } from './lib/plugin_harness.mjs'

const here = dirname(fileURLToPath(import.meta.url))
const src = readPluginSource()
const mod = await loadPlugin()

const walk = node => Array.isArray(node)
  ? node.flatMap(walk)
  : node && typeof node === 'object' ? [node, ...Object.values(node.props || {}).flatMap(walk)]
    : node == null || node === false ? [] : [node]
const texts = node => walk(node).flatMap(n =>
  typeof n === 'string' || typeof n === 'number' ? [String(n)] : typeof n?.props?.children === 'string' ? [n.props.children] : [])
const said = node => texts(node).join(' | ')

const now = Date.now()
const started = new Date(now - 10 * 3600e3 - 5000).toISOString()
const updated = new Date(now - 2 * 3600e3).toISOString()

const rawRow = {
  id: '20991222-120000-ivag0-fixture',
  name: 'synthetic-live-failed',
  lane_key: 'team/synthetic-live-failed',
  status: 'failed',
  terminal: false,
  runner_live: true,
  nodes_done: 2,
  nodes_skipped: 0,
  nodes_total: 6,
  nodes_failed: 4,
  started,
  updated: new Date(now - 10).toISOString(),
  owner: { session_id: 'S-ivag0' },
  metrics: { last_activity: Math.floor((now - 30000) / 1000), live: 2, api_calls: 7 }
}
const rawDetail = {
  ...rawRow,
  graph: { nodes: [
    { id: 'bad1', type: 'agent' }, { id: 'bad2', type: 'agent' },
    { id: 'bad3', type: 'agent' }, { id: 'bad4', type: 'agent' },
    { id: 'slow1', type: 'agent' }, { id: 'slow2', type: 'agent' }
  ] },
  nodes: {
    bad1: { status: 'failed' }, bad2: { status: 'failed', error_class: 'provider_400' },
    bad3: { status: 'failed' }, bad4: { status: 'failed' },
    slow1: { status: 'running' }, slow2: { status: 'pending' }
  },
  events: [
    { event: 'run.started', ts: new Date(now - 120000).toISOString() },
    { event: 'node.started', node: 'bad1', ts: new Date(now - 110000).toISOString() },
    { event: 'node.failed', node: 'bad1', error_class: 'provider_400', ts: new Date(now - 100000).toISOString() },
    { event: 'node.started', node: 'slow1', ts: new Date(now - 90000).toISOString() }
  ]
}

// Translation exists and is the single entry transform. The identity fallback
// lets the RED-on-main run reach the behavioral assertions below instead of
// dying on the export name.
const translate = mod.translateRun || (r => r)
const row = translate(rawRow)
const detail = translate(rawDetail)

assert.equal(row.status, 'running', 'failed + terminal false is shown as running')
assert.equal(row.terminal, false, 'the translated row stays live')
assert.equal(row.nodes_failed, 4, 'the failed count rides the translated row')
assert.equal(rawRow.status, 'failed', 'translation does not mutate the API row')
assert.equal(detail.status, 'running', 'run detail is translated as running')
assert.equal(detail.nodes.bad1.status, 'failed', 'a failed node still shows failed inside the graph')
assert.equal(detail.nodes.bad2.status, 'failed', 'node statuses are not rewritten by the run translation')

// Row entry: runsIndexFetcher translates rows and leaves the server's
// complete-census summary untouched (run_summary already counts a live failed
// rollup as running across the whole census).
{
  const serverCounts = { failed: 0, running: 1, live: 1 }
  const out = await mod.runsIndexFetcher(async () => ({
    runs: [rawRow], total: 1, counts: serverCounts
  }))()
  assert.equal(out.runs[0].status, 'running', 'runsIndexFetcher translates list rows')
  assert.equal(out.runs[0].terminal, false)
  assert.equal(out.runs[0].nodes_failed, 4)
  assert.equal(out.counts.failed, 0, 'census count arrives from the server already moved')
  assert.equal(out.counts.running, 1, 'census count joins running')
  assert.equal(out.counts, serverCounts, 'fetcher does not patch the whole-census summary')
}
// Detail entry: runQuery's real queryFn translates the API detail.
{
  const queryStart = src.indexOf('function runQuery(')
  assert.ok(queryStart >= 0, 'runQuery exists')
  let brace = src.indexOf('{', queryStart), depth = 0, end = brace
  for (; end < src.length; end++) {
    if (src[end] === '{') depth++
    else if (src[end] === '}' && --depth === 0) { end++; break }
  }
  const runQuerySource = src.slice(queryStart, end)
  const rq = new Function('Q', 'ID_OK', 'api', 'translateRun', 'runIsTerminal',
    `${runQuerySource}; return runQuery`)(['hermes-workflows'], /^[\w.-]+$/, async () => rawDetail,
    mod.translateRun || (r => r), mod.runIsTerminal)
  const got = await rq(rawDetail.id).queryFn()
  assert.equal(got.status, 'running', 'runQuery detail entry is translated once')
  assert.equal(got.terminal, false)
}

// "with the failed count beside it" across the surfaces that read the row.
{
  const pill = mod.pillModel(row)
  assert.ok(/Running/.test(pill.collapsedLine), `pill status word is running: ${pill.collapsedLine}`)
  assert.ok(/4 failed/.test(pill.collapsedLine), `pill shows the failed count beside it: ${pill.collapsedLine}`)
  assert.ok(/run 10h/.test(pill.collapsedLine), `the clock moves past updated: ${pill.collapsedLine}`)
  assert.ok(!/run 8h/.test(pill.collapsedLine), `clock is not frozen at updated-started: ${pill.collapsedLine}`)

  const phrase = mod.directivePhrase(row)
  assert.ok(/Running/.test(phrase.text), `card phrase reads running: ${phrase.text}`)
  assert.ok(/4 failed/.test(phrase.text), `card phrase carries the failed count: ${phrase.text}`)

  const rail = mod.railModel([row])
  assert.equal(rail.pills.length, 1)
  assert.ok(/Running/.test(rail.pills[0].status), `rail pill status reads running: ${rail.pills[0].status}`)
  assert.ok(/4 failed/.test(rail.pills[0].status), `rail pill carries the failed count: ${rail.pills[0].status}`)

  // Narrow rail: "4 failed" rides its own non-yielding span (has-live arm),
  // never the tail of the shrinkable progress facts that a 220px pill
  // ellipsizes. The shipped CSS rules are the paint contract.
  {
    const pillTree = mod.Pill({ run: row, sid: 'S1', open: false, onToggle: () => {} })
    const btn = walk(pillTree).find(n => n.props && typeof n.props.className === 'string' && n.props.className.includes('wf-pill-btn'))
    const live = walk(pillTree).find(n => n.props && n.props.className === 'wf-pill-live')
    const facts = walk(pillTree).find(n => n.props && n.props.className === 'wf-pill-facts')
    assert.ok(btn && btn.props.className.includes('has-live'), 'rail pill with failed count uses the has-live arm')
    assert.ok(live, 'rail pill renders the failed count in its own span')
    assert.equal(live.props.children, '· 4 failed', 'the dedicated span carries the exact failed count')
    assert.ok(facts && !/failed/.test(String(facts.props.children)), 'the count is not left in the shrinkable facts span')
    assert.ok(mod.MOTION_CSS.includes('.wf-pill-live {') && /\.wf-pill-live \{[^}]*flex: 0 0 auto;[^}]*white-space: nowrap;/.test(mod.MOTION_CSS),
      'shipped CSS pins the live count as a non-shrinking nowrap span')
    assert.ok(mod.MOTION_CSS.includes('.wf-pill-btn.has-live { gap: 3px; padding: 0 10px; }'),
      'shipped CSS gives the live-count row the narrow floor that keeps 220 px legible')
    assert.ok(/\.wf-pill-btn\.has-live \.wf-pill-word \{[^}]*flex: 0 0 auto;[^}]*white-space: nowrap;/.test(mod.MOTION_CSS),
      'the pill status word never shrinks and never ellipsizes beside the live count')
  }
  // Two-digit live count: the pill live span carries it whole (painted bounds
  // measured in Chromium at 220 px by the lane evidence).
  {
    const held12 = mod.translateRun({ ...rawRow, status: 'held', terminal: false,
      nodes_running: 12, nodes_failed: undefined })
    const two = mod.Pill({ run: held12, sid: 'S2', open: false, onToggle: () => {} })
    const live = walk(two).find(n => n.props && n.props.className === 'wf-pill-live')
    assert.ok(live && live.props.children === '· 12 running', 'pill live span carries a two-digit running count whole')
    assert.ok(held12.status === 'held' && held12.live_held === true, 'control: held two-digit translation')
  }
  // Review 435: at 220 px BOTH the full Running word and the failed count
  // paint whole. Neither fact is hidden or allowed to shrink: the status word
  // and the count are non-shrinking nowrap spans, so the name and progress
  // facts yield (painted bounds at 220-360 px verified in Chromium: word
  // hidden 0 px, count hidden 0 px for 4/34 failed and 12 running).
  {
    const hideRules = mod.MOTION_CSS.match(/[^{}]*\.wf-pill-live[^{}]*\{[^}]*display:\s*none/g)
    assert.equal(hideRules, null, 'no pill rule hides the live count at any width')
    assert.ok(!/@container[^{]*\{[^}]*\.wf-pill-live\s*\{[^}]*display:\s*none/.test(mod.MOTION_CSS),
      'no compact container query hides the live count')
    assert.ok(/\.wf-pill-btn\.has-live \.wf-pill-word \{[^}]*flex: 0 0 auto;[^}]*white-space: nowrap;/.test(mod.MOTION_CSS),
      'the status word is a non-shrinking nowrap span at compact widths')
    assert.ok(/\.wf-pill-live \{[^}]*flex: 0 0 auto;[^}]*white-space: nowrap;/.test(mod.MOTION_CSS),
      'the failed count is a non-shrinking nowrap span at compact widths')

    const rail = mod.PillRail({ runs: [row], sid: 'S4' })
    assert.ok(rail, 'the pill rail renders')
    const plain = mod.Pill({ run: row, sid: 'S4', open: false, onToggle: () => {} })
    const plainBtn = walk(plain).find(n => n.props && typeof n.props.className === 'string' && n.props.className.includes('wf-pill-btn'))
    const plainPill = walk(plain).find(n => n.props && n.props.className === 'wf-pill')
    const plainWord = walk(plain).find(n => n.props && n.props.className === 'wf-pill-word')
    const plainLive = walk(plain).find(n => n.props && n.props.className === 'wf-pill-live')
    assert.equal(plainWord?.props?.children, '· running', 'the pill paints the full Running word')
    assert.equal(plainLive?.props?.children, '· 4 failed', 'the pill paints the failed count beside it')
    assert.ok(/4 failed/.test(String(plainBtn?.props?.['aria-label'] || ''))
      && /running/i.test(String(plainBtn?.props?.['aria-label'] || '')),
      'the pill accessible name carries the status word and the failed count')
    assert.ok(/4 failed/.test(String(plainPill?.props?.title || '')),
      'the pill tooltip carries the failed count')
  }

  const fleet = mod.fleetModel([row], {})
  assert.deepEqual(fleet.running.map(r => r.id), [row.id], 'row lands in the fleet running group')
  assert.deepEqual(fleet.interrupted, [], 'row is not in the interrupted/failed group')
  const fleetRow = mod.PaneRow({ run: row, thisChat: false })
  assert.ok(/Running/.test(said(fleetRow)), `fleet row word is Running: ${said(fleetRow)}`)
  assert.ok(/4 failed/.test(said(fleetRow)), `fleet row shows 4 failed: ${said(fleetRow)}`)

  const collection = mod.collectionModel([row])
  assert.deepEqual(collection.running.map(r => r.id), [row.id], 'collection running bucket holds the row')
  assert.deepEqual(collection.failed, [], 'collection failed bucket is empty')
  assert.equal(mod.trayRunningLabel([row]).line, '1 active run', 'tray caption counts it active, not needing you')

  const trayRow = mod.RunTrayRunRow({ run: row, open: false, onToggleRow: () => {}, onOpenPane: () => {} })
  assert.ok(/running/i.test(said(trayRow)), `tray row reads running: ${said(trayRow)}`)
  assert.ok(/4 failed/.test(said(trayRow)), `tray row shows the failed count: ${said(trayRow)}`)

  // Narrow dock and tray (review 379): the count rides its own non-shrinking
  // span beside a shrinkable word so no narrow width ellipsizes the count,
  // and the tray's fixed Open control keeps its own width. Real paint bounds
  // are measured in Chromium by the lane screenshots; these pin the markup
  // and the shipped CSS rules that produce them.
  {
    const dock = mod.PaneRow({ run: row, thisChat: false, widthTier: 'narrow' })
    const prefix = walk(dock).find(n => n.props && n.props.className === 'wf-fleet-prefix')
    const pword = walk(dock).find(n => n.props && n.props.className === 'wf-fleet-prefix-word')
    const live = walk(dock).find(n => n.props && n.props.className === 'wf-fleet-live')
    assert.ok(prefix && pword && live, 'dock prefix separates the status word from the live count')
    assert.equal(live.props.children, ' · 4 failed', 'dock live span carries the exact failed count')
    assert.ok(mod.MOTION_CSS.includes('.wf-fleet-live {') && /\.wf-fleet-live \{[^}]*flex: 0 0 auto;[^}]*white-space: nowrap;/.test(mod.MOTION_CSS),
      'shipped CSS pins the dock count non-shrinking and nowrap')
    assert.ok(/\.wf-fleet-prefix-word \{[^}]*text-overflow: ellipsis;[^}]*flex: 0 0 auto;/.test(mod.MOTION_CSS),
      'review 382: the dock status word never shrinks below its own width')
    assert.ok(/\.wf-fleet-fact > \.wf-fleet-prefix \{ flex: 0 1 auto; min-width: auto; display: inline-flex;/.test(mod.MOTION_CSS),
      'review 382: the dock prefix floors at the word+count min-content instead of shrinking the word')
    assert.ok(/\.wf-fleet-fact > \.wf-fleet-prefix \{ flex: 0 1 auto; min-width: auto; \}/.test(mod.MOTION_CSS),
      'review 382: the narrow dock prefix keeps the same word+count floor')

    const trayTree = mod.RunTrayRunRow({ run: row, open: false, onToggleRow: () => {}, onOpenPane: () => {} })
    const chip = walk(trayTree).find(n => n.props && typeof n.props.className === 'string' && n.props.className.includes('wf-tray-status'))
    const tlive = walk(trayTree).find(n => n.props && n.props.className === 'wf-tray-live')
    const openBtn = walk(trayTree).find(n => n.props && n.props.className === 'wf-tray-open')
    assert.ok(chip && chip.props.className.includes('has-live'), 'tray status chip uses the has-live arm')
    assert.ok(tlive && tlive.props.children === ' · 4 failed', 'tray live span carries the exact failed count')
    assert.ok(openBtn, 'tray Open control is rendered')
    assert.ok(/\.wf-tray-status\.has-live \{ display: inline-flex; align-items: baseline; flex: 0 0 auto;/.test(mod.MOTION_CSS),
      'review 382: the tray status chip (word + count) never shrinks')
    assert.ok(/\.wf-tray-status\.has-live \.wf-tray-word \{[^}]*flex: 0 0 auto;[^}]*white-space: nowrap;/.test(mod.MOTION_CSS),
      'review 382: the tray status word keeps its full painted width beside the count')
    assert.ok(/\.wf-tray-live \{[^}]*flex: 0 0 auto;[^}]*white-space: nowrap;/.test(mod.MOTION_CSS),
      'shipped CSS pins the tray count non-shrinking and nowrap')
    assert.ok(/\.wf-tray-row \{[^}]*container-type: inline-size;/.test(mod.MOTION_CSS),
      'review 382: the tray row is a size container so the compact paint is width-driven')
    assert.ok(/@container \(max-width: 250px\) \{ \.wf-tray-line \{ display: grid; grid-template-columns: auto auto minmax\(0, 1fr\) minmax\(0, 1fr\) auto; grid-template-areas: "name name name name open" "glyph status facts meta \.";/.test(mod.MOTION_CSS),
      'review 382: below 250 px the tray folds to two grid lines so status, count and Open stay legible together')
    assert.ok(/@container \(max-width: 250px\) \{.*\.wf-tray-open \{ grid-area: open; margin-left: 0; justify-self: end; padding: 0 12px; \}/.test(mod.MOTION_CSS),
      'review 382: the compact tray keeps Open inside the box on its own line')
  }

  const card = mod.NodeCard({ runId: row.id, def: { id: 'bad1', type: 'agent' },
    st: detail.nodes.bad1, gate: null, selected: false, owner: null, events: detail.events })
  assert.ok(/failed/.test(said(card).toLowerCase()), `a failed node card still says failed: ${said(card)}`)

  const retry = mod.retryAvailability(detail)
  assert.equal(retry.state, 'unknown', 'a live failed run is not listed as retry-ineligible: ' + JSON.stringify(retry))
  assert.ok(/Retry availability unknown/.test(retry.label))
}

// Timeline: the live run's clock moves to now and the failed row keeps its red.
{
  const grab = name => {
    const i = src.indexOf(`function ${name}(`)
    assert.ok(i >= 0, `plugin must define ${name}`)
    let depth = 0, j = src.indexOf(') {', i) + 2
    for (; j < src.length; j++) if (src[j] === '{') depth++; else if (src[j] === '}' && --depth === 0) break
    return src.slice(i, j + 1)
  }
  const constGrab = name => {
    const i = src.indexOf(`const ${name} =`)
    assert.ok(i >= 0, `plugin must define const ${name}`)
    const rest = src.slice(i + 1)
    const nx = Math.min(...['\nconst ', '\nfunction ', '\n\n'].map(p => { const j = rest.indexOf(p); return j < 0 ? rest.length : j }))
    return src.slice(i, i + 1 + nx)
  }
  const jsx = (type, props) => ({ type, props })
  const jsxs = jsx
  const code = [
    constGrab('EDGE_TONE'), constGrab('NODE_TONE'), constGrab('timelineTone'),
    grab('fmtDur'), grab('parseTime'), grab('formatTimelineOffset'), grab('Timeline')
  ].join('\n')
  const Timeline = new Function(
    'useValue', 'useTick', 'cn', 'box', 'label', 'Vitals', 'jsx', 'jsxs',
    '$selNode', '$fanItem', '$fanExpanded', 'ItemChips', 'Fragment', 'runIsLive',
    'function box(c,...k){return k.length===1?jsx("div",{className:c,children:k[0]}):jsxs("div",{className:c,children:k})} ' +
    'const useState = v => [v, () => {}], useRef = () => ({}), useId = () => "test", useEffect = () => {}, TimelineAxis = () => null; ' +
    code + '; return Timeline'
  )(() => null, () => {}, (a, ...k) => [a, ...k].filter(Boolean).join(' '),
    undefined, undefined, 'Vitals', jsx, jsxs,
    { get: () => null, set() {} }, { get: () => null, set() {} }, { get: () => null, set() {} }, 'ItemChips', 'Fragment',
    mod.runIsLive || (r => r?.status === 'running'))
  const tones = new Function(`${constGrab('EDGE_TONE')}\n${constGrab('NODE_TONE')}; return NODE_TONE`)()
  const tree = Timeline({ detail })
  const titles = walk(tree).map(n => n.props?.title).filter(x => typeof x === 'string')
  const colors = walk(tree).flatMap(n => Object.values(n.props?.style || {}))
    .filter(v => typeof v === 'string' && Object.values(tones).some(x => x.color === v))
  assert.ok(titles.some(t => t.startsWith('run wall span (first event') && /now/.test(t)),
    `live timeline axis moves to now: ${titles.join(' ; ')}`)
  assert.ok(colors.includes(tones.failed.color), 'failed node span keeps the failed tone')
}

console.log('ALL PASS test_live_failed_run_ui_ivag0')
