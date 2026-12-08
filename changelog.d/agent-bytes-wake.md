bump: minor
- feat(wake): the three terminal wakes (`run.done`/`run.partial`/`run.failed`)
  carry one runner-computed inert `digest` pointer in the #501/est-mnd
  position — counts by node disposition over the current graph (the ONE
  validity rule `node_rec`: stale or absent records read pending, never as
  facts) plus the failed/partial node ids with their `error_class` — so a
  woken agent can report or triage WITHOUT the follow-up `status` call the
  bare wake forced (an 18.8 KB status on 40 nodes, a whole extra turn on the
  most common journey). Bounded whatever the graph size: ≤5 listed entries,
  `failed_more` keeps the total exact, the serialised digest under 640 B;
  unresolvable graph => field absent, never fabricated. `run_dir` now rides
  `run.partial` too (its body points at the budget ledger under the run
  dir). Template bodies stay verbatim (the table is still the only prose
  author); identity/dedupe/ledger-row semantics untouched — the digest is
  computed AFTER the discriminant. Measured wake text (lane harness, 40-node
  fixture): run.done 576→608 B, run.failed 884→1,047 B, keyed run.partial
  382→541 B — all three still under 1.1 KB; the follow-up status they no longer
  force is 6.1 KB on the same 40-node fixture after #842's clocks_template
  fold (18.8 KB before it). Review pass (M1/M2): the counts ride the read
  model's OWN derivation through its shared helpers (`workflow_nodes`,
  `node_rec`, `prune_states`, graph from disk) so the digest never
  disagrees with `status` for the same final state — an `on_exit` agent is
  never verdict math and pruned-but-uncommitted nodes read skipped on both
  sides — and the digest is computed ONCE PER WAKE INSTANCE (memo on the
  instance identity), not once per retry-ladder attempt. The run.partial
  render pin in
  tests/test_wake_payload_pointers_501.py is a sanctioned delta (same
  accommodation E13 made for gate.held); contract witnessed by
  tests/test_wake_digest_agentbytes.py (RED on 25edf80c, 17/17 GREEN). Note:
  the UNKEYED finalize run.partial shape is identity-skipped on 25edf80c and
  here alike (pre-existing, reported not fixed).
