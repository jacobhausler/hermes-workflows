// est-ivag0 held-run UI acceptance: translate once at the API entries.
//
// A held run with running steps keeps status held (needs-you group + gate
// question) and carries the read model's nodes_running count; the desktop
// translation marks it live_held so the card, pill, rail, fleet, tray, record,
// timeline and clock advance and say "N running". A quiet held run is left
// byte-identical to main. Closing failures (lock held, no step working) stay
// Failed as on main. The global running count comes from the server's
// complete-census summary and is never patched from the rows a client loaded.
//
// RED on main: there is no held translation, Timeline never advances a held
// detail, and the count summary lives in the server (main counts the live
// failed rollup under failed).
import assert from 'node:assert/strict'
import { readFileSync, writeFileSync, mkdtempSync, rmSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { dirname, join } from 'node:path'
import { fileURLToPath, pathToFileURL } from 'node:url'
import { sdkStub, reactStub, jsxStub } from './lib/plugin_harness.mjs'

const here = dirname(fileURLToPath(import.meta.url))
const root = join(here, '..')
const scratch = mkdtempSync(join(tmpdir(), 'ivag0-held-ui-'))
let now = 1797955200000
Date.now = () => now

const textOf = node => {
  if (typeof node === 'string' || typeof node === 'number') return String(node)
  if (Array.isArray(node)) return node.map(textOf).filter(Boolean).join(' ')
  if (!node || typeof node !== 'object') return ''
  if (typeof node.type === 'function') return textOf(node.type(node.props || {}))
  if (node.type === 'PanelListRow') return textOf([node.props.title, node.props.meta])
  return textOf(node.props?.children)
}
const findEl = (node, pred) => {
  if (!node || typeof node !== 'object') return null
  if (Array.isArray(node)) { for (const x of node) { const hit = findEl(x, pred); if (hit) return hit } return null }
  if (node.props && pred(node.props)) return node.props
  return findEl(node.props?.children, pred)
}

try {
  writeFileSync(join(scratch, 'sdk.mjs'), sdkStub())
  writeFileSync(join(scratch, 'react.mjs'), reactStub())
  writeFileSync(join(scratch, 'jsx.mjs'), jsxStub())
  let source = readFileSync(join(root, 'desktop', 'plugin.js'), 'utf8')
  for (const [specifier, repl] of [
    ["'@hermes/plugin-sdk'", join(scratch, 'sdk.mjs')],
    ["'react'", join(scratch, 'react.mjs')],
    ["'react/jsx-runtime'", join(scratch, 'jsx.mjs')]
  ]) source = source.replaceAll(specifier, JSON.stringify(pathToFileURL(repl).href))
  const modPath = join(scratch, 'plugin-test.mjs')
  writeFileSync(modPath, source + '\nexport { runQuery, DirectiveBody, RecordHeader, Timeline }\n')
  const mod = await import(pathToFileURL(modPath).href)
  const sdkMod = await import(pathToFileURL(join(scratch, 'sdk.mjs')).href)
  const state = { detail: null, rows: [], counts: { held: 1, live: 1 } }
  mod.default.register({
    register() {},
    rest: async path => path.startsWith('/runs?')
      ? { runs: state.rows, total: state.rows.length, counts: state.counts }
      : path.startsWith('/runs/') ? state.detail : {}
  })
  const translate = mod.translateRun || (r => r)
  assert.equal(typeof mod.translateRun, 'function', 'plugin exports the API-entry translation')

  const started = new Date(now - 120000).toISOString()
  const updated = new Date(now - 60000).toISOString()
  assert.equal(started, new Date(now - 120000).toISOString())

  function heldFixture({ running }) {
    const gate = { id: 'ask', question: 'Ship the fixture?', options: ['ship', 'hold'], context: null }
    const row = {
      id: '20991222-151001-ivag0-held-fixture',
      name: 'synthetic-held-run',
      lane_key: 'team/synthetic-held-run',
      status: 'held', terminal: false, runner_live: running,
      nodes_done: running ? 1 : 2, nodes_skipped: 0, nodes_total: 2,
      started, updated: new Date(now - 4000).toISOString(),
      owner: { session_id: 'S-ivag0' },
      gate, held_gate: gate,
      metrics: { last_activity: Math.floor((now - 9000) / 1000), live: running ? 1 : 0 }
    }
    if (running) row.nodes_running = 1
    const detail = {
      ...row,
      graph: { nodes: [
        { id: 'ask', type: 'gate', question: 'Ship the fixture?' },
        { id: 'slow', type: 'agent' }
      ] },
      nodes: {
        ask: { status: 'pending' },
        slow: { status: running ? 'running' : 'done' }
      },
      events: [
        { event: 'run.started', ts: new Date(now - 120000).toISOString() },
        { event: 'gate.held', node: 'ask', ts: new Date(now - 110000).toISOString() },
        running
          ? { event: 'node.started', node: 'slow', ts: new Date(now - 100000).toISOString() }
          : { event: 'node.finished', node: 'slow', ts: new Date(now - 100000).toISOString() }
      ]
    }
    return { row, detail }
  }

  function failedClosingFixture({ exitReceipt }) {
    const row = {
      id: '20991222-151002-ivag0-closed-failed',
      name: 'synthetic-closed-failed',
      status: 'failed', terminal: true, runner_live: true,
      nodes_done: 1, nodes_skipped: 0, nodes_total: 2,
      started, updated: new Date(now - 4000).toISOString(),
      owner: { session_id: 'S-ivag0' },
      metrics: { last_activity: Math.floor((now - 9000) / 1000), live: 0 }
    }
    const detail = {
      ...row,
      ...(exitReceipt ? { runner_exit: { reason: 'blocked by failed bad', outcome: 'failed', at: updated } } : {}),
      graph: { nodes: [{ id: 'bad', type: 'agent' }, { id: 'slow', type: 'agent' }] },
      nodes: { bad: { status: 'failed' }, slow: { status: 'done' } },
      events: [
        { event: 'run.started', ts: new Date(now - 120000).toISOString() },
        { event: 'node.started', node: 'bad', ts: new Date(now - 110000).toISOString() },
        { event: 'node.failed', node: 'bad', error_class: 'provider_400', ts: new Date(now - 105000).toISOString() },
        { event: 'node.finished', node: 'slow', ts: new Date(now - 100000).toISOString() }
      ]
    }
    return { row, detail }
  }

  async function show(fixture) {
    state.detail = structuredClone(fixture.detail)
    state.rows = [structuredClone(fixture.row)]
    const detail = await mod.runQuery(state.detail.id).queryFn()
    const index = await mod.listQuery().queryFn()
    sdkMod.queries.run = detail
    const row = index.runs[0]
    const card = mod.DirectiveBody({ id: detail.id })
    const record = mod.RecordHeader({ detail })
    const timeline = mod.Timeline({ detail })
    const axis = findEl(timeline, p => typeof p.title === 'string' && p.title.startsWith('run wall span'))
    const tray = mod.RunTrayRunRow({ run: row, open: false, onToggleRow: () => {}, onOpenPane: () => {} })
    const fleet = mod.PaneRow({ run: row, thisChat: false })
    const dock = mod.PaneRow({ run: row, thisChat: false, widthTier: 'narrow' })
    const pill = mod.pillModel(row)
    const rail = mod.railModel([row])
    const collection = mod.collectionModel([row])
    return {
      detail, row,
      texts: {
        card: textOf(card), record: textOf(record), timeline: textOf(timeline),
        axisTitle: axis?.title || '', tray: textOf(tray),
        fleet: textOf(fleet), dock: textOf(dock),
        pill: pill.collapsedLine, rail: rail.pills[0]?.status || ''
      },
      groups: {
        attention: collection.attention.map(r => r.id),
        running: collection.running.map(r => r.id),
        failed: collection.failed.map(r => r.id)
      },
      fleetGroups: {
        held: mod.fleetModel([row], {}).held.map(r => r.id),
        running: mod.fleetModel([row], {}).running.map(r => r.id),
        interrupted: mod.fleetModel([row], {}).interrupted.map(r => r.id)
      },
      retry: mod.retryAvailability(detail)
    }
  }

  // ---- held with a running sibling: needs-you, question, count, moving clock
  const held = await show(heldFixture({ running: true }))
  assert.equal(held.row.status, 'held', 'status word stays held')
  assert.equal(held.row.live_held, true, 'translation marks the held run live')
  assert.equal(held.row.nodes_running, 1)
  assert.equal(held.detail.status, 'held')
  assert.equal(held.detail.held_gate.question, 'Ship the fixture?', 'question is kept')
  assert.deepEqual(held.groups.attention, [held.row.id], 'stays in the needs-you (attention) group')
  assert.deepEqual(held.groups.running, [], 'not moved out of needs-you')
  assert.deepEqual(held.fleetGroups.held, [held.row.id])
  for (const name of ['card', 'record', 'tray', 'fleet', 'dock', 'pill', 'rail']) {
    assert.match(held.texts[name], /1 running/i, `${name} says how many steps are running: ${held.texts[name]}`)
  }
  assert.match(held.texts.card, /Held/, 'card keeps the held word')
  assert.match(held.texts.fleet, /Ship the fixture\?/, 'fleet row keeps the question')
  assert.match(held.texts.record, /Held/i, 'record keeps the held word')
  assert.match(held.texts.timeline, /2m live/i, 'timeline clock reads live elapsed')
  assert.match(held.texts.axisTitle, /first event → now/, `timeline axis advances to now: ${held.texts.axisTitle}`)
  // Clock moves for every clock-bearing surface after +9 s.
  now += 9000
  const heldLater = await show(heldFixture({ running: true }))
  for (const name of ['card', 'record', 'timeline', 'tray', 'fleet', 'pill']) {
    assert.notEqual(held.texts[name], heldLater.texts[name], `${name} clock advances after 9 s`)
  }
  assert.match(heldLater.texts.card, /2m 9s/, 'card clock advanced to 2m 9s')
  assert.match(heldLater.texts.axisTitle, /first event → now/)
  now -= 9000

  // ---- narrow rail: the running count is its own non-yielding span, never
  // a tail the progress facts ellipsize away (real Chromium measurement in
  // the lane's screenshot evidence pins the painted pixels; this pins the
  // rendered node + shipped CSS rules that make it legible at 220-260 px).
  {
    const pillTree = mod.Pill({ run: held.row, sid: 'S1', open: false, onToggle: () => {} })
    const btn = findEl(pillTree, p => typeof p.className === 'string' && /wf-pill-btn/.test(p.className))
    const live = findEl(pillTree, p => p.className === 'wf-pill-live')
    const facts = findEl(pillTree, p => p.className === 'wf-pill-facts')
    assert.ok(btn && btn.className.includes('has-live'), 'rail pill with a live count uses the has-live arm')
    assert.ok(live, 'rail pill renders the running count in its own span')
    assert.equal(live.children, '· 1 running', 'the dedicated span carries the exact count')
    assert.ok(facts && !/running/.test(String(facts.children)), 'the count is not left in the shrinkable facts span')
    assert.ok(mod.MOTION_CSS.includes('.wf-pill-live {') && /\.wf-pill-live \{[^}]*flex: 0 0 auto;[^}]*white-space: nowrap;/.test(mod.MOTION_CSS),
      'shipped CSS pins the live count as a non-shrinking nowrap span')
    assert.ok(mod.MOTION_CSS.includes('.wf-pill-btn.has-live { gap: 3px; padding: 0 10px; }'),
      'shipped CSS gives the live-count row the narrow floor that keeps 220 px legible')
    assert.ok(/\.wf-pill-btn\.has-live \.wf-pill-word \{[^}]*flex: 0 0 auto;[^}]*white-space: nowrap;/.test(mod.MOTION_CSS),
      'the pill status word never shrinks or ellipsizes beside the non-shrinking live count')
    assert.equal(mod.MOTION_CSS.match(/[^{}]*\.wf-pill-live[^{}]*\{[^}]*display:\s*none/g), null,
      'no pill rule hides the live count at any width')
    const wide = mod.translateRun({ ...heldFixture({ running: true }).row, nodes_running: 12 })
    const wideTree = mod.Pill({ run: wide, sid: 'S2', open: false, onToggle: () => {} })
    const wideLive = findEl(wideTree, p => p.className === 'wf-pill-live')
    assert.equal(wideLive?.children, '· 12 running', 'a two-digit running count rides the non-yielding span whole')
    // Review 382: the tray and dock keep the status word (Held / Running), its
    // count and the tray's Open control legible together at every compact
    // width; a retained/compact row must never ellipsize the word or let the
    // count overlap the progress facts (real Chromium bounds in lane evidence).
    const trayHeld = findEl(mod.RunTrayRunRow({ run: held.row, open: false,
      onToggleRow: () => {}, onOpenPane: () => {} }), p => typeof p.className === 'string' && p.className.includes('wf-tray-status'))
    assert.ok(trayHeld && trayHeld.className.includes('has-live'),
      'held tray row renders the status chip with the live count arm')
    assert.ok(mod.MOTION_CSS.includes('.wf-tray-status.has-live { display: inline-flex; align-items: baseline; flex: 0 0 auto; min-width: 0; }'),
      'review 382: the held tray status chip does not shrink its Held word')
    assert.ok(/\.wf-tray-status\.has-live \.wf-tray-word \{[^}]*flex: 0 0 auto;[^}]*white-space: nowrap;/.test(mod.MOTION_CSS),
      'review 382: the tray Held/Running word keeps its full painted width')
    assert.ok(/@container \(max-width: 250px\) \{ \.wf-tray-line \{ display: grid;/.test(mod.MOTION_CSS),
      'review 382: the compact tray folds to two grid lines instead of hiding the word or overlapping the count')
    assert.ok(/\.wf-fleet-prefix-word \{[^}]*flex: 0 0 auto;/.test(mod.MOTION_CSS)
      && /\.wf-fleet-fact > \.wf-fleet-prefix \{[^}]*min-width: auto;/.test(mod.MOTION_CSS),
      'review 382: the dock prefix floors at the word+count min-content')
  }
  // A held row carrying a pending stop.request is stopped/closed by main's
  // rules even if a caller hands the translator the live count: no marker.
  {
    const stopping = mod.translateRun({ ...heldFixture({ running: true }).row, stop_request: true })
    assert.equal(stopping.live_held, undefined, 'pending stop.request suppresses the held live marker')
    assert.equal(stopping.status, 'held', 'status word stays held while stopping')
  }

  // ---- quiet held: nothing running looks as on main (no live marker, no count)
  const quiet = await show(heldFixture({ running: false }))
  assert.equal(mod.translateRun(heldFixture({ running: false }).row).live_held, undefined,
    'quiet held row is not marked live')
  assert.equal(quiet.row.live_held, undefined)
  assert.equal(quiet.row.nodes_running, undefined)
  assert.deepEqual(quiet.groups.attention, [quiet.row.id], 'quiet held stays in needs-you')
  assert.match(quiet.texts.fleet, /Ship the fixture\?/)
  for (const name of ['card', 'record', 'timeline', 'tray', 'fleet', 'dock', 'pill', 'rail']) {
    assert.doesNotMatch(quiet.texts[name], /\d+ running/i, `${name} invents no running count on quiet held: ${quiet.texts[name]}`)
  }
  assert.match(quiet.texts.axisTitle, /first → last event/, 'quiet held timeline stays frozen at last event')

  // ---- closing failures render Failed, never Running
  for (const shape of [{ exitReceipt: false }, { exitReceipt: true }]) {
    const close = await show(failedClosingFixture(shape))
    assert.equal(close.row.status, 'failed')
    assert.equal(close.row.live_held, undefined)
    assert.equal(close.row.live_failed, undefined)
    assert.deepEqual(close.groups.failed, [close.row.id])
    assert.deepEqual(close.fleetGroups.interrupted, [close.row.id])
    assert.match(close.texts.card, /Failed/, 'card renders Failed for a closing failure')
    assert.doesNotMatch(close.texts.card, /Running/)
    assert.match(close.texts.fleet, /Failed/, 'fleet row renders Failed for a closing failure')
    assert.equal(close.retry.state, 'ineligible', 'closing failed run keeps the retry line')
    assert.match(close.texts.axisTitle, /first → last event/)
  }

  // ---- global running count: server census summary, untouched by paging
  const frozen = Array.from({ length: 3000 }, (_, i) => ({ id: `done${i}`, status: 'done', terminal: true }))
  const outside = { id: 'outside-cap', status: 'failed', terminal: false, runner_live: true, nodes_failed: 1 }
  const all = [...frozen, outside]
  const serverCounts = { running: 1, done: 3000, failed: 0, live: 1 }
  let requests = 0
  const capped = await mod.runsIndexFetcher(async path => {
    requests++
    const offset = Number(new URL(path, 'http://localhost').searchParams.get('offset'))
    return { runs: all.slice(offset, offset + 100), total: all.length, counts: serverCounts }
  })()
  assert.equal(capped.counts.running, 1, 'capped census keeps the server running total')
  assert.equal(capped.counts.failed, 0)
  assert.equal(capped.counts, serverCounts, 'fetcher does not patch the server summary object')
  assert.equal(capped.loaded, 3000, 'capped fetch stays capped at its page budget')
  assert.equal(requests, 30, 'fetcher walks the full page budget')
  sdkMod.queries.list = capped
  assert.equal(textOf(mod.PaneTabTitle()), 'WORKFLOWS · 1', 'pane title shows the all-census running total')

  const first = Array.from({ length: 100 }, (_, i) => ({ id: `first${i}`, status: 'done', terminal: true }))
  const split = await mod.runsIndexFetcher(async path => path.includes('offset=0&')
    ? { runs: first, total: 101, counts: { running: 1, failed: 0, done: 100, live: 1 } }
    : { runs: [outside], total: 101, counts: { running: 0, failed: 1, done: 100, live: 1 } })()
  assert.equal(split.counts.running, 1, 'a run changing between snapshots is never double counted')

  console.log('ALL PASS test_live_held_run_ui_ivag0')
} finally {
  rmSync(scratch, { recursive: true, force: true })
}
