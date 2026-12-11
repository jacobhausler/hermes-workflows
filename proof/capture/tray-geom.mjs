// tray-geom.mjs — the SL-01 geometry witness for the composer-docked tray.
//
// ONE probe expression, two consumers:
//   - proof/capture/shoot-frames.mjs embeds it per frame-row (manifest
//     `tray_geom` + `tray_reflow`), so every hashed PNG ships with the rects
//     the layout claim rests on;
//   - run standalone to dump geometry for named scenes:
//       node proof/capture/tray-geom.mjs --out FILE [--chrome BIN]
//     (isolated Chromium profile in a temp dir; same CDP pattern as
//     shoot-frames.mjs: raw WebSocket, ephemeral port, no deps).
//
// What the witness asserts-by-numbers (REVISIONS item 14 acceptance, ROUND-5
// SL-01): the plugin's session-strip/tray must be docked to the composer slot
// — never over the rail (overlap = 0), left edge at the slot's content inset,
// width capped by the slot (no window math, no fixed `left:260px`), and it
// must reflow with the CONTENT COLUMN, not the window. The probe therefore
// reports, per scene: rail box, content-column box, the fixture's mounted
// composer dock (modeled host contract: .fx-composer-dock/.fx-composer-surface)
// or the legacy full-window footer (.fx-strip outside .fx-row), the
// session-strip root, .wf-tray, tray caption + painted row census (the real
// triplet, never a fabricated count), pill boxes, and the computed font-size
// set of every painted text leaf inside the tray (the 13px floor).
//
// The expression carries NO regex literals: it travels through a template
// layer that eats backslash escapes (the shoot-frames.mjs PAGE_LIB law).
export const TRAY_GEOM = `(() => {
  const rect = el => { const r = el.getBoundingClientRect(); return { x: Math.round(r.x), y: Math.round(r.y), w: Math.round(r.width), h: Math.round(r.height) } }
  const one = sel => { const e = document.querySelector(sel); return e ? rect(e) : null }
  const clip = t => ((t || '') + '').split('\\n').map(s => s.trim()).filter(Boolean).join(' ').slice(0, 90)
  const boxes = sel => [...document.querySelectorAll(sel)].map(e => Object.assign({ text: clip(e.innerText) }, rect(e))).filter(b => b.w > 0 && b.h > 0)
  const rail = one('.fx-pane')
  const col = one('.fx-page') || one('.fx-chat')
  const stripRoot = document.querySelector('.wf-rc11-root.border-b') || (document.querySelector('.fx-strip .wf-rc11-root'))
  const tray = document.querySelector('.wf-tray')
  const cap = document.querySelector('.wf-tray-caption')
  const rows = boxes('.wf-tray-row')
  // painted text-leaf font sizes inside the tray (the 13px floor witness):
  // an element is a text leaf iff it has a direct Text child with non-space data
  const sizes = tray ? [...new Set([...tray.querySelectorAll('*')]
    .filter(e => { for (let n = e.firstChild; n; n = n.nextSibling) if (n.nodeType === 3 && n.data.trim()) return true; return false })
    .map(e => Math.round(parseFloat(getComputedStyle(e).fontSize)))
    .filter(n => Number.isFinite(n)))].sort((a, b) => a - b) : []
  const trayBox = tray ? rect(tray) : null
  const railRight = rail ? rail.x + rail.w : null
  return JSON.stringify({
    viewport: { w: window.innerWidth, h: window.innerHeight },
    rail, content_column: col,
    mount_dock: one('.fx-composer-dock'), mount_surface: one('.fx-composer-surface'),
    legacy_footer: one('.fx-strip'),
    strip_root: stripRoot ? rect(stripRoot) : null,
    tray: trayBox,
    caption: cap ? clip(cap.innerText) : null,
    rows_painted: rows.length, rows,
    pills: boxes('.wf-pill-btn'),
    tray_font_sizes: sizes,
    laws: {
      // overlap = px of the tray's left edge LEFT of the rail's right edge (0 = clear)
      tray_over_rail: railRight != null && trayBox ? Math.max(0, Math.round(railRight - trayBox.x)) : null,
      tray_x_minus_col: col && trayBox ? trayBox.x - col.x : null,
      col_right_minus_tray_right: col && trayBox ? (col.x + col.w) - (trayBox.x + trayBox.w) : null,
      min_font_px: sizes.length ? sizes[0] : null
    }
  })
})()`

// ---- standalone runner (baseline / green evidence dumps) -----------------------
if (import.meta.url === `file://${process.argv[1]}`) {
  const { spawn } = await import('node:child_process')
  const fs = await import('node:fs')
  const http = await import('node:http')
  const os = await import('node:os')
  const path = await import('node:path')
  const argOf = (flag, dflt) => { const i = process.argv.indexOf(flag); return i < 0 ? dflt : process.argv[i + 1] }
  const OUT = path.resolve(argOf('--out', 'tray-geom.json'))
  const CH = argOf('--chrome', process.env.CHROME || '/opt/hermes/tools/chromium-1254/chrome-linux64/chrome')
  const ROOT = process.cwd()
  const MIME = { '.html': 'text/html', '.mjs': 'text/javascript', '.js': 'text/javascript', '.css': 'text/css', '.png': 'image/png' }
  const srv = http.createServer((req, res) => {
    const f = path.join(ROOT, decodeURIComponent(req.url.split('?')[0]))
    fs.readFile(f, (e, b) => e ? (res.writeHead(404), res.end()) : (res.writeHead(200, { 'content-type': MIME[path.extname(f)] || 'text/plain' }), res.end(b)))
  })
  await new Promise(r => srv.listen(0, '127.0.0.1', r))
  const port = srv.address().port
  const profile = fs.mkdtempSync(path.join(os.tmpdir(), 'wf-traygeom-'))
  const chrome = spawn(CH, ['--headless', '--no-sandbox', '--disable-gpu', '--disable-dev-shm-usage',
    '--force-device-scale-factor=1', `--user-data-dir=${profile}`, '--remote-debugging-port=0', 'about:blank'])
  const browserWs = await new Promise((resolve, reject) => {
    let buf = ''
    const t = setTimeout(() => reject(new Error('chrome never announced its DevTools endpoint')), 15000)
    chrome.stderr.on('data', d => { buf += d; const m = /DevTools listening on (ws:\/\/\S+)/.exec(buf); if (m) { clearTimeout(t); resolve(m[1]) } })
    chrome.on('exit', c => reject(new Error('chrome exited before DevTools: ' + c)))
  })
  const targets = await (await fetch(`http://127.0.0.1:${new URL(browserWs).port}/json`)).json()
  const ws = new WebSocket(targets.find(t => t.type === 'page').webSocketDebuggerUrl)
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
  // Scenes mirror the two failing witnesses: the 1440 canonical frame 17 and
  // the 640 battle tray (light), plus a same-page resize leg proving the tray
  // reflows with the content column, not the window.
  const SCENES = [
    { name: 'frame17-1440', url: `http://127.0.0.1:${port}/proof/capture/index.html?state=tray-expanded&run=demo-hold`, w: 1440, h: 1000, theme: 'dark' },
    { name: 'battle-tray-640', url: `http://127.0.0.1:${port}/proof/capture/index.html?state=tray-expanded&run=demo-steer&theme=light`, w: 640, h: 900, theme: 'light' }
  ]
  const out = { scenes: [] }
  for (const s of SCENES) {
    await send('Emulation.setDeviceMetricsOverride', { width: s.w, height: s.h, deviceScaleFactor: 1, mobile: false })
    await send('Emulation.setEmulatedMedia', { features: [{ name: 'prefers-color-scheme', value: s.theme }, { name: 'prefers-reduced-motion', value: 'no-preference' }] })
    await send('Page.navigate', { url: s.url.replace(`${port}`, `${port}`) })
    let ready = null
    for (let i = 0; i < 60 && !ready; i++) { ready = await evalJson('window.__fxReady || null'); if (!ready) await sleep(150) }
    await sleep(1200)
    const scene = { name: s.name, url: s.url, viewport: { w: s.w, h: s.h }, theme: s.theme, ready, geom: JSON.parse(await evalJson(TRAY_GEOM)) }
    out.scenes.push(scene)
    // resize leg: same live page, opposite width — the reflow witness
    const to = s.w === 1440 ? { w: 640, h: 900 } : { w: 1440, h: 1000 }
    await send('Emulation.setDeviceMetricsOverride', { width: to.w, height: to.h, deviceScaleFactor: 1, mobile: false })
    await sleep(350)
    scene.after_resize = { viewport: to, geom: JSON.parse(await evalJson(TRAY_GEOM)) }
  }
  out.chrome_profile = profile
  out.browser = (await send('Browser.getVersion')).product
  fs.mkdirSync(path.dirname(OUT), { recursive: true })
  fs.writeFileSync(OUT, JSON.stringify(out, null, 1))
  console.log('wrote ' + OUT)
  ws.close(); chrome.kill(); srv.close()
}
