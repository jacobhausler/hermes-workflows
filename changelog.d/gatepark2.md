- A redriven run now recovers a gate that the park watchdog had settled, not just one that
  timed out (est-sy342.83). The ended-park refusal added for the timeout stamp (est-sy342.62)
  read only `state: "timeout"`, so a check park ended by `gate.watchdog_settled` left an
  efp-valid, state-less mirror: the next same-fingerprint redrive inherited the dead park's
  elapsed window AND its elapsed watchdog clock, and the entry tick settled the fresh park
  failed before its first probe — the same no-dispatch no-op the timeout stamp had closed,
  through the watchdog door. The settlement now stamps its own ended state,
  `state: "watchdog_settled"`, on the one park mirror already stored (no duplicate record, no
  new reply field, knob or event), and the anchor and watchdog-clock guards refuse every
  ended stamp alike. A redrive after a watchdog settlement therefore starts a fresh park
  window exactly like a redrive after a timeout: new window, attempt back to 0, fresh
  watchdog clock, one `gate.parked` row, probe dispatched before any settle. Live re-entry of
  a still-open park keeps its exact window and logs no duplicate park, unchanged. The
  #868-review follow-up also hardens the witnesses (est-sy342.84, tests only): legs 4/E of the
  repark file now decode the public status answer itself and pin that `failed_nodes[].error`
  carries the same bounded sanitized stderr line and the same window's exit code as the node
  record — mutation-proved by suppressing the field at the reply seam, which reddens exactly
  the new assertions.
