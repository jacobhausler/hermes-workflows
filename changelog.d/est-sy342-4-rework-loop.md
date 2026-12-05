- feat(engine): `rework` runs as an in-run bounded loop — the #459 G3 spike's
  launch refusal is replaced by the scheduler hook (est-sy342.4).
  A `verdict:"hold"` on the carrier's committed output re-drives the named
  ANCESTOR agent with the review's committed output injected verbatim as
  engine-authored steering (the fixer's `must_fix` is whatever the review
  schema carried), then re-runs the review — ONE run, no amendment, no
  hand-authored successors. Loop state is one durable face per carrier
  (`nodes/<carrier>.rework.json`), re-derived from committed bytes at every
  scheduler pass (record-hash generation anchor; a definition move re-drives
  the loop's nodes and restarts the face — the efp law extended, not
  bypassed). While a round is open every commit inside the target's cone is
  provisional: the freeze releases nothing downstream; settle UNLINKS the
  cone's stale records so the whole downstream chain re-drives against the
  loop's final outputs. The loop settles `approved` when a re-review stops
  holding, or `exhausted` — the BOUNDED STOP — when a HOLD stands at
  `max_iters` ([1, 8], default 1): the standing-HOLD record closes the run
  done, the durable `rework_exhausted` stamp prevents reopening, and a
  downstream `when: out.review.verdict == "hold"` still branches. A failed
  fix or re-review aborts the loop (`node.rework_aborted`) and the ordinary
  failure law owns the run. The door's validator law got the matching teeth:
  carrier and target must be solo AGENT nodes, `to` must name an ANCESTOR of
  the carrier (the loop-back edge runs upstream, so the re-drive chain is
  target-then-carrier in dependency order), and neither end may fan out.
  Events `node.rework_open|rework_round|rework_settled|rework_exhausted`
  narrate each transition. Grammar and the death table updated; door-leg pins
  flipped in tests/test_rework_accept_459.py, executable end-to-end
  acceptance (five legs incl. bounded stop, crash-abort, cone freeze +
  re-drive) in tests/test_rework_loop_459.py.
