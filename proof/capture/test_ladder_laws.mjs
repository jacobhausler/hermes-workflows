#!/usr/bin/env node
// Focused, browser-free teeth test for frame 20's drawer law and the driver
// path that applies it (proof/capture/ladder-laws.mjs + shoot-frames.mjs).
//
// Why it exists: the shipped ladder asserted `drawer_overlaps_canvas` (which
// the R7 wide-tier overlay violates BY DESIGN) and then looked for a button
// whose textContent was exactly 'approve' on the open page (which the shipped
// card tier never paints), so frame 20 could never pass and never proved the
// answer. These cases pin the replacement law so both regressions fail here
// before a browser is ever launched.
//
//   node proof/capture/test_ladder_laws.mjs     (exit 0 = green)
import fs from 'node:fs'
import path from 'node:path'
import { fileURLToPath } from 'node:url'
import { DRAWER_MODE, drawerTrackLaw, nearestClearPx, occludedCards } from './ladder-laws.mjs'

const HERE = path.dirname(fileURLToPath(import.meta.url))
let failures = 0
const check = (name, cond, detail = '') => {
  if (cond) { console.log(`PASS ${name}`); return }
  failures++
  console.log(`FAIL ${name}${detail ? '  ' + detail : ''}`)
}
const box = (x, y, w, h) => ({ x, y, w, h })

// ---- the law -------------------------------------------------------------
const wide = drawerTrackLaw('wide', { mode: 'overlay', track: 380, canvasReserve: 380 })
check('wide 380px overlay with a 380px canvas reserve is the shipped geometry', wide.ok, wide.reason)

const noReserve = drawerTrackLaw('wide', { mode: 'overlay', track: 380, canvasReserve: 0 })
check('wide overlay without the canvas reserve fails (round-4 a35f0932 defect)',
  !noReserve.ok && /under the panel/.test(noReserve.reason), noReserve.reason)

const drift = drawerTrackLaw('wide', { mode: 'overlay', track: 380, canvasReserve: 320 })
check('wide overlay whose reserve drifts from the track fails',
  !drift.ok && /reserve 320px/.test(drift.reason), drift.reason)

const wrongTrack = drawerTrackLaw('wide', { mode: 'overlay', track: 460, canvasReserve: 460 })
check('wide overlay at a 460px track fails R7:171-173', !wrongTrack.ok, wrongTrack.reason)

const modeSwap = drawerTrackLaw('wide', { mode: 'column', track: 460, canvasReserve: 0 })
check('wide tier in column mode fails (R7 says overlay at 900-1499)', !modeSwap.ok, modeSwap.reason)

const xwide460 = drawerTrackLaw('xwide', { mode: 'column', track: 460, canvasReserve: 0 })
check('xwide 460 column holds R7\u2019s 420 floor', xwide460.ok, xwide460.reason)
const xwide400 = drawerTrackLaw('xwide', { mode: 'column', track: 400, canvasReserve: 0 })
check('xwide 400 column fails R7\u2019s 420 floor', !xwide400.ok, xwide400.reason)
const xxwide520 = drawerTrackLaw('xxwide', { mode: 'column', track: 520, canvasReserve: 0 })
check('xxwide column is exactly 520', xxwide520.ok, xxwide520.reason)
const xxwide460 = drawerTrackLaw('xxwide', { mode: 'column', track: 460, canvasReserve: 0 })
check('xxwide column at 460 fails the >=2200 step', !xxwide460.ok, xxwide460.reason)

const stack = drawerTrackLaw('compact', { mode: 'stack', track: null, canvasReserve: 0 })
check('compact stacks the panel and paints no drawer track', stack.ok, stack.reason)
const stackWithTrack = drawerTrackLaw('narrow', { mode: 'stack', track: 380, canvasReserve: 0 })
check('a drawer track at a stack tier fails', !stackWithTrack.ok, stackWithTrack.reason)
const unknown = drawerTrackLaw('mega', { mode: 'overlay', track: 380, canvasReserve: 380 })
check('an unknown record tier fails closed', !unknown.ok, unknown.reason)

check('the tier mode map is the R7 one',
  JSON.stringify(DRAWER_MODE) === JSON.stringify({ narrow: 'stack', compact: 'stack', wide: 'overlay', xwide: 'column', xxwide: 'column' }),
  JSON.stringify(DRAWER_MODE))

// ---- occlusion (the defect the overlay must not have) --------------------
// Measured head 17c3a531 at 1440x1000: drawer x1060 w380; rightmost card
// (archive) x656 w300 -> 104px clear.
const drawer = box(1060, 116, 380, 635)
const clearCards = [
  { node: 'plan', box: box(308, 136, 300, 81) },
  { node: 'sign', box: box(538, 370, 300, 90) },
  { node: 'archive', box: box(656, 770, 300, 81) }
]
check('zero cards under the overlay drawer at the measured head geometry', occludedCards(clearCards, drawer).length === 0)
check('the nearest card sits 104px clear of the drawer', nearestClearPx(clearCards, drawer) === 104,
  String(nearestClearPx(clearCards, drawer)))

const onePixel = [...clearCards, { node: 'tune', box: box(1059, 300, 300, 60) }]
const hit = occludedCards(onePixel, drawer)
check('a card crossing the drawer edge by 1px is occlusion, not a pass',
  hit.length === 1 && hit[0].node === 'tune' && hit[0].px2 > 0, JSON.stringify(hit))
const swallowed = occludedCards([...clearCards, { node: 'summarize', box: box(1100, 200, 300, 81) }], drawer)
check('a card fully under the drawer is caught', swallowed.length === 1, JSON.stringify(swallowed))
check('no drawer means no occlusion to report', occludedCards(clearCards, null).length === 0)

// A body-level rect (DOMRect shape) must rule the same as a plain box.
const domRect = { x: 1060, y: 116, width: 380, height: 635 }
check('a DOMRect-shaped drawer rules identically',
  occludedCards([...clearCards, { node: 'tune', box: box(1059, 300, 300, 60) }], domRect).length === 1 &&
  nearestClearPx(clearCards, domRect) === 104)

// ---- driver wiring (the two regressions this lap repairs) ----------------
const driver = fs.readFileSync(path.join(HERE, 'shoot-frames.mjs'), 'utf8')
check('the retired canvas-overlap assertion is gone from the driver',
  !driver.includes('drawer_overlaps_canvas:') && !driver.includes('g.drawer_overlaps_canvas'))
check('the retired lowercase-approve selector is gone from the driver',
  !/textContent \|\| ''\)\.trim\(\) === 'approve'/.test(driver))
check('the ladder opens the sign gate from the card control', driver.includes('[data-gate-detail="sign"]'))
check('the ladder selects the announced approve option', driver.includes('[data-wf-modal="gate"] [data-gate-opt="approve"]'))
check('the ladder reads the fixture POST witness', driver.includes('backend.posts') && driver.includes("await import('./stubs/sdk.mjs')"))
check('the ladder asserts the door receipt takes focus', driver.includes("answered.receipt.target !== 'sign'"))
check('the ladder still asserts Back is visible', driver.includes("back button not visible without forced scroll"))
check('frame 20 sweeps the intermediate 1800px column too', /panelWidths: \[640, 720, 792, 1440, 1800, 2560\]/.test(driver))

if (failures) {
  console.log(`FAIL ${failures} case(s)`)
  process.exit(1)
}
console.log('PASS all ladder-law cases')
