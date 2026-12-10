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
  { frame: '01-fleet-dark.png', state: 'fleet', ...D, theme: 'dark', scrollbars: true,
    notes: 'fleet landing, dark: run-derived counts on the filter chips, held/interrupted/finished '
      + 'groups with a failed row, the held row answering inline, composer tray held collapsed '
      + '(CG-1/CG-2/CG-3/CG-4 fixture lap)' },
  { frame: '02-fleet-light.png', state: 'fleet', ...D, theme: 'light', scrollbars: true,
    notes: 'same fleet state under the RC11 light host vars (theme=light fixture override)' },
  { frame: '03-gate-held.png', state: 'gate-held', run: 'demo-hold', ...D, theme: 'dark',
    notes: 'the held row Answer\u2026 control opens the gate modal OVER THE LANDING (no record '
      + 'navigation): question + enabled options, unanswered (CG-1)' },
  { frame: '04-gate-answering.png', state: 'gate-answering', run: 'demo-hold', ...D, theme: 'dark', hang: true,
    notes: 'approve clicked with the gate door hanging: pending tier, one disabled control names the answer in flight while the POST hangs' },
  { frame: '05-gate-answered-receipt.png', state: 'gate-answered', run: 'demo-hold', ...D, theme: 'dark',
    notes: 'approve answered through the held row\u2019s Answer\u2026 door over the landing: the door keeps its receipt in place (\u2713 Answered badge, receipt box, Next held) (CG-1, item 11)' },
  { frame: '06-toast.png', state: 'toast', run: 'demo-hold', ...D, theme: 'dark',
    notes: 'held ARRIVAL over the resting landing (CG-6): the census mounts with no hold, then two gates arrive fresh — the plugin HeldToast shows requester/question/age lines, the +1 more held tail, Answer + Dismiss' },
  { frame: '07-toast-click-through.png', state: 'toast-clicked', run: 'demo-hold', ...D, theme: 'dark',
    notes: 'the arrival toast Answer clicked (CG-6): the door opens over the same landing on the UNANSWERED gate, the toast is consumed (zero toast px), the queue waits while the door is up' },
  { frame: '08-retry-before-inert.png', state: 'retry-before', run: 'demo-hold', ...D, theme: 'dark',
    notes: 'RC-11 BEFORE in a chat (r4): the docked pane under a failed census refetch (neutral read-failure line + 44px Retry read over the last-good rows), and the transcript cards — a valid id whose first read failed (Retry read live, retry availability unknown), a failed run (retry unavailable), a re-driven run (retry eligible), and the malformed directive (inert: no control at all) (CG-7)' },
  { frame: '09-retry-after.png', state: 'retry-after', run: 'demo-hold', ...D, theme: 'dark',
    notes: 'RC-11 AFTER (r4): the card Retry read and the rail Retry read both pressed — the card now shows the run with "Read restored · no work was retried", the rail rows are retained with its receipt; the tri-state words and the inert malformed card unchanged — no fabricated success' },
  { frame: '10-fanstrip-24.png', state: 'fanstrip', run: 'demo-fan24-live', node: 'fan', ...D, theme: 'dark',
    notes: '::workflow directive card expanded in a 1132px content column, the wide fan as ONE mini card '
      + '(24-segment bar, one wire out) clicked open: the 6x4 arm grid in five tones (10 done, 2 failed, '
      + '6 running, 1 cancelled, 5 pending) with the cancelled arm picked (demo-fan24-live, CG-8)' },
  { frame: '11-steer-queued.png', state: 'panel', run: 'demo-steer', node: 'tune', ...D, theme: 'dark',
    notes: 'NodePanel dive on the running node: steer ledger rows (queued/baked/consumed)' },
  { frame: '12-budget-death.png', state: 'budge', run: 'demo-budge', ...D, theme: 'dark',
    notes: 'partial run closed at the budget cap, INERT · budget badge' },
  { frame: '13-stale-runner.png', state: 'fleet', run: 'demo-stale', open: true, ...D, theme: 'dark',
    notes: 'interrupted run whose runner died mid-run (demo-stale selected; row lands in the Interrupted group)' },
  { frame: '14-empty.png', state: 'empty', ...D, theme: 'dark',
    notes: 'empty census: ONE centred landing cluster (No runs yet. + roots + 44px Refresh) under the landing header; the docked rail beside it keeps one 44px No runs yet line' },
  { frame: '15-skeleton.png', state: 'skeleton', ...D, theme: 'dark',
    notes: 'cold mount: census pending — landing header Loading workflows… + census-unavailable line + ONE set of five empty plates; the docked rail keeps only its counting… line' },
  { frame: '16-sparse-canvas-fixed-12-at-2560.png', state: 'fleet', run: 'demo-sparse12', open: true, w: 2560, h: 1200, theme: 'dark',
    notes: '12-node graph at 2560 viewport (demo-sparse12), whole graph inside the band' },
  { frame: '17-tray-expanded.png', state: 'tray-expanded', run: 'demo-hold', ...D, theme: 'dark',
    notes: 'composer tray expanded through its header (CG-9), then the held row opened by its name disclosure: one bordered panel, honest caption, one-line rows, text-only node chain' },
  { frame: '18-inchat-expanded.png', state: 'inchat-expanded', run: 'demo-hold', ...D, theme: 'dark',
    notes: 'r4: three ::workflow cards in a chat beside the docked pane — the held run expanded in place (flat card, amber Held — awaiting @owner, filled Collapse + outlined Open full view, sunken dependency chips with plain arrows) above two collapsed baselines (running, finished) carrying the same head and meta line' },
  { frame: '19-lifecycle-gallery.png', state: 'fleet', run: 'demo-sparse12', open: true, ...D, theme: 'dark', closest: true,
    notes: 'CLOSEST STATIC STATE: the bench gallery is a multi-specimen sheet; rendered as the 12-node sweep whose nodes span the registered tone table on the live canvas' },
  { frame: '20-ladder.png', state: 'panel', run: 'demo-hold', node: 'lanes', ...D, theme: 'dark', closest: true,
    notes: 'CLOSEST STATIC STATE: the ladder is a three-tier specimen; rendered as the NodePanel drawer (Complete tier) over the record' },
  { frame: '21-motion-budget.png', state: 'fleet', run: 'demo-hold', open: true, instrument: true, debug: true, ...D, theme: 'dark',
    notes: 'O-1 product route: the HELD record under no-preference — the held card pulls its border on the admitted wf-attention cycle (motion_probe.anims names it), and the debug instrument footer (?wfdebug=1, item 15) is scrolled into view stating the budget in census voice: N active · N reserved · N static · N spilled · cap 12 · reduced false (system). What a still cannot show is the budget NUMBER moving over time — round 5\u2019s timed two-frame pair.' },
  { frame: '22-reduced-motion.png', state: 'fleet', run: 'demo-steer', open: true, instrument: true, debug: true, ...D, theme: 'dark', motion: 'reduce',
    notes: 'O-1 product route: the RUNNING record (demo-steer) under prefers-reduced-motion: reduce emulation — matchMedia true, admitted classes resolve to none (motion_probe), and the debug instrument footer reads 0 active · 0 reserved · reduced true (system): the calm render with identical words' },
  { frame: '23-fleet-640.png', state: 'fleet', w: 640, h: 1024, theme: 'dark', scrollbars: true,
    notes: 'no-wrap band at 640: rail tier — 13px two-line rows, no ledger, no provenance, count line instead of chips' },
  { frame: '24-fleet-720.png', state: 'fleet', w: 720, h: 1024, theme: 'dark', scrollbars: true,
    notes: 'responsive band at 720: compact tier — ledger as one 11px tabular value line, trailing ›, chips on one scroll line' },
  { frame: '25-fleet-792.png', state: 'fleet', w: 792, h: 1024, theme: 'dark', scrollbars: true,
    notes: 'ding-width band at 792: compact tier at the dock width' },
  { frame: '26-graph-empty.png', state: 'fleet', run: 'demo-nograph', open: true, ...D, theme: 'dark',
    notes: 'record page for a run with no published graph: No graph yet' },
  { frame: 'fleet-filmstrip.png', state: 'fleet', w: 2400, h: 300, theme: 'dark', closest: true, chip: 'Running',
    notes: 'CLOSEST STATIC STATE: the filmstrip is five frames of the running-row pulse; rendered as the fleet band at 2400x300 with the Running chip pressed (the subject rows of the strip), still' }
]

const MIME = { '.html': 'text/html', '.mjs': 'text/javascript', '.js': 'text/javascript', '.css': 'text/css', '.png': 'image/png' }
const srv = http.createServer((req, res) => {
  const f = path.join(ROOT, decodeURIComponent(req.url.split('?')[0]))
  fs.readFile(f, (e, b) => e ? (res.writeHead(404), res.end()) : (res.writeHead(200, { 'content-type': MIME[path.extname(f)] || 'text/plain' }), res.end(b)))
})
await new Promise(r => srv.listen(0, '127.0.0.1', r))
const port = srv.address().port

// r4:tone (measured collision): with a fixed 9333 two lanes shooting at once
// share ONE Chrome — the second instance cannot bind, its driver drives the
// first one's tab, and both lanes photograph each other's pixels. CDP_PORT
// gives each lane its own browser; 9333 stays the default.
const CDP_PORT = process.env.CDP_PORT || '9333'
const chrome = spawn(CH, ['--headless', '--no-sandbox', '--disable-gpu', '--disable-dev-shm-usage',
  '--force-device-scale-factor=1', `--remote-debugging-port=${CDP_PORT}`, '--window-size=1440,1000', 'about:blank'])
await new Promise(r => setTimeout(r, 1500))
const targets = await (await fetch(`http://127.0.0.1:${CDP_PORT}/json`)).json()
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
  // RC11 round 1: the acceptance line is measurable, so the manifest carries
  // the measurements — selection chrome (item 9/S4: the active chip is a slate
  // plate, never an accent border) and the fleet geometry per container tier
  // (item 1/2/13: row pitch, first-row offset, CAPS labels on one line box).
  const lineBoxes = el => {
    const rg = document.createRange(); rg.selectNodeContents(el)
    return rg.getClientRects().length
  }
  const painted = el => {
    if (!el) return false
    const r = el.getBoundingClientRect()
    if (r.width <= 0 || r.height <= 0) return false
    // Ancestor visibility, not just self: a text node under a tier-hidden
    // header reports its own box but is never on the pixels.
    for (let n = el; n; n = n.parentElement) if (getComputedStyle(n).display === 'none') return false
    return true
  }
  const chips = [...document.querySelectorAll('.wf-fleet-pills button')].map(b => {
    const s = getComputedStyle(b)
    return { text: (b.textContent || '').trim().slice(0, 18), pressed: b.getAttribute('aria-pressed'),
      bg: s.backgroundColor, border: s.borderTopColor, opacity: s.opacity }
  })
  // The accent (#5883f6 = rgb(88,131,246)) may not paint a selection border
  // anywhere on the pane (RC-04). String compare, so the probe carries no
  // regex escapes through the template-literal layer.
  const flat = s => String(s || '').split(' ').join('')
  const isAccent = c => { const t = flat(c); return t === 'rgb(88,131,246)' || t.indexOf('rgba(88,131,246,') === 0 }
  // Only elements that PAINT a border count: with border:none the computed
  // border-color resolves to currentColor, and a status word would read as an
  // accent border that is not one.
  const accentBorders = [...document.querySelectorAll('.wf-rc11-root *')]
    .filter(e => {
      const s = getComputedStyle(e)
      const w = px => px && px !== '0px'
      return (w(s.borderTopWidth) && isAccent(s.borderTopColor)) || (w(s.borderBottomWidth) && isAccent(s.borderBottomColor))
    })
    .map(e => (e.className || '').toString().slice(0, 40))
  const fleet = [...document.querySelectorAll('[data-wf-width]')].map(r0 => {
    const rows = [...r0.querySelectorAll('.wf-fleet-row')].filter(painted)
    const labels = [...r0.querySelectorAll('.wf-fleet-ledger-label')].filter(painted)
    // Type floor, measured per NAMED surface rather than by walking the whole
    // tree: the acceptance's rail law is about the words the pane paints, and a
    // text walk also collects the tier-hidden nodes it just excluded.
    const sizeOf = sel => [...new Set([...r0.querySelectorAll(sel)].filter(painted)
      .map(e => Math.round(parseFloat(getComputedStyle(e).fontSize))).filter(Number.isFinite))]
    const sizes = {
      head: sizeOf('.wf-fleet-head span'), chips: sizeOf('.wf-fleet-pills button'),
      search: sizeOf('.wf-fleet-search'), bands: sizeOf('.wf-fleet-band'),
      count: sizeOf('.wf-fleet-count'), match: sizeOf('.wf-fleet-match'),
      titles: sizeOf('.wf-fleet-title'), facts: sizeOf('.wf-fleet-fact'),
      ask: sizeOf('.wf-fleet-ask button')
    }
    return {
      tier: r0.getAttribute('data-wf-width'), width: Math.round(r0.getBoundingClientRect().width),
      rowCount: rows.length,
      rowHeights: rows.map(e => Math.round(e.getBoundingClientRect().height)),
      firstRowY: rows.length ? Math.round(rows[0].getBoundingClientRect().y - r0.getBoundingClientRect().y) : null,
      firstBandY: (() => { const b = [...r0.querySelectorAll('.wf-fleet-band')].filter(painted)[0]
        return b ? Math.round(b.getBoundingClientRect().y - r0.getBoundingClientRect().y) : null })(),
      ledgerLabelLineBoxes: labels.length ? [...new Set(labels.map(lineBoxes))] : [],
      paintedTypeSizes: sizes,
      scrollFade: (() => { const l = r0.querySelector('.wf-fleet-list'); if (!l) return null
        const s = getComputedStyle(l); return { mask: s.maskImage !== 'none' || s.webkitMaskImage !== 'none', overflowY: s.overflowY } })()
    }
  })
  const admitted = ['wf-attention', 'wf-pulse-fresh', 'wf-pulse-quiet', 'wf-route-draw', 'wf-settle-failed', 'wf-settle-done', 'wf-collection-fold']
  const anims = {}
  for (const c of admitted) {
    const els = document.querySelectorAll('.' + c)
    if (els.length) anims[c] = getComputedStyle(els[0]).animationName
  }
  // CG-11 (RC-19): 'none' is ambiguous — reduce suppresses an effect, and a
  // shorthand the parser rejected never existed at all. Read the sheet the same
  // pass the browser compiled: what each admitted class DECLARES, and which
  // @keyframes names survived parsing. 'declared with no parsed keyframe' is
  // the mangled-shorthand signature; 'computed none, keyframe present' is
  // simply a reduced render. Since RC-19 the admitted CSS lives INSIDE the
  // reduced-motion guard, so the walk descends grouped rules — a flat scan
  // reads the guard as an empty sheet and reports dropped rules that exist.
  const declared = {}, keyframes = []
  const walkRules = rules => {
    for (const rule of rules || []) {
      if (rule.type === CSSRule.KEYFRAMES_RULE) { keyframes.push(rule.name); continue }
      // Style rules expose a (usually empty) cssRules list in modern CSSOM —
      // test the leaf shape FIRST or every declaration is skipped into it.
      // Longhands of a var()-substituted shorthand are not exposed by CSSOM
      // (getPropertyValue('animation-name') reads ''), so the declared fact
      // comes from the shorthand serialisation, which carries the name first.
      if (rule.selectorText && rule.style) {
        const nm = rule.style.getPropertyValue('animation-name') || rule.style.getPropertyValue('animation')
        if (nm) for (const c of admitted) if (rule.selectorText.indexOf('.' + c) >= 0) declared[c] = nm
      } else if (rule.cssRules) { walkRules(rule.cssRules) }
    }
  }
  for (const sh of document.styleSheets) {
    let rules = null
    try { rules = sh.cssRules } catch { continue }
    walkRules(rules)
  }
  return JSON.stringify({ pluginRootFound: !!root,
    wf_canvas: pick('--wf-canvas'), wf_recessed: pick('--wf-recessed'), wf_hairline: pick('--wf-hairline'),
    reduced: !!(globalThis.matchMedia && globalThis.matchMedia('(prefers-reduced-motion: reduce)').matches),
    anims, declared, keyframes,
    styleSheetCount: sheets.length, sheets, pluginSheets, toasts,
    selection: { chips, accentBorders }, fleet })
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
const manifestBody = () => ({
  head,
  capture_tree: captureTree,
  plugin_sha256: pluginSha,
  browser: { product: ver.product, userAgent: ver.userAgent },
  tokens_live: tokensLive,
  token_probe: tokenProbe,
  frames: rows
})
// ROUND-2 §0 cure: the manifest is flushed after EVERY frame (atomic
// tmp+rename), so a lap that dies halfway still names every PNG it wrote.
const writeManifest = () => {
  const tmp = path.join(OUT, 'manifest.json.tmp')
  fs.writeFileSync(tmp, JSON.stringify(manifestBody(), null, 1))
  fs.renameSync(tmp, path.join(OUT, 'manifest.json'))
}
for (const f of FRAMES) {
  if (ONLY && !ONLY.has(f.frame)) continue
  if (f.unsupported) {
    rows.push({
      frame: f.frame, shot: null, shot_sha256: null, state: f.state, viewport: { w: f.w, h: f.h },
      theme: f.theme, motion: f.motion || 'no-preference', closest: !!f.closest,
      unsupported: f.unsupported, browser_product: ver.product, notes: f.notes || ''
    })
    writeManifest()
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
  // r4:motion (frames 21/22, O-1): the budget line is debug chrome (item 15),
  // so the two motion frames light it the way an operator would — ?wfdebug=1.
  if (f.debug) qs.set('wfdebug', '1')
  const url = `http://127.0.0.1:${port}/proof/capture/index.html?${qs}`
  await send('Emulation.setDeviceMetricsOverride', { width: f.w, height: f.h, deviceScaleFactor: 1, mobile: false })
  await send('Emulation.setEmulatedMedia', { features: [
    { name: 'prefers-color-scheme', value: f.theme },
    { name: 'prefers-reduced-motion', value: f.motion || 'no-preference' }
  ] })
  // CG-13 (r4:tone): scrollbars hide PER FRAME. The --hide-scrollbars process
  // flag cannot be undone by this call (measured: flag + hidden:false paints
  // nothing), so the flag is gone and every frame states its own choice —
  // unflagged frames keep today's hidden pixels, `scrollbars` frames show the
  // plugin's styled thumb.
  await send('Emulation.setScrollbarsHidden', { hidden: !f.scrollbars })
  await send('Page.navigate', { url })
  let ready = null, probe = null, err = null, png = null, instrumentScrolled = null, shotSha = null
  try {
    for (let i = 0; i < 60 && !ready; i++) {
      ready = await evalJson('window.__fxReady || null')
      if (!ready) await new Promise(r => setTimeout(r, 150))
    }
    if (!ready) throw new Error('fixture never reached __fxReady (staging control missing?)')
    // The record surface mounts asynchronously AFTER the ladder's row-click
    // (query promise + reconcile hop); probing at the ready instant raced it
    // and reported an empty DOM (frame 21 read anims={} on a canvas the very
    // next round-trip photographed full). The measured settle for the demo
    // payloads is under 3 s; 1.2 s is safely past the mount and keeps the
    // whole lap honest. One settle beat aligns the probe with the screenshot.
    await new Promise(r => setTimeout(r, 1200))
    // Frames flagged `instrument` document the canvas motion instrument,
    // whose sticky footer row sits below the fold of a record taller than
    // the viewport (measured at y1183 in a 1000 viewport). Scrolling it into
    // view is part of the scene, the same as a row click: the shot then
    // carries what its notes claim — the instrument row and the live admitted
    // animation together. The pick must be a PAINTED copy (the drawer keeps a
    // hidden span with the same words at rect 0,0 — finding the first match
    // scrolled nothing); the manifest records where the row landed.
    if (f.instrument) {
      instrumentScrolled = await evalJson(`(() => { const els = [...document.querySelectorAll('.wf-instrument')]; const el = els.find(e => { const b = e.getBoundingClientRect(); return b.width > 0 && b.height > 0 }); if (!el) return null; el.scrollIntoView({ block: 'end' }); const r = el.getBoundingClientRect(); return { y: Math.round(r.y), inView: r.y >= 0 && r.bottom <= window.innerHeight, text: (el.textContent || '').trim().slice(0, 240) } })()`)
      await new Promise(r => setTimeout(r, 150))
    }
    // r4:tone (filmstrip): a frame flagged `chip` presses that landing filter
    // chip first — the filmstrip's subject is the RUNNING rows, not the held
    // band that otherwise owns a 300px strip.
    if (f.chip) {
      // Every pane carries its own chip row (the rail's is hidden at this
      // width), so press the chip in EACH — pressing only the first match
      // filtered the rail and left the landing on All.
      await evalJson(`(() => { const bs = [...document.querySelectorAll('.wf-fleet-pills button')].filter(e => (e.textContent || '').startsWith(${JSON.stringify(f.chip)} + ' ')); bs.forEach(b => b.click()); return JSON.stringify(bs.length) })()`)
      await new Promise(r => setTimeout(r, 300))
    }
    probe = JSON.parse(await evalJson(PROBE))
    const shot = await send('Page.captureScreenshot', { format: 'png' })
    png = path.join(OUT, f.frame)
    fs.writeFileSync(png, Buffer.from(shot.data, 'base64'))
    if (!fs.statSync(png).isFile() || fs.statSync(png).size < 1000) throw new Error('screenshot too small')
    // ROUND-2 §0 (identity cure): the hash rides the row the moment the PNG
    // lands, computed from the bytes on disk — the scorer's identity gate has
    // something to compare that the driver could not have invented.
    if (!shotSha) shotSha = crypto.createHash('sha256').update(fs.readFileSync(png)).digest('hex')
  } catch (e) { err = String(e.message || e) }
  rows.push({
    frame: f.frame,
    shot: err || !png ? null : png,
    shot_sha256: err ? null : shotSha,
    state: f.state,
    params: Object.fromEntries(qs),
    viewport: { w: f.w, h: f.h },
    theme: f.theme,
    motion: f.motion || 'no-preference',
    closest: !!f.closest,
    browser_product: ver.product,
    notes: err ? `FAILED: ${err}` : f.notes,
    frame_probe: probe && { toasts: probe.toasts, pluginSheetRules: probe.pluginSheets.map(s => s.rules) },
    instrument_scrolled: instrumentScrolled,
    motion_probe: probe && { reduced: probe.reduced, anims: probe.anims, declared: probe.declared, keyframes: probe.keyframes }
  })
  writeManifest()
  console.log((err ? 'FAIL ' : 'ok   ') + f.frame + (err ? `  ${err}` : ''))
}

writeManifest()
console.log(`manifest: ${path.join(OUT, 'manifest.json')}  (tokens_live=${tokensLive})`)
ws.close(); chrome.kill(); srv.close()
process.exit(rows.some(r => r.frame && (ONLY ? ONLY.has(r.frame) : true) && !r.shot && !r.unsupported && !/skipped/.test(r.notes)) ? 1 : 0)
