- perf(status): the `status`/`wait` read path derives each run file ONCE per
  call instead of several times. The read resolver takes the winner's `run_state`
  from the pick law's own view check (`wfcommon.find_run_state` — the same winner
  in every intact/torn/twin case, and a single-root resolution answers from a
  direct `(root/run_id)` probe instead of enumerating the whole runs root, which
  scaled linearly with the estate's thousands of run dirs); the graph the state
  publishes rides the exit-verdict check and the child-metrics fold
  (`runner_exit_read(graph=)`, `run_child_metrics(graph=, records=)` — the
  bd_2026-11-25-cj2 one-revision law, so a response can no longer ship a fold
  read from a different record era than its loop); every node record is read
  once into a response-level map instead of six times; `inbox.jsonl` is read
  AND parsed once per call instead of per node (an absent inbox is probed once
  per call by sentinel, not once per node); `events.jsonl` is read whole
  exactly once per call instead of twice (the double derivation is gone — the
  read stays the base strict whole-file read; a bounded tail was tried and
  dropped: it answered verdicts from byte shapes no writer emits); and
  `wait`'s terminal status rides the tick's own derivation instead of
  re-resolving. Measured on this host under concurrent lane load (median of
  7, 40-node finished run): 311 opens, 4,332 json parses, 2 lock-probe spawns
  and a runs-root scandir per status became 98 opens, 245 parses, 1 spawn and
  no enumeration — wall 40.8ms to 18.5ms; 400 nodes: 114.8ms to 42.6ms; an
  unknown id at a 3,000-dir root: 12.4ms to 0.04ms; wait on a finished run:
  86.9ms to 34.4ms with 5 derivations becoming 2. Payloads byte-identical
  across the differential corpus (finished / mid-flight / held / failed /
  fan-out / steered / twin / torn / 3,000-dir root, plus two corrupt-event
  fixtures: one line over the tail window and invalid UTF-8 before it).
  Witnessed by tests/test_status_read_once_wsr.py.