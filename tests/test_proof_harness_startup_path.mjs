#!/usr/bin/env node
// Proof-route contract for the app-owned eager prewarm (bd_2026-11-13-s20-
// native-driver). The s20 review held native-first because the REAL createWindow
// path starts the backend BEFORE registered IPC answers the first request:
//   apps/desktop/electron/main.ts
//     const startup = defaultRoute ? connectDesktopProfileRoute(defaultRoute)
//                                  : startHermes()
// runs at window construction, while the hermes:api / hermes:connection
// handlers register later. On the proof bench that app-owned ensure (outside
// any registered call) answers the app's own first GET /api/status — the cold
// first-terminal boundary is erased before the request exists, and no
// driver-side ordering can recover it (the kickoff lives in the app).
//
// The repair (both lanes, one marker):
//  - app: electron/proof-prewarm-gate.ts exports planEagerPrewarm(env,
//    startEager): defers (returns null, never invokes the starter) when
//    env.UI2_PROOF_HOME is set, and otherwise SYNCHRONOUSLY calls and returns
//    startEager() — normal startup behavior preserved byte-for-byte;
//    createWindow routes the kickoff through the gate.
//  - driver: the live capture route refuses an implicit home (no ~/.hermes
//    fallback for the copy-in of spawn-ledger/auth/config: fail closed with
//    reason=proof_home_unset), and the electron boot env always carries
//    UI2_PROOF_HOME so the gate can never see an unset marker on the bench.
//
// Proven here WITHOUT boot (Electron may not launch in this lane):
//  (a) the gate module EXECUTED: marker set -> deferred, starter not invoked,
//      null returned; marker unset -> starter invoked exactly once, its value
//      returned unchanged (and .catch wiring stays alive because the value is
//      a promise); empty-string marker -> deferred (Boolean('') falsy would
//      silently un-gate the bench — the gate must defer on SET-OR-EMPTY? No:
//      an env var present-but-empty is an UNSET home on the driver route —
//      pin which law the gate implements, do not leave it to reader memory);
//  (b) the copy-in block of capture.mjs is sliced VERBATIM and executed with
//      substituted I/O (a tiny fs/env double): unset UI2_PROOF_HOME must die
//      reason=proof_home_unset BEFORE a single copyFileSync; set home must
//      copy exactly the listed files from that home and record
//      discovery_copied — a real fs-free replay of the production block;
//  (c) version-only acceptance is gone on the proof route: capture.mjs must
//      require the REAL CLI contract (a --version banner alone is refused:
//      the driver binds to the real `hermes gateway ensure --help` LEAF the
//      proof route drives — --json lives on that leaf, not on the group
//      page — and the acceptance is BEHAVIORAL: a harmless config
//      set/get/unset round-trip through a disposable HERMES_HOME refuses a
//      help-echo stub that merely prints the banked text);
//  (c2) the leaf admission is proven against banked CLI outputs at the exact
//      app pin (fixtures/cli-identity/) and every wrong shape keeps a typed
//      reason;
//  (c3) admitProofSourceHome canonicalizes the copy source and enforces the
//      private ownership boundary (named marker contract `.ui2-proof-owned`)
//      BEFORE any config/auth/spawn-ledger read or copy — unset, empty,
//      missing, default, nested and unowned paths are all refused, and the
//      controls use disposable paths only (a real profile's home is never
//      handed to a copy as a negative control);
//  (d) the seam witness registers a Runs result path with INDEPENDENTLY
//      expected seeded ids: the responder is handed the seed list at launch
//      (before any request) and the predicate joins expected vs served ids
//      by ID, never by rendered DOM text;
//  (e) the gate + kickoff route are ADDED to the seam slice registry (the
//      actual shared registration/start sequencing code stays the executed
//      surface: the gate module is sliced whole and executed in the same
//      script as the real ipcMain.handle('hermes:api') block);
//  (f) first error/retry ORDERING law is untouched: the stop guard
//      (die EX.boot reason=no_first_terminal_reply) still precedes the
//      recovery ensure call, and the seam's banked-first-event ordering is
//      source-pinned.
import fs from 'node:fs'
import { execFileSync } from 'node:child_process'
import { createHash } from 'node:crypto'
import { stripTypeScriptTypes } from 'node:module'
import os from 'node:os'
import path from 'node:path'
import test from 'node:test'
import vm from 'node:vm'
import assert from 'node:assert/strict'
import { cliIdentityVerdict, admitProofSourceHome, cliAdmissionRoundTrip } from './proof-harness/capture.mjs'

const HERE = import.meta.dirname
const REPO = path.resolve(HERE, '..')
const CAP = path.join(REPO, 'tests', 'proof-harness', 'capture.mjs')
const cap = fs.readFileSync(CAP, 'utf8')
const APP_REPO = process.env.UI2_PROOF_APP_REPO || ''

// banked raw CLI facts at the exact app pin (see fixtures/cli-identity/manifest.json)
const FX = path.join(HERE, 'proof-harness', 'fixtures', 'cli-identity')
const fxManifest = JSON.parse(fs.readFileSync(path.join(FX, 'manifest.json'), 'utf8'))
function fixture(name) {
  const body = fs.readFileSync(path.join(FX, name), 'utf8')
  assert.equal(createHash('sha256').update(body).digest('hex'), fxManifest.files[name],
    `banked CLI fixture drifted from the manifest: ${name}`)
  return body
}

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

// ---------------------------------------------------------------------------
// (a) the gate module EXECUTED (whole-file slice, export keywords stripped —
// the same treatment buildSeamScript gives sliced app code)
// ---------------------------------------------------------------------------
test('gate module executes the deferral law in both worlds', { skip: !APP_REPO }, () => {
  const src = appFile('electron/proof-prewarm-gate.ts')
  assert.match(src, /^export const PROOF_PREWARM_MARKER = 'UI2_PROOF_HOME'$/m)
  assert.match(src, /^export function defersProofPrewarm\b/m)
  assert.match(src, /^export function planEagerPrewarm\b/m)
  assert.ok(!/\brequire\(|^import\s/m.test(src), 'gate must stay dependency-free: it is sliced whole')
  const code = stripTypeScriptTypes(src.replace(/^export\s+/gm, ''), { mode: 'strip' })
  const sandbox = {}
  vm.runInNewContext(code, sandbox, { timeout: 2000 })
  const { defersProofPrewarm, planEagerPrewarm } = sandbox
  let starterCalls = 0
  const starter = () => { starterCalls++; return { tag: 'startup-promise', catch() { return 'caught' } } }
  // proof world: marker set -> deferred, starter never invoked, null returned
  assert.equal(planEagerPrewarm({ UI2_PROOF_HOME: '/bench/home' }, starter), null)
  assert.equal(starterCalls, 0, 'deferred: the app-owned eager ensure must not run')
  assert.equal(defersProofPrewarm({ UI2_PROOF_HOME: '/bench/home' }), true)
  // normal world: marker absent -> starter invoked EXACTLY ONCE, value returned
  // unchanged (the caller keeps its .catch wiring — startup behavior preserved)
  const r = planEagerPrewarm({}, starter)
  assert.equal(starterCalls, 1, 'eager path must fire the starter synchronously, exactly once')
  assert.equal(r.tag, 'startup-promise')
  assert.equal(r.catch(), 'caught')
  assert.equal(defersProofPrewarm({}), false)
  // empty-string marker: on the driver route an empty UI2_PROOF_HOME is an
  // unset home — capture.mjs must NOT treat it as armed. Pin the gate's law:
  // Boolean(env.UI2_PROOF_HOME) defers only for a NON-EMPTY marker, and the
  // live driver must refuse empty as well (see (b)).
  assert.equal(planEagerPrewarm({ UI2_PROOF_HOME: '' }, starter) !== null, true,
    'empty marker is an UNSET home: the gate must NOT defer (the driver refuses empty at the door instead)')
})

// ---------------------------------------------------------------------------
// (a2) the createWindow kickoff routes through the gate (source contract on
// the exact shared registration/start sequencing hunk)
// ---------------------------------------------------------------------------
test('createWindow kickoff is routed through the gate; off-bench path unchanged', { skip: !APP_REPO }, () => {
  const src = appFile('electron/main.ts')
  // s20-native-first-dial: the gate exports were folded into ONE import
  // statement when the registration path was extracted (main.ts:9) — pin the
  // GATE-MODULE import of planEagerPrewarm order-independently; the executed
  // proof stays the seam's seam_gate_defers_app_owned_prewarm predicate and
  // the module unit above, not this line.
  assert.match(src, /^import \{[^}]*\bplanEagerPrewarm\b[^}]*\} from '\.\/proof-prewarm-gate'$/m)
  const hunk = grabBlock(src, /^  const startup = planEagerPrewarm\(/)
  assert.match(hunk, /defaultRoute \? connectDesktopProfileRoute\(defaultRoute\) : startHermes\(\)/,
    'the kickoff still runs the SAME starter expression as before the gate')
  assert.ok(!/\bsetTimeout\(|process\.nextTick\(/.test(hunk),
    'deferral is a decision, not a sneak-restart: no hidden eager re-kick beside the gate')
  assert.match(src, /^  if \(startup\) startup\.catch\(error => rememberLog\(error\.stack \|\| error\.message\)\)$/m,
    'the .catch wiring survives the null return: normal startup keeps the identical error line')
  const bare = /^  const startup = defaultRoute \? connectDesktopProfileRoute/m
  assert.ok(!bare.test(src), 'the ungated eager kickoff line must be gone')
})

// ---------------------------------------------------------------------------
// (b) the copy-in block, VERBATIM, executed with substituted I/O
// ---------------------------------------------------------------------------
test('live-route copy-in fails closed on an unset proof home (verbatim block)', () => {
  const anchor = "  for (const f of ['spawn-ledger.json', 'auth.json', 'config.yaml']) {"
  const i = cap.indexOf(anchor)
  assert.ok(i >= 0, 'copy-in block anchor missing from capture.mjs')
  const closeAt = cap.indexOf('\n  }', i)
  assert.ok(closeAt > i, 'copy-in loop close not found')
  const block = cap.slice(i, closeAt + 4)   // verbatim: anchor through '}'
  // the guard must PRECEDE the loop (fail closed before the first copy effect)
  const guard = cap.lastIndexOf('admitProofSourceHome(process.env', i)
  assert.ok(guard > 0, 'the typed source admission must sit before the copy-in loop')
  const gseg = cap.slice(guard, i)
  assert.ok(gseg.includes('die(EX.preflight') && /reason=\$\{srcAdm\.reason\}/.test(gseg),
    'the guard must die preflight with the typed reason, not merely warn')
  assert.ok(!/os\.homedir\(\)/.test(block), 'the verbatim block may not rebuild the fallback inside')
  assert.ok(!/os\.homedir\(\)/.test(gseg), 'the guard segment may not fall back to a default home')
  const copied = []
  const home = '/owner/explicit/home'
  const ctx = vm.createContext({
    path,
    realHome: home,
    process: { env: { UI2_PROOF_HOME: home } },
    fs: {
      existsSync: f => String(f).startsWith(home) && !String(f).includes('spawn-ledger'),
      copyFileSync: (s, d) => { copied.push([s, d]) },
    },
    B: { profile: '/bench/bench/home/profiles/ui2bench-abc' },
  })
  vm.runInNewContext(block, ctx, { timeout: 2000 })
  assert.deepEqual(copied.map(c => c[0]), [`${home}/auth.json`, `${home}/config.yaml`],
    'only files that EXIST at the explicit home are copied (spawn-ledger.json absent here)')
  assert.ok(copied.every(([, d]) => d.startsWith('/bench/')), 'destinations stay inside the bench')
})

test('empty UI2_PROOF_HOME is refused at the door, not treated as armed', () => {
  assert.match(cap, /const raw = env\.UI2_PROOF_HOME;/,
    'the admission reads the env value once into `raw`')
  assert.match(cap, /if \(!raw\)[\s\S]{0,160}reason: 'proof_home_unset'/,
    'unset and empty share the typed refusal (Boolean test, set-or-empty)')
  // An empty string is falsy in JS, so the same guard covers it — pin that
  // explicitly (a `!== undefined` style guard would let an empty home pass).
  assert.ok(!/UI2_PROOF_HOME === undefined/.test(cap),
    'refuse must be Boolean (set-or-empty), not undefined-only')
})

// ---------------------------------------------------------------------------
// (c) version-only acceptance cannot occur
// ---------------------------------------------------------------------------
test('CLI identity on the proof route requires the real ensure LEAF plus behavioral admission', () => {
  const versionOnly = /catch \{ die\(EX\.preflight, `hermes CLI not runnable/
  assert.ok(versionOnly.test(cap), 'the --version reachability refusal stays')
  const versionAt = cap.search(versionOnly)
  assert.ok(versionAt > 0)
  const after = cap.slice(versionAt)
  assert.match(after, /reason=cli_identity_incomplete/,
    'after --version, the proof route must probe the real subcommand surface')
  assert.match(after.slice(0, 4000), /\['gateway', 'ensure', '--help'\]/,
    'the probe must drive the `gateway ensure --help` LEAF — --json lives on ' +
    'the ensure surface the bench later runs, not on the group page')
  assert.match(after, /ensure_help_sha256/,
    'the leaf help bytes are banked into the identity record')
  assert.match(after, /without the 'ensure' surface/, 'the refusal must name the missing surface')
  assert.match(after, /cliAdmissionRoundTrip\(/,
    'acceptance is behavioral, not text-only: a help-echo stub must be refused')
})

test('cliIdentityVerdict admits the banked real CLI help set and refuses every wrong shape', () => {
  const h = fixture('help.txt')
  const g = fixture('gateway-help.txt')
  const e = fixture('ensure-help.txt')
  // the exact banked set at the app pin admits — the s20 review red was the
  // driver scoring the GROUP page for a switch that lives on the LEAF
  assert.equal(cliIdentityVerdict(h, g, e), 'ok')
  // missing leaf output entirely (group page alone cannot prove --json)
  assert.match(String(cliIdentityVerdict(h, g, '')), /ensure --help/)
  // leaf page without the switch the proof route drives
  assert.match(cliIdentityVerdict(h, g, e.replace(/--json/g, '')), /lacks the '--json'/)
  // stub-ish / truncated leaf page
  assert.match(cliIdentityVerdict(h, g, 'ensure\n'), /no usage line/)
  assert.match(cliIdentityVerdict(h, g, 'usage: hermes gateway ensure [-h]'), /lacks the '--json'/)
  // version-only and no-gateway shapes stay refused
  assert.match(cliIdentityVerdict('Hermes Agent v1', g, e), /no usage block/)
  assert.match(cliIdentityVerdict('usage: hermes\n', g, e), /does not list the 'gateway'/)
  assert.match(cliIdentityVerdict(h, 'usage: hermes gateway\n', e), /lacks the 'ensure' subcommand/)
})

// (c3) the ACTUAL owned root/files fail closed on symlink, loose mode, wrong
// uid/type, and unsafe nesting BEFORE any read or copy. Synthetic controls on
// disposable paths only; the real ~/.hermes is never opened here.
test('admitProofSourceHome enforces the ownership boundary on disposable paths only', () => {
  // Controls use equivalent DISPOSABLE paths: a real profile's home is
  // never handed to a copy as a negative control here.
  const base = fs.realpathSync(fs.mkdtempSync(path.join(os.tmpdir(), 's20-admit-')))
  try {
    const native = path.join(base, '.hermes')            // fake default home
    fs.mkdirSync(path.join(native, 'profiles', 'p'), { recursive: true })
    const homedir = () => base
    const owned = path.join(base, 'owned')
    fs.mkdirSync(owned, { mode: 0o700 })
    fs.chmodSync(owned, 0o700)                            // a private proof home is 0700
    fs.writeFileSync(path.join(owned, '.ui2-proof-owned'), 'proof-owned\n')
    fs.chmodSync(path.join(owned, '.ui2-proof-owned'), 0o600)
    const bare = path.join(base, 'bare')
    fs.mkdirSync(bare, { mode: 0o700 }); fs.chmodSync(bare, 0o700)
    const link = path.join(base, 'link')
    fs.symlinkSync(owned, link)
    const leaf = path.join(base, 'leaf')
    fs.writeFileSync(leaf, 'x')
    assert.equal(admitProofSourceHome({}, fs, homedir).reason, 'proof_home_unset')
    assert.equal(admitProofSourceHome({ UI2_PROOF_HOME: '' }, fs, homedir).reason, 'proof_home_unset')
    assert.equal(admitProofSourceHome({ UI2_PROOF_HOME: path.join(base, 'gone') }, fs, homedir).reason,
      'proof_home_missing')
    assert.equal(admitProofSourceHome({ UI2_PROOF_HOME: native }, fs, homedir).reason,
      'proof_home_default', 'the default home is refused before any read')
    assert.equal(admitProofSourceHome({ UI2_PROOF_HOME: path.join(native, 'profiles', 'p') }, fs, homedir).reason,
      'proof_home_nested', 'a path under the default home is refused')
    assert.equal(admitProofSourceHome({ UI2_PROOF_HOME: bare }, fs, homedir).reason,
      'proof_home_unowned', 'an existing path without the marker contract is refused')
    // WRONG TYPE: a file at the named home is refused by lstat before any read
    assert.equal(admitProofSourceHome({ UI2_PROOF_HOME: leaf }, fs, homedir).reason, 'proof_home_type')
    // SYMLINK LEAF: the named home must be a real directory, never a
    // retargetable link (checked before resolution can launder it)
    const linkToLeaf = path.join(base, 'link-to-leaf')
    fs.symlinkSync(leaf, linkToLeaf)
    assert.equal(admitProofSourceHome({ UI2_PROOF_HOME: linkToLeaf }, fs, homedir).reason, 'proof_home_symlink')
    const linkToHome = path.join(base, 'link-to-home')
    fs.symlinkSync(native, linkToHome)                    // symlink pointing AT the default home
    assert.equal(admitProofSourceHome({ UI2_PROOF_HOME: linkToHome }, fs, homedir).reason, 'proof_home_symlink')
    // LOOSE MODE: any group/other access bit on the admitted root refuses it
    fs.chmodSync(owned, 0o755)
    assert.equal(admitProofSourceHome({ UI2_PROOF_HOME: owned }, fs, homedir).reason, 'proof_home_loose_mode')
    fs.chmodSync(owned, 0o777)
    assert.equal(admitProofSourceHome({ UI2_PROOF_HOME: owned }, fs, homedir).reason, 'proof_home_loose_mode')
    fs.chmodSync(owned, 0o700)
    // MARKER CONTRACT: a regular, owned, 0600 file with the exact bytes
    fs.chmodSync(path.join(owned, '.ui2-proof-owned'), 0o644)
    assert.equal(admitProofSourceHome({ UI2_PROOF_HOME: owned }, fs, homedir).reason, 'proof_home_marker_loose')
    fs.chmodSync(path.join(owned, '.ui2-proof-owned'), 0o600)
    fs.writeFileSync(path.join(owned, '.ui2-proof-owned'), 'proof-owned')
    assert.equal(admitProofSourceHome({ UI2_PROOF_HOME: owned }, fs, homedir).reason, 'proof_home_marker_stale')
    fs.writeFileSync(path.join(owned, '.ui2-proof-owned'), 'proof-owned\n')
    fs.rmSync(path.join(owned, '.ui2-proof-owned')); fs.mkdirSync(path.join(owned, '.ui2-proof-owned'))
    assert.equal(admitProofSourceHome({ UI2_PROOF_HOME: owned }, fs, homedir).reason, 'proof_home_marker_type')
    fs.rmSync(path.join(owned, '.ui2-proof-owned'), { recursive: true })
    fs.writeFileSync(path.join(owned, '.ui2-proof-owned'), 'proof-owned\n')
    fs.chmodSync(path.join(owned, '.ui2-proof-owned'), 0o600)
    // WRONG UID (synthetic double — chown to another uid needs privileges we must not assume)
    const alien = {
      lstatSync: () => ({ isSymbolicLink: () => false, isDirectory: () => true, isFile: () => true, uid: 9999, mode: 0o40700 }),
      realpathSync: x => x, readFileSync: () => 'proof-owned\n',
    }
    assert.equal(admitProofSourceHome({ UI2_PROOF_HOME: '/whoever/home' }, alien, homedir).reason, 'proof_home_unowned')
    // UNSAFE NESTING: a group/world-writable NON-sticky ancestor is refused
    const sub = path.join(owned, 'sub')
    fs.mkdirSync(sub, { mode: 0o700 }); fs.chmodSync(sub, 0o700)
    const deep = path.join(sub, 'home')
    fs.mkdirSync(deep, { mode: 0o700 }); fs.chmodSync(deep, 0o700)
    fs.writeFileSync(path.join(deep, '.ui2-proof-owned'), 'proof-owned\n')
    fs.chmodSync(path.join(deep, '.ui2-proof-owned'), 0o600)
    assert.equal(admitProofSourceHome({ UI2_PROOF_HOME: deep }, fs, homedir).root, deep)
    fs.chmodSync(sub, 0o777)
    assert.equal(admitProofSourceHome({ UI2_PROOF_HOME: deep }, fs, homedir).reason, 'proof_home_unsafe_parent')
    fs.chmodSync(sub, 0o1777)                             // sticky world-temp passes
    assert.equal(admitProofSourceHome({ UI2_PROOF_HOME: deep }, fs, homedir).root, deep)
    fs.chmodSync(sub, 0o700)
    // the ACTUAL SOURCE FILES fail closed too: every copy candidate that
    // exists must be a regular, owned, private (0600) file — before any copy
    fs.writeFileSync(path.join(owned, 'auth.json'), 'cred')
    fs.chmodSync(path.join(owned, 'auth.json'), 0o600)
    assert.equal(admitProofSourceHome({ UI2_PROOF_HOME: owned }, fs, homedir).root, owned)
    fs.chmodSync(path.join(owned, 'auth.json'), 0o664)
    assert.equal(admitProofSourceHome({ UI2_PROOF_HOME: owned }, fs, homedir).reason, 'proof_source_loose_mode')
    fs.chmodSync(path.join(owned, 'auth.json'), 0o600)
    fs.rmSync(path.join(owned, 'auth.json')); fs.mkdirSync(path.join(owned, 'auth.json'))
    assert.equal(admitProofSourceHome({ UI2_PROOF_HOME: owned }, fs, homedir).reason, 'proof_source_type')
    fs.rmSync(path.join(owned, 'auth.json'), { recursive: true })
    fs.symlinkSync('/etc/hosts', path.join(owned, 'config.yaml'))
    assert.equal(admitProofSourceHome({ UI2_PROOF_HOME: owned }, fs, homedir).reason, 'proof_source_symlink')
    fs.rmSync(path.join(owned, 'config.yaml'))
    // canonicalized: a symlinked PATH under a real owned directory resolves
    const ok = admitProofSourceHome({ UI2_PROOF_HOME: link + path.sep }, fs, homedir)
    assert.equal(ok.reason, undefined)
    assert.equal(ok.root, owned, 'canonicalized: a symlinked path resolves to the real owned root')
    // refusal reasons are all typed under the same prefix (SETUP.md contract)
    for (const bad of [{}, { UI2_PROOF_HOME: '' }, { UI2_PROOF_HOME: bare }, { UI2_PROOF_HOME: leaf }]) {
      assert.match(admitProofSourceHome(bad, fs, homedir).reason, /^proof_/)
    }
    // identity.bench.copy_source_home is the ADMITTED (canonicalized) home, never
    // the raw env value — pin the assignment shape
    assert.match(cap, /identity\.bench\.copy_source_home = realHome/,
      'the copy-source-home bank carries the canonicalized admitted root')
    // the live route admits BEFORE any read or copy (no copy-then-validate)
    const admitAt = cap.indexOf('admitProofSourceHome(process.env', )
    const copyAt = cap.indexOf("for (const f of ['spawn-ledger.json', 'auth.json', 'config.yaml'])")
    assert.ok(admitAt >= 0 && copyAt >= 0 && admitAt < copyAt,
      'admission must precede the credential copy — the order IS the law')
    assert.ok(!/spawn-ledger\.json'\)\)\)?\s*\{\s*copyFileSync/.test(cap))
  } finally {
    fs.rmSync(base, { recursive: true, force: true })
  }
})

test('a help-echo stub passes the text probe yet fails the config round-trip; the real CLI passes', (t) => {
  const base = fs.realpathSync(fs.mkdtempSync(path.join(os.tmpdir(), 's20-rt-')))
  try {
    const stub = path.join(base, 'hermes-stub')
    fs.writeFileSync(stub, [
      '#!/bin/sh',
      'case "$*" in',
      '  *config*) exit 1 ;;',
      '  "--help") printf "usage: hermes\\n    gateway  Messaging gateway management\\n" ;;',
      '  "gateway --help") printf "usage: hermes gateway\\n    ensure  Ensure a local runtime\\n" ;;',
      '  "gateway ensure --help") printf "usage: hermes gateway ensure [-h] [--json] [--timeout TIMEOUT]\\n" ;;',
      'esac',
      'exit 0',
    ].join('\n'))
    fs.chmodSync(stub, 0o755)
    // The stub echoes exactly the admitted contract — pure text acceptance
    // would take it for the real CLI; the behavior probe does not.
    assert.equal(String(cliIdentityVerdict(
      execFileSync(stub, ['--help'], { encoding: 'utf8' }),
      execFileSync(stub, ['gateway', '--help'], { encoding: 'utf8' }),
      execFileSync(stub, ['gateway', 'ensure', '--help'], { encoding: 'utf8' }))), 'ok')
    const rt = cliAdmissionRoundTrip(execFileSync, stub, base)
    assert.ok(rt, 'the round-trip must refuse a stub that cannot write/read its own config')
    assert.match(String(rt), /config/)
    const bin = process.env.UI2_PROOF_HERMES_BIN
    if (!bin) {
      t.skip('UI2_PROOF_HERMES_BIN unset — the real-CLI round-trip runs in the pinned verification command')
      return
    }
    const home = path.join(base, 'home')
    fs.mkdirSync(home)
    const env = { PATH: process.env.PATH || '/usr/bin:/bin', HOME: home, HERMES_HOME: home }
    assert.equal(cliAdmissionRoundTrip(execFileSync, bin, home), null,
      'the real CLI at the exact pin must round-trip its own config state')
    assert.equal(cliIdentityVerdict(
      execFileSync(bin, ['--help'], { env, encoding: 'utf8' }),
      execFileSync(bin, ['gateway', '--help'], { env, encoding: 'utf8' }),
      execFileSync(bin, ['gateway', 'ensure', '--help'], { env, encoding: 'utf8' })), 'ok',
    'the real CLI admits at runtime, not only through the banked fixtures')
  } finally {
    fs.rmSync(base, { recursive: true, force: true })
  }
})

test('admission precedes the first copy effect on the live route', () => {
  const anchor = cap.indexOf("  for (const f of ['spawn-ledger.json', 'auth.json', 'config.yaml']) {")
  assert.ok(anchor > 0)
  const admitAt = cap.indexOf('admitProofSourceHome(process.env')
  const rtAt = cap.indexOf('cliAdmissionRoundTrip(execFileSync')
  assert.ok(admitAt > 0 && admitAt < anchor, 'source-home admission runs before any read/copy of it')
  assert.ok(rtAt > 0 && rtAt < anchor, 'the CLI round-trip gates the route before the copy effect')
})

// ---------------------------------------------------------------------------
// (d)+(e) seam contract: gate slices, seeded Runs id join, kickoff slices
// ---------------------------------------------------------------------------
test('seam registry slices the gate module and the kickoff routes', () => {
  assert.match(cap, /name: 'proof_prewarm_gate'/, 'the gate module is sliced WHOLE (dependency-free by law)')
  assert.match(cap, /name: 'create_window_eager_kickoff'/,
    'the gated kickoff statement (catch wiring included) is sliced verbatim')
  assert.match(cap, /__seamStarterCalls/, 'starter invocation is observable: the gate must leave it at zero')
})

test('seam runs witness compares INDEPENDENTLY SEEDED ids, never a DOM needle', () => {
  assert.match(cap, /expected_run_ids/, 'the seam record must carry expected seeded ids')
  assert.match(cap, /seeded_by: 'driver-before-responder'/)
  assert.match(cap, /response_run_ids/)
  assert.match(cap, /no DOM text needle/)
  assert.match(cap, /seam_runs_seeded_ids_join/)
  // The ids must be minted by the DRIVER and written BEFORE the responder
  // spawns (a responder-mints-its-own-ids design is not independent), and the
  // responder must receive the seed file through argv at launch.
  const seedAt = cap.indexOf('runsSeedPath')
  const spawnAt = cap.indexOf('const responder = cp.spawn')
  assert.ok(seedAt > 0 && spawnAt > 0 && seedAt < spawnAt,
    'seed file must be created before the responder spawns')
  assert.match(cap, /runs_seed = sys\.argv\[5\]/, 'the responder takes the seed path via launch argv')
  assert.ok(cap.slice(spawnAt, spawnAt + 500).includes('runsSeedPath'),
    'the spawn args must carry the seed path')
})

// ---------------------------------------------------------------------------
// (f) ordering law untouched
// ---------------------------------------------------------------------------
test('first-error/retry ordering and the stop guard still precede recovery', () => {
  const guardAt = cap.search(/reason=no_first_terminal_reply/)
  assert.ok(guardAt > 0, 'the stop guard stays')
  const recoveryAt = cap.indexOf("'gateway', 'ensure', '--json'")
  assert.ok(recoveryAt > guardAt, 'recovery ensure must still sit AFTER the guard')
  assert.match(cap, /no pre-ensure|NO driver ensure/, 'the boundary law comment still states the rule')
  assert.match(cap, /firstTerminalApiReplyRoutes/, 'the reply-recording Set (once per method+route) is sliced and executed')
})

// ---------------------------------------------------------------------------
// (g) electron boot env always arms the gate on the bench (the app may never
// boot under an unset marker on the proof route)
// ---------------------------------------------------------------------------
test('live electron boot env arms UI2_PROOF_HOME explicitly', () => {
  const at = cap.indexOf("sup.start('electron'")
  assert.ok(at > 0)
  // The LAST electronEnv build before the boot must carry the marker key —
  // a stray UI2_PROOF_HOME elsewhere in the file (e.g. the seam world) must
  // not stand in for the boot env.
  const envAt = cap.lastIndexOf('const electronEnv = buildBenchLaunchEnv(process.env, {', at)
  assert.ok(envAt > 0, 'electron boot env literal not found')
  const envBlock = cap.slice(envAt, cap.indexOf('\n  }', envAt) + 4)
  assert.ok(envBlock.includes('UI2_PROOF_HOME'),
    'electronEnv must set the marker (the app gate keys on it): ' + envBlock.slice(0, 120))
})
