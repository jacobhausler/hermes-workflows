bump: minor
- perf(door): the run/preview answers collapse the resolved `{node: model}`
  table to ONE summarising row when every row is the seat-default row —
  `models: {"*": "(seat default)"}` instead of N identical rows (~26 B/node;
  measured on 25edf80c: 1,040 B of a 2,116 B run answer at 40 nodes, 10,400 B at 400).
  `*` can never collide with a node id (ids validate alnum-start
  `[A-Za-z0-9_.-]`), node membership stays recoverable from the same
  answer's grouped `routes` echo, and ANY differing node keeps the full
  per-node table verbatim. The resolved table behind the wire (route
  enforcement, billing, the committed graph) is untouched — a wire-only
  collapse at the two RUN answer sites (run, run dry_run), following the
  grouped-echo precedent (est-sy342.20). The amend/diff surfaces are
  deliberately NOT folded: est-sy342.51 (#840) already scales the default
  preview with the amendment (touched nodes only) and `detail:"full"` is
  the no-compaction verb. Measured run answer: 10 nodes 1,096→859 B,
  40 nodes 2,116→1,099 B, 400 nodes 14,359→3,982 B. Witnessed by
  tests/test_models_collapse_agentbytes.py (RED on 25edf80c, 11/11 GREEN).
