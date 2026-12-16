#!/usr/bin/env python3
"""Registry ledger freshness gate (est-11zco).

`tests/registry.json` is the committed burn-token census owned by
`scripts/registry_observe.py` (NEXTGEN-CI (c) registry law S3b). Nothing in
CI consumed the ledger, so it rotted silently: 285 committed rows against a
regenerated 436 at the v2.0.3 bug-hunt base. This pin refuses a stale ledger
so the drift surfaces on the PR that introduced it instead of a later lane.

Regenerate with: python3 scripts/registry_observe.py
"""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def main() -> int:
    proc = subprocess.run(
        [sys.executable, str(ROOT / "scripts" / "registry_observe.py"),
         "--root", str(ROOT), "--check"],
        cwd=ROOT, capture_output=True, text=True, timeout=60)
    out = (proc.stdout + proc.stderr).strip()
    if proc.returncode != 0:
        print(f"FAIL registry ledger is fresh: {out}")
        print("FAIL fix: python3 scripts/registry_observe.py, then commit tests/registry.json")
        return 1
    print(f"PASS registry ledger is fresh: {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
