import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import test from 'node:test'
import path from 'node:path'
import { verifyFrame11Source } from './frame11-proof.mjs'

const proofDir = process.env.RC11_FRAME11_PROOF_DIR
const repoRoot = process.env.RC11_REPO_ROOT
assert.ok(proofDir, 'RC11_FRAME11_PROOF_DIR must name the captured proof artifacts')
assert.ok(repoRoot, 'RC11_REPO_ROOT must name the candidate checkout')
const proof = JSON.parse(readFileSync(path.join(proofDir, 'frame11-demo-steer-proof.json'), 'utf8'))
const eventLog = readFileSync(path.join(proofDir, proof.event_log.file))

test('fresh proof binds current HEAD, engine blobs, source events, and retained log', () => {
  const verified = verifyFrame11Source({ proof, eventLogBytes: eventLog, repoRoot })
  assert.equal(verified.engine_head, proof.engine_head)
  assert.equal(verified.event_log_sha256, proof.event_log.sha256)
  assert.equal(verified.source_events, proof.source_events.length)
})

test('three real steer stages bind the queue to an earlier graph revision and one consumed spawn', () => {
  const receipts = proof.projected_steer?.receipts || []
  assert.equal(receipts.length, 3)
  assert.deepEqual([...new Set(receipts.map(row => row.stage))].sort(), ['baked', 'consumed', 'queued'])
  assert.notEqual(proof.revision_binding?.queued_against, proof.revision_binding?.amended_to)
  assert.ok(proof.revision_binding?.queue_event_line < proof.revision_binding?.amend_event_line)
  assert.equal(proof.child_pull?.pulled_count, 1)
  assert.equal(proof.child_pull?.repull_count, 0)
  const consumed = receipts.find(row => row.stage === 'consumed')
  const baked = receipts.find(row => row.stage === 'baked')
  assert.ok(consumed && baked)
  assert.equal(consumed.spawn, baked.spawn)
  assert.equal(consumed.n, proof.child_pull.pulled_count)
})

test('rejects a changed retained event log', () => {
  const changed = Buffer.concat([eventLog, Buffer.from('{"event":"steer.queued"}\n')])
  assert.throws(() => verifyFrame11Source({ proof, eventLogBytes: changed, repoRoot }), /event log hash|line count/i)
})

test('rejects a proof from another engine head', () => {
  const stale = { ...proof, engine_head: '0'.repeat(40) }
  assert.throws(() => verifyFrame11Source({ proof: stale, eventLogBytes: eventLog, repoRoot }), /HEAD/i)
})

test('rejects a substituted engine blob', () => {
  const stale = {
    ...proof,
    engine_file_blobs: { ...proof.engine_file_blobs, 'wf.py': '0'.repeat(40) },
  }
  assert.throws(() => verifyFrame11Source({ proof: stale, eventLogBytes: eventLog, repoRoot }), /blob/i)
})
