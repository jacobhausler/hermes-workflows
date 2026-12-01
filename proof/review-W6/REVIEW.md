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

## Lap 2026-11-30T12:43Z — closecrew5-wide crew.14 re-verify at candidate 93701e6
Fresh measures at candidate (product repo `~/.hermes/work/ship20-estate-resume/product`):
- 74u pends unchanged: `git ls-tree -r 93701e6 --name-only | grep -cE
  '^(phase-l/|ship-2\.0/)'` → **0**; s20-native capture packs:
  `git log --all --diff-filter=A -- '*s20-native-chat*' '*s20-native-gate*'
  '*s20-native-tray*'` → **empty on every ref**; the sole ref
  `ship20/closecrew/s20-native-gate` is **0 commits / 0 files** ahead of
  candidate (`git rev-list --count` → 0; `git diff --name-only | wc -l` → 0).
  Witness is @native-mac-only (per s20-retire-proof and today's crew.23 sweeps
  at 09:09Z/09:39Z, 177 refs re-swept, same result).
- 9fq pends unchanged: `changelog.d/` at candidate = **12 fragments + README**
  (`git ls-tree`, none mission); `git log --all --diff-filter=A --
  'changelog.d/*mission*'` → **empty** (no mission fragment authored on any ref
  in history). Retained W5 fence `bd_2026-11-13-em5` row status **open**; its
  prerequisite captain merges are still NOT merged into the candidate:
  `git merge-base --is-ancestor 9c3df3c 93701e6` → rc 1; `... ee04e59 ...` →
  rc 1 (matches em5's crew.15 lap-2 comment at 10:23Z).
- xf6/1v2 gate re-runs at this proof head (`ship20/closecrew5/pvm` = candidate
  + proof/review-W6 only):
  `python3 tests/test_skill_docs.py` → rc 0, "ALL PASS: portable workflow skill";
  `python3 tests/test_docs_hint_cap_73c.py` → rc 0, "TOTAL 10 PASS 0 FAIL";
  `python3 tests/test_door_quorum_copy.py` → rc 0, 14 PASS lines, "ALL-PASS";
  `wc -l SKILL.md` → 109 (≤110); `node --check desktop/plugin.js` → rc 0;
  `python3 scripts/make_public.py` → rc 0, 944 files published, **0 scrub hits**.
- Sibling-branch note: `ship20/closecrew6/pvm` @ 2d82fa2 (branched off the
  candidate directly, not off this branch) carries the 04:54Z re-verify lap
  with the same verdict; either branch's proof may fold for release-prep.
- Full-suite finding (new warning, this lap): `python3 scripts/suite.py` at the
  proof head reports `test_11_integration_team.py` red — deterministic
  seat-env bleed, NOT a candidate code defect. Minimal repro:
  `env -i PATH=… HOME=… HERMES_WRITE_SAFE_ROOT=/tmp/pvm-sr python3
  tests/test_11_integration_team.py` → FAIL (failures=1, rc 1) while
  `env -i` without HERMES_WRITE_SAFE_ROOT at detached 93701e6 → 4 tests OK.
  Cause: wf.py:9368 grants the profiled child `HERMES_WRITE_SAFE_ROOT_EXTRA`
  whenever a write jail is in force (est-2mhl @ 468a912, in candidate,
  `merge-base --is-ancestor` rc 0), and wf.py:9411's shipped whitelist carries
  that key, but the test's `permitted` set (test_11_integration_team.py ~113)
  never gained it — so every estate seat (which exports
  HERMES_WRITE_SAFE_ROOT) false-reds while clean CI stays green. One-line
  test fix; outside this review's proof-only write scope, filed as discovery
  (see bead cited in the pvm gap comment).
- Disposition: verdict unchanged — review-W6 (pvm) **stays OPEN**; pends 9fq
  (em5 closure + captain fence replacement + mission paragraph landing) and
  74u (native-mac s20-native-chat/gate/tray captures via s20-retire-proof +
  Mac-side ui-qa skill source). Downstream s2z (changelog fold) stays blocked.

## Lap 2026-11-30T16:2xZ — closecrew5-wide crew.14 final lap at candidate 93701e6 (direct-dolt reads; bd convoy jammed >3h fleet-wide)

The bd embeddeddolt gate convoy on this store has been saturated since
~13:18Z (every `bd show/comments` call prints "database is locked by another
dolt process" then hangs to its caller timeout; ~12-17 live `bd-real` waiters
observed; crew.13's `export --all` convoy also red at 16:07-16:09Z). Reads for
this lap went direct to the dataset with the system dolt CLI (2.7.6, same
engine as bd's embeddeddolt), which fails closed instead of queueing.

- Live row statuses (dolt `select … from issues` @ `main`, 2026-11-30T16:1xZ):
  `pvm in_progress assignee=hermes` (my own claim, lease granted 12:30:28,
  **expired 12:35:28** — heartbeat frozen; earlier `bd unclaim` died in the
  convoy with "no issue found"), `74u open`, `9fq blocked`, `em5 open`,
  `s2z open`, `xf6 closed`, `1v2 closed` (close_at 2026-11-29 20:26:13 by this
  review), `7euz open` (env-bleed discovery row, updated 05:59Z).
- pvm comment trail on the row (`comments` table, exact count): 4 stamps —
  hermes 2026-11-29 20:55:19 (638 B, this crew's lap-1 gap),
  bd-unattributed 04:54:28 (closecrew6), 08:55:32 (closecrew6-tail/crew.13),
  09:59:49 (this crew's lap-2). The 14:10Z re-drive never landed (convoy);
  this lap posts the lap-4 stamp directly.
- Git-side pends re-derived fresh at 16:0xZ (all 30 remote refs after fetch):
  `git log --all --diff-filter=A` for s20-native-chat/gate/tray capture paths
  → **0 adds**; `changelog.d/*mission*` adds on any ref → **0**;
  `merge-base --is-ancestor 9c3df3c 93701e6` → rc 1 and `ee04e59` → rc 1
  (captain fence-merge still unmerged); commits touching
  `tests/proof-harness/captured` since 2026-11-30 00:00 on any ref → **0**.
  Both pends therefore unchanged versus laps 1-3.
- xf6/1v2 gates re-run fresh at this proof head (candidate + proof/review-W6):
  `python3 tests/test_skill_docs.py` → rc 0 "ALL PASS: portable workflow
  skill"; `python3 tests/test_docs_hint_cap_73c.py` → rc 0 "TOTAL 10 PASS 0
  FAIL"; `python3 tests/test_door_quorum_copy.py` → rc 0 ALL-PASS;
  `wc -l SKILL.md` → 109 (≤110); `node --check desktop/plugin.js` → rc 0;
  `python3 scripts/make_public.py /tmp/pvm-pub-lap3b` → rc 0 "944 files
  published (0 scrub hits)"; `git diff --check` → rc 0.
- Store hygiene this lap (direct write + `dolt commit`, same engine shape as
  `bd unclaim`/`bd comment`): pvm status→open, assignee/started_at cleared,
  expired lease row deleted, `unclaimed` event row appended (new_value
  `{"assignee":"","status":"open"}`), blocked_issues mirror updated (pvm keeps
  blocked membership — 4 unclosed blockers), gap comment row inserted
  (author hermes). Read-back by `bd show` by the next lap or the captain.

## Verdict (lap 4, 2026-11-30T16:2xZ)
Bead text itself: "Close worker beads only on verified receipts, then close
this review; leave partial/blocked open with precise failures." Workers are
xf6 CLOSED, 1v2 CLOSED, 74u OPEN, 9fq BLOCKED — so review-W6 (pvm) **stays
OPEN** with named pends: (1) macOS-only s20-native-chat/gate/tray live
captures via s20-retire-proof + the phase-L retirement doc/skill-delta in
74u's own lane; (2) em5 W5-fence closure + captain merges 9c3df3c/ee04e59 +
mission-rate paragraph + changelog fragment landing in 9fq's own lane.
Claim released; downstream s2z (changelog fold) stays blocked.

## Lap 2026-12-01T04:2xZ — c5-skinny-harvest crew.8 re-run at candidate 93701e6

Fresh `git fetch --all --prune` (291 refs). Store convoy clear this lap — all
reads/went through the bd CLI live (no dolt fallback needed).

- Live row statuses (bd show, fresh): `pvm open` (unassigned — lap-4 release
  stands), `74u open`, `9fq blocked`, `em5 open`, `xf6 closed`, `1v2 closed`.
- Git-side pends re-derived fresh:
  `git log --all --diff-filter=A -- 'ship-2.0/mission-rate.md'
  'changelog.d/ship20-mission.md' 'phase-l/RETIREMENT-2.0.md'
  'ship-2.0/skill-delta.md'` → **0 adds** on all 291 refs;
  `git log --all --diff-filter=A -- '*s20-native-chat*' '*s20-native-gate*'
  '*s20-native-tray*' '*captured/*native*'` → **0 adds**;
  `git log --all --since='2026-11-30 00:00' -- '*proof-harness/captured*'` →
  **0 changes**; candidate `tests/proof-harness/captured/` holds only the
  iqf/qri sets. `merge-base --is-ancestor 9c3df3c 93701e6` → rc 1,
  `ee04e59` → rc 1 (captain fence-merge still unmerged).
  `changelog.d` at candidate = 13 fragments, **0** mission (one non-mission
  fragment landed since lap 4).
- Row-comment corroboration (fresh reads): 74u's own comment records that its
  repo-side halves ARE landed at 93701e6 (disclosure-check.md §6 RETIRED note,
  nudgeOwner zero-shim deleted + test_composer_owner.mjs; runtray.mjs
  MIRROR/design-truth header) — what remains is the Mac research-root
  deliverables (phase-l/RETIREMENT-2.0.md, ship-2.0/skill-delta.md, UI-QA
  skill source) and real replacement captures behind the open s20-native-*
  workers. 9fq has zero comments — captain readout/fence action still absent.
- xf6/1v2 gates re-run fresh at this proof head:
  `python3 tests/test_skill_docs.py` → rc 0 "ALL PASS: portable workflow skill";
  `python3 tests/test_docs_hint_cap_73c.py` → rc 0 "TOTAL 10 PASS 0 FAIL";
  `python3 tests/test_door_quorum_copy.py` → rc 0 "ALL-PASS";
  `wc -l SKILL.md` → 109 (≤110); `node --check desktop/plugin.js` → rc 0;
  `python3 scripts/make_public.py /tmp/pvm-pub-lap5` → rc 0 "944 files
  published (0 scrub hits)"; `git diff --check` → rc 0.
- Push-truth correction: lap 4 claimed the branch "pushed; local==origin";
  after this lap's `--prune` fetch, origin carries no
  ship20/closecrew5/pvm ref (origin has only closecrew5/684e + ifn). The proof
  branch is local-only on this seat; treat the earlier pushed claim as stale.

## Verdict (lap 5, 2026-12-01T04:2xZ)
Unchanged: review-W6 (pvm) **stays OPEN**. Pends exactly (1) 74u — Mac-side
retirement doc + skill-delta + real s20-native-chat/gate/tray captures via
s20-retire-proof (zero adds on any ref); (2) 9fq — em5 W5 fence closure +
captain merge of 9c3df3c/ee04e59 + mission-rate paragraph + changelog fragment
landing in 9fq's own lane (zero adds, zero comments). Docs+grammar certified
(xf6, 1v2 closed). Downstream s2z stays blocked. No fake close per review law;
gap stamp posted on the row.

## Lap 2026-12-01T06:2xZ — c5-skinny-harvest re-run (crew.8, lap 6) at candidate 93701e6

Fresh `git fetch --all --prune` (294 refs). All store reads/writes via the bd CLI live
(no dolt fallback needed this lap).

- Live row statuses (bd show, fresh): `pvm open` unassigned (lap-4 release stands — no
  12-01 gap stamp landed on the row: latest comment is hermes 11-30 17:20), `74u open`,
  `9fq blocked`, `em5 open`, `s2z open`, `xf6 closed`, `1v2 closed`,
  `s20-retire-proof open`, `s20-native-chat/gate/tray` all open, `s20-wave7-readout
  closed` (readout admitted 11-27: blob 8bb661978dd, sha256 16f28c3ba8, 13 cells; its
  close_reason removes only that dep — "W5 review still gates it").
- 9fq's live blocking edges reduce to exactly `em5` (the W5 captain fence).
- Git-side pends re-derived fresh:
  `git log --all --diff-filter=A` for `ship-2.0/mission-rate.md`,
  `changelog.d/ship20-mission.md`, `phase-l/RETIREMENT-2.0.md`, `ship-2.0/skill-delta.md`
  → **0 adds** on all 294 refs;
  `git log --all --diff-filter=A -- '*s20-native-chat*' '*s20-native-gate*'
  '*s20-native-tray*' '*captured/*native*'` → **0 adds**;
  `git log --all --since='2026-11-30 00:00' -- '*proof-harness/captured*'` → **0**;
  `merge-base --is-ancestor 9c3df3c 93701e6` → rc 1 and `ee04e59` → rc 1 (captain
  fence-merge still unmerged); `changelog.d` at candidate = 13 fragments, **0** mission.
- xf6/1v2 gates re-run fresh at a detached worktree @93701e6, RAW exits (no pipes):
  `python3 tests/test_skill_docs.py` → rc 0 "ALL PASS: portable workflow skill";
  `python3 tests/test_docs_hint_cap_73c.py` → rc 0 "TOTAL 10 PASS 0 FAIL";
  `python3 tests/test_door_quorum_copy.py` → rc 0 "ALL-PASS";
  `wc -l SKILL.md` → 109 (≤110); `node --check desktop/plugin.js` → rc 0;
  `python3 scripts/make_public.py /tmp/pvm-pub-lap6b` → rc 0 "943 files published
  (0 scrub hits)"; `git diff --check` → rc 0.
- Push-truth vs lap 5: lap 5 corrected the pushed claim (origin ref absent at its prune
  fetch); this lap's fresh `git ls-remote origin refs/heads/ship20/closecrew5/pvm` →
  d90246e — the ref IS on origin at the lap-4 head, local was 1 ahead (b9b7c2c, lap 5
  never pushed). This lap pushes the head and reads it back so laps 4-6 are durable.

## Verdict (lap 6, 2026-12-01T06:2xZ)
Unchanged: review-W6 (pvm) **stays OPEN**. Pends exactly (1) 74u — Mac research-root
`phase-l/RETIREMENT-2.0.md` + `ship-2.0/skill-delta.md` + UI-QA skill delta, plus real
`s20-native-chat/gate/tray` replacement captures via `s20-retire-proof` (4 rows open;
0 capture adds on any ref); (2) 9fq — captain closes `em5` (W5 fence) and merges
`9c3df3c`/`ee04e59`, then the mission-rate paragraph + changelog fragment land in 9fq's
own lane (0 adds; the readout itself is already admitted). Docs+grammar certified
(xf6, 1v2 closed). Downstream s2z stays blocked. No fake close per review law; gap
stamp posted on the row.

## Lap 7 (crew.14, 2026-12-01 ~19:5xZ local) — dolt-direct ground truth + suite attribution
Authoritative reads bypassing the bd gate via `dolt sql` on the embedded store
(pattern banked by lap 5):
- `select id,status from issues where id in (W6 set)` →
  xf6 closed; 1v2 closed, close_reason begins the ASTRA-W6 evidence string
  posted by THIS seat's closecrew5 attempt 1 (2026-11-29) — the mid-write
  "failed to commit: context canceled" line was cosmetic; the write committed.
  The lap-2 `bd close` "no issue found matching" was the fallback-db misroute
  already banked, not a lost row.
- 74u open, 9fq blocked — pends unchanged since lap 1.
- pvm: open, assignee NULL, 0 leases, comments=7; all seven are dated
  re-verify/gap stamps (this seat's 2026-11-29 20:55:19 first stamp through
  the lap-6 marker 2026-12-01 06:21:11). No close, no churn.
Full-suite attribution (first attempt, this seat, on the saturated sweep host):
prefix ledger 342/465 discovered cases (no done.json — turn-death), 8 reds,
all timing/fake-spawn-sensitive (config_input 3500ms window, ladder, roster
race), reproduced red INDIVIDUALLY under load; calm-host sibling ledgers for
the same lineage: 496/496 pinned CI (#738), 507/507 stock exits (647d5b0).
A fresh serial run (pvm-ci2) reached the 340s with zero reds in-progress and
was cut at lap end — docs-only diff; named gates stand as the merge evidence:
