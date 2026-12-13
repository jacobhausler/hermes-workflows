// Handwritten fixture runs for the RC11 re-roll capture (see SHOOT.md §Frame
// states). The generated `payloads.mjs` stays untouched; boot.mjs merges
// LIST_EXTRA.runs into the census and DETAILS_EXTRA into the detail map, so
// every frame below is still rendered by the shipped plugin.js over the
// plugin's real read-model shapes — invented ids, invented facts.
// CG-4 (WORKLIST §4): the clock is the CAPTURE clock, not the bake clock. A
// fixed epoch makes every run wall read ~110h the week after the bake, which is
// the seeded-magnitude defect wearing a different hat — the ledger's RUN WALL
// column is a fact about now. Offsets below are relative, so the ORDER and the
// magnitudes stay deterministic frame to frame while the wall times stay
// plausible; LIST_PATCH pins demo-hold as the freshest held row, so the row's
// answer door opens on the same gate in every frame.
import { FOCUS } from './payloads.mjs'

const T = Math.floor(Date.now() / 1000)

// The answering frame is a mock-only, in-process pending replay. The copy is
// scoped to the answer attempt; browser proof separately asserts that no answer
// HTTP request left the page.
export const ANSWER_REPLAY_CONTEXT = 'No execution adapter is connected. This is a mock-only replay of the pending answer state, not a second answer. The in-process fixture holds the click; no answer network request is sent.'

// O-3: the pin is intentionally not the model that served the retry.
const configuredModel = 'local-demo/worker-next'
const longModel = 'openrouter/anthropic/meridian-reasoner-5-5-20261201-preview-extended-context'
const route = (model, provider, phase, attempt = 0) => ({ model, provider, phase, attempt })
const briefRoute = route('anthropic/cedar-reviewer-5-2', 'anthropic', 'settled')
const retryRoute = route(longModel, 'openrouter', 'live', 1)
// Frame 11 receives a fresh engine-backed `demo-steer` payload from the
// capture-time generator. Keep the model-routing specimen under a separate id;
// it contains no steering event or receipt facts.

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

// CG-8 (frame 10, round 4): the 5-tone fan. The monochrome 24/24-done cohort
// above cannot prove the arm tone table, the cancelled-never-red law or the
// picked-arm panel. demo-fan24-live is the same review MID-FLIGHT, journaled
// the way the runner journals a live fan: item.started for every dispatched
// arm, then item.finished with the raw status for the settled ones (a
// cancelled arm is status failed + error_class cancelled — the engine's stop
// shape, which fanItems reads as its own neutral word), no aggregate yet.
// Row-major mix of the target: 10 done, 2 failed, 6 running, 1 cancelled,
// 5 pending. The default fleet keeps this as detail-only. The dedicated 640
// census source below reuses its matching live read model as the second running
// row; no status/count label is painted independently of run data.
const FAN_LIVE_MIX = [...Array(10).fill('done'), 'failed', 'failed', ...Array(6).fill('running'),
  'cancelled', ...Array(5).fill('pending')]
const fanLiveEvents = [{ ts: '2026-12-05T19:20:00+00:00', event: 'run.started' }]
for (let i = 0; i < FAN_LIVE_MIX.length; i++) {
  const tone = FAN_LIVE_MIX[i]
  if (tone === 'pending') continue
  fanLiveEvents.push({ ts: '2026-12-05T19:21:00+00:00', event: 'item.started', node: 'fan', index: i })
  if (tone === 'running') continue
  fanLiveEvents.push({ ts: '2026-12-05T19:40:00+00:00', event: 'item.finished', node: 'fan', index: i,
    status: tone === 'cancelled' ? 'failed' : tone,
    error_class: tone === 'failed' ? 'timeout' : tone === 'cancelled' ? 'cancelled' : null,
    error: tone === 'failed' ? 'child exceeded its 900 s wall' : tone === 'cancelled' ? 'cancelled: stopped by the operator' : null,
    ms: 41000 + i * 1300, attempts: 1 })
}
const fanLiveItems = Array.from({ length: FAN_LIVE_MIX.length }, (_, i) => ({ name: `Evidence ${i + 1}`,
  lane: ['alpha','bravo','cinder','delta','echo','foxtrot','golf','hotel','india','juliet','kilo','lima',
    'mike','november','oscar','papa','quebec','romeo','sierra','tango','uniform','victor','whiskey','x-ray'][i] }))

export const LIST_EXTRA = {
  runs: [
    {
      id: 'demo-fan24', name: 'demo-fan24', status: 'done', terminal: true,
      runner_live: false, started: T - 10800, owner: { session_id: 'chat:demo-fan24-owner' },
      nodes_done: 3, nodes_skipped: 0, nodes_total: 3, updated: T - 3600,
      description: 'Nightly lane review — 24-item directive fanstrip',
      owner_profile: 'gault',
      metrics: { tokens_in: 12400000, tokens_out: 640000, api_calls: 182, tool_calls: 96,
        cost: 3.42, last_activity: T - 900 },
      runner_exit: { reason: 'done', at: '2026-12-05T20:00:00+00:00', graph_fingerprint: 'f0123456789abcde' }
    },
    {
      id: 'demo-crash', name: 'demo-crash', status: 'failed', terminal: true,
      runner_live: false, started: T - 5100, owner: { session_id: 'chat:demo-crash-owner' },
      nodes_done: 1, nodes_skipped: 0, nodes_total: 4, updated: T - 900,
      description: 'Ingest sweep failed on the enrich node',
      owner_profile: 'quill',
      // CG-3 (WORKLIST §4): the pack had no failed row, so the red '!' tier was
      // unprovable on every fleet frame. One terminal failure with its own
      // reason line and its own magnitudes.
      metrics: { tokens_in: 300000, tokens_out: 9000, api_calls: 7, tool_calls: 2,
        cost: 0.04, last_activity: T - 900 },
      runner_exit: { reason: 'child agent died mid-node (exit 137)',
        at: '2026-12-05T20:00:00+00:00', graph_fingerprint: '9f8e7d6c5b4a3928' }
    },
    {
      id: 'demo-sparse12', name: 'demo-sparse12', status: 'held', terminal: false,
      runner_live: true, started: T - 5400, owner: { session_id: 'chat:demo-sparse12-owner' },
      nodes_done: 6, nodes_skipped: 2, nodes_total: 12, updated: T + 4,
      description: 'Twelve-node tone sweep — held at the merge gate',
      owner_profile: 'birgit',
      // CG-4: seeded magnitudes (cost 0 over recorded activity is the
      // seat-billed specimen — the ledger must read 'included', never '—').
      metrics: { tokens_in: 4100000, tokens_out: 210000, api_calls: 63, tool_calls: 31,
        cost: 0, last_activity: T - 45 },
      // REVISIONS item 3's INLINE tier: <=3 declared options and NO context
      // answers on the row itself. demo-hold keeps its 4-option gate WITH
      // context, so the same fleet frame proves both tiers of the answer law.
      held_gate: { id: 'merge', question: 'Merge the sweep after review?', options: ['approve', 'hold'] }
    },
    {
      id: 'demo-model', name: 'demo-model', status: 'running', terminal: false,
      runner_live: true, started: T - 1800, owner: { session_id: FOCUS.sessionId },
      nodes_done: 1, nodes_skipped: 0, nodes_total: 2, updated: T + 3,
      // M3 (RC11 frame 17): a specimen description is written as TWO clauses
      // joined by a semicolon, never an em dash. displayTitle() takes the first
      // clause (its [.,;\n] boundary), so the derived title never carries a
      // dash that the tray's no-dangling-dash law (and the literal R14 image
      // criterion) reads as a missing value. User text still renders verbatim —
      // the resolver is untouched; only this fixture's own copy is authored so.
      description: 'Observed model retry; tune pass running',
      owner_profile: 'nynaeve',
      metrics: { tokens_in: 18000000, tokens_out: 1200000, api_calls: 154, tool_calls: 88,
        cost: 12.08, last_activity: T - 12 }
    },
    {
      id: 'demo-stale', name: 'demo-stale', status: 'interrupted', terminal: false,
      runner_live: false, started: T - 7200, owner: { session_id: 'chat:demo-stale-owner' },
      nodes_done: 2, nodes_skipped: 0, nodes_total: 4, updated: T + 2,
      description: 'Runner died mid-run — two nodes ended, two never launched',
      owner_profile: 'lan',
      metrics: { tokens_in: 900000, tokens_out: 40000, api_calls: 21, tool_calls: 9,
        cost: 0.31, last_activity: T - 5400 }
    },
    {
      id: 'demo-nograph', name: 'demo-nograph', status: 'done', terminal: true,
      runner_live: false, started: null, owner: null,
      nodes_done: 0, nodes_skipped: 0, nodes_total: 0, updated: T - 172800,
      description: 'Published nothing — the no-graph specimen keeps no metrics',
      runner_exit: { reason: 'done', at: '2026-12-05T20:00:00+00:00', graph_fingerprint: '0123456789abcdef' }
    }
  ]
}

// CG-4 (WORKLIST §4): the GENERATED payload rows arrive with an empty metric
// block, so the ledger's value tier — and the exact-vs-illustrative split the
// deck's own frames depend on — never renders. LIST_PATCH overlays
// seeded facts onto the generated rows BY ID at boot (payloads.mjs is a baked
// artifact and stays byte-exact); the values are fixture vocabulary, the same
// kind as the invented session ids the bake already carries.
// r4:tone: a TERMINAL row's `updated` is when it ended — in the past. The
// post-dated T+n stamps made ago() clamp every settled row to 'now' (a run
// whose last activity was 23h ago read 'Finished now' beside a 24h wall).
export const LIST_PATCH = {
  'demo-hold': {
    started: T - 7200, updated: T + 600,
    // M3: clause boundary is the semicolon (displayTitle's [.,;\n] split), so
    // the tray/fleet title is the lead clause and carries no em dash. The
    // requester below stays the scenario label; user text is never rewritten.
    description: 'Isolated review workflow; held at the sign-off gate',
    // The screen spec's seed requester is the scenario label, not the owner
    // session or a demo persona. This remains illustrative fixture data.
    held_gate: { requester: 'isolated review workflow' },
    gate: { requester: 'isolated review workflow' },
    metrics: { tokens_in: 18000000, tokens_out: 1200000, api_calls: 154, tool_calls: 71,
      cost: 0, last_activity: T - 90 }
  },
  'demo-incident': {
    started: T - 8400, updated: T - 1800,
    description: 'Failed on the reconcile node — blocked downstream',
    metrics: { tokens_in: 2600000, tokens_out: 130000, api_calls: 44, tool_calls: 18,
      cost: 1.05, last_activity: T - 1800 }
  },
  'demo-budge': {
    started: T - 4200, updated: T - 600,
    description: 'Closed at the budget cap; partial',
    metrics: { tokens_in: 7400000, tokens_out: 380000, api_calls: 121, tool_calls: 60,
      cost: 24.00, last_activity: T - 600 },
    // CG-8 (WORKLIST §4): the baked fixture launched every arm, so 'what the
    // cap stopped' was inexpressible and the budget banner had no unlaunched
    // count to print. This is the REAL RunBudget read view's shape (wfcommon.py
    // :8044-8056): cap_tokens/spent_tokens always, the three ledger keys only
    // when the ledger's cause is budget_exhausted, and `error` stamped on a
    // partial run. Tokens, never dollars — USD is deliberately not a key.
    error: 'budget_exhausted',
    budget: {
      cap_tokens: 12000000,
      spent_tokens: 12000000,
      per_node: { crawl: { spent_tokens: 11400000, cap_tokens: 12000000 } },
      exhausted_nodes: ['crawl'],
      never_launched: ['crawl:p3', 'crawl:p4'],
      at: '2026-12-05T20:04:00+00:00'
    }
  },
  'demo-scan': {
    started: T - 18000, updated: T - 7200,
    description: 'Inventory scan — finished with no metrics published',
    metrics: {}
  },
  'demo-archive': {
    started: T - 86400, updated: T - 82800,
    // M3 (RC11 frame 18): same clause-boundary law as the frame-17 trio above.
    // The in-chat card title IS displayTitle(detail), so an em dash here is
    // painted inside the title beside the status word — and the deck's `—` is
    // its absent-value glyph (spec 18:43). Two clauses, semicolon joined; the
    // derived title is the lead clause and no dash reaches a painted title.
    description: 'Nightly archive pass; finished',
    metrics: { tokens_in: 1500000, tokens_out: 70000, api_calls: 28, tool_calls: 12,
      cost: 0.62, last_activity: T - 82800 }
  }
}

const node = (id, status, after) => ({ type: 'agent', status, after: after || undefined,
  disposition: status === 'done' ? 'SUCCEEDED' : undefined })

export const DETAILS_EXTRA = {
  'demo-fan24-live': {
    id: 'demo-fan24-live', name: 'demo-fan24-live', status: 'running', terminal: false, runner_live: true,
    started: T - 2400, owner: { session_id: 'chat:demo-fan24-owner' }, nodes_done: 1, nodes_skipped: 0,
    nodes_total: 3, updated: T - 3, description: 'Evidence fan-out — 24 lanes in flight',
    owner_profile: 'gault',
    graph: { name: 'demo-fan24', description: 'Evidence fan-out — 24 lanes in flight',
      nodes: [
        { id: 'brief', type: 'agent', goal: 'Brief the board TELEMETRY-EMIT' },
        { id: 'fan', type: 'agent', after: ['brief'], goal: 'Gather evidence per lane', model: configuredModel,
          fanout: { items: fanLiveItems, goal: 'Gather evidence for lane {lane}' } },
        { id: 'close', type: 'agent', after: ['fan'], goal: 'Close the review TELEMETRY-EMIT' }
      ] },
    nodes: {
      brief: { ...node('brief', 'done'), metrics: { route: briefRoute } },
      fan: { type: 'agent', status: 'running', after: ['brief'], fanout: true, output: null,
        // Frame 10's six in-flight arms each have verified live metrics; starts alone are not liveness.
        item_metrics: {
          0: { route: briefRoute },
          12: { live: 1, route: route(configuredModel, 'local-demo', 'live') },
          13: { live: 1, route: retryRoute },
          14: { live: 1, route: route('openrouter/anthropic/meridian-reasoner-5-5', 'openrouter', 'live') },
          15: { live: 1 },
          16: { live: 1 },
          17: { live: 1 }
        } },
      close: node('close', 'pending', ['fan'])
    },
    events: fanLiveEvents,
    gate: null,
    metrics: { tokens_in: 8100000, tokens_out: 410000, api_calls: 121, tool_calls: 64, cost: 2.18, last_activity: T - 3 }
  },
  'demo-fan24': {
    id: 'demo-fan24', name: 'demo-fan24', status: 'done', terminal: true, runner_live: false,
    started: null, owner: { session_id: 'chat:demo-fan24-owner' }, nodes_done: 3, nodes_skipped: 0,
    nodes_total: 3, updated: T - 3600, description: 'Nightly lane review — 24-item directive fanstrip',
    owner_profile: 'gault',
    runner_exit: { reason: 'done', at: '2026-12-05T20:00:00+00:00', graph_fingerprint: 'f0123456789abcde' },
    graph: { name: 'demo-fan24', description: 'Nightly lane review — 24-item directive fanstrip',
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
    // r4:tone (19 delta 9): the detail mirrors the list row's clock and
    // magnitudes — LIST_PATCH only ever patched LIST, so the record read
    // 'Elapsed —' / 'Cost —' for a run the fleet row prices.
    // r4:record: the detail carries the SAME start the list row does (the
    // record's clock read '—' beside a tray pill that knew 'run 1h 30m').
    started: T - 5400, owner: { session_id: 'chat:demo-sparse12-owner' }, nodes_done: 6, nodes_skipped: 2,
    nodes_total: 12, updated: T + 4, description: 'Twelve-node tone sweep — held at the merge gate',
    owner_profile: 'birgit',
    held_gate: { id: 'merge', question: 'Merge the sweep after review?', options: ['approve', 'hold'], context: 'Sparse-tier remedy specimen: all twelve nodes earn Complete tier.' },
    graph: { name: 'demo-sparse12', description: 'Twelve-node tone sweep — held at the merge gate',
      nodes: [
        { id: 'intake', type: 'agent', goal: 'Take in the order book TELEMETRY-EMIT' },
        { id: 'triage', type: 'agent', after: ['intake'], goal: 'Triage the queue TELEMETRY-EMIT' },
        { id: 'enrich', type: 'agent', after: ['triage'], goal: 'Enrich records TELEMETRY-EMIT' },
        { id: 'value', type: 'agent', after: ['triage'], goal: 'Value the basket TELEMETRY-EMIT' },
        { id: 'reconcile', type: 'agent', after: ['enrich', 'value'], goal: 'Reconcile the ledger TELEMETRY-EMIT' },
        { id: 'archive', type: 'agent', after: ['reconcile'], goal: 'Archive working papers TELEMETRY-EMIT' },
        { id: 'publish', type: 'agent', after: ['reconcile'], goal: 'Publish the summary TELEMETRY-EMIT' },
        { id: 'notify', type: 'agent', after: ['publish'], goal: 'Notify the floor TELEMETRY-EMIT' },
        // r4:tone (19 delta 9): the gate node IS the held gate ('merge') — the
        // id mismatch meant the held tier could never bind to its card.
        { id: 'merge', type: 'gate', after: ['publish'], goal: 'Merge the sweep after review?' },
        { id: 'audit', type: 'agent', after: ['merge'], goal: 'Audit the trail TELEMETRY-EMIT' },
        { id: 'sweep', type: 'agent', after: ['merge'], goal: 'Sweep residue TELEMETRY-EMIT' },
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
      merge: { type: 'gate', status: 'pending' }, audit: node('audit', 'pending'),
      sweep: node('sweep', 'skipped'),
      report: node('report', 'cancelled')
    },
    events: [{ ts: '2026-12-05T20:00:00+00:00', event: 'run.started' }],
    gates: null, gate: { id: 'merge', question: 'Merge the sweep after review?', options: ['approve', 'hold'], context: 'Sparse-tier remedy specimen: all twelve nodes earn Complete tier.' },
    metrics: { tokens_in: 4100000, tokens_out: 210000, api_calls: 63, tool_calls: 31,
      cost: 0, last_activity: T - 45 }
  },
  // r4:chat (frames 08/09): RC-11's ELIGIBLE tier needs the engine's own
  // re-drive receipt — a node.retrying event for a node that is live again.
  // Detail-only (never in LIST_EXTRA), so no fleet frame gains a row.
  'demo-redrive': {
    id: 'demo-redrive', name: 'demo-redrive', status: 'running', terminal: false, runner_live: true,
    started: T - 1500, owner: { session_id: 'chat:demo-redrive-owner' }, nodes_done: 1, nodes_skipped: 0,
    nodes_total: 3, updated: T, description: 'Harvest re-driven after a provider timeout',
    owner_profile: 'quill',
    graph: { name: 'demo-redrive', description: 'Harvest re-driven after a provider timeout',
      nodes: [
        { id: 'fetch', type: 'agent', goal: 'Fetch the sources TELEMETRY-EMIT' },
        { id: 'harvest', type: 'agent', after: ['fetch'], goal: 'Harvest the findings TELEMETRY-EMIT' },
        { id: 'report', type: 'agent', after: ['harvest'], goal: 'Report TELEMETRY-EMIT' }
      ] },
    nodes: {
      fetch: node('fetch', 'done'),
      harvest: { type: 'agent', status: 'running', after: ['fetch'], attempts: 2, error_class: null },
      report: node('report', 'pending', ['harvest'])
    },
    events: [{ ts: '2026-12-05T20:00:00+00:00', event: 'run.started' },
      { ts: '2026-12-05T20:01:10+00:00', event: 'node.started', node: 'harvest' },
      { ts: '2026-12-05T20:16:10+00:00', event: 'node.retrying', node: 'harvest', error_class: 'timeout', attempt: 2 }],
    gate: null,
    metrics: { tokens_in: 410000, tokens_out: 26000, api_calls: 19, tool_calls: 7, cost: 0, last_activity: T - 20, live: 1 }
  },
  'demo-model': {
    id: 'demo-model', name: 'demo-model', status: 'running', terminal: false, runner_live: true,
    started: T - 1800, owner: { session_id: FOCUS.sessionId }, nodes_done: 1, nodes_skipped: 0,
    nodes_total: 2, updated: T + 3, description: 'Observed model retry; tune pass running',
    owner_profile: 'nynaeve',
    graph: { name: 'demo-model', description: 'Observed model retry; tune pass running',
      nodes: [
        { id: 'plan', type: 'agent', goal: 'Plan the pass TELEMETRY-EMIT', model: configuredModel },
        { id: 'tune', type: 'agent', after: ['plan'], goal: 'Tune the deck TELEMETRY-EMIT', model: configuredModel }
      ] },
    nodes: {
      plan: { ...node('plan', 'done'), ms: 71000, metrics: { route: briefRoute } },
      tune: { type: 'agent', status: 'running', after: ['plan'], started: T - 75, attempts: 2,
        metrics: { live: 1, last_activity: T - 2, route: retryRoute }}
    },
    events: [{ ts: '2026-12-05T20:00:00+00:00', event: 'run.started' },
      { ts: '2026-12-05T20:00:01+00:00', event: 'node.started', node: 'tune' }],
    gate: null, metrics: {}
  },
  'demo-stale': {
    id: 'demo-stale', name: 'demo-stale', status: 'interrupted', terminal: false, runner_live: false,
    started: T - 7200, owner: { session_id: 'chat:demo-stale-owner' }, nodes_done: 2, nodes_skipped: 0,
    nodes_total: 4, updated: T + 2, description: 'Runner died mid-run — two nodes ended, two never launched',
    owner_profile: 'lan',
    graph: { name: 'demo-stale', description: 'Runner died mid-run — two nodes ended, two never launched',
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
    gate: null,
    // ROUND-2 carry: a stale-status specimen the banner can actually read.
    // last_activity 20 minutes back and the last thing the runner described —
    // the two facts item 12's stale line prints.
    metrics: { last_activity: T - 1200, last_desc: 'embed running' }
  },
  'demo-nograph': {
    id: 'demo-nograph', name: 'demo-nograph', status: 'done', terminal: true, runner_live: false,
    started: null, owner: null, nodes_done: 0, nodes_skipped: 0, nodes_total: 0, updated: T - 172800,
    description: 'Published nothing — no graph was recorded',
    runner_exit: { reason: 'done', at: '2026-12-05T20:00:00+00:00', graph_fingerprint: '0123456789abcdef' },
    graph: { name: 'demo-nograph', description: 'Published nothing — no graph was recorded', nodes: [] },
    nodes: {},
    events: [{ ts: '2026-12-05T20:00:00+00:00', event: 'run.started' }],
    gate: null, metrics: {}
  }
}

// CG-8 (WORKLIST §4): the budget specimen must be able to SAY that arms never
// launched. The baked crawl record launched all four arms (2 done, 2 failed),
// so 'never launched' was inexpressible and item 12's banner line had no
// denominator to print against. This patch replaces THAT node's record at boot
// (payloads.mjs stays byte-exact, same seam law as LIST_PATCH): two arms
// finished, the cap closed before the other two were dispatched — statuses
// 'pending' with no item record, the shape the runner leaves behind.
export const NODE_PATCH = {
  'demo-budge': {
    crawl: {
      type: 'agent', status: 'partial', after: ['open'], fanout: true, disposition: 'FAILED',
      stale_of_amend: false, clocks: { phase: 'done' },
      item_counts: { basis: 'literal fanout items', total: 4, done: 2, partial: 0, failed: 0, cancelled: 0, unknown: 2 },
      error_class: 'budget_exhausted', refusal: 'budget_exhausted', error: 'budget_exhausted',
      attempts: 1, attempts_log: null, final: null, harvest: null,
      output: {
        items: [
          { index: 0, label: 'p1', status: 'done', goal: 'Crawl page 1 TELEMETRY-EMIT SLEEP 0' },
          { index: 1, label: 'p2', status: 'done', goal: 'Crawl page 2 TELEMETRY-EMIT SLEEP 0.2' },
          { index: 2, label: 'p3', status: 'pending', goal: 'Crawl page 3 TELEMETRY-EMIT SLEEP 40' },
          { index: 3, label: 'p4', status: 'pending', goal: 'Crawl page 4 TELEMETRY-EMIT SLEEP 40' }
        ],
        failed_items: 0, cancelled_items: null
      },
      ms: 41000, started: 1764979200, log_path: null, prompt_path: null,
      efp: 'budgew000000000000000000000000000000000000000000000000000000000002', skey: 'wf:demo-budge:crawl:0:beefcafe',
      steer: null, metrics: {}
    }
  }
}

// The narrow 640 frame uses a separate fixture census so its input rows express
// the authored two-running/four-finished state while the other frame inputs
// remain unchanged. The additional running list row is projected from the same
// existing live detail record; the completed fan specimen stays detail-only.
const toListRun = run => ({
  id: run.id, name: run.name, status: run.status, terminal: run.terminal,
  runner_live: run.runner_live, started: run.started, owner: run.owner,
  nodes_done: run.nodes_done, nodes_skipped: run.nodes_skipped,
  nodes_total: run.nodes_total, updated: run.updated, description: run.description,
  owner_profile: run.owner_profile, metrics: run.metrics
})
export const LIST_640_EXTRA = Object.freeze({
  runs: Object.freeze([
    ...LIST_EXTRA.runs.filter(run => run.id !== 'demo-fan24'),
    toListRun(DETAILS_EXTRA['demo-fan24-live'])
  ])
})
