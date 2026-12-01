#!/usr/bin/env python3
"""w2N-12: a dead API must not be taught as live by the shipped docs.

Data shapes: the est-yq2xq flag-strip SWITCH — `WF_OMIT_POLICY_FLAGS` env + the
`<hermes_home>/workflows/omit-policy-flags.on` marker — was retired: the spawn
funnel's creation-override drop was UNCONDITIONAL since #709, and est-2fdpl
deleted the whole drop with the gateway's session.create flag-freeze. Two eras
of doc lies: three references/ sites taught the switch as live after it died,
then the drop itself stayed taught after IT died. C3 tracks the current era:
operations.md must teach the argv face truthfully — authored pairs ride, the
drop is history, and no switch promise survives.

Contracts:
  C1 no shipped doc (top-level *.md except CHANGELOG.md, docs/, examples/,
     references/) names the dead switch tokens. CHANGELOG.md and changelog.d/
     carry the HISTORY of the removal and tests/ carry the inertness controls —
     both channels are out of the teaching surface the ban guards.
  C2 the shipped code names the dead env token nowhere (no reader, no live
     teaching): root modules + dashboard/.
  C3 (est-2fdpl era) references/operations.md teaches the SPAWN ARGV FACE:
     authored -m/--provider ride, the est-yq2xq drop is named DELETED, and
     the section carries no live-switch promise (no token, no marker path).
"""
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent

ok = True
def check(label, cond, detail=""):
    global ok
    print(("PASS " if cond else "FAIL ") + label + ("" if cond or not detail else f"  {detail}"))
    ok = ok and bool(cond)

TOKENS = ("WF_OMIT_POLICY_FLAGS", "omit-policy-flags")

doc_surface = []
for pat in ("*.md", "docs/**/*.md", "examples/**/*.md", "references/**/*.md"):
    doc_surface.extend(p for p in ROOT.glob(pat))
doc_surface = sorted(p for p in doc_surface if p.name != "CHANGELOG.md")
check("C1 census sees the doc surface", len(doc_surface) >= 10, f"{len(doc_surface)} files")

hits = []
for doc in doc_surface:
    text = doc.read_text(encoding="utf-8")
    for tok in TOKENS:
        start = text.find(tok)
        while start != -1:
            line = text[:start].count("\n") + 1
            hits.append(f"{doc.relative_to(ROOT)}:{line}")
            start = text.find(tok, start + 1)
check("C1 shipped docs teach no dead flag-strip switch", not hits, ", ".join(hits))

code_surface = sorted(ROOT.glob("*.py")) + sorted(ROOT.glob("dashboard/*.py"))
code_hits = [str(p.relative_to(ROOT)) for p in code_surface
             if "WF_OMIT_POLICY_FLAGS" in p.read_text(encoding="utf-8")]
check("C2 shipped code names the dead env nowhere (zero readers)",
      not code_hits, ", ".join(code_hits))

ops = (ROOT / "references" / "operations.md").read_text(encoding="utf-8")
anchor = ops.find("Spawn argv face")
seg = ops[anchor:] if anchor != -1 else ""
cut = seg.find("\n## ")
if cut != -1:
    seg = seg[:cut]
low = seg.lower()
check("C3 (est-2fdpl era) operations.md teaches the argv face as the law",
      anchor != -1 and "ride" in low and "route_inexpressible" in low, seg[:120])
check("C3 the drop is named deleted history, not a live mechanism",
      "deleted" in low and "history" in low and not any(t in seg for t in TOKENS),
      seg[:200])

print("EXIT " + ("0" if ok else "1"))
sys.exit(0 if ok else 1)
