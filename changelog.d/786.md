- fix(door): amend refuses an un-acked invalidation of committed receipts
  (est-orcj9.141). The amend door computed the {added, removed, changed,
  will_rerun} preview and then WROTE, reporting the lists only in the
  response — a whole-graph resubmission with reconstructed defs for already
  completed nodes silently invalidated committed done receipts (field
  incident: an append requeued two done nodes and the receipts survived only
  because the author stopped the run within 16 seconds). The preview now
  names the receipts the graph would destroy as
  `invalidate_committed:[{node,status}]` — visible through `dry_run`/`diff`
  before any submit — and a real write with a non-empty set refuses before
  graph.json, `amends.jsonl`, or `restart.request` (typed
  `amend_invalidate_needs_ack`), naming every receipt. Intentional reruns
  still work: `accept_invalidate:true` acks the whole set, or a node-id list
  must cover every id (the refusal names what a partial list missed).
  Append-only amends never trigger the guard, and `failed`/`skipped` records
  are never gated — it protects accepted work, not recovery; the acked apply
  echoes the set. Witnessed by tests/test_amend_invalidate_ack_orcj141.py:
  14 checks red at base e9f7b1b0, green at head — typed refusal with
  nothing-written byte pins, dry_run/diff naming, bool/list/partial-list
  acks, append-only pass, and the failed-record re-drive flowing free.
