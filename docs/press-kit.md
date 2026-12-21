# Hermes Workflows — press and media kit

Current release: **2.8.3** · MIT · [github.com/jacobhausler/hermes-workflows](https://github.com/jacobhausler/hermes-workflows)

## Boilerplate

**One line**

Durable, agent-owned workflow graphs for Hermes.

**Short**

Hermes Workflows turns a job into a JSON graph of agent nodes, fan-outs, and
operator gates, and runs it in the background while Hermes Agent moves on.

**Medium**

Hermes Workflows adds one `workflow` tool to Hermes Agent. Your agent authors a
JSON DAG — agent nodes with goals, `after` edges that pass inputs, fan-outs over
many items, and gates that wait for an answer — and a background runner executes
it outside the chat turn. Every result is durable. Failed nodes can be repaired
or re-run without repeating finished work, a held gate spends no tokens while it
waits, and Hermes Desktop draws the running graph, lets you expand fan-out lanes,
and records gate answers.

**Long**

Hermes Workflows gives Hermes Agent a workflow engine without asking anyone to
operate a workflow server. The calling agent owns a JSON graph: nodes declare
goals, dependencies, schemas, budgets, and limits; fan-outs run one node over
many items with a choice of default majority race, wait-all, or explicit quorum;
operator gates park the run until a person or condition
answers. A detached background runner executes the graph, writes per-node
records, events, logs, and a summary to `$HERMES_HOME/workflows/`, and wakes the
parent at meaningful boundaries. Fingerprint replay-skip resume, `amend`, and
`steer` make recovery ordinary rather than a restart. Failures carry a typed
`error_class` plus attempts. The plugin runs on stock Hermes Agent 1.0.4 with no
patched core required; two optional core patches add explicit per-node
`model`/`provider` pins and typed turn-cap deaths, and the plugin never patches
core itself.

## Facts

| | |
|---|---|
| Name | Hermes Workflows |
| Repository | https://github.com/jacobhausler/hermes-workflows |
| Release | https://github.com/jacobhausler/hermes-workflows/releases/tag/v2.8.3 |
| License | MIT |
| Tool surface | `workflow` (one tool; desktop plugin half; bundled authoring skill) |
| Qualified host | Stock Hermes Agent 1.0.4, Desktop 1.0.4, Linux gateway and macOS Desktop |
| Declared floor | `requires_hermes: ">=0.21.4"` (historical measurement; 1.0.4 is the qualified stock host) |
| Core patches | **0 required.** Two optional: `workflow-create-policy` for explicit per-node `model`/`provider` pins, and `carried-core-turn-report` for typed `cap_exhausted`; stock alternatives are profile-per-route and `error_class: unknown` with partial output/log preserved. |
| Dependencies | None; Python stdlib only |
| Install | `hermes plugins install hermes-workflows` when the catalog pin catches up, or the release ZIP; see [INSTALL.md](../INSTALL.md) |

## Screenshots

All images are in
[`assets/`](https://github.com/jacobhausler/hermes-workflows/tree/v2.8.3/assets)
and are captured from the real Hermes Desktop app on stock Hermes Agent 1.0.4,
Workflows 2.7.3 code when captured (2.7.4 was a documentation and media refresh; 2.8.0 added
starter graphs and documentation; 2.8.3 adds bug fixes and optional core patch packaging). The image files are
cropped to the Workflows pane at 2× capture resolution; no mock computer UI is used.

| File | Size | Scene |
|---|---|---|
| [`assets/workflows-list.png`](https://raw.githubusercontent.com/jacobhausler/hermes-workflows/v2.8.3/assets/workflows-list.png) | 1600×768 | Workflows run list: one held gate, five completed runs, status filters and search. |
| [`assets/fanout.png`](https://raw.githubusercontent.com/jacobhausler/hermes-workflows/v2.8.3/assets/fanout.png) | 1600×693 | A completed `design-review` run with the `review ×3` fan-out expanded: three lanes with wall time, tokens, calls, tools, and served model. |
| [`assets/branch-gate.png`](https://raw.githubusercontent.com/jacobhausler/hermes-workflows/v2.8.3/assets/branch-gate.png) | 1600×693 | A held `release-gate` run: `brief → approve → publish`, with the gate question and options on the graph. |
| [`assets/dag-review.png`](https://raw.githubusercontent.com/jacobhausler/hermes-workflows/v2.8.3/assets/dag-review.png) | 1200×600 | 2:1 catalog cover from the expanded `design-review` graph. |

Suggested captions are the italic lines beside the images in the
[README](../README.md).

## Short copy for a catalog card

> Agent-owned workflow graphs for Hermes — a background runner executes a JSON
> DAG of agent nodes, fan-outs, gates, and joins with fingerprint replay-skip
> resume, cooperative steer, and typed failure events. Ships a desktop DAG view,
> inline transcript cards, and the authoring skill. Runs on stock Hermes;
> profile/default routing works unpatched; optional core patches add per-node
> model/provider pins and typed turn caps.

## Boundaries worth keeping straight

- Workflows is a plugin for Hermes Agent, not a standalone service. It does not
  apply core patches or modify Hermes.
- Explicit per-node `model`/`provider` pins are the optional core-patch feature.
  On stock Hermes 1.0.4, use one Hermes profile per route and a node's
  `profile:` key; default and profile routing work unpatched.
- A child stopped by its turn cap reports `error_class: unknown` with partial
  output and the child log preserved on stock Hermes 1.0.4; the optional
  turn-report patch makes it `cap_exhausted`.
- Workflow runners are detached: disabling or restarting the plugin does not
  stop an already-running run. Stop live runs before disabling.
- The upstream plugin catalog pin can lag a release; check
  `hermes plugins info hermes-workflows` and fall back to the release ZIP when
  it does.

## Reuse

Screenshots and copy in this kit may be reused for editorial coverage of Hermes
Workflows. Do not imply endorsement by Hermes Agent or its maintainers.
