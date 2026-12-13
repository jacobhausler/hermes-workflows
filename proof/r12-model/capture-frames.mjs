#!/usr/bin/env node
// Independent exact-frame capture and DOM/pixel witness for R12 O-3.
import assert from 'node:assert/strict'
import { createHash } from 'node:crypto'
import { spawn, spawnSync } from 'node:child_process'
import { createServer } from 'node:http'
import fs, { mkdirSync, mkdtempSync, readFileSync, rmSync, writeFileSync } from 'node:fs'
import os from 'node:os'
import path from 'node:path'
import { fileURLToPath, pathToFileURL } from 'node:url'
import { inspectSource } from './source-bound.mjs'
import { generateFreshDemoSteer, FRAME11_PAYLOAD_ROUTE } from '../capture/fresh-demo-steer.mjs'

const here = path.dirname(fileURLToPath(import.meta.url))
const root = path.resolve(here, '../..')
const outRoot = process.env.R12_MODEL_OUT
const chromePath = process.env.CHROME
const workTmp = process.env.TMPDIR
const expectedChrome = '/opt/hermes/tools/chromium-1254/chrome-linux64/chrome'
const delay = ms => new Promise(resolve => setTimeout(resolve, ms))
const sha256 = bytes => createHash('sha256').update(bytes).digest('hex')

assert.ok(process.version.startsWith('v26.'), `Node 26 is required; got ${process.version}`)
assert.equal(path.resolve(chromePath || ''), expectedChrome, 'the pinned Chrome binary must be used')
assert.ok(workTmp?.startsWith('/home/hermes/.hermes/work/'), 'TMPDIR must be private and under the estate work root')
assert.ok(outRoot?.startsWith('/home/hermes/.hermes/workflows/20261213-041131-rc11-r12-residuals/work/identity/'),
  'proof receipts must stay in the durable identity work directory')

mkdirSync(outRoot, { recursive: true })
assert.equal(fs.readdirSync(outRoot).length, 0, `proof output must start empty: ${outRoot}`)
const frameDir = path.join(outRoot, 'frames')
mkdirSync(frameDir)

const source = await inspectSource({ repoRoot: root })
const generatedDir = path.join(outRoot, 'frame11-source')
const fresh = generateFreshDemoSteer({ repoRoot: root, outDir: generatedDir,
  python: process.env.PYTHON || '/usr/local/bin/python3' })

const mime = new Map([
  ['.html', 'text/html; charset=utf-8'], ['.mjs', 'text/javascript; charset=utf-8'],
  ['.js', 'text/javascript; charset=utf-8'], ['.css', 'text/css; charset=utf-8'],
  ['.json', 'application/json; charset=utf-8'], ['.png', 'image/png'], ['.svg', 'image/svg+xml']
])
const server = createServer((req, res) => {
  try {
    const url = new URL(req.url || '/', 'http://127.0.0.1')
    if (url.pathname === FRAME11_PAYLOAD_ROUTE) {
      res.writeHead(200, { 'content-type': 'application/json; charset=utf-8', 'cache-control': 'no-store' })
      res.end(fresh.payloadBytes)
      return
    }
    const pathname = decodeURIComponent(url.pathname)
    const relative = path.normalize(pathname).replace(/^[/\\]+/, '')
    const filename = path.resolve(root, relative)
    if (filename !== root && !filename.startsWith(root + path.sep)) {
      res.writeHead(403); res.end('forbidden'); return
    }
    const bytes = readFileSync(filename)
    res.writeHead(200, { 'content-type': mime.get(path.extname(filename)) || 'application/octet-stream',
      'cache-control': 'no-store', 'access-control-allow-origin': '*' })
    res.end(bytes)
  } catch (error) {
    res.writeHead(error?.code === 'ENOENT' ? 404 : 500)
    res.end(String(error?.message || error))
  }
})
await new Promise((resolve, reject) => {
  server.once('error', reject)
  server.listen(0, '127.0.0.1', resolve)
})
const port = server.address().port

const profile = mkdtempSync(path.join(workTmp, 'r12-cdp-'))
const chrome = spawn(chromePath, [
  '--headless', '--no-sandbox', '--disable-gpu', '--disable-dev-shm-usage',
  '--force-device-scale-factor=1', '--no-first-run', '--no-default-browser-check',
  '--disable-background-networking', `--user-data-dir=${profile}`,
  '--remote-debugging-port=0', '--window-size=1440,1000', 'about:blank'
], { env: process.env, stdio: ['ignore', 'ignore', 'pipe'] })
let chromeStderr = ''
chrome.stderr.on('data', chunk => { chromeStderr = (chromeStderr + chunk.toString()).slice(-16000) })
let ws
let pending = new Map()
let nextId = 0
const requests = []

async function waitForDebugEndpoint () {
  const end = Date.now() + 15000
  while (Date.now() < end) {
    const match = /DevTools listening on (ws:\/\/[^\s]+)/.exec(chromeStderr)
    if (match) return match[1]
    if (chrome.exitCode != null) throw new Error(`Chrome exited before CDP: ${chromeStderr}`)
    await delay(50)
  }
  throw new Error(`Chrome did not expose CDP: ${chromeStderr}`)
}

async function pageTarget (cdpPort) {
  const end = Date.now() + 10000
  let lastError
  while (Date.now() < end) {
    try {
      const targets = await (await fetch(`http://127.0.0.1:${cdpPort}/json/list`)).json()
      const page = targets.find(t => t.type === 'page' && t.webSocketDebuggerUrl)
      if (page) return page
    } catch (error) { lastError = error }
    await delay(100)
  }
  throw new Error(`no CDP page target${lastError ? `: ${lastError}` : ''}`)
}

function command (method, params = {}) {
  const id = ++nextId
  return new Promise((resolve, reject) => {
    pending.set(id, { resolve, reject, method })
    ws.send(JSON.stringify({ id, method, params }))
  })
}

function evaluate (expression) {
  return command('Runtime.evaluate', { expression, returnByValue: true, awaitPromise: true })
    .then(result => {
      if (result.exceptionDetails) throw new Error(result.exceptionDetails.text || 'page evaluation failed')
      return result.result?.value
    })
}

async function waitReady (state) {
  const end = Date.now() + 45000
  let last
  while (Date.now() < end) {
    last = await evaluate(`(() => ({ready: document.documentElement.getAttribute('data-fx-ready'),
      errors: [...document.querySelectorAll('.wf-fixture-toast.err')].map(x => x.textContent),
      appNodes: document.querySelector('#app')?.children.length || 0}))()`)
    if (last.ready === state) {
      assert.deepEqual(last.errors, [], 'fixture reports no visible bootstrap error')
      assert.ok(last.appNodes > 0, 'fixture content is mounted')
      return last
    }
    await delay(100)
  }
  throw new Error(`fixture ${state} did not reach ready: ${JSON.stringify(last)}`)
}

const expectedExecution = JSON.stringify(source.h3.expected_execution)
async function installSourceBoundListSummary () {
  const expression = `(async () => {
    const sdk = await import('/proof/capture/stubs/sdk.mjs')
    const execution = ${expectedExecution}
    const before = sdk.backend.list.runs.find(row => row && row.id === 'demo-model')
    if (!before) throw new Error('source-bound fixture census has no demo-model row')
    const hold = sdk.backend.list.runs.find(row => row && row.id === 'demo-hold')
    if (!hold || hold.execution) throw new Error('demo-hold must remain an unknown/ambiguous summary')
    sdk.backend.list = { ...sdk.backend.list, runs: sdk.backend.list.runs.map(row =>
      row && row.id === 'demo-model' ? { ...row, execution } : row) }
    window.__r12SummaryProjection = { run_id: 'demo-model', execution }
    sdk.schedule()
    await new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve)))
    return { demo_model: sdk.backend.list.runs.find(row => row?.id === 'demo-model').execution,
      demo_hold_execution: sdk.backend.list.runs.find(row => row?.id === 'demo-hold').execution || null }
  })()`
  const output = await evaluate(expression)
  assert.deepEqual(output.demo_model, source.h3.expected_execution)
  assert.equal(output.demo_hold_execution, null)
  return output
}

async function navigate (params) {
  const query = new URLSearchParams(params).toString()
  const url = `http://127.0.0.1:${port}/proof/capture/index.html?${query}`
  await command('Page.navigate', { url })
  return url
}

async function capture04 () {
  const ref = source.reference_frames['04-gate-answering.png']
  const url = await navigate(ref.params)
  const ready = await waitReady(ref.params.state)
  const summary = await installSourceBoundListSummary()
  const scene = await evaluate(`(() => {
    const rows = [...document.querySelectorAll('[data-row-key="demo-model"]')]
    const candidates = rows.map(row => {
      const chip = row.querySelector('[data-model="served"]')
      if (!chip) return null
      const rect = chip.getBoundingClientRect()
      const style = getComputedStyle(chip)
      return { row_text: row.innerText, model_text: chip.innerText,
        aria_label: chip.getAttribute('aria-label'), title: chip.title,
        visible: rect.width > 0 && rect.height > 0 && style.display !== 'none' && style.visibility !== 'hidden',
        rect: { x: rect.x, y: rect.y, width: rect.width, height: rect.height } }
    }).filter(Boolean)
    return { ready: document.documentElement.getAttribute('data-fx-ready'), rows: candidates,
      answer: window.__fxEvidence?.answering || null }
  })()`)
  assert.equal(scene.ready, 'gate-answering')
  assert.ok(scene.rows.length > 0, 'the exact demo-model census row paints the served label')
  assert.ok(scene.rows.every(row => row.visible && row.model_text.includes('serving')))
  assert.ok(scene.rows.some(row => row.model_text.includes('meridian-reasoner-5-5')))
  assert.equal(scene.answer?.mock_post_calls, 1, 'the fixture records one in-process answer replay')
  assert.equal(scene.answer?.pending, true, 'the fixture keeps the answer pending')
  const postRequests = requests.filter(r => r.method === 'POST')
  assert.deepEqual(postRequests, [], 'the capture made no HTTP POST request')
  const screenshot = await command('Page.captureScreenshot', { format: 'png', fromSurface: true, captureBeyondViewport: false })
  const image = Buffer.from(screenshot.data, 'base64')
  const imagePath = path.join(frameDir, '04-gate-answering.png')
  writeFileSync(imagePath, image)
  return { frame: '04-gate-answering.png', url, ready, scene, summary,
    screenshot: { path: imagePath, sha256: sha256(image), bytes: image.length }, post_requests: postRequests }
}

async function capture21 () {
  const ref = source.reference_frames['21-motion-budget.png']
  const url = await navigate(ref.params)
  const ready = await waitReady(ref.params.state)
  const summary = await installSourceBoundListSummary()
  const scene = await evaluate(`(() => {
    const head = document.querySelector('.wf-rec-head')
    const runSummary = document.querySelector('.wf-rec-summary')
    const body = document.querySelector('.wf-rec-body')
    const regions = [head, runSummary, body].filter(Boolean)
    const modelLabels = regions.flatMap(region => [...region.querySelectorAll('[data-model]')].map(el => ({
      label: el.getAttribute('aria-label') || el.textContent, region: region.className })))
    const targetNodes = body ? [...body.querySelectorAll('[data-node]')]
      .filter(el => ['plan','lanes','summarize','ship','archive','sign'].includes(el.getAttribute('data-node')))
      .map(el => ({ node: el.getAttribute('data-node'), text: el.textContent.trim(),
        models: [...el.querySelectorAll('[data-model]')].map(x => x.textContent.trim()) })) : []
    return { ready: document.documentElement.getAttribute('data-fx-ready'),
      header: head?.innerText || '', summary: runSummary?.innerText || '',
      body_text: body?.innerText || '', model_labels_in_record: modelLabels, target_nodes: targetNodes,
      record_regions: regions.map(region => region.className) }
  })()`)
  assert.equal(scene.ready, 'fleet')
  assert.ok(scene.header.includes('Isolated review workflow'), 'the selected run is demo-hold')
  assert.ok(scene.header.toLowerCase().includes('held'))
  assert.deepEqual(scene.model_labels_in_record, [], 'the selected record header, summary, and graph carry no model label')
  assert.ok(scene.body_text.includes('plan') && scene.body_text.includes('summarize') && scene.body_text.includes('archive'))
  assert.ok(scene.summary.length > 0, 'the run-level summary is present')
  const screenshot = await command('Page.captureScreenshot', { format: 'png', fromSurface: true, captureBeyondViewport: false })
  const image = Buffer.from(screenshot.data, 'base64')
  const imagePath = path.join(frameDir, '21-motion-budget.png')
  writeFileSync(imagePath, image)
  return { frame: '21-motion-budget.png', url, ready, scene, summary,
    screenshot: { path: imagePath, sha256: sha256(image), bytes: image.length } }
}

let result
let cdpPort
let browserProduct
try {
  const endpoint = await waitForDebugEndpoint()
  cdpPort = Number(new URL(endpoint).port)
  const target = await pageTarget(cdpPort)
  ws = new WebSocket(target.webSocketDebuggerUrl)
  await new Promise((resolve, reject) => {
    ws.addEventListener('open', resolve, { once: true })
    ws.addEventListener('error', reject, { once: true })
  })
  ws.addEventListener('message', event => {
    const message = JSON.parse(event.data)
    if (message.method === 'Network.requestWillBeSent') {
      requests.push({ method: message.params.request.method, url: message.params.request.url })
    }
    if (message.id == null) return
    const slot = pending.get(message.id)
    if (!slot) return
    pending.delete(message.id)
    if (message.error) slot.reject(new Error(`${slot.method}: ${message.error.message}`))
    else slot.resolve(message.result || {})
  })
  await command('Page.enable')
  await command('Runtime.enable')
  await command('Network.enable')
  await command('Emulation.setDeviceMetricsOverride', { width: 1440, height: 1000, deviceScaleFactor: 1, mobile: false })
  await command('Emulation.setEmulatedMedia', { features: [
    { name: 'prefers-color-scheme', value: 'dark' },
    { name: 'prefers-reduced-motion', value: 'no-preference' }
  ] })
  const browserInfo = await (await fetch(`http://127.0.0.1:${cdpPort}/json/version`)).json()
  browserProduct = browserInfo.Browser
  assert.match(browserProduct, /^Chrome\//)

  const frames = []
  frames.push(await capture04())
  requests.length = 0
  frames.push(await capture21())
  const nonLoopback = requests.filter(r => !/^https?:\/\/(127\.0\.0\.1|localhost)(:|\/)/.test(r.url))
  assert.deepEqual(nonLoopback, [], 'fixture page issued no non-loopback requests')
  result = {
    kind: 'r12-o3-exact-frame-browser-proof', status: 'PASS', head: source.head,
    actual_host: false, independent_driver: true, shared_capture_driver_modified: false,
    runtime: { node: process.version, chrome: browserProduct, chrome_path: path.resolve(chromePath),
      cdp: 'ephemeral', viewport: { width: 1440, height: 1000, deviceScaleFactor: 1 },
      theme: 'dark', reduced_motion: 'no-preference' },
    source_bound: source,
    fresh_demo_steer: fresh.meta,
    frames, non_loopback_requests: nonLoopback
  }
  writeFileSync(path.join(outRoot, 'source-bound.json'), JSON.stringify(source, null, 2) + '\n')
  writeFileSync(path.join(outRoot, 'r12-model-proof.json'), JSON.stringify(result, null, 2) + '\n')
  process.stdout.write(JSON.stringify({ status: result.status, head: result.head, browser: browserProduct,
    frames: frames.map(row => ({ frame: row.frame, screenshot: row.screenshot, model_labels: row.scene.model_labels_in_record ?? row.scene.rows })) ,
    proof: path.join(outRoot, 'r12-model-proof.json') }, null, 2) + '\n')
} finally {
  try { ws?.close() } catch {}
  try { server.close() } catch {}
  if (chrome.exitCode == null) {
    chrome.kill('SIGTERM')
    await Promise.race([new Promise(resolve => chrome.once('exit', resolve)), delay(5000)])
    if (chrome.exitCode == null) chrome.kill('SIGKILL')
  }
  rmSync(profile, { recursive: true, force: true })
}
