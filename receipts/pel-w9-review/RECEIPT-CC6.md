# ASTRA REVIEW W9 — closecrew6-tail crew.11 re-measurement (bd_2026-11-13-pel)

Candidate: 93701e631ca00b84c73d89bec4f900504c2d320b. Ran fresh 2026-11-30 under the
closecrew6-tail store convoy. Amended scope honored: read back origin/forge/assets
and catalog pin/visibility independently; publication does not certify installed
state. Write scope: proof/review-W9 (materialized here as
receipts/pel-w9-review/, the a5y/W8 precedent path shape).

Verdict: W9 stays OPEN. The publication event landed since the closecrew5 lap —
v2.0.0 is live at origin and GitHub and measures green on every leg readable from
this seat — but two legs remain genuinely undone and the verdict itself is
contract-gated. No force-close.

## Legs MEASURED NOW (external readbacks at/over the candidate)

- `git ls-remote --tags origin`: 63 tag refs; `grep -c 'v2\.0\.0'` = 2 (annotated
  tag 338868c242f448fb225a12565c5ffb825b7bcd45 -> peeled 5bc96d8dbae391e7be69dd5337253c4b0ff74092).
  The tag target is a direct child of the candidate
  (`git merge-base --is-ancestor 93701e6 v2.0.0` -> rc=0;
  5bc96d8 = "release(chore): ship 2.0.0 at candidate 93701e6", bd_2026-11-13-s20-publish-tag).
  => the closecrew5-lap blocker (0/61 tags, no v2.0.0) is RESOLVED.
- Tag-tree version surfaces: plugin.yaml `version: 2.0.0`;
  wfcommon.py `CODE_VERSION = "2.0.0"`.
- GitHub release readback:
  GET api.github.com/repos/<owner>/hermes-workflows/releases/tags/v2.0.0
  -> HTTP 200, draft=false, prerelease=false, assets=2:
  hermes-workflows-2.0.0.zip (2,896,530 B) + hermes-workflows-2.0.0.zip.sha256 (93 B).
  `<owner>` derived via `git remote get-url origin` at the candidate (publish-scrub).
- Asset integrity: sha256 of the downloaded zip equals the sidecar text equals
  f94b9214913665afc22a7c2fb5db30f61955ca964a9a21d4e2d6bc8078c3b562 (size 2,896,530).
- Zip internal ledger: 577 entries; SHA256SUMS carries 575 rows; prefix-resolved
  re-hash -> 0 mismatches. (The a5y/W8 lap measured double-pack ledger 575/575 at
  this same candidate; the published artifact agrees with the lane measurement.)

## Legs genuinely pending (why no close)

1. Catalog pin bump UNDONE (upstream side of y0f):
   raw.githubusercontent.com + contents API of plugin-catalog/hermes-workflows.yaml
   on NousResearch/hermes-agent@main both return
   `sha: 9d84714f00b7afd7fb69fdecc96139b956a6f37f` and `version: "1.4.13"` —
   the v1.4.13 peel, not 2.0.0. The in-repo docs/catalog/entry.yaml at the tag
   carries the REPLACE_AT_RELEASE template + version "1.4.13"; the bump is a PR to
   the upstream catalog repo (references/release-and-catalog.md law).
2. Forge mirror leg not readable from this seat (no forge endpoint on this estate
   seat; estate gateway off-limits by rails). Declared, not guessed — same posture
   as the closecrew5 lap.
3. Executor contract labels captain-launch-only, do-not-fan-out, profile:astra:
   "Captain launches this reviewer separately AFTER merged PR/test receipts for
   publish. Do not run inside qwen crew." This lane lands measurements, not the
   astra verdict. The quoted model token is part of the bead-contract text and
   stays verbatim (guarded in scripts/.scrub-guards).

Installed-state certification remains OUT of W9's amended scope (dependent beads
s20-host-instantiate, s20-laptop-activate).

## Disposition

Gap comment posted on bd_2026-11-13-pel (leave open, no force-close). Doc-only
landing; no code touched, so no suite delta is claimed. Scrub audit
(`python3 scripts/make_public.py <out>`) run on this tree — see commit message.
