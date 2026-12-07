bump: patch
- fix(amend): the applied-amend reply OBSERVES the hot reload it causes (est-sy342.50).
  The runner consumes `restart.request` at its scheduler pass head and logs
  `graph.reloaded` — measured ≤1 s after `graph.amended`, six of six amends on one
  live run — yet every reply answered "live-runner consume NOT observed inside the
  handoff window": the door's only observation was a runner DEATH watch, and a hot
  reload never kills the runner. The door now watches events.jsonl for a
  `graph.reloaded` line at or after its own `graph.amended` (file-order offset — a
  same-second reload counts, a prior cycle's line cannot be credited), bounded by
  one scheduler tick plus margin (`WORKFLOW_AMEND_RELOAD_WAIT_S` retimes it), and
  answers OBSERVED carrying the event's own timestamp; the honest not-observed copy
  stays exactly for the leg where the bound really passed. Tests:
  `test_amend_reload_observed_sy34250` (live fake runner + paused-runner leg).
- fix(amend): the default amend/diff preview stays small (est-sy342.51). A 3-node
  append printed ~60 KB: the unified `graph_diff` quoted each added node's baked
  `defaults.context` once per node and the routes table echoed every unchanged
  sibling in the graph. The default reply now carries the lists plus
  `changed_fields` — per changed node, the changed FIELD names with value sizes, no
  text — and models/routes rows for changed or added nodes ONLY; `detail:"full"`
  returns the payload as it was (unified diff + every-node tables). Acceptance
  pinned: a graph with a 5 KB `defaults.context` and one appended node previews
  under 4 KB without ever repeating the defaults text
  (`test_amend_preview_compact_sy34251`).
