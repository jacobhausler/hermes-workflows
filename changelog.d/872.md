- `wfcommon.config_lite_lookup` (the YAML-lite scalar scan behind
  `workflows.max_seats` and cron_bridge's tick schedule) is now pinned by a
  hermetic unit test, `tests/test_config_lite_lookup.py` (est-ckvki). The six
  pins: quoted scalars return bare for both quote forms; an inline ` #`
  comment is stripped before parse; an indent-0 line sets the section and
  only indent-2 keys are candidates; an empty scalar does not return, so the
  first non-empty match wins; a missing or unreadable `config.yaml` reads as
  `None` and never raises; blank lines and full-line comments are skipped
  without resetting the section. The test isolates `hermes_constants` in
  `sys.modules` and re-points `HERMES_HOME` into its own tmp tree, so it is
  green under CI's importable core and under the suite's forced
  `tests/.suite-home` alike.
