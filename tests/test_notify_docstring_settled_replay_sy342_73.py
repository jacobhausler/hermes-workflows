#!/usr/bin/env python3
"""est-sy342.73 item (1) — the notify docstring must state what a SETTLED
replay really does: it writes no wake row and makes no POST, but it CAN
repair the notice marker, and the re-drivable case is named: a delivered:false
row. (Comment/docstring only — this file is the runnable proof, RED on the
reviewed wording.)

Run: cd tests && python3 test_notify_docstring_settled_replay_sy342_73.py
"""
import os
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
BUILD = HERE.parent
sys.path.insert(0, str(BUILD))
import wf  # noqa: E402

ok = True
def check(label, cond, detail=""):
    global ok
    print(("PASS " if cond else "FAIL ") + label
          + ("" if cond or not detail else f"  {detail}"))
    ok = ok and bool(cond)

doc = wf.notify.__doc__ or ""
low = doc.lower()
check("the docstring says a settled replay can REPAIR the notice marker "
      "(RED on the reviewed wording, which claimed it writes nothing at all)",
      "settled replay" in low and "marker" in low and "repair" in low,
      doc[:400])
check("it names the re-drivable case: a delivered:false row",
      "delivered:false" in low and "re-drivable" in low, doc[:400])

print("ALL PASS" if ok else "SOME FAILED")
sys.exit(0 if ok else 1)
