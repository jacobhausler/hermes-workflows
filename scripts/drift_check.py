#!/usr/bin/env python3
"""On-demand, offline checkout drift probe; never fetches or starts a daemon."""
import argparse
import importlib.util
import os
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
# W2-098: the plugin.yaml version grammar is the ONE reader in wfcommon
# (digits/dots class, end-anchored) — this probe no longer carries its own.
_spec = importlib.util.spec_from_file_location("_drift_wfcommon", ROOT / "wfcommon.py")
assert _spec is not None and _spec.loader is not None
_common = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_common)


def drift_report(repo_dir):
    """Offline #125 probe against the nearest reachable LOCAL release tag.

    Does not claim remote freshness. Reads only; error outranks version_mismatch,
    then trailers_missing, then local_only. Counts describe tag..HEAD commits.
    """
    report: dict = dict(installed_version="unknown", upstream_latest="unknown",
                  local_only_commits=None, trailers_missing=None, verdict="error")
    try:
        repo = Path(repo_dir).resolve()
        manifest = (repo / "plugin.yaml").read_text()
        version = _common.manifest_version(manifest)
        if version is None:
            raise ValueError("installed_version_missing_or_invalid")
        report["installed_version"] = version
        changelog = (repo / "CHANGELOG.md").read_text()
        if not re.search(r"(?m)^##[ \t]+\[?" + re.escape(version)
                         + r"(?:\]|[ \t]|$)", changelog):
            raise ValueError("changelog_heading_missing")
        # Ignore caller-selected git state and forbid partial-clone lazy fetching.
        env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
        env.update(GIT_NO_LAZY_FETCH="1", GIT_TERMINAL_PROMPT="0")
        def git(verb, *args):
            # The only subprocess boundary: no network verbs, shell, or user argv.
            if verb not in ("describe", "rev-list", "log"):
                raise ValueError("git_verb_not_allowed")
            return subprocess.run(["git", verb, *args], cwd=repo, env=env,
                                  capture_output=True, text=True, check=True,
                                  timeout=15).stdout.strip()
        tag = git("describe", "--tags", "--abbrev=0", "--match", "v[0-9]*",
                  "--match", "[0-9]*", "HEAD")
        latest = tag.removeprefix("v")
        if not re.fullmatch(r"\d+(?:\.\d+)+", latest):
            raise ValueError("release_tag_invalid")
        report["upstream_latest"] = latest
        span = tag + "..HEAD"
        count = int(git("rev-list", "--count", span, "--"))
        messages = git("log", "--format=%B%x00", span, "--").split("\0")
        messages = [msg for msg in messages if msg.strip()]
        if len(messages) != count:
            raise ValueError("commit_log_count_mismatch")
        missing = sum(not re.search(r"\(est-[^)\s]+\)|#\d+\b", msg) for msg in messages)
        report.update(local_only_commits=count, trailers_missing=missing)
        report["verdict"] = ("version_mismatch" if version != latest else
                             "trailers_missing" if missing else "local_only" if count else "clean")
    except (OSError, ValueError, UnicodeError, subprocess.SubprocessError) as exc:
        report["error"] = f"{type(exc).__name__}: {exc}"
    return report


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--repo', type=Path, default=ROOT,
                        help='checkout to scan (default: script parent)')
    try:
        args = parser.parse_args(argv)
    except SystemExit as exc:
        if exc.code != 2:  # --help retains argparse's normal exit/output.
            raise
        report = dict(installed_version='unknown', upstream_latest='unknown',
                      local_only_commits=None, trailers_missing=None, verdict='error')
    else:
        report = drift_report(args.repo)
    if report.get('error'):
        print(report['error'], file=sys.stderr)
    fields = ('installed_version', 'upstream_latest', 'local_only_commits',
              'trailers_missing', 'verdict')
    print(' '.join(f'{key}={report[key] if report[key] is not None else "unknown"}'
                   for key in fields))
    return 2 if report['verdict'] == 'error' else int(report['verdict'] != 'clean')


if __name__ == '__main__':
    raise SystemExit(main())
