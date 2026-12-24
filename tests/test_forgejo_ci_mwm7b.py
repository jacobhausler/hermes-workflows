#!/usr/bin/env python3
"""Forgejo CI lane contract (est-mwm7b): the trunk workflow owns the gates.
The generated GitHub mirror keeps its own hosting adapter. Job labels and
ordered step names, then the entire generated file, must match the projection.

Pinned, in the order the checks run: no job container; ledgers travel through
the forge's generic package registry and no step names an absolute host path;
the shard matrix is exactly range(SHARDS) and the lane names agree; the publish,
fetch and merge loops each cover every lane; every job that runs tests asserts
the image's baked pin AND compares the two values it read (a step that reads
both and asserts nothing is not a check); `gates` carries `if: always()`,
demands plugin-contract by name, drops its own ledgers on green, and sweeps the
store with a helper that pages until an empty page; every once-per-run leg is
pinned by its own step name; no `uses:` anywhere under .forgejo/workflows; the
workflows name only narrow secrets — dotted OR bracket form, in every file — and
the image push holds its registry token only in the step that uses it; the org-wide
packages token stays in ci-image.yml while the shard workflow names only the
ledger-only package token (est-mwm7b.14); the publish tree never ships .forgejo/.

Stdlib only; prints PASS/FAIL lines, exit 0 = green. In the publish tree
`.forgejo/` is absent (make_public.py excludes it), so the file prints a SKIP
line and exits 0 there instead of crashing on the missing workflows (est-mwm7b.1
F1; c1134fe7 had this guard, the 3ddb3b1e rewrite dropped it). The skip is keyed
on the absence of `.git`, not on the files: a checkout that lacks a workflow
file reddens (est-mwm7b.13 FU-5, the #956/#965 guard class), and the file's own
legs measure all three shapes by running itself against made trees.
"""
import contextlib
import io
import json
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
WF_DIR = ROOT / ".forgejo" / "workflows"
CI = WF_DIR / "ci.yml"
IMG = WF_DIR / "ci-image.yml"
GH = ROOT / ".github" / "workflows" / "ci.yml"
fails = []


def check(name, ok, detail=""):
    print(("PASS " if ok else "FAIL ") + name + (f" — {detail}" if detail and not ok else ""))
    if not ok:
        fails.append(name)


# The publish tree ships tests/ without the forge lane (make_public.py excludes
# .forgejo/), so this file must SKIP — and it may skip ONLY outside a checkout.
# Keying the skip on the files themselves turned "someone deleted ci-image.yml"
# into a silent green at rc=0 in a checkout, and an `if True:` guard mutant sat
# green there too (est-mwm7b.13 FU-5; the #956/#965 guard class: the checkout,
# not the file list, is what decides skip-versus-red).
if not (CI.exists() and IMG.exists()):
    if (ROOT / ".git").exists():
        _missing = [str(p.relative_to(ROOT)) for p in (CI, IMG) if not p.exists()]
        print("FAIL .forgejo/ workflow files missing inside a checkout: " + ", ".join(_missing))
        sys.exit(1)
    print("SKIP .forgejo/workflows/ absent (the publish tree ships tests/ without the forge lane)")
    sys.exit(0)

ci = CI.read_text(encoding="utf-8")
img = IMG.read_text(encoding="utf-8")
gh = GH.read_text(encoding="utf-8")


def steps(text):
    """[(step name, step body)] — one entry per step, keyed on the `- name:` line
    at 6 spaces (the uniform indentation both files use) up to the next step or
    the first line that leaves the step list. A quoted step name is unpicked, so
    a check can name it the way the file writes it."""
    out, name, body = [], None, []

    def flush():
        out.append((name, "\n".join(body)))

    for line in text.split("\n"):
        m = re.match(r"^      - name: (.*)$", line)
        if m:
            if name is not None:
                flush()
            name, body = m.group(1).strip().strip("'\""), [line]
        elif name is not None:
            if re.match(r"^(?:  |    )\S", line):
                flush()
                name, body = None, []
            else:
                body.append(line)
    if name is not None:
        flush()
    return out


def job_step_names(text):
    """The displayed names in job and step order, not a global set of labels."""
    jobs = re.split(r"(?m)^  ([\w-]+):\n", text.split("\njobs:\n", 1)[1])
    return [(job, re.findall(r"(?m)^    name: (.+)$", body),
             [name for name, _ in steps(body)])
            for job, body in zip(jobs[1::2], jobs[2::2])]


_mirror = subprocess.run([sys.executable, str(ROOT / "ci" / "workflow_mirror.py")],
                         capture_output=True, text=True, timeout=10)
check("GitHub CI job and ordered step names match the Forgejo projection",
      _mirror.returncode == 0 and job_step_names(gh) == job_step_names(_mirror.stdout),
      _mirror.stderr.strip() or "regenerate with bash ci/ci-parity.sh --write-github")
check("GitHub CI is the generated Forgejo projection, including gate bodies",
      _mirror.returncode == 0 and gh == _mirror.stdout,
      "regenerate with bash ci/ci-parity.sh --write-github")


def step_bodies(text, want):
    return [b for n, b in steps(text) if n == want]


def one_step(text, want):
    """the body of the step named `want`, or '' — the singular shape, so a check
    that means ONE step says so and a duplicated step cannot pass it."""
    bodies = step_bodies(text, want)
    return bodies[0] if len(bodies) == 1 else ""


def run_text(body):
    """the shell of one step: the lines under its `run:` block."""
    out, inside = [], False
    for line in body.split("\n"):
        if re.match(r"^ {8}run:", line):
            inside = True
            continue
        if not inside:
            continue
        if line.strip() and not line.startswith(" " * 10):
            inside = False
            continue
        out.append(line)
    return "\n".join(out)


def job_keys(text, job_id):
    """the mapping keys a job carries itself (4-space lines). A step's `if:` sits
    deeper, so it cannot answer a job-level pin."""
    lines = text.split("\n")
    if f"  {job_id}:" not in lines:
        return []
    own = []
    for line in lines[lines.index(f"  {job_id}:") + 1:]:
        if re.match(r"^  \S", line):
            break
        if re.match(r"^    \S", line):
            own.append(line.strip())
    return own


def flat(text):
    """the file as one stream of prose: comment markers folded away and every run
    of whitespace collapsed, so a phrase pinned in header comment does not depend
    on where the wrapper broke the line."""
    return re.sub(r"\s+", " ", re.sub(r"(?m)^\s*#\s?", "", text))


# Anchors the mutants below paste against, and the mutants themselves: a copy of
# the live file with one review-named defect in it, so each widened rule carries a
# leg proving it reddens on the spelling the review said slipped past.
DIRS_LINE = '            dirs="$dirs ci-out-shard-$i"'
PIN_CMP = 'test -n "$PIN" && test "$IMG" = "$PIN"'
TAR_LINE = '          tar czf "$D.tgz" "$D"'


def mutate(text, kind):
    if kind == "merge-continue":
        return text.replace(DIRS_LINE, '            [ "$i" = 15 ] && continue\n' + DIRS_LINE, 1)
    if kind == "merge-test-filter":
        return text.replace(DIRS_LINE,
                            '            test "$i" = 15 || ' + DIRS_LINE.strip() + '  # filtered', 1)
    if kind == "pin-true":
        return text.replace(PIN_CMP, PIN_CMP + " || true", 1)
    if kind == "pin-colon":
        return text.replace(PIN_CMP, 'test -n "$PIN" && { ' + PIN_CMP.split("&& ")[1] + " || : }", 1)
    if kind == "var-root-host-path":
        return text.replace(TAR_LINE, TAR_LINE + '\n          cp "$D.tgz" "$HOME/ci-ledgers/"', 1)
    if kind == "var-indirect-host-path":
        return text.replace(TAR_LINE, TAR_LINE + '\n          H="$HOME"\n          cp "$D.tgz" "$H/ci-ledgers/"', 1)
    if kind == "pin-or-echo":
        return text.replace(PIN_CMP, PIN_CMP + " || echo pin-mismatch", 1)
    if kind == "merge-midline-filter":
        return text.replace(DIRS_LINE, '            true && [ "$i" != 15 ] && ' + DIRS_LINE.strip(), 1)
    if kind == "merge-dirs-commented":
        return text.replace(DIRS_LINE, "            # " + DIRS_LINE.strip(), 1)
    if kind == "literal-host-path":
        return text.replace(TAR_LINE, TAR_LINE + '\n          cp "$D.tgz" /srv/ci-ledgers/', 1)
    if kind == "demand-no-preflight-result":
        return text.replace("if: always() && needs.preflight.result == 'success'"
                            " && needs.preflight.outputs.skip_lanes != 'true'",
                            "if: always() && needs.preflight.outputs.skip_lanes != 'true'", 1)
    raise AssertionError(f"unknown mutation {kind!r}")


# Host mode: the estate ops dispatcher runs each job as one Nomad alloc of
# the digest-pinned hw-ci image, so no job here names a container; the baked
# pin assertion below is what ties the run to the right image.
check("no job container (jobs run in the dispatched image)", re.search(r"^\s+container:", ci, re.M) is None)
check("no host bind for ledgers (jobs can land on different hosts)", "/runs" not in ci)

ABS_PATH = re.compile(r"(?<![\w:/])/(?:[A-Za-z0-9._-]+/)*[A-Za-z0-9._-]+")
ALLOWED_ABS = {"/dev/null"}
# est-5k3dv.11.16: ci-image.yml runs on the dispatched kaniko builder image
# (hwci-img, no container: block, no host mount). Kaniko 1.23.2 keeps only its
# /kaniko tree and mounted paths across stages and needs the runner image's HOME
# kept with --ignore-path, so those container-image paths are not host paths.
# The literal-host-path mutation below still uses a path outside these prefixes
# and stays red.
CONTAINER_IMAGE_KEEP = ("/kaniko", "/home/ubuntu", "/root")


def _container_image_path(p):
    return (p in CONTAINER_IMAGE_KEEP
            or any(p.startswith(k + "/") for k in CONTAINER_IMAGE_KEEP))
# A path that starts by expanding a variable is a host path too: the review's
# other spelling of the F2(a) hole was `cp "$D.tgz" "$HOME/ci-ledgers/"`, which a
# literal-absolute scan cannot see (est-mwm7b.13 FU-3). The roots below are the
# only names the scan admits on sight — the forge's own base and the org/repo
# slug, i.e. registry URL components, never a directory on the runner.
VAR_ROOT_PATH = re.compile(
    r"(?<=[\"'=( ])\$(?:\{([A-Za-z_][A-Za-z0-9_]*)(?:[^}]*)\}|([A-Za-z_][A-Za-z0-9_]*))/[^\s\"']*")
URL_ROOTS = {"GITHUB_SERVER_URL", "GITHUB_REPOSITORY"}
# Forge-provided scalars that cannot be a host directory (a run id, a sha). They may
# sit inside an otherwise URL-rooted value (`$GITHUB_SERVER_URL/.../$GITHUB_RUN_ID`).
# GITHUB_WORKSPACE is deliberately absent: it IS a host path.
FORGE_SCALARS = {"GITHUB_RUN_ID", "GITHUB_RUN_NUMBER", "GITHUB_RUN_ATTEMPT", "GITHUB_SHA",
                 "GITHUB_EVENT_NAME", "GITHUB_ACTOR", "GITHUB_JOB", "GITHUB_REF_NAME"}
EXPR_FOLD = re.compile(r"\$\{\{.*?\}\}")
ASSIGN = re.compile(r"(?m)^\s*([A-Za-z_][A-Za-z0-9_]*)=(\"[^\"]*\"|'[^']*'|`\$\([^`]*\)`|[^\s]*)")


WF_ENV_LINE = re.compile(r"(?m)^  ([A-Za-z_][A-Za-z0-9_]*):[ ]+(\S+)")


def _bare_env_names(text):
    """the workflow-level `env:` names whose literal value holds no `/` and no `$`:
    the workflow's own constants (LEDGERS, LEDGER_OWNER). They are bare names, so a
    path rooted at one is relative, not an absolute host directory."""
    m = re.search(r"(?m)^env:\n((?:  [^\n]*\n)*)", text)
    names = set()
    if not m:
        return names
    for mm in WF_ENV_LINE.finditer(m.group(1)):
        val = mm.group(2).strip("\"'")
        if "/" not in val and "$" not in val:
            names.add(mm.group(1))
    return names


def _path_roots(shell, base=()):
    """the variable names a step may root a path on: the URL roots above, plus any
    name the step assigns itself from one of them, from `mktemp` (a per-run temp
    dir, not shared state), or from a literal value with no `/` in it (a hostname
    or a bare name, so the expansion is relative, not an absolute host directory).

    A value carrying a `$` expansion is admitted only when EVERY variable it
    expands is already admitted (resolved by the fixpoint loop below): est-mwm7b.20
    item 2 — `H="$HOME"` has no `/` in it, so the old bare-value branch admitted it
    and `cp x "$H/ci-ledgers/"` stayed green; `$HOME` is not a URL root and never
    becomes one."""
    allowed = set(URL_ROOTS) | set(base)
    grew = True
    while grew:
        grew = False
        for m in ASSIGN.finditer(shell):
            name, value = m.group(1), m.group(2)
            if name in allowed:
                continue
            bare = value.strip("\"'")
            if "mktemp" in value:
                allowed.add(name)
                grew = True
            elif "$" in bare:
                refs = re.findall(r"\$\{?([A-Za-z_][A-Za-z0-9_]*)", bare)
                if refs and all(r in allowed or r in FORGE_SCALARS for r in refs):
                    allowed.add(name)
                    grew = True
            elif "/" not in bare:
                allowed.add(name)
                grew = True
    return allowed


def written_paths(text):
    """Every path a step's shell roots at the host: literal absolute paths, and
    paths hung off a variable the step did not derive from a URL, a temp dir or a
    bare name. `${{ … }}` expressions are folded out (they are expansions, not
    paths this file chooses); `$(…)` is folded out of the literal scan only, so a
    variable root inside a quoted word still shows.
    est-mwm7b.1 F2(a): a lane's ledger reaches the merge job through the forge
    registry, so the only absolute path a step may name is /dev/null. Banning the
    literal `/runs` alone let a move to `/srv/ci-ledgers` pass — this reddens on
    whatever the host directory is called next, and through a variable root too."""
    found = set()
    for _name, body in steps(text):
        shell = run_text(body)
        folded = re.sub(r"\$\([^)]*\)", "CMD", re.sub(r"\$\{[^}]*\}", "", shell))
        found |= {m.group(0) for m in ABS_PATH.finditer(folded)}
        expressions = EXPR_FOLD.sub("EXPR", shell)
        roots = _path_roots(expressions, _bare_env_names(text))
        for m in VAR_ROOT_PATH.finditer(expressions):
            if (m.group(1) or m.group(2)) not in roots:
                found.add(m.group(0))
    return found


def host_path_offences(text):
    """the paths a step names that the contract does not allow."""
    return {p for p in (written_paths(text) - ALLOWED_ABS)
            if not _container_image_path(p)}


for path, text in ((CI, ci), (IMG, img)):
    extra = host_path_offences(text)
    check(f"{path.name}: ledgers travel through the registry, never a host path",
          not extra, f"host paths {sorted(extra)}")
# est-5k3dv.11.16: kaniko's DeleteFilesystem wipes the runner's own workdir
# between stages unless it is ignored; steps run as root via the sudo wrapper on
# the hwci-img alloc, so the checkout and act workdir are under /root
# (/root/.cache/act; run 3902 died in teardown with lstat pathcmd.txt missing).
check("ci-image.yml keeps /root through kaniko delete (run 3902)",
      img.count("--ignore-path=/root") == 1 and img.count("--ignore-path=/home/ubuntu") == 1)
check("…and the host-path scan is not literal-only: a variable-rooted host dir and a "
      "literal one each redden it (FU-3)",
      any(o.startswith("$HOME/ci-ledgers/") for o in host_path_offences(mutate(ci, "var-root-host-path")))
      and bool(host_path_offences(mutate(ci, "literal-host-path"))))
check("…and a variable holding an expansion is not a root: H=\"$HOME\" then a path off $H reddens "
      "the scan (est-mwm7b.20 item 2)",
      any(o.startswith("$H/ci-ledgers/") for o in host_path_offences(mutate(ci, "var-indirect-host-path"))))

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
PUBLISH = "Publish the shard ledger (pass or fail)"
check("every lane publishes its ledger, pass or fail, and gates fetches each",
      ci.count("api/packages/$LEDGER_OWNER/generic/$LEDGERS/$GITHUB_RUN_ID") == 2
      and one_step(ci, PUBLISH) != "")
check("a lane publishes even when its suite died",
      re.search(r"^ {8}if: always\(\)$", one_step(ci, PUBLISH), re.M) is not None)
FETCH = "Fetch every shard ledger"
MERGE = "Merge shard ledgers (full-contract fan-in)"
LOOP = "seq 0 $((SHARDS - 1))"
check("gates fetches every lane's ledger", LOOP in run_text(one_step(ci, FETCH)))
check("gates merges every lane (the merge loop, not just the fetch loop)",
      LOOP in run_text(one_step(ci, MERGE)) and "--merge $dirs" in run_text(one_step(ci, MERGE)))
def loop_body(shell):
    """the body of the step's `for i in $(seq 0 $((SHARDS - 1))); do … done` loop,
    or None when the shell has no such loop."""
    m = re.search(r"(?m)^([ ]*)for i in \$\(seq 0 \$\(\(SHARDS - 1\)\)\); do\n(.*?)^\1done$",
                  shell, re.S)
    return m.group(2) if m else None


# How the merge loop can quietly stop covering the matrix: a skip in the body or a
# conditional around the dirs line. Naming only the `seq` bound let
# `[ "$i" = 15 ] && continue` sit there green — the fan-in then refused the missing
# lane instead of merging every lane, and the contract saw nothing (est-mwm7b.13 FU-1).
LOOP_SKIP = re.compile(r"\b(?:continue|break|if|elif|else|case|fi|test)\b")
# A filter need not start the line: `true && [ "$i" != 15 ] && dirs=…` passed the
# line-anchored form (est-mwm7b.20 item 4), so match `[` / `[[` anywhere a command
# could start.
LOOP_FILTER = re.compile(r"(?:^|[;&|(]|&&)\s*\[\[?(?=\s)")


def merge_loop_offences(text):
    """why the merge loop could skip a lane, as a list (empty = the loop is a
    straight line over every `$i`)."""
    body = loop_body(run_text(one_step(text, MERGE)))
    if body is None:
        return ["the merge step has no for loop over range(SHARDS)"]
    bad = []
    m = LOOP_SKIP.search(body)
    if m:
        bad.append(f"skip keyword `{m.group(0)}` in the loop body")
    m = LOOP_FILTER.search(body)
    if m:
        bad.append("a `[ … ]` filter in the loop body")
    if DIRS_LINE.strip() not in [ln.strip() for ln in body.split("\n")]:
        bad.append(f"dirs is not built from every $i (want the verbatim `{DIRS_LINE.strip()}` "
                   "on its own line)")
    return bad


check("the merge loop is a straight line over every lane: no skip, no filter, dirs from every $i",
      not merge_loop_offences(ci), "; ".join(merge_loop_offences(ci)))
check("…and the merge pin has teeth: a `[ \"$i\" = 15 ] && continue` or a `test`-guarded dirs "
      "line reddens it (FU-1)",
      any("skip keyword" in o for o in merge_loop_offences(mutate(ci, "merge-continue")))
      and bool(merge_loop_offences(mutate(ci, "merge-test-filter"))))
check("…and a mid-line `[ … ]` filter or a commented-out dirs line each redden it "
      "(est-mwm7b.20 item 4)",
      any("filter in the loop body" in o for o in merge_loop_offences(mutate(ci, "merge-midline-filter")))
      and any("dirs is not built from every $i" in o
              for o in merge_loop_offences(mutate(ci, "merge-dirs-commented"))))
check("gates needs every leg and demands preflight and plugin-contract",
      "needs: [preflight, gates-shard, plugin-contract]" in ci
      and 'needs.plugin-contract.result }}" = "success"' in ci
      and 'needs.preflight.result }}" = "success"' in ci)
DEMAND = "Demand the plugin-contract leg"
# est-mwm7b.8 skips the demand on a lanes-skipped pass (no plugin-contract result
# exists then). A FAILED preflight has no result either — gated only on the output,
# the step still fired and the fan-in printed the misleading 'plugin-contract leg
# did not pass (result=skipped)' beside the real story (est-mwm7b.17 item 2), so
# the if must also key on needs.preflight.result == 'success'. #973's claim still
# holds on every pass that ran the fan-out: the demand fires even when a lane is
# red, so the fan-in names the leg that failed.
DEMAND_IF = re.compile(r"^ {8}if: always\(\) && needs\.preflight\.result == 'success'"
                       r" && needs\.preflight\.outputs\.skip_lanes != 'true'$", re.M)
_DEMAND_MUTANT = one_step(mutate(ci, "demand-no-preflight-result"), DEMAND)
check("gates demands the plugin-contract leg on every fan-out pass, red lanes or not — "
      "and only when preflight itself succeeded (mwm7b.17 item 2)",
      DEMAND_IF.search(one_step(ci, DEMAND)) is not None
      and "needs.preflight.outputs.skip_lanes" in _DEMAND_MUTANT
      and DEMAND_IF.search(_DEMAND_MUTANT) is None)
check("gates runs even when a lane is red", "if: always()" in job_keys(ci, "gates"))
DROP = "Drop this run's ledgers (green only)"
check("a green run drops its own ledgers",
      re.search(r"^ {8}if: success\(\)$", one_step(ci, DROP), re.M) is not None
      and "-X DELETE" in run_text(one_step(ci, DROP))
      and "$GITHUB_RUN_ID" in run_text(one_step(ci, DROP)))
check("the required check is still named gates", re.search(r"^  gates:\n    name: gates$", ci, re.M) is not None)

# Each once-per-run leg is pinned by its own step name: removing one must redden
# a check that names it, not survive as collateral damage from a neighbour's cut.
for leg in ("Validate plugin against pinned hermes",
            "Desktop half parses (ESM)",
            "Scrub audit (moved from plugin-contract)",
            "Release ZIP provenance (cheap doomed-tree check)",
            "PR-tag doc audit (CONTRIBUTING: stale open-PR tags block)"):
    check(f"leg pinned by name: {leg}", bool(step_bodies(ci, leg)))

pin_expr = r"sed -n 's/^  HERMES_PIN: \([0-9a-f]\{40\}\).*/\1/p' .forgejo/workflows/ci.yml"
PIN_STEP = "Image pin equals the CI pin"
# A comparison whose failure is swallowed is not a check: the review's other
# spelling of the same hole was `test "$IMG" = "$PIN" || true` sitting green at
# head, because the pin rule looked only for the comparison (est-mwm7b.13 FU-2).
# Naming only `true` and `:` let `|| echo pin-mismatch` through, so ANY `||` on
# the comparison line launders it (est-mwm7b.20 item 3).
LAUNDER = re.compile(r"\|\|")


def pin_step_offences(text):
    """why the baked-pin leg would not stop a stale image, as a list (empty = the
    step is honest): fewer than one pin step per job that runs tests, a step that
    reads one side, a step that reads both and compares neither, or a comparison
    followed by `|| true` / `|| :`."""
    bad = []
    bodies = step_bodies(text, PIN_STEP)
    if len(bodies) != 3:
        bad.append(f"{len(bodies)} pin steps, want one per job that runs tests")
    for i, b in enumerate(bodies):
        if pin_expr not in b:
            bad.append(f"pin step {i} does not read ci.yml's HERMES_PIN")
        if "/etc/hwci-hermes-pin" not in b:
            bad.append(f"pin step {i} does not read the image's baked pin")
        if re.search(r'test [^\n]*=\s*"\$PIN"', b) is None:
            bad.append(f"pin step {i} reads both and compares neither")
        m = LAUNDER.search(b)
        if m:
            bad.append(f"pin step {i} launders the comparison with `{m.group(0)}`")
    return bad


check("every job that runs tests asserts the image's baked pin, compares it, and keeps the answer",
      not pin_step_offences(ci), "; ".join(pin_step_offences(ci)))
check("…and the pin has teeth: `|| true` and `|| :` on the comparison each redden it (FU-2)",
      all(any("launders" in o for o in pin_step_offences(mutate(ci, kind)))
          for kind in ("pin-true", "pin-colon")))
check("…and any other `||` after the comparison reddens it too: `|| echo pin-mismatch` "
      "(est-mwm7b.20 item 3)",
      any("launders" in o for o in pin_step_offences(mutate(ci, "pin-or-echo"))))
# The separately deployed image workflow still consumes the generated pin at
# this compatibility path. The byte-equality gate above ties it to Forgejo.
check("image build reads the generated mirror pin",
      pin_expr.replace(".forgejo/", ".github/") in img)
m = re.search(r"^  HERMES_PIN: ([0-9a-f]{40})", gh, re.M)
check("the GitHub ci.yml still writes HERMES_PIN where the image reads it", m is not None)

# The claim the headers make. `gates` runs no tests and does not assert the
# baked pin, which is correct — so the headers may not say "every job".
PIN_CLAIM = "every job that runs tests asserts the image's baked pin"
for path, text in ((CI, ci), (IMG, img)):
    words = flat(text).lower()
    check(f"{path.name}: header says '{PIN_CLAIM}'",
          PIN_CLAIM in words and "every job asserts" not in words and "every ci job asserts" not in words)

# Every per-file rule globs BOTH extensions Forgejo reads, and takes file text
# rather than a path, so a fixture file is audited the same way a live one is:
# a third workflow named extra.yaml slipped past the uses:, runs-on and secrets
# rules purely by its suffix (est-mwm7b.13 FU-4, the width half of est-mwm7b.3 F4).
WF_GLOBS = ("*.yml", "*.yaml")
ALLOWED_SECRETS = {"FJ_PACKAGES_TOKEN", "FJ_LEDGER_TOKEN"}
SECRET_NAME = re.compile(r"secrets\s*(?:\.\s*|\[\s*['\"])([A-Za-z0-9_]+)")


def workflow_files(directory):
    """every workflow file Forgejo would read in `directory`."""
    return sorted(p for g in WF_GLOBS for p in directory.glob(g))


def wf_file_offences(text, want_runners):
    """the three per-file rules, each keyed by its claim, value the offence or None.

    Every step of a job can read whatever that job holds (host mode: one uid, one
    container, steps in sequence), so the forge workflows name only narrow
    secrets: FJ_PACKAGES_TOKEN is user hwci-publish, write:package across the
    org, and stays in ci-image.yml alone; FJ_LEDGER_TOKEN is the ledger-only
    package identity (est-mwm7b.14 option (a)) the shard workflow may name. A
    site-admin token here is readable by every test the suite runs, and
    so is any GitHub token: the PR-tag audit reads the forge's own PRs with the
    job token instead. est-mwm7b.3 F4: both secret spellings count."""
    out = {}
    out["no hosted action"] = (None if re.search(r"^\s*-?\s*uses:", text, re.M) is None
                               else "names a hosted action")
    runners = set(re.findall(r"runs-on: (\S+)", text))
    out["the estate runner label"] = (None if runners == want_runners
                                      else f"runs on {sorted(runners)}, want {sorted(want_runners)}")
    named = set(SECRET_NAME.findall(text))
    out["narrow secrets only"] = (None if named <= ALLOWED_SECRETS
                                  else f"names broad secrets {sorted(named - ALLOWED_SECRETS)}")
    return out


# CI jobs run on `hwci` (one Nomad alloc per job, no docker socket); the image
# build runs on `hwci-img` (est-5k3dv.11.16): a dispatched forgejo-build-job
# allocation of the kaniko builder image, still no docker socket.
for _p in workflow_files(WF_DIR):
    _want = {"hwci-img"} if _p == IMG else {"hwci"}
    for _rule, _offence in wf_file_offences(_p.read_text(encoding="utf-8"), _want).items():
        check(f"{_p.name}: {_rule}", _offence is None, _offence or "")

# The fixture the glob-width claim is measured against: a `.yaml` workflow holding
# one offence per rule. A rule that only globs `*.yml` finds none of this.
EXTRA_YAML = """name: extra
on: push
jobs:
  extra:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - run: echo ${{ secrets.FJ_ESTATE_TOKEN }}
"""
with tempfile.TemporaryDirectory() as _fx_td:
    _fx_dir = Path(_fx_td)
    (_fx_dir / "extra.yaml").write_text(EXTRA_YAML, encoding="utf-8")
    _fx_found = [p.name for p in workflow_files(_fx_dir)]
_fx_offences = wf_file_offences(EXTRA_YAML, {"hwci"})
check("…and the rules glob both extensions Forgejo reads: a third workflow named "
      "extra.yaml is found, and its hosted action / ubuntu-latest / FJ_ESTATE_TOKEN "
      "each break one rule (FU-4)",
      _fx_found == ["extra.yaml"]
      and len(_fx_offences) == 3 and all(v is not None for v in _fx_offences.values()))

# est-mwm7b.8: cancel is not a lever on this build (404 on the run-cancel
# route, no banked auto-cancel firing — .forgejo/README.md "Supersession"),
# so the fan-out must not be paid for trees that are superseded, already
# green, or prose-only. A preflight job runs the doomed-tree legs and the
# verdict, and the matrix is needs-gated behind it: a `skip_lanes=true`
# run dispatches 2 allocs; a red preflight stops the tests, not the gated
# dispatch (run 37). Measured counts: .forgejo/README.md "Pass shape".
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
      all(re.search(r"^ {8}if: needs\.preflight\.outputs\.skip_lanes != 'true'$", one_step(ci, s), re.M)
          for s in (FETCH, MERGE)))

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


def fake_store(pages, sink=None):
    """the forge's package list, answered from memory: page numbers map to rows,
    and any page the dict does not name is the empty page that ends the store."""
    def fetch(page):
        if sink is not None:
            sink.append(page)
        return pages.get(page, [])
    return fetch


def fake_unpaged(rows, sink):
    """a forge that ignores the `page` parameter: every page answers `rows`."""
    def fetch(page):
        sink.append(page)
        return rows
    return fetch


_page2 = [{"name": "hw-ci-ledgers", "version": "790", "created_at": "2026-12-01T00:00:00Z"},
          {"name": "hw-ci-ledgers", "version": "800", "created_at": "2026-12-07T00:00:00Z"}]
_calls = []


def cli_sweep():
    """the CLI end to end against a loopback fake forge serving ONLY the
    package routes Forgejo serves: GET /api/v1/packages/{owner} (ListPackages:
    page, limit, type, q — q a substring match, as the forge's is), and every
    other path 404s, because the forge has no list route at /{type}/{name}
    (B1: the /generic/{name} URL the first cut paged is answered the way a
    real forge answers it, so a sweep on a dead route cannot pass here)."""
    import threading
    from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
    from urllib.parse import parse_qs, urlparse

    class Forge(BaseHTTPRequestHandler):
        def log_message(self, format, *args):
            pass

        def do_GET(self):
            u = urlparse(self.path)
            if u.path != "/api/v1/packages/org":
                self.send_response(404)
                self.end_headers()
                self.wfile.write(b'{"message":"Not Found"}')
                return
            q = parse_qs(u.query)
            name = q.get("q", [""])[0]
            page = int(q.get("page", ["1"])[0])
            limit = int(q.get("limit", ["50"])[0])
            rows = [r for r in _rows + _page2 if name in r["name"]]
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(json.dumps(rows[(page - 1) * limit: page * limit]).encode())

    srv = ThreadingHTTPServer(("127.0.0.1", 0), Forge)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    buf = io.StringIO()
    try:
        rc = ledger_sweep.main(["--api", f"http://127.0.0.1:{srv.server_port}/api/v1/packages/org",
                                "--name", "hw-ci-ledgers"], now=_now, out=buf)
    finally:
        srv.shutdown()
        srv.server_close()
    return rc == 0 and buf.getvalue().split() == ["800", "790"]


def page_request():
    """_fetch_page's request, captured on the wire (no forge involved): it
    must name the ListPackages route, the page number and the token; a 404 —
    which is what the forge answers at /{type}/{name} — must reach the caller
    and print one stderr line naming the URL; and a not-JSON body must raise.
    The fake answers exactly the routes Forgejo serves under
    /packages/{owner} (GET /, the list) and 404s everything else."""
    import urllib.error
    import urllib.request as ur
    from email.message import Message
    from urllib.parse import urlparse
    real = ur.urlopen
    seen = []
    wire_err = io.StringIO()

    def fake_open(url, data=None, timeout=None, **kw):
        seen.append(url)
        if urlparse(url.full_url).path != "/api/v1/packages/org":
            raise urllib.error.HTTPError(url.full_url, 404, "Not Found", Message(), None)
        return _Resp(json.dumps(_page2).encode() if len(seen) == 1 else b"not json")

    try:
        ur.urlopen = fake_open
        ok = False
        try:
            with contextlib.redirect_stderr(wire_err):
                ok = ledger_sweep._fetch_page("http://forge.invalid/api/v1/packages/org",
                                              "hw-ci-ledgers", 3, "TOK") == _page2
        except urllib.error.HTTPError:
            pass
        broken_raises = False
        try:
            with contextlib.redirect_stderr(wire_err):
                ledger_sweep._fetch_page("http://forge.invalid/api/v1/packages/org", "hw-ci-ledgers", 1, "TOK")
        except ValueError:
            broken_raises = True
        except urllib.error.HTTPError:
            pass
    finally:
        ur.urlopen = real
    req = seen[0]
    return (ok and broken_raises
            and req.full_url.startswith("http://forge.invalid/api/v1/packages/org?")
            and "type=generic" in req.full_url and "q=hw-ci-ledgers" in req.full_url
            and "page=3" in req.full_url
            and req.get_header("Authorization") == "token TOK"
            and "http://forge.invalid/api/v1/packages/org" in wire_err.getvalue())


class _Resp:
    """a urlopen response small enough to spy on: one body, no socket."""

    def __init__(self, body):
        self._body = body

    def read(self):
        return self._body

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


def cli_token_from_env():
    """the CLI's token channel (est-mwm7b.13 MERGE-2): the step env named by
    TOKEN_ENV, and no argv channel for it at all — the helper has no option that
    takes the secret on the command line, because argv sits in
    /proc/<pid>/cmdline, readable by every same-uid process for the helper's
    whole life, which is the exposure the review named."""
    import urllib.request as ur
    seen = []

    def spy(req, data=None, timeout=None, **kw):
        seen.append(req)
        return _Resp(b"[]")

    real = ur.urlopen
    saved = os.environ.get(ledger_sweep.TOKEN_ENV)
    api = "http://forge.invalid/api/v1/packages/org"
    try:
        ur.urlopen = spy
        os.environ[ledger_sweep.TOKEN_ENV] = "ENVTOK"
        buf = io.StringIO()
        rc = ledger_sweep.main(["--api", api, "--name", "hw-ci-ledgers"], now=_now, out=buf)
        argv_refused = False
        try:
            ledger_sweep.main(["--api", api, "--name", "hw-ci-ledgers", "--token", "ARGVSEEN"],
                              now=_now, out=buf)
        except SystemExit:
            argv_refused = True
    finally:
        ur.urlopen = real
        if saved is None:
            os.environ.pop(ledger_sweep.TOKEN_ENV, None)
        else:
            os.environ[ledger_sweep.TOKEN_ENV] = saved
    return (rc == 0 and len(seen) == 1 and argv_refused
            and all(r.get_header("Authorization") == "token ENVTOK" for r in seen))


def non_list_page():
    """a forge that answers 200 with a non-list body — an error route's
    {"message": …} — ends the sweep on that page with one stderr line, instead of
    being paged to the bound and reported with the long-store warning as if the
    store were merely big (est-mwm7b.13 MERGE-3)."""
    calls, err = [], io.StringIO()

    def fetch(page):
        calls.append(page)
        return {"message": "Not Found"}

    with contextlib.redirect_stderr(err):
        got = ledger_sweep.stale_versions(fetch, "hw-ci-ledgers", _now)
    return got == [] and calls == [1] and "non-list" in err.getvalue()


def name_is_encoded():
    """the name the sweep filters on is percent-encoded into `q`, so a space or a
    slash in a name (were one ever to come from config) cannot reshape the query
    (est-mwm7b.13 MERGE-3)."""
    import urllib.request as ur
    seen = []

    def spy(req, *args, **kw):
        seen.append(req)
        return _Resp(b"[]")

    real = ur.urlopen
    try:
        ur.urlopen = spy
        rows = ledger_sweep._fetch_page("http://forge.invalid/api/v1/packages/org",
                                        "a b/c", 1, "TOK")
    finally:
        ur.urlopen = real
    return (rows == [] and len(seen) == 1 and "q=a%20b%2Fc" in seen[0].full_url
            and " " not in seen[0].full_url)


def empty_sweep_silent():
    """a sweep with nothing stale writes zero bytes, so the workflow's
    `while read -r v` loop runs zero times instead of firing `drop : 404`."""
    import threading
    from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

    class Forge(BaseHTTPRequestHandler):
        def log_message(self, format, *args):
            pass

        def do_GET(self):
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(b"[]")

    srv = ThreadingHTTPServer(("127.0.0.1", 0), Forge)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    buf = io.StringIO()
    try:
        rc = ledger_sweep.main(["--api", f"http://127.0.0.1:{srv.server_port}/api/v1/packages/org",
                                "--name", "hw-ci-ledgers"], now=_now, out=buf)
    finally:
        srv.shutdown()
        srv.server_close()
    return rc == 0 and buf.getvalue() == ""


SWEEP_LEGS = [
    ("the sweep pages until an empty page, and reports a version once",
     lambda: (lambda sink: ledger_sweep.stale_versions(fake_store({1: _rows, 2: _page2}, sink),
                                                       "hw-ci-ledgers", _now) == ["800", "790"]
              and sink == [1, 2, 3])([])),
    ("the sweep stops at the first empty page, without asking for another",
     lambda: (lambda sink: ledger_sweep.stale_versions(fake_store({}, sink), "hw-ci-ledgers", _now) == []
              and sink == [1])([])),
    ("the sweep is bounded, and reports a repeated version once, when the forge "
     "ignores the page parameter",
     lambda: (ledger_sweep.stale_versions(fake_unpaged(_rows, _calls), "hw-ci-ledgers",
                                          _now, max_pages=3) == ["800"] and _calls == [1, 2, 3])),
    ("the sweep's page fetch names the ListPackages URL, the page number and the forge token",
     page_request),
    ("the sweep's CLI pages the ListPackages route end to end and prints one stale version per line", cli_sweep),
    ("the sweep's CLI reads its forge token from the step env and refuses it on argv", cli_token_from_env),
    ("a non-list page stops the sweep on that page, visibly, without paging to the bound", non_list_page),
    ("the sweep percent-encodes the package name it filters on", name_is_encoded),
    ("the sweep's CLI prints nothing when no version is stale — an empty line would fire "
     "one DELETE with an empty version (est-mwm7b.20 L-1)", empty_sweep_silent),
]
if hasattr(ledger_sweep, "stale_versions") and hasattr(ledger_sweep, "main"):
    for _name, _leg in SWEEP_LEGS:
        try:
            _ok = bool(_leg())
        except Exception as _err:  # a leg that raises has not pinned its claim
            _ok, _name = False, f"{_name} — raised {type(_err).__name__}: {_err}"
        check(_name, _ok)
else:
    for _name, _leg in SWEEP_LEGS:
        check(_name, False, "ledger_sweep.py reads one page: no paged reader, no CLI entry point")
SWEEP = "Sweep ledgers older than a day"
check("gates sweeps with the forge-only helper, paging the list and handing the token by env",
      "python3 .forgejo/scripts/ledger_sweep.py --api" in run_text(one_step(ci, SWEEP))
      and "--token" not in run_text(one_step(ci, SWEEP))
      and re.search(r"^ {10}FJ: \$\{\{ secrets\.FJ_LEDGER_TOKEN \}\}$", one_step(ci, SWEEP), re.M) is not None
      and "pkgs.json" not in ci)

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

check("the PR-tag audit reads this forge's PRs with the job token, not a GitHub token",
      re.search(r'^\s+FORGE_TOKEN: \$\{\{ github\.token \}\}$', ci, re.M) is not None
      and 'pr_tag_audit.py --repo "$GITHUB_REPOSITORY" --forge "$GITHUB_SERVER_URL"' in ci
      and "GH_TOKEN" not in ci and "GH_READ_TOKEN" not in ci)
check("the image push logs in as the token's own user",
      re.search(r"^\s+REGISTRY_USER: hwci-publish$", img, re.M) is not None and "forge_api_bot" not in img + ci)
_push = one_step(img, "Build and push")
# B2 (est-mwm7b.3 F5): the old exclusion pinned `^ {4}REGISTRY_TOKEN:`, but the
# job's env keys sit at 6 spaces, so it could never fire. The file must hold
# exactly one REGISTRY_TOKEN key, and it must sit in the push step's env.
check("the image push holds its registry token only in the step that uses it",
      re.search(r"^ {8}env:$", _push, re.M) is not None
      and re.search(r"^ {10}REGISTRY_TOKEN: \$\{\{ secrets\.FJ_PACKAGES_TOKEN \}\}$", _push, re.M) is not None
      and len(re.findall(r"^ *REGISTRY_TOKEN:", img, re.M)) == 1)

# est-mwm7b.14 option (a), owner-approved 2026-12-16: the org-wide packages
# token (hwci-publish, write on every package under the org) stays in
# ci-image.yml, whose job runs no suite code; the shard workflow names only the
# ledger-only package token, and only in the four steps that spend it, so PR
# code run by a suite cannot write or delete any other package.
LEDGER_TOKEN = "FJ_LEDGER_TOKEN"
LEDGER_STEPS = (PUBLISH, FETCH, DROP, SWEEP)


def ledger_token_offences(ci_text, img_text):
    """why the token split is not the approved one, as a list (empty = split)."""
    bad = []
    named = SECRET_NAME.findall(ci_text)
    img_named = SECRET_NAME.findall(img_text)
    if "FJ_PACKAGES_TOKEN" in named:
        bad.append("ci.yml still names the org-wide packages token")
    if LEDGER_TOKEN in img_named:
        bad.append("ci-image.yml names the ledger-only token")
    if named != [LEDGER_TOKEN] * len(LEDGER_STEPS):
        bad.append(f"ci.yml names {named!r}, want only {LEDGER_TOKEN} in {list(LEDGER_STEPS)}")
    for step in LEDGER_STEPS:
        if not re.search(rf"^ {{10}}FJ: \$\{{\{{ secrets\.{LEDGER_TOKEN} \}}\}}$",
                         one_step(ci_text, step), re.M):
            bad.append(f"{step}: no 10-space FJ env handing the ledger token")
    return bad


check("the token split: ci.yml names only the ledger-only token in the four steps that spend it, "
      "and ci-image.yml alone keeps the org-wide packages token",
      not ledger_token_offences(ci, img), "; ".join(ledger_token_offences(ci, img)))
_org_back = ci.replace(f"secrets.{LEDGER_TOKEN}", "secrets.FJ_PACKAGES_TOKEN", 1)
_ledger_in_img = img.replace("secrets.FJ_PACKAGES_TOKEN", f"secrets.{LEDGER_TOKEN}", 1)
# est-mwm7b.20 item 1: the ledger token is never a command-line argument. `$FJ` may
# appear only in the curl config header that rides stdin (`header = "Authorization:
# token $FJ"`), because argv sits in the process's cmdline listing readable by every
# same-uid process for the command's whole life.
FJ_CONFIG_LINE = re.compile(r'^header = "Authorization: token \$\{?FJ\}?"$')


def argv_token_offences(text):
    """`$FJ` on a command line in a ledger-token step, as a list (empty = stdin only)."""
    bad = []
    for step in LEDGER_STEPS:
        for line in run_text(one_step(text, step)).split("\n"):
            if line.strip().startswith("#"):
                continue                      # a comment is not a command line
            if "$FJ" in line or "${FJ}" in line:
                if FJ_CONFIG_LINE.match(line.strip()) is None:
                    bad.append(f"{step}: $FJ on a line that is not a curl stdin config header "
                               f"({line.strip()[:80]})")
    return bad


check("no ledger-token step puts $FJ on any argv: the header rides curl's stdin config only "
      "(est-mwm7b.20 item 1)",
      not argv_token_offences(ci), "; ".join(argv_token_offences(ci)))
_ARGV_MUTANT = ci.replace('fj -s -o /dev/null -X DELETE "$URL" || true',
                          'curl -s -o /dev/null -X DELETE -H "Authorization: token $FJ" "$URL" || true', 1)
check("…and the argv pin has teeth: a `-H \"Authorization: token $FJ\"` curl call reddens it",
      _ARGV_MUTANT != ci and any("not a curl stdin config header" in o
                                 for o in argv_token_offences(_ARGV_MUTANT)))
check("…and the split pin has teeth: the shard publish step back on the org-wide token, "
      "or the ledger token in ci-image.yml, each reddens it",
      _org_back != ci and any("org-wide" in o for o in ledger_token_offences(_org_back, img))
      and _ledger_in_img != img
      and any("ci-image.yml" in o for o in ledger_token_offences(ci, _ledger_in_img)))

sys.path.insert(0, str(ROOT / "scripts"))
import make_public  # noqa: E402
check("publish tree excludes .forgejo/",
      make_public.excluded(".forgejo/workflows/ci.yml") and make_public.excluded(".forgejo/image/Dockerfile"))

# The guard's own width, measured by running THIS file against made trees (the
# nested runs all end at the guard, so these legs cannot recurse): outside a
# checkout with the lane absent it must SKIP rc 0; inside a checkout missing
# only ci-image.yml it must FAIL rc 1 — a deleted workflow file cannot launder
# itself into the publish skip; and a run whose checkout key is flipped to
# `if False:` must skip, so the middle FAIL is proven to ride the key and not
# an incidental crash (est-mwm7b.13 FU-5).
import shutil as _shutil  # noqa: E402
import subprocess as _subprocess  # noqa: E402

_SELF = Path(__file__).resolve()
_self_src = _SELF.read_text(encoding="utf-8")


def _guard_run(root, src):
    (root / "tests").mkdir(parents=True, exist_ok=True)
    (root / "tests" / _SELF.name).write_text(src, encoding="utf-8")
    r = _subprocess.run([sys.executable, str(root / "tests" / _SELF.name)],
                        capture_output=True, text=True, timeout=120)
    return r.returncode, r.stdout


def _lane_tree(root):
    (root / ".git").mkdir(parents=True)
    (root / ".forgejo" / "workflows").mkdir(parents=True)
    _shutil.copy2(CI, root / ".forgejo" / "workflows" / "ci.yml")  # ci-image.yml absent
    return root


with tempfile.TemporaryDirectory() as _td:
    _t_pub = _guard_run(Path(_td) / "publish", _self_src)            # no .git, no .forgejo/
    _t_chk = _guard_run(_lane_tree(Path(_td) / "checkout"), _self_src)
    _mut_src = _self_src.replace('    if (ROOT / ".git").exists():', "    if False:", 1)
    _t_mut = _guard_run(_lane_tree(Path(_td) / "guard-mutant"), _mut_src)
check("the publish tree still skips (no .git, no .forgejo/: SKIP, rc 0)",
      _t_pub[0] == 0 and _t_pub[1].startswith("SKIP"), f"rc={_t_pub[0]} out={_t_pub[1][:80]!r}")
check("…and a checkout missing a workflow file reddens instead of skipping (FU-5)",
      _t_chk[0] == 1 and _t_chk[1].startswith("FAIL"), f"rc={_t_chk[0]} out={_t_chk[1][:80]!r}")
check("…and that red rides the checkout key: the same tree with the key flipped to `if False:` skips green",
      _t_mut[0] == 0 and _t_mut[1].startswith("SKIP"), f"rc={_t_mut[0]} out={_t_mut[1][:80]!r}")

# est-mwm7b.13 FU-6: the sweep's docstring line 1 read "ledger-ledger versions".
check("the sweep docstring names the ledger once", "ledger-ledger" not in (ledger_sweep.__doc__ or ""))

# Local parity must not treat a successful dispatcher as proof that CI completed,
# and its portable commands must be rendered from the marked Forgejo steps. Exercise
# the real wrapper with a private fake crun; it records, but never executes, payload.
def _parity_fixture(root):
    for rel in ("ci/ci-parity.sh", "ci/workflow_mirror.py", "ci/parity_cache.py",
                "ci/github-ci.yml.in", "ci/local-job.sh.in", ".forgejo/workflows/ci.yml"):
        src = ROOT / rel
        if src.is_file():
            dst = root / rel
            dst.parent.mkdir(parents=True, exist_ok=True)
            _shutil.copy2(src, dst)
    fakebin = root.parent / "fakebin"
    fakebin.mkdir(parents=True, exist_ok=True)
    fake_crun = fakebin / "crun"
    fake_crun.write_text(
        '#!/bin/sh\n'
        'for last do :; done\n'
        'printf "%s" "$last" > "$PARITY_CAPTURE"\n'
        'printf "%s" "$FAKE_CRUN_OUTPUT"\n'
        'exit "$FAKE_CRUN_RC"\n', encoding="utf-8")
    fake_crun.chmod(0o755)
    return fakebin


def _parity_dispatch(root, fakebin, capture, output="", status=0):
    env = {
        "HOME": str(capture.parent / "home"),
        "HERMES_HOME": str(capture.parent / "hermes"),
        "TMPDIR": str(capture.parent / "tmp"),
        "WF_RUNS_ROOT": str(capture.parent / "runs"),
        "PATH": f"{fakebin}:/opt/hermes/.venv/bin:/usr/local/bin:/usr/bin:/bin",
        "PYTHONPATH": "/opt/hermes",
        "PYTHONDONTWRITEBYTECODE": "1",
        "PARITY_CAPTURE": str(capture),
        "FAKE_CRUN_OUTPUT": output,
        "FAKE_CRUN_RC": str(status),
    }
    for key in ("HOME", "HERMES_HOME", "TMPDIR", "WF_RUNS_ROOT"):
        Path(env[key]).mkdir(parents=True, exist_ok=True)
    return _subprocess.run(["bash", "ci/ci-parity.sh"], cwd=root, env=env,
                           capture_output=True, text=True, timeout=30)


with tempfile.TemporaryDirectory() as _parity_tmp:
    _parity_home = Path(_parity_tmp)
    _parity_root = _parity_home / "fixture"
    _parity_root.mkdir()
    _parity_bin = _parity_fixture(_parity_root)
    _capture_before = _parity_home / "payload-before.sh"
    _no_marker = _parity_dispatch(_parity_root, _parity_bin, _capture_before)
    _source = _parity_root / ".forgejo/workflows/ci.yml"
    _source_text = _source.read_text(encoding="utf-8")
    _portable = 'python3 scripts/make_public.py "$(mktemp -d)/public-tree"'
    _changed = 'python3 scripts/make_public.py "$(mktemp -d)/changed-public-tree"'
    _changed_source = _source_text.replace(_portable, _changed, 1)
    _mutation_unique = _changed_source != _source_text and _source_text.count(_portable) == 1
    if _mutation_unique:
        _source.write_text(_changed_source, encoding="utf-8")
    _capture_after = _parity_home / "payload-after.sh"
    _mutated = _parity_dispatch(_parity_root, _parity_bin, _capture_after,
                                output="CI_PARITY=GREEN\n")
    _before_payload = _capture_before.read_text(encoding="utf-8") if _capture_before.exists() else ""
    _after_payload = _capture_after.read_text(encoding="utf-8") if _capture_after.exists() else ""
check("transport-only success without CI_PARITY=GREEN fails closed",
      _no_marker.returncode != 0 and "CI_PARITY" in (_no_marker.stderr + _no_marker.stdout),
      f"rc={_no_marker.returncode}")
check("mutating a portable Forgejo command changes the dispatched local job",
      _mutation_unique and _mutated.returncode == 0 and _before_payload != _after_payload
      and "changed-public-tree" in _after_payload,
      f"mutation={_mutation_unique} dispatch_rc={_mutated.returncode}")

print(f"FAILS: {', '.join(fails) if fails else 'none'}")
sys.exit(1 if fails else 0)
