import { execFileSync } from 'node:child_process'
import { createHash } from 'node:crypto'
import path from 'node:path'

export const FRAME11_ENGINE_INPUTS = Object.freeze([
  'wf.py',
  'wfcommon.py',
  '__init__.py',
  'dashboard/plugin_api.py',
  'tests/fake',
  'tests/fake_hermes.py',
])

const git = (repoRoot, args) => execFileSync('git', args, {
  cwd: repoRoot,
  encoding: 'utf8',
  stdio: ['ignore', 'pipe', 'pipe'],
}).trim()

export function verifyFrame11Source ({ proof, eventLogBytes, repoRoot }) {
  const fail = message => { throw new Error(`frame 11 source proof ${message}`) }
  if (!proof || typeof proof !== 'object' || !Buffer.isBuffer(eventLogBytes)) {
    fail('is incomplete')
  }
  const root = path.resolve(repoRoot)
  const head = git(root, ['rev-parse', 'HEAD'])
  if (!/^[0-9a-f]{40}$/.test(head) || proof.engine_head !== head) {
    fail(`HEAD mismatch: proof=${proof.engine_head || 'missing'} checkout=${head}`)
  }
  if (proof.status !== 'verified_engine_projection' || proof.actual_host !== false ||
      proof.projection_matches_source_lines !== true) {
    fail('does not claim a verified synthetic engine projection')
  }

  const blobs = proof.engine_file_blobs
  if (!blobs || typeof blobs !== 'object') fail('has no engine blob map')
  const names = Object.keys(blobs).sort()
  if (JSON.stringify(names) !== JSON.stringify([...FRAME11_ENGINE_INPUTS].sort())) {
    fail('engine blob map has an unexpected file roster')
  }
  for (const name of FRAME11_ENGINE_INPUTS) {
    const committed = git(root, ['rev-parse', `HEAD:${name}`])
    const working = git(root, ['hash-object', name])
    if (blobs[name] !== committed || working !== committed) {
      fail(`engine blob mismatch for ${name}`)
    }
  }

  const eventLog = proof.event_log
  if (!eventLog || eventLog.file !== 'frame11-demo-steer-events.jsonl' ||
      !/^[0-9a-f]{64}$/.test(eventLog.sha256 || '')) {
    fail('event-log identity is missing or unsafe')
  }
  const actualHash = createHash('sha256').update(eventLogBytes).digest('hex')
  if (actualHash !== eventLog.sha256) fail('event log hash mismatch')
  const lines = eventLogBytes.toString('utf8').split(/\r?\n/)
  if (lines.at(-1) === '') lines.pop()
  if (!Number.isSafeInteger(eventLog.line_count) || eventLog.line_count !== lines.length) {
    fail('event log line count mismatch')
  }
  const parsed = lines.map((line, index) => {
    try { return JSON.parse(line) } catch { fail(`contains invalid JSON at line ${index + 1}`) }
  })
  if (!Array.isArray(proof.source_events) || !proof.source_events.length) {
    fail('has no source event references')
  }
  for (const source of proof.source_events) {
    if (!Number.isSafeInteger(source.line) || source.line < 1 || source.line > parsed.length) {
      fail('contains an out-of-range source event line')
    }
    const actual = parsed[source.line - 1]
    for (const [key, value] of Object.entries(source)) {
      if (key === 'line') continue
      if (JSON.stringify(actual[key]) !== JSON.stringify(value)) {
        fail(`source event differs from retained log at line ${source.line}`)
      }
    }
  }
  return {
    engine_head: head,
    engine_file_blobs: Object.fromEntries(FRAME11_ENGINE_INPUTS.map(name => [name, blobs[name]])),
    event_log_sha256: actualHash,
    event_log_line_count: lines.length,
    source_events: proof.source_events.length,
  }
}
