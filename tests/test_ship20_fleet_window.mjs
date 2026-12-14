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
import { loadPlugin } from './lib/plugin_harness.mjs'

const here = dirname(fileURLToPath(import.meta.url))
const src = readFileSync(join(here, '..', 'desktop', 'plugin.js'), 'utf8')
const grab = name => {
  const i = src.indexOf(`function ${name}(`)
  assert.ok(i >= 0, name)
  let depth = 0, j = src.indexOf(') {', i) + 2
  for (; j < src.length; j++) if (src[j] === '{') depth++; else if (src[j] === '}' && --depth === 0) break
  return src.slice(i, j + 1)
}

// The census is the MODULE's export (import-with-stub harness), not a slice.
const { fleetCensus } = await loadPlugin()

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
// No census path may reach a host door — proved BEHAVIOURALLY: the module is
// loaded again over a host that throws on any touch, and the census still
// answers. (A source-text scan could only approximate this.)
{
  const refusing = await loadPlugin({ variant: 'host-refuses' })
  const refusal = refusing.fleetCensus(rows)
  assert.deepEqual(refusal, fleetCensus(rows), 'the census answers identically with a refusing host')
}
// The census also never fetches: /api calls go through ctxRest, whose default
// throws, and nothing here re-registers it.

// -- copy law: the labels are the study set (ui2 FINAL.md copy audit) ----------
// RC11 round 1 (REVISIONS item 9): the hygiene strip is DELETED, not layered,
// and the run-derived census rides the FILTER CHIPS. The chip set is the study
// row now — All/Held/Interrupted/Running/Finished, 1:1 with the list sections
// — and the superseded bucket words are audited out of the rendered pane.
const pane = src.slice(src.indexOf('function WorkflowsPane('))
for (const label of ['All', 'Held', 'Interrupted', 'Running', 'Finished'])
  assert.ok(pane.includes(label), `${label} rides the chip census row`)
for (const dead of ['Unowned', 'Window census', 'HygieneStrip', 'Live ·', 'Asks ·'])
  assert.ok(!pane.includes(dead), `'${dead}' left with the strip — no second census grammar survives`)
// REVISIONS item 17: the deck's self-disclaimers are bench copy, not product
// copy. The row's provenance tier is deleted outright — launcher attribution
// rides line 1 as an 11px '@handle' chip — so no bench word survives in the
// fleet pane. Three surfaces outside this pane still carry bench copy (the
// graph's 'No synthetic graph data implied.', the Thinking fold's '— chars',
// the budget banner's 'INERT · budget'); they are the copy sweep's own items
// (RC-17, rounds 2-4) and are deliberately not patched from this round.
for (const bench of ['REAL ENGINE', 'REAL SEED', 'HISTORICAL REPLAY', 'Read only / proposal',
  'distinct states', 'ILLUSTRATIVE', 'Illustrative', 'INERT', 'synthetic', '— chars'])
  assert.ok(!pane.includes(bench), `'${bench}' is bench provenance — deleted, not re-tiered`)
assert.ok(!/\borphan\b/i.test(pane), "'orphan' is not a category label anywhere in the pane")

console.log('ship20 fleet-census model pins: OK (2.1 fleetCensus, D17 deletion, chip-census copy audit)')
