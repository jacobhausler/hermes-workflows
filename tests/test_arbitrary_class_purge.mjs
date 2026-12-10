// REVISIONS item 22 (RC-23): the host build does not SHIP Tailwind's
// arbitrary-value utilities. A class like `grid-cols-[minmax(0,1.2fr)]` or
// `text-[0.6875rem]` parses as a string, survives every test that only reads
// text, and silently collapses the layout on the real app — the steer ledger
// shipped as nine stacked lines for exactly this reason (live frame 11). The
// rule is therefore mechanical: no bracketed value in a className anywhere in
// the shipped plugin. Geometry lives in the ONE emitted sheet or in an inline
// style object, never in a purged class.
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { dirname, join } from 'node:path'
import { fileURLToPath } from 'node:url'

const src = readFileSync(join(dirname(fileURLToPath(import.meta.url)), '..', 'desktop', 'plugin.js'), 'utf8')

// Every className value and every box()/cn() class-list argument, quoted forms.
const sites = []
const push = (m, kind) => { if (m) sites.push({ kind, text: m }) }
const reSingle = /className:\s*'([^']*)'/g
const reDouble = /className:\s*"([^"]*)"/g
const reBox = /\b(?:box|cn)\(\s*'([^']*)'/g
const reBoxD = /\b(?:box|cn)\(\s*"([^"]*)"/g
for (const [re, kind] of [[reSingle, 'className'], [reDouble, 'className'], [reBox, 'box/cn'], [reBoxD, 'box/cn']]) {
  let m
  while ((m = re.exec(src))) push(m[1], kind)
}
assert.ok(sites.length > 40, `the scan found ${sites.length} class sites — the extractor is broken, not the plugin`)

// Bracketed arbitrary values: `[0`, `[min`, `[1.2fr]` … Any '[' inside a class
// string is arbitrary-value syntax (Tailwind's own escape hatch), so the gate
// is the bracket itself, not a digit — the class would be purged either way.
const offending = [...new Set(sites.filter(s => s.text.includes('[')).map(s => s.text))]
assert.deepEqual(offending, [],
  `arbitrary-value classes survive in className sites (the host purges them): ${offending.join(', ')}`)

// Same law for the template-literal form, where an interpolation could smuggle
// a bracket in at runtime: the LITERAL parts must be bracket-free.
const reTemplate = /className:\s*`([^`]*)`/g
let tm
const tmplOffend = []
while ((tm = reTemplate.exec(src))) {
  const literal = tm[1].replace(/\$\{[^}]*\}/g, '')
  if (literal.includes('[')) tmplOffend.push(tm[1])
}
assert.deepEqual(tmplOffend, [], `template className literals carry arbitrary values: ${tmplOffend.join(', ')}`)

// And the two shapes item 22 named, pinned by name so a re-roll cannot quietly
// bring them back with different neighbours.
assert.ok(!/text-\[/.test(src), 'no text-[…] literal sizing (item 24: four registered sizes)')
assert.ok(!/grid-cols-\[/.test(src), 'no grid-cols-[…] arbitrary tracks (item 22: the sheet owns grids)')

console.log(`ALL PASS: ${sites.length} class sites, zero arbitrary-value utilities (item 22 purge gate)`)
