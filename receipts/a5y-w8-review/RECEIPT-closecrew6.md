# ASTRA REVIEW W8 — closecrew6 tail re-measurement (bd_2026-11-13-a5y)

Candidate: 93701e631ca00b84c73d89bec4f900504c2d320b (plugin repo hermes-workflows, version 1.4.13).
Ran fresh 2026-11-30T04:3xZ on the estate seat (closecrew6-tail run 20261130-034145, crew.12).
Supersedes nothing: this is the third independent measurement of the deterministic legs at this
candidate (closecrew5 laps 2026-11-29 recorded d4911db9 then a353aac0; see
ship20/closecrew5/a5y@02d3e7650ed0ca590d01a21744723f36acdb8549).

Verdict: W8 stays OPEN (legitimate pend). Reviewer may not accept the wave while the live
blocking edge and the worker's version-pin requirement are unsatisfiable at this exact source.

## Legs MEASURED GREEN at this candidate (fresh this lap)

- Deterministic double pack, clean worktree at 93701e63:
    SOURCE_DATE_EPOCH=1764000000 \
    HERMES_WF_PACK_COMMIT=93701e631ca00b84c73d89bec4f900504c2d320b \
    HERMES_WF_PACK_REPO=jacobhausler/hermes-workflows \
    python3 scripts/pack.py --output a5y-c6-z{1,2}.zip
  -> both archives sha256 a353aac0d3b4994601da45f33b2812d78a3a407597eca3241246dc919c9cd705
     (byte-identical, 575 source files, 577 ZIP entries incl. SHA256SUMS + install.json;
     .sha256 sidecars match). Identical to the closecrew5 lap-2 hash => cross-lap
     reproducibility holds with the same repo/epoch pins.
- Internal ledger: `sha256sum -c SHA256SUMS` at the unpacked root -> checked=575 verified=575
  bad=0 (575 rows).
- install.json four-field provenance honest:
    {"version":"1.4.13","source_commit":"93701e631ca00b84c73d89bec4f900504c2d320b",
     "packaged_at":"2025-11-24T16:00:00+00:00","source_repo":"jacobhausler/hermes-workflows"}
- Exec bits: ZIP stores 4 exec entries; mode-preserving extract restored 4/4 executable.
- Named pack gates AT THE UNPACKED ROOT (hermes-workflows-1.4.13/):
    python3 tests/test_packaging.py        -> ALL PASS, rc=0 (incl. import-closure pin)
    python3 tests/test_release_zip_1nkx.py -> ALL PASS, rc=0
    python3 tests/test_version_truth_159.py-> ALL PASS, rc=0

## Legs NOT-YET at this candidate (the true pend; fresh this lap)

- Live blocking edge bd_2026-11-13-s20-final-rc-check: in_progress (assignee hermes; lease
  expired 2026-11-29T20:25:44Z). Its frontier as read 2026-11-30T04:33Z:
  s20-package-unpack in_progress (lease expired 2026-11-29T13:59:22Z);
  s20-launch-audit OPEN; s20-poteto-replay OPEN; s20-trials-heldout OPEN.
- Worker bd_2026-11-13-35f ("2.0.0 reproducible pack and provenance receipt") OPEN, unassigned,
  behind bd_2026-11-13-bsb (ASTRA REVIEW W7, in_progress, lease expired 2026-11-29T23:21:51Z).
- W8/35f acceptance needs the tree to declare 2.0.0: plugin.yaml at 93701e63 measures
  `version: 1.4.13` (line 2) and the pack dir name carries 1.4.13; ship-2.0/package.json
  does not exist at 93701e63 nor at the unpacked root (ls rc=2). Unreachable at this
  candidate by construction — the board must advance the pin (or amend 35f) before W8 can close.
- Packaged-suite 479-case run at unpacked root was NOT re-run this lap; closecrew5's
  classification stands (442/479 green; 21 deterministic ENOENT from unpackaged test
  fixtures + 16 load flakes/timeout). It is downstream of the version-pin gate either way.

## Disposition

One-line gap comment posted on bd_2026-11-13-a5y (leave open, no force-close). Review closes
only after s20-final-rc-check lands and verified workers (35f first: needs 2.0.0-pin build +
ship-2.0/package.json + green packaged suite incl. the fixture-membership fix) close on receipts.
