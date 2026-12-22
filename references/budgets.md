# Node budgets

Leave `max_turns`/`timeout` unset and name a `shape`; the runner fills them from the
shape presets in `wfcommon.SHAPE_PRESETS` (the single source; the table below is pinned
to it by `tests/test_budgets_doc_sync.py`):

| shape | max_turns | timeout |
|---|---|---|
| recon | 100 | 2400 |
| build | 65 | 1500 |
| review | 65 | 2400 |
| publish | 75 | 1500 |

A tools-free single-call node (`mode: "single_call"`, grammar.md) takes its own
small preset instead of a shape row: `max_turns: 2`, `timeout: 300`. It makes one
model call with zero tools, so no tool loop exists; `max_turns` above 2 and a
named `shape` are refused at the door.

**What the numbers are.** They are the p95 of *successful* agent nodes in the
2026-09-25 census (80 runs, 219 successful agent nodes; per-shape samples recon 97,
build 62, review 57, publish 3). The population excludes cap/timeout deaths by
construction, so each row is a **lower bound** for the nodes it governs, and a p95
over 3 observations is not a p95 — the **publish row is provisional**. There is no
tracked re-derivation script or run id behind the census; a change to any row owes
one. An unshaped node takes the build row's numbers (a budget bucket, not a claim
that the node is a build lane); the pooled p95 over all 219 nodes is not recoverable
from per-shape p95s plus sample counts, so it is not offered as a default.

Set `max_turns`/`timeout` explicitly only with a measured reason. `validate` returns
non-fatal `warnings` when an agent's effective `max_turns` is below its shape's p95
preset (an unshaped node is sized from the build row). A named shape wins over graph
defaults; an explicit node cap wins over both. Warnings do not change caps or reject
the graph.

A lane node whose result is consumed downstream must end with bare JSON as its last
message and exit 0. State that exit hygiene in its goal: persist the work before the
turn cap, return the JSON required by its schema, and add no trailing commentary.
A complete answer does not make a nonzero exit successful; a harvested partial can
still block plain downstream edges.

For a finite wall, the runner stamps a fresh per-spawn submit/recovery cutoff
after seat admission and any retry wall clamp. A compatible quiet child can use
it to settle a lost acknowledgement before the wall kill, with headroom for its
own PID-bound turn report (one fifth of the wall, capped at two seconds). This
does not move the runner wall or its activity extension, cancel an accepted
turn, or make the absence of a report proof that nothing was sent.

## Turn accounting — `api_calls` is the counter that kills

`max_turns` is billed **per API call**. The cap does NOT ride the child CLI
argv (`--max-turns` is never on the spawn command line — the builder never
builds cap flags for the child; the runner enforces caps by its own wall/cap
law, operations.md §Spawn argv face): the runner's cap-side action is the budget cue below,
and the core loop consumes one turn for every
provider request it makes, whatever triggered that request — so today
`api_calls == turns`: ONE counter, no distinction between productive turns and
retry turns, and no reservation seam. You cannot ring-fence "the last two turns
for the final answer", because the counter you would reserve against is the
counter that kills the lane. Ruled on issue #387
(2026-10-11, option (b)): contract documented, behavior unchanged — a separate
tool-turn counter or a `reset_after_harvest` knob was declined, so no such key
exists or may be assumed.

Consequences at the cap, all machine-visible:

- The death is TYPED, never prose: `error_class: cap_exhausted` on the node
  record, the run clock reports `phase: expired` with
  `exhaustion_reason: turn_cap`, and the door's `stop_reason.class` carries it
  (`kind: budget` when the pre-cap budget cue had fired first).
- The death is re-drivable, not final: `cap_exhausted` rides the bounded ladder
  (`retry.bounded`, default ONE machine-resume re-drive; a second cap death
  commits `failed`). A schema-valid fenced answer in the dead attempt is still
  kept as `partial` under the harvest-on-death law.
- The budget cue is notice, not turns: at `max_turns - 5` (run.json
  `budget_cue_margin`) the runner steers the lane ONCE to persist work and
  prepare its final fenced answer. It buys seconds to write, not extra turns.
- The cue rides the ONE steer channel, and the panel shows it. The injector
  appends an `inbox.jsonl` line `{node, index, text, budget_cue: true}` (the
  same schema `steer` writes) and appends `i=-1` to the live spawn's bake file,
  so the lane pulls the cue at its next inbox seam even though its bake was
  HWM-frozen at spawn. Consequence for readers of `_steer_state` / the
  NodePanel steer counts: a capped lane that reached the cue shows
  `queued 1 · baked 1` although the OWNER never steered — `queued >= 1` does
  not imply owner steering. The tell is the `budget_cue: true` flag on the
  inbox line itself (one per (node,index) generation, claim-file idempotent);
  see QA WF-08, seed run 20990101-000038-fixturexxxxx (race.0/1/2).

To land the final answer inside the cap, shrink the work per node instead of
reserve turns inside one: raise the cap with the answer-writing calls counted
in; split a big node into two nodes whose budgets each include their own
commit turn; and write-first — persist artifacts to the work dir every few
turns and emit the fenced JSON the moment the last required section lands, so a
cap death costs only the answer, not the work. The escape hatch when it still
happens: a seat one call short of finishing with a complete schema-valid harvest
otherwise blocks every plain downstream edge (`blocked_by_partial_ancestor`) and
strands the publish — declare `harvest_policy:"validate"` on that producer
(grammar.md §harvest_policy) so its schema-valid, no-Remaining harvest commits
`done` with the death kept on the record, or give the consumer
`after_partial:true` explicitly.

**The honest-partial recipe** — for the most common real death: a late leg
starved of budget whose harvest its consumers need. A cap-killed lane's
schema-valid answer commits `partial`, and a plain `partial` blocks plain
downstream edges: the consumers die `blocked_by_partial_ancestor` with zero
spawns. Release the harvest honestly from either side. Producer-side: set
`harvest_policy: "validate"` on the capped node — a schema-valid harvest with
an empty `## Remaining` tail commits `done`, and the record stays honest: it
keeps `error_class`, `error` and the `harvest` stamp, so the death is on the
record, not swallowed. Consumer-side: set `after_partial: true` on a
descendant that can use the harvest deliberately. Full law: [grammar.md](grammar.md)
§ Nodes and data.

This contract is pinned by `tests/test_turn_accounting_contract_lw1eh.py`
(the cap pair is NEVER on the spawn argv; the capped lane's recorded
`api_calls` reach the cap and the death is typed with the `turn_cap` clock
reason and exactly one bounded re-drive; the twin lane that answers below the
cap ends `done` with no cap evidence).
