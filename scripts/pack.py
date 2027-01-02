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
import sys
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
# Provenance: only a clean tracked package surface can derive its stamp from
# HEAD. The explicit dirty-byte waiver never waives the membership check.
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
    if os.environ.get("HERMES_WF_PACK_ALLOW_DIRTY", "").strip() == "1":
        return []
    dirty = _dirty_pack_surface(ROOT)
    if dirty is None:
        return ["build tree is not a usable Git checkout"]
    return [f"dirty tracked path: {path}" for path in dirty]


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

# Membership is the Git index minus this denylist. Keep repo-only trees and
# assets here, not a parallel include table. New payload names require an
# explicit review: compare `pack.py --list-members` against the previous ZIP,
# review the exact diff, then update the approved digest. Neither staging a
# file nor using the dirty-byte override can approve a membership change.
DENIED_PREFIXES = (
    ".forgejo/",
    ".github/",
    "assets/",
    "changelog.d/",
    "ci/",
    "docs/catalog/",
    "docs/measurements/",
    "docs/pin-delta-",
    "docs/pr-diagrams/",
    "docs/runtime/",
    "examples/diagrams/",
    "proof/",
    "receipts/",
    "scripts/ui2-proof/",
    "scripts/vendor/",
    "tests/11-",
    "tests/fixtures/11-",
    "tests/fixtures/replay/",
    "tests/golden_solo/",
    "tests/proof-harness/",
    "tests/ship20-",
    "tests/test_11_integration_",
    "tests/test_proof_harness_",
    "tools/",
    "ue/",
)
DENIED_PATHS = frozenset({
    ".gitignore",  # No Git metadata in the installed package.
    "scripts/pack.py",  # The builder runs from the checkout, not the ZIP.
    ".ci-verdict",
    ".gitattributes",
    "AGENTS.md",  # Contributor instructions are repository-only.
    "CONTRIBUTING.md",
    "SECURITY.md",
    "SHA256SUMS",
    "docs/PUBLISH-SCRUB.md",
    "docs/desktop-overhaul-r0-9-ruling.md",  # repo-only ruling record (R0-9 keep/delete): decision record, not a package doc
    "docs/event-admission.md",
    "docs/manifest-decisions.md",
    "docs/notice-ledger.md",
    "docs/patched-core.md",
    "docs/posture.md",
    "docs/showcase.md",
    "examples/basics/operator-atom.json",
    "examples/build/crew-shape.workflow.json",
    "examples/build/rubric-repair.workflow.json",
    "examples/ops/bead-to-prod.json",
    "examples/review/council-shape.workflow.json",
    "install.json",
    "library/general/decision-park.json",
    "library/general/queue-executor.json",
    "scripts/.scrub-guards",
    "scripts/admission_ledger.py",
    "scripts/bench_census_latency.py",
    "scripts/changelog_assemble.py",
    "scripts/gate_lint.py",
    "scripts/lane-recovery.md",
    "scripts/lane_recover.py",
    "scripts/make_public.py",
    "scripts/md_inputs_observe.py",
    "scripts/pr_tag_inventory.json",
    "scripts/registry_observe.py",
    "scripts/scrub-list.txt",
    "scripts/shelf-census.py",
    "scripts/skip_ledger_census.py",
    "scripts/timing_observe.py",
    "tests/budget.json",
    "tests/fake_bd_close_13z1.py",
    "tests/fixtures/convoy-wave1.json",
    "tests/fixtures/refusal_capture.py",
    # Public-tree cleanup: the admission-ledger fixture moved out of the denied
    # receipts/ tree; keep it checkout-only with the two source-only tests that
    # consume it (references/mechanic-battle-cards.md promises it is not in the ZIP).
    "tests/fixtures/workflow-mechanic-admission-104.json",
    "tests/md_inputs.txt",
    "tests/observe_outcome_cj2.mjs",
    "tests/registry.json",
    # PR #54: this guard drives the denied observe_outcome_cj2.mjs harness;
    # keep the test checkout-only so the ZIP does not reference an unshipped fixture.
    "tests/test_observe_outcome_argv_guard_cj2.py",
    # est-11zco: executes the source-only registry_observe.py census; the
    # ledger and its generator are checkout-only observe instruments.
    "tests/test_registry_fresh_11zco.py",
    "tests/stub_gwsigterm6226_parent.py",
    "tests/stub_orphan_666_child.py",
    "tests/stub_orphan_child.py",
    "tests/test_admission_ledger_rows_104.py",
    # hwsep-qo3: the builder is checkout-only, so every test that drives it is
    # source-only by the same law as the make_public/lane_recover families (a
    # shipped test may not need an unshipped scripts/ file — the FU-6 sweep in
    # tests/test_package_source_only_756.py is the mechanical check). Reasons:
    # the SOURCE_ONLY_TESTS ledger below.
    "tests/test_packaging.py",
    "tests/test_package_source_only_756.py",
    "tests/test_pack_provenance_w2n05.py",
    "tests/test_pack_provenance_wd1zu.py",
    "tests/test_release_zip_1nkx.py",
    "tests/test_version_truth_159.py",
    "tests/test_post_exit_strip_xwvu9.py",
    "tests/test_lane_hygiene_shipped_w105.py",
    "tests/test_agent_experience_p01.py",
    "tests/test_bead_close_claim_13z1.py",
    "tests/test_bench_retention_4fy.mjs",
    "tests/test_budget_fanout_gates_ps8i9.py",
    "tests/test_census_pages_full_yjp.py",
    "tests/test_changelog_fragments_izi7.py",
    "tests/test_ci_shard_rerun_sy342152.py",
    "tests/test_convoy_splice_ij0.py",
    "tests/test_diagram_law.py",
    "tests/test_docs_lint.py",
    "tests/test_example_census_fanout.py",
    "tests/test_example_exchange_run.py",
    "tests/test_example_issue_to_pr.py",
    "tests/test_example_release_lifecycle.py",
    "tests/test_examples.py",
    "tests/test_examples_hw_gft.py",
    # est-sy342.171 FU-A: its examples/diagrams join is compared-only; the
    # read that keeps this row is the checkout-only scripts/pack.py lookup.
    "tests/test_examples_params_hw-nul.py",
    # est-sy342.171 FU-B / FU-C harvest: each references a tracked path the
    # ZIP omits through a base the old sweep never followed (HERE / PLUGIN) or
    # behind an existence exemption that was file-wide instead of dominating
    # the read; shipped, each goes red or child-less at an unpacked root.
    # (test_params_contract_bwv0h.py and test_provenance_contract_126.py were
    # harvested then re-shipped: they now launch the shipped tests/fake.)
    "tests/test_examples_bundle_ypx.py",
    "tests/test_gateway_sigterm_detach_6226.py",
    "tests/test_runner_orphan_666.py",
    "tests/test_shelf_drift_husks_dv8q4.py",
    "tests/test_shelf_isolation_71.py",
    "tests/test_skip_ledger_orcj9_18_1.py",
    # est-sy342.171 review FU-B: with parents[1] reading the repo root (n+1)
    # these three surface as readers of the denied observe_outcome_cj2.mjs;
    # at an unpacked root the observer is absent.
    "tests/test_amended_roster_race_cj2.py",
    "tests/test_fanout_input_generation_cj2.py",
    "tests/test_selected_item_ownership_cj2.py",
    "tests/test_forgejo_ci_mwm7b.py",
    "tests/test_gate_lint_477.py",
    "tests/test_golden_seat_no_inherited_identity_862.py",
    "tests/test_harness_probe_and_park_races.py",
    # est-h2pna: reads the denied fake bd store like its three bead-close siblings.
    "tests/test_include_after_h2pna.py",
    "tests/test_lane_recover_8edcc9bf.py",
    "tests/test_mechanic_admission_gate_104.py",
    "tests/test_motion_record_binding.mjs",
    "tests/test_orphan_adopt_790c6ad.py",
    "tests/test_personal_path_scrub_867.py",
    "tests/test_proof_bench_env.mjs",
    "tests/test_quorum_flip_replay_eh1.py",
    "tests/test_refusal_render_zmpx8.mjs",
    "tests/test_release_identity_crew2a.py",
    "tests/test_scrub_nul_readme_580.py",
    "tests/test_scrub_surface_1w0hoy.py",
    "tests/test_scrub_yml_166b.py",
    "tests/test_session_tray.mjs",
    "tests/test_shelf_census_husk_hw0y7.py",
    "tests/test_ship20_tray_order.mjs",
    "tests/test_skip_pass_bead_close_ikeon.py",
    "tests/test_terminal_partial_w2n08.mjs",
    "tests/test_timing_manifest_orphans_kccmn.py",
    "tests/test_timing_observe_forge_mwm7b5.py",
    "tests/test_optional_patches_v104.py",
    "tests/test_ui2_proof_driver.mjs",
    "tests/timing.json",
})
# Reviewed 2026-12-14 against db22394d (forge/main) and aa327044: the ONLY delta
# from the previously approved set is the 8 `tests/test_notice_*.py` ->
# `tests/notice/…` renames landed by hwsep-awr, plus qo3's two denylist drops
# (.gitignore, scripts/pack.py) that this denylist already encodes — member
# count and modes of every retained path unchanged (see the review receipt in
# the integration lane's workdir, not in the package). Re-approval remains a
# review act: compare `--list-members` byte-for-byte against the previous ZIP
# before touching this line.
#
# Composed candidate head: 718 members, re-derived on the
# exact tree. Delta vs base 679/6cabbd50: 8 renames (tests/test_notice_* ->
# tests/notice/), 2 denylist drops (.gitignore, scripts/pack.py), 7 builder-test
# exclusions (digest ruling), 48 genuine adds (wf_notice.py,
# scripts/liveness_shadow.py, 3 docs, tests/lib/plugin_harness.mjs, 40 .py
# tests, 3 .mjs tests), 4 mode rows (LICENSE and two tests 755->644, wf.py
# 644->755). ZIP 0755 set = 3 (tests/fake, tests/fake-b1, wf.py), index-derived.
# Against 513be8cb: contributor instructions stay in the repository; add
# tests/test_declared_status_pin_w1214.py and tests/test_isolation_readback.py.
# Both run against packaged code. No retained mode changes; 719 members.
# Squash-compose of release/hw30-273 onto main retained main's PR #37 test
# tests/test_wfcommon_contract_pins_batch9.py (with changelog.d/37.md): one
# added source member, no removals or mode changes; 720 members. Reviewed against
# candidate ZIP 77645bbf (719 members): delta is that single test.
# Press/media release: one added source member, docs/press-kit.md; no removals
# or mode changes; 721 members. Assets are repo-only (DENIED_PREFIXES) and are
# not package members. Reviewed against the 720-member v2.7.3 tree: delta is
# that single doc.
# Starter expansion: ten added source members under library/general/; no
# removals or mode changes; 731 members. Reviewed against the 721-member
# v2.7.4 tree: delta is those ten starter JSONs.
# Door-hygiene guard test: one added source member tests/test_door_hygiene_guards_737.py;
# no removals or mode changes; 732 members. Reviewed against the 731-member
# f181.../2.8.0 tree: delta is that single test.
# Load-sensitivity hardening: one added source member tests/test_suite_stress_p4eia.py;
# no removals or mode changes; 733 members. Delta is that single test.
# Sweep-c JSONL iterator pin: one added source member tests/test_wfcommon_contract_pins_batch10.py;
# no removals or mode changes; 734 members. Delta is that single test.
# Optional core patches: three added source members under patches/ (README.md,
# p01-core-turn-report-v1.0.4.patch, p07-gateway-create-policy-v1.0.4.patch);
# the packaging pin test is source-only (reads the repo-only patched-core guide).
# PR #54: the observe_outcome argv guard test is source-only (drives the denied
# tests/observe_outcome_cj2.mjs fixture); no member change.
# 2.8.1 train (PRs #46/#49/#56/#57): four added source members
# tests/test_observation_only_route_orcj9204.py,
# tests/test_suite_skip_tally_y1kgk.py,
# tests/test_event_sink_one_writer_s3ly5.py,
# tests/test_adopt_child_stub_shape.py. No removals or mode changes; 741 members.
# Admission-broker namespace (est-ud1cl): three source members RENAMED only —
# tests/test_admission_door_ilnvx.py -> tests/test_admission_broker_ilnvx.py,
# tests/test_door_red_probe_sy34259.py -> tests/test_admission_broker_red_probe_sy34259.py,
# tests/test_door_stamp_bytes_1t0j.py -> tests/test_admission_broker_stamp_bytes_1t0j.py;
# plus Cited-path advisory (est-oochu): one added source member
# tests/test_cited_path_warnings_oochu.py; no removals or mode changes; 742 members.
# Sweep-c graph.json serializer pin (est-wgur9): one added source member
# tests/test_wfcommon_contract_pins_batch11.py; no removals or mode changes; 743 members.
# Delta is that single test.
# Sweep-c event-class pin (est-y27zd): one added source member tests/test_wfcommon_contract_pins_batch12.py; no removals or mode changes; 747 members. Delta is that single test.
# Tick host-namespace pin (est-orcj9.43): one added source member tests/test_tick_arm_host_namespace_orcj9_43.py; no removals or mode changes; 749 members. Delta is that single test.
# Add the streaming-consolidation node-status regression; 750 members.
# est-sy342.171 (FU-B/FU-C harvest) on main's S3 delta: NINE removals, TWO adds
# (main's S3: tests/test_s3_meter_admission.py and tests/test_s3_write_fence.py),
# zero mode changes — the widened unpacked-root sweep (HERE/PLUGIN bases;
# existence exemptions only where they dominate the read) named these shipped
# tests as reading paths the ZIP omits; each was verified at an unpacked ZIP
# root (test_examples_bundle_ypx 6 FAILs, test_gateway_sigterm_detach_6226 1
# FAIL, test_runner_orphan_666 / test_shelf_drift_husks_dv8q4 /
# test_shelf_isolation_71 / test_skip_ledger_orcj9_18_1 red; the three cj2
# observer tests read the denied tests/observe_outcome_cj2.mjs through the
# corrected parents[1] root). The two golden-fake launch suites
# (params_contract_bwv0h, provenance_contract_126) were harvested too, then
# switched to the SHIPPED tests/fake launcher with identical coverage and
# re-shipped. Merged over main's 752-member S3 set: 752 - 9 + 0 = 743 members
# (the two golden-fake suites stay shipped, as on the branch).
# tests/test_examples_bundle_ypx.py, tests/test_gateway_sigterm_detach_6226.py,
# tests/test_runner_orphan_666.py, tests/test_shelf_drift_husks_dv8q4.py,
# tests/test_shelf_isolation_71.py, tests/test_skip_ledger_orcj9_18_1.py,
# tests/test_amended_roster_race_cj2.py,
# tests/test_fanout_input_generation_cj2.py,
# tests/test_selected_item_ownership_cj2.py.
# est-d2gfl + est-m4ep3 + est-ei6zk + est-nay3w: four added members
# tests/test_quorum_settle_d2gfl.py, tests/test_wait_gate_concurrent_m4ep3.py,
# tests/test_single_call_mode_ei6zk.py, tests/test_child_in_dir_est_nay3w.py;
# est-c91ss: one added member tests/test_exec_node_c91ss.py; no removals
# or mode changes.
# Sweep-c meter-helper pins (est-9gsem): one added source member
# tests/test_wfcommon_contract_pins_batch14.py; no removals or mode changes; 749 members.
# est-6wulk: one added member tests/test_amend_revive_pruned_skips_6wulk.py; no
# removals or mode changes; 750 members.
# est-aszfy: one added member tests/test_deferred_hold_pick_aszfy.py; no
# removals or mode changes.
# est-axg4s: one added member tests/test_review_leftovers_axg4s.py; no removals
# or mode changes.
# Sweep-c advisory/wait/refusal helper pins (est-oe7dy): one added source member
# tests/test_wfcommon_contract_pins_batch15.py; no removals or mode changes; 751 members.
# est-ivag0 live-failed rollup: three added source members
# tests/test_live_failed_predicate_ivag0.py, tests/test_live_failed_run_ui_ivag0.mjs,
# tests/test_live_failed_unchanged_ivag0.mjs; plus two held-run members
# tests/test_live_held_run_ivag0.py, tests/test_live_held_run_ui_ivag0.mjs;
# est-aszfy: one added member tests/test_deferred_hold_pick_aszfy.py;
# merged union with est-s93sn's one added member tests/test_node_id_casefold_s93sn.py;
# est-kcgpe on main: removed the two gc verb test members
# (tests/test_gc_verb_orcj305.py, tests/test_gc_husk_absence_axy.py) with the
# gc verb; no additions or mode changes; 757 members.
# est-h80xw: one added member tests/test_deep_chain_consumer_first_h80xw.py;
# no removals or mode changes; 758 members (recomputed on the merged tree).
# est-5eutp: one added member tests/test_timer_wait_deadline_5eutp.py;
# no removals or mode changes; 759 members (recomputed on the merged tree).
# est-vah8c: one added member tests/test_owner_turn_gate_dial_age_vah8c.py;
# no removals or mode changes; 760 members (recomputed on the merged tree).
# est-kd6xb: one added member tests/test_credential_store_unread.py (credential-store
# read regression) and one added member cred_probe_child.py (killable probe child for
# Hermes's names-only authenticated-provider call); plus three exec-approval members
# (tests/test_exec_approval.py, tests/test_exec_approval_core_contract.py,
# tests/test_exec_approval_runner.py); no removals or mode changes; 765 members
# (recomputed on the merged tree).
# Sweep-c inbox/retry/error/park/session helper pins (est-z6v9d): one added source member
# tests/test_wfcommon_contract_pins_batch16.py; no removals or mode changes; 766 members.
# est-l2ngj: one added member tests/test_wait_checks_concurrent_l2ngj.py (parked
# until_argv check gates poll concurrently); no removals or mode changes; 767 members.
# est-pz7hm: one added source member tests/test_est_pz7hm_stop_cancel_steer.py;
# no removals or mode changes. Merged with main (est-l2ngj): both additive; 768 members.
# est-043wk: one added member tests/test_read_side_043wk.py (read-side: memo, bounded
# cache, delta amend rows, overview + node detail); no removals or mode changes.
# est-043wk part 3: one added member tests/test_large_run_page_043wk.mjs (large-run page:
# overview first, detail on open, folded phases + search, windowed rows, paced refresh,
# old-gateway fallback); no removals or mode changes.
# est-obiqe: one added member tests/test_terminal_handoff_spawn_race_obiqe.py
# (slow door spawn over the terminal-handoff fence emits no duplicate
# run.resumed/run.done); no removals or mode changes.
# est-043wk: one added member tests/test_runner_043wk.py (runner waiting cost: shared
# efp memo + read cache, idle-pass skip, face/inbox stamp caches); no removals or mode
# changes.
# Merged with main (est-043wk read side + est-obiqe + est-043wk runner): all additive; 772 members.
# est-x9utz rework: one added member tests/test_pr_compliance_edited_gate.py
# (behavioral lock on the pr-compliance edited gate: a failed decision is never
# a skip basis); no removals or mode changes. Merged with main (est-043wk part 3):
# both additive; 773 members.
# est-ouq67: one added member tests/test_successor_retire_runner_exit_ouq67.py (pins
# the boot-admission runner_exit outcome guard: missing and mismatched verdicts
# finalize, a matching verdict retires silently); no removals or mode changes.
# Merged with main (est-ouq67 + the main set): all additive; 776 members.
# est-pz7hm: one added member tests/test_est_pz7hm_turn_cancel_parallel.py
# (stop asks every session at once, the cancel works inside a running loop, and
# the watchdog follows turns still running past the bound); no removals or mode
# changes. Merged with main (est-x9utz): both additive; 774 members.
# est-bbb8x: one added member tests/test_wfcommon_contract_pins_batch17.py
# (direct contract pins for command_approval_descriptor + command_approval_hash +
# exec_env_missing_names + approval_row_matches + steer_line_is_addressed); no
# removals or mode changes. Merged with main (est-pz7hm): both additive; 775 members.
# est-pz7hm 19:15Z: one added member tests/test_steer_order_token_followed.py
# (per-spawn steer token in the first order, lookalike quoting, delivered/
# followed status receipt); no removals or mode changes.
# est-043wk: one added member tests/test_shared_fp_memo_043wk.py (shared efp memo per
# read + bound on diamond def_hash calls; dashboard reads never park every slot); no
# removals or mode changes. Merged with main: both additive; 778 members.
# est-pz7hm: one added member tests/test_est_pz7hm_follow_state.py (watchdog follow
# settles finished turns from read-only state.db, writes each outcome at once, skips a
# foreign-profile record, never dials a moved generation); no removals or mode changes.
# est-aice1: one added member tests/test_runner_lock_home_aice1.py (lock loser writes
# nothing/notifies nothing; accepted graph boots under another profile via recorded
# launch home while a tampered graph stays refused; two-home concurrent runners);
# no removals or mode changes. Merged with main (est-zb59m): both additive; 780 members.
# est-zb59m: one added member tests/test_wfcommon_contract_pins_batch18.py (direct
# contract pins for graph_content_sha_bytes + retry_window_generation +
# gate_when_ref_issue + work_outlived_answer + delivered_steer_ids); no removals or
# mode changes.
# 781 members.
# est-ouq67: three added members tests/test_admission_broker_gateway_scope_ouq67.py
# (door outcomes count per gateway home), tests/test_door_verbs_launch_home_ouq67.py
# (cancel/steer/dispatch resolve the run's launch_home) and
# tests/test_broken_graph_single_failed_line_ouq67.py (one WORKFLOW_FAILED line);
# no removals or mode changes.
# 784 members.
# est-g60zt: one added member tests/test_wfcommon_contract_pins_batch19.py (direct
# contract pins for runs_root_overridden + run_launch_home +
# admission_broker_ledger_path + exec_approval_ok + turn_cancel_settle); no
# removals or mode changes.
# est-pwuzo: one added member tests/test_wfcommon_contract_pins_batch20.py (direct
# contract pins for wake_http_endpoint + read_only_profile_errors + held_since +
# sweep_undelivered_steer + session_turn_states); no removals or mode changes.
# est-oi9ho: one added member tests/test_wfcommon_contract_pins_batch21.py (direct
# contract pins for workflow_session_family + revive_prune_skips + census_scan +
# gate_wait_timeout_s + exec_approval_env_names); no removals or mode changes.
# est-a013d: one added member tests/test_wfcommon_contract_pins_batch22.py (direct
# contract pins for env_flag + hermes_root + norm_tags + is_prune_skip +
# latest_stop_event); no removals or mode changes.
# est-4zxjg: one added member tests/test_wfcommon_contract_pins_batch23.py (direct
# contract pins for admission_broker_tail + amend_apply_delta +
# amend_record_ownership_errors + amend_row_graphs + amend_timeline_graphs);
# no removals or mode changes.
# est-t0pxi.22: one added member tests/test_end_command_settings.py (the run-end
# command: settings.end_command starts one command per run end, its claims and
# recovery sweeps); no removals or mode changes.
# est-p6q54: one added member tests/test_wfcommon_contract_pins_batch24.py (direct
# contract pins for end_command_state + end_command_timeout_s + end_command_argv +
# end_command_engine + end_command_claim_path + end_command_claims +
# end_command_claim_is_verdict + end_command_call); no removals or mode changes.
# est-kuzx6: one added member tests/test_wfcommon_contract_pins_batch25.py (direct
# contract pins for require_route_effective + graph_revision_for_snapshot +
# read_held_face + runner_lock_held + fan_replay_roster); no removals or mode
# changes.
# est-tfe47: one added member tests/test_wfcommon_contract_pins_batch26.py (direct
# contract pins for meta_ref_value + save_turn_cancel_follow + end_command_sweep +
# open_seat_waits + live_managed_spawn_targets + steer_states); no removals or
# mode changes.
# 793 members.
APPROVED_MEMBERS_SHA256 = "8162e0556308a49a1fed8561cebe58a1b4f5ae0d93ccdabb05384671024d6751"
# Executable members are TREE state, not a hand list: the ZIP mode is the git
# index mode (the P41 law — core's extract restores modes only when the packed
# mode is +x), and EXECUTABLE_FILES is the required MINIMUM, checked against the
# index so a 644-in-tree/755-in-ZIP drift cannot ship (that drift is how a
# packaged `wf.py`/`tests/fake` could be executable on one artifact and not the
# other). A dist tree with no git index is already refused by membership.
EXECUTABLE_FILES = frozenset({"tests/fake", "tests/fake-b1", "wf.py"})


def _denied(rel: str) -> bool:
    return (rel in DENIED_PATHS or rel.startswith(DENIED_PREFIXES)
            or (rel.startswith("examples/") and rel.endswith(".cards.json")))


# Reason-of-record for the checkout-only tests (hwsep-qo3). DENIED_PATHS stays
# the ONE membership authority; this ledger only carries WHY, and _denied()
# drift (a row here that DENIED_PATHS forgot) refuses the build.
SOURCE_ONLY_TESTS = {
    "tests/test_packaging.py": "builds ZIPs through the checkout-only builder and compares bytes",
    "tests/test_package_source_only_756.py": "derives the exclusion ledger by building a ZIP",
    "tests/test_pack_provenance_w2n05.py": "drives the builder's clean-surface gate end to end",
    "tests/test_pack_provenance_wd1zu.py": "drives the dirty guard and the ZIP-vs-blob leg",
    "tests/test_release_zip_1nkx.py": "rebuilds the release ZIP from the checkout-only builder",
    "tests/test_version_truth_159.py": "pins install.json provenance as the builder writes it",
    "tests/test_post_exit_strip_xwvu9.py": "asserts a runtime module lands in the built ZIP",
    "tests/test_lane_hygiene_shipped_w105.py": "asserts the packed lane preamble against pack.py's source-only roster; the roster does not ship",
    "tests/test_timing_manifest_orphans_kccmn.py": "gates the source-only committed tests/timing.json against the tree and proves timing_observe.py prunes deleted cases; neither the manifest nor the generator ships",
    "tests/test_optional_patches_v104.py": "reads the repo-only docs/patched-core.md guide plus patches/README.md; docs/patched-core.md is not shipped in the package",
    "tests/test_observe_outcome_argv_guard_cj2.py": "drives the source-only tests/observe_outcome_cj2.mjs harness (denied from the ZIP); the harness does not ship",
    # est-sy342.171 FU-A: the diagrams join is compared-only; the membership
    # lookup loads the checkout-only builder, which never travels.
    "tests/test_examples_params_hw-nul.py": "loads the checkout-only scripts/pack.py builder to ask what the ZIP ships (the examples/diagrams join is compared-only)",
    # est-sy342.171 FU-B / FU-C harvest, one true reason per row.
    "tests/test_examples_bundle_ypx.py": "reads examples/basics/operator-atom.json and examples/ops/bead-to-prod.json, both denied from the ZIP; at an unpacked root B1/B2 FAIL (verified rc=1, 6 FAILs)",
    "tests/test_gateway_sigterm_detach_6226.py": "spawns source-only tests/stub_gwsigterm6226_parent.py through a HERE join; at an unpacked root 25 checks, 1 failure (B setup)",
    "tests/test_runner_orphan_666.py": "reads source-only tests/stub_orphan_666_child.py through a HERE join at import; FileNotFoundError at an unpacked root",
    "tests/test_shelf_drift_husks_dv8q4.py": "loads source-only scripts/shelf-census.py through a HERE join (HERE is the repo root); FileNotFoundError at an unpacked root",
    "tests/test_shelf_isolation_71.py": "loads source-only tests/11-golden-solo.py through a HERE join; FileNotFoundError at an unpacked root",
    "tests/test_skip_ledger_orcj9_18_1.py": "executes source-only scripts/skip_ledger_census.py through a PLUGIN join; 8 FAILs at an unpacked root",
    "tests/test_amended_roster_race_cj2.py": "drives the checkout-local denied tests/observe_outcome_cj2.mjs observer through a repo-root join (parents[1]); absent at an unpacked root",
    "tests/test_fanout_input_generation_cj2.py": "drives the checkout-local denied tests/observe_outcome_cj2.mjs observer through a repo-root join (parents[1]); absent at an unpacked root",
    "tests/test_selected_item_ownership_cj2.py": "drives the checkout-local denied tests/observe_outcome_cj2.mjs observer through a repo-root join (parents[1]); absent at an unpacked root",
}


def _check_source_only_ledger() -> None:
    stray = sorted(rel for rel in SOURCE_ONLY_TESTS if not _denied(rel))
    if stray:
        raise RuntimeError("source-only test rows are not denied (ledger drift): "
                           + ", ".join(stray))


def _candidate_paths(root: Path) -> list[str]:
    try:
        index = subprocess.check_output(["git", "ls-files", "-z"], cwd=root,
                                        stderr=subprocess.PIPE, timeout=15)
    except (OSError, subprocess.SubprocessError) as exc:
        raise RuntimeError("pack membership requires a usable Git checkout") from exc
    return sorted({name for name in os.fsdecode(index).split("\0") if name and not _denied(name)})


def _member_digest(paths: list[str]) -> str:
    return hashlib.sha256(b"\0".join(map(os.fsencode, paths))).hexdigest()


def _executable_members(root: Path = ROOT) -> set[str]:
    """ZIP executable set = the git index's 100755 rows (tree truth).

    EXECUTABLE_FILES is a required minimum: a member this repo names as
    executable but whose index mode is 644 is drift between the shipped artifact
    and the checkout, and is refused rather than papered over by the hand list.
    """
    try:
        raw = subprocess.check_output(["git", "ls-files", "-s", "-z"], cwd=root,
                                      stderr=subprocess.PIPE, timeout=15)
    except (OSError, subprocess.SubprocessError) as exc:
        raise RuntimeError("pack exec modes require a usable Git index") from exc
    modes: dict[str, str] = {}
    for row in os.fsdecode(raw).split("\0"):
        if not row:
            continue
        meta, _, rel = row.partition("\t")
        mode = meta.split(" ", 1)[0]
        if rel and not _denied(rel):
            modes[rel] = mode
    drifted = sorted(rel for rel in EXECUTABLE_FILES if modes.get(rel) != "100755")
    if drifted:
        raise RuntimeError(
            "executable members are not 100755 in the Git index: "
            + ", ".join(f"{rel} ({modes.get(rel, 'absent')})" for rel in drifted)
            + " — fix the tree mode (git update-index --chmod=+x) before packing")
    return {rel for rel, mode in modes.items() if mode == "100755"}


def member_paths(root: Path = ROOT) -> list[str]:
    _check_source_only_ledger()
    paths = _candidate_paths(root)
    digest = _member_digest(paths)
    if digest != APPROVED_MEMBERS_SHA256:
        raise RuntimeError(f"refusing unreviewed package membership ({digest}); "
                           "inspect --list-members against the previous ZIP")
    return paths


def _dirty_pack_surface(root: Path) -> list[str] | None:
    # Untracked bytes are not candidates. Check tracked changes without rename
    # folding so a rename out of the surface still shows the deletion.
    try:
        probe = subprocess.run(
            ["git", "status", "--porcelain=v1", "-z", "--no-renames", "-uno"],
            cwd=root, capture_output=True, timeout=10,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    if probe.returncode:
        return None
    return [row[3:] for row in os.fsdecode(probe.stdout).split("\0")
            if row and not _denied(row[3:])]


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
    sources: list[tuple[str, bytes]] = []
    for rel in member_paths():
        path = ROOT / rel
        if path.is_symlink() or not path.is_file():
            raise RuntimeError(f"included path is not a regular file: {rel}")
        try:
            path.resolve().relative_to(ROOT.resolve())
        except ValueError as exc:
            raise RuntimeError(f"included path escapes source root: {rel}") from exc
        sources.append((rel, path.read_bytes()))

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
    executables = _executable_members()
    output = output.expanduser().resolve()
    output.parent.mkdir(parents=True, exist_ok=True)
    temporary = output.with_name(output.name + ".tmp")
    install_bytes = install_provenance(stamped)
    checksums = "".join(
        f"{hashlib.sha256(data).hexdigest()}  {name}\n" for name, data in sources
    ).encode("utf-8")

    try:
        with zipfile.ZipFile(temporary, "w", compression=zipfile.ZIP_DEFLATED,
                             compresslevel=9, strict_timestamps=True) as archive:
            for name, data in sources:
                archive.writestr(
                    _zip_info(f"{PACKAGE_NAME}/{name}", name in executables),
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
                _zip_info(f"{PACKAGE_NAME}/install.json"), install_bytes,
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
    sidecar.write_text(_sidecar_text(output.name, digest, install_bytes), encoding="utf-8")
    return digest, sidecar


def _sidecar_text(name: str, digest: str, install_bytes: bytes) -> str:
    install_digest = hashlib.sha256(install_bytes).hexdigest()
    return f"{digest}  {name}\n{install_digest}  {PACKAGE_NAME}/install.json\n"


def verify_sidecar(archive: Path) -> None:
    sidecar = archive.with_suffix(archive.suffix + ".sha256")
    with zipfile.ZipFile(archive) as zf:
        install_bytes = zf.read(f"{PACKAGE_NAME}/install.json")
    expected = _sidecar_text(archive.name, hashlib.sha256(archive.read_bytes()).hexdigest(), install_bytes)
    if sidecar.read_bytes() != expected.encode("utf-8"):
        raise RuntimeError(f"ZIP or install.json digest differs from {sidecar.name}")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--output", type=Path,
        default=ROOT / "artifacts" / f"{PACKAGE_NAME}.zip",
        help="output ZIP path (default: artifacts/<package>.zip)",
    )
    parser.add_argument("--list-members", action="store_true",
                        help="list proposed source paths, without building or approving them")
    parser.add_argument(
        "--verify", type=Path, metavar="ZIP",
        help="verify an existing archive: every member equals its blob at the "
             "stamped rev (no build; strict even with HERMES_WF_PACK_ALLOW_DIRTY)",
    )
    args = parser.parse_args()
    if args.list_members:
        paths = _candidate_paths(ROOT)
        print(*paths, sep="\n")
        print(f"membership SHA-256: {_member_digest(paths)}", file=sys.stderr)
        return 0
    if args.verify:
        verify_archive(args.verify)
        verify_sidecar(args.verify)
        print(f"verified: {args.verify.expanduser().resolve()}")
        return 0
    digest, sidecar = build(args.output)
    print(f"archive: {args.output.expanduser().resolve()}")
    print(f"sha256: {digest}")
    print(f"sha256 sidecar: {sidecar}")
    print(f"source files: {len(member_paths())}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
