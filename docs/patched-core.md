# Patched core: typed turn-cap deaths (optional)

> **Delete this file when a stock hermes release writes `turn_exit_reason`
> natively.** (Upstream PR #121041 closed UNMERGED 2026-10-19 — the patch
> remains the only typed channel; re-file or adopt upstream if that changes.)
> After such a release, stock hermes writes the field natively, the patch is a
> no-op, and the two install branches below collapse into one.

**Stock hermes? Skip this file entirely.** The plugin works on a stock install and
degrades honestly: without the patch, a node that dies on its turn cap is recorded
with `error_class=unknown` (partial output and child log are still preserved). It
never crashes, never misbehaves — one event field just stays untyped. Applying the
patch is an operator choice; the plugin never patches your core by itself.

## What the patch adds

Workflow children are spawned as `hermes chat --query-file … --oneshot -Q
--source workflow` (turn caps enforced runner-side) and report through the
quiet turn report (`HERMES_QUIET_TURN_REPORT_FILE`). Stock hermes
writes `{pid, exit_code, error, reply}` there — enough to know a child died, not
*how*. The CLI's machine-readable turn outcome (`turn_exit_reason`) is exported only
by the `-z` usage-file path, which this spawn contract does not use.

The patch threads the loop's typed outcome into the quiet report as
`turn_exit_reason` (e.g. `max_iterations_reached(60/60)`), touching
`hermes_cli/quiet_single_query.py`, `hermes_cli/cli_single_query.py`, and
`tests/hermes_cli/test_quiet_single_query.py`. A writer that never heard of the
field still produces a valid record; a failed turn still exits 1 — the field is
additive.

## What the plugin gains

`_typed_error_class()` in `wf.py` reads the child's turn report and returns
`("cap_exhausted", reason)` **only** when `turn_exit_reason` is the loop's own
budget-depletion stamp. With the patch: `node.failed` carries typed
`error_class="cap_exhausted"` plus the reason, and the retry gate stops treating a
budget death as maybe-transient. Without it: the field is absent, the function
returns honest nothing, and the death keeps the prose-free `unknown` class.
Nothing on stdout can prove a turn-cap death — the runner will not grep prose for
it, which is exactly why the typed channel matters.

## The patch

Same content as the nightly carry `carried/core-turn-report.patch`
(base commit `fcd6e78`, 2026-09-24):

- sha256: `0d7108260af3775def898829b230d7c2ca3fff554be432c5635d1cb9642ca8b3`

Check your copy before applying:

```sh
sha256sum core-turn-report.patch   # macOS: shasum -a 256
```

## Apply (source install only)

From the root of a hermes **source** checkout (a `pip install -e` / built-from-source
install — a packaged binary has nothing to patch):

```sh
# from the build-source root, with the patch file beside you
git apply core-turn-report.patch
```

Run the patch's bundled tests (expect 7 passed; unpatched the same file is 3 failed):

```sh
python3 -m pytest tests/hermes_cli/test_quiet_single_query.py -q
```

## Verify

One-liner proving the patched writer/reader round-trips the typed reason:

```sh
python3 - <<'EOF'
import os, tempfile
from hermes_cli.quiet_single_query import write_turn_report, read_turn_report
p = os.path.join(tempfile.mkdtemp(), "turn.json")
write_turn_report(p, exit_code=1, error="boom", reply="",
                  turn_exit_reason="max_iterations_reached(60/60)")
assert read_turn_report(p, os.getpid())["turn_exit_reason"] == "max_iterations_reached(60/60)"
print("patched OK")
EOF
```

Or the grep check: `grep -c turn_exit_reason hermes_cli/quiet_single_query.py` → `>= 3`.

After patching, a workflow node that exhausts `max_turns` should arrive as
`node.failed` with `error_class="cap_exhausted"` on the next run — the read model's
`turn_report` tier note flips from `untyped` (the patch is absent) to `typed`
(the note carries the bare tier value; see AGENTS.md §2d).

The stock/patched boundary this file describes is enumerated and re-checked by
[docs/stock-seams.md](stock-seams.md) and `tests/test_stock_seams_compat.py`:
the probe keeps the stock record shape (four keys) as a documented fixture,
tolerates its absence on every path, and reports — never assumes — whether the
installed core is patched.
