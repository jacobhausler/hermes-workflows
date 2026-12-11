#!/usr/bin/env python3
"""pr_tag_audit.py — release-time gate for `(open PR #NN)` doc tags.

Docs that describe UNMERGED behavior carry an `(open PR #NN)` tag (see
tests/test_docs_surface_drift.py for the README action-table half of the same
law). A tag that only a human remembers to age is a definition that rots in
prose: when the PR merges, the tag must be rewritten to shipped-in-vX. This
script makes the aging mechanical — run it in the release/pack step.

FAILS CLOSED:
  - any tag whose PR is MERGED or CLOSED -> exit 1, with file:line and the
    rewrite owed (`(shipped in vX)` / remove for closed-without-merge);
  - INVERSE (est-4vnq finding 2): an `(open PR #NN)` tag on a README action-table
    row whose action IS dispatched by the door's actual ACTIONS dict -> exit 1,
    even while that PR is open. The state check alone let a shipped `run` row
    tagged `(open PR #47)` print `OK — 8 tagged line(s)` / exit 0 (observed on
    base f83e5d0); the tag claims "not shipped" and the executed door proves
    it is. A shipped-row tag is decidable OFFLINE, so it outranks unverifiability:
    exit 1 even when gh is missing (observed old shape: uncaught
    `FileNotFoundError: [Errno 2] No such file or directory: 'gh'` / exit 1).
  - a tag whose PR state cannot be verified (no gh, no auth, unknown repo) ->
    exit 2, printing every tagged file:line and PR number so a no-gh dev still
    gets the diagnostics; an unverifiable tag is an unaged tag.

Exit 0 only when every documented open-PR tag points at a PR that is, in fact,
still open AND no dispatched action claims unshipped. Usage:
  python3 scripts/pr_tag_audit.py [--repo owner/name] [--forge SERVER_URL]
  python3 scripts/pr_tag_audit.py --retire   # shrink the GitHub-era snapshot

PR state comes from `gh pr view` by default. With `--forge SERVER_URL` it comes
from that Forgejo/Gitea server's REST API instead (`GET
/api/v1/repos/<owner>/<name>/pulls/<n>`), authenticated with the FORGE_TOKEN
environment variable when set; no gh is needed. A forge CI job passes its own
server URL, repository and job token, so the audit reads the forge's PRs with
nothing broader than that job's token. Any HTTP or network failure is an
unverifiable tag (exit 2), named with the status it got.

TWO-FORGE PROVENANCE (est-mwm7b.9): when trunk moved to the forge on
2026-12-08, that forge's PR numbering restarted at #1, so a tag names either a
GitHub-era PR (minted before the cutover) or a forge-era one — and the forge
answers a GitHub-era number with HTTP 404, which is "not this forge's PR",
never "closed". Provenance is read from a committed snapshot,
scripts/pr_tag_inventory.json: GitHub-era tag numbers with the GitHub state
read at commit time via `gh pr view N --repo <owner>/<name> --json
state,mergedAt` and the read date. A tag listed there resolves from the
snapshot (no GitHub credential in forge CI — owner ruling); a tag not listed
keeps the live read above. The snapshot answers ONLY under --forge: the missing
GitHub credential is the fact it encodes, and on the GitHub path the live read
is available and fresher, so the audit never answers from the snapshot there —
a live `gh pr view` outranks an as-of-date entry, a snapshot OPEN cannot launder
a merge, a snapshot MERGED cannot age a live PR (est-mwm7b.11 FU-1). The
snapshot is still READ on that path: a malformed file or an unusable entry still
fails closed on both paths (exit 2, naming the entry), so what the GitHub path
takes from it is validity, never state (est-mwm7b.15 FU-2). Under
--forge the snapshot answers only against the forge's affirmative 404 ("not this
forge's PR"), so the repo must resolve on that path: any other forge failure is
an unread state, and an unread state has never proven the entry's number absent
from the forge. A malformed snapshot makes every tag unverifiable
(exit 2, fail closed like no-gh). A snapshot OPEN is an as-of-date reading: it
goes stale silently when the PR later closes, so the aging commit that rewrites
the doc line deletes the entry — or run --retire below. --retire is the
one-command shrink: it drops every entry whose tag no longer appears in the
scanned docs, drops a non-numeric key (such a key poisons the whole snapshot,
so keeping it made --retire unable to repair the state — FU-4), and rewrites the
file (REFUSED, exit 2, on a malformed snapshot — it never clobbers data it could
not parse). Number collisions (one integer, a PR on each forge) are REFUSED:
that is the 404 rule above read the other way, so a number that resolves on both
forges fails closed as the ambiguous doc line it is — drop the snapshot entry or
reword the tag to name the forge PR (FU-3). The snapshot is source-only
(deliberately not in pack.py's include list): release-tooling data, not plugin
runtime.
"""
import importlib.util
import json
import os
import re
import subprocess
import sys
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCAN = ["README.md", "SKILL.md", "AGENTS.md", "CONTRIBUTING.md", "INSTALL.md",
        "CHANGELOG.md"] + [str(p.relative_to(ROOT)) for p in
                          (ROOT / "references").glob("*.md")]
# 'open PR #47', 'open PRs #47/#79', and '(open PR #84)' bolded variants
TAG_RE = re.compile(r"open PRs?\s+((?:#\d+)(?:[/:,\s-]*#\d+)*)")
NUM_RE = re.compile(r"#(\d+)")
# The README action-table half: rows under the tool-section anchor, first
# backticked token = the action the row claims. Same anchors as
# tests/test_docs_surface_drift.py — keep the pair in step.
TABLE_ANCHOR = "## The `workflow` tool"
TABLE_END = "Plus a `/wf`"
INVENTORY = ROOT / "scripts" / "pr_tag_inventory.json"
INVENTORY_SCHEMA = 1
CUTOVER = "2026-12-08"  # trunk moved to the forge; its PR counter restarted at #1
# The forge's affirmative "no PR of this number HERE" answer (HTTP 404), as
# forged below. state() may trust a snapshot entry only against THIS face
# (est-mwm7b.11 FU-3): any other forge failure is an unread state, and an unread
# state has never proven the snapshot's number absent from the forge.
FORGE_ABSENT_PREFIX = "forge answered HTTP 404"


def forge_reports_absent(why: str) -> bool:
    """True when a forge failure reason is the 404 'not this forge's PR' face."""
    return why.startswith(FORGE_ABSENT_PREFIX)


def dispatched_actions() -> set:
    """ACTUAL dispatch keys from the executed door (finding 1 / R6): executing
    beats regex-scanning source, which stayed green while a callable lived in
    ACTIONS with no README row. A door that will not execute is fail-closed:
    the drift pin hard-fails on the same shape, so the audit never skips."""
    spec = importlib.util.spec_from_file_location("_pr_tag_audit_door", ROOT / "__init__.py")
    if spec is None or spec.loader is None:
        raise RuntimeError(f"door not loadable from {ROOT / '__init__.py'}")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    actions = getattr(mod, "ACTIONS", None)
    if not isinstance(actions, dict) or not actions:
        raise RuntimeError(f"{ROOT / '__init__.py'}: no non-empty ACTIONS dict")
    return set(actions)


def shipped_tagged_rows() -> list:
    """(action, line_no) for every README action-table row that carries an
    open-PR tag while its action is actually dispatched. line_no is the ABSOLUTE
    README.md line so the diagnostic is directly openable."""
    lines = (ROOT / "README.md").read_text(encoding="utf-8").splitlines()
    dispatched = dispatched_actions()
    anchor = next((i for i, l in enumerate(lines) if TABLE_ANCHOR in l), None)
    end = next((i for i, l in enumerate(lines) if l.startswith(TABLE_END) and i > (anchor or -1)),
               len(lines))
    if anchor is None:
        raise RuntimeError(f"README.md lost the {TABLE_ANCHOR!r} section")
    bad = []
    for i in range(anchor + 1, end):
        m = re.match(r"^\|\s*`([a-z_]+)`\s*\|", lines[i].strip())
        if m and m.group(1) in dispatched and TAG_RE.search(lines[i]):
            bad.append((m.group(1), i + 1))
    return bad


def resolve_repo(argv_repo: str | None) -> str | None:
    if argv_repo:
        return argv_repo
    for remote in ("upstream", "origin"):
        try:
            r = subprocess.run(["git", "-C", str(ROOT), "remote", "get-url", remote],
                               capture_output=True, text=True)
        except FileNotFoundError:
            return None  # no git: the --repo argument is the documented fallback
        m = re.search(r"[:/]([\w.-]+/[\w.-]+?)(?:\.git)?/?$", r.stdout.strip())
        if r.returncode == 0 and m:
            return m.group(1)
    return None


def parse_argv(argv: list) -> tuple:
    """(--repo value, --forge value, --retire flag); value flags take the next
    word, any order; --retire is the offline shrink mode (no value)."""
    opts = {"--repo": None, "--forge": None}
    retire = False
    for i, word in enumerate(argv):
        if word == "--retire":
            retire = True
        elif word in opts and i + 1 < len(argv):
            opts[word] = argv[i + 1]
    return opts["--repo"], opts["--forge"], retire


def forge_state(server: str, repo: str, n: int, token: str | None) -> tuple:
    """(OPEN|MERGED|CLOSED, None) from a Forgejo/Gitea pulls read, or
    (None, why) when the state cannot be read: an unread state is never a guess."""
    url = f"{server.rstrip('/')}/api/v1/repos/{repo}/pulls/{n}"
    headers = {"Accept": "application/json"}
    if token:
        headers["Authorization"] = f"token {token}"
    try:
        with urllib.request.urlopen(urllib.request.Request(url, headers=headers), timeout=30) as resp:
            pr = json.load(resp)
    except urllib.error.HTTPError as exc:
        if exc.code == 404:
            # est-mwm7b.9: a 404 on the forge is "not this forge's PR" — the
            # forge restarted numbering at #1 at the 2026-12-08 cutover, so a
            # GitHub-era number cannot exist there. Name the remedy, never the
            # closed/does-not-exist conflation.
            return None, (f"{FORGE_ABSENT_PREFIX} — no PR of this number on the forge; if the "
                          f"tag predates the {CUTOVER} trunk cutover it is GitHub-era and needs a "
                          f"{INVENTORY.name} entry")
        return None, f"forge answered HTTP {exc.code}"
    except (urllib.error.URLError, OSError, ValueError) as exc:
        return None, f"forge unreadable: {type(exc).__name__}"
    if not isinstance(pr, dict):
        return None, "forge reply is not a PR object"
    if pr.get("merged") is True:
        return "MERGED", None
    state = str(pr.get("state", "")).upper()
    if state in ("OPEN", "CLOSED"):
        return state, None
    return None, f"forge reply has no usable state ({pr.get('state')!r})"


def inventory_data() -> tuple:
    """Parse the GitHub-era snapshot into ({int: (STATE, checked)},
    {int: why}, file_why). A missing file is an empty snapshot — the
    pre-two-forges behavior, never an error. file_why set means the snapshot is
    malformed: every tag becomes unverifiable (exit 2, fail closed), because a
    broken snapshot cannot claim to have checked anything. A single entry's
    defect marks only that number unusable."""
    if not INVENTORY.is_file():
        return {}, {}, None
    try:
        raw = json.loads(INVENTORY.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        return {}, {}, f"{type(exc).__name__}: {exc}"
    if (not isinstance(raw, dict) or raw.get("schema") != INVENTORY_SCHEMA
            or not isinstance(raw.get("tags"), dict)):
        return {}, {}, "no schema=1 'tags' object"
    states, unusable = {}, {}
    for key, entry in raw["tags"].items():
        m = re.fullmatch(r"\d+", str(key))
        if not m:
            return {}, {}, f"tag key {key!r} is not a PR number"
        n = int(m.group(0))
        if not isinstance(entry, dict):
            unusable[n] = "entry is not an object"
            continue
        st = str(entry.get("state", "")).upper()
        if st not in ("OPEN", "MERGED", "CLOSED"):
            unusable[n] = f"state {entry.get('state')!r} not OPEN|MERGED|CLOSED"
            continue
        states[n] = (st, str(entry.get("checked", "?")))
    return states, unusable, None


def do_retire(hits: list) -> int:
    """--retire: drop every snapshot entry whose (open PR #NN) tag no longer
    appears in the scanned docs, and rewrite the file. Offline, idempotent,
    self-cleaning — the snapshot shrinks on its own as tags age out, so the
    GitHub-era surface can never accrete. A malformed snapshot is REFUSED
    (exit 2), never clobbered. A non-numeric key is REPAIRED, not kept
    (est-mwm7b.11 FU-4): inventory_data reads the whole snapshot as malformed on
    such a key, so keeping it meant --retire could never repair the state it
    names — every tag stayed unverifiable."""
    if not INVENTORY.is_file():
        print(f"pr_tag_audit --retire: no {INVENTORY.relative_to(ROOT)} — nothing to retire")
        return 0
    try:
        raw = json.loads(INVENTORY.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        print(f"pr_tag_audit --retire: REFUSED — {INVENTORY.relative_to(ROOT)} is malformed "
              f"({type(exc).__name__}: {exc}); the file was left untouched")
        return 2
    if (not isinstance(raw, dict) or raw.get("schema") != INVENTORY_SCHEMA
            or not isinstance(raw.get("tags"), dict)):
        print(f"pr_tag_audit --retire: REFUSED — {INVENTORY.relative_to(ROOT)} has no "
              f"schema=1 'tags' object; the file was left untouched")
        return 2
    referenced = {n for _, _, nums in hits for n in nums}
    keep, dropped, repaired = {}, [], []
    for key, entry in raw["tags"].items():
        m = re.fullmatch(r"\d+", str(key))
        if not m:
            repaired.append(str(key))  # a defect, not a tag: no numeric tag can
            continue                    # ever name it, so it can never age out
        if int(m.group(0)) not in referenced:
            dropped.append(int(m.group(0)))
        else:
            keep[key] = entry
    out = dict(raw)
    out["schema"] = INVENTORY_SCHEMA
    out["tags"] = keep
    INVENTORY.write_text(json.dumps(out, indent=2) + "\n", encoding="utf-8")
    dropped.sort()   # TOTAL order: ascending PR number — a deterministic report line
    repaired.sort()  # TOTAL order: lexicographic by key — same reason
    names = ", ".join(f"#{n}" for n in dropped) if dropped else "none"
    fixed = ("; repaired non-numeric key(s) " + ", ".join(repr(k) for k in repaired)
             if repaired else "")
    print(f"pr_tag_audit --retire: dropped {len(dropped)} entry(ies) ({names}); "
          f"{len(keep)} remain{fixed} — snapshot at {INVENTORY.relative_to(ROOT)}")
    return 0


def main() -> int:
    argv_repo, forge, retire = parse_argv(sys.argv[1:])
    # OFFLINE-decidable phases FIRST (adversary R8 @ bd5ed44): a shipped-row lie
    # and the tag inventory are decidable without repo resolution or gh, so they
    # must run BEFORE resolve_repo — otherwise a bare invocation (no --repo, no
    # git) returned the generic exit-2 "cannot resolve the GitHub repo" while an
    # unconditional FAIL sat below it (reproduced at bd5ed44: shipped `run` row
    # tagged (open PR #47), PATH=, bare -> exit 2 naming only repo resolution;
    # the identical fixture with --repo -> exit 1 naming README.md:line).
    hits = []  # (file, line_no, pr_numbers)
    for rel in SCAN:
        path = ROOT / rel
        if not path.is_file():
            continue
        for i, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
            for m in TAG_RE.finditer(line):
                nums = [int(n) for n in NUM_RE.findall(m.group(1))]
                if nums:
                    hits.append((rel, i, nums))
    if retire:
        return do_retire(hits)
    # INVERSE direction (offline-decidable): a dispatched action whose
    # README row claims unshipped is a lie the executed door proves, whether or
    # not gh exists and whether or not the repo resolves. Proven red on base
    # f83e5d0: shipped `run` + (open PR #47) printed `OK — 8 tagged line(s)` /
    # exit 0.
    try:
        shipped = shipped_tagged_rows()
    except Exception as exc:  # noqa: BLE001 — fail closed: an unauditable surface is a dirty surface
        print(f"pr_tag_audit: FAIL — cannot read the shipped/unshipped surface: {type(exc).__name__}: {exc}")
        return 1
    for action, line_no in shipped:
        print(f"README.md:{line_no}: action `{action}` is dispatched by ACTIONS but its row carries "
              f"(open PR #NN) — shipped: drop the tag (inverse of the doc-only rule)")
    if shipped:
        print(f"pr_tag_audit: FAIL — {len(shipped)} shipped action(s) tagged as unshipped")
        return 1
    if not hits:
        print("pr_tag_audit: no open-PR doc tags — nothing to age")
        return 0

    def print_unverifiable(why: str) -> None:
        for rel, line_no, nums in hits:
            tag = "/".join(f"#{n}" for n in nums)
            print(f"{rel}:{line_no}: tag says open, PR {tag} — cannot verify state ({why}) — fail closed")
        print(f"pr_tag_audit: FAIL-CLOSED — {len(hits)} unverifiable tag(s)")

    inventory, inv_unusable, inv_why = inventory_data()
    if inv_why:
        # est-mwm7b.9: a snapshot we cannot trust answers NOTHING — every tag
        # it might have covered is unverifiable, named.
        print_unverifiable(f"GitHub-era snapshot {INVENTORY.name} is malformed — {inv_why}")
        return 2
    repo = resolve_repo(argv_repo)
    state_cache: dict[int, str | None] = {}
    why_cache: dict[int, str] = {}
    inv_resolved: dict[int, str] = {}
    gh_missing = False
    forge_token = os.environ.get("FORGE_TOKEN") or None

    def live_state(n: int) -> str | None:
        """The LIVE answer for this invocation's source: the --forge pulls read,
        else `gh pr view`. A failure names itself in why_cache (or raises the
        gh_missing flag) and answers None — an unread state is never a guess."""
        nonlocal gh_missing
        if repo is None:
            # per-tag diagnostics promise (finding 3) — the live read needs a
            # repo. Under --forge that reaches the snapshot too: the entry
            # answers only against the forge's 404, so an unresolved repo is an
            # unread state, never a proven absence (FU-3).
            why_cache[n] = "repo unresolved: no --repo and no git remote; pass --repo owner/name"
            return None
        if n not in state_cache:
            if forge:
                state_cache[n], why = forge_state(forge, repo, n, forge_token)
                if why:
                    why_cache[n] = why
            else:
                if gh_missing:
                    return None
                try:
                    r = subprocess.run(["gh", "pr", "view", str(n), "--repo", repo,
                                        "--json", "state,mergedAt", "-q",
                                        'if (.mergedAt != null and .mergedAt != "") then "MERGED" else .state end'],
                                       capture_output=True, text=True)
                except FileNotFoundError:
                    # the docstring promise: missing gh is exit 2 with named
                    # diagnostics, never an uncaught traceback / exit 1 (finding 3,
                    # observed on base f83e5d0 with PATH devoid of gh)
                    gh_missing = True
                    return None
                state_cache[n] = r.stdout.strip() if r.returncode == 0 else None
        return state_cache[n]

    def state(n: int) -> str | None:
        if n in inv_unusable:
            # FU-2: one defective entry marks exactly that number unverifiable —
            # even while the live source answers OPEN for it. The guard stays on
            # BOTH paths: refusing is fail-closed, so a broken entry can neither
            # launder a merge nor go unnoticed on the path that has a credential.
            why_cache[n] = f"GitHub-era snapshot entry unusable ({inv_unusable[n]})"
            return None
        if not forge:
            # FU-1 (est-mwm7b.11): the snapshot is a no-GitHub-credential device,
            # so a listed entry answers ONLY under --forge. On the GitHub path the
            # live read is available and fresher: an entry minted as OPEN must not
            # outrank the merge that happened after the snapshot was taken.
            return live_state(n)
        if n in inventory:
            s, checked = inventory[n]
            live = live_state(n)
            if live is not None:
                # FU-3: the forge restarted numbering at #1 at CUTOVER, so one
                # integer can be a PR on EACH forge. Answering GitHub-era there
                # hid a forge merge behind a stale OPEN; the doc line is
                # ambiguous, so refuse the number instead of picking a forge.
                why_cache[n] = (f"#{n} resolves on both forges — the GitHub-era snapshot says "
                                f"{s} (read {checked}) and the forge says {live}; the doc line is "
                                f"ambiguous: drop the {INVENTORY.name} entry or reword the tag "
                                f"to name the forge PR")
                return None
            if not forge_reports_absent(why_cache.get(n, "")):
                # Only the forge's affirmative "not this forge's PR" lets the
                # snapshot answer. Any other failure is an unread state, and an
                # unread state proves nothing about the entry's number.
                return None
            # Provenance = membership: the entry was minted GitHub-era and the
            # forge confirms it has no such PR, so the GitHub state read at
            # commit time answers, not the 404.
            inv_resolved[n] = checked
            return s
        return live_state(n)

    problems, unverifiable = [], []
    for rel, line_no, nums in hits:
        for n in nums:
            s = state(n)
            if s is None:
                unverifiable.append((rel, line_no, n))
            elif s != "OPEN":
                problems.append((rel, line_no, n, s))
    for rel, line_no, n in unverifiable:
        if forge:
            why = why_cache.get(n, "forge unreadable")
        else:
            why = why_cache.get(n) or ("gh binary not on PATH" if gh_missing
                                       else "gh unavailable/unauthenticated?")
        print(f"{rel}:{line_no}: tag says open, PR #{n} — cannot verify state ({why}) — fail closed")
    for rel, line_no, n, s in problems:
        owed = "(shipped in vX)" if s == "MERGED" else "remove (closed without merge)"
        src = (f" (GitHub-era tag: snapshot state read {inv_resolved[n]})"
               if n in inv_resolved else "")
        print(f"{rel}:{line_no}: tag says open, PR #{n} is {s} — rewrite to {owed}{src}")
    if unverifiable:
        print(f"pr_tag_audit: FAIL-CLOSED — {len(unverifiable)} unverifiable tag(s)")
        return 2
    if problems:
        print(f"pr_tag_audit: FAIL — {len(problems)} stale tag(s) must age before release")
        return 1
    note = (f" — {len(inv_resolved)} resolved from the GitHub-era snapshot"
            if inv_resolved else "")
    print(f"pr_tag_audit: OK — {len(hits)} tagged line(s), every referenced PR still open{note}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
