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

test('two genuine steer triads bind distinct spawn attempts and graph revisions', () => {
  const receipts = proof.projected_steer?.receipts || []
  assert.equal(receipts.length, 6)
  assert.deepEqual([...new Set(receipts.map(row => row.stage))].sort(), ['baked', 'consumed', 'queued'])
  const source = new Map((proof.source_events || []).map(row => [row.line, row]))
  const history = new Map((proof.projected_steer?.attempt_history || []).map(row => [row.id, row]))
  for (const attempt of proof.attempt_history || []) {
    assert.equal(attempt.spawn, attempt.attempt - 1)
    assert.match(attempt.graph_revision, /^\d+:[0-9a-f]{16}$/)
    const queued = receipts.find(row => row.id === attempt.queued_receipt_id)
    const baked = receipts.find(row => row.id === attempt.baked_receipt_id)
    const consumed = receipts.find(row => row.id === attempt.consumed_receipt_id)
    const queuedEvent = source.get(attempt.queue_event_line)
    const bakedEvent = source.get(attempt.baked_event_line)
    const consumedEvent = source.get(attempt.consumed_event_line)
    assert.equal(queued?.stage, 'queued')
    assert.equal(baked?.stage, 'baked')
    assert.equal(consumed?.stage, 'consumed')
    assert.equal(baked?.spawn, attempt.spawn)
    assert.equal(consumed?.spawn, attempt.spawn)
    assert.equal(history.get(baked?.id)?.graph_revision, attempt.graph_revision)
    assert.equal(history.get(consumed?.id)?.graph_revision, attempt.graph_revision)
    assert.equal(history.get(queued?.id)?.graph_revision, attempt.graph_revision)
    assert.equal(queuedEvent?.steer_line_id, attempt.steer_line_id)
    assert.equal(queuedEvent?.graph_revision, attempt.queue_graph_revision)
    assert.equal(bakedEvent?.graph_revision, attempt.graph_revision)
    assert.equal(consumedEvent?.graph_revision, attempt.graph_revision)
    assert.ok(consumedEvent?.steer_line_ids?.includes(attempt.steer_line_id))
  }
  assert.equal(proof.attempt_history?.[0]?.attempt, 1)
  assert.equal(proof.attempt_history?.[1]?.attempt, 2)
  assert.equal(proof.current_attempt, 2)
  assert.equal(proof.post_transition_node?.spawn, 1)
  assert.notEqual(proof.attempt_history?.[0]?.graph_revision, proof.attempt_history?.[1]?.graph_revision)
  assert.deepEqual(proof.child_pulls, [
    { attempt: 1, pulled_count: 1, repull_count: 0 },
    { attempt: 2, pulled_count: 2, repull_count: 0 },
  ])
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

test('two genuine attempts retain source-bound prior revision attribution separately from current receipts', () => {
  const attempts = proof.attempt_history || []
  assert.equal(attempts.length, 2, 'the isolated engine transition must include attempts 1 and 2')
  assert.deepEqual(attempts.map(row => row.attempt), [1, 2])
  assert.ok(attempts.every(row => /^\d+:[0-9a-f]{16}$/.test(row.graph_revision || '')),
    'each attempt carries its real engine graph revision token')
  assert.notEqual(attempts[0].graph_revision, attempts[1].graph_revision,
    'the old and current attempts ran under distinct recorded graph revisions')
  const history = proof.projected_steer?.attempt_history || []
  const prior = history.find(row => row.stage === 'consumed' && row.attempt === 1)
  const current = history.find(row => row.stage === 'consumed' && row.attempt === 2)
  assert.ok(prior && current, 'the dashboard projection preserves consumed receipts for both attempts')
  assert.match(prior.id, /^e\d+$/)
  assert.match(current.id, /^e\d+$/)
  assert.notEqual(prior.id, current.id)
  assert.equal(prior.graph_revision, attempts[0].graph_revision)
  assert.equal(current.graph_revision, attempts[1].graph_revision)
  const source = new Map((proof.source_events || []).map(row => [row.line, row]))
  const queuedPrior = source.get(attempts[0].queue_event_line)
  const queuedCurrent = source.get(attempts[1].queue_event_line)
  assert.equal(queuedPrior?.event, 'steer.queued')
  assert.equal(queuedPrior?.graph_revision, attempts[0].queue_graph_revision)
  assert.equal(queuedCurrent?.event, 'steer.queued')
  assert.equal(queuedCurrent?.graph_revision, attempts[1].queue_graph_revision)
  assert.equal(source.get(attempts[0].baked_event_line)?.graph_revision, attempts[0].graph_revision)
  assert.equal(source.get(attempts[1].baked_event_line)?.graph_revision, attempts[1].graph_revision)
  assert.ok(source.get(attempts[0].consumed_event_line)?.steer_line_ids.includes(attempts[0].steer_line_id))
  assert.ok(source.get(attempts[1].consumed_event_line)?.steer_line_ids.includes(attempts[1].steer_line_id))
})
