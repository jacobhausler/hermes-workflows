#!/usr/bin/env python3
"""Operator-gate vocabulary pin (est-sy342.44, owner law 2026-12-06).

There is no human gate in this product. The OPERATOR is the agent session that
launched the run; a gate without `wait` holds for the operator. This test scans
every tracked shipped file (everything except tests/, CHANGELOG.md,
changelog.d/, desktop/plugin.js and this test) and fails, printing file:line,
on case-insensitive phrases that tell an agent a gate, release, answer or
decision belongs to a human. desktop/plugin.js is exempt while PR #805
rewrites it; published changelog history is never rewritten.

ALLOW: machine tokens and published evidence that stay — each row names the
file, the phrase, and why renaming it here would break more than it fixes.
"""
import pathlib
import subprocess
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
SELF = pathlib.Path(__file__).resolve()

PHRASES = [
    "human gate", "human-gate", "human hold", "human-hold", "human-gated",
    "human release", "human answer", "human's decision", "human's answer",
    "human decision", "answer text (from clarify)",
]

# (path, phrase, reason) — tokens kept because every reader does not move in
# this commit; retire a row the moment its token renames.
ALLOW = [
    ("AGENTS.md", "human gate",
     "front-door gate-operations line: workers cannot edit AGENTS.md (the "
     "exact replacement line 'An operator gate holds until `release`; `next` "
     "names the first ready gate and its' is filed for the seat's own write); "
     "retire this row the moment the line lands"),
    ("library/general/decision-park.json", "human-gate",
     "shelf tag value: stored shelf entries and tag searches carry the old "
     "string; renaming splits the shelf, so the token moves in its own change "
     "with a shelf migration (filename examples/basics/human-atom.json and "
     "tag domain:human-loop do not match any banned phrase and need no row)"),
    ("receipts/gated-publish/peer-clean-run-austin.json", "human gate",
     "published run-evidence receipt: narrates a lap that ran under the old "
     "text; rewriting evidence misstates history (same law as CHANGELOG.md)"),
    ("receipts/gated-publish/peer-clean-run-austin.json", "human release",
     "published run-evidence receipt (see previous row)"),
    ("receipts/issue-to-pr/author-run.json", "human answer",
     "published run-evidence receipt: narrates a lap that ran under the old "
     "text; rewriting evidence misstates history"),
    ("receipts/issue-to-pr/author-run.json", "human gate",
     "published run-evidence receipt (see previous row)"),
    ("receipts/submit-pr/author-run.json", "human gate",
     "published run-evidence receipt: narrates a lap that ran under the old "
     "text; rewriting evidence misstates history"),
    ("receipts/triage-route/author-run.json", "human-gate",
     "published run-evidence receipt: narrates a lap that ran under the old "
     "text; rewriting evidence misstates history"),
]
ALLOWED = {(p, s) for p, s, _ in ALLOW}

files = subprocess.run(["git", "-C", str(ROOT), "ls-files"],
                       capture_output=True, text=True, check=True
                       ).stdout.splitlines()

hits = []
allow_used = set()
for f in files:
    if (f.startswith("tests/") or f.startswith("changelog.d/")
            or f == "CHANGELOG.md" or f == "desktop/plugin.js"
            or (ROOT / f).resolve() == SELF):
        continue
    try:
        text = (ROOT / f).read_bytes().decode("utf-8")
    except (UnicodeDecodeError, OSError):
        continue  # binary (png/zip): no text scan
    for i, line in enumerate(text.splitlines(), 1):
        low = line.lower()
        for s in PHRASES:
            if s in low:
                if (f, s) in ALLOWED:
                    allow_used.add((f, s))
                    continue
                hits.append(f"{f}:{i}: `{s}` :: {line.strip()[:110]}")

fails = 0
for h in sorted(hits):
    print(f"FAIL banned-phrase :: {h}")
    fails += 1
stale = ALLOWED - {(p, s) for (p, s) in allow_used}
for p, s in sorted(stale):
    print(f"FAIL stale-allowlist-row :: {p}: `{s}` matches nothing — retire it")
    fails += 1

if not fails:
    print(f"ALL PASS: operator vocabulary pinned "
          f"({len(files)} tracked files, {len(ALLOW)} allow-listed tokens)")
sys.exit(1 if fails else 0)
