# Reading a big run: overview, node detail, tiny refresh

A run with 300 or 1,000 nodes is drawn from THREE small answers instead of one
big one. The page asks for the overview (enough to draw the graph), asks for a
node's detail only when the node is opened, and after that asks "anything new?"
with the revision token it already holds. The old full answer is unchanged for
clients that still ask for it.

## Request forms

| Request | Answer |
|---|---|
| `GET /api/plugins/hermes-workflows/runs/<run_id>/overview` | the overview below, with a `revision` token |
| `GET /api/plugins/hermes-workflows/runs/<run_id>/overview?since=<revision>` | `{"id", "revision", "unchanged": true}` when nothing changed since that token |
| `GET /api/plugins/hermes-workflows/runs/<run_id>/nodes/<nid>/detail` | one node: `def` (goal, context, schema and the rest), `facts` (outputs, error, attempts, stale reason), `metrics` |
| `GET /api/plugins/hermes-workflows/runs/<run_id>/nodes/<nid>/detail?index=<i>` | the same for fan-out item `<i>` |
| `GET /api/plugins/hermes-workflows/runs/<run_id>` | unchanged: the full detail answer old clients ask as today |

The same three builders are plain functions in the read model:
`wfcommon.run_overview`, `wfcommon.node_detail`, `wfcommon.read_revision`.

## The revision token

`revision` is a digest of the file stats (size and mtime) the overview reads:
`graph.json`, `amends.jsonl`, `events.jsonl`, `run.json`, `runner_exit.json`,
`nodes/*.json` and `gates/**/*.json`. Same stamps, same token: the page sends
the token it holds and the server answers the tiny unchanged reply from stats
alone — no derivation, no node list on the wire. One record rewritten, one
event appended or one amend appended changes the token and the next answer is
the whole overview again.

## Example answer

`GET /api/plugins/hermes-workflows/runs/20261221-005443-estate-delivery/overview`
(340 nodes, abridged to two nodes):

```json
{
  "id": "20261221-005443-estate-delivery",
  "name": "estate-delivery",
  "status": "interrupted",
  "terminal": false,
  "runner_live": false,
  "started": "2026-12-21T00:54:43+00:00",
  "updated": 1798040000.0,
  "revision": "c5e961a50a365ad9",
  "nodes_total": 340,
  "nodes_done": 315,
  "nodes_skipped": 1,
  "counts": {"running": 0, "pending": 24, "failed": 0, "partial": 0},
  "shared": {
    "name": "estate-delivery",
    "description": "estate delivery lap",
    "concurrency": 4,
    "defaults": {"timeout": 3600, "max_turns": 80}
  },
  "nodes": [
    {"id": "san_s0a", "type": "agent", "title": "san_s0a", "state": "done",
     "after": [], "started": "2026-12-21T00:56:09+00:00", "ms": 348121},
    {"id": "san_s1_waiter", "type": "gate", "title": "san_s1_waiter",
     "state": "pending", "after": ["san_s1"],
     "blocked_by": ["san_s1: pending"], "reason": "blocked: san_s1: pending"}
  ],
  "gates": {"a_gate": {"answer": "approve", "at": "2026-12-23T15:19:40+00:00"}}
}
```

Per node the overview carries `id`, `type`, `title`, `state`, `after` (the
edges), `blocked_by`, the times (`started`, `ms`) and a short `reason`
(capped at `READ_REASON_MAX` characters). `shared` carries the graph-level keys
every node would otherwise repeat (`defaults`, `description`, `concurrency`
and the rest of `READ_SHARED_GRAPH_KEYS`) exactly once. `fanout` marks a
fan-out parent; `gates` is the same durable gate-answer block the full view
ships; `held_gate`, `runner_exit`, `graph_revision`, `nodes_failed` and
`nodes_running` appear only when the full view would carry them.

The field-level stale verdict (`stale because <node>: <fields> changed at <ts>`)
is NOT in the overview: it needs the amend timeline. The overview says
`reason: "amended: definition changed"`; the detail answer carries the
`stale_because` line for the node that is opened.

After this overview, the page asks:

```text
GET /api/plugins/hermes-workflows/runs/20261221-005443-estate-delivery/overview?since=c5e961a50a365ad9
```

```json
{"id": "20261221-005443-estate-delivery", "revision": "c5e961a50a365ad9", "unchanged": true}
```

and opens a node with
`GET /api/plugins/hermes-workflows/runs/20261221-005443-estate-delivery/nodes/san_s0a/detail`:

```json
{
  "id": "20261221-005443-estate-delivery",
  "node": "san_s0a",
  "revision": "c5e961a50a365ad9",
  "state": "done",
  "type": "agent",
  "title": "san_s0a",
  "def": {"id": "san_s0a", "type": "agent", "goal": "…", "context": "…",
          "schema": {"required": ["ok"]}, "after": [], "timeout": 3600},
  "facts": {"output": {"ok": true}, "ms": 348121, "attempts": 1,
            "started": "2026-12-21T00:56:09+00:00"},
  "metrics": {"tokens_in": "…", "tokens_out": "…", "scope": "cumulative"},
  "ms": 348121,
  "started": "2026-12-21T00:56:09+00:00"
}
```

## Where the cost went

The read model keeps one loaded graph, one set of graph states (one amend
ledger parse for the whole set) and one record map per request, and keeps the
derived pieces between requests keyed by file stamp. An amend appended from now
on is a `delta-v1` row in `amends.jsonl` — what changed, not two whole graphs —
and the reader resolves both row forms to the same graphs. Old logs are never
rewritten.

## Citations

- `wfcommon.run_overview`, `wfcommon.node_detail`, `wfcommon.read_revision`,
  `wfcommon.read_ctx`, `wfcommon.read_scope`, `wfcommon.amend_delta_payload`,
  `wfcommon.amend_apply_delta` — `wfcommon.py`
- routes `overview` and `detail` — `dashboard/plugin_api.py`
- `wfcommon.READ_SHARED_GRAPH_KEYS`, `wfcommon.READ_REASON_MAX` — `wfcommon.py`
