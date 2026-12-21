"""Release ZIP omits tests whose fixtures only exist in the source checkout."""
from __future__ import annotations

import ast
import importlib.util
import os
import re
import subprocess
import tempfile
import zipfile
from pathlib import Path, PurePosixPath

ROOT = Path(__file__).resolve().parents[1]
SOURCE_ONLY_TESTS = {
    # est-kccmn: gates the source-only tests/timing.json orphan rows and
    # proves the source-only timing_observe.py prunes deleted cases.
    "tests/test_timing_manifest_orphans_kccmn.py",
    # 2.8.1 optional patches: reads the repo-only docs/patched-core.md guide;
    # docs/patched-core.md is not shipped in the ZIP.
    "tests/test_optional_patches_v104.py",
    # PR #54: drives the source-only tests/observe_outcome_cj2.mjs harness.
    "tests/test_observe_outcome_argv_guard_cj2.py",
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
    # w1-05 (T13): asserts the packed lane preamble against pack.py's
    # source-only roster; the builder and its roster never travel.
    "tests/test_lane_hygiene_shipped_w105.py",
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
    # ── FU-6 class guard (est-sy342.157) ─────────────────────────────────────
    # The eighteen below are the harvest of widening the sweep from scripts/
    # joins to EVERY repo-relative path (the leg under
    # `no shipped test reads a tracked repo path the ZIP omits`): each reads a
    # TRACKED path the ZIP does not ship, unguarded and not its own scratch, so
    # shipped it is the B1 shape again — hosted gates green, crash at an
    # unpacked root. The row that proves the class: d2169724's tree reddens on
    # `tests/test_ci_shard_rerun_sy342152.py -> .github/workflows/ci.yml`
    # (the receipt's run). Each reason names the read it came from.
    "tests/test_docs_lint.py",
    "tests/test_examples_hw_gft.py",
    "tests/test_mechanic_admission_gate_104.py",
    "tests/test_agent_experience_p01.py",
    "tests/test_golden_seat_no_inherited_identity_862.py",
    "tests/test_bead_close_claim_13z1.py",
    "tests/test_budget_fanout_gates_ps8i9.py",
    "tests/test_skip_pass_bead_close_ikeon.py",
    "tests/test_include_after_h2pna.py",
    "tests/test_convoy_splice_ij0.py",
    "tests/test_quorum_flip_replay_eh1.py",
    # examples/diagrams is a compared-only join (FU-A, est-sy342.171): the
    # real read is the checkout-only scripts/pack.py membership lookup.
    "tests/test_examples_params_hw-nul.py",
    "tests/test_orphan_adopt_790c6ad.py",
    "tests/test_11_integration_claim.py",
    "tests/test_11_integration_crash_resume.py",
    "tests/test_11_integration_golden.py",
    "tests/test_11_integration_lane_supervisor.py",
    "tests/test_11_integration_team.py",
    "tests/test_harness_probe_and_park_races.py",
    # ── FU-B / FU-C harvest (est-sy342.171) ─────────────────────────────────
    # The widened sweep (names bound to Path(__file__) parent chains resolve
    # to repo bases; a read must be DOMINATED by its own existence test)
    # turned up eight; two (params_contract_bwv0h, provenance_contract_126)
    # were then switched to the SHIPPED tests/fake launcher and stay shipped.
    # The remaining six reference a tracked path the ZIP omits and go red (or
    # silently child-less) at an unpacked root without it.
    "tests/test_examples_bundle_ypx.py",          # examples/basics/operator-atom.json + examples/ops/bead-to-prod.json
    "tests/test_gateway_sigterm_detach_6226.py",  # tests/stub_gwsigterm6226_parent.py (HERE base)
    "tests/test_runner_orphan_666.py",            # tests/stub_orphan_666_child.py (HERE base, read at import)
    "tests/test_shelf_drift_husks_dv8q4.py",      # scripts/shelf-census.py (HERE = repo root)
    "tests/test_shelf_isolation_71.py",           # tests/11-golden-solo.py (HERE base)
    "tests/test_skip_ledger_orcj9_18_1.py",       # scripts/skip_ledger_census.py (PLUGIN base)
    # review FU-B: parents[1] is the repo root, so these read the denied
    # observer tests/observe_outcome_cj2.mjs.
    "tests/test_amended_roster_race_cj2.py",
    "tests/test_fanout_input_generation_cj2.py",
    "tests/test_selected_item_ownership_cj2.py",
    # hwsep-qo3 (integration): the builder is checkout-only — these seven drive
    # scripts/pack.py (build/verify/provenance/seam pins) and cannot run from an
    # unpacked root. Excluded like the source-only families above; the reasons
    # ride pack.py's SOURCE_ONLY_TESTS ledger.
    "tests/test_packaging.py",
    "tests/test_package_source_only_756.py",
    "tests/test_pack_provenance_w2n05.py",
    "tests/test_pack_provenance_wd1zu.py",
    "tests/test_release_zip_1nkx.py",
    "tests/test_version_truth_159.py",
    "tests/test_post_exit_strip_xwvu9.py",
    # est-11zco: executes the source-only scripts/registry_observe.py census
    # against the checkout-only tests/registry.json ledger.
    "tests/test_registry_fresh_11zco.py",
}
# A shipped test that loads/executes `<root> / "scripts" / "<file>"` needs that file in the ZIP.
# est-sy342.87: this spelling scan is REPLACED by the guard-aware dependency
# check below (#884 follow-up: the text scan could not tell a checkout-only
# branch behind the .git guard from a real runtime dependency, so #884 had to
# change only the parenthesization of an equivalent Path join to get past it).
# The regex survives ONLY as the fallback for a shipped test that fails to
# parse — an unparseable file gets the conservative spelling scan, never a pass.
SCRIPT_REF = re.compile(r'(?:ROOT|BUILD)\s*/\s*"scripts"\s*/\s*"([^"]+)"|ROOT\s*/\s*"scripts/([^"]+)"')

# FU-6 (est-sy342.157): the resolution below is no longer scripts/-scoped.
# The names a test may root a repo-relative join at. ROOT/BUILD are the
# suite's historical root aliases; FU-B (est-sy342.171) resolves EVERY name
# bound to `Path(__file__)…parent(s)` (and `.parent`/`.parents[n]` chains) to
# its repo-relative base too, so a `HERE`-rooted ("tests") or `PLUGIN`-rooted
# (tests' parent → repo root) join is followed like a ROOT join.
REPO_BASES = ("ROOT", "BUILD")
# A path the test itself CREATES or WIPES is not a packaging dependency:
# shipped or not, the test never needs the checkout's copy. Creation =
# write/mkdir/touch/unlink/rmtree/makedirs (and the DESTINATION of a
# copy/copytree/symlink/rename — their SOURCE is a real read and stays a
# dependency).
# Tolerance (FU-C, est-sy342.171): an existence test (`exists()`/`is_file()`/
# `is_dir()`) is NOT a file-wide exemption. A read of the path is exempt only
# when it is DOMINATED by the existence test — inside that test's `if` body
# (or an `and` chain carrying it) or after a same-block `if not <test>:
# return/raise/exit` early exit. The fold-safe changelog shape (`if
# frag.exists(): frag.read_text()`) is the dominator pinned below. Known
# limit, stated so the next reader does not "fix" it by accident: where the
# existence test IS the assertion (`check(ATOM.is_file())`) with no read, the
# leg claims nothing and the test reports FAIL at an unpacked root instead of
# crashing — a portability defect of a different class than B1.
SO756_SELF_METHODS = {"mkdir", "touch", "write_text", "write_bytes", "unlink", "rmdir"}
SO756_SELF_ARG0 = {"os.makedirs", "os.mkdir", "os.remove", "os.rmdir",
                   "shutil.rmtree"}
SO756_SELF_ARG1 = {"shutil.copy", "shutil.copy2", "shutil.copyfile",
                   "shutil.copytree", "os.symlink", "os.link", "os.replace",
                   "os.rename"}
SO756_EXIST_METHODS = {"exists", "is_file", "is_dir"}
SO756_EXIST_ARG0 = {"os.path.exists", "os.path.isfile", "os.path.isdir"}


def _so756_lit(node):
    return node.value if isinstance(node, ast.Constant) and isinstance(node.value, str) else None


def _so756_dotted(node):
    """`os.path.exists` -> "os.path.exists"; a non-dotted expression -> None."""
    parts = []
    while isinstance(node, ast.Attribute):
        parts.append(node.attr)
        node = node.value
    if isinstance(node, ast.Name):
        parts.append(node.id)
        return ".".join(reversed(parts))
    return None


def _so756_unwrap_str(node):
    """`str(ROOT / "x" / "y")` -> the join: the suite stores paths as strings
    (`BD_PY = str(ROOT / "tests" / "fake_….py")`) and the managed-path rule has
    to follow the path, not the wrapper."""
    if (isinstance(node, ast.Call) and isinstance(node.func, ast.Name)
            and node.func.id == "str" and len(node.args) == 1):
        return node.args[0]
    return node


def _so756_unwrap_path(node):
    """Peel value-preserving wrappers (`str(x)`, `x.resolve()`) off a path
    expression, so base detection and use classification follow the value."""
    while True:
        if (isinstance(node, ast.Call) and isinstance(node.func, ast.Name)
                and node.func.id == "str" and len(node.args) == 1):
            node = node.args[0]
            continue
        if (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
                and node.func.attr == "resolve" and not node.args):
            node = node.func.value
            continue
        return node


def _so756_base_prefix(node, bases):
    """The repo-relative directory a base expression denotes, or None.

    FU-B (est-sy342.171): `Path(__file__)…parent(s)` (and `.parent` chains and
    `.parents[n]` ladders) is a repo base like ROOT — a test module lives at
    `tests/<name>`, so `.parent` is `tests` and `.parents[1]`/`.parent.parent`
    is the repo root. `HERE = Path(__file__).resolve().parent` → "tests";
    `PLUGIN = HERE.parent` → "" (a chain off a previously named base)."""
    ups = 0
    node = _so756_unwrap_path(node)
    while True:
        if isinstance(node, ast.Attribute) and node.attr == "parent":
            ups += 1
            node = _so756_unwrap_path(node.value)
            continue
        if (isinstance(node, ast.Subscript) and isinstance(node.value, ast.Attribute)
                and node.value.attr == "parents" and isinstance(node.slice, ast.Constant)
                and isinstance(node.slice.value, int) and node.slice.value >= 0):
            # parents[n] climbs n+1 levels from the module file (parents[0] is
            # its directory, tests/; parents[1] the repo root; parents[2] is
            # outside the repo and resolves to no base) — review FU-B fix.
            ups += node.slice.value + 1
            node = _so756_unwrap_path(node.value.value)
            continue
        break
    anchored = (isinstance(node, ast.Call) and isinstance(node.func, ast.Name)
                and node.func.id == "Path" and len(node.args) == 1
                and isinstance(node.args[0], ast.Name) and node.args[0].id == "__file__")
    if anchored:
        if ups == 1:
            return "tests"
        if ups == 2:
            return ""
        return None
    if isinstance(node, ast.Name) and node.id in bases:
        prefix = bases[node.id]
        if prefix == "tests":
            return "tests" if ups == 0 else ("" if ups == 1 else None)
        return "" if ups == 0 else None
    return None


def _so756_bases(tree):
    """{name: repo-relative dir prefix} for every module- or function-level
    name bound to a `Path(__file__)` parent chain (resolved to a fixpoint so
    `PLUGIN = HERE.parent` sees `HERE`). ROOT/BUILD stay the historical root
    aliases the pins pin."""
    bases = {name: "" for name in REPO_BASES}
    assigns = [n for n in ast.walk(tree)
               if isinstance(n, ast.Assign) and len(n.targets) == 1
               and isinstance(n.targets[0], ast.Name)]
    changed = True
    while changed:
        changed = False
        for node in assigns:
            nm = node.targets[0].id
            if nm in bases:
                continue
            prefix = _so756_base_prefix(node.value, bases)
            if prefix is not None:
                bases[nm] = prefix
                changed = True
    return bases


def _so756_join_parts(node, bases):
    """Flatten a `ROOT / "scripts" / "<file>"` chain (parens are invisible to
    the AST — the #884 lesson is that they never were an exemption) into
    (base_name, [repo-relative segments]); None when any segment is computed,
    which no static scan can resolve to one ZIP member. A base carrying a dir
    prefix (HERE → "tests") contributes that prefix to the segments."""
    segs = []
    node = _so756_unwrap_str(node)
    while isinstance(node, ast.BinOp) and isinstance(node.op, ast.Div):
        lit = _so756_lit(node.right)
        if lit is None:
            return None
        segs.append(lit)
        node = node.left
    node = _so756_unwrap_str(node)
    if isinstance(node, ast.Name) and node.id in bases and segs:
        prefix = bases[node.id]
        return node.id, ([prefix] if prefix else []) + list(reversed(segs))
    return None


def _so756_dep_of(node, name_deps, bases):
    """The repo-relative path an expression denotes: a literal join, or a name
    bound to one. The path must carry a directory (`scripts/pack.py`,
    `.github/workflows/ci.yml`) — a bare base-relative name (`ROOT / "wf.py"`)
    is a file the ZIP either holds or does not, and the flat top level is not a
    class the guard was asked to police (FU-D, est-sy342.171: stated limit)."""
    parts = _so756_join_parts(node, bases)
    if parts is not None and "/" in "/".join(parts[1]):
        return "/".join(parts[1])
    if isinstance(node, ast.Name) and node.id in name_deps:
        return name_deps[node.id]
    return None


def _so756_bindings(tree, bases):
    """{name: repo-relative dep} for `NAME = <base> / …` assignments (>=2
    segments). A name rebound to a second, different join is ambiguous and is
    dropped: the managed-path rule may only exempt a path it can name."""
    deps, ambiguous = {}, set()
    for node in ast.walk(tree):
        if not (isinstance(node, ast.Assign) and len(node.targets) == 1
                and isinstance(node.targets[0], ast.Name)):
            continue
        parts = _so756_join_parts(node.value, bases)
        if parts is None or "/" not in "/".join(parts[1]):
            continue
        nm = node.targets[0].id
        dep = "/".join(parts[1])
        if nm in deps and deps[nm] != dep:
            ambiguous.add(nm)
        deps[nm] = dep
    for nm in ambiguous:
        deps.pop(nm, None)
    return deps


def _so756_self_managed(tree, name_deps, bases):
    """Paths the test CREATES or WIPES — its own scratch, so never a packaging
    dependency. Existence tests are NOT here (FU-C): they tolerate a read only
    under dominance, judged at each read site."""
    managed = set()
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        f = node.func
        if isinstance(f, ast.Attribute) and f.attr in SO756_SELF_METHODS:
            dep = _so756_dep_of(f.value, name_deps, bases)
            if dep:
                managed.add(dep)
            continue
        name = _so756_dotted(f)
        if name == "open" and node.args:
            dep = _so756_dep_of(node.args[0], name_deps, bases)
            mode = _so756_lit(node.args[1]) if len(node.args) > 1 else None
            if dep and (mode is None or any(c in mode for c in "wax+")):
                managed.add(dep)
            continue
        if name in SO756_SELF_ARG0 and node.args:
            dep = _so756_dep_of(node.args[0], name_deps, bases)
        elif name in SO756_SELF_ARG1 and len(node.args) > 1:
            dep = _so756_dep_of(node.args[1], name_deps, bases)
        else:
            continue
        if dep:
            managed.add(dep)
    return managed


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


def _so756_exist_dep(expr, name_deps, bases):
    """The repo dep an existence-test EXPRESSION (`P.exists()`, os.path.isfile(P))
    tests, or None."""
    if not isinstance(expr, ast.Call):
        return None
    f = expr.func
    if isinstance(f, ast.Attribute) and f.attr in SO756_EXIST_METHODS:
        return _so756_dep_of(f.value, name_deps, bases)
    if _so756_dotted(f) in SO756_EXIST_ARG0 and expr.args:
        return _so756_dep_of(expr.args[0], name_deps, bases)
    return None


def _so756_covers(guard_dep, dep):
    """True when an existence test on `guard_dep` establishes the FILE about to
    be read: only the exact same path. A directory-ancestor test (`.forgejo`
    is_dir) says nothing about a missing child file — the review's guarded
    existing-ancestor probe — so it does not exempt the child read."""
    return bool(guard_dep) and guard_dep == dep


def _so756_tolerated(test, dep, name_deps, bases):
    """True when `test` being true guarantees `dep` exists: the existence test
    itself (or one covering its directory) or an `and` chain carrying it (an
    `or` arm guarantees nothing — the other operand can run without the path)."""
    if _so756_covers(_so756_exist_dep(test, name_deps, bases), dep):
        return True
    if isinstance(test, ast.BoolOp) and isinstance(test.op, ast.And):
        return any(_so756_tolerated(v, dep, name_deps, bases) for v in test.values)
    return False


def _so756_use_kind(node, parents):
    """Classify the use a path expression sits in: 'test' (the path of an
    exists()/is_file()/is_dir() call, or an os.path.* twin), 'compare' (a
    ==/!=/in/not-in operand or a `.parents` membership test, through
    str()/resolve(); also a pure resolve() whose result is discarded, e.g. a
    bare `(ROOT/.../p).resolve()` expression statement — non-reading without
    exempting any later read of the path), else 'read'."""
    cur = node
    saw_resolve = False
    while True:
        par = parents.get(cur)
        if par is None:
            return "read"
        if isinstance(par, ast.Compare) and (cur is par.left or cur in par.comparators):
            return "compare"
        if (isinstance(par, ast.Attribute) and par.value is cur
                and (par.attr in SO756_EXIST_METHODS or par.attr in ("parent", "parents"))):
            cur = par
            continue
        if (isinstance(par, ast.Attribute) and par.value is cur and par.attr == "resolve"):
            saw_resolve = True
            cur = par
            continue
        if isinstance(par, ast.Call) and par.func is cur and not par.args:
            if isinstance(cur, ast.Attribute) and cur.attr in SO756_EXIST_METHODS:
                return "test"                   # P.exists() / P.is_file() / P.is_dir()
            if isinstance(cur, ast.Attribute) and cur.attr == "resolve":
                saw_resolve = True
                cur = par
                continue
            return "read"
        if isinstance(par, ast.Call) and par.args and (cur is par.args[0] or cur in par.args):
            if _so756_dotted(par.func) in SO756_EXIST_ARG0:
                return "test"                   # os.path.exists(P)
            if isinstance(par.func, ast.Name) and par.func.id == "str":
                cur = par
                continue
        if isinstance(par, ast.Expr) and cur is par.value and saw_resolve:
            return "compare"                    # discarded pure resolve(): non-reading
        return "read"


def _so756_binding_target(node, parents):
    """The name a join flows into through value-preserving wrappers
    (`P = (join).resolve()`, `P = str(join)`), or None."""
    cur = node
    while (par := parents.get(cur)) is not None:
        if (isinstance(par, ast.Assign) and len(par.targets) == 1
                and isinstance(par.targets[0], ast.Name) and par.value is cur):
            return par.targets[0].id
        if (isinstance(par, ast.Attribute) and par.value is cur and par.attr == "resolve"):
            cur = par
            continue
        if (isinstance(par, ast.Call) and par.func is cur and not par.args
                and isinstance(cur, ast.Attribute) and cur.attr == "resolve"):
            cur = par
            continue
        if (isinstance(par, ast.Call) and isinstance(par.func, ast.Name)
                and par.func.id == "str" and len(par.args) == 1 and par.args[0] is cur):
            cur = par
            continue
        return None
    return None


def _so756_terminates(stmts):
    for st in stmts:
        if isinstance(st, (ast.Return, ast.Raise)):
            return True
        if isinstance(st, ast.Expr) and isinstance(st.value, ast.Call):
            if _so756_dotted(st.value.func) in ("sys.exit", "exit", "os._exit"):
                return True
    return False


def _so756_absent_exits(test, dep, name_deps, bases):
    return (isinstance(test, ast.UnaryOp) and isinstance(test.op, ast.Not)
            and _so756_covers(_so756_exist_dep(test.operand, name_deps, bases), dep))


def _so756_dominated(node, dep, parents, name_deps, bases):
    """FU-C: True when the read at `node` runs only where `dep` is known to
    exist — inside the body of an `if` whose test is the existence test on
    `dep` (or an `and` chain carrying it), the truthy arm of a conditional
    expression (`X.read_text() if X.is_file() else …`), or after a same-block
    `if not <existence test>: return/raise/exit` early exit. An else-branch
    carries no guarantee. A bare existence test elsewhere exempts nothing."""
    cur = node
    while (par := parents.get(cur)) is not None:
        if isinstance(par, ast.If) and _so756_tolerated(par.test, dep, name_deps, bases):
            if _so756_in_subtree(par.body, node):
                return True
        if (isinstance(par, ast.IfExp) and node in ast.walk(par.body)
                and _so756_tolerated(par.test, dep, name_deps, bases)):
            return True
        for attr in ("body", "orelse", "finalbody"):
            body = getattr(par, attr, None)
            if not isinstance(body, list) or not body or not _so756_in_subtree(body, node):
                continue
            for idx, st in enumerate(body):
                if node in ast.walk(st):
                    for prev in body[:idx]:
                        if (isinstance(prev, ast.If)
                                and _so756_absent_exits(prev.test, dep, name_deps, bases)
                                and _so756_terminates(prev.body)):
                            return True
                    break
        cur = par
    return False


def repo_deps(text):
    """Every repo-relative path a test text hard-depends on at runtime,
    guard-aware (est-sy342.87 for the scripts/ half, est-sy342.157 FU-6 for
    the rest, est-sy342.171 FU-A/B/C for reach and exemptions): a literal
    join of >=2 segments rooted at ROOT/BUILD or at ANY name bound to a
    `Path(__file__)` parent chain (HERE, PLUGIN, …) is a dependency UNLESS
      * the reference sits behind a checkout guard (the #884 class);
      * the test owns the path itself (creates or wipes it — the tests/home-*/
        sandbox class);
      * the path is only compared, resolve()d or used as a `parents`
        membership test, never read (FU-A — the hw-nul diagrams join);
      * the read is dominated by its own existence test — inside that `if`
        body, or after a `if not <test>: return` early exit (FU-C); a bare
        existence test exempts nothing.
    A computed segment is not statically resolvable and is not claimed (same
    reach as the old scan, which required a literal right there); an
    unparseable file falls back to the scripts/ spelling scan — fail-closed on
    shape, never a silent pass. Paths are repo-relative POSIX
    (`scripts/pack.py`, `.github/workflows/ci.yml`). Single-segment top-level
    paths (`ROOT / "CONTRIBUTING.md"`) stay out of scope by design (FU-D: the
    ZIP omits `.ci-verdict`, `.gitattributes`, `CONTRIBUTING.md` and
    `SECURITY.md`; no shipped test's read of one is claimed)."""
    try:
        tree = ast.parse(text)
    except SyntaxError:
        return sorted({"scripts/" + (m.group(1) or m.group(2)) for m in SCRIPT_REF.finditer(text)})
    bases = _so756_bases(tree)
    parents = {}
    for node in ast.walk(tree):
        for child in ast.iter_child_nodes(node):
            parents[child] = node
    name_deps = _so756_bindings(tree, bases)
    managed = _so756_self_managed(tree, name_deps, bases)
    loads = {}
    for node in ast.walk(tree):
        if isinstance(node, ast.Name) and isinstance(node.ctx, ast.Load):
            loads.setdefault(node.id, []).append(node)
    deps = set()
    for node in ast.walk(tree):
        if not (isinstance(node, ast.BinOp) and isinstance(node.op, ast.Div)):
            continue
        par = parents.get(node)
        if isinstance(par, ast.BinOp) and isinstance(par.op, ast.Div) and par.left is node:
            continue                       # fragment of a longer chain: the head sees every segment
        parts = _so756_join_parts(node, bases)
        if parts is None or "/" not in "/".join(parts[1]):
            continue
        dep = "/".join(parts[1])
        if dep in managed:
            continue
        if _so756_only_reachable_checked_out(node, parents):
            continue
        target = _so756_binding_target(node, parents)
        if target is not None:
            # FU-A/FU-C: a name-bound join is judged at the USES of the name.
            # Only-compared or only-existence-tested uses claim nothing; a
            # read use claims the path unless checkout-guarded or dominated.
            # A name never used at all keeps the fail-closed old answer (the
            # unguarded-reference pin is a bare assignment).
            uses = loads.get(target, [])
            if not uses:
                deps.add(dep)
                continue
            claimed = False
            for use in uses:
                if _so756_use_kind(use, parents) != "read":
                    continue
                if _so756_only_reachable_checked_out(use, parents):
                    continue
                if _so756_dominated(use, dep, parents, name_deps, bases):
                    continue
                claimed = True
                break
            if claimed:
                deps.add(dep)
            continue
        if _so756_use_kind(node, parents) != "read":
            continue
        if _so756_only_reachable_checked_out(node, parents):
            continue
        if _so756_dominated(node, dep, parents, name_deps, bases):
            continue
        deps.add(dep)
    return sorted(deps)


def script_deps(text):
    """The est-sy342.87 view of repo_deps: only the scripts/ half, which is the
    answer the #884 pins assert. Kept as a named lens so the guard-aware rules
    for the two classes stay one implementation."""
    return [d for d in repo_deps(text) if d.startswith("scripts/")]
# #729 follow-up: the same law for the .mjs half. A shipped tests/*.mjs may not
# import a relative module that is not a ZIP member.
MJS_REL_IMPORT = re.compile(r"""^\s*import\s+(?:[^'"]*from\s+)?['"](\.[^'"]+)['"]""", re.M)
# bd_2026-11-13-jgjv (p2recover R17): the static-import regex is blind to a
# path.join'd readFileSync, dynamic imports and spawned fixtures. Inspect
# literal paths from the test directory into the source fixture trees; do
# not treat paths with computed segments as known dependencies.
MJS_HERE_JOIN = re.compile(r"""join\(\s*here\s*((?:,\s*'[^']*'\s*)*)\)""")
MJS_FIXTURE_ROOTS = ("tests/proof-harness/", "desktop/src/", "tests/fixtures/")


def ancestors(paths):
    """Every directory above each path, as repo-relative POSIX (`scripts` for
    `scripts/pack.py`). A directory dependency (`docs/runtime`) is satisfied
    when the archive holds anything under it."""
    out = set()
    for p in paths:
        parts = PurePosixPath(p).parts
        for i in range(1, len(parts)):
            out.add("/".join(parts[:i]))
    return out


def tracked_paths():
    """The checkout's tracked path set, ancestors included, or None when git
    cannot answer (no repository, git absent, locked index). A path the repo
    does not track cannot be a packaging omission — it is the test's own
    runtime scratch (the `tests/home-*/` sandbox class, gitignored by the
    suite's own hygiene rule), so the leg that asks cannot run outside a
    checkout and says so instead of guessing."""
    try:
        probe = subprocess.run(["git", "-C", str(ROOT), "ls-files", "-z"],
                               capture_output=True, text=True, timeout=20)
    except (OSError, subprocess.SubprocessError):
        return None
    if probe.returncode != 0:
        return None
    names = {name for name in probe.stdout.split("\0") if name}
    return names | ancestors(names)


def unshipped_repo_deps(members, source_of, tracked):
    """The FU-6 class guard, as a function so a pin can drive it over a
    synthetic archive: `[(test, dep)]` for every shipped tests/test_*.py that
    reads a TRACKED repo path the ZIP omits — the B1 shape, whatever the top
    level is (.github/, .forgejo/, docs/, tools/, receipts/, changelog.d/, the
    tests/ fixtures). `source_of(path)` returns a shipped test's text; a
    directory dep is satisfied when any member lies under it. `tracked=None`
    means the question cannot be asked (no git) and the caller skips the leg."""
    if tracked is None:
        return None
    shipped_dirs = ancestors(members)
    flags = []
    for path in sorted(m for m in members if m.startswith("tests/test_") and m.endswith(".py")):
        for dep in repo_deps(source_of(path)):
            if dep in members or dep in shipped_dirs or dep not in tracked:
                continue
            flags.append((path, dep))
    return flags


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
        for path in ("tests/test_packaging.py", "tests/test_package_source_only_756.py",
                     "tests/test_pack_provenance_w2n05.py", "tests/test_pack_provenance_wd1zu.py",
                     "tests/test_release_zip_1nkx.py", "tests/test_version_truth_159.py",
                     "tests/test_post_exit_strip_xwvu9.py"):
            assert path not in members, f"builder-driving test shipped without the builder: {path}"
            assert pack._denied(path), f"builder-driving test is not declared source-only: {path}"
            print("PASS builder-driving test is checkout-only:", path)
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
        # ── FU-6 (est-sy342.157): the same closure law for EVERY top level ────
        # The leg below is the real sweep; the synthetic pins drive the SAME
        # function over a made-up archive, so the class guard stays provable
        # even when the repo happens to hold no offender (the vacuity the B1
        # review asked to close: "the sweep only follows scripts/ joins").
        tracked = tracked_paths()
        if tracked is None:
            print("SKIP repo-relative dependency sweep: git cannot answer (unpacked-ZIP run) "
                  "— the leg audits the source tree, which is not here")
        else:
            flags = unshipped_repo_deps(members,
                                        lambda p: (ROOT / p).read_text(encoding="utf-8"),
                                        tracked)
            assert not flags, ("shipped tests read unshipped repo paths:\n  "
                               + "\n  ".join(f"{t} -> {d}" for t, d in flags))
            # FU-D (est-sy342.171) limit, stated next to this PASS: single-
            # segment top-level paths (`ROOT / "CONTRIBUTING.md"`) are out of
            # scope by design — the ZIP omits .ci-verdict, .gitattributes,
            # CONTRIBUTING.md and SECURITY.md, and no shipped test's read of
            # one is claimed by this leg.
            print("PASS no shipped test reads a tracked repo path the ZIP omits "
                  f"(FU-6 sweep over {len([m for m in members if m.startswith('tests/test_')])} shipped tests)")
        _synth = {"tests/test_synth_fu6.py", "scripts/pack.py", "wf.py"}
        _synth_tracked = ancestors(_synth) | _synth | {
            ".github", ".github/workflows", ".github/workflows/ci.yml",
            ".forgejo", ".forgejo/workflows", ".forgejo/workflows/ci.yml",
            "docs", "docs/runtime", "docs/runtime/01.md",
            "tests/home-synth", "changelog.d", "changelog.d/9.md",
            "tests/stub_synth.py", "scripts/census_synth.py"}
        # The B1 shape, one directory over: a shipped test that reads a
        # .github/ file the ZIP does not ship.
        _pin_gh = 'CI = (ROOT / ".github" / "workflows" / "ci.yml").read_text()\n'
        assert unshipped_repo_deps(_synth, lambda p: _pin_gh, _synth_tracked) \
            == [("tests/test_synth_fu6.py", ".github/workflows/ci.yml")]
        print("PASS pin: a synthetic shipped test that reads .github/ is flagged (the FU-6 class)")
        _pin_fj = 'CI = (ROOT / ".forgejo" / "workflows" / "ci.yml").read_text()\n'
        assert unshipped_repo_deps(_synth, lambda p: _pin_fj, _synth_tracked) \
            == [("tests/test_synth_fu6.py", ".forgejo/workflows/ci.yml")]
        print("PASS pin: the .forgejo/ twin is flagged by the same rule, not a directory list")
        # Reversal face: ship the file and the flag disappears — the guard is
        # about the archive's contents, never about a directory name.
        assert unshipped_repo_deps(_synth | {".github/workflows/ci.yml"},
                                   lambda p: _pin_gh, _synth_tracked) == []
        print("PASS pin: the same test passes once the file ships")
        # A tracked directory dependency is satisfied by anything shipped under
        # it, and refused when the whole tree stays in the checkout.
        _pin_dir = 'shutil.copytree(ROOT / "docs" / "runtime", tmp)\n'
        assert unshipped_repo_deps(_synth, lambda p: _pin_dir, _synth_tracked) \
            == [("tests/test_synth_fu6.py", "docs/runtime")]
        assert unshipped_repo_deps(_synth | {"docs/runtime/01.md"},
                                   lambda p: _pin_dir, _synth_tracked) == []
        print("PASS pin: a directory dep needs a shipped member under it")
        # The two exemptions the harvest forced, each pinned both ways so a
        # widening cannot quietly exempt a real read: a path the test CREATES
        # (the tests/home-*/ sandbox class) and a path whose ABSENCE the test
        # handles (the fold-safe changelog class) are not packaging deps.
        _pin_scratch = ('HOME = ROOT / "tests" / "home-synth"\n'
                        "shutil.rmtree(HOME, ignore_errors=True)\n"
                        'HOME.mkdir(parents=True)\n')
        assert unshipped_repo_deps(_synth, lambda p: _pin_scratch, _synth_tracked) == []
        # Reversal face: same tracked path, READ instead of created, is flagged
        # — the exemption is what the test does to the path, not its name and
        # not its directory (tests/home-synth is tracked in this synthetic
        # checkout precisely so this leg cannot pass vacuously).
        assert unshipped_repo_deps(_synth, lambda p: 'HOME = ROOT / "tests" / "home-synth"\n'
                                                     "HOME.read_text()\n", _synth_tracked) \
            == [("tests/test_synth_fu6.py", "tests/home-synth")]
        print("PASS pin: a sandbox path the test creates is exempt; the same path read back is a dependency")
        _pin_fold = ('frag = ROOT / "changelog.d" / "9.md"\n'
                     "if frag.exists():\n"
                     "    frag.read_text()\n")
        assert unshipped_repo_deps(_synth, lambda p: _pin_fold, _synth_tracked) == []
        # Reversal face: the same fragment read WITHOUT its existence test is a
        # dependency — the exemption is the tolerance, not the changelog.d name.
        assert unshipped_repo_deps(_synth, lambda p: 'frag = ROOT / "changelog.d" / "9.md"\n'
                                                     "frag.read_text()\n", _synth_tracked) \
            == [("tests/test_synth_fu6.py", "changelog.d/9.md")]
        print("PASS pin: a fold-tolerant read behind its own existence test is exempt")
        _pin_copy_src = ('shutil.copytree(ROOT / "docs" / "runtime", build / "docs")\n'
                         'shutil.copy(ROOT / "wf.py", str(ROOT / "tests" / "home-synth" / "wf.py"))\n')
        assert unshipped_repo_deps(_synth, lambda p: _pin_copy_src, _synth_tracked) \
            == [("tests/test_synth_fu6.py", "docs/runtime")]
        print("PASS pin: a copy DESTINATION is the test's own; its SOURCE is still a dependency")
        # ── FU-A (est-sy342.171): a join that is only COMPARED, resolve()d or
        # a `.parents` membership test is never read — not a dependency ──────
        _pin_compare = ('DIA = (ROOT / "examples" / "diagrams").resolve()\n'
                        "if DIA in p.parents or q == DIA:\n"
                        "    continue\n")
        assert repo_deps(_pin_compare) == [], _pin_compare
        print("PASS pin: a compared/resolve()d join is not a dependency (FU-A)")
        assert repo_deps('if (ROOT / "examples" / "diagrams").resolve() == p:\n    pass\n') == []
        print("PASS pin: a join compared in place is not a dependency (FU-A)")
        _pin_compare_read = ('DIA = (ROOT / "examples" / "diagrams").resolve()\n'
                             "DIA.read_text()\n")
        assert repo_deps(_pin_compare_read) == ["examples/diagrams"], _pin_compare_read
        print("PASS pin: the same path READ is still a dependency (FU-A reversal)")
        # ── FU-B (est-sy342.171): HERE / PLUGIN — names bound to the test
        # module's own Path(__file__) parent chain — resolve to repo bases ────
        _pin_here = ('HERE = Path(__file__).resolve().parent\n'
                     'STUB = HERE / "stub_synth.py"\n'
                     "STUB.chmod(0o755)\n")
        assert unshipped_repo_deps(_synth, lambda p: _pin_here, _synth_tracked) \
            == [("tests/test_synth_fu6.py", "tests/stub_synth.py")]
        print("PASS pin: a HERE-rooted join resolves to its repo path (FU-B)")
        _pin_plugin = ('HERE = Path(__file__).resolve().parent\n'
                       "PLUGIN = HERE.parent\n"
                       'CEN = PLUGIN / "scripts" / "census_synth.py"\n'
                       "subprocess.run([sys.executable, str(CEN)])\n")
        assert unshipped_repo_deps(_synth, lambda p: _pin_plugin, _synth_tracked) \
            == [("tests/test_synth_fu6.py", "scripts/census_synth.py")]
        print("PASS pin: a PLUGIN (HERE.parent) chain resolves to the repo root (FU-B)")
        # review FU-B: parents[n] climbs n+1 levels from the module file —
        # parents[0] is tests/, parents[1] the repo root, parents[2] is
        # OUTSIDE the repo (no base, not the root).
        _pin_p0 = ('P = Path(__file__).resolve().parents[0]\n'
                   'X = P / "stub_synth.py"\n'
                   "X.read_text()\n")
        assert unshipped_repo_deps(_synth, lambda p: _pin_p0, _synth_tracked) \
            == [("tests/test_synth_fu6.py", "tests/stub_synth.py")]
        print("PASS pin: Path(__file__).parents[0] is tests/ (n+1 climb)")
        _pin_p1 = ('P = Path(__file__).resolve().parents[1]\n'
                   'X = P / "tests" / "stub_synth.py"\n'
                   "X.read_text()\n")
        assert unshipped_repo_deps(_synth, lambda p: _pin_p1, _synth_tracked) \
            == [("tests/test_synth_fu6.py", "tests/stub_synth.py")]
        print("PASS pin: Path(__file__).parents[1] is the repo root (not tests/)")
        assert repo_deps('P = Path(__file__).resolve().parents[2]\n'
                         'X = P / "docs" / "runtime" / "01.md"\n'
                         "X.read_text()\n") == []
        print("PASS pin: Path(__file__).parents[2] is outside the repo and names no base")
        # review FU-A: a discarded pure resolve() reads nothing; a later read
        # of the path is still a dependency.
        assert repo_deps('(ROOT / "examples" / "diagrams").resolve()\n') == []
        print("PASS pin: a discarded pure resolve() is non-reading (review)")
        assert repo_deps('(ROOT / "examples" / "diagrams").resolve()\n'
                         '(ROOT / "examples" / "diagrams").read_text()\n') \
            == ["examples/diagrams"]
        print("PASS pin: non-reading resolve() does not exempt a later read")
        # review FU-C: a guard on an existing ancestor directory does not
        # establish the missing child file actually read.
        assert repo_deps('frag = ROOT / "docs" / "runtime" / "01.md"\n'
                         'if (ROOT / "docs").exists():\n'
                         "    frag.read_text()\n") == ["docs/runtime/01.md"]
        print("PASS pin: a guarded existing-ancestor directory does not exempt its missing child")
        assert repo_deps('frag = ROOT / "docs" / "runtime" / "01.md"\n'
                         'if not (ROOT / "docs").exists():\n'
                         "    raise SystemExit(1)\n"
                         "frag.read_text()\n") == ["docs/runtime/01.md"]
        print("PASS pin: an early exit on a missing ancestor directory does not exempt its missing child")
        # ── FU-C (est-sy342.171): an existence test exempts a read only when
        # it DOMINATES the read (if body / early exit / conditional arm) ─────
        _pin_bare_exists = ('frag = ROOT / "changelog.d" / "9.md"\n'
                            "frag.exists()\n"
                            "frag.read_text()\n")
        assert unshipped_repo_deps(_synth, lambda p: _pin_bare_exists, _synth_tracked) \
            == [("tests/test_synth_fu6.py", "changelog.d/9.md")]
        print("PASS pin: a bare exists() does not exempt the later read (FU-C)")
        _pin_early_exit = ('def once():\n'
                           '    frag = ROOT / "changelog.d" / "9.md"\n'
                           "    if not frag.exists():\n"
                           "        return 0\n"
                           "    return frag.read_text()\n")
        assert unshipped_repo_deps(_synth, lambda p: _pin_early_exit, _synth_tracked) == []
        print("PASS pin: a read after `if not exists(): return` is exempt (FU-C)")
        _pin_cond_read = ('x = ((ROOT / "changelog.d" / "9.md").read_text()\n'
                          '     if (ROOT / "changelog.d" / "9.md").exists() else "")\n')
        assert unshipped_repo_deps(_synth, lambda p: _pin_cond_read, _synth_tracked) == []
        print("PASS pin: a conditional read guarded by its own exists() is exempt (FU-C)")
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
        # hwsep-qo3: the denylist is the ONE membership authority, so the reason
        # ledger only covers the builder-driving rows (7), not all 51. The pin is
        # two-sided: the ledger may not name a row this set omits, every row it
        # names must really be denied, and every reason must be non-empty.
        assert reasons, "builder-driving exclusions need an explicit reason ledger"
        assert set(reasons) <= SOURCE_ONLY_TESTS, \
            f"reason ledger names a row this set does not exclude: {sorted(set(reasons) - SOURCE_ONLY_TESTS)}"
        assert all(pack._denied(path) for path in SOURCE_ONLY_TESTS), \
            "a source-only row is not denied by the pack ledger"
        assert all(isinstance(reason, str) and reason.strip() for reason in reasons.values())
        print("PASS each source-only exclusion has a reason")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
