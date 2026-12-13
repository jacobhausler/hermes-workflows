// est-9cgsg (h51-header): the measured header/tab band, carried and pinned.
//   H-1  ONE header rule per surface: the record header rides the pane band
//        (34px, <=48px item 6) and no second full-width rule sits under the
//        summary band or the view-tab strip (GRAMMAR row 1/2).
//   H-2  The rail's own header paints at every tier on the SAME token
//        (--wf-rule), so the seam is one continuous line (frames 08/15) — and
//        at the rail width it paints ONLY that rule band: no second 'Workflows'
//        and no 'live ·' pair (M1, VERDICT v52: R2:73–85, R9:208).
//   H-3  The camera level chips stay an OPERATOR affordance: visible, pressed
//        state, clickable — only the telemetry is debug-only (REVISIONS
//        294-303). Hiding the chips behind wf.debug would strand the graph.
//   H-4  The drawer separator survives: the xwide column keeps its vertical
//        --wf-rule border-left and the drawer summary was already rule-free.
// Module-level laws that need pixel geometry (seam continuity, painted y=33)
// are the capture lane's; this file pins the decisions a node harness sees.
import assert from 'node:assert/strict'
import { readFileSync, writeFileSync, mkdtempSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join, dirname } from 'node:path'
import { pathToFileURL } from 'node:url'

const here = dirname(new URL(import.meta.url).pathname)
const src = readFileSync(join(here, '..', 'desktop', 'plugin.js'), 'utf8')

const stubSdk = `
const atom = v => { let x = v; return { get: () => x, set: n => { x = n } } }
export { atom }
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
export const useMemo = f => f(), useCallback = f => f, useLayoutEffect = () => {}
export default { useEffect, useId, useRef, useState, useMemo, useCallback, useLayoutEffect }
`
const stubJsx = `
export const jsx = (type, props, key) => ({ type, props: props || {}, key })
export const jsxs = jsx
export const Fragment = 'Fragment'
`
const tmp = mkdtempSync(join(tmpdir(), 'wf-h51-header-'))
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
const sdk = await import(pathToFileURL(sdkPath).href)

const find = (n, pred, out = []) => {
  if (n == null || typeof n !== 'object') return out
  if (Array.isArray(n)) { n.forEach(x => find(x, pred, out)); return out }
  if (pred(n)) out.push(n)
  if (n.props) find(n.props.children, pred, out)
  return out
}
const byClass = (root, cls) => find(root, e => typeof e.props?.className === 'string' && e.props.className.split(/\s+/).includes(cls))

let failures = 0
const check = (name, fn) => {
  try { fn(); console.log(`ok   ${name}`) } catch (e) { failures++; console.log(`FAIL ${name}\n     ${e.message}`) }
}

// -- H-1/H-2: the pane header -----------------------------------------------------------------
check('fleet header paints ONE rule on --wf-rule and keeps title + mode pair above the rail', () => {
  sdk.queries.list = { runs: [{ id: 'a', name: 'A', status: 'done', updated: '2026-12-13T00:00:00Z' }], total: 1 }
  const pane = mod.WorkflowsPane({})
  const head = byClass(pane, 'wf-fleet-head')
  assert.equal(head.length, 1, 'one fleet header')
  const style = head[0].props.style || {}
  assert.equal(style.borderBottom, '1px solid var(--wf-rule)',
    `the header rule is --wf-rule at every tier (got ${JSON.stringify(style.borderBottom)})`)
  // The default node render is the WIDE tier (useWidthTier starts at 'wide'):
  // there the pair is earned — title plus freshness · scope.
  const title = byClass(pane, 'wf-fleet-title-text')[0]
  const mode = byClass(pane, 'wf-fleet-mode-pair')[0]
  assert.ok(title, 'title paints on the wide tier')
  assert.ok(mode, 'mode pair paints beside the title on the wide tier')
  assert.notEqual(title.props.children, 'Loading workflows…', 'answered census prints the title, not the pending line')
  sdk.queries.list = { runs: [] }
})

// M1 (v52 rail): the rail's header band keeps the seam rule and the 34px row,
// and loses the SECOND identity + mode. 'Workflows' is the host tab's word and
// the page's word beside it; the freshness word is the count line's word. The
// one fact only the rail can carry — the active filter, since its chips and
// search are gone at that width — survives.
check('narrow rail header paints no plugin identity and no mode pair', () => {
  const head = (o = {}) => mod.fleetHeadChildren({
    tier: 'narrow', censusPending: false, data: { runs: [] }, error: null, isFetching: false, filter: 'All', ...o
  })
  assert.equal(head(), null, 'unfiltered + answered: the band carries the rule and nothing else')
  assert.equal(head({ censusPending: true, data: null }), null,
    'loading truth rides the count line — the rail never repeats "counting" beside a title')
  const filtered = head({ filter: 'Running' })
  assert.equal(filtered?.props?.className, 'wf-fleet-mode-pair', 'the scope fact is the only text the rail head may carry')
  assert.equal(filtered.props.children, 'filtered running')
  assert.ok(!/Workflows|workflows/.test(JSON.stringify(filtered)), `no identity copy in the rail head (got ${JSON.stringify(filtered)})`)
})

check('wider tiers keep the title + pair, loading word included', () => {
  const wide = mod.fleetHeadChildren({ tier: 'wide', censusPending: false, data: { runs: [] }, error: null, isFetching: false, filter: 'All' })
  assert.ok(byClass(wide, 'wf-fleet-title-row').length, 'the title row is one container')
  assert.equal(byClass(wide, 'wf-fleet-title-text')[0].props.children, 'Workflows')
  assert.equal(byClass(wide, 'wf-fleet-mode-pair')[0].props.children, 'live · all runs')
  const pending = mod.fleetHeadChildren({ tier: 'compact', censusPending: true, data: null, error: null, isFetching: false, filter: 'Running' })
  assert.equal(byClass(pending, 'wf-fleet-title-text')[0].props.children, 'Loading workflows…')
  assert.equal(byClass(pending, 'wf-fleet-mode-pair')[0].props.children, 'counting · filtered running')
})

check('fleetScope names a filter only when one is on', () => {
  assert.equal(mod.fleetScope('All'), '')
  assert.equal(mod.fleetScope(undefined), '')
  assert.equal(mod.fleetScope('running'), 'filtered running')
})

check('sheet keeps its narrow hide (overridden inline, documented)', () => {
  // The sheet tier rule still exists; the inline law owns the tier so the seam
  // rule paints at the rail width too. Pin both halves so a sheet edit cannot
  // silently re-hide the row without this test speaking.
  assert.match(src, /\[data-wf-width="narrow"\] \.wf-fleet-head \{ display: none; \}/,
    'sheet narrow rule still present (overridden inline, documented)')
  assert.match(src, /className: 'wf-fleet-head',[\s\S]{0,2600}style: tier === 'narrow'\n\s+\? \{ display: 'flex'[\s\S]{0,200}borderBottom: '1px solid var\(--wf-rule\)'/,
    'the fleet header carries the inline every-tier --wf-rule border and the narrow display override')
})

// -- H-1: the record band's single rules ------------------------------------------------------
check('record header rides the 34px pane band (one row, <=48px)', () => {
  const m = src.match(/className: 'wf-rec-head',\n\s+role: 'banner',[\s\S]{0,1200}?style: \{ height: 34, maxHeight: 34 \},/)
  assert.ok(m, 'RecordHeader sets height/maxHeight 34 inline')
  assert.ok(!/className: 'wf-rec-head',\n\s+role: 'banner',[\s\S]{0,1200}?height: 4[4-9]/.test(m[0]),
    'no 44-48px height re-introduced beside the band')
})

check('summary band and tab strip carry no second rule', () => {
  assert.match(src, /className: 'wf-rec-summary' \+ \(drawer \? ' is-drawer' : ''\), style: \{ borderBottom: 'none' \}/,
    'summary band drops its bottom rule inline')
  assert.match(src, /className: 'wf-view-tabs', style: \{ borderBottom: 'none' \}/,
    'view-tab strip drops its container rule')
  assert.match(src, /\.wf-view-tab\[aria-selected="true"\], \.wf-view-tab\.is-active \{[^}]*border-bottom-color: var\(--wf-accent\);/,
    'the active tab keeps the strip\'s one line: the 1px accent underline')
})

// -- H-3: the camera affordance stays on the operator surface ---------------------------------
check('camera level chips paint, hold pressed state and stay clickable', () => {
  const detail = {
    id: 'r1', status: 'done', updated: '2026-12-13T00:00:00Z', owner: 'hermes',
    graph: { nodes: [{ id: 'a' }, { id: 'b' }], edges: [] },
    nodes: { a: { status: 'done' }, b: { status: 'pending' } },
    events: [], metrics: {}
  }
  const gv = mod.GraphView({ detail })
  const chips = ['Overview', 'Frame', 'Pill'].map(t => find(gv, e => e.type === 'button' && e.props?.children === t)[0])
  chips.forEach((c, i) => assert.ok(c, `${['Overview', 'Frame', 'Pill'][i]} chip renders`))
  chips.forEach(c => {
    assert.equal(typeof c.props.onClick, 'function', 'chip is interactive')
    assert.equal(c.props.type, 'button', 'chip is a real button (keyboard reachable)')
    assert.equal(typeof c.props['aria-pressed'], 'boolean', 'chip exposes its pressed state to AT')
  })
  assert.equal(chips.filter(c => c.props['aria-pressed']).length, 1, 'exactly one level reads pressed')
  const rows = find(gv, e => e.props?.style && e.props.style.position === 'sticky' && e.props.style.display === 'flex')
  assert.ok(rows.length >= 1, 'the chip row keeps display:flex — never hidden behind wf.debug')
  assert.ok(!/display: wfDebugOn\(\) \? 'none'/.test(src), 'no debug-gated hide on the camera row')
  assert.ok(!/level chip[\s\S]{0,400}display: 'none'/.test(src), 'chips are not switched off inline')
})

check('camera semantics are settled in code: affordance vs telemetry', () => {
  assert.match(src, /the level chips are the\s*\n\s*\/\/ camera AFFORDANCE/, 'the affordance ruling rides the source')
  assert.match(src, /\.wf-instrument \{ display: none;/, 'telemetry line stays debug-only')
  assert.match(src, /\[data-wf-debug="1"\] \.wf-instrument \{ display: block; \}/, 'telemetry paints under the one debug flag')
})

// -- H-4: the drawer separator survives -------------------------------------------------------
check('drawer keeps its own separator (vertical rule + rule-free summary)', () => {
  assert.match(src, /\.wf-rec-body\[data-wf-drawer="column"\] > \.wf-rec-drawer \{[^}]*border-left: 1px solid var\(--wf-rule\);[^}]*\}/,
    'the xwide column keeps the vertical --wf-rule between canvas and drawer')
  assert.match(src, /\.wf-rec-summary\.is-drawer \{[^}]*border-bottom: none;/,
    'the drawer summary was already rule-free — the inline drop changes nothing there')
  // the inline drop is horizontal only: it must not name border-left/right
  const inline = src.match(/className: 'wf-rec-summary' \+ \(drawer \? ' is-drawer' : ''\), style: \{([^}]*)\}/)
  assert.ok(inline, 'summary inline style located')
  assert.ok(!/border(Left|Right|Top|:)/.test(inline[1]), `summary drop is bottom-only (got ${inline[1]})`)
})

// -- token layer: the inline values are the plugin's own tokens ---------------------------------
check('inline tokens exist in the plugin token layer (not shell-only)', () => {
  for (const token of ['--wf-body-text', '--wf-rule']) {
    const hits = src.match(new RegExp(`'${token}':`, 'g')) || []
    assert.ok(hits.length >= 2, `${token} defined in both theme maps (got ${hits.length})`)
  }
})

console.log(failures ? `h51 header FAIL (${failures})` : 'h51 header ALL PASS')
process.exit(failures ? 1 : 0)
