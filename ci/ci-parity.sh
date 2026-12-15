#!/usr/bin/env bash
# Local CI-parity lane via crun. Forgejo is authoritative for toolchain pins.
set -uo pipefail
LANE="$(cd "$(dirname "$0")/.." && pwd -P)" || exit 2
cd "$LANE" || exit 2
case "${1:-}" in
  --write-github) exec python3 ci/workflow_mirror.py --write ;;
  "") ;;
  *) printf 'usage: bash ci/ci-parity.sh [--write-github]\n' >&2; exit 2 ;;
esac

# Reap only abandoned parity temporaries, never a concurrent live job's files.
for stale in .ci-job-*; do
  if [[ -f "$stale" && "$stale" =~ ^\.ci-job-([1-9][0-9]*)(\.[[:alnum:]]{6})?\.(sh|result)$ ]] \
      && ! kill -0 "${BASH_REMATCH[1]}" 2>/dev/null; then
    rm -f -- "$stale"
  fi
done

subject=$(python3 ci/parity_cache.py subject) || subject=
cache="$(realpath -m -- "${XDG_CACHE_HOME:-$HOME/.cache}/hw-ci")" || cache=
case "$cache/" in "$LANE/"*) cache= ;; esac  # never export our own cache
if [[ -n "$subject" && -n "$cache" ]]; then
  cache="$cache/${LANE##*/}-$subject"
  case "$(python3 ci/parity_cache.py lookup "$cache" "$subject")" in
    PASS) printf 'CI parity cache: PASS (%s)\n' "$subject"; exit 0 ;;
    FAIL) printf 'CI parity cache: FAIL (%s)\n' "$subject"; exit 1 ;;
  esac
else
  cache=
fi

export DEBIAN_FRONTEND=noninteractive PIP_BREAK_SYSTEM_PACKAGES=1
JOB="ue-ci-${LANE##*/}-$$"
JS=$(mktemp "$LANE/.ci-job-$$.XXXXXX.sh") || exit 2
RESULT="${JS%.sh}.result"
trap 'rm -f "$JS" "$RESULT"' EXIT
trap 'exit 130' INT
trap 'exit 143' TERM
python3 ci/workflow_mirror.py --local-job > "$JS" || exit 2
# The command payload is already transported by crun. Passing the body on
# that channel keeps local .ci-job-* scratch ignored and unsynced.
crun run --name "$JOB" --include-untracked --image ubuntu:24.04 -- bash -c "$(< "$JS")" \
  | awk -v result="$RESULT" '
      /^CI_PARITY=(GREEN|RED)$/ {last=$0}
      {print; fflush()}
      END {if (last != "") print last > result}'
rc=${PIPESTATUS[0]}
mark=
[[ ! -f "$RESULT" ]] || read -r mark < "$RESULT"
case "$rc:$mark" in
  0:CI_PARITY=GREEN) verdict=PASS ;;
  1:CI_PARITY=RED) verdict=FAIL ;;
  *) verdict= ;;  # dispatch/transport without the matching marker is incomplete
esac
if [[ -z "$verdict" ]]; then
  printf 'CI parity: no accepted CI_PARITY completion verdict (dispatch rc=%s, marker=%s)\n' \
    "$rc" "${mark:-missing}" >&2
  [[ "$rc" -ne 0 ]] || rc=1
fi
if [[ -n "$cache" && -n "$verdict" && $(python3 ci/parity_cache.py subject) == "$subject" ]]; then
  (
    umask 077
    mkdir -p -- "$cache" && tmp=$(mktemp "$cache/.verdict.XXXXXX") || exit 1
    trap 'rm -f "$tmp"' EXIT
    printf '{"verdict":"%s","subject":"%s","complete":true,"total":1}\n' "$verdict" "$subject" > "$tmp" \
      && mv -f -- "$tmp" "$cache/verdict.json"
  ) || printf 'CI parity: could not save advisory verdict\n' >&2
fi
exit "$rc"
