#!/usr/bin/env python3
"""pr_compliance.py — the forge-side diagram/exemption gate (est-mwm7b.16).

Why this file exists: since 2026-12-10 the Forgejo repo is trunk and GitHub is a
push mirror with Actions disabled, so `.github/workflows/pr-compliance.yml` no
longer runs anywhere. This is its port. THAT FILE IS THE SPEC: the two regexes
below are its grep patterns with `[[:space:]]` written as `\\s`, and the two
error strings are copied byte-for-byte, so a reader who knows one gate recognizes
the other. tests/test_pr_compliance_forge_mwm7b16.py pins both halves against
the workflow file itself, so the pair cannot drift apart silently.

Rules (haus-docs rules/pr-diagram-standard.md C1/C2/C8; owner directive
2026-10-09: agents must NOT be able to avoid compliance; the machine checks
FORM, claim truth stays with the reviewer):

  C2  a line-initial two-claim exemption token (`pr-diagram: exempt — <what>.
      <why>.`) is honored FIRST, mechanically, so an exempt PR is never routed
      through C1/C8 (est-2d1c9: diagrams inherited from main must not be able to
      red an exempt PR). Because this branch runs before the network, an exempt
      PR passes even when the forge API is unreachable.
  C1  a `docs/pr-diagrams/*.png` ADDED or MODIFIED IN THIS PR'S DIFF. The diff
      comes from the forge API — GET /repos/{owner}/{repo}/pulls/{n}/files,
      paged with page/limit until a short page — never from a tree read: forge
      CI checks out ONE exact sha at depth 1, so "does the tree hold a PNG"
      asks "has main ever had one".
  C8  a diagram-carrying PR leads its body with a Problem / User-story / Story /
      Why / Context prose section (v0.3 composition law).

Fails CLOSED: any HTTP, network, or reply-shape problem exits 1 naming the
reason. A dead forge must read as a red check, never as a skipped one.

The patterns are applied per line because grep -E matches line by line; inside
one line `\\s` is exactly `[[:space:]]`. Lines are split on `\\n` ALONE, which
is grep's only line separator: `str.splitlines()` would also break on a lone
`\\r` or `\\u2028` and honour a token that grep does not see at line start.
The changed-file status set mirrors
`git diff --diff-filter=AM` as this forge (17.0.0+gitea-1.22.0) spells it.
`added` marks a new file. A modified TEXT file is spelled `changed` with
non-zero counts (live forge PR #2: `.forgejo/workflows/ci.yml changed 9/4`). A
modified BINARY file is spelled `unchanged`: a binary patch carries 0 additions
and 0 deletions, and ToChangedFile answers `unchanged` for a touched file that
is none of deleted/created/copied/renamed when the counts are 0/0 (tag v17.0.0,
services/convert/convert.go L517-531). On this route `unchanged` can only mean
a modification: the API lists only files the PR touches, so an untouched file
never appears, and what remains is a binary content change or a mode-only
change — git counts both as `M`. `changed` and `modified` stay accepted — the
first is this forge's text spelling, the second the API docs' spelling.
`deleted` and `renamed` are not in the AM set, so a deleted or moved PNG does
not satisfy C1.

Auth shape is ci_plan.py's: try `token`, then Basic, then Bearer, and remember
the one that works — which shape this build's job token accepts is a server
fact, not our choice. Stdlib only, like every other file in this directory.
"""
import argparse
import base64
import json
import os
import re
import sys
import urllib.error
import urllib.request

DIAGRAM_DIR = "docs/pr-diagrams/"
PAGE_LIMIT = 50
# A PR with more than MAX_PAGES*PAGE_LIMIT changed files is not a reviewable
# PR; name the cap and fail closed rather than loop or guess (ledger_sweep.py
# reached for the same bound for the same reason).
MAX_PAGES = 100

# grep -qE '^pr-diagram:[[:space:]]*exempt.*\..*\.'  (C2, checked FIRST)
C2_RE = re.compile(r"^pr-diagram:\s*exempt.*\..*\.")
# grep -qiE '^#{1,3}[[:space:]]*(Problem|User[ -]?Story|Story|Why|Context)([:.][[:space:]]|.*)?$|^[[:space:]]*\*\*[: ]?(Problem|User[ -]?Story|Story|Why|Context)'  (C8)
C8_RE = re.compile(
    r"^#{1,3}\s*(Problem|User[ -]?Story|Story|Why|Context)([:.]\s|.*)?$"
    r"|^\s*\*\*[: ]?(Problem|User[ -]?Story|Story|Why|Context)",
    re.IGNORECASE)

OK_C2 = "compliant: two-claim exemption token (C2)"
OK_C18 = "compliant: archify explainer in PR diff + prose header in body (C1/C8)"
ERR_C8 = ("::error::diagram present but body lacks a leading Problem / User-story / "
          "Story / Why / Context prose section (C8: reviewers must get the what/why "
          "before the canvas — haus-docs rules/pr-diagram-standard.md)")
ERR_C1 = ("::error::needs a docs/pr-diagrams/*.png ADDED IN THIS PR'S DIFF "
          "(tree-inherited PNGs do not count — est-2d1c9) OR 'pr-diagram: exempt — "
          "<what>. <why>.' in the body (haus-docs rules/pr-diagram-standard.md C1/C2)")

# `unchanged` is in the AM set because on this forge's PR-files route it IS a
# modification: the binary spelling (see the docstring; verdict 8 H1).
ADDED_OR_MODIFIED = {"added", "modified", "changed", "unchanged"}
_SCHEMES = ("token", "basic", "bearer")
_STATE = {"scheme": "token"}


class GateError(Exception):
    """A fact the gate could not establish. Always red, always named."""


def _grep_lines(body):
    """Split the way grep does: on \\n alone (verdict 8 F3). splitlines() would
    also honour a lone \\r as a line break, exempting a token grep sees
    mid-line."""
    return body.split("\n")


def exempt(body):
    """True when the body carries the C2 two-claim exemption token line-initially."""
    return any(C2_RE.search(line) for line in _grep_lines(body))


def prose_header(body):
    """True when the body carries a C8 leading-prose header on some line."""
    return any(C8_RE.search(line) for line in _grep_lines(body))


def diff_pngs(rows):
    """The PR-diff PNGs satisfying C1: `.png` under docs/pr-diagrams/ whose
    status is in the AM set. Sorted and deduplicated — the log line names the
    same files on every run of the same diff."""
    out = set()
    for row in rows:
        name = row.get("filename")
        status = str(row.get("status", "")).lower()
        if (isinstance(name, str) and name.startswith(DIAGRAM_DIR)
                and name.endswith(".png") and status in ADDED_OR_MODIFIED):
            out.add(name)
    return sorted(out)


def decide(body, pngs):
    """(ok, rule, line) — the shell's if-chain, as a table. `pngs` is THIS PR's
    diff (diff_pngs of the API rows), so an inherited PNG cannot reach here."""
    if exempt(body):
        return True, "C2", OK_C2
    if pngs:
        if prose_header(body):
            return True, "C1/C8", OK_C18 + " — " + ", ".join(pngs)
        return False, "C8", ERR_C8
    return False, "C1", ERR_C1


def _auth(scheme, token):
    if scheme == "basic":
        return "Basic " + base64.b64encode(f"x-access-token:{token}".encode()).decode()
    return f"token {token}" if scheme == "token" else f"Bearer {token}"


def _redact(text, *values):
    """Scrub secret bytes out of an error text (est-mwm7b.22). A token carrying
    CR/LF dies in http.client's header validation with ValueError('Invalid
    header value ...'), and that repr carries the token — repr-escaped, so a
    newline appears as backslash-n and the raw value does not occur in the
    text at all. Scrub both forms of every value. Values under 4 chars are
    test fixtures, not secrets: substring-scrubbing them would mangle the
    message the echo exists to give."""
    for val in values:
        if not val or len(val) < 4:
            continue
        for form in (val, ascii(val).strip("'\"")):
            text = text.replace(form, "<redacted>")
    return text


def _open(url, token):
    """One GET, trying the auth shapes in order and remembering the winner.
    Raises GateError naming the LAST failure — never returns None, because a
    missing page here means 'cannot decide', not 'nothing changed'."""
    cur = _STATE["scheme"]
    start = _SCHEMES.index(cur) if cur in _SCHEMES else 0
    tried = list(_SCHEMES[start:]) + list(_SCHEMES[:start])
    last = "no auth shape attempted"
    for scheme in tried:
        header = _auth(scheme, token)
        req = urllib.request.Request(url, headers={
            "Accept": "application/json", "Authorization": header})
        try:
            with urllib.request.urlopen(req, timeout=15) as resp:  # noqa: S310 - the api base is the workflow's own forge URL
                body = json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            last = f"HTTP {exc.code}"
        except (urllib.error.URLError, OSError) as exc:
            reason = getattr(exc, "reason", exc)
            last = _redact(f"{type(reason).__name__}: {reason}", header, token)
        except ValueError as exc:
            msg = _redact(str(exc), header, token)
            # Faces reaching this arm: a malformed reply (json.loads) and a
            # malformed OUTGOING header (http.client rejects the value before the
            # request goes out). The header face is decided on the EXCEPTION TYPE,
            # not on a word in the message: a token carrying a non-latin-1
            # character raises UnicodeEncodeError whose text names no "header"
            # (est-mwm7b.24 FU-1), and that text echoes the offending character and
            # its offset — so that face names the exception class only. The CR/LF
            # face carried the token bytes into the FAIL-CLOSED print
            # (est-mwm7b.22) — name the header, never the value, and do not call
            # either a JSON problem.
            if isinstance(exc, UnicodeEncodeError):
                last = ("Authorization header rejected before the request went out: "
                        f"{type(exc).__name__} (a character the header codec cannot encode)")
            elif "header" in msg.lower():
                last = f"Authorization header rejected before the request went out: {msg}"
            else:
                last = f"reply is not JSON ({type(exc).__name__}: {msg})"
        else:
            _STATE["scheme"] = scheme      # remember the shape this server accepts
            return body
    raise GateError(f"{last} at GET {url}")


def changed_files(api, repo, pr, token):
    """Every file this PR changes, paged until a short page.

    A forge that ignores `page` answers the same full page forever; when a page
    repeats the previous one we have all it can give and paging stops, so the
    loop terminates whatever the server does. Anything else that goes wrong
    raises GateError — the gate fails closed."""
    rows = []
    prev = None
    for page in range(1, MAX_PAGES + 1):
        url = (f"{api.rstrip('/')}/repos/{repo}/pulls/{pr}/files"
               f"?page={page}&limit={PAGE_LIMIT}")
        batch = _open(url, token)
        if not isinstance(batch, list) or any(not isinstance(r, dict) for r in batch):
            raise GateError(f"page {page} is not a JSON list of objects at GET {url}")
        if prev is not None and batch == prev:
            return rows                       # the server ignored `page`
        rows.extend(batch)
        if len(batch) < PAGE_LIMIT:
            return rows
        prev = batch
    raise GateError(f"stopped at {MAX_PAGES} pages of {PAGE_LIMIT} files; the change "
                    f"list is too large to decide (PR #{pr})")


def main(argv=None):
    ap = argparse.ArgumentParser(prog="pr_compliance.py")
    ap.add_argument("--api", required=True, help="the forge API base, $SERVER/api/v1")
    ap.add_argument("--repo", required=True, help="owner/name ($GITHUB_REPOSITORY)")
    ap.add_argument("--pr", required=True, help="the PR number from the event")
    ap.add_argument("--token", help="the forge token (default: $FORGE_TOKEN)")
    args = ap.parse_args(argv)
    body = os.environ.get("BODY") or ""

    # C2 is honored BEFORE anything touches the network (est-2d1c9): an exempt
    # PR cannot be reddened by a diagram inherited from main, an unreadable
    # forge, or a token that cannot read the pulls API.
    if exempt(body):
        print("pr_compliance: the file list was never fetched — C2 wins first")
        print("pr_compliance: deciding rule C2")
        print(OK_C2)
        return 0

    try:
        pr = int(args.pr)
        token = args.token or os.environ.get("FORGE_TOKEN") or ""
        if not token:
            raise GateError("no forge token: set FORGE_TOKEN or pass --token")
        if "/" not in args.repo:
            raise GateError(f"--repo is not owner/name: {args.repo!r}")
        rows = changed_files(args.api, args.repo, pr, token)
    except (GateError, ValueError) as exc:
        print(f"pr_compliance: FAIL-CLOSED — {exc}")
        return 1

    pngs = diff_pngs(rows)
    print(f"pr_compliance: PR #{pr} — {len(rows)} changed file(s) read from the forge API"
          + (f", {len(pngs)} of them a docs/pr-diagrams PNG in this diff"
             f" ({', '.join(pngs)})" if pngs else ", none of them a docs/pr-diagrams PNG"))
    ok, rule, line = decide(body, pngs)
    print(f"pr_compliance: deciding rule {rule}")
    print(line)
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
