- feat(gc): the ONE bounded `gc` verb — terminal run-dir reaping plus lane
  worktree disposition (est-orcj9.305, folds est-cjdo4's reap law). The run
  lifecycle had no terminal reap-or-commit step: `finalize()` commits verdicts
  and reaps nothing, `scripts/retention.py` carried the size-cap law with
  ZERO call sites in the runtime, and the field answer was hand-rolled estate
  cron — which timed out 2026-12-03 and went silent 2026-12-02 while husks
  piled up (gateway ~2.1G in 143 terminal dirs, one peer laptop face 84.5 GiB
  and growing, census est-cjdo4). `python3 wf.py gc` / door action `gc` now
  owns the whole pass, default DRY RUN (`apply:true` cuts, the
  dry-then-apply cycle the census demanded). Deletion is gated three ways:
  only dirs matching the run-id shape `^\d{8}-\d{6}-` (the landmine law —
  `library/`, dot-state, and dash-date residue survive unlimited passes),
  only dirs whose `runner_exit.json` is PRESENT (terminality by presence;
  the reason is recorded, never matched, folding the stopped/blocked class
  into terminal — the first census's recommendation), and only past a grace
  window anchored on the NEWEST package file, never the dir mtime. Before any
  cut the metadata set (graph/run/exit records, nodes/, logs/, transcripts —
  minus `work/` and `*.corpus/` subtrees and >8 MiB singletons) is tarred to
  `<runs_root>/gc-archive` and its sha256 sidecar VERIFIED BY RE-READ; a
  failed tar or mismatch skips the cut (fail-closed toward keeping bytes).
  Work dirs go past `grace_days` (default 2), whole dirs past `age_days`
  (default 14), payload shapes past the folded size cap (default 4 GiB,
  retention.py rule A); `.owner-held`/`OWNER_HELD` markers and `protect`
  names skip a dir whole (the folded pin law). The lane pass audits worktrees
  DECLARED in terminal graphs (`repo:` lanes) and prunes ONLY
  MERGED-and-clean LINKED worktrees via `git worktree remove` — dirty,
  unmerged, detached, and main checkouts are typed and reported, never
  touched; the payload is bounded at every scale (report/cut caps with
  explicit omitted counts). `scripts/retention.py` and its suite are deleted
  as superseded (net −471 script lines; the drill-scratch/cache classes were
  estate-vocabulary and never wired — banked for redeployment at the retire
  root); `references/operations.md` states the gc contract where the
  "deployment janitor" escape hatch used to point a finger at nobody. The CLI
  rides the SAME door pipeline as `redrive` (spec-load, `handle()`, no
  second validator, no invented defaults). Witnessed by
  tests/test_gc_verb_orcj305.py (red at base e9f7b1b0): fold, gate, grace,
  tar-verify, cap, protect, lane, idempotency, window-refusal, and CLI laws.
