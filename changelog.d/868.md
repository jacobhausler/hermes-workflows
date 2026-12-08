- A redriven run now recovers a gate that had timed out, and the timeout says why. The door's
  re-park anchor (bd_2026-11-13-oaro) exists so a still-LIVE park stays honest — a pump pass or a
  restarted runner must never buy a fresh window — but the parked mirror was consulted
  unconditionally, so re-entry over a park the timeout arm had already ENDED inherited an expired
  wall: every redrive re-committed `gate.wait_timeout` in the same second with zero probes and no
  `gate.parked`, and the fresh empty probe face overwrote the only stderr tail the node record
  held. Four research rooms on 2026-12-06 died that way and stayed unredrivable until the gate was
  edited. The mirror's own `state: "timeout"` stamp now marks an ended park (its watchdog clock
  too), so re-entry starts a fresh window, takes `attempt` back to 0, logs `gate.parked` as for any
  first park, and probes again; re-entry over a live park keeps today's behaviour to the byte. A
  check gate that dies on its wall now names its probe's complaint in the operator's face: the
  node error ends with the last probe's exit code and ONE bounded line of its stderr (the last
  non-empty line, control characters folded, 160 characters max), so status's `failed_nodes` row
  reads `wait: timed out after 12s (check, attempt 3); last probe exit 1: seeded-research phase
  failed: NotFoundError provider=research-fast`. A gate that ran no probe and a timer (`wait_s`)
  gate keep today's text; the `gate.wait_timeout` event stays a small counter row, because the
  event read model tails `events.jsonl` at 64 KiB and a fat tail there evicts lifecycle history.
  (est-sy342.62, est-sy342.63)