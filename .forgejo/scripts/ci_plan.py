#!/usr/bin/env python3
"""Decide whether this run's 16-lane fan-out is worth paying for (est-mwm7b.8).

This build's Forgejo has no cancel API, so `cancel-in-progress` is inert and
every superseded amend pays a full pass (16 lanes + plugin-contract + gates).
The preflight job runs this script BEFORE the matrix is dispatched; the
matrix and plugin-contract are `needs`-gated on the preflight, so a
`skip_lanes=true` verdict costs this one alloc instead of the fan-out.

Skip the fan-out when it verifies nothing or verifies the wrong tree:
  - superseded: the PR head (or branch tip) has already moved past this SHA;
  - duplicate:  on a push, this SHA's combined status is already success
                (a re-pushed or webhook-replayed commit);
  - docs_only:  every changed file is prose (`*.md` or `docs/**`) — the
                pack/scrub/tag-audit legs in the preflight already cover
                docs, and the suite reads no docs surface that a prose line
                can redden outside the drift tables (which any code amend
                re-checks within one step).
Everything else — and every missing or malformed answer — runs the fan-out
(fail-open: a dead API costs a pass, never a missing gate).

Reads only the job's own token and the forge's REST API; stdlib only.
`decide()` is pure so tests/test_forgejo_ci_mwm7b.py can pin the verdict
table without a server.
"""
import base64
import json
import sys
import urllib.request


def docs_only(files):
    """`files` itself iff it is a non-empty change set of only prose; else None."""
    if not files:
        return None
    return files if all(p.endswith(".md") or p.startswith("docs/") for p in files) else None


def decide(event, sha, pr_files=None, push_files=None, pr_head=None,
           branch_tip=None, combined=None):
    """Return (skip_lanes, reason). Missing probes mean 'do not skip'."""
    if event == "pull_request":
        if pr_head and pr_head != sha:
            return True, f"superseded: PR head is now {pr_head[:10]}"
        if docs_only(pr_files):
            return True, f"docs-only PR ({len(pr_files)} files, all prose)"
    elif event == "push":
        if branch_tip and branch_tip != sha:
            return True, f"superseded: branch tip is now {branch_tip[:10]}"
        if combined == "success":
            return True, "duplicate: this SHA is already green"
        if docs_only(push_files):
            return True, f"docs-only push ({len(push_files)} files, all prose)"
    return False, "fan out"


_SCHEMES = ("token", "basic", "bearer")

def _fetch(api, repo, path, token, scheme):
    auth = (f"token {token}" if scheme == "token"
            else f"Bearer {token}" if scheme == "bearer"
            else "Basic " + base64.b64encode(f"x-access-token:{token}".encode()).decode())
    req = urllib.request.Request(f"{api}/repos/{repo}{path}", headers={"Authorization": auth})
    with urllib.request.urlopen(req, timeout=15) as r:
        return json.load(r)


def get_json(api, repo, path, token):
    """Try the auth shapes a job token may need; remember the one that works."""
    tried = _SCHEMES[_SCHEMES.index(get_json.scheme):] + [s for s in _SCHEMES if s != get_json.scheme]
    last = None
    for scheme in tried:
        try:
            out = _fetch(api, repo, path, token, scheme)
            get_json.scheme = scheme
            return out
        except Exception as e:                                   # fail-open
            last = e
    print(f"ci_plan: GET {path} failed: {last}")
    return None


get_json.scheme = "token"


def pr_files(api, repo, n, token):
    names, page = [], 1
    while page <= 20:
        rows = get_json(api, repo, f"/pulls/{n}/files?limit=50&page={page}", token)
        if rows is None:
            return None
        names += [r.get("filename", "\x00") for r in rows]
        if len(rows) < 50:
            return names
        page += 1
    return None                                              # too big to classify


def push_files(api, repo, before, sha, token):
    d = get_json(api, repo, f"/compare/{before}...{sha}", token)
    if not d or d.get("files") is None:
        return None
    return [r.get("filename", "\x00") for r in d["files"]]


def main(argv):
    a = dict(zip(argv[1::2], argv[2::2]))

    def arg(k):
        return a.get("--" + k) or ""

    event, sha = arg("event"), arg("sha")
    api, repo, token = arg("api"), arg("repo"), arg("token")
    pr, before = arg("pr"), arg("before")
    branch = arg("ref").removeprefix("refs/heads/") if arg("ref").startswith("refs/heads/") else ""

    pf = pr_files(api, repo, pr, token) if event == "pull_request" and pr else None
    uf = push_files(api, repo, before, sha, token) if event == "push" and before else None
    head = (pr and event == "pull_request"
            and (get_json(api, repo, f"/pulls/{pr}", token) or {}).get("head", {}).get("sha"))
    tip = (branch and event == "push"
           and (get_json(api, repo, f"/branches/{branch}", token) or {}).get("commit", {}).get("id"))
    comb = (event == "push"
            and (get_json(api, repo, f"/commits/{sha}/status", token) or {}).get("status"))

    skip, reason = decide(event, sha, pr_files=pf, push_files=uf,
                          pr_head=head, branch_tip=tip, combined=comb)
    print(f"ci_plan: event={event} sha={sha[:10]} skip_lanes={str(skip).lower()} — {reason}")
    out = arg("output")
    if out:
        with open(out, "a", encoding="utf-8") as fh:
            fh.write(f"skip_lanes={str(skip).lower()}\nreason={reason}\n")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
