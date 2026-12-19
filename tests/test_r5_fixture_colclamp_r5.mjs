// RC11 r5 (fixture replay): the capture fixture's page-region clamp must reach
// the plugin root THROUGH the display:contents component holder.
//
// The r5-tray dock remount (82c2a59a) mounted the page region in
// .fx-col-main > * — a ROW flex container whose direct child is the stub-React
// holder span (stubs/react.mjs host(): display:contents, no box). The clamp
// landed on the box-less holder, so the actual flex item (the plugin root)
// kept its automatic min-content size: at 640 the record pill row carries
// min-content 930 and inflated the root to 1026, pushing the O-3
// compact/detail witnesses off-viewport (r5-o3-record-640,
// r5-o3-panel-640). The browser proof re-runs those witnesses; this file pins
// the selector so a future narrowing back to `> *` re-opens the trap in CI,
// not on the next capture lap.
import { readFileSync } from 'node:fs'
import { join, dirname } from 'node:path'
import { fileURLToPath } from 'node:url'

const here = dirname(fileURLToPath(import.meta.url))
const css = readFileSync(join(here, 'fixtures', 'proof-capture', 'shell.css'), 'utf8')
const boot = readFileSync(join(here, 'fixtures', 'proof-capture', 'boot.txt'), 'utf8')

let fails = 0
const check = (name, ok, got) => {
  if (!ok) { fails++; console.log(`FAIL ${name}${got !== undefined ? '  got: ' + got : ''}`) }
  else console.log(`ok  ${name}`)
}

// 1. the content column and the chat column stay clamped as flex items
//    (min-width:0 — the declarations the fixture already carried; if either
//    regressed, the pill row could inflate the whole page again).
for (const cls of ['.fx-page', '.fx-chat']) {
  const rule = new RegExp(`\\${cls}\\s*\\{[^}]*\\}`)
  check(`${cls} keeps min-width:0`, rule.test(css) && /min-width: *0/.test(css.match(rule)[0]), cls)
}

// 2. .fx-col-main's clamp selector list must reach past the box-less holder:
//    a selector that matches a CHILD of the direct child (the plugin root).
const clampBlock = css.match(/\/\*[^]*?\*\/\s*\.fx-col-main\s*\{[^}]*\}\s*(\.fx-col-main[^{]*)\{/)
check('the page-region clamp block exists after .fx-col-main', !!clampBlock, null)
const selectors = (clampBlock?.[1] || '').split('{')[0]
  .split(',').map(s => s.replace(/\/\*[^]*?\*\//g, '').trim()).filter(Boolean)
check('clamp reaches the layout item past the contents holder',
  selectors.some(s => /\.fx-col-main > \* > \*$/.test(s) || /\.fx-col-main > \[data-wf-holder\]/.test(s)),
  selectors.join(' | '))
check('that clamp carries min-width:0', /\.fx-col-main[^{]*\{[^}]*min-width: *0/.test(css), null)

// 3. the trap is named where the next editor will read it: the clamp comment
//    must say the holder generates no box (so nobody "simplifies" it back).
const docBlock = css.slice(0, css.indexOf('.fx-col-main'))
check('the clamp comment names the display:contents holder', /display:contents|display: contents/.test(docBlock) && /no box/.test(docBlock), null)

// 4. the mount shape this pin depends on: composerDock stays a SIBLING below
//    the page region inside fx-page (dock remount contract, SL-01).
check('boot.mjs mounts [fx-col-main, composerDock] in fx-page',
  /className: 'fx-col-main'/.test(boot) && /composerDock\(\)/.test(boot), null)

console.log(fails ? `FAIL r5_fixture_colclamp (${fails})` : 'PASS r5_fixture_colclamp')
process.exit(fails ? 1 : 0)
