// RC11 capture fixture boot: registers the real plugin against the stub SDK,
// mounts the registered surfaces into the fixture shell, answers the baked
// read-model payloads, and performs the scripted interactions per ?state=.
// See index.html for the query-parameter contract and SHOOT.md for the shot
// matrix. Any module error is painted into the page (screenshots are evidence;
// silent breakage would lie).
import * as sdk from './stubs/sdk.mjs'
import { mount, schedule } from './stubs/react.mjs'
import { jsx, jsxs } from 'react/jsx-runtime'
import plugin from '../../desktop/plugin.js'
import { LIST, EMPTY_LIST, DETAILS, FOCUS } from './mock/payloads.mjs'

const q = new URLSearchParams(location.search)
const state = q.get('state') || 'fleet'
const runId = q.get('run') || 'demo-hold'
const nodeSel = q.get('node') || ''

// ---- fake ctx (exactly the two members register() touches) ----------------
async function rest (path, opts = {}) {
  if (path.startsWith('/settings')) return { tray: true }
  if ((opts.method || '').toUpperCase() === 'POST' && /^\/runs\/[\w.-]+\/gate$/.test(path)) {
    sdk.backend.posts.push({ path, body: opts.body })
    // The real door stamps `at` on the release response (receipt contract):
    // answer-in-place must show the durable timestamp, not a client guess.
    return { ok: true, at: '2026-12-05T19:31:00+00:00' }
  }
  if (path === '/runs' || path.startsWith('/runs?')) {
    return state === 'empty' ? EMPTY_LIST : LIST
  }
  const m = /^\/runs\/([\w.-]+)$/.exec(path)
  if (m && DETAILS[m[1]]) return DETAILS[m[1]]
  throw new Error('fixture rest: unmapped ' + path)
}
const regs = {}
plugin.register({ rest, register: reg => { regs[reg.id] = reg } })

// ---- fixture host state -----------------------------------------------------
sdk.setRenderHook(schedule)
sdk.host.state.focusedSessionId.set(FOCUS.sessionId)
sdk.host.state.focusedStoredSessionId.set(FOCUS.storedId)
sdk.setBackend({
  mode: state === 'skeleton' ? 'pending' : 'live',
  list: state === 'empty' ? EMPTY_LIST : LIST,
  details: DETAILS
})


// ---- arbitrary-value class repair -------------------------------------------
// plugin.js carries a handful of Tailwind arbitrary-value tokens whose var()
// fallbacks contain SPACES ('text-(--ui-danger, var(--ui-text-secondary))'),
// which the class attribute splits into fragments; and the host app's Tailwind
// build is the thing that would normally compile them. The fixture compiles
// them at boot instead: rebalance the parentheses, mint a rule per token.
const ARB = { 'text-': v => `color:${v};`, 'border-': v => `border-color:${v};`, 'bg-': v => `background:${v};` }
let arbSheet = null
const arbSeen = new Set()
const mint = tok => {
  let h = 5381
  for (let i = 0; i < tok.length; i++) h = ((h << 5) + h + tok.charCodeAt(i)) >>> 0
  return 'fxk' + h.toString(36)
}
const valueFor = tok => {
  const open = tok.indexOf('(')
  const close = tok.lastIndexOf(')')
  const inner = tok.slice(open + 1, close)
  let value = inner.startsWith('--') ? `var(${inner})` : inner
  const alpha = /\/(\d{1,3})$/.exec(inner)
  if (alpha) {
    value = `color-mix(in srgb, ${value} ${alpha[1]}%, transparent)`
  }
  const prefix = tok.slice(0, tok.indexOf('('))
  for (const p of Object.keys(ARB)) if (prefix.startsWith(p)) return ARB[p](value)
  return null
}
function repairClasses (root) {
  arbSheet ||= (() => {
    const s = document.createElement('style')
    s.id = 'fx-arb'
    document.head.appendChild(s)
    return s.sheet
  })()
  for (const el of [root, ...root.querySelectorAll('[class]')]) {
    const raw = el.getAttribute('class') || ''
    const toks = raw.split(' ')
    const out = []
    for (let i = 0; i < toks.length; i++) {
      let tok = toks[i]
      const opens = (tok.match(/\(/g) || []).length
      const closes = (tok.match(/\)/g) || []).length
      while (opens > closes && i + 1 < toks.length) {
        i++
        tok += ' ' + toks[i]
      }
      if ((tok.includes('(') || tok.includes(')')) && /^(text|border|bg)-\(/.test(tok)) {
        if (!arbSeen.has(tok)) {
          arbSeen.add(tok)
          const decl = valueFor(tok)
          if (decl) arbSheet.insertRule('.' + mint(tok) + '{' + decl + '}', arbSheet.cssRules.length)
        }
        out.push(mint(tok))
      } else if (tok.includes('(') || tok.includes(')')) {
        // leftover fragment of a broken token — drop, the joined twin owns it
        continue
      } else out.push(tok)
    }
    const joined = out.filter(Boolean).join(' ')
    if (joined !== raw) el.setAttribute('class', joined)
  }
}

// ---- mount ------------------------------------------------------------------
function tree () {
  if (state === 'directive') {
    return jsx('div', {
      className: 'fx-transcript',
      children: regs.directive.data.name === 'workflow'
        ? regs.directive.data.render({ attrs: { id: runId } })
        : null
    })
  }
  return jsx('div', {
    className: 'fx-app',
    children: [
      jsx('div', {
        className: 'fx-row',
        children: [
          jsx('div', { className: 'fx-pane', children: regs.pane.render() }),
          jsx('div', { className: 'fx-page', children: regs.page.render() })
        ]
      }),
      jsx('div', { className: 'fx-strip', children: regs['session-strip'].render() })
    ]
  })
}

const app = document.getElementById('app')
mount(tree(), app)
new MutationObserver(() => requestAnimationFrame(() => repairClasses(app))).observe(app, {
  attributes: true, attributeFilter: ['class'], subtree: true, childList: true
})
repairClasses(app)
document.documentElement.setAttribute('data-fx-state', state)

// ---- scripted interactions (the surfaces a payload alone can't reach) --------
// Everything below is driven through real UI affordances — row click, node
// click, option click — never by poking plugin internals: the capture proves
// the flow a human sees. PaneRow.open() calls host.navigate(), and the stub
// re-renders synchronously, so each step waits a frame before the next.
function afterPaint (fn) { requestAnimationFrame(() => requestAnimationFrame(fn)) }
const rowFor = id => app.querySelector(`[data-row-key="${id}"]`)
const btnLabeled = txt => [...app.querySelectorAll('button')].find(b => b.textContent.trim() === txt)
const nodeEl = id => app.querySelector(`[data-node="${id}"]`)
const nodePill = id => app.querySelector(`[data-node="${id}"] button[data-graph-pill]`)

function stage () {
  if (state === 'empty' || state === 'skeleton' || state === 'directive') return
  const row = rowFor(runId)
  if (!row) throw new Error('fixture: no pane row for ' + runId)
  row.click()
}
afterPaint(() => {
  stage()
  afterPaint(() => {
    if (state === 'panel' && nodeSel) (nodePill(nodeSel) || nodeEl(nodeSel))?.click()
    if (state === 'fleet-expanded') {
      // Expand when folded; a visible 'Collapse fan-out items' means the stack
      // is already open — the shot state is reached either way (idempotent).
      const b = app.querySelector('button[aria-label="Expand fan-out items"]')
      if (b) b.click()
      else if (!app.querySelector('button[aria-label="Collapse fan-out items"]')) {
        throw new Error('fixture: no fan-out disclosure control')
      }
    }
    if (state === 'gate-answered') {
      const b = btnLabeled('approve')
      if (!b) throw new Error('fixture: approve option not on screen')
      b.click()
    }
    afterPaint(() => repairClasses(app))
  })
})

// ---- loud failures ------------------------------------------------------------
addEventListener('error', e => {
  const d = document.createElement('div')
  d.className = 'wf-fixture-toast err'
  d.textContent = 'fixture error: ' + (e.message || e.error)
  document.body.appendChild(d)
})
