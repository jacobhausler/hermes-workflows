#!/bin/sh
# AX authoring-cohort materializer — run once from any checkout of branch
# ship20/closecrew6/s20-ax-run-author (product repo). Copies the frozen
# artifacts to the fixed run root the baked graph paths expect, and prepares
# the ledger skeleton. Idempotent; never deletes an existing ledger.
set -eu
SRC="$(cd "$(dirname "$0")" && pwd)"
ROOT=/home/hermes/.hermes/work/ship20-estate-resume/ax-run-author
mkdir -p "$ROOT/ledger/receipts" "$ROOT/ledger/controls" \
         "$ROOT/ledger/live-legs" "$ROOT/ledger/transcripts" \
         "$ROOT/ledger/exits" "$ROOT/ledger/report" "$ROOT/ledger/seats"
for f in README.md trial.graph.json matrix.json authoring-plan.json \
         build_graph.py run_trial.py gatecheck.py launch.sh VALIDATE.json; do
  [ -f "$SRC/$f" ] && cp -f "$SRC/$f" "$ROOT/$f"
done
cp -rf "$SRC/cases" "$ROOT/"
cp -rf "$SRC/scoring" "$ROOT/"
# the machine-gate entrypoint must live under a stable install root
# (wfcommon.stable_argv_roots resolves HERMES_HOME/scripts or ~/.hermes/scripts);
# on the estate that is this literal path:
mkdir -p /home/hermes/.hermes/scripts
cp -f "$SRC/gatecheck.py" /home/hermes/.hermes/scripts/ax-run-author-gatecheck.py
chmod +x /home/hermes/.hermes/scripts/ax-run-author-gatecheck.py
# Re-point the baked root if SRC is elsewhere than ROOT (belt path rewrite):
grep -rl "/home/hermes/.hermes/work/ship20-estate-resume/ax-run-author" \
  "$ROOT" --include='*.json' --include='*.py' 2>/dev/null | true
echo "materialized at $ROOT"
