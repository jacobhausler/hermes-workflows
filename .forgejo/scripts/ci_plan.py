#!/usr/bin/env python3
"""Decide whether this run's 16-lane fan-out is worth paying for (est-mwm7b.8).

This build's Forgejo honours `cancel-in-progress` only for CONCURRENT runs
(user-facing POST .../cancel answers 404), and every measured duplicate pass
here arrived 7-33 minutes after its twin — long after the 3.8-minute pass
finished — so supersession had nothing to cancel and each doomed or already
verified tree paid a full 18-alloc pass anyway (est-mwm7b.8 census). The
preflight job runs this script BEFORE the matrix is dispatched; the matrix
and plugin-contract are `needs`-gated on the preflight, so a
`skip_lanes=true` verdict costs this one alloc instead of the fan-out.

Skip the fan-out when it verifies nothing or verifies the wrong tree:
  - superseded: the PR head (or branch tip) has already moved past this SHA,
                read from `git ls-remote refs/pull/<n>/head` — job tokens
                cannot read the pulls API on this build, so the tip question
                gets a git answer (the API probes stay as fail-open fallbacks
                for a future token that can read them);
  - duplicate:  on a push, this SHA's combined status is already success
                (a re-pushed or webhook-replayed commit);
  - docs_only:  every changed file is prose (`*.md` or `docs/**`), taken from
                a two-dot `git diff` against the event payload's base — the
                pack/scrub/tag-audit legs in the preflight already cover
                docs, and the suite reads no docs surface that a prose line
                can redden outside the drift tables (which any code amend
                re-checks within one step).
Everything else — and every missing, unreachable or malformed answer — runs
the fan-out (fail-open: a dead probe costs a pass, never a missing gate).

Reads only the job's own token and the forge's REST API; stdlib only.
`decide()` is pure so tests/test_forgejo_ci_mwm7b.py can pin the verdict
table without a server.
"""
import base64
import json
import os
import subprocess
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


def dig(obj, *keys):
    """Nested dict walk that tolerates any wrong-shaped reply (fail-open)."""
    for k in keys:
        if not isinstance(obj, dict):
            return None
        obj = obj.get(k)
    return obj if isinstance(obj, str) else None

def _redact(text, token):
    """Keep the token out of the fail-open echo (est-mwm7b.22).

    Used by `get_json`'s failure print only — `ls_remote_sha` never calls it: it
    swallows the subprocess error and stays silent on every channel. A
    CR/LF-bearing token dies in http.client's header validation with
    ValueError('Invalid header value ...'), whose repr carries the bytes
    repr-escaped, so the escaped form is scrubbed as well as the raw one. The
    Basic shape's base64 value is scrubbed too, but that arm is defensive only:
    no reachable urllib exception echoes the Basic value (est-mwm7b.24 FU-2).
    Values under 4 chars are test fixtures, not secrets: substring-scrubbing
    them would mangle the message the echo exists to give."""
    b64 = base64.b64encode(f"x-access-token:{token}".encode()).decode()
    for val in (token, b64):
        if len(val) < 4:
            continue
        for form in (val, ascii(val).strip("'\"")):
            text = text.replace(form, "<redacted>")
    return text


def _fetch(api, repo, path, token, scheme):
    auth = (f"token {token}" if scheme == "token"
            else f"Bearer {token}" if scheme == "bearer"
            else "Basic " + base64.b64encode(f"x-access-token:{token}".encode()).decode())
    req = urllib.request.Request(f"{api}/repos/{repo}{path}", headers={"Authorization": auth})
    with urllib.request.urlopen(req, timeout=15) as r:
        return json.load(r)


_STATE = {"scheme": "token"}


def get_json(api, repo, path, token):
    """Try the auth shapes a job token may need; remember the one that works.
    Never raises: a failed probe means 'we cannot prove this SHA doomed'."""
    cur = _STATE["scheme"]
    start = _SCHEMES.index(cur) if cur in _SCHEMES else 0
    tried = list(_SCHEMES[start:]) + list(_SCHEMES[:start])
    last = None
    for scheme in tried:
        try:
            out = _fetch(api, repo, path, token, scheme)
            _STATE["scheme"] = scheme
            return out
        except Exception as e:                                   # fail-open
            last = e
    print(f"ci_plan: GET {path} failed: "
          f"{_redact(f'{type(last).__name__}: {last}', token)}")
    return None


def pr_files(api, repo, n, token):
    names, page = [], 1
    while page <= 20:
        rows = get_json(api, repo, f"/pulls/{n}/files?limit=50&page={page}", token)
        if not isinstance(rows, list) or any(not isinstance(r, dict) for r in rows):
            return None                                          # wrong shape = cannot classify
        names += [r.get("filename", "\x00") for r in rows]
        if len(rows) < 50:
            return names
        page += 1
    return None                                              # too big to classify


def push_files(api, repo, before, sha, token):
    d = get_json(api, repo, f"/compare/{before}...{sha}", token)
    if not isinstance(d, dict) or not isinstance(d.get("files"), list) \
            or any(not isinstance(r, dict) for r in d["files"]):
        return None
    return [r.get("filename", "\x00") for r in d["files"]]


def event_files(sha):
    """This change's file list from git itself.

    The job token cannot read the pulls API on this build, so the docs-only
    verdict must not depend on it: the event payload carries the PR base (or
    the pre-push tip for pushes), and a two-dot `git diff` between two fetched
    tips needs no history. Any missing piece answers None = cannot classify.
    """
    p = os.environ.get("GITHUB_EVENT_PATH", "")
    try:
        with open(p, encoding="utf-8") as fh:
            payload = json.load(fh)
    except Exception:
        return None
    if "pull_request" in payload:
        base = ((payload.get("pull_request") or {}).get("base") or {}).get("sha") or ""
    else:
        base = payload.get("before") or ""
    if len(base) != 40 or base.strip("0") == "" or base == sha:
        return None
    try:
        subprocess.run(["git", "fetch", "-q", "--depth=1", "origin", base],
                       check=True, timeout=60)
        out = subprocess.run(["git", "diff", "--name-only", base, sha],
                             capture_output=True, text=True, check=True, timeout=30).stdout
    except Exception:
        return None
    return out.splitlines() or None


def ls_remote_sha(server, repo, token, ref):
    """Current tip of one remote ref via git auth (the job token's own route).

    `refs/pull/<n>/head` answers 'has this PR head moved past the run?', and
    `refs/heads/<b>` the same for a push — neither needs the pulls API, which
    this build's job tokens cannot read.
    """
    auth = base64.b64encode(f"x-access-token:{token}".encode()).decode()
    try:
        out = subprocess.run(
            ["git", "-c", f"http.extraHeader=Authorization: Basic {auth}",
             "ls-remote", f"{server}/{repo}.git", ref],
            capture_output=True, text=True, check=True, timeout=30).stdout
    except Exception:
        return None
    lines = out.splitlines()
    return lines[0].split("\t")[0].strip() or None if lines and lines[0].strip() else None


def main(argv):
    a = dict(zip(argv[1::2], argv[2::2]))

    def arg(k):
        return a.get("--" + k) or ""

    event, sha = arg("event"), arg("sha")
    api, repo, token = arg("api"), arg("repo"), arg("token")
    pr, before = arg("pr"), arg("before")
    branch = arg("ref").removeprefix("refs/heads/") if arg("ref").startswith("refs/heads/") else ""

    ef = event_files(sha)
    pf = ef if ef is not None else (
        pr_files(api, repo, pr, token) if event == "pull_request" and pr else None)
    uf = ef if ef is not None else (
        push_files(api, repo, before, sha, token) if event == "push" and before else None)
    ref = (f"refs/pull/{pr}/head" if pr and event == "pull_request"
           else f"refs/heads/{branch}" if branch and event == "push" else None)
    tip_ref = ls_remote_sha(arg("server"), repo, token, ref) if ref else None
    head = tip_ref or (dig(get_json(api, repo, f"/pulls/{pr}", token), "head", "sha")
                       if pr and event == "pull_request" else None)
    tip = tip_ref or (dig(get_json(api, repo, f"/branches/{branch}", token), "commit", "id")
                      if branch and event == "push" else None)
    comb = dig(get_json(api, repo, f"/commits/{sha}/status", token), "status") \
        if event == "push" else None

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
