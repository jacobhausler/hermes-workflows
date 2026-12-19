// Frame 10 (v52 close): the integrated fan grid must draw SIX 182x66 cells —
// the deck's 6x4 tile — inside the card's 18px inset, so the fixture transcript
// column that carries it has to be derived from the card's REAL chrome.
//
// The defect this pins: the fanstrip column was a bare 1202 = "1132 + 22 card
// chrome + 48 transcript pad". The open card has been 18px padding + 1px rule +
// the M4 8px inset per side (27, i.e. 54 total) since M4, so a 1202 column left
// the grid 1100 wide: six cells of 176.66px, not the deck's 182, and the fan
// grid never reached the six-track cap the sheet's own clamp names.
//
// Four numbers, and every one of them is read out of the SHIPPED bytes below:
//   six-across width  = 6 * 182 + 5 * 8      (the .wf-fan-grid track formula)
//   card chrome       = 2 * (8 + 18 + 1)     (M4 inset + .wf-dcard padding + rule)
//   transcript pad    = 2 * 24               (shell.css .fx-transcript)
//   fanstrip column   = six-across + chrome + pad
// If the sheet's cap/divisor/gutter, the card's padding/rule, the M4 inset or
// the transcript pad move, this goes red instead of silently re-starving the
// grid — and it refuses the "fix" that widens the box instead: the column must
// be exactly the sum, so the grid fits with 0px of horizontal spill.
import { readFileSync } from 'node:fs'
import { fileURLToPath } from 'node:url'
import { dirname, join } from 'node:path'

const here = dirname(fileURLToPath(import.meta.url))
const plugin = readFileSync(join(here, '..', 'desktop', 'plugin.js'), 'utf8')
const boot = readFileSync(join(here, 'fixtures', 'proof-capture', 'boot.mjs'), 'utf8')
const shell = readFileSync(join(here, 'fixtures', 'proof-capture', 'shell.css'), 'utf8')

let fails = 0
const check = (label, cond, detail = '') => {
  console.log((cond ? 'PASS ' : 'FAIL ') + label + (cond ? '' : `  [${detail}]`))
  if (!cond) fails++
}

// ---- 1. the sheet's six-track geometry (182 cap, /6, 8px gutters) -----------
const gridRule = (plugin.match(/\.wf-fan-grid \{([^}]*)\}/) || [])[1] || ''
const cap = Number((gridRule.match(/clamp\([^,]+,[^,]+,\s*(\d+)px\)/) || [])[1])
const divisor = Number((gridRule.match(/\/\s*(\d+)\)/) || [])[1])
const gutter = Number((gridRule.match(/gap:\s*(\d+)px/) || [])[1])
const sixAcross = divisor * cap + (divisor - 1) * gutter
check('sheet: six 182px tracks over five 8px gutters = 1132',
  cap === 182 && divisor === 6 && gutter === 8 && sixAcross === 1132,
  `cap=${cap} div=${divisor} gutter=${gutter} -> ${sixAcross}`)
check('sheet: the tracks hold the deck tile height (66px)',
  /\.wf-fan-cell \{[^}]*height: 66px/.test(plugin), 'wf-fan-cell height')

// ---- 2. the card the grid lives in: 18px inset + 1px rule (untouched) ------
const cardRule = (plugin.match(/\.wf-dcard \{([^}]*)\}/) || [])[1] || ''
const pad = Number((cardRule.match(/padding:\s*(\d+)px/) || [])[1])
const rule = Number((cardRule.match(/border:\s*(\d+)px/) || [])[1])
check('card: .wf-dcard keeps its 18px padding and 1px rule',
  pad === 18 && rule === 1, `padding=${pad} border=${rule}`)

// ---- 3. the M4 open-card inset (8px each side, out of its own width) -------
const openStyle = (plugin.match(/className: 'wf-dcard is-open'[^]*?style: \{([^}]*)\}/) || [])[1] || ''
const inset = Number((openStyle.match(/marginLeft:\s*'(\d+)px'/) || [])[1])
check('card: the open card keeps M4\'s 8px inset on both sides',
  inset === 8 && /marginRight:\s*'8px'/.test(openStyle) && /width:\s*'calc\(100% - 16px\)'/.test(openStyle),
  openStyle)
const chrome = 2 * (inset + pad + rule)
check('chrome: the grid starts 54px inside the column (8 + 18 + 1 per side)',
  chrome === 54, chrome)

// ---- 4. the transcript pad the fixture adds on top -------------------------
const transcriptRule = (shell.match(/\.fx-transcript \{([^}]*)\}/) || [])[1] || ''
const transcriptPad = Number((transcriptRule.match(/padding:\s*(\d+)px/) || [])[1])
check('fixture: .fx-transcript pads 24px each side', transcriptPad === 24, transcriptRule)

// ---- 5. the fixture column IS that sum (and is still derived, not typed) ---
const bootExpr = name => {
  const m = boot.match(new RegExp(`const ${name} = ([^\\n]+)`))
  return m ? m[1].split('//')[0].trim() : null
}
const resolve = (name, known) => {
  const raw = bootExpr(name)
  if (!raw) return { expr: '(missing)', value: NaN }
  let expr = raw
  for (const [k, v] of Object.entries(known)) expr = expr.split(k).join(String(v))
  if (!/^[-+*/(). 0-9]+$/.test(expr)) return { expr: raw, value: NaN }
  return { expr: raw, value: Number(new Function(`return (${expr})`)()) }
}
const six = resolve('FAN_GRID_SIX_ACROSS', {})
const ch = resolve('FAN_CARD_CHROME', {})
const col = resolve('FANSTRIP_COLUMN', { FAN_GRID_SIX_ACROSS: six.value, FAN_CARD_CHROME: ch.value })
check('fixture: FAN_GRID_SIX_ACROSS is the sheet\'s own six-track width',
  six.value === sixAcross, `${six.expr} = ${six.value} vs sheet ${sixAcross}`)
check('fixture: FAN_CARD_CHROME is the open card\'s real chrome',
  ch.value === chrome, `${ch.expr} = ${ch.value} vs plugin ${chrome}`)
check('fixture: the fanstrip column is six-across + chrome + transcript pad',
  /2 \* 24|24 \* 2/.test(col.expr) && col.value === sixAcross + chrome + 2 * transcriptPad,
  `${col.expr} = ${col.value} vs ${sixAcross + chrome + 2 * transcriptPad}`)
check('fixture: the fanstrip state uses that column (no bare 1202)',
  /q\.get\('tw'\)\) \|\| FANSTRIP_COLUMN/.test(boot) && !/\|\| 1202/.test(boot), 'fanstrip maxWidth')

// ---- 6. what the column buys, at both ends of the responsive ladder --------
check('frame 10: the column is 1234, inside the 1440 capture',
  col.value === 1234 && col.value <= 1440, col.value)
check('frame 10: 1234 - chrome - pad leaves the grid EXACTLY 1132 (six 182 tiles, no spill)',
  col.value - chrome - 2 * transcriptPad === sixAcross,
  `${col.value - chrome - 2 * transcriptPad}`)
const floorTrack = Number((gridRule.match(/clamp\((\d+)px/) || [])[1])
const narrowContent = 720 - 2 * transcriptPad - chrome
check('narrow: a 720px transcript still holds six 96px tracks (618 >= 616)',
  floorTrack === 96 && narrowContent === 618 && narrowContent >= 6 * floorTrack + (divisor - 1) * gutter,
  `content=${narrowContent} floor=${floorTrack}`)

console.log(fails ? `FAIL (${fails})` : 'PASS fan_grid_frame10_column')
process.exit(fails ? 1 : 0)
