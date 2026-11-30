# proof/review-W6 — ASTRA REVIEW W6 (bd_2026-11-13-pvm) — closecrew6 lap

Seat: hermes (default, estate container). Date: 2026-11-30 (America/Chicago).
Candidate certified: `93701e631ca00b84c73d89bec4f900504c2d320b` (product repo
`~/.hermes/work/ship20-estate-resume/product`; this proof lands on branch
`ship20/closecrew6/pvm` off exactly that commit; worktree
`~/.hermes/work/ship20-estate-resume/closecrew6-pvm`).
Predecessor: `ship20/closecrew5/pvm` @ `06ef171260336d9bc38b2a004494aa2281d783f0`
(full per-bead verdicts 2026-11-29). This lap re-confirms that verdict set with
fresh measurements at the same candidate and re-checks whether the two pending
worker halves moved. Store row statuses read fresh 2026-11-30 via
`bd list --all --json` (one call).

## Per-bead verdicts (current row status + this lap's evidence)

## bd_2026-11-13-xf6 — quickstart + installation docs — CLOSED (verified-closed by sibling; re-confirmed)
- Row status: closed 2026-11-27T15:10 (captain close; close_reason cites draft
  outputs of closed s20-install-guide + s20-quickstart, doc blobs of 21831ef
  matching integrated tree 647d5b0, verified.json 507/507 stock-file exits).
- Disposition: no action.

## bd_2026-11-13-1v2 — operations grammar + skill contract — CLOSED (by closecrew5 review; gates re-run green this lap)
- Row status: closed 2026-11-29T20:26.
- Named verification commands re-run FRESH at candidate 93701e6 this session:
  - `python3 tests/test_skill_docs.py` → "ALL PASS: portable workflow skill", rc 0
  - `python3 tests/test_docs_hint_cap_73c.py` → "TOTAL 10 PASS 0 FAIL", rc 0
  - `python3 tests/test_door_quorum_copy.py` → "ALL-PASS", rc 0
  - `wc -l SKILL.md` → 109 (≤110 cap)
  - `node --check desktop/plugin.js` → rc 0
  - `python3 scripts/make_public.py …` → rc 0, "943 files published (0 scrub hits)"
  - `git diff --check` → rc 0
  - `grep -c hold_timeout wfcommon.py` → 11; quickstart line 82 documents the
    `"unbounded"` literal — doc-to-code claims hold at this candidate.
- Disposition: closure stands.

## bd_2026-11-13-74u — phase-L retirement + operator QA skill delta — OPEN (unchanged; cannot certify)
- Row status: open.
- Study bank (`recovered` @ `0929050f`, unchanged since closecrew5 lap): has
  `ship-2.0/` (13 AX-material files) but NO `phase-l/` directory, hence no
  `phase-l/RETIREMENT-2.0.md`, and no `ship-2.0/skill-delta.md`.
- Live-Desktop proof dependency: `bd_2026-11-13-s20-retire-proof` open, and its
  three feeders `s20-native-chat` / `s20-native-gate` / `s20-native-tray` all
  open. Programmatic re-sweep of ALL 127 local+remote refs:
  ZERO `captured/bd_2026-11-13-s20-native-*` artifacts on any ref (the only
  `tests/proof-harness/captured/` sets repo-wide are the prior-wave iqf/qri
  packs, present on every ref — not this bead's proofs).
- Disposition: stays OPEN — pending live-Desktop captures + landed retirement
  doc/skill-delta in its own lane.

## bd_2026-11-13-9fq — consume wave-7 into mission-rate release paragraph — BLOCKED (unchanged; cannot certify)
- Row status: blocked.
- Deliverables not landed: study bank has no `ship-2.0/mission-rate.md`;
  product candidate `changelog.d/` enumerates 12 fragments + README
  (`git ls-tree` at 93701e6), none mission-related.
- The bead's own retained fence stands: `bd_2026-11-13-em5` (ASTRA REVIEW W5)
  row status open → replacement of the retained W5 edge is captain action on
  that open review; reviewer action cannot launder it.
- Disposition: stays BLOCKED — pending em5 closure (fence replacement) and the
  mission-rate paragraph landing in its own lane.

## Verdict
Docs (xf6) and grammar (1v2) halves are certified at candidate 93701e6 with the
fresh gate re-runs above. Retirement (74u) and the wave-7 mission paragraph
(9fq) still have no landed artifact and each pends one named other-lane input
(live-Desktop captures / em5 fence replacement). Per the bead's own rule —
"leave partial/blocked open with precise failures" — review-W6 (pvm) STAYS OPEN.
Downstream: `bd_2026-11-13-s2z` (changelog fold) remains blocked by this review.
