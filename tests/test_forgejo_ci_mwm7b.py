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
check("gates needs every leg and demands plugin-contract",
      "needs: [preflight, gates-shard, plugin-contract]" in ci
      and 'needs.plugin-contract.result }}" = "success"' in ci
      and 'needs.preflight.result }}" = "success"' in ci)
check("the required check is still named gates", re.search(r"^  gates:\n    name: gates$", ci, re.M) is not None)

pin_expr = r"sed -n 's/^  HERMES_PIN: \([0-9a-f]\{40\}\).*/\1/p' .github/workflows/ci.yml"
check("every CI job asserts the image pin", ci.count(pin_expr) == 3 and ci.count("$(cat /etc/hwci-hermes-pin)") == 3)
check("image build reads the same pin", pin_expr in img)
m = re.search(r"^  HERMES_PIN: ([0-9a-f]{40})", gh, re.M)
check("the GitHub ci.yml still writes HERMES_PIN where the expression reads it", m is not None)

# est-mwm7b.8: cancellation is inert on this build, so the fan-out must not
# be paid for trees that are superseded, already green, or prose-only. A
# preflight job runs the doomed-tree legs and the verdict, and the matrix is
# needs-gated behind it: a `skip_lanes=true` run dispatches 2 allocs, and a
# preflight red dispatches 1 (the gates fan-in is always() and demands it).
check("docs-only pushes are filtered at the trigger",
      "paths-ignore: ['*.md', '**/*.md', 'docs/**']" in ci)
check("preflight is the first job", ci.index("  preflight:\n") < ci.index("  gates-shard:\n"))
check("the doomed-tree legs run in preflight, before the fan-out",
      ci.index("Release ZIP provenance") < ci.index("  gates-shard:\n")
      and ci.index("make_public.py") < ci.index("  gates-shard:\n")
      and ci.index("pr_tag_audit.py") < ci.index("  gates-shard:\n"))
check("matrix and plugin-contract are job-gated on the preflight verdict",
      ci.count("\n    needs: preflight\n    if: needs.preflight.outputs.skip_lanes != 'true'\n") == 2)
check("gates only merges ledgers when the fan-out ran",
      ci.count("\n        if: needs.preflight.outputs.skip_lanes != 'true'\n") >= 3)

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
import ci_plan  # noqa: E402
_now = _dt.datetime(2026, 12, 9, tzinfo=_dt.timezone.utc)
_rows = [{"name": "hw-ci-ledgers", "version": "800", "created_at": "2026-12-07T00:00:00Z"},
         {"name": "hw-ci-ledgers", "version": "801", "created_at": "2026-12-08T12:00:00Z"},
         {"name": "other", "version": "1", "created_at": "2026-01-01T00:00:00Z"}]
check("ledger sweep picks only this package's day-old versions",
      ledger_sweep.stale(_rows, "hw-ci-ledgers", _now) == ["800"] and ledger_sweep.stale(None, "x", _now) == [])
check("gates sweeps with the forge-only helper", "python3 .forgejo/scripts/ledger_sweep.py" in ci)

_SHA = "a" * 40
_skip, _why = ci_plan.decide("pull_request", _SHA, pr_files=["README.md"])
check("ci_plan skips a docs-only PR", _skip and "docs-only" in _why)
_skip, _why = ci_plan.decide("pull_request", _SHA, pr_files=["wf.py"], pr_head="b" * 40)
check("ci_plan skips a superseded PR head even for code", _skip and "superseded" in _why)
_skip, _why = ci_plan.decide("pull_request", _SHA, pr_files=["wf.py"], pr_head=_SHA)
check("ci_plan fans out for a live code PR", not _skip)
_skip, _why = ci_plan.decide("push", _SHA, combined="success")
check("ci_plan skips a re-pushed already-green SHA", _skip and "duplicate" in _why)
_skip, _why = ci_plan.decide("push", _SHA, branch_tip="c" * 40)
check("ci_plan skips a push the branch moved past", _skip and "superseded" in _why)
_skip, _why = ci_plan.decide("push", _SHA)
check("ci_plan fails open (no probes is not a reason to skip)", not _skip)
_skip, _why = ci_plan.decide("workflow_dispatch", _SHA, push_files=[])
check("ci_plan never skips a hand dispatch", not _skip)

import os as _os

_os.environ["GITHUB_EVENT_PATH"] = "/nonexistent/payload.json"
check("ci_plan.event_files answers None without a payload (fail-open)",
      ci_plan.event_files(_SHA) is None)
import json as _json
import tempfile as _tf
_pl = _tf.NamedTemporaryFile("w", suffix=".json", delete=False)
_json.dump({"pull_request": {"base": {"sha": _SHA}, "number": 9}}, _pl)
_pl.close()
_os.environ["GITHUB_EVENT_PATH"] = _pl.name
check("ci_plan.event_files refuses to classify when base equals the tested sha",
      ci_plan.event_files(_SHA) is None)
_run_orig = ci_plan.subprocess.run
_calls2 = []


def _fake_run(cmd, **kw):
    _calls2.append(list(cmd))

    class _R:
        returncode = 0
        stdout = "wf.py\n"
    return _R()


ci_plan.subprocess.run = _fake_run
_files = ci_plan.event_files("b" * 40)
Path(_pl.name).unlink()
_os.environ.pop("GITHUB_EVENT_PATH")
check("ci_plan.event_files fetches the base tip and names the diff files",
      _files == ["wf.py"] and _calls2[0][:4] == ["git", "fetch", "-q", "--depth=1"]
      and _calls2[1][:3] == ["git", "diff", "--name-only"])


def _fake_ls(cmd, **kw):
    assert any(str(c).startswith("http.extraHeader=Authorization: Basic ") for c in cmd), cmd

    class _R:
        returncode = 0
        stdout = "d" * 40 + "\trefs/pull/9/head\n"
    return _R()


ci_plan.subprocess.run = _fake_ls
check("ci_plan.ls_remote_sha reads the tip out of the ref line",
      ci_plan.ls_remote_sha("http://h", "o/r", "t", "refs/pull/9/head") == "d" * 40)


def _ls_boom(cmd, **kw):
    raise OSError("no auth")


ci_plan.subprocess.run = _ls_boom
check("ci_plan.ls_remote_sha fails open",
      ci_plan.ls_remote_sha("http://h", "o/r", "t", "refs/pull/9/head") is None)
ci_plan.subprocess.run = _run_orig

# The HTTP layer must never red a run: a tuple/list concat once crashed exactly
# this path in a live preflight. Every probe failure means "cannot prove the
# tree doomed", which is fan-out, never a red job.
def _boom(api, repo, path, token, scheme):
    raise OSError("net down")


ci_plan._fetch = _boom
check("ci_plan.get_json returns None instead of raising when the forge is unreachable",
      ci_plan.get_json("http://x", "r", "/pulls/1", "t") is None)

_calls = []


def _flaky(api, repo, path, token, scheme):
    _calls.append(scheme)
    if scheme != "basic":
        raise OSError("404-ish")
    return {"ok": True}


ci_plan._fetch = _flaky
ci_plan._STATE["scheme"] = "token"
check("ci_plan.get_json falls through to a working auth shape and remembers it",
      ci_plan.get_json("http://x", "r", "/pulls/1", "t") == {"ok": True}
      and ci_plan._STATE["scheme"] == "basic" and _calls == ["token", "basic"])

import tempfile
_out = tempfile.NamedTemporaryFile("w+", suffix=".txt", delete=False)
_out.close()
_rc = ci_plan.main(["ci_plan", "--event", "pull_request", "--sha", _SHA,
                    "--api", "http://127.0.0.1:9", "--repo", "o/x",
                    "--token", "t", "--pr", "1", "--output", _out.name])
_verdict = Path(_out.name).read_text(encoding="utf-8")
Path(_out.name).unlink()
check("ci_plan.main exits 0 with fan-out against an unreachable API (fail-open)",
      _rc == 0 and "skip_lanes=false" in _verdict)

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
