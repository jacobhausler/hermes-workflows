#!/usr/bin/env python3
"""Behavioral tests for scripts/pr_tag_audit.py (the release-side tag-state gate).

Numbered checks map to the reconcile findings (est-4vnq):
  A1-A4  finding 2 — INVERSE direction: an `(open PR #NN)` tag on a row whose
         action IS dispatched (shipped) must FAIL even while that PR is open.
         The old audit checked only PR STATE, so a shipped `run` row tagged
         `(open PR #47)` printed `OK — 8 tagged line(s)` and exited 0 (observed
         red-proof on base f83e5d0: `pr_tag_audit: OK — 8 tagged line(s),
         every referenced PR still open` / exit=0 with PR #47 verified OPEN).
  B1-B2  finding 3 — missing `gh` must exit 2 with file:line tag diagnostics,
         not raise FileNotFoundError and exit 1 (observed red-proof on base:
         uncaught traceback `FileNotFoundError: [Errno 2] No such file or
         directory: 'gh'` / exit=1, stdout empty).
  C1-C3  state machine, exercised with a deterministic fake `gh` (never the
         network): merged -> exit 1 + rewrite owed; closed -> exit 1; all open
         -> exit 0.
  G1-G9  est-mwm7b.9 — two-forge provenance after the 2026-12-08 trunk cutover
         (the forge restarted numbering at #1): GitHub-era tags resolve from a
         committed snapshot (scripts/pr_tag_inventory.json — GitHub state read
         at commit time; forge CI holds no GitHub credential), forge-era tags
         keep the live read, an unresolvable tag still fails closed naming the
         tag, and --retire shrinks the snapshot as docs drop tags.
         G1/G2/G3/G7/G7b/G8/G8b are red on the pre-fix script (it ignored the
         snapshot file and --retire); G4/G5/G6 are control legs pinning
         that the live read, the shipped-row inverse law, and the committed
         snapshot's own hygiene survive the mechanism. G9's unpacked-root face
         was a vacuous `check(..., True)` until est-mwm7b.11 FU-4 — it now
         exercises the live-fallback behavior the branch labels. G9b
         (est-mwm7b.12 FU-B, re-tightened by est-mwm7b.15 FU-2) pins the
         COMMITTED snapshot's `note` to the law it actually runs under — a
         listed tag answers only under --forge, only against the forge's
         affirmative 404, a two-forge collision is refused, and the GitHub
         path never ANSWERS from the snapshot while a malformed or unusable
         entry still fails closed there. G9c pins the module docstring to the
         same conjunct list: the two prose surfaces drifting apart is exactly
         what FU-2 reported. H8/H9 (FU-2) pin the behaviour that reworded
         prose claims — on the GitHub path a malformed snapshot and an
         unusable entry each exit 2 naming the tag, with a live gh OPEN
         available; both are green at forge/main (the behaviour always held,
         the prose overstated it) and each reddens with its guard moved under
         `if forge:`. Red on origin/main's pre-#971 wording.
  H1-H7  est-mwm7b.11 — the #956 follow-ups, run offline against the same fake
         gh / fake forge: H1/H2 (FU-1) the snapshot answers ONLY under --forge,
         so a live gh read outranks an as-of-date entry in both directions;
         H3 (FU-2) pins the per-entry unusable guard (green at main, red with
         the guard deleted — the item was that the guard had no test);
         H4/H4b (FU-3) a number that resolves on both forges is refused;
         H5 (FU-4) --retire repairs the non-numeric key that poisoned the
         whole snapshot. H1/H2/H4/H4b/H5 are red on origin/main.
  H6-H7  est-mwm7b.12 FU-A — the unread-forge arm of FU-3 had no pin: in
         state(), `if not forge_reports_absent(why_cache.get(n, "")): return
         None` stops a LISTED entry from answering when the forge failed for
         any reason other than its 404, and mutating that arm to `if False:`
         left the file at 38/0 (an outage would reopen the FU-3 hole). H6
         forces HTTP 500 against a listed entry, H7 forces the unresolved-repo
         face (--forge, no --repo, no git remote); both expect exit 2 naming
         the failure, and the `if False:` mutant reddens both. The behaviour
         held at origin/main — the pin is what was missing.
  EOF    est-mwm7b.15 FU-1 — this file's OWN final newline. The #980 squash
         dropped it (its diff printed the no-newline-at-EOF marker) and no
         gate in the repo
         pins a source file's EOF, so the loss rode to main; the leg is
         self-referential (the byte it checks carries the check) and reddens
         both on a missing and on a doubled terminator.

The script resolves ROOT from its own file location, so every scenario copies
the minimum file set into a scratch dir and mutates THAT — the tree is never
touched. Stdlib only; no network beyond a loopback fake forge (section F);
gh is only ever the fixture or genuinely absent (PATH=).
"""
import ast
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts" / "pr_tag_audit.py"
REPO = "octocat/whatever"  # never contacted: fake gh answers, or gh is absent

ok = True
count_pass = 0
count_fail = 0


def check(label, cond, detail: object = ""):
    global ok, count_pass, count_fail
    if cond:
        count_pass += 1
    else:
        count_fail += 1
    print(("PASS " if cond else "FAIL ") + label + ("" if cond or not detail else f"  {detail}"))
    ok = ok and cond


def make_tree(tmp: Path, readme_mut=None) -> Path:
    """Copy the minimal file set the audit touches; optionally rewrite README.md."""
    tree = tmp / "tree"
    (tree / "scripts").mkdir(parents=True)
    shutil.copy2(SCRIPT, tree / "scripts" / "pr_tag_audit.py")
    for f in ("__init__.py", "wfcommon.py", "orphan_watch.py",
              "wfstart.py",  # bd_2026-11-13-9i1: path-loaded like its siblings — the executed door needs it present
              "notice_spool.py",  # est-i9bn0 H: bound by __init__.py at import — same law
              "cron_bridge.py", "runner_watchdog.py",
              "README.md", "SKILL.md", "AGENTS.md",
              "CONTRIBUTING.md", "INSTALL.md", "CHANGELOG.md"):
        src = ROOT / f
        if src.is_file():
            shutil.copy2(src, tree / f)
    (tree / "references").mkdir()
    for p in sorted((ROOT / "references").glob("*.md")):
        shutil.copy2(p, tree / "references" / p.name)
    if readme_mut:
        p = tree / "README.md"
        p.write_text(readme_mut(p.read_text(encoding="utf-8")), encoding="utf-8")
    return tree


def tag_run_row(text: str, num: int = 47) -> str:
    """Insert the `(open PR #NN)` tag into the shipped `run` action row.

    Keyed on the row's FIRST CELL — the action name the audit and the
    action-table law both read — never on the row's description prose. The
    prose is copy and gets rewritten (v2.7.x shortened it to "Launch an inline
    graph, a file or a library entry."), and a prose anchor silently turned
    every A/E1/G6 leg into a no-op that audited an untagged tree ("nothing to
    age") instead of failing.
    """
    m = re.search(r"^\| `run` \| ", text, re.M)
    assert m, "README lost the `run` action row the fixture tags"
    return text[:m.end()] + f"*(open PR #{num})* " + text[m.end():]


# The fixture's own doc-only tagged row: a HYPOTHETICAL action that the door does
# not and must never dispatch, so this is the sanctioned (open PR #NN) shape.
# (Was `release_lock` until fix/lock-heal-44b SHIPPED that action — a shipped row
# tagged as unshipped is exactly the A1 class the audit fails on, so the fixture
# moved to a permanently-undispatched placeholder. The scenarios below inject THIS
# instead of borrowing whatever the live docs happen to carry — a released tag
# ages to nothing and would go the suite blind (observed at c09c2fc: after the #47
# ageing, B1 saw exit 0 instead of the no-gh exit 2 and C0 crashed on an empty tag
# set).)
def doc_only_tag_row(num: int = 47) -> str:
    return ("| `someday_hypothetical_action` | *(open PR #%d)* A deliberately hypothetical "
            "action that ACTIONS must never dispatch — the sanctioned doc-only tag shape "
            "this fixture injects. |" % num)


DOC_ONLY_TAG_ROW = doc_only_tag_row()


def add_doc_only_tag(text: str, num: int = 47) -> str:
    """Insert DOC_ONLY_TAG_ROW(num) as the last row of the tool action table."""
    needle = "\n\nPlus a `/wf`"
    assert needle in text, "README lost the end-of-table anchor the fixture injects at"
    return text.replace(needle, "\n" + doc_only_tag_row(num) + needle, 1)


def write_inventory(tree: Path, tags: dict) -> Path:
    """Write a GitHub-era snapshot into the copied tree — the address the audit
    reads it at, next to the script (est-mwm7b.9). make_tree never copies the
    COMMITTED snapshot, so every scenario controls its own provenance surface;
    G9 pins the committed file's shape separately."""
    p = tree / "scripts" / "pr_tag_inventory.json"
    p.write_text(json.dumps({"schema": 1, "tags": tags}, indent=2) + "\n", encoding="utf-8")
    return p


def make_fake_gh(tmp: Path, states: dict) -> Path:
    """A deterministic stand-in for gh: answers `pr view N --repo ... --json ...`
    from a {number: OPEN|MERGED|CLOSED} map; unknown number -> exit 3."""
    bindir = tmp / "fakebin"
    bindir.mkdir(exist_ok=True)
    gh = bindir / "gh"
    gh.write_text(
        f"#!{sys.executable}\n"
        "import json, sys\n"
        f"states = {states!r}\n"
        "argv = sys.argv[1:]\n"
        "assert argv[:2] == ['pr', 'view'], argv\n"
        "n = int(argv[2])\n"
        "if n not in states:\n"
        "    sys.exit(3)\n"
        "s = states[n]\n"
        "sys.stdout.write('MERGED\\n' if s == 'MERGED' else s + '\\n')\n",
        encoding="utf-8",
    )
    gh.chmod(0o755)
    return bindir


def run_audit(tree: Path, env: dict, extra_argv: list | None = None):
    argv = extra_argv if extra_argv is not None else ["--repo", REPO]
    r = subprocess.run([sys.executable, str(tree / "scripts" / "pr_tag_audit.py"), *argv],
                       capture_output=True, text=True, env=env, timeout=60)
    return r


NO_GH = {k: v for k, v in os.environ.items() if k not in ("WF_RUNS_ROOT", "HERMES_HOME")}
NO_GH["PATH"] = ""  # gh (and git) genuinely absent; --repo passed so git is not needed

# The snapshot-law conjuncts, stated ONCE and applied to every prose surface
# that claims the law (G9b: the committed note; G9c: the module docstring).
# est-mwm7b.15 FU-2 is exactly the class this shape prevents: the note and the
# docstring both said the GitHub path "never consults" the snapshot, while the
# code reads it on that path too — main() returns exit 2 on a malformed snapshot
# before either path branches, and state() runs the per-entry unusable guard
# ahead of its `if not forge` arm. The GitHub path takes the snapshot's
# VALIDITY and never its answers; H8/H9 pin the behaviour so the reworded prose
# is tested, not asserted.
SNAPSHOT_LAW = (
    ("names the --forge path as the only answering path",
     lambda t: "--forge" in t),
    ("names the forge's affirmative 404 as the only licence to answer",
     lambda t: "404" in t),
    ("says a two-forge collision is refused as ambiguous",
     lambda t: re.search(r"refus|ambiguous", t, re.I) is not None),
    ("says the GitHub path never ANSWERS from the snapshot",
     lambda t: re.search(r"GitHub path.*never answers", t, re.I | re.S) is not None),
    ("says a malformed or unusable entry still fails closed on both paths",
     lambda t: re.search(r"(malformed|unusable)[^.]*\bfails? closed\b[^.]*both paths",
                         t, re.I | re.S) is not None),
    ("drops the old absolute 'never consults' claim",
     lambda t: re.search(r"never consult", t, re.I) is None),
)


def snapshot_law_misses(text: str, per_paragraph: bool = False) -> list:
    """The conjuncts `text` fails to state (empty list = the law is complete).

    per_paragraph: every conjunct must be stated inside ONE paragraph of `text`.
    The whole-text form let conjuncts 0-2 ride words that occur anywhere in a
    long module docstring (`--forge`, `404`, `refused`) and let conjunct 3's
    `re.S` match span paragraphs (est-mwm7b.25 item 1)."""
    if not per_paragraph:
        return [name for name, holds in SNAPSHOT_LAW if not holds(text)]
    paras = [p for p in re.split(r"\n\s*\n", text) if p.strip()]
    return [name for name, holds in SNAPSHOT_LAW if not any(holds(p) for p in paras)]


def snapshot_law_paragraphs(doc: str) -> str:
    """The module-docstring paragraph that STATES the snapshot law — the one naming
    the committed snapshot file — so a conjunct cannot pass on a word that only
    occurs in another section of the docstring (est-mwm7b.25 item 1)."""
    return "\n\n".join(p for p in re.split(r"\n\s*\n", doc)
                        if "pr_tag_inventory.json" in p)


with tempfile.TemporaryDirectory(prefix=".tmp-prtag-", dir=ROOT / "tests") as td:
    tdp = Path(td)

    # ---- A1: shipped `run` row tagged (open PR #47) -> exit 1, names README.md + line
    tree = make_tree(tdp / "a", tag_run_row)
    r = run_audit(tree, NO_GH)  # no gh at all: the shipped-row lie is decidable offline
    check("A1 shipped row tagged (open PR #47) exits nonzero", r.returncode == 1,
          f"exit={r.returncode} out={r.stdout!r} err={r.stderr!r}")
    check("A2 the failure names the file:line and the row",
          re.search(r"README\.md:\d+", r.stdout + r.stderr) is not None
          and "`run`" in r.stdout + r.stderr,
          f"out={r.stdout!r} err={r.stderr!r}")
    check("A3 the message says the row is shipped/dispatched",
          re.search(r"shipped|dispatch", r.stdout + r.stderr, re.I) is not None,
          f"out={r.stdout!r}")
    # A4: same mutation, fake gh says PR #47 is OPEN — the PR being open must NOT save it
    bindir = make_fake_gh(tdp / "a", {47: "OPEN", 84: "OPEN", 121: "OPEN"})
    r = run_audit(tree, {**NO_GH, "PATH": f"{bindir}:{NO_GH['PATH']}"})
    check("A4 open PR state cannot launder a shipped-row tag", r.returncode == 1,
          f"exit={r.returncode} out={r.stdout!r} err={r.stderr!r}")

    # ---- B1/B2: gh genuinely absent, fixture-tagged tree -> exit 2 + named diagnostics
    # (the tag comes from the fixture, not the live docs — an aged tag set would
    # turn exit 2 into a legitimate exit 0 and leave B1/B2 nothing to pin)
    tree = make_tree(tdp / "b", add_doc_only_tag)
    r = run_audit(tree, NO_GH)
    check("B1 missing gh exits 2 (docstring promise), not 1", r.returncode == 2,
          f"exit={r.returncode} err_tail={r.stderr[-160:]!r}")
    diag = r.stdout + r.stderr
    # derive the expected file:line set from the tree itself (same SCAN the audit
    # uses) — every tag present must be named, whatever the docs happen to carry
    # at this commit (was hardcoded to a references/ tag that has since aged to
    # shipped).
    _tag_re = re.compile(r"open PRs?\s+((?:#\d+)(?:[/:,\s-]*#\d+)*)")
    _scan = ["README.md", "SKILL.md", "AGENTS.md", "CONTRIBUTING.md", "INSTALL.md",
             "CHANGELOG.md"] + [str(p.relative_to(tree)) for p in
                                sorted((tree / "references").glob("*.md"))]
    expected = []
    for rel in _scan:
        fp = tree / rel
        if not fp.is_file():
            continue
        for i, line in enumerate(fp.read_text(encoding="utf-8").splitlines(), 1):
            if _tag_re.search(line):
                expected.append(f"{rel}:{i}:")
    check("B2 no-gh diagnostics name file:line and PR number for each tag",
          r"Traceback" not in r.stderr
          and bool(expected)
          and all(e in diag for e in expected)
          and re.search(r"#\d+", diag) is not None,
          f"expected={expected} out={r.stdout[:300]!r} err={r.stderr[:300]!r}")

    # ---- C: state machine with fake gh on the FIXTURE-TAGGED tree
    # (the tree carries the fixture's doc-only #47 row plus whatever open-PR
    # tags the live docs carry at this commit; the fake answers OPEN for every
    # number the tree names, so a real live tag never reads as unverifiable)
    tree = make_tree(tdp / "c", add_doc_only_tag)
    nums = set()
    tree_files = list((tree / "references").glob("*.md")) + [tree / f for f in
                    ("README.md", "SKILL.md", "AGENTS.md", "CONTRIBUTING.md", "INSTALL.md", "CHANGELOG.md")]
    tag_re = re.compile(r"open PRs?\s+((?:#\d+)(?:[/:,\s-]*#\d+)*)")
    for f in tree_files:
        if f.is_file():
            for m in tag_re.finditer(f.read_text(encoding="utf-8")):
                nums.update(int(n) for n in re.findall(r"#(\d+)", m.group(1)))
    check("C0 the audit target tree carries real open-PR tags to audit", bool(nums), nums)
    states_all_open = {n: "OPEN" for n in nums | {47}}
    bindir = make_fake_gh(tdp / "c", states_all_open)
    r = run_audit(tree, {**NO_GH, "PATH": str(bindir)})
    check("C1 every tag pointing at an OPEN PR exits 0", r.returncode == 0,
          f"exit={r.returncode} out={r.stdout!r} err={r.stderr!r}")
    a_num = sorted(nums)[0]
    bindir = make_fake_gh(tdp / "c", {**states_all_open, a_num: "MERGED"})
    r = run_audit(tree, {**NO_GH, "PATH": str(bindir)})
    check(f"C2 merged PR #{a_num} -> exit 1 naming file:line and the rewrite owed",
          r.returncode == 1 and re.search(rf"^\S+\.md:\d+:.*#{a_num}\b", r.stdout, re.M) is not None
          and "shipped in" in r.stdout,
          f"exit={r.returncode} out={r.stdout!r}")
    bindir = make_fake_gh(tdp / "c", {**states_all_open, a_num: "CLOSED"})
    r = run_audit(tree, {**NO_GH, "PATH": str(bindir)})
    check(f"C3 closed PR #{a_num} -> exit 1 with remove-for-closed guidance",
          r.returncode == 1 and re.search(r"closed", r.stdout, re.I) is not None,
          f"exit={r.returncode} out={r.stdout!r}")

    # ---- D: the doc-only sanctioned shape stays green — fixture release_lock row + open #47
    tree = make_tree(tdp / "d", add_doc_only_tag)
    bindir = make_fake_gh(tdp / "d", states_all_open)
    r = run_audit(tree, {**NO_GH, "PATH": str(bindir)})
    check("D unshipped (doc-only) tagged rows are the sanctioned green shape",
          r.returncode == 0 and "OK" in r.stdout,
          f"exit={r.returncode} out={r.stdout!r} err={r.stderr!r}")

    # ---- E: BARE invocation (no --repo) + no git (PATH=): the offline-decidable
    # shipped-row FAIL must OUTRANK repo-resolution unverifiability (adversary R8
    # @ bd5ed44: bare shipped-tagged tree returned exit 2 with only a generic
    # "cannot resolve the GitHub repo" while the --repo twin exited 1 naming the
    # README line — the unconditional FAIL was silenced by the resolvable-only
    # gate, exactly the A1 class of bug on a sibling code path).
    tree = make_tree(tdp / "e1", tag_run_row)
    r = run_audit(tree, NO_GH, extra_argv=[])
    check("E1 bare invocation: shipped-row lie outranks repo-resolution exit 2",
          r.returncode == 1 and "README.md:" in r.stdout and "`run`" in r.stdout,
          f"exit={r.returncode} out={r.stdout!r} err={r.stderr!r}")
    # E2: bare + only doc-only-tagged rows (state needed, undecidable offline):
    # still exit 2, and the diagnostics name every tagged file:line — the same
    # promise the no-gh path makes, never just a generic resolution error.
    tree = make_tree(tdp / "e2", add_doc_only_tag)
    r = run_audit(tree, NO_GH, extra_argv=[])
    _tag_re2 = re.compile(r"open PRs?\s+((?:#\d+)(?:[/:,\s-]*#\d+)*)")
    expected2 = []
    for rel in _scan:
        fp = tree / rel
        if not fp.is_file():
            continue
        for i, line in enumerate(fp.read_text(encoding="utf-8").splitlines(), 1):
            if _tag_re2.search(line):
                expected2.append(f"{rel}:{i}:")
    diag2 = r.stdout + r.stderr
    check("E2 bare invocation names every tagged file:line in the unresolved-repo diagnostics",
          r.returncode == 2 and bool(expected2) and all(e in diag2 for e in expected2)
          and "Traceback" not in r.stderr,
          f"exit={r.returncode} expected={expected2} out={r.stdout[:300]!r} err={r.stderr[:300]!r}")

    # ---- F: --forge reads PR state from a Forgejo/Gitea REST API instead of gh
    # (est-mwm7b: the forge CI job audits with its own job token, no GitHub
    # credential). A local fake server answers GET /api/v1/repos/<repo>/pulls/<n>;
    # PATH= so gh genuinely cannot be the source. Red on the gh-only script: it
    # ignored --forge and exited 2 (gh missing) on every leg.
    import http.server
    import threading
    forge_states: dict = {}
    seen_auth: list = []

    class _FakeForge(http.server.BaseHTTPRequestHandler):
        def do_GET(self):  # noqa: N802 — stdlib handler name
            seen_auth.append(self.headers.get("Authorization"))
            m = re.fullmatch(rf"/api/v1/repos/{re.escape(REPO)}/pulls/(\d+)", self.path)
            spec = forge_states.get(int(m.group(1))) if m else None
            if spec is None or isinstance(spec, int):
                self.send_response(spec or 404)
                self.end_headers()
                return
            body = json.dumps({"number": int(m.group(1)), "merged": spec == "MERGED",
                               "state": "open" if spec == "OPEN" else "closed"}).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *args):
            pass

    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), _FakeForge)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    forge_url = f"http://127.0.0.1:{srv.server_address[1]}"
    fenv = {k: v for k, v in NO_GH.items() if "proxy" not in k.lower()}
    fenv["FORGE_TOKEN"] = "fixture-token"
    fargv = ["--repo", REPO, "--forge", forge_url]
    try:
        tree = make_tree(tdp / "f", add_doc_only_tag)
        forge_states.update(states_all_open)
        r = run_audit(tree, fenv, fargv)
        check("F1 --forge: every tag OPEN on the forge exits 0 with no gh on PATH",
              r.returncode == 0 and "OK" in r.stdout,
              f"exit={r.returncode} out={r.stdout!r} err={r.stderr!r}")
        check("F2 --forge authenticates with FORGE_TOKEN as a token header",
              bool(seen_auth) and set(seen_auth) == {"token fixture-token"}, seen_auth)
        forge_states[a_num] = "MERGED"
        r = run_audit(tree, fenv, fargv)
        check(f"F3 --forge: merged PR #{a_num} -> exit 1 with the shipped-in rewrite owed",
              r.returncode == 1 and f"#{a_num} is MERGED" in r.stdout and "shipped in" in r.stdout,
              f"exit={r.returncode} out={r.stdout!r}")
        forge_states[a_num] = "CLOSED"
        r = run_audit(tree, fenv, fargv)
        check(f"F4 --forge: closed-unmerged PR #{a_num} -> exit 1 with remove guidance",
              r.returncode == 1 and f"#{a_num} is CLOSED" in r.stdout and "closed without merge" in r.stdout,
              f"exit={r.returncode} out={r.stdout!r}")
        forge_states[a_num] = 403
        r = run_audit(tree, fenv, fargv)
        check("F5 --forge: an unreadable PR fails closed (exit 2) naming the HTTP status",
              r.returncode == 2 and "HTTP 403" in r.stdout and "Traceback" not in r.stderr,
              f"exit={r.returncode} out={r.stdout!r} err={r.stderr[:300]!r}")
        forge_states[a_num] = "OPEN"
        r = run_audit(tree, fenv, ["--forge", forge_url, "--repo", REPO])
        check("F6 --forge and --repo parse in either order",
              r.returncode == 0 and "OK" in r.stdout,
              f"exit={r.returncode} out={r.stdout!r} err={r.stderr!r}")
    finally:
        srv.shutdown()
        srv.server_close()

    # ---- G: two-forge provenance (est-mwm7b.9). The forge restarted its PR
    # counter at #1 at the 2026-12-08 trunk cutover, so a GitHub-era tag 404s
    # there — and a 404 is not "closed": the old audit failed the whole run
    # closed (exit 2) on every tree carrying such a tag. The audit now reads
    # provenance from a committed snapshot (scripts/pr_tag_inventory.json:
    # GitHub state read at commit time, no GitHub credential needed in forge
    # CI), keeps the live forge read for forge-era tags, and --retire shrinks
    # the snapshot as docs drop tags. G1/G2/G3/G7/G7b/G8/G8b are red on the
    # pre-fix script; G4/G5/G6 are controls proving the live read and the
    # shipped-row inverse law keep their teeth.
    g_states: dict = {}

    class _FakeForgeG(http.server.BaseHTTPRequestHandler):
        def do_GET(self):  # noqa: N802 — stdlib handler name
            m = re.fullmatch(rf"/api/v1/repos/{re.escape(REPO)}/pulls/(\d+)", self.path)
            spec = g_states.get(int(m.group(1))) if m else None
            if spec is None or isinstance(spec, int):
                self.send_response(spec or 404)
                self.end_headers()
                return
            body = json.dumps({"number": int(m.group(1)), "merged": spec == "MERGED",
                               "state": "open" if spec == "OPEN" else "closed"}).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *args):
            pass

    srv_g = http.server.ThreadingHTTPServer(("127.0.0.1", 0), _FakeForgeG)
    threading.Thread(target=srv_g.serve_forever, daemon=True).start()
    forge_g = f"http://127.0.0.1:{srv_g.server_address[1]}"
    genv = {k: v for k, v in NO_GH.items() if "proxy" not in k.lower()}
    gargv = ["--repo", REPO, "--forge", forge_g]
    try:
        # G1: snapshot-OPEN GitHub-era tag, the forge has no such PR (404) ->
        # exit 0 resolved from the snapshot (was exit 2 — closed conflated
        # with does-not-exist).
        tree = make_tree(tdp / "g1", lambda s: add_doc_only_tag(s, 901))
        write_inventory(tree, {"901": {"state": "OPEN", "checked": "2026-12-09"}})
        r = run_audit(tree, genv, gargv)
        check("G1 GitHub-era tag resolves from the snapshot where the forge 404s",
              r.returncode == 0 and "OK" in r.stdout and "snapshot" in r.stdout,
              f"exit={r.returncode} out={r.stdout!r} err={r.stderr!r}")

        # G2: snapshot-MERGED tag fails as an honest STALE tag (exit 1, rewrite
        # owed, provenance named) — never the exit-2 conflation.
        tree = make_tree(tdp / "g2", lambda s: add_doc_only_tag(s, 901))
        write_inventory(tree, {"901": {"state": "MERGED", "checked": "2026-12-09"}})
        r = run_audit(tree, genv, gargv)
        check("G2 snapshot-MERGED tag fails stale with the rewrite owed and named provenance",
              r.returncode == 1 and "#901 is MERGED" in r.stdout and "shipped in" in r.stdout
              and "snapshot state read 2026-12-09" in r.stdout,
              f"exit={r.returncode} out={r.stdout!r}")

        # G3: an unresolvable tag (no snapshot entry, forge 404) still fails
        # closed, names the tag, and points at the snapshot as the remedy.
        tree = make_tree(tdp / "g3", lambda s: add_doc_only_tag(s, 901))
        write_inventory(tree, {})
        r = run_audit(tree, genv, gargv)
        check("G3 unresolvable tag fails closed (exit 2) naming the tag and the inventory remedy",
              r.returncode == 2 and "#901" in r.stdout and "pr_tag_inventory.json" in r.stdout,
              f"exit={r.returncode} out={r.stdout!r} err={r.stderr[:200]!r}")

        # G4/G5: forge-era tags (no snapshot entry) keep the LIVE forge read —
        # OPEN passes, MERGED fails with the rewrite owed; neither claims the
        # snapshot. (G5 is the item's "a forge PR that genuinely closed on the
        # forge still fails" leg; G6 below is its shipped-row twin.)
        tree = make_tree(tdp / "g4", lambda s: add_doc_only_tag(s, 901))
        g_states[901] = "OPEN"
        r = run_audit(tree, genv, gargv)
        check("G4 forge-era tag still resolves by the live forge read (OPEN -> exit 0)",
              r.returncode == 0 and "OK" in r.stdout and "snapshot" not in r.stdout,
              f"exit={r.returncode} out={r.stdout!r}")
        g_states[901] = "MERGED"
        r = run_audit(tree, genv, gargv)
        check("G5 forge-era MERGED tag fails live with the rewrite owed and no snapshot claim",
              r.returncode == 1 and "#901 is MERGED" in r.stdout
              and "snapshot state read" not in r.stdout,
              f"exit={r.returncode} out={r.stdout!r}")

        # G6: a GENUINELY OPEN PR tag (live forge OPEN, snapshot OPEN) on a
        # shipped action row still fails — the offline inverse law outranks
        # every provenance path (est-4vnq finding 2 survives est-mwm7b.9).
        g_states[901] = "OPEN"
        tree = make_tree(tdp / "g6", lambda s: tag_run_row(add_doc_only_tag(s, 901), 901))
        write_inventory(tree, {"901": {"state": "OPEN", "checked": "2026-12-09"}})
        r = run_audit(tree, genv, gargv)
        check("G6 open PR #901 (live OPEN + snapshot OPEN) cannot save a shipped-row tag",
              r.returncode == 1 and "`run`" in r.stdout and "dispatched" in r.stdout,
              f"exit={r.returncode} out={r.stdout!r}")

        # G7: --retire drops snapshot entries whose tags left the docs,
        # offline (no gh, no forge), naming each drop and rewriting the file.
        tree = make_tree(tdp / "g7", lambda s: add_doc_only_tag(s, 901))
        inv = write_inventory(tree, {"901": {"state": "OPEN", "checked": "2026-12-09"},
                                     "902": {"state": "CLOSED", "checked": "2026-12-09"}})
        r = run_audit(tree, NO_GH, ["--repo", REPO, "--retire"])
        shrunk = json.loads(inv.read_text(encoding="utf-8"))
        check("G7 --retire drops entries whose tags left the docs (offline, names the drop)",
              r.returncode == 0 and "#902" in r.stdout and list(shrunk["tags"]) == ["901"],
              f"exit={r.returncode} out={r.stdout!r} tags={list(shrunk['tags'])}")

        # G7b: every entry referenced -> nothing dropped; the shrink reads the
        # docs, it does not prune on a hunch; schema and note survive.
        tree = make_tree(tdp / "g7b", lambda s: add_doc_only_tag(add_doc_only_tag(s, 902), 901))
        inv = write_inventory(tree, {"901": {"state": "OPEN", "checked": "2026-12-09"},
                                     "902": {"state": "CLOSED", "checked": "2026-12-09"}})
        r = run_audit(tree, NO_GH, ["--repo", REPO, "--retire"])
        kept = json.loads(inv.read_text(encoding="utf-8"))
        check("G7b --retire keeps every entry whose tag the docs still carry",
              r.returncode == 0 and sorted(kept["tags"]) == ["901", "902"]
              and kept.get("schema") == 1,
              f"exit={r.returncode} out={r.stdout!r} tags={sorted(kept.get('tags', {}))}")

        # G8: a malformed snapshot is REFUSED by --retire, never clobbered
        # (self-cleaning must not mean self-deleting on a transient parse bug).
        tree = make_tree(tdp / "g8", lambda s: add_doc_only_tag(s, 901))
        inv = write_inventory(tree, {"902": {"state": "CLOSED", "checked": "2026-12-09"}})
        broken = inv.read_text(encoding="utf-8")[:-2]  # truncate mid-object
        inv.write_text(broken, encoding="utf-8")
        r = run_audit(tree, NO_GH, ["--repo", REPO, "--retire"])
        check("G8 --retire refuses a malformed snapshot (exit 2) leaving the bytes untouched",
              r.returncode == 2 and "malformed" in r.stdout and inv.read_text(encoding="utf-8") == broken,
              f"exit={r.returncode} out={r.stdout!r}")

        # G8b: the audit itself fails EVERY tag closed on a malformed snapshot
        # even when the forge would answer OPEN — a snapshot that cannot be
        # trusted has checked nothing (fail closed, like no-gh).
        r = run_audit(tree, genv, gargv)
        check("G8b audit fails closed (exit 2) on a malformed snapshot despite a live OPEN",
              r.returncode == 2 and "malformed" in r.stdout and "#901" in r.stdout,
              f"exit={r.returncode} out={r.stdout!r} err={r.stderr[:200]!r}")

        # G9: the COMMITTED snapshot (repo root) is schema-clean when present;
        # it is source-only data, so an unpacked release-ZIP root legitimately
        # lacks it (the audit then answers live, exactly like pre-cutover).
        # The .git guard is the #884 shape: test_package_source_only_756's
        # closure audit counts an unguarded ROOT/scripts join as a dependency
        # of the shipped test, and the snapshot is source-only by design.
        if (ROOT / ".git").exists() and (ROOT / "scripts" / "pr_tag_inventory.json").is_file():
            invp = ROOT / "scripts" / "pr_tag_inventory.json"
            raw = json.loads(invp.read_text(encoding="utf-8"))
            check("G9 committed GitHub-era snapshot carries schema=1 and usable entries",
                  raw.get("schema") == 1 and isinstance(raw.get("tags"), dict)
                  and all(re.fullmatch(r"\d+", str(k)) for k in raw["tags"])
                  and all(isinstance(v, dict)
                          and str(v.get("state", "")).upper() in ("OPEN", "MERGED", "CLOSED")
                          and re.fullmatch(r"\d{4}-\d{2}-\d{2}", str(v.get("checked", "")))
                          for v in raw["tags"].values()),
                  raw)
            # G9b (est-mwm7b.12 FU-B, re-tightened by est-mwm7b.15 FU-2): the
            # note must state the LAW the snapshot actually operates under, not
            # a story that overstates it. FU-2's defect was the note's (and the
            # docstring's) absolute "the GitHub path never consults the
            # snapshot": the path does consult it, and refuses every tag on a
            # malformed file and every defective entry on a bad one, on BOTH
            # paths. The conjunct list is shared with G9c, so the two prose
            # surfaces cannot drift apart again; reverse the wording (restore
            # main's sentence) and this leg reddens on the two new conjuncts.
            _note = str(raw.get("note", ""))
            _note_miss = snapshot_law_misses(_note, per_paragraph=True)
            check("G9b committed snapshot note states the snapshot law: --forge answers, affirmative 404, collision refused, GitHub path never answers, malformed/unusable fails closed on both paths",
                  not _note_miss,
                  f"missing {len(_note_miss)}/{len(SNAPSHOT_LAW)}: {_note_miss} — note={_note}")
        else:
            # FU-4 (est-mwm7b.11): this face used to be `check(..., True)` — a leg
            # that passes whatever the code does — and it is the face EVERY
            # unpacked root takes: a release ZIP has no .git, and neither does a
            # `git archive` tree even where the source-only files are present. So
            # the branch now pins the promise its own label makes: with no
            # snapshot the audit answers live and fails closed naming the missing
            # provenance, never crashes, and never claims a snapshot it did not
            # read. Reverse it (treat an absent snapshot as malformed, or let the
            # absent path raise) and both legs redden.
            tree = make_tree(tdp / "g9", lambda s: add_doc_only_tag(s, 901))
            g_states.pop(901, None)   # the tree carries exactly one tag: #901
            r = run_audit(tree, genv, gargv)
            check("G9 unpacked root: no snapshot -> the live 404 fails closed naming the remedy, no crash",
                  r.returncode == 2 and "pr_tag_inventory.json" in r.stdout
                  and "Traceback" not in r.stderr,
                  f"exit={r.returncode} out={r.stdout[:300]!r} err={r.stderr[:200]!r}")
            g_states[901] = "OPEN"
            r = run_audit(tree, genv, gargv)
            check("G9 unpacked root: a forge-era tag answers live with no snapshot consulted",
                  r.returncode == 0 and "OK" in r.stdout and "snapshot" not in r.stdout,
                  f"exit={r.returncode} out={r.stdout!r}")

        # ---- G9c (est-mwm7b.15 FU-2): the MODULE DOCSTRING states the same
        # law in the same words. G9b pinned only the committed note, which is
        # precisely how the two prose surfaces drifted into the same wrong
        # absolute. Deliberately outside the .git guard: scripts/pr_tag_audit.py
        # SHIPS (pack.py lists it because this file executes it), so the leg
        # also runs on an unpacked root — the note it must agree with is
        # source-only data and is pinned by G9b wherever it exists. Reverse it:
        # restore main's docstring wording and this leg reddens on the two new
        # conjuncts while every behavioural leg stays green (docs-only change).
        _doc = ast.get_docstring(ast.parse(SCRIPT.read_text(encoding="utf-8"))) or ""
        _doc_para = snapshot_law_paragraphs(_doc)
        _doc_miss = snapshot_law_misses(_doc_para, per_paragraph=True)
        check("G9c the docstring paragraph that names scripts/pr_tag_inventory.json states "
              "the whole snapshot law on its own (every conjunct inside that paragraph)",
              not _doc_miss and _doc_para != "",
              f"missing {len(_doc_miss)}/{len(SNAPSHOT_LAW)}: {_doc_miss}")
        _doc_stripped = re.sub(r"TWO-FORGE PROVENANCE.*", "TWO-FORGE PROVENANCE (mutated): "
                               "see scripts/pr_tag_inventory.json.", _doc, flags=re.S)
        _doc_stripped = _doc_stripped.replace("--forge", "--via").replace("--via", "via")
        check("…and G9c has teeth: the same docstring with the law stripped out of that "
              "paragraph reddens it, though `--forge`/`404`/`refused` still sit in other "
              "paragraphs (est-mwm7b.25 item 1)",
              bool(_doc_stripped != _doc)
              and snapshot_law_misses(snapshot_law_paragraphs(_doc_stripped),
                                      per_paragraph=True) != [])

        # ---- H: the #956 follow-ups (est-mwm7b.11). Same fixtures, still fully
        # offline: fake gh on PATH, or the loopback fake forge, never a network.
        # H1/H2/H4/H4b/H5 are red on origin/main; H3 pins a guard that already
        # held there (the item was that nothing tested it) and reddens with the
        # guard deleted — see the receipt's mutation table.

        # H1 (FU-1, P3): the GitHub ci.yml path passes no --forge, so a working
        # live gh read must outrank an as-of-date snapshot entry. The pre-fix
        # order consulted the snapshot FIRST, so a tag whose PR merged after the
        # snapshot was read printed OK / exit 0 — the tag launders its own staleness.
        tree = make_tree(tdp / "h1", lambda s: add_doc_only_tag(s, 901))
        write_inventory(tree, {"901": {"state": "OPEN", "checked": "2026-12-09"}})
        h_gh_dir = make_fake_gh(tdp / "h1", {**states_all_open, 901: "MERGED"})
        r = run_audit(tree, {**NO_GH, "PATH": str(h_gh_dir)})
        check("H1 (FU-1) GitHub path: live gh MERGED outranks a snapshot OPEN (stale tag, exit 1)",
              r.returncode == 1 and "#901 is MERGED" in r.stdout and "shipped in" in r.stdout,
              f"exit={r.returncode} out={r.stdout!r} err={r.stderr[:200]!r}")

        # H2 (FU-1, the other direction): the snapshot never answers on the
        # GitHub path — not even to FAIL. A snapshot MERGED while gh answers OPEN
        # is a PR that was unmerged after the read (a revert, a re-opened head):
        # the live state is the current fact and the tag is still honest. Pre-fix
        # this leg exits 1 on the snapshot alone, aging a live PR.
        write_inventory(tree, {"901": {"state": "MERGED", "checked": "2026-12-09"}})
        make_fake_gh(tdp / "h1", {**states_all_open, 901: "OPEN"})

        r = run_audit(tree, {**NO_GH, "PATH": str(h_gh_dir)})
        check("H2 (FU-1) GitHub path: live gh OPEN outranks a snapshot MERGED (still open, exit 0)",
              r.returncode == 0 and "OK" in r.stdout and "snapshot" not in r.stdout,
              f"exit={r.returncode} out={r.stdout!r} err={r.stderr[:200]!r}")

        # H3 (FU-2): a defective entry poisons exactly its own number, even on the
        # path that holds a credential and could read the live state. Deletion of
        # the `if n in inv_unusable:` arm is what this leg kills (#956 r3: the arm
        # survived at 30/30 with no test).
        tree = make_tree(tdp / "h3", lambda s: add_doc_only_tag(s, 901))
        write_inventory(tree, {"901": {"state": "BOGUS", "checked": "2026-12-09"}})
        g_states[901] = "OPEN"
        r = run_audit(tree, genv, gargv)
        check("H3 (FU-2) an unusable snapshot entry fails closed even while the forge answers OPEN",
              r.returncode == 2 and "unusable" in r.stdout and "#901" in r.stdout
              and "BOGUS" in r.stdout,
              f"exit={r.returncode} out={r.stdout!r} err={r.stderr[:200]!r}")

        # H4/H4b (FU-3): one integer can be a PR on EACH forge after the cutover.
        # Answering GitHub-era there hid a forge merge behind a stale OPEN, and
        # --retire kept the entry for as long as a doc named the number. The cure
        # refuses the number: the snapshot answers only against the forge's
        # affirmative 404, so any live answer is a collision. H4b pins that the
        # refusal keys on the collision, not on the forge's verdict — a
        # "prefer the forge only when it says MERGED" mutant dies here.
        write_inventory(tree, {"901": {"state": "OPEN", "checked": "2026-12-09"}})
        g_states[901] = "MERGED"
        r = run_audit(tree, genv, gargv)
        check("H4 (FU-3) a number that resolves on both forges is refused (exit 2), not answered GitHub-era",
              r.returncode == 2 and "both forges" in r.stdout and "ambiguous" in r.stdout,
              f"exit={r.returncode} out={r.stdout!r} err={r.stderr[:200]!r}")
        g_states[901] = "OPEN"
        r = run_audit(tree, genv, gargv)
        check("H4b (FU-3) the refusal is the collision itself: a live OPEN twin is refused too",
              r.returncode == 2 and "both forges" in r.stdout,
              f"exit={r.returncode} out={r.stdout!r}")

        # H5 (FU-4): a non-numeric key is not a tag — inventory_data reads the
        # WHOLE snapshot as malformed on one, which blocks every tag. --retire
        # kept such a key, so the one command that could repair the state could
        # never repair it. The leg forces the poisoned state, retires, and proves
        # the snapshot answers again.
        tree = make_tree(tdp / "h5", lambda s: add_doc_only_tag(s, 901))
        inv = write_inventory(tree, {"901": {"state": "OPEN", "checked": "2026-12-09"},
                                     "901b": {"state": "OPEN", "checked": "2026-12-09"}})
        g_states.pop(901, None)
        r = run_audit(tree, genv, gargv)
        check("H5 pre-state: one non-numeric key makes the whole snapshot malformed (exit 2)",
              r.returncode == 2 and "malformed" in r.stdout,
              f"exit={r.returncode} out={r.stdout[:300]!r}")
        r = run_audit(tree, NO_GH, ["--repo", REPO, "--retire"])
        repaired = json.loads(inv.read_text(encoding="utf-8"))
        check("H5 (FU-4) --retire drops the non-numeric key it can never age, naming the repair",
              r.returncode == 0 and list(repaired["tags"]) == ["901"]
              and "repaired" in r.stdout and "901b" in r.stdout,
              f"exit={r.returncode} out={r.stdout!r} tags={list(repaired.get('tags', {}))}")
        r = run_audit(tree, genv, gargv)
        check("H5 (FU-4) the repaired snapshot answers the tag again (exit 0, resolved from the entry)",
              r.returncode == 0 and "snapshot" in r.stdout,
              f"exit={r.returncode} out={r.stdout!r} err={r.stderr[:200]!r}")

        # H6/H7 (est-mwm7b.12 FU-A): the unread-forge arm — a LISTED entry may
        # answer only against the forge's affirmative 404, never over an unread
        # state. H6: the forge is up but the PR read fails with HTTP 500 (an
        # outage face). The arm's mutant `if False:` lets the snapshot answer
        # straight through the outage — exactly the FU-3 hole reopened by an
        # outage (a GitHub-era number may in fact be a merged forge PR).
        tree = make_tree(tdp / "h6", lambda s: add_doc_only_tag(s, 901))
        write_inventory(tree, {"901": {"state": "OPEN", "checked": "2026-12-09"}})
        g_states[901] = 500
        r = run_audit(tree, genv, gargv)
        check("H6 (FU-A) listed entry + forge HTTP 500 -> exit 2 naming the forge failure, never a snapshot answer",
              r.returncode == 2 and "#901" in r.stdout and "HTTP 500" in r.stdout
              and "resolved from the GitHub-era snapshot" not in r.stdout
              and "Traceback" not in r.stderr,
              f"exit={r.returncode} out={r.stdout!r} err={r.stderr[:200]!r}")

        # H7 (FU-A, the arm's second face): --forge with no --repo and no git
        # remote. The live read never happens, so nothing affirmatively 404s —
        # an unresolved repo is an unread state, and the entry must not answer
        # over it. PATH="" (genv): git genuinely absent, the documented
        # --repo-fallback face.
        tree = make_tree(tdp / "h7", lambda s: add_doc_only_tag(s, 901))
        write_inventory(tree, {"901": {"state": "OPEN", "checked": "2026-12-09"}})
        r = run_audit(tree, genv, ["--forge", forge_g])
        check("H7 (FU-A) listed entry + --forge with no repo -> exit 2 'repo unresolved', never a snapshot answer",
              r.returncode == 2 and "#901" in r.stdout and "repo unresolved" in r.stdout
              and "resolved from the GitHub-era snapshot" not in r.stdout
              and "Traceback" not in r.stderr,
              f"exit={r.returncode} out={r.stdout!r} err={r.stderr[:200]!r}")
        g_states.pop(901, None)

        # ---- H8/H9 (est-mwm7b.15 FU-2): the GitHub path DOES consult the
        # snapshot — it just never answers from it. G8b and H3 pinned the two
        # fail-closed faces only under --forge, which is how the docstring and
        # the committed note could claim the GitHub path "never consults" it.
        # These two legs replay those fixtures with the fake gh instead of the
        # fake forge: a live OPEN is available for the tagged PR, and the
        # snapshot must still refuse the tag. Both are GREEN at forge/main —
        # the behaviour always held, the prose was the bug — and each reddens
        # when its guard is moved under `if forge:` (receipt's mutation table),
        # so the reworded claim is pinned rather than asserted.
        tree = make_tree(tdp / "h8", lambda s: add_doc_only_tag(s, 901))
        inv8 = write_inventory(tree, {"901": {"state": "OPEN", "checked": "2026-12-09"}})
        inv8.write_text(inv8.read_text(encoding="utf-8")[:-2], encoding="utf-8")  # malformed
        h8_gh = make_fake_gh(tdp / "h8", {**states_all_open, 901: "OPEN"})
        r = run_audit(tree, {**NO_GH, "PATH": str(h8_gh)})
        check("H8 (FU-2) GitHub path: a malformed snapshot fails closed (exit 2, names the tag) with a live gh OPEN available",
              r.returncode == 2 and "malformed" in r.stdout and "#901" in r.stdout
              and "Traceback" not in r.stderr,
              f"exit={r.returncode} out={r.stdout[:300]!r} err={r.stderr[:200]!r}")

        # H9: the per-entry face. state() marks exactly the defective number
        # unusable BEFORE its `if not forge` arm, so a live OPEN cannot save it.
        tree = make_tree(tdp / "h9", lambda s: add_doc_only_tag(s, 901))
        write_inventory(tree, {"901": {"state": "BOGUS", "checked": "2026-12-09"}})
        h9_gh = make_fake_gh(tdp / "h9", {**states_all_open, 901: "OPEN"})
        r = run_audit(tree, {**NO_GH, "PATH": str(h9_gh)})
        check("H9 (FU-2) GitHub path: one unusable entry fails closed (exit 2, names the entry) with a live gh OPEN available",
              r.returncode == 2 and "unusable" in r.stdout and "#901" in r.stdout
              and "BOGUS" in r.stdout and "Traceback" not in r.stderr,
              f"exit={r.returncode} out={r.stdout[:300]!r} err={r.stderr[:200]!r}")
    finally:
        srv_g.shutdown()
        srv_g.server_close()

# ---- EOF (est-mwm7b.15 FU-1): this file's own final newline. #980's squash
# ended the file at `sys.exit(0 if ok else 1)` with no terminator
# (`\ No newline at end of file` in its diff); origin/main had ended with `\n`,
# and no gate in the repo pins a source file's EOF, so the loss rode to main.
# The pin is self-referential by design: the byte it checks is the byte that
# carries the check. Reversed, it reddens — main's bytes fail the endswith arm,
# and a doubled terminator fails the `not endswith(b"\n\n")` arm (receipt's
# mutation table), so neither half of the claim is decoration.
_self_bytes = Path(__file__).resolve().read_bytes()
check("EOF (FU-1 est-mwm7b.15) this test file ends with exactly one newline",
      _self_bytes.endswith(b"\n") and not _self_bytes.endswith(b"\n\n"),
      repr(_self_bytes[-40:]))

print(f"TOTAL {count_pass} PASS {count_fail} FAIL")
sys.exit(0 if ok else 1)
