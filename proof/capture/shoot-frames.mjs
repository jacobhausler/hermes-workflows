// RC11 re-roll frame driver — renders the 27 FINALPACK frame counterparts.
//
// Why a second driver beside shoot.py: the frame states need per-frame
// viewport (640/720/792/1440/2560), light-context and prefers-reduced-motion
// EMULATION, and an in-page token probe recorded into the manifest BEFORE any
// screenshot — all CDP-only (old-headless --screenshot cannot emulate media
// and cannot answer getComputedStyle). Pattern follows probe-cdp.mjs: raw
// WebSocket CDP, no dependencies; Node >= 22 for global WebSocket.
//
//   node proof/capture/shoot-frames.mjs --out DIR [--only frame.png ...]
//   CHROME=/path/to/chrome node proof/capture/shoot-frames.mjs --out DIR
//
// Writes one PNG per staged frame + manifest.json (head, plugin sha256,
// browser version, token probe, one row per frame). A frame whose staging
// throws is recorded with shot:null and the reason — never faked.
import { spawn } from 'node:child_process'
import fs from 'node:fs'
import http from 'node:http'
import path from 'node:path'
import crypto from 'node:crypto'

const ROOT = process.cwd()
const OUT = (() => {
  const i = process.argv.indexOf('--out')
  if (i < 0 || !process.argv[i + 1]) throw new Error('usage: shoot-frames.mjs --out DIR')
  return path.resolve(process.argv[i + 1])
})()
const ONLY = (() => {
  const i = process.argv.indexOf('--only')
  return i < 0 ? null : new Set(process.argv.slice(i + 1))
})()
const CH = process.env.CHROME || '/opt/hermes/tools/chromium-1254/chrome-linux64/chrome'

// One row per FINALPACK target frame. `state` rides boot.mjs's ?state=
// contract; viewport/theme/motion mirror the frame spec (reskin/specs/*.md).
// Sheets that are not one UI state carry closest:true — the rendered state is
// the closest static truth, labelled in notes, never a composite lie.
const D = { w: 1440, h: 1000 }
export const FRAMES = [
  { frame: '01-fleet-dark.png', state: 'fleet', ...D, theme: 'dark',
    notes: 'fleet landing, dark: run-derived counts on the filter chips, held/interrupted/finished '
      + 'groups with a failed row, the held row answering inline, composer tray held collapsed '
      + '(CG-1/CG-2/CG-3/CG-4 fixture lap)' },
  { frame: '02-fleet-light.png', state: 'fleet', ...D, theme: 'light',
    notes: 'same fleet state under the RC11 light host vars (theme=light fixture override)' },
  { frame: '03-gate-held.png', state: 'gate-held', run: 'demo-hold', ...D, theme: 'dark',
    notes: 'the held row Answer\u2026 control opens the gate modal OVER THE LANDING (no record '
      + 'navigation): question + enabled options, unanswered (CG-1)' },
  { frame: '04-gate-answering.png', state: 'gate-answering', run: 'demo-hold', ...D, theme: 'dark', hang: true,
    notes: 'approve clicked with the gate door hanging: pending tier, options disabled while the POST is in flight' },
  { frame: '05-gate-answered-receipt.png', state: 'gate-answered', run: 'demo-hold', ...D, theme: 'dark',
    notes: 'approve answered inline on the record page: receipt-in-place + ledger line' },
  { frame: '06-toast.png', state: 'toast', run: 'demo-hold', ...D, theme: 'dark',
    notes: 'gate answered through the row door: host.notify resume toast (fixture stand-in renders the plugin action row)' },
  { frame: '07-toast-click-through.png', state: 'toast-clicked', run: 'demo-hold', ...D, theme: 'dark',
    notes: 'toast action clicked: gateViewAction selects the run/gate and host.navigate records the hash' },
  { frame: '08-retry-before-inert.png', state: 'error', run: 'demo-hold', ...D, theme: 'dark',
    notes: 'data-wins-over-error BEFORE half: cached census under a failed refetch, clickable — stale · retry chip. The bench tri-state specimen (malformed-id INERT column) is not one plugin state' },
  { frame: '09-retry-after.png', state: 'error-retry', run: 'demo-hold', open: true, ...D, theme: 'dark',
    notes: 'retry clicked over the held record: re-walk answers the same cache, the stale chip clears — cache retained on screen, no fabricated success' },
  { frame: '10-fanstrip-24.png', state: 'fanstrip', run: 'demo-fan24', node: 'fan', ...D, theme: 'dark',
    notes: '::workflow directive card expanded, fan node pill clicked open: all 24 item rows (demo-fan24)' },
  { frame: '11-steer-queued.png', state: 'panel', run: 'demo-steer', node: 'tune', ...D, theme: 'dark',
    notes: 'NodePanel dive on the running node: steer ledger rows (queued/baked/consumed)' },
  { frame: '12-budget-death.png', state: 'budge', run: 'demo-budge', ...D, theme: 'dark',
    notes: 'partial run closed at the budget cap, INERT · budget badge' },
  { frame: '13-stale-runner.png', state: 'fleet', run: 'demo-stale', open: true, ...D, theme: 'dark',
    notes: 'interrupted run whose runner died mid-run (demo-stale selected; row lands in the Interrupted group)' },
  { frame: '14-empty.png', state: 'empty', ...D, theme: 'dark',
    notes: 'empty census: pane No runs + page Nothing to watch' },
  { frame: '15-skeleton.png', state: 'skeleton', ...D, theme: 'dark',
    notes: 'cold mount: census answers pending, skeleton rows, unavailable-not-zero' },
  { frame: '16-sparse-canvas-fixed-12-at-2560.png', state: 'fleet', run: 'demo-sparse12', open: true, w: 2560, h: 1200, theme: 'dark',
    notes: '12-node graph at 2560 viewport (demo-sparse12), whole graph inside the band' },
  { frame: '17-tray-expanded.png', state: 'tray-expanded', run: 'demo-hold', ...D, theme: 'dark',
    notes: 'composer-strip tray row expanded (node strip disclosure clicked)' },
  { frame: '18-inchat-expanded.png', state: 'inchat-expanded', run: 'demo-hold', ...D, theme: 'dark',
    notes: '::workflow directive card expanded in place in transcript chrome' },
  { frame: '19-lifecycle-gallery.png', state: 'fleet', run: 'demo-sparse12', open: true, ...D, theme: 'dark', closest: true,
    notes: 'CLOSEST STATIC STATE: the bench gallery is a multi-specimen sheet; rendered as the 12-node sweep whose nodes span the registered tone table on the live canvas' },
  { frame: '20-ladder.png', state: 'panel', run: 'demo-hold', node: 'lanes', ...D, theme: 'dark', closest: true,
    notes: 'CLOSEST STATIC STATE: the ladder is a three-tier specimen; rendered as the NodePanel drawer (Complete tier) over the record' },
  { frame: '21-motion-budget.png', state: 'fleet', ...D, theme: 'dark',
    unsupported: 'motion instrument, not one UI state: the budget is only observable over time, and at this head the hoisted admitted animation classes resolve to animation-name none under BOTH no-preference and reduce (measured per frame via the motion_probe this driver records) — a still cannot express it and the closest static render is a pixel-copy of 01 (the prior lap\'s lookalike). Needs the live app (SHOOT.md, Not proven by this fixture).' },
  { frame: '22-reduced-motion.png', state: 'fleet', run: 'demo-steer', open: true, ...D, theme: 'dark', motion: 'reduce',
    notes: 'genuine reduced-motion rendering of the RUNNING scene (demo-steer record) under prefers-reduced-motion: reduce emulation: matchMedia true, admitted classes resolve to none — the calm render, pixels of its own; motion_probe carries the proof' },
  { frame: '23-fleet-640.png', state: 'fleet', w: 640, h: 1024, theme: 'dark',
    notes: 'no-wrap band at 640: rail tier — 13px two-line rows, no ledger, no provenance, count line instead of chips' },
  { frame: '24-fleet-720.png', state: 'fleet', w: 720, h: 1024, theme: 'dark',
    notes: 'responsive band at 720: compact tier — ledger as one 11px tabular value line, trailing ›, chips on one scroll line' },
  { frame: '25-fleet-792.png', state: 'fleet', w: 792, h: 1024, theme: 'dark',
    notes: 'ding-width band at 792: compact tier at the dock width' },
  { frame: '26-graph-empty.png', state: 'fleet', run: 'demo-nograph', open: true, ...D, theme: 'dark',
    notes: 'record page for a run with no published graph: No graph yet' },
  { frame: 'fleet-filmstrip.png', state: 'fleet', w: 2400, h: 300, theme: 'dark', closest: true,
    notes: 'CLOSEST STATIC STATE: the filmstrip is five frames of the running-row pulse; rendered as the fleet band at 2400x300, still' }
]

const MIME = { '.html': 'text/html', '.mjs': 'text/javascript', '.js': 'text/javascript', '.css': 'text/css', '.png': 'image/png' }
const srv = http.createServer((req, res) => {
  const f = path.join(ROOT, decodeURIComponent(req.url.split('?')[0]))
  fs.readFile(f, (e, b) => e ? (res.writeHead(404), res.end()) : (res.writeHead(200, { 'content-type': MIME[path.extname(f)] || 'text/plain' }), res.end(b)))
})
await new Promise(r => srv.listen(0, '127.0.0.1', r))
const port = srv.address().port

const chrome = spawn(CH, ['--headless', '--no-sandbox', '--disable-gpu', '--disable-dev-shm-usage',
  '--hide-scrollbars', '--force-device-scale-factor=1', '--remote-debugging-port=9333', '--window-size=1440,1000', 'about:blank'])
await new Promise(r => setTimeout(r, 1500))
const targets = await (await fetch('http://127.0.0.1:9333/json')).json()
const page = targets.find(t => t.type === 'page')
const ws = new WebSocket(page.webSocketDebuggerUrl)
await new Promise(r => { ws.onopen = r })
let id = 0
const pend = new Map()
const send = (m, p = {}) => new Promise((res, rej) => { const i = ++id; pend.set(i, res); ws.send(JSON.stringify({ id: i, method: m, params: p })) })
ws.onmessage = e => { const o = JSON.parse(e.data); if (o.id && pend.has(o.id)) { pend.get(o.id)(o.result); pend.delete(o.id) } }
const evalJson = async expr => {
  const out = await send('Runtime.evaluate', { expression: expr, returnByValue: true })
  if (out.exceptionDetails) throw new Error('probe threw: ' + JSON.stringify(out.exceptionDetails.exception?.description || out.exceptionDetails.text))
  return out.result?.value
}

const PROBE = `(() => {
  const root = document.querySelector('.wf-rc11-root')
  const cs = root ? getComputedStyle(root) : null
  const pick = n => cs ? (cs.getPropertyValue(n) || '').trim() : null
  const ruleCount = s => { try { return s.cssRules.length } catch (e) { return 'ERR:' + e.name } }
  const sheets = [...document.styleSheets].map(s => ({
    tag: s.ownerNode && s.ownerNode.tagName || null,
    id: s.ownerNode && s.ownerNode.id || null,
    dataHref: s.ownerNode && s.ownerNode.dataset && s.ownerNode.dataset.href || null,
    href: s.href, rules: ruleCount(s) }))
  const pluginSheets = [...document.querySelectorAll('style[data-plugin]')].map(el => ({
    dataHref: el.dataset.href || null, hasHrefAttr: el.hasAttribute('href'), rules: ruleCount(el.sheet) }))
  const toasts = [...document.querySelectorAll('.wf-fixture-toast')].map(t => t.textContent.slice(0, 160))
  const admitted = ['wf-attention', 'wf-pulse-fresh', 'wf-pulse-quiet', 'wf-route-draw', 'wf-settle-failed', 'wf-settle-done', 'wf-collection-fold']
  const anims = {}
  for (const c of admitted) {
    const els = document.querySelectorAll('.' + c)
    if (els.length) anims[c] = getComputedStyle(els[0]).animationName
  }
  return JSON.stringify({ pluginRootFound: !!root,
    wf_canvas: pick('--wf-canvas'), wf_recessed: pick('--wf-recessed'), wf_hairline: pick('--wf-hairline'),
    reduced: !!(globalThis.matchMedia && globalThis.matchMedia('(prefers-reduced-motion: reduce)').matches),
    anims,
    styleSheetCount: sheets.length, sheets, pluginSheets, toasts })
})()`

// ---- head + plugin identity + browser ------------------------------------------
const head = (await import('node:child_process')).execSync('git rev-parse HEAD', { cwd: ROOT }).toString().trim()
// The capture-tree pin (RC11 p1 identity law): the fixture that RAN must be
// named by its tree at the head, not just by the head. Recovered post-hoc at
// the prior lap; pinned at the source from here.
const captureTree = (await import('node:child_process')).execSync('git rev-parse HEAD:proof/capture', { cwd: ROOT }).toString().trim()
const pluginSha = crypto.createHash('sha256').update(fs.readFileSync(path.join(ROOT, 'desktop/plugin.js'))).digest('hex')
const ver = await send('Browser.getVersion')

// ---- token probe BEFORE any screenshot (state=fleet, plain mount) ----------------
const probeUrl = `http://127.0.0.1:${port}/proof/capture/index.html?state=fleet&run=demo-hold`
await send('Emulation.setDeviceMetricsOverride', { width: 1440, height: 1000, deviceScaleFactor: 1, mobile: false })
await send('Emulation.setEmulatedMedia', { features: [{ name: 'prefers-color-scheme', value: 'dark' }, { name: 'prefers-reduced-motion', value: 'no-preference' }] })
await send('Page.navigate', { url: probeUrl })
let readyState = null
for (let i = 0; i < 60; i++) {
  readyState = await evalJson('window.__fxReady || null')
  if (readyState) break
  await new Promise(r => setTimeout(r, 150))
}
const tokenProbe = JSON.parse(await evalJson(PROBE))
tokenProbe.mount_ready = readyState || 'TIMEOUT'
tokenProbe.probe_url = probeUrl.replace(`${port}`, 'PORT')
const tokensLive = !!(tokenProbe.pluginRootFound && tokenProbe.wf_canvas && tokenProbe.wf_recessed &&
  tokenProbe.wf_hairline && tokenProbe.pluginSheets.some(s => typeof s.rules === 'number' && s.rules > 0 && !s.hasHrefAttr))

// ---- frame loop -------------------------------------------------------------------
fs.mkdirSync(OUT, { recursive: true })
const rows = []
for (const f of FRAMES) {
  if (ONLY && !ONLY.has(f.frame)) continue
  if (f.unsupported) {
    rows.push({
      frame: f.frame, shot: null, state: f.state, viewport: { w: f.w, h: f.h },
      theme: f.theme, motion: f.motion || 'no-preference', closest: !!f.closest,
      unsupported: f.unsupported, browser_product: ver.product, notes: f.notes || ''
    })
    console.log('skip ' + f.frame + '  (unsupported)')
    continue
  }
  const qs = new URLSearchParams({ state: f.state })
  if (f.run) qs.set('run', f.run)
  // RC11 re-roll (cause 1): landing-owned fleet frames pass NO selection; a
  // record-on-purpose frame opts in with open: true.
  if (f.open) qs.set('open', '1')
  if (f.node) qs.set('node', f.node)
  if (f.theme === 'light') qs.set('theme', 'light')
  if (f.hang) qs.set('hang', '1')
  const url = `http://127.0.0.1:${port}/proof/capture/index.html?${qs}`
  await send('Emulation.setDeviceMetricsOverride', { width: f.w, height: f.h, deviceScaleFactor: 1, mobile: false })
  await send('Emulation.setEmulatedMedia', { features: [
    { name: 'prefers-color-scheme', value: f.theme },
    { name: 'prefers-reduced-motion', value: f.motion || 'no-preference' }
  ] })
  await send('Page.navigate', { url })
  let ready = null, probe = null, err = null, png = null
  try {
    for (let i = 0; i < 60 && !ready; i++) {
      ready = await evalJson('window.__fxReady || null')
      if (!ready) await new Promise(r => setTimeout(r, 150))
    }
    if (!ready) throw new Error('fixture never reached __fxReady (staging control missing?)')
    probe = JSON.parse(await evalJson(PROBE))
    const shot = await send('Page.captureScreenshot', { format: 'png' })
    png = path.join(OUT, f.frame)
    fs.writeFileSync(png, Buffer.from(shot.data, 'base64'))
    if (!fs.statSync(png).isFile() || fs.statSync(png).size < 1000) throw new Error('screenshot too small')
  } catch (e) { err = String(e.message || e) }
  rows.push({
    frame: f.frame,
    shot: err || !png ? null : png,
    state: f.state,
    params: Object.fromEntries(qs),
    viewport: { w: f.w, h: f.h },
    theme: f.theme,
    motion: f.motion || 'no-preference',
    closest: !!f.closest,
    browser_product: ver.product,
    notes: err ? `FAILED: ${err}` : f.notes,
    frame_probe: probe && { toasts: probe.toasts, pluginSheetRules: probe.pluginSheets.map(s => s.rules) },
    motion_probe: probe && { reduced: probe.reduced, anims: probe.anims }
  })
  console.log((err ? 'FAIL ' : 'ok   ') + f.frame + (err ? `  ${err}` : ''))
}

const manifest = {
  head,
  capture_tree: captureTree,
  plugin_sha256: pluginSha,
  browser: { product: ver.product, userAgent: ver.userAgent },
  tokens_live: tokensLive,
  token_probe: tokenProbe,
  frames: rows
}
fs.writeFileSync(path.join(OUT, 'manifest.json'), JSON.stringify(manifest, null, 1))
console.log(`manifest: ${path.join(OUT, 'manifest.json')}  (tokens_live=${tokensLive})`)
ws.close(); chrome.kill(); srv.close()
process.exit(rows.some(r => r.frame && (ONLY ? ONLY.has(r.frame) : true) && !r.shot && !r.unsupported && !/skipped/.test(r.notes)) ? 1 : 0)
