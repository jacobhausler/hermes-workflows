// est-wk7l — the pane's originator lookup must NEVER resolve through inherited
// properties of the session->profile map. A persisted session id that collides
// with an Object.prototype member (toString / constructor / __proto__) used to
// render the native function/object as the agent's name (adversary ui-probes:
// '@function toString() { [native code] }', '@[object Object]'). The label must
// be an own-property, typed-string read, and never be another row's origin.
//
// Drives the real fleetModel export (import-with-stub harness); it does not
// slice the module's source and does not re-declare the status vocabulary.
import assert from 'node:assert/strict'
import { loadPlugin } from './lib/plugin_harness.mjs'

const { fleetModel } = await loadPlugin()

const base = (id, status, session) => ({ id, status, updated: 1000, owner: session ? { session_id: session } : null })
const map = {}   // ordinary object: prototype members are reachable unless guarded

// persisted ids that collide with Object.prototype members
const runs = [
  base('r-toString', 'done', 'toString'),
  base('r-constructor', 'done', 'constructor'),
  base('r-proto', 'done', '__proto__'),
  base('r-normal', 'done', 'normal-session'),
]
const model = fleetModel(runs, map)
const originOf = id => (model.finished.find(r => r.id === id) || {}).origin
for (const [id, sid] of [['r-toString', 'toString'], ['r-constructor', 'constructor'], ['r-proto', '__proto__']]) {
  const o = originOf(id)
  assert.equal(typeof o, 'string', `${id}: origin must be a string, got ${typeof o}`)
  assert.ok(!o.includes('native code') && !o.includes('[object'),
    `${id}: origin leaks a prototype member: ${o}`)
  // the honest fallback: originLabel's law — the raw session id as a string,
  // never the prototype's value and never another row's origin.
  assert.ok(o === 'unknown' || o === sid || o === '@' + sid,
    `${id}: origin fell back dishonestly: ${o}`)
}
// the ordinary row keeps the raw id when the map holds nothing
assert.equal(originOf('r-normal'), 'normal-session')

// own-property only: a map that DOES carry the session resolves normally
const owned = { 'toString-x': 'alpha' }
const m2 = fleetModel([base('r-owned', 'done', 'toString-x')], owned)
assert.equal(m2.finished[0].origin, 'alpha')

// __proto__ assignment can never poison later rows through the lookup
const poisoned = {}
poisoned['__proto__'] = { 'evil-session': 'evil' }
const m3 = fleetModel([base('r-evil', 'done', 'evil-session')], poisoned)
assert.notEqual(m3.finished[0].origin, 'evil', 'inherited property must not resolve as an origin')

// Stamp law at the pane model: the server's `terminal` boolean wins over the
// status word in BOTH directions — a stamped false is live even when the word
// says done, and an unstamped (legacy) done still folds by the fallback word.
const stampedFalse = fleetModel([{ id: 'r-false', status: 'done', terminal: false, updated: 2 }], {})
assert.equal(stampedFalse.finished.length, 0, 'stamped terminal:false keeps the row out of finished')
const legacyDone = fleetModel([{ id: 'r-legacy', status: 'done', updated: 3 }], {})
assert.equal(legacyDone.finished.length, 1, 'unstamped legacy done still folds (fallback word)')

console.log('test_pane_origin_hardening OK')
