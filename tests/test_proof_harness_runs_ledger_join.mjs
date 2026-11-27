// s20-native-driver repair item 3 (focused, offline): the live Runs ledger
// join must be a per-page IDENTITY join, exported as a pure law so this
// test executes the driver's real code — no flat cross-page pooling, no
// stale or wrong-context evidence, and the banked expectation is the LIST
// of live seeded ids captured before the app responded (the retired split
// scalar/list contract must never come back).
//
// The negative control is the reviewer's saved synthetic record
// (proof-harness/fixtures/reviewer-live-controls.jsonl), used as a fixture
// only. No app, no real capture, no network, and the real ~/.hermes is
// never touched — everything here is synthetic data or source pins.
import fs from 'node:fs'
import path from 'node:path'
import test from 'node:test'
import assert from 'node:assert/strict'
import { joinRunsLedgerPages } from './proof-harness/capture.mjs'

const HERE = import.meta.dirname
const CAP = path.join(HERE, 'proof-harness', 'capture.mjs')
const FIX = path.join(HERE, 'proof-harness', 'fixtures', 'reviewer-live-controls.jsonl')

const PROFILE = 'bench-profile'
const RUNS = '/api/plugins/hermes-workflows/runs'

// rows carry the observer's http.result field vocabulary
const ctxRow = (o = {}) => ({
  event: 'http.result', call_id: 'call-1', ensure_generation: 0, mint_ordinal: 0,
  status: 200, scope: PROFILE, channel: 'app_ipc', query: `profile=${PROFILE}&offset=0`,
  route: '/api/status', served_home: '/bench/home', wire_id: 'wire', ...o,
})
const page = (ids, o = {}) => {
  const offset = o.offset ?? 0
  delete o.offset
  return ctxRow({ route: RUNS, query: `profile=${PROFILE}&offset=${offset}`, response_ids: ids, ...o })
}

test('both valid pages join exactly, one entry per registered attempt', () => {
  const r = joinRunsLedgerPages(['a', 'b'], [
    page(['a'], { call_id: 'call-b' }),
    page(['b'], { call_id: 'call-f', offset: 100 }),
    ctxRow({ call_id: 'call-b' }), // non-Runs rows are not page evidence
  ], { profile: PROFILE })
  assert.equal(r.ok, true, JSON.stringify(r.refusals))
  assert.equal(r.pages.length, 2)
  assert.deepEqual(r.pages.map(p => p.response_ids).sort(), [['a'], ['b']])
  for (const p of r.pages) {
    assert.equal(p.route, RUNS)
    assert.equal(p.status, 200)
    assert.equal(p.channel, 'app_ipc')
    assert.equal(p.profile, PROFILE)
    assert.notEqual(p.offset, null) // the page query rode the identity
  }
})

test('one merged page carrying every seeded id is a valid page (no pooling law is violated)', () => {
  const r = joinRunsLedgerPages(['a', 'b'], [page(['a', 'b'])], { profile: PROFILE })
  assert.equal(r.ok, true, JSON.stringify(r.refusals))
  assert.equal(r.pages.length, 1)
})

// ---- s20-native-page-windows scoping (planned-window admission) -------------
const PL2 = [{ offset: 0, limit: 100 }, { offset: 100, limit: 100 }]
const pageQ = (ids, offset, call, extra = {}) => ctxRow({
  route: RUNS, call_id: call, response_ids: ids,
  query: `profile=${PROFILE}&offset=${offset}&limit=100`, ...extra,
})

test('a legal re-walk folds: identical re-answer of one window by another attempt is disclosed, not evidence, not a refusal', () => {
  const r = joinRunsLedgerPages(['a', 'b'], [
    pageQ(['a'], 0, 'call-b'),
    pageQ(['b'], 100, 'call-f'),
    pageQ(['a'], 0, 'call-r', { ensure_generation: 1 }),  // identical re-answer, new attempt
  ], { profile: PROFILE, pages: PL2 })
  assert.equal(r.ok, true, JSON.stringify(r.refusals))
  assert.equal(r.rewalks.length, 1)
  assert.equal(r.rewalks[0].window, '0|100')
  assert.equal(r.rewalks[0].folded[0].call_id, 'call-r')
  assert.equal(r.pages.length, 3, 'the folded attempt stays identifiable (disclosed), while the window keeps ONE witness')
})

test('a contradictory second witness of one planned window refuses (duplicate_page)', () => {
  const r = joinRunsLedgerPages(['a', 'b'], [
    pageQ(['a'], 0, 'call-b'),
    pageQ(['b'], 100, 'call-f'),
    pageQ(['z'], 0, 'call-r'),               // same window, different ids
  ], { profile: PROFILE, pages: PL2 })
  assert.equal(r.ok, false)
  assert.ok(r.refusals.some(x => x.reason === 'duplicate_page' && x.key === '0|100'))
})

test('an empty-window answer discloses and never evidences; alone it still reds no_page_evidence', () => {
  const withWitness = joinRunsLedgerPages(['a', 'b'], [
    pageQ([], 0, 'call-e0'),                 // the staged short-page/pending shape
    pageQ(['a'], 0, 'call-b'),
    pageQ(['b'], 100, 'call-f'),
  ], { profile: PROFILE, pages: PL2 })
  assert.equal(withWitness.ok, true, JSON.stringify(withWitness.refusals))
  assert.equal(withWitness.empty_rows.length, 1)
  assert.equal(withWitness.pages.length, 2, 'the empty row contributed no evidence')
  const alone = joinRunsLedgerPages([], [pageQ([], 0, 'call-e0')], { profile: PROFILE })
  assert.ok(alone.refusals.some(x => x.reason === 'no_page_evidence'))
})

test('needles bind to intended windows: bound green on the right page, needle_page_mismatch on the wrong one', () => {
  const rows = [pageQ(['a'], 0, 'call-b'), pageQ(['b'], 100, 'call-f')]
  const good = joinRunsLedgerPages(['a', 'b'], rows, { profile: PROFILE, pages: PL2,
    needles: [{ id: 'a', window: { offset: 0, limit: 100 } }, { id: 'b', window: { offset: 100, limit: 100 } }] })
  assert.equal(good.ok, true, JSON.stringify(good.refusals))
  assert.deepEqual(good.needles.map(n => [n.id, n.intended, n.bound]),
    [['a', '0|100', true], ['b', '100|100', true]])
  const swapped = joinRunsLedgerPages(['a', 'b'], rows, { profile: PROFILE, pages: PL2,
    needles: [{ id: 'a', window: { offset: 100, limit: 100 } }, { id: 'b', window: { offset: 0, limit: 100 } }] })
  assert.equal(swapped.ok, false)
  assert.equal(swapped.refusals.filter(x => x.reason === 'needle_page_mismatch').length, 2)
})

test('missing seeded id refuses', () => {
  const r = joinRunsLedgerPages(['a', 'b'], [page(['a'])], { profile: PROFILE })
  assert.equal(r.ok, false)
  assert.ok(r.refusals.some(x => x.reason === 'missing_seeded_ids' && x.ids.includes('b')))
})

test('stale evidence refuses: one registered attempt re-registered with different ids', () => {
  const r = joinRunsLedgerPages(['a'], [
    page(['a'], { call_id: 'call-b' }),
    page(['z'], { call_id: 'call-b' }), // same attempt identity, new response = replay
  ], { profile: PROFILE })
  assert.equal(r.ok, false)
  assert.ok(r.refusals.some(x => x.reason === 'stale_replay'))
})

test('wrong channel, status, profile refuse; a row that never declared profile is not evidence', () => {
  assert.ok(joinRunsLedgerPages(['a'], [page(['a'], { channel: 'direct_fetch' })], { profile: PROFILE })
    .refusals.some(x => x.reason === 'channel'))
  assert.ok(joinRunsLedgerPages(['a'], [page(['a'], { status: 503 })], { profile: PROFILE })
    .refusals.some(x => x.reason === 'status'))
  assert.ok(joinRunsLedgerPages(['a'], [ctxRow({ route: RUNS, response_ids: ['a'], query: 'profile=other&offset=0' })], { profile: PROFILE })
    .refusals.some(x => x.reason === 'profile'))
  // unscoped query: profile undeclared -> row cannot be registered evidence
  const un = joinRunsLedgerPages(['a'], [ctxRow({ route: RUNS, response_ids: ['a'], query: 'offset=0' })], { profile: PROFILE })
  assert.ok(un.refusals.some(x => x.reason === 'profile'))
  assert.ok(un.refusals.some(x => x.reason === 'missing_seeded_ids'))
})

test('bounds breach refuses: >8 ids or an id >64 chars on any page', () => {
  assert.ok(joinRunsLedgerPages(['a'], [page(['a', 'x'.repeat(65)])], { profile: PROFILE })
    .refusals.some(x => x.reason === 'bounded_ids'))
  const nine = page(['a', 'b2', 'c', 'd', 'e', 'f', 'g', 'h', 'i'])
  assert.ok(joinRunsLedgerPages(['a'], [nine], { profile: PROFILE })
    .refusals.some(x => x.reason === 'bounded_ids'))
})

test('cross-page pooling refuses: one id registered by two attempts', () => {
  const r = joinRunsLedgerPages(['a'], [
    page(['a'], { call_id: 'call-b' }),
    page(['a'], { call_id: 'call-f', offset: 100 }),
  ], { profile: PROFILE })
  assert.equal(r.ok, false)
  assert.ok(r.refusals.some(x => x.reason === 'cross_page_pooling'))
})

test('zero accepted pages is never a join (an empty expectation cannot hide it)', () => {
  const r = joinRunsLedgerPages([], [])
  assert.equal(r.ok, false)
  assert.ok(r.refusals.some(x => x.reason === 'no_page_evidence'))
})

test("the reviewer's saved synthetic record is refused (fixture only)", () => {
  const fixture = fs.readFileSync(FIX, 'utf8').trim().split('\n').map(l => JSON.parse(l))
  const recs = fixture.filter(r => r.row)   // the full saved record has other control lines
  assert.ok(recs.length >= 1)
  const rec = recs.find(r => String(r.control).startsWith('one stale'))
  assert.ok(rec, 'the stale-row negative control is in the reviewer record')
  assert.equal(rec.naive_join_accepted, true) // the gap this law closes
  assert.equal(rec.row.response_ids[2].length, 65)
  const r = joinRunsLedgerPages(['a', 'b'], [rec.row], { profile: PROFILE })
  assert.equal(r.ok, false)
  for (const why of ['channel', 'status', 'profile', 'bounded_ids']) {
    assert.ok(r.refusals.some(x => x.reason === why), `fixture row must refuse on ${why}`)
  }
})

test('live route banks the LIST at the seed site and joins only through the exported law', () => {
  const cap = fs.readFileSync(CAP, 'utf8')
  const bank = cap.indexOf('identity.boundary.expected_run_ids = [...seededRuns]')
  const wit = cap.indexOf('runs_witness = {')
  const launch = cap.indexOf("sup.start('electron'")
  assert.ok(bank >= 0 && bank < wit,
    'the ACTUAL seeder id is banked at seed time, before the app /runs response is recorded')
  assert.match(cap, /engine seed produced no run id/,
    'an empty expectation dies at the seed site — zero pages could otherwise join')
  assert.ok(!/expected_run_id: runId/.test(cap), 'the scalar is retired — no split scalar/list contract')
  assert.match(cap, /const pagePlan = buildRunsConsumerPlan\(censusIds\.length\)/,
    's20-native-page-windows: the live caller derives its independent plan from the CONTROLLED CENSUS under the consumer walk law, before reading the ledger — never from the sampled witness-id count (the prior buildRunsPagePlan(ids) line is the root defect and must not come back)')
  assert.ok(!/buildRunsPagePlan\(seededIds/.test(cap),
    'the id-count plan law is dead at the live caller')
  assert.match(cap, /runsLedgerAdmission\(seededIds, parsed, \{ profile: BENCH_PROFILE, pagePlan,/,
    'the live join consumes the exported per-page law UNDER the independent plan and the needle bindings, not a flat includes')
  assert.match(cap, /identity\.boundary\.expected_run_ids\.push\(n\.id\)/,
    'the coverage case banks its fixture needles into the SAME list the door_run cases seed at the seed site')
  assert.match(cap, /const fromLine = fs\.existsSync\(runsLedgerPath\)[\s\S]{0,160}split\('\\n'\)\.filter\(Boolean\)\.length/,
    'the join\'s ledger slice mark is taken from the file at join time (boot-era rows disclosed, not pooled, not silently dropped)')
  assert.match(cap, /rmSync\(path\.join\(B\.home, 'ui2-first-reply\.jsonl'\), \{ force: true \}\)/,
    'the ledger is cleared at the banked home before launch — stale lines from an earlier run can never join')
  const fresh = cap.indexOf('runsLedgerFreshness')
  assert.ok(fresh >= 0 && fresh < launch, 'freshness clearing precedes launch')
})
