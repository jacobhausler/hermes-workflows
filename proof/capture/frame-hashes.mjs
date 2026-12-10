// ROUND-2 §0 cure, third part: the capture node's `frames[]` answer is
// GENERATED, never retyped. The round-2 lap proved what happens otherwise —
// 22 of 27 declared shot hashes were 19-digit integers no file could match,
// because an agent summarised a manifest instead of quoting it.
//
//   node proof/capture/frame-hashes.mjs <dir-with-manifest> [--check]
//
// Prints one JSON array [{frame, shot, shot_sha256}] straight out of
// manifest.json. With --check it ALSO re-hashes each named PNG on disk and
// exits nonzero if any recorded hash no longer matches its file (a shot
// touched after the lap), printing the mismatch first. An entry whose file is
// gone reports hash: null and fails --check: absence is stated, never guessed.
import fs from 'node:fs'
import path from 'node:path'
import crypto from 'node:crypto'

const dir = process.argv[2]
if (!dir) { console.error('usage: frame-hashes.mjs <shot-dir> [--check]'); process.exit(2) }
const check = process.argv.includes('--check')
const manPath = path.join(dir, 'manifest.json')
const man = JSON.parse(fs.readFileSync(manPath, 'utf8'))
const rows = (man.frames || []).map(f => {
  const out = { frame: f.frame, shot: f.shot || null, shot_sha256: f.shot_sha256 ?? null }
  if (f.unsupported) out.unsupported = f.unsupported
  if (check && f.shot) {
    const p = path.isAbsolute(f.shot) ? f.shot : path.join(dir, f.frame)
    if (!fs.existsSync(p)) { out.hash = null; out.missing = true }
    else {
      out.hash = crypto.createHash('sha256').update(fs.readFileSync(p)).digest('hex')
      if (out.hash !== out.shot_sha256) out.mismatch = true
    }
  }
  return out
})
console.log(JSON.stringify(rows, null, 1))
const bad = check ? rows.filter(r => r.missing || r.mismatch || (!r.unsupported && r.shot && !r.shot_sha256)) : []
if (bad.length) {
  console.error('IDENTITY FAIL: ' + bad.map(r => `${r.frame}${r.missing ? ' (file gone)' : r.mismatch ? ` (recorded ${r.shot_sha256} != ${r.hash})` : ' (no recorded hash)'}`).join('; '))
  process.exit(1)
}
if (check) console.error(`identity OK: ${rows.filter(r => r.shot).length} shots, every recorded hash matches its file`)
