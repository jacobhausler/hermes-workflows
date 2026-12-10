#!/usr/bin/env python3
"""est-sy342.129 MERGE FU-3: pin the fence-law text itself.

`references/operations.md` is the runbook home of the redrive-fence law
(`redrive_front_gate`). #944's MERGE verdict carried FU-3: no test pinned the
docs line, so a later edit could reverse the line (the exact failure the line
prevents — the docs once claimed a false "arises ONLY when events.jsonl or
nodes/ is lost or truncated" half-sentence away from its own truth) with every
test green. Behaviour is pinned by rows S1/S2/S9-S11 of
tests/test_state_db_final_errors_sy342120.py; THIS file pins the seven
clauses of the dictated text — the same normalization the r2 review probe
(probe_h1.py, text half) used, so a clause present there is present here.

Green at origin/main by design (the clauses landed with #944): the leg's teeth
are reversal — edit any one clause in operations.md (e.g. "fails closed" ->
"fails open", delete the UNGATED clause, drop the billing-row concession) and
its D row goes red. The reversed-claim guard (R row) reddens a future edit that
re-asserts the retired "arises only where the files are lost" reading as the
headline law.
"""
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DOC = ROOT / "references" / "operations.md"

CLAUSES = [
    # (id, the clause as dictated — whitespace/backtick-normalized below)
    ("D1", "opens the seat's state.db only when run-local evidence proves a "
           "prior attempt"),
    ("D2", "the committed node/item record, the redrive-history archive, a "
           "second node.started row (solo) or any item.started row (fan item)"),
    ("D3", "events.jsonl read error other than a missing file counts as "
           "evidence, which fails closed"),
    ("D4", "without that evidence the spawn proceeds ungated, even beside an "
           "open billing row on the node's session family"),
    ("D5", "that gap arises only when events.jsonl or nodes/ is lost or "
           "truncated"),
    ("D6", "with that evidence, an unreadable state.db refuses fail-closed as "
           "precondition / evidence_unreadable"),
    ("D7", "a readable open row takes the owner-turn gate "
           "(owner_turn_live while it bills)"),
]

# The claim #944 HOLD 7571768916 / MERGE 7573116717 retired: the UNGATED
# headline must never re-stand without its evidence condition.
REVERSED = re.compile(r"evidence_unreadable refusal arises only where events"
                      r"\.jsonl or nodes/ is lost")


def norm(s):
    s = s.replace("`", "").replace("\u2014", " ")
    return re.sub(r"\s+", " ", s).strip().lower()


FAILS = []


def check(name, cond, detail=""):
    print(("PASS" if cond else "FAIL"), name, detail)
    if not cond:
        FAILS.append(name)


def main():
    txt = norm(DOC.read_text(encoding="utf-8")) if DOC.exists() else ""
    check("D0 operations.md exists and is non-empty", bool(txt), str(DOC))
    for cid, clause in CLAUSES:
        check(f"{cid} fence-law clause pinned: {clause}",
              norm(clause) in txt)
    check("R the reversed claim is absent (the retired 'arises only where "
          "the files are lost' headline must not re-stand)",
          not REVERSED.search(txt))
    print("\n" + ("FAILURES: " + ", ".join(FAILS) if FAILS else
                  "est-sy342.129 FU-3: fence-law docs pin, all rows green"))
    sys.exit(1 if FAILS else 0)


if __name__ == "__main__":
    main()
