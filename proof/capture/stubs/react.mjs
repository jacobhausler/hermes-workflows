// ============================================================================
// Micro React for the capture fixture — path-keyed hook cells + an in-place
// RECONCILING renderer. The real desktop/plugin.js only uses
// useState/useEffect/useRef/useId from 'react'; this is fixture-grade, NOT a
// React clone.
//
// Why reconciling (proven the hard way): the app measures its own DOM
// (useCardRects + ResizeObserver) and feeds the numbers back through setState.
// A replace-the-world renderer detaches every observed node on each flush,
// so measurement never converges (edges drawn at the zero-rect placeholder
// forever). Reconciling keeps elements, refs, and observers alive across a
// state change; mismatched nodes degrade to replace.
//
// Fixture-grade simplifications (see SHOOT.md):
//   * hook cells keyed by render path — sibling inserts can shift cells;
//   * components/fragments/text mount into <span data-wf-holder> hosts with
//     display:contents (layout-transparent); no SVG fragments in the plugin;
//   * effect cleanups run when deps change; no unmount teardown;
//   * no memo/context.
// ============================================================================
import { Fragment } from './jsx-runtime.mjs'

const SVG_NS = 'http://www.w3.org/2000/svg'
const SVG_TAGS = new Set(['svg', 'g', 'path', 'circle', 'rect', 'line', 'polyline',
  'polygon', 'text', 'defs', 'marker', 'filter', 'feGaussianBlur', 'linearGradient', 'stop', 'tspan'])
const UNITLESS = new Set(['opacity', 'zIndex', 'flexGrow', 'flexShrink', 'order', 'fontWeight',
  'lineHeight', 'scale', 'zoom', 'aspectRatio', 'rotate', 'tabSize', 'widows', 'orphans'])
const SVG_K = {
  strokeWidth: 'stroke-width', strokeDasharray: 'stroke-dasharray', strokeDashoffset: 'stroke-dashoffset',
  strokeLinecap: 'stroke-linecap', strokeLinejoin: 'stroke-linejoin', strokeMiterlimit: 'stroke-miterlimit',
  strokeOpacity: 'stroke-opacity', fillOpacity: 'fill-opacity', fillRule: 'fill-rule', clipRule: 'clip-rule',
  clipPath: 'clip-path', markerStart: 'marker-start', markerMid: 'marker-mid', markerEnd: 'marker-end',
  textAnchor: 'text-anchor', textDecoration: 'text-decoration', dominantBaseline: 'dominant-baseline',
  fontSizeAdjust: 'font-size-adjust', wordSpacing: 'word-spacing', letterSpacing: 'letter-spacing'
}

const cells = new Map()
let frame = null
let ROOT = null
let CONTAINER = null
let FLUSH_QUEUED = false
let UID = 0
const EFFECTS = []
window.__fxlog = window.__fxlog || []
const FX = new URLSearchParams(location.search).has('fxlog')

const same = (a, b) => {
  if (a === b) return true
  try { return JSON.stringify(a) === JSON.stringify(b) } catch { return false }
}

export function schedule () {
  if (FLUSH_QUEUED) return
  FLUSH_QUEUED = true
  queueMicrotask(() => { FLUSH_QUEUED = false; renderRoot() })
}

export function useState (init) {
  const f = frame
  const i = f.hookIdx++
  let h = f.cell[i]
  if (h === undefined) h = f.cell[i] = { v: typeof init === 'function' ? init() : init }
  const set = next => {
    const v = typeof next === 'function' ? next(h.v) : next
    if (same(v, h.v)) return
    h.v = v
    schedule()
  }
  return [h.v, set]
}

export function useEffect (fn, deps) {
  const f = frame
  const i = f.hookIdx++
  let h = f.cell[i]
  if (h === undefined) h = f.cell[i] = { mounted: false }
  if (!h.mounted || !deps || !same(deps, h.deps)) {
    h.deps = deps
    h.mounted = true
    h.effect = fn
    EFFECTS.push(h)
  }
}
export const useLayoutEffect = useEffect

export function useRef (v) {
  const f = frame
  const i = f.hookIdx++
  return f.cell[i] ?? (f.cell[i] = { current: v === undefined ? null : v })
}

export function useId () {
  const f = frame
  const i = f.hookIdx++
  const h = f.cell[i] ?? (f.cell[i] = { id: `wf-fixture-${++UID}` })
  return h.id
}

// ---- props ------------------------------------------------------------------

function styleText (s) {
  if (typeof s === 'string') return s
  let out = ''
  for (const [k, v] of Object.entries(s || {})) {
    if (v == null || v === false || v === '') continue
    const prop = k.replace(/[A-Z]/g, c => '-' + c.toLowerCase())
    out += `${prop}:${typeof v === 'number' && !UNITLESS.has(k) ? v + 'px' : v};`
  }
  return out
}

function attrName (el, key) {
  if (el.namespaceURI === SVG_NS) return SVG_K[key] || key
  return key.replace(/([A-Z])/g, '-$1').toLowerCase()
}

function setAttr (el, key, val) {
  if (key === 'children' || key === 'key' || key === 'ref') return
  if (key === 'className') { el.setAttribute('class', val == null ? '' : val); return }
  if (key === 'htmlFor') { el.setAttribute('for', val); return }
  if (key === 'tabIndex') { el.setAttribute('tabindex', val); return }
  if (key === 'style') { el.setAttribute('style', styleText(val)); return }
  if (key === 'dangerouslySetInnerHTML') { el.innerHTML = val?.__html || ''; return }
  if (key.startsWith('on') && typeof val === 'function') {
    const evt = key.slice(2).toLowerCase()
    ;(el.__h ||= {})[evt] = val
    if (!(el.__wired ||= new Set()).has(evt)) {
      el.__wired.add(evt)
      el.addEventListener(evt, e => { const fn = el.__h?.[evt]; if (fn) fn(e) })
    }
    return
  }
  if (val === false || val == null) { el.removeAttribute(attrName(el, key)); return }
  el.setAttribute(attrName(el, key), val === true ? '' : String(val))
}

function patchProps (el, props) {
  for (const k of Object.keys(props)) setAttr(el, k, props[k])
  const prev = el.__props
  if (prev) for (const k of Object.keys(prev)) {
    if (k in props || k === 'children' || k === 'key' || k === 'ref') continue
    if (k.startsWith('on')) { if (el.__h) delete el.__h[k.slice(2).toLowerCase()]; continue }
    if (k === 'className') { el.removeAttribute('class'); continue }
    el.removeAttribute(attrName(el, k))
  }
  el.__props = props
  if (props.ref) { if (typeof props.ref === 'function') props.ref(el); else props.ref.current = el }
}

// ---- reconcile ----------------------------------------------------------------

function norm (children) {
  if (children == null || children === false || children === true) return []
  return Array.isArray(children) ? children.flat(Infinity) : [children]
}

function kindOf (n) {
  if (n == null || n === false || n === true) return 'empty'
  if (typeof n === 'string' || typeof n === 'number') return 'text'
  if (typeof n !== 'object' || !('type' in n)) return 'text'
  const t = n.type
  if (t === Fragment) return 'frag'
  if (typeof t === 'function') return 'fn:' + (t.name || 'Anon')
  return String(t)
}

function host (kind) {
  const el = document.createElement('span')
  el.setAttribute('data-wf-holder', kind)
  el.style.display = 'contents'
  el.__kind = kind
  return el
}

function createNode (node, path) {
  const k = kindOf(node)
  if (k === 'empty') { const c = document.createComment('∅'); c.__kind = 'empty'; return c }
  if (k === 'text') {
    const el = host('text')
    el.textContent = String(node)
    el.__key = undefined
    return el
  }
  const { type, props = {}, key } = node
  if (k === 'frag') {
    const el = host('frag')
    el.__key = key !== undefined ? String(key) : undefined
    patchProps(el, { style: { display: 'contents' } })
    el.__props = null
    renderChildren(el, norm(props.children), `${path}~frag`)
    return el
  }
  if (typeof type === 'function') {
    const el = host(k)
    el.__key = key !== undefined ? String(key) : undefined
    renderComponent(el, type, props, `${path}/${k}${key !== undefined ? `[${key}]` : ''}`)
    return el
  }
  const isSvg = k === 'svg' || SVG_TAGS.has(k)
  const el = isSvg ? document.createElementNS(SVG_NS, type) : document.createElement(type)
  el.__kind = k
  el.__key = key !== undefined ? String(key) : undefined
  patchProps(el, props)
  renderChildren(el, norm(props.children), `${path}/${k}`)
  return el
}

function renderComponent (holderEl, Fn, props, cellPath) {
  const cell = cells.get(cellPath) || (cells.set(cellPath, []) && cells.get(cellPath))
  const outer = frame
  frame = { cell, hookIdx: 0 }
  let out
  try { out = Fn(props) } finally { frame = outer }
  renderChildren(holderEl, norm(out === undefined ? null : out), cellPath)
}

function patchNode (el, node, path) {
  const k = kindOf(node)
  if (el.__kind === 'text') {
    const v = typeof node === 'object' ? String(node) : String(node == null ? '' : node)
    if (el.textContent !== v) el.textContent = v
    return el
  }
  if (el.__kind === 'empty') return el
  if (el.__kind === 'frag') {
    renderChildren(el, norm(node.props.children), `${path}~frag`)
    return el
  }
  const { type, props = {}, key } = node
  if (typeof type === 'function') {
    renderComponent(el, type, props, `${path}/${k}${key !== undefined ? `[${key}]` : ''}`)
    return el
  }
  patchProps(el, props)
  renderChildren(el, norm(props.children), `${path}/${k}`)
  return el
}

// Reconcile parent's childNodes against nodes (key pass first, then position).
// <style>/<textarea>/<title> parse ONLY child Text nodes — the span-hosted
// text the generic path produces is invisible to CSSOM (measured: cssRules 0
// with a <span> inside the plugin's <style>). Raw text parents get Text nodes.
const RAW_TEXT = el => /^(STYLE|TEXTAREA|TITLE)$/.test(el.tagName || '')
function renderChildren (parent, nodes, path) {
  const raw = RAW_TEXT(parent)
  const slots = [...parent.childNodes].map(el => ({ el, used: false, kind: el.__kind ?? '', key: el.__key }))
  const built = []
  let cur = 0
  for (let i = 0; i < nodes.length; i++) {
    const n = nodes[i]
    const k = kindOf(n)
    const nkey = (n && typeof n === 'object' && n.key !== undefined) ? String(n.key) : undefined
    if (raw && k === 'text') {
      let slot = slots.find(s => !s.used && s.kind === 'rawtext')
      let t
      if (slot) { slot.used = true; cur = slots.indexOf(slot) + 1; t = slot.el }
      else { t = document.createTextNode(''); t.__kind = 'rawtext' }
      const v = String(n)
      if (t.nodeValue !== v) t.nodeValue = v
      built.push(t)
      continue
    }
    let slot = null
    if (nkey !== undefined) slot = slots.find(s => !s.used && s.key === nkey && s.kind === k)
    if (!slot) {
      for (let s = cur; s < slots.length; s++) {
        if (!slots[s].used && slots[s].kind === k && slots[s].key === undefined) { slot = slots[s]; break }
      }
    }
    let node
    if (slot) {
      slot.used = true
      cur = slots.indexOf(slot) + 1
      node = patchNode(slot.el, n, `${path}/${k}#${nkey ?? i}`)
    } else {
      node = createNode(n, `${path}/${k}#${nkey ?? i}`)
    }
    built.push(node)
  }
  for (const s of slots) if (!s.used && s.el.parentNode === parent) s.el.remove()
  // r5:motion (keyboard proof): place a child only when it is OUT of
  // position. Re-appending every node on every render MOVED the focused
  // element (Chrome blurs a node that leaves the tree, even for an instant),
  // so focus fell back to <body> on each 1 s tick and real Tab traversal
  // never reached the landing (measured: the rail's 4th-7th row, then BODY).
  // Real React leaves settled nodes where they are; the final order is the
  // same, so no frame's pixels move.
  for (let i = 0; i < built.length; i++) {
    const b = built[i]
    if (parent.childNodes[i] !== b) parent.insertBefore(b, parent.childNodes[i] || null)
  }
  return built
}

function renderRoot () {
  if (!CONTAINER) return
  EFFECTS.length = 0
  renderChildren(CONTAINER, [ROOT], '')
  const nEff = EFFECTS.length
  if (FX) window.__fxlog.push('flush n=' + nEff + ' cells=' + cells.size)
  for (const h of EFFECTS.splice(0)) {
    try { h.cleanup && h.cleanup() } catch (e) { console.warn('[fixture] cleanup', e) }
    try { h.cleanup = h.effect() || undefined } catch (e) { console.warn('[fixture] effect', e) }
  }
}

export function mount (element, container) {
  ROOT = element
  CONTAINER = container
  renderRoot()
}

export function setRoot (element) {
  ROOT = element
  schedule()
}

export default { useState, useEffect, useLayoutEffect, useRef, useId }
