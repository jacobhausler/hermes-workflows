# Operator playbook (measured lessons)

Authoring rules for build sprints, fleets of children, and babysitting long runs.
The graph vocabulary lives in [grammar.md](grammar.md), the read model and recovery
reference in [operations.md](operations.md); this file collects the failure modes
observed across many build waves, each rule earned by watching a run die. Holding one
`error_class` and wanting the row for it, not the prose: the death table indexes all of
them — [death-table.md](death-table.md). Terms
used here are defined on first use: the **effective fingerprint** (efp) is the
content hash every node definition carries — when the stored efp equals the hash
of the current definition, the node is current; **interrupted** is the run state
for unfinished work with no verified live runner (see operations.md).

## Build-sprint lanes (parallel agent lanes on one repo)

- **One runner per worktree.** Pre-create every lane's worktree yourself before
  `run`; the goal says "your worktree ALREADY EXISTS, never create one". Two runs
  on the same worktrees — e.g. after a gateway restart killed the first wave and
  you relaunched without noticing the old run resumed too — put two children in
  one branch; the survivor spends its whole budget diagnosing the collision. Use
  a distinct `lane_key` per worktree so the in-flight dedupe refuses the second
  launch.
- **The timeout wall, not the turn cap, is the binding limit** on a slow route:
  work out turns × realistic per-call latency before you pick a `timeout`. On a
  route where each call takes ~80 s, a 90-turn child needs ~2 h — a 3600 s
  timeout kills it around turn 45 with everything uncommitted. A wave where half
  the lanes hit the timeout wall with zero commits shows the `timeout` was set
  from the shape preset instead of measured latency: set explicit `timeout` ≥
  `max_turns` × real per-call latency, or cut `max_turns`.
- **Commit before the timeout kills the lane** — the [source-checkout recovery script](https://github.com/jacobhausler/hermes-workflows/blob/main/scripts/lane_recover.py)
  replays a dead lane's journaled `write_file`/`patch`
  tool calls from its session database into a restore directory, so an
  uncommitted tree is recoverable but lossy; a committed WIP ("`git add -A &&
  git commit -m 'WIP (recovered)'`") is not. Encourage lanes to commit early and
  often in the goal; read a dead lane's commits before paying to re-run it.
- **Merge in dependency order and run the FULL suite after each merge**, never
  after the batch — regressions show up as one existing test failing, and batch
  attribution is guesswork.
- **Lane scratch homes:** lanes commit their scratch `HERMES_HOME` (state.db,
  SOUL.md, run dirs) unless the fixture home is under `tests/` and gitignored.
  The scrub audit and graph gate catch it, but only after you built over it.
- **Size the plan from measured timings, not from hope.** Before choosing lane
  count, timeout walls, or depth, open the last run's `events.jsonl` and compute,
  per node: the wall time of each finished item (`item.finished` minus
  `item.started` per fan-out index) and the spread between the fastest and slowest
  item (the stragglers). From those numbers you can see the realistic single-item
  time, the serial floor for the whole workload, how much a straggler tail adds,
  and how many lanes the work splits into cleanly. Splitting into lanes only pays
  when the items are large relative to that per-item time AND their write-sets are
  disjoint; otherwise the barrier and merge cost eats the gain. Synthesize over
  short per-lane manifests, merge on arrival.
- Give lanes two items each with `file:line` anchors **in the goal**. A lane given
  seven items and "find the code" spends its budget on recon; lanes handed the
  previous wave's recon findings started at code and shipped.
- **For authored work, route the review node to a consenting second profile from
  the start** (the `profile` node field plus the target's `workflow_team.json`
  consent — see operations.md). A review node running under the same profile that
  wrote the change answers for its own work — don't burn a node on it.
- **Never let a lane author its own passing evidence.** A verdict is an exit
  code at a pinned commit; a waiver is an artifact the lane cannot mint. A new
  test must fail on the pre-change HEAD before it counts as coverage, and a
  repair re-runs the FULL suite — not the targeted test that just failed.
- **A run summary and a child's receipt are an index, not proof.** Fresh-read
  every premise you bake into a successor goal — a head sha, a merge state, a
  pushed branch — and re-verify claimed outputs against ground truth before
  trusting a completion stamp.
- **Cite artifacts as generated, not intended.** A brief, plan or goal that names a
  receipt, fixture or doc path asserts that path exists at consumption time; a path
  that existed only at plan time is a doc lie the lane then pays a turn to disprove
  (the campaign's `receipts/` dir that never existed, the fixture that was a
  runtime-generated temp home). Verify every path you write into a goal before you
  commit it, and name an output by its producer (the node's output, or a run-dir
  path) instead of an absolute path that does not exist yet. The door's validate and
  launch warn on an absolute path cited in a goal/context/question that does not
  exist on this host (`cited path(s) …`), so the row is visible before any child
  spawns — env-rooted (`$HERMES_HOME/…`), templated (`{run.KEY}`, `<id>`, globs) and
  relative tokens are skipped as runtime/origin-unknown.
- **Amend re-queues a failed or expired node only when its effective
  fingerprint moves.** Budget keys (`timeout`, `max_turns`) never move it, so a
  budgets-only amend leaves a dead node dead: change a definition-bearing field,
  and confirm the node is listed in `will_rerun` via `dry_run`/`diff` before
  replacing the graph.
- **Lane-dirty wreckage is one lookup away.** A re-drive onto a dead attempt's
  uncommitted TRACKED changes refuses at admission with `error_class:"lane_wreckage"`
  before any spawn, and the refusal row (in `runner_exit.json` and the
  `run.lane_wreckage` event) already names both banking paths: the named stash
  command (`bank_cmd`: `git -C <lane> stash push -m redrive:<run>:<node>`) and the
  **`bank_patch` retrieval path `<run>/wip/<node>.patch`** — the offender row carries
  that string verbatim; `mkdir -p <run>/wip` first, the runner never creates it. Bank,
  re-drive, done; if the tree is gone, see the
  [source-checkout recovery guide](https://github.com/jacobhausler/hermes-workflows/blob/main/scripts/lane-recovery.md) for commands,
  worktree paths, and the timeout corpus.
- **The clean-lane scan checks the will-rerun lanes, not every lane (#809,
  est-sy342.21).** At startup and in every door response one predicate
  (`wfcommon.lane_wreckage_scan` with `skip_committed=True`) probes only the nodes this
  re-drive would actually re-execute: a node whose record is a CURRENT (efp-valid)
  committed `done`/`partial`/`skipped`/`failed` verdict is replay-skipped — its lane
  never runs again, so post-commit dirt sitting there cannot hold the run hostage —
  while a def-drifted (stale) or cancelled record reads pending and its lane stays
  scanned: that lane IS the one this re-drive walks onto. A skipped verdict re-enters
  the scan when its node re-runs again — `redrive` drops only the FAILED records (the
  done/partial/skipped receipts stand as preserved; drifted receipts re-run only under
  `mode=new-fingerprint-rerun`), and an amend invalidates them via efp.
  The retry seam (est-orcj9.383) is the deliberate exception and is UNCHANGED: there
  the node is about to re-run, record or no record, so a dirty declared lane still
  refuses the rung before the backoff wait, the budget draw, and the spawn.
- **The lane verdict rides the door response, so you read it before the boot refuses
  it again (#809).** Startup, `amend`, and `status`/`wait` share the one scan, so the
  verdict the owner reads and the refusal the boot makes can never disagree on the
  same bytes. `amend` returns `lane_wreckage: [{node, lane, dirty, bank_patch,
  bank_cmd}]` (the boot refusal's shape) whenever the NEW graph has a dirty will-rerun
  lane; when the respawn was observed, `applies` names the BLOCKED re-drive and the
  `hint` leads with the bank command instead of promising automatic continuation
  (lifecycle unchanged: the graph swap is durable and the respawn is still attempted —
  the boot simply refuses until the WIP is banked). `status` on a dead interrupted run
  whose `runner_exit` records the refusal gains a FRESH-scan `lane_wreckage` key,
  `explain` names the blocker, and the `next` row carries `blocked_by:
  "lane_wreckage"`, the rows themselves, and a `note` with the exact stash command /
  `bank_patch` path. `wait` rides that same payload (it returns the status read at
  every boundary and at its self-yield), and once you bank, the same read returns a
  bare `wait` — the fresh scan is the truth, not the stale refusal. The key appears
  ONLY where the refusal is a recorded fact (a run blocked by something else earns no
  lane verdict) and ONLY over declared `repo:` lanes (scan-free law).
- **The fingerprint law is in prose, not archaeology.** Which node fields move an
  efp (and so re-drive a committed node on amend) and which are inert annotations is
  tabled in [operations.md](operations.md#the-efp-field-law-which-fields-move-a-fingerprint-fp_rule_version--2);
  an inert-only `patch` amend is the annotate verb — change the record, keep the result.

## Fleet children (audits, censuses, sweeps)

- **Write-first contract on flaky providers:** children create the artifact file
  FIRST and append findings after every 1–2 probes; the final answer is a pointer
  line. A connection-error death otherwise loses a finished investigation whose
  evidence already landed.
- **FILE-FIRST for big payloads:** any child whose answer can exceed a few KB
  writes the artifact to a file and returns only `{path, ≤200-char summary}` — a
  huge JSON answer line-truncates and fails schema, losing finished work.
- **Size the fan-out to the container's memory cgroup** (`memory.max` /
  `memory.current`), not host RAM — children are processes inside it; an OOM kill
  mid-wave takes parent and children and discards everything not mirrored.
- **Durable ground:** copy every lane artifact out of ephemeral scratch into a
  durable directory the SAME turn the wave lands; later waves read only durable
  copies.
- A lane emitting the SAME tool error repeatedly is looping, not working:
  `status` shows rising idle with flat counts — `stop` it (or amend it out) and
  run its 3–5 probe commands yourself; sibling artifacts usually hold the answer.
- Every child gets the same hard-rules preamble in `context`: read-only on
  production, writes only under one named scratch dir, forbidden hosts named,
  honest-unknown valid, invented evidence not, cite exact commands + values.
- **Fan-out waiting and committing are separate rules:** the commit bar is the explicit `quorum` when set, else majority (`len(items)//2 + 1`), clamped to non-cancelled items. The WAIT default flipped (bd_2026-11-13-eh1): with `quorum` unset and 3+ items a wave RACES at the implicit majority — un-started lanes are cancelled at the quorum moment and already-running lanes are never auto-cancelled (zero-loss: they land their answers and commit); a wave of 2 or fewer waits for every item. The pre-flip wait-all behavior is now the authored opt-out: `quorum_mode:"all"`. `quorum_mode:"settle"` also waits for every item but commits at the any-one bar (1 of n): one committed lane commits the node done with the failed lanes named in `failed_items`/`all_results`, and the node fails typed only when zero items committed (the all-settled shape). An explicit `quorum:<n>` keeps the pre-flip cancel behavior at an exact bar. When stragglers may still land useful work, add `quorum_drain_s:<seconds>` (>= 0, legal on any racing wave): on an explicit-`quorum` wave it defers the authored cancel by one drain window (unset/0 = immediate kill at quorum); on the flipped-default wave it replaces the zero-loss shape with a bounded kill (0 = bare-majority full immediate cancel). Read `failed_items`/`failed_detail` on a committed node — done does not mean every item passed.
- **A launch that answered with an error may still have launched.** When a
  `run` response dies in parse/transport, check `list` or
  `status lane_key=<key>` before re-issuing; launch pollers with a `lane_key` so
  a retry dedupes against the incumbent instead of double-spawning.
- **Never set `quorum` on a fan-out whose contract is an every-item verdict** —
  census, drift probe, per-repo audit. The first N completions cancel the
  stragglers and the aggregate commits `done` with a silent coverage hole
  indistinguishable from green; control cost with a cheaper item instead of a
  race.
- **Force every child through a schema with one closed status enum** (e.g.
  `confirmed|drifted|unknown|blocked`): a fixed vocabulary is what makes the
  consolidator's tally mechanical; free-text verdicts are unmergeable and invite
  interpretive synthesis at the one step that must be arithmetic.
- **Fleet lanes never hold a control-plane credential.** The parent keeps the
  token, lanes are forbidden from calling the control plane, and each lane
  records WHERE a call would have been needed — parallel mutation of a shared
  control plane is prevented, not cleaned up.
- **Suspect the parser before the fleet:** when a parent's mechanical recount
  over lane artifacts returns MISSING/0 for EVERY file, dump one raw artifact,
  fit the regex to its actual shape, and re-run the recount before declaring the
  wave failed.

## Babysitting (read the status model, not `ps`)

- **Stall detection needs a signature, not a hunch.** Idle growth with flat
  `api_calls` is necessary evidence, not sufficient: a healthy long-reasoning
  lane legitimately writes nothing until it answers (one in-flight call IS flat
  api_calls on a slow route). Corroborate on the log tail (`node_facts`, the
  child's `logs/<id>.a<n>.log`) and process state before you `steer`; answer
  every kill with a same-pass re-drive (`stop`/`kill` + `amend`, or let the
  watchdog tick revive it) — a kill without a re-drive strands the lane exactly
  as thoroughly as the wedge did.
- **The host kills a long tool call at its own deadline** — typically around 420 s
  on the default concurrent-batch setup, but host-dependent, not a plugin
  constant. `wait` self-yields in 330 s segments with a "call wait again" note —
  loop on `wait` until terminal, and never let your own sleeps approach that
  deadline.
- **STALENESS law for any external observer:** a node record stays present with
  its OLD efp (effective fingerprint) while a re-run is in flight — the new
  record replaces it only at commit. Freshness = stored efp EQUALS current
  `wfcommon.efp(byid, node)`; efp presence proves era, not currency. Reuse
  `wfcommon.node_rec`; never invent a second validity rule.
- Failed fan-out nodes still commit survivors (`output.items` + `failed_detail`)
  — read them before rebuilding; and inspect a capped child's partial files
  before paying to re-run it.
- Recover publication-only failures publication-only: keep the finished
  investigation, amend only the failed handoff with an explicit fenced-JSON
  result contract. CLI banners around bare JSON can make a substantively
  finished review fail schema parsing.
- **A node re-run is a cold start:** the child restarts from zero with no memory
  of the dead attempt's side effects. Keep nodes small and idempotent; make
  side-effecting goals re-check external state before acting.
- **`seat_wait` is admission starvation, not a defect** — it spent zero tokens
  waiting. Re-drive when seats free and stagger same-seat waves; never edit the
  def to chase it, and reach for no per-run seat-cap knob — the pool truth is
  the operator's alone (the per-run ceiling key was deleted; see operations.md
  §Global agent-seat admission).
- **Dispatch caps doctrine: guards mechanical, judgment only in graph seats.**
  Caps are per-subject interval / per-tick / live-laps numbers — the cap is a
  meter, never the governor's opinion: it stops dispatch, it never evaluates the
  work. Lanes are terminal on the subjects their guards watch: a capped lane
  closes with what it harvested (`partial` + `budget_exhausted`, or `seat_wait`
  without ever spawning) and does not re-litigate the cap. Mechanics: the owner
  clamp in grammar.md (Per-run concurrency), RunBudget and pool caps in
  operations.md.
- **Author world-observation machine gates by probe polarity:** exit 0 on ANY
  decisive verdict (good or bad), 1 while undecided, 2 on probe error itself.
  An exit-0-only-on-green probe makes a red reality poll until the gate timeout
  and the run gets a failed gate, not a verdict.
- **Wake-lane reply contract — drift is the default:** a wake route whose job is
  pipe-stdin/echo-stdout needs an explicit reply contract: one mechanical line,
  no commentary, no cards, no status prose. Long wake lanes outlive context
  compaction and the drifted transcript reads as house style to the next leg;
  zero user corrections is not ratification. Write the contract skill (literal
  reply shapes, per-reply draft-time check) before the lane is 100 messages old
  (operations.md, mirror law).

## Death table (signature → repair index)

A pure index over shipped behavior: one row per `error_class` token the engine
already emits — the closed `wf.py` `ERROR_CLASSES` set every `node.failed`
(record + event) must carry. Nothing here is a new mechanism; each class's full
law lives in the cited doc. Every row surfaces in `status`/`wait` payloads
(`failed_nodes`, `node_facts`) and `events.jsonl` (`node.failed`) unless noted.
Read the class, not the prose.

| error_class | Signature / where it surfaces | One documented repair |
| --- | --- | --- |
| `answer_schema_invalid` | Fenced answer PARSED but failed the schema; terminal, outside both ladders | Fix prompt/schema — the answer's own defect (`validate()` misses quoted) |
| `bead_close` | The runner's own store read-back shows the claimed close did not happen | Read the receipt row on the record; close for real, then re-drive — never retried |
| `budget_exhausted` | A RunBudget cap refused the spawn BEFORE submit, billed nothing | Raise the run budget or shrink the wave (operations.md) |
| `cancelled` | A `stop`, or a fan-out straggler at quorum; the run reads `stopped` | Never a failure. `python3 wf.py run <run_id>` resumes a stopped run; `wait`, `amend` and `redrive` do not |
| `cap_exhausted` | The core's own `max_iterations_reached(n/m)` stamp | Raise the cap with answer-writing calls counted, or split the node (budgets.md) |
| `ceiling_exceeded` | A telemetry sample observed the node over its declared `max_api_calls`/`max_input_tokens`; the child tree is killed and the error names ceiling and observed value | Amend the declared ceiling, or tighten the node's work so it fits — terminal, neither ladder touches it (grammar.md) |
| `config_input` | rc!=0 within ~8 s of spawn (WF_CONFIG_INPUT_WINDOW_MS retimes) + `Unknown provider '<alias>' …` marker | Fix the provider pin or seat config; a re-run dies identically |
| `crashed` | Lane exited without a typed artifact receipt (e.g. `crashed: graph invalid`) | Correct the graph/definition and amend — a recorded fatal crash is not wait-recoverable |
| `declared_failure` | The child's own `node_outcome` token declared failure | Read the child's answer; deterministic, outside both ladders |
| `door_wait` | The W0 admission door refused the spawn BEFORE Popen: create-rate red (>=3 convoy+create outcomes in 180 s, ADMISSION_BROKER_STORM_WINDOW_S) and the bounded park could not be afforded or was still red — the seat_wait twin, the child never existed | Re-drive re-gates once the storm window ages out; read the door (`seats:true`); `WORKFLOW_DOOR=off` bypasses the broker (operations.md, admission door) |
| `early_death` | Progressed death, bounded set | Automatic: ONE machine-resume re-drive (`retry.bounded`) |
| `effect_receipt` | Declared effects with no provable receipt at commit; proven-fail | Write/prove the artifact, then re-drive — outside both ladders |
| `fanout_empty` | A settled router with no satisfiable edge (`on_fail:"skip"` included) | Fix the items source; the empty router fails the run by law |
| `fatal_quota` | A 429 whose own text carries a reset horizon beyond the run's reach | Switch models until the horizon passes; the seat cache refuses launches on that model |
| `forbidden_model` | The resolved route hits the seat ∪ graph forbidden floor | Re-pin to a permitted model (an invalid seat floor fails closed) |
| `incomplete_work` | done/partial over a declared `repo:` lane with uncommitted TRACKED changes (`lane_dirty`) | Commit in the lane, then amend/re-run re-drives the node |
| `inputs` | Explicit `inputs:` ref missing or unresolvable at spawn | Fix the ref — a committed `skipped` head is the one sentinel exception |
| `item_record` | Fan-out aggregate refused: per-item records do not back the claimed completion | Read `record_problems`; re-drive the named items |
| `killed` | A node-targeted `kill`; siblings and the run keep going | Re-drive in the same pass — the law above in Babysitting |
| `lane_wreckage` | Admission refuses: uncommitted wreckage from a dead attempt | Bank first (`git stash push -m redrive:<run>:<node>`, or a patch at `<run>/wip/<node>.patch`), then re-drive |
| `lease_busy` | rc=130 carrying the CLI's own lease notice; collision, not a verdict | Automatic: ONE bounded re-drive as a FRESH session |
| `left_live_descendants` | Exit-0 verdict while the spawn's /proc tree was live; terminal | The verdict comes from the exit code after the tree drains — never from chatter |
| `malformed_turn` | Reply is a serialized tool call rendered as text (tool-call-as-text) | Bounded set: re-drive; the text is not harvestable |
| `precondition` | Zero spawns: unmet `requires`, `blocked_by_partial_ancestor`, or `publisher_ungated` | `amend` the missing field, set `after_partial:true`, or land suite proof upstream (grammar.md) |
| `provider_400` | The provider refused the request itself (400) | Fix the payload/model params; never retryable |
| `quorum` | A fan-out node died so N is unreachable; survivors still commit | Read `failed_detail`; re-drive only the dead items |
| `quota_exhausted` | The deterministic account-state 429 (E21): the machine form `quota_exhausted{identity, reset}` rides the record (`reset: null` when the provider names no horizon); fails at ATTEMPT 1, zero transient draws, and the class never consumes the attempt cap | Amend to a funded identity, or wait the named horizon out — a bare re-drive re-meets the same account fact (AGENTS.md §3d) |
| `ratelimit` | The `credentials are rate-limited for <model>` banner; parks at jittered ~5-min intervals | Wait the window out or switch model — the error text is verbatim for the switch |
| `route_inexpressible` | A `require_route` lane whose pin the CREATE launch argv cannot express: the gateway freezes creation overrides at `session.create` (the old est-yq2xq/#709 funnel strip is deleted, est-2fdpl), so the builder must carry `-m`/`--provider` (or a `-p` profile face) onto the argv — a pin it did not carry refuses typed; the judge runs on the create face, and a proven titled RESUME strips the pair afterwards (the route rides the session's frozen create). The seat's rc=2 `Resume retains gateway session policy` refusal carries the same class (est-sy342.101): the pair rode a resume face, the session had already frozen its route, and the death is terminal at one attempt — re-driving hits the same refusal | Route the pin through a profile the host resolves, repin an expressible seat, or opt the lane into the fallback (`require_route:false`) |
| `route_substitution_denied` | A post-admission substitution would bill a route other than the proved-alive receipt | Amend the node to the route you accept (or delete the receipts and re-admit through the door ping) |
| `route_unavailable` | The door's submit ping proved a pinned route dead, or `served_model` contradicts the receipt | Fix the pin/fallback ladder — never a silent re-billing |
| `schema` | Answer missed the schema after its one correction retry (enum misses included) | Fix the schema or the goal prose; a misspelled verdict never commits |
| `seat_cap` | The seats knob named a non-integer or a value outside [4, 128]; the door refuses the whole launch | Fix `WORKFLOW_MAX_SEATS` / config `workflows.max_seats` |
| `seat_unsupported` | Semaphore full and the host exposes no process-ancestry channel | Set `WORKFLOW_MAX_SEATS=0` on such a host — nested runners there are unsupported |
| `seat_wait` | No global agent seat freed within the node wall; `exhaustion_reason: queue_timeout`, zero tokens spent | Re-drive when seats free; size waves to the resolved seat cap |
| `session_create_failed` | The CLI could not find or create the exact titled workflow session; the trailer is CAUSE-BLIND; TRANSIENT UNDER LADDER (est-sy342.34, reversing #787) | Read attempts_log (class verbatim per attempt); a permanent denial costs the node its capped ladder, not the roster |
| `spawn` | Spawn-time death (e.g. the target profile deleted before Popen) | Restore the target profile/consent; never a silent fallback |
| `stale_graph` | An amend moved the efp at the Popen instant; the queued definition never launches | Usually none — the scheduler consumes `restart.request` within one tick and re-drives under the CURRENT definition (bd_2026-11-13-oaro: the wave is deleted) |
| `submit_outcome_unknown` | The child's report cannot establish whether the gateway accepted its prompt | Check the existing admission and effects before resubmitting |
| `timeout` | The node wall closed; bounded set | Raise the wall/shape presets, or split the work (budgets.md) |
| `transport` | A transient provider sentinel line, marker verbatim on the record | Automatic: the bounded transient ladder (transient-retry-window.md) |
| `transport_exhausted` | The persisted retry window met the author cap before the first spawn of the boot | Fresh lap after provider recovery — restarts cannot re-grant a spent cap |
| `unresolved_model` | A model-not-found marker or a model-id 404; distinct from a generic 400 | Fix the model id/alias; never retryable |
| `unknown` | The harvest-time default | Read the raw tail — a typable death landing here is a drift alarm, not a verdict |

Typed deaths beyond the class set (same read model, all in operations.md):

- **`lifetime_cap_spent`** — a `node_facts.refusal` value, not an error class: the
  node's persisted re-spawn grant was spent before this boot and nothing
  spawned; re-running the same graph dies identically until the ledger resets.
- **`interrupted`** — a run state, not a node death: unfinished work with no
  verified live runner. `wait` (or `amend`) re-drives it; let the watchdog tick
  revive it — inspect saved outputs and uncertain side effects first.
- **Silent death** — detector, not inference: `runner.reaped` (plus one
  `node.interrupted` per falsely-claimed record) lands in `events.jsonl` before
  the replacement runner spawns.
- **Wedged `runner.lock`** — the lock truth of a run dir is `free | busy | eacces |
  wedged`; `wait` heals only the proven-wedged shape, and the operator hatch is
  `release_lock`, which REFUSES unless zero live holders are proven.

## Admission and metering

- Guards mechanical, judgment only in graph seats: a zero-LLM script decides
  WHETHER a subject deserves a judgment lap; anything a regex cannot prove is
  left untouched for the graph, and the woken session is forbidden from
  hand-promoting. Every dispatch is capped by an explicit number — per-subject
  interval (e.g. 1/hr), per-tick launches (e.g. ≤3), live laps (e.g. ≤4) — the
  cap is a meter, never the governor's opinion; when the meter says full, the
  tick ends without judgment.
- Lanes are terminal on the subjects their guards watch: no re-publish from
  inside the lane. A re-publish would bypass the very guard that admitted the
  lap; the next tick re-reads the shelf state instead.

## Ergonomics

- **Never hand-transcribe graph JSON over ~2 KB** — build the graph as a Python
  dict, `json.dumps` + `json.loads` to validate, then emit the compact string
  verbatim (or write it to a file and use `graph_path`). Generated graphs launch
  first try; hand-pasted ones waste calls on bare `not valid JSON` errors.
- **Model routing: pin provider+model when it matters.** A literal id that is a
  profile alias's TARGET can resolve differently than the alias (HTTP 400/404
  from the wrong route), and an alias can preflight its bare name to the provider
  and die 404 (`opus` → `anthropic/opus` while the alias meant `claude-opus-5-5`).
  For anything but the profile default model, pass
  explicit `provider` + literal `model`, read the `run` response's resolved route
  table — and check the child's served-model stamp before trusting execution.
- Bound reasoning effort as well as turns on recon nodes: set an explicit effort
  level, make recovery consume existing artifacts, narrow unfinished checks;
  raising the timeout alone does not make a child write its conclusions.
- For a graph you'd build the same way again: `save` it with a trigger
  description (plus `source` for provenance). One-offs stay in their run dir.
- **Put an operator gate only where the owner can actually veto.** A decorative
  gate self-releases on `hold_timeout`+`default_option` anyway — it adds
  ceremony and stall risk, not safety.
