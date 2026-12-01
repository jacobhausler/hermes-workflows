# FINDINGS — wp-w601 (W6.01 runner folds, v2.0.2 campaign)

- [LOW] Goal cites "PLAN.json wave W6" but no PLAN.json exists in the run dir
  (`workflow get/manifest` lists no PLAN.json input); the W6.01 definition only ever
  lives in the node prompt. An adjudicator cannot cite the plan it enforces.
- [LOW] tests/ship20-cj2-faults.py and -probes.py hard-code wf.py line numbers in
  docstrings (`_kill_registered_children @6662`, `_drain_stall @6187`); they drift on
  every edit to wf.py (this WP shifted both) and the files themselves are argparse
  harness helpers, not runnable as bare `python3 tests/<file>` suites (exit 2 usage
  error) — surprising in a tests/ dir whose convention (AGENTS.md) is
  "each prints its PASS/FAIL lines, exit 0 = green".
- [LOW] Duplication census beyond the WP's three named blocks (logged, NOT fixed —
  outside remit or already single-homed): the `ps`-fallback shape
  (`subprocess.run(["ps", ...], capture_output=True, text=True, timeout=2)`) still
  appears in _ppid_of, _proc_alive, _lane_kill_sweep/_subtree_of paths; the pgid-walk
  shape `Path(f"/proc/{p}/stat").read_text().split()[2]` now appears exactly twice
  (_proc_pgids_of_all and _proc_pids_by_pgid, byte-identical except the filter) and
  could share a `_proc_pgid_of(pid)`/filter split in a future pass.
- [LOW] `python3 scripts/make_public.py /tmp/mp-wp-w601` prints only the
  "OK: N files published (0 scrub hits)" summary; the per-file scrub report is silent
  unless hits exist — fine, noted only so the 0-hits line is recognized as the
  authoritative gate signal.
- [INFO] Baseline-before-fold on this exact set: 45/45 runnable suites rc=0 (the two
  cj2 harness helpers rc=2/1 from missing argv, pre-existing). See lane transcripts.
