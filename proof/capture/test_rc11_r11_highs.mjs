import assert from 'node:assert/strict'
import fs from 'node:fs'
import os from 'node:os'
import path from 'node:path'
import test from 'node:test'
import { fileURLToPath } from 'node:url'
import { ANSWER_REPLAY_CONTEXT, DETAILS_EXTRA } from './mock/extra.mjs'
import { composeFixtureRuns, fixtureStatusCounts } from './mock/fixture-list.mjs'
import { generateFreshDemoSteer } from './fresh-demo-steer.mjs'

const HERE = path.dirname(fileURLToPath(import.meta.url))
const REPO = path.resolve(HERE, '../..')
const tempRoot = fs.mkdtempSync(path.join(os.tmpdir(), 'rc11-r11-highs-'))

try {
  const fresh = generateFreshDemoSteer({ repoRoot: REPO, outDir: path.join(tempRoot, 'engine-proof') })
  const frameRows = composeFixtureRuns({ frame11Run: fresh.payload.run, fleet: 'frames' })
  const bandRows = composeFixtureRuns({ frame11Run: fresh.payload.run, fleet: 'band640' })

  test('RC11 R11 H2 copy is scoped to the mock pending replay and answer transport', () => {
    assert.equal(fresh.proof.actual_host, false)
    assert.match(ANSWER_REPLAY_CONTEXT, /No execution adapter is connected/)
    assert.match(ANSWER_REPLAY_CONTEXT, /mock-only replay of the pending answer state/)
    assert.match(ANSWER_REPLAY_CONTEXT, /in-process fixture holds the click/)
    assert.match(ANSWER_REPLAY_CONTEXT, /no answer network request is sent/)
  })

  test('RC11 R11 H5 uses the declared synthetic seed requester, not owner fallback', () => {
    const hold = frameRows.find(row => row.id === 'demo-hold')
    assert.equal(hold?.held_gate?.requester, 'isolated review workflow')
    assert.equal(hold?.gate?.requester, 'isolated review workflow')
  })

  test('RC11 R11 H13 640 group labels derive from its source rows without changing other frames', () => {
    const base = fixtureStatusCounts(frameRows)
    const band = fixtureStatusCounts(bandRows)
    assert.equal(frameRows.length, 12)
    assert.equal(bandRows.length, 12)
    assert.equal(base.running, 1)
    assert.equal(base.done, 5)
    assert.equal(band.running, 2)
    assert.equal(band.done, 4)
    assert.ok(!frameRows.some(row => row.id === 'demo-fan24-live'))
    assert.ok(bandRows.some(row => row.id === 'demo-fan24-live' && row.status === 'running'))
    assert.ok(!bandRows.some(row => row.id === 'demo-fan24'))
    assert.equal(DETAILS_EXTRA['demo-fan24-live'].status, 'running')
    assert.equal(DETAILS_EXTRA['demo-fan24-live'].terminal, false)
  })
} finally {
  fs.rmSync(tempRoot, { recursive: true, force: true })
}
