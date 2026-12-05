- fix(retry,door,create): `session_create_failed` is typed and TERMINAL; no
  create re-drive ships (est-sy342.2, est-orcj9.110; supersedes this
  fragment's #778 first cut and the #787 round-1 corrections). The class
  (typed by #758) arrives from the CLI's two-sided identity line
  `No session found matching '<key>' and a new titled session could not be
  created.` — a trailer that is CAUSE-BLIND: the core prints it to stderr
  after ANY `GatewayClientError` and swallows the real cause into its
  logger, so the quiet child's capture carries no same-attempt cause signal
  at all. The review census of the field run this work cites
  (20261205-115318-hw-w2-apply-rung20: 60 of 104 items lost to a create
  burst under launch load on live v2.3.1 — the gateway answering
  `session.create` slower than the CLI's 30 s RPC budget) attributed 0 of
  the 60 real captures, and an attributed MIXED capture — generic timeout
  lines beside an explicit permission denial — bought a retry and a convoy
  stamp for a permanent refusal. A timed-out reply also cannot be told from
  a committed create whose reply was lost (the gateway commits binding and
  title before returning, through the shielded writer), so a re-drive gated
  on a session-store lookup MISS mints a second title for a create that
  already landed — demonstrated: a SQLite row committed during the backoff
  produced two distinct child titles. All of #778's self-heal is therefore
  DELETED UNRELEASED: the attribution classifier, the fresh-skey rung and
  its `create_retry` run arg, the run-local spawn-pacing seam, and the
  door's create convoy special-case. The death commits at attempt 1 with
  the class kept verbatim and `unknown` cause; it reads `other` in the door
  ledger by the general wall-clock rule, so permanent denials and create
  storms alike can never arm estate-wide red from this class alone. Honest
  terminal beats a nominal self-heal. The shared `_park_wait` additionally
  bounds its elapsed on `time.monotonic()`: a 60 s wall-clock rollback made
  a 2 s park take 62 s on the wall-clock bound (round-2 probe) — no new
  timer, no new knob. Gateway create contention under launch burst is the
  real disease and stays core-side (#782). Pinned by
  `tests/test_session_create_terminal_scf.py` (real field capture, timeout
  pair, explicit refusal, mixed fixture, and committed-row shapes all
  terminal at ONE spawn with ONE titled key ever requested; door ledger
  `other` for both create shapes; deletion pins for the rung, classifier,
  and knob; monotonic-park and stop/quorum-interrupt units).
