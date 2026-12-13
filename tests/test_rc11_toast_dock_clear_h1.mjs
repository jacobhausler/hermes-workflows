#!/usr/bin/env node
/**
 * H1 + M2 at frame 06 (rc11 visual52 verdict) — the held-arrival toast.
 *
 * H1: the mounted toast covered an actionable dock pill (frame 06: pill 3
 *     'Observed model retry…' [973,942,1281,986) under the toast
 *     [972,782,1412,972) — 308x30 of a 308x44 control). The fix is a MEASURED
 *     lift: the SessionStrip publishes the viewport band it occupies and the
 *     toast bottom rides above it. Pinned here:
 *       (a) the toast reads that band and adds it to the 28px inset;
 *       (b) a zero band keeps the plain 28px inset (no strip mounted);
 *       (c) the strip publishes the band from its own measured box and clears
 *           it on teardown — never a hardcoded dock height.
 * M2: the age line repeated the workflow the heading already names and its
 *     64-char clip then ate the gate scope ('held at the sign-off'). Pinned:
 *       (d) requester stays on the heading, question stays verbatim;
 *       (e) the age line carries the gate scope FIRST and never restates a
 *           workflow the requester line already names;
 *       (f) a title that DOES add identity survives, after the scope, inside
 *           the same 64-char budget;
 *       (g) Answer + Dismiss are still on the surface (no CTA loss).
 *
 * The real desktop/plugin.js bytes are read and the real HeldToast source is
 * evaluated with its dependencies injected — the same idiom as
 * tests/test_composer_owner.mjs, so a new dependency in HeldToast fails here
 * loudly instead of silently.
 */
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'

const src = readFileSync(new URL('../desktop/plugin.js', import.meta.url), 'utf8')

const functionSource = name => {
  const start = src.indexOf(`function ${name}(`)
  assert.notEqual(start, -1, `missing ${name}`)
  let brace = src.indexOf(') {', start) + 2
  let depth = 0
  let end = brace
  for (; end < src.length; end++) {
    if (src[end] === '{') depth++
    else if (src[end] === '}' && --depth === 0) break
  }
  return src.slice(start, end + 1)
}

const element = (type, props, key) => ({ type, props: props || {}, key })
const clipChars = (text, n) => {
  const t = String(text || '')
  return t.length <= n ? t : `${t.slice(0, n - 1).trimEnd()}…`
}
const heldFor = () => '7m'
const gateRequester = gate => (typeof gate?.requester === 'string' && gate.requester.trim()
  ? { full: gate.requester.trim() } : { full: 'requester not recorded' })
const gateAsker = gate => gateRequester(gate)
const displayTitle = run => run.title || run.name

const liftAtom = (() => {
  let v = 0
  return { get: () => v, set: n => { v = n } }
})()

const heldToast = new Function('jsxs', 'jsx', 'gateAsker', 'gateRequester', 'heldFor', 'displayTitle',
  'clipChars', 'HELD_GLYPH', 'useValue', '$toastLift',
  `${functionSource('HeldToast')}; return HeldToast`)(
  element, element, gateAsker, gateRequester, heldFor, displayTitle, clipChars, '◇',
  a => (a && typeof a.get === 'function' ? a.get() : null), liftAtom)

const walk = (value, pred) => {
  if (Array.isArray(value)) return value.map(item => walk(item, pred)).find(Boolean) || null
  if (!value || typeof value !== 'object') return null
  if (pred(value)) return value
  return walk(value.props?.children, pred)
}
const lineText = toast => {
  const age = walk(toast, n => n.props?.className === 'wf-toast-line wf-toast-meta')
  return age?.props?.children ?? null
}
const buttons = node => {
  const out = []
  const visit = n => {
    if (n == null || typeof n === 'boolean' || typeof n === 'string') return
    if (Array.isArray(n)) return n.forEach(visit)
    if (n.type === 'button') out.push(n.props)
    visit(n.props?.children)
  }
  visit(node)
  return out
}

// The frame-06 shape: the gate declares a requester that IS the workflow's own
// name, and the run title repeats it — the exact duplication M2 rules out.
const RUN = {
  id: 'demo-hold',
  name: 'Isolated review workflow',
  title: 'Isolated review workflow — held at the sign-off',
  status: 'held',
  owner: { session_id: 'chat:demo-hold-owner' },
  held_gate: {
    id: 'sign',
    question: 'Sign off the batch for release?',
    requester: 'isolated review workflow',
    context: 'Round 11 reskin proof fleet. One click answers.'
  }
}

// -- (e) no repeated workflow, scope intact, requester + question intact ------
{
  const toast = heldToast({ run: RUN, more: 1, onAnswer() {}, onDismiss() {} })
  const heading = walk(toast, n => n.props?.className === 'wf-toast-line wf-toast-strong')
  assert.equal(heading?.props?.children, '◇ Held · isolated review workflow',
    'the requester the gate declares still heads the toast (M2 keeps it)')
  const question = walk(toast, n => n.props?.className === 'wf-toast-question wf-toast-strong')
  assert.equal(question?.props?.children, 'Sign off the batch for release?', 'the question stays verbatim')
  const age = lineText(toast)
  assert.equal(age, 'held 7m · gate sign',
    'age line = age + gate scope: no restatement of the workflow the heading names, no clipped scope')
  assert.ok(!String(age).includes('Isolated review workflow'),
    'the workflow named on the heading is never printed a second time')
  assert.ok(String(age).includes('gate sign'), 'the gate scope survives (frame 06 lost it to the clip)')
  assert.ok(String(age).length <= 64, 'the copy budget (<=64 chars) still holds')
  assert.equal(walk(toast, n => n.props?.className === 'wf-toast-line wf-toast-meta' && n.props?.title)?.props?.title,
    'Isolated review workflow — held at the sign-off / sign',
    'the full run / gate pair stays available on the title attribute')
  assert.deepEqual(buttons(toast).map(b => b.children), ['Answer', 'Dismiss'],
    'both CTAs survive — H1 is fixed by placement, never by dropping a control')
  assert.ok(buttons(toast).every(b => b.disabled !== true), 'both CTAs stay enabled')
}

// -- (f) a distinct requester keeps the run identity, after the scope ---------
{
  const run = {
    ...RUN,
    title: 'Twelve-node tone sweep — held at the merge',
    held_gate: { ...RUN.held_gate, id: 'merge', requester: '@mira' }
  }
  const age = String(lineText(heldToast({ run, onAnswer() {}, onDismiss() {} })))
  assert.ok(age.startsWith('held 7m · gate merge · Twelve-node tone sweep'),
    'the gate scope leads and the title that adds identity follows it')
  assert.equal(age, 'held 7m · gate merge · Twelve-node tone sweep — held at the mer…',
    'an over-budget line loses the TITLE tail, never the scope')
  assert.ok(age.length <= 64, 'and it still holds the 64-char budget')

  const short = { ...run, title: 'Tone sweep' }
  assert.equal(lineText(heldToast({ run: short, onAnswer() {}, onDismiss() {} })),
    'held 7m · gate merge · Tone sweep', 'an in-budget title is printed whole, once')
}

// -- (a)(b) the measured lift, and the unchanged inset without a dock --------
{
  liftAtom.set(0)
  const plain = heldToast({ run: RUN, onAnswer() {}, onDismiss() {} })
  assert.equal(plain.props.style.bottom, 28, 'no composer strip mounted -> the measured 28px inset')

  liftAtom.set(113) // frame 06 at 1440x1000: strip top 887 -> 113px band
  const lifted = heldToast({ run: RUN, onAnswer() {}, onDismiss() {} })
  assert.equal(lifted.props.style.bottom, 153,
    'the toast bottom rides the measured dock band plus 12px of air (113 + 12 + 28)')
  assert.equal(lifted.props.style.position, 'fixed', 'placement stays fixed (sheet never positions)')
  assert.equal(lifted.props.style.right, 28, 'the right inset is untouched')
  liftAtom.set(0)
}

// -- (c) the strip is the one publisher, from its own measured box -----------
{
  const strip = functionSource('SessionStrip')
  assert.match(strip, /\$toastLift\.set\(/, 'SessionStrip publishes the band the toast reads')
  assert.match(strip, /getBoundingClientRect\(\)/, 'the band comes from a measured box, not a constant')
  assert.match(strip, /new ResizeObserver\(/, 'dock reflow (tray expansion, pill wrap) re-publishes')
  assert.match(strip, /\$toastLift\.set\(0\)/, 'teardown clears the band so the inset returns to 28px')
  assert.equal((src.match(/window\.addEventListener/g) || []).length, 1,
    'the window listener budget is unchanged (the one SessionStrip click-away)')
  assert.ok(!/document\./.test(src), 'still SDK-only: no document.* anywhere')
}

// -- (h) the list reserve rides the same band (R20:370-374 scroll-clear) ------
{
  assert.match(src, /const toastReserve = toastShowing && dockLift \? 150 \+ dockLift \+ 12 : 0/,
    'the fleet-list reserve rides the measured band, not the 150px no-dock floor')
  assert.match(src, /\.\.\.\(toastReserve \? \{ paddingBottom: toastReserve \} : null\)/,
    'and it lands as an inline padding-bottom on the list (the sheet :has() floor stays the no-dock case)')
}

console.log('PASS rc11 toast-clears-dock (H1 placement + M2 copy budget)')
