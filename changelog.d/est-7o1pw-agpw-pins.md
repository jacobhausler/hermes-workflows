bump: patch

Adds tests/test_agent_goal_placeholder_warnings.py — direct behavioral pins
(R6) for `agent_goal_placeholder_warnings`, the non-fan-out goal lint that at
tip `21c21a16` had zero direct references under `tests/` and coverage only
end-to-end through the door (`tests/test_goal_placeholder_door_warn.py`). The
scan now answers for its own contract: one advisory `{node, field, msg}` row
per offending plain-agent goal (untyped nodes included, the implicit-agent
default) with the token run deduped in first-seen order, the engine handles
`{item}`/`{index}` flagged because `fanout=False` has no `fmt_goal` pass in
front of the text, prose braces and the `{run.KEY}` binder surface kept
silent, fan-out and non-spawning nodes skipped, graph-object and node-list
inputs agreeing, and a never-raises tolerance over non-list, non-dict and
non-str-goal inputs. Stdlib-only, serial, auto-discovered by the suite; zero
production lines touched (est-7o1pw).
Tests: tests/test_agent_goal_placeholder_warnings.py (12 checks, exit 0).
