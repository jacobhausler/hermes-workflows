// =============================================================================
// Capture-fixture stub of '@hermes/plugin-sdk'.
//
// Only the surface desktop/plugin.js imports is implemented (frozen baseline:
// @hermes/plugin-sdk, react, react/jsx-runtime). Component SHAPES follow the
// ratified node-side stubs in tests/*.mjs (PanelListRow's slot anatomy,
// Badge/Button/Codicon/EmptyState/ScrollArea/StatusDot), upgraded with real DOM
// output so a browser can render them. Nothing here reads the network: queries
// answer from window.__WF_FIXTURE via the query hooks below.
// =============================================================================
import { jsx, jsxs } from './jsx-runtime.mjs'
import { useState } from './react.mjs'

const listeners = new Set()
export const renderers = new Set()
export const schedule = () => {
  for (const r of renderers) r()
}

export function atom (initial) {
  let v = initial
  const subs = new Set()
  return {
    get: () => v,
    set: nv => { v = nv; schedule(); for (const f of subs) f(v) },
    subscribe: f => { subs.add(f); return () => subs.delete(f) }
  }
}

// Host state mirrors the app: the focused-chat identity lives under host.state
// ONLY (the plugin comment cites sdk/index.ts — same contract, same path).
export const host = {
  state: {
    focusedSessionId: atom(null),
    focusedStoredSessionId: atom(null)
  },
  navigate: path => {
    history.replaceState(null, '', '#' + path)
    schedule()
  },
  notify: arg => typeof arg === 'string'
    ? toast(arg, 'info')
    : toast(arg?.message ?? String(arg), arg?.kind === 'error' ? 'error' : 'info', arg?.action)
}

// -- presentational kit --------------------------------------------------------
// Kit components return ELEMENT DATA (jsx()) — the micro renderer owns DOM
// construction, so they may receive jsx elements as children.
export const cn = (...a) => a.filter(Boolean).join(' ')

export const Badge = ({ variant, children, style }) =>
  jsx('span', { className: `wf-sdk-badge v-${variant || 'filled'}`, style, children })

export const Button = ({ size, variant, className, children, ...rest }) =>
  jsx('button', {
    type: 'button',
    className: cn(`wf-sdk-btn s-${size || 'sm'} v-${variant || 'filled'}`, className),
    ...rest, children
  })

const GLYPHS = {
  eye: '\u25C9', robot: '\u2312', close: '\u00D7', sparkle: '\u2726',
  'arrow-right': '\u2192', 'arrow-small-right': '\u203A', 'bug': '\u2630'
}
export const Codicon = ({ name, size, className }) =>
  jsx('span', {
    className: cn('wf-sdk-codicon', className),
    style: { fontSize: size },
    'aria-hidden': true,
    title: name,
    children: GLYPHS[name] || '\u25CC'
  })

export const EmptyState = ({ title, description }) =>
  jsxs('div', {
    className: 'wf-sdk-empty',
    children: [
      jsx('div', { className: 't', children: title || '' }),
      description ? jsx('div', { className: 'd', children: description }) : null
    ]
  })

export const ScrollArea = ({ className, style, children }) =>
  jsx('div', { className: cn('wf-sdk-scroll', className), style, children })

export const StatusDot = ({ tone }) =>
  jsx('span', { className: 'wf-sdk-dot', style: { background: tone } })

export const PanelPill = ({ tone, children }) =>
  jsx('span', { className: `wf-sdk-pill t-${tone || 'neutral'}`, children })

export const PanelSectionLabel = ({ children }) =>
  jsx('div', { className: 'wf-sdk-section-label', children })

// The app's list row: lead slot | title block | meta slot, one click target.
export const PanelListRow = ({ lead, title, meta, onSelect, rowKey }) =>
  jsxs('div', {
    className: 'wf-sdk-row', role: 'button', tabIndex: 0, 'data-row-key': rowKey,
    onClick: e => onSelect && onSelect(e),
    children: [lead, jsx('div', { className: 'tw', children: title }), meta]
  })

// -- toast (host.notify) --------------------------------------------------------
// The app's real toast renders the action row (label + onClick); the stand-in
// does the same so the click-through tier is photographable: the click rides
// the plugin's own action, and host.navigate records the hash.
function toast (msg, level = 'info', action) {
  const el = document.createElement('div')
  el.className = 'wf-fixture-toast' + (level === 'error' ? ' err' : '')
  const text = document.createElement('span')
  text.className = 'wf-fixture-toast-msg'
  text.textContent = String(msg)
  el.appendChild(text)
  if (action && typeof action.label === 'string') {
    const b = document.createElement('button')
    b.type = 'button'
    b.className = 'wf-fixture-toast-action'
    b.textContent = action.label
    // RC-10 (notify-path dismissal): the real host runs the action and then
    // DISMISSES the notification (apps/desktop components/notifications.tsx:
    // `action?.onClick(); dismissNotification(id)`), so a clicked notice never
    // lingers over the screen it navigated to. The stand-in does the same.
    b.addEventListener('click', () => { if (action.onClick) action.onClick(); el.remove() })
    el.appendChild(b)
  }
  document.body.appendChild(el)
  setTimeout(() => el.remove(), 30000)
  ;(window.__wfToasts ||= []).push({ msg: String(msg), level, action: action && action.label })
}

// -- areas: register() collects into these --------------------------------------
export const COMPOSER_AREAS = { tray: 'composer.tray', underside: 'composer.underside', top: 'composer.top' }
export const ROUTES_AREA = 'routes'
export const PANES_AREA = 'panes'
export const TRANSCRIPT_DIRECTIVE_AREA = 'transcriptDirectives'
export const COMMAND_PALETTE_AREA = 'command-palette'

// -- query layer -----------------------------------------------------------------
// The fixture answers the app's REST contract straight from the baked payloads;
// mode='pending' simulates a cold census (what the skeleton rows render under).
// boot.mjs is the only caller of setRenderHook/setBackend (fixture contract).
export const backend = { mode: 'live', list: { runs: [] }, details: {}, posts: [] }
export const setBackend = b => Object.assign(backend, b)
export const setRenderHook = fn => { renderers.clear(); renderers.add(fn) }

class Qc {
  invalidateQueries (o) {
    // The retry law, fixture side: invalidating the census key RE-WALKS it.
    // Under 'stale-error' the re-walk answers the same cached bytes and the
    // error tier clears — the cache wins, so no fabricated success. Then the
    // renderers repaint, which is the retry-after TRANSITION the 09 frame
    // photographs. (The plugin's chip calls exactly this method; it used to
    // notify nobody, so 08 and 09 collapsed to one screen.)
    // r4:chat (frames 08/09): a RUN key re-reads that run only — the run's
    // read lands (failRuns forgets it) and the census tier is untouched, so
    // the card's Retry read and the rail's Retry read are separate facts.
    const key = (o && o.queryKey) || []
    if (key[1] === 'run') backend.failRuns?.delete(key[2])
    else if (backend.mode === 'stale-error') backend.mode = 'live'
    listeners.forEach(f => f(o))
    schedule()
  }
}
const qc = new Qc()

function runQuery (q) {
  const key = q.queryKey
  if (key[1] === 'run') return backend.details[key[2]] || null
  return backend.list
}

const pending = { isLoading: true, isPending: true, data: undefined, error: null, refetch: () => {} }

export function useQuery (opts) {
  if (backend.mode === 'pending') return pending
  // r4:chat (frames 08/09, CG-7): a run id in backend.failRuns answers its
  // read with an error and NO data — the valid-id-first-read-failed card
  // (RC-11 'unknown'); invalidating that run's key lets the next read land.
  const qk = opts.queryKey || []
  if (qk[1] === 'run' && backend.failRuns?.has(qk[2])) {
    return { isLoading: false, isPending: false, data: undefined, isFetching: false,
      error: { message: 'fixture: run read failed' }, refetch: () => {} }
  }
  // 'stale-error': the census walk failed but the last good list is still
  // cached — the data-wins-over-error tier the pane renders as rows + a
  // clickable '— stale · retry' chip. refetch() re-walks and the cache wins.
  if (backend.mode === 'stale-error' && (opts.queryKey || [])[1] !== 'run') {
    return {
      isLoading: false, isPending: false, data: backend.list,
      error: { message: 'fixture: census walk failed' },
      // r4:chat (08): the last successful census read, two minutes back —
      // the read-failure line states how old the rows beneath it are.
      dataUpdatedAt: Date.now() - 120000,
      refetch: () => { backend.mode = 'live'; schedule() }
    }
  }
  const data = runQuery(opts)
  return { isLoading: false, isPending: false, data, error: null, refetch: () => {} }
}

export function useMutation (opts) {
  // CG-5 (RC11 p1 score 04, HIGH capture_gap): the real SDK's mutation hook
  // reports isPending WHILE the POST is in flight, and plugin.js paints its
  // answering tier off that flag (`disabled: mut.isPending` + 'Saving answer…').
  // The stub used to pin `isPending: false`, so frame 04 collapsed to a byte
  // copy of 03 — the frame's own subject could not reach the pixels. The flag
  // is PER CALL SITE (a useState cell), so only the surface that was clicked
  // goes pending, exactly as the real hook behaves; `?hang=1` (the never-
  // settling POST) holds it open so the tier is photographable.
  const [pending, setPending] = useState(false)
  return {
    mutate: async (input) => {
      setPending(true)
      try {
        const out = await opts.mutationFn(input)
        if (opts.onSuccess) await opts.onSuccess(out, input)
        return out
      } finally {
        setPending(false)
      }
    },
    isPending: pending
  }
}

export const useQueryClient = () => qc
export const useValue = a => a.get()
export const useAtomValue = a => a.get()

export const queryOptions = o => o
export function useRunRoute () { return null }

export default {
  host, atom, cn, Badge, Button, Codicon, EmptyState, ScrollArea, StatusDot,
  PanelPill, PanelSectionLabel, PanelListRow, useQuery, useMutation,
  useQueryClient, useValue, useAtomValue, queryOptions, useRunRoute,
  COMPOSER_AREAS, ROUTES_AREA, PANES_AREA, TRANSCRIPT_DIRECTIVE_AREA, COMMAND_PALETTE_AREA
}
