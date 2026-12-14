#!/usr/bin/env python3
"""Build the private, reproducible Hermes Workflows source ZIP (stdlib only)."""
from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import os
import re
import stat
import subprocess
import zipfile
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
# W2-098: the version grammar is the ONE reader in wfcommon (pack.py's
# digits/dots class, end-anchored) — this script, the door and drift_check
# parse plugin.yaml through it and can never disagree.
_spec = importlib.util.spec_from_file_location("_pack_wfcommon", ROOT / "wfcommon.py")
assert _spec is not None and _spec.loader is not None
_common = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_common)
VERSION = _common.manifest_version((ROOT / "plugin.yaml").read_text())  # single source: the manifest
if VERSION is None:
    raise RuntimeError("plugin.yaml must declare a digits/dots version:")
PACKAGE_NAME = f"hermes-workflows-{VERSION}"


# est-2ek.1.159 version truth: install.json provenance rides the ZIP root so an
# installed seat can tell "still broken" from "fixed, not deployed". Test seam:
# HERMES_WF_PACK_COMMIT pins the commit (sanitized: 40-hex only, never raw);
# SOURCE_DATE_EPOCH pins packaged_at for reproducibility.
# est-opuob (one sidecar schema): the record also names its ORIGIN —
# source_repo "owner/repo" — so an installed seat answers "what am I" cold and
# sidecar / live manifest / qualified archive stop disagreeing without a
# re-resolve. The repo pin obeys the same sanitize law as the commit pin:
# HERMES_WF_PACK_REPO is echoed only when it already matches owner/repo, else
# the git remote read answers, else "unknown" — never a raw caller string.
# The git fallback accepts ONLY host-carrying URLs (scheme://[user@]host/... or
# scp-style user@host:...): a bare path or file:// origin has no host, so no
# trustworthy owner — it answers "unknown" rather than fabricate one from
# directory names. The owner segment is GitHub grammar, dots excluded (an
# IP/dotted-host remote never echoes verbatim into a shipped sidecar the scrub
# audit never reads).
# Build inputs for the sidecar bytes: the tree, the date pins, and THIS clone's
# reported origin (HERMES_WF_PACK_REPO, else the packing clone's `origin`
# remote) — two clones of one commit can ship different source_repo, so the
# byte-identity test leg pins HERMES_WF_PACK_REPO and the claim stays honest.
# Readers must tolerate sidecars written BEFORE this field: the door reads the
# gap as null, never an invented origin (tests/test_version_truth_159.py D10).
#
# w2N-05 (gauntlet-2, attack-the-premise F1): byte-identical builds are
# DETERMINISM evidence, never provenance — two identically dirtied clones
# build byte-identical, identically mis-stamped zips. Provenance is therefore
# DERIVED, not asserted: the build refuses unless `git status --porcelain`
# over the PACK SURFACE (every declared include path/pattern, which covers
# tracked edits, staged-not-committed rows, deletions, and untracked files the
# ZIP would swallow via the globs) is empty — then the packed bytes ARE the
# tree at the HEAD that `_source_commit()` stamps. Dirt elsewhere cannot
# change a ZIP byte, so it does not gate. Where git cannot answer at all
# (packing an export tree outside any repo), the stamp is either an explicit
# operator pin (claim owned by the packer) or the honest "unknown" — nothing
# is asserted about bytes the builder cannot see. The gate assumes the packing
# root IS the repository root (release recipe: clone root; suite: this
# checkout). A lane that must pack a dirtied surface sets
# HERMES_WF_PACK_ALLOW_DIRTY=1: the build proceeds, the stamp is then
# ASSERTED, and the refusal text says so. Pinned by
# tests/test_pack_provenance_w2n05.py.
_COMMIT_PIN = re.compile(r"^[0-9a-f]{40}$")
_REPO_PIN = re.compile(r"^[A-Za-z0-9_-]+/[A-Za-z0-9._-]+$")


def _source_commit() -> str:
    pin = os.environ.get("HERMES_WF_PACK_COMMIT", "").strip()
    if _COMMIT_PIN.fullmatch(pin):
        return pin
    try:
        sha = subprocess.run(
            ["git", "rev-parse", "HEAD"], cwd=ROOT, capture_output=True,
            text=True, timeout=10,
        )
        if sha.returncode == 0 and _COMMIT_PIN.fullmatch(sha.stdout.strip()):
            return sha.stdout.strip()
    except (OSError, subprocess.SubprocessError):
        pass
    return "unknown"


def _source_repo() -> str:
    pin = os.environ.get("HERMES_WF_PACK_REPO", "").strip()
    if _REPO_PIN.fullmatch(pin):
        return pin
    try:
        url = subprocess.run(
            ["git", "remote", "get-url", "origin"], cwd=ROOT,
            capture_output=True, text=True, timeout=10,
        )
        u = url.stdout.strip() if url.returncode == 0 else ""
        if u.endswith("/"):
            u = u[:-1]
        if u.endswith(".git"):
            u = u[:-4]
        # Host-carrying URLs only: scheme://[user@]host/owner/repo or scp-style
        # user@host:owner/repo (re-run through the sanitizer, so a dotted owner
        # is refused here too). A bare path or file:// origin carries no host
        # and no trustworthy owner — fall through to "unknown", never fabricate
        # an owner from directory names.
        m = (re.fullmatch(r"[a-zA-Z][a-zA-Z0-9+.-]*://(?:[^/@\s]+@)?[^/@\s]+/([^/:]+)/([A-Za-z0-9._-]+)", u)
             or re.fullmatch(r"[^/@\s]+@[^/@\s]+:([^/:]+)/([A-Za-z0-9._-]+)", u))
        if m and _REPO_PIN.fullmatch(f"{m.group(1)}/{m.group(2)}"):
            return f"{m.group(1)}/{m.group(2)}"
    except (OSError, subprocess.SubprocessError):
        pass
    return "unknown"


def _packaged_at(commit: str = "HEAD") -> str:
    # Reproducibility law: no wall-clock byte may ever enter the ZIP. Pinned by
    # SOURCE_DATE_EPOCH, else the STAMPED commit's own committer date (deterministic
    # per rev — two packs of one rev from one reported origin stay
    # byte-identical; origin is a build input too, see the sidecar note above),
    # else "unknown".
    epoch = os.environ.get("SOURCE_DATE_EPOCH", "").strip()
    if epoch.isdigit():
        # Explicit UTC: astimezone()/local conversion lets the HOST timezone leak
        # into the bytes — TZ=UTC vs TZ=America/Chicago gave different packaged_at
        # and different ZIP hashes for one HEAD (zap review, issue #198).
        return datetime.fromtimestamp(int(epoch), timezone.utc).isoformat()
    try:
        when = subprocess.run(
            ["git", "log", "-1", "--format=%cI", "HEAD"], cwd=ROOT,
            capture_output=True, text=True, timeout=10,
        )
        if when.returncode == 0 and when.stdout.strip():
            return datetime.fromisoformat(when.stdout.strip()).isoformat()
    except (OSError, ValueError, subprocess.SubprocessError):
        pass
    return "unknown"


def install_provenance(commit: str) -> bytes:
    # One sidecar schema (est-opuob): the dict below is the ONE field list —
    # names pinned by tests/test_version_truth_159.py (writer V3 + reader V3b).
    # Appended last — readers grow tolerant-first.
    return (json.dumps(
        {"version": VERSION, "source_commit": commit,
         "packaged_at": _packaged_at(commit), "source_repo": _source_repo()},
        separators=(",", ":"),
    ) + "\n").encode("utf-8")


def dirty_tree_report() -> list[str]:
    # Dirty-tree law: collect_sources ships WORKING-TREE bytes, so a tracked
    # modification (or a staged deletion) under the stamped rev is the lie
    # install.json tells about its own bytes — refuse the build (gauntlet-1
    # provenance finding). Untracked files ship only through the include
    # patterns, so those paths are reported too; the rest of the untracked
    # surface (residue dirs, caches) cannot travel and never trips the gate.
    # Override: HERMES_WF_PACK_ALLOW_DIRTY=1 (non-git dist paths own the truth).
    if os.environ.get("HERMES_WF_PACK_ALLOW_DIRTY", "").strip() == "1":
        return []
    reasons: list[str] = []
    status = subprocess.run(
        ["git", "status", "--porcelain", "-uno"], cwd=ROOT,
        capture_output=True, text=True, timeout=15,
    )
    if status.returncode != 0:
        reasons.append("build tree is not a usable git checkout "
                       "(no trustworthy rev to stamp)")
    elif status.stdout.strip():
        reasons.extend(f"dirty tracked path: {line}"
                       for line in status.stdout.splitlines() if line.strip())
    listing = subprocess.run(
        ["git", "ls-files", "--others", "--exclude-standard", "--",
         *INCLUDE_PATTERNS], cwd=ROOT, capture_output=True, text=True, timeout=15,
    )
    if listing.returncode == 0:
        reasons.extend(
            f"untracked path matched by an include pattern (no blob at any rev): {line}"
            for line in listing.stdout.splitlines() if line.strip())
    return reasons


def _rev_exists(rev: str) -> bool:
    return subprocess.run(
        ["git", "cat-file", "-e", f"{rev}^{{commit}}"], cwd=ROOT,
        capture_output=True, text=True, timeout=15,
    ).returncode == 0


def verify_archive(archive: Path) -> None:
    # ZIP-vs-blob law: every shipped member must equal its git blob at the rev
    # install.json stamps, and install.json must be the only generated member.
    # This is the merge-gate leg: a ZIP whose bytes diverge from the stamped
    # rev cannot ship, so the sidecar can never lie about its archive.
    with zipfile.ZipFile(archive) as zip_file:
        names = set(zip_file.namelist())
        raw = {name: zip_file.read(name) for name in names}
    try:
        stamped = json.loads(raw[f"{PACKAGE_NAME}/install.json"]).get("source_commit", "")
    except (KeyError, ValueError) as exc:
        raise RuntimeError(f"install.json missing or unreadable in {archive.name}") from exc
    if not _COMMIT_PIN.fullmatch(stamped):
        raise RuntimeError(f"install.json source_commit is not a 40-hex rev: {stamped!r}")
    sums_raw = raw.get(f"{PACKAGE_NAME}/SHA256SUMS")
    if sums_raw is None:
        raise RuntimeError(f"SHA256SUMS ledger missing from {archive.name}")
    prefix = f"{PACKAGE_NAME}/"
    shipped = {name.removeprefix(prefix): data for name, data in raw.items()
               if name.startswith(prefix)
               and name not in (prefix + "SHA256SUMS", prefix + "install.json")}
    sums = {}
    for line in sums_raw.decode("utf-8").splitlines():
        digest, _, rel = line.partition("  ")
        sums[rel] = digest
    if set(sums) != set(shipped):
        raise RuntimeError("SHA256SUMS ledger and shipped members disagree: "
                           + ", ".join(sorted(set(sums) ^ set(shipped))))
    for rel, data in sorted(shipped.items()):
        digest = hashlib.sha256(data).hexdigest()
        if digest != sums[rel]:
            raise RuntimeError(f"SHA256SUMS row does not match shipped bytes: {rel}")
        blob = subprocess.run(
            ["git", "cat-file", "-e", f"{stamped}:{rel}"], cwd=ROOT,
            capture_output=True, text=True, timeout=15,
        )
        if blob.returncode != 0:
            raise RuntimeError(f"shipped member has no blob at stamped rev {stamped[:8]}: {rel}")
        rev = subprocess.run(
            ["git", "cat-file", "blob", f"{stamped}:{rel}"], cwd=ROOT,
            capture_output=True, timeout=15,
        )
        if rev.returncode != 0 or rev.stdout != data:
            raise RuntimeError(
                f"shipped bytes differ from the blob at stamped rev {stamped[:8]}: {rel}")

# Exact files plus deliberately narrow source patterns. Never package a worktree wholesale.
INCLUDE_FILES = (
    ".gitignore",
    "AGENTS.md",
    "INSTALL.md",
    "LICENSE",
    "README.md",
    "SKILL.md",
    "__init__.py",
    "orphan_watch.py",  # PR-4: imported by __init__.py at bind time — a packaged plugin without it dies at import
    "wfstart.py",  # bd_2026-11-13-9i1 (start verb): imported by __init__.py at bind time — same law, same fate if omitted
    "wake_native.py",
    # est-i9bn0 H (notice batch): __init__.py spec-loads it at bind time (the
    # digest/busy-marker handlers) and wf.py._notice_spool spec-loads it at the
    # wake seam — both guarded, so a ZIP without it is a SILENT no-op machine;
    # the RUNTIME-PACK probe below saw the edges. Stdlib-only.
    "notice_spool.py",
    # #566 debt (est-hf4wq): wf.py imports this at runtime (_park_watch_mod —
    # guarded import, degrades to None by design when absent) — absent from the
    # ZIP, the parked-hold watchdog #566 just shipped is a SILENT NO-OP on every
    # packaged install (the est-4vnq finding-4 pack law). Stdlib-only.
    "park_watch.py",
    # #571 (est-ip975 PR-2/3): the shipped tests/test_tick_bridge.py imports this
    # at top level (flat root layout) — absent from the ZIP the watchdog-tick
    # lifecycle module is a ModuleNotFoundError at the unpacked root, the #105
    # dead-package shape (est-4vnq finding-4 pack law; the sibling of
    # park_watch.py shipped by 8763ea1). Stdlib-only.
    "cron_bridge.py",
    # 35f (est-wqml6 follow-up): the per-node telemetry sidecar is the
    # cross-process channel between a CLI-spawned child's observer hooks and the
    # runner. BOTH halves spec-load it by FILE PATH — __init__.py registers
    # register_observer_hooks(ctx) at bind time and wf.py._node_telemetry folds
    # the sidecar at the settle seam — so the import-closure probe never sees
    # it: absent from the ZIP, every packaged install loses child telemetry
    # SILENTLY (both loads are guarded) and the shipped
    # tests/test_wfcommon_contract_pins_batch4.py dies ModuleNotFoundError at
    # the unpacked root (the Wave E known-pre-existing, now repaired). The
    # sibling runner_watchdog.py is the same shape caught by the new mechanical
    # gate: wf.py's `tick` verb and __init__.py's arm spec-load it by path, so
    # a packaged install printed "TICK REFUSED runner_watchdog.py not present"
    # and every ZIP-installed watchdog tick died. Stdlib-only, both.
    "node_telemetry.py",
    "runner_watchdog.py",
    # P41 (hw-g6v): the tick launcher law and the one-line "Gateway draining"
    # operator rule-out — the tick-ops doc of an installed plugin must travel
    # with it (the unshipped-doc-is-invisible law above, verbatim shape).
    "docs/registered-jobs.md",
    "dashboard/manifest.json",
    "dashboard/index.js",  # hidden API plugin still needs the web host's script/registration contract
    "dashboard/plugin_api.py",
    "desktop/plugin.js",
    # est-k75i: the tool-result-card proposal doc ships with the package (the
    # mandatory new-file pack-surface gate). Pinned by tests/test_packaging.py's
    # ZIP-membership assertion — an unshipped doc is invisible to every install.
    "docs/card-toolresult-hook.md",
    # #51 (est-6cym): the PACKAGED curated starter set ships with the plugin —
    # the door's `_packaged_general_root()` resolves next to __init__.py, and
    # tests/test_door_general_51.py (shipped via the tests glob) asserts the
    # set loads from that address. Unshipped = every fresh install loses the
    # cold-shelf `from: general/<name>` fallback AND the suite dies (the exact
    # est-4vnq finding-4 shape). Explicit listing, per pack.py's no-wholesale law.
    "library/general/README.md",
    "library/general/pr-review-light.json",
    "library/general/issue-triage.json",
    "library/general/test-first-feature-slice.json",
    "library/general/fan-out-audit-census.json",
    "library/general/report-and-verify.json",
    "docs/orphan-held.md",
    "examples/basics/approve-publish.json",
    "examples/review/blind-council.workflow.json",
    "examples/basics/branch-on-verdict.json",
    "examples/basics/exchange-run.workflow.json",
    "examples/release/gated-publish.workflow.json",
    "examples/build/triage-route.workflow.json",
    "examples/ops/incident-response.json",
    "examples/release/machine-watch.workflow.json",
    "examples/review/portable-review.workflow.json",
    "examples/build/quorum-probe.workflow.json",
    "examples/build/census-fanout.workflow.json",
    "examples/review/escalation-ladder.workflow.json",
    "examples/build/bulk-transform.workflow.json",
    "examples/build/admission-lap.workflow.json",
    "examples/release/release-lifecycle.workflow.json",
    "examples/release/issue-to-pr.workflow.json",
    "examples/release/submit-pr.workflow.json",
    "examples/README.md",
    "examples/basics/smoke.json",
    "plugin.yaml",
    "CHANGELOG.md",
    "scripts/pack.py",
    "scripts/pr_tag_audit.py",  # est-4vnq: tests/test_pr_tag_audit.py executes it; the shipped suite must not die on a missing helper
    # est-zee7e: tests/test_pin_delta_check_133387.py (shipped via the
    # tests/test_*.py glob) exec-modules this at import from the package root —
    # the est-4vnq finding-4 shape; the gate script ships beside its test.
    "scripts/pin_delta_check.py",
    # est-h0huv: tests/test_wofify.py (shipped via the tests/test_*.py glob)
    # subprocess-executes this CLI end to end — the est-4vnq shape; the tool
    # ships beside its test.
    "scripts/wofify.py",
    # est-5p7x (PR #165 CI blocker, run 37440782151): tests/test_diagram_law.py
    # (shipped via the tests/test_*.py glob) subprocess-executes BOTH generators
    # from the package root — the exact est-4vnq finding-4 shape. The merge ref
    # gained these files from main (#232/#236 diagram law) while pack.py never
    # declared them, so the no-silent-middle contract REDed there while the head
    # tree (predating the files) stayed vacuously green. Stdlib-only, like the
    # graph helpers above, so the ZIP side stays honest.
    "scripts/diagram_readme.py",
    "scripts/graph_diagram.py",
    # est-2ek.1.866 (PR #323 CI red, run 37842073930 admission introduced=1):
    # tests/test_self_review_422_1866.py exec-modules this at import
    # (spec_from_file_location) — the exact est-4vnq finding-4 shape. Stdlib-only,
    # so the ZIP side stays honest.
    "scripts/drift_check.py",  # #125: on-demand offline CLI and its shipped acceptance test
    "scripts/argv_residency.py",
    "scripts/pr_formal_review.py",
    # est-clrlx (PR #547): shipped test tests/test_release_merge_gate_clrlx.py
    # exec-modules the gate script — the est-4vnq finding-4 shape; the tool ships
    # beside its test.
    "scripts/release_merge_gate.py",
    "scripts/suite.py",
    # T15 / w1-14: the read-only liveness-shadow agreement census (explicit root,
    # positive --limit). Stdlib-only; it reads wfcommon/orphan_watch/park_watch
    # from the package root, so it ships beside them (source-only otherwise).
    "scripts/liveness_shadow.py",
    "tests/fake",
    # B1 and its gitpin snapshot this fixture before generating the child copy.
    "tests/fake-b1",
    "tests/fake_hermes.py",
    "tests/wf_test_isolation.py",
    "tests/wf_test_markers.py",  # est-jue3: shared parseable-content marker waits, imported by the shipped tests (est-4vnq finding-4 shape: an unshipped helper kills the suite)
    "tests/wf_caller_scrub.py",  # est-sy342.133 FU-5: shared caller-identity scrub imported at the top of every door-launching test file — same unshipped-helper shape as wf_test_markers above
    # est-fi21a (#538 peer miss): the est-z2heo autouse sandbox floor ships.
    # tests/test_*.py glob never matches it, so the ZIP carried a pytest-capable
    # suite WITHOUT the env floor: `pytest` at an unpacked root pinned no sandbox,
    # script-style modules pinned env at import, and the bare proof test refuses
    # that Class C shape for exactly the operator-state-write incident it names.
    # Shipped, the conftest binds the floor at import and turns every merge-gate
    # script into a floored subprocess item — the suite is safe at an unpacked
    # root. ZIP membership is pinned by tests/test_packaging.py.
    "tests/conftest.py",
    "tests/fake_runner.py",  # shared fake-runner helper for door-scan fixtures — same unshipped-helper shape as wf_test_markers above
    # est-qz107: the storm-door harness the three create-storm cases import
    # (check/mk/wf_run/ledger probes + the law map). tests/test_*.py glob cannot
    # match it, so an unlisted lib ships a ZIP whose create-storm family dies at
    # import — the est-4vnq finding-4 / est-jue3 shape a third time.
    "tests/fan_door_lib.py",
    "tests/fixtures/mac-source.txt",
    "tests/fixtures/fanout-live-24.mjs",  # shared synthetic read-model fixture used by shipped MJS UI tests
    "tests/fixtures/seat_acquire_driver.py",   # est-g2xx: seat-semaphore driver
    # est-2ek.1.762: the spawn-isolation law's shared helpers — SHIPPED because
    # the shipped tests exec-load them by file path from the package root
    # (test_suite_runs_root_762 imports runs_root_probe; the pinned spawned-
    # runner tests load wf_spawn_isolation_762), the exact est-4vnq finding-4
    # shape: a shipped test that executes an unpackaged helper dies there.
    "tests/fixtures/runs_root_probe.py",
    "tests/fixtures/wf_spawn_isolation_762.py",
    "tests/test_fanout_ui.mjs",
    "wf.py",
    "wfcommon.py",
    # est-imp1z (WF-GRAFT-2): the pure output classifier wf.py spec-loads by file
    # path (exit-0-is-not-success settle gate + node_outcome token parse; the
    # kind=transient hand-off feeds the sibling bead est-9ceqc at the same seam)
    # — absent from the ZIP, the runner dies at import at the same seam as the
    # wfcommon include. Mandatory new-file pack-surface decision, explicit per
    # the no-wholesale law.
    "outcome.py",
    # T14 / w1-15 (notice funnel extraction): wf.py executes wf_notice.py's bytes
    # into its own namespace at import (the funnel body). Absent from the ZIP the
    # runner dies at its load assert on EVERY packaged install — the same
    # mandatory-new-file pack law as outcome.py above (the tests/test_packaging
    # runtime-gap probe derives this from wf.py's own path literal).
    "wf_notice.py",
)
INCLUDE_PATTERNS = ("tests/test_*.py", "tests/test_*.mjs", "references/*.md")
EXECUTABLE_FILES = {"scripts/pack.py", "tests/fake", "tests/fake-b1",
                    # P41: the tick's entrypoint ships with its exec bit —
                    # _zip_info's 0755 external_attr is what a mode-preserving
                    # extract restores, so an install/update reinstall cannot
                    # silently land wf.py as 0644 and revert the ops fix.
                    "wf.py"}
# Checkout-only tests stay in repository CI, not the release's test glob.
SOURCE_ONLY_TESTS = {
    # est-mwm7b.5: drives the source-only timing generator over a loopback
    # fake forge; the script does not exist at an unpacked root.
    "tests/test_timing_observe_forge_mwm7b5.py": "executes source-only scripts/timing_observe.py",
    # est-mwm7b: checks the source-only .forgejo/ CI tree and executes
    # source-only scripts/make_public.py; neither exists at an unpacked root.
    "tests/test_forgejo_ci_mwm7b.py": "checks source-only .forgejo/ and imports scripts/make_public.py",
    "tests/test_diagram_law.py": "needs diagrams/README.md and the source-only renderer",
    "tests/test_example_census_fanout.py": "imports source-only scripts/make_public.py",
    # #704: the example-shape pin spec-loads the source-only publish auditor to reuse
    # its merged scrub pattern (a mirror would drift) — same shape as the two
    # example-test siblings above, and the two new graphs are repo examples, not
    # ZIP members, so the gate has nothing to check at an unpacked root.
    "tests/test_examples.py": "imports source-only scripts/make_public.py",
    "tests/test_example_issue_to_pr.py": "imports source-only scripts/make_public.py",
    "tests/test_example_release_lifecycle.py": "imports source-only scripts/make_public.py",
    "tests/test_lane_recover_8edcc9bf.py": "executes source-only scripts/lane_recover.py",
    # merge-assist queue (est-0izi7): the changelog.d pin loads source-only scripts/changelog_assemble.py
    "tests/test_changelog_fragments_izi7.py": "loads source-only scripts/changelog_assemble.py",
    # crew2 wp-a (gauntlet-2 w2N-01/-02/-03): the release-identity law pin loads
    # source-only scripts/changelog_assemble.py (same shape as the izi7 row)
    "tests/test_release_identity_crew2a.py": "loads source-only scripts/changelog_assemble.py",
    "tests/test_example_exchange_run.py": "reads source-only scripts/scrub-list.txt",
    "tests/test_scrub_yml_166b.py": "executes source-only scripts/make_public.py",
    # #248 r3 (rebase onto main's #298): executes source-only make_public.py + reads scripts/scrub-list.txt
    "tests/test_personal_path_scrub_867.py": "executes source-only scripts/make_public.py, reads scripts/scrub-list.txt",
    # #477 (est-xl5n5): the gate-lint refusal seam — the test executes source-only
    # scripts/make_public.py (the #298 rule, same shape as test_scrub_yml_166b).
    "tests/test_gate_lint_477.py": "executes source-only scripts/make_public.py + gate_lint.py (#477 refuse seam)",
    "tests/test_admission_ledger_rows_104.py": "loads source-only scripts/admission_ledger.py, reads the estate receipts ledger (issue #104 item-3)",
    # est-iypbd (#580) suite-arrival: both scrub pins execute the source-only
    # scripts/make_public.py — same shape as test_scrub_yml_166b / #867.
    "tests/test_scrub_nul_readme_580.py": "executes source-only scripts/make_public.py (NUL-README pin, est-iypbd)",
    "tests/test_scrub_surface_1w0hoy.py": "executes source-only scripts/make_public.py (surface audit pin, est-iypbd)",
    # hw-0y7 (PR #672): the husk-bucket law pin runs the source-only estate census
    "tests/test_shelf_census_husk_hw0y7.py": "runs source-only scripts/shelf-census.py (hw-0y7 husk-bucket law)",
    # bd_2026-11-13-l62: the ui2-proof failure-semantics spec executes the
    # source-only scripts/ui2-proof/capture.mjs driver (est-4vnq finding-4
    # shape: a shipped test that runs an unpackaged helper dies at an unpacked root).
    "tests/test_ui2_proof_driver.mjs": "executes source-only tests/proof-harness/capture.mjs (real-app proof driver)",
    # bd_2026-11-13-iqf (slice A): the double-run spec reads the committed capture sets under
    # tests/proof-harness/captured/ and imports the source-only driver — same est-4vnq finding-4 shape.
    "tests/test_proof_harness_repro.mjs": "executes source-only tests/proof-harness/capture.mjs and reads tests/proof-harness/captured/ sets",
    # bd_2026-11-13-4fy (wave-B review BLOCKER): the retention behaviour spec
    # imports planBenchRetention from the source-only driver — without this row
    # the tests/test_*.mjs glob ships a test whose input capture.mjs never
    # travels, and the packaged suite dies ERR_MODULE_NOT_FOUND (executed and
    # reproduced in the wave-B review; mirrored in
    # tests/test_package_source_only_756.py, the equality pin).
    "tests/test_bench_retention_4fy.mjs": "executes source-only tests/proof-harness/capture.mjs (planBenchRetention + the CLI entrypoint leg)",
    # #729 (W8 packaged-test blocker): the bench-env isolation spec imports the
    # source-only proof driver — the exact est-4vnq finding-4 shape, so the spec
    # cannot ship in the release ZIP.
    "tests/test_proof_bench_env.mjs": "imports source-only tests/proof-harness/capture.mjs (#729 bench-env spec)",
    # s20-native first-dial/paging port: each imports or executes the
    # source-only driver (and reads the source-only proof-harness fixtures:
    # cli-identity banked CLI outputs, reviewer-live-controls.jsonl ledger).
    # Same est-4vnq finding-4 shape; the equality pin in
    # tests/test_package_source_only_756.py refuses a one-sided edit.
    "tests/test_proof_harness_first_dial_order.mjs": "executes source-only tests/proof-harness/capture.mjs (first-dial order legs + tests/proof-harness/fixtures/cli-identity)",
    "tests/test_proof_harness_runs_ledger_join.mjs": "imports source-only tests/proof-harness/capture.mjs (joinRunsLedgerPages) and reads the banked reviewer ledger fixture",
    "tests/test_proof_harness_runs_paging.mjs": "executes source-only tests/proof-harness/capture.mjs (planned page windows + needle bindings)",
    "tests/test_proof_harness_startup_path.mjs": "imports source-only tests/proof-harness/capture.mjs (cliIdentityVerdict/admitProofSourceHome/cliAdmissionRoundTrip) + cli-identity fixtures",
    # s20-compose: the census-pages bench pin stages the dashboard through the
    # source-only proof-harness coverage fixture (W8 leg) — same est-4vnq shape
    # as test_proof_harness_repro. Source CI still discovers it (pytest globs
    # tests/, the zip is what must stay hermetic).
    "tests/test_census_pages_full_yjp.py": "loads source-only tests/proof-harness/coverage-fixture.mjs (W8 coverage-plugin staging)",
    # bd_2026-11-13-jgjv (p2recover R17): the record-page caller spec reads AND
    # dynamically imports the source-only driver through a path.join'd
    # readFileSync + await import(pathToFileURL(...)) — invisible to the
    # static-import sweep, so the glob shipped it and the packaged run died
    # ENOENT .../tests/proof-harness/capture.mjs at an unpacked root
    # (test_motion_record_binding.mjs:43). Same est-4vnq finding-4 shape as the
    # driver-reading siblings above; mirrored in
    # tests/test_package_source_only_756.py, the equality pin.
    "tests/test_motion_record_binding.mjs": "reads + imports source-only tests/proof-harness/capture.mjs via path.join (R17 unpacked-root ENOENT)",
    "tests/test_session_tray.mjs": "compares the runtime with the source-only desktop/src/components/runtray.mjs mirror",
    "tests/test_ship20_tray_order.mjs": "compares ordering with the source-only desktop/src/components/runtray.mjs mirror",
    "tests/test_terminal_partial_w2n08.mjs": "reads the source-only desktop/src/components/runtray.mjs mirror (w2N-08 mirror parity)",
    "tests/test_refusal_render_zmpx8.mjs": "executes the source-only tests/fixtures/refusal_capture.py read-model fixture",
    # est-sy342.152 (PR #974 re-review B1): the shard-rerun pin reads
    # .github/workflows/ci.yml, which the ZIP does not ship — the exact
    # test_forgejo_ci_mwm7b shape: shipped, it dies FileNotFoundError at an
    # unpacked root and INSTALL.md's source-tree verification shows a false
    # red. Mirrored in tests/test_package_source_only_756.py (equality pin).
    "tests/test_ci_shard_rerun_sy342152.py": "reads source-only .github/workflows/ci.yml (shard rerun pin, est-sy342.152)",
    # est-sy342.157 (FU-6 class guard): the sweep stopped following only
    # scripts/ joins and now flags every tracked repo path a shipped test
    # reads — the eighteen below are its harvest, each the B1 shape above one
    # directory over (hosted gates green, crash at an unpacked root). The row
    # names the read. Mirrored in the est-sy342.157 block of
    # tests/test_package_source_only_756.py (equality pin).
    "tests/test_docs_lint.py": "copies source-only docs/runtime/ and runs source-only tools/docs_lint.py",
    "tests/test_examples_hw_gft.py": "reads source-only examples/build/rubric-repair.workflow.json",
    "tests/test_mechanic_admission_gate_104.py": "reads source-only receipts/workflow-mechanic/admission-104.json and tests/fixtures/11-fake-hermes.py",
    "tests/test_agent_experience_p01.py": "parses source-only tests/11-golden-solo.py (the golden-solo script is not release surface)",
    "tests/test_golden_seat_no_inherited_identity_862.py": "executes and parses source-only tests/11-golden-solo.py and reads tests/golden_solo/v1.0.15.json",
    "tests/test_bead_close_claim_13z1.py": "spawns source-only tests/fake_bd_close_13z1.py",
    "tests/test_budget_fanout_gates_ps8i9.py": "spawns source-only tests/fake_bd_close_13z1.py",
    "tests/test_skip_pass_bead_close_ikeon.py": "spawns source-only tests/fake_bd_close_13z1.py",
    "tests/test_convoy_splice_ij0.py": "reads source-only tests/fixtures/convoy-wave1.json at module level",
    "tests/test_quorum_flip_replay_eh1.py": "reads source-only tests/fixtures/replay/eh1_quorum_flip.json at module level",
    "tests/test_examples_params_hw-nul.py": "walks source-only examples/diagrams/ (the rendered diagrams are not release surface)",
    "tests/test_orphan_adopt_790c6ad.py": "executes source-only tests/stub_orphan_child.py",
    "tests/test_11_integration_claim.py": "spawns source-only tests/fixtures/11-claim-wrapper.py and 11-fake-hermes.py",
    "tests/test_11_integration_crash_resume.py": "spawns source-only tests/11-canary.py",
    "tests/test_11_integration_golden.py": "spawns source-only tests/11-golden-solo.py and reads tests/golden_solo/v1.0.15.json",
    "tests/test_11_integration_lane_supervisor.py": "spawns source-only tests/11-lane-supervisor.py",
    "tests/test_11_integration_team.py": "spawns source-only tests/fixtures/11-fake-hermes.py",
    "tests/test_harness_probe_and_park_races.py": "spawns source-only tests/fixtures/11-fake-hermes.py",
}

# Source-only SCRIPTS: repository/estate CI tooling that never travels in the
# release ZIP. Declared here so the pack-list contract's no-silent-middle half
# (tests/test_packaging.py) has a reason-of-record: the shipped surface must
# not name estate-private tooling.
SOURCE_ONLY_SCRIPTS = {
    "scripts/make_public.py": "the publish auditor itself (names the forbidden vocabulary by role)",
    "scripts/lane_recover.py": "estate lane recovery tooling (source-only tests execute it)",
    # est-d2eyc (PR #467, SH-07): estate shelf census over the shelf/ library,
    # run-dir roots, and seat profiles — estate governance tooling, not release surface.
    "scripts/shelf-census.py": "estate shelf census (launch attribution/deadweight/consumer scan; not release surface)",
    # ci-P1 (NEXTGEN-CI (e)): estate-ci observe instruments — the timing
    # manifest / burn registry / md-input census and the preflight observer
    # speak estate CI vocabulary (gh, the estate-ci contract repo); not
    # release surface.
    "scripts/timing_observe.py": "estate CI timing-manifest generator (gh log parsing; not release surface)",
    # merge-assist queue (est-0izi7): changelog.d fragment assembler is release-commit tooling
    # over the checkout's changelog.d/ — a shipped plugin has no CHANGELOG.md fold to run.
    "scripts/changelog_assemble.py": "release-commit changelog fragment assembler (reads the checkout's changelog.d/; not release surface)",
    # est-fj629 (gauntlet-1 line 9): the census scan-latency bench regenerates
    # docs/measurements/census-scan-latency.json from a seeded census — a
    # measurement tool over a fresh temp tree, not release surface.
    "scripts/bench_census_latency.py": "census scan-latency bench (regenerates the measurement artifact; not release surface)",
    "scripts/registry_observe.py": "estate CI burn-token registry census (not release surface)",
    "scripts/md_inputs_observe.py": "estate CI admission md-input census (not release surface)",
    "scripts/ci_preflight_observe.py": "estate-ci P1 observe preflight runner (fetches the contract at its pin; not release surface)",
    # #477 (est-xl5n5): the gate-lint lives beside the publish auditor it guards;
    # make_public.py imports it at the refuse seam, so it travels with make_public.
    "scripts/gate_lint.py": "publish-door gate lint (#477); refuse seam of source-only make_public.py, not release surface",
    "scripts/admission_ledger.py": "estate consent/dissent ledger normalizer for receipts/workflow-mechanic/ (issue #104 item-3; not release surface)",
    # est-orcj9.18.1 (PR #927): read-only blast-radius census for the run.done
    # skip ledger — audits the shelf library, run-dir roots, and repo examples
    # (estate vocabulary); the receipt carries its output, not the package.
    "scripts/skip_ledger_census.py": "skip-ledger blast-radius census (shelf/run-dir/examples audit for the run.done ledger; not release surface)",
}


def _dirty_pack_surface(root: Path) -> list[str] | None:
    """w2N-05: porcelain lines for pack-surface paths that differ from HEAD.

    An empty list PROVES the packable bytes equal the tree at HEAD (the stamp
    is then derived, not asserted); None means git could not answer — not a
    repository, git absent, locked index — and the question does not arise.
    """
    argv = (["git", "-C", str(root), "status", "--porcelain",
             "--untracked-files=normal", "--"]
            + list(INCLUDE_FILES) + list(INCLUDE_PATTERNS))
    try:
        probe = subprocess.run(argv, capture_output=True, text=True, timeout=10)
    except (OSError, subprocess.SubprocessError):
        return None
    if probe.returncode != 0:
        return None
    return [line[3:] for line in probe.stdout.splitlines() if line.strip()]


def clean_gate_refusal(source_commit: str, root: Path = ROOT) -> str | None:
    """w2N-05: the refusal reason when the clean-surface gate blocks a build.

    A stamp may only claim a commit when the pack surface provably equals that
    commit's tree. Returns None to proceed. HERMES_WF_PACK_ALLOW_DIRTY set to
    any value other than "0" waives the gate (the claim then rides the
    packer's word, per the header law).
    """
    if os.environ.get("HERMES_WF_PACK_ALLOW_DIRTY", "").strip() not in ("", "0"):
        return None
    dirty = _dirty_pack_surface(root)
    if not dirty:  # None (git cannot answer) or [] (surface equals HEAD)
        return None
    return (
        "refusing to pack: the tree is not clean on the pack surface (w2N-05). "
        f"install.json would stamp source_commit={source_commit} while these "
        "pack-surface paths differ from HEAD:\n  " + "\n  ".join(dirty)
        + "\ncommit (or revert/remove) them first, or set "
        "HERMES_WF_PACK_ALLOW_DIRTY=1 to build anyway — the stamp is then "
        "asserted, not derived, and byte-identity is determinism evidence, "
        "not provenance."
    )


def collect_sources() -> list[tuple[str, bytes]]:
    paths = {Path(name) for name in INCLUDE_FILES}
    for pattern in INCLUDE_PATTERNS:
        matches = sorted(ROOT.glob(pattern))
        if not matches:
            raise RuntimeError(f"include pattern matched no files: {pattern}")
        paths.update(path.relative_to(ROOT) for path in matches)

    paths.difference_update(Path(name) for name in SOURCE_ONLY_TESTS)
    paths.difference_update(Path(name) for name in SOURCE_ONLY_SCRIPTS)
    sources: list[tuple[str, bytes]] = []
    for rel in sorted(paths, key=lambda p: p.as_posix()):
        path = ROOT / rel
        if path.is_symlink() or not path.is_file():
            raise RuntimeError(f"included path is not a regular file: {rel.as_posix()}")
        try:
            path.resolve().relative_to(ROOT.resolve())
        except ValueError as exc:
            raise RuntimeError(f"included path escapes source root: {rel.as_posix()}") from exc
        sources.append((rel.as_posix(), path.read_bytes()))

    manifest = dict(sources).get("plugin.yaml", b"").decode("utf-8")
    if _common.manifest_version(manifest) != VERSION:
        raise RuntimeError(f"plugin.yaml must declare version {VERSION}")
    return sources


def _zip_info(name: str, executable: bool = False) -> zipfile.ZipInfo:
    # Compression method and level ride the per-call writestr kwargs, not the
    # info: below 3.14 ZipInfo carries no compresslevel field, so the kwargs
    # are the only channel that holds the level on floor system Pythons
    # (rule 4c.7) — and writestr applies them to the info either way.
    info = zipfile.ZipInfo(name, date_time=(1980, 1, 1, 0, 0, 0))
    info.create_system = 3
    mode = 0o755 if executable else 0o644
    info.external_attr = (stat.S_IFREG | mode) << 16
    info.extra = b""
    info.comment = b""
    return info


def build(output: Path) -> tuple[str, Path]:
    # w2N-05: the gate is clean_gate_refusal over the declared pack surface —
    # the refusal names every dirty path and the waiver law; the
    # HERMES_WF_PACK_ALLOW_DIRTY waiver builds, but the stamp it writes is
    # then ASSERTED, not derived, so the ZIP-vs-blob leg is skipped honestly.
    stamped = _source_commit()
    refusal = clean_gate_refusal(stamped)
    if refusal:
        raise RuntimeError(refusal)
    sources = collect_sources()
    output = output.expanduser().resolve()
    output.parent.mkdir(parents=True, exist_ok=True)
    temporary = output.with_name(output.name + ".tmp")
    checksums = "".join(
        f"{hashlib.sha256(data).hexdigest()}  {name}\n" for name, data in sources
    ).encode("utf-8")

    try:
        with zipfile.ZipFile(temporary, "w", compression=zipfile.ZIP_DEFLATED,
                             compresslevel=9, strict_timestamps=True) as archive:
            for name, data in sources:
                archive.writestr(
                    _zip_info(f"{PACKAGE_NAME}/{name}", name in EXECUTABLE_FILES),
                    data,
                    compress_type=zipfile.ZIP_DEFLATED,
                    compresslevel=9,
                )
            archive.writestr(
                _zip_info(f"{PACKAGE_NAME}/SHA256SUMS"), checksums,
                compress_type=zipfile.ZIP_DEFLATED,
                compresslevel=9,
            )
            # Provenance rides AFTER the ledger: SHA256SUMS pins sources only,
            # install.json is generated (no self-referential row).
            archive.writestr(
                _zip_info(f"{PACKAGE_NAME}/install.json"), install_provenance(stamped),
                compress_type=zipfile.ZIP_DEFLATED,
                compresslevel=9,
            )
        os.replace(temporary, output)
    finally:
        temporary.unlink(missing_ok=True)
    # The written artifact answers for its own stamp before anyone can ship it.
    # A stamped rev that does not exist HERE is the pin seam (or a non-git
    # dist tree): nothing to compare against at build time; `--verify` remains
    # strict, so the release leg can never silently skip the comparison.
    if _COMMIT_PIN.fullmatch(stamped) and _rev_exists(stamped) \
            and not _dirty_pack_surface(ROOT):
        verify_archive(output)
    elif _dirty_pack_surface(ROOT):
        print("pack: ZIP-vs-blob leg skipped (dirty-tree waiver — "
              "the stamp is asserted, not derived)")
    else:
        print("pack: ZIP-vs-blob leg skipped (stamped rev "
              f"{stamped[:8] if stamped != 'unknown' else stamped} not in this repo)")

    digest = hashlib.sha256(output.read_bytes()).hexdigest()
    sidecar = output.with_suffix(output.suffix + ".sha256")
    sidecar.write_text(f"{digest}  {output.name}\n", encoding="utf-8")
    return digest, sidecar


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--output", type=Path,
        default=ROOT / "artifacts" / f"{PACKAGE_NAME}.zip",
        help="output ZIP path (default: artifacts/<package>.zip)",
    )
    parser.add_argument(
        "--verify", type=Path, metavar="ZIP",
        help="verify an existing archive: every member equals its blob at the "
             "stamped rev (no build; strict even with HERMES_WF_PACK_ALLOW_DIRTY)",
    )
    args = parser.parse_args()
    if args.verify:
        verify_archive(args.verify)
        print(f"verified: {args.verify.expanduser().resolve()}")
        return 0
    digest, sidecar = build(args.output)
    print(f"archive: {args.output.expanduser().resolve()}")
    print(f"sha256: {digest}")
    print(f"sha256 sidecar: {sidecar}")
    print(f"source files: {len(collect_sources())}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
