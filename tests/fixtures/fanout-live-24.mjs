// Minimal synthetic read-model fixture for the shipped fan-out UI tests.
// Terminal states ride item.finished; only verified item metrics establish the
// six live arms. Started events alone do not turn a missing metrics row live.
const lanes = [
  'alpha', 'bravo', 'cinder', 'delta', 'echo', 'foxtrot', 'golf', 'hotel',
  'india', 'juliet', 'kilo', 'lima', 'mike', 'november', 'oscar', 'papa',
  'quebec', 'romeo', 'sierra', 'tango', 'uniform', 'victor', 'whiskey', 'x-ray'
]
const mix = [...Array(10).fill('done'), 'failed', 'failed', ...Array(6).fill('running'),
  'cancelled', ...Array(5).fill('pending')]
const events = [{ event: 'run.started' }]
for (let index = 0; index < mix.length; index++) {
  const status = mix[index]
  if (status === 'pending') continue
  events.push({ event: 'item.started', node: 'fan', index })
  if (status === 'running') continue
  events.push({
    event: 'item.finished', node: 'fan', index,
    status: status === 'cancelled' ? 'failed' : status,
    error_class: status === 'failed' ? 'timeout' : status === 'cancelled' ? 'cancelled' : null,
    error: status === 'failed' ? 'child exceeded its wall' : status === 'cancelled' ? 'cancelled: stopped' : null
  })
}

export const FANOUT_LIVE_24 = {
  id: 'demo-fan24-live',
  graph: { nodes: [{ id: 'fan', type: 'agent', fanout: {
    items: lanes.map((lane, index) => ({ name: `Evidence ${index + 1}`, lane })),
    goal: 'Gather evidence for lane {lane}'
  } }] },
  nodes: { fan: {
    type: 'agent', status: 'running', fanout: true, output: null,
    item_metrics: Object.fromEntries([12, 13, 14, 15, 16, 17].map(index => [index, { live: 1 }]))
  } },
  events
}
