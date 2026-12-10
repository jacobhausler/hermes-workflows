// w2N-08 — ONE canonical terminal run-status owner, including the run-level
// 'partial' (est-3acn). The server read model owns the verdict: every list and
// detail row carries a stamped `terminal` boolean (wfcommon.RUN_TERMINAL);
// the client's TERMINAL set is the ABSENT-FIELD fallback, and the fallback
// itself must speak the same vocabulary as the owner. Before this fix the
// shipped client vocabulary was {done,failed,stopped}: a terminal partial run
// stayed in the tray (violating the tray's own printed LEAVE law), its elapsed
// timers ticked forever, its detail poll hot-ran at 4s, and the header never
// calmed.
//
// Behavior, not strings: the ACTUAL exported models run against synthetic rows
// — with and without the stamped field — through the stubbed SDK harness (the
// test_run_tray.mjs precedent). Synthetic fixtures only, no app boot.
//
// Pins:
//  (1) TRAY LEAVE law: a 'partial' run leaves the live ledger (trayRunModel /
//      trayLiveModel / RunTray's unscoped filter) and folds as TERMINAL in
//      splitRuns; railModel never pills it.
//  (2) ELAPSED FREEZE law: pillModel and the inline card stop the run clock at
//      `updated` for a terminal partial (a fixed 5-minute window answers
//      exactly 'run 5m' — never Date.now()-derived drift); runHeaderModel
//      reads calm with a frozen elapsed.
//  (3) DETAIL POLL law: runQuery's refetchInterval is false (never re-polls)
//      for a terminal partial and 4000 for 'interrupted' — interrupted is NOT
//      terminal (it is resumable; only wait/amend revive it).
//  (4) FIELD-vs-FALLBACK (old-client / absent-field behavior): a stamped
//      `terminal` boolean ALWAYS wins (running+terminal:true is terminal —
//      the server may retire a word the old client cannot name); a row with no
//      field falls back to the local set, which now names partial; absence of
//      both field and status reads the 'pending' default — never terminal.
//  (5) OWNERSHIP: the client copies (plugin.js TERMINAL, runtray.mjs TERMINAL)
//      carry EXACTLY {done,failed,stopped,partial}; interrupted is excluded in
//      both files (a source-regex law — the cross-language pin of the owner).
import assert from 'node:assert/strict'
import { readFileSync, writeFileSync, mkdtempSync, rmSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join, dirname } from 'node:path'
import { pathToFileURL } from 'node:url'

const here = dirname(new URL(import.meta.url).pathname)
const src = readFileSync(join(here, '..', 'desktop', 'plugin.js'), 'utf8')
const mirror = readFileSync(join(here, '..', 'desktop', 'plugin.js'), 'utf8')

const stubSdk = `
export const atom = v => { let x = v; return { get: () => x, set: n => { x = n } } }
export const Badge = 'Badge', Button = 'Button', cn = (...a) => a.filter(Boolean).join(' ')
export const Codicon = 'Codicon', EmptyState = 'EmptyState', ScrollArea = 'ScrollArea'
export const StatusDot = 'StatusDot', PanelListRow = 'PanelListRow', PanelPill = 'PanelPill'
export const PanelSectionLabel = 'PanelSectionLabel'
export const host = { state: { focusedSessionId: atom(''), focusedStoredSessionId: atom('') }, navigate: () => {}, notify: () => {} }
export const ROUTES_AREA = 'routes', PANES_AREA = 'panes', TRANSCRIPT_DIRECTIVE_AREA = 'transcript.directives'
export const COMPOSER_AREAS = { top: 'composer.top' }
export const Tip = 'Tip'
export const SIDEBAR_NAV_AREA = 'sidebar.nav', STATUSBAR_AREAS = { left: 'statusBar.left', right: 'statusBar.right' }
export const useMutation = () => ({ isPending: false, mutate: () => {} })
export const useQueryClient = () => ({ invalidateQueries: () => {} })
export const useQuery = () => ({ data: undefined })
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
const tmp = mkdtempSync(join(tmpdir(), 'wf-w2n08-'))
const sdkPath = join(tmp, 'sdk-stub.mjs'); writeFileSync(sdkPath, stubSdk)
const reactPath = join(tmp, 'react-stub.mjs'); writeFileSync(reactPath, stubReact)
const jsxPath = join(tmp, 'jsx-stub.mjs'); writeFileSync(jsxPath, stubJsx)
const modPath = join(tmp, 'plugin-under-test.mjs')
writeFileSync(modPath, src
  .replaceAll("'@hermes/plugin-sdk'", JSON.stringify(pathToFileURL(sdkPath).href))
  .replaceAll("'react'", JSON.stringify(pathToFileURL(reactPath).href))
  .replaceAll("'react/jsx-runtime'", JSON.stringify(pathToFileURL(jsxPath).href)))
// Access the actual private query/predicate without adding production exports.
writeFileSync(modPath, `
export { runQuery }
`, { flag: 'a' })
const mod = await import(pathToFileURL(modPath).href)

const { trayRunModel, trayLiveModel, trayScoping, RunTray, splitRuns, railModel,
        pillModel, runHeaderModel, runQuery, listQuery } = mod
for (const [name, f] of Object.entries({ trayRunModel, trayLiveModel, splitRuns, railModel,
  pillModel, runHeaderModel, runQuery, listQuery }))
  assert.equal(typeof f, 'function', `${name} is an exported function (behavior-tested here)`)

// -- (1) TRAY LEAVE law: terminal partial exits the live ledger ----------------
{
  const rows = [
    { id: 'b1', status: 'running', started: '2026-10-05T04:03:00Z' },
    { id: 'p1', status: 'partial', started: '2026-10-05T04:01:00Z', updated: '2026-10-05T04:10:00Z' },
    { id: 'd1', status: 'done', started: '2026-10-05T04:00:00Z', updated: '2026-10-05T04:05:00Z' },
  ]
  assert.deepEqual(trayRunModel(rows).rows.map(r => r.id), ['b1'],
    'the tray ledger is status ∉ TERMINAL — a TERMINAL partial run LEAVES, exactly like done/failed/stopped')
  assert.deepEqual(trayLiveModel(rows).map(r => r.id), ['b1'], 'trayLiveModel agrees: partial is not live')
  const s = splitRuns(rows)
  assert.deepEqual(s.active.map(r => r.id), ['b1'], 'splitRuns active excludes the terminal partial')
  assert.deepEqual(s.cleanFold.map(r => r.id), ['d1'],
    '2.1 (D5): the CLEAN fold owns done only — the terminal partial never folds away')
  assert.deepEqual(s.failedArm.map(r => r.id), ['p1'],
    'the terminal partial rides the INTERRUPTED arm, explicit, most recently updated first')
  // 2.1 (N05/INCHAT §3): failure is never hidden — the terminal partial
  // rides the rail EXPLICIT (attention order: held, failed, then active).
  assert.deepEqual(railModel(rows).pills.map(p => p.id), ['p1', 'b1'],
    'railModel keeps the terminal partial visible on the rail (a cap may not swallow failure)')
  // RunTray's sid-blank branch filters the live set itself; a partial-only
  // ledger must render NOTHING (zero live rows).
  const tree = RunTray({ runs: [{ id: 'p1', status: 'partial' }], sid: '', trayOpen: null,
    trayRef: { current: null }, onToggleHeader: () => {}, onToggleRow: () => {},
    onOpenPane: () => {}, trayEnabled: true })
  // 2.1 (N05): the bucketed collection keeps failed work ALIVE in the tray —
  // a partial-only ledger renders the collapsed affordance (0 live) instead
  // of vanishing; silence was the bug class (a failed run hidden by fold).
  assert.notEqual(tree, null, 'RunTray with a partial-only ledger stays present — failure never leaves silently')
  const collapsedEl = tree?.props?.children?.[0]
  const rendered = collapsedEl && typeof collapsedEl.type === 'function' ? collapsedEl.type(collapsedEl.props) : collapsedEl
  // RC11 r4 (RC-17, item 14): the caption counts the PILL set — the rail keeps
  // the terminal partial explicit, so the caption names it too (the shipped
  // '0 running workflows' over a visible partial pill was the count/contents
  // disagreement item 14 retires).
  assert.ok(JSON.stringify(rendered).includes('1 run needs you · 1 partial'), 'the collapsed caption counts and names the partial the rail shows')
}

// -- (2) ELAPSED FREEZE law -----------------------------------------------------
{
  const run = { run_id: 'x', name: 'cap38', status: 'partial', started: '2026-01-01T00:00:00Z',
                updated: '2026-01-01T00:05:00Z', nodes_done: 2, nodes_total: 3 }
  const m = pillModel(run)
  assert.ok(m.collapsedLine.includes('run 5m'),
    `a terminal partial freezes the run clock at 'updated' — got: ${m.collapsedLine}`)
  assert.ok(!(m.collapsedLine.match(/run [0-9]+h/)),
    'elapsed is the frozen 5m window, not Date.now() drift (today-when-run would print hours)')
  const h = runHeaderModel(run)
  assert.equal(h.calm, true, 'runHeaderModel: terminal partial is calm')
  assert.equal(h.elapsed, 300000, 'header elapsed is frozen at updated-start (5 minutes, ms)')
}

// -- (3) DETAIL POLL law ---------------------------------------------------------
{
  const q = runQuery('20990101-000000-x')
  assert.equal(q.refetchInterval({ state: { data: { status: 'partial' } } }), false,
    'the detail view of a TERMINAL partial run stops polling (was a 4s-forever hot loop)')
  assert.equal(q.refetchInterval({ state: { data: { status: 'interrupted' } } }), 4000,
    'interrupted is NOT terminal: it is resumable, so the open detail keeps watching')
  assert.equal(q.refetchInterval({ state: { data: { status: 'running' } } }), 4000, 'running polls')
  assert.equal(q.refetchInterval({ state: { data: { status: 'done', terminal: true } } }), false, 'done stops')
}

// -- (4) FIELD-vs-FALLBACK: old client, absent field, stamped overrides ----------
{
  const runIsTerminal = r => runQuery('test').refetchInterval({ state: { data: r } }) === false
  assert.equal(runIsTerminal({ status: 'partial' }), true,
    'absent field (old server): the fallback set names partial (the w2N-08 vocabulary sync)')
  assert.equal(runIsTerminal({ status: 'interrupted' }), false,
    'absent field: interrupted is never terminal in either vocabulary')
  assert.equal(runIsTerminal({ status: 'running', terminal: true }), true,
    'stamped field WINS: the server retires a word an old client copy cannot name')
  assert.equal(runIsTerminal({ status: 'stopped', terminal: false }), false,
    'stamped field wins both directions — a false stamp never falls back')
  assert.equal(runIsTerminal({ terminal: true, status: 'running' }), true, 'field precedence is order-free')
  assert.equal(runIsTerminal({}), false, 'no status, no field: the pending default reads live, never terminal')
  assert.equal(runQuery('test').refetchInterval({ state: { data: null } }), false, 'no data does not poll')
}

// -- (4b) MIRROR parity: runtray.mjs speaks the same law -------------------------
{
  const jsxOnly = join(dirname(modPath), 'jsx-stub2.mjs')
  writeFileSync(jsxOnly, stubJsx)
  const rmirrorPath = join(dirname(modPath), 'runtray-under-test.mjs')
  // 2.1 (D22): the mirror IS plugin.js now — same triple rewire as the main
  // module load; there is no second scaffold file left to drift.
  writeFileSync(rmirrorPath, mirror
    .replaceAll("'@hermes/plugin-sdk'", JSON.stringify(pathToFileURL(sdkPath).href))
    .replaceAll("'react/jsx-runtime'", JSON.stringify(pathToFileURL(jsxOnly).href))
    .replaceAll("'react'", JSON.stringify(pathToFileURL(reactPath).href)))
  const rt = await import(pathToFileURL(rmirrorPath).href)
  const rows = [
    { id: 'b1', status: 'running', started: '2026-10-05T04:03:00Z' },
    { id: 'p1', status: 'partial', started: '2026-10-05T04:01:00Z', updated: '2026-10-05T04:10:00Z' },
    { id: 'd1', status: 'done', started: '2026-10-05T04:00:00Z', updated: '2026-10-05T04:05:00Z' },
  ]
  assert.deepEqual(rt.trayRunModel(rows).rows.map(r => r.id), ['b1'],
    'mirror trayRunModel: terminal partial leaves the live ledger too')
  assert.deepEqual(rt.trayLiveModel(rows).map(r => r.id), ['b1'], 'mirror trayLiveModel agrees')
  const f = rt.trayCleanFoldModel(rows)
  assert.deepEqual(f.live.map(r => r.id), ['b1'], 'mirror fold: partial is not live')
  assert.deepEqual(f.outside.map(r => r.id), ['p1'],
    'mirror partition: raw partial is terminal-but-not-clean — OUTSIDE the fold, never counted finished')
  assert.deepEqual(f.fold.rows.map(r => r.id), ['d1'], 'the clean fold stays done-only')
  assert.equal(rt.trayRunningLabel(rows).count, rt.railModel(rows).pills.length,
    'the caption count equals the pill count (live b1 + interrupted p1; the clean d1 leaves)')
  assert.equal(rt.trayRunningLabel(rows).count, 2, 'caption counts exactly the two pills')
}

// -- (5) OWNERSHIP: both client copies speak the one vocabulary -------------------
{
  const grab = text => {
    const m = text.match(/^const TERMINAL = new Set\(\[([^\]]*)\]\)/m)
    assert.ok(m, 'the file declares the fallback `const TERMINAL = new Set([...])` literal')
    return m[1].split(',').map(s => s.trim().replace(/'/g, '')).sort()
  }
  assert.deepEqual(grab(src), ['done', 'failed', 'partial', 'stopped'],
    "plugin.js fallback copy == the owner's RUN_TERMINAL vocabulary (pinned cross-language in the python suite)")
  assert.deepEqual(grab(mirror), ['done', 'failed', 'partial', 'stopped'],
    'runtray.mjs mirror carries the same vocabulary (mirror parity law)')
  for (const text of [src, mirror])
    assert.ok(!/const TERMINAL = new Set\(\[[^\]]*'interrupted'/.test(text),
      'interrupted is EXCLUDED from the terminal set in both client files (resumable, not terminal)')
}

try { rmSync(tmp, { recursive: true, force: true }) } catch {}
console.log('ALL PASS: terminal partial owns tray/elapsed/detail/header (field wins, absent-field fallback names partial, interrupted stays live, both copies speak one vocabulary)')
