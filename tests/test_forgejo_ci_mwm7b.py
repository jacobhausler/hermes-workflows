#!/usr/bin/env python3
"""Forgejo CI lane contract (est-mwm7b): .forgejo/workflows/ci.yml mirrors the
GitHub gates on the estate runner without any hosted action.

Pins: jobs run host-mode in the dispatched hw-ci image and assert its baked
pin; ledgers travel through the forge registry, not a host bind; the shard matrix
is exactly range(SHARDS) and the lane names agree; the build job reads the core
pin from .github/workflows/ci.yml with the same expression every CI job uses to
assert it; `gates` merges every lane, demands plugin-contract by name; no `uses:`
anywhere under .forgejo/workflows; the workflows name only narrow secrets
(no site-admin token); the publish tree never ships .forgejo/.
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


def check(name, ok, detail=""):
    print(("PASS " if ok else "FAIL ") + name + (f" — {detail}" if detail and not ok else ""))
    if not ok:
        fails.append(name)


ci = CI.read_text(encoding="utf-8")
img = IMG.read_text(encoding="utf-8")
gh = GH.read_text(encoding="utf-8")

# Host mode: the estate ops dispatcher runs each job as one Nomad alloc of
# the digest-pinned hw-ci image, so no job here names a container; the baked
# pin assertion below is what ties the run to the right image.
check("no job container (jobs run in the dispatched image)", re.search(r"^\s+container:", ci, re.M) is None)
check("no host bind for ledgers (jobs can land on different hosts)", "/runs" not in ci)

shards = int(re.search(r'^\s+SHARDS: "(\d+)"$', ci, re.M).group(1))
matrix = re.search(r"shard: \[([0-9, ]+)\]", ci).group(1)
check("matrix is exactly range(SHARDS)", [int(x) for x in matrix.split(",")] == list(range(shards)),
      matrix)
check("lane name carries SHARDS", f"/{shards})" in ci)
check("shard runs suite.py --shard I/SHARDS",
      'scripts/suite.py . "ci-out-shard-${{ matrix.shard }}" --shard ${{ matrix.shard }}/$SHARDS' in ci)
# est-mwm7b.6: every lane must report REALIZED resources (user/sys CPU, peak RSS),
# or the fan-out sizing stays a guess. The wrap keeps the suite command byte-exact.
check("the suite leg is wrapped by the lane resource meter",
      re.search(r"run: python3 \.forgejo/scripts/lane-time\.py --record "
                r"\"ci-out-shard-\$\{\{ matrix\.shard \}\}\" -- python3 scripts/suite\.py \.",
                ci) is not None)
_lw = (ROOT / ".forgejo" / "scripts" / "lane-time.py").read_text(encoding="utf-8")
check("lane-time prints the metric line and propagates the child exit code",
      "lane-resources:" in _lw and "waitstatus_to_exitcode" in _lw and "os.wait4" in _lw)
check("every lane publishes its ledger, pass or fail, and gates fetches each",
      ci.count("api/packages/${GITHUB_REPOSITORY%%/*}/generic/$LEDGERS/$GITHUB_RUN_ID") == 2 and "Publish the shard ledger (pass or fail)" in ci)
check("gates merges every lane", "seq 0 $((SHARDS - 1))" in ci and "--merge $dirs" in ci)
check("gates needs both legs and demands plugin-contract",
      "needs: [gates-shard, plugin-contract]" in ci
      and 'needs.plugin-contract.result }}" = "success"' in ci)
check("the required check is still named gates", re.search(r"^  gates:\n    name: gates$", ci, re.M) is not None)

pin_expr = r"sed -n 's/^  HERMES_PIN: \([0-9a-f]\{40\}\).*/\1/p' .github/workflows/ci.yml"
check("every CI job asserts the image pin", ci.count(pin_expr) == 2 and ci.count("$(cat /etc/hwci-hermes-pin)") == 2)
check("image build reads the same pin", pin_expr in img)
m = re.search(r"^  HERMES_PIN: ([0-9a-f]{40})", gh, re.M)
check("the GitHub ci.yml still writes HERMES_PIN where the expression reads it", m is not None)

for path in sorted((ROOT / ".forgejo" / "workflows").glob("*.yml")):
    text = path.read_text(encoding="utf-8")
    check(f"{path.name}: no hosted actions", re.search(r"^\s*-?\s*uses:", text, re.M) is None)
    # CI jobs run on `hwci` (one Nomad alloc per job, no docker socket); only
    # the image build needs the host daemon, on `hwci-build`.
    want = {"hwci-build"} if path == IMG else {"hwci"}
    check(f"{path.name}: runs on {sorted(want)} only",
          set(re.findall(r"runs-on: (\S+)", text)) == want)

import datetime as _dt  # noqa: E402
sys.path.insert(0, str(ROOT / ".forgejo" / "scripts"))
import ledger_sweep  # noqa: E402
_now = _dt.datetime(2026, 12, 9, tzinfo=_dt.timezone.utc)
_rows = [{"name": "hw-ci-ledgers", "version": "800", "created_at": "2026-12-07T00:00:00Z"},
         {"name": "hw-ci-ledgers", "version": "801", "created_at": "2026-12-08T12:00:00Z"},
         {"name": "other", "version": "1", "created_at": "2026-01-01T00:00:00Z"}]
check("ledger sweep picks only this package's day-old versions",
      ledger_sweep.stale(_rows, "hw-ci-ledgers", _now) == ["800"] and ledger_sweep.stale(None, "x", _now) == [])
check("gates sweeps with the forge-only helper", "python3 .forgejo/scripts/ledger_sweep.py" in ci)

# Every step of a job can read whatever that job holds (host mode: one uid, one
# container, steps in sequence), so the forge workflows name only narrow
# secrets: FJ_PACKAGES_TOKEN is user hwci-publish, write:package and nothing
# else. A site-admin token here is readable by every test the suite runs, and
# so is any GitHub token: the PR-tag audit reads the forge's own PRs with the
# job token instead.
ALLOWED_SECRETS = {"FJ_PACKAGES_TOKEN"}
for path, text in ((CI, ci), (IMG, img)):
    named = set(re.findall(r"secrets\.([A-Za-z0-9_]+)", text))
    check(f"{path.name}: only narrow secrets ({sorted(ALLOWED_SECRETS)})", named <= ALLOWED_SECRETS,
          f"names {sorted(named - ALLOWED_SECRETS)}")
check("the PR-tag audit reads this forge's PRs with the job token, not a GitHub token",
      re.search(r'^\s+FORGE_TOKEN: \$\{\{ github\.token \}\}$', ci, re.M) is not None
      and 'pr_tag_audit.py --repo "$GITHUB_REPOSITORY" --forge "$GITHUB_SERVER_URL"' in ci
      and "GH_TOKEN" not in ci and "GH_READ_TOKEN" not in ci)
check("the image push logs in as the token's own user",
      re.search(r"^\s+REGISTRY_USER: hwci-publish$", img, re.M) is not None and "forge_api_bot" not in img + ci)

sys.path.insert(0, str(ROOT / "scripts"))
import make_public  # noqa: E402
check("publish tree excludes .forgejo/",
      make_public.excluded(".forgejo/workflows/ci.yml") and make_public.excluded(".forgejo/image/Dockerfile"))

print(f"FAILS: {', '.join(fails) if fails else 'none'}")
sys.exit(1 if fails else 0)
