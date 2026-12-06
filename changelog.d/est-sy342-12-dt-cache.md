- fix(runner): the display-title capability probe now caches its UNKNOWN
  verdict (est-sy342.12, followup found in the round-two review of #789).
  `_cli_display_title_capable` cached into `meta["_dt_capable"]` and read it
  back with `meta.get(...) is None`, so a cached unknown was
  indistinguishable from never-probed and every labelled spawn under an
  unmeasurable CLI re-ran the bounded 30 s `chat --help` subprocess — the
  refusal was per-call, not once, contradicting the function's own comment.
  The cache now distinguishes unset from cached-unknown by key membership,
  so at most one probe runs per runner whatever the verdict, and unknown
  keeps failing closed (the caller still refuses the spawn). Tests:
  tests/test_s20_label_child.py gains legs I (dead probe: two labelled
  refusals share ONE `chat --help` invocation — red at base with
  `['probe', 'probe']`) and J (not-capable verdict caches identically).
