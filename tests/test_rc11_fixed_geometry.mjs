// Check the shipped stylesheet, not source-text spellings. Fixed geometry is
// resolved at sheet construction; theme-backed sizes still resolve via CSS vars.
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'

const src = readFileSync(new URL('../desktop/plugin.js', import.meta.url), 'utf8')
const asModule = js => `data:text/javascript;base64,${Buffer.from(js).toString('base64')}`
const stubs = {
  '@hermes/plugin-sdk': `
    export const atom = value => ({ get: () => value, set: next => { value = next } })
    export const Badge = 'Badge', Button = 'Button', cn = () => '', Codicon = 'Codicon'
    export const COMPOSER_AREAS = {}, EmptyState = 'EmptyState', host = { state: {} }
    export const PANES_AREA = 'panes', PanelListRow = 'PanelListRow', PanelPill = 'PanelPill'
    export const PanelSectionLabel = 'PanelSectionLabel', ROUTES_AREA = 'routes'
    export const ScrollArea = 'ScrollArea', StatusDot = 'StatusDot'
    export const TRANSCRIPT_DIRECTIVE_AREA = 'transcript.directives'
    export const useMutation = () => {}, useQuery = () => {}, useQueryClient = () => {}, useValue = () => {}
  `,
  react: `export const useEffect = () => {}, useId = () => '', useRef = () => ({}), useState = () => []`,
  'react/jsx-runtime': `export const Fragment = 'Fragment', jsx = (type, props) => ({ type, props }), jsxs = jsx`,
}
const moduleSrc = src.replace(/^} from '(@hermes\/plugin-sdk)'$|^import (\{[^\n]+\}) from '(react(?:\/jsx-runtime)?)'$/gm,
  (_, sdk, names, react) => sdk ? `} from '${asModule(stubs[sdk])}'` : `import ${names} from '${asModule(stubs[react])}'`)
const { PolishStyles, WF_STATE_TOKENS, fixedGeometry } = await import(asModule(moduleSrc + `
export const fixedGeometry = typeof RC11_FIXED_GEOMETRY === 'undefined' ? {} : RC11_FIXED_GEOMETRY
`))
const { children: sheet } = PolishStyles().props
const scopes = {
  'font-size': new Set(['emptyTitle', 'menuGlyph']),
  'border-radius': new Set(['surfaceRadius', 'attributionRadius']),
}
assert.deepEqual(fixedGeometry, { emptyTitle: '18px', menuGlyph: '14px', surfaceRadius: '8px', attributionRadius: '5px' })

// These radii are drawn marks, not card/control shape tiers. Zero is the
// square bottom edge of the gate sheet when it meets the viewport.
const markRadius = new Map([
  ['.wf-gate-opt[data-key]::before', '4px'],
  ['.wf-rec-bar > span', '1px'],
  ['.wf-fan-bar.is-mini > span', '1px'],
])
const used = new Set()
const declarations = new Map()
for (const [, selector, block] of sheet.matchAll(/([^{}]+)\{([^{}]*)\}/g)) {
  const rule = selector.trim()
  for (const [, property, value] of block.matchAll(/(?:^|;)\s*(font-size|border-radius):\s*([^;]+)/g)) {
    declarations.set(`${rule} ${property}`, value.trim())
    const parts = value.trim().split(/\s+/)
    for (const part of parts) {
      const token = /^var\((--wf-[\w-]+)\)$/.exec(part)?.[1]
      if (token) {
        assert.ok(Object.hasOwn(WF_STATE_TOKENS, token) && sheet.includes(`${token}: ${WF_STATE_TOKENS[token]};`), `${rule}: unregistered ${token}`)
        continue
      }
      if (property === 'border-radius' && (markRadius.get(rule) === part || (rule === '.wf-gate-door' && part === '0'))) continue
      const key = [...scopes[property]].find(k => fixedGeometry[k] === part)
      assert.ok(key, `${rule}: ${property} has unregistered value ${part}`)
      used.add(key)
    }
  }
}
assert.deepEqual([...used].sort(), Object.keys(fixedGeometry).sort(), 'every fixed dimension is emitted')
assert.equal(declarations.get('.wf-landing-empty-title font-size'), fixedGeometry.emptyTitle)
assert.equal(declarations.get('.wf-rec-menu > summary font-size'), fixedGeometry.menuGlyph)
assert.equal(declarations.get('.wf-tray border-radius'), fixedGeometry.surfaceRadius)
assert.equal(declarations.get('.wf-tray-head border-radius'), fixedGeometry.surfaceRadius)
assert.equal(declarations.get('.wf-incident border-radius'), fixedGeometry.surfaceRadius)
assert.equal(declarations.get('.wf-steer-attribution border-radius'), fixedGeometry.attributionRadius)
console.log('PASS RC11 emitted font-size/radius registry and fixed geometry')
