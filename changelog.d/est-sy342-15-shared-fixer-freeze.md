- fix(engine): the shared-fixer mutual freeze inherited from the #790/#795
  rework rounds is fixed and the bounded-overlap leg is now deterministic.
  An open round froze every non-target, non-chain node in the target's
  after-cone — including a SIBLING CARRIER: on one shared fixer, carrier A's
  face branch flipped carrier B's just-committed re-review verdict to
  `running` so B's loop could never settle, while B's face branch flipped A's
  restored `pending` re-drive to `running` so A could never re-launch. The
  last branch of the pass always won and the run closed `graph stuck` —
  observed at every overlap ordering on main and at the #795 head, and the
  source of the CI flake on `tests/test_rework_bounded_790.py` leg A. The
  freeze now honors MF1's settle law on the state axis: a node that declares
  its own `rework` is exempt (its own face branch owns its pass state inside
  the same pass), one predicate, no new knob. `tests/test_rework_bounded_790.py`
  leg A no longer races wall-clock child timing: the second landing carrier's
  first child blocks at the `run_child` seam until the first carrier's face is
  durably open (the window that used to mutual-freeze is entered on every
  machine), and a second run swaps the node declaration order so both face
  branch orders are pinned. Red at base 33/41 with both overlap runs wedged;
  green 41/41 with the fix, repeatably.
