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
  fold  [--dir D] [--changelog C] [--keep] [--repo R] [--current V]
       validate the directory exactly as `check` does, then insert the assembled
       block at the top of the `## Unreleased` section and delete the consumed
       fragments (`--keep` leaves them). A bad fragment fails the fold; it is
       never silently consumed. Every other byte of the changelog is untouched.
       A NON-EMPTY fold additionally refuses (before writing anything) when
       `v<floor>` already exists in refs/tags or on origin: the collision with a
       published identity is caught here, before the optional `git push --tags`
       could meet it as a refusal an operator might "fix" with `git tag -f`.

NAMING  `<PR-number>.md` once the number exists, otherwise `<lane-token>.md`
        (stem = 2-6 digits, or a letter followed by 1-40 [A-Za-z0-9._-] chars).
        Ordering: numeric
        keys first, ascending, then the rest by key — so the assembled order is a
        function of the directory alone, never of filesystem walk order.

IDEMPOTENCE  the consumed fragment files are the guard, and they are the honest
        one: `fold` with an empty directory changes nothing at all, and `fold`
        REFUSES (exit 1, no write) when a fragment's rendered entry already appears
        in the changelog, so a re-run after a partial merge cannot post an entry
        twice. No state file, no sidecar — the directory is the state.

ONE ENTRY PER FRAGMENT, prose only: no `##` heading, no nested list (a list marker
indented under another line — top-level bullet lines are legal: render re-indents
them to the two-space continuation; use `;` clauses if you prefer prose), no
conflict markers. `check` enforces exactly that and nothing more, and `fold` runs
the same refusals before inserting or consuming anything.

BUMP LAW (the machine-checkable versioning law; gauntlet-2 w2N-01/-03). A
fragment's FIRST line may be `bump: patch|minor|major`; absence means patch.
A line that IS exactly that header shape but sits below line 1 is REFUSED by
`check`/`fold` (est-sy342.97): the class is read from line 1 only, so a header
under the title would fold into the entry as literal prose (`bump: patch` in
the bullet) with its class silently read as patch. Prose that merely mentions a
bump — any line with more text than the bare header — stays legal.
Declare minor for any new feature — a new top-level graph key MUST be minor, per
the GRAPH_KEY_MIN_VERSION floor precedent ("never earlier than proven") — and
major for removal or rename of a published contract (references/operations.md
lanes law). `plan` computes the minimum next version from the pending classes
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

FRAG_GLOB = "*.md"
README_NAME = "README.md"
SECTION = "## Unreleased"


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


def pending_bumps(dirn: Path) -> dict[str, str]:
    """fragment key -> declared bump class (absence of a header means patch)."""
    out: dict[str, str] = {}
    for stem, p in fragments(dirn):
        cls, _body, _bad = split_bump(p.read_text(encoding="utf-8"))
        out[stem] = cls or "patch"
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
    for stem, path in fragments(dirn):
        if not KEY_STEM.match(stem):
            bad.append(f"{path.name}: illegal fragment key (use <PR-number>.md or <lane-token>.md)")
        raw = path.read_text(encoding="utf-8")
        _cls, body, bad_cls = split_bump(raw)
        if bad_cls is not None:
            bad.append(f"{path.name}: unknown bump class '{bad_cls}' (use bump: patch|minor|major)")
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


def _section_span(text: str) -> tuple[int, int]:
    """(start, end) offsets of the content of the first `## Unreleased` section."""
    m = re.search(r"^" + re.escape(SECTION) + r"[ \t]*$", text, re.M)
    if not m:
        raise Violation(f"{SECTION} heading not found — refusing to invent one")
    start = m.end()
    nxt = re.search(r"^##\s", text[start:], re.M)
    return start, start + (nxt.start() if nxt else len(text[start:]))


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


def tag_state(name: str, repo: Path) -> dict:
    """Where release identity `name` already lives: state 'refs' / 'origin'
    (present, peeled commit carried), 'free' (PROVEN absent from both), or
    'unknown' (cannot prove — never reported as free; honest degradation).
    The peeled compare resolves annotated tags to their target commit, so
    'the tag points at exactly this tree' is decidable."""
    r = _git(repo, "rev-parse", "--git-dir")
    if r is None or r.returncode != 0:
        return {"state": "unknown", "peeled": None, "detail": f"{repo} is not a git repository"}
    r = _git(repo, "for-each-ref", "--format=%(objectname) %(*objectname)", f"refs/tags/{name}")
    if r is None or r.returncode != 0:
        return {"state": "unknown", "peeled": None, "detail": "git for-each-ref failed"}
    if r.stdout.strip():
        parts = r.stdout.split()
        sha, peeled = parts[0], (parts[1] if len(parts) > 1 else "")
        if not peeled:
            r2 = _git(repo, "rev-parse", "--verify", "--quiet", f"refs/tags/{name}^{{}}")
            if r2 is not None and r2.returncode == 0 and r2.stdout.strip():
                peeled = r2.stdout.strip()
        return {"state": "refs", "peeled": peeled or sha, "detail": f"local refs/tags/{name}"}
    r = _git(repo, "ls-remote", "origin", f"refs/tags/{name}", f"refs/tags/{name}^{{}}")
    if r is None or r.returncode != 0:
        detail = (r.stderr.strip()[:200] if r and r.stderr else "") or "git ls-remote origin failed"
        return {"state": "unknown", "peeled": None, "detail": detail}
    plain = peeled = None
    for line in r.stdout.splitlines():
        if not line.strip():
            continue
        sha, ref = line.split(maxsplit=1)
        if ref == f"refs/tags/{name}":
            plain = sha
        elif ref == f"refs/tags/{name}^{{}}":
            peeled = sha
    if plain is None and peeled is None:
        return {"state": "free", "peeled": None,
                "detail": f"{name} absent from refs/tags and origin"}
    return {"state": "origin", "peeled": peeled or plain, "detail": f"origin refs/tags/{name}"}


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
    reissue = (declared["state"] in ("refs", "origin") and bool(declared["peeled"])
               and bool(head) and declared["peeled"] != head)
    floor_tag = tag_state(f"v{floor}", repo) if floor else None

    refusals: list[str] = list(bad)
    if not cur or not code:
        refusals.append("version unknown: plugin.yaml or CODE_VERSION unreadable — cannot decide release identity")
    elif cur != code:
        refusals.append(f"parity drift: plugin.yaml {cur} vs wfcommon.CODE_VERSION {code}")
    if reissue:
        refusals.append(
            f"re-issue: v{cur} is {declared['state']} at {(declared['peeled'] or '?')[:12]} but HEAD is "
            f"{(head or '?')[:12]} — the version string names two trees; cut under the floor, never re-tag a published name")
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
            "head": head, "declared_tag": declared, "reissue": reissue,
            "floor_tag": floor_tag, "adjudication": adj, "ok": not refusals, "refusals": refusals}


def fold_gate(dirn: Path, repo: Path, current: str) -> None:
    """The uniqueness gate a NON-EMPTY fold runs before writing: a floor whose
    tag already exists must refuse the cut (w2N-01: catch the collision here,
    not as a push refusal someone 'fixes' with `git tag -f`). An unverifiable
    origin WARNS and proceeds — `plan` is the strict inventory gate; fold must
    stay runnable at 03:00Z in a lane clone."""
    floor = _floor_of(dirn, current)
    if not floor:
        return
    st = tag_state(f"v{floor}", repo)
    if st["state"] in ("refs", "origin"):
        raise Violation(
            f"refusing to fold: v{floor} already exists ({st['detail']}, peeled "
            f"{(st['peeled'] or '?')[:12]}) — a published identity cannot be re-issued; "
            f"cut under a different number (run: changelog_assemble.py plan)")
    if st["state"] == "unknown":
        print(f"WARN changelog_assemble fold: uniqueness of v{floor} unverified ({st['detail']})"
              " — `plan` is the strict gate", file=sys.stderr)
    print(f"changelog_assemble: next-version floor v{floor}", file=sys.stderr)


def fold(dirn: Path, changelog: Path, keep: bool = False,
         current: str | None = None, repo: Path | None = None) -> list[str]:
    """Insert the assembled block above the existing Unreleased entries. Returns keys consumed.

    With `repo` set (the CLI always sets it), a non-empty fold first runs the
    fold gate: the computed floor's tag must not already exist. With `repo`
    unset (library callers on scratch trees) the fold is purely textual."""
    bad = violations(dirn)
    if bad:
        raise Violation("refusing to fold — " + "; ".join(bad))
    pairs = _rendered(dirn)
    if not pairs:
        return []
    if not changelog.is_file():
        raise Violation(f"changelog not found: {changelog}")
    if repo is not None:
        fold_gate(dirn, repo, resolve_current(current))
    text = changelog.read_text(encoding="utf-8")
    dupes = [stem for stem, ent in pairs
             if _norm(ent) in _norm(text)]
    if dupes:
        raise Violation("already folded (entry text present in the changelog): " + ", ".join(dupes))
    start, end = _section_span(text)
    existing = text[start:end]
    new = "\n\n" + block(pairs) + "\n" + (existing.rstrip("\n") + "\n" if existing.strip() else "")
    merged = text[:start] + new + text[end:]
    tmp = changelog.with_suffix(changelog.suffix + ".assemble.tmp")
    tmp.write_text(merged, encoding="utf-8")
    tmp.replace(changelog)
    if not keep:
        for _stem, path in fragments(dirn):
            path.unlink()
    return [stem for stem, _e in pairs]


def _norm(s: str) -> str:
    return " ".join(s.split()).lower()


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="changelog_assemble.py",
                                 description=(__doc__ or "").splitlines()[0])
    ap.add_argument("verb", choices=["list", "check", "plan", "fold"])
    ap.add_argument("--dir", default=str(ROOT / "changelog.d"), help="fragment directory")
    ap.add_argument("--changelog", default=str(ROOT / "CHANGELOG.md"), help="target changelog")
    ap.add_argument("--keep", action="store_true", help="fold: leave the fragment files in place")
    ap.add_argument("--repo", default=str(ROOT), help="plan/fold: git repo for tag/HEAD lookups")
    ap.add_argument("--current", default="", help="plan/fold: override the current version (default: plugin.yaml)")
    ap.add_argument("--adjudication-ledger", default="", dest="adjudication_ledger",
                    help="plan: ledger file that must carry no open row before the cut may proceed")
    ap.add_argument("--json", action="store_true", help="machine-readable summary")
    a = ap.parse_args(argv)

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
        consumed = fold(dirn, changelog, keep=a.keep,
                        current=a.current or None, repo=Path(a.repo))
    except Violation as exc:
        print(f"FAIL changelog_assemble fold: {exc}", file=sys.stderr)
        return 1
    if a.json:
        import json
        print(json.dumps({"folded": consumed, "changelog": str(changelog)}))
    elif consumed:
        print(f"folded {len(consumed)} fragment(s) into {changelog.name}: " + ", ".join(consumed))
    else:
        print("nothing to fold")
    return 0


if __name__ == "__main__":
    sys.exit(main())
