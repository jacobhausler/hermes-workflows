#!/usr/bin/env python3
"""Optional core patches are shipped, pinned, and documented in the repository.

The two optional Hermes core patches named by docs/patched-core.md used to live
only in an out-of-band nightly carry. This pin keeps the canonical v1.0.4 patch
files in `patches/`, checks their hashes and diff surfaces, and requires the
guide plus the patches README to point at those exact files.

Run: python3 tests/test_optional_patches_v104.py
"""
from __future__ import annotations

import hashlib
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PATCHES = ROOT / "patches"
BASE = "3158e0779add50282a6fa69e16e4eb2a26a9a623"
EXPECTED = {
    "p07-gateway-create-policy-v1.0.4.patch": {
        "sha256": "db8cbe5f29826c1a745465c5590d91b9690632b6491d68b88088021c21d650b3",
        "files": {
            "hermes_cli/gateway_session_store.py",
            "hermes_cli/main.py",
        },
    },
    "p01-core-turn-report-v1.0.4.patch": {
        "sha256": "245899754bf946b6cd8ad7a56e63ecd5288393ff53299a8e2561a2a33004b975",
        "files": {
            "hermes_cli/cli_single_query.py",
            "hermes_cli/quiet_single_query.py",
        },
    },
}

fails = total = 0


def check(label: str, cond: bool, detail: object = "") -> None:
    global fails, total
    total += 1
    print(("PASS " if cond else "FAIL ") + label + ("" if cond else f"  {detail}"))
    fails += 0 if cond else 1


def diff_files(text: str) -> set[str]:
    return set(re.findall(r"^diff --git a/(\S+) b/\S+$", text, re.M))


readme = (PATCHES / "README.md").read_text(encoding="utf-8")
guide = (ROOT / "docs" / "patched-core.md").read_text(encoding="utf-8")
check("patches/README.md exists", bool(readme.strip()))
check("patched-core guide names the repository patches dir", "../patches/README.md" in guide)
check("patched-core guide pins the v1.0.4 base commit", BASE in guide)

for name, expected in EXPECTED.items():
    path = PATCHES / name
    check(f"{name} exists", path.is_file())
    if not path.is_file():
        continue
    raw = path.read_bytes()
    digest = hashlib.sha256(raw).hexdigest()
    text = raw.decode("utf-8")
    check(f"{name} sha256 pinned", digest == expected["sha256"], digest)
    check(f"{name} has expected diff files", diff_files(text) == expected["files"], sorted(diff_files(text)))
    check(f"{name} has no absolute source paths", "/Users/" not in text and "/home/" not in text)
    check(f"{name} appears in patches/README.md", name in readme and expected["sha256"] in readme)
    check(f"{name} appears in docs/patched-core.md", name in guide and expected["sha256"] in guide)

print(f"TOTAL {total} FAIL {fails}")
if fails:
    print("RED: optional patch packaging pin")
    sys.exit(1)
