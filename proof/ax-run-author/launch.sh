#!/bin/sh
# AX authoring-cohort materializer — run from any checkout of branch
# ship20/closecrew6/s20-ax-run-author (product repo):
#   sh launch.sh <run-root>        # re-seal: one command, one root argument
# Copies the frozen artifacts to the run root the baked graph paths expect,
# and prepares the ledger skeleton. Idempotent; never deletes an existing
# ledger. The gate entrypoint is installed as <root dir name>-gatecheck.py so
# a re-sealed root never collides with (or overwrites) a live cohort's entry;
# build_graph.py decodes the same name from --root.
set -eu
SRC="$(cd "$(dirname "$0")" && pwd)"
ROOT="${1:-${AX_TRIAL_ROOT:-}}"
if [ -z "$ROOT" ]; then
  echo "usage: sh launch.sh <run-root>   (or set AX_TRIAL_ROOT)" >&2
  exit 2
fi
mkdir -p "$ROOT" 2>/dev/null || true
ROOT="$(cd "$ROOT" && pwd)"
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
# (wfcommon.stable_argv_roots resolves HERMES_HOME/scripts or ~/.hermes/scripts)
GATE_DIR="${HERMES_HOME:-${HOME}/.hermes}/scripts"
GATE_ENTRY="${GATE_DIR}/$(basename "$ROOT")-gatecheck.py"
mkdir -p "$GATE_DIR"
cp -f "$SRC/gatecheck.py" "$GATE_ENTRY"
chmod +x "$GATE_ENTRY"
echo "materialized at $ROOT (gate entrypoint $GATE_ENTRY)"
echo "next: python3 $ROOT/build_graph.py   # bakes $ROOT into matrix.json + trial.graph.json"
