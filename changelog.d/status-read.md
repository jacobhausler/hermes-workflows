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
  once per call instead of once per node; a settled run's last-event scan reads
  a bounded tail of `events.jsonl` (the whole-file read stays where the live-run
  history scans run); and `wait`'s terminal status rides the tick's own
  derivation instead of re-resolving. Measured on this host under concurrent
  lane load (median of 7, 40-node finished run): 311 opens, 4,332 json
  parses, 2 lock-probe spawns and a runs-root scandir per status became 98
  opens, 245 parses, 1 spawn and no enumeration — wall 99.9ms to 41.2ms
  (39.5ms to 18.2ms measured on an idle host); 400 nodes: 277.8ms to 87.9ms;
  an unknown id at a 3,000-dir root: 26.2ms to 0.08ms; wait on a finished
  run: 198ms to 77.3ms with 5 derivations becoming 2. Payloads byte-identical
  across the differential corpus (finished / mid-flight / held / failed /
  fan-out / steered / twin / torn / 3,000-dir root). Witnessed by
  tests/test_status_read_once_wsr.py.