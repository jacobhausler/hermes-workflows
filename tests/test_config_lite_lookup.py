#!/usr/bin/env python3
"""est-ckvki — pin wfcommon.config_lite_lookup, the YAML-lite scalar scan.

Six behavioral pins, R6-clean (no source-text reads): quotes stripped in both
scalar forms; inline ' #' stripped before parse; indent-0 lines set section,
only indent-2 keys qualify; an empty scalar does not return (first NON-empty
wins); missing/unreadable config reads None; blanks and col-0 comments never
reset the section. Hermetic: hermes_constants None'd in sys.modules (CI's
core context-local override outranks env) so hermes_home() takes the env
fallback, and HERMES_HOME re-pointed (suite.py pins tests/.suite-home).
"""
import importlib.util, os, sys, tempfile
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
_spec = importlib.util.spec_from_file_location("hw_clip_common", ROOT / "wfcommon.py")
wfc = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(wfc)

ok = True
def check(label, cond):
    global ok
    print(("PASS " if cond else "FAIL ") + label)
    ok = ok and bool(cond)

def read(home, section, key):
    with patch.dict(sys.modules, {"hermes_constants": None}), \
         patch.dict(os.environ, {"HERMES_HOME": str(home)}):
        return wfc.config_lite_lookup(section, key)

_CFG = """workflows:

# a col-0 comment must not reset the section
  max_seats: '8'
  seats_twin: "8"
  tick_schedule: "*/5 * * * *" # note
  empty_first:
  empty_first: "late"
  deep:
    deep_key: nope
other:
  max_seats: 99
"""

with tempfile.TemporaryDirectory(prefix="clip-cfg-") as td:
    home = Path(td); (home / "config.yaml").write_text(_CFG)
    check("P1 single-quoted scalar -> bare '8'", read(home, "workflows", "max_seats") == "8")
    check("P1b double-quoted scalar twin -> bare '8'", read(home, "workflows", "seats_twin") == "8")
    check("P2 inline ' #' comment stripped before parse", read(home, "workflows", "tick_schedule") == "*/5 * * * *")
    check("P3a indent-0 line re-sets the section mid-file", read(home, "other", "max_seats") == "99")
    check("P3b only indent-2 keys are candidates (indent-4 deep_key -> None)", read(home, "workflows", "deep_key") is None)
    check("P4 empty scalar skipped; first NON-empty match wins", read(home, "workflows", "empty_first") == "late")
    check("P6 blanks/col-0 comments skipped without resetting the section", read(home, "workflows", "max_seats") == "8")
with tempfile.TemporaryDirectory(prefix="clip-miss-") as td:
    check("P5a missing config.yaml -> None, never fatal", read(Path(td), "workflows", "max_seats") is None)
    (Path(td) / "config.yaml").mkdir()
    check("P5b unreadable config.yaml (directory) -> None, never fatal", read(Path(td), "workflows", "max_seats") is None)
print(("" if ok else "FAILURES PRESENT ") + "DONE")
sys.exit(0 if ok else 1)
