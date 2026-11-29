// Slice A reproducibility e2e (bd_2026-11-13-iqf): the proof driver was run
// TWICE, independently, against the same merged head, and both capture sets
// are committed here. This spec is the in-repo proof that the capture is
// reproducible: the two manifests' REPRO sections (volatile-masked content
// hashes) must be hash-equal — the double-run hash diff is empty — while
// every raster file's sha256 in each manifest must match the bytes in-repo
// (immutability). Runs anywhere, CI included: no app, no gateway — the
// double run happened at capture time; the proof of reproducibility is the
// pinned pair.
//
// The volatile classes this tolerates (and ONLY these) are the driver's
// exported VOLATILE_MASKS; the mask itself is pinned with samples below so
// the tolerance can never silently widen to "hash nothing".
//
// Section 4 (slice B, bd_2026-11-13-xow): custody + plan lockstep of the
// banked qri GATE/TOAST set — the gate proof case #717 deleted and REVIEW-2
// demanded restored on the test side. Same immutability laws, single-set
// form: the double-run pairing is the live recapture's deliverable (Darwin
// bench); this section proves the candidate's banked witness cannot silently
// rot and that `--only gate,toast` parses at this head. No app, no gateway.
import assert from 'node:assert/strict'
import crypto from 'node:crypto'
import { execFileSync } from 'node:child_process'
import { readFileSync, existsSync } from 'node:fs'
import { dirname, join } from 'node:path'
import { fileURLToPath } from 'node:url'
import { maskVolatile, canonicalJson } from './proof-harness/capture.mjs'

const root = join(dirname(fileURLToPath(import.meta.url)), '..')
const driver = join(root, 'tests', 'proof-harness', 'capture.mjs')
const setRoot = join(root, 'tests', 'proof-harness', 'captured', 'bd_2026-11-13-iqf')
const sha256 = buf => crypto.createHash('sha256').update(buf).digest('hex')

// 1. mask law (positive + negative control): declared volatile tokens are
//    masked; stable UI prose survives; the census line survives.
{
  const sample = [
    'ui2-proof-held · held · 1/3 terminal · run 46s',
    'run 5m 54s', '20261123-205616-ui2-proof-held', '1 min ago', 'now',
    '2026-11-23T21:00:00', 'runs 1 · running 0 · held 1 · failed 0',
    'UI2 proof: release this held gate after capture?',
    '@local-40efe64dac6ddd336cd2fc986bfab43033b4bea13f4539bc5a7df5f1b7d3ee06', '<1s>',
    '10:53 PM',
  ].join('\n')
  const masked = maskVolatile(sample)
  for (const gone of ['20261123-205616-ui2-proof-held', 'run 46s', '5m 54s',
                      '1 min ago', '2026-11-23T21:00:00',
                      '40efe64dac6ddd336cd2fc986bfab43033b4bea13f4539bc5a7df5f1b7d3ee06', '<1s>',
                      '10:53 PM']) {
    assert.ok(!masked.includes(gone), `volatile token survived the mask: ${gone}`)
  }
  for (const kept of ['1/3 terminal', 'runs 1 · running 0 · held 1 · failed 0',
                      'UI2 proof: release this held gate after capture?']) {
    assert.ok(masked.includes(kept), `stable content was destroyed by the mask: ${kept}`)
  }
  assert.ok(masked.includes('<RUN-ID>') && masked.includes('<RUN-CLOCK>')
    && masked.includes('<REL-TIME>') && masked.includes('<DATE>')
    && masked.includes('<HEX-ID>') && masked.includes('<ELAPSED>')
    && masked.includes('<CLOCK>'),
  'all seven volatile classes must actually fire on the sample (mask is not a no-op)')
  // the intro-copy pool is an exact-line literal class (the app's own
  // rotation pool, loaded at capture time): pool lines mask, prose does not.
  assert.equal(maskVolatile('Ask me to open a repo, run tests.', ['Ask me to open a repo, run tests.']), '<INTRO-COPY>',
    'intro-copy pool line must mask to <INTRO-COPY>')
  assert.ok(maskVolatile('UI2 proof prose', ['UI2 proof']).includes('UI2 proof prose'),
    'literal masking is exact-line, never substring')
  console.log('PASS mask law: volatile classes masked, stable prose kept')
}

// 2. the committed pair: two independent runs, one candidate, hash-equal
//    repro layer (the double-run hash diff is empty at the content layer).
function loadSet(name) {
  const dir = join(setRoot, name)
  const manifestPath = join(dir, 'manifest.json')
  assert.ok(existsSync(manifestPath), `capture set missing its manifest: ${manifestPath}`)
  const m = JSON.parse(readFileSync(manifestPath, 'utf8'))
  assert.equal(m.schema, 'proof-harness/1', `${name}: manifest schema`)
  assert.equal(m.case, 'baseline', `${name}: captured case`)
  assert.deepEqual(m.only, ['directive_card', 'pane_workflows'],
    `${name}: captured with the slice A --only filter`)
  assert.deepEqual(m.surfaces, ['directive_card', 'pane_workflows'],
    `${name}: exactly the two slice A surfaces`)
  for (const c of m.captures) {
    const png = join(dir, c.file)
    const bytes = readFileSync(png)
    assert.ok(bytes.length > 4096 && bytes[0] === 0x89 && bytes[1] === 0x50
      && bytes[2] === 0x4e && bytes[3] === 0x47, `${name}/${c.file}: PNG magic+size`)
    assert.equal(sha256(bytes), c.sha256, `${name}/${c.file}: committed bytes diverged from the manifest hash (immutable law)`)
    assert.equal(bytes.length, c.bytes, `${name}/${c.file}: byte count`)
    assert.ok(c.content_file && c.content_sha256, `${name}/${c.file}: slice A captures all carry a content layer`)
    const content = readFileSync(join(dir, c.content_file))
    assert.equal(sha256(content), c.content_sha256, `${name}/${c.content_file}: content layer diverged`)
    // masked layer really is masked (recompute from disk prose is not
    // possible — the raster is truth — but idempotence of the mask is)
    assert.equal(maskVolatile(content.toString('utf8')), content.toString('utf8'),
      `${name}/${c.content_file}: masking is idempotent on committed content`)
  }
  const fileMap = Object.fromEntries(m.captures.map(c => [c.file, c.content_sha256]))
  assert.equal(m.repro.combined_sha256, sha256(Buffer.from(canonicalJson(fileMap))),
    `${name}: repro.combined_sha256 recomputes from the per-capture content hashes`)
  return m
}

const [a, b] = ['set-1', 'set-2'].map(loadSet)
assert.equal(a.candidate.plugin_sha256, b.candidate.plugin_sha256,
  'both runs captured the SAME candidate bytes')
assert.match(a.candidate.plugin_sha256, /^[0-9a-f]{64}$/, 'candidate pinned by digest')
// Head law: both runs record the 40-hex head they ran at; the CANDIDATE
// bytes are the equality claim (plugin_sha256), because driver-only commits
// can land between two independent captures of one merged-head candidate.
assert.match(a.candidate.repo_head, /^[0-9a-f]{40}$/, 'set-1 pins its repo head')
assert.match(b.candidate.repo_head, /^[0-9a-f]{40}$/, 'set-2 pins its repo head')
assert.match(a.candidate.merge_base_origin_main, /^[0-9a-f]{40,}$/, 'set-1 pins the merge-base')
assert.deepEqual(a.repro, b.repro,
  'DOUBLE-RUN REPRODUCIBILITY: the two manifests\' repro sections are not hash-equal')
assert.equal(a.repro.combined_sha256, b.repro.combined_sha256,
  'double-run combined repro hash differs — capture is NOT reproducible')
// Rasters may legitimately differ between runs (clock pixels); when they
// do, that is recorded, not hidden — the content layer is the claim.
const rasterDrift = []
for (let i = 0; i < a.captures.length; i++) {
  assert.equal(a.captures[i].file, b.captures[i].file, 'capture file lists drifted')
  if (a.captures[i].sha256 !== b.captures[i].sha256) rasterDrift.push(a.captures[i].file)
}
console.log(`PASS committed pair: repro hash-equal (${a.repro.combined_sha256.slice(0, 12)}…), ${a.captures.length} captures per set, candidate pinned at ${a.candidate.repo_head.slice(0, 8)}${rasterDrift.length ? `; raster-only drift recorded for ${rasterDrift.length} file(s)` : ''}`)

// 3. CLI/committed-pair lockstep: what the driver PLANS at this head is
//    exactly what the sets contain (drift = red, not a stale-trust pass).
{
  const r = JSON.parse(execFileSync('node', [driver, '--only', 'directive,pane', '--plan'],
    { encoding: 'utf8', timeout: 60_000 }))
  assert.deepEqual([...r.plan.surfaces].sort(), a.surfaces,
    'plan surfaces and committed set surfaces drifted apart')
  const bySurface = {}
  for (const c of a.captures) (bySurface[c.surface] ||= []).push(c.file)
  assert.deepEqual(Object.keys(bySurface).sort(), ['directive_card', 'pane_workflows'])
  assert.deepEqual(bySurface.directive_card.slice().sort(),
    ['captures/03-directive-card-full.png', 'captures/04-directive-card.png'])
  assert.deepEqual(bySurface.pane_workflows.slice().sort(),
    ['captures/01-pane-runs.png', 'captures/02-pane-run-detail.png'])
  console.log('PASS plan/pair lockstep: 2 directive + 2 pane captures per set')
}

// 4. slice B (bd_2026-11-13-xow): the banked qri gate/toast set — custody.
//    Every raster's sha256 must match the bytes in-repo (immutable law), the
//    repro section recomputes from the content layer, the toast frame and
//    every gate frame are present, the identity pins custody, and what the
//    driver PLANS at this head agrees with the set — including the slice B
//    --only gate,toast tokens.
{
  const dir = join(root, 'tests', 'proof-harness', 'captured', 'bd_2026-11-13-qri')
  const m = JSON.parse(readFileSync(join(dir, 'manifest.json'), 'utf8'))
  assert.equal(m.schema, 'proof-harness/1', 'qri: manifest schema')
  assert.equal(m.case, 'gate', 'qri: captured case')
  assert.equal(m.only, null, 'qri: full gate walk (no --only filter)')
  assert.deepEqual([...m.surfaces].sort(), ['gate_modal', 'pane_workflows'],
    'qri: exactly the two gate-walk surfaces')
  const bySurface = {}
  for (const c of m.captures) (bySurface[c.surface] ||= []).push(c.file)
  for (const req of ['captures/07-gate-held.png', 'captures/08-gate-pending.png',
                     'captures/08b-gate-error.png', 'captures/09-gate-saved.png',
                     'captures/10-gate-toast.png', 'captures/11-gate-after-view.png'])
    assert.ok(bySurface.gate_modal?.includes(req),
      `qri: gate frame missing from the manifest: ${req}`)
  const toastRow = m.captures.find(c => c.file === 'captures/10-gate-toast.png')
  assert.match(toastRow.state, /success toast/, 'qri: frame 10 is the success toast state')
  for (const c of m.captures) {
    const bytes = readFileSync(join(dir, c.file))
    assert.ok(bytes.length > 4096 && bytes[0] === 0x89 && bytes[1] === 0x50
      && bytes[2] === 0x4e && bytes[3] === 0x47, `qri/${c.file}: PNG magic+size`)
    assert.equal(sha256(bytes), c.sha256, `${c.file}: committed bytes diverged from the manifest hash (immutable law)`)
    assert.equal(bytes.length, c.bytes, `qri/${c.file}: byte count`)
    if (c.content_file) {
      const content = readFileSync(join(dir, c.content_file))
      assert.equal(sha256(content), c.content_sha256, `qri/${c.content_file}: content layer diverged`)
      assert.equal(maskVolatile(content.toString('utf8')), content.toString('utf8'),
        `qri/${c.content_file}: masking is idempotent on committed content`)
    }
  }
  const contentByFile = Object.fromEntries(
    m.captures.filter(c => c.content_file).map(c => [c.file, c.content_sha256]))
  assert.deepEqual(m.repro.content_sha256_by_file, contentByFile,
    'qri: repro map is exactly the content layers of the committed captures')
  assert.equal(m.repro.combined_sha256, sha256(Buffer.from(canonicalJson(contentByFile))),
    'qri: repro.combined_sha256 recomputes from the per-capture content hashes')
  assert.match(m.candidate.plugin_sha256, /^[0-9a-f]{64}$/, 'qri: candidate pinned by digest')
  assert.match(m.candidate.repo_head, /^[0-9a-f]{40}$/, 'qri: capture head pinned')
  const ident = JSON.parse(readFileSync(join(dir, 'identity.json'), 'utf8'))
  assert.match(ident.app.commit, /^[0-9a-f]{40}$/, 'qri: app commit pinned by the witness')
  assert.equal(ident.plugin.staged_sha256_after_load, m.candidate.plugin_sha256,
    'qri: custody — the plugin staged into the bench byte-equals the candidate after app load')
  const review = readFileSync(join(dir, 'review.md'), 'utf8')
  for (const c of m.captures)
    assert.ok(review.includes(c.file), `qri: review.md must carry a verdict for every frame: ${c.file}`)
  // Driver/committed lockstep for the gate case at this head — the plan says
  // exactly the surfaces the banked set carries, and the slice B tokens
  // (--only gate,toast) parse and intersect to the gate_modal surface.
  const g = JSON.parse(execFileSync('node', [driver, '--case', 'gate', '--plan'],
    { encoding: 'utf8', timeout: 60_000 }))
  assert.deepEqual([...g.plan.surfaces].sort(), [...m.surfaces].sort(),
    'qri: gate plan surfaces drifted from the committed set')
  const t = JSON.parse(execFileSync('node', [driver, '--case', 'gate', '--only', 'gate,toast', '--plan'],
    { encoding: 'utf8', timeout: 60_000 }))
  assert.deepEqual(t.plan.surfaces, ['gate_modal'],
    'slice B token law: --only gate,toast intersects the gate case to gate_modal (deduped, exit 0 — never a green no-op)')
  console.log(`PASS slice B custody: qri gate set — ${m.captures.length} captures immutable, repro recomputes, review covers every frame, plan lockstep + gate/toast tokens wired`)
}

console.log('ALL PASS: proof-harness reproducibility (slice A mask law, committed double-run, plan lockstep; slice B gate/toast custody + tokens)')
