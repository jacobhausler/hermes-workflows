// w1-01: the LIST refetchInterval liveness predicate must read the CENSUS-WIDE
// counts the route ships on every page, not the loaded window. The window is a
// slice (page size, bounded walk, truncation); counts is the whole-census
// summary (wfcommon.run_summary — 'Counts cover the complete census, even when
// a caller returns a recent page'). A visible page of terminal rows with five
// running runs outside it is COLD BUG territory: the pane must stay hot.
//
// Behavior, not strings: the ACTUAL transport (runsIndexFetcher) against a
// synthetic paged fake mirroring the route contract (census-wide summary on
// every page) builds the data states; the ACTUAL listQuery().refetchInterval
// predicate decides the cadence. Synthetic fixtures only — no app boot.
//
// Pins:
//  (1) HOT-BY-CENSUS (the reproduced bug): loaded window all terminal,
//      census-wide counts.running=5 (mid-walk shrink puts the active rows
//      outside the loaded coverage) -> 4000, never 30000.
//  (2) HOT-BY-CENSUS beyond the page cap: a truncated walk (3000 terminal
//      loaded, 5 running never reached) keeps 4000 — an explicit PARTIAL
//      walk still answers cadence from the census-wide histogram.
//  (3) held and pending are census-wide live states: each alone outside the
//      window -> 4000.
//  (4) COLD/STOP control: all-terminal census (done/failed/stopped buckets)
//      -> 30000. Cold idle is preserved: every no-active world answers
//      exactly 30000.
//  (5) The histogram GOVERNS: a stale loaded running row whose census-wide
//      scan counts zero running -> 30000 (the window alone never pins hot;
//      this demotes the w1-07 husk world on the census evidence).
//  (6) EXPLICIT UNKNOWN: no data yet -> 30000 (never fabricate hot); a legacy
//      payload with NO counts key -> the pre-fix loaded-window predicate is
//      preserved as the honest fallback (terminal window 30000, loaded
//      running 4000) — absence is never painted as zero, but it also never
//      invents a census answer.
//  (7) Two-tier cadence only: every world returns exactly 4000 or 30000 —
//      no new knobs, no third tier smuggled in. The predicate is pure and
//      idempotent on repeated calls. listQuery keeps its ONE key and fetcher.
//
// w2N-09 re-key (this revision): the census now ALSO ships `counts.live` —
// the runner-liveness FACT from the server's batched probe (one flock probe
// per row, folded in run_state.runner_live, counted by run_summary). The
// predicate keys the FACT first; the status histogram survives only as the
// old-server fallback (no `live` key), and the loaded-window TERMINAL law
// only as the no-counts fallback. Block (8) pins the four residuals the
// histogram whitelist left: dead-husk hot-lock, the measured-zero short
// circuit, the branch-law divergence, and external resume surfacing on the
// liveness flip rather than on a status whitelist.
import assert from 'node:assert/strict'
import { readFileSync, writeFileSync, mkdtempSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join, dirname } from 'node:path'
import { pathToFileURL } from 'node:url'

const here = dirname(new URL(import.meta.url).pathname)
const src = readFileSync(join(here, '..', 'desktop', 'plugin.js'), 'utf8')

const tmp = mkdtempSync(join(tmpdir(), 'wf-poll-w1-'))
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
export const Badge = 'Badge', Button = 'Button', cn = (...a) => a.filter(Boolean).join(' ')
export const Codicon = 'Codicon', EmptyState = 'EmptyState', ScrollArea = 'ScrollArea'
export const StatusDot = 'StatusDot', PanelListRow = 'PanelListRow', PanelPill = 'PanelPill'
export const PanelSectionLabel = 'PanelSectionLabel'
export const host = { state: { focusedStoredSessionId: atom(''), focusedSessionId: atom('') }, navigate: () => {} }
export const useValue = a => (a && typeof a.get === 'function' ? a.get() : null)
export const useQuery = () => globalThis.__WF_STATE__
export const useQueryClient = () => ({ invalidateQueries: () => {} })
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
const cadence = data => mod.listQuery().refetchInterval({ state: { data } })

// Synthetic route mirror: windowed slice over one census; the summary
// (total/counts) is CENSUS-WIDE on every page, exactly as run_summary and the
// W2 pin of test_census_pages_full_yjp.py contract it.
function makeServer(rows, { shrink = null, withTotal = true, withLive = false } = {}) {
  return {
    async request(path) {
      const url = new URL('http://x' + path)
      const offset = Number(url.searchParams.get('offset') || 0)
      let page = rows.slice(offset, offset + 100)
      if (shrink !== null && offset >= shrink) page = []
      const counts = { running: 0 }
      for (const r of rows) counts[r.status] = (counts[r.status] || 0) + 1
      // w2N-09: the real route counts the batched probe's per-row liveness
      // fact (run_summary's `live`); a legacy server omits the key entirely.
      if (withLive) counts.live = rows.filter(r => r.runner_live === true).length
      const body = { runs: page, counts }
      if (withTotal) body.total = rows.length
      return body
    }
  }
}
const row = (i, status = 'done', extra = {}) => ({ id: `20990101-${String(i).padStart(6, '0')}-w1`, name: `run ${i}`, status, updated: '2099-01-01T00:00:00+00:00', ...extra })

// (1) the reproduced bug, end-to-end through the actual fetcher: the walk
// shrinks mid-way, so the five RUNNING runs are counted by the census but
// never land in the loaded window. A cold pane on a hot census.
{
  const rows = [...Array.from({ length: 120 }, (_, i) => row(i, 'done')),
    ...Array.from({ length: 5 }, (_, i) => row(120 + i, 'running')),
    row(900, 'stopped'), row(901, 'failed')]
  const data = await mod.runsIndexFetcher(makeServer(rows, { shrink: 100 }).request)()
  assert.ok(data.runs.length === 100 && data.runs.every(r => r.status === 'done'),
    'fixture sanity: the loaded window is terminal-only while the census counts 5 running')
  assert.equal(data.counts.running, 5, 'fixture sanity: the census-wide histogram is hot')
  assert.equal(data.total, 127, 'fixture sanity: loaded 100 of 127 — active rows sit outside coverage')
  assert.equal(cadence(data), 4000, 'HOT-BY-CENSUS: active work OUTSIDE the loaded window keeps 4s — the window is not the census')
}

// (2) truncated walk = explicit PARTIAL coverage: 3000 terminal loaded, the
// 5 running rows past the page cap. The clip is disclosed separately; it does
// not demote the census answer.
{
  const rows = [...Array.from({ length: 3000 }, (_, i) => row(i, 'done')),
    ...Array.from({ length: 5 }, (_, i) => row(3000 + i, 'running'))]
  const data = await mod.runsIndexFetcher(makeServer(rows).request)()
  assert.equal(data.truncated, true, 'fixture sanity: the walk is capped (partial)')
  assert.equal(data.loaded, 3000, 'fixture sanity: the loaded window is terminal-only')
  assert.equal(cadence(data), 4000, 'PARTIAL control: a truncated walk still answers from the census-wide counts')
}

// (3) held and pending on a LEGACY payload (no `live` key): the census-wide
//     histogram fallback keeps them hot (w1-01 law preserved for old servers
//     — it is conservative, hot-only). The w2N-09 fact answers the same
//     census when the probe proves every runner dead: dead husks go COLD —
//     see block (8). The pane's own release mutation invalidates immediately
//     (plugin.js release path), so hot-polling a held gate was never what
//     surfaced an answer in THIS pane.
{
  const loaded = [row(0, 'done'), row(1, 'stopped')]
  for (const [status, why] of [['held', 'a gate awaiting release'], ['pending', 'a not-yet-started run can still boot']]) {
    const data = { runs: loaded, total: 6, loaded: 2, counts: { running: 0, done: 2, stopped: 2, [status]: 2 } }
    assert.equal(cadence(data), 4000, `${status} outside the window is HOT-BY-CENSUS: ${why}`)
  }
}

// (4) COLD/STOP control: every bucket terminal -> cold idle 30s.
{
  const rows = [...Array.from({ length: 40 }, (_, i) => row(i, 'done')), row(41, 'stopped'), row(42, 'failed')]
  const data = await mod.runsIndexFetcher(makeServer(rows).request)()
  assert.equal(cadence(data), 30000, 'COLD/STOP control: an all-terminal census idles at 30s')
  const direct = { runs: [], total: 0, loaded: 0, counts: { running: 0 } }
  assert.equal(cadence(direct), 30000, 'an empty counted census is cold too')
}

// (5) The histogram governs: a running row in the loaded window whose
// census-wide scan counts zero running (a mid-walk snapshot seam) does NOT
// pin the hot walk. Cadence follows the settled census, never the slice.
assert.equal(cadence({ runs: [row(0, 'running')], total: 1, loaded: 1, counts: { running: 0, done: 9 } }), 30000,
  'HISTOGRAM-GOVERNS: a stale loaded running row with census running=0 idles at 30s')

// (6) EXPLICIT UNKNOWN: absent data and legacy no-counts payloads.
{
  assert.equal(cadence(undefined), 30000, 'no data yet: cold 30s — absence is never painted hot')
  assert.equal(cadence({ runs: [row(0, 'done')], total: 1 }), 30000,
    'legacy payload without counts, terminal window: unchanged pre-fix fallback (30000)')
  assert.equal(cadence({ runs: [row(0, 'running')], total: 1 }), 4000,
    'legacy payload without counts, loaded running: the window fallback stays honest (4000)')
  assert.equal(cadence({}), 30000, 'an empty object answers cold without throwing')
}

// (7) two-tier cadence, purity, and the untouched query shape.
{
  const worlds = [undefined, {}, { runs: [], counts: {} },
    { runs: [row(0, 'running')], counts: { running: 1 } },
    { runs: [row(0, 'done')], counts: { running: 0, executed: 3 } },
    { runs: [row(0, 'interrupted')], counts: { running: 0, interrupted: 1 } }]
  for (const d of worlds) {
    const v = cadence(d)
    assert.ok(v === 4000 || v === 30000, `every world answers 4000 or 30000 (no third tier), got ${v}`)
    assert.equal(cadence(d), v, 'the predicate is pure: the same data answers the same cadence twice')
  }
  const q = mod.listQuery()
  assert.equal(q.refetchInterval, q.refetchInterval, 'one stable predicate instance per mount')
  assert.equal(q.queryKey.join('/'), 'hermes-workflows/runs', 'ONE runs key — untouched by the cadence fix')
  assert.equal(typeof q.queryFn, 'function', 'queryFn is still the paged fetcher')
}

// (8) w2N-09 — THE LIVENESS FACT RULES WHEREVER THE SERVER KNOWS IT.
// `counts.live` is the batched flock probe counted by run_summary; the
// predicate keys it FIRST, on every page. The four residuals the histogram
// whitelist left are pinned cold/hot exactly as the fact dictates.
{
  // (8a) GENUINELY DEAD HUSK: a never-booted pending row and a held gate
  // whose runner process is gone. The histogram (block (3)) hot-polled this
  // census forever; the probe proves zero live runners -> COLD.
  const husk = { runs: [row(0, 'pending'), row(1, 'held')], total: 2, loaded: 2,
    counts: { running: 0, pending: 1, held: 1, live: 0 } }
  assert.equal(cadence(husk), 30000,
    'DEAD-HUSK: held/pending with counts.live=0 is COLD — the probe outranks the histogram')
  // (8b) MEASURED ZERO vs ABSENT/UNKNOWN (the est-7ps8 law, at the live key):
  // counts.live=0 is a measured answer (cold); an EMPTY counts object or a
  // counts object without the live key is NOT a zero census — it falls back
  // to the next-best evidence, never to a fabricated cold.
  assert.equal(cadence({ runs: [], total: 0, loaded: 0, counts: { running: 0, live: 0 } }), 30000,
    'measured zero: live=0 idles at 30s')
  assert.equal(cadence({ runs: [row(0, 'running', { runner_live: true })], counts: {} }), 4000,
    'UNKNOWN NOT PAINTED ZERO: counts:{} with a live row in the window falls back to the window (4000)')
  assert.equal(cadence({ runs: [row(0, 'done')], counts: { executed: 3 } }), 30000,
    'counts without live/running falls to the window too — a terminal window is honestly cold')
  // (8c) ONE LAW ON EVERY BRANCH — terminal partial: a RunBudget-capped
  // census is TERMINAL (est-3acn) and idles at 30s under the live fact, the
  // histogram, AND the window fallback (the w2N-08 vocabulary sync). The old
  // no-counts branch hot-polled this world forever (opposite law).
  assert.equal(cadence({ runs: [row(0, 'partial')], total: 1, loaded: 1,
    counts: { running: 0, partial: 1, live: 0 } }), 30000, 'live fact: terminal partial is cold')
  assert.equal(cadence({ runs: [row(0, 'partial')], total: 1, loaded: 1,
    counts: { running: 0, partial: 1 } }), 30000, 'histogram fallback: terminal partial is cold')
  assert.equal(cadence({ runs: [row(0, 'partial')], total: 1, loaded: 1 }), 30000,
    'window fallback: terminal partial is cold (was 4000-forever at the pre-fix client set)')
  // (8d) LIVE BEYOND THE FIRST PAGE: the running row sits past the shrink
  // point, so the window is terminal-only; the census probed it LIVE.
  {
    const rows = [...Array.from({ length: 120 }, (_, i) => row(i, 'done')),
      ...Array.from({ length: 5 }, (_, i) => row(120 + i, 'running', { runner_live: true }))]
    const data = await mod.runsIndexFetcher(makeServer(rows, { shrink: 100, withLive: true }).request)()
    assert.equal(data.counts.live, 5, 'fixture sanity: the census probed five live runners')
    assert.ok(data.runs.every(r => r.status === 'done'), 'fixture sanity: the window is terminal-only')
    assert.equal(cadence(data), 4000, 'FACT-BY-CENSUS: liveness outside the loaded window keeps 4s')
  }
  // (8e) EXTERNAL RESUME: an interrupted run is NOT terminal — its runner is
  // measurably dead, so the CENSUS idles at 30s. A `wait`/release in another
  // session boots a runner; the flock flips the row live and the SAME
  // predicate goes hot on the next fetch (no status whitelist involved).
  {
    const cold = { runs: [row(0, 'interrupted')], total: 1, loaded: 1,
      counts: { running: 0, interrupted: 1, live: 0 } }
    assert.equal(cadence(cold), 30000, 'interrupted with a dead runner: cold, and for the RIGHT reason now')
    const revived = { runs: [row(0, 'held')], total: 1, loaded: 1,
      counts: { running: 0, held: 1, live: 1 } }
    assert.equal(cadence(revived), 4000, 'after the external boot the liveness fact surfaces it hot')
    // The stale-histogram world the fact CORRECTS: running>0 counted but the
    // probe proves every runner dead (a mid-death snapshot) -> cold, because
    // the FACT outranks the histogram.
    assert.equal(cadence({ runs: [], total: 1, loaded: 1, counts: { running: 1, live: 0 } }), 30000,
      'live=0 outranks running=1: the fact is the truth, the histogram is a proxy')
  }
  // (8f) two-tier + purity hold for every world in this block.
  for (const d of [husk, { runs: [], counts: { live: 0 } }, { runs: [], counts: { live: 2 } },
    { runs: [row(0, 'partial')], counts: { running: 0, partial: 1, live: 0 } }]) {
    const v = cadence(d)
    assert.ok(v === 4000 || v === 30000, `no third tier, got ${v}`)
    assert.equal(cadence(d), v, 'pure on the live-fact worlds')
  }
}

console.log('ALL PASS: list refetch cadence keys the runner-liveness fact (dead husks cold, measured zero distinct from absent, external resume hot on the flip, liveness beyond the page hot, terminal partial cold on EVERY branch); histogram and window survive as honest fallbacks; two-tier only, pure')
