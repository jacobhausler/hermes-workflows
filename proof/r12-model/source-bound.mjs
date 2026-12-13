#!/usr/bin/env node
// R12 O-3 source-bound trace for the two assigned RC11 frames.
import assert from 'node:assert/strict'
import { createHash } from 'node:crypto'
import { execFileSync } from 'node:child_process'
import { readFileSync } from 'node:fs'
import { dirname, join, resolve } from 'node:path'
import { fileURLToPath, pathToFileURL } from 'node:url'

const here = dirname(fileURLToPath(import.meta.url))
const defaultRoot = resolve(here, '../..')
const DEFAULT_REFERENCE_MANIFEST = '/home/hermes/.hermes/workflows/20261213-001927-rc11-r11-highs/work/verify/capture-frames-a6374953/manifest.json'
const SHA256 = bytes => createHash('sha256').update(bytes).digest('hex')
const KNOWN = v => typeof v === 'string' && v.trim() !== '' && v.trim().toLowerCase() !== 'unknown'
const git = (root, ...args) => execFileSync('git', args, { cwd: root, encoding: 'utf8' }).trim()

export function projectFixtureSummary (row, detail) {
  if (row?.status !== 'running' || row?.runner_live !== true || detail?.status !== 'running') return null
  const active = (detail.graph?.nodes || []).filter(def => def.type === 'agent' && !def.fanout
    && detail.nodes?.[def.id]?.status === 'running')
  if (active.length !== 1) return null
  const def = active[0]
  const record = detail.nodes[def.id]
  const metrics = record.metrics?.route ? { route: record.metrics.route } : {}
  const execution = { node_id: def.id, type: 'agent', metrics }
  for (const key of ['model', 'tier', 'provider']) if (KNOWN(def[key])) execution[key] = def[key].trim()
  if (!execution.metrics.route && !execution.model && !execution.tier) return null
  return execution
}

export async function inspectSource ({ repoRoot = process.env.R12_REPO_ROOT || defaultRoot,
  referenceManifest = process.env.R12_REFERENCE_MANIFEST || DEFAULT_REFERENCE_MANIFEST } = {}) {
  const root = resolve(repoRoot)
  const paths = {
    payloads: 'proof/capture/mock/payloads.mjs',
    extras: 'proof/capture/mock/extra.mjs',
    fixtureList: 'proof/capture/mock/fixture-list.mjs',
    boot: 'proof/capture/boot.mjs',
    plugin: 'desktop/plugin.js',
    api: 'dashboard/plugin_api.py',
    revisions: '../../REVISIONS.md'
  }
  const [payloads, extras, fixtureList] = await Promise.all([
    import(pathToFileURL(join(root, paths.payloads)).href),
    import(pathToFileURL(join(root, paths.extras)).href),
    import(pathToFileURL(join(root, paths.fixtureList)).href)
  ])
  const manifest = JSON.parse(readFileSync(referenceManifest, 'utf8'))
  const frame04 = manifest.frames?.find(row => row.frame === '04-gate-answering.png')
  const frame21 = manifest.frames?.find(row => row.frame === '21-motion-budget.png')
  assert.ok(frame04 && frame21, 'reference manifest contains the exact assigned frames')
  assert.deepEqual(frame04.params, { state: 'gate-answering', run: 'demo-hold', hang: '1' })
  assert.deepEqual(frame21.params, { state: 'fleet', run: 'demo-hold', open: '1', wfdebug: '1' })
  for (const row of [frame04, frame21]) {
    assert.equal(SHA256(readFileSync(row.shot)), row.shot_sha256, `${row.frame} reference image hash`)
  }

  const runs = fixtureList.composeFixtureRuns({ fleet: 'frames' })
  const modelRow = runs.find(row => row?.id === 'demo-model')
  const modelDetail = extras.DETAILS_EXTRA['demo-model']
  assert.ok(modelRow && modelDetail, 'frame 04 source has both the census row and paired detail')
  assert.equal(modelRow.status, 'running')
  assert.equal(modelRow.runner_live, true)
  assert.equal(modelRow.execution, undefined, 'the shipped fixture list omitted the known summary identity')
  assert.equal(modelRow.metrics.route, undefined)
  const liveDefs = modelDetail.graph.nodes.filter(def => def.type === 'agent' && !def.fanout
    && modelDetail.nodes?.[def.id]?.status === 'running')
  assert.deepEqual(liveDefs.map(def => def.id), ['tune'])
  const tune = liveDefs[0]
  const tuneRoute = modelDetail.nodes.tune.metrics.route
  const planRoute = modelDetail.nodes.plan.metrics.route
  assert.equal(tune.model, 'local-demo/worker-next')
  assert.deepEqual(tuneRoute, {
    model: 'openrouter/anthropic/meridian-reasoner-5-5-20261201-preview-extended-context',
    provider: 'openrouter', phase: 'live', attempt: 1
  })
  assert.deepEqual(planRoute, {
    model: 'anthropic/cedar-reviewer-5-2', provider: 'anthropic', phase: 'settled', attempt: 0
  })
  const expectedExecution = projectFixtureSummary(modelRow, modelDetail)
  assert.deepEqual(expectedExecution, {
    node_id: 'tune', type: 'agent', model: 'local-demo/worker-next',
    metrics: { route: tuneRoute }
  })

  const rawHold = payloads.DETAILS['demo-hold']
  const holdRow = runs.find(row => row?.id === 'demo-hold')
  const holdDetail = fixtureList.patchFixtureRow(rawHold)
  assert.ok(rawHold && holdRow)
  assert.equal(extras.DETAILS_EXTRA['demo-hold'], undefined)
  assert.equal(extras.NODE_PATCH['demo-hold'], undefined)
  assert.equal(holdRow.status, 'held')
  assert.equal(holdRow.runner_live, false)
  assert.equal(holdDetail.runner_live, false)
  assert.equal(holdDetail.execution, undefined)
  assert.equal(holdDetail.metrics.route, undefined)
  assert.equal(holdDetail.metrics.served_model, undefined)
  const holdDefs = holdDetail.graph.nodes
  const agents = holdDefs.filter(def => def.type === 'agent')
  const gates = holdDefs.filter(def => def.type === 'gate')
  assert.deepEqual(agents.map(def => def.id).sort(), ['archive', 'lanes', 'plan', 'summarize'])
  assert.deepEqual(gates.map(def => def.id).sort(), ['ship', 'sign'])
  const noConfiguredPin = agents.every(def => !KNOWN(def.model) && !KNOWN(def.tier))
  assert.ok(noConfiguredPin, 'every agent definition lacks a configured model/tier')
  const noObservedRoute = agents.every(def => {
    const node = holdDetail.nodes[def.id]
    return !node.metrics?.route && !KNOWN(node.metrics?.served_model) && !KNOWN(node.served_model)
  })
  assert.ok(noObservedRoute, 'every non-fan agent record lacks an observed route')
  const fan = holdDetail.nodes.lanes
  const itemResults = fan.output.all_results
  const itemRecords = Object.values(fan.item_records)
  assert.equal(itemResults.length, 6)
  assert.equal(itemRecords.length, 6)
  assert.ok(itemResults.every(item => !item.metrics?.route && !KNOWN(item.metrics?.served_model)
    && !KNOWN(item.served_model)), 'all six fan-item results lack an observed route')
  assert.ok(itemRecords.every(item => !item.metrics?.route && !KNOWN(item.metrics?.served_model)),
    'all six fan-item records lack an observed route')
  const holdSummary = projectFixtureSummary(holdRow, holdDetail)
  assert.equal(holdSummary, null, 'the held multi-node record has no single active execution summary')
  assert.ok(noConfiguredPin && noObservedRoute,
    'demo-hold is genuinely unknown in the source fixture, not merely omitted by the renderer')

  const revisionPath = resolve(root, paths.revisions)
  const revisionsText = readFileSync(revisionPath, 'utf8')
  assert.match(revisionsText, /O-3\./)
  assert.match(revisionsText, /label it as configured/)
  const sourceHashes = Object.fromEntries(Object.entries(paths).map(([name, rel]) => {
    const fullPath = resolve(root, rel)
    return [name, { path: fullPath, sha256: SHA256(readFileSync(fullPath)) }]
  }))
  return {
    kind: 'r12-o3-source-bound-probe',
    status: 'PASS',
    head: git(root, 'rev-parse', 'HEAD'),
    actual_host: false,
    reference_manifest: { path: resolve(referenceManifest), sha256: SHA256(readFileSync(referenceManifest)) },
    reference_frames: {
      '04-gate-answering.png': { shot_sha256: frame04.shot_sha256, params: frame04.params },
      '21-motion-budget.png': { shot_sha256: frame21.shot_sha256, params: frame21.params }
    },
    h3: {
      run_id: 'demo-model', list_identity_missing: true,
      active_node: tune.id, configured_model: tune.model, served_route: tuneRoute,
      earlier_settled_route: planRoute, expected_execution: expectedExecution
    },
    h11: {
      run_id: 'demo-hold', graph_agents: agents.map(def => def.id), graph_gates: gates.map(def => def.id),
      configured_pin_count: 0, observed_route_count: 0, fan_items_checked: itemResults.length,
      detail_metrics: holdDetail.metrics, source_unknown: true
    },
    source_hashes: sourceHashes
  }
}

if (process.argv[1] && pathToFileURL(resolve(process.argv[1])).href === import.meta.url) {
  const result = await inspectSource()
  process.stdout.write(JSON.stringify(result, null, 2) + '\n')
}
