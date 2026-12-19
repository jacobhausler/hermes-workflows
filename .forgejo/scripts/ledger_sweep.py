#!/usr/bin/env python3
"""Print the ledger versions the forge still holds for NAME, oldest page first.

est-mwm7b.1 F3: the forge's package-version list is paged, and one page is the
forge's page size, not the size of the store — so fetch pages until one comes
back empty. That is also what makes the sort order harmless: the sweep does not
depend on the stale entries being on page 1. The order is ASSUMED (newest
first, the assumption main's single-page curl already made) and this lane makes
no live forge call to verify it.

A page that cannot be read (404, timeout, not JSON) prints one stderr line
naming the URL and ends the sweep with what it has, as main's `|| exit 0` did:
a dead forge is not a CI failure, it is a ledger nobody sweeps — but it is not
allowed to be invisible either. The DELETE legs stay in the workflow, which is
where the forge token is already scoped.

The list token arrives in the environment under TOKEN_ENV and has no argv
channel at all: /proc/<pid>/cmdline is readable by every same-uid process for
the helper's whole life (est-mwm7b.13 MERGE-2).
"""
# ruff: allow
import argparse
import json
import os
import sys
import urllib.request
from datetime import datetime, timezone
from urllib.parse import quote

MAX_AGE_S = 86400
PAGE_LIMIT = 50
MAX_PAGES = 30
# The env name the sweep step exports the forge token under (its `FJ`).
TOKEN_ENV = "FJ"


def _created(row):
    """the row's created_at, or None when it is missing or unreadable."""
    raw = row.get("created_at") or ""
    try:
        return datetime.fromisoformat(raw.replace("Z", "+00:00"))
    except ValueError:
        return None


def stale(rows, name, now):
    """versions of `name` in one page's rows that are older than a day.

    `rows` is the forge's package-version list (or None: an unreadable forge is
    an empty sweep, not a red gate)."""
    out = []
    for row in rows or []:
        if not isinstance(row, dict) or row.get("name") != name:
            continue
        when = _created(row)
        ver = row.get("version") or ""
        if when is None or not ver:
            continue
        if (now - when).total_seconds() > MAX_AGE_S:
            out.append(ver)
    return out


def _redact(text, token):
    """est-mwm7b.22: a CR/LF-bearing token dies in http.client's header
    validation with ValueError('Invalid header value ...'), whose repr carries
    the bytes repr-escaped — scrub the token (both forms) before the stderr
    line, which names the page and the URL, never the value. Values under 4
    chars are test fixtures, not secrets; a None token means no header was
    ever added."""
    if token and len(token) >= 4:
        for form in (token, ascii(token).strip("'\"")):
            text = text.replace(form, "<redacted>")
    return text


def _fetch_page(api, name, page, token=None, limit=PAGE_LIMIT):
    """One page of the forge's package list under `api`
    ($SERVER/api/v1/packages/<owner>): the ListPackages route
    GET {api}?type=generic&q={name}&page={page}&limit={limit}. Forgejo serves
    the list only at the owner collection — routers/api/v1/api.go has no GET
    at /{type}/{name} — and `q` is a substring filter, so `stale()` keeps the
    exact-name rows. A page that cannot be read prints one stderr line naming
    the URL and re-raises: a dead route is visible in the job log, and the
    sweep still fails open."""
    # q is percent-encoded: harmless for the constant name today, and the seam
    # where a name from config could otherwise reshape the query
    # (est-mwm7b.13 MERGE-3).
    url = (f"{api.rstrip('/')}?type=generic&q={quote(name, safe='')}"
           f"&page={page}&limit={limit}")
    req = urllib.request.Request(url)
    if token:
        req.add_header("Authorization", f"token {token}")
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:  # noqa: S310 - the api base is the workflow's own forge URL
            return json.loads(resp.read().decode("utf-8"))
    except (OSError, ValueError) as err:
        print(f"ledger_sweep: page {page} unreadable at {url}: "
              f"{type(err).__name__}: {_redact(str(err), token)}", file=sys.stderr)
        raise


def stale_versions(fetcher, name, now=None, max_pages=MAX_PAGES):
    """Versions to drop, paging `fetcher(page) -> rows` until a page comes back
    empty or is not a list at all. Deduplicated by version string, so a forge that
    ignores the `page` parameter terminates on the repeated page instead of looping
    forever; `max_pages` is the outer bound, and reaching it warns instead of
    silently under-reporting."""
    now = datetime.now(timezone.utc) if now is None else now
    seen, out = set(), []
    for page in range(1, max_pages + 1):
        try:
            rows = fetcher(page)
        except (OSError, ValueError):
            break
        if not isinstance(rows, list):
            # A page that is not a list is not the list: an error route answering
            # 200 with {"message": …} would otherwise be paged to the bound and
            # reported with the long-store warning, as if the store were merely
            # big. Stop on the spot, visibly (est-mwm7b.13 MERGE-3).
            print(f"ledger_sweep: page {page} answered a non-list body "
                  f"({type(rows).__name__}); the sweep stops here", file=sys.stderr)
            return out
        if not rows:
            return out
        for ver in stale(rows, name, now):
            if ver not in seen:
                seen.add(ver)
                out.append(ver)
    else:
        print(f"ledger_sweep: stopped at page {max_pages}; the list may hold "
              f"versions that were not swept", file=sys.stderr)
    return out


def main(argv=None, fetcher=None, now=None, out=None):
    ap = argparse.ArgumentParser(prog="ledger_sweep.py")
    ap.add_argument("--api", required=True,
                    help="the forge's package base, $SERVER/api/v1/packages/<owner>")
    ap.add_argument("--name", required=True, help="the ledger package name")
    args = ap.parse_args(argv)  # no --token option: the token rides TOKEN_ENV
    if fetcher is None:
        fetcher = lambda page: _fetch_page(args.api, args.name, page,  # noqa: E731
                                           os.environ.get(TOKEN_ENV))
    versions = stale_versions(fetcher, args.name, now)
    if versions:
        # Nothing to drop prints nothing: an empty `print("")` emitted one blank
        # line, which the workflow's `while read -r v` loop read as an empty
        # version and fired `drop : 404` on every green pass (est-mwm7b.20 L-1).
        print("\n".join(versions), file=out or sys.stdout)
    return 0


if __name__ == "__main__":
    sys.exit(main())
