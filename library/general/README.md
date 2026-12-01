# `general/` — the packaged starter set

Seven scrubbed, estate-neutral graphs that ship with the plugin. The door
resolves `from: general/<name>` against them whenever your private library
(``<runs_root>/library/general/``) misses, so a fresh install can run a real
DAG without authoring anything first. Precedence at a `general/<name>`
address is **your runs-root library first, this packaged set last** — the
legacy launch-root library shadows only bare, un-prefixed names (`_lib_read`
checks packaged for the `general/` prefix, legacy for the bare form): shelve
a tuned copy under the same address (`workflow save name=general/<name>`) and
your copy shadows the packaged one; the packaged files are never written by
the door.

| Address | Reach for it when | Showcase |
|---|---|---|
| `general/pr-review-light` | an open PR needs an advisory second read before a human looks | fan-out over a string list; run-dir scratch |
| `general/issue-triage` | a queue needs the standing rule applied while you sleep | the `{run.KEY}` seed contract, declared in the description |
| `general/test-first-feature-slice` | one behavior is worth a red-green-proof slice | build chain + independent verifier that re-runs, not re-reads |
| `general/fan-out-audit-census` | a tree needs a per-file audit with an honest tally | the 8 KB per-parent input cap by example: paths in item goals, schemas pin the `path` key |
| `general/report-and-verify` | a producer will drop a report later and you want zero tokens while waiting | machine `wait` gate: fixed `until_argv`, `every_s`/`timeout_s`, timeout = failure |
| `general/queue-executor` | a tracker/file queue has open items you want executed in parallel with receipts, not vibes | resume-from-disk lanes, independent re-run verify, owner's done-contract closing |
| `general/decision-park` | one parked decision waits on a human and you want a bounded, self-releasing human atom with zero authoring | `hold_timeout` + a one-option `defer` default; the capture treats the answer as data (timer default != a result); the #475 hold-vs-wall law with its day cap pins the consumer to the hold ceiling |

All seven route every agent through model **tiers** — no graph names a
vendor model. Configure at least `worker` and `manager` in the plugin
settings (see the README two levels up), e.g.:

```yaml
plugins:
  entries:
    hermes-workflows:
      settings:
        models:
          worker: seat-fast      # placeholders: your own alias or model id
          manager: seat-strong
```

Customize one, then share it back: run it, tune it, `save` it under the same
`general/` address to shadow it, and send the tuned graph to
`workflow submit` — the study inbox is how this set grows (issue #50).
