#!/usr/bin/env node
/**
 * motion_driver_binding — the record-page caller proven OFFLINE (carryable
 * repair of the review_motion_and_copy HOLD on lane 2daa44e4).
 *
 * The committed caller block (coverage shots 04/05 in
 * tests/proof-harness/capture.mjs) is SLICED from this repo's capture.mjs
 * without changing its bytes and evaluated in node:vm against stub fs, CDP
 * and DOM seams — the sibling test_ui2_motion.mjs precedent: plain node, no
 * app boot, no network, injected clock. Proven laws:
 *
 *  1. STAGED-BYTES BINDING: the expected <style> identity is derived from the
 *     copy at identity.plugin.staged (the bytes preflight re-hashed against
 *     the candidate and boot re-hashed after load — the bytes the app
 *     mounts), never from a fresh read of the INPUT path. Source drift after
 *     staging must NOT defeat the correct staged digest: with source bytes
 *     deliberately different from staged bytes, the caller still binds the
 *     staged emission and takes the shot, reading only the staged path.
 *  2. RECORD OWNERSHIP: the shot is gated on ONE evaluated DOM snapshot
 *     carrying BOTH the emitted sheet AND [data-graph-run] with the exact
 *     seeded run id (plugin.js GraphView stamps the id the read model served
 *     for runQuery(id)). A wrong run wearing the right stylesheet yields ZERO
 *     shots — stylesheet presence alone was the reviewed HOLD.
 *  3. EMISSION-BOUND, NEVER A LITERAL: a base-shaped emitter accepts only its
 *     own `.3.css` sheet; the digest href rides the probe as interpolated
 *     data; no `.3.css` literal and no `pluginSrc` read sit in the caller.
 *  4. UNUSABLE STAGED BYTES fail closed: no mountable PolishStyles, or bytes
 *     that fail to evaluate, die EX.preflight (4) with zero shots.
 *
 * Exit 0 = every control matched its expected exit code, shot count, read
 * paths and expression. Raw per-case lines print to stdout.
 */
import assert from 'node:assert/strict'
import * as realFs from 'node:fs'
import os from 'node:os'
import path from 'node:path'
import vm from 'node:vm'
import { createHash } from 'node:crypto'
import { fileURLToPath, pathToFileURL } from 'node:url'

const here = path.dirname(fileURLToPath(import.meta.url))
const capturePath = path.join(here, 'proof-harness', 'capture.mjs')
const captureSrc = realFs.readFileSync(capturePath, 'utf8')
const cap = await import(pathToFileURL(capturePath).href)
assert.ok(typeof cap.emittedRecordStyle === 'function'
  && typeof cap.recordStyleProbe === 'function'
  && typeof cap.recordPageProbe === 'function',
  'capture.mjs must export the record-page lookup trio')
// The caller's die codes come from capture.mjs's own EX map — pin the numbers.
assert.match(captureSrc, /const EX = \{ usage: 2, notImplemented: 3, preflight: 4, boot: 5, api: 6, capture: 7, teardown: 8 \}/)
const EX_CODES = { preflight: 4, api: 6 }

// -- the committed caller block, sliced WITHOUT changing its bytes -------------
const sTok = 'await trustedClick(cdp, deepest);'
const eTok = "'05-coverage-record-page.png')) });"
const sIdx = captureSrc.indexOf(sTok)
assert.ok(sIdx > 0, 'caller start marker present exactly once')
assert.equal(captureSrc.indexOf(sTok, sIdx + 1), -1, 'caller start marker unique')
let start = captureSrc.lastIndexOf('\n', sIdx) + 1
const eIdx = captureSrc.indexOf(eTok, sIdx)
assert.ok(eIdx > sIdx, 'caller end marker after start')
const end = captureSrc.indexOf('\n', eIdx + eTok.length) + 1
const caller = captureSrc.slice(start, end)
assert.ok(caller.includes('identity.plugin.staged'),
  'the COMMITTED caller reads the staged copy — not a re-read of the input path')
assert.ok(!caller.includes('pluginSrc'),
  'the COMMITTED caller never names the input-path variable')
assert.ok(caller.includes('recordPageProbe('),
  'the COMMITTED caller gates the shot on the joined record-page probe')
assert.ok(!caller.includes('hermes-workflows.3.css'),
  'the COMMITTED caller carries no baked copy of the retired hand-bumped stylesheet literal')
const callerSha = createHash('sha256').update(caller).digest('hex')

// -- fixtures (synthetic page sides; plugin bytes are the real candidate) -----
const tmp = realFs.mkdtempSync(path.join(os.tmpdir(), 'wf-rec-bind-'))
const pluginBytes = realFs.readFileSync(path.join(here, '..', 'desktop', 'plugin.js'), 'utf8')
const SEED_ID = '20990101-100000-covr'          // seed_fixture.py --start 0 --prefix covr
const SEED_NAME = 'covr-000'
const WRONG_ID = '20990101-999999-covr'
const baseShaped = "export function PolishStyles() { return { type: 'style', props: { 'data-plugin': 'hermes-workflows', 'data-href': 'hermes-workflows.3.css' } } }\n"
const noEmit = 'export const x = 1\n'
const unparsable = 'const A = 1; const A = 2;\nexport {}\n'
const liveAttrs = await cap.emittedRecordStyle(pluginBytes)   // derived, never a literal
assert.deepEqual(liveAttrs, { 'data-plugin': 'hermes-workflows', 'data-href': liveAttrs['data-href'] })
assert.match(String(liveAttrs['data-href']), /^hermes-workflows\.\d+\.css$/)
// Drift fixture: change one media-query token in the SOURCE copy so its
// emission re-versions — the staged copy keeps the digest the page carries.
const driftBytes = pluginBytes.replaceAll('prefers-reduced-motion', 'prefers-reduced-motionz')
const driftAttrs = await cap.emittedRecordStyle(driftBytes)
assert.notEqual(driftAttrs['data-href'], liveAttrs['data-href'], 'drift fixture must re-version the emission')
const staleAttrs = { 'data-plugin': 'hermes-workflows', 'data-href': 'hermes-workflows.3.css' }
const foreignAttrs = { 'data-plugin': 'someone-else', 'data-href': liveAttrs['data-href'] }

// -- offline DOM/IPC seam ------------------------------------------------------
function stubDom(styleEls, recEls) {
  return {
    querySelectorAll: sel => {
      if (sel === 'style') return styleEls.map(a => ({ getAttribute: k => a[k] ?? null }))
      if (sel === '[data-graph-run]') return recEls.map(id => ({ getAttribute: k => k === 'data-graph-run' ? id : null }))
      throw new Error(`unpinned DOM seam selector: ${sel}`)
    },
  }
}

async function exercise(name, { staged, source, styleEls, recEls = [] }) {
  const stagedPath = path.join(tmp, 'dplugins', 'hermes-workflows', 'plugin.js')
  const sourcePath = path.join(tmp, 'candidate-src', 'plugin.js')
  realFs.mkdirSync(path.dirname(stagedPath), { recursive: true })
  realFs.mkdirSync(path.dirname(sourcePath), { recursive: true })
  realFs.writeFileSync(stagedPath, staged)
  realFs.writeFileSync(sourcePath, source)
  const reads = [], evls = [], shots = [], clicks = []
  let clock = 0
  const document = stubDom(styleEls, recEls)
  const ctx = {
    fs: { readFileSync: (p, enc) => { reads.push(p); return realFs.readFileSync(p, enc) } },
    cdp: { evl: async expr => { evls.push(expr); return vm.runInNewContext(expr, { document }) } },
    identity: { plugin: { staged: stagedPath, candidate: sourcePath } },
    seeded: { ids: [SEED_ID], names: [SEED_NAME] },
    deepest: SEED_NAME,
    A: { outDir: path.join(tmp, 'out') },
    shots,
    trustedClick: async (_c, target) => { clicks.push(target) },
    sleep: async () => { clock += 400 },
    Date: { now: () => clock },
    EX: { ...EX_CODES },
    die: (code, msg) => { throw Object.assign(new Error(msg), { code }) },
    shoot: async (_c, _out, filename) => ({ filename, bytes: 1 }),
    emittedRecordStyle: cap.emittedRecordStyle,
    recordStyleProbe: cap.recordStyleProbe,
    recordPageProbe: cap.recordPageProbe,
  }
  let caught
  try { await vm.runInNewContext(`(async () => {\n${caller}\n})()`, ctx, { filename: 'committed-caller.mjs' }) }
  catch (e) { caught = e }
  const rec = { name, code: caught?.code ?? 0, message: caught?.message ?? null,
                clicks, shots: shots.map(s => s.filename ?? s), reads,
                evaluations: evls.length, expression: evls[0] ?? null }
  return { rec, evls }
}

const cases = []
function check(name, cond, detail) {
  cases.push([name, !!cond, detail])
  console.log(`${cond ? 'ok  ' : 'FAIL'} ${name}${detail && !cond ? ` — ${detail}` : ''}`)
}

// 1. staged = candidate emission, seeded record open: one shot, staged-only read.
{
  const { rec, evls } = await exercise('staged-correct-seeded-run', {
    staged: pluginBytes, source: pluginBytes, styleEls: [liveAttrs], recEls: [SEED_ID] })
  check('correct staged + seeded run takes the shot (code 0)', rec.code === 0 && rec.shots.length === 1 && rec.shots[0] === '05-coverage-record-page.png', JSON.stringify(rec))
  check('the shot follows exactly one click on the deepest row', JSON.stringify(rec.clicks) === JSON.stringify([SEED_NAME]))
  check('only the STAGED path is read — the input path is never re-read', rec.reads.length === 1 && rec.reads[0].endsWith(path.join('dplugins', 'hermes-workflows', 'plugin.js')), JSON.stringify(rec.reads))
  check('first poll is the probe over the STAGED emission and seed id', evls[0] === cap.recordPageProbe(liveAttrs, SEED_ID), String(evls[0]).slice(0, 160))
  check('the probe carries no hand-bumped literal', !evls[0].includes('hermes-workflows.3.css'))
}
// 2. PRESERVED RED (repaired): source drift must not defeat the correct staged digest.
{
  const { rec } = await exercise('source-drift-after-staging', {
    staged: pluginBytes, source: driftBytes, styleEls: [liveAttrs], recEls: [SEED_ID] })
  check('source drift keeps the correct staged digest (shot taken, code 0)', rec.code === 0 && rec.shots.length === 1, JSON.stringify(rec))
  check('drift case never reads the source path', rec.reads.length === 1 && rec.reads[0] !== path.join(tmp, 'candidate-src', 'plugin.js'), JSON.stringify(rec.reads))
}
// 3. PRESERVED RED (repaired): wrong run with the right sheet → zero shots.
{
  const { rec } = await exercise('wrong-run-right-sheet', {
    staged: pluginBytes, source: pluginBytes, styleEls: [liveAttrs], recEls: [WRONG_ID] })
  check('wrong run wearing the right sheet takes ZERO shots (code 6)', rec.code === EX_CODES.api && rec.shots.length === 0, JSON.stringify({ ...rec, message: String(rec.message).slice(0, 120) }))
  check('the refusal names both bindings', /seeded record page/.test(rec.message) && /data-graph-run/.test(rec.message), String(rec.message))
  check('a never-matching poll is bounded (50 evaluations, no wall clock)', rec.evaluations === 50, String(rec.evaluations))
}
// 4. Sheet-side reds preserved: stale, absent, foreign-owner and mixed pages.
{
  const stale = await exercise('stale-sheet', { staged: pluginBytes, source: pluginBytes, styleEls: [staleAttrs], recEls: [SEED_ID] })
  check('stale .3.css sheet is rejected (code 6, no shot)', stale.rec.code === EX_CODES.api && stale.rec.shots.length === 0, JSON.stringify(stale.rec))
  const absent = await exercise('absent-sheet', { staged: pluginBytes, source: pluginBytes, styleEls: [], recEls: [SEED_ID] })
  check('absent sheet is rejected (code 6, no shot)', absent.rec.code === EX_CODES.api && absent.rec.shots.length === 0)
  const foreign = await exercise('foreign-owner-sheet', { staged: pluginBytes, source: pluginBytes, styleEls: [foreignAttrs], recEls: [SEED_ID] })
  check('foreign owner with the right href is rejected', foreign.rec.code === EX_CODES.api && foreign.rec.shots.length === 0)
  const recless = await exercise('no-record-stamp', { staged: pluginBytes, source: pluginBytes, styleEls: [liveAttrs], recEls: [] })
  check('right sheet with NO opened record stamp is rejected', recless.rec.code === EX_CODES.api && recless.rec.shots.length === 0)
  const mixed = await exercise('mixed-page-actual-wins', { staged: pluginBytes, source: pluginBytes, styleEls: [foreignAttrs, staleAttrs, liveAttrs], recEls: [SEED_ID] })
  check('mixed stale+foreign+real page shoots only via the emission', mixed.rec.code === 0 && mixed.rec.shots.length === 1)
}
// 5. Emission-bound, never a literal: a base-shaped emitter binds `.3.css`.
{
  const hit = await exercise('base-shaped-tracks-own-emission', {
    staged: baseShaped, source: pluginBytes, styleEls: [staleAttrs], recEls: [SEED_ID] })
  check('base-shaped emitter accepts only its own .3.css sheet (shot)', hit.rec.code === 0 && hit.rec.shots.length === 1, JSON.stringify({ code: hit.rec.code, shots: hit.rec.shots }))
  check('base-shaped probe interpolates the emitted .3.css as data', hit.evls[0] === cap.recordPageProbe(staleAttrs, SEED_ID))
  const miss = await exercise('base-shaped-rejects-digest', {
    staged: baseShaped, source: pluginBytes, styleEls: [liveAttrs], recEls: [SEED_ID] })
  check('base-shaped emitter rejects the digest sheet', miss.rec.code === EX_CODES.api && miss.rec.shots.length === 0)
}
// 6. Fail-closed preflights on unusable staged bytes.
{
  const noEmitCase = await exercise('no-emit-staged', {
    staged: noEmit, source: pluginBytes, styleEls: [liveAttrs], recEls: [SEED_ID] })
  check('staged bytes with no mountable PolishStyles die preflight (4)', noEmitCase.rec.code === EX_CODES.preflight && /no mountable PolishStyles/.test(noEmitCase.rec.message) && noEmitCase.rec.shots.length === 0, String(noEmitCase.rec.message))
  const broken = await exercise('unparsable-staged', {
    staged: unparsable, source: pluginBytes, styleEls: [liveAttrs], recEls: [SEED_ID] })
  check('unparsable staged bytes die preflight (4)', broken.rec.code === EX_CODES.preflight && /failed to evaluate/.test(broken.rec.message) && broken.rec.shots.length === 0, String(broken.rec.message))
}

realFs.rmSync(tmp, { recursive: true, force: true })
const failed = cases.filter(([, pass]) => !pass)
console.log(`caller sha256 ${callerSha} (${caller.split('\n').length - 1} lines sliced) — ${cases.length - failed.length}/${cases.length} controls passed`)
if (failed.length) { console.error('FAILURES: ' + failed.map(([n]) => n).join('; ')); process.exit(1) }
console.log('ALL PASS — motion record binding: staged-bytes CSS identity, exact seed id before the shot')
