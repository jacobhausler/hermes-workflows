// r5-repair lane (RC11 est-iryzk, defect B): the fan census sentence names the
// RUNNING bucket in words and joins every non-zero bucket with ONE separator.
// The shipped sentence '13/24 ended nodes ·1 cancelled ·4>, 2 failed' made the
// running count anonymous ('4>') and mixed the '·N' and ', N' joins; the
// accepted shape is the same fact, spelled:
//   '13/24 ended nodes · 1 cancelled · 4 running · 2 failed'
// Laws pinned here, against the REAL plugin module (import-with-stub harness):
//  - the fraction stays the exact ENDED census — failures, stops, cancels and
//    partials ended too, so it never reads as a success rate, and the quorum
//    'results' counter is a separate number, never folded in;
//  - 'ended' is not 'completed': each non-zero terminal bucket rides its own
//    word; pending (not ended) is not invented into the sentence;
//  - coherent spacing: after the fraction, every bucket clause joins with the
//    same ' · ' separator — no glued '·N', no stray ',';
//  - the running bucket is the WORD 'running' — the '>' shorthand is gone;
//  - w2-03: a row that carries the wire's `terminal` boolean is counted by THAT
//    fact (both directions), and a row without one falls back to the module's
//    ONE status table — a legacy payload's sentence is byte-identical.
import assert from 'node:assert/strict'
import { loadPlugin } from './lib/plugin_harness.mjs'

const { fanCounts, fanSummary, RUN_STATUS } = await loadPlugin()

let fails = 0
const check = (label, cond, detail = '') => { console.log((cond ? 'PASS ' : 'FAIL ') + label + (cond ? '' : `  [${detail}]`)); if (!cond) fails++ }

const rowsOf = spec => spec.flatMap(([n, status]) => Array.from({ length: n }, () => ({ status })))

// 0. the vocabulary is ONE ordered table (the legacy fallback the read model's
//    owner names, plus the two child-only endings).
assert.deepEqual([...RUN_STATUS.terminal], ['done', 'partial', 'failed', 'stopped'])
assert.deepEqual([...RUN_STATUS.ended], ['done', 'partial', 'failed', 'stopped', 'skipped', 'cancelled'])
assert.deepEqual([...RUN_STATUS.live], ['running', 'pending'])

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
// 6. the ratified shape is byte-identical for a legacy (unstamped) row set —
//    the exact deep-equal a downstream pin reads.
{
  const rows = [{ status: 'done' }, { status: 'failed' }, { status: 'running' }, { status: 'skipped' }, { status: 'pending' }]
  check('legacy rows: the counts object shape is unchanged',
    JSON.stringify(fanCounts(rows)) ===
      JSON.stringify({ total: 5, done: 1, failed: 1, running: 1, skipped: 1, stopped: 0, pending: 1, terminal: 3 }),
    JSON.stringify(fanCounts(rows)))
}
// 7. w2-03 stamp law on the ENDED numerator: the wire's boolean wins both ways.
{
  // a word this half cannot name, stamped ended: counts as ended, no bucket.
  const future = fanCounts([{ status: 'retiring', terminal: true }])
  check('stamped true on an unknown word still counts as ended',
    future.terminal === 1 && future.total === 1, JSON.stringify(future))
  // a word the fallback would call ended, stamped live: NOT ended, bucket kept.
  const heldOpen = fanCounts([{ status: 'done', terminal: false }])
  check('stamped false on done is not ended, its bucket word is kept',
    heldOpen.terminal === 0 && heldOpen.done === 1, JSON.stringify(heldOpen))
  // absence is not a value: no stamp falls back to the table.
  const legacyPartial = fanCounts([{ status: 'partial' }])
  check('absent stamp falls back to the module table (partial is ended)',
    legacyPartial.terminal === 1 && legacyPartial.partial === 1, JSON.stringify(legacyPartial))
  // mixed wire: one stamped live done beside one legacy failed.
  const mixed = fanSummary(fanCounts([{ status: 'done', terminal: false }, { status: 'failed' }]))
  check('mixed wire: the numerator reads the stamps, the buckets read the words',
    mixed === '1/2 ended nodes · 1 failed', mixed)
}
// 8. coherence of the shipped sentence builder: no glued count, no arrow.
{
  const s = fanSummary(fanCounts(rowsOf([[1, 'done'], [2, 'running']])))
  check('builder: spaced middots only, no arrow marker',
    !/·\d/.test(s) && !/>/.test(s), s)
}

console.log(fails ? `FAIL (${fails})` : 'PASS fan_count_sentence_r5')
process.exit(fails ? 1 : 0)
