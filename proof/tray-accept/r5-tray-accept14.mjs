#!/usr/bin/env node
// RC11 r5 (tray-accept): REVISIONS item 14 acceptance, measured in real Chrome
// against the capture fixture — the browser witness the fix rests on.
//
// This is an EXPLICIT browser proof, not a suite case. It lives under
// proof/ on purpose: scripts/suite.py discovers every tests/test_*.mjs and
// the Forge CI image (.forgejo/image/Dockerfile) ships python + node with no
// browser, so discovery could only mean a red on a missing binary or a
// skip-lie green — no conditional green here. scripts/pack.py ships the same
// glob into the release ZIP, and this witness imports proof-only code the ZIP
// does not carry (the pack-boundary pin tests/test_package_source_only_756.py
// was red at 0d2b0a27 for exactly that). The proof counts when it is run by
// the command below on a browser-pinned seat and its evidence is banked.
//
// Laws proven here (item 14 + the r5-final outstanding list):
//   FLUSH      — expanded tray + run pills share ONE composer-column alignment:
//                the tray's border box equals the composer surface box (x and w)
//                at 640, 720 and 1440, and after a same-page resize in BOTH
//                directions (the reflow legs mirror the driver's reflowTo).
//   CONTAIN    — every pill, node-chain chip, and Open control is fully inside
//                the composer column and the viewport at every width (the
//                baseline pinned pill boxes to 358/346 px and the right border
//                was cut at 640 — REVISIONS: pill must fit).
//   HANDOFF    — every expanded row has exactly one Open; inline gate-answer
//                controls are absent (gate decisions remain on fleet rows).
//   44         — pill group AND its clickable button compute h >= 44 (baseline:
//                the button painted 42 while only the group carried the law).
//   13         — no text leaf inside the tray computes below 13px, INCLUDING
//                the O-3 model chips on the chain pills (baseline: 11 via
//                --wf-micro-label — a product copy-size decision, item 14
//                acceptance: "no text <13px inside the tray"). The global
//                token must stay 11 for every other surface.
//   YIELD      — a name yields space before status or controls at the narrow
//                width: status word + Open stay whole and in view while the
//                name ellipsises (names/facts give up space first).
//   TRUTH      — the caption counts the visible held/partial/running rows in
//                the approved attention-first copy; clean terminal history is
//                absent, and no dangling dash / phantom notices are painted.
//   O3         — the tray chain chip still states served/serving truth with
//                attempt + configured detail riding its title.
//
// Scope honesty: this is the FIXTURE (modeled host contract per SHOOT.md), not
// the installed app; the composer surface here is `.fx-composer-surface` (the
// dock the host's [data-slot='composer-dock'] mounts). Native-slot parity is
// delimitable only by a live-app leg and is NOT claimed here.
//
// Run:  node proof/tray-accept/r5-tray-accept14.mjs [--out EVIDENCE.json]
//       CHROME=<bin> overrides the pinned browser (SHOOT.md tool cache).
//       Explicit browser proof, not a suite case — see README.md beside this
//       file; proof/capture/ stays untouched (verified driver tree).

import { spawn } from 'node:child_process'
import fs from 'node:fs'
import http from 'node:http'
import os from 'node:os'
import path from 'node:path'
import { fileURLToPath } from 'node:url'
import { TRAY_GEOM } from '../capture/tray-geom.mjs'
import { FRAME11_PAYLOAD_ROUTE, generateFreshDemoSteer } from '../capture/fresh-demo-steer.mjs'

const here = path.dirname(fileURLToPath(import.meta.url))
const ROOT = path.resolve(here, '..', '..')
const CH = process.env.CHROME || '/opt/hermes/tools/chromium-1254/chrome-linux64/chrome'
const OUT = (() => { const i = process.argv.indexOf('--out'); return i < 0 ? null : path.resolve(process.argv[i + 1]) })()
const sourceProofDir = OUT
  ? path.join(path.dirname(OUT), `${path.basename(OUT, path.extname(OUT))}.demo-steer-source-${Date.now()}-${process.pid}`)
  : fs.mkdtempSync(path.join(os.tmpdir(), 'wf-steer-accept-'))
const freshDemoSteer = generateFreshDemoSteer({ repoRoot: ROOT, outDir: sourceProofDir })

let fails = 0
const checks = []
const check = (name, ok, got) => {
  checks.push({ name, ok: !!ok, got: got === undefined ? null : got })
  if (!ok) fails++
  console.log(`${ok ? 'ok  ' : 'FAIL'} ${name}${ok || got === undefined ? '' : '  got: ' + JSON.stringify(got)}`)
}

// -- EXT probe: the per-pill / per-row geometry the witness asserts on --------
// (No regex literals ride this string: it crosses the CDP expression channel
// the same way TRAY_GEOM does. Ellipsis char rides as an escaped code point so
// no encoding round-trip can mangle it.)
const EXT = `(() => {
  const rect = el => { const r = el.getBoundingClientRect(); return { x: Math.round(r.x), y: Math.round(r.y), w: Math.round(r.width), h: Math.round(r.height) } }
  const ELL = String.fromCodePoint(0x2026)
  const DASH = String.fromCodePoint(0x2014)
  const scanDash = t => {
    // a dash dangles when, skipping at most 2 spaces, the next token is the
    // ellipsis itself, ends with the ellipsis (a clipped word fragment), or
    // the string ends. '— partial' (whole word, no ellipsis) is honest copy.
    for (let i = t.indexOf(DASH); i >= 0; i = t.indexOf(DASH, i + 1)) {
      let j = i + 1, spaces = 0
      while (j < t.length && t[j] === ' ' && spaces < 2) { j++; spaces++ }
      if (j >= t.length) return { text: t.slice(0, 60), why: 'dash-at-end' }
      if (t[j] === ELL) return { text: t.slice(0, 60), why: 'dash-before-ellipsis' }
      let k = j
      while (k < t.length && t[k] !== ' ' && t[k] !== ELL) k++
      if (k < t.length && t[k] === ELL) return { text: t.slice(0, 60), why: 'dash-before-clipped-word' }
    }
    return null
  }
  const clip = t => ((t || '') + '').split('\\n').map(s => s.trim()).filter(Boolean).join(' ').slice(0, 90)
  const box = e => { const r = rect(e); r.text = clip(e.innerText); return r }
  const pills = [...document.querySelectorAll('.wf-pill')].map(g => {
    const btn = g.querySelector('.wf-pill-btn')
    const kid = btn ? [...btn.children] : []
    const part = e => e ? Object.assign(rect(e), { scrollW: e.scrollWidth, clientW: e.clientWidth }) : null
    return {
      group: rect(g), btn: part(btn),
      glyph: part(kid[0]), name: part(kid[1]), word: part(kid[2]), facts: part(kid[3]),
      text: clip(g.innerText),
      sizes: btn ? [...new Set([...btn.querySelectorAll('*')].filter(e => { for (let n = e.firstChild; n; n = n.nextSibling) if (n.nodeType === 3 && n.data.trim()) return true; return false }).map(e => Math.round(parseFloat(getComputedStyle(e).fontSize))))].sort((a,b)=>a-b) : []
    }
  })
  const rows = [...document.querySelectorAll('.wf-tray-row')].map(r => {
    const line = r.querySelector('.wf-tray-line')
    const kid = line ? [...line.children] : []
    const part = e => e ? Object.assign(rect(e), { scrollW: e.scrollWidth, clientW: e.clientWidth, text: clip(e.innerText) }) : null
    return {
      id: r.getAttribute('data-tray-row') || '',
      row: rect(r), name: part(kid[0]), glyph: part(kid[1]), status: part(kid[2]),
      facts: part(kid[3]), meta: part(kid[4]), open: part(kid[kid.length - 1]),
      open_count: r.querySelectorAll('.wf-tray-open').length,
      ask: box(r.querySelector('.wf-tray-ask') || r)
    }
  })
  const nodes = [...document.querySelectorAll('.wf-tray-node')].map(n => {
    const chip = n.querySelector('[data-model]')
    return Object.assign(box(n), {
      h: Math.round(n.getBoundingClientRect().height),
      chip: chip ? { text: clip(chip.innerText), size: Math.round(parseFloat(getComputedStyle(chip).fontSize)), title: (chip.title || '').slice(0, 160) } : null
    })
  })
  const opts = [...document.querySelectorAll('.wf-tray button')].filter(b =>
    ['wf-tray-open', 'wf-tray-name', 'wf-tray-node', 'wf-tray-fold'].indexOf(b.className) < 0
    && b.closest('.wf-tray-row')).map(box)
  const dashHits = { tray: [], pill: [], rail: [] }
  for (const e of document.querySelectorAll('.wf-rc11-root *')) {
    for (let n = e.firstChild; n; n = n.nextSibling)
      if (n.nodeType === 3 && n.data.trim()) {
        const t = clip(e.innerText)
        const hit = scanDash(t)
        if (hit) {
          hit.surface = e.closest('.wf-tray') ? 'tray' : e.closest('.wf-pill') ? 'pill' : 'rail'
          dashHits[hit.surface].push(hit)
        }
        break
      }
  }
  const notices = []
  for (const e of document.querySelectorAll('.wf-rc11-root *')) {
    const t = (e.innerText || '')
    for (let i = t.indexOf('notices'); i >= 0; i = t.indexOf('notices', i + 1)) {
      let j = i - 1
      while (j >= 0 && t[j] === ' ') j--
      let k = j
      while (k >= 0 && t[k] >= '0' && t[k] <= '9') k--
      if (k === j) notices.push({ text: t.slice(Math.max(0, i - 20), i + 8).replace(/\\s+/g, ' ') })
    }
  }
  const cap = document.querySelector('.wf-tray-caption')
  return JSON.stringify({
    viewport: { w: window.innerWidth, h: window.innerHeight },
    caption: cap ? clip(cap.innerText) : null,
    pills, rows, nodes, opts,
    dash_hits: dashHits, notices_without_count: notices
  })
})()`

// -- fixture server + chrome (same pattern as proof/capture/tray-geom.mjs) ----
// The server is local-only (127.0.0.1) and root-bound: the decoded URL path is
// resolved against the repo root and refused with 403 the moment it lands
// outside it, so '/%2e%2e/x' (which reaches the handler as '/../x') is rejected
// instead of escaping into the parent directory — the server can only ever read
// files under the checkout this witness runs from. MIME map unchanged.
const MIME = { '.html': 'text/html', '.mjs': 'text/javascript', '.js': 'text/javascript', '.css': 'text/css', '.png': 'image/png', '.json': 'application/json' }
const srv = http.createServer((req, res) => {
  let rel
  try { rel = decodeURIComponent(req.url.split('?')[0]) } catch { res.writeHead(400); res.end(); return }
  const f = path.resolve(ROOT, '.' + rel)
  if (rel === FRAME11_PAYLOAD_ROUTE) {
    res.writeHead(200, { 'content-type': 'application/json', 'cache-control': 'no-store' })
    res.end(freshDemoSteer.payloadBytes)
    return
  }
  if (f !== ROOT && !f.startsWith(ROOT + path.sep)) { res.writeHead(403); res.end(); return }
  fs.readFile(f, (e, b) => e ? (res.writeHead(404), res.end()) : (res.writeHead(200, { 'content-type': MIME[path.extname(f)] || 'text/plain' }), res.end(b)))
})
let listening = false, profile = null, chrome = null, ws = null
const evidence = {
  scenes: [], reachability: null, browser: null, profile: null, aborted: null,
  demo_steer_source: freshDemoSteer.meta,
}
try {
  await new Promise(r => srv.listen(0, '127.0.0.1', r))
  listening = true
  const port = srv.address().port
  // server legs (browser-independent): a dot-dot target must be refused (the
  // old join-based server served that path from the parent directory) and a
  // root resource must still serve — the constraint must not break the
  // fixture. The probe goes through node:http, NOT fetch: WHATWG URL parsing
  // collapses '.'/'..' (and their %2e/%2e%2e spellings) client-side before
  // the wire, so fetch could never deliver an escape attempt to the server.
  const rawGet = p => new Promise((resolve, reject) => {
    const rq = http.request({ host: '127.0.0.1', port, path: p }, res => { res.resume(); resolve(res.statusCode) })
    rq.on('error', reject)
    rq.end()
  })
  const esc1 = await rawGet('/%2e%2e/README.md')
  check('fixture server rejects an encoded escape target (local-only, root-bound)', esc1 === 403, esc1)
  const esc2 = await rawGet('/../README.md')
  check('fixture server rejects a raw dot-dot target', esc2 === 403, esc2)
  const served = await fetch(`http://127.0.0.1:${port}/proof/capture/index.html?state=empty&run=demo-hold`)
  const steerResponse = await fetch(`http://127.0.0.1:${port}${FRAME11_PAYLOAD_ROUTE}`, { cache: 'no-store' })
  const steerPayload = await steerResponse.json()
  check('fixture server serves root resources and the verified fresh demo-steer payload',
    served.status === 200 && steerResponse.status === 200 &&
    steerPayload.run?.id === 'demo-steer' && steerPayload.run?.status === 'done' &&
    steerPayload.proof?.engine_head === freshDemoSteer.verified.engine_head &&
    JSON.stringify(steerPayload.details?.nodes?.tune?.steer) === JSON.stringify(steerPayload.proof?.projected_steer),
    { root_status: served.status, payload_status: steerResponse.status,
      run_id: steerPayload.run?.id, engine_head: steerPayload.proof?.engine_head })
  profile = fs.mkdtempSync(path.join(os.tmpdir(), 'wf-trayaccept-'))
  evidence.profile = profile
  chrome = spawn(CH, ['--headless', '--no-sandbox', '--disable-gpu', '--disable-dev-shm-usage',
    '--force-device-scale-factor=1', `--user-data-dir=${profile}`, '--remote-debugging-port=0', 'about:blank'])
  const browserWs = await new Promise((resolve, reject) => {
    let buf = ''
    const t = setTimeout(() => reject(new Error('chrome never announced its DevTools endpoint')), 15000)
    chrome.stderr.on('data', d => { buf += d; const m = /DevTools listening on (ws:\/\/\S+)/.exec(buf); if (m) { clearTimeout(t); resolve(m[1]) } })
    chrome.on('exit', c => reject(new Error('chrome exited before DevTools: ' + c)))
    chrome.on('error', e => reject(e))  // spawn ENOENT arrives here, not as a throw
  })
  const targets = await (await fetch(`http://127.0.0.1:${new URL(browserWs).port}/json`)).json()
  ws = new WebSocket(targets.find(t => t.type === 'page').webSocketDebuggerUrl)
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
  const sleep = ms => new Promise(r => setTimeout(r, ms))
  const setVP = (w, h) => send('Emulation.setDeviceMetricsOverride', { width: w, height: h, deviceScaleFactor: 1, mobile: false })
  const measure = async () => ({ geom: JSON.parse(await evalJson(TRAY_GEOM)), ext: JSON.parse(await evalJson(EXT)) })

  // -- scenes: tray-expanded at three widths; reflow legs both directions ------
  const U = (state, run, theme) => `http://127.0.0.1:${port}/proof/capture/index.html?state=${state}&run=${run}${theme ? `&theme=${theme}` : ''}`
  const SCENES = [
    { name: 'tray-1440', url: U('tray-expanded', 'demo-hold', ''), w: 1440, h: 1000, theme: 'dark', reflow: { w: 640, h: 900, name: 'tray-1440-reflow-640' } },
    { name: 'tray-720', url: U('tray-expanded', 'demo-model', ''), w: 720, h: 1000, theme: 'dark', reflow: { w: 1440, h: 1000, name: 'tray-720-reflow-1440' } },
    { name: 'tray-640', url: U('tray-expanded', 'demo-model', 'light'), w: 640, h: 900, theme: 'light', reflow: { w: 1440, h: 1000, name: 'tray-640-reflow-1440' } }
  ]
  for (const s of SCENES) {
    await setVP(s.w, s.h)
    await send('Emulation.setEmulatedMedia', { features: [{ name: 'prefers-color-scheme', value: s.theme }, { name: 'prefers-reduced-motion', value: 'no-preference' }] })
    await send('Page.navigate', { url: s.url })
    let ready = null
    for (let i = 0; i < 80 && !ready; i++) { ready = await evalJson('window.__fxReady || null'); if (!ready) await sleep(150) }
    if (ready !== 'tray-expanded') { check(`staged ${s.name}`, false, ready); continue }
    await sleep(1200)
    const m = await measure()
    m.name = s.name
    evidence.scenes.push(m)
    await setVP(s.reflow.w, s.reflow.h)
    await sleep(500)
    const r = await measure()
    r.name = s.reflow.name
    evidence.scenes.push(r)
  }
  // keyboard leg (last: it toggles the tray and must not perturb geometry legs):
  // expanded <=> aria-expanded present ('true', or '' as the capture stub encodes
  // a truthy boolean); collapsed <=> attribute omitted (null) or 'false'.
  {
    const s = evidence.scenes[0]
    const head = `(() => { const h = document.querySelector('.wf-tray-head'); return h ? String(h.getAttribute('aria-expanded')) : 'missing' })()`
    const press = k => evalJson(`(() => { document.querySelector('.wf-tray-head').dispatchEvent(new KeyboardEvent('keydown', { key: '${k}', bubbles: true, cancelable: true })); return 1 })()`)
    const exp = v => v === 'true' || v === ''
    const before = await evalJson(head)
    await press('Enter'); await sleep(450)
    const afterEnter = await evalJson(head)
    await press('Enter'); await sleep(450)
    const reopened = await evalJson(head)
    await press('Escape'); await sleep(450)
    const afterEsc = await evalJson(head)
    await press('Enter') // leave it open for any later leg
    check('keyboard: Enter toggles the tray header (open->closed->open), Esc closes',
      exp(before) && !exp(afterEnter) && exp(reopened) && !exp(afterEsc),
      { before, afterEnter, reopened, afterEsc, baseline: s.name })
  }

  // -- real browser reachability: wheel + native Tab at the 1440->640 reflow --
  // Both legs start on a fresh page at 1440 and shrink the same page to 640.
  // Neither leg calls focus() nor assigns scrollTop: wheel and Tab are CDP
  // input events, and all geometry is read back from the live DOM.
  {
    const U = () => `http://127.0.0.1:${port}/proof/capture/index.html?state=tray-expanded&run=demo-hold&fresh=${Date.now()}`
    const ready = async () => {
      for (let i = 0; i < 80; i++) {
        const r = await evalJson('window.__fxReady || null')
        if (r === 'tray-expanded') return r
        await sleep(150)
      }
      return null
    }
    const probe = `(() => {
      const rect = e => { const r = e.getBoundingClientRect(); return {x:r.x,y:r.y,w:r.width,h:r.height,right:r.right,bottom:r.bottom} }
      const list = document.querySelector('.wf-tray-list')
      const tray = document.querySelector('.wf-tray')
      const row = document.querySelector('.wf-tray-row[data-tray-row="demo-model"]')
      const open = row?.querySelector('.wf-tray-open')
      const status = row?.querySelector('.wf-tray-status')
      return JSON.stringify({
        viewport: {w:innerWidth,h:innerHeight},
        caption: (() => { const c = document.querySelector('.wf-tray-caption'); if (!c) return null; const r = document.createRange(); r.selectNodeContents(c); return {text:c.innerText, ...rect(c), lines:r.getClientRects().length, scrollW:c.scrollWidth, clientW:c.clientWidth, scrollH:c.scrollHeight, clientH:c.clientHeight} })(),
        active: {tag:document.activeElement?.tagName || null, cls:document.activeElement?.className || '', text:(document.activeElement?.innerText || '').trim().slice(0,60), rowId:document.activeElement?.closest?.('.wf-tray-row')?.dataset.trayRow || null},
        header: (() => { const h = document.querySelector('.wf-tray-head'); return h ? rect(h) : null })(),
        tray: tray ? rect(tray) : null,
        list: list ? {...rect(list), scrollTop:list.scrollTop, scrollHeight:list.scrollHeight, clientHeight:list.clientHeight} : null,
        row: row ? {id:row.dataset.trayRow, rect:rect(row), status:status?.innerText || '', open:open ? {...rect(open), text:open.innerText, disabled:open.disabled, outlineStyle:getComputedStyle(open).outlineStyle, outlineWidth:getComputedStyle(open).outlineWidth} : null} : null,
        finished_history_present: !!document.querySelector('.wf-tray-row[data-tray-row="demo-steer"]')
      })
    })()`
    const loadAt1440 = async () => {
      await setVP(1440, 1000)
      await send('Page.navigate', { url: U() })
      return await ready()
    }
    const reflow640 = async () => {
      await setVP(640, 900)
      await sleep(400)
      return JSON.parse(await evalJson(probe))
    }

    const readyForWheel = await loadAt1440()
    await sleep(700)
    const wheel1440 = JSON.parse(await evalJson(probe))
    const wheelBefore = await reflow640()
    const wheelInitiallyVisible = wheelBefore.row?.open && wheelBefore.list &&
      wheelBefore.row.open.y >= wheelBefore.list.y - 1 &&
      wheelBefore.row.open.bottom <= wheelBefore.list.bottom + 1
    const wheelSteps = []
    for (let i = 0; i < 8; i++) {
      const p = JSON.parse(await evalJson(probe))
      if (!p.list || !p.row?.open) break
      const visible = p.row.open.y >= p.list.y - 1 && p.row.open.bottom <= p.list.bottom + 1
      if (visible) break
      const x = Math.round(p.list.x + p.list.w / 2)
      const y = Math.round(p.list.y + Math.min(48, p.list.h / 2))
      await send('Input.dispatchMouseEvent', { type: 'mouseWheel', x, y, deltaX: 0, deltaY: 600 })
      await sleep(180)
      wheelSteps.push({ x, y, deltaY: 600 })
    }
    const wheelAfter = JSON.parse(await evalJson(probe))

    const readyForTab = await loadAt1440()
    await sleep(700)
    const tab1440 = JSON.parse(await evalJson(probe))
    const tabBefore = await reflow640()
    const tabStartIsBody = tabBefore.active.tag === 'BODY'
    const tabPath = []
    let tabTarget = null
    for (let i = 1; i <= 120; i++) {
      const key = { key: 'Tab', code: 'Tab', windowsVirtualKeyCode: 9, nativeVirtualKeyCode: 9 }
      await send('Input.dispatchKeyEvent', { type: 'keyDown', ...key })
      await send('Input.dispatchKeyEvent', { type: 'keyUp', ...key })
      await sleep(25)
      const f = JSON.parse(await evalJson(probe))
      tabPath.push({ tag:f.active.tag, cls:f.active.cls, text:f.active.text, rowId:f.active.rowId, scrollTop:f.list?.scrollTop ?? null })
      if (f.active.rowId === 'demo-model' && f.active.tag === 'BUTTON' && String(f.active.cls).includes('wf-tray-open')) {
        tabTarget = f
        break
      }
    }
    let screenshot = null
    if (OUT && tabTarget) {
      screenshot = OUT.replace(/\.json$/i, '.demo-model-tab.png')
      const shot = await send('Page.captureScreenshot', { format: 'png', fromSurface: true })
      fs.mkdirSync(path.dirname(screenshot), { recursive: true })
      fs.writeFileSync(screenshot, Buffer.from(shot.data, 'base64'))
    }
    evidence.reachability = {
      target: 'demo-model Open button',
      readyForWheel, wheel1440, wheelBefore, wheelSteps, wheelAfter,
      readyForTab, tab1440, tabBefore, tabStartIsBody, tabCount: tabPath.length,
      tabPath, tabTarget, screenshot
    }
    check('reachability fixture stayed ready for both fresh reflows',
      readyForWheel === 'tray-expanded' && readyForTab === 'tray-expanded',
      { readyForWheel, readyForTab })
    check('running Open stays visible at 1440 before reflow',
      wheel1440.row?.id === 'demo-model' && wheel1440.row.open &&
      wheel1440.row.open.y >= 0 && wheel1440.row.open.bottom <= wheel1440.viewport.h &&
      wheel1440.row.open.x >= 0 && wheel1440.row.open.right <= wheel1440.viewport.w,
      { viewport: wheel1440.viewport, row: wheel1440.row })
    check('approved attention caption stays single-line within the 640px header width',
      wheelBefore.caption?.text === '2 of 3 runs need you · 1 held · 1 partial' &&
      wheelBefore.caption?.lines === 1 && wheelBefore.caption.x >= wheelBefore.header.x &&
      wheelBefore.caption.x + wheelBefore.caption.w <= wheelBefore.header.x + wheelBefore.header.w - 13,
      { header: wheelBefore.header, caption: wheelBefore.caption })
    check('clean-finished history is absent while the running row stays reachable',
      wheelBefore.finished_history_present === false && wheelBefore.row?.id === 'demo-model' &&
      /Running/i.test(wheelBefore.row.status || '') && !!wheelBefore.list && !!wheelBefore.row.open,
      { list: wheelBefore.list, row: wheelBefore.row, finished_history_present: wheelBefore.finished_history_present })
    const wheelAfterVisible = wheelAfter.row?.id === 'demo-model' && wheelAfter.list &&
      wheelAfter.row.open.y >= wheelAfter.list.y - 1 &&
      wheelAfter.row.open.bottom <= wheelAfter.list.bottom + 1
    check('running Open stays visible or real CDP wheel reveals it when clipped',
      wheelAfterVisible && (wheelInitiallyVisible
        ? wheelSteps.length === 0 && wheelAfter.list.scrollTop === wheelBefore.list.scrollTop
        : wheelSteps.length > 0 && wheelAfter.list.scrollTop > wheelBefore.list.scrollTop),
      { initially_visible: !!wheelInitiallyVisible, steps: wheelSteps.length, before: wheelBefore, after: wheelAfter })
    check('native Tab reaches running demo-model Open from document start at 640',
      tabStartIsBody && tabPath.length > 0 && tabTarget?.active.rowId === 'demo-model' &&
      tabTarget.active.cls.includes('wf-tray-open') && tabTarget.row?.id === 'demo-model' &&
      tabTarget.row.open.y >= tabTarget.list.y - 1 && tabTarget.row.open.bottom <= tabTarget.list.bottom + 1,
      { start: tabBefore.active, count: tabPath.length, target: tabTarget })
    check('Tab focus has a visible outline and screenshot receipt',
      !!tabTarget && tabTarget.row.open.outlineStyle === 'solid' && tabTarget.row.open.outlineWidth === '2px' &&
      !!screenshot && fs.existsSync(screenshot),
      { outline: tabTarget?.row?.open ? [tabTarget.row.open.outlineStyle, tabTarget.row.open.outlineWidth] : null, screenshot })
  }
  evidence.browser = (await send('Browser.getVersion')).product

  // -- assertions over every measured scene -------------------------------------
  const near = (a, b, t) => Math.abs(a - b) <= t
  for (const m of evidence.scenes) {
    const { geom, ext, name } = m
    const surf = geom.mount_surface
    if (!surf) { check(`composer surface present (${name})`, false, null); continue }
    const t = geom.tray
    check(`tray docked to the composer box (${name})`,
      t && near(t.x, surf.x, 1) && near((t.x + t.w), (surf.x + surf.w), 1),
      { tray: t, surface: surf })
    check(`tray clear of the rail (${name})`, geom.laws.tray_over_rail === 0, geom.laws)
    check(`no text below 13px in the tray (${name})`,
      (geom.tray_font_sizes || []).length > 0 && geom.laws.min_font_px >= 13, geom.tray_font_sizes)
    const right = surf.x + surf.w
    const badPills = []
    for (const p of ext.pills) {
      if (p.group.x < surf.x - 1 || p.group.x + p.group.w > Math.min(right, ext.viewport.w) + 1) badPills.push(p.group)
      if (p.btn.h < 44 || p.group.h < 44) badPills.push({ h: p.group.h, btnH: p.btn.h })
    }
    check(`pills contained and 44px (${name})`, ext.pills.length >= 1 && !badPills.length, badPills.length ? badPills : { pills: ext.pills.length })
    const badAct = []
    for (const n of [...ext.nodes, ...ext.opts])
      if (n.x < t.x || n.x + n.w > t.x + t.w - 1) badAct.push(n)
    for (const n of ext.nodes) if (n.h < 44) badAct.push({ small: n.h })
    check(`tray actions fully contained (${name})`, !badAct.length, badAct.length ? badAct : { nodes: ext.nodes.length, opts: ext.opts.length })
    check(`no dangling dash in tray or pill labels (${name})`,
      !ext.dash_hits.tray.length && !ext.dash_hits.pill.length,
      { tray: ext.dash_hits.tray, pill: ext.dash_hits.pill, rail_note: ext.dash_hits.rail.length })
    check(`no notices without a count (${name})`, !ext.notices_without_count.length, ext.notices_without_count)
    // Caption truth (REVISIONS item 14 + review #51): "N of M runs need you"
    // states the pill total M and the attention count N separately, so a mixed
    // tray never reads as if every running row needs the operator. Held,
    // partial, failed and interrupted are the attention clauses (review33 R1
    // restored failed/interrupted to the tray), never a fabricated running
    // count. Mirror of trayRunningLabel()'s copy rule.
    const cap = ext.caption || ''
    const heldCount = ext.rows.filter(r => /held/i.test(r.status?.text || '')).length
    const partialCount = ext.rows.filter(r => /partial/i.test(r.status?.text || '')).length
    const failedCount = ext.rows.filter(r => /failed/i.test(r.status?.text || '')).length
    const interruptedCount = ext.rows.filter(r => /interrupted/i.test(r.status?.text || '')).length
    const total = ext.rows.length
    const need = heldCount + partialCount + failedCount + interruptedCount
    const headTxt = !need ? `${total} active ${total === 1 ? 'run' : 'runs'}`
      : need === total ? `${total} runs ${total === 1 ? 'needs' : 'need'} you`
      : `${need} of ${total} runs need you`
    const parts = []
    if (heldCount) parts.push(`${heldCount} held`)
    if (partialCount) parts.push(`${partialCount} partial`)
    if (failedCount) parts.push(`${failedCount} failed`)
    if (interruptedCount) parts.push(`${interruptedCount} interrupted`)
    const expectCap = [headTxt, ...parts].join(' · ')
    const capMatch = /^(\d+)(?: of (\d+))? runs? (?:need|needs) you/.exec(cap) || []
    const history = ext.rows.find(r => r.id === 'demo-steer')
    const active = ext.rows.find(r => r.id === 'demo-model')
    check(`caption truthful (${name})`,
      cap === expectCap && Number(capMatch[2] || capMatch[1]) === total && Number(capMatch[1]) === need,
      { cap, expectCap, rows: total, heldCount, partialCount, failedCount, interruptedCount })
    check(`clean-finished history absent; running row stays Open (${name})`,
      !history && !!active && /Running/i.test(active.status?.text || '') && /^Open$/.test(active.open?.text || ''),
      { history: history || null, active: active || null })
    check(`each expanded row has one Open and no inline gate actions (${name})`,
      ext.rows.length > 0 &&
      ext.rows.every(r => r.open_count === 1 && /^Open$/.test(r.open?.text || '')) &&
      ext.opts.length === 0,
      {
        rows: ext.rows.map(r => ({ id: r.id, open_count: r.open_count, open: r.open?.text })),
        extra_actions: ext.opts
      })
    // O-3 truth (chain chips, when present): served/serving + attempt/configured detail
    for (const n of ext.nodes.filter(x => x.chip)) {
      const tr = n.chip.title || ''
      const servedTruth = /(served|serving) /.test(tr)
      const configuredTruth = /configured .*(not observed running|·|worker)/.test(tr)
      check(`O-3 chip truth (${name}: ${n.text.slice(0, 24)})`,
        (servedTruth || configuredTruth) && /(attempt|configured|provider|·)/.test(tr),
        tr.slice(0, 90))
      check(`O-3 chip >= 13px inside the tray (${name}: ${n.text.slice(0, 24)})`, n.chip.size >= 13, n.chip.size)
    }
    // narrow width: the name yields before status/controls
    if (/640/.test(name)) {
      const row = ext.rows[0]
      if (row && row.name) {
        check(`name yields, status+Open stay whole (${name})`,
          row.status && row.status.scrollW <= row.status.clientW + 1 &&
          row.open && row.open.x >= t.x && row.open.x + row.open.w <= t.x + t.w - 1,
          { status: row.status, open: row.open })
      } else check(`name yields, status+Open stay whole (${name})`, false, 'no row')
    }
  }
} catch (e) {
  // an abort is a failure, not a skip: it counts as a red check, and the
  // finally block still disposes exactly this run's own resources — its
  // child Chrome, its own server socket, its own mkdtemp profile — on the
  // error path as on the success path.
  evidence.aborted = String((e && e.stack) || e)
  check('witness aborted', false, String((e && e.message) || e))
} finally {
  if (ws) try { ws.close() } catch {}
  if (chrome) try { chrome.kill() } catch {}
  if (listening) { try { srv.closeAllConnections() } catch {}; try { srv.close() } catch {} }
  if (profile) {
    // A headless Chrome still draining writes can race the first rmdir
    // (EBUSY/ENOTEMPTY on a directory it re-populates): retry our own
    // removal until it sticks, bounded, then say so in the evidence rather
    // than fail silently. Chrome's own org.chromium.* scratch is left to
    // the TMPDIR prune — only this run's own profile is reaped.
    for (let i = 0; i < 20; i++) {
      try { fs.rmSync(profile, { recursive: true, force: true }); break } catch (e) {
        evidence.profileLeft = String((e && e.code) || e)
        await new Promise(r => setTimeout(r, 250))
      }
    }
    if (fs.existsSync(profile)) evidence.profileLeft = 'profile left at ' + profile
    else delete evidence.profileLeft
  }
}

if (!OUT) fs.rmSync(sourceProofDir, { recursive: true, force: true })
if (OUT) { fs.mkdirSync(path.dirname(OUT), { recursive: true }); fs.writeFileSync(OUT, JSON.stringify(evidence, null, 1)) }
console.log(`r5-tray-accept14: ${checks.length - fails}/${checks.length} checks pass` + (OUT ? ` (evidence: ${OUT})` : ''))
process.exit(fails ? 1 : 0)
