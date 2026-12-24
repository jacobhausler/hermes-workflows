// est-043wk part 3: the run page for large runs (desktop/plugin.js).
//
// Pins the page half of the large-run fix at behaviour level with the real
// plugin module (tests/lib/plugin_harness.mjs stub SDK):
//  - a large run reads the small overview first, asks one node's detail only
//    when it is opened, and a refresh with no change answers from the
//    revision token without loading the graph again;
//  - a small run keeps today's full answer and the graph canvas;
//  - an old gateway without /overview falls back to the full answer and still
//    works (large runs render the same summary from it);
//  - the summary model: attention first (running/failed/held/waiting), folded
//    phase groups by prefix with numeric bands once a phase is wide, counts,
//    and node-name search;
//  - a refresh reuses unchanged node objects / graph defs so only the node
//    that changed is redrawn;
//  - the layout is computed once per graph structure (off render), the
//    windowed list keeps only visible rows in the tree, and the chat card's
//    summary never renders the dependency strip or the full graph.
import assert from 'node:assert/strict'
import { loadPlugin, walk, textOf } from './lib/plugin_harness.mjs'

const mod = await loadPlugin()
let fails = 0
const check = (label, cond, detail = '') => {
  console.log((cond ? 'PASS ' : 'FAIL ') + label + (cond ? '' : `  [${detail}]`))
  if (!cond) fails++
}
const sleep = ms => new Promise(r => setTimeout(r, ms))
const stringsOf = node => Array.isArray(node) ? node.flatMap(stringsOf)
  : typeof node === 'string' || typeof node === 'number' ? [String(node)]
    : node && typeof node === 'object'
      ? (typeof node.type === 'function' ? stringsOf(node.type(node.props || {})) : Object.values(node.props || {}).flatMap(stringsOf))
      : []
const allText = node => stringsOf(node).join(' ')

const node = (i, over = {}) => ({ id: `n${String(i).padStart(4, '0')}`, type: 'agent', title: `n${String(i).padStart(4, '0')}`, state: 'pending', after: [], ...over })

function overviewOf(id, nodes, revision = 'r1') {
  return {
    id, name: id, status: 'interrupted', terminal: false, runner_live: false,
    started: '2026-01-01T00:00:00+00:00', updated: 1798040000, revision,
    nodes_total: nodes.length, nodes_done: nodes.filter(n => n.state === 'done').length, nodes_skipped: 0,
    counts: { running: 0, pending: nodes.filter(n => n.state === 'pending').length, failed: 0, partial: 0 },
    shared: { name: id, concurrency: 4 },
    nodes: JSON.parse(JSON.stringify(nodes))
  }
}

function fullOf(id, nodes) {
  const graphNodes = nodes.map(n => ({ id: n.id, type: n.type || 'agent', title: n.title || n.id, after: n.after || [] }))
  const states = {}
  for (const n of nodes) states[n.id] = { status: n.state || 'pending', ms: n.ms }
  return {
    id, name: id, status: 'interrupted', terminal: false, runner_live: false,
    started: '2026-01-01T00:00:00+00:00', updated: 1798040000,
    nodes_total: nodes.length, nodes_done: nodes.filter(n => n.state === 'done').length,
    counts: { running: 0, pending: 0, failed: 0, partial: 0 },
    graph: { name: id, nodes: graphNodes },
    nodes: states, events: []
  }
}

// ---- 1. summary model: threshold, attention order, folded phases ------------
{
  check('large-run threshold: 120 nodes stay small, 121 is large',
    mod.isLargeRun({ nodes_total: 120 }) === false && mod.isLargeRun({ nodes_total: 121 }) === true)
  check('phase key is the leading alphabetic family token',
    mod.nodePhaseKey('san_s0a') === 'san' && mod.nodePhaseKey('rej_p0a') === 'rej'
    && mod.nodePhaseKey('rej_final_vc__verify') === 'rej' && mod.nodePhaseKey('n0042') === 'n'
    && mod.nodePhaseKey('fl_ready') === 'fl' && mod.nodePhaseKey('a1_close') === 'a')

  const nodes = [
    node(1, { id: 'rej_a', state: 'pending', blocked_by: ['x: pending'], reason: 'blocked: x: pending' }),
    node(2, { id: 'rej_b', state: 'done' }),
    node(3, { id: 'san_a', state: 'failed', reason: 'timeout' }),
    node(4, { id: 'san_b', state: 'running', reason: 'running' }),
    node(5, { id: 'fl_ready', state: 'pending', reason: 'pending' }),
    node(6, { id: 'fl_done', state: 'done' }),
    node(7, { id: 'gate_hold', type: 'gate', state: 'held' })
  ]
  const model = mod.largeModel(nodes)
  check('attention puts running, failed, held, ready-pending, then blocked-pending first',
    JSON.stringify(model.attention.map(n => n.id)) === JSON.stringify(['san_b', 'san_a', 'gate_hold', 'fl_ready', 'rej_a']),
    model.attention.map(n => n.id).join(','))
  check('finished/done nodes are not in the attention list', !model.attention.some(n => n.id === 'rej_b' || n.id === 'fl_done'))
  const groups = Object.fromEntries(model.groups.map(g => [g.key, g]))
  check('phases fold by prefix with exact counts',
    groups.rej.total === 2 && groups.rej.finished === 1 && groups.rej.waiting === 1
    && groups.san.total === 2 && groups.san.active === 1 && groups.san.failed === 1
    && groups.fl.total === 2 && groups.fl.finished === 1, JSON.stringify(model.groups.map(g => [g.key, g.total, g.finished, g.waiting, g.active, g.failed])))
  check('counts line: held counted separately, waiting pending only, failed includes partial, finished is done',
    model.counts.waiting === 2 && model.counts.held === 1 && model.counts.running === 1
    && model.counts.failed === 1 && model.counts.finished === 2,
    JSON.stringify(model.counts))

  // a 1000-node nNNNN phase is split into numeric bands; a 4-node phase is not
  const wide = Array.from({ length: 250 }, (_, i) => node(i))
  const wm = mod.largeModel(wide)
  check('a wide numeric phase breaks into 100-node bands',
    wm.groups.length === 3 && wm.groups.map(g => g.key).join('|') === 'n 000–099|n 100–199|n 200–299',
    wm.groups.map(g => g.key).join('|'))
  const narrow = mod.largeModel([node(1), node(2), node(3)])
  check('a narrow phase stays one folded group', narrow.groups.length === 1 && narrow.groups[0].key === 'n')
}

// ---- 2. overview shape and changed-node reuse --------------------------------
{
  const id = '20990101-000100-fixture-ov'
  const nodes = Array.from({ length: 130 }, (_, i) => node(i, { state: i < 120 ? 'done' : 'pending', reason: i < 120 ? undefined : 'pending' }))
  const ov = overviewOf(id, nodes, 'rev1')
  const shaped = mod.prepareOverview(ov)
  check('overview shapes into graph.nodes + nodes map + summary model',
    shaped._large === true && shaped._overview === true && shaped.graph.nodes.length === 130
    && shaped.nodes.n0129.status === 'pending' && shaped._largeModel.groups.length === 2
    && shaped.graph.concurrency === 4)
  check('a small overview is not a large run shape decision (threshold is on nodes_total)',
    mod.isLargeRun({ nodes_total: 50 }) === false)

  const changed = ov.nodes.map(n => ({ ...n }))
  const changedId = 'n0129'
  changed.find(n => n.id === changedId).state = 'running'
  const nextOv = overviewOf(id, changed, 'rev2')
  check('changedNodeIds names exactly the changed row', JSON.stringify(mod.changedNodeIds(ov.nodes, nextOv.nodes)) === JSON.stringify([changedId]),
    JSON.stringify(mod.changedNodeIds(ov.nodes, nextOv.nodes)))
  const next = mod.prepareOverview(nextOv, shaped)
  const oldById = new Map(ov.nodes.map(n => [n.id, n]))
  check('reconcile keeps the unchanged node object identity (contiguous array)',
    next._ovNodes.find(n => n.id === 'n0001') === oldById.get('n0001') || next._ovNodes.find(n => n.id === 'n0001') === shaped._ovNodes.find(n => n.id === 'n0001'))
  const changedRow = next._ovNodes.find(n => n.id === changedId)
  check('the changed node gets a new object with its new state',
    changedRow !== shaped._ovNodes.find(n => n.id === changedId) && changedRow.state === 'running')
  const sameDef = next.graph.nodes.find(d => d.id === 'n0001') === shaped.graph.nodes.find(d => d.id === 'n0001')
  const newDef = next.graph.nodes.find(d => d.id === changedId) !== shaped.graph.nodes.find(d => d.id === changedId)
  check('graph defs of unchanged nodes are shared, the changed row gets a fresh def', sameDef && newDef)
}

// ---- 3. node detail merge ----------------------------------------------------
{
  const id = '20990101-000101-fixture-merge'
  const ov = overviewOf(id, [node(1, { id: 'a_node', state: 'done' }), node(2, { id: 'b_node', state: 'pending' })])
  const view = mod.prepareOverview(ov)
  const merged = mod.mergeNodeDetail(view, {
    id, node: 'a_node', revision: 'rev9', state: 'done', type: 'agent', title: 'a_node',
    def: { id: 'a_node', type: 'agent', goal: 'do the thing', after: [], timeout: 60, schema: { required: ['ok'] } },
    facts: { output: { ok: true }, attempts: 2, error_class: null },
    metrics: { tokens_in: 10, tokens_out: 4, route: { model: 'ds4.1', provider: 'lite-llm', phase: 'settled', attempt: 1 } }
  })
  const def = merged.graph.nodes.find(d => d.id === 'a_node')
  check('opened node detail merges the full def (goal/schema/timeout) and facts',
    def.goal === 'do the thing' && def.timeout === 60 && def.schema.required[0] === 'ok'
    && merged.nodes.a_node.status === 'done' && merged.nodes.a_node.attempts === 2
    && merged.nodes.a_node.output.ok === true && merged.nodes.a_node.metrics.route.model === 'ds4.1')
  check('other nodes keep their overview defs, graph_revision is the node detail revision',
    merged.graph.nodes.find(d => d.id === 'b_node').goal === undefined && merged.graph_revision === 'rev9')
}

// ---- 4. data pipeline: new gateway, unchanged refresh, small run ------------
{
  mod.resetRunRuntime()
  const id = '20990101-000200-fixture-newgw'
  const nodes = Array.from({ length: 300 }, (_, i) => node(i, { state: i === 0 ? 'running' : i < 250 ? 'done' : 'pending' }))
  const ov = overviewOf(id, nodes, 'revA')
  const paths = []
  const apiFn = async path => {
    paths.push(path)
    if (path === `/runs/${id}/overview`) return ov
    if (path === `/runs/${id}/overview?since=revA`) return { id, revision: 'revA', unchanged: true }
    if (path === `/runs/${id}`) throw new Error('THE PAGE MUST NOT LOAD THE FULL RUN')
    throw new Error('unexpected ' + path)
  }
  const first = await mod.loadRunData(id, apiFn, r => r)
  check('large run first read is the overview only (no full detail request)',
    first._large === true && first._overview === true && paths.length === 1 && paths[0] === `/runs/${id}/overview`, paths.join(','))
  const second = await mod.loadRunData(id, apiFn, r => r)
  check('a refresh with no change asks with the revision token and returns the same object',
    second === first && paths[1] === `/runs/${id}/overview?since=revA`, paths.join(','))
}

{
  mod.resetRunRuntime()
  const id = '20990101-000201-fixture-small'
  const nodes = Array.from({ length: 12 }, (_, i) => node(i, { state: 'done' }))
  const ov = overviewOf(id, nodes, 'rs1')
  const full = fullOf(id, nodes)
  const paths = []
  const apiFn = async path => {
    paths.push(path)
    if (path === `/runs/${id}/overview`) return ov
    if (path === `/runs/${id}`) return full
    throw new Error('unexpected ' + path)
  }
  const data = await mod.loadRunData(id, apiFn, r => r)
  check('a small run keeps today\'s full answer and graph layout (computed off render)',
    data._large !== true && data._overview !== true && data.graph.nodes.length === 12
    && paths.join(',') === `/runs/${id}/overview,/runs/${id}`, paths.join(','))
  check('the small-run layout (depth columns) is prepared with the data, not in render',
    data._layout && Array.isArray(data._layout.cols) && data._layout.cols.length >= 1)
}

// ---- 5. old gateway: no overview route still works ---------------------------
{
  mod.resetRunRuntime()
  const id = '20990101-000202-fixture-oldgw'
  const nodes = Array.from({ length: 200 }, (_, i) => node(i, { state: 'done' }))
  const full = fullOf(id, nodes)
  const paths = []
  const apiFn = async path => {
    paths.push(path)
    if (path.includes('/overview')) throw new Error('HTTP 404 Not Found')
    if (path === `/runs/${id}`) return full
    throw new Error('unexpected ' + path)
  }
  const data = await mod.loadRunData(id, apiFn, r => r)
  check('old gateway: overview 404 falls back to the full answer, and a large run still renders the summary',
    data._large === true && data._largeModel.groups.length >= 2 && data.graph.nodes.length === 200
    && paths.join(',') === `/runs/${id}/overview,/runs/${id}`, paths.join(','))
  check('old gateway: full-answer detail is recognised as carrying the node locally (unlike an overview)',
    mod.largeNodeHasFull(data, 'n0001') === true
    && mod.largeNodeHasFull(mod.prepareOverview(overviewOf(id, nodes, 'ov')), 'n0001') === false)
  mod.$selNode.set({ runId: id, nodeId: 'n0001' })
  mod.default.register({
    rest: async path => { paths.push('LATER:' + path); throw new Error('unexpected node request ' + path) },
    register: () => {}
  })
  const panel = mod.LargeNodePanel({ detail: data, nodeId: 'n0001' })
  const panelText = allText(panel)
  check('old gateway: opening a node renders it from the full answer with no /nodes/<nid>/detail request',
    panelText.includes('n0001') && !panelText.includes('Reading node')
    && !paths.some(p => String(p).includes('/nodes/')))
  mod.$selNode.set(null)
  await mod.loadRunData(id, apiFn, r => r)
  const runPaths = paths.filter(p => String(p).startsWith('/runs/'))
  check('old gateway: the unsupported probe is remembered (no overview retry on refresh)',
    runPaths.length === 3 && runPaths[2] === `/runs/${id}`, paths.join(','))
}

// ---- 6. runQuery through the registered transport + paced slow-down ----------
{
  mod.resetRunRuntime()
  const id = '20990101-000203-fixture-route'
  let restPaths = []
  const nodes = Array.from({ length: 50 }, (_, i) => node(i, { state: 'done' }))
  const ov = overviewOf(id, nodes, 'rq1')
  const full = fullOf(id, nodes)
  mod.default.register({
    rest: async path => {
      restPaths.push(path)
      if (path === `/settings`) return { tray: false }
      if (path === `/runs/${id}/overview`) return ov
      if (path === `/runs/${id}`) return full
      throw new Error('unexpected ' + path)
    },
    register: () => {}
  })
  const got = await mod.loadRunData(id)
  check('loadRunData on a small run reaches the full answer through ctx.rest',
    got.graph.nodes.length === 50 && restPaths.includes(`/runs/${id}`), restPaths.join(','))

  check('paced delay: base 4s fast, 4x slow answers, capped at 60s',
    mod.pacedDelay(null) === 4000 && mod.pacedDelay(20) === 4000 && mod.pacedDelay(500) === 4000
    && mod.pacedDelay(2000) === 8000 && mod.pacedDelay(26000) === 60000)
  // a slow answer pushes this run's interval out (fake clock)
  const realNow = performance.now
  let clock = 0
  performance.now = () => clock
  try {
    mod.resetRunRuntime()
    const slowId = '20990101-000204-fixture-slow'
    const ovSlow = overviewOf(slowId, Array.from({ length: 130 }, (_, i) => node(i, { state: 'done' })), 'rs')
    const apiSlow = async path => {
      clock += 2500 // the answer took 2.5 s
      if (path === `/runs/${slowId}/overview`) return ovSlow
      throw new Error('unexpected ' + path)
    }
    await mod.loadRunData(slowId, apiSlow, r => r)
    check('slow answer is remembered as the last answer time',
      mod.pollLastMs(slowId) === 2500, String(mod.pollLastMs(slowId)))
    check('slow answers slow the next request (2.5 s answer -> 10 s wait)',
      mod.pacedDelay(mod.pollLastMs(slowId), 4000, 60000) === 10000)
  } finally {
    performance.now = realNow
  }
}

// ---- 7. windowed drawing + chat card summary ---------------------------------
{
  const items = Array.from({ length: 1000 }, (_, i) => ({ id: `it${i}`, state: 'done' }))
  const tree = mod.VirtualList({
    items, rowH: 46, maxH: 420, resetKey: 'k', ariaLabel: 'many',
    renderRow: n => ({ type: 'span', props: { children: n.id } })
  })
  const rendered = walk(tree).filter(n => n.props && n.props.role === 'listitem')
  check('windowed list draws only the visible rows of a 1000-item list', rendered.length > 0 && rendered.length <= 12,
    `rendered ${rendered.length}`)
  check('windowed list reports the full length while drawing the window',
    tree.props['data-virtual-list'] === '1000')

  const id = '20990101-000205-fixture-chat'
  const nodes = Array.from({ length: 340 }, (_, i) => node(i, { state: i < 300 ? 'done' : 'pending' }))
  const detail = mod.prepareOverview(overviewOf(id, nodes, 'rc'))
  const tree2 = mod.LargeRunSummary({ detail, compact: true })
  const txt = walk(tree2).flatMap(n => typeof n.props?.children === 'string' ? [n.props.children]
    : Array.isArray(n.props?.children) ? n.props.children.filter(c => typeof c === 'string') : []).join(' | ')
  check('compact chat summary shows counts, attention and folded phase groups',
    txt.includes('340 nodes') && txt.includes('40 waiting') && txt.includes('300 finished')
    && txt.includes('Runs, waits or failed') && txt.includes('Phases') && txt.includes('finished'),
    txt.slice(0, 200))
  check('chat summary never renders the dependency strip or [data-node] chips',
    !walk(tree2).some(n => n.props && n.props.className === 'wf-dcard-strip')
    && !walk(tree2).some(n => n.props && n.props['data-node'] !== undefined))
  check('chat summary has no search box (the full view owns search)',
    !walk(tree2).some(n => n.props && n.props['data-large-search'] !== undefined))
}

// ---- 8. held gate on a large run: held marking + answer surface --------------
{
  const id = '20990101-000206-fixture-heldgate'
  const nodes = Array.from({ length: 130 }, (_, i) => node(i, { state: i < 129 ? 'done' : 'pending' }))
  nodes.push({ id: 'approve', type: 'gate', title: 'approve', state: 'pending', reason: 'pending', after: [] })
  const ov = overviewOf(id, nodes, 'hg1')
  ov.status = 'held'
  ov.held_gate = { id: 'approve', question: 'Ship the report?', options: ['ship', 'hold'], requester: 'owner' }
  const shaped = mod.prepareOverview(ov)
  const model = shaped._largeModel
  const approveRow = model.nodes.find(n => n.id === 'approve')
  const approveGroup = model.groups.find(g => g.key === 'approve')
  check('held gate marks its node held in the summary model (state, counts, attention, group)',
    approveRow && approveRow.state === 'held' && model.counts.held === 1 && model.counts.waiting === 1
    && model.attention[0]?.id === 'approve' && approveGroup && approveGroup.held === 1,
    JSON.stringify({ state: approveRow?.state, counts: model.counts, first: model.attention[0]?.id,
      group: approveGroup && { held: approveGroup.held, total: approveGroup.total } }))
  const tree = mod.LargeRunSummary({ detail: shaped })
  const walked = walk(tree)
  check('large summary renders the held gate surface with Ship/Hold answer options',
    walked.some(n => n.props && n.props['data-large-gate'] === 'approve')
    && walked.some(n => n.props && n.props['data-gate-opt'] === 'ship')
    && walked.some(n => n.props && n.props['data-gate-opt'] === 'hold'),
    allText(tree).slice(0, 240))
  check('large summary counts show 1 held and the gate question is visible',
    allText(tree).includes('1 held') && allText(tree).includes('Ship the report?'))
  check('the held gate row does not keep its old pending reason word', !/held pending/.test(allText(tree)))
  const compactTree = mod.LargeRunSummary({ detail: shaped, compact: true })
  check('compact chat/mini summary also marks held and renders the answer options',
    allText(compactTree).includes('1 held')
    && walk(compactTree).some(n => n.props && n.props['data-gate-opt'] === 'ship'))
  const smallTree = mod.LargeRunSummary({ detail: shaped, mini: true })
  check('mini summary also marks held and renders the answer options',
    walk(smallTree).some(n => n.props && n.props['data-gate-opt'] === 'hold'))

  const ov4 = overviewOf(id, nodes, 'hg4')
  ov4.status = 'held'
  ov4.held_gate = { id: 'approve', question: 'Pick one', options: ['a', 'b', 'c', 'd'] }
  const shaped4 = mod.prepareOverview(ov4)
  const t4 = mod.LargeRunSummary({ detail: shaped4 })
  check('a gate whose options cannot hold one row renders the Answer in detail control (door via GateModal)',
    walk(t4).some(n => n.props && n.props['data-gate-detail'] === 'approve')
    && !walk(t4).some(n => n.props && n.props['data-gate-opt']))

  const full = fullOf(id, nodes)
  full.status = 'held'
  full.held_gate = ov.held_gate
  const shapedFull = mod.prepareDetail(full)
  check('old-gateway full answer marks the held gate and renders the same answer options',
    shapedFull._largeModel.nodes.find(n => n.id === 'approve').state === 'held'
    && walk(mod.LargeRunSummary({ detail: shapedFull })).some(n => n.props && n.props['data-gate-opt'] === 'ship'))
}

console.log(fails ? `FAILS ${fails}` : 'ALL PASS: large-run page (overview first, detail on open, folded phases, search, windowed drawing, paced refresh, old-gateway fallback, held gate)')
process.exit(fails ? 1 : 0)
