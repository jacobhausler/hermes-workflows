// R12 collection acceptance: composer placement, attention membership, history boundary, owner honesty.
import assert from 'node:assert/strict'
import { readFileSync, writeFileSync, mkdtempSync, rmSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join, dirname } from 'node:path'
import { pathToFileURL } from 'node:url'

const here = dirname(new URL(import.meta.url).pathname)
const src = readFileSync(join(here, '..', 'desktop', 'plugin.js'), 'utf8')
const tmp = mkdtempSync(join(tmpdir(), 'wf-r12-collection-'))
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
export const useEffect=()=>{}, useId=()=> 'r12', useRef=()=>({ current:null })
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
  const registrations = []
  await mod.default.register({
    rest: async path => path === '/settings' ? { tray: true } : {},
    register: registration => registrations.push(registration)
  })
  await new Promise(resolve => setTimeout(resolve, 0))

  const strip = registrations.filter(row => row.id === 'session-strip')
  assert.equal(strip.length, 1, 'one collection mount is registered')
  assert.equal(strip[0].area, 'composer.tray', 'the collection uses the available composer slot, not a workspace specimen')
  assert.equal(mod.sessionStripArea({ underside:'under', top:'top' }), 'under', 'missing tray slot falls back to composer underside')
  assert.equal(mod.sessionStripArea({ top:'top' }), 'top', 'older composer APIs retain the guarded top fallback')

  assert.equal(mod.directivePhrase({ status:'held' }).text, 'Held — owner unknown',
    'an absent owner is explicit, never silently omitted or fabricated')
  assert.equal(mod.directivePhrase({ status:'held', owner_profile:'known-agent', owner:{ session_id:'chat-known' } }).text,
    'Held — awaiting @known-agent', 'a resolved owner label is preserved')
  assert.equal(mod.directivePhrase({ status:'held', owner:{ session_id:'chat-known' } }).text,
    'Held — awaiting @chat-known', 'a known raw owner remains available when no profile label exists')

  const owner = { session_id:'stored-1' }
  const rows = [
    { id:'held-run', name:'Held review', status:'held', owner, started:'2026-12-12T10:00:00Z', updated:'2026-12-12T10:00:00Z' },
    { id:'partial-run', name:'Partial review', status:'partial', owner, started:'2026-12-12T10:01:00Z', updated:'2026-12-12T10:01:00Z' },
    { id:'running-run', name:'Active review', status:'running', owner, started:'2026-12-12T10:02:00Z', updated:'2026-12-12T10:02:00Z' },
    { id:'finished-run', name:'Finished history', status:'done', owner, started:'2026-12-12T09:00:00Z', updated:'2026-12-12T10:03:00Z' },
    { id:'failed-run', name:'Failed history', status:'failed', owner, started:'2026-12-12T08:00:00Z', updated:'2026-12-12T10:04:00Z' },
    { id:'other-chat', name:'Foreign run', status:'running', owner:{ session_id:'other' } }
  ]
  const ownedRows = mod.ownedRuns(rows, 'stored-1')
  assert.deepEqual(ownedRows.map(row => row.id),
    ['held-run','partial-run','running-run','finished-run','failed-run'], 'collection ownership remains bound to this chat')
  // review33 R1: the tray is the ATTENTION set — held/partial PLUS failed (and
  // interrupted); clean-finished history (done) stays in Workflows.
  assert.deepEqual(mod.trayRunningLabel(ownedRows).line, '3 of 4 runs need you · 1 held · 1 partial · 1 failed',
    'caption states the collection total (4 attention pills) and every attention clause it counts')
  const collectionRows = ownedRows.filter(row => ['held','partial','failed','interrupted','running'].includes(row.status))
  assert.equal(mod.trayShouldShow({ rows: collectionRows }, false), false, 'settings false keeps the collection hidden')
  assert.equal(mod.trayShouldShow({ rows: collectionRows }, 'true'), false, 'only literal true enables the collection')
  assert.equal(mod.trayShouldShow({ rows: collectionRows }, true), true, 'a non-empty approved collection mounts when enabled')
  assert.equal(mod.trayShouldShow({ rows:[] }, true), false, 'history-only/empty tray does not mount')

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
  const caption = walk(tree, node => node.props?.className === 'wf-tray-caption')[0]
  assert.equal(caption?.props.children, '3 of 4 runs need you · 1 held · 1 partial · 1 failed')
  const trayRows = walk(tree, node => node.props?.className === 'wf-tray-row')
  assert.deepEqual(trayRows.map(row => row.props['data-tray-row']), ['held-run','partial-run','failed-run','running-run'],
    'held/partial/failed attention and running rows remain; clean-finished history stays in Workflows')
  assert.equal(walk(tree, node => node.props?.className === 'wf-tray-finished').length, 0,
    'the composer collection does not grow a terminal-history section')
  for (const row of trayRows) {
    const opens = walk(row, node => node.props?.className === 'wf-tray-open')
    assert.equal(opens.length, 1, `row ${row.props['data-tray-row']} retains one guarded Open handoff`)
    assert.equal(opens[0].props.children, 'Open')
  }
  assert.equal(walk(tree, node => typeof node.type === 'function' && node.type.name === 'GateActions').length, 0,
    'collection rows never duplicate gate-answer controls')
  assert.equal(mod.RunTray({ runs:[rows[3]], sid:'stored-1', trayEnabled:true }), null,
    'history-only ownership does not leave an empty composer collection mounted')
  assert.equal(mod.RunTray({ runs:rows, sid:'stored-1', trayEnabled:false }), null,
    'the setting gate continues to suppress the collection')

  console.log('PASS test_r12_collection (composer mount, active/attention boundary, history exclusion, guarded access, honest directive owner)')
} finally {
  rmSync(tmp, { recursive:true, force:true })
}
