// M3 (RC11 close-out, frame 18): the third in-chat specimen title carries no
// em dash, and the expanded-card 8px inset is the registered LAW, not drift.
//
// Two frame-18 leftovers were open after close-52 (REVIEW §16):
//   (a) the third in-chat card title still read 'Nightly archive pass —
//       finished'. The card title is displayTitle(detail), i.e. the
//       description's first clause, so the dash is painted INSIDE the title
//       and duplicates the status channel with the glyph every other surface
//       uses for an absent value (spec 18:43 '. the em-dash = absent value').
//       Cure = fixture copy, the same one frame 17 took (M3): join the two
//       clauses with a semicolon, displayTitle's own [.,;\n] boundary. The
//       resolver is NOT touched — arbitrary user text keeps its dash verbatim.
//   (b) 'card x292 vs x284' is NOT a violation. The expanded card is inset
//       8px on EACH side relative to the collapsed cards of the same column
//       (plugin.js M4, spec 18:74 'x308 vs x300'), out of its own width, so
//       the column never overflows. This test pins those plugin bytes so no
//       later pass "fixes" the law by flattening the inset.
//
// Runs as an explicit fixture check beside the capture harness: it imports
// proof-only fixture modules the release ZIP does not carry. No browser, no
// network.
//
//   env -i HOME="$PWD" PATH=/usr/bin:/bin \
//     /opt/hermes/tools/node-26.12.1-linux-x64/bin/node \
//     proof/capture/test_rc11_frame18_title_m3.mjs

import assert from 'node:assert/strict'
import { readFileSync, writeFileSync, mkdtempSync, rmSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join, dirname } from 'node:path'
import { fileURLToPath, pathToFileURL } from 'node:url'
import { LIST_PATCH, DETAILS_EXTRA } from './mock/extra.mjs'
import { patchFixtureRow, composeFixtureRuns } from './mock/fixture-list.mjs'
import { DETAILS as GEN_DETAILS } from './mock/payloads.mjs'

const HERE = dirname(fileURLToPath(import.meta.url))
const ROOT = join(HERE, '..', '..')
const EM_DASH = '\u2014'
const src = readFileSync(join(ROOT, 'desktop', 'plugin.js'), 'utf8')

// -- the real plugin against SDK/react/jsx stubs (same harness as the M3 frame-17 pin)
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
const tmp = mkdtempSync(join(tmpdir(), 'wf-m3-f18-'))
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
  assert.equal(typeof mod.displayTitle, 'function', 'displayTitle is exported')

  // -- 1. COPY: the frame-18 specimen description, exact ----------------------
  assert.equal(LIST_PATCH['demo-archive'].description, 'Nightly archive pass; finished',
    'demo-archive specimen description joins its clauses with a semicolon')
  assert.ok(!LIST_PATCH['demo-archive'].description.includes(EM_DASH),
    'demo-archive specimen description carries no em dash')

  // -- 2. BOTH PAINT ROUTES: census row and run detail say the same thing -----
  // boot.mjs composes the census from composeFixtureRuns() and the details from
  // patchFixtureRow(GEN_DETAILS) overlaid with DETAILS_EXTRA — one description
  // reaches the card title and the rail row, never two.
  const detailFor = id => ({ ...patchFixtureRow(GEN_DETAILS[id]), ...(DETAILS_EXTRA[id] || {}) })
  const frame11Run = { id: 'demo-steer', name: 'demo-steer', status: 'done', terminal: true,
    nodes_done: 2, nodes_skipped: 0, nodes_total: 2 }
  const census = composeFixtureRuns({ frame11Run, fleet: 'frames' })
  const row = census.find(r => r.id === 'demo-archive')
  assert.ok(row, 'demo-archive is in the frame-18 census')
  const detail = detailFor('demo-archive')
  assert.equal(detail.description, row.description,
    'the demo-archive detail is patched from the same specimen copy as its census row')

  // -- 3. TITLES (frame 18): every in-chat card title is dash-free -----------
  // boot.mjs CHAT_STATES['inchat-expanded'] is the frame's three cards; the card
  // title is displayTitle(detail) (plugin.js DirectiveBody), the rail row the
  // same resolver over the census row.
  const boot = readFileSync(join(HERE, 'boot.mjs'), 'utf8')
  const chatBlock = /'inchat-expanded':\s*\[([^\]]*)\]/.exec(boot)
  assert.ok(chatBlock, 'boot.mjs declares the frame-18 in-chat collection')
  const chatIds = chatBlock[1].split(',').map(s => s.trim().replace(/^['"]|['"]$/g, '')).filter(Boolean)
  assert.deepEqual(chatIds, ['demo-hold', 'demo-model', 'demo-archive'],
    'frame 18 composition is exactly demo-hold / demo-model / demo-archive')
  const titles = {}
  for (const id of chatIds) {
    titles[id] = mod.displayTitle(detailFor(id))
    assert.ok(!titles[id].includes(EM_DASH),
      `${id}: the in-card title carries no em dash — saw ${JSON.stringify(titles[id])}`)
  }
  assert.equal(titles['demo-archive'], 'Nightly archive pass',
    'the third card title is the lead clause alone')
  assert.equal(titles['demo-hold'], 'Isolated review workflow', 'card 1 title unchanged')
  assert.equal(titles['demo-model'], 'Observed model retry', 'card 2 title unchanged')

  // -- 4. NO USER-COPY CHANGE: the resolver still renders arbitrary input -----
  const userTitle = 'Ship the batch — then stop'
  assert.equal(mod.displayTitle({ id: 'r', name: 'tpl', description: userTitle }), userTitle,
    'a user description with an em dash renders verbatim (the cure is fixture copy, never a sanitizer)')
  assert.equal(mod.displayTitle({ id: 'r', name: 'tpl', description: 'Review the PRs; file the receipts' }),
    'Review the PRs', 'the semicolon is the clause boundary the specimen copy relies on')

  // -- 5. THE INSET IS LAW: x292 vs x284 stays, pinned in the plugin bytes ----
  // spec 18:74 — 'the expanded card is inset 8px relative to the collapsed
  // column (x308 vs x300)'. The open branch owns the inset; the collapsed
  // branch does not (else the column would walk left on every expand).
  const openBranch = (src.match(/className: 'wf-dcard is-open'[^]*?style: \{([^}]*)\}/) || [])[1] || ''
  assert.match(openBranch, /marginLeft: '8px'/, 'M4: the expanded card insets 8px on the left')
  assert.match(openBranch, /marginRight: '8px'/, 'M4: the expanded card insets 8px on the right')
  assert.match(openBranch, /width: 'calc\(100% - 16px\)'/, 'M4: the 16px total comes out of the card width')
  assert.equal((src.match(/marginLeft: '8px', marginRight: '8px', width: 'calc\(100% - 16px\)'/g) || []).length, 1,
    'the M4 inset has exactly one site in the plugin (no copy drifted in elsewhere)')
  const collapsedBranch = (src.match(/className: 'wf-dcard', children: \[[^]*?\n    \] \}\)/) || [])[0] || ''
  assert.ok(!/marginLeft/.test(collapsedBranch),
    'the collapsed card branch carries no margin: the column edge is the reference')

  console.log('PASS test_rc11_frame18_title_m3: specimen copy, both paint routes, frame-18 titles, user input, M4 inset law')
} finally {
  rmSync(tmp, { recursive: true, force: true })
}
