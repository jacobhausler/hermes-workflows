// Session workflow tray above the composer (#230): the shipped #22 tray is
// aligned to the owner's PICTURED density — collapsed default is ONE slim
// row `[chevron] N running workflows`, expand-in-place renders THICK per-run
// rows (name, status, exact progress/facts, current running node id, elapsed),
// held decisions stay on the fleet row, a tray row offers one Open handoff, a
// run-row click opens the EXISTING shared MiniGraph for THAT run, and terminal runs leave
// the tray with NO 60 s recap window (the owner's screenshot template has
// none; the pure trayRecap model stays for pane-side parity, the tray itself
// never renders it). Same idiom as test_run_tray.mjs: fake run ledgers +
// stub SDK/react/jsx, R6 (no test reads plugin source text for behaviour —
// only the established atom/no-localStorage/collapse LAWS are asserted at
// source). The behavior pins exercise the sole desktop implementation.
import assert from 'node:assert/strict'
import { readFileSync, writeFileSync, mkdtempSync, rmSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join, dirname } from 'node:path'
import { pathToFileURL } from 'node:url'

const here = dirname(new URL(import.meta.url).pathname)
const src = readFileSync(join(here, '..', 'desktop', 'plugin.js'), 'utf8')

// -- 0. static laws (established precedent: state law only, never behaviour) -----
assert.match(src, /const \$trayOpen = atom\(null\)/,
  'tray open state stays the in-memory plugin atom — never localStorage')
assert.doesNotMatch(src, /localStorage\s*\.\s*(setItem|getItem|removeItem)/,
  'the desktop half never persists state to localStorage (comments may name it)')

// -- 1. load the real module against stub SDK/react/jsx ---------------------------
const stubSdk = `
export const atom = v => { let x = v; return { get: () => x, set: n => { x = n } } }
export const Badge = 'Badge', Button = 'Button', cn = (...a) => a.filter(Boolean).join(' ')
export const Codicon = 'Codicon', EmptyState = 'EmptyState', ScrollArea = 'ScrollArea'
export const StatusDot = 'StatusDot', PanelListRow = 'PanelListRow', PanelPill = 'PanelPill'
export const PanelSectionLabel = 'PanelSectionLabel'
export const host = { state: { focusedSessionId: atom(''), focusedStoredSessionId: atom(''), }, navigate: () => {}, notify: () => {} }
export const ROUTES_AREA = 'routes', PANES_AREA = 'panes', TRANSCRIPT_DIRECTIVE_AREA = 'transcript.directives'
export const COMPOSER_AREAS = { top: 'composer.top' }
export const Tip = 'Tip'
export const SIDEBAR_NAV_AREA = 'sidebar.nav', STATUSBAR_AREAS = { left: 'statusBar.left', right: 'statusBar.right' }
export const useMutation = () => ({ isPending: false, mutate: () => {} })
export const useQueryClient = () => ({ invalidateQueries: () => {} })
export const useQuery = q => {
  const key = q && q.queryKey
  if (key && key[1] === 'run') { globalThis.__stubLastRunId = key[2]; return { data: globalThis.__stubDetail } }
  return { data: globalThis.__stubRuns ? { runs: globalThis.__stubRuns } : undefined }
}
export const useValue = a => {
  if (!a || typeof a.get !== 'function') return null
  if (globalThis.__stubOverrides && globalThis.__stubOverrides.has(a)) return globalThis.__stubOverrides.get(a)
  return a.get()
}
export const ctxRestStub = () => Promise.reject(new Error('no backend in test'))
`
const stubReact = `
export const useEffect = () => {}, useId = () => 'st-0', useRef = () => ({ current: null }), useState = i => [typeof i === 'function' ? i() : i, () => {}]
export default { useEffect, useId, useRef, useState }
`
const stubJsx = `
export const jsx = (type, props, key) => ({ type, props: props || {}, key })
export const jsxs = jsx
export const Fragment = 'Fragment'
`
const tmp = mkdtempSync(join(tmpdir(), 'wf-sess-tray-'))
const sdkPath = join(tmp, 'sdk-stub.mjs'); writeFileSync(sdkPath, stubSdk)
const reactPath = join(tmp, 'react-stub.mjs'); writeFileSync(reactPath, stubReact)
const jsxPath = join(tmp, 'jsx-stub.mjs'); writeFileSync(jsxPath, stubJsx)
const load = async (file, subst) => {
  const modPath = join(tmp, subst)
  writeFileSync(modPath, readFileSync(file, 'utf8')
    .replaceAll("'@hermes/plugin-sdk'", JSON.stringify(pathToFileURL(sdkPath).href))
    .replaceAll("'react/jsx-runtime'", JSON.stringify(pathToFileURL(jsxPath).href))
    .replaceAll("'react'", JSON.stringify(pathToFileURL(reactPath).href)))
  return import(pathToFileURL(modPath).href)
}
const mod = await load(join(here, '..', 'desktop', 'plugin.js'), 'plugin-under-test.mjs')
const mirror = await load(join(here, '..', 'desktop', 'plugin.js'), 'plugin-under-test-2.mjs')

// -- helpers (test_run_tray idiom) -------------------------------------------------
const mk = (id, status, sid, extra = {}) => ({
  id, name: id, status, owner: { session_id: sid },
  started: '2026-10-05T04:00:00Z', updated: '2026-10-05T04:05:00Z', ...extra
})
const textOf = node => {
  if (node == null || typeof node === 'boolean') return ''
  if (typeof node === 'string') return node
  if (Array.isArray(node)) return node.map(textOf).join(' ')
  if (typeof node.type === 'function') return textOf(node.type(node.props))
  return textOf(node.props?.children)
}
const findBy = (node, pred, out = []) => {
  if (node == null || typeof node === 'boolean' || typeof node === 'string') return out
  if (Array.isArray(node)) { node.forEach(n => findBy(n, pred, out)); return out }
  if (pred(node)) out.push(node)
  if (typeof node.type === 'function') { findBy(node.type(node.props), pred, out); return out }
  findBy(node.props?.children, pred, out)
  return out
}
const keyed = (node, key, out = []) => findBy(node, n => n.key === key, out)

const { trayLiveModel, trayRunningLabel, flipChevron, toggleTray, SessionStrip } = mod
assert.equal(typeof trayLiveModel, 'function', 'trayLiveModel is an exported pure model (#230 item 1)')
assert.equal(typeof trayRunningLabel, 'function', 'trayRunningLabel is exported (#230 pictured density)')
assert.equal(typeof flipChevron, 'function', 'flipChevron is the pure chevron transition fn (item 2)')

// -- 2. live-set session model: held first, then running by started desc -----------
// SAME ordering as splitRuns (the rail law), proven against splitRuns on one
// fake ledger; cron_-shaped owner inclusion + blank-owner exclusion per the
// ownedRuns law (the tray keys on the owner VALUE).
{
  const runs = [
    mk('r-old', 'running', 'S1', { started: '2026-10-05T03:55:00Z' }),
    mk('r-new', 'running', 'S1', { started: '2026-09-23T14:30:41Z' }),
    mk('h1', 'held', 'S1', { started: '2026-10-05T03:40:00Z', held_gate: { id: 'go', question: 'Ship the cut?', options: ['ship', 'hold'] } }),
    mk('done1', 'done', 'S1'),
    mk('fail1', 'failed', 'S1'),
    mk('stop1', 'stopped', 'S1'),
    mk('cron-owned', 'running', 'cron_daily_report'),
    mk('blank', 'running', ''),
    mk('other', 'running', 'S2'),
  ]
  const scoped = mod.trayScoping(runs, 'S1')
  const live = trayLiveModel(scoped)
  assert.deepEqual(live.map(r => r.id), ['h1', 'cron-owned', 'r-old', 'r-new'],
    'live set: held pinned first, then running by started desc; terminal runs left; cron_-shaped owner included; blank-owner excluded')
  // Same ordering as splitRuns over the identical owned set (minus terminal):
  // splitRuns caps active at 3 (the rail policy), so the parity check is the
  // PREFIX — the live set is the uncapped superset in the same order.
  const { active } = mod.splitRuns(scoped)
  assert.deepEqual(live.slice(0, active.length).map(r => r.id), active.map(r => r.id),
    'the tray live-set ordering is THE SAME ordering as splitRuns (prefix parity; tray stays uncapped)')
  assert.ok(live.length >= active.length, 'the live set holds every splitRuns active row')
}

// -- 3. pictured density: approved attention-first collection caption ------------
{
  const runs = [
    mk('h1', 'held', 'S1'),
    mk('p1', 'partial', 'S1'),
    mk('b1', 'running', 'S1'),
    mk('f1', 'done', 'S1'),   // clean history remains outside the composer collection
  ]
  const label = trayRunningLabel(runs)
  assert.equal(runs.length, 4, 'source rows include one history record beside three collection rows')
  assert.equal(label.count, 3, 'caption count is the held/partial/running collection, excluding clean history')
  // REVISIONS item 14 + review #51: the leading number is the ACTIVE pill
  // total; the attention count is stated separately so one running row never
  // reads as needing the operator ("3 need you" over 2 attention rows + 1 run).
  assert.equal(label.line, '2 of 3 runs need you · 1 held · 1 partial', `mixed tray caption, got: ${label.line}`)
  assert.equal(trayRunningLabel([mk('h1', 'held', 'S1'), mk('b1', 'running', 'S1'), mk('b2', 'running', 'S1')]).line,
    '1 of 3 runs need you · 1 held', 'a single attention row keeps the "of N runs" plural noun and verb agreement (review33 B1: was "needs you")')
  assert.equal(trayRunningLabel([mk('h1', 'held', 'S1'), mk('p1', 'partial', 'S1')]).line, '2 runs need you · 1 held · 1 partial',
    'held + partial use the exact attention-first copy')
  assert.equal(trayRunningLabel([mk('b1', 'running', 'S1')]).line, '1 active run', 'no attention -> N active runs, no echo breakdown')
  assert.equal(trayRunningLabel([]).line, 'No active runs', 'empty set reads No active runs (never a fabricated count)')
  // No 60 s recap window on the tray: finished-only ledgers are hidden AT ONCE
  // at any wall clock (trayRecap remains a pure pane-side model, untouched).
  // est-z717: trayShouldShow's SECOND arg is now the settings gate (the old
  // #22 wall-clock parity arg is retired — #230 ignored it anyway, there is
  // no recap window). A live ledger shows ONLY under gate === true.
  const doneRuns = [mk('d1', 'done', 'S1', { nodes_done: 4, nodes_total: 4, updated: '2026-10-05T05:59:59Z' })]
  assert.equal(mod.trayShouldShow(trayLiveModel(mod.trayScoping(doneRuns, 'S1')), true), false,
    'terminal-only ledger -> tray hidden IMMEDIATELY (no 60 s recap window)')
  assert.equal(mod.trayShouldShow(trayLiveModel(mod.trayScoping([mk('b', 'running', 'S1')], 'S1')), true), true,
    'a live run keeps the tray visible (gate true)')
  assert.equal(mod.trayShouldShow(trayLiveModel([]), true), false, 'zero live rows -> tray hidden')
  // z717 SETTINGS GATE pure-model pins: absent/false/non-true => NO tray even
  // with live runs (default OFF until #133724 lands the native tray area).
  assert.equal(mod.trayShouldShow(trayLiveModel(mod.trayScoping([mk('b', 'running', 'S1')], 'S1'))), false,
    'z717: gate absent -> hidden even with a live run (default OFF)')
  assert.equal(mod.trayShouldShow(trayLiveModel(mod.trayScoping([mk('b', 'running', 'S1')], 'S1')), false), false,
    'z717: gate false -> hidden even with a live run')
  assert.equal(mod.trayShouldShow(trayLiveModel(mod.trayScoping([mk('b', 'running', 'S1')], 'S1')), 1), false,
    'z717: only literal true opens the gate — truthy non-boolean stays closed')
  assert.equal(mirror.trayShouldShow(mirror.trayRunModel([mk('b', 'running', 'S1')]), true), true,
    'mirror honors the gate too (true -> visible)')
  assert.equal(mirror.trayShouldShow(mirror.trayRunModel([mk('b', 'running', 'S1')])), false,
    'mirror defaults OFF identically')
}

// -- 4. collapsed default: ONE slim row [chevron] + label, chevron from flipChevron --
{
  const collapsed = mod.RunTrayRow({ runs: mod.trayScoping([mk('b1', 'running', 'S1'), mk('f1', 'done', 'S1')], 'S1'), expanded: false })
  assert.ok(collapsed, 'collapsed tray row renders')
  const txt = textOf(collapsed)
  assert.match(txt, /1 active run\b/, `collapsed row reads the honest caption, got: ${txt}`)
  assert.equal(txt.trim().split(/\s+/).filter(t => t === '▾' || t === '▴').length, 1,
    'exactly ONE chevron on the slim row')
  assert.ok(/▾/.test(txt), 'collapsed chevron points down (flipChevron(false) === ▾)')
  assert.equal(flipChevron(false), '▾'); assert.equal(flipChevron(true), '▴')
  assert.equal(flipChevron('▴'), '▾', 'flipChevron flips the current glyph (pure transition fn)')
  // Purged-Tailwind law: no host utility class on the row. RC11 r4: the band
  // rides the PLUGIN's own sheet class (.wf-tray-head, injected with the
  // plugin), never a Tailwind utility the host build could purge.
  const row = collapsed.type === 'div' || typeof collapsed.type === 'string' ? collapsed : null
  assert.ok(row, 'collapsed row is a plain element')
  assert.equal(row.props.className, 'wf-tray-head', 'collapsed row uses the plugin sheet class only (no Tailwind utility)')
  assert.match(src, /\.wf-tray-head \{[^}]*min-height: var\(--wf-touch\)/, 'the sheet rule carries the 44px band')
  // Every colour on the collapsed row reads the ONE --ui var table.
  const flat = JSON.stringify(collapsed)
  for (const m of flat.matchAll(/color:\s*["']([^"']+)["']/g)) {
    assert.ok(m[1].includes('--ui'), `collapsed colour '${m[1]}' must read a --ui CSS var (ONE tone table)`)
  }
}

// -- 5. expand-in-place: rows keep name, status, x/y + facts, node id, elapsed --
{
  globalThis.__stubRuns = [
    mk('h1', 'held', 'S1', { started: '2026-10-05T03:40:00Z', nodes_done: 1, nodes_total: 3, nodes: { prep: { status: 'done' }, go: { status: 'held' }, post: { status: 'pending' } }, held_gate: { id: 'go', question: 'Ship the cut to prod?', options: ['ship', 'hold'] } }),
    mk('b1', 'running', 'S1', { nodes_done: 2, nodes_total: 5, nodes: { a: { status: 'done' }, b: { status: 'done' }, c: { status: 'running' }, d: { status: 'pending' }, e: { status: 'pending' } } }),
    mk('d1', 'done', 'S1', { nodes_done: 3, nodes_total: 3 }),
  ]
  globalThis.__stubOverrides = new Map([[mod.$trayOpen, { expanded: true, openRun: 'b1' }], [mod.$trayGate, true]])
  globalThis.__stubDetail = { id: 'b1', name: 'b1', status: 'running', nodes: { a: { status: 'done' }, b: { status: 'done' }, c: { status: 'running' }, d: { status: 'pending' }, e: { status: 'pending' } } }
  const open = SessionStrip()
  assert.ok(open, 'tray renders with live runs')
  const txt = textOf(open)
  assert.ok(txt.includes('b1') && txt.includes('h1'), 'expanded tray names each live run')
  assert.ok(txt.includes('2/5'), 'thick row shows nodes_done/nodes_total')
  assert.ok(txt.includes('→ c'), 'thick row shows the CURRENT running node id')
  assert.ok(!txt.includes('Ship the cut'), 'the tray does not duplicate the held question')
  assert.equal(findBy(open, n => typeof n.type === 'function' && n.type.name === 'GateActions').length, 0,
    'the expanded tray is a handoff, not a second gate decision surface')
  assert.ok(/\d+m( \d+s)?/.test(txt), 'thick row shows elapsed time')
  // The visible held/running rows keep their exact facts; clean completion is
  // history and stays in Workflows rather than entering the composer collection.
  const byKey = key => findBy(open, n => n.key === key)
  assert.equal(findBy(open, n => n.type === 'svg').length, 0, 'tray rows carry no progress ring (ratio = x/y text)')
  assert.ok(!txt.includes('3/3'), 'the clean history row and its metrics are absent from the tray')
  assert.equal(findBy(open, n => n.props?.className === 'wf-tray-row').some(n => n.props['data-tray-row'] === 'd1'), false,
    'the clean run does not render in the composer collection')
  assert.ok(!txt.includes('last run done'), 'NO 60 s recap window on the tray')
  // Click 2: the row click opens the EXISTING shared MiniGraph for THAT run —
  // the runQuery key equals the clicked id (stub records it).
  const rowClick = keyed(open, 'rr-b1')[0]
  assert.ok(rowClick, 'b1 thick row rendered')
  rowClick.props.onClick({ stopPropagation: () => {} })
  // RC11 r4 (RC-17 node-strip pill law): the accordion body is the text-only
  // chain (TrayChain) for THAT run, not the Dot/connector MiniGraph.
  const mini = findBy(open, n => typeof n.type === 'function' && n.type.name === 'TrayChain')
  assert.equal(mini.length, 1, 'exactly one accordion-opened row renders the node chain')
  assert.equal(globalThis.__stubLastRunId, 'b1', 'runQuery key equals the CLICKED run id')
  assert.ok(byKey('open').some(n => n.props?.children === 'Open'), 'row keeps the bigger-pane escalation (one ghost Open)')
  globalThis.__stubOverrides = null
}

// -- 6. dedupe via the REAL SessionStrip render (item 5) ----------------------------
{
  sdkReload: {
    // DirectiveCard + pill rail stay as they are; tray rows expose Open only.
    const runs = [
      mk('h1', 'held', 'S1', { held_gate: { id: 'g1', question: 'Ship?', options: ['a'] } }),
      mk('h2', 'held', 'S1', { started: '2026-10-05T03:30:00Z', held_gate: { id: 'g2', question: 'Deploy?', options: ['a'] } }),
      mk('b1', 'running', 'S1'),
    ]
    globalThis.__stubRuns = runs
    globalThis.__stubOverrides = new Map([[mod.$trayOpen, { expanded: true, openRun: null }], [mod.$trayGate, true]])
    const tree = SessionStrip()
    const ga = findBy(tree, n => typeof n.type === 'function' && n.type.name === 'GateActions')
    assert.equal(ga.length, 0, 'no GateActions are duplicated inside the expanded tray')
    assert.equal(findBy(tree, n => n.props?.className === 'wf-tray-open' && n.props?.children === 'Open').length, 3,
      'each of the three active tray items has exactly one Open handoff')
    const fleetRow = mod.PaneRow({ run: mk('fleet-gate', 'held', 'S1', {
      held_gate: { id: 'fleet-g', question: 'Fleet decision?', options: ['approve', 'hold'] }
    }), thisChat: false })
    assert.equal(findBy(fleetRow.props.title, n => typeof n.type === 'function' && n.type.name === 'GateActions').length, 1,
      'the fleet held row still owns the real gate decisions')
    assert.ok(textOf(fleetRow.props.title).includes('Fleet decision?'), 'the fleet row still presents the exact gate question')
    const rail = findBy(tree, n => typeof n.type === 'function' && n.type.name === 'PillRail')
    assert.equal(rail.length, 1, 'the pill rail stays mounted, untouched, beside the tray')
    // 2.1 (D3): the pill remains only a navigation surface; gate decisions
    // stay with the fleet row and are not duplicated by either tray row.
    assert.ok(!('suppressGates' in rail[0].props), 'the retired second-surface suppressor stays deleted')
    assert.equal(findBy(tree, n => typeof n.type === 'function' && n.type.name === 'DirectiveCard').length, 0,
      'SessionStrip renders no DirectiveCard (the in-transcript card stays transcript-side, untouched)')
    assert.match(src, /TRANSCRIPT_DIRECTIVE_AREA/, 'DirectiveCard registration untouched (transcript directives area)')
    globalThis.__stubOverrides = null
  }
}

// -- 7. collapse laws on the TRAY path (source-assert precedent, item 4) -----------
assert.match(src, /if \(e\.key === 'Escape'\)\s*\{\s*if \(trayExpanded\) \$trayOpen\.set\(null\)/,
  'Esc collapses the expanded tray FIRST on the tray path')
assert.match(src, /trayExpanded && trayRef\.current && trayRef\.current\.contains\(e\.target\)/,
  'click-away excludes clicks inside the open tray (trayRef contains check)')
assert.match(src, /\$trayOpen\.set\(null\) \}, \[pairKey\]/,
  'sid-change collapses the tray (in-memory atom reset on pairKey change)')
assert.match(src, /window\.addEventListener\('click', onDocClick\)/,
  'click-away rides the single window-level listener (no DOM-node listeners)')
// #230 spec 5 (feature-detect idiom, corrected on harvest): the issue body's
// item 6 demands the strip "rides the real tray area when core exposes it —
// same feature-detect idiom as COMPOSER_AREAS.underside ?? COMPOSER_AREAS.top",
// so the single-mount chain is tray ?? underside ?? top (test_register_surface
// 1b′ locks the tray head at the registration site). The harvested literal
// `underside ?? top` regex contradicted the issue body and the merged item-0
// test — widened to the real feature-detected mount: the inline ?? chain OR
// the sessionStripArea helper that carries it.
assert.match(src, /register\(\{[^}]*id: 'session-strip'[^}]*area: (sessionStripArea\(COMPOSER_AREAS\)|COMPOSER_AREAS\.underside \?\? COMPOSER_AREAS\.top)/,
  'the tray rides the feature-detected composer mount (no duplicate surface — spec 5)')
assert.match(src, /composerAreas\?\.tray \?\? composerAreas\?\.underside \?\? composerAreas\?\.top/,
  'the feature-detect chain carries the tray head — rides the real tray area when core exposes it (#230 item 6)')

// -- 8. the sole desktop implementation renders the real bodies ---------------------------
{
  // plugin.js may NEVER import the mirror (test_11_ui_imports freezes its
  // imports at the three SDK sources): assert the freeze from here too.
  assert.doesNotMatch(src, /import\s[^\n]*runtray/, 'plugin.js never imports runtray.mjs')
  for (const name of ['trayScoping', 'trayRunModel', 'trayLiveModel', 'trayRunningLabel',
    // 2.1 (D22): the doc mirror is gone; its laws live as plugin exports —
    // the retired aggregate/recap/ack names stay dead (test_run_tray pins).
    'trayOrder', 'trayCleanFoldModel', 'collectionModel', 'toggleTray', 'flipChevron',
    'RunTrayRow', 'RunTrayRunRow', 'RunTray']) {
    assert.equal(typeof mirror[name], 'function', `mirror exports ${name} as a real body (never a throwing shell)`)
  }
  // Mirror pure models agree with plugin.js on the SAME fake ledger.
  const runs = [
    mk('h1', 'held', 'S1', { started: '2026-10-05T03:40:00Z' }),
    mk('b1', 'running', 'S1', { started: '2026-10-05T04:01:00Z' }),
    mk('b2', 'running', 'S1', { started: '2026-10-05T04:02:00Z' }),
    mk('f1', 'done', 'S1'),
    mk('blank', 'running', ''),
  ]
  assert.deepEqual(mirror.trayLiveModel(mirror.trayScoping(runs, 'S1')).map(r => r.id),
    mod.trayLiveModel(mod.trayScoping(runs, 'S1')).map(r => r.id),
    'mirror trayLiveModel mirrors plugin.js on the same ledger')
  assert.equal(mirror.trayRunningLabel(runs).line, mod.trayRunningLabel(runs).line,
    'mirror trayRunningLabel mirrors the pictured line')
  assert.deepEqual(mirror.toggleTray(null, 'a'), mod.toggleTray(null, 'a'), 'mirror toggleTray mirrors')
  assert.equal(mirror.flipChevron(true), mod.flipChevron(true), 'mirror flipChevron mirrors')
  // Collapsed row: the mirror renders the SAME visible text + the SAME shape
  // (normalised: drop keys/styles — pure bodies must not fork the density).
  const norm = node => {
    if (node == null || typeof node === 'boolean' || typeof node === 'string') return node
    if (Array.isArray(node)) return node.map(norm)
    return { type: node.type, children: norm(node.props?.children) }
  }
  const props = { runs: mod.trayScoping([mk('b1', 'running', 'S1')], 'S1'), expanded: false }
  assert.deepEqual(norm(mirror.RunTrayRow(props)), norm(mod.RunTrayRow(props)),
    'mirror collapsed row renders the SAME tree as plugin.js (design-doc truth)')
  const mTxt = textOf(mirror.RunTrayRow(props))
  assert.match(mTxt, /1 active run\b/, 'mirror collapsed row reads the honest caption too')
  assert.ok(/▾/.test(mTxt), 'mirror collapsed chevron points down')
  // Thick rows render through the mirror too (real bodies, not null).
  const thick = mirror.RunTrayRunRow({ run: mk('b1', 'running', 'S1', { nodes_done: 2, nodes_total: 5 }), band: 'building', open: false })
  assert.ok(thick, 'mirror RunTrayRunRow renders a real body')
  assert.match(textOf(thick), /2\/5/, 'mirror thick row shows node progress')
}

// -- 9. review #233 (zap @7e1cce8): blank-sid root parity + fleet gate ownership -----
{
  // Root parity at blank sid: the mount owner pre-scopes under the
  // focus-degraded law and hands RunTray sid ''. The mirror must render the
  // same live ledger, not null.
  const runs = [mk('h1', 'held', 'S1'), mk('b1', 'running', 'S1'), mk('d1', 'done', 'S1')]
  const ws = n => textOf(n).replace(/\s+/g, ' ').trim()
  for (const trayOpen of [null, { expanded: true, openRun: null }]) {
    const p = { runs, sid: '', trayOpen, trayRef: { current: null }, trayEnabled: true }
    const real = mod.RunTray(p)
    const mirrored = mirror.RunTray(p)
    assert.ok(real, 'plugin.js RunTray renders the pre-scoped ledger at blank sid')
    assert.ok(mirrored, 'mirror RunTray renders the pre-scoped ledger at blank sid (not null)')
    assert.equal(ws(mirrored), ws(real), 'mirror root text == plugin.js root text at blank sid')
  }
  // Nonblank control stays in parity too.
  const p1 = { runs, sid: 'S1', trayOpen: null, trayRef: { current: null }, trayEnabled: true }
  assert.equal(ws(mirror.RunTray(p1)), ws(mod.RunTray(p1)), 'nonblank-sid parity control')

  // Fleet rows own gate decisions. The session strip and its tray are
  // navigation/handoff surfaces, so they never mount GateActions regardless
  // of the tray setting or disclosure state.
  const held = [
    mk('h1', 'held', 'S1', { held_gate: { id: 'g1', question: 'Ship?', options: ['a'] } }),
    mk('b1', 'running', 'S1'),
  ]
  const gaOf = tree => findBy(tree, n => typeof n.type === 'function' && n.type.name === 'GateActions').length
  const railOf = tree => findBy(tree, n => typeof n.type === 'function' && n.type.name === 'PillRail')[0]
  globalThis.__stubRuns = held
  for (const [label, overrides] of [
    ['gate off', new Map([[mod.$trayGate, false]])],
    ['settings unanswered (bootstrap failed)', new Map([[mod.$trayGate, null]])],
    ['gate on, tray collapsed', new Map([[mod.$trayGate, true], [mod.$trayOpen, null]])],
  ]) {
    globalThis.__stubOverrides = overrides
    const tree = SessionStrip()
    assert.ok(!('suppressGates' in railOf(tree).props), `${label}: no suppressor prop — nothing to suppress`)
    assert.equal(gaOf(tree), 0, `${label}: the session strip is not a gate decision surface`)
  }
  globalThis.__stubOverrides = new Map([[mod.$trayGate, true], [mod.$trayOpen, { expanded: true, openRun: null }]])
  const exp = SessionStrip()
  // Expanded rows still expose only their Open handoff.
  assert.ok(!('suppressGates' in railOf(exp).props), 'gate on + expanded: no suppressor prop exists')
  assert.equal(gaOf(exp), 0, 'gate on + expanded: GateActions remains absent from the tray')
  assert.equal(findBy(exp, n => n.props?.className === 'wf-tray-open' && n.props?.children === 'Open').length, 2,
    'the two active items each retain one Open handoff')
  globalThis.__stubOverrides = null
}

rmSync(tmp, { recursive: true, force: true })
console.log('ALL PASS test_session_tray (live-set model + splitRuns parity, cron/owner law, honest caption, slim collapsed row + flipChevron, exact row facts, text-only chain, one Open per tray item, gate decisions stay on fleet, collapse laws, single implementation)')
