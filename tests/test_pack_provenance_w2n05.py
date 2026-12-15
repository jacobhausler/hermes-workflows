"""w2N-05 (gauntlet-2): pack provenance is DERIVED from a clean pack surface,
not asserted from an ambient HEAD.

The failure this pins: collect_sources() reads working-tree bytes while
_source_commit() stamps `git rev-parse HEAD`, so two identically dirtied
clones build byte-identical, identically mis-stamped zips — byte-identity is
determinism evidence, not provenance. The gate: build() refuses unless
`git status --porcelain` over the declared pack surface is empty, with the
documented waiver HERMES_WF_PACK_ALLOW_DIRTY.

Legs U1-U8 drive the gate predicate against scratch git repos (hermetic:
config isolation, no dependence on this checkout's state); E-legs drive the
real scripts/pack.py subprocess at this checkout and branch on whether git
answers here (a git checkout must gate tracked dirt; an unpacked ZIP root has
no claim to gate and must still build). RED at the base commit: no refusal path
exists before this fix.

hwsep-qo3 note: membership is now the Git index minus a denylist, so an
UNTRACKED file is never a candidate and never changes a ZIP byte. The untracked
legs assert that law directly (not a removed check: the old "globs would
swallow it" premise no longer exists).
"""
from __future__ import annotations

import importlib.util
import json
import os
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent

ok = True


def check(label: str, condition: bool, detail: str = "") -> None:
    global ok
    print(("PASS " if condition else "FAIL ") + label
          + ("" if condition or not detail else f"  {detail[:400]}"))
    ok = ok and bool(condition)


def skip(label: str, reason: str) -> None:
    print(f"SKIP {label} ({reason})")


spec = importlib.util.spec_from_file_location("pack_w2n05", ROOT / "scripts/pack.py")
assert spec and spec.loader
pack = importlib.util.module_from_spec(spec)
spec.loader.exec_module(pack)

GIT_ENV = {**os.environ,
           "HOME": "/nonexistent-w2n05",
           "GIT_CONFIG_GLOBAL": "/dev/null",
           "GIT_CONFIG_SYSTEM": "/dev/null"}


def git(repo: Path, *args: str) -> subprocess.CompletedProcess:
    return subprocess.run(["git", "-C", str(repo), *args], env=GIT_ENV,
                          capture_output=True, text=True, timeout=30)


def scratch_repo(tmp: Path) -> Path:
    repo = tmp / "repo"
    repo.mkdir(parents=True)
    assert git(repo, "init", "-q").returncode == 0
    (repo / "tests").mkdir()
    (repo / "tests" / "test_a.py").write_text("committed\n", encoding="utf-8")
    (repo / "plugin.yaml").write_text("version: 0.0.1\n", encoding="utf-8")
    git(repo, "add", ".")
    r = git(repo, "-c", "user.name=w2n05", "-c", "user.email=w2n05@example.invalid",
            "commit", "-q", "-m", "seed")
    assert r.returncode == 0, r.stderr
    return repo


FAKE_SHA = "0" * 39 + "f"
PREV_OVERRIDE = os.environ.pop("HERMES_WF_PACK_ALLOW_DIRTY", None)
try:
    with tempfile.TemporaryDirectory(prefix=".tmp-w2n05-", dir=HERE) as td:
        tmp = Path(td)

        # ---- U1: committed surface answers clean; the gate proceeds ----------
        repo = scratch_repo(tmp)
        check("U1 clean pack surface answers [] (stamp derivable)",
              pack._dirty_pack_surface(repo) == [])
        check("U2 gate proceeds on a clean scratch surface",
              pack.clean_gate_refusal(FAKE_SHA, root=repo) is None)

        # ---- U3: tracked pack-surface edit refuses, naming the path ----------
        (repo / "tests" / "test_a.py").write_text("dirtied\n", encoding="utf-8")
        refusal = pack.clean_gate_refusal(FAKE_SHA, root=repo)
        check("U3 modified tracked surface file refuses and names it",
              refusal is not None and "tests/test_a.py" in (refusal or "")
              and FAKE_SHA in (refusal or ""), repr(refusal))

        # ---- U4: the documented waiver lets the same dirt through ------------
        os.environ["HERMES_WF_PACK_ALLOW_DIRTY"] = "1"
        check("U4 HERMES_WF_PACK_ALLOW_DIRTY=1 waives the gate",
              pack.clean_gate_refusal(FAKE_SHA, root=repo) is None)
        os.environ["HERMES_WF_PACK_ALLOW_DIRTY"] = "0"
        check("U4b override='0' does NOT waive (opt-in stays explicit)",
              pack.clean_gate_refusal(FAKE_SHA, root=repo) is not None)
        os.environ.pop("HERMES_WF_PACK_ALLOW_DIRTY")

        # ---- U5: untracked bytes are never candidates (index membership) ------
        # hwsep-qo3 replaced the include-glob surface with index-minus-denylist:
        # an untracked file cannot enter member_paths() at all, so it cannot
        # change a ZIP byte and must NOT gate. The pre-qo3 leg asserted the
        # opposite (globs would swallow it); that assertion is now false by
        # construction, not merely inconvenient.
        git(repo, "checkout", "--", "tests/test_a.py")
        (repo / "tests" / "test_untracked.py").write_text("swallowed\n", encoding="utf-8")
        check("U5 untracked file is not a member and does not gate",
              "tests/test_untracked.py" not in pack._candidate_paths(repo)
              and pack.clean_gate_refusal(FAKE_SHA, root=repo) is None,
              repr(pack.clean_gate_refusal(FAKE_SHA, root=repo)))

        # ---- U5b: the same file GATED (staged) does gate ----------------------
        git(repo, "add", "tests/test_untracked.py")
        refusal = pack.clean_gate_refusal(FAKE_SHA, root=repo)
        check("U5b staging that file turns it into a member whose dirt refuses",
              "tests/test_untracked.py" in pack._candidate_paths(repo)
              and refusal is not None and "tests/test_untracked.py" in (refusal or ""),
              repr(refusal))
        git(repo, "rm", "--cached", "-f", "-q", "tests/test_untracked.py")

        # ---- U6: dirt OUTSIDE the pack surface never gates --------------------
        (repo / "tests" / "test_untracked.py").unlink()
        (repo / "notes.txt").write_text("off-surface\n", encoding="utf-8")
        (repo / "docs").mkdir()
        (repo / "docs" / "scratch-note.md").write_text("off-surface\n", encoding="utf-8")
        check("U6 dirt that cannot change a ZIP byte does not gate",
              pack.clean_gate_refusal(FAKE_SHA, root=repo) is None
              and "notes.txt" not in str(pack._dirty_pack_surface(repo)))

        # ---- U7: deleted tracked surface file refuses (ZIP would lack it) ----
        (repo / "notes.txt").unlink()
        (repo / "docs" / "scratch-note.md").unlink()
        (repo / "tests" / "test_a.py").unlink()
        refusal = pack.clean_gate_refusal(FAKE_SHA, root=repo)
        check("U7 deleted tracked surface file refuses and names it",
              refusal is not None and "tests/test_a.py" in (refusal or ""),
              repr(refusal))

    # ---- U8: git cannot answer -> no gate, both stamp shapes ------------------
    with tempfile.TemporaryDirectory(prefix=".tmp-w2n05-nogit-", dir=HERE) as td2:
        missing = Path(td2) / "not-a-repo"  # git cannot even cd there
        check("U8 git-unanswerable proceeds (no claim, no refusal)",
              pack._dirty_pack_surface(missing) is None
              and pack.clean_gate_refusal(FAKE_SHA, root=missing) is None
              and pack.clean_gate_refusal("unknown", root=missing) is None)

    # ---- E legs: the real builder at this checkout -----------------------------
    head = subprocess.run(["git", "-C", str(ROOT), "rev-parse", "HEAD"],
                          env=GIT_ENV, capture_output=True, text=True)
    is_git = head.returncode == 0 and pack._dirty_pack_surface(ROOT) is not None
    fixture = ROOT / "tests" / "test_w2n05_e2e_fixture.py"
    fixture.write_text("# transient w2N-05 e2e dirt fixture (untracked by design)\n",
                       encoding="utf-8")
    try:
        with tempfile.TemporaryDirectory(prefix=".tmp-w2n05-e2e-", dir=HERE) as td3:
            out = Path(td3) / "pkg.zip"
            env = {**os.environ, "HERMES_WF_PACK_REPO": "octo/fake-workflows"}
            result = subprocess.run(
                [sys.executable, str(ROOT / "scripts" / "pack.py"),
                 "--output", str(out)],
                cwd=ROOT, env=env, capture_output=True, text=True, timeout=300)
            if is_git:
                # hwsep-qo3: membership is the Git index, so an untracked file
                # under the old glob surface cannot be swallowed into the ZIP at
                # all — the honest e2e claim is "builds, and the untracked bytes
                # are absent", not "refuses". The refusal path for REAL dirt is
                # U3/U4 in-process over the same predicate build() calls.
                check("E1 untracked pack-surface file is not a candidate and does not gate",
                      "tests/test_w2n05_e2e_fixture.py" not in pack._candidate_paths(ROOT)
                      and pack.clean_gate_refusal(FAKE_SHA, root=ROOT) is None)
                check("E2 the real builder builds with untracked residue present",
                      result.returncode == 0 and out.exists(),
                      (result.stdout + result.stderr)[-400:])
                with zipfile.ZipFile(out) as archive:
                    names = archive.namelist()
                check("E3 untracked bytes are absent from the archive (index membership only)",
                      not any(n.endswith("test_w2n05_e2e_fixture.py") for n in names))
            else:
                check("E1 unpacked root (git cannot answer, no pin) builds",
                      result.returncode == 0 and out.exists(),
                      (result.stdout + result.stderr)[-400:])
                with zipfile.ZipFile(out) as archive:
                    rec = json.loads(archive.read(
                        f"hermes-workflows-{pack.VERSION}/install.json"))
                check("E2 unpacked root stamps the honest 'unknown', never a stray HEAD",
                      rec["source_commit"] == "unknown", repr(rec))

            # ---- E5: clean-tree build stamps HEAD OF THE BUILT TREE ITSELF ----
            fixture.unlink()
            surface = pack._dirty_pack_surface(ROOT)
            if not is_git:
                skip("E5", "unpacked root — covered by the unpacked leg above")
            elif surface:
                skip("E5", f"checkout has other pack-surface dirt: {surface[:5]}")
            else:
                out2 = Path(td3) / "clean.zip"
                result = subprocess.run(
                    [sys.executable, str(ROOT / "scripts" / "pack.py"),
                     "--output", str(out2)],
                    cwd=ROOT, env=env, capture_output=True, text=True, timeout=300)
                check("E5 clean surface: pack.py exits 0",
                      result.returncode == 0,
                      (result.stdout + result.stderr)[-400:])
                if result.returncode == 0:
                    with zipfile.ZipFile(out2) as archive:
                        rec = json.loads(archive.read(
                            f"hermes-workflows-{pack.VERSION}/install.json"))
                    check("E6 the stamp equals the HEAD of the built tree (derived)",
                          rec["source_commit"] == head.stdout.strip(), repr(rec))
    finally:
        fixture.unlink(missing_ok=True)
finally:
    if PREV_OVERRIDE is not None:
        os.environ["HERMES_WF_PACK_ALLOW_DIRTY"] = PREV_OVERRIDE

print("ALL PASS" if ok else "FAILURES")
sys.exit(0 if ok else 1)
