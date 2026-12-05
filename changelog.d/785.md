- fix(door): a non-fanout agent goal with a literal `{placeholder}` now gets a
  door WARNING (est-orcj9.44). The warn-only `_dangling_placeholders` scan had
  exactly one runtime caller — the fan-out goal render loop — so a plain agent
  goal carrying `{item}` or `{name}` passed the door silently and rode into a
  live prompt (witnessed by run 20261016-113029-ra-pr-light, V16). The scan
  moved to `wfcommon` (re-bound in `wf.py`, fan-out answers byte-identical) and
  the door calls it for non-fanout agent goals at validate and at run, after
  `run.*` binding substitution: advisory `{node, field:"goal", msg}` rows ride
  the existing `warnings`/`run_warnings` channel and NEVER refuse — intentional
  literal braces stay legal and the row names them. Fan-out keeps its per-item
  `item.goal_dangling` spawn event as the only fan-out channel; prose braces
  like `{ok, findings}` and bound `{run.KEY}` refs stay silent. Witnessed by
  tests/test_goal_placeholder_door_warn.py (red at base e9f7b1b0, green at the
  PR head).
