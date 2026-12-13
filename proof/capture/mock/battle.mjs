// RC11 round 5 BATTLE census (proof only — selected by ?fleet=battle; the
// 27 frame states never see it, so no scored frame's pixels move).
//
// Synthetic and deterministic: every id, name, owner and fact below is
// invented fixture vocabulary, and every clock is an OFFSET from the capture
// clock (the extra.mjs CG-4 law) — idle ages, run walls and group order read
// the same on every lap; only the absolute epoch moves.
//
// What it stresses (WORKLIST §5 round 5, EPIC p3):
//  - a SATURATED allocator: 14 running rows with KNOWN activity, so 14 glyph
//    pulses ask for a 12-slot budget and at least two must render static;
//    the idle ages mix fresh (<= 5 s) and quiet (> 5 s) on distinct anchors,
//    so the admission order is a function of the data, never of arrival luck;
//  - long names (one unbroken 60-char id, one long spaced title) and unicode
//    (accents, CJK, an RTL run) in the descriptions; ids stay ASCII slugs,
//    as engine run ids are (and boot.mjs's REST map matches [\w.-]);
//  - one row of every other group the fleet paints: held (inline <= 3 options,
//    no context), failed, partial (budget cap), interrupted, finished.
const T = Math.floor(Date.now() / 1000)

const RUNNING = [
  // [id, description, idle seconds, wall seconds, done, total, profile]
  ['b5-ingest-alpha', 'Ingest sweep — alpha shard', 1, 420, 2, 6, 'atlas'],
  ['b5-ingest-bravo', 'Ingest sweep — bravo shard', 2, 610, 3, 6, 'atlas'],
  ['b5-reconcile-partner-ledger-across-every-region-and-currency', 'Reconcile the partner ledger across every region and every settlement currency before the close', 3, 3900, 5, 12, 'quill'],
  ['b5-uberprufung', 'Überprüfung der Lieferkette · façade naïve coöperation', 4, 1500, 1, 4, 'birgit'],
  ['b5-kensho-nightly', '夜間検証 — インデックス再構築 (nightly index rebuild)', 5, 2700, 4, 9, 'lan'],
  ['b5-rtl-review', 'مراجعة الترجمة — translation review lane', 7, 880, 2, 5, 'gault'],
  ['b5-embed-refresh', 'Embedding refresh for the support corpus', 9, 5400, 7, 10, 'nynaeve'],
  ['b5-eval-harness', 'Eval harness — regression slice 14 of 24', 12, 1980, 3, 8, 'atlas'],
  ['b5-crawl-docs', 'Docs crawl with link audit', 15, 760, 1, 3, 'quill'],
  ['b5-summarize-threads', 'Summarize open support threads', 21, 300, 0, 2, 'birgit'],
  ['b5-price-sync', 'Price table sync — 3 vendors', 28, 4100, 6, 7, 'lan'],
  ['b5-lint-sweep', 'Lint sweep across the monorepo', 36, 950, 2, 4, 'gault'],
  ['b5-audit-access', 'Access audit — quarterly', 47, 6900, 9, 14, 'nynaeve'],
  ['b5-backfill-metrics', 'Backfill run metrics for the last 30 days', 58, 12600, 11, 16, 'atlas']
]

const runningRow = ([id, description, idle, wall, done, total, profile], i) => ({
  id, name: id, status: 'running', terminal: false, runner_live: true,
  started: T - wall, owner: { session_id: `chat:${id}-owner` },
  nodes_done: done, nodes_skipped: 0, nodes_total: total,
  // newest first inside the Running group, deterministic by table position
  updated: T - i,
  description, owner_profile: profile,
  metrics: { tokens_in: 120000 * (i + 1), tokens_out: 6100 * (i + 1), api_calls: 7 + i * 3,
    tool_calls: 3 + i * 2, cost: i % 3 === 0 ? 0 : 0.11 * (i + 1), last_activity: T - idle }
})

export const BATTLE_LIST = {
  runs: [
    ...RUNNING.map(runningRow),
    {
      id: 'b5-held-merge', name: 'b5-held-merge', status: 'held', terminal: false, runner_live: true,
      started: T - 3600, owner: { session_id: 'chat:b5-held-owner' },
      nodes_done: 4, nodes_skipped: 0, nodes_total: 6, updated: T + 30,
      description: 'Release train — held at the merge gate',
      owner_profile: 'quill',
      metrics: { tokens_in: 2400000, tokens_out: 98000, api_calls: 41, tool_calls: 19, cost: 0.84, last_activity: T - 240 },
      held_gate: { id: 'merge', question: 'Merge the release train into main?', options: ['approve', 'hold'] }
    },
    {
      id: 'b5-failed-enrich', name: 'b5-failed-enrich', status: 'failed', terminal: true, runner_live: false,
      started: T - 7300, owner: { session_id: 'chat:b5-failed-owner' },
      nodes_done: 2, nodes_skipped: 0, nodes_total: 5, updated: T - 1200,
      description: 'Enrichment pass failed on the geocode node',
      owner_profile: 'lan',
      metrics: { tokens_in: 800000, tokens_out: 21000, api_calls: 12, tool_calls: 6, cost: 0.09, last_activity: T - 1200 },
      runner_exit: { reason: 'child agent exceeded its 900 s wall', at: '2026-12-05T20:00:00+00:00', graph_fingerprint: 'b5f0a1b2c3d4e5f6' }
    },
    {
      id: 'b5-partial-budget', name: 'b5-partial-budget', status: 'partial', terminal: true, runner_live: false,
      started: T - 9000, owner: { session_id: 'chat:b5-partial-owner' },
      nodes_done: 3, nodes_skipped: 2, nodes_total: 8, updated: T - 2400,
      description: 'Research fan closed at the budget cap',
      owner_profile: 'gault',
      metrics: { tokens_in: 9800000, tokens_out: 410000, api_calls: 96, tool_calls: 51, cost: 6.2, last_activity: T - 2400 },
      runner_exit: { reason: 'budget cap reached', at: '2026-12-05T20:00:00+00:00', graph_fingerprint: 'b5a9b8c7d6e5f4a3' }
    },
    {
      id: 'b5-interrupted-index', name: 'b5-interrupted-index', status: 'interrupted', terminal: false, runner_live: false,
      started: T - 8000, owner: { session_id: 'chat:b5-interrupted-owner' },
      nodes_done: 2, nodes_skipped: 0, nodes_total: 6, updated: T - 3000,
      description: 'Index rebuild — runner died mid-run',
      owner_profile: 'birgit',
      metrics: { tokens_in: 1300000, tokens_out: 52000, api_calls: 22, tool_calls: 10, cost: 0.27, last_activity: T - 3000 }
    },
    ...[['b5-done-archive', 'Weekly archive', 86400], ['b5-done-digest', 'Morning digest — 41 sources', 43200],
      ['b5-done-backup', 'Snapshot backup verify', 172800]].map(([id, description, ago], i) => ({
      id, name: id, status: 'done', terminal: true, runner_live: false,
      started: T - ago - 1800, owner: null, nodes_done: 3 + i, nodes_skipped: 0, nodes_total: 3 + i,
      updated: T - ago, description,
      metrics: { tokens_in: 400000, tokens_out: 15000, api_calls: 9, tool_calls: 4, cost: 0.05, last_activity: T - ago },
      runner_exit: { reason: 'done', at: '2026-12-05T20:00:00+00:00', graph_fingerprint: `b5d0${i}e1f2a3b4c5d6` }
    }))
  ]
}

// One detail record: the saturated-allocator RECORD scene opens the first
// running row, whose graph carries two running nodes with KNOWN activity (two
// more glyph askers on the canvas) beside a done and a pending node.
const node = (status, after, idle) => ({ type: 'agent', status, after: after || undefined,
  disposition: status === 'done' ? 'SUCCEEDED' : undefined,
  metrics: idle == null ? undefined : { tokens_in: 90000, tokens_out: 4000, api_calls: 6, tool_calls: 3, last_activity: T - idle } })
const first = runningRow(RUNNING[0], 0)
export const BATTLE_DETAILS = {
  [first.id]: {
    ...first,
    graph: { name: first.id, description: first.description,
      nodes: [
        { id: 'plan', type: 'agent', goal: 'Plan the shard' },
        { id: 'fetch', type: 'agent', after: ['plan'], goal: 'Fetch shard pages' },
        { id: 'parse', type: 'agent', after: ['plan'], goal: 'Parse shard pages' },
        { id: 'load', type: 'agent', after: ['fetch', 'parse'], goal: 'Load into the warehouse' }
      ] },
    nodes: { plan: node('done'), fetch: node('running', ['plan'], 1), parse: node('running', ['plan'], 3), load: node('pending', ['fetch', 'parse']) },
    events: [{ ts: '2026-12-05T20:00:00+00:00', event: 'run.started' },
      { ts: '2026-12-05T20:00:02+00:00', event: 'node.started', node: 'fetch' },
      { ts: '2026-12-05T20:00:02+00:00', event: 'node.started', node: 'parse' }],
    gate: null
  }
}
