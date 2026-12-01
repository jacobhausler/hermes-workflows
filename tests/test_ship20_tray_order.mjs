// est-s20 tray order (bd_2026-11-13-s20-tray-order): the tray order is the
// SOLE comparator — held rows keep the ledger's INPUT order, every other
// live run sorts by started DESC, and the documented TOTAL ORDER resolves
// every remaining pair: equal known timestamps keep ledger input order; an
// unparseable time is never fabricated onto the axis, so it sinks BELOW every
// known time (unknown-vs-unknown keeps ledger input order). The reviewed
// pairwise-tie law was intransitive — see §4/§4b (review tray_probe.js.txt). The
// clean-finished fold (3gh/2.0 law) replaces the cap-5 terminal list with
// clean-finished membership only: exactly six clean rows are exposed with no
// disclosure, seven fold closed by default, seventeen open ALL 17; failures
// and attention (held) are partitioned out BEFORE the count and can never
// enter the fold, including transiently; raw statuses keep their exact word
// (only done reads Finished, cancelled keeps its own — the neutrality law).
//
// Idiom: fake run ledgers + stub SDK/react/jsx (same loader as
// test_run_tray / test_session_tray); behavior-level assertions on model
// output and rendered trees, never string-match-only acceptance. The
// plugin.js mount stays untouched by this lane (mount-free patch) — the
// sole-comparator contract is asserted HERE as trayOrder == splitRuns.active
// == trayRunModel rows on one shared ledger, which is the law the mount
// lanes must carry into plugin.js.
import assert from 'node:assert/strict'
import { readFileSync, writeFileSync, mkdtempSync, rmSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join, dirname } from 'node:path'
import { pathToFileURL } from 'node:url'

const here = dirname(new URL(import.meta.url).pathname)

// -- 1. load plugin.js and the mirror against stub SDK/react/jsx --------------------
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
export const useQuery = () => ({ data: undefined })
export const useValue = a => (a && typeof a.get === 'function' ? a.get() : null)
`
const stubReact = `
export const useEffect = () => {}, useId = () => 's20-0', useRef = () => ({ current: null }), useState = i => [typeof i === 'function' ? i() : i, () => {}]
export default { useEffect, useId, useRef, useState }
`
const stubJsx = `
export const jsx = (type, props, key) => ({ type, props: props || {}, key })
export const jsxs = jsx
export const Fragment = 'Fragment'
`
const tmp = mkdtempSync(join(tmpdir(), 'wf-s20-tray-'))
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
// 2.1 (D22): the doc-only mirror file is DELETED — the comparator laws it
// documented are the plugin's OWN exports now, so mirror == mod (one source,
// no second file to drift).
const mirror = mod

// -- helpers (test_run_tray idiom) ---------------------------------------------------
const mk = (id, status, extra = {}) => ({
  id, name: id, status, owner: { session_id: 'S1' },
  started: '2026-10-05T04:00:00Z', updated: '2026-10-05T04:05:00Z', ...extra
})
const iso = min => new Date(Date.parse('2026-10-05T04:00:00Z') + min * 60000).toISOString()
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
const keyed = (node, key) => findBy(node, n => n.key === key, [])
const chipOf = tree => keyed(tree, 'chip').map(textOf)

const { trayOrder, FOLD_MIN_CLEAN, trayCleanFoldModel } = mirror
assert.equal(typeof trayOrder, 'function', 'mirror exports the sole comparator trayOrder')
assert.equal(typeof trayCleanFoldModel, 'function', 'mirror exports the clean-finished fold model')
assert.equal(FOLD_MIN_CLEAN, 6, 'named fold threshold is six (fold condition is strictly greater)')

// -- 2. held INPUT order -------------------------------------------------------------
// Two held rows whose started times are ASCENDING in ledger order: the comparator
// must NOT re-sort held rows (they stay in input order, above every live run),
// proving "held first" is input order, not another time sort.
const heldLedger = [
  mk('hA', 'held', { started: iso(10) }),
  mk('hB', 'held', { started: iso(20) }),   // later start, YET stays second
  mk('r1', 'running', { started: iso(5) }),
  mk('r2', 'running', { started: iso(30) })
]
assert.deepEqual(trayOrder(heldLedger).map(r => r.id), ['hA', 'hB', 'r2', 'r1'],
  'held rows keep INPUT order on top; other live runs sort started DESC')
assert.deepEqual(mirror.trayRunModel(heldLedger).rows.map(r => r.id), ['hA', 'hB', 'r2', 'r1'],
  'trayRunModel rows ARE trayOrder output (the model was folded onto the one comparator)')
assert.deepEqual(mirror.trayLiveModel(heldLedger).map(r => r.id), ['hA', 'hB', 'r2', 'r1'],
  'trayLiveModel rides the same rows')

// -- 3. SOLE comparator contract vs plugin.js splitRuns on one shared ledger ---------
// splitRuns caps active at 3; the tray lists every live run uncapped. Same
// comparator => the tray order's first 3 ARE splitRuns.active, and the overflow
// count names the rest (the +N reaches the uncapped index).
const shared = [
  mk('f1', 'failed', { updated: iso(40) }),
  mk('h1', 'held', { started: iso(15) }),
  mk('r1', 'running', { started: iso(1) }),
  mk('d1', 'done'),
  mk('r2', 'running', { started: iso(35) }),
  mk('h2', 'held', { started: iso(2) }),
  mk('r3', 'running', { started: iso(20) }),
  mk('s1', 'stopped')
]
const split = mod.splitRuns(shared)
assert.deepEqual(split.active.map(r => r.id), trayOrder(shared).slice(0, 3).map(r => r.id),
  'splitRuns.active == trayOrder head — one comparator, no second table')
assert.equal(split.overflow, Math.max(0, trayOrder(shared).length - 3),
  'the overflow count names exactly the uncapped remainder')
assert.deepEqual(mirror.trayRunModel(shared).rows.map(r => r.id), mod.trayLiveModel(shared).map(r => r.id),
  'mirror trayRunModel order == plugin trayLiveModel order on the shared ledger')
assert.deepEqual(trayOrder(shared).map(r => r.id), ['h1', 'h2', 'r2', 'r3', 'r1'],
  'full shared-ledger order: held input order, then started desc')

// -- 4. documented TOTAL order -----------------------------------------------------------
// (a) exactly-equal started timestamps keep ledger INPUT order;
// (b) all-unparseable started values keep ledger INPUT order;
// (c) an unparseable value is NOT tied with every timestamp — that pairwise-tie
//     law was intransitive and let [older, unknown, newer] keep older above
//     newer. The total order puts unparseable times in a fixed bottom bucket:
//     below EVERY known time, regardless of input order.
const tieLedger = [
  mk('t1', 'running', { started: iso(10) }),
  mk('t2', 'running', { started: iso(10) }),   // exact tie with t1
  mk('t3', 'running', { started: iso(1) })
]
assert.deepEqual(trayOrder(tieLedger).map(r => r.id), ['t1', 't2', 't3'],
  'exact started ties keep ledger input order')
const bogusLedger = [mk('b1', 'running', { started: 'not-a-time' }),
  mk('b2', 'running', { started: 'also-bogus' }),
  mk('b3', 'running', { started: '' })]
assert.deepEqual(trayOrder(bogusLedger).map(r => r.id), ['b1', 'b2', 'b3'],
  'all-unparseable starts keep ledger input order (never re-ordered on a fabricated axis)')
assert.deepEqual(trayOrder([mk('bx', 'running', { started: 'nope' }), mk('v1', 'running', { started: iso(1) })]).map(r => r.id),
  ['v1', 'bx'], 'a bogus start sinks below a real one regardless of input order (total order, not a pairwise tie)')
assert.deepEqual(trayOrder([mk('v1', 'running', { started: iso(1) }), mk('bx', 'running', { started: 'nope' })]).map(r => r.id),
  ['v1', 'bx'], 'same outcome in the other input order — the result is order-independent')

// -- 4b. MIXED known/unknown ledger — the reviewer red input, unchanged shape -------------
// review tray_probe.js.txt: ledger [older, unknown, newer] must order the two
// comparable timestamps DESC (newer first) even with an unknown row present —
// on the live `started` axis AND on the fold's `updated` axis. The reviewed
// candidate kept ['older','unknown','newer'] on both axes.
const liveMixed = [mk('older', 'running', { started: iso(1) }),
  mk('unknown', 'running', { started: '?' }),
  mk('newer', 'running', { started: iso(3) })]
assert.deepEqual(trayOrder(liveMixed).map(r => r.id), ['newer', 'older', 'unknown'],
  'live mixed ledger: known times order DESC; the unknown time sinks to the bottom bucket')
assert.deepEqual(trayOrder(liveMixed.filter(r => r.id !== 'unknown')).map(r => r.id), ['newer', 'older'],
  'known-only control keeps the same head order (the unknown never reshuffles the knowns)')
const doneMixed = [mk('older', 'done', { updated: iso(1) }),
  mk('unknown', 'done', { updated: '?' }),
  mk('newer', 'done', { updated: iso(3) })]
assert.deepEqual(trayCleanFoldModel(doneMixed).fold.rows.map(r => r.id), ['newer', 'older', 'unknown'],
  'fold orders known `updated` DESC even when a third row is unknown (three clean rows: exposed, no fold)')
assert.deepEqual(trayCleanFoldModel(doneMixed.filter(r => r.id !== 'unknown')).fold.rows.map(r => r.id), ['newer', 'older'],
  'known-only fold control')
// Permutation totality (4c.12: the order is TOTAL, so EVERY input permutation
// resolves identically): all 24 orders of [newer, older, unknownA, unknownB]
// must yield the knowns DESC first, the two unknowns below them in their
// input-relative order on the start axis; stable ID on the updated axis.
const permOf = xs => xs.length <= 1 ? [xs]
  : xs.flatMap((x, i) => permOf([...xs.slice(0, i), ...xs.slice(i + 1)]).map(p => [x, ...p]))
const totality = (axis, apply) => {
  const set = [mk('newer', 'running'), mk('older', 'running'),
    mk('unknownA', 'running'), mk('unknownB', 'running')]
    .map((r, i) => ({ ...r, [axis]: i < 2 ? (i === 0 ? iso(3) : iso(1)) : '?' }))
  for (const p of permOf(set)) {
    const out = apply(p)
    assert.deepEqual(out.slice(0, 2), ['newer', 'older'],
      `total order on the ${axis} axis: knowns lead DESC for input ${p.map(r => r.id)}`)
    assert.deepEqual(out.slice(2), axis === 'updated' ? ['unknownA', 'unknownB'] : p.filter(r => r.id.startsWith('unknown')).map(r => r.id),
      `unknowns stay below every known, with their axis-specific tie-break (${axis} axis, input ${p.map(r => r.id)})`)
  }
}
totality('started', runs => trayOrder(runs).map(r => r.id))
totality('updated', runs => trayCleanFoldModel(runs.map(r => ({ ...r, status: 'done' }))).fold.rows.map(r => r.id))

// -- 4c. REPLAY FIXED POINT: the held input order is stable under re-feed ------
// The live tray re-renders every second and a re-fetch can hand the comparator
// its own emitted order back; the sole comparator must be a FIXED POINT on its
// own output — the §2 held input order must never thrash across fetches. This
// is invisible to every single-pass pairwise assertion above: a tie law
// anchored on the CURRENT position instead of the ledger's INPUT order passes
// each §4 check on small arrays yet moves rows on re-application (measured
// control: a position-parity tie on six unknowns permutes on the second pass;
// the committed comparator does not). Also pins the fold model's live
// partition to the sole comparator on every input order — the existing fold
// assertions otherwise only ever saw a single held row on the live side.
const replaySet = [
  mk('hA', 'held', { started: iso(10) }), mk('hB', 'held', { started: iso(20) }),
  mk('t1', 'running', { started: iso(10) }), mk('t2', 'running', { started: iso(10) }),
  mk('u1', 'running', { started: '?' }), mk('u2', 'running', { started: 'nope' }),
  mk('r1', 'running', { started: iso(1) })
]
for (const p of permOf(replaySet)) {
  const once = trayOrder(p)
  assert.deepEqual(trayOrder(once).map(r => r.id), once.map(r => r.id),
    `replay fixed point: re-applying the sole comparator to its own output never moves a row (input ${p.map(r => r.id)})`)
  assert.deepEqual(trayCleanFoldModel(p).live.map(r => r.id), once.map(r => r.id),
    `fold live partition rides the sole comparator on every input order (${p.map(r => r.id)})`)
}

// -- 5. clean-six / seven threshold ----------------------------------------------------
// Exactly six clean finished + attention/failure noise: NO fold, every clean row
// exposed, no disclosure, failures/attention excluded from the finished count.
const six = [
  ...Array.from({ length: 6 }, (_, i) => mk(`d${i}`, 'done', { updated: iso(60 - i) })),
  mk('hA', 'held'), mk('fA', 'failed'), mk('sA', 'stopped')
]
const m6 = trayCleanFoldModel(six)
assert.equal(m6.fold.folds, false, 'six clean rows: no fold')
assert.equal(m6.fold.label, null, 'six clean rows: NO disclosure')
assert.equal(m6.fold.open, true, 'six clean rows: exposed')
assert.deepEqual(m6.fold.rows.map(r => r.id), Array.from({ length: 6 }, (_, i) => `d${i}`),
  'six clean rows: every row exposed (updated desc)')
assert.equal(m6.fold.count, 6, 'failures/attention are NOT counted as finished')
assert.deepEqual(m6.outside.map(r => r.id).sort(), ['fA', 'sA'],
  'raw failed/stopped stay OUTSIDE the fold, explicit and never renamed')
assert.deepEqual(m6.live.map(r => r.id), ['hA'],
  'held attention stays a live row, never finished-fold membership')

// Exactly seven: the fold exists, defaults CLOSED, right chevron, honest count.
const seven = [...Array.from({ length: 7 }, (_, i) => mk(`e${i}`, 'done', { updated: iso(70 - i) })),
  mk('fB', 'failed'), mk('hB', 'held')]
const m7 = trayCleanFoldModel(seven)
assert.equal(m7.fold.folds, true, 'seven clean rows fold (threshold is strictly greater than six)')
assert.equal(m7.fold.open, false, 'seven defaults CLOSED (aria-expanded=false)')
assert.deepEqual(m7.fold.rows, [], 'closed fold renders no rows behind the disclosure')
assert.equal(m7.fold.label, '▸ 7 finished', 'closed disclosure names the exact membership count')
assert.equal(m7.fold.count, 7, 'failed/held never join the clean count')
const m7o = trayCleanFoldModel(seven, true)
assert.equal(m7o.fold.rows.length, 7, 'opening renders the ENTIRE counted set (+K honesty, no cap-5)')
assert.deepEqual(m7o.fold.rows.map(r => r.id), ['e0', 'e1', 'e2', 'e3', 'e4', 'e5', 'e6'],
  'opened fold order is updated DESC — the same one time comparator on its finished axis')
assert.equal(m7o.fold.label, '▾ 7 finished', 'open disclosure flips the chevron in place')
assert.deepEqual(m7o.outside.map(r => r.id), ['fB'],
  'failure stays outside even while the fold is open — never transiently inside')
// updated-axis TIE: exactly-equal `updated` values keep ledger input order.
const tieSeven = [mk('p0', 'done', { updated: iso(60) }), mk('p1', 'done', { updated: iso(59) }),
  mk('p2', 'done', { updated: iso(58) }), mk('p3', 'done', { updated: iso(58) }),
  mk('p4', 'done', { updated: iso(57) }), mk('p5', 'done', { updated: iso(56) }),
  mk('p6', 'done', { updated: iso(55) })]
assert.deepEqual(trayCleanFoldModel(tieSeven, true).fold.rows.map(r => r.id),
  ['p0', 'p1', 'p2', 'p3', 'p4', 'p5', 'p6'],
  'fold ties resolve to ledger input order (documented tie law on the finished axis too)')

// Boundary sweep: folds flips exactly at > 6.
for (let n = 0; n <= 9; n++) {
  const led = Array.from({ length: n }, (_, i) => mk(`b${i}`, 'done'))
  assert.equal(trayCleanFoldModel(led).fold.folds, n > 6, `fold threshold exact at n=${n}`)
}

// -- 6. seventeen all reachable ----------------------------------------------------------
// 17 clean + failures/attention noise: closed by default; opening yields all 17
// DOM rows with the final row reachable (no silent loss), updated desc, ties by
// input order; the 17th row is a real row object carrying its run.
const seventeen = []
for (let i = 0; i < 17; i++) seventeen.push(mk(`k${i}`, 'done', { updated: iso(i % 2 ? 90 - i : 90 - i) }))
seventeen.push(mk('fX', 'failed'), mk('hX', 'held'), mk('sX', 'stopped'))
const m17 = trayCleanFoldModel(seventeen, true)
assert.equal(m17.fold.count, 17, 'seventeen clean rows counted, noise excluded')
assert.equal(m17.fold.rows.length, 17, 'seventeen ALL reachable when open (cap-5 silent loss is retired)')
assert.equal(m17.fold.rows[16].id, 'k16', 'final row reachable (oldest updated last on the desc axis)')
assert.ok(m17.fold.rows.every(r => r.run && r.status === 'done'), 'every fold row carries its raw-done run')
assert.equal(trayCleanFoldModel(seventeen).fold.label, '▸ 17 finished',
  'closed disclosure honest at seventeen (the count opens fully)')
assert.deepEqual(trayCleanFoldModel(seventeen).outside.map(r => r.id), ['fX', 'sX'],
  'failures/attention excluded from finished and excluded from the fold rows')

// -- 7. RAW status law (behavior-level, rendered chips) ----------------------------------
// Only done is relabelled Finished; failed/stopped/cancelled keep their exact
// raw word (cancelled neutrality law); the absent status reads 'unknown'.
// cancelled is NOT terminal here, so it also proves no status word silently
// joins the clean fold by rename: it stays a live row with its raw chip.
const chipRows = [
  ['done', 'Finished'], ['failed', 'failed'], ['stopped', 'stopped'], ['cancelled', 'cancelled']
]
for (const [raw, word] of chipRows) {
  const tree = mirror.RunTrayRunRow({ run: mk(`c-${raw}`, raw) })
  assert.deepEqual(chipOf(tree), [word], `raw status '${raw}' renders the '${word}' chip (no folding of words)`)
}
assert.deepEqual(chipOf(mirror.RunTrayRunRow({ run: { id: 'c-none', owner: { session_id: 'S1' } } })),
  // 2.1: the absent-status word is the shared view model's em-dash law
  // ('—', never a fabricated word); 'unknown' belongs to the tab bodies.
  ['—'], 'absent status reads the em-dash sentinel of the public-label law, never a fabricated word')
const mCan = trayCleanFoldModel([mk('cX', 'cancelled'), ...Array.from({ length: 7 }, (_, i) => mk(`g${i}`, 'done'))])
assert.deepEqual(mCan.live.map(r => r.id), ['cX'], 'cancelled stays a LIVE row — never folded into finished')
assert.equal(mCan.fold.count, 7, 'a cancelled row is never counted clean-finished')
assert.deepEqual(mCan.outside.map(r => r.id), [], 'cancelled is not a failure — it keeps its own partition (live)')

// -- 8. clean empties and null ledgers are pure, never a throw ---------------------------
for (const junk of [undefined, null, [], [null, undefined]]) {
  const m = trayCleanFoldModel(junk)
  assert.deepEqual([m.live, m.outside, m.fold.rows, m.fold.folds, m.fold.count],
    [[], [], [], false, 0], 'junk ledger is a clean empty, never a throw')
}

rmSync(tmp, { recursive: true, force: true })
console.log('ALL PASS ship20-tray-order (held input order, started-desc live order, documented total order with bottom-bucket unparseable times on both axes incl. all-permutation totality, replay fixed point with fold-live comparator parity on all 5040 input orders, sole-comparator parity vs splitRuns, clean-six/seven threshold, seventeen all reachable, raw-status chips, pure empties)')
