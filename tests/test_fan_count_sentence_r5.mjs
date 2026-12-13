// r5-repair lane (RC11 est-iryzk, defect B): the fan census sentence names the
// RUNNING bucket in words and joins every non-zero bucket with ONE separator.
// The shipped sentence '13/24 ended nodes ·1 cancelled ·4>, 2 failed' made the
// running count anonymous ('4>') and mixed the '·N' and ', N' joins; the
// accepted shape is the same fact, spelled:
//   '13/24 ended nodes · 1 cancelled · 4 running · 2 failed'
// Laws pinned here, against the REAL plugin bytes:
//  - the fraction stays the exact ENDED (terminal) census — failures, stops,
//    cancels and partials ended too, so it never reads as a success rate, and
//    the quorum 'results' counter is a separate number, never folded in;
//  - 'ended' is not 'completed': each non-zero terminal bucket rides its own
//    word; pending (not ended) is not invented into the sentence;
//  - coherent spacing: after the fraction, every bucket clause joins with the
//    same ' · ' separator — no glued '·N', no stray ',';
//  - the running bucket is the WORD 'running' — the '>' shorthand is gone.
// Pure-function test over extracted plugin bytes; the FanStrip render pin
// lives in test_card_frontend_contract.mjs, and the live-header witness is the
// browser probe receipt recorded in the lane's FIX.md.
import { readFileSync } from 'node:fs'
import { fileURLToPath } from 'node:url'
import { dirname, join } from 'node:path'

const here = dirname(fileURLToPath(import.meta.url))
const src = readFileSync(join(here, '..', 'desktop', 'plugin.js'), 'utf8')
const constGrab = name => {
  const i = src.indexOf(`const ${name} =`)
  if (i < 0) throw new Error(`no const ${name}`)
  const j = src.indexOf('\n\n', i)
  return src.slice(i, j)
}
const { fanCounts, fanSummary } =
  new Function(`${constGrab('fanCounts')}\n${constGrab('fanSummary')}; return { fanCounts, fanSummary }`)()

let fails = 0
const check = (label, cond, detail = '') => { console.log((cond ? 'PASS ' : 'FAIL ') + label + (cond ? '' : `  [${detail}]`)); if (!cond) fails++ }

const rowsOf = spec => spec.flatMap(([n, status]) => Array.from({ length: n }, () => ({ status })))

// 1. the live fan24 shape (the 10-fanstrip-24 capture): 10 done, 2 failed,
//    4 running, 1 cancelled, 7 pending — terminal is 13, results is 10.
{
  const c = fanCounts(rowsOf([[10, 'done'], [2, 'failed'], [4, 'running'], [1, 'cancelled'], [7, 'pending']]))
  const s = fanSummary(c)
  check('fan24: the count sentence is exact, spelled, one separator',
    s === '13/24 ended nodes · 1 cancelled · 4 running · 2 failed', s)
  check('fan24: the running bucket reads the word running, no arrow shorthand',
    s.includes('4 running') && !s.includes('>'), s)
  check('fan24: ended (13) is the terminal census, not the results count (10)',
    s.startsWith('13/24') && !s.includes('10/24') && !s.includes('result'), s)
  check('fan24: ended is not completed — no success word, pending never invented',
    !/\bdone\b|\bsuccess|\bcomplet|pending/i.test(s), s)
  check('fan24: coherent spacing — no glued middot-digit, no comma join',
    !/·\d/.test(s) && !s.includes(', '), s)
}
// 2. every bucket that is non-zero rides its own word; zero buckets vanish.
{
  const c = fanCounts(rowsOf([[1, 'skipped'], [1, 'stopped'], [1, 'cancelled'], [1, 'partial'], [1, 'running'], [1, 'failed']]))
  const s = fanSummary(c)
  check('all-buckets: each non-zero bucket spells its own word in fixed order',
    s === '5/6 ended nodes · 1 skipped · 1 stopped · 1 cancelled · 1 partial · 1 running · 1 failed', s)
}
// 3. running-only: the fraction and the spelled running clause, nothing else.
{
  const c = fanCounts(rowsOf([[2, 'running'], [1, 'done']]))
  check('running-only: 1/3 ended nodes · 2 running',
    fanSummary(c) === '1/3 ended nodes · 2 running', fanSummary(c))
}
// 4. settled all-done fan: the sentence is the bare fraction — no separator,
//    no fabricated zero buckets.
{
  const c = fanCounts(rowsOf([[2, 'done']]))
  check('all-done: bare ended fraction adds nothing',
    fanSummary(c) === '2/2 ended nodes', fanSummary(c))
}
// 5. cancelled-only terminal census: a cancelled fan says 'ended', never
//    dresses the stop as completion.
{
  const c = fanCounts(rowsOf([[4, 'cancelled']]))
  check('cancelled-only: 4/4 ended nodes · 4 cancelled',
    fanSummary(c) === '4/4 ended nodes · 4 cancelled', fanSummary(c))
}
// 6. the shorthand is dead in the shipped bytes: nothing may re-introduce a
//    middot-glued count or an arrow running marker in this builder.
{
  const i = src.indexOf('const fanSummary =')
  const line = src.slice(i, src.indexOf('\n', i))
  check('source: the fanSummary builder joins with spaced middots only',
    !/·\$\{|·\d/.test(line) && !/>`/.test(line.replace(/=>|->/g, '')), line)
}

console.log(fails ? `FAIL (${fails})` : 'PASS fan_count_sentence_r5')
process.exit(fails ? 1 : 0)
