# proof/review-W6 — ASTRA REVIEW W6 (bd_2026-11-13-pvm)

Seat: hermes (default, estate container). Date: 2026-11-29 (America/Chicago).
Candidate certified: `93701e631ca00b84c73d89bec4f900504c2d320b` (product repo
`~/.hermes/work/ship20-estate-resume/product`; this proof lands on
branch `ship20/closecrew5/pvm` off exactly that commit; worktree
`~/.hermes/work/ship20-estate-resume/closecrew5-pvm`).
Store snapshot: `bd export --all` at 2026-11-29 ~02:1xZ into this run's
`work/crew.14/store.jsonl` (251 rows; after 4 lock-convoy retries).

Per-bead verdicts (acceptance: PR/merge SHA or measurement receipt, command
exits, coverage rows, disposition):

## bd_2026-11-13-xf6 — quickstart + installation docs — VERIFIED CLOSED (by captain, re-confirmed here)
- Live row status: closed (close_reason cites draft outputs of closed
  s20-install-guide + s20-quickstart; doc blobs of 21831ef match integrated
  tree 647d5b0; verified.json at
  `~/.hermes/work/ship20-estate-resume/completion-20261127/linux-647d5b0/qualified-linux/verified.json`,
  507/507 stock file exits green).
- At candidate: c744115 (cherry-pick of 21831ef) present; reconciled claims
  hold — `hold_timeout` field (not `hold_timeout_s`) is what wfcommon.py
  projects (grep hits at wfcommon.py validation lines 1681-1738; quickstart
  line 82 documents `unbounded` literal); E16/E17/E18 evidence rows re-tagged
  to "shipped in 1.4.12" (diff +lines); CHANGELOG top entry v1.4.12 exists.
- Disposition: no action (already closed).

## bd_2026-11-13-1v2 — operations grammar + skill contract — VERIFIED, CLOSED ON THIS REVIEW
- All 5 blocking deps closed: 3ia, 78l (owner rulings), s20-operator-grammar
  (PR #738 @ 30308170, pinned Linux CI 496/496, 8/8 shards; clause-audit
  correction e6e5ddad recorded), s20-operator-runbook, s20-quorum-scope
  (verified Linux tree 647d5b0, 507/507 exits).
- Named verification commands re-run at candidate (this session):
  - `python3 tests/test_skill_docs.py` → "ALL PASS: portable workflow skill", rc 0
  - `python3 tests/test_docs_hint_cap_73c.py` → "TOTAL 10 PASS 0 FAIL", rc 0
  - `python3 tests/test_door_quorum_copy.py` → 14 PASS lines, "ALL-PASS", rc 0
  - `wc -l SKILL.md` → 109 (≤110 cap)
  - `node --check desktop/plugin.js` → rc 0
  - `python3 scripts/make_public.py /tmp/pvm-pub` → rc 0, "943 files published (0 scrub hits)" — no estate paths in shipped files
  - `git diff --check` → rc 0
- Behavior-to-doc citation checks (AC table): gate persistence/no-resume +
  `hold_timeout`/`default_option`/`gate.expired` wording present in
  AGENTS.md `@gate-operations` block and quickstart; door action list is the
  closed-list pointer to `ACTIONS` dict (AGENTS 4a) — code dict has 19
  actions (run,start,status,wait,release,release_lock,steer,inbox,amend,diff,
  stop,kill,redrive,list,save,submit,library,doctor_version,validate), no
  stale hand-count in docs; quorum copy = OPTIONAL/only-when-set (suite above);
  unknown-vs-zero in runbook (s20-operator-runbook close + tests).
- Disposition: CLOSED by this review with the numbers above as reason.

## bd_2026-11-13-74u — phase-L retirement + operator QA skill delta — OPEN (cannot certify at candidate)
- Mirror half landed and closed separately: s20-retire-catalog closed;
  docs/catalog/disclosure-check.md:136 records the nudgeOwner retirement
  (owner doctrine), runtray mirror covered by closed s20-tray-port/gate-product.
- Retirement half NOT landed anywhere reachable: study bank (branch
  `recovered` @ 0929050f, the durable research root on this host) has NO
  `phase-l/` directory → no `phase-l/RETIREMENT-2.0.md`; no
  `ship-2.0/skill-delta.md`; product candidate has no QA-skill delta artifact.
  (Original phase-l manifests live on the Mac research root — untouched, so
  "preserving originals" holds trivially; there is simply no retirement doc.)
- Live blocking edge: `bd_2026-11-13-s20-retire-proof` (OPEN) requires the
  three live-Desktop proofs (s20-native-chat / s20-native-gate / s20-native-tray,
  all OPEN; sibling re-check 2026-11-29 found zero captures on any branch,
  `git diff 93701e63..ship20/closecrew/s20-native-gate` = 0 files).
- Disposition: stays OPEN; not closable without laundering an unlanded
  dependency (close-force law).

## bd_2026-11-13-9fq — consume wave-7 into mission-rate release paragraph — BLOCKED (cannot certify at candidate)
- The readout IS admitted and provenance-bound: `bd_2026-11-13-s20-wave7-readout`
  closed 2026-11-27; receipt
  `~/.hermes/workflows/20261127-123716-ship20-completion-wave-a/work/wave7_input/wave7-admission-receipt.md`
  (readout blob 8bb661978dd…, sha256 16f28c3ba8a…, 13 cells, censoring table;
  mission-rate claim "stays open at 1 rep/shape, no percentage claims").
- The deliverables are NOT landed: study bank has no `ship-2.0/mission-rate.md`;
  product candidate has no `changelog.d/ship20-mission.md` (ls of changelog.d
  at 93701e6 enumerates 10 fragments, none mission).
- The bead's own retained fence: "Keep blocked and retain the prior W5 edge
  until the captain verifies the real readout and can replace the fence" —
  `bd_2026-11-13-em5` (ASTRA REVIEW W5) is OPEN; fence replacement is captain
  action, not reviewer action.
- Disposition: stays BLOCKED; a paragraph could be drafted from the admitted
  receipt but the bead stays blocked by its retained edge either way.

## Verdict
Docs (xf6) and grammar (1v2) are certified against reviewed source behavior
at candidate 93701e6. Retirement (74u) and the wave-7 mission paragraph (9fq)
have no landed artifact at candidate, each pending one named other-lane input.
Review-W6 therefore stays OPEN with a gap comment on pvm; 1v2 is closed on
this review's re-run evidence. Full-suite numbers, if the background suite
run completed, are appended below.

<!-- suite tail appended by the seat when the ledger lands -->
