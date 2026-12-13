import { LIST as GENERATED_LIST } from './payloads.mjs'
import { DETAILS_EXTRA, LIST_640_EXTRA, LIST_EXTRA, LIST_PATCH } from './extra.mjs'

const KNOWN = v => typeof v === 'string' && v.trim() !== '' && v.trim().toLowerCase() !== 'unknown'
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

export function patchFixtureRow (row) {
  const patch = row && LIST_PATCH[row.id]
  if (!patch) return row
  const out = { ...row, ...patch }
  // Gate/requester/context fields are nested records; preserve unpatched fields.
  if (patch.held_gate) out.held_gate = { ...(row.held_gate || {}), ...patch.held_gate }
  if (patch.gate) out.gate = { ...(row.gate || {}), ...patch.gate }
  return out
}

/** One census composer for boot and the lane regression: visible counts always
 * derive from these run rows; no label/count overrides are accepted. */
export function composeFixtureRuns ({ frame11Run = null, fleet = 'frames' } = {}) {
  if (!['frames', 'band640'].includes(fleet)) throw new Error(`unknown fixture fleet: ${fleet}`)
  const extra = fleet === 'band640' ? LIST_640_EXTRA : LIST_EXTRA
  return [
    ...GENERATED_LIST.runs.filter(row => row?.id !== 'demo-steer').map(patchFixtureRow),
    ...(frame11Run ? [patchFixtureRow(frame11Run)] : []),
    ...extra.runs.map(patchFixtureRow).map(row => {
      const execution = projectFixtureSummary(row, DETAILS_EXTRA[row.id])
      return execution ? { ...row, execution } : row
    })
  ]
}

export function fixtureStatusCounts (runs) {
  const counts = {}
  for (const row of runs || []) {
    if (!row || typeof row.status !== 'string') continue
    counts[row.status] = (counts[row.status] || 0) + 1
  }
  return counts
}
