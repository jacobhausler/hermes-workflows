#!/usr/bin/env python3
"""Forgejo CI lane contract (est-mwm7b): .forgejo/workflows/ci.yml mirrors the
GitHub gates on the estate runner without any hosted action.

Pins: every CI job names the SAME digest-pinned hw-ci image; the shard matrix
is exactly range(SHARDS) and the lane names agree; the build job reads the core
pin from .github/workflows/ci.yml with the same expression every CI job uses to
assert it; `gates` merges every lane, demands plugin-contract by name; no `uses:`
anywhere under .forgejo/workflows; the publish tree never ships .forgejo/ (nor does the release ZIP, so the
unpacked package SKIPs this file).
Stdlib only; prints PASS/FAIL lines, exit 0 = green.
"""
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CI = ROOT / ".forgejo" / "workflows" / "ci.yml"
IMG = ROOT / ".forgejo" / "workflows" / "ci-image.yml"
GH = ROOT / ".github" / "workflows" / "ci.yml"
fails = []

if not CI.exists():
    # .forgejo/ is source-only: neither the release ZIP nor the publish tree
    # carries it, so an unpacked package has nothing to check.
    print("SKIP .forgejo/ is source-only (absent from this tree)")
    sys.exit(0)


def check(name, ok, detail=""):
    print(("PASS " if ok else "FAIL ") + name + (f" — {detail}" if detail and not ok else ""))
    if not ok:
        fails.append(name)


ci = CI.read_text(encoding="utf-8")
img = IMG.read_text(encoding="utf-8")
gh = GH.read_text(encoding="utf-8")

images = re.findall(r"^\s+image: (\S+)$", ci, re.M)
check("three CI jobs name an image", len(images) == 3, repr(images))
check("one image across all CI jobs", len(set(images)) == 1, repr(set(images)))
check("image is digest-pinned", all(re.fullmatch(r"\S+/hw-ci@sha256:[0-9a-f]{64}", i) for i in images),
      repr(images))

shards = int(re.search(r'^\s+SHARDS: "(\d+)"$', ci, re.M).group(1))
matrix = re.search(r"shard: \[([0-9, ]+)\]", ci).group(1)
check("matrix is exactly range(SHARDS)", [int(x) for x in matrix.split(",")] == list(range(shards)),
      matrix)
check("lane name carries SHARDS", f"/{shards})" in ci)
check("shard runs suite.py --shard I/SHARDS",
      "scripts/suite.py . \"$OUT\" --shard ${{ matrix.shard }}/$SHARDS" in ci)
check("gates merges every lane", "seq 0 $((SHARDS - 1))" in ci and "--merge $dirs" in ci)
check("gates needs both legs and demands plugin-contract",
      "needs: [gates-shard, plugin-contract]" in ci
      and 'needs.plugin-contract.result }}" = "success"' in ci)
check("the required check is still named gates", re.search(r"^  gates:\n    name: gates$", ci, re.M) is not None)

pin_expr = r"sed -n 's/^  HERMES_PIN: \([0-9a-f]\{40\}\).*/\1/p' .github/workflows/ci.yml"
check("every CI job asserts the image pin", ci.count(pin_expr) == 2 and ci.count("HWCI_HERMES_PIN") >= 2)
check("image build reads the same pin", pin_expr in img)
m = re.search(r"^  HERMES_PIN: ([0-9a-f]{40})", gh, re.M)
check("the GitHub ci.yml still writes HERMES_PIN where the expression reads it", m is not None)

for path in sorted((ROOT / ".forgejo" / "workflows").glob("*.yml")):
    text = path.read_text(encoding="utf-8")
    check(f"{path.name}: no hosted actions", re.search(r"^\s*-?\s*uses:", text, re.M) is None)
    check(f"{path.name}: runs on the hwci label only",
          set(re.findall(r"runs-on: (\S+)", text)) == {"hwci"})

import importlib.util  # noqa: E402
_spec = importlib.util.spec_from_file_location("_make_public_mwm7b", ROOT / "scripts" / "make_public.py")
make_public = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(make_public)
check("publish tree excludes .forgejo/",
      make_public.excluded(".forgejo/workflows/ci.yml") and make_public.excluded(".forgejo/image/Dockerfile"))

print(f"FAILS: {', '.join(fails) if fails else 'none'}")
sys.exit(1 if fails else 0)
