# ASTRA REVIEW W8 — closecrew5-wide crew.12 re-measurement (bd_2026-11-13-a5y)

Candidate: 93701e631ca00b84c73d89bec4f900504c2d320b (plugin repo hermes-workflows, version 1.4.13).
Ran fresh 2026-11-29 on the estate seat, under the closecrew5-wide convoy (machine loaded).

Verdict: W8 stays OPEN (legitimate pend). Worker bd_2026-11-13-35f and this review both
pend on facts this candidate cannot supply; no force-close.

## Legs that MEASURE GREEN at the candidate

- Deterministic double pack (clean worktree at 93701e6):
    SOURCE_DATE_EPOCH=1764000000 HERMES_WF_PACK_COMMIT=93701e6... HERMES_WF_PACK_REPO=<owner/repo> \
      python3 scripts/pack.py --output zipN.zip   # x2
  -> both archives sha256 d4911db9a411b0710d45511dc74de46beac905d0e5d0f975c1428e1521df154e
     (byte-identical, 575 source files; .sha256 sidecars match their archives).
- Internal ledger: SHA256SUMS 575/575 rows verified against unpacked bytes, 0 mismatches.
- install.json four-field provenance present and honest:
    {version: "1.4.13", source_commit: "93701e631ca00b84c73d89bec4f900504c2d320b",
     packaged_at: <pinned via SOURCE_DATE_EPOCH>, source_repo: <echoed pin>}
  (NOTE: version must be 2.0.0 for W8 acceptance — the tree does not yet declare it.)
- Exec bits: ZIP stores 0755 on the 4 EXECUTABLE_FILES entries; mode-preserving extract
  restores them (shipped INSTALL.md trap: python -m zipfile -e silently drops modes —
  the first suite attempt under such an unpack red-cascaded on spawn PermissionError).
- The three named pack gates pass AT THE UNPACKED ROOT:
    python3 tests/test_packaging.py         -> ALL PASS (incl. import-closure pin)
    python3 tests/test_release_zip_1nkx.py  -> ALL PASS
    python3 tests/test_version_truth_159.py -> ALL PASS

## Legs that MEASURE NOT-YET (the true pend)

- Worker artifact ship-2.0/package.json: does not exist at 93701e6
  (git show 93701e6:ship-2.0/package.json -> path does not exist).
- Packaged suite at the unpacked, mode-preserved root (8-shard matrix + ledger merge):
    python3 scripts/suite.py . shards/I --shard I/8   # I=0..7
    python3 scripts/suite.py . merged --merge shards/0 ... shards/7
  -> TOTAL 479, GREEN 442, RED 37 (exit-1 x36, timeout x1).
  Classification: 21 deterministic ENOENT — shipped tests executing unpackaged helpers
  (tests/fixtures/11-*.py, tests/11-golden-solo.py, tests/ship20-cj2-*.py,
   tests/golden_solo/, docs/runtime, receipts/workflow-mechanic/admission-104.json),
  the est-4vnq finding-4 shape; 16 load flakes/timeout (serial isolated re-run of the
  run-1 reds cleared the majority under convoy load). The ENOENT class alone keeps the
  packaged suite non-green.
- Live blocking edge: bd_2026-11-13-s20-final-rc-check (OPEN; its own frontier:
  s20-package-unpack in_progress, s20-launch-audit / s20-poteto-replay /
  s20-trials-heldout OPEN).
- bd_2026-11-13-35f (W8 worker, OPEN) is blocked by bd_2026-11-13-bsb (ASTRA REVIEW W7,
  in_progress on a sibling closecrew5 lane); its acceptance requires install.json
  version=2.0.0 at the release pin — unreachable while plugin.yaml declares 1.4.13.

## Disposition

Gap comment posted on bd_2026-11-13-a5y (leave open, no force-close). Review closes only
after final-rc-check, closing verified workers first (35f needs a 2.0.0-pin build +
ship-2.0/package.json + a green packaged suite — the fixture-membership gap above is the
first thing that lane must clear).
