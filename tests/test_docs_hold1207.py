#!/usr/bin/env python3
"""DOC-01 HOLD round (PR #841, head 85a262e6) — corrected doc claims are pinned.

The exact-head review (issuecomment-7486969309) held nine statements where the
re-sweep prose asserted more mechanism than the cited code enforces. This test
pins the corrected text at every site the verdict named; each check was RED at
the held head. The law the set shares: a claim states only what its citation
enforces — a default reads as a default, a face reads as a face, a subset pin
reads as a subset pin — and contradicted legacy sentences are deleted, not
hedged beside.

Run: python3 tests/test_docs_hold1207.py
"""
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

ok = True
def check(label, cond, detail=""):
    global ok
    print(("PASS " if cond else "FAIL ") + label + ("" if cond or not detail else f"  {detail}"))
    ok = ok and bool(cond)

def text(rel):
    # whitespace-normalized so wrapped sentences match as one line
    return re.sub(r"\s+", " ", (ROOT / rel).read_text(encoding="utf-8"))

disclosure = text("docs/catalog/disclosure-check.md")
prbody = text("docs/catalog/pr-body.md")
patched = text("docs/patched-core.md")
ops = text("references/operations.md")
death = text("references/death-table.md")
play = text("references/operator-playbook.md")
readme = text("README.md")
install = text("INSTALL.md")
quick = text("docs/runtime/01-quickstart.md")
dispo = text("docs/runtime/02-disposition.md")
fragment = text("changelog.d/841.md")

# F1 wake transport: the POST goes to the CONFIGURED api_server (loopback is
# the default, not a restriction) and fires for owners outside native
# admission too (wf.py:1710-1711, 2068-2070).
check("F1 disclosure drops 'loopback wake POST'", "loopback wake POST" not in disclosure)
check("F1 disclosure names the configured-host law",
      "API_SERVER_HOST" in disclosure and "loopback is the default" in disclosure)
check("F1 disclosure covers outside-native-admission owners", "wf.py:2068-2070" in disclosure)
check("F1 pr-body says loopback by default",
      "loopback wake POST" not in prbody and "loopback by default" in prbody)

# F2 compatibility floor: the historical walk stays separate from today's
# argv (wf.py:9888 always builds --oneshot; :9918,9925 gate two more flags;
# neither set is a subset of the other).
check("F2 pr-body drops the SUBSET inference", "passes a SUBSET" not in prbody)
check("F2 pr-body names today's extra flags",
      "--display-title" in prbody and "--max-provider-requests" in prbody)
check("F2 pr-body labels the walk historical", "historical" in prbody)

# F3 upstream close date (PR #121041: closed_at 2026-10-19, merged_at null).
check("F3 patched-core carries the measured close date",
      "2026-10-19" in patched and "UNMERGED 2026-12-07" not in patched)

# F4 operations: the readable-ledger door answer also carries
# lines_in_window; the append hook was deleted (WP-R16) and must not be
# promised beside the paste-only rule.
check("F4 door payload includes lines_in_window", "lines_in_window" in ops)
check("F4 card-append promise deleted", "may append cards" not in ops)

# F5 route law: #483 judges the CREATE argv; a proven titled RESUME strips
# the creation pair afterwards. The majority bar is the default, never
# universal (explicit quorum wins).
check("F5 death-table drops the FINAL-argv law", "FINAL argv" not in death)
check("F5 death-table documents both faces", "CREATE" in death and "RESUME" in death)
check("F5 playbook route row drops the FINAL-argv law", "FINAL launch argv" not in play)
check("F5 playbook commit bar is explicit-first, majority default",
      "else majority" in play and "+ 1`) everywhere" not in play)

# F6 list rows: root order then name-descending (not last-touch); the
# provenance rollup is top-level, not per-run.
check("F6 README drops last-touch and per-run claims",
      "most recently touched" not in readme and "per-run provenance" not in readme)
check("F6 README states the real order and the top-level tally",
      "names descending" in readme and "dispatched_by_set" in readme)

# F7 INSTALL: no invented substitution history (the v2.4.1 ZIP still carried
# X.Y.Z placeholders); install.json.version is the machine truth.
check("F7 INSTALL drops the freeze claim",
      "Frozen at release" not in install and "substitution freeze" not in install)
check("F7 INSTALL states the hand-maintenance rule", "hand-maintained" in install)

# F8 records page: four sections + an All union-filter pill; the fetch is a
# bounded walk with a disclosed partial.
check("F8 quickstart drops the 1:1 and uncapped claims",
      "mapping 1:1" not in quick and "the index uncapped" not in quick)
check("F8 quickstart states four sections, the union pill, and the fetch bound",
      "four sections" in quick.lower() and "union" in quick.lower() and "30 pages" in quick)

# F9 disposition pin shape: domain equality + range SUBSET; CANCELLED arrives
# through disposition_of's failed+cancelled override, not a map entry.
check("F9 disposition doc drops the exact-range claim", "range equals" not in dispo)
check("F9 disposition doc states subset + override", "SUBSET" in dispo and "override" in dispo)

# The fragment inherited findings 1, 5 and 7 — it must not repeat them.
check("fragment drops the held claims",
      "loopback wake POST" not in fragment and "FINAL" not in fragment
      and "freeze substitution" not in fragment)

sys.exit(0 if ok else 1)
