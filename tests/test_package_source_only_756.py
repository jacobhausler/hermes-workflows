"""Release ZIP omits tests whose fixtures only exist in the source checkout."""
from __future__ import annotations

import importlib.util
import re
import tempfile
import zipfile
from pathlib import Path, PurePosixPath

ROOT = Path(__file__).resolve().parents[1]
SOURCE_ONLY_TESTS = {
    "tests/test_diagram_law.py", "tests/test_example_census_fanout.py",
    "tests/test_example_issue_to_pr.py", "tests/test_example_release_lifecycle.py",
    # #704 suite-arrival: same shape as the example-test siblings — loads the
    # source-only publish auditor for its scrub pattern.
    "tests/test_examples.py",
    "tests/test_lane_recover_8edcc9bf.py", "tests/test_example_exchange_run.py",
    # merge-assist queue (est-0izi7): changelog.d pin, source-only scripts/changelog_assemble.py
    "tests/test_changelog_fragments_izi7.py",
    # #298 review (R8 sibling sweep): same shape, source-only lane_recover.py / make_public.py
    "tests/test_lane_recover_legacy_amend_237r4.py", "tests/test_respawn_hardening_723.py",
    "tests/test_crash_no_exit_respawn_718.py", "tests/test_lane_recover_cli_237r3.py",
    "tests/test_plugin_resolution_live_not_old.py", "tests/test_scrub_yml_166b.py",
    # rebased onto main's #235: same shape, executes source-only lane_recover.py
    "tests/test_stuck_node_finalize_733.py",
    # #248 r3 rebase onto main's #298: executes source-only make_public.py, reads scripts/scrub-list.txt
    "tests/test_personal_path_scrub_867.py",
    # est-xwvu9: the post-exit hook is stripped from the shipped build; this test
    # executes the source-only scripts/post_exit_hook.py (kept for our own dist path)
    "tests/test_post_exit_hook.py",
    # issue #104 R10: consent/dissent ledger rows load the source-only admission_ledger.py
    "tests/test_admission_ledger_rows_104.py",
    # #477 (est-xl5n5): same shape — executes source-only make_public.py + gate_lint.py
    "tests/test_gate_lint_477.py",
    # est-iypbd (#580) suite-arrival: both scrub pins execute the source-only
    # make_public.py — same shape as test_scrub_yml_166b / test_personal_path_scrub_867.
    "tests/test_scrub_nul_readme_580.py", "tests/test_scrub_surface_1w0hoy.py",
    # hw-0y7 (PR #672): same shape — runs the source-only estate census script
    "tests/test_shelf_census_husk_hw0y7.py",
    # bd_2026-11-13-l62: same shape — executes the source-only proof driver
    # (moved to tests/proof-harness/capture.mjs by bd_2026-11-13-iqf slice A)
    "tests/test_ui2_proof_driver.mjs",
    # bd_2026-11-13-iqf (slice A): executes the source-only driver AND reads
    # the committed capture sets under tests/proof-harness/captured/.
    "tests/test_proof_harness_repro.mjs",
    # #729 (W8 packaged-test blocker): the bench-env isolation spec imports
    # the source-only driver — it must stay source-only like its siblings.
    "tests/test_proof_bench_env.mjs",
    "tests/test_proof_harness_first_dial_order.mjs",
    "tests/test_proof_harness_runs_ledger_join.mjs",
    "tests/test_proof_harness_runs_paging.mjs",
    "tests/test_proof_harness_startup_path.mjs",
    # bd_2026-11-13-4fy (wave-B review BLOCKER): the retention spec imports
    # the source-only driver (and its CLI leg executes it) — the equality
    # pin refuses a one-sided edit; the packaged run died
    # ERR_MODULE_NOT_FOUND on capture.mjs before this row.
    "tests/test_bench_retention_4fy.mjs",
    # s20-native first-dial/paging port (mirrored pack.py rows; equality pin):
    # each imports/executes the source-only proof driver and the source-only
    # proof-harness fixtures.
    "tests/test_proof_harness_first_dial_order.mjs",
    "tests/test_proof_harness_runs_ledger_join.mjs",
    "tests/test_proof_harness_runs_paging.mjs",
    "tests/test_proof_harness_startup_path.mjs",
    # s20-compose: W8 leg stages via the source-only coverage fixture (mirrored pack.py row)
    "tests/test_census_pages_full_yjp.py",
    # bd_2026-11-13-jgjv (p2recover R17, mirrored pack.py row): the driver read
    # is a path.join'd readFileSync + await import(pathToFileURL(...)), which
    # MJS_REL_IMPORT cannot see — the proof-harness read pin below re-derives
    # the dead dependency from the ACTUAL archive, so a symmetric removal of
    # this row (here AND pack.py) turns RED instead of re-shipping the ENOENT.
    "tests/test_motion_record_binding.mjs",
}
# A shipped test that loads/executes `<root> / "scripts" / "<file>"` needs that file in the ZIP.
SCRIPT_REF = re.compile(r'(?:ROOT|BUILD)\s*/\s*"scripts"\s*/\s*"([^"]+)"|ROOT\s*/\s*"scripts/([^"]+)"')
# #729 follow-up: the same law for the .mjs half. A shipped tests/*.mjs may not
# import a relative module that is not a ZIP member.
MJS_REL_IMPORT = re.compile(r"""^\s*import\s+(?:[^'"]*from\s+)?['"](\.[^'"]+)['"]""", re.M)
# bd_2026-11-13-jgjv (p2recover R17): the static-import regex is blind to a
# path.join'd readFileSync / await import(pathToFileURL(...)) of a source-only
# file — exactly how the shipped record-binding spec died ENOENT on
# tests/proof-harness/capture.mjs. Pin the established source-only subtree:
# every string-literal `join(here, ...)` chain (any receiver) in a shipped
# .mjs test resolves against the test's own directory; a resolution landing
# under tests/proof-harness/ that is not a ZIP member is a dead read.
# Joins containing a variable segment do not match (conservative, like
# SCRIPT_REF); other trees' dynamic deps (desktop/src mirrors, python-spawned
# fixtures) stay outside this pin.
MJS_HERE_JOIN = re.compile(r"""join\(\s*here\s*((?:,\s*'[^']*'\s*)*)\)""")


def main():
    spec = importlib.util.spec_from_file_location("pack_756", ROOT / "scripts/pack.py")
    assert spec is not None and spec.loader is not None
    pack = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(pack)
    with tempfile.TemporaryDirectory(prefix="pack-756-") as tmp:
        archive = Path(tmp) / "release.zip"
        pack.build(archive)
        with zipfile.ZipFile(archive) as z:
            prefix = pack.PACKAGE_NAME + "/"
            members = {name.removeprefix(prefix) for name in z.namelist()}
        for path in sorted(SOURCE_ONLY_TESTS):
            assert path not in members, f"source-only test shipped without its inputs: {path}"
            print("PASS source-only test excluded:", path)
        for path in ("tests/test_packaging.py", "tests/test_package_source_only_756.py",):
            assert path in members, f"package regression gate omitted: {path}"
            print("PASS package gate still ships:", path)
        # Derived sweep: no shipped test may reference an unshipped scripts/ file.
        broken = []
        for path in sorted(m for m in members if m.startswith("tests/test_") and m.endswith(".py")):
            text = (ROOT / path).read_text(encoding="utf-8")
            for m in SCRIPT_REF.finditer(text):
                dep = "scripts/" + (m.group(1) or m.group(2))
                if dep not in members:
                    broken.append(f"{path} -> {dep}")
        assert not broken, "shipped tests need unshipped scripts:\n  " + "\n  ".join(broken)
        print("PASS no shipped test references an unshipped scripts/ file")
        # Derived sweep (#729 follow-up): the same closure law for the .mjs half.
        # A symmetric removal of an exclusion mapping (from pack.py AND this
        # file's set) re-ships the test vacuously green against the sets alone;
        # this sweep re-derives the dead-import from the ACTUAL archive, so a
        # removed mapping turns RED even when both ledgers lose it together.
        broken_mjs = []
        for path in sorted(m for m in members if m.startswith("tests/") and m.endswith(".mjs")):
            text = (ROOT / path).read_text(encoding="utf-8")
            for m in MJS_REL_IMPORT.finditer(text):
                dep = (PurePosixPath(path).parent / m.group(1)).as_posix()
                if dep not in members:
                    broken_mjs.append(f"{path} -> {dep}")
        assert not broken_mjs, "shipped .mjs tests import unshipped modules:\n  " + "\n  ".join(broken_mjs)
        print("PASS no shipped .mjs test imports an unshipped module")
        # bd_2026-11-13-jgjv (p2recover R17): the dynamic half of the same law.
        # Resolve every string-literal `join(here, ...)` chain in a shipped
        # .mjs test against its own directory; a resolution under the
        # source-only tests/proof-harness/ tree that is not a ZIP member is a
        # dead read (the record-binding ENOENT shape). A symmetric removal of
        # the SOURCE_ONLY row — from this ledger AND pack.py together, which
        # the equality pin cannot see — turns this sweep RED.
        broken_harness = []
        for path in sorted(m for m in members if m.startswith("tests/") and m.endswith(".mjs")):
            text = (ROOT / path).read_text(encoding="utf-8")
            for m in MJS_HERE_JOIN.finditer(text):
                base = PurePosixPath(path).parent
                for seg in (s.strip().strip("'") for s in m.group(1).split(",")):
                    if seg in ("", "."):
                        continue
                    base = base.parent if seg == ".." else base / seg
                dep = str(base)
                if dep.startswith("tests/proof-harness/") and dep not in members:
                    broken_harness.append(f"{path} -> {dep}")
        assert not broken_harness, \
            "shipped .mjs tests read source-only proof-harness paths:\n  " + "\n  ".join(broken_harness)
        print("PASS no shipped .mjs test reads an unshipped tests/proof-harness/ path")
        reasons = getattr(pack, "SOURCE_ONLY_TESTS", {})
        assert set(reasons) == SOURCE_ONLY_TESTS, "each exclusion needs an explicit include decision"
        assert all(isinstance(reason, str) and reason.strip() for reason in reasons.values())
        print("PASS each source-only exclusion has a reason")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
