bump: patch
- fix(wake): the ledger trio names its codec — `wake.jsonl` appends, `events.jsonl` raw
  reads, and the `notice_drop.json`/`notice_route.json` marker writes now pass
  `encoding="utf-8"` explicitly, and `jload` decodes UTF-8 instead of the locale
  (est-7hp3f). The wake ledger is written with `ensure_ascii=False`, so under
  `LC_ALL=C PYTHONUTF8=0 PYTHONCOERCECLOCALE=0` an em-dash in the wake text raised
  UnicodeEncodeError inside `_wake_append`: #824's guard keeps the delivery
  DISPOSITION honest, but the evidence row itself was silently lost (record-failed,
  no delivery proof). Read side, the same file either fail-opened to zero rows (a
  lying `_wake_ledger_read` / `_wake_rev` / crash_gen scan — the run looks never-
  nudged) or mojibaked under `errors="replace"`. Probe: `test_locale_ledger_est7hp3f`
  drives every ledger seam under the C-locale env and the UTF-8 env; RED at base on
  both locales, GREEN on both after.
