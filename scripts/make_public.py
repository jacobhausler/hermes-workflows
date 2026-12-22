#!/usr/bin/env python3
"""Build a publishable tree from the git index plus untracked working-tree files,
refusing to emit private strings.

The enumeration is `git ls-files --cached --others --exclude-standard`: tracked
files come from the index, and new UNSTAGED files are included from the working
tree (minus .gitignore) so a pre-commit audit cannot silently miss them. `git add`
is still required before commit, but not before the audit.

Copies every listed file (via `git -C <repo> ls-files …`) EXCEPT:
  - docs/PUBLISH-SCRUB.md            (the audit itself quotes private strings)
  - .git/  __pycache__  tests/home*  *.log
  - .forgejo/                        (the estate forge's own CI lane: runner
                                      label, registry host, image pins; est-mwm7b)
(.github/, .gitignore, examples/ and scripts/.scrub-guards ship: CI runs this
same audit in the public repo and needs the allow-list.)
Then audits the staged copy with the scrub pattern; any hit not allow-listed
in scripts/.scrub-guards (file / file:LINE / regex:PATTERN) exits 1 printing
file:line of every offender. Stdlib only.

Audit surface (sys-1w0hoy ask 3): EVERY text file that ships, not a suffix
whitelist — estate tokens hide in seat/label wording inside .yml graphs, .txt
lists, and extensionless fixtures exactly as well as in .py, and (est-sy342.65)
in the .sh scripts under ci/ and ue/ that this exporter copies. A file is text
when its first 8 KiB carry no NUL byte (binary blobs are copied, never
grepped; a NUL is also how an adversarial file would hide a grep miss) — except
that a suffix in AUDIT_SUFFIXES is audited whatever its bytes say.
"""
from __future__ import annotations

import argparse
import fnmatch
import re
import shutil
import subprocess
import sys
from pathlib import Path

PATTERN = re.compile(r"192\.168|\bhaus\b|jacob|\bnous\b", re.I)
SCRUB_LIST_FILE = "scripts/scrub-list.txt"
# Splitting a private string into joined quoted parts does not hide it: the audit
# also reads each line with quote-plus-quote and quote-space-quote joins removed.
LITERAL_JOIN = re.compile(r"""["'`]\s*\+?\s*["'`]""")
# Private estate literals live in an ignored, untracked file that never ships;
# the private scan merges it when present so the public tree never ships them.
PRIVATE_SCRUB_LIST_FILE = "scripts/scrub-list.private.txt"

sys.path.insert(0, str(Path(__file__).resolve().parent))
import gate_lint  # noqa: E402  (#477 — same directory, ships together)


def _config_entries(text: str):
    """Shared line reader for the two scrub config files (scripts/scrub-list.txt
    and scripts/.scrub-guards): yields (raw, stripped) for content lines,
    skipping blanks and '#' comments. One strip/skip loop instead of two copies,
    so a config-format change lands in exactly one place."""
    for raw in text.splitlines():
        entry = raw.strip()
        if not entry or entry.startswith("#"):
            continue
        yield raw, entry


def load_scrub_list(repo: Path) -> re.Pattern:
    """Core-10 contract: the peer-agreed scrub-grep categories (hostnames, LAN IPs,
    Discord snowflakes, estate/internal vocab, model aliases) live in the committed
    scripts/scrub-list.txt (one case-insensitive regex per line; '' and '#' ignored)
    and are MERGED with the built-in pattern above — never replacing it. An absent
    file = built-in only (pre-Core-10 trees keep auditing exactly as before); a line
    that fails to compile is fatal, never silently skipped."""
    pats = [PATTERN.pattern]
    for name in (SCRUB_LIST_FILE, PRIVATE_SCRUB_LIST_FILE):
        f = repo / name
        if not f.exists():
            continue
        for raw, entry in _config_entries(f.read_text(encoding="utf-8")):
            try:
                re.compile(entry, re.I)
            except re.error as e:
                print(f"FATAL: {name}:{raw[:60]!r} does not compile: {e}",
                      file=sys.stderr)
                raise SystemExit(2)
            pats.append(entry)
    return re.compile("|".join(f"(?:{p})" for p in pats), re.I)


# One mechanism decides exclusions. The NAME / NAME/* / */NAME / */NAME/* arms
# cover every component position the old EXCLUDE_DIRS component check caught for
# ".git" and "__pycache__", so the pattern set is exactly its semantics.
EXCLUDE_PATTERNS = ["docs/PUBLISH-SCRUB.md", "scripts/scrub-list.private.txt",
                    ".forgejo", ".forgejo/*",
                    "__pycache__", "__pycache__/*", "*/__pycache__", "*/__pycache__/*",
                    "tests/home*", "*.log",
                    ".git", ".git/*", "*/.git", "*/.git/*"]
# Committee wf166 + wf166c A1 (P1, twice reopened): the ALWAYS-AUDITED set.
# A file carrying one of these suffixes is scrubbed whatever its first bytes
# say, so a NUL-prepend buys it no immunity: .yml (the shipped
# .github/workflows/ci.yml) and .txt (mac-source.txt) both exported forbidden
# lines with "0 scrub hits" under the old set. est-sy342.65 removed the other
# face of the set — it is no longer the ADMIT gate, since every copied text
# file is audited and the is_text_file sniff alone exempts a binary. A new
# text shape is therefore covered without joining this set; it joins only to
# lose the sniff's NUL loophole.
AUDIT_SUFFIXES = {".py", ".js", ".mjs", ".md", ".json", ".yaml", ".yml", ".txt", ".sig"}


def excluded(rel: str) -> bool:
    return any(fnmatch.fnmatch(rel, pat) for pat in EXCLUDE_PATTERNS)


def is_text_file(raw: bytes) -> bool:
    """Text = no NUL byte in the first 8 KiB (git's own binary sniff).

    The copy-audit loop calls this for every copied file whose suffix is
    OUTSIDE AUDIT_SUFFIXES, against the bytes the loop already read — one
    read per file, no re-open (est-sy342.76): such a file is audited as text
    unless the sniff says binary (est-sy342.65 — the loop used to skip by
    suffix, so shipped .sh/.css/.html/.jsonl and any other unlisted text
    shape left the tree unaudited while docs/PUBLISH-SCRUB.md promised every
    text file is audited). A suffix INSIDE AUDIT_SUFFIXES never consults
    this: it is audited whatever its first bytes say (committee wf166 A1).
    Unreadable is not text: the publish loop drops such a file before the
    audit, exactly as a binary is audit-skipped (pinned by
    tests/test_packaging.py)."""
    return b"\0" not in raw[:8192]


def load_guards(repo: Path) -> tuple[set[str], set[str], list[re.Pattern]]:
    files, lines, regexes = set(), set(), []
    text = (repo / "scripts" / ".scrub-guards").read_text(encoding="utf-8")
    for _, entry in _config_entries(text):
        if entry.startswith("regex:"):
            regexes.append(re.compile(entry[len("regex:"):], re.I))
        elif ":" in entry:
            files_part, line_no = entry.rsplit(":", 1)
            lines.add((files_part, int(line_no)))
        else:
            files.add(entry)
    return files, lines, regexes


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("target", help="destination directory for the publishable tree")
    ap.add_argument("--repo", default=str(Path(__file__).resolve().parents[1]))
    args = ap.parse_args()

    repo = Path(args.repo).resolve()
    target = Path(args.target).resolve()
    if target.exists() and any(target.iterdir()):
        print(f"refusing: target exists and is not empty: {target}", file=sys.stderr)
        return 1

    listed = subprocess.run(["git", "-C", str(repo), "ls-files", "--cached",
                             "--others", "--exclude-standard"],
                            capture_output=True, text=True, check=True).stdout.splitlines()
    # Unreadable is not text: a listed file whose bytes cannot be read is
    # dropped here — before the audit AND before the copy — exactly as a
    # binary is audit-skipped (est-sy342.76: the docstring claimed it, but
    # the old loop called read_bytes before the sniff, so an unreadable file
    # died with a traceback instead). The bytes read once here drive the
    # sniff and the audit; the copy below still copies from disk (copy2
    # metadata law unchanged).
    copied: list[tuple[str, bytes]] = []
    for rel in listed:
        if excluded(rel):
            continue
        try:
            raw = (repo / rel).read_bytes()
        except OSError:
            continue
        copied.append((rel, raw))

    # Audit BEFORE copying: a non-guard hit in any copied file is fatal.
    # The audit pattern is the built-in PATTERN MERGED with the committed
    # scripts/scrub-list.txt (Core-10 contract with the peer estate).
    audit = load_scrub_list(repo)
    guard_files, guard_lines, guard_regexes = load_guards(repo)
    offences: list[str] = []
    for rel, raw in copied:
        if Path(rel).suffix not in AUDIT_SUFFIXES and not is_text_file(raw):
            continue          # unlisted shape and the NUL sniff says binary
        # Committee wf166 A1 (P1): a known-text suffix must NEVER earn
        # immunity from the null-byte sniff. Prepending one NUL to
        # README.md used to flip the whole file to the binary skip —
        # forbidden lines after the NUL exported green (0 hits) while the
        # exported bytes still decoded and rendered. Known suffixes are
        # ALWAYS audited (errors=replace makes the NUL inert); since
        # est-sy342.65 the sniff gates only the UNLISTED shapes, so it is the
        # one binary exemption and no suffix can hide a text file.
        text = raw.decode("utf-8", errors="replace")
        for i, line in enumerate(text.splitlines(), 1):
            if audit.search(line) or audit.search(LITERAL_JOIN.sub("", line)):
                if rel in guard_files or (rel, i) in guard_lines:
                    continue
                if any(rx.search(line) for rx in guard_regexes):
                    continue
                offences.append(f"{repo / rel}:{i}: {line.strip()[:120]}")
    if offences:
        print("SCRUB FAILED — non-guard private-string hits in copied files:", file=sys.stderr)
        for o in offences:
            print(o, file=sys.stderr)
        return 1

    # Gate-lint (#477): a gate whose doc text (question+context) fails to quote
    # an option verbatim strands the next releaser — refuse the publish.
    scan = gate_lint.collect(repo)
    if scan.violations:
        print("GATE LINT FAILED — option strings not verbatim in gate doc text "
              "(see scripts/gate_lint.py; fix the doc text, never the lint):",
              file=sys.stderr)
        for v in gate_lint.sorted_violations(scan):
            print(f"  {v}", file=sys.stderr)
        return 1

    target.mkdir(parents=True, exist_ok=True)
    for rel, _raw in copied:
        dst = target / rel
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(repo / rel, dst)
    print(f"OK: {len(copied)} files published to {target} (0 scrub hits)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
