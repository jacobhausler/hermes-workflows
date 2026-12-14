// Pin: the fleet census attribution line pluralizes its run count.
//
// The shipped line read "1 runs · counts exact · magnitudes 2 s.f. · missing —"
// on a one-row census — the same singular-noun class review33 B1 fixed in the
// tray caption. One count, one noun law: 1 run, 2 runs, 0 runs.
import assert from 'node:assert/strict'
import { loadPlugin, loadSdkStub, walk } from './lib/plugin_harness.mjs'

const mod = await loadPlugin()
const sdk = await loadSdkStub()

const row = id => ({ id, name: id, status: 'running', updated: '2026-11-24T00:00:00Z' })
const censusLine = runs => {
  sdk.queries.list = { runs, total: runs.length }
  const el = walk(mod.WorkflowsPane({ landing: true })).find(n => n?.props?.className === 'wf-fleet-match')
  assert.ok(el, 'the census attribution line renders on the landing')
  return el.props.children
}

assert.equal(censusLine([row('a')]),
  '1 run · counts exact · magnitudes 2 s.f. · missing —',
  'a one-row census says "1 run", never "1 runs"')
assert.equal(censusLine([row('a'), row('b')]),
  '2 runs · counts exact · magnitudes 2 s.f. · missing —',
  'the plural form is untouched')
assert.equal(censusLine([row('a'), row('b'), row('c')]),
  '3 runs · counts exact · magnitudes 2 s.f. · missing —')
sdk.queries.list = { runs: [], total: 0 }
console.log('ALL PASS: census attribution line pluralizes 1 run / N runs')
