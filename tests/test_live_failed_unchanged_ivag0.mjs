// est-ivag0 acceptance 3: the carve-out does not widen.
//
// A failed run whose runner is gone, an aborted run, and a stopping run keep
// their current presentation (failed, terminal, frozen clock). An older server
// without the new live-failed stamp (terminal absent or true) looks exactly as
// it does now. Only status=failed with terminal===false is translated.
//
// RED on main: the API-entry translation does not exist there, so the boundary
// this test pins cannot hold.
import assert from 'node:assert/strict'
import { loadPlugin } from './lib/plugin_harness.mjs'

const mod = await loadPlugin()
assert.equal(typeof mod.translateRun, 'function', 'plugin exports the API-entry translation')

const now = Date.now()
const started = new Date(now - 10 * 3600e3 - 5000).toISOString()
const updated = new Date(now - 2 * 3600e3).toISOString()
const base = {
  id: '20991222-120100-ivag0-settled',
  name: 'synthetic-settled-failed',
  lane_key: 'team/synthetic-settled-failed',
  nodes_done: 2, nodes_skipped: 0, nodes_total: 6, nodes_failed: 4,
  started, updated, runner_live: false,
  metrics: { last_activity: Math.floor((now - 7200e3) / 1000), live: 0, api_calls: 7 }
}
const detailFor = row => ({
  ...row,
  graph: { nodes: [{ id: 'bad1', type: 'agent' }, { id: 'slow1', type: 'agent' }] },
  nodes: { bad1: { status: 'failed' }, slow1: { status: 'pending' } },
  events: []
})

const shapes = [
  ['failed runner gone', { ...base, status: 'failed', terminal: true }],
  ['aborted run', { ...base, status: 'failed', terminal: true, runner_live: true, abort: true }],
  ['stopping run', { ...base, status: 'failed', terminal: true, runner_live: true, stop_request: true }],
  ['older server without the stamp', { ...base, status: 'failed' }],
  ['older server stamped terminal true', { ...base, status: 'failed', terminal: true, runner_live: true }]
]

for (const [name, raw] of shapes) {
  const out = mod.translateRun(raw)
  assert.deepEqual(out, raw, `${name}: row is left byte-identical`)
  assert.equal(out.status, 'failed', `${name}: status word stays failed`)
  assert.equal(mod.runIsTerminal(out), true, `${name}: still terminal`)
  assert.ok(!('live_failed' in out), `${name}: no live-failed marker is fabricated`)
  const detailOut = mod.translateRun(detailFor(raw))
  assert.deepEqual(detailOut, detailFor(raw), `${name}: detail is left byte-identical`)
  const fleet = mod.fleetModel([out], {})
  assert.deepEqual(fleet.interrupted.map(r => r.id), [out.id], `${name}: stays in the interrupted group`)
  assert.deepEqual(fleet.running, [], `${name}: not moved to running`)
  const pill = mod.pillModel(out)
  assert.ok(/Failed/.test(pill.collapsedLine), `${name}: status word stays Failed: ${pill.collapsedLine}`)
  assert.ok(/run 8h/.test(pill.collapsedLine), `${name}: clock stays frozen at updated-started: ${pill.collapsedLine}`)
  assert.ok(!/run 10h/.test(pill.collapsedLine), `${name}: clock does not move to now`)
  const retry = mod.retryAvailability(detailOut)
  assert.equal(retry.state, 'ineligible', `${name}: retry line still reads unavailable: ${JSON.stringify(retry)}`)
}

// Control: the one shape that IS translated is status failed + terminal false.
const live = mod.translateRun({ ...base, status: 'failed', terminal: false, runner_live: true })
assert.equal(live.status, 'running', 'control: live failed rollup is shown as running')
assert.equal(live.nodes_failed, 4, 'control: failed count survives on the translated row')

console.log('ALL PASS test_live_failed_unchanged_ivag0')
