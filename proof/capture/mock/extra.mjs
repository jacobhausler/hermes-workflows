// Handwritten fixture runs for the RC11 re-roll capture (see SHOOT.md §Frame
// states). The generated `payloads.mjs` stays untouched; boot.mjs merges
// LIST_EXTRA.runs into the census and DETAILS_EXTRA into the detail map, so
// every frame below is still rendered by the shipped plugin.js over the
// plugin's real read-model shapes — invented ids, invented facts.
const T = 1796498500 // fixed census clock — older than every generated run, so
                     // the generated demo-hold stays the freshest held row and
                     // the Asks door opens on the same gate in every frame.

const fan24Results = []
const fan24Items = []
{
  const callSigns = ['alpha','bravo','cinder','delta','echo','foxtrot','golf','hotel',
    'india','juliet','kilo','lima','mike','november','oscar','papa','quebec','romeo',
    'sierra','tango','uniform','victor','whiskey','x-ray']
  for (let i = 0; i < callSigns.length; i++) {
    const out = { result: 'ok', goal: `Review lane ${callSigns[i]} TELEMETRY-EMIT` }
    fan24Items.push(out)
    fan24Results.push({ status: 'done', output: out, ms: 240 + i, skey: `wf:demo-fan24:fan:${i}:0000${i}.039582`, attempts: 1 })
  }
}

export const LIST_EXTRA = {
  runs: [
    {
      id: 'demo-fan24', name: 'demo-fan24', status: 'done', terminal: true,
      runner_live: false, started: null, owner: { session_id: 'chat:demo-fan24-owner' },
      nodes_done: 3, nodes_skipped: 0, nodes_total: 3, updated: T + 5,
      description: 'RC11 capture fixture — 24-item directive fanstrip',
      owner_profile: 'gault',
      runner_exit: { reason: 'done', at: '2026-12-05T20:00:00+00:00', graph_fingerprint: 'f0123456789abcde' }
    },
    {
      id: 'demo-sparse12', name: 'demo-sparse12', status: 'held', terminal: false,
      runner_live: true, started: null, owner: { session_id: 'chat:demo-sparse12-owner' },
      nodes_done: 6, nodes_skipped: 2, nodes_total: 12, updated: T + 4,
      description: 'RC11 capture fixture — twelve-node tone sweep',
      owner_profile: 'birgit',
      held_gate: { id: 'merge', question: 'Merge the sweep after review?', options: ['approve', 'hold'], context: 'Sparse-tier remedy specimen: all twelve nodes earn Complete tier.' }
    },
    {
      id: 'demo-steer', name: 'demo-steer', status: 'running', terminal: false,
      runner_live: true, started: null, owner: { session_id: 'chat:demo-steer-owner' },
      nodes_done: 1, nodes_skipped: 0, nodes_total: 2, updated: T + 3,
      description: 'RC11 capture fixture — steer ledger',
      owner_profile: 'nynaeve'
    },
    {
      id: 'demo-stale', name: 'demo-stale', status: 'interrupted', terminal: false,
      runner_live: false, started: null, owner: { session_id: 'chat:demo-stale-owner' },
      nodes_done: 2, nodes_skipped: 0, nodes_total: 4, updated: T + 2,
      description: 'RC11 capture fixture — runner stale mid-run',
      owner_profile: 'lan'
    },
    {
      id: 'demo-nograph', name: 'demo-nograph', status: 'done', terminal: true,
      runner_live: false, started: null, owner: null,
      nodes_done: 0, nodes_skipped: 0, nodes_total: 0, updated: T + 1,
      description: 'RC11 capture fixture — no graph published',
      runner_exit: { reason: 'done', at: '2026-12-05T20:00:00+00:00', graph_fingerprint: '0123456789abcdef' }
    }
  ]
}

const node = (id, status, after) => ({ type: 'agent', status, after: after || undefined,
  disposition: status === 'done' ? 'SUCCEEDED' : undefined })

export const DETAILS_EXTRA = {
  'demo-fan24': {
    id: 'demo-fan24', name: 'demo-fan24', status: 'done', terminal: true, runner_live: false,
    started: null, owner: { session_id: 'chat:demo-fan24-owner' }, nodes_done: 3, nodes_skipped: 0,
    nodes_total: 3, updated: T + 5, description: 'RC11 capture fixture — 24-item directive fanstrip',
    owner_profile: 'gault',
    runner_exit: { reason: 'done', at: '2026-12-05T20:00:00+00:00', graph_fingerprint: 'f0123456789abcde' },
    graph: { name: 'demo-fan24', description: 'RC11 capture fixture — 24-item directive fanstrip',
      nodes: [
        { id: 'brief', type: 'agent', goal: 'Brief the board TELEMETRY-EMIT' },
        { id: 'fan', type: 'agent', after: ['brief'], goal: 'Review every lane TELEMETRY-EMIT', fanout: { items: 24 } },
        { id: 'close', type: 'agent', after: ['fan'], goal: 'Close the review TELEMETRY-EMIT' }
      ] },
    nodes: {
      brief: node('brief', 'done'),
      fan: { type: 'agent', status: 'done', after: ['brief'], fanout: true, disposition: 'SUCCEEDED',
        item_counts: { basis: 'literal fanout items', total: 24, done: 24, partial: 0, failed: 0, cancelled: 0, unknown: 0 },
        error_class: 'unknown', attempts: 'unknown',
        output: { items: fan24Items, failed_items: 0, cancelled_items: null, all_results: fan24Results } },
      close: node('close', 'done')
    },
    events: [{ ts: '2026-12-05T20:00:00+00:00', event: 'run.started' }],
    gate: null, metrics: {}
  },
  'demo-sparse12': {
    id: 'demo-sparse12', name: 'demo-sparse12', status: 'held', terminal: false, runner_live: true,
    started: null, owner: { session_id: 'chat:demo-sparse12-owner' }, nodes_done: 6, nodes_skipped: 2,
    nodes_total: 12, updated: T + 4, description: 'RC11 capture fixture — twelve-node tone sweep',
    owner_profile: 'birgit',
    held_gate: { id: 'merge', question: 'Merge the sweep after review?', options: ['approve', 'hold'], context: 'Sparse-tier remedy specimen: all twelve nodes earn Complete tier.' },
    graph: { name: 'demo-sparse12', description: 'RC11 capture fixture — twelve-node tone sweep',
      nodes: [
        { id: 'intake', type: 'agent', goal: 'Take in the order book TELEMETRY-EMIT' },
        { id: 'triage', type: 'agent', after: ['intake'], goal: 'Triage the queue TELEMETRY-EMIT' },
        { id: 'enrich', type: 'agent', after: ['triage'], goal: 'Enrich records TELEMETRY-EMIT' },
        { id: 'value', type: 'agent', after: ['triage'], goal: 'Value the basket TELEMETRY-EMIT' },
        { id: 'reconcile', type: 'agent', after: ['enrich', 'value'], goal: 'Reconcile the ledger TELEMETRY-EMIT' },
        { id: 'archive', type: 'agent', after: ['reconcile'], goal: 'Archive working papers TELEMETRY-EMIT' },
        { id: 'publish', type: 'agent', after: ['reconcile'], goal: 'Publish the summary TELEMETRY-EMIT' },
        { id: 'notify', type: 'agent', after: ['publish'], goal: 'Notify the floor TELEMETRY-EMIT' },
        { id: 'gate', type: 'gate', after: ['publish'], goal: 'Merge the sweep after review?' },
        { id: 'audit', type: 'agent', after: ['gate'], goal: 'Audit the trail TELEMETRY-EMIT' },
        { id: 'sweep', type: 'agent', after: ['gate'], goal: 'Sweep residue TELEMETRY-EMIT' },
        { id: 'report', type: 'agent', after: ['audit', 'sweep'], goal: 'File the report TELEMETRY-EMIT' }
      ] },
    // One node per registered tone word — the gallery's ONE tone table, told
    // as a graph so the shipped canvas renders it (statuses ride the tone
    // census in desktop/plugin.js).
    nodes: {
      intake: node('intake', 'done', ['intake']), triage: node('triage', 'done', ['intake']),
      enrich: node('enrich', 'done'), value: node('value', 'done'),
      reconcile: node('reconcile', 'done'), archive: node('archive', 'done'),
      publish: node('publish', 'running'), notify: node('notify', 'waiting'),
      gate: { type: 'gate', status: 'pending' }, audit: node('audit', 'pending'),
      sweep: node('sweep', 'skipped'),
      report: node('report', 'cancelled')
    },
    events: [{ ts: '2026-12-05T20:00:00+00:00', event: 'run.started' }],
    gates: null, gate: { id: 'merge', question: 'Merge the sweep after review?', options: ['approve', 'hold'], context: 'Sparse-tier remedy specimen: all twelve nodes earn Complete tier.' },
    metrics: {}
  },
  'demo-steer': {
    id: 'demo-steer', name: 'demo-steer', status: 'running', terminal: false, runner_live: true,
    started: null, owner: { session_id: 'chat:demo-steer-owner' }, nodes_done: 1, nodes_skipped: 0,
    nodes_total: 2, updated: T + 3, description: 'RC11 capture fixture — steer ledger',
    owner_profile: 'nynaeve',
    graph: { name: 'demo-steer', description: 'RC11 capture fixture — steer ledger',
      nodes: [
        { id: 'plan', type: 'agent', goal: 'Plan the pass TELEMETRY-EMIT' },
        { id: 'tune', type: 'agent', after: ['plan'], goal: 'Tune the deck TELEMETRY-EMIT' }
      ] },
    nodes: {
      plan: node('plan', 'done'),
      tune: { type: 'agent', status: 'running', after: ['plan'],
        steer: { queued: 2, baked: 1, consumed: 0 } }
    },
    events: [{ ts: '2026-12-05T20:00:00+00:00', event: 'run.started' },
      { ts: '2026-12-05T20:00:01+00:00', event: 'node.started', node: 'tune' }],
    gate: null, metrics: {}
  },
  'demo-stale': {
    id: 'demo-stale', name: 'demo-stale', status: 'interrupted', terminal: false, runner_live: false,
    started: null, owner: { session_id: 'chat:demo-stale-owner' }, nodes_done: 2, nodes_skipped: 0,
    nodes_total: 4, updated: T + 2, description: 'RC11 capture fixture — runner stale mid-run',
    owner_profile: 'lan',
    graph: { name: 'demo-stale', description: 'RC11 capture fixture — runner stale mid-run',
      nodes: [
        { id: 'fetch', type: 'agent', goal: 'Fetch the feed TELEMETRY-EMIT' },
        { id: 'index', type: 'agent', after: ['fetch'], goal: 'Index the corpus TELEMETRY-EMIT' },
        { id: 'embed', type: 'agent', after: ['index'], goal: 'Embed the vectors TELEMETRY-EMIT' },
        { id: 'verify', type: 'agent', after: ['embed'], goal: 'Verify recall TELEMETRY-EMIT' }
      ] },
    nodes: {
      fetch: node('fetch', 'done'), index: node('index', 'done'),
      embed: { type: 'agent', status: 'stale', after: ['index'] },
      verify: { type: 'agent', status: 'stale', after: ['embed'] }
    },
    events: [{ ts: '2026-12-05T20:00:00+00:00', event: 'run.started' },
      { ts: '2026-12-05T20:00:09+00:00', event: 'runner.gone', reason: 'lost' }],
    runner_exit: { reason: 'runner gone mid-run', at: '2026-12-05T20:00:10+00:00', graph_fingerprint: '0b514a1142c1e3a3' },
    gate: null, metrics: {}
  },
  'demo-nograph': {
    id: 'demo-nograph', name: 'demo-nograph', status: 'done', terminal: true, runner_live: false,
    started: null, owner: null, nodes_done: 0, nodes_skipped: 0, nodes_total: 0, updated: T + 1,
    description: 'RC11 capture fixture — no graph published',
    runner_exit: { reason: 'done', at: '2026-12-05T20:00:00+00:00', graph_fingerprint: '0123456789abcdef' },
    graph: { name: 'demo-nograph', description: 'RC11 capture fixture — no graph published', nodes: [] },
    nodes: {},
    events: [{ ts: '2026-12-05T20:00:00+00:00', event: 'run.started' }],
    gate: null, metrics: {}
  }
}
