// Shared capture-time source for the synthetic demo-steer run.
// Both browser rigs generate it through the real engine and verify the
// source-bound proof before serving the read model; neither uses baked fallback.
import { spawnSync } from 'node:child_process'
import fs from 'node:fs'
import os from 'node:os'
import path from 'node:path'
import { verifyFrame11Source } from './frame11-proof.mjs'

export const FRAME11_PAYLOAD_ROUTE = '/__frame11-steer-payload.json'

export function generateFreshDemoSteer ({ repoRoot, outDir, python = process.env.PYTHON || 'python3' }) {
  const root = path.resolve(repoRoot)
  const evidenceDir = path.resolve(outDir)
  fs.mkdirSync(evidenceDir, { recursive: true })
  if (fs.readdirSync(evidenceDir).length) {
    throw new Error(`fresh demo-steer evidence directory is not empty: ${evidenceDir}`)
  }

  const generatorWork = fs.mkdtempSync(path.join(os.tmpdir(), 'wf-steer-gen-'))
  try {
    const generated = spawnSync(python, [
      path.join(root, 'proof/capture/make-mock.py'),
      '--steer-proof-only', '--proof-out', evidenceDir,
    ], {
      cwd: root,
      env: { ...process.env, RC11_PROOF_OUT: evidenceDir, RC11_GEN_ROOT: generatorWork },
      encoding: 'utf8',
      timeout: 180000,
      maxBuffer: 10 * 1024 * 1024,
    })
    fs.writeFileSync(path.join(evidenceDir, 'generator.stdout.log'), generated.stdout || '')
    fs.writeFileSync(path.join(evidenceDir, 'generator.stderr.log'), generated.stderr || '')
    if (generated.error || generated.status !== 0) {
      throw new Error(`fresh demo-steer engine generation failed: ${generated.error || generated.stderr || generated.status}`)
    }
  } finally {
    fs.rmSync(generatorWork, { recursive: true, force: true })
  }

  const proofPath = path.join(evidenceDir, 'frame11-demo-steer-proof.json')
  const eventPath = path.join(evidenceDir, 'frame11-demo-steer-events.jsonl')
  const payloadPath = path.join(evidenceDir, 'frame11-demo-steer-payload.json')
  const proof = JSON.parse(fs.readFileSync(proofPath, 'utf8'))
  const eventLogBytes = fs.readFileSync(eventPath)
  const payload = JSON.parse(fs.readFileSync(payloadPath, 'utf8'))
  const verified = verifyFrame11Source({ proof, eventLogBytes, repoRoot: root })

  if (JSON.stringify(payload.proof) !== JSON.stringify(proof) ||
      payload.run?.id !== 'demo-steer' || payload.run?.status !== 'done' ||
      JSON.stringify(payload.details?.nodes?.tune?.steer) !== JSON.stringify(proof.projected_steer)) {
    throw new Error('fresh demo-steer read model does not match its completed source proof')
  }

  const meta = {
    proof_json: proofPath,
    event_log: eventPath,
    payload_json: payloadPath,
    engine_head: verified.engine_head,
    engine_file_blobs: verified.engine_file_blobs,
    event_log_sha256: verified.event_log_sha256,
    event_log_line_count: verified.event_log_line_count,
    source_event_count: verified.source_events,
  }
  return {
    payload,
    payloadBytes: fs.readFileSync(payloadPath),
    proof,
    verified,
    meta,
  }
}
