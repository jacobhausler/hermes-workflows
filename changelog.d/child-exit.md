bump: patch
- perf(wf): the runner notices a finished child in the KERNEL, not after a
  fixed 0.1 s sleep (child-exit lane, wfperf speed campaign). run_child's
  watch loop polled with `proc.poll()` + `time.sleep(0.1)`, so every node
  and every fan-out item paid up to 100 ms of pure waiting between the
  child's exit and its commit — bench-harness medians on the measurement
  host: child-exit→committed 124 ms (chain10, zero child delay), 147 ms
  (mixed40 d=0), 150 ms (single d=0), and a 10-node chain at zero child
  delay ran 1.74 s total where the work itself is instant. The loop now
  blocks in the kernel on the child's EXIT, bounded by the SAME 0.1 s: a
  pidfd on Linux, a kqueue EVFILT_PROC/NOTE_EXIT registration on macOS/BSD,
  and the unchanged fixed sleep wherever neither exists or the process
  object is a test stand-in. The wait only OBSERVES the exit — Popen stays
  the ONE reap owner (the adopted-zombie law: waitpid'ing a Popen child out
  from under its polling thread reports returncode 0, a false green), the
  status is never lost or doubled, a concurrent poll() from the fan-out
  cancel scan still works, and a kill by the stop watcher, the lane sweep,
  the quorum cancel or an external SIGKILL wakes the wait exactly like an
  ordinary exit. Every periodic duty the loop services (tree watch,
  heartbeat, ceiling sample, budget cue, silence law, deadline) keeps its
  cadence and order; no new threads, settings or dependencies. Measured
  after (same harness, 5 reps): child-exit→committed 3 ms (chain10 d=0),
  4 ms (mixed40 d=0), 31 ms (single d=0); total wall 0.43 s (chain10 d=0),
  1.46 s (mixed40 d=0), 0.21 s (single d=0); runner CPU flat or lower
  everywhere (chain10 d=0: 0.27→0.20 s). Equivalence: 54/54 masked
  artifact comparisons equal (node records, per-node event groups, ledger
  groups, exit reasons) across the five bench graphs at delays 0 and
  200 ms, plus stop-kill, deadline, non-zero-exit and external-SIGKILL
  scenario runs. Witnessed by tests/test_child_exit_prompt.py (fails on
  the base tree, passes here).