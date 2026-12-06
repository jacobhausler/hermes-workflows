- A fan item whose child dies `session_create_failed` now rides the node's
  transient retry ladder instead of dead-lettering the roster at attempt 1, and a
  fresh create failure is VISIBLE to the admission door. Field-proven 2026-12-06
  (live 2.3.1, runs 20261206-140624-gateway-gil-diet-r4 et al.): at a full gateway,
  titled creates fail in bursts that clear minutes later — 13 failed creates in 8
  minutes across three runs — every fan burned its queue one item per ~34 s at
  attempts=1, and `status seats:true` stayed green the whole storm because the
  ledger stamped create deaths `other`. This reverses #787's terminal contract on
  fresh evidence: the trailer death is STRUCTURAL zero tool calls, so a missing
  state.db row is the shape of the death, not replay risk (`_STRUCTURAL_ZERO_CLASSES`
  excuses the lookup miss for this class ONLY); positive billed-row evidence
  (api_calls > 0) still keeps the death terminal, `retry {"transient": 0}` still
  opts the author out, and #778's deleted rung/classifier/knob stay deleted — the
  re-drive is the EXISTING ladder. Every create death now stamps the door ledger
  `create_failed` (door signal: >=1 amber, >=3 red, convoy semantics unmoved,
  `door_view` gains `create_recent` additively) and sets the RUN's refill hold: the
  one gate point (`_door_gate_wait`, every spawn path) starts no new spawn of the
  run inside the backoff window — the instant fan refill that fed the burst is now
  paced by the same schedule the ladder uses. No new knob. Pinned by
  tests/test_fan_create_retry_scf34.py (red-on-main at 3c1a352d) and the reworked
  tests/test_session_create_terminal_scf.py; death-table and door docs updated.
