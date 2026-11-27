// s20-native-page-windows (focused, offline): the Runs acceptance must consume
// an INDEPENDENT page plan made before any response exists, derived from the
// CONTROLLED FIXTURE CENSUS under the registered consumer's own walk law —
// NEVER from the count of sampled witness ids (the observer records at most
// 8 ids per response: witness-id counts say nothing about windows). The
// native-preboot review (salvage/native-preboot.md, decisive red 1) held the
// candidate because one merged page carrying every seeded id satisfied the
// live caller; its successor defect planned ceil(n_ids/100) windows, so a
// real >100-row census walked into an UNPLANNED second page while the merged
// page passed. This test executes the production seam (capture.mjs
// --offline-seam: the app's own registered hermes:api handler, the REAL
// desktop/plugin.js runsIndexFetcher slice driving the walk, the app-written
// http.result rows through the app's own boundedResponseIds observer, the
// real responder over AF_UNIX loopback) over a real 101-row census and
// requires: (a) the walk itself issues AT LEAST TWO requests at the
// unchanged page size, matching the independent plan in plan order;
// (b) both planned pages join green with observer bounds preserved (8-id
// clip over 100-row bodies — never widened, never faked) and every needle
// bound to its intended window; (c) a legal re-walk folds and is disclosed;
// (d) the merged/pooled page is RED at the same admission with exactly
// missing_planned_page on the second window plus needle_page_mismatch on the
// needle that belongs to it; (e) the preserved refusal matrix (channel,
// profile, stale replay, cross-window pooling, wrong route, off-plan window,
// CONTRADICTORY second witness of one window) holds when fed the app-written
// rows through the exported production admission, and empty-window answers
// are disclosed, never evidence; (f) no silent plan-less fallback.
//
// Skips loudly (never fakes green) when UI2_PROOF_APP_REPO is absent; runs
// under a fake HOME/TMPDIR so nothing can touch the live ~/.hermes.
import test from 'node:test'
import assert from 'node:assert/strict'
import fs from 'node:fs'
import path from 'node:path'
import { spawnSync } from 'node:child_process'
import { mkdtempSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { pathToFileURL } from 'node:url'

const HERE = import.meta.dirname
const REPO = path.resolve(HERE, '..')
const DRIVER = path.join(REPO, 'tests', 'proof-harness', 'capture.mjs')
const CAP_URL = pathToFileURL(DRIVER).href
const RUNS = '/api/plugins/hermes-workflows/runs'

const APP_REPO = process.env.UI2_PROOF_APP_REPO || ''
const appCheckout = APP_REPO &&
  fs.existsSync(path.join(APP_REPO, 'apps', 'desktop', 'electron', 'first-reply-observer.ts'))
let appHead = null, appTree = null
if (appCheckout) {
  const git = (...a) => spawnSync('git', ['-C', APP_REPO, ...a], { encoding: 'utf8' }).stdout.trim()
  appHead = git('rev-parse', 'HEAD')
  appTree = git('rev-parse', 'HEAD^{tree}')
}
const skipApp = appCheckout ? false : `UI2_PROOF_APP_REPO absent (set it to a clean checkout of the pinned app)`

// -- the real admission path, executed: production seam witness ---------------
let out = null, witness = null, report = null, ledger = null
test('production seam runs with the census-derived page plan bound (offline)', { skip: skipApp, timeout: 120_000 }, () => {
  const fakeHome = mkdtempSync(path.join(tmpdir(), 'ui2-paging-home-'))
  out = path.join(fakeHome, 'witness')
  const r = spawnSync(process.execPath, [DRIVER, '--offline-seam', '--out', out,
    '--app-repo', APP_REPO, '--expect-app-commit', appHead, '--expect-app-tree', appTree], {
    encoding: 'utf8', timeout: 90_000,
    env: { PATH: process.env.PATH, HOME: fakeHome, TMPDIR: fakeHome,
           HERMES_HOME: path.join(fakeHome, '.hermes') },
  })
  assert.equal(r.status, 0, `seam exited ${r.status}: ${r.stderr}`)
  witness = JSON.parse(fs.readFileSync(path.join(out, 'boundaries', 'witness.json'), 'utf8'))
  report = JSON.parse(fs.readFileSync(path.join(out, 'report.json'), 'utf8'))
  ledger = JSON.parse(fs.readFileSync(path.join(out, 'boundaries', 'ledger.json'), 'utf8'))
  assert.equal(report.ok, true, `seam report red: ${JSON.stringify(report.predicates.filter(x => !x.pass))}`)
})

test('the plan precedes responses; the REAL walk, the needle bindings, the re-walk and the merged-page refusal all hold',
  { skip: skipApp }, async () => {
  assert.ok(witness, 'seam witness present')
  const rj = witness.outcomes.runs_join
  const cap = await import(CAP_URL)
  assert.equal(typeof cap.buildRunsConsumerPlan, 'function',
    'capture.mjs must export the census-derived plan builder (the prior shape planned from witness-id counts — the root defect)')
  assert.equal(typeof cap.runsLedgerAdmission, 'function',
    'capture.mjs must export the production admission call')

  // (a) the census — not the two witness ids — names the windows
  assert.equal(rj.census.count, 101, 'the seam fixture is a real >100-row census at the unchanged page size')
  assert.deepEqual(rj.page_plan, cap.buildRunsConsumerPlan(rj.census.count),
    'the banked plan re-derives from the fixture census count and the consumer walk law alone')
  assert.equal(rj.page_plan.length, 2, 'a 101-row census plans exactly two windows: the full first page FORCES the second request')
  // the walk was the real consumer, not a driver loop: its request sequence
  // equals the plan, in plan order (witness seam_runs_planned_pages_green)
  assert.deepEqual(rj.walk_request_paths, rj.page_plan.map(p =>
    `/api/plugins/hermes-workflows/runs?offset=${p.offset}&limit=${p.limit}&profile=${witness.expected.profile}`),
    'the REAL runsIndexFetcher walk issued exactly the planned windows in plan order')
  // plan precedes every registered /runs invoke in the event tape
  const planIdx = witness.events.indexOf('runs-page-plan-made')
  const firstRunsInvoke = witness.events.findIndex(e => e.startsWith('invoke-begin') && e.includes(RUNS))
  assert.ok(planIdx >= 0 && firstRunsInvoke > planIdx,
    'the page plan mark must precede the first registered /runs invoke')
  const byId = id => witness.predicates.find(x => x.id === id)
  for (const id of ['seam_runs_page_plan_independent_before_responses',
                    'seam_runs_planned_pages_green',
                    'seam_runs_needle_page_bindings',
                    'seam_runs_rewalk_folds',
                    'seam_runs_merged_pooled_page_refused']) {
    const pred = byId(id)
    assert.ok(pred, `witness predicate ${id} missing — the prior pin never bound windows to the census`)
    assert.equal(pred.pass, true, `${id}: ${pred.detail}`)
  }

  // (b) the two planned windows joined green; observer bounds PRESERVED:
  // the 100-row answer witnesses exactly its first 8 ids
  assert.equal(rj.plan_join.ok, true, `planned-window join refused: ${JSON.stringify(rj.plan_join.refusals)}`)
  assert.deepEqual(new Set(rj.plan_join.pages.map(p => `${p.offset}|${p.limit}`)),
    new Set(rj.page_plan.map(p => `${p.offset}|${p.limit}`)))
  assert.equal(rj.ledger_pages[0].length, 8, 'a real 100-row response contributes exactly the observer\'s first-8 clip — never widened for the join')
  assert.deepEqual(rj.ledger_pages[1], [rj.expected_run_ids[1]])
  const needleOf = id => rj.plan_join.needles.find(n => n.id === id)
  assert.equal(needleOf(rj.expected_run_ids[0]).bound, true, 'needle A bound to the first planned window')
  assert.equal(needleOf(rj.expected_run_ids[1]).bound, true, 'needle B bound to the second planned window')
  assert.equal(rj.rewalk.call_id, 'callWalk3', 'the seam issued one legal re-walk of the first window through the same registered route')

  // (c) the re-walk folded — disclosed, not pooled, not dropped
  assert.equal(rj.plan_join.rewalks.length, 1)
  assert.deepEqual(rj.plan_join.rewalks[0].window, `${rj.page_plan[0].offset}|${rj.page_plan[0].limit}`)
  assert.equal(rj.plan_join.rewalks[0].folded.length, 1)

  // (d) the merged/pooled page is RED at the same admission: the second
  // planned window absent AND its needle witnessed on the wrong window
  assert.equal(rj.merged_page_join.ok, false,
    'one page carrying BOTH needle ids must not satisfy the planned-window admission')
  assert.deepEqual(rj.merged_page_join.refusals, [
    { reason: 'missing_planned_page', offset: rj.page_plan[1].offset, limit: rj.page_plan[1].limit },
    { reason: 'needle_page_mismatch', id: rj.expected_run_ids[1],
      intended: { offset: rj.page_plan[1].offset, limit: rj.page_plan[1].limit },
      seen_on: [`${rj.page_plan[0].offset}|${rj.page_plan[0].limit}`] },
  ])

  // (e) the preserved refusals, fed the APP-WRITTEN rows through the
  // exported production admission with the same independent plan + bindings
  const profile = witness.expected.profile
  const seeded = rj.expected_run_ids
  const needles = rj.needles.map(n => ({ id: n.id, window: n.window }))
  const runsRows = ledger.rows.filter(r => r.event === 'http.result' && r.route === RUNS)
  assert.equal(runsRows.length, 3, 'two planned windows + one legal re-walk, all app-written')
  const adm = (rows, plan = rj.page_plan) =>
    cap.runsLedgerAdmission(seeded, rows.map(r => JSON.stringify(r)), { profile, pagePlan: plan, needles })
  const reasons = rows => adm(rows).refusals.map(x => x.reason)
  assert.equal(adm(runsRows).ok, true, 'sanity: the real rows (re-walk included) join green')
  assert.equal(adm(runsRows).rewalks.length, 1, 'the re-walk is disclosed in the join result')

  assert.ok(reasons(runsRows.map((r, i) => i === 0 ? { ...r, channel: 'direct_fetch' } : r)).includes('channel'),
    'a direct-fetch row is still refused')
  assert.ok(reasons(runsRows.map(r => ({ ...r, query: r.query.replace(`profile=${profile}`, 'profile=other') })))
    .includes('profile'), 'the wrong profile is still refused')
  assert.ok(reasons([...runsRows, { ...runsRows[0], response_ids: ['zz'] }]).includes('stale_replay'),
    'a re-registered attempt with different ids is still stale replay')
  assert.ok(reasons([...runsRows, { ...runsRows[0], call_id: 'callZ',
    query: `?profile=${profile}&offset=${rj.page_plan[1].offset}&limit=100` }]).includes('cross_page_pooling'),
    'one id carried by two DIFFERENT windows is still cross-page pooling')
  assert.ok(reasons([...runsRows, { ...runsRows[0], call_id: 'callZ',
    query: `?profile=${profile}&offset=${rj.page_plan[1].offset}&limit=100` }]).includes('needle_page_mismatch'),
    'the pooled needle is additionally bound-refused on the wrong window')
  assert.ok(reasons(runsRows.map(r => ({ ...r, route: '/api/status' }))).includes('missing_planned_page'),
    'the wrong route answers no planned window')
  assert.ok(reasons([{ ...runsRows[0], query: `?profile=${profile}&offset=50&limit=100` }, runsRows[1]])
    .includes('unplanned_page'), 'an off-plan window is refused')
  assert.ok(reasons([...runsRows, { ...runsRows[1], call_id: 'callY', response_ids: ['contradict'],
    ensure_generation: 1, mint_ordinal: 3 }]).includes('duplicate_page'),
    'a CONTRADICTORY second witness of one planned window is refused (an identical one is a legal re-walk)')
  assert.ok(!reasons(runsRows.map((r, i) => i === 3 ? r : r).concat([{ ...runsRows[0], call_id: 'callY2',
    ensure_generation: 1, mint_ordinal: 3 }])).includes('duplicate_page'),
    'an identical re-answer of a planned window is never duplicate_page — it folds')
  // an empty-window answer (the staged short-page/pending frames) discloses,
  // never evidences, never refuses
  const withEmpty = adm(runsRows.concat([{ ...runsRows[0], call_id: 'callE2', response_ids: [] }]))
  assert.equal(withEmpty.ok, true, 'an empty-window row cannot refuse a join its planned windows already witnessed')
  assert.equal(withEmpty.empty_rows.length, 1)
  assert.equal(withEmpty.pages.length, runsRows.length, 'the empty row contributed no evidence page')
  // a join of ONLY empty rows is still no evidence
  const onlyEmpty = adm([{ ...runsRows[0], call_id: 'callE3', response_ids: [] }])
  assert.equal(onlyEmpty.ok, false)
  assert.ok(onlyEmpty.refusals.some(x => x.reason === 'no_page_evidence'))

  // (f) normal acceptance without its independent plan is a crash, not a
  // silent plan-less fallback
  assert.throws(() => cap.runsLedgerAdmission(seeded, runsRows.map(r => JSON.stringify(r)), { profile }),
    /page plan/)
  assert.throws(() => adm(runsRows, []), /page plan/)
})

// -- pure plan law (no app needed; still the production export) ---------------
test('the plan builder derives only from the census and the consumer walk law', async () => {
  const cap = await import(CAP_URL)
  assert.equal(typeof cap.buildRunsConsumerPlan, 'function', 'export missing at the prior pin')
  const W = o => ({ offset: o, limit: 100 })
  assert.deepEqual(cap.buildRunsConsumerPlan(1), [W(0)],
    'the ordinary sub-100 first-response expectation stays honest: ONE planned window')
  assert.deepEqual(cap.buildRunsConsumerPlan(99), [W(0)])
  assert.deepEqual(cap.buildRunsConsumerPlan(100), [W(0)],
    'exactly-one-page census is covered by the total at the first window — one request, like the real fetcher')
  assert.deepEqual(cap.buildRunsConsumerPlan(101), [W(0), W(100)],
    'one row past a full page FORCES the second request at the unchanged page size')
  assert.deepEqual(cap.buildRunsConsumerPlan(134), [W(0), W(100)],
    'the coverage census (fixture 133+1) plans exactly two windows')
  assert.deepEqual(cap.buildRunsConsumerPlan(3000), Array.from({ length: 30 }, (_, i) => W(i * 100)))
  assert.deepEqual(cap.buildRunsConsumerPlan(3001), Array.from({ length: 30 }, (_, i) => W(i * 100)),
    'the walk is finite at the pinned RUNS_MAX_PAGES clip')
  assert.deepEqual(cap.buildRunsConsumerPlan(0), [W(0)])
  assert.throws(() => cap.buildRunsConsumerPlan(-1))
  assert.throws(() => cap.buildRunsConsumerPlan(5, { pageSize: 0 }))
  assert.throws(() => cap.buildRunsConsumerPlan(5, { maxPages: 0 }))
  // the plan windows ARE the registered consumer's, pinned to source: page
  // size, cap, and the walk arithmetic the mirror reproduces
  const plugin = fs.readFileSync(path.join(REPO, 'desktop', 'plugin.js'), 'utf8')
  assert.ok(Number.isInteger(cap.RUNS_PAGE_SIZE) && cap.RUNS_PAGE_SIZE === 100)
  assert.ok(Number.isInteger(cap.RUNS_MAX_PAGES) && cap.RUNS_MAX_PAGES === 30)
  assert.match(plugin, new RegExp(`const RUNS_PAGE_SIZE = ${cap.RUNS_PAGE_SIZE}\\b`),
    'capture.mjs must plan with the consumer window desktop/plugin.js actually requests')
  assert.match(plugin, new RegExp(`const RUNS_MAX_PAGES = ${cap.RUNS_MAX_PAGES}\\b`),
    'capture.mjs must clip the plan at the consumer\'s own hard page cap')
  assert.match(plugin, /const page = await request\(`\/runs\?offset=\$\{offset\}&limit=\$\{RUNS_PAGE_SIZE\}`\)/,
    'the walker law mirrored by buildRunsConsumerPlan is the product source verbatim (offset+=rows.length, covered-vs-total)')
  assert.match(plugin, /offset \+= rows\.length/)
  assert.match(plugin, /offset \+ rows\.length >= total : rows\.length < RUNS_PAGE_SIZE/)
  assert.match(plugin, /pages >= RUNS_MAX_PAGES/)
})

test('the needle ranking IS the route\'s real enumeration law (differential against wfcommon.iter_run_dirs)', async () => {
  const cap = await import(CAP_URL)
  const root = mkdtempSync(path.join(tmpdir(), 'ui2-order-law-'))
  // ids deliberately exercise '-', '_' and '.' against localeCompare folding
  const ids = ['20990101-100133-covr', '20990101-100032-covr', '20990101-100000-covr',
    '20261126-2230-hold', 'a.b-c', 'a-b.c', 'ab-c', 'a-bc', 'Z-9', '_lead', 'dot.dot']
  for (const id of ids) fs.mkdirSync(path.join(root, id), { recursive: true })
  const py = `import sys; sys.path.insert(0, ${JSON.stringify(REPO)})
from pathlib import Path
import wfcommon
print('\\n'.join(p.name for p in wfcommon.iter_run_dirs([Path(${JSON.stringify(root)})], reverse=True)))`
  const r = spawnSync(process.env.UI2_PROOF_PYTHON || 'python3', ['-I', '-B', '-c', py], { encoding: 'utf8' })
  assert.equal(r.status, 0, r.stderr)
  const routeOrder = r.stdout.trim().split('\n')
  const mirrored = cap.deriveRunsNeedleWindows(ids).map(n => n.id)
  assert.deepEqual(mirrored, routeOrder,
    'deriveRunsNeedleWindows order IS wfcommon.iter_run_dirs(reverse=True) — the pinned route enumeration, not a JS guess')
  // the coverage law end to end over the REAL fixture id scheme: positions 0
  // and 100 of the grown 134-row census bind to windows 1 and 2; a late
  // door-run id (year 2026) is HONESTLY reported not observable (position
  // beyond the clip) — which is why the coverage join consumes needles, not
  // a door_run expectation it could never witness
  const cov = []
  for (let i = 0; i < 134; i++) cov.push('20990101-%06d-covr'.replace('%06d', String(100000 + i).padStart(6, '0')))
  const ranked = cap.deriveRunsNeedleWindows(cov)
  assert.equal(ranked[0].id, '20990101-100133-covr')
  assert.equal(ranked[0].position, 0)
  assert.equal(ranked[0].visible, true)
  assert.deepEqual(ranked[0].window, { offset: 0, limit: 100 })
  assert.equal(ranked[100].id, '20990101-100033-covr')
  assert.equal(ranked[100].visible, true)
  assert.deepEqual(ranked[100].window, { offset: 100, limit: 100 })
  const grown = cap.deriveRunsNeedleWindows([...cov, '20261126-2359-late'])
  assert.equal(grown.find(n => n.id === '20261126-2359-late').visible, false,
    'a deep door-run id is outside the observer clip — the law says so instead of silently demanding every census id appear')
  assert.deepEqual(cap.buildRunsConsumerPlan(134), [{ offset: 0, limit: 100 }, { offset: 100, limit: 100 }])
})
