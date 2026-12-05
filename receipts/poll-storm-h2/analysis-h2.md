# h2 elimination — pre-fix (f695151e) cue-on vs cue-off at widths 8/20 (+w1 control)

Tree: git archive f695151e -> probe.1/prefix (pre-fix, no _shared_poll).
Harness: probe.1/measure_h2.py (leg-B rig from tests/test_poll_storm_bound_40zxg17.py,
fixture 12k seed rows = 15.5 MB state.db, aligned 4 s all-cooking window, probe
sitecustomize = repro/probe; cue-off = node max_turns removed). All 6 legs exited
runner rc=0 reason=done. Instrumentation lives OUTSIDE the repo (repo untouched).

Leg JSON verbatim (results-h2.jsonl):
{"leg": "w8:cue", "width": 8, "cue": "on", "children_spawned": 8, "spawn_burst_s": 0.8, "runner_pid": 1540572, "window_s": 4.001, "syscr_per_s": 24450.7, "rchar_MB_per_s": 61.09, "cpu_pct_1core": 106.5, "state.db_opens_per_s": 7.2, "procwalk_events_per_s": 54.2, "proc_stat_reads_per_s_est": 4831.3, "events_window_runner": {"procstat": 19328, "procwalk": 217, "sqlite": 29}, "procwalk_all_pids_per_s": 54.2, "runner_exit": 0, "runner_exit_reason": "done"}
{"leg": "w8:cueoff", "width": 8, "cue": "off", "children_spawned": 8, "spawn_burst_s": 0.8, "runner_pid": 1545303, "window_s": 4.001, "syscr_per_s": 10038.9, "rchar_MB_per_s": 1.52, "cpu_pct_1core": 101.7, "state.db_opens_per_s": 0.0, "procwalk_events_per_s": 53.0, "proc_stat_reads_per_s_est": 4879.0, "events_window_runner": {"procstat": 19520, "procwalk": 212}, "procwalk_all_pids_per_s": 53.0, "runner_exit": 0, "runner_exit_reason": "done"}
{"leg": "w20:cue", "width": 20, "cue": "on", "children_spawned": 20, "spawn_burst_s": 1.11, "runner_pid": 1549472, "window_s": 4.001, "syscr_per_s": 39299.0, "rchar_MB_per_s": 123.61, "cpu_pct_1core": 210.7, "state.db_opens_per_s": 15.0, "procwalk_events_per_s": 55.5, "proc_stat_reads_per_s_est": 4894.7, "events_window_runner": {"procstat": 19584, "procwalk": 222, "sqlite": 60}, "procwalk_all_pids_per_s": 55.5, "runner_exit": 0, "runner_exit_reason": "done"}
{"leg": "w20:cueoff", "width": 20, "cue": "off", "children_spawned": 20, "spawn_burst_s": 1.01, "runner_pid": 1555068, "window_s": 4.001, "syscr_per_s": 9533.1, "rchar_MB_per_s": 1.44, "cpu_pct_1core": 189.0, "state.db_opens_per_s": 0.0, "procwalk_events_per_s": 55.2, "proc_stat_reads_per_s_est": 4895.0, "events_window_runner": {"procstat": 19584, "procwalk": 221}, "procwalk_all_pids_per_s": 55.2, "runner_exit": 0, "runner_exit_reason": "done"}
{"leg": "w1:cue", "width": 1, "cue": "on", "children_spawned": 1, "spawn_burst_s": 0.6, "runner_pid": 1559337, "window_s": 4.001, "syscr_per_s": 3187.7, "rchar_MB_per_s": 8.4, "cpu_pct_1core": 8.0, "state.db_opens_per_s": 1.0, "procwalk_events_per_s": 7.0, "proc_stat_reads_per_s_est": 447.9, "events_window_runner": {"sqlite": 4, "procwalk": 28, "procstat": 1792}, "procwalk_all_pids_per_s": 7.0, "runner_exit": 0, "runner_exit_reason": "done"}
{"leg": "w1:cueoff", "width": 1, "cue": "off", "children_spawned": 1, "spawn_burst_s": 0.65, "runner_pid": 1561017, "window_s": 4.001, "syscr_per_s": 1190.8, "rchar_MB_per_s": 0.18, "cpu_pct_1core": 6.0, "state.db_opens_per_s": 0.0, "procwalk_events_per_s": 6.7, "proc_stat_reads_per_s_est": 479.9, "events_window_runner": {"procwalk": 27, "procstat": 1920}, "procwalk_all_pids_per_s": 6.7, "runner_exit": 0, "runner_exit_reason": "done"}

Derived attribution (same fixture, same session, legs back-to-back):
- procwalk IDENTICAL cue-on/off: w8 54.2 vs 53.0 (d=2.2%), w20 55.5 vs 55.2 (d=0.5%). Walks do not read the cue guard. CONFIRMED.
- walk rate: w1 7.0 ev/s (3.5 snaps/s), w8 ~53.6 ev/s = 26.8 snaps/s = 3.3 snaps/s/item (~4/item claim holds at w8), w20 55.4 ev/s = 27.7 snaps/s = 1.39 snaps/s/item -> width-SCALING SATURATES at ~27 snaps/s runner-wide (GIL-bound: procstat reads pinned at ~4,880/s at both w8 and w20).
- syscr: cue-off collapses w8 24,451 -> 10,039 (-59%), w20 39,299 -> 9,533 (-76%). Walk-leg syscr = cueoff - w1cueoff baseline = +8,848/s (w8), +8,342/s (w20) -> 36% / 21% of the storm. Cue-leg syscr = cueon-cueoff = +14,412/s (w8), +29,766/s (w20) -> 59% / 76%. cue-off syscr w20/w8 ratio = 0.95 (flat); cue-on ratio = 1.61 (this host; field ref 2.25).
- rchar: cue-off 1.52 / 1.44 MB/s vs cue-on 61.09 / 123.61 MB/s -> walks carry <=2.5% of rchar; the claim's 50->137 MB/s width slope is the sqlite fold signature (~2,000 pread4k per fold x opens 7.2->15.0/s), not the walks.
- CPU: cue-off retains 101.7/106.5 = 95.5% (w8) and 189.0/210.7 = 89.7% (w20) of CPU -> CPU IS walk-dominated (this half of the claim holds).

Verdict rule from the split: "killing the cue alone must NOT bring syscr near the
bound" -> it did: 10,039/s (w8) and 9,533/s (w20) are BELOW the 15,000/s B2 bound at
both widths and width-FLAT, while the walks stayed pinned identical. The width-
proportional read-storm (syscr 18,523->41,650; rchar 50->137 MB/s) is carried by the
cue fold leg (h1's territory); the tree-watch leg is a real but secondary ~8-9k syscr/s
saturating contributor and the dominant CPU driver only. h2 as written ("dominant
read-syscall/CPU driver ... explaining syscr 2,419->18,523->41,650 ... with rchar
50->137 MB/s") is refuted on the syscr/rchar dominance prong: ELIMINATED.
