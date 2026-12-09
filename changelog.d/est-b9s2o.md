bump: minor

#692 slice 3: the engine gains its batch launch as a door verb — `dispatch`
sits beside run/kill/steer/redrive and admits an `items` list through the
SAME admission path `run` uses (validation, params contract, route
enforcement, lane dedup under the lane flock, durability proof, detached
spawn): a consumed admission is an ordinary run in every read surface, and
the batch layer adds only template materialization and one bounded wait.
Each item materializes its run_context from `run_context_template`
(`{item}`/`{item.field}` placeholders; an impossible ask refuses THAT item
typed, never the batch) and answers one typed row —
`admitted` / `held` (`door-wait` vs `seat-wait` vs `dedup`, with the
incumbent) / `refused` — so pressure is data, never a doomed batch. By
default a red door parks ONCE inside the existing admission gate
(`_door_gate_wait`, bounded by `wait_s`, default 120 s, capped 600 s — its
own park/re-read/probe laws, never a second scheduler); `no_park:true` is
the fan-and-report shape for external schedulers. Per-item lane keys derive
as `<team>/dispatch-<graph-slug>-<sha12-of-item-key>` so a re-dispatch of
unfinished work dedupes to the incumbent; `lane_key_template` overrides and
the empty string opts out. Parked batches leave a one-day-TTL events dir
under `<runs_root>/dispatch/`, swept by every call. CLI:
`wf.py dispatch <spec.json>`.
