#!/usr/bin/env node
// R12 O-3 fleet-row rendering: live route, configured-only, and unknown.
import assert from 'node:assert/strict'
import { readFileSync, writeFileSync, mkdtempSync, rmSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join, resolve, dirname } from 'node:path'
import { fileURLToPath, pathToFileURL } from 'node:url'

const here = dirname(fileURLToPath(import.meta.url))
const root = process.env.R12_REPO_ROOT ? resolve(process.env.R12_REPO_ROOT) : resolve(here, '../..')
const src = readFileSync(join(root, 'desktop/plugin.js'), 'utf8')
const tmp = mkdtempSync(join(tmpdir(), 'r12-model-ui-'))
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
export const useQuery=()=>({ data:null, error:null, isFetching:false })
export const useQueryClient=()=>({ invalidateQueries:()=>{} })
export const useValue=atom=>atom && typeof atom.get==='function' ? atom.get() : null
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
  const walk = node => node == null || typeof node !== 'object' ? []
    : Array.isArray(node) ? node.flatMap(walk)
      : [node, ...Object.values(node.props || {}).filter(v => typeof v !== 'function').flatMap(walk)]
  const text = node => node == null ? '' : Array.isArray(node) ? node.map(text).join(' ')
    : typeof node === 'object' ? Object.values(node.props || {}).filter(v => typeof v !== 'function').map(text).join(' ')
      : String(node)
  const base = {
    id: 'demo-model', name: 'demo-model', status: 'running', terminal: false,
    started: Date.now() - 1800000, updated: Date.now(), nodes_done: 1, nodes_skipped: 0, nodes_total: 2,
    description: 'Observed model retry — tune pass running', owner: { session_id: 'chat:demo-model' },
    owner_profile: 'nynaeve',
    metrics: { tokens_in: 18000000, tokens_out: 1200000, api_calls: 154, tool_calls: 88,
      cost: 12.08, last_activity: Math.floor(Date.now() / 1000) - 12, live: 1 }
  }
  const full = 'openrouter/anthropic/meridian-reasoner-5-5-20261201-preview-extended-context'
  const execution = {
    node_id: 'tune', type: 'agent', model: 'local-demo/worker-next', provider: 'local-demo',
    metrics: { route: { model: full, provider: 'openrouter', phase: 'live', attempt: 1 } }
  }
  const render = run => mod.PaneRow({ run, thisChat: false, widthTier: 'wide', onAsk: () => {} })
  const servedRow = render({ ...base, execution })
  const fact = walk(servedRow).find(n => n.props?.className === 'wf-fleet-fact')
  assert.ok(fact, 'running summary has a status/time fact line')
  const chip = walk(fact).find(n => n.props?.['data-model'] === 'served')
  assert.ok(chip, 'live run summary visibly carries its served route')
  assert.match(text(fact), /Running/)
  const factText = text(fact).replace(/\s+/g, ' ')
  assert.ok(factText.includes('serving meridian-reasoner-5-5…'),
    `compact label is short but explicit: ${JSON.stringify(factText)}`)
  assert.equal(chip.props.title,
    `serving ${full} · openrouter · attempt 2 · configured local-demo/worker-next`)

  const configuredRow = render({ ...base, execution: { ...execution, metrics: {} } })
  const configured = walk(configuredRow).find(n => n.props?.['data-model'] === 'configured')
  assert.ok(configured, 'configured-only identity is visibly labeled rather than implied served')
  assert.ok(text(configured).replace(/\s+/g, ' ').includes('cfg worker-next'))
  assert.ok(configured.props.title.includes('not observed'))

  const unknownRow = render(base)
  assert.equal(walk(unknownRow).filter(n => n.props?.['data-model']).length, 0,
    'unknown summaries do not fabricate a model label')
  console.log('PASS test-pane-row (served attempt, explicit configured fallback, unknown absence)')
} finally {
  rmSync(tmp, { recursive: true, force: true })
}
