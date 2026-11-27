#!/usr/bin/env node
// First-registered-request contract (bd_2026-11-13-s20-native-driver, s20
// first_registered_request). The native-preboot review held because the
// RENDERER'S FIRST `hermes:connection` dial ensures the backend before any
// registered hermes:api request exists, and the live /runs witness joined by
// `expected_run_id` + a rendered-text needle. Deferring the createWindow
// prewarm alone cannot recover the cold first-terminal boundary: the first
// dial IS an app-owned ensure outside any registered call.
//
// The repair (app + driver + pinned observer, one marker):
//  - app: electron/main.ts registers the gateway request path through
//    setupGatewayRequestPath(ipcMain, edge); the registration body lives in
//    electron/gateway-request-path.ts (VERBATIM move — the old inline
//    main.ts registrar regex and the boolean-spent one-shot that this file
//    used to pin are both stale app-shape checks, retired here in favor of
//    EXECUTED behavioral checks of the CURRENT law).
//  - app: electron/proof-prewarm-gate.ts exports a pending/terminal latch,
//    not a boolean spent at entry: `witnessProofFirstStatus` runs at the ONE
//    registered hermes:api entry (the first marked GET /api/status from any
//    sender becomes the single pending witness; requests arriving while it is
//    pending JOIN that attempt), and the FIRST terminal fact (a 503 rejection
//    is terminal) is retained with its route/profile binding — later calls
//    never overwrite it. `planFirstDialStatusFirst` on a marked boot chains
//    the first dial onto that pending terminal (re-entering the SAME
//    registered entry when no witness exists — never a fabricated second
//    path); once terminal, or off/empty marker, the dial is SYNCHRONOUS.
//  - app: first-reply-observer.ts exports boundedResponseIds(route, body) and
//    httpCompleted attaches a bounded `response_ids` field (max 8 ids, each
//    max 64 chars, strings only) to the http.result row of the REGISTERED
//    Runs route. Ids only — never the body, headers or tokens.
//  - driver: the seam registers the REAL gateway-request-path handlers as an
//    EXECUTED surface and drives the whole first-dial law against a HELD
//    status terminal — overlapping dials, success and cold ordering, retained
//    terminal without overwrite, marker-off/empty noninterference (capture.mjs
//    predicates seam_first_dial_*). The live route witnesses Runs through the
//    app's own scoped evidence (UI2_PROOF_HOME/ui2-first-reply.jsonl
//    http.result rows with response_ids), joined by id against the
//    independently seeded ids — the rendered needle stays only as the
//    render-effect gate for the screenshot.
//  - observer (pinned consumer): ALLOWED['http.result'] gains 'response_ids';
//    validate bounds it (list of str, len<=8, each <=64) so a fat body can
//    never smuggle itself into the ledger.
import fs from 'node:fs'
import { stripTypeScriptTypes } from 'node:module'
import path from 'node:path'
import { execFileSync } from 'node:child_process'
import test from 'node:test'
import vm from 'node:vm'
import assert from 'node:assert/strict'

const HERE = import.meta.dirname
const REPO = path.resolve(HERE, '..')
const CAP = path.join(REPO, 'tests', 'proof-harness', 'capture.mjs')
const cap = fs.readFileSync(CAP, 'utf8')
const APP_REPO = process.env.UI2_PROOF_APP_REPO || ''
const OBSERVER_REPO = process.env.UI2_PROOF_OBSERVER_REPO || ''

function appFile(rel) {
  assert.ok(APP_REPO, 'set UI2_PROOF_APP_REPO to an app checkout')
  return fs.readFileSync(path.join(APP_REPO, 'apps', 'desktop', rel), 'utf8')
}

function grabBlock(text, anchorRe) {
  const lines = String(text).split(/\r?\n/)
  const i = lines.findIndex(l => anchorRe.test(l))
  assert.ok(i >= 0, `anchor not found: ${anchorRe}`)
  let depth = 0, opened = false
  for (let j = i; j < lines.length; j++) {
    for (const ch of lines[j]) { if (ch === '{') { depth++; opened = true } else if (ch === '}') depth-- }
    if (opened && depth <= 0) return lines.slice(i, j + 1).join('\n')
  }
  assert.fail(`unbalanced block at ${anchorRe}`)
}

function grabFn(text, name) {
  const re = new RegExp(`^(async\\s+)?function\\s+${name}\\b|^export\\s+(async\\s+)?(function|const)\\s+${name}\\b`)
  const lines = String(text).split(/\r?\n/)
  const i = lines.findIndex(l => re.test(l))
  assert.ok(i >= 0, `function ${name} not found`)
  let depth = 0, opened = false
  for (let j = i; j < lines.length; j++) {
    for (const ch of lines[j]) { if (ch === '{') { depth++; opened = true } else if (ch === '}') depth-- }
    if (opened && depth <= 0) return lines.slice(i, j + 1).join('\n')
  }
  assert.fail(`unbalanced function ${name}`)
}

// One offline-seam execution shared by tests (b) and (e): the seam IS the
// executed first-dial surface, and re-running the responder+worlds twice for
// two readers would only double the cost, not the evidence.
let seamRun = null
function seamOnce() {
  if (seamRun) return seamRun
  seamRun = (async () => {
    assert.ok(APP_REPO, 'set UI2_PROOF_APP_REPO to an app checkout')
    const outDir = fs.mkdtempSync(path.join(process.env.TMPDIR || '/tmp', 'fdr-seam-'))
    const commit = execFileSync('git', ['-C', APP_REPO, 'rev-parse', 'HEAD'], { encoding: 'utf8' }).trim()
    const tree = execFileSync('git', ['-C', APP_REPO, 'rev-parse', 'HEAD^{tree}'], { encoding: 'utf8' }).trim()
    assert.equal(execFileSync('git', ['-C', APP_REPO, 'status', '--porcelain'], { encoding: 'utf8' }).trim(), '',
      'the app candidate must be committed before the seam run (identity is the commit, not the worktree)')
    const stdout = execFileSync(process.execPath, [CAP, '--offline-seam', '--app-repo', APP_REPO,
      '--expect-app-commit', commit, '--expect-app-tree', tree, '--out', outDir],
    { encoding: 'utf8', timeout: 120_000, env: { ...process.env, http_proxy: '', https_proxy: '', all_proxy: '' } })
    return JSON.parse(stdout.slice(stdout.indexOf('{')))
  })()
  return seamRun
}

// ---------------------------------------------------------------------------
// (a) the gate module EXECUTED: first-dial pending/terminal law in both worlds
// ---------------------------------------------------------------------------
test('gate module executes the first-dial status-first law', { skip: !APP_REPO }, async () => {
  const src = appFile('electron/proof-prewarm-gate.ts')
  assert.match(src, /^export function planFirstDialStatusFirst\b/m)
  assert.match(src, /^export function witnessProofFirstStatus\b/m)
  assert.match(src, /^export function createProofFirstDialLatch\b/m)
  assert.ok(!/\brequire\(|^import\s/m.test(src), 'gate must stay dependency-free: it is sliced whole')
  const code = stripTypeScriptTypes(src.replace(/^export\s+/gm, ''), { mode: 'strip' })
  const sandbox = { }
  vm.runInNewContext(code, sandbox, { timeout: 2000 })
  const { createProofFirstDialLatch, witnessProofFirstStatus, planFirstDialStatusFirst } = sandbox
  assert.ok(typeof planFirstDialStatusFirst === 'function' &&
    typeof witnessProofFirstStatus === 'function' &&
    typeof createProofFirstDialLatch === 'function')

  const MARKED = { UI2_PROOF_HOME: '/bench/home' }
  const reqA = { method: 'GET', path: '/api/status', profile: 'mara', connectionId: null }
  const reqB = { method: 'GET', path: '/api/status', profile: 'gris', connectionId: 'conn-2' }
  const deferred = () => {
    let res, rej
    const p = new Promise((r, j) => { res = r; rej = j })
    return { p, res, rej }
  }
  const mkRun = () => {
    const box = { calls: 0, hold: null }
    box.run = () => { box.calls++; box.hold = deferred(); return box.hold.p }
    return box
  }
  const ev = []
  const dial = () => { ev.push('dial'); return { tag: 'descriptor', catch() { return 'caught' } } }
  const snap = l => JSON.stringify(l.terminal && {
    outcome: l.terminal.outcome, method: l.terminal.method, route: l.terminal.route,
    profile: l.terminal.profile, connectionId: l.terminal.connectionId,
  })

  // DIAL-FIRST under the marker, with the exact production composition (the
  // registered entry wraps every call in witnessProofFirstStatus). The gate
  // re-enters the registered entry ONCE; the dial does not ensure while the
  // status is pending.
  const latch = createProofFirstDialLatch()
  const s1 = mkRun(), s2 = mkRun()
  const p1 = planFirstDialStatusFirst(MARKED, latch,
    () => witnessProofFirstStatus(MARKED, latch, reqA, s1.run), dial)
  assert.equal(s1.calls, 1, 'the dial re-entered the registered status entry exactly once')
  assert.deepEqual(ev, [], 'no ensure while the app-owned first status request is PENDING')
  assert.equal(latch.terminal, null, 'no terminal before the held response settles')
  // An overlapping dial never fabricates a second status call: it joins the
  // SAME pending witness.
  const p2 = planFirstDialStatusFirst(MARKED, latch,
    () => witnessProofFirstStatus(MARKED, latch, reqB, s2.run), dial)
  assert.equal(s2.calls, 0, 'a second overlapping dial never calls status while one is pending')
  assert.deepEqual(ev, [], 'neither dial escapes to its ensure while the witness is pending')
  // A third, INDEPENDENT registered sender also joins the same attempt —
  // promise identity, not a lookalike.
  const p3 = witnessProofFirstStatus(MARKED, latch, reqB, s2.run)
  assert.equal(s2.calls, 0, 'a registered status request arriving while pending makes NO second call')
  assert.equal(p3, latch.pending, 'every pending sender rides the ONE attempt')
  // COLD terminal: the rejection is terminal; it ORDERS both dials without
  // blocking either, and the retained fact binds the FIRST request.
  s1.hold.rej(new Error('503: connecting'))
  await Promise.all([p1, p2, p3.catch(() => undefined)])
  assert.deepEqual(ev, ['dial', 'dial'], 'the cold rejection ordered both dials, never blocked them')
  assert.equal(latch.pending, null, 'a settled witness is not pending')
  assert.equal(snap(latch), JSON.stringify({
    outcome: 'rejected', method: 'GET', route: '/api/status', profile: 'mara', connectionId: null,
  }), 'the first terminal fact is retained WITH the first request\'s route/profile binding')
  assert.match(latch.terminal.detail, /503/, 'the terminal keeps its typed detail')
  // After the terminal: passthrough everywhere — no re-witness, no overwrite,
  // no further status call, dials synchronous with values untouched.
  const frozen = snap(latch)
  const plain = witnessProofFirstStatus(MARKED, latch, reqB, () => 'sync-value')
  assert.equal(plain, 'sync-value', 'after the retained terminal, registered calls pass through unwitnessed')
  assert.equal(snap(latch), frozen, 'a later request cannot overwrite the first terminal outcome or binding')
  const r2 = planFirstDialStatusFirst(MARKED, latch, () => { s2.calls++ }, dial)
  assert.equal(r2.tag, 'descriptor')
  assert.equal(r2.catch(), 'caught', 'the returned value passes through untouched')
  assert.equal(s2.calls, 0, 'terminal means the status entry is never invoked again')
  assert.deepEqual(ev, ['dial', 'dial', 'dial'])

  // SUCCESS ordering (fresh latch): resolve instead of reject — the dial
  // still runs only after the terminal, which records outcome=resolved.
  const ev2 = []
  const dial2 = () => { ev2.push('dial'); return 'ok' }
  const latchB = createProofFirstDialLatch()
  const sb = mkRun()
  const pB = planFirstDialStatusFirst(MARKED, latchB,
    () => witnessProofFirstStatus(MARKED, latchB, reqA, sb.run), dial2)
  assert.deepEqual(ev2, [])
  sb.hold.res({ status: 'ok' })
  assert.equal(await pB, 'ok')
  assert.equal(latchB.terminal.outcome, 'resolved')
  assert.equal(latchB.terminal.detail, null, 'a resolved terminal carries no failure detail')

  // STATUS-FIRST (fresh latch): an independent registered status arrives
  // BEFORE any dial — it becomes THE witness; the dial chains onto it without
  // invoking status again; the joiner gets the same terminal.
  const ev3 = []
  const dial3 = () => { ev3.push('dial'); return 'd' }
  const latchC = createProofFirstDialLatch()
  const sc = mkRun()
  const witness = witnessProofFirstStatus(MARKED, latchC, reqA, sc.run)
  assert.equal(latchC.pending, witness, 'the independent first status request becomes the witness')
  const pC = planFirstDialStatusFirst(MARKED, latchC, () => { sc.calls++ }, dial3)
  assert.equal(sc.calls, 1, 'the dial chains onto the EXISTING pending witness — no second call')
  assert.deepEqual(ev3, [])
  sc.hold.res({ status: 'ok' })
  assert.equal(await pC, 'd')
  assert.equal(latchC.terminal.outcome, 'resolved')

  // Defensive: a registered entry that declines to witness must never block
  // boot — the dial proceeds synchronously.
  const latchD = createProofFirstDialLatch()
  const dD = planFirstDialStatusFirst(MARKED, latchD, async () => 'entry-declines', dial)
  assert.equal(dD.tag, 'descriptor', 'an entry that declines to witness must never block boot')

  // off-marker and empty-marker worlds: witness byte-transparent, dial
  // synchronous, status NEVER invoked (same law as planEagerPrewarm).
  for (const env of [{}, { UI2_PROOF_HOME: '' }]) {
    const l = createProofFirstDialLatch()
    let calls = 0
    const run = () => { calls++; return Promise.resolve('x') }
    assert.equal(witnessProofFirstStatus(env, l, reqA, () => 'direct'), 'direct',
      'off-marker witness is byte-transparent')
    assert.equal(l.pending, null)
    assert.equal(l.terminal, null)
    const d = planFirstDialStatusFirst(env, l, run, dial)
    assert.equal(d.tag, 'descriptor')
    assert.equal(calls, 0, 'no status call off-marker, ever')
  }
  // Under the marker, only GET /api/status can arm the witness — never
  // another route, never another method, never a malformed request.
  const lE = createProofFirstDialLatch()
  for (const req of [
    { method: 'GET', path: '/api/other' }, { method: 'POST', path: '/api/status' },
    { method: 'GET', path: '/api/status/extra' }, null, { method: 'GET' }, 'nope',
  ]) {
    assert.equal(witnessProofFirstStatus(MARKED, lE, req, () => 'v'), 'v',
      'non-witness requests pass through untouched')
  }
  assert.equal(lE.pending, null)
  assert.equal(lE.terminal, null)
})

// ---------------------------------------------------------------------------
// (b) the registration path: main.ts -> setupGatewayRequestPath -> the three
// registered handlers, EXECUTED by the offline seam with only boundaries
// injected. The retired check was a main.ts regex for the OLD inline
// registrar and a boolean one-shot; source shape alone never goes green here —
// every claim below is an executed fact from the seam report.
// ---------------------------------------------------------------------------
test('hermes:api delegates to the extracted wrapper; connection dials are gated by it', { skip: !APP_REPO }, async () => {
  // TRACE (structural anchor recorded for the reader, NOT the proof): at
  // this pin the registration moved verbatim out of main.ts; the seam refuses
  // (exit 4, typed preflight) when any slice anchor is gone, so a silent
  // move of the registrar fails the seam, not this two-line pin.
  const main = appFile('electron/main.ts')
  assert.match(main, /^import \{ setupGatewayRequestPath[,}]/m,
    'main.ts wires the extracted gateway request path')
  assert.match(main, /^setupGatewayRequestPath\(ipcMain, \{$/m,
    'main.ts registers it with its own ipcMain and the edge boundary object')
  const grp = appFile('electron/gateway-request-path.ts')
  assert.match(grp, /^\s*ipcMain\.handle\('hermes:api', invokeRegisteredHermesApi\)$/m,
    'the ONE registered hermes:api value is the witness wrapper function object itself ' +
    '(the seam slice hermes_api_registration_block anchors the same line and typed-refuses if it moves)')
  const wrapper = grabFn(grp, 'invokeRegisteredHermesApi')
  assert.match(wrapper, /witnessProofFirstStatus\(process\.env, proofFirstDialLatch, request, \(\) => invokeRegisteredApi\(request\)\)/,
    'the wrapper passes through the module latch into invokeRegisteredApi — no second path')
  for (const [ch, fn] of [['hermes:connection', 'hermes_connection_registration'],
    ['hermes:connection:for', 'hermes_connection_for_registration']]) {
    const block = grabBlock(grp, new RegExp(`^\\s*ipcMain\\.handle\\('${ch.replace(/[:.*+?^${}()|[\]\\]/g, '\\$&')}'`))
    assert.match(block, /proofFirstDial\(/, `the first ${ch} dial must route through the gate`)
    void fn
  }
  assert.equal((grp.match(/^const proofFirstDialLatch = createProofFirstDialLatch\(\)$/gm) || []).length, 1,
    'exactly one module-level pending/terminal latch backs the registrations')
  const gateFn = grabFn(grp, 'proofFirstDial')
  assert.match(gateFn, /invokeRegisteredHermesApi\(null, \{[^}]*method: 'GET',[^}]*path: '\/api\/status'/s,
    'the gated status call re-enters the SAME registered wrapper — not a second path, not a fake reply')
  assert.match(gateFn, /planFirstDialStatusFirst\(/)

  // PROOF: the executed seam. One registration-evaluation world per scenario,
  // the three real handlers, a held /api/status terminal, and boundaries only.
  const res = await seamOnce()
  const byId = Object.fromEntries(res.predicates.map(x => [x.id, x.pass]))
  for (const id of ['seam_registration_channels',
    'seam_first_dial_gate_orders_status_before_dial',
    'seam_first_dial_pending_witness_orders_overlapping_dials',
    'seam_first_dial_pending_status_cold_orders_dials_after_rejection',
    'seam_first_dial_terminal_retained_no_overwrite',
    'seam_first_dial_off_or_empty_marker_passthrough']) {
    assert.equal(byId[id], true, `seam predicate ${id} must pass`)
  }
  const fd = res.firstDial
  assert.ok(fd, 'firstDial facts banked in the seam report')
  // One pending witness; the join rides the same attempt; no fabrication.
  assert.equal(fd.w2.pending_during, true)
  assert.equal(fd.w2.join_identity, true, 'the independent status request JOINED the pending attempt')
  assert.equal(fd.w2.join_ok, true)
  assert.equal(fd.w2.status_wire_calls, 1, 'one held status on the wire served both dials and the joiner')
  assert.equal(fd.w2.dial_spies_during, 0, 'no dial ensured while the witness was pending')
  assert.deepEqual(fd.w2.terminal, { outcome: 'resolved', method: 'GET', route: '/api/status',
    profile: fd.w2.terminal.profile, connectionId: null })
  // Cold ordering + retained terminal (no overwrite of outcome or binding).
  assert.equal(fd.w3.status_wire_calls, 1)
  assert.equal(fd.w3.dials_settled_ok, 2, 'the rejection ordered both dials and blocked neither')
  assert.equal(fd.w3.terminal.outcome, 'rejected')
  assert.equal(fd.w3.detail_503, true)
  assert.equal(fd.w3.terminal_unchanged_after_later_status, true)
  assert.equal(fd.w3.later_dial_wire_delta, 0, 'a post-terminal dial issues no status call')
  // Marker noninterference.
  for (const w of [fd.w4, fd.w5]) {
    assert.equal(w.dial_ensure_sync, true)
    assert.equal(w.latch_untouched, true)
    assert.equal(w.starter_calls, 1, 'off the bench the createWindow kickoff still runs')
  }
})

// ---------------------------------------------------------------------------
// (c) the bounded response-ids helper EXECUTED (ids only, hard caps)
// ---------------------------------------------------------------------------
test('boundedResponseIds caps to <=8 ids of <=64 chars and never leaks the body', { skip: !APP_REPO }, () => {
  const src = appFile('electron/first-reply-observer.ts')
  assert.match(src, /^const RUNS_ROUTE = '\/api\/plugins\/hermes-workflows\/runs'$/m)
  const code = stripTypeScriptTypes(
    [grabLine(src, 'const RUNS_ROUTE ='), grabFn(src, 'boundedResponseIds')].join('\n')
      .replace(/^export\s+/gm, ''), { mode: 'strip' })
  const sandbox = {}
  vm.runInNewContext(code, sandbox, { timeout: 2000 })
  const { boundedResponseIds } = sandbox
  const RUNSS = '/api/plugins/hermes-workflows/runs'
  const mk = n => ({ runs: Array.from({ length: n }, (_, i) => ({ id: `run-${i}`, token: 'secret-token-xyz' })) })
  assert.deepEqual(boundedResponseIds('/api/status', mk(3)), undefined, 'a non-Runs route records nothing')
  // vm-realm arrays are not reference-equal to this realm's — compare by value.
  assert.equal(JSON.stringify(boundedResponseIds(RUNSS, mk(3))), JSON.stringify(['run-0', 'run-1', 'run-2']))
  assert.equal(boundedResponseIds(RUNSS, mk(10)).length, 8, 'hard cap 8 ids')
  const clipped = boundedResponseIds(RUNSS, { runs: [{ id: 'x'.repeat(200) }] })
  assert.equal(clipped[0].length, 64, 'ids clipped to 64 chars')
  assert.equal(JSON.stringify(boundedResponseIds(RUNSS, { runs: [{ id: 7 }, { id: 'ok' }, null, { id: '' }] })),
    JSON.stringify(['ok']), 'strings only; numbers, nulls, empties drop')
  assert.equal(boundedResponseIds(RUNSS, null), undefined)
  assert.equal(boundedResponseIds(RUNSS, { runs: 'nope' }), undefined)
  const out = JSON.stringify(boundedResponseIds(RUNSS, { runs: [{ id: 'a', headers: { authorization: 'Bearer z' } }] }))
  assert.ok(!/Bearer|authorization/.test(out), 'the recorded value is the id list alone')
  // and http.result really carries it: pin the attach site
  assert.match(src, /response_ids/, 'httpCompleted must attach the bounded field')
})
function grabLine(text, anchor) {
  const i = String(text).split(/\r?\n/).findIndex(l => l.startsWith(anchor))
  assert.ok(i >= 0, `line not found: ${anchor}`)
  return String(text).split(/\r?\n/)[i]
}

// ---------------------------------------------------------------------------
// (d) driver contract: seam executes the gate + connection handlers, serves
// TWO separate /runs pages, and the live witness is the app's own ledger
// ---------------------------------------------------------------------------
test('seam slices the wrapper, both connection handlers and the bounded-ids helper', () => {
  for (const name of ['invoke_registered_api', 'hermes_connection_registration',
    'hermes_connection_for_registration', 'proof_first_dial', 'bounded_response_ids',
    'first_dial_spent']) {
    assert.ok(cap.includes(`name: '${name}'`), `SEAM_APP_SLICES must carry ${name}`)
  }
  assert.ok(cap.includes('electron/gateway-request-path.ts'),
    'the seam slices the registration from the EXTRACTED module — where setupGatewayRequestPath lives')
  assert.match(cap, /__seamDial/, 'the seam world invokes the REAL hermes:connection handler as the first call')
  assert.match(cap, /__seamDialConnection/, 'and the REAL hermes:connection handler too')
  assert.match(cap, /__seamLatch/, 'and observes the real module latch, never a re-implementation')
  assert.match(cap, /mark\('dial-invoked'\)|mark\('dial-invoked'/, 'the dial double records its event for ordering')
  assert.match(cap, /status-terminal/, 'the cold status terminal fact is event-marked')
  assert.match(cap, /os\.path\.exists\(hold\)/,
    'the responder can HOLD the /api/status terminal so pending is an I/O fact, not a mocked promise')
})

test('seam serves the seed as TWO separate registered pages and the live witness reads the app ledger', () => {
  // s20-native-page-windows: the responder law is the REAL window slice
  // census[off:off+limit] — a 100-row answer is a real page (the observer
  // clips it to 8 ids), and a >100-row fixture forces the second registered
  // response. The one-proof-id-per-page fiction (seed[w:w+1]) masked exactly
  // the defect this lane repairs and must not come back.
  assert.match(cap, /ids = census\[off:off \+ lim\]/,
    'the responder serves the REAL requested window slice, at the unchanged page size')
  assert.ok(!/seed\[w:w \+ 1\]/.test(cap), 'the one-id-per-window mask is dead')
  assert.match(cap, /seam_runs_two_separate_page_responses/)
  assert.match(cap, /seam_runs_rows_carry_bounded_response_ids/)
  assert.match(cap, /seam_runs_needle_page_bindings/)
  assert.match(cap, /seam_runs_rewalk_folds/)
  assert.match(cap, /seam_first_dial_gate_orders_status_before_dial/)
  // live: the witness joins the app-owned scoped ledger, not a DOM needle
  assert.match(cap, /ui2-first-reply\.jsonl/, 'the live runs witness consumes the first-reply ledger')
  assert.match(cap, /runs_ledger_join/, 'the typed failure reason for a ledger join failure')
  assert.match(cap, /render-effect gate/, 'the needle survives only as the render-effect gate')
})

// ---------------------------------------------------------------------------
// (e) the seam ACTUALLY RUNS: real responder, real sliced handlers, ordered
// ---------------------------------------------------------------------------
test('offline-seam run: first dial gated by the registered status reply, two separate Runs responses', { skip: !APP_REPO }, async () => {
  const res = await seamOnce()
  assert.equal(res.ok, true, `seam predicates failed: ${JSON.stringify(res.predicates?.filter(x => !x.pass) ?? res)}`)
  const byId = Object.fromEntries(res.predicates.map(x => [x.id, x.pass]))
  for (const id of ['seam_first_dial_gate_orders_status_before_dial',
    'seam_first_dial_pending_witness_orders_overlapping_dials',
    'seam_first_dial_pending_status_cold_orders_dials_after_rejection',
    'seam_first_dial_terminal_retained_no_overwrite',
    'seam_first_dial_off_or_empty_marker_passthrough',
    'seam_runs_two_separate_page_responses', 'seam_runs_rows_carry_bounded_response_ids',
    'seam_runs_seeded_ids_join']) {
    assert.equal(byId[id], true, `predicate ${id} must pass`)
  }
  assert.ok(byId['seam_gate_defers_app_owned_prewarm'] !== false, 'kickoff deferral regression')
  const rj = res.seam?.runsJoin ?? res.runsJoin
  assert.ok(rj, 'runsJoin banked')
  // s20-native-page-windows: real windowed answers — the 100-row page and the
  // 1-row tail (101-row census), each app-witnessed within the 8-id observer
  // clip (predicate seam_runs_rows_carry_bounded_response_ids proves the
  // clip; here the response breadth itself, never the 1-id-per-page fiction).
  assert.equal(rj.page1_response_run_ids.length, 100, 'the first registered answer is a FULL consumer page')
  assert.equal(rj.page2_response_run_ids.length, 1, 'the second registered answer carries the census tail')
  assert.equal(rj.ledger_pages[0].length, 8, 'the 100-row page witnesses exactly the observer first-8')
})

// ---------------------------------------------------------------------------
// (f) the pinned observer accepts AND bounds the new field
// ---------------------------------------------------------------------------
test('pinned observer allows and bounds response_ids on http.result', { skip: !OBSERVER_REPO }, () => {
  const py = process.env.UI2_PROOF_PYTHON || 'python3'
  const script = `
import sys; sys.path.insert(0, ${JSON.stringify(path.join(OBSERVER_REPO, 'bench', 'observer'))})
import observer
base = dict(event='http.result', call_id='c1', ensure_generation=0, mint_ordinal=0,
            status=200, scope='unscoped', query='unscoped', served_home='/h',
            expected_served_home='/h', wire_id=1, route='/api/plugins/hermes-workflows/runs',
            channel='app_ipc')
r = dict(base); r['response_ids'] = ['a'*64] + ['b'] * 7
observer.validate(r)
for bad in ([ 'x'*65 ], ['a']*9, 'ids', ['a', 7]):
    r2 = dict(base); r2['response_ids'] = bad
    try:
        observer.validate(r2)
        raise SystemExit('unbounded response_ids accepted: %r' % (bad,))
    except observer.ObserverError:
        pass
print('observer-ok')
`
  const out = execFileSync(py, ['-I', '-B', '-c', script], { encoding: 'utf8', timeout: 60_000 })
  assert.match(out, /observer-ok/)
})
