// RC11 collection lane: mount ownership, settings gate, and finished-history separation.
import assert from 'node:assert/strict'
import { readFileSync, writeFileSync, mkdtempSync, rmSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join, dirname } from 'node:path'
import { pathToFileURL } from 'node:url'

const here = dirname(new URL(import.meta.url).pathname)
const src = readFileSync(join(here, '..', 'desktop', 'plugin.js'), 'utf8')
const tmp = mkdtempSync(join(tmpdir(), 'wf-r11-collection-'))
try {
  const sdkStub = `
export const atom = value => { let current = value; return { get: () => current, set: next => { current = next } } }
export const Badge='Badge', Button='Button', cn=(...xs)=>xs.filter(Boolean).join(' ')
export const Codicon='Codicon', EmptyState='EmptyState', ScrollArea='ScrollArea'
export const StatusDot='StatusDot', PanelListRow='PanelListRow', PanelPill='PanelPill', PanelSectionLabel='PanelSectionLabel'
export const ROUTES_AREA='routes', PANES_AREA='panes', TRANSCRIPT_DIRECTIVE_AREA='transcript.directives'
export const COMPOSER_AREAS={ tray:'composer.tray', underside:'composer.underside', top:'composer.top' }
export const Tip='Tip', SIDEBAR_NAV_AREA='sidebar.nav', STATUSBAR_AREAS={ left:'statusBar.left', right:'statusBar.right' }
export const host={ state:{ focusedSessionId:atom('runtime-1'), focusedStoredSessionId:atom('stored-1') }, navigate:()=>{}, notify:()=>{} }
export const useMutation=()=>({ isPending:false, mutate:()=>{} })
export const useQueryClient=()=>({ invalidateQueries:()=>{} })
export const useQuery=query=>{
  if (query?.queryKey?.[1] === 'run') return { data: globalThis.__detail }
  return { data: { runs: globalThis.__runs || [] } }
}
export const useValue=atom=>{
  if (globalThis.__overrides?.has(atom)) return globalThis.__overrides.get(atom)
  return atom && typeof atom.get === 'function' ? atom.get() : null
}
export const ctxRestStub=()=>Promise.reject(new Error('no backend in test'))
`
  const reactStub = `
export const useEffect=()=>{}, useId=()=> 'r11', useRef=()=>({ current:null })
export const useState=initial=>[typeof initial==='function' ? initial() : initial, ()=>{}]
export default { useEffect, useId, useRef, useState }
`
  const jsxStub = `
export const jsx=(type, props, key)=>({ type, props:props || {}, key })
export const jsxs=jsx
export const Fragment='Fragment'
`
  const sdkPath = join(tmp, 'sdk.mjs')
  const reactPath = join(tmp, 'react.mjs')
  const jsxPath = join(tmp, 'jsx-runtime.mjs')
  const pluginPath = join(tmp, 'plugin-under-test.mjs')
  writeFileSync(sdkPath, sdkStub)
  writeFileSync(reactPath, reactStub)
  writeFileSync(jsxPath, jsxStub)
  writeFileSync(pluginPath, src
    .replaceAll("'@hermes/plugin-sdk'", JSON.stringify(pathToFileURL(sdkPath).href))
    .replaceAll("'react'", JSON.stringify(pathToFileURL(reactPath).href))
    .replaceAll("'react/jsx-runtime'", JSON.stringify(pathToFileURL(jsxPath).href)))

  const mod = await import(pathToFileURL(pluginPath).href)
  const sdk = await import(pathToFileURL(sdkPath).href)

  // Joined-surface regression: the gate lane's compact action requires these
  // rules in the same emitted stylesheet; the model lane's current-attempt
  // route remains explicitly attributed and does not borrow the configured pin.
  const sheet = mod.PolishStyles()
  assert.equal(sheet.type, 'style', 'the shipped plugin emits one shared style element')
  for (const selector of ['.wf-fleet-meta-wrap', '.wf-fleet-held-status', '.wf-fleet-question-line']) {
    assert.ok(sheet.props.children.includes(selector), `joined gate markup has stylesheet rule ${selector}`)
  }
  const longModel = 'openrouter/anthropic/meridian-reasoner-5-5-20261201-preview-extended-context'
  const view = mod.modelOf(
    { id:'tune', type:'agent', model:'local-demo/worker-next', provider:'local-demo' },
    { route:{ model:longModel, provider:'openrouter', attempt:1, phase:'live' } })
  const modelChip = mod.modelChip(view, 'card')
  const textOf = node => node == null ? '' : Array.isArray(node) ? node.map(textOf).join(' ')
    : typeof node === 'object' ? textOf(node.props?.children) : String(node)
  assert.equal(textOf(modelChip), 'serving meridian-reasoner-5-5…', 'joined node identity stays readable in compact detail')
  assert.ok(modelChip.props.title.includes(`serving ${longModel} · openrouter · attempt 2 · configured local-demo/worker-next`),
    'full current-attempt provider and configured mismatch remain attributable')
  assert.equal(mod.modelChip(mod.modelOf({ id:'unknown', type:'agent' }, {})), null,
    'unknown model identity remains absent rather than inferred')

  const registrations = []
  await mod.default.register({
    rest: async path => path === '/settings' ? { tray: true } : {},
    register: registration => registrations.push(registration)
  })
  await new Promise(resolve => setTimeout(resolve, 0))

  const stripRegistrations = registrations.filter(row => row.id === 'session-strip')
  assert.equal(stripRegistrations.length, 1, 'the session strip has exactly one composer-area registration')
  assert.equal(stripRegistrations[0].area, 'composer.tray', 'the first actually exposed composer slot owns the strip')
  assert.equal(mod.sessionStripArea({ tray: 'tray', underside: 'under', top: 'top' }), 'tray')
  assert.equal(mod.sessionStripArea({ underside: 'under', top: 'top' }), 'under')
  assert.equal(mod.sessionStripArea({ top: 'top' }), 'top')

  // No focused-chat-owned rows means no plugin mount at all; a host/fixture
  // composer surface is not an empty plugin collection.
  globalThis.__runs = []
  globalThis.__overrides = null
  assert.equal(mod.SessionStrip(), null, 'an empty owned ledger emits no plugin border or empty tray')

  const owned = { session_id: 'stored-1' }
  const rows = [
    { id:'held-run', name:'Held review', status:'held', owner:owned, started:'2026-12-12T10:00:00Z', updated:'2026-12-12T10:00:00Z' },
    { id:'partial-run', name:'Partial review', status:'partial', owner:owned, started:'2026-12-12T10:01:00Z', updated:'2026-12-12T10:01:00Z' },
    { id:'running-run', name:'Active review', status:'running', owner:owned, started:'2026-12-12T10:02:00Z', updated:'2026-12-12T10:02:00Z' },
    { id:'finished-run', name:'Finished review', status:'done', owner:owned, started:'2026-12-12T09:00:00Z', updated:'2026-12-12T10:03:00Z' }
  ]
  assert.deepEqual(mod.ownedRuns([...rows, { id:'other-chat', status:'running', owner:{ session_id:'other' } }], 'stored-1').map(row => row.id),
    rows.map(row => row.id), 'only the focused chat owns these collection rows')
  assert.equal(mod.trayShouldShow({ total: rows.length }, false), false, 'settings false hides the tray')
  assert.equal(mod.trayShouldShow({ total: rows.length }, 'true'), false, 'truthy non-boolean settings do not enable the tray')
  assert.equal(mod.trayShouldShow({ total: rows.length }, true), true, 'literal settings true enables the owned collection')
  assert.equal(mod.RunTray({ runs:rows, sid:'stored-1', trayOpen:null, trayEnabled:false }), null,
    'settings-off RunTray renders no plugin tray even for owned rows')

  const tree = mod.RunTray({
    runs: rows, sid:'stored-1', trayEnabled:true,
    trayOpen:{ expanded:true, openRun:null, foldOpen:false },
    trayRef:{ current:null }, onToggleHeader:()=>{}, onToggleRow:()=>{}, onOpenPane:()=>{}
  })
  const walk = (node, predicate, found=[]) => {
    if (node == null || typeof node === 'boolean' || typeof node === 'string') return found
    if (Array.isArray(node)) { node.forEach(child => walk(child, predicate, found)); return found }
    if (predicate(node)) found.push(node)
    if (typeof node.type === 'function') walk(node.type(node.props), predicate, found)
    else walk(node.props?.children, predicate, found)
    return found
  }
  const walkSlots = node => {
    if (node == null || typeof node !== 'object') return []
    if (Array.isArray(node)) return node.flatMap(walkSlots)
    return [node, ...['lead', 'title', 'meta', 'children'].flatMap(key => walkSlots(node.props?.[key]))]
  }
  const gateRun = {
    id:'join-held', name:'Review release', status:'held', owner:{ session_id:'runtime-1' },
    updated:'2026-12-12T10:00:00Z', events:[], metrics:{},
    held_gate:{ id:'review', question:'Approve this release?', options:['approve','hold'] }
  }
  const compactHeld = mod.PaneRow({ run:gateRun, thisChat:false, widthTier:'compact', onAsk:()=>{} })
  const answerAction = walkSlots(compactHeld).find(node => node.type === 'button' && node.props.children === 'Answer…')
  assert.ok(answerAction, 'joined compact held row has its labeled answer action')
  assert.ok(!walkSlots(compactHeld.props.title).includes(answerAction), 'answer is not nested in row selection')
  assert.ok(walkSlots(compactHeld.props.meta).includes(answerAction), 'answer is in the sibling action slot')
  assert.equal(mod.gateRequester({ context:'context is not requester' }), null,
    'the joined requester path does not promote context/owner fallback')

  const label = walk(tree, node => node.props?.className === 'wf-tray-caption')[0]
  assert.equal(label?.props.children, '3 active runs · 1 held · 1 partial · 1 running',
    'the tray caption counts only the three active collection pills')
  const finishedLabel = walk(tree, node => node.props?.className === 'wf-tray-finished-label')
  assert.equal(finishedLabel.length, 1, 'a directly shown clean-finished set has one visible section label')
  assert.equal(finishedLabel[0].props.children, 'Finished · 1', 'the terminal row is explicitly outside the active caption')
  assert.equal(finishedLabel[0].props.role, 'heading')
  assert.equal(finishedLabel[0].props.style.fontSize, 'var(--wf-body-text)', 'the new label stays at the 13px tray text floor')
  const finishedGroup = walk(tree, node => node.props?.className === 'wf-tray-finished')
  assert.equal(finishedGroup.length, 1, 'finished history is its own labelled group')
  assert.equal(finishedGroup[0].props.role, 'group')
  const trayRows = walk(tree, node => node.props?.className === 'wf-tray-row')
  assert.deepEqual(trayRows.map(row => row.props['data-tray-row']), ['held-run','partial-run','running-run','finished-run'],
    'active rows remain first and finished history remains separately reachable')
  for (const row of trayRows) {
    const opens = walk(row, node => node.props?.className === 'wf-tray-open')
    assert.equal(opens.length, 1, `row ${row.props['data-tray-row']} has exactly one Open handoff`)
    assert.equal(opens[0].props.children, 'Open')
  }
  assert.equal(walk(tree, node => typeof node.type === 'function' && node.type.name === 'GateActions').length, 0,
    'the tray does not duplicate held-gate answer controls')

  console.log('PASS test_r11_collection (single composer slot, empty ownership, literal settings gate, finished-history separation and Open access)')
} finally {
  rmSync(tmp, { recursive:true, force:true })
}
