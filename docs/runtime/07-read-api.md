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

`revision` is a digest of EVERY input the overview reads: the file stamps of
`graph.json`, `amends.jsonl`, `events.jsonl`, `run.json`, `runner_exit.json`,
`runner.lock`, `runner.lease`, `wf.pid`, `stop.request`, `abort.json`,
`spawn-ledger.jsonl`, `budget_ledger.json` and every `*.json` under `nodes/`,
`gates/`, `interruptions/` and `rework/`, PLUS the liveness inputs (the kernel
flock rows for `runner.lock`, or the lock probe's word when the kernel shows no
row for it, the lease verdict, the `wf.pid` identity answer).
Liveness has no file witness: a released flock or a dead pid moves no stat, so
it is part of the token.

A file stamp is size, mtime, ctime, inode and — while the write can still share
a filesystem clock tick with now — a digest of the bytes, so a same-size rewrite
that keeps or restores mtime is still a new stamp. A digest computed inside that
hot window is not trusted across the window: it is frozen for later refreshes
only once the file's tick is provably closed (the digest was observed at least
2 s after the file's mtime/ctime); the first refresh after the window
recomputes it, so a same-tick rewrite that landed after the hot read is still a
new stamp. The content digest covers files up to 4 MB; a larger watched file
(such as a multi-hundred-MB legacy amend ledger) is keyed by its stat fields
only, so a same-size same-tick rewrite of a file over 4 MB is not distinguished
until its stat moves. Same stamps and same liveness, same token: the page sends
the token it holds and the server answers
the tiny unchanged reply without deriving anything, no node list on the wire.
One record rewritten, one event appended, one amend appended or one liveness
flip changes the token and the next answer is the whole overview again.

## Example answer

`GET /api/plugins/hermes-workflows/runs/20990101-000340-fixture/overview`
(340 nodes, abridged to two nodes; fixture ids):

```json
{
  "id": "20990101-000340-fixture",
  "name": "fixture",
  "status": "interrupted",
  "terminal": false,
  "runner_live": false,
  "started": "2026-01-01T00:54:43+00:00",
  "updated": 1798040000.0,
  "revision": "0123456789abcdef",
  "nodes_total": 340,
  "nodes_done": 314,
  "nodes_skipped": 1,
  "counts": {"running": 1, "pending": 23, "failed": 0, "partial": 0},
  "shared": {
    "name": "fixture",
    "description": "a 340-node delivery lap",
    "concurrency": 4,
    "defaults": {"timeout": 3600, "max_turns": 80}
  },
  "nodes": [
    {"id": "step_one", "type": "agent", "title": "step_one", "state": "running",
     "after": [], "started": "2026-01-01T00:56:09+00:00", "reason": "running"},
    {"id": "wait_a", "type": "gate", "title": "wait_a",
     "state": "pending", "after": ["step_one"],
     "blocked_by": ["step_one: running"], "reason": "blocked: step_one: running"}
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
GET /api/plugins/hermes-workflows/runs/20990101-000340-fixture/overview?since=0123456789abcdef
```

```json
{"id": "20990101-000340-fixture", "revision": "0123456789abcdef", "unchanged": true}
```

and opens a node with
`GET /api/plugins/hermes-workflows/runs/20990101-000340-fixture/nodes/step_one/detail`:

```json
{
  "id": "20990101-000340-fixture",
  "node": "step_one",
  "revision": "0123456789abcdef",
  "state": "done",
  "type": "agent",
  "title": "step_one",
  "def": {"id": "step_one", "type": "agent", "goal": "…", "context": "…",
          "schema": {"required": ["ok"]}, "after": [], "timeout": 3600},
  "facts": {"output": {"ok": true}, "ms": 348121, "attempts": 1,
            "started": "2026-01-01T00:56:09+00:00"},
  "metrics": {"tokens_in": "…", "tokens_out": "…", "scope": "cumulative"},
  "ms": 348121,
  "started": "2026-01-01T00:56:09+00:00"
}
```

## Where the cost went

The read model keeps one loaded graph, one set of graph states (one amend
ledger parse for the whole set) and one record map per request, and keeps the
derived pieces between requests keyed by file stamp. An amend appended from now
on is a `delta-v1` row in `amends.jsonl` — what changed, not two whole graphs —
and the reader resolves both row forms to the same graphs. Old logs are never
rewritten.

The graph states keep each distinct node definition once. All cached states of
the process share one byte budget (`wfcommon.READ_TIMELINE_BUDGET_BYTES`); the
least recently used run's go first. Requests that arrive together for the same
run build them once.

## Citations

- `wfcommon.run_overview`, `wfcommon.node_detail`, `wfcommon.read_revision`,
  `wfcommon.read_ctx`, `wfcommon.read_scope`, `wfcommon.amend_delta_payload`,
  `wfcommon.amend_apply_delta` — `wfcommon.py`
- routes `overview` and `detail` — `dashboard/plugin_api.py`
- `wfcommon.READ_SHARED_GRAPH_KEYS`, `wfcommon.READ_REASON_MAX` — `wfcommon.py`
