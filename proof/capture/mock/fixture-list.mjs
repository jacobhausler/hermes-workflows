import { LIST as GENERATED_LIST } from './payloads.mjs'
import { LIST_640_EXTRA, LIST_EXTRA, LIST_PATCH } from './extra.mjs'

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
    ...extra.runs.map(patchFixtureRow)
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
