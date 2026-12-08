bump: patch
- perf(wake): one notify() parses events.jsonl ONCE, and the fan-out straggler
  wake fires AT the grace-floor crossing instead of up to one poll late. The
  durable amendment generation (rev) had two consumers inside a single notify()
  — _wake_identity (the rN suffix of the transition discriminant) and
  _wake_subject_fields (the rev field of the persisted trio row) — and each ran
  its own FULL read of the ledger. The value is a whole-file count of
  graph.amended lines (an amended line can sit anywhere, so no bounded tail can
  prove it); notify() now reads it once and hands the parsed value to both. The
  fan-out straggler watchdog slept a FIXED poll_s between evaluations, so a
  crossing (verdict trips the instant oldest_open_age > floor_s, a pure function
  of time and cohort) could sit up to poll_s unnoticed — production default
  grace 180 > poll 30, the fat-tail census shape. It now waits until the
  computed crossing, min over launched open items of max(t0, launch) + floor_s,
  capped at poll_s so a clock problem can never strand the thread longer than
  the poll it replaces; post-fire cadence, the once-per-wave latch, the coalescer
  window and every ledger row stay exactly as the base writes them. Measured:
  notify() events.jsonl reads 2 -> 1 (run.failed 3 -> 2, the remainder being the
  funnel's own out-of-scope read); at 20,000 ledger lines median 28.1ms -> 14.3ms;
  straggler wake lateness (oldest_open_age_s - floor_s) on a grace-10/poll-8
  fat-tail fan-out 5.80s (base, fires at the t=16 poll) -> ~0.2s (branch, fires
  at the crossing). Rows byte-identical across a 18-case x 3-ledger-size
  differential (gate.held / node.action_required / run.done / fanout.stragglers /
  unmapped / run.failed at 10, 2,000 and 20,000 lines). Witnessed by
  tests/test_wake_single_events_read.py and
  tests/test_straggler_fires_at_crossing.py (both RED at base).
