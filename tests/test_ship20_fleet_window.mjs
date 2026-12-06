// Fleet census model pins (2.1, est-qzw4q wave 3). The window-ownership stub
// this file used to pin was DELETE-ridden (G8-081/D17: a permanent
// 'unavailable' bookkeeping string is residue, not honesty-with-a-door). The
// design row is Live/Done/Unowned/Asks — decisions first-class, counts honest.
// Laws pinned here:
//  1. fleetCensus counts ONLY what the records say — zero, not fabricated,
//     every bucket total-explained (live = running+held; done = clean; unowned
//     = no owner session; asks = held gates).
//  2. The census makes ZERO host calls: no window door is pretended at.
//  3. The deleted stub verbs are gone, not shimmed.
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { dirname, join } from 'node:path'
import { fileURLToPath } from 'node:url'

const here = dirname(fileURLToPath(import.meta.url))
const src = readFileSync(join(here, '..', 'desktop', 'plugin.js'), 'utf8')
const grab = name => {
  const i = src.indexOf(`function ${name}(`)
  assert.ok(i >= 0, name)
  let depth = 0, j = src.indexOf(') {', i) + 2
  for (; j < src.length; j++) if (src[j] === '{') depth++; else if (src[j] === '}' && --depth === 0) break
  return src.slice(i, j + 1)
}

const fleetCensus = new Function(`${grab('fleetCensus')}; return fleetCensus`)()

// -- 1. honest counts over a mixed ledger --------------------------------------
const rows = [
  { id: 'r1', status: 'running', owner: { session_id: 'S1' } },
  { id: 'h1', status: 'held', owner: { session_id: 'S1' } },
  { id: 'h2', status: 'held', owner: {} },                    // blank owner — unowned ask
  { id: 'd1', status: 'done', owner: { session_id: 'S2' } },
  { id: 'd2', status: 'done', owner: { session_id: 'S2' } },
  { id: 'f1', status: 'failed', owner: { session_id: 'S3' } },
  { id: 'c1', status: 'cancelled' },                          // no owner object at all
]
assert.deepEqual(fleetCensus(rows), { live: 3, done: 2, unowned: 2, asks: 2 },
  'Live = running+held; Done = clean only; Unowned = launches with no owner session id; Asks = unresolved decisions')
assert.deepEqual(fleetCensus([]), { live: 0, done: 0, unowned: 0, asks: 0 },
  'an empty ledger answers zero — the counts are computed, not fabricated placeholders')
assert.deepEqual(fleetCensus(null), { live: 0, done: 0, unowned: 0, asks: 0 }, 'null is a clean empty, never a throw')
assert.deepEqual(fleetCensus([null]), { live: 0, done: 0, unowned: 0, asks: 0 }, 'null rows dropped')

// -- 2/3. the deleted stub is deleted, not parked --------------------------------
assert.ok(!/windowCensusLine/.test(src), 'windowCensusLine is gone (D17)')
assert.ok(!/WINDOW_CENSUS_LABELS/.test(src), 'the unavailable-labels export is gone')
assert.ok(!/closeOwnedWindows/.test(src), 'the close verb that closed nothing is gone')
// No census path may reach a host door: the function body touches no host.
assert.ok(!/host\.|ctxRest|api\(/.test(grab('fleetCensus')),
  'the census is pure over the run index — no window door is pretended, none called')

// -- copy law: the labels are the study set (ui2 FINAL.md copy audit) ----------
// RC11: the census row moved into HygieneStrip (the pill bar renders it);
// audit from the strip so the copy law still covers what is rendered.
const pane = src.slice(src.indexOf('function HygieneStrip('))
for (const label of ['Live', 'Done', 'Unowned', 'Asks'])
  assert.ok(pane.includes(label), `${label} rides the census row`)
assert.ok(!/\borphan\b/i.test(pane), "'orphan' is not a category label anywhere in the pane")

console.log('ship20 fleet-census model pins: OK (2.1 fleetCensus, D17 deletion, copy audit)')
