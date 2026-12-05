- docs(door): name the on_skip default in the `workflow` tool description
  (est-orcj9.18, skipped-gate law doc half). The engine prunes on a false
  `when` — `get("on_skip", "prune")` on every skip path in wf.py — and
  references/grammar.md documents `A false predicate defaults to
  on_skip:"prune"`; the door's own graph-description line had been deleted
  after it was caught claiming the opposite, leaving the description silent
  so an author who never opens the reference cannot see the prune default.
  One sentence restored, converging the doc TO the engine (not the reverse):
  both estates' graph censuses (67/41/0 shelf and peer 17/25/0 + 15/22/0
  mirrors) show zero live graphs relying on the default, so direction costs
  nothing and honesty is free. tests/test_skill_docs.py now pins the
  description↔grammar↔engine parity line (RED at base). The run.done
  skip-ledger enforcement half of the adopted law is carved as a design
  child on the row so this PR stays doc-only.
