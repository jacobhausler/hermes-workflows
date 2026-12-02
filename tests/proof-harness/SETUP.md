# proof-harness — real-app proof driver (source-only)

Repeatable capture of the ACTUAL React/SDK renderer of the hermes-workflows
desktop half — never CHATFRAME, never `synthesis/index.html`, never a
file-openable RC or a JSX-to-DOM fake, as production proof.

Interface (the contract later beads use — slice A, bd_2026-11-13-iqf):

```sh
node tests/proof-harness/capture.mjs [--case CASE] [--only directive,pane,tray] [--out DIR]
```

`--case` defaults to `baseline`; `--only` INTERSECTS the case's surfaces
(short tokens or full surface names; an unknown token exits 2, an
intersection that selects nothing exits 2 — never a green no-op); `--out`
defaults to `captured/run-<ts>` under this directory.

`--out DIR` is driver-owned scratch (ownership marker `.ui2-proof-owned`;
a pre-existing DIR without the marker is refused, and a stale marked DIR is
archived to `DIR.stale-<ts>` — never rm'd under the cold-before-delete law).
Evidence lands at `DIR/captures/*.png` (0444), `DIR/contents/*.txt` (0444),
`DIR/manifest.json` (0444, written last), `DIR/report.json`, `DIR/identity.json`
(app commit/dirty count/package/electron/hermes versions, candidate+staged
plugin sha256, repo head + merge-base pinning "current merged head", seeded
run ids, config-before/after, teardown survivors).

## The coverage case (bd_2026-11-13-yjp)

`--case coverage` proves the full-census fetch states on the REAL surface: a
fixture census of 133 read-model rows (seed_fixture.py — rows read
`interrupted`, never TERMINAL, so the pane's own 4 s poll loop drives the
error frames) plus frames for loading (fork SIGSTOPped at the edge before the
activation reload), answered-empty (roots named), full census all-loaded, the
deepest counted row past the first-100 ceiling + its record page, refetch
failure with the cached census kept (fork SIGKILLed; clickable stale chip),
retry re-walk (census grew while the gateway was dead), partial fetch
(bench-only short page: `loaded 100 of 134` while the summary stays
global), cap truncation (marker mode `cap-clip`: one full synthetic 100-row
window with NO total at every offset — the walk clips at the 30-page cap and
the pane must show `first 100 loaded — more unknown (page cap)` with no
numeric shortfall claim, the reviewer's UNKNOWN_CAP probe), pending (marker
mode `pending`: counted 237 / loaded 0 renders `Runs pending…` + counted-vs-
loaded facts + the re-walk button, never the `No runs` costume — reviewed F4),
and pending recovery (marker cleared; a trusted click on `re-walk census —
retry` brings the real all-loaded census back — the pending frame is not a
dead end). **The transport edge is the FORK, not the CDP Fetch domain:** the
plugin's REST rides the app's IPC bridge (preload `hermes:api`,
field-proven 2026-11-24), so `Fetch.requestPaused` never fires for plugin
requests — the loading costume is a SIGSTOPped fork, the error costume a
SIGKILLed one, and the short-page, cap-clip and pending payloads are served by
the staged bench `/runs` route. The driver drives that staged control through
the CONTENT of a marker next to the bench API (empty = short-page;
`cap-clip`; `pending`; absent or unknown content stages nothing) and removes
it in `finally`. The marker has no effect on the production API. W7 and W8 of
`tests/test_census_pages_full_yjp.py` exercise both registered routes across
the marker modes.
The mock stays mounted rule-less for
future app generations that may move REST onto HTTP. A UDS scope probe
against the fork is recorded to `logs/scope-probe.json` before the walk
(field-proven #12 lesson). This case does NOT use the close/reconnect reload
dance: it arms the mock BEFORE the activation reload and keeps the session
(Fetch survives the reload), re-arming at every reconnect site. Run on loaded
boxes with `--paint-budget 300` and non-default ports (`--cdp-port 9594
--renderer-port 5394`) when a sibling bench owns 9394/5194.

**App generation (2026-11-24, amended by field evidence):** the b9b36c9-era
desktop app CAN bench, with two laws: (1) the bench-home corollary (outside
the native root — the 403 `profile_scope_mismatch` the first b9b36c9 runs saw
was that re-parenting, not the app), and (2) the backend pin
`HERMES_DESKTOP_HERMES` (absolute preflight CLI) — without it the app resolves
its backend at `$HERMES_HOME/hermes-agent`, finds nothing, and halts on the
bootstrap first-run setup choice (de-pinned qri-proof18 re-proved the halt).
With the pin, the full gate capture walked held→error→pending→saved on
qri-proof12 against `identity.app.commit` b9b36c9. A provider-less bench boots
into the onboarding wizard; the driver dismisses it via its own "choose a
provider later" button (pane poll + before the held frame). The green-era
(0f602c5) option remains valid; `identity.app.commit` pins which app every
proof ran against.


## Offline boundary witness (bd_2026-11-13-l62)

`node tests/proof-harness/capture.mjs --offline-boundary --out DIR
--app-repo <checked-out pinned app>` witnesses the boot-time transport
boundary without Electron, without a fork, and without the driver's own
ensure ever answering the app's first request:

- It slices the PINNED app's own shipped sources (local-gateway.ts,
  preload.ts, api-expected-404.ts, src/api/client.ts, plugins.ts,
  config.ts, src/contrib/plugin.ts, plus the product plugin's
  pluginRest/registerRest legs), executes them in one realm against NAMED
  doubles (ipcMain registration and the gateway transport only), and lets
  the app's real `invokeHermesApi` drive a cold first request.
- The FIRST terminal response is recorded BEFORE any recovery:
  `identity.boundary.first_terminal` (outcome rejected|resolved|not_found,
  method GET, path, log `line`) is the EARLIEST observer line for the actual
  request — offline, the sliced throw's record; live, whichever of the
  `[hermes:api ...]` failure line or the `[hermes:api-reply ...]` line for
  GET /api/status was appended FIRST (both kinds are one event stream
  ordered by log position; a later successful retry never replaces an
  earlier rejection). `gateway_state.json` is discovery only — recorded
  separately as `identity.boundary.discovery`, never a first reply and never
  a readiness gate: a paint budget ending with no first terminal line STOPS
  the run before recovery (exit 5, reason=no_first_terminal_reply). The
  recovery ensure is a SEPARATE record (`identity.boundary.recovery` /
  `identity.bench.recovery_ensure`)
  — in live mode it runs only AFTER the electron launch, never pre-boot:
  a pre-boot CLI ensure answered the app's first request warm and erased
  the cold fact (boot-bootstrap cost is covered by the paint budget).
- `/runs` is witnessed THROUGH THE REGISTERED HANDLER: the offline witness
  captures the handler registration, mints a run id at response time, and
  proves the app's own fetchers (listQuery → pluginRest → registered
  handler) page carries exactly that minted id — no seeded REST, no CDP
  direct-fetch substitute. Pane rows are the handler's render effect.
- Controls: bridge removed (IPC throws, nothing served), reordered ensure
  (a warm owner BEFORE the first request resolves and MASKS the cold
  fact — the negative control that proves the order law matters),
  conflicting request ids (two distinct in-flight ids on the cold
  epoch — the one-claim coalescing is recorded, not assumed), absent
  route (the app's real 404 unwrap). Every predicate in
  `boundaries/witness.json` names its source slices by sha256.
- Gap ledger, not fake receipts: G1 banks that `ipcMain.handle`
  registration and the main.ts module graph are replayed pinned branch
  shapes against named doubles; the UDS scope probe stays a separate
  diagnostic (logs/scope-probe.json), never the witness.
- The 90 s fork-gate wait carries a 15 s ensure-retry cadence: a crashed
  first fork is retried twice before the deadline (the v1 witness's
  single-shot wait could not recover a dead-owner boundary fact).
- Focused test: `node --test tests/test_proof_harness_offline_boundary.mjs`
  (skips loudly, never falsely green, when the app checkout is absent or
  off-pin; runs under a fake HOME so any leaked absolute home fails it).

**Reload/apply form (one sanctioned form, verified live against this
deployment):** config apply is the CDP close/reconnect reload dance the
driver performs (`Page.reload` + reattach) — proven in the committed
bd-iqf/bd-yjp captures where tray keys are freshly read after the reload.
`curl -X POST /-/reload` is NOT offered as a SIGHUP equivalent: it answers
403 when `web.enable-lifecycle=false`, which would silently mislead the next
operator.

**App generation (2026-11-24, amended by field evidence):** the b9b36c9-era
desktop app CAN bench, with two laws: (1) the bench-home corollary (outside
the native root — the 403 `profile_scope_mismatch` the first b9b36c9 runs saw
was that re-parenting, not the app), and (2) the backend pin
`HERMES_DESKTOP_HERMES` (absolute preflight CLI) — without it the app resolves
its backend at `$HERMES_HOME/hermes-agent`, finds nothing, and halts on the
bootstrap first-run setup choice (de-pinned qri-proof18 re-proved the halt).
With the pin, the full gate capture walked held→error→pending→saved on
qri-proof12 against `identity.app.commit` b9b36c9. A provider-less bench boots
into the onboarding wizard; the driver dismisses it via its own "choose a
provider later" button (pane poll + before the held frame). The green-era
(0f602c5) option remains valid; `identity.app.commit` pins which app every
proof ran against.

## Registered seam witness (bd_2026-11-13-s20-native-driver)

`node tests/proof-harness/capture.mjs --offline-seam --out DIR --app-repo <pinned app>`
executes the app's REAL `ipcMain.handle('hermes:api')` registration block, its
handler chain, AND the eager-prewarm gate + createWindow kickoff (sliced whole,
dependency-free by law) in one world against a stdlib AF_UNIX responder. Proof-
route laws this mode enforces:

- **No app-owned prewarm.** The kickoff slice evaluates at registration in the
  marker-armed world; `seam_gate_defers_app_owned_prewarm` requires the starter
  doubles (`startHermes`, `connectDesktopProfileRoute`) to sit at ZERO through
  every registered call — every ledger ensure row must belong to a call_id.
  The app cannot answer its own first request from a prewarm it started itself.
- **Seeded Runs id join, not a text needle.** The driver mints the expected run
  ids and writes them (`runs-seed.json`) BEFORE the responder spawns; the
  responder serves them as the REAL ids of the registered `/runs` reply.
  `seam_runs_seeded_ids_join` compares expected vs parsed-response vs
  responder-stderr ids — three witnesses by id, no DOM text involved.
- **Independent page plan, bound at the real admission (s20-native-paging,
  re-derived by s20-native-page-windows).** The planned REQUEST windows come
  from the controlled CENSUS — the run rows the case materialized, counted
  before any response — under the registered consumer's own walk law
  (`buildRunsConsumerPlan`: offset 0, `offset += min(RUNS_PAGE_SIZE,
  remaining)`, stop on covered, clip at the pinned `RUNS_MAX_PAGES` — the
  `desktop/plugin.js` `runsIndexFetcher` arithmetic, pinned by the focused
  test). They NEVER come from the count of sampled witness ids: the observer
  (`first-reply-observer.ts` `boundedResponseIds`) records at most the FIRST
  8 ids of every response body, so witness-id counts say nothing about
  windows. The seam fixture is a real 101-row census (needle at position 0,
  needle at position `RUNS_PAGE_SIZE`), and the registered walk is the REAL
  `runsIndexFetcher` slice executed inside the seam world — it issues two
  requests at the unchanged page size because the FULL 100-row first window
  forces the second, not because a driver loop asked for two pages; the
  observer clip stays intact (the 100-row answer witnesses 8 ids). The
  coverage case's joined expectations are fixture NEEDLES at controlled
  positions 0 and `RUNS_PAGE_SIZE` of the grown census (id-DESC route order
  via `deriveRunsNeedleWindows`, differential-tested against the real
  `wfcommon.iter_run_dirs`); every needle must land inside its window's
  first-8 clip or the case crashes as a design red. ONE plan drives the
  registered walk and the join at the production admission
  (`runsLedgerAdmission` refuses to run without it — no silent plan-less
  fallback). `seam_runs_planned_pages_green` admits exactly the planned
  windows (the real walk's request sequence must equal the plan); a legal
  re-walk of a planned window FOLDS and is DISCLOSED
  (`seam_runs_rewalk_folds`) — a contradictory second witness of one window
  still refuses, cross-window id reuse is still `cross_page_pooling`, and
  empty-window answers (the staged short-page/pending frames) are disclosed,
  never evidence. `seam_runs_needle_page_bindings` proves each needle
  witnessed on exactly its intended window.
  `seam_runs_merged_pooled_page_refused` is red on one merged page carrying
  both needle ids (exactly `missing_planned_page` on the second planned
  window plus `needle_page_mismatch` on the needle that belongs to it). The
  live boot caller joins the app's `ui2-first-reply.jsonl` under the same
  law over a ledger slice marked from the file at join time (boot-era rows
  stay banked frame evidence, disclosed via
  `runs_witness.page_join.planned_census.slice_from_line`) and banks it in
  `runs_witness.page_join.page_plan`. Focused test:
  `tests/test_proof_harness_runs_paging.mjs`.
- **Private source-home admission, fail closed.** The live capture route
  admits `UI2_PROOF_HOME` BEFORE any read or copy of it: the law refuses
  unset/empty (no implicit fallback), lstat's the named path and refuses a
  symlink leaf or non-directory as named, then the canonicalized path
  (symlinks resolved), must exist, must not be the default
  `~/.hermes` nor under it, and must carry the driver's named ownership
  marker contract `.ui2-proof-owned` (the same marker the out dir uses —
  ownership is one law, as a CONTRACT: a regular, owned, 0600 file holding
  exactly `proof-owned\n`). Every refusal is typed:
  `reason=proof_home_unset|missing|symlink|type|default|nested|unowned|loose_mode|unsafe_parent|marker_type|marker_loose|marker_stale`
  plus `proof_source_*` for the actual copy candidates
  (spawn-ledger.json/auth.json/config.yaml must each be a regular, owned,
  0600 file when present). The named path is lstat'd and checked AS NAMED
  before any resolve or read — a symlink leaf is refused regardless of its
  target; root must be 0700 and no ancestor may be group/world-writable
  without the sticky bit or owned by a third uid; the law refuses a loose
  root or marker.
  Ownership is asserted by marker, never inferred from a path — a live
  profile's home could satisfy the path rules by accident and holds the
  operator's auth tokens — and negative controls exercise equivalent
  DISPOSABLE paths, never a real profile's home. The electron boot env pins
  `UI2_PROOF_HOME` to the bench home so the app gate can never see it
  unset on the bench.
- **Version-only acceptance is refused; the LEAF is the contract.** After
  `--version`, the live route probes `hermes --help`, `hermes gateway
  --help` AND `hermes gateway ensure --help` (`cliIdentityVerdict`): the
  `--json` switch the proof drives lives on the ensure LEAF, not on the
  group page, so the leaf is the surface that must advertise it (banked
  real outputs at the app pin: `fixtures/cli-identity/`, manifest-pinned).
  Acceptance is behavioral too — `cliAdmissionRoundTrip` runs a harmless
  `config set/get/unset` round-trip of a `proof.identity_probe` key in a
  disposable `HERMES_HOME` (fresh dir under the owned out dir; env fully
  replaced, no live config/auth read): a help-echo stub that prints the
  admitted text still dies here (`reason=cli_identity_incomplete`).
  `identity.app.cli_identity` records the three probe hashes (incl.
  `ensure_help_sha256`) and the round-trip record.
- **Reload/apply note (one sanctioned form).** The seam responder re-reads the
  seed at every request; the ONLY sanctioned apply form for it is the spawn
  argv — a live gateway's config apply stays whatever its own deployment
  documents; `curl -X POST /-/reload` is NOT an SIGHUP equivalent and answers
  403 when `web.enable-lifecycle=false`.

The app pin for this candidate is commit
`0f602c5f6f18615632535251d62a2db74ce93b69` / tree
`9e2fbf59779505922c82cdbd34d69d17339a1bd1` — re-pinned forward on
2026-12-01 because the upstream hermes-agent history rewrite DELETED the
original pin (`3ed6e4e8…`/`dea18ce3…`: upload-pack answers 'not our ref',
so every fresh app checkout hit a typed refusal). The replacement is the
green-era generation this harness's own committed proof set bench-proved
(`captured/bd_2026-11-13-qri` carries `identity.app` hermes_version local
`0f602c5f6f18`; the App generation note above names it). One consequence
is disclosed, not hidden: the green-era app predates
`proof-prewarm-gate.ts`, so `--offline-seam`/`--offline-boundary` slice
against this pin refuse the missing kickoff anchors — pass a combined
app's anchors (e.g. `3412e646…`/`e5d2e51a…`) as the explicit proof inputs
`--expect-app-commit` / `--expect-app-tree` for those two modes. The LIVE
capture routes slice no app sources and run at the pin as-is; there, the
s20 first-reply ledger join records a typed absence
(`page_join.reason=observer_not_shipped_at_app_generation`) and acceptance
falls back to the bd_2026-11-13-qri-shape render-effect gate (the seeded
row proven in the pane column through the registered handler) — disclosed,
never a silent pass; an app that DOES ship the observer keeps the full
s20 refusal. Off-pin stays a typed refusal, never a skip, and moving the
default is a proof input change, never a silent one.

## The inspection case (bd_2026-11-13-jtf)

`--case inspection` proves the 2.0 NodePanel/Timeline state grammar on the
REAL surface (surfaces `nodepanel` + `timeline`, clipped rail shots). State is
two honest sources: (1) ONE door-seeded zero-token run that holds a HUMAN gate
(proven by `seed_run.py`) and parks on a machine TIMER gate at the same time —
the runner's own `gates/<id>.parked.json` mirror reaches the panel through the
real read model, so the parked frame is live park, not a costume; and (2)
isolated fixtures materialized by `seed_inspect.py` THROUGH the repo read
model (real `wfcommon.efp` stamps, real log/prompt bytes, `SYNTHETIC.txt`
disclosed in every run dir): `insp-fan` (fan census done/provider_400/
cancelled side by side, cancelled spine rows, released gate span, retry
attempts_log), `insp-zero` (red zero-spawn: `attempts` 0, `log: unknown`),
`insp-refusal` (`window_spent` verbatim), `insp-mid` (running record, no
runner → `interrupted`). The Log/Prompt frames exercise the ONE 16 KiB route
with ids + index + attempt only — the >16 KiB spawn log's HEAD-MARKER ages
out of the window while the TAIL-MARKER rides, server-side containment doing
the rest. Cancelled keeps its words and loses the red in the panel identity,
the Final tab and both timeline spine row types; timeline row clicks carry the
selection contract; the axis is the named run wall, rows are named child
walls; opt/@profile/model badges are preserved and photographed. The
`run.lock_healed` journal row rides `insp-fan/events.jsonl` — agent-facing
evidence, disclosed, not painted. Historical lookbook records are untouched.
Entry point: `node scripts/ui2-proof/capture.mjs --case inspection --out DIR`
(forwards to this driver).

## Reproducibility law (slice A)

Every run writes an IMMUTABLE capture set. `manifest.json.captures[]` pins
each PNG's bytes with sha256 (immutability — files are write-once, stale dirs
are archived whole). The `manifest.json.repro` section pins only the
CONTENT layer: per capture, the masked visible text of the captured region
(pane-column text for viewport shots; the card element's innerText for card
shots) hashed after masking exactly the declared volatile classes
(`VOLATILE_MASKS`: run ids, run-clock words, relative timestamps, dates —
the pixels those words occupy legitimately differ between two live runs).
Two independent runs at one candidate pin the same
`repro.combined_sha256`: the double-run hash diff is empty at the content
layer. The committed proof is `captured/bd_2026-11-13-iqf/set-{1,2}/`
(two full sets); `tests/test_proof_harness_repro.mjs` verifies the pair,
recomputes the combined hash from disk, and pins the mask with samples.

## Prerequisites (one-time, host-side)

1. A hermes-agent checkout with a provisioned desktop app:
   `<repo>/apps/desktop/node_modules/.bin/{electron,vite,tsc}` must exist
   (`pnpm install` at the repo root). Default checkout:
   `$UI2_PROOF_HOME/hermes-agent` (i.e. `~/.hermes/hermes-agent`); override
   with `--app-repo` or `UI2_PROOF_APP_REPO`.
2. The `hermes` CLI must be on PATH (or `--hermes-bin` /
   `UI2_PROOF_HERMES_BIN`) — the bench boots its OWN gateway fork as a
   standalone satellite profile (see "Bench profile law" below), and the CLI
   is used for the profile-scoped config writes and their revert. A live
   estate/host gateway is NOT a prerequisite and is NOT disturbed: the bench
   fork runs beside it under an isolated `HERMES_GATEWAY_LOCK_DIR`.
3. The candidate desktop half is the checkout's `desktop/plugin.js`
   (or `--plugin PATH`). It is staged into a bench-local
   `HERMES_HOME/desktop-plugins/hermes-workflows/plugin.js` and re-hashed:
   the app loads exactly the candidate bytes (identity.json pins both hashes).
4. **App-copy law (field-proven 2026-11-24, bd_2026-11-13-qri):** on a loaded
   box run `--app-repo` against a DEDICATED hermes-agent worktree for the
   RENDERER half, never the shared checkout: concurrent vite dev servers over
   one `apps/desktop/node_modules/.vite` swap dep-optimizer chunks mid-load
   ("Failed to fetch dynamically imported module /src/main.tsx", exit 5, and
   registry-probe hangs with no frame). Provision it with a frozen pnpm
   install (PATH pnpm may be a broken corepack shim — `node
   ~/.cache/node/corepack/v1/pnpm/<v>/bin/pnpm.mjs` works). The BACKEND of a
   dev boot is the app-repo checkout's own SOURCE_REPO python — but a bare
   worktree has no `.venv`, so the driver names the interpreter explicitly:
   the door interpreter (or `UI2_PROOF_PYTHON`) rides electronEnv as
   `HERMES_DESKTOP_PYTHON`. Without it the app's answer is
   `bootstrap-needed` and the renderer wedges on the 'Set up Hermes Desktop'
   first-run choice (field-proven qri-proof20, exit 6 with the modal).
   Do NOT pin `HERMES_DESKTOP_HERMES` on a bench boot: field-proven (four bench
   homes, bd_2026-11-13-qri) the override re-parents the app's ensure to the
   DEFAULT profile — a root fork spawns at the bench home, the pre-ensured
   satellite goes orphan, every named-profile ticket answers `bootstrap binding
   rejected`, and the renderer wedges on the first-run setup modal (exit 6).
   The b9b36c9-era app cannot bench at all (App generation note above).
   The bench also needs disk headroom: a full Data volume surfaces as
   gateway-ensure timeouts and `unable to open database file`, not ENOSPC.

## Bench profile law (field-proven 2026-11-24, bd_2026-11-13-iqf)

**Bench-home corollary (field-proven 2026-11-24, bd_2026-11-13-qri):** `--out`
must sit OUTSIDE the native `~/.hermes`. A bench home under the native root is
treated as profile mode of the native install (`hermes_constants._hermes_root_of`
forces the native default root for any `HERMES_HOME` beneath it), so the fork's
profile registry never sees `ui2bench`; an app that names the active profile on
registry API requests then 403s `profile_scope_mismatch` on every plugin call
(exit 6 with a "workflows unreachable … profile_scope_mismatch" sidebar).
The driver refuses such `--out` at preflight (exit 4). The repo's `captured/`
dir or a TMPDIR path are the sanctioned hosts; copy the finished set wherever
the bead's ledger wants it afterwards.

One gateway per host serves every profile: while a live host gateway exists,
`gateway ensure` for the DEFAULT profile ATTACHes or refuses — a bench fork
under the default profile cannot exist ("The host gateway already serves
profile 'default'"), and a COPIED `gateway_state.json` poisons the fork's
profile reservation ("Gateway runtime already owns profile <real home>").
The bench therefore homes its backend at a satellite profile `ui2bench`
inside the bench home: the profile config carries `gateway.standalone: true`
(the sanctioned opt-out that STARTs beside the host multiplexer),
`HERMES_GATEWAY_LOCK_DIR` points inside the bench (the host rendezvous record
is invisible both ways), and `<userData>/active-profile.json` pins the app's
launch profile. Consequence: every trusted input — `settings.runs_root`,
`settings.tray` — lands in the BENCH PROFILE's config, never the shared one,
and teardown's revert + `gateway stop` are bench-local by construction.

## What the driver owns and touches

* Fresh Electron `--user-data-dir` per run (isolated user data; dodges the
  single-instance lock; dodges stale plugin decisions).
* Bench-local `HERMES_HOME` with the staged candidate and COPIES of the
  read-only discovery/state files (`spawn-ledger.json`, `gateway_state.json`,
  `auth.json`, `config.yaml`) — never a symlink and never the real
  `plugins/` tree: the desktop-half migration would resurrect the installed
  half over the candidate.
* An isolated TEST RUNS ROOT (`DIR/bench/runs`). The pane lists it because
  the driver writes `plugins.entries.hermes-workflows.settings.runs_root`
  and arms the settings-gated tray with `settings.tray` (both `--force`),
  reusing the proven `hermes-workflows-ui-qa` recipe. These are writes to
  the SHARED gateway config for the minutes of the run — trusted inputs,
  reverted at teardown (recorded `before`-absence is restored via
  `config unset`). Teardown records any revert failure and exits 8.
* Owned supervisors only: vite + electron are spawned detached (own process
  groups); teardown SIGTERMs→SIGKILLs `-pgid` for exactly those groups, then
  survivor-scans `ps` by THIS bench's `--user-data-dir` path. It never kills
  by a broad `electron` pattern (other benches and the user's app survive).

## Trusted inputs (provenance)

* `cases.json` — the case manifest. Every seed declares
  `kind: engine_seed | historical_snapshot`. Engine seeds launch live
  (`door_run`: zero-token echo+gate graph through the plugin door, proven
  until `gate.held` appears; `oneshot_echo`: ONE real assistant turn —
  rides the seat default model unless the case pins one, so the directive
  card renders from assistant-role text as the skill requires).
  Historical snapshots are pinned fixtures (run id + `run.json` sha256) read
  via the launch-root fallback; they are NEVER relaunched and must match
  their pinned bytes byte-for-byte or the run refuses.
* `--plugin` candidate bytes, the checkout's `desktop/plugin.js`.

## Failure semantics (nonzero, never a green no-op)

| code | meaning |
|---|---|
| 2 | usage error, or unknown case (prints the known-case list) |
| 3 | known case names a surface not yet wired — explicitly a NEW test, not an existing command |
| 4 | preflight: absent candidate plugin, unprovisioned app checkout, busy bench ports, foreign `--out` dir |
| 5 | boot: dev renderer or CDP target never appeared |
| 6 | API attachment not proven: registry areas missing and/or seeded run row never rendered |
| 7 | capture: zero shots, a PNG under 4 KiB, or missing PNG magic |
| 8 | teardown: survivor under the owned `--user-data-dir` path, or config revert failed |

Engine-seeded runs are stopped through the door (`action:stop`) in teardown —
parked held-gate runners never outlive the bench.

### Tray ownership law (why the tray needs its OWN seed)

The composer strip renders ONLY the FOCUSED chat's owned runs
(`ownedRuns`/`SessionStrip`, desktop/plugin.js:728-737/1288): a run whose
`owner.session_id` is blank (a bare door launch) is PANE-ONLY by the
honest-absence law — a settings-true tray stays hidden. The baseline case
therefore seeds TWO engine runs: run #1 (blank owner) drives the pane and the
directive card; the tray seed relaunches the SAME graph with
`WF_OWNER_SESSION=<the one-shot's session id>` — the door's on-behalf stamp
(`__init__.py` `_owner_stamp`) — so the tray row appears in the seeded
transcript with count 1. The driver parses `session_id:` from the one-shot's
own output (never a fixture edit) and pins it in identity.json.

## Mandatory screenshot review

The driver proves PNG magic, size and hash — it CANNOT make a visual claim.
Every `captures/*.png` must be inspected with `vision_analyze` (see the
`hermes-workflows-ui-qa` skill: capture and DOM success are NOT visual
passes). `report.json` ships every shot as `reviewed:false`; flip the verdict
in the BEAD RECEIPT after review, not in the driver's file.

## Adding a case (later beads)

Append an entry to `cases.json`. If it renders a surface the driver does not
know, capture.mjs exits 3 naming it a new test. Do not "make it pass" by
pointing at `synthesis/index.html`. Wire real renderer surfaces into the
capture section of capture.mjs and extend `surfaces_registry` instead.

## The `gate` case (bd_2026-11-13-qri)

`node tests/proof-harness/capture.mjs --case gate --out DIR` proves the ONE
decision surface end-to-end on the real renderer: the held gate cell, a
trusted option click, the PENDING frame made real by holding the answer POST
at CDP `Fetch` interception (never a staged screenshot), the durable
`[data-gate-receipt]` saved frame asserting the door-stamped
`Answered · <ISO time>` line, the success toast that IS the receipt
(`◇ Answer saved · <answer> · <requester> · <run> / <gate> · <ISO time>`,
review-2 Q2) with its
`View exact gate` action, and the route-away/route-back identity proof.
The seed SIGKILLs the isolated runner at `gate.held` (seed field
`kill_runner_after_hold`), then the driver reads `gates/<id>.json` back from
disk and refuses the run unless: the answer matches byte-for-byte, `_ui` is
literally true, `events.jsonl` is byte-identical before/after (Nothing
restarted — verified for THIS tested runner only, not a universal scheduler
claim), and the gate node was never consumed. Frames 07-11 (08b = a FORCED
real `{ok:false}` door response rendered as the inline failure with
retryable options and no receipt); report.json
entries are `reviewed:false` until the mandatory vision pass.


## Verification (slice A command)

```sh
node --check tests/proof-harness/capture.mjs \
  && node tests/proof-harness/capture.mjs --only directive,pane --out "$PROOF_DIR/set-1" --cdp-port 9394 --renderer-port 5194 \
  && node tests/proof-harness/capture.mjs --only directive,pane --out "$PROOF_DIR/set-2" --cdp-port 9404 --renderer-port 5204 \
  && node -e 'const m=p=>JSON.parse(require("fs").readFileSync(p)).repro.combined_sha256; if (m(process.argv[1])!==m(process.argv[2])) { console.error("REPRO HASH DIFF NOT EMPTY"); process.exit(1) }' "$PROOF_DIR/set-1/manifest.json" "$PROOF_DIR/set-2/manifest.json"
```

The double-run diff is over the repro section — the two runs are fully
independent benches (own ports, own user-data, own seeds), so an equal
combined content hash is reproducibility, not a re-read of one scratch dir.
Committed copies of both sets ride at `captured/bd_2026-11-13-iqf/` and are
re-verified from bytes by `tests/test_proof_harness_repro.mjs` (CI-safe).

On a loaded box (crew waves), first paint can outgrow the 60 s default and
the run dies exit 5 while vite/CDP are healthy — pass
`--paint-budget 300`. Parallel lanes pick distinct
`--cdp-port/--renderer-port` pairs (preflight refuses busy ports at exit 4).
On the 2.1 overhaul layout the WORKFLOWS fleet list docks into the nav rail,
whose right edge sits left of the historical pane-column floor; live cases
run with `UI2_PROOF_PANE_XMIN=0 UI2_PROOF_PANE_XMAX=290` so the seeded row
passes the SAME deepest-leaf + occlusion predicate where the pane actually
paints (the paneRegion comment in capture.mjs names the field evidence).

Before this driver lands, use the existing real-client QA driver:
`node ~/.hermes/skills/hermes-workflows-ui-qa/scripts/wfqa.mjs <cmd> [args]`
against a manually booted bench (setup recipe at the top of
`hermes-workflows-ui-qa/SKILL.md`); capture.mjs automates exactly that loop
and adds identity, seeding, revert and teardown law.

## Packaging decision

`tests/proof-harness/` (driver, case manifest, seeds, committed capture
sets) is a SOURCE-ONLY subdirectory — the ZIP's tests glob is the FLAT
`tests/test_*.py|mjs` set, so nothing under the subdirectory ships, and the
release ZIP stays `desktop/plugin.js` + shipped suite, byte-for-byte
otherwise unchanged. The behaviour spec `tests/test_ui2_proof_driver.mjs`
and the reproducibility spec `tests/test_proof_harness_repro.mjs` DO ride
that glob, so both are declared in `pack.py` `SOURCE_ONLY_TESTS` (with
reason) and mirrored in `tests/test_package_source_only_756.py` — the exact
est-4vnq finding-4 shape: a shipped test executing an unpackaged helper
dies at an unpacked root.

## The `graph` case (bd_2026-11-13-33h, RC ch4 visual grammar)

`node tests/proof-harness/capture.mjs --case graph --out DIR` proves the shared
graph grammar on every expansion mount of the same candidate bytes:

* seeds — three, kinds stated: one `door_run` engine seed (quorum-1 fan-out
  over three items, zero-token fake children through `tests/fake_hermes.py`;
  the strip must render the engine's own ENDED census — the driver computes
  the expected `fanSummary` mirror from the committed `all_results` and
  refuses if the DOM copy disagrees); one `historical_snapshot` (the pinned
  wave6-council shelf fixture, sha256-pinned file, read-only, never
  relaunched — `seed_graph.py` refuses on digest mismatch); one CLEARLY
  SYNTHETIC MF1 trio (done parent, raw `partial` + `cancelled` child rows,
  stamped with REAL `wfcommon.efp` so `run_state` reads `done` for the right
  reason — `SYNTHETIC.txt` in the run dir says so in so many words);
* frames — pane GraphView and fan expansion, one assistant turn echoing all
  three directives, in-chat child projection (10 identities / 14 route
  groups / 28 endpoint echoes are asserted against the pinned law; strict
  crossings are MEASURED at the current geometry and reported as a count of
  THAT geometry only — never transplanted), the threshold ladder on engine
  records, the MF1 item detail (child raw status survives independently of
  the parent aggregate; footer attempt ticks, ghost rings retired), phone
  metrics 390x844@2 and sparse 2560x1440 (window bounds, with an honest
  device-metrics fallback recorded in `identity.graph_measurement`);
* the frozen shelf fixture is never rewritten to fit the audit — the MF1
  rows ride the separate synthetic run.
