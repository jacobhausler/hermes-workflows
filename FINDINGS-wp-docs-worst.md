# FINDINGS — wp-docs-worst (death-table.md + operations.md de-jargon)

- [med] WP plan named the target `docs/runtime/death-table.md`; the file lives at
  `references/death-table.md` and that path has never existed in git history — the
  mill row (or whoever coined it) cited a path no doc points at.
- [low] `docs/runtime/04-amendments.md` citations claim operations.md carries the
  `knobs_frozen` amend answer; operations.md never named the token (only grammar.md
  does). Fixed in-pass by naming it in the efp launch-frozen row.
- [low] references/operations.md restates the same laws twice: the top prose block
  and the Operator runbook (silent death, #152 door/runner skew, dead_letter
  anatomy, tooling-rotation repair, node_facts). De-dup in-pass (runbook keeps them).
- [low] operations.md line 27 (wake visibility) mentions the wake probe path +
  `delivered` tri-state twice in one paragraph ("records every attempt" appears
  two sentences apart) — an editor artifact the de-jargon pass merges.
- [low] De-jargon style trap for doc lanes: re-wrapping this file's paragraph
  monoliths to ~90 cols INFLATED the line count (76k chars -> +360 lines) until
  the prose was reflowed back to the file's own monolith style; the net-deletion
  metric counts lines, so match the file's wrapping style, don't "improve" it.
- [info] Intentional token drops (verified covered elsewhere): `_create_run` /
  `_input_graph` (internal symbols in `__init__.py`; the phantom-wake paragraph now
  states the behavior in prose), `Stopped waiting …` / `Unknown provider '<alias>'
  …` quoted markers (now carried by the death-table rows they classify), and the
  six external-pack file names in the adoption census (replaced by the three
  refusal reasons they proved).
- [low] `tests/test_packaging.py` refuses to pack ANY dirty tracked path, so a
  docs lane cannot prove the packaging seam green until its commit lands — run it
  post-commit, not pre-commit.

