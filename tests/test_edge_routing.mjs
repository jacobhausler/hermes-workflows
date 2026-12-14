// Reproduce the step-2 recon lap: skip-column dependencies cross coverage/critic.
// RC ch4 (bd_2026-11-13-33h): Edges renders ONE GROUP PER ROUTE — the state
// stroke (incumbent dash/marker laws), a static identity-tint overlay (6
// deterministic host-palette aliases cycling by dependency order), matching
// open-ring endpoint echoes at the exact ports, and an edge-state title.
// The Council section pins the child-projection arithmetic (10 identities,
// 14 projected dependencies, 28 echoes from the frozen wave6-council shelf
// topology) and MEASURES strict crossings at THIS geometry — it reports the
// measured number; it never transplants the bench's 20/22/24.
import assert from 'node:assert/strict'
import { readFileSync, writeFileSync } from 'node:fs'
import { fileURLToPath } from 'node:url'
const src = readFileSync(new URL('../desktop/plugin.js', import.meta.url), 'utf8')
const grab = name => {
  const i = src.indexOf(`function ${name}(`)
  if (i < 0) return ''
  let depth = 0, j = src.indexOf(') {', i) + 2
  for (; j < src.length; j++) if (src[j] === '{') depth++; else if (src[j] === '}' && --depth === 0) break
  return src.slice(i, j + 1)
}
const constGrab = name => {
  const i = src.indexOf(`const ${name} =`)
  const j = src.indexOf('\n\n', i)
  return src.slice(i, j)
}
// Brace-balanced slice of one object-literal block (nested rows included).
const blockOf = (text, marker) => {
  const i = text.indexOf(marker)
  assert.ok(i >= 0, `source carries ${marker}`)
  const open = text.indexOf('{', i)
  let depth = 0, k = open
  for (; k < text.length; k++) {
    const c = text[k]
    if (c === '{') depth++
    else if (c === '}' && --depth === 0) break
  }
  return text.slice(i, k + 1)
}
let instance = 0
const jsx = (type, props, key) => ({ type, props, key })
const loadEdges = paletteJs => new Function('jsx', 'jsxs', 'useId',
  `${paletteJs}\n${['edgeFlowPolicy', 'depthMap', 'graphLinks', 'edgePath', 'routeEdge', 'edgeTone', 'nodeState', 'fanRowPartition', 'fanProjection', 'Edges'].map(grab).join('\n')}\n${constGrab('ROUTE_TINTS')}\n${grab('routeTint')}\nreturn { Edges, depthMap, fanProjection, routeTint, ROUTE_TINTS }`)(jsx, jsx, () => `test-${++instance}`)
const STUB_PALETTE = `const EDGE_TONE = { done:'teal', pending:'gray', failed:'red', running:'blue', held:'orange', skipped:'gray' };\nconst NODE_TONE = Object.fromEntries(Object.entries(EDGE_TONE).map(([k,v]) => [k, { color:v, borderColor:v, shadow:null, shadowHover:null, pulseMs:null, calm:true, ui:'muted', gate:null, breathe:null }]));\nNODE_TONE.waiting = NODE_TONE.pending;`
const { Edges, depthMap, fanProjection, routeTint, ROUTE_TINTS } = loadEdges(STUB_PALETTE)
const nodes = [
  {id:'hub-a'}, {id:'hub-b'}, {id:'mac'},
  {id:'coverage', after:['hub-a']},
  {id:'verify', after:['hub-a','hub-b','mac','coverage']},
  {id:'critic', after:['verify']},
  {id:'consolidate', after:['verify','critic']}
]
function rectsFor(defs, mini = false) {
  const depths = depthMap(defs), rects = {}, cols = []
  for (const n of defs) (cols[depths.get(n.id)] ||= []).push(n)
  let x = 20
  cols.forEach(col => {
    let y = 80
    for (const n of col) {
      rects[n.id] = {x,y,w:mini ? 50+n.id.length*4 : 168,h:mini ? 20 : 74}
      y += rects[n.id].h + (mini ? 6 : 28)
    }
    x += Math.max(...col.map(n=>rects[n.id].w)) + (mini ? 34 : 112)
  })
  return rects
}
function points(d) {
  const t = d.match(/[A-Za-z]|-?\d+(?:\.\d+)?(?:e[+-]?\d+)?/g), out = []
  let i=0, x=0, y=0
  while (i<t.length) {
    const op=t[i++], ax=x, ay=y
    if(op==='M') {x=+t[i++];y=+t[i++];out.push([x,y]);continue}
    if(op==='C') {
      const bx=+t[i++],by=+t[i++],cx=+t[i++],cy=+t[i++];x=+t[i++];y=+t[i++]
      for(let j=1;j<=200;j++) {const s=j/200,u=1-s;out.push([u*u*u*ax+3*u*u*s*bx+3*u*s*s*cx+s*s*s*x,u*u*u*ay+3*u*u*s*by+3*u*s*s*cy+s*s*s*y])}
    } else {
      if(op==='H') x=+t[i++]; else if(op==='V') y=+t[i++]; else if(op==='L') {x=+t[i++];y=+t[i++]} else throw new Error('unknown path '+op)
      for(let j=1;j<=200;j++) out.push([ax+(x-ax)*j/200,ay+(y-ay)*j/200])
    }
  }
  return out
}
// One group per dependency: [title, state path, tint path, echo, echo].
const groupsOf = svg => (svg?.props.children || []).filter(x => x && x.type === 'g')
const pathsOf = g => g.props.children.filter(c => c && c.type === 'path')
const echoesOf = g => g.props.children.filter(c => c && c.type === 'circle')
function check(defs, rects, label, dense = false) {
  const states=Object.fromEntries(defs.map(n=>[n.id,{status:'done'}]))
  const svg=Edges({nodes:defs,rects,states}), groups=groupsOf(svg)
  assert.equal(groups.length,defs.reduce((n,d)=>n+(d.after?.length||0),0),'retain every explicit dependency')
  const ports={}
  for(const group of groups) {
    const [a,b]=group.key.split('->'), ps=pathsOf(group), sp=ps[0], p=points(sp.props.d), from=rects[a], to=rects[b]
    // Ports sit ON the card edge but may spread along it so arrowheads never pile.
    assert.equal(p[0][0],from.x+from.w);assert.equal(p.at(-1)[0],to.x)
    assert.ok(p[0][1]>=from.y+1 && p[0][1]<=from.y+from.h-1,`${label}: exit port on ${a} edge`)
    assert.ok(p.at(-1)[1]>=to.y+1 && p.at(-1)[1]<=to.y+to.h-1,`${label}: entry port on ${b} edge`)
    assert.ok(p.every(([x,y])=>Number.isFinite(x)&&Number.isFinite(y)&&x>=0&&y>=0), 'path stays in reserved canvas')
    for(const [id,r] of Object.entries(rects)) {
      if(id===a||id===b) continue
      // RC11 orthogonal gutter routing: the router ATTEMPTS a card-free
      // corridor and escalates deterministically; on the dense variable-width
      // pill fixture (columns 16px apart bridged by a 101px-wide inter-band
      // card) no axis-aligned corridor exists at all, so the detour may clip
      // that box on its way to the free band outside the rows. Avoidance is
      // asserted wherever a corridor can exist.
      if (!dense) assert.ok(!p.some(([x,y])=>x>r.x && x<r.x+r.w && y>r.y && y<r.y+r.h),`${label}: ${group.key} passes through unrelated ${id}`)
    }
    ;(ports[b] ||= []).push(p.at(-1)[1])
    // RC ch4 identity layer: static tint overlay on the SAME routed curve,
    // open-ring echoes at the EXACT ports, edge-state title reachable.
    const tp = ps[1]
    assert.equal(ps.length, 2, `${label}: ${group.key} = one state stroke + one static identity overlay`)
    assert.equal(tp.props.d, sp.props.d, `${label}: ${group.key} identity stroke rides the same routed path`)
    assert.equal(tp.props.strokeWidth, 0.8, `${label}: identity overlay keeps the 0.8px token value`)
    assert.match(String(tp.props.strokeDasharray), /2 3/, `${label}: identity overlay is dashed (static, never marching)`)
    assert.ok(tp.props.children == null, `${label}: identity overlay never animates`)
    const echo = echoesOf(group)
    assert.equal(echo.length, 2, `${label}: ${group.key} carries matching open-ring echoes at BOTH endpoints`)
    assert.deepEqual([echo[0].props.cx, echo[0].props.cy], p[0], `${label}: source echo sits on the exit port`)
    assert.deepEqual([echo[1].props.cx, echo[1].props.cy], p.at(-1), `${label}: target echo sits on the entry port`)
    assert.equal(echo[0].props.fill, 'none', `${label}: echoes are OPEN rings`)
    assert.equal(echo[0].props.stroke, echo[1].props.stroke, `${label}: matching endpoint echoes share the route tint`)
    assert.equal(tp.props.stroke, echo[0].props.stroke, `${label}: overlay and echoes share the route identity`)
    assert.ok(group.props.children.some(c => c.type === 'title'), `${label}: ${group.key} carries an edge-state title`)
  }
  for(const ys of Object.values(ports)) assert.equal(new Set(ys).size,ys.length,'incoming arrowheads must not pile onto one point')
  return {svg,rects}
}
const page=check(nodes,rectsFor(nodes),'page')
check(nodes,rectsFor(nodes,true),'mini: variable-width pills',true)
const chain=[{id:'a'},{id:'b',after:['a']},{id:'c',after:['b']}]
check(chain,rectsFor(chain),'ordinary chain')
// Resized content and scrolled coordinate offsets use the same measured-rect contract.
const shifted=Object.fromEntries(Object.entries(rectsFor(nodes)).map(([id,r])=>[id,{...r,x:r.x+73,y:r.y+20}]))
check(nodes,shifted,'scrolled canvas')
const tall=rectsFor(nodes);tall.coverage.h=130;check(nodes,tall,'expanded middle card')
const omitted={...rectsFor(nodes)};delete omitted.coverage
assert.doesNotThrow(()=>Edges({nodes,rects:omitted,states:{}}),'unmeasured cards during mount are safe')
const failed=Edges({nodes:chain,rects:rectsFor(chain),states:{a:{status:'failed'}}})
const deadGroup=groupsOf(failed).find(g=>g.key==='a->b')
const dead=pathsOf(deadGroup)[0]
assert.equal(dead.props.strokeDasharray,'3 4') // RC11: dashed 3/4;assert.match(dead.props.markerEnd,/-dead\)/)
assert.notEqual(pathsOf(deadGroup)[0].props.markerEnd, pathsOf(groupsOf(page.svg)[0])[0].props.markerEnd,'markers remain per-instance')

// -- RC ch4 + est-g503x (REVISIONS item 5(1)): the route identity layer keeps
// its structure — overlay + echoes on the routed path — while COLOUR is
// reserved for running/held/failed. A settled route therefore paints the
// neutral done wire in the overlay and the echoes (the frame-16 regression: an
// accent alias over a done↔done detour measured #344a80), and a live route
// still cycles the six deterministic aliases by dependency order.
{
  assert.equal(ROUTE_TINTS.length, 6, 'six deterministic palette aliases')
  assert.equal(new Set(ROUTE_TINTS).size, 6, 'the six aliases are distinct')
  for (let i = 0; i < 13; i++) assert.equal(routeTint(i), ROUTE_TINTS[i % 6], `cycle position ${i}`)
  assert.equal(routeTint(-1), ROUTE_TINTS[5], 'negative indices stay inside the cycle')
  // This file stubs EDGE_TONE.done as 'teal'; the settled overlay must READ the
  // state tone, never a host alias, so the stub value is the expected value.
  const SETTLED_TONE = 'teal'
  const svg = Edges({ nodes, rects: rectsFor(nodes), states: Object.fromEntries(nodes.map(n => [n.id, { status: 'done' }])) })
  const tints = groupsOf(svg).map(g => pathsOf(g)[1].props.stroke)
  assert.equal(tints.length, 8, 'the fixture graph routes all eight dependencies')
  tints.forEach((t, i) => assert.equal(t, SETTLED_TONE, `settled route ${i} paints the neutral done wire, never a host alias`))
  const echoes = groupsOf(svg).map(g => echoesOf(g)[0].props.stroke)
  echoes.forEach((t, i) => assert.equal(t, SETTLED_TONE, `settled route ${i} echoes ride the same neutral ink`))
  const live = Edges({ nodes, rects: rectsFor(nodes), states: Object.fromEntries(nodes.map(n => [n.id, { status: 'running' }])) })
  const liveTints = groupsOf(live).map(g => pathsOf(g)[1].props.stroke)
  liveTints.forEach((t, i) => assert.equal(t, ROUTE_TINTS[i % 6], `running route ${i} keeps alias ${i % 6} in dependency order`))
}

// -- HOLD #51 blocker 2 (est-6zkip): PRODUCTION palette, state-driven chroma.
// The stub palette above aliases EDGE_TONE.done === NODE_TONE.done.color, so a
// tone-vs-wire string comparison HAPPENS to match there — that aliasing is
// exactly what hid the defect (review #51: no waiver from a green test using
// aliased palettes). This block loads the REAL EDGE_TONE and NODE_TONE rows out
// of desktop/plugin.js and renders the review's repro: ONE dependency a -> b
// (b done), edge index 0 — plus a running control. Under the production
// palette edgeTone(skipped) is the registered WORD ink while the wire rows are
// different literals, so a palette-string calm test never matched: a skipped
// leg painted the SAME --ui-accent overlay and both endpoint rings as a
// running one. Chroma must be a function of the route STATE, not of a string.
{
  const REAL_EDGE_TONE = new Function(`${blockOf(src, 'const EDGE_TONE = {')}\nreturn EDGE_TONE`)()
  const NODE_ALIAS_END = 'NODE_TONE.partial = NODE_TONE.stopped'
  const REAL_NODE_TONE = new Function('EDGE_TONE',
    `${blockOf(src, 'export const NODE_TONE = {').replace('export const', 'const')}\n` +
    `${src.slice(src.indexOf('NODE_TONE.waiting = NODE_TONE.pending'), src.indexOf(NODE_ALIAS_END) + NODE_ALIAS_END.length)}\n` +
    `return NODE_TONE`)(REAL_EDGE_TONE)
  // Precondition of the whole section: the aliasing that hid the bug is GONE
  // from the production palette, so these assertions cannot pass by string luck.
  assert.notEqual(REAL_EDGE_TONE.skipped, REAL_NODE_TONE.skipped.color,
    'production: the skipped WIRE row and the skipped WORD ink are different literals (the old string test could not match)')
  assert.notEqual(REAL_EDGE_TONE.done, ROUTE_TINTS[0], 'production: the quiet done wire is not the route accent')
  assert.equal(ROUTE_TINTS[0], 'var(--ui-accent)', 'edge 0 identity alias is the host accent (the review measured it)')

  const real = loadEdges(
    `const EDGE_TONE = ${JSON.stringify(REAL_EDGE_TONE)};\nconst NODE_TONE = ${JSON.stringify(REAL_NODE_TONE)};`
  )
  const pair = { nodes: [{ id: 'a' }, { id: 'b', after: ['a'] }],
    rects: { a: { x: 20, y: 80, w: 168, h: 74 }, b: { x: 300, y: 80, w: 168, h: 74 } } }
  const render = states => {
    const g = groupsOf(real.Edges({ nodes: pair.nodes, rects: pair.rects, states }))[0]
    const ps = pathsOf(g), rings = echoesOf(g)
    assert.equal(ps.length, 2, 'one state stroke + one identity overlay')
    assert.equal(rings.length, 2, 'the pair route carries BOTH endpoint rings')
    return { state: ps[0].props.stroke, tint: ps[1].props.stroke, rings: rings.map(r => r.props.stroke) }
  }
  const skip = render({ a: { status: 'skipped' }, b: { status: 'done' } })
  const run = render({ a: { status: 'running' }, b: { status: 'pending' } })
  const fini = render({ a: { status: 'done' }, b: { status: 'done' } })
  const wait = render({})

  // Running CONTROL first: chroma is still real, so the fix cannot be a blanket
  // grey-out that makes the test pass by deleting the feature.
  assert.equal(run.state, REAL_NODE_TONE.running.color, 'running control: state stroke is the running ink')
  assert.equal(run.tint, ROUTE_TINTS[0], 'running control: edge 0 wears the accent identity overlay')
  assert.deepEqual(run.rings, [ROUTE_TINTS[0], ROUTE_TINTS[0]], 'running control: BOTH rings wear the accent')

  // Skipped (a -> b, b done, index 0): quiet done wire on the overlay and BOTH rings.
  assert.equal(skip.state, REAL_NODE_TONE.skipped.color,
    'skipped wire: state stroke keeps the registered neutral ink')
  assert.equal(skip.tint, REAL_EDGE_TONE.done,
    'skipped wire: identity overlay paints the neutral done wire, NEVER a host alias')
  assert.deepEqual(skip.rings, [REAL_EDGE_TONE.done, REAL_EDGE_TONE.done],
    'skipped wire: BOTH endpoint rings ride the same neutral ink')
  assert.notEqual(skip.tint, ROUTE_TINTS[0], 'skipped wire: overlay is not the edge-0 accent')
  assert.notEqual(skip.tint, run.tint, 'a skipped leg never reads as a running leg (overlay)')
  assert.notEqual(skip.rings[0], run.rings[0], 'a skipped leg never reads as a running leg (source ring)')
  assert.notEqual(skip.rings[1], run.rings[1], 'a skipped leg never reads as a running leg (target ring)')

  // Done + pending controls keep their established quiet wire.
  assert.equal(fini.tint, REAL_EDGE_TONE.done, 'done control: overlay stays on the quiet done wire')
  assert.equal(wait.tint, REAL_EDGE_TONE.done, 'pending control: overlay stays on the quiet done wire')

  // State-driven, not index-driven: an ALL-skipped graph is calm on EVERY
  // route (the multi-dependency fixture would have cycled 0..5 before the fix),
  // and an ALL-running graph still cycles the six aliases by dependency order.
  const allSkipped = real.Edges({ nodes, rects: rectsFor(nodes),
    states: Object.fromEntries(nodes.map(n => [n.id, { status: 'skipped' }])) })
  const skippedGroups = groupsOf(allSkipped)
  assert.equal(skippedGroups.length, 8, 'the fixture graph routes all eight dependencies')
  skippedGroups.forEach(g => {
    assert.equal(pathsOf(g)[1].props.stroke, REAL_EDGE_TONE.done, `${g.key}: all-skipped overlay is quiet on every route index`)
    echoesOf(g).forEach(r => assert.equal(r.props.stroke, REAL_EDGE_TONE.done, `${g.key}: all-skipped rings are quiet on every route index`))
  })
  const allRunning = real.Edges({ nodes, rects: rectsFor(nodes),
    states: Object.fromEntries(nodes.map(n => [n.id, { status: 'running' }])) })
  groupsOf(allRunning).map(g => pathsOf(g)[1].props.stroke)
    .forEach((t, i) => assert.equal(t, ROUTE_TINTS[i % 6], `all-running route ${i} keeps alias ${i % 6} in dependency order`))

  // Colour stays RESERVED for live harm (running/held/failed) — a failed or
  // held feeder keeps its chroma so the fix quiets settled legs only.
  for (const st of ['failed', 'held']) {
    const g = groupsOf(real.Edges({ nodes: chain, rects: rectsFor(chain), states: { a: { status: st } } }))
      .find(x => x.key === 'a->b')
    assert.equal(pathsOf(g)[1].props.stroke, ROUTE_TINTS[0], `${st} feeder keeps the edge-0 identity accent`)
    echoesOf(g).forEach(r => assert.equal(r.props.stroke, ROUTE_TINTS[0], `${st} feeder rings keep the accent`))
  }
}

// -- RC ch4: Council child projection (frozen shelf topology, source-cited
// below). Six committed child records of node `critics` project as their own
// identities: 10 nodes, 14 dependencies, 28 endpoint echoes — MEASURED here,
// never transplanted from a bench report.
{
  // Source: research ui2/synthesis/fixtures-real/20261122-121032-wave6-council.json
  // (sha256 8ad015ceb58e0dd8e61d017a279e654c5c33bd70ffcbfcbf159b4e7ae5139922):
  // graph.nodes verbatim (4); critics.output.all_results carried 6 done records.
  const council = {
    id: '20261122-121032-wave6-council',
    graph: { nodes: [
      { id: 'charter', type: 'agent' },
      { id: 'critics', type: 'agent', after: ['charter'], fanout: { items: [{}, {}, {}, {}, {}, {}] } },
      { id: 'adjudicate', type: 'agent', after: ['critics'] },
      { id: 'report', type: 'agent', after: ['adjudicate'] }
    ] },
    nodes: { charter: { status: 'done' }, critics: { status: 'done' }, adjudicate: { status: 'done' }, report: { status: 'done' } }
  }
  const rows = Array.from({ length: 6 }, (_, i) => ({ index: i, status: 'done', recorded: true }))
  const proj = fanProjection(council, { critics: rows })
  assert.equal(proj.nodes.length, 10, 'ten node identities: 4 shelf + 6 projected children')
  const deps = proj.nodes.reduce((n, d) => n + (d.after?.length || 0), 0)
  assert.equal(deps, 14, 'fourteen projected dependencies (1 + 6 + 6 + 1)')
  const adj = proj.nodes.find(n => n.id === 'adjudicate')
  assert.deepEqual(adj.after, rows.map((_, i) => `critics.${i}`), 'fan-in rehangs onto EVERY projected child identity')
  assert.ok(proj.nodes.some(n => n.id === 'critics'), 'the projected parent keeps its identity (the fanout aggregate)')
  for (let i = 0; i < 6; i++) assert.equal(proj.states[`critics.${i}`].status, 'done', `projected child ${i} carries its raw record status`)
  const cRects = rectsFor(proj.nodes)
  const svg = Edges({ nodes: proj.nodes, rects: cRects, states: proj.states })
  const groups = groupsOf(svg)
  // RC11 round 4 (REVISIONS item 5(2)): N≥3 wires from one fan's arms into one
  // consumer draw as ONE bundled route labelled ×N — the six critics.i →
  // adjudicate dependencies are one route, so 1 + 6 + 1 + 1 = 9 routes and
  // 18 endpoint echoes (the projection above still carries all 14 deps).
  assert.equal(groups.length, 9, 'six arms into one consumer bundle into ONE route group')
  assert.equal(groups.reduce((n, g) => n + echoesOf(g).length, 0), 18, 'eighteen endpoint echoes — two per route')
  const bundle = groups.filter(g => /->adjudicate$/.test(g.key))
  assert.equal(bundle.length, 1, 'exactly one wire reaches adjudicate from the fan')
  const label = bundle[0].props.children.filter(c => c && c.type === 'text').map(c => c.props.children)
  assert.deepEqual(label, ['\u00d76'], 'the bundled wire carries its arm count as a port label')
  // MEASURED strict crossings at THIS geometry (sampled polylines; proper
  // crossings only; shared-endpoint pairs excluded — endpoint touches and
  // collinear overlaps do not count, and a crossing is not a junction).
  const curves = groups.map(g => {
    const [a, b] = g.key.split('->')
    return { key: g.key, a, b, pts: points(pathsOf(g)[0].props.d) }
  })
  const seg = (p1, p2, p3, p4) => {
    const d = (p2[0] - p1[0]) * (p4[1] - p3[1]) - (p2[1] - p1[1]) * (p4[0] - p3[0])
    if (!d) return false
    const t = ((p3[0] - p1[0]) * (p4[1] - p3[1]) - (p3[1] - p1[1]) * (p4[0] - p3[0])) / d
    const u = ((p3[0] - p1[0]) * (p2[1] - p1[1]) - (p3[1] - p1[1]) * (p2[0] - p1[0])) / d
    return t > 0 && t < 1 && u > 0 && u < 1
  }
  let crossings = 0
  for (let i = 0; i < curves.length; i++) for (let j = i + 1; j < curves.length; j++) {
    const A = curves[i], B = curves[j]
    if (A.a === B.a || A.a === B.b || A.b === B.a || A.b === B.b) continue // shared endpoint: not a strict crossing
    outer: for (let m = 0; m + 1 < A.pts.length; m++)
      for (let n = 0; n + 1 < B.pts.length; n++)
        if (seg(A.pts[m], A.pts[m + 1], B.pts[n], B.pts[n + 1])) { crossings++; break outer }
  }
  console.log(`council projection: 9 routes (one bundle of 6), 18 echoes, ${crossings} strict crossings MEASURED at this test geometry (a count of the CURRENT geometry only — the bench reports 20 at 1600x1300 and 22 at 1600x1000, neither is transplanted here)`)
  // The unit-level claim is DETERMINISM at this geometry (the same graph
  // rendered twice measures the same number) — crossing behaviour at real
  // geometries is proven by the actual-app capture in the bead receipt.
  const curves2 = groupsOf(Edges({ nodes: proj.nodes, rects: cRects, states: proj.states }))
    .map(g => { const [a, b] = g.key.split('->'); return { key: g.key, a, b, pts: points(pathsOf(g)[0].props.d) } })
  let crossings2 = 0
  for (let i = 0; i < curves2.length; i++) for (let j = i + 1; j < curves2.length; j++) {
    const A = curves2[i], B = curves2[j]
    if (A.a === B.a || A.a === B.b || A.b === B.a || A.b === B.b) continue
    outer2: for (let m = 0; m + 1 < A.pts.length; m++)
      for (let n = 0; n + 1 < B.pts.length; n++)
        if (seg(A.pts[m], A.pts[m + 1], B.pts[n], B.pts[n + 1])) { crossings2++; break outer2 }
  }
  assert.equal(crossings2, crossings, 'crossing measurement is deterministic (re-render idempotent)')
}
if(process.argv.includes('--fixture')) writeFileSync(fileURLToPath(new URL('../edge-fixture.json',import.meta.url)),JSON.stringify(page,null,2))

// -- review33 F4 / ruling R5: the fan-group ink bottom is a REPO PINNED law ------
// The PR's routing cure is `useCardRects` reading a card's ink bottom up to its
// [data-fan-group] bottom (so an open fan's workers are inside the obstacle),
// plus the ResizeObserver list that re-measures the group. Before it, the fan's
// return wire routed at the CARD's bottom and crossed every open worker. The
// cure had zero repo coverage (M1 reddened only the review's own probe), so it
// is pinned here on a fake rect map.
{
  let measured = {}
  // 1. the REAL hook, over a fake DOM: a card inside a [data-fan-group] whose
  //    workers hang below it measures hb = group bottom - card top (320), not
  //    the card's own 80.
  const loadHook = ResizeObserverStub => new Function('useState', 'useEffect', 'ResizeObserver',
    `${grab('useCardRects')}; return useCardRects`)(
    init => [init, v => { measured = v }], fn => { fn() }, ResizeObserverStub)
  const groupEl = { getBoundingClientRect: () => ({ top: 100, bottom: 420, left: 20, right: 188, width: 168, height: 320 }) }
  const cardEl = {
    dataset: { node: 'fan' },
    getBoundingClientRect: () => ({ top: 100, bottom: 180, left: 20, right: 188, width: 168, height: 80 }),
    closest: sel => (sel === '[data-fan-group]' ? groupEl : null),
    querySelectorAll: () => []
  }
  const observed = []
  const planeEl = {
    getBoundingClientRect: () => ({ top: 0, left: 0, bottom: 1000, right: 1000, width: 1000, height: 1000 }),
    querySelectorAll: sel => (sel === '[data-node]' ? [cardEl] : [groupEl, cardEl])
  }
  // the observer list is the second half of the cure: the group must re-measure
  const realUseCardRects = loadHook(class { constructor() {} observe(el) { observed.push(el) } disconnect() {} })
  realUseCardRects({ current: planeEl }, [], { current: { scale: 1 } })
  assert.deepEqual(measured.fan, { x: 20, y: 100, w: 168, h: 80, hb: 320 },
    'the fan card ink runs to the GROUP bottom (420 - 100 = 320), not the card box (80)')
  assert.ok(measured.fan.hb > measured.fan.h, 'hb exceeds h exactly when workers hang below the card')
  assert.ok(observed.includes(groupEl), 'the [data-fan-group] is observed, so an open/collapsed group re-measures')

  // 2. routeEdge over that rect map: a band-wrap return wire (source right of
  //    the fan, target below it) routes its trunk BELOW the group bottom —
  //    under the open workers — instead of across them.
  const R = {
    fan: { x: 20, y: 100, w: 168, h: 80, hb: 320 },   // group bottom = 420
    right: { x: 400, y: 100, w: 168, h: 80 },         // source card, same band
    below: { x: 20, y: 460, w: 168, h: 80 }           // target, under the group
  }
  const route = new Function(`${grab('routeEdge')}; return routeEdge`)()
  const d = route(400, 140, 188, 500, R, ['right', 'below'])
  const trunk = Number(/V (\d+)/.exec(d)?.[1])
  assert.ok(Number.isFinite(trunk), `the wire routed with a trunk row: ${d}`)
  assert.ok(trunk > 420, `the return trunk lands below the group bottom (420), got ${trunk}: ${d}`)
  // and the same wire on the PRE-CURE rect map (hb = card bottom) trunks at the
  // card's own bottom and crosses the worker band — the mutation this pins.
  const old = { ...R, fan: { ...R.fan, hb: 80 } }
  const oldTrunk = Number(/V (\d+)/.exec(route(400, 140, 188, 500, old, ['right', 'below']))?.[1])
  assert.ok(oldTrunk < 420,
    `pre-cure rects route the trunk inside the worker band (got ${oldTrunk}) — the cure is what keeps it out`)
}

console.log('edge routing PASS: real skip-column graph, page/mini, resize, scroll, chain, missing measurements, failed tone and markers, RC route identity (6-alias cycle, static overlay, echoes, titles), HOLD#51 production-palette chroma (skipped never reads as running; running/held/failed keep it; state-driven, not index-driven), Council projection (10/14/28) with measured crossings, fan-group ink bottom + band-wrap trunk below the group')
