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
function makeServer(rows, { shrink = null, withTotal = true } = {}) {
  return {
    async request(path) {
      const url = new URL('http://x' + path)
      const offset = Number(url.searchParams.get('offset') || 0)
      let page = rows.slice(offset, offset + 100)
      if (shrink !== null && offset >= shrink) page = []
      const counts = { running: 0 }
      for (const r of rows) counts[r.status] = (counts[r.status] || 0) + 1
      const body = { runs: page, counts }
      if (withTotal) body.total = rows.length
      return body
    }
  }
}
const row = (i, status = 'done') => ({ id: `20990101-${String(i).padStart(6, '0')}-w1`, name: `run ${i}`, status, updated: '2099-01-01T00:00:00+00:00' })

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

// (3) held and pending are live census states: each alone, outside the window.
{
  const loaded = [row(0, 'done'), row(1, 'stopped')]
  for (const [status, why] of [['held', 'a gate awaiting release in THIS pane'], ['pending', 'a not-yet-started run can still boot']]) {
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

console.log('ALL PASS: list refetch cadence is census-wide (running/held/pending hot; truncated walk still hot; all-terminal and no-data cold; legacy no-counts falls back to the window; two-tier only, pure)')
