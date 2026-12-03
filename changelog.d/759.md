bump: minor

feat(wf): after-partial graph default + synthesized gate question (FB-E1 est-orcj9.60)

Two execution-friction papercuts from one supervised run (spool key
c4902964aa380a7b), each closed with one mechanism:

(1) GRAPH-LEVEL CONSUMPTION DEFAULT. A harvest-on-death `partial` ancestor
blocked every plain after-edge until each descendant carried an explicit
`after_partial: true` — the filed cost was a ~15 min mid-wave stall and a
manual 8-node amend. `defaults.after_partial: true` now bakes the opt-in onto
every agent and gate node through the ONE defaults machinery (per-node key
wins; echo never baked; bool-only validated like its per-node twin). The
auto-pass is loud, never silent: when the graph default (not an authored
opt-in) releases a node over partial ancestors, the runner logs exactly one
`node.partial_default_pass {node, ancestors, via:"defaults.after_partial"}`
per node per runner.

(2) SYNTHESIZED DEFAULT GATE QUESTION. A human gate authored without
`question` rendered `question: null` in `gate.held` and the status held face,
forcing the releaser to open graph.json to learn what the gate guards.
`wfcommon.gate_question` now surfaces `Release <id>? downstream: <ids> to
run` (direct dependents, sorted ascending — total order; `Release <id>?` for
a terminal gate) across gate.held, the status held face, and the owner
notice; an authored non-blank question passes through byte-identical.
