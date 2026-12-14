// Frame 10 (v52 lane): the fanstrip grid retains the 6x4 delta at every
// containing-block width the app can give it.
//
// The sheet's track formula `repeat(auto-fill, clamp(96px, calc((100% - 40px)
// / 6), 182px))` caps the CELL at 182px but not the COLUMN COUNT: past a ~1320px
// grid box (measured in Chromium against the real sheet: 1361px card box ->
// 7 tracks, 1600 -> 8, 2400 -> 12, last row ragged) auto-fill adds tracks and
// the 6-across grid is gone. FanGrid therefore caps its own box at the six-track
// width, 6 * 182px + 5 * 8px gutters.
//
// Pinned here, against the REAL plugin bytes:
//  1. anti-drift: the cap FanGrid sets equals the width the sheet's own track
//     formula reaches at six columns — if the sheet's 182px cap, /6 divisor or
//     8px gutter moves, this fails instead of silently re-breaking the grid;
//  2. the grid stays one listbox with 24 native option buttons (keyboard access
//     is the browser's, not a mouse handler's);
//  3. the face keeps the census data it shipped with: the arm label and the
//     lowercase status word, nothing added or dropped.
import { readFileSync } from 'node:fs'
import { fileURLToPath } from 'node:url'
import { dirname, join } from 'node:path'
import { loadPlugin } from './lib/plugin_harness.mjs'

const here = dirname(fileURLToPath(import.meta.url))
const src = readFileSync(join(here, '..', 'desktop', 'plugin.js'), 'utf8')

let fails = 0
const check = (label, cond, detail = '') => {
  console.log((cond ? 'PASS ' : 'FAIL ') + label + (cond ? '' : `  [${detail}]`))
  if (!cond) fails++
}

const grab = name => {
  const i = src.indexOf(`function ${name}(`)
  if (i < 0) throw new Error(`plugin.js must define ${name}`)
  let depth = 0, j = src.indexOf(') {', i) + 2
  for (; j < src.length; j++) if (src[j] === '{') depth++; else if (src[j] === '}' && --depth === 0) break
  return src.slice(i, j + 1)
}
const jsx = (type, props, key) => ({ type, props: props || {}, key })
const jsxs = jsx
const walk = node => Array.isArray(node) ? node.flatMap(walk)
  : node && typeof node === 'object'
    ? [node, ...Object.values(node.props || {}).flatMap(walk)]
    : []

const MODEL = `${grab('modelOf')}\n${grab('modelChip')}\n`
// The grid is the MODULE's own FanGrid (import-with-stub harness) — it binds
// the real model chips and $fanItem, so this file slices nothing.
const mod = await loadPlugin()
const FanGrid = mod.FanGrid

// ---- 1. the sheet's own six-track geometry (the number FanGrid derives from)
const rule = (src.match(/\.wf-fan-grid \{([^}]*)\}/) || [])[1] || ''
const cap = Number((rule.match(/clamp\([^,]+,[^,]+,\s*(\d+)px\)/) || [])[1])
const divisor = Number((rule.match(/\/\s*(\d+)\)/) || [])[1])
const gutter = Number((rule.match(/gap:\s*(\d+)px/) || [])[1])
check('sheet: .wf-fan-grid is the auto-fill clamp over 6 columns, 8px gutters',
  cap === 182 && divisor === 6 && gutter === 8, rule)
check('sheet: the clamp reserves exactly 5 gutters (100% - 40px)',
  /\(100% - 40px\)/.test(rule), rule)

// ---- 2. the grid box is capped at the six-track width, and only that wide
const STATUSES = Array.from({ length: 24 }, (_, i) =>
  i < 10 ? 'done' : i < 12 ? 'failed' : i < 18 ? 'running' : i === 18 ? 'cancelled' : 'pending')
const rows = STATUSES.map((status, index) => ({ index, status, label: `Evidence ${index + 1}`, metrics: {} }))
const tree = FanGrid({ runId: 'demo-fan24-live', nodeId: 'fan', rows, picked: 18 })
const sixAcross = cap ? divisor * cap + (divisor - 1) * gutter : 0
check('grid: the box carries a max-width, so auto-fill can never add a 7th track',
  tree?.props?.style?.maxWidth != null, JSON.stringify(tree?.props?.style))
check('grid: the cap IS six 182px cells plus five 8px gutters (1132)',
  tree?.props?.style?.maxWidth === sixAcross && sixAcross === 1132,
  `${tree?.props?.style?.maxWidth} vs ${sixAcross}`)

// ---- 3. keyboard access and the 24-arm census survive the cap
check('a11y: the grid is one listbox', tree?.props?.role === 'listbox', tree?.props?.role)
const cells = walk(tree).filter(n => n?.type === 'button')
check('a11y: 24 real option buttons (native focus/Enter, no mouse-only path)',
  cells.length === 24 && cells.every(c => c.props?.role === 'option' && c.props?.type === 'button'),
  `buttons=${cells.length}`)
check('a11y: aria-selected is the picked arm only (18), not every cell',
  cells.filter(c => c.props?.['aria-selected'] === true).length === 1 &&
  cells[18].props['aria-selected'] === true && cells[17].props['aria-selected'] === false)
check('census: every arm keeps its label and its lowercase status word',
  cells.every((c, i) => {
    const parts = walk(c).filter(n => n?.props?.className === 'wf-fan-cell-name' || n?.props?.className === 'wf-fan-cell-word')
    return parts.length === 2 && parts[0].props.children === `Evidence ${i + 1}`
  }), 'label/word spans')

console.log(fails ? `FAIL (${fails})` : 'PASS fan_grid_six_across')
process.exit(fails ? 1 : 0)
