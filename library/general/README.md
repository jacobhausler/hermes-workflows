# `general/` — the packaged starter set

The release ZIP includes the first five graphs below. The last two are
checkout examples only. The plugin
resolves `from: general/<name>` against them whenever your private library
(``<runs_root>/library/general/``) misses, so a fresh install can run a real
DAG without authoring anything first. Precedence is
**runs_root library > legacy launch root > this packaged set**: shelve a
tuned copy under the same address (`workflow save name=general/<name>`) and
your copy shadows the packaged one; the packaged files are never written by
the door.

| Address | Reach for it when | Showcase |
|---|---|---|
| `general/pr-review-light` | an open PR needs an advisory second read before the operator looks | fan-out over a string list; run-dir scratch |
| `general/issue-triage` | a queue needs the standing rule applied while you sleep | the `{run.KEY}` seed contract, declared in the description |
| `general/test-first-feature-slice` | one behavior is worth a red-green-proof slice | build chain + independent verifier that re-runs, not re-reads |
| `general/fan-out-audit-census` | a tree needs a per-file audit with an honest tally | the 8 KB per-parent input cap by example: paths in item goals, schemas pin the `path` key |
| `general/report-and-verify` | a producer will drop a report later and you want zero tokens while waiting | machine `wait` gate: fixed `until_argv`, `every_s`/`timeout_s`, timeout = failure |
| `general/queue-executor` | a tracker/file queue has open items you want executed in parallel with receipts | resume-from-disk lanes, independent re-run verify, owner's done-contract closing |
| `general/decision-park` | one parked decision waits on the operator and you want a bounded, self-releasing operator atom with zero authoring | `hold_timeout` + a one-option `defer` default; the capture treats the answer as data (timer default != a result); the #475 hold-vs-wall law with its day cap pins the consumer to the hold ceiling |

The starters use your profile's default model. You do not need to configure
tiers. Use `library` with the graph name to check which `run_context` values
it needs before launching it.

Customize one, then share it back: run it, tune it, `save` it under the same
`general/` address to shadow it, and send the tuned graph to
`workflow submit` — the study inbox is how this set grows (issue #50).