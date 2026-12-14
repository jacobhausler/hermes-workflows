// ONE import-with-stub loader for the desktop half.
//
// The shipped pattern (tests/test_h3_settled_word_19.mjs) imports the REAL
// plugin module with the three SDK/render specifiers pointed at stubs, so a test
// drives the module's own bindings: a rename, a re-format or an `export `
// prefix inside desktop/plugin.js cannot red a test that never reads its source
// text, and no test can pass against a stale slice of it.
//
// Usage:
//   import { loadPlugin, walk, textOf } from './lib/plugin_harness.mjs'
//   const { fanCounts, fanSummary } = await loadPlugin()
//
// Stub surface rules:
//  - atoms are REAL (get/set) so a test can drive selection state and read the
//    effect back, exactly as the shipped atoms behave;
//  - `useState` is props-driven ([init, noop]): a component under test is
//    re-rendered with the next props to simulate its own state move, which keeps
//    every assertion a statement about the tree, never about hook internals;
//  - `hooks.react` / `hooks.sdk` may be replaced per variant (memoised by key)
//    when a case genuinely needs a different hook contract.
import { mkdtempSync, readFileSync, rmSync, writeFileSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { dirname, join } from 'node:path'
import { fileURLToPath, pathToFileURL } from 'node:url'

const here = dirname(fileURLToPath(import.meta.url))
export const SRC_PATH = join(here, '..', '..', 'desktop', 'plugin.js')
export const readPluginSource = () => readFileSync(SRC_PATH, 'utf8')

export const SDK_NAMES = [
  'atom', 'Badge', 'Button', 'cn', 'Codicon', 'COMPOSER_AREAS', 'EmptyState', 'host',
  'PANES_AREA', 'PanelListRow', 'PanelPill', 'PanelSectionLabel', 'ROUTES_AREA',
  'ScrollArea', 'StatusDot', 'TRANSCRIPT_DIRECTIVE_AREA', 'useMutation', 'useQuery',
  'useQueryClient', 'useValue'
]

// The stub SDK: every export the module's import list names, with the hooks and
// atoms behaving (not merely existing) so a test can read state back.
export const sdkStub = () => `
const cell = v => { let x = v; return { get: () => x, set: n => { x = n }, peek: () => x } }
export const atom = cell
export const Badge = 'Badge', Button = 'Button', Codicon = 'Codicon', StatusDot = 'StatusDot'
export const EmptyState = 'EmptyState', ScrollArea = 'ScrollArea'
export const PanelListRow = 'PanelListRow', PanelPill = 'PanelPill', PanelSectionLabel = 'PanelSectionLabel'
export const cn = (...a) => a.filter(Boolean).join(' ')
export const ROUTES_AREA = 'routes', PANES_AREA = 'panes', TRANSCRIPT_DIRECTIVE_AREA = 'transcript.directives'
export const COMPOSER_AREAS = { top: 'composer.top', underside: 'composer.underside' }
export const queries = { list: { runs: [] }, run: null, settings: {} }
export const useQuery = q => {
  const key = Array.isArray(q?.queryKey) ? q.queryKey[1] : undefined
  if (key === 'run') return { data: queries.run, error: null, isFetching: false }
  if (key === 'settings') return { data: queries.settings, error: null, isFetching: false }
  return { data: queries.list, error: null, isFetching: false }
}
export const useMutation = () => ({ isPending: false, mutate: () => {}, mutateAsync: () => Promise.resolve() })
export const useQueryClient = () => ({ invalidateQueries: () => {} })
export const useValue = a => (a && typeof a.get === 'function' ? a.get() : null)
export const host = {
  state: { focusedSessionId: cell(''), focusedStoredSessionId: cell('') },
  notify: () => {}, navigate: () => {}, openSession: () => {}
}
`

export const reactStub = () => `
export const useEffect = () => {}, useLayoutEffect = () => {}, useInsertionEffect = () => {}
export const useId = () => 't-0', useRef = () => ({ current: null })
export const useState = init => [typeof init === 'function' ? init() : init, () => {}]
export const useReducer = (r, init) => [init, () => {}]
export const useMemo = f => f(), useCallback = f => f
export const createContext = v => ({ Provider: 'Provider', value: v })
export const useContext = c => c?.value
export default { useEffect, useId, useRef, useState, useMemo, useCallback }
`

export const jsxStub = () => `
export const jsx = (type, props, key) => ({ type, props: props || {}, key })
export const jsxs = jsx, Fragment = 'Fragment'
`

const loaded = new Map()
const stubsState = { dir: null, paths: null }
// Per-variant stub dirs: 'default' is the shared set, and a named variant gets
// its own so one case can change a contract (e.g. a host that refuses every
// call) without moving every other case.
const variantState = new Map()

const writeStubs = (variant = 'default') => {
  const dir = mkdtempSync(join(tmpdir(), `wf-plugin-harness-${variant}-`))
  const paths = {
    sdk: join(dir, 'sdk-stub.mjs'),
    react: join(dir, 'react-stub.mjs'),
    jsx: join(dir, 'jsx-stub.mjs')
  }
  writeFileSync(paths.sdk, variant === 'host-refuses' ? hostRefusesSdkStub() : sdkStub())
  writeFileSync(paths.react, reactStub())
  writeFileSync(paths.jsx, jsxStub())
  return { dir, paths }
}

const rewrite = (src, paths) => src
  .replaceAll("'@hermes/plugin-sdk'", JSON.stringify(pathToFileURL(paths.sdk).href))
  .replaceAll("'react/jsx-runtime'", JSON.stringify(pathToFileURL(paths.jsx).href))
  .replaceAll("'react'", JSON.stringify(pathToFileURL(paths.react).href))

/**
 * Import desktop/plugin.js once (memoised per variant).
 * @param {{variant?: string}} [opts] `variant` names a distinct stub set a case
 *   needs (each builds its own temp stubs; the default set is shared).
 */
export async function loadPlugin (opts = {}) {
  const variant = opts.variant || 'default'
  if (loaded.has(variant)) return loaded.get(variant)
  const pending = (async () => {
    if (variant === 'default' && !stubsState.dir) Object.assign(stubsState, writeStubs())
    if (variant !== 'default' && !variantState.has(variant)) variantState.set(variant, writeStubs(variant))
    const stubs = variant === 'default' ? stubsState : variantState.get(variant)
    const url = pathToFileURL(join(stubs.dir, `plugin-${variant}.mjs`))
    writeFileSync(url, rewrite(readPluginSource(), stubs.paths))
    // Self-cleaning: the stub dirs are temporary by construction and the module
    // is already resident, so drop them when this case's process ends. (A case
    // that exits through process.exit still fires 'exit'.)
    process.once('exit', cleanupHarness)
    return import(url.href)
  })()
  loaded.set(variant, pending)
  return pending
}

/** A host that REFUSES: every property read or call throws. A function proved
 *  against it makes no host contact — the behavioural form of "no window door
 *  is pretended at", which a source-text scan can only approximate. */
export const hostRefusesSdkStub = () => sdkStub().replace(
  /export const host = \{[\s\S]*?\n\}/,
  `export const host = new Proxy({}, { get (_, key) { throw new Error('host.' + String(key) + ' touched') } })`
)

/**
 * Load the stub SDK module as a test sees it (real atoms, settable queries).
 * Lets a case seed `queries.run` before rendering a component.
 */
export async function loadSdkStub () {
  await loadPlugin()
  // Import is memoised by URL, so this is the same module instance the plugin
  // closed over: writing `queries.run` here seeds the next render.
  return import(pathToFileURL(stubsState.paths.sdk).href)
}

/** Materialise a jsx element tree: components are called, children flattened. */
export const walk = node => Array.isArray(node)
  ? node.flatMap(walk)
  : node && typeof node === 'object'
    ? typeof node.type === 'function'
      ? walk(node.type(node.props || {}))
      : [node, ...Object.values(node.props || {}).flatMap(walk)]
    : []

/** Every string a tree renders, depth-first, space-joined. */
export const textOf = node => walk(node)
  .map(n => (typeof n === 'string' || typeof n === 'number' ? String(n) : ''))
  .join(' ')

/** Elements of one type (string tag or component) anywhere in the tree. */
export const byType = (node, type) => walk(node).filter(n => n.type === type)

/** First element whose props satisfy `test`. */
export const findEl = (node, test) => walk(node).find(n => n.props && test(n.props))

export function cleanupHarness () {
  for (const st of [stubsState, ...variantState.values()]) {
    if (st.dir) { try { rmSync(st.dir, { recursive: true, force: true }) } catch { /* already gone */ } }
    st.dir = null
  }
  variantState.clear()
  loaded.clear()
}
