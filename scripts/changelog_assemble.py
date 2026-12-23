#!/usr/bin/env python3
"""changelog_assemble.py — one changelog fragment per PR, assembled mechanically.

WHY THIS FILE EXISTS. `CHANGELOG.md` is one file every lane edits at one anchor
(the top of `## Unreleased`). N concurrent PRs therefore guarantee N conflicts on
one hunk, and every merge that lands invalidates the other N-1 branches — measured
on the merge-assist queue of 2026-10-22: 12 of 15 open PRs were CONFLICTING, and
`CHANGELOG.md` was one of the conflicted files in 11 of those 12; in 8 of them it
was the ONLY conflict. That is a turnstile, not a merge queue: reviewers wait on
an author-side rebase whose only content is other people's prose.

The fix is disjoint write surfaces: a lane writes `changelog.d/<key>.md`, a path no
other lane can choose, and the ONE writer of `CHANGELOG.md` becomes this script,
run once at release. Nothing else changes: the assembled block is byte-compatible
with the hand-written style (one bullet per entry, two-space continuation).

VERBS
  list  [--dir D]                print the assembled block; never writes. The
                                 bump floor (`next-version floor: v<next>` on
                                 stderr) rides along when a current version is
                                 resolvable.
  check [--dir D]                validate names + bodies; exit 1 on any violation
  plan  [--dir D] [--repo R] [--current V] [--adjudication-ledger F] [--json]
       the release DECIDER (see BUMP LAW): validates the directory, then reports
       version parity (plugin.yaml vs CODE_VERSION), tag uniqueness (the declared
       version and the computed floor against refs/tags AND origin, peeled), and
       the minimum next version computed from the fragments' bump classes. With
       --adjudication-ledger F, the ledger at F must carry no open row (see
       ADJUDICATION LEDGER). Exit 1 unless the cut may proceed — this is the
       line the release inventory reports, separate from the byte-hygiene lines.
  fold  [--dir D] [--changelog C] [--keep] [--archive] [--repo R] [--current V]
       [--release-version V]
       validate, then either stage entries under Unreleased (no release version)
       or fold them directly under the chosen version. A release fold replaces
       Unreleased if present; otherwise it inserts above the latest release.
       The release heading is read back before any fragment is unlinked.
       `--keep` leaves fragments in place. `--archive` starts moving whole older
       release blocks to the sibling archive; later folds continue rotation.
       A tag on origin or a local tag away from HEAD refuses a new fold. A
       local-only tag at HEAD reports how to resume publication without a fold.

NAMING  `<PR-number>.md` once the number exists, otherwise `<lane-token>.md`
        (stem = 2-6 digits, or a letter followed by 1-40 [A-Za-z0-9._-] chars).
        Ordering: numeric
        keys first, ascending, then the rest by key — so the assembled order is a
        function of the directory alone, never of filesystem walk order.
        Known limit (est-mwm7b.25 item 3): PR numbers are unique per repository
        only. When trunk moved to the forge on 2026-12-08 its counter restarted at
        #1, so a release block that mixes fragments from both eras puts the
        forge-era small numbers ahead of older GitHub-era ones (e.g. 3, 11, 25,
        939) — numeric order is no longer landing order across the cutover. The
        law is kept as written because a directory-deterministic order is what
        keeps concurrent lanes conflict-free, and the entries of one release
        block are a set of notes, not a timeline.
        A regular file in the directory with any other extension (dotfiles
        excepted) is a REFUSAL in `check`/`plan`/`fold`: the assembler only
        consumes `*.md`, so a wrong-extension fragment would otherwise vanish
        with no failure — the note lost and the release cut clean (wp-route-strip).

IDEMPOTENCE  publish the changelog before unlinking fragments. A retry consumes
        exact whole entries already in the target section, unless `--keep` was
        set; partial matches and historical duplicates still refuse. An empty fold
        writes nothing. The archive is written first so no crash can drop history.

ONE ENTRY PER FRAGMENT, prose only: no `##` heading, no nested list (a list marker
indented under another line — top-level bullet lines are legal: render re-indents
them to the two-space continuation; use `;` clauses if you prefer prose), no
conflict markers. `check` enforces exactly that and nothing more, and `fold` runs
the same refusals before inserting or consuming anything.

BUMP LAW (the machine-checkable versioning law; gauntlet-2 w2N-01/-03). A
fragment's FIRST line may be `bump: patch|minor|major`. The label decides
between patch and minor; without one the body's claim does. A breaking claim in
the body is major whatever the label says.
A line that IS exactly that header shape but sits below line 1 is REFUSED by
`check`/`fold` (est-sy342.97): the class is read from line 1 only, so a header
under the title would fold into the entry as literal prose (`bump: patch` in
the bullet) with its class silently read as patch. Prose that merely mentions a
bump — any line with more text than the bare header — stays legal.
Small features, a new graph key included, ship as patch: its
GRAPH_KEY_MIN_VERSION row names the release that first carries it. Declare minor
only for work the owner has opened the next minor for, and major for removal or
rename of a published contract that has users (references/operations.md lanes law). `plan` computes the minimum next version from the pending classes
(highest wins) and refuses a cut whose tag already exists, so the release number
is a fold output, not an unfalsifiable opinion; the owner gate stays on the
release ACT (never self-grant a major), not on the arithmetic. The bump line is
metadata: it never renders into the changelog entry.

ADJUDICATION LEDGER (the freeze leg). R4 of the release-sequence adjudication
binds the freeze: it refuses to tag while the adjudication ledger is nonzero.
`plan --adjudication-ledger F` makes that mechanical: parse the ledger at F and
refuse before any tag is created while a row is OPEN. A row is a line that, at
column 0 (optionally after a list marker and a `[ ]`/`[x]` checkbox), starts
with a row id `L-<digits>` at a word boundary — the shape the ruling names
("backlog rows L-1..L-N"). Indented lines under a header continue that row; the
first non-indented non-blank line ends it. A row is CLOSED when it carries a
recorded disposition: an `[x]` checkbox on the header or the word
"disposition"/"disposed" (case-insensitive) anywhere in the row text; any other
row is OPEN. A missing ledger or one with zero rows REFUSES — plan is the strict
gate and never reads an absent or empty file as a closed one. The check is
plan-only: `fold` stays runnable at 03:00Z in a lane clone, and the tag is cut
from a green plan, so the refusal lands before a tag name exists.

Stdlib only (repo rule 4c.7). Run: python3 scripts/changelog_assemble.py check
"""
from __future__ import annotations

import argparse
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
KEY_STEM = re.compile(r"^(?:[0-9]{1,6}|[A-Za-z][A-Za-z0-9._-]{1,40})$")
CONFLICT_MARK = re.compile(r"^(?:<{7}|={7}|>{7})(?:\s|$)")
HEADING = re.compile(r"^##\s")
NESTED_LIST = re.compile(r"^\s+[-*+](?:\s|$)")
BUMP_HEADER = re.compile(r"^bump:[ \t]*([A-Za-z]+)[ \t]*$")
BUMP_RANK = {"patch": 0, "minor": 1, "major": 2}
# Explicit claims only: the default for an unlabelled fragment, not a classifier for prose.
FEATURE_CLAIM = re.compile(
    r"^feat(?:\([^\n)]+\))?:|\bnew (?:top-level )?graph keys?\b|"
    r"\b(?:are|is) (?:now )?(?:an? )?(?:independent )?toggles?: (?:clicking|tapping)\b",
    re.IGNORECASE | re.MULTILINE,
)
BREAKING_CLAIM = re.compile(r"^(?:BREAKING[ -]CHANGE:|[\w-]+(?:\([^\n)]+\))?!:)", re.MULTILINE)
LEDGER_ROW = re.compile(r"^(?:[-*][ \t]*)?(?:\[([ xX])\][ \t]*)?(L-[0-9]+)\b")
LEDGER_DISPOSED = re.compile(r"disposi", re.IGNORECASE)

_CORE: dict = {}


def _core():
    """This repo's wfcommon — the ONE version grammar (version_tuple,
    CODE_VERSION, plugin_version). Import-once, None when unimportable: an
    unknown version is reported as unknown, never fabricated (rule 4c.8)."""
    if "mod" not in _CORE:
        try:
            import importlib.util
            spec = importlib.util.spec_from_file_location("_clga_wfcommon", ROOT / "wfcommon.py")
            assert spec is not None and spec.loader is not None
            mod = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(mod)
            _CORE["mod"] = mod
        except Exception:
            _CORE["mod"] = None
    return _CORE["mod"]

FRAG_SUFFIX = ".md"
FRAG_GLOB = "*" + FRAG_SUFFIX
README_NAME = "README.md"
SECTION = "## Unreleased"
UNRELEASED_HEADER = re.compile(r"^## Unreleased[ \t]*\r?$", re.M)
RELEASE_HEADER = re.compile(r"^## \[?(\d+\.\d+\.\d+)\]?(?=\s|$)", re.M)
RECENT_RELEASES = 5
ARCHIVE_NAME = "CHANGELOG-archive.md"
ARCHIVE_HEADER = "# Changelog archive\n\n<!-- doc-refs: historical — release-tree citations. -->\n\n"
ARCHIVE_POINTER = f"Older releases: [changelog archive]({ARCHIVE_NAME})."


class Violation(Exception):
    """A fragment or changelog shape that `check`/`fold` refuses."""


def fragments(dirn: Path) -> list[tuple[str, Path]]:
    """Every fragment in `dirn`, in assembled order (numeric first, ascending)."""
    out = []
    for p in sorted(dirn.glob(FRAG_GLOB)):
        if p.name == README_NAME:
            continue
        out.append((p.stem, p))
    return sorted(out, key=lambda kp: order_key(kp[0]))


def strays(dirn: Path) -> list[Path]:
    """Regular files in `dirn` that the `*.md` glob would silently skip.

    A fragment under any other extension (`x.removed`, `x.md.bak`, `x.txt`) is
    invisible to `fragments()`. A release then folds nothing for it, cuts clean,
    and the note is lost with no failure (wp-route-strip: v2.1.0's `.removed`
    fragment). Dot-prefixed files are filesystem metadata, not fragments.
    """
    return [p for p in sorted(dirn.iterdir())
            if p.is_file() and not p.name.startswith(".")
            and not p.name.endswith(FRAG_SUFFIX)]


def order_key(stem: str) -> tuple[int, int, str]:
    return (0, int(stem), "") if stem.isdigit() else (1, 0, stem)


def render(stem: str, body: str) -> str:
    """One entry: '- ' + first line, every later line re-indented to two spaces.

    Deliberately tolerant of however the author indented, so the assembled block
    depends only on the fragment's CONTENT. Returns "" for an empty fragment so
    callers can report it instead of emitting an empty bullet.
    """
    lines = [ln.rstrip() for ln in body.strip().splitlines()]
    lines = [ln for ln in lines if ln.strip() != ""]
    if not lines:
        return ""
    first = lines[0]
    for marker in ("- ", "* "):
        if first.startswith(marker):
            first = first[len(marker):]
            break
    out = ["- " + first.strip()]
    out += ["  " + ln.strip() for ln in lines[1:]]
    return "\n".join(out)


def split_bump(raw: str) -> tuple[str | None, str, str | None]:
    """(class, body-without-header, invalid-class-or-None) for one fragment.

    ONLY the first line is ever a header — `bump:` anywhere else is prose (the
    entry may legitimately talk about bumps). An unknown class keeps the line
    out of the body so the refusal names the file instead of publishing a bogus
    bullet; the caller fails it via violations(). A later line that matches the
    header EXACTLY is prose to this function but a leak: violations() refuses it
    (est-sy342.97), so the class cannot silently land on `patch` while the
    literal `bump: <class>` rides into the bullet."""
    lines = raw.splitlines()
    if lines:
        m = BUMP_HEADER.match(lines[0])
        if m:
            cls = m.group(1)
            body = "\n".join(lines[1:])
            if cls in BUMP_RANK:
                return cls, body, None
            return None, body, cls
    return None, raw, None


def entry(raw: str) -> str:
    """The changelog bullet for a fragment's raw bytes (bump header stripped)."""
    _cls, body, _bad = split_bump(raw)
    return render("", body)


def load(dirn: Path) -> list[tuple[str, str]]:
    """(key, rendered entry) for every fragment, in assembled order; '' = refused shape."""
    return [(stem, entry(p.read_text(encoding="utf-8"))) for stem, p in fragments(dirn)]


def _rendered(dirn: Path) -> list[tuple[str, str]]:
    """load(dirn) minus the refused ('') entries."""
    return [p for p in load(dirn) if p[1]]


def fragment_bump(body: str) -> str:
    """Minimum class evidenced by the body (independent of the header)."""
    prose = re.sub(r"^[ \t]*[-*+] ", "", body, flags=re.MULTILINE).strip()
    if BREAKING_CLAIM.search(prose):
        return "major"
    return "minor" if FEATURE_CLAIM.search(prose) else "patch"


def pending_bumps(dirn: Path) -> dict[str, str]:
    """Fragment key -> effective class: the label, else the body's claim; breaking wins."""
    out: dict[str, str] = {}
    for stem, p in fragments(dirn):
        cls, body, _bad = split_bump(p.read_text(encoding="utf-8"))
        claimed = fragment_bump(body)
        out[stem] = claimed if claimed == "major" else cls or claimed
    return out


def worst_bump(classes) -> str:
    """The class that floors the next release (highest rank wins); patch on empty."""
    best, rank = "patch", -1
    for c in classes:
        r = BUMP_RANK.get(c, 0)
        if r > rank:
            best, rank = c, r
    return best


def block(pairs: list[tuple[str, str]]) -> str:
    return "\n\n".join(text for _k, text in pairs if text)


def violations(dirn: Path) -> list[str]:
    """Every `check` failure as a line naming the file and the reason."""
    bad: list[str] = []
    seen_text: dict[str, str] = {}
    for path in strays(dirn):
        bad.append(f"{path.name}: unknown fragment extension (only .md fragments are "
                   f"consumed — rename to <key>.md or delete)")
    for stem, path in fragments(dirn):
        if not KEY_STEM.match(stem):
            bad.append(f"{path.name}: illegal fragment key (use <PR-number>.md or <lane-token>.md)")
        raw = path.read_text(encoding="utf-8")
        cls, body, bad_cls = split_bump(raw)
        if bad_cls is not None:
            bad.append(f"{path.name}: unknown bump class '{bad_cls}' (use bump: patch|minor|major)")
        if cls in ("patch", "minor") and fragment_bump(body) == "major":
            bad.append(f"{path.name}: bump: {cls} is below the fragment body's major floor")
        # est-sy342.97: a line that is EXACTLY the header shape below line 1 is a
        # misplaced header, not prose — split_bump would read the class as patch and
        # render the literal line into the bullet (nine leaked lines in the v2.5.1
        # fold; four fragments needed a hand move at the v2.6.0 fold). Refuse it, so
        # the author moves it to line 1 instead of the CHANGELOG shipping the token.
        _mis = [i for i, ln in enumerate(raw.splitlines()) if i and BUMP_HEADER.match(ln)]
        if _mis:
            bad.append(f"{path.name}: bump header on line {_mis[0] + 1} — the class is read "
                       "from line 1 only, so move it to line 1 (below the title it folds "
                       "into the entry as literal prose)")
        if body.strip() == "":
            bad.append(f"{path.name}: empty fragment (an entry or nothing — never a blank file)")
        saw_conflict = saw_heading = False  # one scan, first match per category
        for ln in raw.splitlines():
            if not saw_conflict and CONFLICT_MARK.match(ln):
                bad.append(f"{path.name}: conflict marker in a fragment (resolve the rebase, not the text)")
                saw_conflict = True
            if not saw_heading and HEADING.match(ln):
                bad.append(f"{path.name}: carries a '##' heading (a fragment is one entry, not a section)")
                saw_heading = True
            if saw_conflict and saw_heading:
                break
        body_lines = body.strip().splitlines()
        for ln in body_lines[1:]:
            if NESTED_LIST.match(ln):
                bad.append(f"{path.name}: nested list in a fragment (marker indented under another line — use ';' clauses)")
                break
        text = render("", body)
        if text and text in seen_text:
            bad.append(f"{path.name}: identical entry already contributed by {seen_text[text]}")
        elif text:
            seen_text[text] = path.name
    return bad


def _section_span(text: str, heading: re.Match[str]) -> tuple[int, int]:
    """Content offsets after a complete level-two heading line."""
    end_of_line = text.find("\n", heading.start())
    start = len(text) if end_of_line < 0 else end_of_line
    nxt = re.search(r"^##[ \t]+", text[start:], re.M)
    return start, start + (nxt.start() if nxt else len(text[start:]))


def _verified_release_span(text: str, version: str) -> tuple[int, int]:
    releases = list(RELEASE_HEADER.finditer(text))
    if (not releases or releases[0][1] != version
            or sum(m[1] == version for m in releases) != 1 or UNRELEASED_HEADER.search(text)):
        raise Violation(f"expected one newest ## {version} heading and no {SECTION} section")
    start, end = _section_span(text, releases[0])
    if text[releases[0].start():start].rstrip("\r") != f"## {version}" or not text[start:end].strip():
        raise Violation(f"expected a non-empty section with exact heading ## {version}")
    return start, end


def next_version(current: str | None, bump: str) -> str | None:
    """Minimum next release for the declared bump class, or None when the
    current version is unparseable (unknown, never invented). Release versions
    are triples; extra trailing precision is floored to the triple's legs."""
    core = _core()
    t = core.version_tuple(current) if core and current else None
    if not t:
        return None
    t = tuple(t) + (0,) * max(0, 3 - len(t))
    x, y, z = t[0], t[1], t[2]
    if bump == "major":
        return f"{x + 1}.0.0"
    if bump == "minor":
        return f"{x}.{y + 1}.0"
    return f"{x}.{y}.{z + 1}"


def _git(repo: Path, *args: str):
    try:
        return subprocess.run(["git", "-C", str(repo), *args],
                              capture_output=True, text=True, timeout=15)
    except (OSError, subprocess.SubprocessError):
        return None


def head_sha(repo: Path) -> str | None:
    r = _git(repo, "rev-parse", "HEAD")
    if r is not None and r.returncode == 0 and re.fullmatch(r"[0-9a-f]{40}", r.stdout.strip() or "x"):
        return r.stdout.strip()
    return None


def _local_tag(repo: Path, name: str):
    return _git(repo, "rev-parse", "--verify", "--quiet", f"refs/tags/{name}^{{}}")


def tag_state(name: str, repo: Path) -> dict:
    """Where release identity `name` already lives: state 'refs' / 'origin'
    (present, peeled commit carried), 'free' (PROVEN absent from both), or
    'unknown' (cannot prove — never reported as free; honest degradation).
    The peeled compare resolves annotated tags to their target commit, so
    'the tag points at exactly this tree' is decidable."""
    r = _git(repo, "rev-parse", "--git-dir")
    if r is None or r.returncode != 0:
        return {"state": "unknown", "peeled": None, "detail": f"{repo} is not a git repository"}
    ref = f"refs/tags/{name}"
    r = _local_tag(repo, name)
    if r is None or r.returncode not in (0, 1):
        return {"state": "unknown", "peeled": None, "detail": "local tag lookup failed"}
    local = ({"state": "refs", "peeled": r.stdout.strip(), "detail": f"local {ref}"}
             if r.returncode == 0 else None)
    # A published tag takes precedence: a matching local ref cannot prove absence on origin.
    r = _git(repo, "ls-remote", "origin", ref, f"{ref}^{{}}")
    if r is None or r.returncode != 0:
        detail = (r.stderr.strip()[:200] if r and r.stderr else "") or "git ls-remote origin failed"
        if local:
            return {**local, "origin_unverified": detail}
        return {"state": "unknown", "peeled": None, "detail": detail}
    plain = peeled = None
    for line in r.stdout.splitlines():
        if not line.strip():
            continue
        sha, found = line.split(maxsplit=1)
        if found == ref:
            plain = sha
        elif found == f"{ref}^{{}}":
            peeled = sha
    if plain is None and peeled is None:
        return local or {"state": "free", "peeled": None,
                         "detail": f"{name} absent from refs/tags and origin"}
    origin = {"state": "origin", "peeled": peeled or plain, "detail": f"origin {ref}"}
    if local and local["peeled"] != origin["peeled"]:
        origin["local_peeled"] = local["peeled"]
    return origin


def _floor_of(dirn: Path, cur: str | None) -> str | None:
    """The version the next cut must reach at least: next_version over the worst
    declared bump in `dirn`, or None when the current version is unknown or no
    fragment carries an entry (unknown, never invented)."""
    bumps = pending_bumps(dirn)
    if not (cur and bumps):
        return None
    return next_version(cur, worst_bump(bumps.values()))


def resolve_current(current: str | None) -> str:
    """plugin.yaml's version (the single source pack.py reads too) unless an
    explicit --current overrides it; '' when unreadable."""
    if current:
        return current
    core = _core()
    return core.plugin_version() if core else ""


def adjudication_state(path: Path) -> dict:
    """Parse one adjudication ledger per the ADJUDICATION LEDGER contract above.

    Never raises: an unreadable ledger rides as `error` so the decider prints a
    named refusal instead of crashing a 03:00Z cut. Returns
    {path, ids, open, error} — `ids` in file order, `open` the subset with no
    recorded disposition."""
    out: dict = {"path": str(path), "ids": [], "open": [], "error": None}
    try:
        text = path.read_text(encoding="utf-8")
    except OSError as exc:
        out["error"] = f"{exc.__class__.__name__}: {exc}"
        return out

    def close(row_id: str, closed: bool) -> None:
        out["ids"].append(row_id)
        if not closed:
            out["open"].append(row_id)

    cur_id: str | None = None
    cur_closed = False
    for ln in text.splitlines():
        m = LEDGER_ROW.match(ln)
        if m:
            if cur_id is not None:
                close(cur_id, cur_closed)
            cur_id = m.group(2)
            cur_closed = ((m.group(1) or "").lower() == "x"
                          or bool(LEDGER_DISPOSED.search(ln[m.end():])))
        elif cur_id is not None:
            if ln.strip() == "" or ln[:1].isspace():
                if LEDGER_DISPOSED.search(ln):
                    cur_closed = True
            else:
                close(cur_id, cur_closed)
                cur_id = None
    if cur_id is not None:
        close(cur_id, cur_closed)
    return out


def release_plan(dirn: Path, repo: Path, current: str | None = None,
                 adjudication: str | None = None) -> dict:
    """The decider's verdict for a cut off `dirn` in repo `repo` (see module
    docstring BUMP LAW). `ok` is the only green an inventory may print as
    release-identity evidence; parity and uniqueness are separate lines.
    `adjudication` (when set) names a ledger file that must carry no open row
    (see ADJUDICATION LEDGER): the freeze refuses to tag while the ledger is
    nonzero, and `plan` is the last gate before a tag name exists."""
    core = _core()
    cur = resolve_current(current)
    code = (getattr(core, "CODE_VERSION", "") if core else "") or ""
    bad = violations(dirn)
    bumps = pending_bumps(dirn)
    worst = worst_bump(bumps.values()) if bumps else None
    floor = _floor_of(dirn, cur)
    head = head_sha(repo)
    declared = tag_state(f"v{cur}", repo) if cur else {"state": "unknown", "peeled": None,
                                                       "detail": "current version unreadable"}
    displaced = [(declared["state"], declared["peeled"])] if declared["state"] in ("refs", "origin") else []
    if declared.get("local_peeled"):
        displaced.append(("refs", declared["local_peeled"]))
    displaced = [(where, sha) for where, sha in displaced if sha and head and sha != head]
    floor_tag = tag_state(f"v{floor}", repo) if floor else None

    refusals: list[str] = list(bad)
    if not cur or not code:
        refusals.append("version unknown: plugin.yaml or CODE_VERSION unreadable — cannot decide release identity")
    elif cur != code:
        refusals.append(f"parity drift: plugin.yaml {cur} vs wfcommon.CODE_VERSION {code}")
    for where, sha in displaced:
        refusals.append(
            f"re-issue: v{cur} is {where} at {sha[:12]} but HEAD is "
            f"{(head or '?')[:12]} — the version string names two trees; do not move the existing tag")
    if floor_tag["state"] == "refs" if floor_tag else False:
        refusals.append(f"floor collision: v{floor} already in refs/tags (peeled {(floor_tag['peeled'] or '?')[:12]})")
    elif floor_tag and floor_tag["state"] == "origin":
        refusals.append(f"floor collision: v{floor} already on origin (peeled {(floor_tag['peeled'] or '?')[:12]})")
    elif floor_tag and floor_tag["state"] == "unknown":
        refusals.append(f"floor uniqueness unverified: {floor_tag['detail']}")
    adj = None
    if adjudication:
        adj = adjudication_state(Path(adjudication))
        if adj["error"]:
            refusals.append(f"adjudication ledger unreadable ({adj['path']}: {adj['error']})"
                            " — refusing to invent a closed ledger")
        elif not adj["ids"]:
            refusals.append(f"adjudication ledger carries no 'L-<n>' row ({adj['path']})"
                            " — refusing to read an empty ledger as a closed one")
        elif adj["open"]:
            refusals.append("adjudication ledger open: "
                            f"{len(adj['open'])} undisposed row(s) ({', '.join(adj['open'])})"
                            " — freeze refuses to tag until every row carries a disposition")
    return {"current": cur or None, "code_version": code or None,
            "parity": ("ok" if cur == code else "drift") if cur and code else "unknown",
            "bumps": bumps, "bump": worst, "next": floor,
            "head": head, "declared_tag": declared, "reissue": bool(displaced),
            "floor_tag": floor_tag, "adjudication": adj, "ok": not refusals, "refusals": refusals}


def _publication_resume(name: str, state: dict, head: str | None,
                        repo: Path, dirn: Path, current: str) -> str | None:
    """Advise publication only when HEAD contains the complete named release cut."""
    if (state["state"] != "refs" or not head or state["peeled"] != head
            or fragments(dirn)):
        return None
    version = name.removeprefix("v")
    if current != version:
        return None
    committed_manifest = _git(repo, "show", f"{head}:plugin.yaml")
    committed_changelog = _git(repo, "show", f"{head}:CHANGELOG.md")
    core = _core()
    if (committed_manifest is None or committed_manifest.returncode != 0
            or committed_changelog is None or committed_changelog.returncode != 0
            or core is None):
        return None
    try:
        manifest_version = core.manifest_version(committed_manifest.stdout)
    except Exception:
        return None
    if manifest_version != version:
        return None
    releases = list(RELEASE_HEADER.finditer(committed_changelog.stdout))
    if not releases or releases[0].group(1) != version:
        return None
    first_end = releases[1].start() if len(releases) > 1 else len(committed_changelog.stdout)
    if not committed_changelog.stdout[releases[0].end():first_end].strip():
        return None
    warning = " (origin unverified)" if state.get("origin_unverified") else ""
    return f"already cut: local {name} matches HEAD{warning}; publish with git push origin refs/tags/{name}"


def _release_tags_at_head(repo: Path, head: str) -> list[str] | None:
    """List release-version tags at HEAD; None means the inspection failed."""
    result = _git(repo, "tag", "--points-at", head)
    if result is None or result.returncode != 0:
        return None
    return sorted(name for name in result.stdout.splitlines()
                  if re.fullmatch(r"v\d+\.\d+\.\d+", name))


def fold_gate(dirn: Path, repo: Path, current: str, release_version: str | None) -> None:
    """Refuse tag collisions for the named release (or the staging fold's floor)."""
    floor = release_version or _floor_of(dirn, current)
    if not floor:
        return
    st = tag_state(f"v{floor}", repo)
    if st["state"] in ("refs", "origin"):
        reason = ("a published identity cannot be re-issued" if st["state"] == "origin"
                  else "the local tag is at HEAD but a completed matching cut is not proven; do not publish or move it"
                  if st["peeled"] == head_sha(repo)
                  else "the local tag does not resolve to HEAD; do not move it")
        raise Violation(
            f"refusing to fold: v{floor} already exists ({st['detail']}, peeled "
            f"{(st['peeled'] or '?')[:12]}) — {reason}")
    if st["state"] == "unknown":
        print(f"WARN changelog_assemble fold: uniqueness of v{floor} unverified ({st['detail']})"
              " — `plan` is the strict gate", file=sys.stderr)
    label = "release version" if release_version is not None else "next-version floor"
    print(f"changelog_assemble: {label} v{floor}", file=sys.stderr)


def _replace(path: Path, text: str) -> None:
    # Single release writer: a retry overwrites the one bounded staging path.
    tmp = path.with_suffix(path.suffix + ".assemble.tmp")
    tmp.write_bytes(text.encode("utf-8"))
    tmp.replace(path)


def _rotate_archive(text: str, archive: Path, previous: str, section_pos: int) -> str:
    """Publish old blocks before removing them from the main file, never the reverse."""
    releases = list(RELEASE_HEADER.finditer(text))
    if len(releases) > RECENT_RELEASES:
        split = releases[RECENT_RELEASES].start()
        text, moved = text[:split], text[split:]
        history = previous.removeprefix(ARCHIVE_HEADER)
        # A crash before the main rename leaves this exact suffix at the archive's front.
        if not history.startswith(moved):
            if set(RELEASE_HEADER.findall(moved)) & set(RELEASE_HEADER.findall(history)):
                raise Violation("archive overlaps the changelog with different bytes; refusing to rewrite history")
            _replace(archive, ARCHIVE_HEADER + moved + history)
        previous = ARCHIVE_HEADER + moved  # an archive now exists, even on retry
    if previous and ARCHIVE_POINTER not in text.splitlines():
        text = text[:section_pos] + ARCHIVE_POINTER + "\n\n" + text[section_pos:]
    return text


def fold(dirn: Path, changelog: Path, keep: bool = False,
         current: str | None = None, repo: Path | None = None, *, archive: bool = False,
         release_version: str | None = None) -> list[str]:
    """Stage at Unreleased, or cut the named release. Return the consumed keys."""
    return _fold(dirn, changelog, keep, current, repo, archive, release_version)[0]


def _fold(dirn: Path, changelog: Path, keep: bool, current: str | None,
          repo: Path | None, rotate: bool, release_version: str | None) -> tuple[list[str], str]:
    if release_version is not None and not re.fullmatch(r"(?:0|[1-9][0-9]*)(?:\.(?:0|[1-9][0-9]*)){2}", release_version):
        raise Violation("release version must be a numeric MAJOR.MINOR.PATCH (without a v prefix)")
    bad = violations(dirn)
    if bad:
        raise Violation("refusing to fold — " + "; ".join(bad))
    paths = dict(fragments(dirn))
    if not paths:
        if release_version is not None:
            if not changelog.is_file():
                raise Violation(f"changelog not found: {changelog}")
            _verified_release_span(changelog.read_text(encoding="utf-8"), release_version)
        # A no-fragment retry may advise publication only after confirming that
        # the sole release tag at HEAD matches the committed release identity.
        if repo is not None:
            head = head_sha(repo)
            if head:
                tags = _release_tags_at_head(repo, head)
                if tags is None:
                    raise Violation("refusing to resume publication: cannot inspect release tags at HEAD")
                if tags:
                    cur = resolve_current(current)
                    if not cur:
                        raise Violation("refusing to resume publication: current release version is unknown")
                    expected = f"v{cur}"
                    if tags != [expected]:
                        raise Violation(
                            f"refusing to resume publication: release tag(s) at HEAD ({', '.join(tags)}) "
                            f"do not match the declared version {expected}")
                    state = tag_state(expected, repo)
                    if state["state"] == "origin":
                        raise Violation(
                            f"refusing to resume publication: {expected} is already published; "
                            "a published identity cannot be re-issued")
                    resume = _publication_resume(expected, state, head, repo, dirn, cur)
                    if resume:
                        return [], resume
                    raise Violation(
                        f"refusing to resume publication: {expected} at HEAD does not prove a "
                        "completed matching cut (committed plugin version and changelog release heading required)")
        return [], "nothing to fold"
    pairs = [(stem, entry(path.read_text(encoding="utf-8"))) for stem, path in paths.items()]
    if not changelog.is_file():
        raise Violation(f"changelog not found: {changelog}")
    if repo is not None:
        fold_gate(dirn, repo, resolve_current(current), release_version)
    text = changelog.read_bytes().decode("utf-8")
    archive = changelog.with_name(ARCHIVE_NAME)
    previous = archive.read_bytes().decode("utf-8") if archive.is_file() else ""
    if previous and not previous.startswith(ARCHIVE_HEADER):
        raise Violation(f"unexpected archive header: {archive}")
    if not previous and ARCHIVE_POINTER in text.splitlines():
        raise Violation(f"changelog archive is missing or empty: {archive}")
    unreleased = UNRELEASED_HEADER.search(text)
    newest = RELEASE_HEADER.search(text)
    published = None
    if release_version is not None and newest and newest[1] == release_version:
        published = _verified_release_span(text, release_version)
    elif release_version is None and unreleased:
        published = _section_span(text, unreleased)

    normalized_history = _norm(text + "\n" + previous)
    dupes = [stem for stem, ent in pairs if _norm(ent) in normalized_history]
    if dupes:
        if not keep and len(dupes) == len(pairs) and published:
            start, end = published
            # Only exact, whole entries in the target section prove publication.
            entries = text[start:end].replace("\r\n", "\n").strip("\n").split("\n\n")
            if all(entries.count(ent) == 1 for _stem, ent in pairs):
                for stem in dupes:
                    paths[stem].unlink()
                return dupes, f"already folded: consumed {len(dupes)}"
        raise Violation("already folded (entry text present in the changelog): " + ", ".join(dupes))

    if release_version is not None:
        if published:
            raise Violation(f"refusing to add entries to existing release ## {release_version}")
        # The latest changelog release is the base even when plugin.yaml has
        # already been bumped. A retry above never recomputes the fragment floor.
        floor = _floor_of(dirn, newest[1] if newest else resolve_current(current))
        if floor and tuple(map(int, release_version.split("."))) < tuple(map(int, floor.split("."))):
            raise Violation(f"release version v{release_version} is below the fragment floor v{floor}")
        if unreleased and (UNRELEASED_HEADER.search(text, unreleased.end())
                           or (newest and newest.start() < unreleased.start())):
            raise Violation(f"{SECTION} must occur once above released history")
        anchor = unreleased or newest
        if not anchor:
            raise Violation("no Unreleased or released heading to anchor the fold")
        section_pos = anchor.start()
        start, end = _section_span(text, unreleased) if unreleased else (section_pos, section_pos)
        existing = text[start:end].strip("\r\n")
        merged = text[:section_pos] + f"## {release_version}\n\n" + block(pairs) + "\n\n"
        if existing.strip():
            merged += existing + "\n\n"
        merged += text[end:]
    else:
        if not unreleased:
            raise Violation(f"{SECTION} heading not found — refusing to invent one")
        section_pos = unreleased.start()
        start, end = _section_span(text, unreleased)
        existing = text[start:end]
        new = "\n\n" + block(pairs) + "\n"
        if existing.strip():
            new += existing.rstrip("\n") + "\n"
        elif end < len(text):
            new += "\n"  # next release heading
        merged = text[:start] + new + text[end:]

    if rotate or previous:
        merged = _rotate_archive(merged, archive, previous, section_pos)
    _replace(changelog, merged)
    if release_version is not None:
        try:
            written = changelog.read_bytes().decode("utf-8")
        except (OSError, UnicodeError) as exc:
            raise Violation(f"cannot verify written release heading: {exc}") from exc
        _verified_release_span(written, release_version)
        if written != merged:
            raise Violation("written changelog differs from the assembled release")
    stems = [stem for stem, _e in pairs]
    if not keep:
        for stem in stems:
            paths[stem].unlink()
    return stems, f"folded {len(stems)} fragment(s) into {changelog.name}: " + ", ".join(stems)


def _norm(s: str) -> str:
    return " ".join(s.split()).lower()


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="changelog_assemble.py",
                                 description=(__doc__ or "").splitlines()[0])
    ap.add_argument("verb", choices=["list", "check", "plan", "fold"])
    ap.add_argument("--dir", default=str(ROOT / "changelog.d"), help="fragment directory")
    ap.add_argument("--changelog", default=str(ROOT / "CHANGELOG.md"), help="target changelog")
    ap.add_argument("--keep", action="store_true", help="fold: leave the fragment files in place")
    ap.add_argument("--archive", action="store_true", help="fold: start rotating older release blocks to CHANGELOG-archive.md")
    ap.add_argument("--repo", default=str(ROOT), help="plan/fold: git repo for tag/HEAD lookups")
    ap.add_argument("--current", default="", help="plan/fold: override the current version (default: plugin.yaml)")
    ap.add_argument("--adjudication-ledger", default="", dest="adjudication_ledger",
                    help="plan: ledger file that must carry no open row before the cut may proceed")
    ap.add_argument("--release-version", help="fold: write and verify the heading for this release (MAJOR.MINOR.PATCH)")
    ap.add_argument("--json", action="store_true", help="machine-readable summary")
    a = ap.parse_args(argv)
    if a.release_version is not None and a.verb != "fold":
        ap.error("--release-version is only valid with fold")

    dirn, changelog = Path(a.dir), Path(a.changelog)
    if not dirn.is_dir():
        print(f"changelog_assemble: no fragment directory at {dirn}", file=sys.stderr)
        return 2
    if a.verb == "list":
        print(block(_rendered(dirn)))
        if fragments(dirn):
            cur = resolve_current(a.current or None)
            floor = next_version(cur, worst_bump(pending_bumps(dirn).values())) if cur else None
            if floor:
                print(f"next-version floor: v{floor}", file=sys.stderr)
        return 0
    if a.verb == "check":
        bad = violations(dirn)
        for line in bad:
            print("FAIL " + line)
        n = len(fragments(dirn))
        if bad:
            print(f"FAIL changelog_assemble check: {len(bad)} violation(s) in {n} fragment(s)")
            return 1
        print(f"PASS changelog_assemble check: {n} fragment(s), assembled order = "
              + ", ".join(stem for stem, _p in fragments(dirn)))
        return 0
    if a.verb == "plan":
        import json
        rep = release_plan(dirn, Path(a.repo), current=a.current or None,
                           adjudication=a.adjudication_ledger or None)
        if a.json:
            print(json.dumps(rep, indent=2, sort_keys=True))
            return 0 if rep["ok"] else 1
        print(f"current: {rep['current']}  code: {rep['code_version']}  parity: {rep['parity']}")
        print("bumps: " + (", ".join(f"{k}={v}" for k, v in sorted(rep["bumps"].items())) or "none pending"))
        print(f"bump: {rep['bump'] or 'n/a'}  next: v{rep['next'] or '?'}")
        print(f"tag v{rep['current']}: {rep['declared_tag']['state']}"
              + ("  RE-ISSUE (tag target != HEAD)" if rep["reissue"] else ""))
        if rep["floor_tag"]:
            print(f"tag v{rep['next']}: {rep['floor_tag']['state']} — {rep['floor_tag']['detail']}")
        if rep.get("adjudication"):
            adj = rep["adjudication"]
            print(f"ledger {adj['path']}: {len(adj['ids'])} row(s), {len(adj['open'])} open"
                  + (f" — {adj['error']}" if adj["error"] else ""))
        for why in rep["refusals"]:
            print("REFUSE " + why)
        print(("OK" if rep["ok"] else "FAIL") + f": changelog_assemble plan ({len(rep['bumps'])} fragment(s))")
        return 0 if rep["ok"] else 1
    try:
        consumed, message = _fold(dirn, changelog, a.keep, a.current or None, Path(a.repo),
                                  a.archive, a.release_version)
    except Violation as exc:
        print(f"FAIL changelog_assemble fold: {exc}", file=sys.stderr)
        return 1
    if a.json:
        import json
        print(json.dumps({"folded": consumed, "changelog": str(changelog)}))
        if message.startswith(("already cut:", "already folded:")):
            print(message, file=sys.stderr)
    else:
        print(message)
    return 0


if __name__ == "__main__":
    sys.exit(main())
