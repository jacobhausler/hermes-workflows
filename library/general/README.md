# `general/` — the packaged starter set

This is the starter shelf for a fresh install. The release ZIP includes every
graph below except `queue-executor` and `decision-park`, which are checkout
examples only. The plugin resolves `from: general/<name>` against this set
whenever your private library (`<runs_root>/library/general/`) misses, so a
fresh install can run a real DAG without authoring anything first.

Precedence is **runs_root library > legacy launch root > this packaged set**:
shelve a tuned copy under the same address (`workflow save name=general/<name>`)
and your copy shadows the packaged one; the packaged files are never written
by the door.

Every starter uses your profile's default model. You do not need a models
table, a tier pin, or a provider alias. Before launching, ask for the contract:

```text
workflow{action:"library", name:"general/<name>"}
```

That returns the graph description, including its `SEED CONTRACT` and node map.
Then launch it with the listed `run_context` keys:

```text
workflow{action:"run", from:"general/<name>", run_context:{...}}
```

A missing or unbound seed is refused before any write or spawn. Most starters
are read-only; the few that write say where in their description.

## Pick by what you need

### Review and verification

| Address | Reach for it when | Showcase |
|---|---|---|
| `general/pr-review-light` | an open PR needs an advisory second read before the operator looks | fan-out over a string list; run-dir scratch |
| `general/blind-council` | a decision needs independent review seats and a synthesis that carries dissent | blind parallel reviewers; mandatory verify-list even on consensus |
| `general/test-first-feature-slice` | one behavior is worth a red-green-proof slice | build chain + independent verifier that re-runs, not re-reads |
| `general/rubric-repair` | an artifact must clear a written rubric with at most one repair pass | bounded one-repair loop; second disagreement stops |
| `general/receipt-join-verdict` | several producer receipts must become one independent verdict | per-receipt claim join; live read-back; unbacked claims named as blockers |
| `general/fan-out-audit-census` | a tree needs a per-file audit with an honest tally | the 8 KB per-parent input cap by example: paths in item goals, schemas pin the `path` key |

### Decisions, routing, and publication

| Address | Reach for it when | Showcase |
|---|---|---|
| `general/decision-park` | one parked decision waits on the operator and you want a bounded, self-releasing atom | `hold_timeout` + one-option `defer` default; timer default is not a decision |
| `general/approve-publish` | a drafted artifact must be explicitly approved before any publish/rewrite arm runs | operator gate; complementary prune gates; exactly one effect arm |
| `general/branch-on-verdict` | a typed judge answer should route work between ship and hold arms | `when` + `on_skip: prune` branches; operator override on hold |
| `general/proof-gated-publish` | a publish must be impossible without a fresh verification proof | `suite_proof: true` + `publishes: true`; engine-enforced proof gate |
| `general/report-and-verify` | a producer will drop a report later and you want zero tokens while waiting | machine `wait` gate: fixed `until_argv`, `every_s`/`timeout_s`, timeout = failure |

### Fan-out, queues, and transforms

| Address | Reach for it when | Showcase |
|---|---|---|
| `general/issue-triage` | a queue needs the standing rule applied while you sleep | the `{run.KEY}` seed contract, declared in the description |
| `general/queue-executor` | a tracker/file queue has open items you want executed in parallel with receipts | resume-from-disk lanes, independent re-run verify, owner's done contract |
| `general/streaming-consolidate` | parallel workers finish at different times and the reducer should see batches as they land | fan + `consolidate` cell; wait-all; missing lanes named |
| `general/swarm-map-reduce` | a goal should be framed into independent slices and reduced to one table | frame → worker fan-out → coverage accounting → report; race rules |
| `general/bulk-transform` | one mechanical transform must land across a declared file roster | per-file lanes; filesystem proof; audit against the roster |
| `general/sticky-zero-watch` | a marker must stay clear for consecutive polls before releasing | fixed-argv machine watch; three clear ticks; probe error resets the streak |

## How the starters are written

- **Generic first.** They are written for any Hermes agent-operator: no private
  hosts, estate trackers, vendor model names, or internal tool paths.
- **Seeds are explicit.** Every `{run.KEY}` reference is declared in
  `meta.params` and repeated in the graph description as a plain `SEED
  CONTRACT`; values are plain text with no braces.
- **Seat default.** No agent names a `model`, `provider`, or `tier`. To use
  different routes, save a copy and route nodes through your own profiles.
- **Honest coverage.** Fan-out starters that need full coverage set
  `quorum_mode: "all"`; a missing lane is named, never counted as a pass.
- **Read-only by default.** Starters that can change data (`approve-publish`,
  `proof-gated-publish`, `bulk-transform`, `test-first-feature-slice`,
  `queue-executor`) carry an explicit gate, a scoped path, or a named contract.

## Grow the set

Customize one, then share it back: run it, tune it, `save` it under the same
`general/` address to shadow it, and send the tuned graph with `workflow
submit` — the study inbox is how this set grows (issue #50).
