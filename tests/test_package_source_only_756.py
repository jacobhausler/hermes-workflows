"""Release ZIP omits tests whose fixtures only exist in the source checkout."""
from __future__ import annotations

import ast
import importlib.util
import re
import tempfile
import zipfile
from pathlib import Path, PurePosixPath

ROOT = Path(__file__).resolve().parents[1]
SOURCE_ONLY_TESTS = {
    # est-mwm7b.5: drives the source-only timing generator over a loopback
    # fake forge; the script does not exist at an unpacked root.
    "tests/test_timing_observe_forge_mwm7b5.py",
    # est-mwm7b: forge CI contract — source-only .forgejo/ + make_public.py
    "tests/test_forgejo_ci_mwm7b.py",
    "tests/test_diagram_law.py", "tests/test_example_census_fanout.py",
    "tests/test_example_issue_to_pr.py", "tests/test_example_release_lifecycle.py",
    # #704 suite-arrival: same shape as the example-test siblings — loads the
    # source-only publish auditor for its scrub pattern.
    "tests/test_examples.py",
    "tests/test_lane_recover_8edcc9bf.py", "tests/test_example_exchange_run.py",
    # merge-assist queue (est-0izi7): changelog.d pin, source-only scripts/changelog_assemble.py
    "tests/test_changelog_fragments_izi7.py",
    # crew2 wp-a (gauntlet-2 w2N-01/-02/-03): same shape as the izi7 row
    "tests/test_release_identity_crew2a.py",
    # #298 review (R8 sibling sweep): same shape, source-only make_public.py
    "tests/test_scrub_yml_166b.py",
    # #248 r3 rebase onto main's #298: executes source-only make_public.py, reads scripts/scrub-list.txt
    "tests/test_personal_path_scrub_867.py",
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
    "tests/test_session_tray.mjs",
    "tests/test_ship20_tray_order.mjs",
    "tests/test_terminal_partial_w2n08.mjs",
    "tests/test_refusal_render_zmpx8.mjs",
    # est-sy342.152 (PR #974 re-review B1, mirrored pack.py row): the pin
    # reads source-only .github/workflows/ci.yml, which the ZIP does not
    # ship — shipped, it dies FileNotFoundError at an unpacked root.
    "tests/test_ci_shard_rerun_sy342152.py",
}
# A shipped test that loads/executes `<root> / "scripts" / "<file>"` needs that file in the ZIP.
# est-sy342.87: this spelling scan is REPLACED by the guard-aware dependency
# check below (#884 follow-up: the text scan could not tell a checkout-only
# branch behind the .git guard from a real runtime dependency, so #884 had to
# change only the parenthesization of an equivalent Path join to get past it).
# The regex survives ONLY as the fallback for a shipped test that fails to
# parse — an unparseable file gets the conservative spelling scan, never a pass.
SCRIPT_REF = re.compile(r'(?:ROOT|BUILD)\s*/\s*"scripts"\s*/\s*"([^"]+)"|ROOT\s*/\s*"scripts/([^"]+)"')


def _so756_lit(node):
    return node.value if isinstance(node, ast.Constant) and isinstance(node.value, str) else None


def _so756_join_parts(node):
    """Flatten a `ROOT / "scripts" / "<file>"` chain (parens are invisible to
    the AST — the #884 lesson is that they never were an exemption) into
    (root_name, [segments]); None when any segment is computed, which no
    static scan can resolve to one ZIP member."""
    segs = []
    while isinstance(node, ast.BinOp) and isinstance(node.op, ast.Div):
        lit = _so756_lit(node.right)
        if lit is None:
            return None
        segs.append(lit)
        node = node.left
    if isinstance(node, ast.Name) and node.id in ("ROOT", "BUILD") and segs:
        return node.id, list(reversed(segs))
    return None


def _so756_mentions_git(node):
    return any(isinstance(n, ast.Constant) and n.value == ".git" for n in ast.walk(node))


def _so756_is_git_guard(node):
    """The checkout-guard class #884 hit: a `.exists()`/`.is_file()`/`.is_dir()`
    (or os.path.exists/isfile/isdir) call over a path containing a literal
    `.git` segment — `(ROOT / ".git").exists()` and friends."""
    if not isinstance(node, ast.Call) or not isinstance(node.func, ast.Attribute):
        return False
    f = node.func
    if f.attr in ("exists", "is_file", "is_dir"):
        return _so756_mentions_git(f.value)
    if (f.attr in ("exists", "isdir", "isfile")
            and isinstance(f.value, ast.Attribute) and f.value.attr == "path"
            and isinstance(f.value.value, ast.Name) and f.value.value.id == "os"):
        return any(_so756_mentions_git(a) for a in node.args)
    return False


def _so756_requires_git(t):
    """True when `t` can only be truthy where a source checkout is present:
    a git guard, an `and` chain with a guard operand, or an `or` whose every
    operand requires the checkout."""
    if _so756_is_git_guard(t):
        return True
    if isinstance(t, ast.BoolOp):
        if isinstance(t.op, ast.And):
            return any(_so756_requires_git(v) for v in t.values)
        return bool(t.values) and all(_so756_requires_git(v) for v in t.values)
    return False


def _so756_in_subtree(stmts, node):
    return any(node in ast.walk(s) for s in stmts)


def _so756_only_reachable_checked_out(join_node, parents):
    """True when the join is reachable ONLY where a checkout is guaranteed:
    inside a checkout-guarded If body (elif chains answer with the inner If
    that actually guards the branch; an else branch never is), inside the
    short-circuited tail of an `and` whose earlier operand is the guard, or
    inside a git guard call's own arguments. Parens carry no weight here —
    that is the property the acceptance pins."""
    cur = join_node
    while (par := parents.get(cur)) is not None:
        if isinstance(par, ast.If):
            if _so756_in_subtree(par.body, join_node) and _so756_requires_git(par.test):
                return True
        elif isinstance(par, ast.BoolOp) and isinstance(par.op, ast.And):
            for i, v in enumerate(par.values):
                if join_node in ast.walk(v):
                    if any(_so756_requires_git(w) for w in par.values[:i]):
                        return True
                    break
        elif _so756_is_git_guard(par):
            return True
        cur = par
    return False


def script_deps(text):
    """The scripts/ files a test text hard-depends on at runtime, guard-aware:
    a literal ROOT/BUILD join to scripts/<file> is a dependency UNLESS the
    reference sits behind a checkout guard (est-sy342.87). A computed segment
    is not statically resolvable and is not claimed (same reach as the old
    scan, which required a literal right there); an unparseable file falls
    back to the spelling scan — fail-closed on shape, never a silent pass."""
    try:
        tree = ast.parse(text)
    except SyntaxError:
        return sorted({"scripts/" + (m.group(1) or m.group(2)) for m in SCRIPT_REF.finditer(text)})
    parents = {}
    for node in ast.walk(tree):
        for child in ast.iter_child_nodes(node):
            parents[child] = node
    deps = set()
    for node in ast.walk(tree):
        if not (isinstance(node, ast.BinOp) and isinstance(node.op, ast.Div)):
            continue
        par = parents.get(node)
        if isinstance(par, ast.BinOp) and isinstance(par.op, ast.Div) and par.left is node:
            continue                       # fragment of a longer chain: the head sees every segment
        parts = _so756_join_parts(node)
        if parts is None:
            continue
        _, segs = parts
        if segs[0] == "scripts" and len(segs) > 1:
            dep = "scripts/" + "/".join(segs[1:])
        elif segs[0].startswith("scripts/"):
            dep = "/".join(segs)
        else:
            continue
        if not _so756_only_reachable_checked_out(node, parents):
            deps.add(dep)
    return sorted(deps)
# #729 follow-up: the same law for the .mjs half. A shipped tests/*.mjs may not
# import a relative module that is not a ZIP member.
MJS_REL_IMPORT = re.compile(r"""^\s*import\s+(?:[^'"]*from\s+)?['"](\.[^'"]+)['"]""", re.M)
# bd_2026-11-13-jgjv (p2recover R17): the static-import regex is blind to a
# path.join'd readFileSync, dynamic imports and spawned fixtures. Inspect
# literal paths from the test directory into the source fixture trees; do
# not treat paths with computed segments as known dependencies.
MJS_HERE_JOIN = re.compile(r"""join\(\s*here\s*((?:,\s*'[^']*'\s*)*)\)""")
MJS_FIXTURE_ROOTS = ("tests/proof-harness/", "desktop/src/", "tests/fixtures/")


def main():
    if (ROOT / ".git").exists():
        # est-sy342.87 end-to-end, spelled exactly as the old text sweep
        # flagged it: the unparenthesized two-quoted-segment join to a
        # source-only script (make_public.py is source-only per pack.py
        # SOURCE_ONLY_SCRIPTS) inside this checkout guard — the #884 false
        # positive class. The guard-aware sweep below must not call it a
        # dependency, and this read only ever runs in a checkout, where the
        # file exists. A bare Path join touches no disk, so the reference
        # itself is inert; the sweep's view of it is the subject.
        _checkout_only = ROOT / "scripts" / "make_public.py"
        assert _checkout_only.is_file()
        print("PASS guarded join to a source-only script is not a dependency (the #884 class)")
    else:
        print("SKIP guarded join leg: no .git — unpacked-ZIP run, the guard keeps it unreachable")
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
        # Derived sweep: no shipped test may reference an unshipped scripts/
        # file. est-sy342.87: guard-aware dependency resolution (script_deps)
        # replaces the spelling scan — a join behind the checkout guard is not
        # a runtime dependency, and parentheses never change an answer.
        broken = []
        for path in sorted(m for m in members if m.startswith("tests/test_") and m.endswith(".py")):
            text = (ROOT / path).read_text(encoding="utf-8")
            for dep in script_deps(text):
                if dep not in members:
                    broken.append(f"{path} -> {dep}")
        assert not broken, "shipped tests need unshipped scripts:\n  " + "\n  ".join(broken)
        print("PASS no shipped test references an unshipped scripts/ file")
        # est-sy342.87 pins — the row's two cases and the spelling truths the
        # #884 cure must never regress into. Every source below is a STRING:
        # the pins drive the checker directly, so a fixture cannot quietly
        # leave the archive and redden a sibling lane.
        _pin_guarded = 'if (ROOT / ".git").exists():\n    _x = (ROOT / "scripts" / "sy34287_missing.py")\n'
        assert script_deps(_pin_guarded) == [], _pin_guarded
        print("PASS pin: guarded parenthesized join to a missing script passes")
        _pin_unguarded = '_x = (ROOT / "scripts" / "sy34287_missing.py")\n'
        assert script_deps(_pin_unguarded) == ["scripts/sy34287_missing.py"], _pin_unguarded
        print("PASS pin: unguarded reference to a missing script fails even parenthesized")
        # The #884 spelling verbatim: the INNER wrap, `(ROOT / "scripts") /
        # "x"`. SCRIPT_REF cannot match it — the closing paren breaks the
        # `/"scripts"/"x"` run — so these three lines, and not the whole-wrap
        # pin above, are what turns RED if this check is ever reverted to the
        # spelling scan. Parens are invisible to the AST, so none of them may
        # change an answer.
        _pin_inner = '_x = (ROOT / "scripts") / "sy34287_missing.py"\n'
        assert script_deps(_pin_inner) == ["scripts/sy34287_missing.py"], _pin_inner
        print("PASS pin: unguarded inner-wrap join (the #884 spelling) is a dependency")
        _pin_inner_exec = 'exec(((ROOT / "scripts") / "sy34287_missing.py").read_text())\n'
        assert script_deps(_pin_inner_exec) == ["scripts/sy34287_missing.py"], _pin_inner_exec
        print("PASS pin: unguarded inner-wrap join inside exec() is a dependency")
        _pin_inner_build = '_x = (BUILD / "scripts") / "sy34287_missing.py"\n'
        assert script_deps(_pin_inner_build) == ["scripts/sy34287_missing.py"], _pin_inner_build
        print("PASS pin: unguarded inner-wrap join on the BUILD base is a dependency")
        # est-sy342.100 item 5: the twin the set was missing. The guard exemption
        # must follow the guard, not the wrapping: the #884 spelling BEHIND the
        # checkout guard is the exact shape the shipped tests grew (guarded,
        # parenthesized), and it may not count as a dependency. Without this leg
        # the whole-wrap pass and the unguarded inner pass left the guarded INNER
        # join — the shipped spelling — unpinned: a cure that exempted only
        # `ROOT / "scripts" / "x"` behind a guard would have passed every other
        # leg above.
        _pin_guarded_inner = 'if (ROOT / ".git").exists():\n    _x = (ROOT / "scripts") / "sy34287_missing.py"\n'
        assert script_deps(_pin_guarded_inner) == [], _pin_guarded_inner
        print("PASS pin: guarded inner-wrap join (the #884 spelling behind the guard) passes")
        assert (script_deps('_x = ROOT / "scripts" / "sy34287_missing.py"\n')
                == script_deps(_pin_unguarded))
        print("PASS pin: the exemption is the guard, not the parentheses")
        assert script_deps('_x = BUILD / "scripts/sy34287_missing.py"\n') == ["scripts/sy34287_missing.py"]
        print("PASS pin: the joined single-literal spelling still resolves")
        assert script_deps('_x = ROOT / "scripts" / name\n') == []
        print("PASS pin: a computed segment is not claimed as a dependency")
        assert script_deps('# ROOT / "scripts" / "sy34287_comment.py"\npass\n') == []
        print("PASS pin: a spelling inside a comment is not a dependency")
        _pin_else = ('if (ROOT / ".git").exists():\n    pass\nelse:\n'
                     '    _x = (ROOT / "scripts" / "sy34287_missing.py")\n')
        assert script_deps(_pin_else) == ["scripts/sy34287_missing.py"], _pin_else
        print("PASS pin: the else branch of a checkout guard is NOT exempt")
        assert script_deps('if (ROOT / ".git").exists() and '
                           '(ROOT / "scripts" / "sy34287_missing.py").is_file():\n    pass\n') == []
        print("PASS pin: an `and` short-circuited by the guard carries no dependency")
        assert script_deps('if (ROOT / ".git").exists() or '
                           'BUILD / "scripts" / "sy34287_missing.py":\n    pass\n') == ["scripts/sy34287_missing.py"]
        print("PASS pin: an `or` arm can run without the checkout — still a dependency")
        assert script_deps('def broken(:\n    _x = ROOT / "scripts" / "sy34287_unparseable.py"\n') \
            == ["scripts/sy34287_unparseable.py"]
        print("PASS pin: an unparseable shipped test falls back to the spelling scan")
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
        # .mjs test against its own directory; a fixture path that is not a
        # ZIP member is a dead dependency. A symmetric removal of
        # the SOURCE_ONLY row — from this ledger AND pack.py together, which
        # the equality pin cannot see — turns this sweep RED.
        broken_fixtures = []
        for path in sorted(m for m in members if m.startswith("tests/") and m.endswith(".mjs")):
            text = (ROOT / path).read_text(encoding="utf-8")
            for m in MJS_HERE_JOIN.finditer(text):
                base = PurePosixPath(path).parent
                for seg in (s.strip().strip("'") for s in m.group(1).split(",")):
                    if seg in ("", "."):
                        continue
                    base = base.parent if seg == ".." else base / seg
                dep = str(base)
                if dep.startswith(MJS_FIXTURE_ROOTS) and dep not in members:
                    broken_fixtures.append(f"{path} -> {dep}")
        assert not broken_fixtures, \
            "shipped .mjs tests need unshipped fixtures:\n  " + "\n  ".join(broken_fixtures)
        print("PASS no shipped .mjs test needs an unshipped fixture")
        reasons = getattr(pack, "SOURCE_ONLY_TESTS", {})
        assert set(reasons) == SOURCE_ONLY_TESTS, "each exclusion needs an explicit include decision"
        assert all(isinstance(reason, str) and reason.strip() for reason in reasons.values())
        print("PASS each source-only exclusion has a reason")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
