- perf(wait): `wait` notices a finished run within a fraction of a second
  instead of at the next fixed 2 s poll, and a quiet long wait derives the
  read model exactly as often as the base loop did. The blocking loop was
  `run_state` + `time.sleep(2)`: a completed short run cost the waiting agent
  a measured median 1.96 s / worst 2.19 s of dead air after `runner_exit.json`
  landed, and every 2 s tick re-derived the whole read model inside the
  gateway (~17 ms + one lock-probe child, up to the 330 s self-yield). Each
  tick now costs ONE stat of the run's exit receipt — the runner's one
  terminal write per process (first verdict wins; a resumed runner unlinks
  it) — and a full derivation happens when the receipt moved (a finished run
  is noticed within the next sub-second tick at ANY point in the wait) or
  when the 2 s backstop, the base loop's own cadence, is due; so anything a
  stat cannot see (a silently dead runner releases its flock without writing
  a byte) is still caught within the base 2 s, and `events.jsonl` is
  deliberately NOT watched: a trigger on it would make the derivation rate
  track run chattiness. The decision block is byte-identical and still
  stands on ONE full `run_state` read (the A2 one-read law): the gate can
  only make that read happen sooner, never skip one the backstop owes, and
  never feeds a decision itself. Measured (n=5/scenario, real runner + fake
  child, base 25edf80c): completion notice median 1.52-2.02 s -> 0.27-0.41 s
  (worst 2.18 -> 0.48) across 0/300 ms/2.5 s children; wait wall 2.24 s ->
  0.98 s at 300 ms; full derivations per wait identical (4-5); timeout path
  unchanged (4.46 s wall, 5 derivations both sides); masked wait payloads
  identical across all four scenarios. Witnessed by
  tests/test_wait_receipt_gate.py (red at base: 1.86 s / 2.25 s; green at
  branch: 0.13 s / 0.63 s; quiet 8 s wait: 7 derivations <= the 9 bound).
