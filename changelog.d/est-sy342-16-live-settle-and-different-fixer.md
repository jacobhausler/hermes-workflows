- fix(engine): the #804 review's two HOLD items on the shared-fixer freeze
  exemption. (1) A settle no longer closes over a live sibling round: the
  settle-side and abort-unfreeze re-derives skip a carrier whose face is open
  (its on-disk commit is provisional round work, its pass state belongs to
  its own branch), and a quiescent scheduler pass emits no terminal verdict —
  neither `run.done` nor `graph stuck` — while any rework face is open; it
  pumps the round to its next durable transition instead (bounded at three
  terminal passes, so an un-advanceable face still falls through to the
  ordinary verdict). The incident: one carrier settling inside a sibling's
  commit/retire window read the sibling's provisional `done` as terminal and
  closed the run under its open face. (2) The freeze exemption is SAME-FIXER
  only: a carrier whose own `rework.to` names the open round's target is
  exempt, a carrier on a different target stays frozen — letting it re-drive
  mid-round committed approvals against superseded siblings. New legs
  `bnd_crosstarget` (version discipline: the frozen carrier certifies the
  fixer's FINAL version, pinned overlap, per-carrier round bounds) and
  `bnd_settlelive` (the settle-over-live-sibling race, entered by
  construction: the re-review child is pinned to land and retire inside the
  settling pass) in `tests/test_rework_bounded_790.py`; both red at
  50e99d74, green with the fix.
