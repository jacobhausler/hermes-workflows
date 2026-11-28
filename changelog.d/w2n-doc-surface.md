- Doc-surface corrections (gauntlet-2 w2N-11/12/13): the examples/ first-run quickstart now teaches the REAL verb surface —
  `workflow{action:"start"}` / `workflow{action:"status"}` — instead of a `workflows start|status` CLI the pack never shipped
  (the shipped pin resolves step verbs against the door's ACTIONS table, not literal prose); the frozen-route flag-strip docs
  state the drop as UNCONDITIONAL (since #709) and no shipped doc teaches the retired env/marker arms as live anymore (the
  arms are dead, a leftover marker file is inert — delete on sight); and launch_runs_root's "legacy" docstring is retired
  honestly: on a shared host it is the PRIMARY estate root — the shared library shelf, the lane registry and the default
  seat's current runs live there and every profile-scoped seat reaches them through the dual-read paths, now pinned by a
  shipped test so a future dead-code deletion cannot strand the shelf.
