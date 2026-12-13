// M3 (RC11 close-out, frame 17): the tray specimen descriptions carry no em
// dash. h17 (34601cd1) painted three U+2014s in the tray row titles —
// 'Isolated review workflow — held at the sign-off gate', 'Closed at the
// budget cap — partial', 'Observed model retry — tune pass running' — and
// REVISIONS item 14's literal acceptance ("no '—' immediately before a word")
// reads that dash as a missing value.
//
// The cure is FIXTURE COPY, never the resolver: displayTitle() keeps taking the
// description's first clause (its [.,;\n] boundary), so the specimen
// descriptions now join their two clauses with a semicolon and the derived
// title is the lead clause alone. Arbitrary user input is untouched — a
// user-authored title keeps its em dash verbatim (pinned below), which is why
// this file also refuses any dash-stripping sanitizer.
//
// What this pins:
//   COPY  — the three frame-17 specimen descriptions, exact, and the one
//           demo-model description its record/graph copies share.
//   TITLES (frame 17) — the tray collection is the same three rows in the same
//           buckets; every painted title is dash-free and exact.
//   COMPOSITION (frame 18) — the in-chat census is unmoved by a copy edit:
//           the same 12 ids in the same statuses, and the frame-18 chat
//           collection is still demo-hold / demo-model / demo-archive.
//
// Runs as an explicit fixture check beside the capture harness (like
// test_rc11_r11_highs.mjs): it imports proof-only fixture modules the release
// ZIP does not carry, so it is not a suite case. No browser, no network.
//
//   env -i HOME="$PWD" PATH=/usr/bin:/bin \
//     /opt/hermes/tools/node-26.12.1-linux-x64/bin/node \
//     proof/capture/test_rc11_frame17_copy_m3.mjs

import assert from 'node:assert/strict'
import { readFileSync, writeFileSync, mkdtempSync, rmSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join, dirname } from 'node:path'
import { fileURLToPath, pathToFileURL } from 'node:url'
import { LIST_EXTRA, LIST_PATCH, DETAILS_EXTRA } from './mock/extra.mjs'
import { composeFixtureRuns, fixtureStatusCounts } from './mock/fixture-list.mjs'

const HERE = dirname(fileURLToPath(import.meta.url))
const ROOT = join(HERE, '..', '..')
const EM_DASH = '\u2014'
const src = readFileSync(join(ROOT, 'desktop', 'plugin.js'), 'utf8')

// -- the real plugin against SDK/react/jsx stubs (test_title_resolver_l8i shape)
const stubSdk = `
const atom = v => { let x = v; return { get: () => x, set: n => { x = n } } }
export { atom }
export const atom0 = atom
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
export default { useEffect, useId, useRef, useState }
`
const stubJsx = `
export const jsx = (type, props, key) => ({ type, props: props || {}, key })
export const jsxs = jsx
export const Fragment = 'Fragment'
`
const tmp = mkdtempSync(join(tmpdir(), 'wf-m3-copy-'))
let mod
try {
  const sdkPath = join(tmp, 'sdk-stub.mjs')
  const reactPath = join(tmp, 'react-stub.mjs')
  const jsxPath = join(tmp, 'jsx-stub.mjs')
  const modPath = join(tmp, 'plugin-under-test.mjs')
  writeFileSync(sdkPath, stubSdk)
  writeFileSync(reactPath, stubReact)
  writeFileSync(jsxPath, stubJsx)
  writeFileSync(modPath, src
    .replaceAll("'@hermes/plugin-sdk'", JSON.stringify(pathToFileURL(sdkPath).href))
    .replaceAll("'react'", JSON.stringify(pathToFileURL(reactPath).href))
    .replaceAll("'react/jsx-runtime'", JSON.stringify(pathToFileURL(jsxPath).href)))
  mod = await import(pathToFileURL(modPath).href)

  const { displayTitle, RunTrayRunRow, trayScoping, trayRunningLabel } = mod
  for (const [name, fn] of [['displayTitle', displayTitle], ['RunTrayRunRow', RunTrayRunRow],
    ['trayScoping', trayScoping], ['trayRunningLabel', trayRunningLabel]]) {
    assert.equal(typeof fn, 'function', `${name} is exported`)
  }

  // The census the frames mount: the generated list (minus demo-steer) plus the
  // handwritten extras, with a finished demo-steer row standing in for the fresh
  // engine projection the browser lane generates.
  const frame11Run = { id: 'demo-steer', name: 'demo-steer', status: 'done', terminal: true,
    nodes_done: 2, nodes_skipped: 0, nodes_total: 2 }
  const census = composeFixtureRuns({ frame11Run, fleet: 'frames' })

  // -- 1. COPY: the three frame-17 specimen descriptions, exact ----------------
  // One clause boundary, a semicolon: displayTitle's documented split, so the
  // tray title is the lead clause and no em dash reaches a painted label.
  assert.equal(LIST_PATCH['demo-hold'].description, 'Isolated review workflow; held at the sign-off gate',
    'demo-hold specimen description joins its clauses with a semicolon')
  assert.equal(LIST_PATCH['demo-budge'].description, 'Closed at the budget cap; partial',
    'demo-budge specimen description joins its clauses with a semicolon')
  const modelRow = LIST_EXTRA.runs.find(r => r.id === 'demo-model')
  assert.equal(modelRow?.description, 'Observed model retry; tune pass running',
    'demo-model specimen description joins its clauses with a semicolon')
  // The record and graph copies are the SAME specimen — one description, never
  // a census that says one thing and a record that says another.
  assert.equal(DETAILS_EXTRA['demo-model'].description, modelRow.description,
    'demo-model record description matches its census row')
  assert.equal(DETAILS_EXTRA['demo-model'].graph.description, modelRow.description,
    'demo-model graph description matches its census row')
  for (const d of [LIST_PATCH['demo-hold'].description, LIST_PATCH['demo-budge'].description,
    modelRow.description]) {
    assert.ok(!d.includes(EM_DASH), `specimen description carries no em dash: ${d}`)
  }

  // -- 2. TITLES (frame 17): same three tray rows, dash-free exact titles ------
  // trayScoping() keys on owner.session_id; the collection is held + partial +
  // running (plugin.js trayCollectionModel). FOCUS is demo-hold's chat.
  const focusSid = 'chat:demo-hold-owner'
  const scoped = trayScoping(census, focusSid)
  const collection = [
    ...scoped.filter(r => r.status === 'held'),
    ...scoped.filter(r => r.status === 'partial'),
    ...scoped.filter(r => r.status === 'running')
  ]
  assert.deepEqual(collection.map(r => r.id), ['demo-hold', 'demo-budge', 'demo-model'],
    'frame 17 tray collection: the same three rows in the same buckets')
  const expectedTitles = {
    'demo-hold': 'Isolated review workflow',
    'demo-budge': 'Closed at the budget cap',
    'demo-model': 'Observed model retry'
  }
  // Painted text of one tray row, walked from the returned tree (the l8i
  // walker: named slots + children are text, primitive props are not).
  const rowTexts = n => {
    if (n == null || n === false) return []
    if (typeof n === 'string' || typeof n === 'number') return [String(n)]
    if (Array.isArray(n)) return n.flatMap(rowTexts)
    if (typeof n === 'object') {
      const p = n.props ?? {}
      return [p.children, ...Object.entries(p)
        .filter(([k, v]) => k !== 'children' && typeof v === 'object').map(([, v]) => v)]
        .flatMap(rowTexts)
    }
    return []
  }
  const nameOf = n => {
    const hit = []
    ;(function w(x) {
      if (!x || typeof x !== 'object') return
      if (Array.isArray(x)) return x.forEach(w)
      if (x.key === 'name') hit.push(x)
      const c = x.props?.children
      if (Array.isArray(c)) c.forEach(w); else if (c && typeof c === 'object') w(c)
    })(n)
    return hit.length ? hit[0].props.children : null
  }
  for (const run of collection) {
    const tree = RunTrayRunRow({ run, open: false })
    assert.equal(nameOf(tree), expectedTitles[run.id],
      `${run.id}: the tray title is the lead clause, exact`)
    const said = rowTexts(tree).join(' ')
    assert.equal(said.split(EM_DASH).length - 1, 0,
      `${run.id}: no em dash is painted anywhere in the tray row — saw ${JSON.stringify(said)}`)
  }
  // The caption the frame prints: count equals the pills, attention stated apart.
  assert.equal(trayRunningLabel(scoped).line, '2 of 3 runs need you · 1 held · 1 partial',
    'frame 17 caption composition is unchanged by the copy edit')

  // -- 3. ARBITRARY USER INPUT: the resolver never rewrites a user's dash ------
  // The cure above is fixture copy. A user-authored title keeps its em dash
  // verbatim — no sanitizer, no stripper, no 'tidy' pass on the way to a pill.
  const userTitle = 'Ship the batch — then stop'
  assert.equal(displayTitle({ id: 'r', name: 'tpl', description: userTitle }), userTitle,
    'a user description with an em dash renders verbatim (arbitrary input preserved)')
  const userRow = RunTrayRunRow({ run: { id: 'u1', name: 'tpl', description: userTitle,
    status: 'running', started: Math.floor(Date.now() / 1000) - 60 }, open: false })
  assert.equal(nameOf(userRow), userTitle, 'the tray paints the user title unchanged')
  // The clause law the fixture copy rides, stated once: the semicolon splits.
  assert.equal(displayTitle({ id: 'r', name: 'tpl', description: 'Review the PRs; file the receipts' }),
    'Review the PRs', 'the semicolon is the clause boundary the specimen copy relies on')

  // -- 4. COMPOSITION (frame 18): the in-chat census is unmoved -----------------
  // Frame 18 mounts its chat collection from boot.mjs's CHAT_STATES; a copy
  // edit must move no row, no status and no order.
  const boot = readFileSync(join(HERE, 'boot.mjs'), 'utf8')
  const chatBlock = /'inchat-expanded':\s*\[([^\]]*)\]/.exec(boot)
  assert.ok(chatBlock, 'boot.mjs declares the frame-18 in-chat collection')
  const chatIds = chatBlock[1].split(',').map(s => s.trim().replace(/^['"]|['"]$/g, '')).filter(Boolean)
  assert.deepEqual(chatIds, ['demo-hold', 'demo-model', 'demo-archive'],
    'frame 18 composition is exactly demo-hold / demo-model / demo-archive')
  for (const id of chatIds) {
    assert.ok(census.some(r => r.id === id), `frame 18 row ${id} resolves in the census`)
  }
  const byId = Object.fromEntries(census.map(r => [r.id, r]))
  assert.deepEqual(chatIds.map(id => byId[id].status), ['held', 'running', 'done'],
    'frame 18 paints one held, one running, one finished card (unchanged)')
  // The whole census, id:status in mount order — the copy edit changes nothing
  // else. (This is also the H13 count set: 12 rows, running 1, done 5.)
  assert.deepEqual(census.map(r => `${r.id}:${r.status}`), [
    'demo-scan:done', 'demo-incident:failed', 'demo-hold:held', 'demo-budge:partial',
    'demo-archive:done', 'demo-steer:done', 'demo-fan24:done', 'demo-crash:failed',
    'demo-sparse12:held', 'demo-model:running', 'demo-stale:interrupted', 'demo-nograph:done'
  ], 'census composition (ids, statuses, order) is unchanged by the copy edit')
  assert.equal(census.length, 12, '12 census rows')
  assert.deepEqual(fixtureStatusCounts(census), { done: 5, failed: 2, held: 2, partial: 1, running: 1,
    interrupted: 1 }, 'status counts unchanged')

  console.log('PASS test_rc11_frame17_copy_m3: specimen copy, frame-17 titles, user input, frame-18 composition')
} finally {
  rmSync(tmp, { recursive: true, force: true })
}
