#!/usr/bin/env node
// R11 O-3 regression: visible route attribution, compact readable names, and full detail.
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { dirname, join } from 'node:path'
import { fileURLToPath } from 'node:url'
import { loadPlugin } from './lib/plugin_harness.mjs'

const here = dirname(fileURLToPath(import.meta.url))
const src = readFileSync(join(here, '..', 'desktop', 'plugin.js'), 'utf8')
const grab = name => {
  const i = src.indexOf(`function ${name}(`)
  assert.ok(i >= 0, `plugin.js must define ${name}`)
  let depth = 0, j = src.indexOf(') {', i) + 2
  for (; j < src.length; j++) if (src[j] === '{') depth++; else if (src[j] === '}' && --depth === 0) break
  return src.slice(i, j + 1)
}
const jsx = (type, props, key) => ({ type, props: props || {}, key })
const jsxs = jsx
const walk = node => Array.isArray(node) ? node.flatMap(walk)
  : node && typeof node === 'object' ? [node, ...Object.values(node.props || {}).flatMap(walk)] : []
const text = node => walk(node).flatMap(n =>
  typeof n.props?.children === 'string' ? [n.props.children] : []).join(' ')

// The model view-model is the MODULE's (import-with-stub harness), not a slice.
const { modelOf, modelChip } = await loadPlugin()
const configured = 'local-demo/worker-default'
const full = 'openrouter/anthropic/meridian-reasoner-5-5-20261201-preview-extended-context'
const served = { route: { model: full, provider: 'openrouter', attempt: 1, phase: 'live' } }
const agent = { id: 'tune', type: 'agent', model: configured, provider: 'local-demo' }

// A long live route is visibly attributed and shortened to a readable model family.
{
  const view = modelOf(agent, served)
  const card = modelChip(view, 'card')
  assert.equal(view.kind, 'served')
  assert.equal(view.short, 'meridian-reasoner-5-5…')
  assert.match(text(card), /^serving meridian-reasoner-5-5…$/)
  assert.equal(card.props['data-model'], 'served')
  assert.match(card.props.title, /^serving openrouter\/anthropic\/meridian-reasoner-5-5-20261201-preview-extended-context · openrouter · attempt 2 · configured local-demo\/worker-default$/)
  for (const mode of ['pill', 'cell']) {
    const chip = modelChip(view, mode)
    assert.match(text(chip), /^serving meridian-reasoner-5-5…$/)
    assert.ok(chip.props.style.minWidth === 0 && chip.props.style.overflow === 'hidden')
  }
  const detail = modelChip(view, 'detail')
  assert.equal(detail.props.children,
    `serving ${full} · openrouter · attempt 2 · configured ${configured}`)
  assert.equal(detail.props.style.overflowWrap, 'anywhere')
}

// Full canonical IDs decide whether a configured pin is redundant. The two
// dates intentionally collapse to the same card label; that visual shorthand
// must not erase distinct provenance.
{
  const configuredFull = 'openrouter/anthropic/meridian-reasoner-5-5-20261201-preview-extended-context'
  const servedFull = 'openrouter/anthropic/meridian-reasoner-5-5-20261202-preview-extended-context'
  const pin = modelOf({ ...agent, model: configuredFull, provider: 'openrouter' }, null)
  const view = modelOf({ ...agent, model: configuredFull, provider: 'openrouter' }, {
    route: { model: servedFull, provider: 'openrouter', attempt: 0, phase: 'live' }
  })
  assert.notEqual(configuredFull, servedFull)
  assert.equal(pin.short, view.short, 'different full IDs share the same compact label')
  assert.equal(view.configured, configuredFull, 'same short label does not make distinct full IDs equal')
  assert.equal(modelChip(view, 'detail').props.children,
    `serving ${servedFull} · openrouter · configured ${configuredFull}`)

  const providerEquivalent = modelOf({ ...agent,
    model: 'openrouter/anthropic/meridian-reasoner-5-5-20261202-preview-extended-context', provider: 'openrouter'
  }, { route: { model: 'anthropic/meridian-reasoner-5-5-20261202-preview-extended-context', provider: 'openrouter', phase: 'live' } })
  assert.equal(providerEquivalent.configured, null,
    'a provider-prefixed pin equals the same canonical route ID without the own-provider prefix')

  const punctuationModel = 'claude-synthetic-3.5-preview'
  const punctuationRoute = punctuationModel.replace('3.5-', '3-5-')
  const anthropicPin = modelOf({ ...agent, model: `anthropic/${punctuationModel}`, provider: 'anthropic' }, null)
  const anthropicEquivalent = modelOf({ ...agent, model: `anthropic/${punctuationModel}`, provider: 'anthropic' }, {
    route: { model: punctuationRoute, provider: 'anthropic', phase: 'live' }
  })
  assert.notEqual(anthropicPin.short, anthropicEquivalent.short,
    'canonical equality is tested with differing compact punctuation too')
  assert.equal(anthropicEquivalent.configured, null,
    'Anthropic canonical punctuation matches wfcommon.canonical_model_id')
}

// Settled execution and configured-only route use visible, distinct words.
{
  const settled = modelOf(agent, { route: { ...served.route, phase: 'settled', attempt: 0 } })
  assert.match(text(modelChip(settled, 'card')), /^served meridian-reasoner-5-5…$/)
  assert.equal(modelChip(settled, 'detail').props.children,
    `served ${full} · openrouter · configured ${configured}`)

  const pin = modelOf(agent, null)
  assert.equal(text(modelChip(pin, 'card')), 'configured worker-default')
  assert.equal(text(modelChip(pin, 'pill')), 'cfg worker-default')
  assert.equal(modelChip(pin, 'detail').props.children,
    'configured local-demo/worker-default · local-demo · not observed')
}

// Unknown/non-agent models stay absent; fan parents never become a child's served route.
{
  assert.equal(modelChip(modelOf({ id: 'unknown', type: 'agent' }, {})), null)
  assert.equal(modelOf({ id: 'gate', type: 'gate', model: configured }, served), null)
  const parent = { ...agent, fanout: { items: ['one'] } }
  assert.equal(modelOf(parent, served).kind, 'configured')
  assert.equal(modelOf(parent, {}, { item: true }), null)
  assert.equal(modelOf({ id: 'fan' }, served, { item: true }).full, full)
}

console.log('ALL PASS test_model_format_o3_r11 (visible served/configured, compact long ID, full provider/attempt, unknown, fan-item provenance)')
