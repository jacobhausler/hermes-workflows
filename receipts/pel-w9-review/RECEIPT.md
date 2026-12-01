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

---

# RE-MEASUREMENT 2026-12-01 — publication LANDED; review pends upstream merge + captain launch (bd_2026-11-13-pel)

Fresh readbacks on the estate seat (closecrew5 skinny-harvest crew.5). The core
finding above ("v2.0.0 absent at origin") is now SUPERSEDED: the publication
event landed 2026-11-30 ~17:02Z. Verdict stands OPEN, but the true pend is
renamed — it is no longer "publication undone".

## Legs that MEASURED NOW (independent readbacks)

- `git ls-remote origin 'refs/tags/v2.0.0*'` -> 2 refs: tag object
  338868c242f448fb225a12565c5ffb825b7bcd45, peeled commit
  5bc96d8dbae391e7be69dd5337253c4b0ff74092 (this lap: 0 refs). Tag subject:
  "release(chore): ship 2.0.0 at candidate 93701e6 — fold 12 changelog.d
  fragments, re-pin all version surfaces to 2.0.0 ...".
  `git merge-base --is-ancestor 93701e6 5bc96d8d` rc=0 => candidate is an
  ancestor of the tag commit (tag = candidate + one release-fold commit).
- Version surfaces at the tag: plugin.yaml `version: 2.0.0`;
  wfcommon.py L3057 `CODE_VERSION = "2.0.0"`.
- Forge release visibility: GET api.github.com/repos/<owner>/hermes-workflows/
  releases/tags/v2.0.0 -> HTTP 200, release id 463678412;
  `releases?per_page=3` and `releases/latest` both head at tag_name v2.0.0.
  Assets: hermes-workflows-2.0.0.zip + hermes-workflows-2.0.0.zip.sha256.
- Asset integrity (downloaded this lap): zip 2896530 B;
  `sha256sum` f94b9214913665afc22a7c2fb5db30f61955ca964a9a21d4e2d6bc8078c3b562
  == sidecar content byte-for-byte.
- Catalog pin: NOT yet live. docs/catalog/entry.yaml at the tag and on the
  default branch still reads `sha: REPLACE_AT_RELEASE` (L3) /
  `version: "1.4.13"` (L13). The re-pin (branch ship20/closecrew5/
  s20-publish-catalog@fcfee7d) was submitted as the upstream hermes-agent
  catalog PR #161979; API readback this lap: state open, merged false,
  mergeable true, base main.
- Forge remote: `git remote -v` -> origin only on this checkout (GitHub is the
  live forge; no separate forge endpoint configured seat-side, unchanged).

## Board state (fresh bd reads, same lap)

- bd_2026-11-13-y0f: OPEN, assignee null.
- `bd list --label wave:W9 --status open,in_progress` -> exactly 2 rows
  (pel, y0f): all W9 worker beads already closed, so the review's
  worker-closure duty is discharged ahead of the review itself.
- The captain-side synthesis inputs (FINAL.md / COVERAGE.md / FINAL-AUDIT.json
  / FINAL-AUDIT-ADDENDUM.json under the captain's laptop home) are absent on
  this Linux seat — the per-bead astra verdict cannot be produced crew-side.

## True pend (renamed — why still no close)

1. Upstream MERGE of hermes-agent catalog PR #161979 (maintainer action, no
   crew-landable substitute) lands the live catalog pin; until it merges,
   "catalog pin/visibility back independently" reads back 1.4.13. y0f closes
   first on the publication receipts above; pel cannot close under a live
   blocking edge, and force would mis-release s20-host-instantiate and
   s20-laptop-activate onto a release whose catalog pin is not live.
2. Executor contract unchanged: captain-launch-only + do-not-fan-out +
   profile:astra; the captain launches the reviewer AFTER merged PR/test
   receipts for publish — "merged PR" now additionally means #161979.

## Disposition

Gap comment posted on bd_2026-11-13-pel with this lap's numbers (leave open).
Doc-only landing again (this section); no code touched, no suite delta claimed;
publish-scrub re-run at this commit.
