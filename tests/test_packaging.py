"""Packaging-specific reproducibility, manifest, and import-isolation checks."""
from __future__ import annotations

import ast
import hashlib
import importlib.util
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import types
import zipfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
VERSION = re.search(r"^version:\s*([\d.]+)", (ROOT / "plugin.yaml").read_text(), re.M).group(1)


def check(label: str, condition: bool) -> None:
    if not condition:
        raise AssertionError(label)
    print("PASS", label)


def main() -> None:
    manifest = json.loads((ROOT / "dashboard/manifest.json").read_text(encoding="utf-8"))
    check("dashboard backend keeps its API and hidden tab with a loadable web entry",
          manifest.get("api") == "plugin_api.py" and manifest.get("tab", {}).get("hidden") is True
          and manifest.get("name") == "hermes-workflows" and manifest.get("version") == VERSION
          and manifest.get("entry") == "index.js" and (ROOT / "dashboard/index.js").is_file())

    collision = types.ModuleType("wfcommon")
    sys.modules["wfcommon"] = collision
    api_path = ROOT / "dashboard/plugin_api.py"
    before_path = list(sys.path)
    spec = importlib.util.spec_from_file_location("packaging_dashboard_probe", api_path)
    if spec is None or spec.loader is None:
        raise AssertionError("dashboard plugin API cannot be loaded")
    api = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(api)
    scoped = api._workflow_common()
    check("dashboard resolves its sibling wfcommon under a private module name",
          Path(scoped.__file__).resolve() == (ROOT / "wfcommon.py").resolve()
          and scoped is not collision and sys.modules["wfcommon"] is collision
          and list(sys.path) == before_path)
    sys.modules.pop("wfcommon", None)

    with tempfile.TemporaryDirectory(prefix=".tmp-package-", dir=HERE) as temp_dir:
        temp = Path(temp_dir)
        first = temp / "first.zip"
        second = temp / "second.zip"
        # Determinism's named build inputs (est-opuob reconcile F3): the tree,
        # the date pins, and the REPORTED ORIGIN — pack.py's sidecar reads the
        # packing clone's origin unless pinned, so the byte-identity claim only
        # holds for a fixed origin. Pin the seam; two clones of one commit with
        # different remotes stay honestly outside this guarantee.
        pack_env = {**os.environ, "HERMES_WF_PACK_REPO": "octo/fake-workflows"}
        for target in (first, second):
            result = subprocess.run(
                [sys.executable, str(ROOT / "scripts/pack.py"), "--output", str(target)],
                cwd=ROOT, capture_output=True, text=True, env=pack_env,
            )
            if result.returncode != 0:
                detail = f"pack.py exit {result.returncode}:\n{result.stdout}\n{result.stderr}"
                if "refusing to pack: the tree is not clean on the pack surface" in detail:
                    # est-sop6z: a lane following "run targeted suites" hits the
                    # pack provenance gate before its first commit. Print the
                    # refusal as a named FAIL check with the fix, not a bare
                    # traceback the lane cannot action.
                    print("FAIL dirty-tree pack refusal (w2N-05): the tracked pack surface differs "
                          "from HEAD — commit or revert those paths before running test_packaging.py, "
                          "or set HERMES_WF_PACK_ALLOW_DIRTY=1 only to build a deliberately dirty "
                          "surface (the stamp is then asserted, not derived)")
                    print(detail)
                    raise SystemExit(1)
                raise AssertionError(detail)
        first_bytes, second_bytes = first.read_bytes(), second.read_bytes()
        check("identical source trees produce byte-identical archives", first_bytes == second_bytes)
        # Two-row sidecar, two verification stages (INSTALL.md's block):
        # row 1 is the ZIP and resolves pre-extract; row 2 is the generated
        # install.json, which cannot exist until after extraction. Pinning the
        # order is what makes the documented pre-extract check truthful.
        sidecar_rows = first.with_suffix(".zip.sha256").read_text(encoding="utf-8").splitlines()
        check("sidecar pins the archive bytes (row 1, pre-extract)",
              len(sidecar_rows) == 2
              and sidecar_rows[0] == f"{hashlib.sha256(first_bytes).hexdigest()}  first.zip")
        check("sidecar row 2 is the install.json digest at its archive-relative path",
              len(sidecar_rows) == 2 and sidecar_rows[1].startswith(
                  hashlib.sha256(zipfile.ZipFile(first).read(
                      f"hermes-workflows-{VERSION}/install.json")).hexdigest())
              and sidecar_rows[1].endswith(f"  hermes-workflows-{VERSION}/install.json"))
        check("pre-extract a full sidecar check is expected to fail (row 2 is not on disk)",
              not (temp / f"hermes-workflows-{VERSION}/install.json").exists())

        with zipfile.ZipFile(first) as archive:
            members = set(archive.namelist())
            root = f"hermes-workflows-{VERSION}/"
            check("archive includes runtime, docs, skill, examples, tests, and checksum manifest",
                  all(root + rel in members for rel in (
                      "plugin.yaml", "__init__.py", "wf.py", "wfcommon.py", "wake_native.py",
                      "tests/test_wake_native_identity.py", "tests/test_wake_native_admission.py",
                      "dashboard/manifest.json", "dashboard/index.js", "dashboard/plugin_api.py", "desktop/plugin.js",
                      "README.md", "INSTALL.md", "SKILL.md", "examples/README.md", "examples/basics/smoke.json",
                      "examples/basics/approve-publish.json", "examples/review/blind-council.workflow.json",
                      "examples/basics/branch-on-verdict.json",
                      "examples/build/triage-route.workflow.json",
                      "examples/review/portable-review.workflow.json",
                      "examples/ops/incident-response.json",
                      "examples/release/gated-publish.workflow.json",
                      "examples/release/machine-watch.workflow.json",
                      "examples/basics/exchange-run.workflow.json",
                      "examples/build/quorum-probe.workflow.json",
                      "examples/build/census-fanout.workflow.json", "examples/review/escalation-ladder.workflow.json", "examples/build/bulk-transform.workflow.json", "examples/build/admission-lap.workflow.json",
                      "examples/release/release-lifecycle.workflow.json", "examples/release/issue-to-pr.workflow.json", "examples/release/submit-pr.workflow.json", "references/portable.md",
                      "tests/test_fanout_ui.mjs", "tests/test_card_frontend_contract.mjs",
                      "tests/fixtures/mac-source.txt", "tests/test_inline_header.mjs",
                      "tests/fixtures/fanout-live-24.mjs",
                      "references/grammar.md", "references/operations.md",
                      # est-k75i: the upstream-shaped tool-result-card proposal doc is
                      # part of the shipped surface — desktop contributors read it from
                      # the package. Mandatory new-file pack-surface gate: an unshipped
                      # doc is invisible to every install.
                      "docs/card-toolresult-hook.md", "docs/orphan-held.md", "docs/registered-jobs.md", "orphan_watch.py", "SHA256SUMS")))
            check("fake child retains executable mode in ZIP",
                  (archive.getinfo(root + "tests/fake").external_attr >> 16) & 0o111 == 0o111)
            # P41: the tick entrypoint's exec bit is packaging state — a ZIP
            # member packed 0644 lands 0644 on every install/update (core's
            # extract restores modes only when the packed mode is +x).
            check("tick entrypoint retains executable mode in ZIP",
                  (archive.getinfo(root + "wf.py").external_attr >> 16) & 0o111 == 0o111)
            # est-4vnq finding 4 (pack-list omission, made explicit — pack_choice=INCLUDED):
            # scripts/pr_tag_audit.py was outside INCLUDE_FILES/INCLUDE_PATTERNS while
            # tests/test_pr_tag_audit.py (shipped via the tests/test_*.py glob) executes
            # it, and test_packaging stayed green (observed red-proof on base f83e5d0:
            # pack.collect_sources() scripts members == ['scripts/graph_check.py',
            # 'scripts/pack.py', 'scripts/suite.py'] — helper absent, ALL PASS).
            # The helper SHIPS because its shipped test subprocess-executes it from the
            # package root; the four checks below are the mechanical contract.
            packed_scripts = {m[len(root):] for m in members if m.startswith(root + "scripts/")}
            check("audit helper ships: scripts/pr_tag_audit.py is in the ZIP (explicit include decision)",
                  "scripts/pr_tag_audit.py" in packed_scripts)
            check("pack-list contract: ZIP scripts/ set equals the exact declared packed set",
                  packed_scripts == {"scripts/pr_tag_audit.py", "scripts/suite.py",
                                      # est-zee7e: the pin-delta re-pin gate ships
                                      # because its shipped test exec-loads it from
                                      # the package root (est-4vnq finding-4 shape).
                                      "scripts/pin_delta_check.py",
                                      # est-5p7x: the diagram-law generators — shipped
                                      # because tests/test_diagram_law.py executes both
                                      # from the package root (same rationale as the
                                      # pr_tag_audit include above).
                                      "scripts/diagram_readme.py",
                                      "scripts/graph_diagram.py",
                                      # est-2ek.1.866 (PR #323): tests/test_self_review_422_1866.py
                                      # exec-modules this at import — packs per the
                                      # est-4vnq finding-4 rationale in pack.py.
                                      "scripts/pr_formal_review.py", "scripts/drift_check.py",
                                      # est-7ncu0: the persisted-argv residency checker ships
                                      # beside its test (same finding-4 rationale).
                                      "scripts/argv_residency.py",
                                      # est-h0huv: tests/test_wofify.py subprocess-executes
                                      # this CLI end to end — the est-4vnq finding-4
                                      # rationale again; the tool ships beside its test.
                                      "scripts/wofify.py",
                                      # est-clrlx (PR #547): the release merge gate ships
                                      # beside its shipped test (est-4vnq finding-4 law).
                                      "scripts/release_merge_gate.py",
                                      # T15 / w1-14: the read-only liveness-shadow census
                                      # ships beside the read model it measures (the same
                                      # finding-4 rule; wfcommon.liveness_shadow is the law).
                                      "scripts/liveness_shadow.py"})
            # wf165d: the no-silent-middle half only has a premise in a REPO
            # checkout — the source-only scripts (make_public.py,
            # lane_recover.py) never travel inside the ZIP, so from the
            # unpacked root the equality is unsatisfiable by construction
            # (the committee's repro: exit 1 at the unpacked root while CI
            # is green). Premise is .git, NOT the source-only files
            # themselves: an adversary who deletes make_public.py +
            # lane_recover.py and smuggles a silent-middle script must not
            # flip the check into a silent skip — inside a git clone it still
            # runs and REDs. The ZIP-side equality above stays unconditional
            # and still bites a smuggled extra script INTO the package.
            if (ROOT / ".git").exists():
                # Test-side ledger, cross-checked against pack.py's reason-of-record
                # below: neither list can move alone without going RED (the shape
                # tests/test_package_source_only_756.py already pins for
                # SOURCE_ONLY_TESTS; est-0izi7 cert finding 1 asks for the same
                # for scripts).
                test_side_source_only = {"make_public.py", "lane_recover.py",
  # est-d2eyc (PR #467, SH-07): estate shelf census — scans the shelf library,
  # run-dir roots, and seat profiles; source-only, declared in pack.py
  # DENIED_PATHS.
  "shelf-census.py",
  # ci-P1 (NEXTGEN-CI (e)): estate-ci observe instruments (timing/registry/
  # md-input census + preflight observer); source-only, declared in pack.py
  # DENIED_PATHS.
  "timing_observe.py", "registry_observe.py", "md_inputs_observe.py",
  "ci_preflight_observe.py",
  # #477 (est-xl5n5): the gate lint is the refuse seam of source-only
  # make_public.py; declared source-only in pack.py's DENIED_PATHS.
  "gate_lint.py",
  "admission_ledger.py",
  # est-0izi7 (PR #531): the changelog.d fragment assembler is release-commit
  # tooling over the checkout's changelog.d/ — declared source-only in pack.py
  # DENIED_PATHS.
  "changelog_assemble.py",
  # est-fj629 (gauntlet-1 line 9): the census scan-latency bench regenerates
  # docs/measurements/census-scan-latency.json — measurement tooling, declared
  # source-only in pack.py's DENIED_PATHS.
  "bench_census_latency.py",
  # est-orcj9.18.1 (PR #927): the skip-ledger blast-radius census audits the
  # shelf library, run-dir roots, and repo examples — estate vocabulary,
  # declared source-only in pack.py DENIED_PATHS.
  "skip_ledger_census.py",
  # hwsep-qo3: the builder runs from the checkout, never from the ZIP — a
  # shipped pack.py would let an installed seat rebuild a different archive.
  "pack.py"}
                check("pack-list contract: every repo scripts/*.py is packed or declared source-only (no silent middle)",
                      {p.name for p in (ROOT / "scripts").glob("*.py")} ==
                      {Path(s).name for s in packed_scripts} | test_side_source_only)
                ledger_spec = importlib.util.spec_from_file_location(
                    "pack_ledger_probe", ROOT / "scripts/pack.py")
                assert ledger_spec is not None and ledger_spec.loader is not None
                pack_ledger = importlib.util.module_from_spec(ledger_spec)
                ledger_spec.loader.exec_module(pack_ledger)
                # The ledger moved from an include table to index-minus-denylist
                # (hwsep-qo3): the cross-check follows — the test-side set must
                # equal the scripts/*.py rows the denylist actually denies, and
                # every one of them must really be refused by _denied().
                denied_scripts = {Path(n).name for n in pack_ledger.DENIED_PATHS
                                  if n.startswith("scripts/") and n.endswith(".py")}
                check("ledger cross-check: the test-side source-only set equals pack.py's denied scripts",
                      test_side_source_only == denied_scripts)
                check("ledger cross-check: every source-only script is denied by pack.py's own predicate",
                      all(pack_ledger._denied(f"scripts/{name}")
                          for name in sorted(test_side_source_only)))
                check("the builder itself never ships (scripts/pack.py is denied)",
                      root + "scripts/pack.py" not in members
                      and pack_ledger._denied("scripts/pack.py"))
                check("every builder-driving test is source-only with a reason (hwsep-qo3)",
                      all(n in pack_ledger.DENIED_PATHS
                          for n in pack_ledger.SOURCE_ONLY_TESTS)
                      and all(root + n not in members for n in pack_ledger.SOURCE_ONLY_TESTS)
                      and all(pack_ledger.SOURCE_ONLY_TESTS[n].strip()
                              for n in pack_ledger.SOURCE_ONLY_TESTS))
                # The rename law is about the EIGHT extracted files: each is
                # nested once and no flat twin survives. New flat notice tests
                # (sibling/alias pins) are not renames and are allowed.
                _nested = {m.rsplit("/", 1)[-1] for m in members
                           if m.startswith(root + "tests/notice/test_notice_")}
                _flat = {m.rsplit("/", 1)[-1] for m in members
                         if m.startswith(root + "tests/test_notice_")}
                check("renamed notice tests are reachable at their new path (hwsep-awr), old flat names gone",
                      len(_nested) == 8 and not (_nested & _flat))
            else:
                print("SKIP pack-list repo-side half: no .git — running from an "
                      "unpacked ZIP/archive, where the premise does not exist")
            check("the test that executes the audit helper ships beside it",
                  root + "tests/test_pr_tag_audit.py" in members)
            unsafe = ("/.git/", "/home", "/workflows/", "/state.db", "/runner.log",
                      "/pre-lanes", "/home1/", "/.tmp-")
            check("archive excludes generated homes, owner-local examples, state, backups, logs, and Git metadata",
                  not any(part.endswith("/.git") or any(token in part for token in unsafe)
                          for part in members)
                  and {m[len(root):] for m in members if m.startswith(root + "examples/")}
                      == {"examples/README.md", "examples/basics/smoke.json", "examples/basics/approve-publish.json",
                          "examples/review/blind-council.workflow.json",
                          "examples/basics/branch-on-verdict.json",
                          "examples/build/triage-route.workflow.json",
                          "examples/ops/incident-response.json",
                          "examples/review/portable-review.workflow.json",
                          "examples/release/gated-publish.workflow.json",
                          "examples/release/machine-watch.workflow.json",
                          "examples/build/quorum-probe.workflow.json",
                          "examples/build/census-fanout.workflow.json", "examples/review/escalation-ladder.workflow.json", "examples/build/bulk-transform.workflow.json",
                          "examples/build/admission-lap.workflow.json",
                          "examples/release/release-lifecycle.workflow.json", "examples/release/issue-to-pr.workflow.json",
                          "examples/release/submit-pr.workflow.json",
                          "examples/basics/exchange-run.workflow.json"})
            # #566 debt (est-hf4wq): wf.py imports park_watch.py at runtime
            # (_park_watch_mod) — absent from the ZIP the parked-hold watchdog is a
            # silent no-op on every packaged install (est-4vnq finding-4 pack law).
            check("park_watch.py ships in the ZIP (wf.py imports it at runtime)",
                  root + "park_watch.py" in members)
            # est-4vnq finding-4, mechanical form (35f): every check above is a
            # hand-added line encoding one PAST incident, so the next omitted
            # spec-load ships silently until a shipped test dies on it — the
            # node_telemetry.py/runner_watchdog.py shape at 13cd52f8. Rule:
            # shipped RUNTIME code (ZIP root-level modules plus the dashboard
            # API) may name a ``X.py`` sibling by path literal only when that
            # member travels in the ZIP; spec-loads are invisible to the
            # import-closure probe below. Derived from the ZIP's own bytes —
            # a second module list could drift, so none is added (no parallel
            # package registry). Whole-string literal match: prose and
            # docstrings never fullmatch, so only load targets count.
            runtime_gaps: list[str] = []
            for rel in sorted(m[len(root):] for m in members
                              if re.fullmatch(r"(?:dashboard/)?[^/]+\.py", m[len(root):])):
                mod_tree = ast.parse(archive.read(root + rel).decode("utf-8"), filename=rel)
                for node in ast.walk(mod_tree):
                    if (isinstance(node, ast.Constant) and isinstance(node.value, str)
                            and re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*\.py", node.value)
                            and root + node.value not in members):
                        runtime_gaps.append(f"{rel} -> {node.value}")
            for gap in sorted(set(runtime_gaps)):
                print("RUNTIME-PACK GAP:", gap)
            check("shipped runtime modules spec-load only shipped siblings (every .py path literal in root/dashboard modules is a ZIP member; derived from ZIP bytes, no parallel registry)",
                  not runtime_gaps)
            # est-fi21a (#538 peer miss): the glob never matched conftest.py, so the
            # ZIP shipped a pytest-capable suite WITHOUT the est-z2heo sandbox floor —
            # pytest at an unpacked root re-exposed the operator-state-write incident
            # class. Membership proven here; the binding proof (floor + ScriptItem
            # subprocesses at an unpacked root) rides the acceptance run.
            check("tests/conftest.py ships in the ZIP (the sandbox floor binds at an unpacked root)",
                  root + "tests/conftest.py" in members)
            checksum_text = archive.read(root + "SHA256SUMS").decode("utf-8")
            rows = [line.split("  ", 1) for line in checksum_text.splitlines()]
            check("AGENTS.md stays in the repository, out of the ZIP and its source ledger",
                  (ROOT / "AGENTS.md").is_file() and root + "AGENTS.md" not in members
                  and all(row[-1] != "AGENTS.md" for row in rows))
            check("SHA256SUMS verifies every pinned source entry",
                  bool(rows) and all(len(row) == 2 and root + row[1] in members
                                     and hashlib.sha256(archive.read(root + row[1])).hexdigest() == row[0]
                                     for row in rows))
            manifest = archive.read(root + "plugin.yaml").lower()
            check("public manifest declares license, homepage and requires_hermes",
                  b"license: mit" in manifest and b"homepage: https://github.com/" in manifest
                  and b"requires_hermes:" in manifest)

        # #105 discharge: membership-by-glob passed while the shipped test_*.py died
        # ModuleNotFoundError on wf_test_isolation — assert the import CLOSURE from the
        # unpacked package root instead of just listing names.
        with tempfile.TemporaryDirectory(prefix=".tmp-unpack-") as unpack_dir:
            unpacked = Path(unpack_dir)
            with zipfile.ZipFile(first) as archive:
                archive.extractall(unpacked)
            pkg = unpacked / root.rstrip("/")
            doc_gate = [sys.executable, "tests/test_docs_surface_drift.py"]
            result = subprocess.run(doc_gate, cwd=pkg, capture_output=True, text=True, timeout=30)
            check("the shipped doc gate passes on the extracted ZIP without Git or the packer",
                  result.returncode == 0 and "PASS 8 " in result.stdout
                  and "unresolved=0 " in result.stdout)
            # Leave a target on disk but not in SHA256SUMS. The existing gate
            # must reject a new local link to it, not switch to a directory scan.
            (pkg / "AGENTS.md").touch()
            with (pkg / "README.md").open("a", encoding="utf-8") as readme:
                readme.write("\n[Unshipped contributor guide](AGENTS.md)\n")
            result = subprocess.run(doc_gate, cwd=pkg, capture_output=True, text=True, timeout=30)
            check("check 8 rejects a link to a denied doc even when it exists on disk",
                  result.returncode == 1 and "FAIL 8 " in result.stdout
                  and "link AGENTS.md" in result.stdout)
            core_allowlist = {"hermes_constants", "fastapi"}  # supplied by the pinned /opt/hermes env
            missing: dict[str, list[str]] = {}
            for test_file in sorted(pkg.glob("tests/test_*.py")):
                tree = ast.parse(test_file.read_text(encoding="utf-8"), filename=str(test_file))
                names: set[str] = set()
                for node in tree.body:  # top-level imports only: the shipped-entry contract
                    if isinstance(node, ast.Import):
                        names.update(alias.name.split(".")[0] for alias in node.names)
                    elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
                        names.add(node.module.split(".")[0])
                # Resolution mirrors the shipped-entry reality: running tests/test_X.py puts
                # tests/ (script dir) on sys.path; root and dashboard/ ride along as the
                # tests themselves insert them. A top-level import that resolves in NONE of
                # these is the #105 dead-package shape.
                probe = (
                    "import importlib.util, json, sys\n"
                    "root = sys.argv[1]\n"
                    "for p in (root, root + '/tests', root + '/dashboard'):\n"
                    "    sys.path.insert(0, p)\n"
                    "mods = json.loads(sys.argv[2])\n"
                    "bad = []\n"
                    "for m in mods:\n"
                    "    try:\n"
                    "        importlib.import_module(m)\n"
                    "    except Exception as exc:\n"
                    "        bad.append(f'{m}: {type(exc).__name__}: {exc}')\n"
                    "print('MISSING:' + json.dumps(bad))\n"
                )
                candidates = sorted(
                    n for n in names
                    if n not in sys.stdlib_module_names and n not in core_allowlist
                    and n != test_file.stem
                )
                env = {k: v for k, v in os.environ.items()
                       if k not in {"WF_RUNS_ROOT", "HERMES_HOME"}}
                env.setdefault("PYTHONPATH", "/opt/hermes")
                result = subprocess.run(
                    [sys.executable, "-c", probe, str(pkg), json.dumps(candidates)],
                    capture_output=True, text=True, env=env,
                )
                line = [l for l in result.stdout.splitlines() if l.startswith("MISSING:")]
                bad = json.loads(line[-1][len("MISSING:"):]) if line else [result.stderr[-200:]]
                for failure in bad:
                    missing.setdefault(test_file.name, []).append(failure)
            check("every shipped tests/test_*.py import-closure resolves from the unpacked package root",
                  not missing and repr(missing) == "{}")

    # --- est-sy342.76 (PR #847 follow-ups F2/F3): the publish loop reads each
    # listed file ONCE (sniff off the same bytes, no re-open) and an unreadable
    # listed file is skipped exactly like a binary — the docstring law is now
    # TRUE end to end. Red on origin/main: scripts/make_public.py:150 ran
    # `raw = p.read_bytes()` before the sniff, so the fixture's dangling
    # symlink below died with a FileNotFoundError traceback. The smaller
    # alternative (drop the sentence) is what #847 reviewed; the double read
    # was the other half of this row's title, so the loop took the one-read
    # shape and keeps the documented behavior with a pin instead.
    # Repo-side premise only: make_public.py is source-only (pack.py
    # DENIED_PATHS), so an unpacked-ZIP run has no script to execute —
    # same SKIP posture as the pack-list leg.
    if (ROOT / ".git").exists():
        def publish_fixture(files: dict[str, bytes]) -> tuple[int, str, set[str] | None]:
            """Minimal git repo holding `files`, run make_public into a fresh
            target; return (exit code, stdout+stderr, exported rel-path set or
            None on refusal). Fixture transport cloned from
            tests/test_scrub_nul_readme_580.py's run_export (same guard
            self-containment: the fixture carries its own scrub-list + guards,
            so repo guard line numbers never leak into a fixture verdict)."""
            fixture_root = Path(tempfile.mkdtemp(prefix=".tmp-publish-", dir=HERE))
            try:
                src, dst = fixture_root / "src", fixture_root / "dst"
                src.mkdir()
                for cfg in (["git", "init", "-q"],
                            ["git", "config", "user.email", "t@t"],
                            ["git", "config", "user.name", "t"]):
                    subprocess.run(cfg, cwd=src, check=True)
                (src / "README.md").write_bytes(b"# fixture\n")
                (src / "scripts").mkdir()
                (src / "scripts" / "scrub-list.txt").write_text("zzfixture-probe-9x7\n")
                (src / "scripts" / ".scrub-guards").write_text("scripts/scrub-list.txt\n")
                for rel, payload in files.items():
                    target = src / rel
                    target.parent.mkdir(exist_ok=True)
                    target.write_bytes(payload)
                os.symlink("missing-target", src / "dangling.sh")  # unreadable: rc follows -> ENOENT
                subprocess.run(["git", "add", "-A"], cwd=src, check=True)
                subprocess.run(["git", "commit", "-qm", "fixture"], cwd=src, check=True)
                # The parenthesized (ROOT / "scripts") / "<file>" join form
                # WAS load-bearing: the SCRIPT_REF spelling sweep in
                # tests/test_package_source_only_756.py read the
                # unparenthesized two-quoted-segment form of a scripts/ path
                # in a SHIPPED test as an unshipped hard dependency (text
                # based, comments included) — so #884 re-parenthesized this
                # equivalent join to get past it. est-sy342.87 replaced that
                # sweep with a guard-aware AST dependency check: this join
                # sits behind the .git guard above, so it answers
                # checkout-only — not a runtime dependency — whichever way
                # the parentheses fall. The spelling stays as the #884 cure's
                # fossil; bare names remain the shipped-test idiom for
                # source-only scripts (see test_side_source_only).
                proc = subprocess.run([sys.executable, str((ROOT / "scripts") / "make_public.py"),
                                       str(dst), "--repo", str(src)],
                                      capture_output=True, text=True)
                exported = None
                if proc.returncode == 0 and dst.exists():
                    exported = {str(f.relative_to(dst)) for f in dst.rglob("*")
                                if f.is_file() and ".git" not in f.parts}
                return proc.returncode, proc.stdout + proc.stderr, exported
            finally:
                shutil.rmtree(fixture_root, ignore_errors=True)

        rc, out, exported = publish_fixture({"helper.sh": b"# clean helper\n"})
        check("est-sy342.76: an unreadable listed file is SKIPPED like a binary — export survives, no OSError traceback",
              rc == 0 and exported is not None
              and "dangling.sh" not in exported and "helper.sh" in exported
              and "Traceback" not in out and "0 scrub hits" in out,
              )
        stray = subprocess.run(["git", "ls-files", "--", ".ci-job-2754082.sh", ".diag7.sh"],
                               cwd=ROOT, capture_output=True, text=True).stdout.split()
        check("est-sy342.76: neither stray scratch script rides the tracked tree make_public publishes"
              + ("" if not stray else f" (still tracked: {stray})"), not stray)
    else:
        print("SKIP make_public publish legs: no .git — running from an unpacked "
              "ZIP/archive, where the source-only exporter is absent")

    print("ALL PASS")


if __name__ == "__main__":
    main()
