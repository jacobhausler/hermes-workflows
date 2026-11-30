# RECEIPT — s20-publish-catalog closecrew5 re-pin lap (bd_2026-11-13-s20-publish-catalog)

Date: 2026-11-30 (measured this lap). Branch:
`ship20/closecrew5/s20-publish-catalog` (off candidate
`93701e631ca00b84c73d89bec4f900504c2d320b`), kit from `12be588`,
scrub-guard cherry-picked from closecrew6 `799ad78`.

The prior lap (RECEIPT-20261130.md on `ship20/closecrew6/s20-publish-catalog`)
left the bead OPEN pending the ship-2.0 release SHA and named the submit path.
That SHA now exists — measured this lap:

1. **Ship-2.0 release is tagged and pushed.** `git ls-remote origin
   refs/tags/v2.0.0^{}` → `5bc96d8dbae391e7be69dd5337253c4b0ff74092`;
   `git tag --points-at` the pin → `v2.0.0`; release commit
   `5bc96d8 release(chore): ship 2.0.0 at candidate 93701e6` is a direct child
   of the candidate.
2. **Re-pin payload is validator-green.**
   `proof/publish-catalog/catalog-entry-2.0.0.yaml` (rendered from the
   candidate-pin payload by re-pinning 6 lines: `sha`, `version: "2.0.0"`,
   `image`, 3× `screenshots` refs to the tag commit) →
   upstream `scripts/validate_plugin_catalog.py` →
   `OK: 1 file(s) valid`, rc=0. Raw output:
   `verify-output-repin.txt`.
3. **Minimal diff vs live upstream entry.** `diff` of
   `plugin-catalog/hermes-workflows.yaml@main` vs the payload = exactly the
   6 re-pinned fields (12 diff lines); no other content drift.
4. **Screenshots 3/3 HTTP 200 + sha256 byte-match vs the pin's tree**:
   dag-review `535e38c2…`, branch-gate `910baddf…`, fanout `30280f5b…`
   (same bytes as at candidate and at the merged 1.4.13 pin — assets unchanged
   across the lineage).
5. **Repo-side SSOT re-pinned on this branch**: `docs/catalog/entry.yaml`
   (`sha: 5bc96d8…`, `version: "2.0.0"`, zero `REPLACE_AT_RELEASE` left) and
   `docs/catalog/pr-body.md` rule-2 row now cite the v2.0.0 tag commit.
6. **Gates**: `scripts/make_public.py` → 947 files, `0 scrub hits`;
   `tests/test_skill_docs.py` → `ALL PASS`.
7. **Submission**: upstream PR created and verified — number and URL recorded
   in the follow-up commit's `verify-output-repin.txt` addendum / bead close
   note.
