// bd_2026-11-13-yjp: the full-census fetch and coverage-state binding.
// Behavior, not strings: a fake /runs server that PAGES (default window 100 —
// the route's real contract, pinned server-side by test_runs_offloop_ey31s
// pin P and tests/test_census_pages_full_yjp.py) drives the ACTUAL transport
// (runsIndexFetcher) and the ACTUAL pane component (mounted with stubbed SDK
// atoms, house pattern of test_pane_render_uncapped.mjs).
//
// Pins (each maps to an acceptance bullet):
//  (1) >100 rows: every counted run reachable, exact page requests, no
//      duplicate and no lost page.
//  (2) unstable snapshots across a TTL boundary: ids deduped, never doubled.
//  (3) mid-walk shrink: stop at the empty page, loaded<total reported — the
//      pane renders the partial honestly, the summary stays global.
//  (4) unknown totals: no `total` key -> walk while pages are full; the
//      total is never fabricated (census line says 'runs unknown').
//  (5) the walk is BOUNDED: a server whose answer never covers stops at the
//      hard page cap instead of hammering forever — and the clip is recorded
//      as an explicit `truncated` fact on the result, independent of any
//      total (DESKTOP REVIEW F1), pinned MOUNTED: the pane shows the cap
//      disclosure for an unknown-total capped census and a lying-total one.
//  (6) cancellation: an aborted signal (react-query cancels on invalidate /
//      unmount / key change) stops the walk — no further requests, and the
//      half-walk result is never written. No cross-wiring of runs.
//  (7) pane honesty: cached data WINS over a refetch error (stale chip is the
//      error's costume, clickable), the never-loaded error branch is a retry
//      BUTTON (never a false 'No runs'), loading renders 'Loading…', and
//      only a healthy empty census may say 'No runs' (with the roots it
//      scanned). Retry REALLY invalidates: the click calls
//      invalidateQueries on ['hermes-workflows','runs'] — the queryFn re-
//      walks from offset 0 (no client-side memo exists to defeat it).
//  (7h) F4 (DESKTOP REVIEW): a POSITIVE counted census with ZERO loaded rows
//      wears an honest PENDING state with a working re-walk — never the
//      'No runs' costume; only an ANSWERED-empty census (measured zero, or a
//      legacy empty first page) may say 'No runs'.
//  (8) scan-cache contract (bd_2026-11-13-s20-census-product): the walk rides
//      the route's TTL snapshot — the server-side cache itself is pinned by
//      the landed tests (test_runs_offloop_ey31s.py T/C/I,
//      test_census_pages_full_yjp.py W4, both rerun at this head). Here the
//      CLIENT-VISIBLE consequences are behavior-pinned against a fake that
//      mirrors the route's cache shape (one record per window, responses built
//      per request): N page reads pay ONE scan inside the window; a
//      mid-window seeding cannot split a walk and appears after the window; a
//      TTL-boundary stale page response dedupes, reports honestly and
//      recovers on the next poll; a counted-positive empty walk is PENDING
//      through the transport, not only mounted; a retry re-walks from offset
//      0. Every walk above 100 rows asserts DISTINCT deterministic ids.
//  (9) independent-review HOLD replay (recover-the-four #726): the cap proves
//      the scan STOPPED, not that an unread row EXISTS once the total was
//      omitted — the exactly-3000 and 3001-row no-total worlds are
//      indistinguishable through page 30. Replayed through the ACTUAL mounted
//      pane: both controls disclose the clip identically and NEITHER may
//      claim 'more exist'; only a CONFIRMED total carries a shortfall claim.
import assert from 'node:assert/strict'
import { readFileSync, writeFileSync, mkdtempSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join, dirname } from 'node:path'
import { pathToFileURL } from 'node:url'

const here = dirname(new URL(import.meta.url).pathname)
const src = readFileSync(join(here, '..', 'desktop', 'plugin.js'), 'utf8')

const tmp = mkdtempSync(join(tmpdir(), 'wf-census-yjp-'))
const jsxPath = join(tmp, 'jsx-stub.mjs')
writeFileSync(jsxPath, `
export const jsx = (type, props, key) => ({ type, props: props || {}, key })
export const jsxs = jsx
export const Fragment = 'Fragment'
`)
const reactPath = join(tmp, 'react-stub.mjs')
writeFileSync(reactPath, `
export const useEffect = () => {}, useId = () => 't-0', useRef = () => ({ current: null }), useState = i => [typeof i === 'function' ? i() : i, () => {}]
export default { useEffect, useId, useRef, useState }
`)
const sdkPath = join(tmp, 'sdk-stub.mjs')
writeFileSync(sdkPath, `
const atom = v => { let x = v; return { get: () => x, set: n => { x = n } } }
export { atom }
export const atom0 = atom
export const Badge = 'Badge', Button = 'Button', cn = (...a) => a.filter(Boolean).join(' ')
export const Codicon = 'Codicon', EmptyState = 'EmptyState', ScrollArea = 'ScrollArea'
export const StatusDot = 'StatusDot', PanelListRow = 'PanelListRow', PanelPill = 'PanelPill'
export const PanelSectionLabel = 'PanelSectionLabel'
export const host = { state: { focusedStoredSessionId: atom(''), focusedSessionId: atom('') }, navigate: () => {} }
export const useValue = a => (a && typeof a.get === 'function' ? a.get() : null)
// The mounted pane reads whatever the LAST setState call installed; the last
// invalidateQueries calls are recorded for the retry pin.
export const useQuery = () => globalThis.__WF_STATE__
export const useQueryClient = () => ({ invalidateQueries: q => (globalThis.__WF_INV__ ||= []).push(q) })
export const ROUTES_AREA = 'routes', PANES_AREA = 'panes', TRANSCRIPT_DIRECTIVE_AREA = 'transcript.directives'
export const COMPOSER_AREAS = { top: 'composer.top' }
export const useMutation = () => ({})
`)
const modPath = join(tmp, 'plugin-under-test.mjs')
writeFileSync(modPath, src
  .replaceAll("'@hermes/plugin-sdk'", JSON.stringify(pathToFileURL(sdkPath).href))
  .replaceAll("'react'", JSON.stringify(pathToFileURL(reactPath).href))
  .replaceAll("'react/jsx-runtime'", JSON.stringify(pathToFileURL(jsxPath).href)))
const mod = await import(pathToFileURL(modPath).href)

// -- fake paging server ------------------------------------------------------
// Mirrors the real route: windowed slice over one census, whole-census
// summary on every page (total/counts are CENSUS-wide by contract).
function makeServer(rows, { withTotal = true, overlap = 0, shrink = null, lie = false } = {}) {
  const calls = []
  return {
    calls,
    async request(path) {
      const url = new URL('http://x' + path)
      const offset = Number(url.searchParams.get('offset') || 0)
      const limit = Number(url.searchParams.get('limit') || 100)
      calls.push({ offset, limit })
      let page = rows.slice(offset, offset + limit)
      if (overlap && offset > 0) {
        // an unstable snapshot: the previous window's last rows repeat here
        page = rows.slice(Math.max(0, offset - overlap), offset + limit)
      }
      if (shrink !== null && offset >= shrink) page = []
      const body = { runs: page, counts: { running: rows.filter(r => r.status === 'running').length } }
      if (withTotal) body.total = lie ? rows.length + 1000 : rows.length
      return body
    }
  }
}
const row = i => ({ id: `20990101-${String(i).padStart(6, '0')}-yjp`, name: `run ${i}`, status: 'done', updated: '2099-01-01T00:00:00+00:00' })

// (1) >100 rows: every counted run reachable; exact requests; no dupes/loss.
{
  const N = 237
  const rows = Array.from({ length: N }, (_, i) => row(i))
  const srv = makeServer(rows)
  const out = await mod.runsIndexFetcher(srv.request)()
  assert.equal(out.runs.length, N, 'the merged index carries EVERY counted run, not page 1')
  assert.deepEqual(out.runs.map(r => r.id), rows.map(r => r.id), 'ids and order are complete — no lost page')
  assert.equal(new Set(out.runs.map(r => r.id)).size, N, 'no duplicate row')
  assert.deepEqual(srv.calls, [{ offset: 0, limit: 100 }, { offset: 100, limit: 100 }, { offset: 200, limit: 100 }],
    'requests are exact page windows — the walk is bounded per page, no bespoke cap')
  assert.equal(out.total, N, 'the global summary rides through from the census')
  assert.equal(out.loaded, N, 'coverage: loaded equals the counted total')
}

// (2) unstable snapshots across the 2 s TTL boundary dedupe by id.
{
  const rows = Array.from({ length: 150 }, (_, i) => row(i))
  const srv = makeServer(rows, { overlap: 3 })
  const out = await mod.runsIndexFetcher(srv.request)()
  assert.equal(out.runs.length, 150, 'a row repeated across two scans lands ONCE')
  assert.equal(new Set(out.runs.map(r => r.id)).size, out.runs.length, 'never doubled')
}

// (3) mid-walk shrink: stop at the empty page; loaded<total is HONEST, the
// counted total is never rewritten down to what happened to load.
{
  const rows = Array.from({ length: 237 }, (_, i) => row(i))
  const srv = makeServer(rows, { shrink: 200 })
  const out = await mod.runsIndexFetcher(srv.request)()
  assert.equal(out.runs.length, 200, 'the walk stopped at the empty page')
  assert.equal(out.total, 237, 'the counted census is NOT rewritten down to the loaded rows')
  assert.equal(out.loaded, 200, 'loaded reports the shortfall — the pane renders the partial')
  assert.equal(srv.calls.length, 3, 'no request after the empty page')
  assert.equal('truncated' in out, false, 'a natural shrink stop is NOT the cap clip — no marker fabricated')
}

// (4) unknown totals stay unavailable: no `total` key -> walk while full.
{
  const rows = Array.from({ length: 137 }, (_, i) => row(i))
  const srv = makeServer(rows, { withTotal: false })
  const out = await mod.runsIndexFetcher(srv.request)()
  assert.equal(out.runs.length, 137, 'short page ends the walk without any total')
  assert.equal(srv.calls.length, 2, 'exactly ceil(137/100) requests — stopped at the short page')
  assert.equal('total' in out, false, 'no total key was fabricated')
  assert.equal('truncated' in out, false, 'a walk that ended on a short page was NOT clipped — no marker fabricated')
}

// (5) bounded: a server whose pages never "cover" stops at the hard cap.
let CAPPED, CAPPED_TOTAL
{
  let i = 0
  const srv = { calls: [], async request(path) {
    const url = new URL('http://x' + path)
    srv.calls.push(Number(url.searchParams.get('offset')))
    const page = Array.from({ length: 100 }, () => row(i++))
    return { runs: page } // no total, forever-full pages
  } }
  const out = await mod.runsIndexFetcher(srv.request)()
  assert.equal(srv.calls.length, 30, 'hard page cap 30 — the walk is finite')
  assert.equal(out.runs.length, 3000, 'what loaded stays visible (rendered as a partial)')
  // F1 (DESKTOP REVIEW): the clip is a MEASURED FACT on the result, not a
  // reading the pane must infer — this payload has no total at all.
  assert.equal(out.truncated, true, 'the capped walk records truncated:true without any total')
  CAPPED = out
}
{
  // The cap under a LYING numeric total: truncated stays explicit, and the
  // counted total rides through un-fabricated (the pane will pair them).
  let i = 0
  const srv = { calls: [], async request(path) {
    const url = new URL('http://x' + path)
    srv.calls.push(Number(url.searchParams.get('offset')))
    const page = Array.from({ length: 100 }, () => row(i++))
    return { runs: page, total: 99999, counts: { running: 0 } } // a total the pages never reach
  } }
  const out = await mod.runsIndexFetcher(srv.request)()
  assert.equal(out.truncated, true, 'a cap clip is recorded even when a (lying) total exists')
  assert.equal(out.total, 99999, 'the counted census is not rewritten by the walk')
  assert.equal(out.loaded, 3000, 'loaded reports what the capped walk actually holds')
  CAPPED_TOTAL = out
}

// (6) cancellation: session-change/invalidate cancels the walk, mid-page.
{
  const rows = Array.from({ length: 237 }, (_, i) => row(i))
  const ac = new AbortController()
  const srv = makeServer(rows)
  const wrapped = async path => { const p = await srv.request(path); if (srv.calls.length === 1) ac.abort(); return p }
  await assert.rejects(mod.runsIndexFetcher(wrapped)({ signal: ac.signal }), /cancel/)
  assert.equal(srv.calls.length, 1, 'the walk issued no second page after cancellation — no cross-wired merge of a stale walk')
}
{
  const srv = makeServer(Array.from({ length: 237 }, (_, i) => row(i)))
  const ac = new AbortController()
  ac.abort()
  await assert.rejects(mod.runsIndexFetcher(srv.request)({ signal: ac.signal }), /cancel/)
  assert.equal(srv.calls.length, 0, 'a cancelled query never starts a walk')
}

// (7) listQuery transport shape (what react-query mounts).
{
  const q = mod.listQuery ? mod.listQuery() : null
  assert.ok(q, 'listQuery exported for the contract pin')
  assert.deepEqual(q.queryKey, ['hermes-workflows', 'runs'], 'ONE runs key — the pane, tab title, tray and page share it')
  assert.equal(typeof q.queryFn, 'function', 'queryFn is the paged fetcher')
}

// -- pane state mounts (real component, stubbed data channel) ----------------
function mount(state) {
  globalThis.__WF_STATE__ = state
  globalThis.__WF_INV__ = []
  return mod.WorkflowsPane()
}
const walkTree = (node, fn) => {
  if (node == null) return
  if (Array.isArray(node)) return node.forEach(n => walkTree(n, fn))
  if (typeof node !== 'object') return
  fn(node)
  walkTree(node.props?.children, fn)
}
const texts = tree => {
  const t = []
  const w = n => {
    if (n == null) return
    if (Array.isArray(n)) return n.forEach(w)
    if (typeof n === 'string') return t.push(n) // bare string child (box(..., census))
    if (typeof n !== 'object') return
    if (typeof n.props?.children === 'string') t.push(n.props.children)
    if (typeof n.props?.description === 'string') t.push(n.props.description) // EmptyState frame text
    w(n.props?.children)
  }
  w(tree)
  return t.join(' | ')
}
const buttons = tree => { const b = []; walkTree(tree, n => { if (n.type === 'button') b.push(n) }); return b }
const emptyStates = tree => { const e = []; walkTree(tree, n => { if (n.type === 'EmptyState') e.push(n.props.title) }); return e }

const FLEET100 = Array.from({ length: 100 }, (_, i) => row(i)).map(r => ({ ...r, owner: { session_id: '20260101_000000_x' } }))

// (7a) cached data WINS over a refetch error: rows render, a clickable STALE
// chip carries the error — and clicking it invalidates the runs key (retry
// really re-walks: the fetcher has no memo, offset 0 is re-requested).
{
  const tree = mount({ data: { runs: FLEET100, total: 100, loaded: 100, counts: { running: 0 } }, error: new Error('401') })
  // 2.1 (D16, P25) → RC11 round 1 (REVISIONS item 9): the census row is
  // deleted and its run-derived counts ride the FILTER CHIPS. The exactness
  // law is unchanged; only the carrier moved.
  const chip = [...new Set(texts(tree).split(' | ').filter(x => /^(Running|Held|Interrupted|Done) \d+$/.test(x)))]
  assert.deepEqual(chip, ['Running 0', 'Held 0', 'Interrupted 0', 'Done 100'],
    'the chips answer the census from the cached payload, in section order')
  assert.doesNotMatch(texts(tree), /Live ·|\bUnowned\b|\bAsks ·/, 'the superseded census grammar is deleted with the strip')
  // RC11 round 4 (RC-11, REVISIONS item 25): the stale chip became the
  // read-failure LINE over the rows — it names the fact (the rows beneath are
  // the last good read) and its control names what it does (a re-read).
  assert.match(texts(tree), /Workflows unreachable · 401 · showing the last good read/,
    'the line says the rows beneath are the last good read, never a fabricated age')
  const stale = buttons(tree).find(b => String(b.props.children) === 'Retry read')
  assert.ok(stale, 'a refetch failure shows the read-failure line, it does not evict the rows')
  stale.props.onClick({})
  assert.deepEqual(globalThis.__WF_INV__, [{ queryKey: ['hermes-workflows', 'runs'] }],
    'stale-chip click invalidates the LIST key — retry re-walks every page')
}

// (7b) partial coverage renders as a partial: the global summary and the
// loaded rows are DISTINCT facts on one honest line.
{
  const tree = mount({ data: { runs: FLEET100, total: 237, loaded: 100, counts: { running: 0 } } })
  assert.match(texts(tree), /Done 100/)
  assert.match(texts(tree), /loaded 100 of 237/,
    'counted total stays 237 while loaded reports 100 (F4 honesty rides the coverage rider)')
}

// (7b′) the attribution line's count noun is singular at exactly ONE row —
// one count, one noun (the tray caption's law, review33 B1). The shipped line
// read '1 runs · counts exact · ...' on a one-row census.
{
  const one = mount({ data: { runs: [row(1)], total: 1, loaded: 1, counts: { done: 1 } } })
  assert.match(texts(one), /1 run · counts exact · magnitudes 2 s\.f\. · missing —/,
    'a one-row census says "1 run"')
  assert.doesNotMatch(texts(one), /1 runs/, 'never "1 runs"')
  const two = mount({ data: { runs: [row(1), row(2)], total: 2, loaded: 2, counts: { done: 2 } } })
  assert.match(texts(two), /2 runs · counts exact · magnitudes 2 s\.f\. · missing —/,
    'the plural form is untouched')
}

// (7c) unknown totals remain unavailable.
{
  const tree = mount({ data: { runs: FLEET100 } })
  // 2.1: with data in hand the census reads the LOADED rows; an unknown
  // TOTAL stays unavailable — no 'of M' may be fabricated.
  assert.match(texts(tree), /Done 100/)
  assert.doesNotMatch(texts(tree), /loaded \d+ of \d+/, 'unknown totals stay unavailable — never fabricated')
}

// (7d) never-loaded error: a RETRY BUTTON, never a false 'No runs'.
{
  const tree = mount({ data: undefined, error: new Error('backend down') })
  assert.ok(!emptyStates(tree).includes('No runs'), 'unreachable must not wear the empty costume')
  const retry = buttons(tree).find(b => /retry/i.test(String(b.props.children)))
  assert.ok(retry, 'the error branch is clickable (RC11: banner + a plain Retry pill)')
  assert.match(texts(tree), /backend down/, 'the failure reason is visible beside the pill')
  retry.props.onClick({})
  assert.deepEqual(globalThis.__WF_INV__, [{ queryKey: ['hermes-workflows', 'runs'] }],
    'error-branch retry invalidates the runs key too')
}

// (7e) loading: no data, no error -> destination-shaped skeleton rows,
// never 'No runs' and never a prose 'Loading…' (RC11: shape beats prose).
{
  const tree = mount({ data: undefined, error: null })
  assert.deepEqual(emptyStates(tree), [])
  const skel = []
  walkTree(tree, n => { if (typeof n.type === 'function' && n.type.name === 'SkeletonRows') skel.push(n) })
  assert.equal(skel.length, 1, 'loading shows destination-shaped skeleton rows (RC11) — never a false empty, never a spinner')
}

// (7f) a healthy empty census is the ONLY owner of 'No runs' — and it names
// the roots it scanned.
{
  const tree = mount({ data: { runs: [], total: 0, loaded: 0, counts: { running: 0 }, roots: ['/home/u/.hermes/workflows'] } })
  assert.deepEqual(emptyStates(tree), ['No runs'], 'empty says empty only when the census ANSWERED empty')
  assert.match(texts(tree), /roots: \/home\/u\/\.hermes\/workflows/, 'where it looked is honest, not fabricated')
}
{
  // A legacy payload (no counts, no total) whose FIRST PAGE itself answered
  // empty is still an answered-empty census — the walk stopped at offset 0 on
  // the server's own nothing-here answer. This pins that the F4 defensive
  // branch below does not rob the legacy shape of its honest 'No runs'.
  const tree = mount({ data: { runs: [], loaded: 0, roots: ['/x'] } })
  assert.deepEqual(emptyStates(tree), ['No runs'], 'no-counts empty first page still owns the empty costume')
}

// (7g) DESKTOP REVIEW F1, MOUNTED: the capped no-total census — the ACTUAL
// fetcher output from (5) (3000 rows, truncated:true, no numeric total) must
// disclose the clip on the pane, not hide behind 'runs unknown'. The reviewer
// probe recorded the faulty render as `runs unknown | THE REST · 3000` with
// hasPartial=false; the disclosure line below is the flip of that exact pin.
// Independent-review repair: the clip is a STOPPED-SCAN fact; under an omitted
// total it discloses the cap WITHOUT asserting unread rows (see (9)).
{
  const tree = mount({ data: CAPPED })
  assert.match(texts(tree), /first 3000 loaded — more unknown \(page cap\)/,
    'an unknown-total cap clip is VISIBLE, without claiming unread rows')
  assert.doesNotMatch(texts(tree), /more exist/,
    'a reached page cap is not an existence proof (recover-the-four review HOLD)')
  assert.match(texts(tree), /Done · 3000/, 'RC11 sentence-case band: the loaded rows stay rendered — truncation hides them neither')
}
{
  // The cap under a lying total: ONE honest disclosure (loaded of total), no
  // doubled suffix — the cap fact is already carried by the shortfall reading.
  const tree = mount({ data: CAPPED_TOTAL })
  assert.match(texts(tree), /loaded 3000 of 99999/)
  assert.doesNotMatch(texts(tree), /page cap/, 'no double disclosure when loaded-of-total already says it')
}

// (7h) DESKTOP REVIEW F4, MOUNTED: a POSITIVE counted census with ZERO loaded
// rows wears the honest PENDING state — never the 'No runs' costume.
{
  const tree = mount({ data: { runs: [], total: 237, loaded: 0, counts: { running: 0 } } })
  assert.ok(!emptyStates(tree).includes('No runs'),
    'loaded 0 of 237 must not simultaneously say No runs (the reviewer probe produced both at once)')
  assert.ok(emptyStates(tree).includes('Runs pending…'), 'the pending state names the real state')
  assert.match(texts(tree), /loaded 0 of 237/,
    'the census line stays honest about the shortfall')
  assert.match(texts(tree), /237 counted · 0 loaded/, 'the frame carries the counted-vs-loaded facts')
  // RC11 round 4 (RC-11): the re-walk control is named for what it does —
  // 'Retry read' (the label no longer says 're-walk census — retry').
  const walk = buttons(tree).find(b => String(b.props.children) === 'Retry read')
  assert.ok(walk, 'the pending frame offers a real re-walk')
  walk.props.onClick({})
  assert.deepEqual(globalThis.__WF_INV__, [{ queryKey: ['hermes-workflows', 'runs'] }],
    'the pending re-walk invalidates the runs key — same recovery as every other honest frame')
}

// (8) scan-cache contract — the walk rides the route's TTL snapshot.
// The server-side cache is pinned landed by test_runs_offloop_ey31s.py
// (T/C/I) and test_census_pages_full_yjp.py (W4); this fake mirrors the SAME
// shape (one record per window, double-check on the clock seam, responses
// built per request, `roots` only on an answered-empty census) so the
// CLIENT-visible consequences of the cache are behavior-pinned here.
function makeCachedServer(rows0, { ttl = 2.0 } = {}) {
  const state = { rows: rows0.slice() }
  const srv = {
    calls: [], scans: 0, clock: 1000.0, record: null, ts: 0.0,
    seed(r, at = 0) { state.rows.splice(at, 0, r) },   // newest-first, like the route's name-DESC order
    advance(dt) { srv.clock += dt },
    async request(path) {
      const url = new URL('http://x' + path)
      const offset = Number(url.searchParams.get('offset') || 0)
      const limit = Number(url.searchParams.get('limit') || 100)
      srv.calls.push({ offset, limit })
      if (srv.record === null || srv.clock - srv.ts >= ttl) {
        srv.scans++
        srv.record = { runs: state.rows.slice(), total: state.rows.length, counts: { running: 0 } }
        srv.ts = srv.clock
      }
      const rec = srv.record
      const body = { runs: rec.runs.slice(offset, offset + limit),
                     counts: { ...rec.counts }, total: rec.total }
      if (!rec.runs.length) body.roots = ['/x']
      return body
    },
  }
  return srv
}

// (8a) inside one TTL window the whole walk is ONE snapshot: N page reads pay
// EXACTLY ONE scan, and the merged index carries >100 DISTINCT deterministic
// ids in exact window order.
{
  const N = 237
  const rows = Array.from({ length: N }, (_, i) => row(i))
  const srv = makeCachedServer(rows)
  const out = await mod.runsIndexFetcher(srv.request)()
  assert.equal(srv.calls.length, 3, 'the census needs three page reads')
  assert.equal(srv.scans, 1, 'scan-cache: three page reads pay EXACTLY ONE scan inside the window')
  assert.equal(new Set(out.runs.map(r => r.id)).size, N, '>100 DISTINCT ids — the one cached snapshot lands each run once')
  assert.deepEqual(out.runs.map(r => r.id), rows.map(r => r.id), 'the walk reads the snapshot exactly — no duplicate and no lost page')
  assert.equal(out.loaded, N, 'a covered walk reports loaded == total')
}

// (8b) a run seeded mid-window cannot split the walk: it stays invisible to
// every read inside the window, and the FIRST read after the window shows it.
// Staleness is bounded by the TTL, not permanent.
{
  const N = 237
  const srv = makeCachedServer(Array.from({ length: N }, (_, i) => row(i)))
  await mod.runsIndexFetcher(srv.request)()
  const late = row(7777)
  srv.seed(late)
  const out2 = await mod.runsIndexFetcher(srv.request)()
  assert.equal(srv.scans, 1, 'inside the window the route does NOT rescan')
  assert.ok(!out2.runs.some(r => r.id === late.id), 'a second walk inside the same window agrees with the first — pages cannot disagree mid-window')
  assert.equal(out2.total, N, 'no half-updated census ever answers')
  srv.advance(2.0 + 0.01)
  const out3 = await mod.runsIndexFetcher(srv.request)()
  assert.equal(srv.scans, 2, 'after the window the next read pays exactly ONE fresh scan')
  assert.ok(out3.runs.some(r => r.id === late.id), 'the seeded run appears the moment the window passes')
  assert.equal(out3.total, N + 1, 'the new census counts it')
  assert.equal(out3.loaded, N + 1, 'and the walk covers it — no dupes carried over, nothing lost')
}

// (8c) STALE page response: the walk crosses the TTL boundary mid-walk and
// page 2+ answers from a FRESH snapshot while page 1 rode the old one — the
// head-insert shifts every window by one. The repeat lands deduped, the
// summary stays the first page's (never mid-walk rewritten), the boundary-
// skipped row is invisible this cycle and reachable on the NEXT poll.
{
  const rows = Array.from({ length: 237 }, (_, i) => row(i))
  const srv = makeCachedServer(rows)
  const fresh = row(5555)
  const wrapped = async path => {
    const p = await srv.request(path)
    if (srv.calls.length === 1) { srv.seed(fresh); srv.advance(2.0 + 0.01) }
    return p
  }
  const out = await mod.runsIndexFetcher(wrapped)()
  assert.equal(srv.scans, 2, 'the boundary forced a rescan mid-walk')
  assert.equal(new Set(out.runs.map(r => r.id)).size, out.runs.length, 'the shifted window repeated rows — deduped, never doubled')
  assert.equal(out.runs.length, 237, 'loaded reports exactly what the walk holds (one row fell out of the passed window)')
  assert.ok(!out.runs.some(r => r.id === fresh.id), 'the head-inserted row sat behind the walk — honestly absent, not fabricated')
  assert.equal(out.total, 237, 'the summary rides through from the FIRST page — never mid-walk rewritten')
  assert.equal('truncated' in out, false, 'a boundary loss is not the cap clip — no marker fabricated')
  const out2 = await mod.runsIndexFetcher(srv.request)()
  assert.ok(out2.runs.some(r => r.id === fresh.id), 'recovery is ONE poll: the next walk on the stable snapshot reaches the skipped row')
  assert.equal(out2.loaded, 238, 'fully covered — the transient undercount does not stick')
}

// (8d) a server wedged on one stale snapshot answers every page with the SAME
// first window: dedupe lands each row once, and loaded<total keeps the pane
// honest — never a false full index, never 3000 phantom rows.
{
  const base = makeCachedServer(Array.from({ length: 237 }, (_, i) => row(i)))
  const page1 = await base.request('/runs?offset=0&limit=100')
  let n = 0
  const srv = { async request() { n++; return { ...page1, runs: page1.runs.slice(), counts: { ...page1.counts } } } }
  const out = await mod.runsIndexFetcher(srv.request)()
  assert.equal(n, 3, 'the walk stops on its covered arithmetic, not on a cap')
  assert.equal(out.runs.length, 100, 'a repeating window lands each row ONCE')
  assert.equal(out.total, 237, 'the counted census rides through untouched')
  assert.equal(out.loaded, 100, 'loaded 100 vs counted 237 — the shortfall renders as a partial (7b), never as full')
  assert.equal('truncated' in out, false, 'this stop was arithmetic, not the page cap')
}

// (8e) pending LIFECYCLE through the transport (not only mounted): a counted-
// positive, answered-empty first page stops the walk at ONE request, carries
// no truncation marker, and produces the F4 pending frame with the real
// re-walk affordance.
{
  const srv = { calls: 0, async request() { srv.calls++; return { runs: [], total: 237, counts: { running: 0 }, roots: ['/x'] } } }
  const out = await mod.runsIndexFetcher(srv.request)()
  assert.equal(srv.calls, 1, 'an answered-empty first page stops the walk — no hammering')
  assert.equal(out.runs.length, 0, 'the fetcher fabricates no rows')
  assert.equal(out.loaded, 0, 'loaded 0 rides with counted 237')
  assert.equal('truncated' in out, false, 'a natural stop is never marked as a clip')
  const tree = mount({ data: out })
  assert.ok(!emptyStates(tree).includes('No runs'), 'counted-237/loaded-0 from the REAL walk must not wear the empty costume')
  assert.ok(emptyStates(tree).includes('Runs pending…'), 'the transport result renders the honest pending frame')
  // RC11 round 4 (RC-11): the re-walk control is named for what it does —
  // 'Retry read' (the label no longer says 're-walk census — retry').
  const walk = buttons(tree).find(b => String(b.props.children) === 'Retry read')
  assert.ok(walk, 'the pending frame offers a real re-walk')
  walk.props.onClick({})
  assert.deepEqual(globalThis.__WF_INV__, [{ queryKey: ['hermes-workflows', 'runs'] }],
    'the re-walk invalidates the runs key — the transport-produced pending state recovers like every honest state')
}

// (8f) retry really re-walks: after a transport death the next attempt
// requests offset 0 again — no client-side memo defeats the invalidation
// (the pane-side invalidation pins live in 7a/7d/7h).
{
  const srv = makeCachedServer(Array.from({ length: 137 }, (_, i) => row(i)))
  let first = true
  const flaky = async path => { if (first) { first = false; throw new Error('ECONNREFUSED') } return srv.request(path) }
  await assert.rejects(mod.runsIndexFetcher(flaky)(), /ECONNREFUSED/)
  const out = await mod.runsIndexFetcher(srv.request)()
  assert.equal(srv.calls[0].offset, 0, 'the retry re-walks from offset 0')
  assert.equal(out.runs.length, 137, 'the recovered walk reaches every counted run')
  assert.equal(new Set(out.runs.map(r => r.id)).size, 137, '>100 DISTINCT ids after the retry, no dupes')
}

// (9) The indistinguishable 3000/3001 no-total control, replayed through the
// ACTUAL mounted pane (recover-the-four independent review, decisive probe):
// a full final page at the cap proves the scan STOPPED, not that an unread
// row EXISTS — the exactly-3000 world and the 3001 world answer page 30 the
// same way. Both must disclose the clip with the SAME honest census, and
// neither may claim 'more exist'. A CONFIRMED total is the only honest
// source of a shortfall claim: the same walk with total=3001 reads
// `loaded 3000 of 3001` and carries no cap guesswork.
{
  const censusLines = []
  for (const n of [3000, 3001]) {
    const srv = makeServer(Array.from({ length: n }, (_, i) => row(i)), { withTotal: false })
    const data = await mod.runsIndexFetcher(srv.request)()
    assert.equal(data.loaded, 3000, `control ${n}: the walk loads exactly the 3000-row cap window`)
    assert.equal(srv.calls.length, 30, `control ${n}: the walk stops AT the hard page cap`)
    assert.equal(data.truncated, true, `control ${n}: the clip itself stays a recorded fact`)
    assert.equal('total' in data, false, `control ${n}: no total is fabricated to explain the stop`)
    const line = texts(mount({ data }))
    assert.match(line, /first 3000 loaded — more unknown \(page cap\)/,
      `control ${n}: the clip is disclosed honestly on the mounted pane`)
    assert.doesNotMatch(line, /more exist/,
      `control ${n}: a full final page without a total cannot prove an unread row`)
    censusLines.push(line.split(' | ').find(t => t.startsWith('runs')))
  }
  assert.equal(censusLines[0], censusLines[1],
    'the two worlds render the SAME census — the mount cannot tell them apart, so neither claims more exist')
}
{
  // The CONFIRMED-total counterpart through the same walk: the shortfall is a
  // reported fact, so the census states it with numbers — and still without
  // the unknown-cap guesswork.
  const srv = makeServer(Array.from({ length: 3001 }, (_, i) => row(i)), { withTotal: true })
  const data = await mod.runsIndexFetcher(srv.request)()
  assert.equal(data.total, 3001, 'the reported census rides through un-fabricated')
  assert.equal(data.loaded, 3000, 'the walk still stops at the cap')
  assert.equal(data.truncated, true, 'the clip is recorded whatever the total claims')
  const line = texts(mount({ data }))
  assert.match(line, /loaded 3000 of 3001/,
    'a confirmed total keeps the numeric shortfall reading')
  assert.doesNotMatch(line, /more unknown/, 'no unknown-cap hedge when the total confirms the shortfall')
}

console.log('ALL PASS: full-census fetch — paged, deduped, bounded, cancellable; pane states honest; scan-cache walk proven; capped no-total disclosure honest (3000/3001 indistinguishable)')
