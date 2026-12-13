// Frame 20's selected-node drawer law (REVISIONS item 7 / R7:169-177).
//
// The wide tier's drawer is a 380px RIGHT OVERLAY on the canvas plate, not a
// column taken out of it: the plate is full-bleed and the panel paints over its
// empty right band behind a hairline. "The drawer sits inside the canvas box"
// is therefore the SHIPPED law — the defect an overlay can have is OCCLUSION,
// and the record cures it by reserving the drawer's exact width inside the
// canvas so GraphView packs every band inside the visible plane.
//
// These predicates live here rather than inline in the driver so a focused
// test can pin their teeth without a browser: a reserve that drifts from the
// track, or one card painted under the panel, must fail.
export const DRAWER_TRACK = Object.freeze({ wide: 380, xwide: 420, xxwide: 520 })
export const DRAWER_MODE = Object.freeze({
  narrow: 'stack', compact: 'stack', wide: 'overlay', xwide: 'column', xxwide: 'column'
})

const rect = b => ('w' in b ? { x: b.x, y: b.y, w: b.w, h: b.h } : { x: b.x, y: b.y, w: b.width, h: b.height })

export function overlapArea (a, b) {
  const p = rect(a), q = rect(b)
  const w = Math.min(p.x + p.w, q.x + q.w) - Math.max(p.x, q.x)
  const h = Math.min(p.y + p.h, q.y + q.h) - Math.max(p.y, q.y)
  return Math.max(0, w) * Math.max(0, h)
}

export function occludedCards (cards, drawer) {
  if (!drawer || !Array.isArray(cards)) return []
  return cards
    .map(c => ({ node: c.node, px2: Math.round(overlapArea(c.box, drawer)) }))
    .filter(o => o.px2 > 0)
}

export function nearestClearPx (cards, drawer) {
  if (!drawer || !Array.isArray(cards) || !cards.length) return null
  const q = rect(drawer)
  let best = null
  for (const c of cards) {
    const p = rect(c.box)
    const clear = Math.round(q.x - (p.x + p.w))
    if (best === null || clear < best) best = clear
  }
  return best
}

// tier + measured drawer -> the one ruling for that width. `track` is the
// painted drawer width (null when the tier stacks the panel under the canvas).
export function drawerTrackLaw (tier, { mode, track, canvasReserve }) {
  const want = DRAWER_MODE[tier]
  if (!want) return { ok: false, reason: `unknown record tier ${tier}` }
  if (mode !== want) return { ok: false, reason: `${tier} drawer mode is ${mode}, expected ${want} (R7:169-177)` }
  if (want === 'stack') {
    return track === null || track === undefined
      ? { ok: true, reason: `${tier} stacks the panel; no drawer track` }
      : { ok: false, reason: `${tier} paints a ${track}px drawer track, expected a stacked panel` }
  }
  if (want === 'overlay') {
    if (!(Math.abs(track - DRAWER_TRACK.wide) <= 1)) {
      return { ok: false, reason: `overlay track is ${track}px, expected R7's ${DRAWER_TRACK.wide}px (R7:171-173)` }
    }
    if (!(Math.abs(canvasReserve - track) <= 1)) {
      return { ok: false, reason: `canvas reserve ${canvasReserve}px != overlay track ${track}px — a card can be painted under the panel` }
    }
    return { ok: true, reason: `overlay ${track}px, canvas reserve ${canvasReserve}px` }
  }
  if (tier === 'xwide') {
    // R7's 420 is the shipped floor. This head measures 460 for a recorded
    // reason (plugin.js:4692-4694 — the steer ledger's evidence track clips at
    // 420), so the law holds the FLOOR and the exact >=2200 step, never a
    // number the product does not paint.
    return typeof track === 'number' && track >= DRAWER_TRACK.xwide
      ? { ok: true, reason: `xwide column ${track}px (R7 floor ${DRAWER_TRACK.xwide}px)` }
      : { ok: false, reason: `xwide column ${track}px is under R7's ${DRAWER_TRACK.xwide}px floor` }
  }
  return track === DRAWER_TRACK.xxwide
    ? { ok: true, reason: `xxwide column ${track}px (R7 >=2200 step)` }
    : { ok: false, reason: `xxwide column ${track}px, expected ${DRAWER_TRACK.xxwide}px (R7 >=2200 step)` }
}
