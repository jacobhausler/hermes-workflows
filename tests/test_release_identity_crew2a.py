#!/usr/bin/env python3
"""The machine-checkable release-identity law (crew2 wp-a; gauntlet-2 w2N-01/-02/-03).

Why this pin exists: the v1.4.13 candidate re-issued a version whose tag was already
published (annotated tag peeled to an ancestor commit), the parity gate compared the
candidate's own strings against each other, nothing checked name uniqueness before the
final optional `git push --tags`, and the panic recovery `git tag -f` relocated the
published identity under the release. Meanwhile the number itself (1.4.13 vs 1.4.14 vs
2.0.0) had no decider: fragments carried no bump class and the fold published no floor.
The cure is one machine: `changelog_assemble.py` computes the floor from declared bump
classes and refuses a cut whose tag (or whose declared version's tag, peeled) already
exists — the release number becomes fold output; the owner gate stays on the release act.

Pinned here: the bump-header grammar and its refusals; the floor arithmetic; the tag
lookup against refs/tags AND origin with the annotated-tag PEEL on scratch git fixtures
(never the network); fold's write-refusal on a floor collision (WARN-only when origin
is unreachable); plan's separate parity / uniqueness / re-issue lines; the freeze leg's
--adjudication-ledger refusals (open, empty, and missing ledgers refuse; a disposed-only
ledger is the control); and the shipped
repo state: the pending fragments floor at 2.0.0, and the post-1.4.13 behavior fixes
(door lint, census poll) carry fragments so the section's self-claim can become true
again at the next fold.

Run: python3 tests/test_release_identity_crew2a.py
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts" / "changelog_assemble.py"

import importlib.util

spec = importlib.util.spec_from_file_location("clga_under_test", SCRIPT)
assert spec is not None and spec.loader is not None
clga = importlib.util.module_from_spec(spec)
spec.loader.exec_module(clga)

fails = total = 0


def check(label: str, cond: bool, detail: object = "") -> None:
    global total, fails
    total += 1
    print(("PASS " if cond else "FAIL ") + label + ("" if cond else f"  {detail}"))
    fails += 0 if cond else 1


CREW2A_ROOTS = []


def tmp() -> Path:
    """Every scratch root this file makes, registered - est-sy342.142 item 1: the
    tail cleanup named five of them by hand and left the rest (measured: 12
    `crew2a-*` dirs surviving a green run)."""
    d = Path(tempfile.mkdtemp(prefix="crew2a-"))
    CREW2A_ROOTS.append(d)
    return d


CHANGELOG = ("# Changelog\n\n"
             "## Unreleased\n\n"
             "- old entry, hand-written, must survive verbatim\n\n"
             "## 1.4.0\n\n- shipped entry\n")


def git(repo: Path, *args: str, check_ok: bool = True) -> subprocess.CompletedProcess:
    env = dict(os.environ)
    env.update({"GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@t",
                "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@t",
                "GIT_CONFIG_NOSYSTEM": "1", "GIT_CONFIG_GLOBAL": os.devnull,
                "GIT_TERMINAL_PROMPT": "0"})
    r = subprocess.run(["git", "-C", str(repo), *args], capture_output=True,
                       text=True, env=env, timeout=30)
    if check_ok and r.returncode != 0:
        raise AssertionError(f"git {' '.join(args)} failed: {r.stderr[:300]}")
    return r


def make_repo(with_origin: bool = False) -> Path:
    d = tmp()
    (d / "repo").mkdir()
    git(d / "repo", "init", "-q", "-b", "main")
    if with_origin:
        git(d, "init", "-q", "--bare", "rem.git")
        git(d / "repo", "remote", "add", "origin", str(d / "rem.git"))
    return d / "repo"


def commit(repo: Path, name: str) -> str:
    (repo / name).write_text(name + "\n")
    git(repo, "add", name)
    git(repo, "-c", "commit.gpgsign=false", "commit", "-q", "-m", name)
    return git(repo, "rev-parse", "HEAD").stdout.strip()


def commit_files(repo: Path, files: dict[str, str], message: str) -> str:
    for name, text in files.items():
        path = repo / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
    git(repo, "add", "--", *files)
    git(repo, "-c", "commit.gpgsign=false", "commit", "-q", "-m", message)
    return git(repo, "rev-parse", "HEAD").stdout.strip()


def tag(repo: Path, name: str, annotated: bool = True) -> None:
    if annotated:
        git(repo, "-c", "tag.gpgsign=false", "tag", "-a", name, "-m", name)
    else:
        git(repo, "tag", name)


def cli(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable, str(SCRIPT), *args],
                          capture_output=True, text=True, timeout=60)


def fdir(files: dict[str, str]) -> Path:
    d = tmp() / "changelog.d"
    d.mkdir(parents=True)
    for n, b in files.items():
        (d / n).write_text(b, encoding="utf-8")
    return d


# --- 1. the bump header grammar ---------------------------------------------------
check("header is metadata: the entry renders byte-identical with and without it",
      clga.entry("bump: minor\nfeat: x\n") == clga.entry("feat: x\n") == "- feat: x")
check("split_bump reports the declared class", clga.split_bump("bump: major\nf\n")[0] == "major")
check("absence means patch", clga.split_bump("f: plain\n")[0] is None
      and clga.pending_bumps(fdir({"one.md": "f: plain\n"})) == {"one": "patch"})
v = clga.violations(fdir({"weird.md": "bump: weird\nfeat: y\n"}))
check("unknown bump class is a named refusal", any("unknown bump class 'weird'" in x for x in v), v)
v = clga.violations(fdir({"hdr.md": "bump: patch\n"}))
check("a header-only fragment refuses as empty (never a blank bullet)",
      any("empty fragment" in x for x in v), v)
check("only the FIRST line is a header — 'bump:' in body is prose",
      clga.entry("feat: z\nbump: major\n") == "- feat: z\n  bump: major",
      repr(clga.entry("feat: z\nbump: major\n")))
check("worst class wins", clga.worst_bump(["patch", "major", "minor"]) == "major"
      and clga.worst_bump(["patch", "minor"]) == "minor" and clga.worst_bump([]) == "patch")
check("self-proof: the CLI check refuses the unknown class",
      cli("check", "--dir", str(fdir({"weird.md": "bump: bogus\nfeat: y\n"}))).returncode != 0)

# --- 2. the floor arithmetic --------------------------------------------------------
check("patch floors one up", clga.next_version("1.4.13", "patch") == "1.4.14")
check("minor floors the feature leg and zeroes the tail", clga.next_version("1.4.13", "minor") == "1.5.0")
check("minor carries 1.9.9 -> 1.10.0", clga.next_version("1.9.9", "minor") == "1.10.0")
check("major floors the major leg", clga.next_version("1.4.13", "major") == "2.0.0")
check("a short version pads before bumping", clga.next_version("1.4", "major") == "2.0.0")
check("unparseable version -> unknown, never invented",
      clga.next_version("latest", "major") is None and clga.next_version("", "patch") is None)

# --- 3. the tag lookup: refs, origin, peeled, free, unknown -------------------------
CUR = clga.resolve_current(None)          # era pin: the repo's declared version
NXTP = clga.next_version(CUR, "patch")
rO = make_repo(with_origin=True)          # tags live on origin only
c1 = commit(rO, "a.txt")
tag(rO, "v2.0.0"); tag(rO, "v1.4.13"); tag(rO, "v" + CUR)     # annotated, at c1
git(rO, "push", "-q", "origin", "main", "--tags")
git(rO, "tag", "-d", "v2.0.0", "v1.4.13", "v" + CUR)   # the w2N-01 store shape: tags live on origin,
                                            # the producer store holds none locally
c2 = commit(rO, "b.txt")                  # HEAD moves past the tags
st = clga.tag_state("v2.0.0", rO)
check("tag pushed to origin reads as origin", st["state"] == "origin", st)
check("annotated tag peels to its target commit (not the tag object)",
      st["peeled"] == c1, (st, c1))
check("absent tag reads as free", clga.tag_state("v9.9.9", rO)["state"] == "free")
st = clga.tag_state("v1.4.13", rO)
check("declared-version tag reads as origin with its peeled target",
      st["state"] == "origin" and st["peeled"] == c1, st)
rF = make_repo(with_origin=True)          # origin exists but has nothing
cF = commit(rF, "a.txt"); git(rF, "push", "-q", "origin", "main")
check("clean remote reads a tag as free", clga.tag_state("v1.4.14", rF)["state"] == "free")
rU = make_repo()                          # no origin configured at all
cU = commit(rU, "a.txt")
st = clga.tag_state("v1.4.14", rU)
check("unreachable origin reads as unknown, never as free",
      st["state"] == "unknown" and st["peeled"] is None, st)
rL = make_repo()                          # local annotated tag, no origin
cL = commit(rL, "a.txt"); tag(rL, "v2.0.0")
st = clga.tag_state("v2.0.0", rL)
check("local refs/tags reads as refs with the peeled commit",
      st["state"] == "refs" and st["peeled"] == cL, st)

# --- 4. fold refuses collisions, but local-only HEAD is a publication resume ------
rMatch = make_repo(with_origin=True)
commit(rMatch, "at-head.txt"); tag(rMatch, "v2.0.0")
commit(rL, "past-tag.txt")
d = tmp()
(d / "changelog.d").mkdir()
(d / "changelog.d" / "coll.md").write_text("bump: major\nfeat: collides\n", encoding="utf-8")
(d / "CHANGELOG.md").write_text(CHANGELOG, encoding="utf-8")
r = cli("fold", "--dir", str(d / "changelog.d"), "--changelog", str(d / "CHANGELOG.md"),
        "--repo", str(rO), "--current", "1.4.13")
check("fold refuses when the floor's tag exists on origin (v2.0.0)",
      r.returncode != 0 and "already exists" in (r.stdout + r.stderr), r.stdout + r.stderr)
check("the refusal wrote no byte", (d / "CHANGELOG.md").read_text() == CHANGELOG)
check("the refusal consumed no fragment", (d / "changelog.d" / "coll.md").is_file())
r = cli("fold", "--dir", str(d / "changelog.d"), "--changelog", str(d / "CHANGELOG.md"),
        "--repo", str(rL), "--current", "1.4.13")
check("the same refusal fires against a LOCAL ref pointing away from HEAD",
      git(rL, "rev-parse", "HEAD").stdout.strip() != cL
      and r.returncode != 0 and "already exists" in (r.stdout + r.stderr)
      and "published identity" not in r.stderr and "different number" not in r.stderr,
      r.stdout + r.stderr)
r = cli("fold", "--dir", str(d / "changelog.d"), "--changelog", str(d / "CHANGELOG.md"),
        "--repo", str(rMatch), "--current", "1.4.13")
check("a local-only tag at HEAD with pending entries refuses publication advice",
      r.returncode == 1 and "already exists" in r.stderr
      and "git push" not in r.stdout + r.stderr
      and (d / "CHANGELOG.md").read_text() == CHANGELOG
      and (d / "changelog.d" / "coll.md").is_file(), r.stdout + r.stderr)

r = cli("fold", "--dir", str(d / "changelog.d"), "--changelog", str(d / "CHANGELOG.md"),
        "--repo", str(rO), "--current", "0.4.13", "--release-version", "2.0.0")
check("the versioned fold checks the selected tag even when the calculated floor differs",
      r.returncode == 1 and "v2.0.0 already exists" in r.stderr
      and (d / "CHANGELOG.md").read_text() == CHANGELOG
      and (d / "changelog.d" / "coll.md").is_file(), r.stdout + r.stderr)

# Exact U07 reproduction: current version is 2.7.3, pending patch makes 2.7.4,
# but a local tag was prematurely placed at HEAD before folding the fragment.
rPremature = make_repo(with_origin=True)
base_changelog = ("# Changelog\n\n## Unreleased\n\n"
                  "## 2.7.3\n\n- prior release\n")
commit_files(rPremature, {
    "plugin.yaml": "name: fixture\nversion: 2.7.3\n",
    "CHANGELOG.md": base_changelog,
}, "base release state")
tag(rPremature, "v2.7.4")
pending = fdir({"pending.md": "fix: not folded yet\n"})
r = cli("fold", "--dir", str(pending), "--changelog", str(rPremature / "CHANGELOG.md"),
        "--repo", str(rPremature), "--current", "2.7.3")
check("U07 base repro: tag at HEAD plus an unfurled entry refuses, with no push advice",
      r.returncode == 1 and "already exists" in r.stderr
      and "git push" not in r.stdout + r.stderr
      and (rPremature / "CHANGELOG.md").read_text() == base_changelog
      and (pending / "pending.md").is_file(), r.stdout + r.stderr)

# A no-fragment retry must still refuse when the tag name disagrees with the
# version declared in the tagged commit, even if the caller supplies that name.
rWrong = make_repo(with_origin=True)
wrong_changelog = ("# Changelog\n\n## Unreleased\n\n"
                   "## 2.7.4\n\n- release text\n")
commit_files(rWrong, {
    "plugin.yaml": "name: fixture\nversion: 2.7.3\n",
    "CHANGELOG.md": wrong_changelog,
}, "mismatched release state")
tag(rWrong, "v2.7.4")
empty = fdir({"README.md": "no pending fragments\n"})
r = cli("fold", "--dir", str(empty), "--changelog", str(rWrong / "CHANGELOG.md"),
        "--repo", str(rWrong), "--current", "2.7.4")
check("a HEAD tag whose version disagrees with committed plugin.yaml refuses",
      r.returncode == 1 and "resume" in r.stderr.lower()
      and "git push" not in r.stdout + r.stderr, r.stdout + r.stderr)

# A genuine completed cut carries the matching version and first release block
# in the tagged commit; retry after interruption may advise publishing it.
rDone = make_repo(with_origin=True)
release_changelog = ("# Changelog\n\n## Unreleased\n\n"
                     "## 2.0.0\n\n- landed release entry\n\n"
                     "## 1.4.0\n\n- shipped entry\n")
commit_files(rDone, {
    "plugin.yaml": "name: fixture\nversion: 2.0.0\n",
    "CHANGELOG.md": release_changelog,
}, "completed release")
tag(rDone, "v2.0.0")
done = fdir({"README.md": "no pending fragments\n"})
r = cli("fold", "--dir", str(done), "--changelog", str(rDone / "CHANGELOG.md"),
        "--repo", str(rDone), "--current", "2.0.0")
check("a completed matching cut resumes publication after interruption",
      r.returncode == 0 and "already cut" in r.stdout
      and "git push origin refs/tags/v2.0.0" in r.stdout, r.stdout + r.stderr)

# Once origin holds the same identity, refs must not mask it.
git(rMatch, "push", "-q", "origin", "refs/tags/v2.0.0")
r = cli("fold", "--dir", str(d / "changelog.d"), "--changelog", str(d / "CHANGELOG.md"),
        "--repo", str(rMatch), "--current", "1.4.13")
check("a published tag stays a refusal even when the local tag matches HEAD",
      r.returncode == 1 and "published identity cannot be re-issued" in r.stderr
      and "git push" not in r.stdout + r.stderr and "different number" not in r.stderr, r)
(d / "changelog.d" / "coll.md").write_text("fix: floor is free\n", encoding="utf-8")
r = cli("fold", "--dir", str(d / "changelog.d"), "--changelog", str(d / "CHANGELOG.md"),
        "--repo", str(rO), "--current", "1.4.13")
check("a free floor folds clean and prints the floor",
      r.returncode == 0 and "- fix: floor is free" in (d / "CHANGELOG.md").read_text()
      and "floor v1.4.14" in (r.stdout + r.stderr), r.stdout + r.stderr)
d2 = tmp()
(d2 / "changelog.d").mkdir()
(d2 / "changelog.d" / "warn.md").write_text("feat: no origin here\n", encoding="utf-8")
(d2 / "CHANGELOG.md").write_text(CHANGELOG, encoding="utf-8")
r = cli("fold", "--dir", str(d2 / "changelog.d"), "--changelog", str(d2 / "CHANGELOG.md"),
        "--repo", str(rU), "--current", "1.4.13")
check("an unverifiable origin WARNs and proceeds (plan is the strict gate)",
      r.returncode == 0 and "unverified" in (r.stdout + r.stderr)
      and "- feat: no origin here" in (d2 / "CHANGELOG.md").read_text(), r.stdout + r.stderr)
(d2 / "changelog.d" / "lib.md").write_text("feat: library leg\n", encoding="utf-8")
check("library fold with repo=None stays purely textual (scratch callers unchanged)",
      clga.fold(d2 / "changelog.d", d2 / "CHANGELOG.md", keep=True) == ["lib"]
      and "- feat: library leg" in (d2 / "CHANGELOG.md").read_text())

# --- 5. plan: parity, uniqueness, re-issue on separate lines -------------------------
empty = fdir({"README.md": "docs only\n"})
r = cli("plan", "--dir", str(empty), "--repo", str(rO), "--current", CUR, "--json")
rep = json.loads(r.stdout)
check("a same-version re-issue refuses (tag target != HEAD)",
      r.returncode != 0 and rep["reissue"] is True
      and any("re-issue" in x for x in rep["refusals"]), rep["refusals"])
check("parity and uniqueness are separate lines",
      rep["parity"] == "ok" and rep["declared_tag"]["state"] == "origin"
      and rep["floor_tag"] is None, rep)
r = cli("plan", "--dir", str(fdir({"pn.md": "bump: minor\nfeat: one\n"})),
        "--repo", str(rF), "--current", "1.9.9", "--json")
rep = json.loads(r.stdout)
check("parity drift is its own refusal", any("parity drift" in x for x in rep["refusals"]), rep)
check("a declared version with no tag anywhere is not a re-issue",
      rep["reissue"] is False and rep["next"] == "1.10.0", rep)
g = make_repo(with_origin=True)           # release state: HEAD IS the tagged commit
cG = commit(g, "a.txt"); tag(g, "v" + CUR); git(g, "push", "-q", "origin", "main", "--tags")
r = cli("plan", "--dir", str(fdir({"pn.md": "bump: patch\nfix: next\n"})),
        "--repo", str(g), "--current", CUR, "--json")
rep = json.loads(r.stdout)
check("at the tagged commit the cut is ok and names the floor",
      r.returncode == 0 and rep["ok"] and rep["next"] == NXTP
      and rep["declared_tag"]["peeled"] == cG, rep)
r = cli("plan", "--dir", str(fdir({"pn.md": "bump: patch\nfix: next\n"})),
        "--repo", str(rU), "--current", CUR, "--json")
rep = json.loads(r.stdout)
check("fail-closed: an unverifiable uniqueness check refuses the plan",
      r.returncode != 0 and any("unverified" in x for x in rep["refusals"]), rep)

# --- 5b. adjudication ledger: the freeze refuses to tag while a row is open ---------
led = tmp() / "ledger"
led.mkdir(parents=True)
(open_ledger := led / "ADJUDICATION-exemplar.md").write_text(
    "# Adjudication — exemplar\n\n"
    "## backlog rows (named from live evidence)\n\n"
    "L-1 Freeze leg: refuse the tag while the ledger is nonzero\n"
    "    continuation prose, marker-free\n"
    "L-2 Tuning leg\n    disposition: rides the rollout\n"
    "- [ ] L-3 Checkbox, still open\n"
    "- [x] L-4 Checkbox, closed\n"
    "R2 — a ruling paragraph at column zero is prose, not a row\n", encoding="utf-8")
(closed_ledger := led / "closed.md").write_text(
    "L-1 First\n    disposition: recorded at the cut\n"
    "- [x] L-2 Second, closed by its checkbox\n", encoding="utf-8")
(empty_ledger := led / "empty.md").write_text(
    "# ledger\n\nno rows at this shape\n", encoding="utf-8")
# The label decides between patch and minor; a breaking claim is major whatever it says.
feature = "Adds a new top-level graph key `handoff_mode`.\n"
breaking = "BREAKING CHANGE: drops the `handoff_mode` key.\n"
for header, text, bump, status in (("", feature, "minor", 0), ("bump: patch\n", feature, "patch", 0),
                                   ("bump: minor\n", feature, "minor", 0), ("bump: minor\n", breaking, "major", 1)):
    fp = fdir({"keys.md": header + text})
    r = cli("plan", "--dir", str(fp), "--repo", str(g), "--json")
    rep = json.loads(r.stdout)
    check(f"plan reads {bump} from {text.split()[0]} with {header.strip() or 'no label'}",
          r.returncode == status and rep["bumps"] == {"keys": bump} and rep["bump"] == bump
          and (status == 0 or any("keys.md" in why and "major" in why for why in rep["refusals"])), r)

green_dir = fdir({"pn.md": "bump: patch\nfix: next\n"})
r = cli("plan", "--dir", str(green_dir), "--repo", str(g), "--current", CUR,
        "--adjudication-ledger", str(open_ledger), "--json")
rep = json.loads(r.stdout)
check("an open adjudication ledger refuses the plan before any tag exists",
      r.returncode != 0 and any("adjudication ledger open" in x for x in rep["refusals"]),
      rep["refusals"])
check("the refusal names exactly the undisposed rows (checkbox and prose markers both parse)",
      rep["adjudication"]["open"] == ["L-1", "L-3"], rep["adjudication"])
check("the floor tag is free — the refusal is the ledger, not a collision",
      rep["floor_tag"]["state"] == "free" and rep["reissue"] is False, rep)
r = cli("plan", "--dir", str(green_dir), "--repo", str(g), "--current", CUR,
        "--adjudication-ledger", str(closed_ledger), "--json")
rep = json.loads(r.stdout)
check("a closed ledger permits normal planning (control)",
      r.returncode == 0 and rep["ok"] and rep["adjudication"]["open"] == [], rep)
r = cli("plan", "--dir", str(green_dir), "--repo", str(g), "--current", CUR, "--json")
rep = json.loads(r.stdout)
check("without the switch the plan reads unchanged (adjudication key is null)",
      r.returncode == 0 and rep["adjudication"] is None, rep)
r = cli("plan", "--dir", str(green_dir), "--repo", str(g), "--current", CUR,
        "--adjudication-ledger", str(empty_ledger), "--json")
rep = json.loads(r.stdout)
check("a zero-row ledger refuses — an empty file never reads as a closed ledger",
      r.returncode != 0 and any("no 'L-<n>' row" in x for x in rep["refusals"]), rep["refusals"])
r = cli("plan", "--dir", str(green_dir), "--repo", str(g), "--current", CUR,
        "--adjudication-ledger", str(led / "missing.md"), "--json")
rep = json.loads(r.stdout)
check("a missing ledger refuses — unknown is never invented (rule 4c.8)",
      r.returncode != 0 and any("unreadable" in x for x in rep["refusals"]), rep["refusals"])

# --- 6. the shipped repo state -------------------------------------------------------
real = ROOT / "changelog.d"
check("check() ships clean", clga.violations(real) == [], clga.violations(real))
b = clga.pending_bumps(real)
if CUR == "1.4.13":   # pre-fold era: the pending set itself declares the classes
    check("the published-contract removal declares major",
          b.get("omit-policy-flags-removed") == "major", b)
    check("both feature fragments declare minor (new key => feature floor)",
          b.get("s20-label-child") == "minor" and b.get("bd-2026-11-13-cj2") == "minor", b)
    text = "\n".join(t for _k, t in clga.load(real))
else:                 # at/after the cut: the same law, narrated in the shipped CHANGELOG
    # Era pin (v2.0 campaign): post-fold, a pending non-patch fragment is legal
    # ONLY as a declared floor for the next cut — the decider bumps to its class
    # at fold time. The 1.4.13-era block above is exactly this law one era back.
    # The v2.0.2 cut consumed that set; the campaign lanes re-arm it: est-2fdpl's
    # published-contract removal declares MAJOR (the 2.1.0 release-line ruling —
    # "frozen-route-strip-removed major bucket"), the admission-door feature
    # declares minor (new keys => feature floor). Any OTHER non-patch class
    # pending here is undeclared and fails. The entries retire themselves: once
    # the next cut folds the fragments, the pending set reads patch-only again
    # and the check holds trivially.
    CAMPAIGN_FLOORS = {"frozen-route-strip-removed": "major", "wp-broker": "minor",
                       "est-jwhw0-ledger-freeze": "minor",
                       # FB-E1 (est-orcj9.60): defaults.after_partial + synthesized
                       # gate question are new authoring surface — new key => feature
                       # floor. Retires itself when the 2.3.0 cut folds the fragment.
                       "759": "minor",
                       # est-40zxg.3 (#792): the seat-cap band widening (operator
                       # pool over 64) is new operator surface — feature floor.
                       # Retires itself when the next cut folds the fragment.
                       "792": "minor",
                       # est-xgop6 (#831): meta.<node>.<key> record atom is new
                       # authoring surface in when/inputs — new atom => feature
                       # floor. Retires itself when the next cut folds the fragment.
                       "831": "minor",
                       # est-av3oj (#889): W3-S1 door unit — the submit door gains a new
                       # refusal class (`provider_unrouted at submit`) and both
                       # route-unavailable refusals gain provenance fields. New door
                       # behaviour, no authoring-grammar change => feature floor, per the
                       # plan's "ships in the next 2.x minor" row. Retires itself when the
                       # next cut folds the fragment.
                       "889": "minor",
                       # est-b9s2o (#912): the dispatch door verb is new authoring
                       # and operator surface — new action + param keys => feature
                       # floor. Retires itself when the next cut folds the fragment.
                       "912": "minor",
                       # est-sy342.110 (#447): WORKFLOW_MAX_DEPTH is a new knob with a
                       # new refusal class, new run.json keys (depth/parent_run_id) and
                       # a new reported block (doctor/status `knobs`) => feature floor.
                       # Retires itself when the next cut folds the fragment.
                       "est-sy342-110-nested-depth-knob": "minor",
                       # est-orcj9.18.1 (#927): the run.done skip ledger adds two
                       # author keys (`alternate_validation`, `skip_ok`) to the
                       # gate|agent closed sets + GRAPH_KEY_MIN_VERSION rows at
                       # 2.7.0 — new graph keys => feature floor per AGENTS 4d.
                       # Retires itself when the next cut folds the fragment.
                       "927": "minor",
                       # est-h2pna: include[].after is a new authoring key on include
                       # directives (plus seeded bead_close render and a new knob) =>
                       # feature floor. Retires when the next cut folds the fragment.
                       "100": "minor",
                       # est-d2gfl (#99): quorum_mode "settle" is new fan-out
                       # authoring surface (new accepted value + commit policy)
                       # => feature floor. Retires itself when the next cut
                       # folds the fragment.
                       "99": "minor",
                       # est-ei6zk (#103): the agent node gains the `mode` key
                       # (`mode: "single_call"` tools-free one-model-call node)
                       # — new authoring grammar => feature floor per AGENTS 4d.
                       # Retires itself when the next cut folds the fragment.
                       "103": "minor",
                       # est-c91ss (#104): new deterministic `exec` node type
                       # (fixed argv, parsed output, zero model spawn) — new
                       # authoring grammar => feature floor per AGENTS 4d.
                       # Retires itself when the next cut folds the fragment.
                       "104": "minor",
                       # est-o6h56 (#102): `read_only` is a new agent node key
                       # (enforced read/search tool surface) => feature floor per
                       # AGENTS 4d; GRAPH_KEY_MIN_VERSION row floors it at 2.9.0.
                       # Retires itself when the next cut folds the fragment.
                       "102": "minor",
                       # est-kcgpe (#115) removes the unused gc verb; retires when
                       # the next cut folds the fragment.
                       "115": "minor"}
    check("post-fold: pending non-patch classes are exactly the declared floors",
          all(v == "patch" or CAMPAIGN_FLOORS.get(k) == v for k, v in b.items()), b)
    text = (ROOT / "CHANGELOG.md").read_text()
    check("the major/minor surface is declared published under v2.0.0 (fork note)",
          "## 2.0.1" in text and "omit-policy-flags-removed" in text
          and "s20-label-child" in text and "bd-2026-11-13-cj2" in text)
check("the door-lint fix carries a fragment (w2N-02)", "w1-10" in text)
check("the census-poll fix carries a fragment (w2N-02)", "w1-01" in text)
check("no bump header leaked into any entry",
      all(not ln.strip().startswith("bump:") for ln in text.splitlines()))
if clga.resolve_current(None) == "1.4.13":   # self-retires once the version is bumped
    rep = clga.release_plan(real, ROOT)
    check("the decider floors the pending set at 2.0.0 (major pending)",
          rep["next"] == "2.0.0" and rep["bump"] == "major", rep)
    check("the decider REFUSES the 1.4.13 re-issue at this tip (w2N-01)",
          rep["ok"] is False and rep["refusals"], rep["refusals"])
    why = " ".join(rep["refusals"])
    check("the refusal names re-issue or fail-closed unverified (never silence)",
          "re-issue" in why or "unverified" in why, why)
    check("both post-tag behavior fixes are named before any fold (w2N-02)",
          any(k in b for k in ("crew2a-door-lint",)) and any(k in b for k in ("crew2a-poll-census",)))
docs = (ROOT / "AGENTS.md").read_text()
readme = (real / "README.md").read_text()
check("AGENTS 4d runs the decider before the bump and forbids force-move",
      "changelog_assemble.py plan" in docs and "force-move" in docs)
check("changelog.d/README teaches the bump classes and plan",
      "bump: patch" in readme and "plan" in readme and "re-issue" in readme)

for d in (rO, rF, rU, rL, g):
    shutil.rmtree(d.parent, ignore_errors=True)
shutil.rmtree(g.parent, ignore_errors=True)
# ---- est-sy342.142 item 1 (from #958's FU-6 face): every root this file made is
# gone before it reports. The leg runs AFTER the sweep, so a file that stops
# cleaning reds HERE - the fan42 pattern, over a registry instead of a name list.
for _root in CREW2A_ROOTS:
    shutil.rmtree(_root, ignore_errors=True)
check("FU-6 hygiene: every crew2a-* scratch root this test made is gone at exit ("
      f"{len(CREW2A_ROOTS)} roots registered)",
      not any(_r.exists() for _r in CREW2A_ROOTS),
      [str(_r) for _r in CREW2A_ROOTS if _r.exists()])

print(("ALL PASS" if fails == 0 else f"{fails} FAILED") + f": release identity law ({total} checks)")
sys.exit(1 if fails else 0)