# Timing review PR #142 (est-kd6xb) — NOTES

Started 2026-12-23 09:32Z. Cutoff 10:18Z. DONE 09:50Z.
Shelf check: library has generic PR graphs (pr-review-xbot, pr-brief, swarm-post-review), nothing for
timing-test exact-head review; single review run, no graph needed.

## Settled
- Forge PR 142 head cebfaf05209b320522abc4ac6d2df349166fb7e5, base db0c84666f221f02c4ee950c05bb981cc15047c0 (main), draft=true.
- Hosted CI at cebfaf05: 20/20 success (gates, 16 shards, plugin-contract, preflight, diagram-check).
- Diff: 5 test files + changelog.d/142.md (bump: patch), +71/-17. No engine code touched.
- Baseline at head (focused, WF_RUNS_ROOT=mktemp, cleaned env): all five files green
  (r19 5s, c1 31s, poll 21s, wallkill 41s, sched 121s — 123/123 checks).
- shelf_isolation_71 PASS; changelog_assemble check PASS (5 fragments, order 134,138,139,140,142).

## Per-leg proofs (var/<name> detached worktrees at cebfaf05; logs in evidence/)
1. R19 terminal handoff: mutant (wf.py consume_markers ignores restart.request) -> rc=1, 4 FAILs
   (restart marker consumed, amended node ran once, run.done exactly once, runner exited done).
   Stall (+2 s before door.act_amend) -> rc=0 ALL PASS (7).
2. C1 defaults extend-not-kill: mutant (extra_s ratio 0.5->0.25) -> rc=1 FAIL node.extended extra_s.
   Stall (+2 s fake child startup on c1-extend and c1-noextend legs) -> rc=0 ALL PASS.
3. Poll storm C4: mutant (wf.py _cue_fold_due never publishes) -> rc=1 FAIL C4 (also A2/A8/A9/C2).
   Stall (+2 s sleep after writer.rollback(), before re-stamp) -> rc=0 FAILS 0.
4. Wallkill R3: mutant (wf.py _owner_turn_gate deadline=t0, no proof window) -> rc=1 FAIL R3
   waited_s 0.0 (plus R10/R11/R12).
   Stall (+2 s in R3 driver after _bounded_retry) -> rc=0 est-sy342.5 all rows green.
5. Sched legK: mutant (wf.py _rework_pass skip-settle arm disabled) -> rc=1 FAIL legK
   (graph stuck, T skipped, report pending, 185 reads) + legP/Q/R.
   Stall (+2 s in _rework_settle only for face_stuck_57 run) -> rc=0 123/123 checks passed.

## Verdict
PASS. Forge review posted at cebfaf05 with commit_id (MERGE first word). Not merged.
Leftover (from build, unchanged here, pre-existing engine race): terminal-handoff fence/respawn race
can emit duplicate run.resumed/run.done when a slow door spawn overlaps the fence; fix belongs in
wf.py/__init__.py (touched by #141), reported, not changed.

## Posted
Forge review 539 at cebfaf05209b320522abc4ac6d2df349166fb7e5: state COMMENT, commit_id matches head,
stale false, first word MERGE. PR left open/draft, not merged. Branch review/timing-142 pushed to forge.
