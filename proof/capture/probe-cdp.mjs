import { spawn } from 'child_process'
import http from 'node:http'
import fs from 'node:fs'
import path from 'node:path'
const ROOT = process.cwd()
const MIME = { '.html': 'text/html', '.mjs': 'text/javascript', '.js': 'text/javascript', '.css': 'text/css', '.png': 'image/png' }
const srv = http.createServer((req, res) => {
  const f = path.join(ROOT, decodeURIComponent(req.url.split('?')[0]))
  fs.readFile(f, (e, b) => e ? (res.writeHead(404), res.end()) : (res.writeHead(200, { 'content-type': MIME[path.extname(f)] || 'text/plain' }), res.end(b)))
})
await new Promise(r => srv.listen(0, '127.0.0.1', r))
const port = srv.address().port
const CH = process.env.CHROME || '/opt/hermes/tools/chromium-1254/chrome-linux64/chrome'
const chrome = spawn(CH, ['--headless', '--no-sandbox', '--disable-gpu', '--remote-debugging-port=9333', '--window-size=1600,1000', 'about:blank'])
await new Promise(r => setTimeout(r, 1400))
const targets = await (await fetch('http://127.0.0.1:9333/json')).json()
const page = targets.find(t => t.type === 'page')
const ws = new WebSocket(page.webSocketDebuggerUrl)
await new Promise(r => { ws.onopen = r })
let id = 0; const pend = new Map()
const send = (m, p = {}) => new Promise(r => { const i = ++id; pend.set(i, r); ws.send(JSON.stringify({ id: i, method: m, params: p })) })
const logs=[]
ws.onmessage = e => { const o = JSON.parse(e.data); if (o.method==='Runtime.consoleAPICalled') logs.push(o.params.type+': '+o.params.args.map(a=>a.value??a.description??'').join(' ')); if (o.id && pend.has(o.id)) { pend.get(o.id)(o.result); pend.delete(o.id) } }
await send('Runtime.enable')

const url = `http://127.0.0.1:${port}/proof/capture/index.html?${process.argv[2] || 'state=fleet'}`
await send('Page.navigate', { url })
await new Promise(r => setTimeout(r, 2600))
const expr = `(() => { try {
  const svg=document.querySelector('svg')
  const base = svg ? svg.parentElement.getBoundingClientRect() : null
  const cards = svg ? [...svg.parentElement.querySelectorAll('[data-node]')].slice(0,6).map(c=>{const r=c.getBoundingClientRect();return {n:c.dataset.node,dx:Math.round(r.left-base.left),dy:Math.round(r.top-base.top),w:Math.round(r.width),h:Math.round(r.height)}}) : []
  return JSON.stringify({noSvg:!svg, ro:window.__ro||0, fxlog:(window.__fxlog||[]).slice(0,40), toasts:[...document.querySelectorAll('.wf-fixture-toast')].map(t=>t.textContent.slice(0,120)), cards, svgD: svg? [...svg.querySelectorAll('path')].slice(0,8).map(q=>(q.getAttribute('d')||'').slice(0,70)) : [] })
} catch(e){ return JSON.stringify({probeErr: String(e)}) } })()`
const out = await send('Runtime.evaluate', { expression: expr, returnByValue: true })
console.log(out.result?.value || JSON.stringify(out, null, 1)); console.log('CONSOLE LOGS:', logs.slice(0,20))
ws.close(); chrome.kill(); srv.close()
