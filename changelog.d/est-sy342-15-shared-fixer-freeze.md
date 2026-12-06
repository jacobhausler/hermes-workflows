- fix(engine): an open rework round no longer freezes a SIBLING CARRIER that
  shares its fixer. On one shared fixer each carrier's face branch flipped the
  other's committed re-review (or restored `pending`) to `running`, so neither
  loop could settle and the run closed `graph stuck` — the source of the
  `tests/test_rework_bounded_790.py` leg A flake. The freeze now honors MF1's
  settle law on the state axis: a carrier whose own `rework.to` names the
  open round's target is exempt (its face branch owns its pass state inside
  the same pass); a carrier on a different target stays frozen. One predicate,
  no new knob. Leg A pins the overlap window at the `run_child` seam and runs
  both declaration orders, so the window is entered on every machine.
  (Corrected by the #804 followup: the exemption is same-fixer only, a
  settle never re-derives a sibling's live round, and the runner closes
  nothing over an open face.)
