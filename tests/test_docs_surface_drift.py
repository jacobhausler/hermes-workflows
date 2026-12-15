"""Docs-surface drift guard, two halves over one shipped set of bytes.

HALF 1 — the README's tool-action table must name exactly the actions the door
ACTUALLY dispatches, in both directions:

  * every dispatched action has a table row (a silent new action is undocumented);
  * a table row without code is an unshipped claim and must carry an
    `(open PR #NN)` tag (the doc-only direction);
  * INVERSE: a row for an action that IS dispatched must NOT carry an
    `(open PR #NN)` tag — even while that PR is open. A shipped action tagged as
    unshipped is the same lie in the other direction; the tag says "only a
    human knows whether this is real", and for a dispatched action the code
    already answered. (Reconcile est-4vnq finding 2.)

Why actual dispatch and not source text (finding 1 / R6): an earlier revision
of this pin regex-scanned `__init__.py` source for `"name": act_` pairs, so a
callable added to ACTIONS by any edit shape the regex missed stayed invisible:
a mutation adding `"probe": lambda a: True` to ACTIONS with no README row left
the old pin printing `ALL PASS: docs surface matches code` (exit 0) while the
imported door demonstrably had a 13th dispatched key. The pin must execute the
isolated door and compare ACTUAL dispatch keys. Checks 7a-7e below are the
mutation self-proof, run every time: they re-assert each direction bites, so
this pin can never again silently degrade into theater.

HALF 2 — every local reference a SHIPPED doc makes must resolve INSIDE the
shipped set (hwsep-iyc w1-01/w1-02, ledger v3). A doc that links a path the
pack omits, or hands over `tests/…`/`scripts/…` in backticks as a command to
run, gives an installed operator an address that is not there: the 2.7.2 ZIP
carried 36 dangling relative links (two of them in the auto-loaded SKILL.md)
and 30+ backticked non-member paths, and no gate resolved any of them. The
sweep walks the members `scripts/pack.py` ITSELF selects in a checkout or
records in SHA256SUMS in the ZIP. It reads each shipped `.md` and resolves
markdown link/image/reference-definition targets plus
root-relative `tests/`/`scripts/` tokens in inline code AND in fenced command
lines. Members are the authority — the checkout's other files are not
addresses a reader of the ZIP has.

Two sanctioned escape hatches, both visible in the text the reader sees:

  * `source-only` on a line — the path is a repo-checkout tool by design
    (`scripts/make_public.py`, `tests/timing.json`, a source-only test), so
    the line SAYS so and an installed reader is not told to run it;
  * a `doc-refs: historical` header in a file's first 20 lines — the file
    records what earlier releases shipped (CHANGELOG.md), so its citations
    name that release's tree, not today's member set. Those rows are reported
    as `historical=N`, never silently dropped, and the marker never exempts a
    link.

Both halves are mutation-proved (7a-7e for the table, 9a-9e for the resolver)
so neither can degrade into a silent pass.

Shipped/unshipped tag STATES (merged? closed?) are a separate half of the same
law, audited against GitHub by scripts/pr_tag_audit.py — which now enforces
this inverse direction too, independently of this file.

Two entry points, one check body: `python3 tests/test_docs_surface_drift.py`
(suite runner: PASS/FAIL lines, exit 0 = green) and
`python3 -m unittest tests.test_docs_surface_drift -v` (the same checks as a
test case, reporting `unresolved=0`).
"""
import importlib.util
import posixpath
import re
import sys
import tempfile
import unittest
from pathlib import Path
from urllib.parse import unquote

root = Path(__file__).resolve().parents[1]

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


def load_door(door_dir: Path):
    """Execute the isolated door by path and return its ACTUAL ACTIONS dict.

    Import is cheap: the door binds wfcommon by path and every host import is
    lazy (measured ~0.06 s). A door that cannot be executed is a hard failure,
    never a silent skip to the old regex path.
    """
    name = f"_hw_door_surface_probe_{abs(hash(str(door_dir))) % 10**8}"
    spec = importlib.util.spec_from_file_location(name, door_dir / "__init__.py")
    assert spec is not None and spec.loader is not None, f"door not loadable from {door_dir}"
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    actions = getattr(mod, "ACTIONS", None)
    assert isinstance(actions, dict) and actions, f"{door_dir}: no non-empty ACTIONS dict"
    return actions


TABLE_ANCHOR = "## The `workflow` tool"
TABLE_END = "Plus a `/wf`"
TAG_RE = re.compile(r"open PRs?\s+#\d+")


def table_rows(readme_text: str) -> dict:
    """action -> full row line, from the rows under the tool-table anchor.

    wf165c/B3: a duplicate row for the same action used to SILENTLY OVERWRITE —
    a tagged shipped row followed by an untagged copy read as untagged and the
    inverse check went blind. Occurrences are counted; check 6b holds the line.
    """
    section = readme_text.split(TABLE_ANCHOR, 1)
    assert len(section) == 2, f"README lost the {TABLE_ANCHOR!r} section the action table lives in"
    table = section[1].split(TABLE_END, 1)[0]
    rows = {}
    seen: dict = {}
    for line in table.splitlines():
        m = re.match(r"^\|\s*`([a-z_]+)`\s*\|", line.strip())
        if m:
            action = m.group(1)
            seen[action] = seen.get(action, 0) + 1
            rows[action] = line.strip()
    rows["__duplicates__"] = sorted(a for a, n in seen.items() if n > 1)
    assert rows, "README action table parsed zero rows — did the table shape change? Fix this test WITH the README."
    return rows


def compare(code_actions: set, rows: dict) -> dict:
    """Pure bidirectional comparison — the self-proof mutates inputs, never the tree."""
    real = {a: r for a, r in rows.items() if a != "__duplicates__"}
    return {
        "missing": sorted(code_actions - set(real)),
        "extra_untagged": sorted(a for a in set(real) - code_actions if not TAG_RE.search(real[a])),
        "shipped_tagged": sorted(a for a in code_actions & set(real) if TAG_RE.search(real[a])),
    }


# ---- 1: the door executes and exposes a real dispatch dict (the single source of truth)
try:
    door_actions = load_door(root)
    check("1 door executes isolated and exposes ACTIONS", True)
except Exception as exc:  # noqa: BLE001 — any load failure is a hard red, never a skip
    door_actions = {}
    check("1 door executes isolated and exposes ACTIONS", False, f"{type(exc).__name__}: {exc}")

check("2 every ACTIONS value is callable (dispatch would execute it)",
      bool(door_actions) and all(callable(v) for v in door_actions.values()),
      sorted(k for k, v in door_actions.items() if not callable(v)))
code_actions = set(door_actions)

# ---- core sanity: the verbs the README and every doc promise
check("3 core verbs present in ACTUAL dispatch",
      {"run", "status", "wait", "library"} <= code_actions and len(code_actions) >= 11,
      sorted(code_actions))

readme = (root / "README.md").read_text(encoding="utf-8")
rows = table_rows(readme)

# ---- 4: forward direction — every dispatched action has a row
res = compare(code_actions, rows)
check("4 README action table names every code action",
      not res["missing"], f"README action table missing code actions: {res['missing']}")

# ---- 5: doc-only direction — an unshipped row must carry an open-PR tag
check("5 unshipped rows are PR-tagged",
      not res["extra_untagged"],
      f"README documents action(s) not in code and not PR-tagged: {res['extra_untagged']}")

# ---- 6: INVERSE direction — a dispatched action's row must not claim unshipped
check("6 no shipped action carries an open-PR tag (inverse assertion)",
      not res["shipped_tagged"],
      f"shipped action row(s) tagged (open PR #NN) while dispatched: {res['shipped_tagged']} "
      f"— remove the tag or un-shim the code")

# ---- 6b: duplicate rows for one action are a drift-hiding hazard (wf165c/B3):
# a tagged shipped row followed by an untagged copy used to overwrite silently
# and blind checks 4-6. One row per action, full stop.
check("6b no action appears twice in the README action table",
      not rows["__duplicates__"],
      f"duplicate row(s) for action(s): {rows['__duplicates__']} — last-write-wins hid drift")


# ---- 7: mutation self-proof — every direction bites, asserted every run.
# The observed theater this replaces (finding 1, R6): adding
# `"probe": lambda a: True` to ACTIONS with no README row left the old
# source-regex pin printing `ALL PASS: docs surface matches code` / exit 0.
# The actual-dispatch comparison below must instead fail 7a naming `probe`.
def _mutated_door(extra_key: str):
    tmp = Path(tempfile.mkdtemp(prefix=".tmp-door-mut-"))
    for f in ("__init__.py", "wfcommon.py", "orphan_watch.py", "wfstart.py",
              "notice_spool.py"):  # est-i9bn0 H: __init__.py binds it at import
        (tmp / f).write_bytes((root / f).read_bytes())
    p = tmp / "__init__.py"
    src = p.read_text(encoding="utf-8")
    # hwsep-tnz w1-06: the verb list is ACTION_ARG_KEYS, and dispatch derives from
    # it, so the mutation adds the verb where the door now keeps it — a ROW plus a
    # bound handler. (The old ACTIONS dict literal is gone; a mutation that only
    # touched the enum would prove nothing, since no enum is hand-kept any more.)
    m = re.search(r"\bACTION_ARG_KEYS\s*=\s*\{\s*", src)
    assert m, "ACTION_ARG_KEYS table shape changed — update _mutated_door WITH the code"
    src = src[:m.end()] + f'"{extra_key}": (),\n    ' + src[m.end():]
    a = re.search(r"^ACTIONS\s*=.*\n", src, re.M)
    assert a, "ACTIONS derivation shape changed — update _mutated_door WITH the code"
    src = (src[:a.start()] + f"def act_{extra_key}(args):\n    return {{}}\n\n"
           + src[a.start():])
    p.write_text(src, encoding="utf-8")
    return load_door(tmp)


def _untagged_row(row: str) -> str:
    return TAG_RE.sub("(nobody remembers)", row)


with tempfile.TemporaryDirectory(prefix=".tmp-table-mut-") as td:
    # Synthetic baseline: one clean untagged row per dispatched action — the
    # self-proofs must be pure logic, independent of whatever state the live
    # table happens to be in (that state is checks 4-6's job).
    synth = {a: f"| `{a}` | does the thing |" for a in sorted(code_actions)}
    # 7a: an action that exists ONLY in actual dispatch (invisible to a source regex)
    mut = compare(set(_mutated_door("probe_probe")) | code_actions, synth)
    check("7a actual-dispatch addition with no row goes RED naming it",
          mut["missing"] == ["probe_probe"], mut)
    # 7b: a dropped row goes RED naming it
    victim = sorted(code_actions)[0]
    dropped = dict(synth)
    dropped.pop(victim)
    check("7b dropped table row goes RED naming it",
          compare(code_actions, dropped)["missing"] == [victim], victim)
    # 7c: a shipped row tagged as unshipped goes RED naming it (inverse bite)
    shipped_row = sorted(code_actions)[0]
    tagged = dict(synth)
    tagged[shipped_row] = synth[shipped_row] + " (open PR #0)"
    check("7c shipped row tagged (open PR) goes RED naming it",
          compare(code_actions, tagged)["shipped_tagged"] == [shipped_row], shipped_row)
    # 7d: an untagged doc-only row goes RED naming it
    doc_key = "doc_only_probe"
    good = dict(synth, **{doc_key: synth[sorted(code_actions)[0]] + " (open PR #0)"})
    check("7d tagged doc-only row is the sanctioned shape",
          compare(code_actions, good)["extra_untagged"] == [], good)
    stripped = dict(synth, **{doc_key: _untagged_row(good[doc_key])})
    check("7d untagged doc-only row goes RED naming it",
          compare(code_actions, stripped)["extra_untagged"] == [doc_key], doc_key)
    # 7e: the wf165c/B3 attack, at the REAL parser — replay the README with a
    # TAGGED copy of one shipped action's row injected immediately BEFORE the
    # real (untagged) row: the exact pair the old last-write-wins read as a
    # clean untagged shipped row, blinding checks 4-6. table_rows now counts
    # occurrences, so the duplicate itself is named RED whatever the tags say.
    dupe = sorted(code_actions)[0]
    lines = readme.splitlines()
    for i, ln in enumerate(lines):
        if re.match(r"^\|\s*`" + re.escape(dupe) + r"`\s*\|", ln.strip()):
            injected = lines[:i] + [ln.strip() + " (open PR #0)", ln.strip()] + lines[i + 1 :]
            break
    else:
        injected = None
    reparsed = table_rows("\n".join(injected)) if injected is not None else {}
    check("7e duplicate-row pair (tagged then untagged) REDs the real parse",
          injected is not None and reparsed.get("__duplicates__") == [dupe],
          f"replay-injected duplicate row for {dupe!r} not named by table_rows")


# ---- 8: HALF 2 — every local reference in a shipped doc resolves inside the pack.
INLINE_LINK = re.compile(r"!?\[[^\]]*\]\(\s*<?([^)\s>]+)>?(?:\s+\"[^\"]*\")?\s*\)")
REF_DEFINITION = re.compile(r"^\s*\[[^\]]+\]:\s*<?(\S+?)>?\s*$")
HTML_REF = re.compile(r"""(?:src|href)\s*=\s*["']([^"']+)["']""")
INLINE_CODE = re.compile(r"`+([^`]+)`+")
# A root-relative repo path named as a command or a citation. The leading
# boundary keeps `mytests/x` and mid-word text out; the trailing strip below
# drops the punctuation a sentence puts after a path.
PATH_TOKEN = re.compile(r"(?:^|[\s(=:,'])((?:tests|scripts)/[A-Za-z0-9_./+-]+)")
FENCE = re.compile(r"^\s*(?:```|~~~)")
EXTERNAL = re.compile(r"^(?:[a-z][a-z0-9+.\-]*:|#|//)", re.I)
SOURCE_ONLY_MARK = "source-only"
HISTORY_MARK = "doc-refs: historical"


def packed_members(source_root: Path = root) -> set:
    """Resolve against the approved source inventory, never arbitrary local files."""
    checkout = (source_root / ".git").exists()
    packer = source_root / "scripts" / "pack.py"
    ledger = source_root / "SHA256SUMS"
    if checkout or (packer.is_file() and not ledger.is_file()):
        name = "_hw_pack_members_probe"
        spec = importlib.util.spec_from_file_location(name, packer)
        assert spec is not None and spec.loader is not None, f"packer not loadable from {packer}"
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        if checkout:
            return {rel for rel, _ in mod.collect_sources()}
        # A clean git archive has no index or release ledger. The digest is
        # what makes this inventory authoritative, not the directory listing.
        paths = sorted(p.relative_to(source_root).as_posix() for p in source_root.rglob("*")
                       if p.is_file() and "__pycache__" not in p.relative_to(source_root).parts
                       and not mod._denied(p.relative_to(source_root).as_posix()))
        if mod._member_digest(paths) != mod.APPROVED_MEMBERS_SHA256:
            raise ValueError("tree is not verifiable: source archive differs from approved membership")
        return set(paths)

    # In the release ZIP, local files not in the ledger are never members.
    if not ledger.is_file():
        raise ValueError("tree is not verifiable: missing package ledger SHA256SUMS")
    members = set()
    for row in ledger.read_text(encoding="utf-8").splitlines():
        digest, _, rel = row.partition("  ")
        if (not re.fullmatch(r"[0-9a-f]{64}", digest) or not rel or Path(rel).is_absolute()
                or ".." in Path(rel).parts or rel in members or not (source_root / rel).is_file()):
            raise ValueError(f"invalid or missing package member: {rel!r}")
        members.add(rel)
    if not {"README.md", "INSTALL.md", "SKILL.md"} <= members:
        raise ValueError("tree is not verifiable: incomplete documentation ledger")
    return members


def _is_placeholder(token: str) -> bool:
    """`tests/<case>.py`, `scripts/*.py`, `tests/…` are shapes, not addresses."""
    return any(c in token for c in "<>{}*") or "…" in token or "..." in token


def _resolves(target: str, members: set) -> bool:
    """A file member, or a directory that CONTAINS members (a map row)."""
    return (not target or target in members
            or any(m.startswith(target.rstrip("/") + "/") for m in members))


def _norm_link(doc: str, raw: str) -> str:
    """Resolve a markdown target relative to its own doc; strip anchor/query."""
    target = unquote(raw.strip().split("#", 1)[0].split("?", 1)[0])
    if target.startswith("/"):
        return posixpath.normpath(target.lstrip("/"))
    return posixpath.normpath(posixpath.join(posixpath.dirname(doc), target)) if target else ""


def doc_references(doc: str, text: str) -> list:
    """(line, kind, written-form, resolved-target) for every local reference.

    Links are always resolved (a link IS an address). `tests/`/`scripts/`
    tokens are resolved in inline code and inside fenced blocks — the fenced
    block is where a doc hands over a command line to copy, so it is the
    highest-cost place to be wrong. A line carrying the `source-only` marker
    has already said its path is not in the pack; that exempts the line's path
    tokens only, never a link on the same line.
    """
    out = []
    in_fence = False
    for lineno, line in enumerate(text.splitlines(), 1):
        if FENCE.match(line):
            in_fence = not in_fence
            continue
        marked = SOURCE_ONLY_MARK in line.lower()
        if in_fence:
            if not marked:
                for token in PATH_TOKEN.findall(line):
                    token = token.rstrip(".,;:)")
                    if not _is_placeholder(token):
                        out.append((lineno, "path", token, posixpath.normpath(token)))
            continue
        for regex in (INLINE_LINK, HTML_REF, REF_DEFINITION):
            for raw in regex.findall(line):
                if EXTERNAL.match(raw) or _is_placeholder(raw):
                    continue
                out.append((lineno, "link", raw, _norm_link(doc, raw)))
        if not marked:
            for code in INLINE_CODE.findall(line):
                for token in PATH_TOKEN.findall(" " + code):
                    token = token.rstrip(".,;:)")
                    if not _is_placeholder(token):
                        out.append((lineno, "path", token, posixpath.normpath(token)))
    return out


def scan_docs(source_root: Path, members: set):
    """(unresolved, historical) rows over every shipped .md member."""
    unresolved, historical = [], []
    for doc in sorted(m for m in members if m.endswith(".md")):
        text = (source_root / doc).read_text(encoding="utf-8")
        is_history = HISTORY_MARK in "\n".join(text.splitlines()[:20]).lower()
        for lineno, kind, written, target in doc_references(doc, text):
            if _resolves(target, members):
                continue
            row = f"{doc}:{lineno} {kind} {written}"
            (historical if is_history else unresolved).append(row)
    return unresolved, historical


MEMBERS = packed_members()
UNRESOLVED, HISTORICAL = scan_docs(root, MEMBERS)
check("8 every local reference in a shipped doc resolves inside the pack",
      not UNRESOLVED,
      f"{len(UNRESOLVED)} unresolved of {len(MEMBERS)} members: " + "; ".join(UNRESOLVED[:12])
      + (f" … +{len(UNRESOLVED) - 12} more" if len(UNRESOLVED) > 12 else ""))
print(f"doc references: members={len(MEMBERS)} unresolved={len(UNRESOLVED)} "
      f"historical={len(HISTORICAL)}")


def _misses(doc: str, text: str, members=None) -> list:
    return [row for row in doc_references(doc, text)
            if not _resolves(row[3], {"tests/test_real.py", "scripts/ship.py", "docs/x.md"}
                             if members is None else members)]


# ---- 9: mutation self-proof for HALF 2 — the sweep must bite, and only its two
# declared hatches may hold a miss. Each leg names the exact row a reviewer would
# otherwise have to trust prose for.
check("9a a dangling relative link is named RED",
      _misses("docs/x.md", "see [it](gone.md)") == [(1, "link", "gone.md", "docs/gone.md")],
      _misses("docs/x.md", "see [it](gone.md)"))
check("9b a backticked non-member path is named RED",
      _misses("AGENTS.md", "run `python3 scripts/make_public.py x`")
      == [(1, "path", "scripts/make_public.py", "scripts/make_public.py")],
      _misses("AGENTS.md", "run `python3 scripts/make_public.py x`"))
check("9c a fenced command line is read, not skipped",
      _misses("AGENTS.md", "```sh\npython3 scripts/gone.py\n```")
      == [(2, "path", "scripts/gone.py", "scripts/gone.py")],
      _misses("AGENTS.md", "```sh\npython3 scripts/gone.py\n```"))
check("9d source-only holds that path token but never a link on its line",
      _misses("AGENTS.md", "`scripts/gone.py` # source-only: checkout tool") == []
      and _misses("AGENTS.md", "`scripts/gone.py` # source-only: checkout tool`[x](docs/gone.md)")
      == [(1, "link", "docs/gone.md", "docs/gone.md")],
      _misses("AGENTS.md", "`scripts/gone.py` # source-only: checkout tool`[x](docs/gone.md)"))
check("9e a member, a member directory and an external URL all resolve",
      _misses("AGENTS.md", "`tests/test_real.py` `tests/` [x](https://example.com/a.md)"
              " [y](docs/x.md)") == [],
      _misses("AGENTS.md", "`tests/test_real.py` `tests/` [x](https://example.com/a.md)"
              " [y](docs/x.md)"))


# Local files left by users or previous runs cannot satisfy a package link.
with tempfile.TemporaryDirectory() as stage:
    package = Path(stage)
    shipped = {"README.md", "SKILL.md", "INSTALL.md"}
    for filename in shipped | {"AGENTS.md"}:
        (package / filename).touch()
    try:
        packed_members(package)
    except ValueError as exc:
        check("9f missing inventory fails closed", "missing package ledger" in str(exc))
    else:
        check("9f missing inventory fails closed", False)
    (package / "SHA256SUMS").write_text("".join("0" * 64 + "  " + name + "\n" for name in sorted(shipped)))
    check("9g unlisted local files cannot satisfy links", packed_members(package) == shipped)


class DocsSurfaceDrift(unittest.TestCase):
    """The same checks, as a test case for `python3 -m unittest ... -v`."""

    def test_action_table_matches_actual_dispatch(self):
        self.assertTrue(door_actions, "door did not execute; see check 1")
        self.assertEqual(res["missing"], [], "README documents no code action")
        self.assertEqual(res["extra_untagged"], [], "unshipped row without an open-PR tag")
        self.assertEqual(res["shipped_tagged"], [], "shipped action row tagged unshipped")
        self.assertEqual(rows["__duplicates__"], [], "duplicate action rows")

    def test_shipped_doc_references_resolve(self):
        self.assertEqual(UNRESOLVED, [], "unresolved references in shipped docs")

    def test_reference_sweep_self_proof_ran(self):
        self.assertGreaterEqual(count_pass + count_fail, 18, "self-proof legs did not run")


if __name__ == "__main__":
    print(f"TOTAL {count_pass} PASS {count_fail} FAIL")
    sys.exit(0 if ok else 1)
