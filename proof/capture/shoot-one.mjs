#!/usr/bin/env node
// Capture one fixture viewport only after CDP observes the completed scene.
import fs from 'node:fs'
import os from 'node:os'
import path from 'node:path'
import { spawn } from 'node:child_process'

const [chrome, url, expectedState, widthRaw, heightRaw, budgetRaw, pngPath] = process.argv.slice(2)
const width = Number(widthRaw)
const height = Number(heightRaw)
const budget = Number(budgetRaw)
const failures = []
let chromeProc
let ws
let profile
let stderr = ''
let output = { ok: false, scene: { ready: false, ready_state: null, app_nodes: 0, error: '' }, failures }

const delay = ms => new Promise(resolve => setTimeout(resolve, ms))

function requireArgs() {
  if (!chrome || !url || !expectedState || !Number.isInteger(width) || !Number.isInteger(height)
      || !Number.isFinite(budget) || budget < 1 || !pngPath) {
    throw new Error('usage: shoot-one.mjs CHROME URL STATE WIDTH HEIGHT READY_TIMEOUT_MS PNG')
  }
}

async function waitForDebugPort() {
  return new Promise((resolve, reject) => {
    let buffer = ''
    let settled = false
    const timer = setTimeout(() => {
      settled = true
      reject(new Error('Chrome did not expose a CDP endpoint'))
    }, Math.min(15000, Math.max(5000, budget)))
    const fail = error => {
      if (settled) return
      settled = true
      clearTimeout(timer)
      reject(error)
    }
    chromeProc.stderr.on('data', chunk => {
      buffer = (buffer + chunk.toString()).slice(-12000)
      const match = buffer.match(/DevTools listening on (ws:\/\/[^\s]+)/)
      if (match && !settled) {
        settled = true
        clearTimeout(timer)
        resolve(match[1])
      }
    })
    chromeProc.once('error', fail)
    chromeProc.once('exit', code => fail(new Error(`Chrome exited before CDP startup (${code})`)))
  })
}

async function getPageTarget(port) {
  const deadline = Date.now() + 10000
  let lastError
  while (Date.now() < deadline) {
    try {
      const response = await fetch(`http://127.0.0.1:${port}/json/list`)
      const targets = await response.json()
      const page = targets.find(target => target.type === 'page' && target.webSocketDebuggerUrl)
      if (page) return page
    } catch (error) {
      lastError = error
    }
    await delay(100)
  }
  throw new Error(`CDP page target did not appear${lastError ? `: ${lastError}` : ''}`)
}

function connectCdp(endpoint) {
  return new Promise((resolve, reject) => {
    ws = new WebSocket(endpoint)
    let nextId = 0
    const pending = new Map()
    ws.addEventListener('open', () => {
      resolve(async (method, params = {}) => {
        const id = ++nextId
        const response = new Promise((res, rej) => pending.set(id, { res, rej }))
        ws.send(JSON.stringify({ id, method, params }))
        return response
      }, { once: true })
    }, { once: true })
    ws.addEventListener('error', () => reject(new Error('CDP WebSocket failed to open')), { once: true })
    ws.addEventListener('message', event => {
      let message
      try { message = JSON.parse(String(event.data)) } catch { return }
      if (!message.id || !pending.has(message.id)) return
      const request = pending.get(message.id)
      pending.delete(message.id)
      if (message.error) request.rej(new Error(message.error.message || JSON.stringify(message.error)))
      else request.res(message.result)
    })
    ws.addEventListener('close', () => {
      for (const request of pending.values()) request.rej(new Error('CDP WebSocket closed'))
      pending.clear()
    })
  })
}

async function evaluate(send, expression) {
  const response = await send('Runtime.evaluate', {
    expression,
    returnByValue: true,
    awaitPromise: true,
  })
  if (response.exceptionDetails) {
    throw new Error(response.exceptionDetails.text || 'page evaluation failed')
  }
  return response.result?.value
}

async function run() {
  requireArgs()
  profile = fs.mkdtempSync(path.join(os.tmpdir(), 'rc11-shoot-'))
  chromeProc = spawn(chrome, [
    '--headless', '--no-sandbox', '--disable-gpu', '--disable-dev-shm-usage',
    '--hide-scrollbars', '--force-device-scale-factor=1', '--remote-debugging-port=0',
    `--user-data-dir=${profile}`, `--window-size=${width},${height}`, 'about:blank',
  ], { stdio: ['ignore', 'ignore', 'pipe'] })
  chromeProc.stderr.on('data', chunk => { stderr = (stderr + chunk.toString()).slice(-12000) })

  const browserEndpoint = await waitForDebugPort()
  const port = new URL(browserEndpoint).port
  const target = await getPageTarget(port)
  const send = await connectCdp(target.webSocketDebuggerUrl)
  await send('Page.enable')
  await send('Runtime.enable')
  await send('Emulation.setDeviceMetricsOverride', {
    width, height, deviceScaleFactor: 1, mobile: false,
  })
  await send('Page.navigate', { url })

  const deadline = Date.now() + budget
  let scene = null
  const probe = `(() => {
    const app = document.getElementById('app')
    return {
      ready_state: window.__fxReady ?? null,
      ready_attr: document.documentElement.getAttribute('data-fx-ready'),
      app_nodes: app ? app.querySelectorAll('*').length + 1 : 0,
      app_text: app ? (app.innerText || '').slice(0, 2000) : '',
      error: document.querySelector('.wf-fixture-toast.err')?.innerText || '',
    }
  })()`
  while (Date.now() < deadline) {
    scene = await evaluate(send, probe)
    if (scene?.error || (scene?.ready_state === expectedState && scene?.ready_attr === expectedState)) break
    await delay(100)
  }
  scene ||= { ready_state: null, ready_attr: null, app_nodes: 0, app_text: '', error: '' }

  if (scene.ready_state !== expectedState || scene.ready_attr !== expectedState) {
    failures.push(`ready marker ${JSON.stringify(scene.ready_state)} / attr ${JSON.stringify(scene.ready_attr)} != ${JSON.stringify(expectedState)}`)
  }
  if (scene.app_nodes < 2) failures.push('fixture app has no rendered scene content')
  if (scene.error) failures.push(`fixture error banner: ${scene.error}`)
  if (expectedState === 'empty') {
    if (!scene.app_text.includes('No runs yet.')) failures.push("empty scene is missing 'No runs yet.'")
    if (!scene.app_text.includes('Refresh')) failures.push('empty scene is missing its Refresh control')
  }

  // Keep a screenshot for both successful shots and deliberate missing-route tests.
  try {
    const captured = await send('Page.captureScreenshot', { format: 'png', fromSurface: true })
    fs.writeFileSync(pngPath, Buffer.from(captured.data, 'base64'))
  } catch (error) {
    failures.push(`screenshot capture failed: ${error.message}`)
  }
  output = {
    ok: failures.length === 0,
    scene: {
      ready: failures.length === 0,
      ready_state: scene.ready_state,
      ready_attr: scene.ready_attr,
      app_nodes: scene.app_nodes,
      app_text: scene.app_text,
      error: scene.error,
    },
    failures,
  }
}

try {
  await run()
} catch (error) {
  failures.push(error?.stack || String(error))
  output = {
    ok: false,
    scene: output.scene,
    failures,
    chrome_stderr: stderr.slice(-2000),
  }
} finally {
  if (ws && ws.readyState === WebSocket.OPEN) ws.close()
  if (chromeProc && chromeProc.exitCode === null && chromeProc.signalCode === null) {
    chromeProc.kill('SIGTERM')
    await Promise.race([
      new Promise(resolve => chromeProc.once('exit', resolve)),
      delay(2000),
    ])
    if (chromeProc.exitCode === null && chromeProc.signalCode === null) chromeProc.kill('SIGKILL')
  }
  if (profile) fs.rmSync(profile, { recursive: true, force: true })
}

output.chrome_stderr = stderr.slice(-2000)
process.stdout.write(JSON.stringify(output))
if (!output.ok) process.exitCode = 1
