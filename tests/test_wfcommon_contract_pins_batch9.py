"""est-uom5i sweep-c: batch-9 direct contract pins for `wfcommon.manifest_version`
— the ONE reader of the `version:` line of plugin.yaml (pack.py, the door's
doctor_version, plugin_version() and drift_check all call it). Measured ZERO
direct test references in the 180-public-callable census of wfcommon.py vs
tests/ (13 zero-ref at 3d4d9cfc, after batch-8 pinned the when-parser family).
Pins: the digits/dots value shape; the honest-absence convention (absent /
quoted / lettered / suffixed / trailing-comment / indented / commented-out all
return None, never "" or a partial); the line-anchored `^version:` rule and
first-match-wins scan; whitespace tolerance (trailing spaces/tabs, CRLF); and
live parity with plugin_version() over the checked-in plugin.yaml. Notice
lives here, not in AGENTS.md: the docs hint-cap (test_docs_hint_cap_73c.py)
caps that file at 32,000 chars and any addition is born-red. Batch-8 house
shape, batch-3..8 precedent. Stdlib, serial, auto-discovered by
scripts/suite.py; zero production lines touched.
"""
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)) + "/..")
import wfcommon as W

fails = 0


def check(label, cond):
    global fails
    print(("PASS " if cond else "FAIL ") + label)
    fails += 0 if cond else 1


check(
    "manifest_version: the version: line of a manifest text yields its digits/dots value, beside other keys and with any dotted width (2.7.2, 2.7, 2.7.2.1 are all the scanner's shape — digits and dots, not a semver grammar)",
    W.manifest_version("name: hermes-workflows\nversion: 2.7.2\ndescription: x\n") == "2.7.2"
    and W.manifest_version("version: 2.7\n") == "2.7"
    and W.manifest_version("version: 2.7.2.1\n") == "2.7.2.1",
)
check(
    "manifest_version: the return is a str on a hit and None on a miss (never an empty string, never a match object)",
    isinstance(W.manifest_version("version: 2.7.2\n"), str)
    and W.manifest_version("name: x\n") is None
    and W.manifest_version("") is None,
)
check(
    "manifest_version: shapes that were never release versions fall to honest absence — quoted, lettered, suffixed (+canary, -rc1), a trailing comment, and a value-less line all return None",
    all(W.manifest_version(t) is None
        for t in ('version: "2.7.2"\n', "version: '2.7.2'\n",
                  "version: abc\n", "version: 2.7.2-rc1\n",
                  "version: 2.7.2+canary.1\n", "version: 2.7.2 # release\n",
                  "version:\n", "version: \n")),
)
check(
    "manifest_version: `^version:` is line-anchored — indented, mid-line and commented-out occurrences are NOT the manifest's version",
    all(W.manifest_version(t) is None
        for t in ("  version: 2.7.2\n", "name: x version: 2.7.2\n",
                  "# version: 2.7.2\n", "myversion: 2.7.2\n",
                  "version_extra: 2.7.2\n")),
)
check(
    "manifest_version: the scan takes the FIRST matching line (a second version: line later in the text never wins)",
    W.manifest_version("version: 1.0.0\nversion: 2.0.0\n") == "1.0.0",
)
check(
    "manifest_version: surrounding whitespace is tolerated — no space after the colon, trailing spaces/tabs, and a CRLF line ending all parse to the same value",
    W.manifest_version("version:2.7.2\n") == "2.7.2"
    and W.manifest_version("version: 2.7.2   \n") == "2.7.2"
    and W.manifest_version("version: 2.7.2\t\n") == "2.7.2"
    and W.manifest_version("name: x\r\nversion: 2.7.2\r\n") == "2.7.2",
)
with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "plugin.yaml"), encoding="utf-8") as _f:
    _manifest_text = _f.read()
check(
    "manifest_version: live parity — plugin_version() (the checked-in plugin.yaml) equals manifest_version(same bytes), and that value is a non-empty dotted-numeric string",
    W.plugin_version() == W.manifest_version(_manifest_text)
    and isinstance(W.plugin_version(), str)
    and bool(re.fullmatch(r"\d+(\.\d+)+", W.plugin_version())),
)

print(f"{'FAILED' if fails else 'OK'}: {fails} failure(s)")
sys.exit(1 if fails else 0)
