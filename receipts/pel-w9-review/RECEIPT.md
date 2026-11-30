# ASTRA REVIEW W9 — closecrew5-wide crew.11 re-measurement (bd_2026-11-13-pel)

Candidate: 93701e631ca00b84c73d89bec4f900504c2d320b (plugin repo hermes-workflows, version 1.4.13).
Ran fresh 2026-11-30 on the estate seat, under the closecrew5-wide store convoy.
Amended scope honored: "Read origin/forge/assets and catalog pin/visibility back
independently. Publication does not certify installed state." Write scope: proof/review-W9
(materialized here as receipts/pel-w9-review/, the a5y/W8 precedent path shape).

Verdict: W9 stays OPEN (legitimate pend). The publication event this review reads back
has not happened yet; no force-close.

## Legs that MEASURED NOW (external readbacks at origin)

- `git ls-remote --tags origin 'v2.0.0*'` -> 0 hits (rc=0). Origin carries 61 tags;
  newest is v1.4.13 -> d49280d60dcd5d7ea5177cbcbf8eb19dc7c21480 (peeled 9d84714f...).
  No v2.0.0 tag exists on origin => the s20-publish-tag / y0f publication leg is undone.
- GitHub release readback: GET api.github.com/repos/<owner>/hermes-workflows/
  releases/tags/v2.0.0 -> HTTP 404 (the <owner> handle is exactly the origin path
  from `git remote -v` at the candidate — derived, not typed here, per publish-scrub).
  Repo object itself resolves ("private": false),
  so the 404 is a true absence of the release, not an auth wall.
  => release assets for v2.0.0 do not exist to be read back.
- Candidate-tree facts at 93701e6 (the base these readbacks pin): plugin.yaml
  `version: 1.4.13`, wfcommon.py `CODE_VERSION = "1.4.13"`, CHANGELOG head
  `## 1.4.13 — 2026-11-25`, changelog.d/ still holds 10 unfolded fragments, and
  local `git tag --list 'v2.0.0*'` is empty. The 2.0.0 version commit (s2z, fold
  bc3bea0) landed on the bsb/W7 lane, not at this candidate.

## Legs NOT MEASURABLE from this lane (declared, not guessed)

- Forge mirror and catalog pin/visibility live on captain-side authorized surfaces;
  this Linux estate seat holds no forge/catalog endpoint and the rails forbid
  touching the estate gateway. Both legs are moot until a v2.0.0 publication exists
  anyway (0 tags / 404 above).
- Installed-state certification is explicitly OUT of W9's amended scope — it belongs
  to the dependent beads s20-host-instantiate and s20-laptop-activate (both blocked
  by pel).

## True pend (why no close)

1. Live blocking edge bd_2026-11-13-y0f ("2.0.0 tag catalog and forge publication")
   is OPEN and, per the external readbacks above, genuinely undone — there is no
   published tag/release/assets/pin for a reviewer to certify.
2. Executor contract: labels captain-launch-only, do-not-fan-out, profile:astra;
   description: "Captain launches this reviewer separately AFTER merged PR/test
   receipts for publish. Do not run inside qwen crew." This lane (a crew-model seat,
   not astra) lands measurements, not the astra verdict. The quoted model token is
   part of the bead-contract text and stays verbatim (guarded in scripts/.scrub-guards).
3. "Next wave stays blocked until review closes": pel blocks s20-host-instantiate
   and s20-laptop-activate — a fake close here would mis-release two rollout beads
   onto an unpublished release.

## Disposition

Gap comment posted on bd_2026-11-13-pel (leave open, no force-close). Doc-only
landing (this receipt); no code touched, so no suite delta is claimed — the bsb/W7
lane measured the fold machinery (check rc=0, 12 fragments) and the a5y/W8 lane
measured double-pack byte-identity (d4911db9, ledger 575/575) at this same
candidate; neither is re-run here.
