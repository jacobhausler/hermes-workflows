#!/usr/bin/env python3
"""hwsep-pyn T13 (w1-20, the docs half): the shipped-docs map is GENERATED.

The census that motivated this pin: four shipped docs had zero inbound links
(references/dashboard-view-laws.md, references/seat-admission.md,
docs/card-toolresult-hook.md, docs/orphan-held.md) and docs/runtime/00-map.md —
the runtime map itself — was reachable from nothing, because the list of shipped
docs was hand-maintained in a table that nothing re-derived.

So the list is not maintained: `references/README.md` IS the generated map (one
row per SHIPPED file under docs/**/*.md and references/*.md, titled from the
file's own H1), and this probe holds both directions:

  * map rows == the directory, exactly (a new file without a row fails; a row
    without a file fails — the map cannot go stale in either direction),
  * every listed file has at least one inbound relative link from another
    shipped .md (an orphan cannot exist: it fails the build instead of quietly
    never being read),
  * the split rule is stated in the map (docs/ = runtime maps and one-topic
    guides; references/ = the law pages SKILL.md/AGENTS.md route to).

`--write` regenerates the map from the directory (the only sanctioned way to
add a row: add the file, run it, commit both).
Run: python3 tests/test_docs_link_census.py [--write]
"""
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MAP = ROOT / "references" / "README.md"
WRITE = "--write" in sys.argv[1:]

HEADER = """# Shipped docs map (generated — do not hand-edit)

Two directories ship prose, never code, and the split is one line:

- `docs/` — the runtime maps and one-topic guides: how a running workflow
  behaves, what an incident looks like, what a measurement found.
- `references/` — the law pages the authoring skill (`SKILL.md`) and the repo
  front door (`AGENTS.md`) route a reader to: one file per subject, each one the
  authority for its own rules.

This list is DERIVED from the shipped directory by `tests/test_docs_link_census.py`
(`--write` regenerates it). A shipped file added without a row, a row without a
file, or a file with no inbound link each fail the build — an orphan doc cannot
exist here, it can only fail. Source-only docs (the pack denylist) are not
members and get no row: the map ships, so every link in it must resolve inside
the package.
"""


def shipped():
    # The map ships inside the package, so it lists MEMBERS only: a link to a
    # source-only doc (the pack denylist) would dangle on every install. The
    # membership set is the pack's own answer in a checkout; in an unpacked
    # release the files a reader has ARE the members (no builder travels).
    import importlib.util
    if (ROOT / ".git").exists():
        spec = importlib.util.spec_from_file_location("_census_pack", ROOT / "scripts" / "pack.py")
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        members = set(mod.member_paths(ROOT))
    else:
        members = {p.relative_to(ROOT).as_posix() for p in ROOT.rglob("*")
                   if p.is_file() and ".git" not in p.parts}
    docs = sorted(p for p in (ROOT / "docs").rglob("*.md")
                  if str(p.relative_to(ROOT)) in members)
    refs = sorted(p for p in (ROOT / "references").glob("*.md")
                  if p.name != "README.md" and str(p.relative_to(ROOT)) in members)
    return docs, refs


def title_of(p):
    for line in p.read_text(encoding="utf-8").splitlines():
        m = re.match(r"^#\s+(.*\S)\s*$", line)
        if m:
            return m.group(1).replace("|", "\\|")
    return p.stem.replace("-", " ").replace("_", " ")


def render():
    docs, refs = shipped()
    out = [HEADER, "\n## docs/\n\n| File | Title |\n|---|---|"]
    for p in docs:
        # Targets are read from references/README.md, so a docs/ row links
        # '../docs/…': a bare 'PUBLISH-SCRUB.md' would resolve beside the map
        # and dangle inside the package (docs-surface drift check 8).
        out.append(f"| [{p.relative_to(ROOT)}](../docs/{p.relative_to(ROOT / 'docs')}) | {title_of(p)} |")
    out.append("\n## references/\n\n| File | Title |\n|---|---|")
    for p in refs:
        out.append(f"| [{p.name}]({p.name}) | {title_of(p)} |")
    out.append("")
    return "\n".join(out)


if WRITE:
    MAP.write_text(render(), encoding="utf-8")
    print(f"wrote {MAP.relative_to(ROOT)}")

fails = total = 0


def check(name, cond, detail=""):
    global fails, total
    total += 1
    print(("PASS " if cond else "FAIL ") + name
          + (f" :: {str(detail)[:400]}" if detail and not cond else ""), flush=True)
    if not cond:
        fails += 1


check("the generated map exists (references/README.md)", MAP.is_file(), str(MAP))
text = MAP.read_text(encoding="utf-8") if MAP.is_file() else ""

docs, refs = shipped()
rows = re.findall(r"^\|\s*\[([^\]]+)\]\([^)]*\)\s*\|", text, re.M)
listed = set(rows)
expected = {str(p.relative_to(ROOT)) for p in docs} | {p.name for p in refs}
check("the map lists EVERY shipped .md under docs/ and references/, and nothing else",
      listed == expected,
      f"unlisted: {sorted(expected - listed)[:6]}; stale rows: {sorted(listed - expected)[:6]}")
check("the map is the current generation (run --write and commit if this fails)",
      text == render(), "map bytes differ from render()")

check("the map states the docs/ vs references/ split rule in one line",
      "docs/` — the runtime maps" in text and "references/` — the law pages" in text)
check("the map names itself generated, not hand-maintained",
      "generated" in text.lower().split("\n")[0].lower())
check("the map says how to regenerate it", "--write" in text)

# inbound links: every shipped doc is reached from somewhere else in the tree
corpus = {}
for p in list((ROOT / "docs").rglob("*.md")) + list((ROOT / "references").glob("*.md")) + \
        [ROOT / "SKILL.md", ROOT / "AGENTS.md", ROOT / "README.md", ROOT / "INSTALL.md",
         ROOT / "CHANGELOG.md", ROOT / "CONTRIBUTING.md"]:
    if p.is_file():
        corpus[p] = p.read_text(encoding="utf-8", errors="replace")

def link_forms(p):
    """Every way a shipped .md can be linked from another one: bare name, the
    repo-relative path, and the two directory-relative spellings (a page under
    docs/ links a sibling as `runtime/00-map.md`, one under references/ as
    `../docs/runtime/00-map.md`)."""
    rel = str(p.relative_to(ROOT))
    forms = {p.name, rel}
    for base, prefix in ((ROOT / "docs", ""), (ROOT / "references", "../")):
        try:
            forms.add(prefix + str(p.relative_to(base)))
        except ValueError:
            continue
    forms.add("../" + rel)
    return forms


orphans = []
for p in docs + refs:
    targets = link_forms(p)
    hits = [str(o.relative_to(ROOT)) for o, t in corpus.items()
            if o != p and any(f"]({tg}" in t or f"]({tg}#" in t for tg in targets)]
    if not hits:
        orphans.append(str(p.relative_to(ROOT)))
check("every shipped doc has at least one INBOUND link (no orphans)", not orphans, orphans)

check("the map itself is reachable (an entry point cannot be an orphan)",
      any(o != MAP and ("](references/README.md" in t
                        or (o.parent == ROOT / "references" and "](README.md" in t))
          for o, t in corpus.items()),
      "no page links references/README.md — the map would be an orphan itself")

print(f"TOTAL {total - fails} PASS {fails} FAIL", flush=True)
raise SystemExit(1 if fails else 0)
