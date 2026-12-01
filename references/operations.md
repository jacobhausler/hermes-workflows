# Run operations and read model

Use `workflow{action:"run", graph:<object>}` (or `from:<saved-name>`, or `graph_path:<absolute-local-JSON-file>`), then `status` and `wait` with the returned `run_id`. The runner outlives your turn: terminal transitions wake the owner session (`wake.jsonl` is the ledger); after a host restart or a swallowed wake, sweep your open runs once with `status`/`list`, then `wait` them to a boundary or revive an `interrupted`. For a reusable graph, `save` first and `run from:<name>` next; `library` lists it richly (name, description, tags, provenance, path-relative id). Discovery is a CONTINUOUS admission gate (est-2ek.1.828, owner ruling 16): every shelf graph is structural-validated at every listing (defaults fill + the door validator, after envelope normalization, no route/model ping) — an entry that fails is omitted as a typed `skipped`/`quarantined` row and never replays from discovery; passing entries and bare legacy bytes are byte-identical rows. Optional study-only `submit` takes `why_not_library` (>=80 chars) and quarantines the submission under `runs_root()/inbox`, never the library; `inbox` lists submissions newest-first for a human-gated promotion review. Ordinary one-off `run` executes without lookup, tags, save or submission. `graph_path` is for an unsaved caller-authorized local file on run/save/amend, not a remote path. `/wf` is an optional library front end.

A run may be running, held, interrupted, done, failed or stopped. Running requires a live process with the exact runner command and run identity; a persisted PID or parked marker is not sufficient. Held gates and interrupted runs do not count as running. List responses include full-census `counts` and `total` even when the recent-runs page is truncated. `interrupted` means unfinished work with no live runner: inspect saved outputs and uncertain side effects before explicitly resuming with `wait`. A recorded fatal runner crash is `failed` and needs correction/amend rather than repeated wait/respawn. Every `status`/`wait` payload carries the derived `next` — do what it says and `wait` again until it is empty; alongside it rides the derived `failed_nodes` (`[{id, error, error_class}]`) — WHICH nodes died, derived from the same efp-valid committed states the status verdict used, never stored; a crash verdict with no failed node reads `[]` (honest absence: the runner died, not a node) (`wait` self-yields with a "call wait again" note before a terminal state to stay inside the host deadline). On a held gate `next` names the gate and its options: ask the owner, then `release` with the exact answer. A machine gate may park without a child; read its check attempt, last exit/tail and deadline. For what any of these deaths mean and the single sanctioned fix, the death table indexes every typed `error_class` — signature -> where it surfaces -> the one documented repair: [death-table.md](death-table.md).

`status.nodes` uses committed results for scheduling and projects an uncommitted child spawn as running only when its recorded process identity is still verified. `blocked_by` points to unfinished ancestors, or — hw-p2g, only while a runner is live — to the agent wave a ready gate's decision waits behind (`gate deferred behind running wave: <ids>`, from the `gate.deferred` event). Child spend metrics are cumulative across attempts/graph amendments. Liveness and heartbeat come only from exact, currently verified child process/session identities: `active_spawns` lists all active fan-out children, while `active_spawn` retains the first for existing consumers. Node and per-item metrics do not count old unended database rows as live; missing current activity means unknown idle, not zero. Not every run has a metrics row. Missing API-call evidence is unknown, never zero; retry after uncertain effects may duplicate them. Failed and partial nodes ship `node_facts` (`error_class`, `refusal`, `attempts`, `attempts_log`, the child's `final` words, `log_path`, `prompt_path`) beside the error line; `refusal` names the class of a final exhaustion verdict (`lifetime_cap_spent`: the node's persisted re-spawn grant was spent before this boot, so nothing spawned — re-running the same graph dies identically until the ledger resets) and reads `unknown` on every ordinary death. A turn-cap death (`cap_exhausted`) is typed only when the child's core quiet-turn report carries the loop's own budget stamp (`max_iterations_reached(n/m)`); prose about turn limits is never trusted, and an untyped budget death stays `unknown`. The runner is process-tree aware (#61): an exit-0 spawn is judged only when its /proc tree is empty — progress chatter over a live tree is `left_live_descendants` (a verdict comes from the run's exit code after its tree is empty, never from prose), a fenced answer over a live tree commits `partial` with `tree_proof: dead` + `tree_descendants` (the solo `node.finished` event carries the class too when a tree had to be accounted for), and every retry proves the prior attempt's tree dead before re-spawning or fails closed. The walk is recursive and the tracked pid-set persists across the retry ladder: double-fork/setsid descendants that reparent are still found and re-adopted, never under-counted. Registry rows (the survivor registration a detached descendant may pin) are CLAIMS, never permissions: a row authorizes a signal only while /proc still vouches for its occupant (kernel start-tick equality at registration time), legacy rows are inert, and a boot sweep that ends stuck/unknown blocks admission before any child spawns (#80: after PID reuse, an unverified row is a loaded gun at a stranger; an alive predecessor tree is never scheduled over). An unreadable /proc is unsafe, never empty (fail-closed, same family as the submit-time alive-proof gates); a machine without procfs keeps the honest-empty degradation. An adopted orphan whose tree outlives it never commits a clean `done` — the completeness error rides with the answer. Those `tree_*` keys appear only when a tree actually had to be accounted for. Stale runner exits do not suppress amended work. A pruned/skipped node is terminal, not done output.. A child that dies rc!=0 within ~1 s of spawn on a provider/alias config marker (`Unknown provider '<alias>' …`) is typed `config_input`: a deterministic input error, failed on the FIRST attempt with the respawn budget untouched — fix the node's provider pin or the seat config; a re-run of the same graph dies identically. A child that exits rc=130 carrying the CLI's own lease notice (`Stopped waiting for another Hermes process on this session. Your message was not processed.`) is typed `lease_busy`: another Hermes process held the session lease and the message never reached the model — a transient collision, so the node gets ONE bounded re-drive as a FRESH session under the next attempt key (never a resume of the busy session), preceded by `node.retrying error_class=lease_busy`. A rc=130 death without that notice keeps the ordinary classification. Exit 0 is not success (est-imp1z, WF-GRAFT-2): every CLI-backed settle — the rc=0 settle, an rc!=0 death that would otherwise land `unknown`, and the adoption path for an orphan whose rc is unobservable — is judged by the pure classifier in `outcome.py`, `classify(returncode, output, token)`, whose authority order is fixed: the child's self-reported `node_outcome` token, then transient provider-error sentinels, then the exit code. The token contract (`{"node_outcome": "success"|"failure"}` as the tail of the final reply, prompted on build-shape spawns; the final token wins over earlier ones) is the node's own verdict and outranks a clean exit and any parseable fence — a declared failure types `declared_failure`, deterministic by definition, outside both retry ladders. A transient sentinel line types `transport` with the verbatim marker on the record so only the bounded transient ladder may re-drive it (that ladder's own api_calls/tool-progress gates still own the decision); sentinels are matched PER LINE, never across the capture, so a node that merely mentions "429 lines" or "HTTP-429 handling" is never misclassified. A token declaring success outranks a sentinel — finished work is protected from a spurious retry — but manufactures nothing: the schema/answer law stays in force. A fenced answer that PARSED but missed required schema keys is typed `answer_schema_invalid` (sys-bknard): the harvest declined a parseable answer; terminal like `schema` — outside both retry ladders — and the quoted error names the validate() misses (or the noise-only shape) instead of the #102 dead-session line.

`run.blocked` retains `failed` (failed node ids) and `blocked` (pending node ids gated by dependencies), and adds `unconverged` (done/partial ids whose descendant closure reaches a blocked-pending node) plus `blocked_by` (map from each blocked-pending id to the failed ancestor ids that gate it, including transitive ancestors). Lists preserve graph order. It also carries `residue` — `data_dead` (blocked ids reachable from a failed node over data edges only: they need the dead work redone), `order_dead` (blocked only through an `order_only` convoy edge: their own work never depended on the death) and `verdicts` (per `unconverged` id, `{status, verdict}` where `verdict` is the committed output's `verdict` string or null — read the verdict, never `status` alone: a `done` merge seat whose verdict is `not-approved` merged nothing) — and `dead_letter`: per failed id `{error_class, attempts, final_empty, attempts_log, last}`, where every `attempts_log` entry and `last` carry that attempt's own `tool_calls`/`api_calls` from state.db (absent when no row exists — never zeros), so an empty final capture is never classified alone. This is event legibility only; `WORKFLOW_FAILED` and the retry/respawn policy are unchanged. There is no runner dead-letter verb. A released-past-a-dead-convoy-member node logs `node.spliced` `{node, past:[dead ids]}` once before it runs.

`steer` queues text without interrupting a child. A child can pull its spawn-time steering through `inbox`; its high-watermark excludes later lines until a future spawn. A failed branch does not block steering to an eligible sibling while the runner is verified live. Failed nodes still require `amend`, and a terminal run without a live runner refuses steering. Revision checks and child inbox authorization are unchanged.

**Seat-pool occupancy (`status` + `seats:true`) — RETIRED on this candidate (SLIM-30 WP-21).** The opt-in engine-wide `seats` block was a zero-consumer read; `status` no longer attaches it and a `seats:true` arg is inert (the door never rejects it, the payload simply has no `seats` key). Pool truth is still readable from disk where you need it: the ledger files admission itself writes — `<seats>/*.json` tickets, `<seats>/.cap` (+ `.cap.src` provenance, w2N-14), `<seats>/queue/*.json` FIFO markers — and seat starvation still arrives typed as `seat_wait` with the `queue_timeout` clock (death table). A future supervision surface re-derives from those bytes; the read that retires pgrep is an open item, not a promise.

`amend` accepts a whole replacement graph or `patch:{"nodes":{"<existing id>":{"<field>":value}}}`. The patch merges fields per node; null deletes a field, and `name` is the only optional top-level field. Unknown ids, id changes, new nodes, and other patch keys are refused. Patch and graph sources are exclusive. Both forms pass validation, revision checks, and route admission. `amends.jsonl` records the resolved whole graph.

During a live wave, amendment admission is durable but does not interrupt or reschedule siblings. The runner consumes `restart.request` and reloads at the next wave boundary. Unchanged sibling commits replay-skip; changed definitions and their descendants rerun. The response distinguishes observed consumption from durable admission that the runner has not yet consumed. `dry_run:true`, or `diff`, previews added, removed, changed, `will_rerun`, and unchanged nodes without writes or spawns. The legacy `will_reset_running` field lists live records at admission, not proof that children were killed. A fresh runner during interrupted recovery may reset live work. The preview also includes a unified `graph_diff`.

`run` with `dry_run:true` performs launch gates, including route pings, quota checks, and route enforcement, without creating a run or runner. `validate` performs static checks without liveness pings. Stop is not rollback; external effects need reconciliation before a rerun.

A committed unhandled node failure emits `node.action_required` before independent siblings drain. The notification does not declare the run finished; it grants no new scope and revokes no existing authority — assess the failure and act under the ongoing user task. Automatic retry attempts, progress events, and individual fan-out item failures do not emit this notice. An actionable fan-out aggregate or precondition failure does. Valid `on_fail` skip and fallback policies suppress the notice; invalid policies and explicit aborts do not. An empty fan-out with `on_fail:"skip"` still follows its existing abort policy. Cancellations, stale-graph refusals, and graceful budget caps retain their existing handling.

The node notice uses native delivery, redaction, and the existing wake ledger. Its inert `transition` field identifies the node, committed definition, session and attempt, graph fingerprint, and amendment generation. A queued notice remains attributable to that revision after an amendment. Replaying or restarting the same settled transition adds no owner turn. Node failure notices are not tier-suppressed. Final run notifications remain separate and unchanged. Delivery remains best-effort; a wake does not guarantee that an owner turn has executed.

Silent death is loud by law (#8 item 2): when a `wait`/`release`/`amend`/`stop` respawns a runner whose predecessor died without recording a verdict (dead `wf.pid`, absent `runner_exit.json` — a stale fingerprint over a recorded exit is NOT a silent death), the tool appends `runner.reaped` (prev_pid + observed reason, once per death) and one `node.interrupted` (`{node, index, pid, skey, attempt, of_runner}` — the runner's item vocabulary) per node record still claiming a live child whose own record fails the spawn-verification law, to `events.jsonl` BEFORE spawning the replacement. A verifiably-live child (per fan-out item index included) is adopted, never interrupted; `status`/`wait` reads never write; falsely-claimed node records are left byte-intact (the events are the record). Watchers can therefore `tail events.jsonl` for `runner.reaped` instead of inferring death from absence.

Owner-session wake visibility has a deliberate boundary (#8 crash-visibility leg): the runner pushes each lifecycle transition — `gate.held`, `run.done`, `run.failed`, including a CATCHABLE crash caught by either exception net — to the owner session stamped in run.json, as finite runner-authored protocol text carrying inert run-id/event fields (graph, validator, child and exception prose stays attributed data). The `run.failed`/`run.done` payloads additionally carry runner-computed pointer fields (#501): `run_dir` (the run directory) and, on `run.failed`, `failed_node_logs` (the efp-valid committed failed-node records' `log_path` set) — omitted when unresolvable, never fabricated, so a woken session reads the failure it was woken for without archaeology. Wakes report facts: they grant no new repair, dispatch, PR or curation scope and revoke none of the authority the woken session already holds — a failed run is assessed and, under the ongoing mandate, repaired, amended or relaunched. A lifecycle event outside the emitted-event registry never goes unnoticed (est-jbcrw class-coverage law): it wakes on the fixed catch-all body and prints `WORKFLOW_WAKE_UNMAPPED_EVENT` on the runner's stdout — a class gap is a loud drift alarm, never silence. Delivery is best-effort and requires a reachable configured endpoint; it is not a substitute for blocking `wait` when push is unavailable. Two typed exceptions suppress the PUSH, never the record (WF-GRAFT-1): a `run.done` whose DECLARED verdict output (top-level `result:`, efp-valid) carries the Hermes `[SILENT]` marker, and a node-subject notice (`gate.held`, `fanout.stragglers`) under a `wake_tier` that quiets it. A suppression POSTs nothing, prints `WORKFLOW_WAKE_SUPPRESSED <run> <event> <reason>` on stdout, and writes exactly ONE probe row typed `suppressed` with `delivered:false` — re-driving the same transition instance adds no row and no POST, so a suppression is recorded once and never retried, and it is never a hole: the ladder, the table, and the fail-open rules are in [grammar.md](grammar.md#wake-noise-tiers-and-the-silent-verdict-optional). `run.failed` / `run.partial` are never suppressed, no tier governs a run-terminal wake, and the operator outbound mirror is untouched by either reason. `wait` can resume interrupted work; `status` is read-only. A CATCHABLE exception can attempt a wake; an uncatchable one cannot: SIGKILL (OOM, a cgroup sweep, `kill -9`) runs no Python at all, so no in-process net can record or push it — the run reads `interrupted`/`held` with no wake, and observation of a killed runner stays external supervision's job (the surviving-enclosing-service leg of #8, unclaimed here). The wake probe `<run>/wake.jsonl` records every attempt (delivered-or-recorded law). Retries of one transition reuse a stable Idempotency-Key; the pinned-core probe measures the core collapsing an in-window retry to one started/completed owner turn. This does not claim dedupe after cache eviction, core restart, or outside that measured window. The wake probe `<run>/wake.jsonl` records every attempt with a tri-state `delivered` field (est-7rudf): `true` delivered, `false` try-later, `null` nowhere-ever. A false row keeps the retry path open (the redrive re-POSTs under the same identity); true-or-null settles the instance, so a respawn never re-notices a transition that landed and a no-op never stamps delivered (at-most-once law). Mirror law (session side): a wake route whose job is pipe-stdin/echo-stdout needs an explicit reply contract — one mechanical line, no commentary, no cards, no status prose. Long wake lanes outlive context compaction and the drifted transcript reads as house style to the next leg; zero user corrections is not ratification. Write the contract skill (literal reply shapes, per-reply draft-time check) before the lane is 100 messages old.

**Phantom wakes** (incident 20261123-101559-ui2-receiptcheck): a wake naming a `run_id` with no run dir anywhere (flat root, profiles, lanes registry) is not a lost stamp — a door refusal returns before ANY registration (`_input_graph` reads first and never mints a run_id; `_create_run` mints and mkdirs the dir before the spawn and the durability proof proves it), and `notify()`'s first act against a missing dir is a silent return, so no kit path can stamp a wake for an unlaunched run; a `status` read answering `no run at <path>` is terminal truth — the notice was confabulated inside the woken agent's own context (the gateway persists and logs every admitted wake turn, and the phantom has neither).

Mixed-version door/runner skew (#152): the door that answers a gate respawns the runner from ITS OWN bundled `wf.py`, so a release from an older install can consume a gate answer into an admission death the old runner inflicts on a newer committed graph (`crashed: graph invalid`) — the answer is then unrecoverable (`gate already answered`) and the lap must be re-walked. Two fail-closed laws keep the answer durable: the door runs the respawner's own admission validator over the committed `graph.json` BEFORE writing `gates/<id>.json` and refuses (`this door cannot drive this graph — drive it from its own tree (<offending node/field>)`, zero writes, hold intact); and a runner that still dies at admission graph-invalid un-consumes any answer whose gate node never committed done/skipped — `gates/<id>.json` -> `gates/<id>.json.unconsumed` (evidence, never deleted), event `gate.answer_unconsumed` carrying the prior answer's `at`, the exit record reads `interrupted: admission graph invalid` so the run stays resumeable and the next release from a capable door re-lands the answer. An answer already committed at a real boundary (node done/skipped) never un-consumes.

## Operator runbook: gates, failure, recovery

Procedure only — what you DO when a run waits on you, when its work dies, and when
the machinery dies. Every step leans on laws documented elsewhere in this file
(pointers inline); repair lines per `error_class` live in [death-table.md](death-table.md)
and the measured field lessons in [operator-playbook.md](operator-playbook.md).
The runbook adds no knob: every flag named here already ships, and nothing on an
operator's to-do list is an opt-in invented for the occasion.

**At a gate** (the run reads `held`). Gate decisions ride wave boundaries:
non-blocking commit pre-wave, park/hold post; a deferred gate journals
`gate.deferred`/`blocked_by` (grammar.md).

1. Read `next`. A held run answers `next: [{"action": "release", "gate_id": "<id>",
   "options": [...]}]` — the FIRST ready gate in graph.json node order (the
   collapse-to-one contract), its `question`, `options` and `context` mirrored under
   `gate`; a broken `when` shows as held with `when_error`, never a silent skip
   (the fail-safe law applies to the read model too). `status` is read-only and never
   spawns; the same projection rides `wait`. On a live row, a `wake` note appears
   exactly when run.json carries the owner-session stamp — then end your turn, do not poll.
2. Ask the owner (or answer inside an authority already on the table), then answer
   exactly: `workflow {"action": "release", "run_id": "<id>", "gate_id": "<gate>",
   "answer": "<choice>"}`. `gate_id` must name a `type:"gate"` node in the run's
   COMMITTED graph — anything else is refused `no such gate node in this run` with
   zero writes. The door does not match `answer` against the options list: options
   guide the human, the graph's consumers read the committed string — so where a gate
   lists options, answer with one of them verbatim. An optional compare-and-set rides
   `graph_revision`: answering under a revision you never saw is refused
   `graph_revision_stale` naming the head, with nothing written; `release` never
   bumps the revision (it does not touch graph.json).
3. The answer is durable and one-shot. The door atomically writes
   `gates/<gate_id>.json` — `{answer, _def: the gate's efp, fp_rule_version, at}`
   (plus `_ui: true` on the dashboard path) — and a second release reads
   `gate already answered (current graph)`. A stale answer never blocks: the file is
   overwritten iff absent-or-stale, and "stale" is exactly the efp law — an amend
   that moved the gate's definition reopens the hold, and re-answering is a fresh
   release. An answer NEVER lands on a run that is stopped or being stopped:
   stop→release is serialized (`run is stopped/stop pending — answer refused;
   amend or re-run to continue`).
4. Read the receipt. The success response carries the server-stamped `at` (a durable
   timestamp, never a client clock) and a `hint` naming the OBSERVED effect:
   `auto_resumed` (the door respawned the runner), "committed it at its boundary"
   (the live runner consumed the answer), or "durable, commit NOT observed" — verify
   at the next `status`, and if the run then reads `interrupted`, re-drive with
   `wait`. On an already-terminal run the answer is inert for this run: nothing will
   commit it and no re-drive exists — re-run the graph to continue.
5. A machine gate (`wait:{...}`) is `running`, never `held`: its park projects
   `nodes[<id>].parked` — `{kind: timer|check, attempt, ...}` from
   `gates/<id>.parked.json`. Read the park and the check's exit/tail; it answers itself.
6. The only hold timers are shipped opt-ins. `hold_timeout` + `default_option`
   releases the gate itself at expiry with the default as a machine-stamped answer
   (`gate.auto_released`, record `_machine: "auto_release"`) — a human answer that
   landed first outranks the expiry. `hold_timeout` alone logs `gate.expired` ONCE
   and KEEPS holding: expiration is not cancellation, release or an answer. Every
   hold rides the park-watchdog floor (owner setting `park_watch`, default 6 h and 3
   dispatcher strikes — a probe that ran and honestly reported "not ready" is not a
   strike) which settles an unreachable hold failed, loudly
   (`gate.watchdog_settled`).

**When work fails** (the run reads `failed`):

1. Read the class, not the prose. Every `status`/`wait` payload carries derived
   `failed_nodes` `[{id, error, error_class}]` — derived from the SAME efp-valid
   committed states the verdict used, never stored; a crash verdict with no failed
   node reads `[]` (honest absence: the runner died, not a node). `error_class` comes
   from the closed set (`wf.py ERROR_CLASSES`); [death-table.md](death-table.md) is
   the one-row-per-class index (signature → where it surfaces → the one documented
   repair). `cancelled` is never a failure: the run reads `stopped` and a `wait`
   re-drives it.
2. Bank the facts before you re-drive. Failed and partial nodes ship `node_facts`
   (`error_class`, `refusal`, `attempts`, `attempts_log`, the child's `final` words,
   `log_path`, `prompt_path`), and the `run.blocked` event ships `dead_letter` per
   failed id. The unknown-vs-zero law: every `attempts_log`/`last` count reads
   from state.db and a row-less count reads as the literal string `unknown`,
   NEVER as a zero; missing API-call evidence is unknown, never zero, and
   retrying after uncertain effects may duplicate them. A `refusal: "lifetime_cap_spent"` says the node's persisted
   re-drive grant was spent before this boot — re-running the same graph dies
   identically until the ledger resets.
3. Scope the blast radius from `run.blocked` (events.jsonl): `failed`, `blocked`,
   `unconverged`, `blocked_by`, plus `residue` — `data_dead` needs the dead work
   redone, `order_dead` was gated only by a convoy death and its own work never
   depended on it — and `verdicts` per unconverged id: read the verdict, never
   `status` alone (a `done` merge seat whose verdict is `not-approved` merged
   nothing). A node that ran past a dead convoy member logged `node.spliced`.
   `node.action_required` is notice before sibling drain: it grants no new authority.
4. Pick the ONE recovery verb:
   - `amend` (live or interrupted run): a whole replacement graph or a `patch`
     node-field merge — a failed node needs an amend, not a repeated wait.
     Confirm first: `diff` (or `amend` with `dry_run:true`) answers
     `{added, removed, changed, will_rerun, unchanged, graph_diff}` and touches
     nothing; `will_rerun` is the efp law — whatever moved re-runs, unchanged
     siblings replay-skip.
   - `redrive` (a terminal `failed` verdict with no live runner): tool action, or
     CLI `wf.py redrive <run_id>`. An omitted mode rides `same-fingerprint-resume`;
     a `redrive_fingerprint_drift` refusal writes NOTHING, names the drifted nodes,
     and points at `--mode=new-fingerprint-rerun` — the token-spending rerun, which
     stays explicit-only.
   - `stop` is terminal, not rollback; external effects need reconciliation before
     any rerun.
5. A run reading `interrupted` is unfinished work with no live runner: inspect saved
   outputs and uncertain side effects, then `wait` — the only resume verb, and it
   heals a PROVEN-wedged runner.lock as it spawns (next section, step 3). Finished
   nodes replay-skip by efp, and the committed `nodes/*.json` parsed against the
   current `graph.json` is the sole recovery state (the #134 partial-rescue law:
   there is no rescue-snapshot file and none may be added).

**When the machinery is dead:**

1. Silent death is loud: the first `wait`/`release`/`amend`/`stop` that respawns a
   runner whose predecessor died verdict-less appends `runner.reaped` (prev_pid +
   observed reason, once per death) and one `node.interrupted` per child still
   claiming life to `events.jsonl` BEFORE the replacement spawns — tail the events,
   never infer death from absence. Read verbs never write it; a verifiably-live
   child is adopted, never interrupted.
2. Ask the run once, from disk only: `wf.py recover <run_id>` prints the
   recovery-state readout (applied-set, torn-record, safe-redrive-order) as one JSON
   line computed from the journal alone — after a kill, an operator reads nothing
   from memory.
3. A lock that outlives every process: when `LOCK_EX` on `<run>/runner.lock` keeps
   answering Errno 11 with no visible holder, the lock truth is tri-state
   `free | busy | eacces | wedged` — EACCES is never `free` (a permission failure
   proves nothing about holders), and `wedged` requires the failed probe AND zero
   kernel-ledger rows AND a proven-dead lease. Heal explicitly: `wf.py
   release-lock <run_id>` (tool action `release_lock`) renames the stranded inode
   aside — evidence kept, never unlinked — and hands the lane a fresh lock path; a
   legacy lease-absent run dir refuses the automatic heal and needs this operator
   verb. A heal never steals from a live holder and never heals on EACCES.
4. A door that cannot drive the graph refuses BEFORE writing the answer (zero
   writes, hold intact); a runner that still dies at admission graph-invalid
   un-consumes the answer to `gates/<id>.json.unconsumed` (never deleted) and logs
   `gate.answer_unconsumed` — the run stays resumeable and the next release from a
   capable door re-lands it. An answer already committed at a real boundary never
   un-consumes (the #152 skew law, top of this file).
5. Tooling rotations: every run froze `hermes_bin` and the plugin spawn cwd into
   `run.json` at launch, so spawn-typed deaths on vanished paths are the rotation,
   not a defect in the definition. Repair the frozen paths in `run.json` (`amend`
   never rewrites run meta), re-drive, and census sibling runs before treating one
   death as isolated: `python3 scripts/shelf-census.py` (report-only — it prints and
   writes its `--out` artifact and mutates nothing else; the census root is
   `--wf-root`) prints the canonical counters `{total, by_status, live_runners,
   husks, gate_held}` — every run dir in exactly one bucket, `husks` aged past
   `--husk-grace` (24 h default), and `gate_held` in its marker shape
   (`gates/<id>.held.json` with no answer file — a released hold is no longer a
   hold; the read model re-derives holds from the graph bytes).
6. Lanes (in-flight dedupe for pollers): while a claim is held, a duplicate `run`
   never spawns — the UNFINISHED INCUMBENT WINS. `status lane_key=<key>` answers
   `needs_resume` (unfinished AND runner dead, judged on /proc truth, not a
   persisted marker); `wait run_id=<incumbent>` resumes it — never re-`run` over an
   interrupted incumbent. A terminal status releases the key — `done`, `partial`,
   `failed` or `stopped` all end the claim (`_lane_state`'s terminal set): after a
   `done` verdict the same key admits a fresh run, which replaces the registry
   entry, with no `stop.request` written. `stop` on the incumbent is the explicit
   abandonment only while the run is still unfinished; an `orphaned` incumbent is
   terminal-by-evidence and is superseded loudly (`superseded_orphan`).
7. Close the loop the way you opened it: read `status`, do what `next` says, `wait`
   again until `next` is empty. An empty `next` at a terminal status means the run is
   closed; an ABSENT `next` means the read could not ground a guess — re-read, do
   not assume.

## The efp field law: which fields move a fingerprint (fp_rule_version = 2)

Every node definition has an **effective fingerprint (efp)**: the 16-hex `sha256` of
`def_hash(node)` joined with each ancestor's efp in sorted-id order
(`wfcommon.def_hash`, `wfcommon.efp`). A committed record is **current** only while its stored efp equals the
recomputed efp of the definition in `graph.json`; a stale record is never trusted for replay, handoff, or a
suite-proof token (see `stale_graph` in the death table). The law is fully determined by field membership, so it is
stated here in prose instead of leaving it to be reverse-engineered from the amend ledgers:

**Where the fingerprint lives.** The committed definitions are `runs/<run>/graph.json`. Every committed node
record stamps the efp it was settled under (`_def` / `efp`) plus the membership rule that produced it
(`fp_rule_version`). The whole-graph signature (`graph_fingerprint`) rides `runner_exit.json` and status payloads,
never `run.json`. `amends.jsonl` is the amendment ledger: one row per applied amend carrying `old`/`new` whole
graphs and `base_revision` — the hash of the graph head the row was written against (the #19 compare-and-set chain;
`cas: true` means the caller pinned that head). `diff`/`dry_run` previews `will_rerun` from the same recomputation,
so the preview is the observation, not a promise.

**When `fp_rule_version` rotates.** Only when field MEMBERSHIP changes — a field starts or stops participating in
`def_hash`. v1 -> v2 fired at b79fa21, when budgets were excluded ("budgets are not work"). Records carry the rule
that minted them, so pre-v2 ledgers stay verifiable under their own rule (`FP_RULES = (1, 2)`); every new write
stamps the live rule (currently **2**). A release that only renames fields or changes validation is NOT a rule bump;
a release that moves the boundary below IS, and must name the old and new membership here.

**Field membership (rule v2).** `def_hash` serializes the node JSON minus exactly the inert keys below; every field
not named inert MOVES the fingerprint. Ancestor efp values chain identically for every field set.

| Field | Verdict | Why |
|---|---|---|
| `max_turns`, `timeout`, `run_budget`, `shape`, `budget` | efp-inert | Budget is not work: raising a wall must not invalidate a committed node (b79fa21; these participated under v1) |
| `concurrency`, `item_concurrency` | efp-inert | Scheduling limits are policy, not work (#100) — and launch-frozen in `run.json`, so editing them neither re-runs nor re-widens a live run |
| `require_route`, `route_verified`, `substrate_substituted` | efp-inert | Route POLICY and the door's/engine's proof ANNOTATIONS: the door bakes these into `graph.json` after validation, so a bake must not un-freeze what it just validated (#25/#116). The node's real `model`/`provider` are NOT inert — a re-route changes the work |
| `resume_hint` | efp-inert | Prompt-side policy for RE-RUNS only; flipping it changes the next attempt's words, never the committed result (#130) |
| `id`, `type`, `goal`, `after`, `context`, `schema`, `inputs`, `model`, `provider`, `reasoning`, `toolsets`, `max_api_calls`, `max_input_tokens`, `repo`, `fanout`, `when`, `on_skip`, `tier`, `profile`, `requires`, `after_partial`, `harvest_policy`, `order_only`, `publishes`, `suite_proof`, `retry`, `consolidate`, `on_fail`, and all remaining gate/echo/join fields | efp-moving | Work, route, or dataflow: anything that could change the node's result or an ancestor's chain must stale the record — the note "usually none" cuts both ways |

Note the boundary cases the table pins: per-node ceilings `max_api_calls` / `max_input_tokens` and the author
`retry` block MOVE the efp (they are declared work-shape, not launch policy), while the graph-level knob family is
launch-frozen and never reaches `def_hash` at all.

**Edit-without-rerun — the annotate verb.** `amend` with a node-scoped `patch` (above) is the annotate surface:
patch ONLY efp-inert fields on a DONE node and you change the record without moving the fingerprint. The wave
reload compares efp, finds it equal, and replay-skips the commit; descendants inherit an unchanged ancestor efp, so
nothing downstream re-runs — collateral re-drive is zero. The amend still lands durably (the ledger row +
`graph.amended` event prove the annotation), and a `diff` preview of the same patch confirms it before you apply:
`changed` names the node, `will_rerun` stays empty. Example — annotate a committed node's route policy after the
fact, keeping its result:

```
workflow {action: "diff",  run_id: R, patch: {"nodes": {"facts": {"require_route": false, "resume_hint": true}}}}
  -> {"changed": ["facts"], "will_rerun": []}          # efp identical under rule 2: inert fields only
workflow {action: "amend", run_id: R, patch: {"nodes": {"facts": {"require_route": false, "resume_hint": true}}}}
  -> applied; amends.jsonl gains one base_revision row; nodes/facts.json untouched; descendants untouched
```

Patching any efp-MOVING field is the other verb (a real amendment): the node's efp moves, the node and its
descendants are stale, and `will_rerun` names them. One patch, one verdict per field set — never mix inert and
moving fields in a patch you expected to annotate.

## Small, parent-gated escalation recipe (no new engine feature)

Use a terminal, decision-only agent node with no automatically runnable work descendants. Its ordinary schema-defined final JSON can contain `needs_escalation: true` and a short reason (the node schema must actually permit these fields). The parent inspects that exact value and any external effects, selects an explicit model and amends the graph with original committed inputs plus a bounded factual handoff. Check `dry_run`'s `will_rerun` before applying. A timeout remains a failed node, not a safe auto-retry: the parent investigates and decides. Never use this on a work-product node with downstream execution; schema-valid JSON is committed as done even if its text requests escalation. This recipe adds no tool, status, automatic fallback or guarantee of side-effect rollback.

Desktop cards use `::workflow{id="<run_id>"}` and are optional presentation. Plain CLI text and run IDs suffice. The existing desktop card hook may append cards; agents need not paste them. Backend and desktop installations are separate.

**Card ledger.** Owed cards are tracked in `<runs_root>/card-ledger.json` (`{session_id: {run_id: {state: pending|held, ts, name}}}`, atomic writes, a corrupt file reads as empty), kept by hooks rather than a run-dir scan: `post_tool_call` adds a run on every `workflow` launch, marks `held` gate reports, and drops it on `done|failed|stopped`/`stop`; `pre_llm_call` reminds the model of owed cards only while the ledger holds some; `transform_llm_output` appends up to 3 cards (newest first) and drops each entry once the text is selected. The old age-window setting (`card_window_minutes`) is gone, replaced by the ledger; entries surviving a gateway restart ship late. Every hook is fail-open.

`profile` routes an agent node to a named target profile, not a fan-out item: the child gets the TARGET's SOUL, memory, `.env` and tools. This is delegation, not isolation. Before launching, the target owner writes `<target_profile_home>/workflow_team.json` as `{"accept_from":["<launcher-profile-name>"]}`; the launcher name comes from the launching process's own HERMES_HOME (for the default profile, use `"default"`), never from a graph argument. The target must have `config.yaml`; when the node declares no `provider`, that file must also complete the route — a config claiming a model (`model.default`, the `model` alias key, or a bare model string) must name `model.provider` (an explicit `auto` counts; the door never refuses an express decision, only a missing one). A half-written profile-carried route dies at connection start, so the door refuses it pre-spawn with the accepting shape on the rejection row: `{"model":{"default":"my-codex-model","provider":"openai-codex"}}`. `default` may launch but is never a target. Without target-owned consent validation fails before any run write/spawn; a target deleted before Popen fails with `error_class:"spawn"`, never silently falling back to the launcher.

## Execution clocks (read-only)

`status`/`wait` and the shared read model expose `nodes[id].clocks`:
- `phase` distinguishes `queued`, verified `active`, `held`, and typed `expired`
  from ordinary node states. It never changes scheduling or admission.
- `queue[]` reports item index, elapsed time since the existing `seat.wait` event,
  configured timeout and `remaining_upper_bound_s`. The event follows admission-clock
  start, so this is an upper bound, not an exact deadline or dispatch ETA.
  A `seat_wait` death reports `exhaustion_reason: queue_timeout`; its `ms` is queue
  duration, not child work. Fingerprint-valid literal fan-out item records also
  supply grouped `item_expirations` reason counts and observed queue-seconds
  (unknown duration counts when needed), without relabeling a mixed node as
  expired. Stale items are excluded; dynamic inventory remains unknown.
  The existing runner gives queue and spawn separate walls.
- `active[]` starts only from verified spawns. `configured_remaining_s` subtracts
  elapsed time from the baked timeout, not from an invented task-total budget.
  `effective_remaining_s` is null: credential parks and extensions can alter the
  enforced attempt deadline, which the existing records do not fully expose.
- `work` sums observed child/child_end ledger intervals across attempts. Open
  intervals count through now only for verified live children; others increment
  `unknown_intervals`; orphan ends and verified active children without starts
  also count as known gaps. An unavailable/partial ledger with no countable gaps
  reports null, not zero. Counts describe known gaps, never prove completeness.
  Node and run accounting explicitly retain `coverage: best_effort`,
  `completeness: unknown` and `lower_bound: true`. These are child-seconds,
  not elapsed wall time; missing evidence cannot prove zero actual work.
  Each read indexes a single prefix of at most 4 MiB, with `accounting.ledger`
  reporting bytes, budget and read/partial/unavailable status. Partial lines are
  excluded. Ordinary list/census projections skip telemetry they do not return.
- `hold` uses the fingerprint-valid held marker. Missing starts remain unknown.
  No `hold_timeout` means no author ceiling; the park-watchdog box (default 6 h,
  owner setting `park_watch`, persisted clock) still bounds every hold. An expired
  timeout without `default_option` **keeps holding until the box settles it
  failed**; expiration is not cancellation, release or an answer.

Run `accounting` sums observed child-seconds across the current graph's nodes,
items and attempts. Work from removed nodes is outside this current-node fold.
`task_total_ceiling: not_enforced` states the existing policy: retries, repairs,
checks and resumed runs do not share an enforced task-total authorization cap.
Adding one or bounding indefinite holds requires a separate owner decision; this
visibility change neither grants budget nor claims the stronger P02 proposal is met.
`item_counts` uses literal fan-out item count, with done/partial/failed/cancelled/
unknown distinct. Dynamic item totals currently remain unknown. A done record is
execution completion, never independent verification or an ETA.

## Lanes: in-flight dedupe for pollers

`run` accepts an optional `lane_key` (≤128 chars) and `status` accepts `lane_key` as an alternative to `run_id` (never spawning anything). The registry is an advisory index under a per-key kernel lock: while a claim is held, a second `run` with the same key never spawns — the UNFINISHED INCUMBENT WINS. Dedupe response: `{deduped:true, run_id, state, runner_live, needs_resume, last_event_ts, hint}` with the incumbent's ids, regardless of runner liveness — an interrupted incumbent is RESUMED (`wait run_id=<id>`), never replaced; an `orphaned` incumbent (its run dir is gone or renamed, e.g. wedge quarantine) has no resumable state, so it does NOT dedupe: the fresh run is admitted, overwrites the entry, and the response carries `superseded_orphan=<old run_id>` instead of the dedupe row; resume stays with `wait`/supervisor under the existing per-run flock. `stop` on the incumbent is the explicit abandonment only while the run is still unfinished; any terminal status (`done`, `partial`, `failed`, `stopped`) already releases the key — after a graph-bound `done` verdict no `stop.request` is needed and the fresh run replaces the registry entry. Keys are global per runs root — callers prefix `<team>/` themselves. Entries are append-only (never deleted); a stored key must equal the supplied key exactly (collision → error, never dedupe against a different key). `status lane_key=<key>` answers `{lane_key, run_id, state, runner_live, unfinished, needs_resume, last_event_ts}` (runner_live is /proc truth, not a persisted marker; `needs_resume` = unfinished AND runner dead — the poller's signal to `wait`); an unseen key returns `run_id:null, unfinished:false`. `list` rows carry `lane_key`/`team` when present. A `team` label (≤64) on `run` stamps run.json and shows in `list`; it changes nothing about scheduling. `list` also answers a per-root provenance rollup `provenance:{dispatched_by_set,total}` — a fold over the run.jsons the list loop already reads (zero extra scans): runs with a `dispatched_by` stamp count toward both counters, runs without it (or with a null stamp) count toward `total` only. The key is emitted ONLY when at least one run carries the stamp — a plain single-profile root keeps the original `{runs,total,counts}` key set. These field names are a published contract — consumers read `provenance.dispatched_by_set` / `provenance.total`; renaming them is a breaking change for consumers.

**Instance-label-first display law (l8i, owner axiom 2026-11-24).** The name of a run INSTANCE describing it outranks the template name: every title surface (in-chat pill, tray accordion row, fleet landing row, rail, record header) resolves ONE display title — the last human segment of `lane_key` (after the final `/`; a door-synthesized `start-<slug>` segment is machine-derived and skipped), else the `description`'s first clause (one line, clipped), else `run.name`. The template name renders ONLY as secondary metadata (muted badge / hover on the compact surfaces; the fleet row has width and keeps a template column). To feed the resolver, the read model carries the label datum honestly: `run_state` publishes `lane_key` (from the run.json identity stamp) and `description` (from the graph root) when present — no key when absent, so an unlabeled/legacy row falls to `name` exactly as before — and the dashboard `/runs` projection passes both through on every row. A shelf envelope's `meta.description` is instance datum: `run from=<name>` injects it into the launched graph root when the graph carries none. A launch replayed FROM THE SHELF carrying NEITHER `lane_key` NOR description gets a `run_warnings` door note naming both missing data and the fix — WARN, never block: the launch succeeded and an unlabeled run is legal, only less legible.

## Runs root, identity, and the trust boundary

Runs live under `<runs_root>` = `$WF_RUNS_ROOT` when set (absolute dir), else `<hermes_home>/workflows`, where `<hermes_home>` is the *resolved* profile home (core's `get_hermes_home()` when importable — so a profile-scoped tool call on a supervisor/multiplexed host uses the profile's home, not the launch-root `$HERMES_HOME` — else the raw `$HERMES_HOME`) — one resolver shared by the tool entry point, runner, dashboard, and liveness. Pointing `WF_RUNS_ROOT` at a shared directory lets runs created by a named profile survive deletion of that profile: `wait`, `status`, and the dashboard read them from anywhere. A run's `run.json` gains identity keys ONLY when derivable (a solo default-profile run with no `WF_RUNS_ROOT` adds nothing): `dispatched_by` (launcher profile name), `launch_root`, `team`, `lane_key`, `targets[]` (distinct node profiles), `graph_source` (when replaying a provenance-carrying library graph). Every child spawn carries the absolute run dir so its `inbox` pull resolves without guessing the root. TRUST BOUNDARY: a shared `WF_RUNS_ROOT` — or its owner-settings equivalent `plugins.entries.hermes-workflows.settings.runs_root`, which outranks it — is a COMMON-TRUST surface — same OS user, any profile that can reach the runs root may read, steer, and stop every run there. `dispatched_by`/`owner`/`source` stamps are provenance, not access control; nothing enforces them. Do not treat team fields as an ACL, and do not share a runs root across trust domains — the plugin has no isolation to offer there.

A run freezes its `hermes_bin` and plugin spawn cwd in `run.json` at launch: a tooling rotation or plugin-dir rename after launch kills unfinished runs at the next respawn — spawn-typed deaths on paths that no longer exist, not a defect in the definition you were debugging. Repair the frozen paths in `run.json` (`amend` never rewrites run meta), then re-drive, and census sibling runs before treating one death as isolated.

**Frozen-route flag strip (est-yq2xq; UNCONDITIONAL since #709).** The gateway's frozen-route resume policy refuses creation overrides under `--continue <skey> --create-if-missing` (every child dies rc=2 with "Resume retains gateway session policy; creation overrides are unsupported on resume", even on brand-new session keys), so the spawn funnel ALWAYS omits every frozen-route creation-override pair — `--max-turns`, `--run-budget`, `--reasoning`, `-t`, `-m`, `--provider` — and children ride seat defaults: per-node model/provider pinning, reasoning, toolsets, turn caps and run budgets are UNAVAILABLE on the argv face. Profiles (`-p`) are not creation overrides and survive — that is the supported route mechanism. Which pinned lane rides what is explicit (#483/#590): a lane whose `require_route` is in effect (the #25 precedence — node key > graph `defaults` > default-true on an authored model pin) refuses at spawn with typed `route_inexpressible` before the child starts, so only lanes that explicitly accept the fallback (`require_route: false` on the node or in graph `defaults`) silently run the seat's default model. There is NO operator switch: the drop cannot be turned off — the former env/marker arms are dead (owner order 2026-11-22, zero readers) and a leftover marker file is inert; nothing to lift, nothing to unset. The pairs are never even BUILT for the frozen shape (WP-10 completed #709), and SLIM-30 WP-13 retired the per-attempt drop journal: `dispatch.warn {kind: frozen_route_strip}` has no producer — the funnel invariant (the builder drops any re-added frozen pair; unit-covered in `tests/test_spawn_expressibility_483.py`) is the guarantee, and the typed `route_inexpressible` refusal above is the author-facing channel for a pin that cannot be expressed. This is a carried workaround, not a feature to keep: the structural fix is gateway-side (freeze the creation flags on the create-if-missing shape, est-yq2xq), and the strip retires the day that lands.

Run directories carry no retention guarantee — a deployment janitor may purge sealed runs. Never point a live service, unit, route or checkpoint at a path inside a run dir; promote anything that goes live into a durable home the same turn it lands.

## Owner settings: `runs_root` and `profile` (tool-bridge first-class, #41/#42)

**Runs root precedence.** `plugins.entries.hermes-workflows.settings.runs_root` > `$WF_RUNS_ROOT` > `<hermes_home>/workflows` (resolved home) > `$HOME/.hermes/workflows`. The setting is read at CALL time through the same plugin-scoped helper `hermes_bin` uses (`PluginContext.get_config`; a process without a plugin ctx — runner, dashboard API, tests — reads the resolved home's `config.yaml` raw), so flipping it in `config.yaml` moves the tool entry point, `list`, `status`, liveness (`effective_runs_root`) and the dashboard together with no restart. The raw read mirrors core's loader semantics exactly (`wfcommon._expand_config_value` ports `hermes_cli/config.py` `_expand_env_vars`; `owner_setting` falls back to the legacy `config` subtree PER KEY, as `PluginContext.get_config` does): `${VAR}` / `${env:VAR}` templates expand identically on every reader, and a ref whose variable is unset stays verbatim in core — so every reader then REFUSES it with the same `unresolved ${...} reference` error instead of only the launching path seeing a value. Core's managed-scope overlay (`hermes_cli/config.py` `_merge_managed_overlay`) applies only to the ctx read and is NOT mirrored by the raw reader for these two keys — a deployment that overlays `runs_root`/`profile` via the managed scope must also write them to `config.yaml`, or every raw reader will answer the file's value. Validation is FAIL-CLOSED: `expanduser` is applied, the result must be absolute, it must not resolve to the Hermes `profiles/` root itself (run dirs, `lanes/`, and `library/` would be minted as sibling PROFILE directories, mixing every profile's namespace into one runs root), and it must not resolve inside another profile's home under the Hermes root (`<hermes_root>/profiles/<name>/`, the directory core's `-p` names live in) — a typo pinning the shared root to one profile's private dir would make every other profile's runs vanish into it; the caller's OWN profile home stays legal (it is the ordinary per-profile default). A malformed value is an `owner settings invalid: …` error on every action, never a silent fallback to another root. Unset = byte-identical to the precedence above without the first term.

**Identity sources, ranked.** `launcher_profile()` answers (1) the process's own resolved `HERMES_HOME` when it is `<root>/profiles/<name>` → `name`; else (2) `settings.profile` (validated by the same `_PROFILE_NAME_BAD` rule node `profile:` keys use; unsafe → error; and FAIL-CLOSED on a GHOST — the named profile home `<hermes_root>/profiles/<name>/` must EXIST, so a stamped `dispatched_by` nobody can verify is refused at submit with `does not exist` instead of inventing an identity that poisons the consent model; the check applies to the RESOLVED value whatever subtree it came from, settings or legacy `config`); else (3) `"default"`. Env-derived identity ALWAYS wins when present — the setting can only fill an identity the process could not carry (the desktop tool bridge and env-blind gateways launch the tool without a profile home), never override one it does. Consent gates (`workflow_team.json` `accept_from`) then see the real launcher instead of `default`, and `dispatched_by`/`provenance.owner` stamp it. Unset = byte-identical `"default"`.

**Spawn-ledger (the legibility half of #8; claim boundary stated honestly).**
`<run>/spawn-ledger.jsonl` is written by the ADMITTED RUNNER ONLY (sole-owner
law, same as `wf.pid`): one `role:runner` row at admission (right after
`ready_stamp`), one `role:child` row per recorded spawn, one `role:child_end`
row per judged spawn, every row carrying `{ts,pid,role,node,index,skey,purpose:
"workflow-runner"}`. It is the EXEMPTION HINT for EXTERNAL reapers — a process
sweep, a janitor cron, a human `pkill`: consult the ledger before killing, a
listed pid is a workflow runner or a workflow child and reapers must not kill
it. The boundary is honest: core's `process_registry` lives OUTSIDE this repo;
the plugin cannot change core, register anything there, or compel any reaper —
it can only make the tree legible (same honesty style as the claim boundary in
`tests/test_daemonize_8.py`). Best-effort by law: a ledger write failure never
touches a spawn.

**Invariant: a launch must never be invisible.** Whatever process launches a run — tool bridge, gateway, CLI, dashboard — the run lands under the ONE root every reader resolves, and every reader resolves it from the same ranked sources at the same call. There is no second root a tab can look at that the launching path does not write to. If the owner's setting is wrong, the launch says so and refuses; it does not quietly create runs somewhere else.

**Trust note.** `runs_root` and `profile` are OWNER vocabulary: they live in the owner's `config.yaml`, next to `hermes_bin` and `models`. They are deliberately NOT tool arguments — a model-settable graph/run arg could choose the launcher identity or the root, which is exactly the spoof the consent gate exists to refuse, and the hand-roll incentive (#41) dies with a setting the owner declares once, not with an argument the model could set per call. Nothing in the skill or the tool description tells the model to self-serve these keys; a model that edits `config.yaml` mid-session is acting on the owner's config, not on the tool's grammar, and env-derived identity still wins over anything it writes.

## Smart defaults (#50 audit)

A read-only pass over the tool's defaults — what a first-time agent would wish were different, and why each default stays as it is. Behavior is NOT changed here; an entry flagged `issue-worthy` is a candidate follow-up, nothing more.

- **`run` `lane_key` — default: unset (no lane).** A first-time user wishes dedupe were automatic (hash the graph, key on it) — pollers re-fire duplicates constantly and remembering to pass a key is a chore. Current is right: the registry keys are caller-namespace (`<team>/` prefix law) and an advisory index; a content-hash key would dedupe two DIFFERENT graphs that happen to share a fingerprint or split one lane across edits, and the incumbent-wins law only makes sense when the caller owns the key's meaning. `submit`'s optional `lane` field rides the same law: a label for triage, never scheduling. Caller-side loop guard: a consumer woken by its subject's own change events must dedupe on subject-id + content-hash over fields its own writes never touch (a label/comment append must be hash-invisible), or its write re-fires itself forever. The runner deliberately does not own this key (see above) — hash the immutable subject fields in YOUR state file. Give every applied verdict an append-only ledger row plus a hash-carrying comment, so "why did this fire / stay cold" is answerable months later.
- **`wait` `timeout` — default 600 s, hard ceiling 1800 s; self-yields at ~330 s.** A first-time user wishes `wait` blocked until terminal. Current is right: the host harness kills any tool call at its own deadline, so an honest ceiling + `timeout_note` on the clamp + a "call wait again" yield beats a silently-killed call. Long runs are the runner's job, not the tool call's.
- **Node `timeout` — the door bakes the measured p95 shape presets into every agent node the author left unset (recon 2400 s / build 1500 / review 2400 / publish 1500; a node with NO shape is `DEFAULT_SHAPE:"build"` → 65 turns / 1500 s); ceilings 86400 s and `max_turns` 200. The runner-side 900 s floor (meta `node_timeout` overrides it) survives only for hand-edited run dirs that never passed the door bake.** This is the shape-aware default a first-time user asked for: omitting `shape` rides the build preset, and the baked numbers are visible in the committed `graph.json`, so budgets stay legible, not invisible. The ceilings are there to refuse, loudly, not to negotiate.
- **`model` — default: unset = the profile's default model; `require_route` default TRUE only on nodes that pin an explicit model.** A first-time user wishes the tool picked per-node models by difficulty. Current is right twice over: inventing a model choice the author didn't make bills a route nobody authorized (an absent field reads `unknown`, never invented), and the fail-closed pin means a dead pinned route refuses the launch instead of quietly billing the ladder. An unset model riding the profile's default is the only honest default on a profile whose owner owns the routing table.
- **`run` `name` — default `workflow` (graph's `name` key, else the literal).** A first-time user wishes the run dir were named after its first agent's goal. Current is right: names are user-visible strings; goal text is arbitrary prose (paths, secrets, newlines) and run ids double as directory names — the strict-identity law (no silent normalization) outranks prettier dirs.
- **`save` `description`/`tags` — default: absent = the pre-#50 bare bytes.** A first-time user wishes saves were always enriched. Current is right: the solo golden freezes the default bytes (byte-identical law), and the normalizer makes either shape list and replay, so enrichment is opt-in. A missing recipe names the defect and optional alternatives, never requires curation.
- **`submit` `why_not_library` — default: REQUIRED (>=80 chars), no default.** This applies only to an explicit study submission, not execution. Existing submission validation and persisted receipts are unchanged.
- **`submit` dedupe — default: on, by graph digest + submitted_by, and it is a HINT (`{deduped, existing}`), not a bounce.** A first-time user wishes a resubmit silently overwrote the first copy. Current is right: the inbox is evidence for a human loop, so the tool never mutates or replaces stored receipts; a restatement reports the existing id and the human dedupes with the digest in hand.
- **`library` unknown shapes — default: skipped + LISTED in `skipped`, never a crash.** A first-time user wishes a corrupt file were auto-repaired or hidden. Current is right: repairing another profile's file is not the library reader's authority (same-UID trust boundary), and hiding it would make a broken entry un-findable; the listed warning is the repairable truth.

## Wedged runner.lock and the `release_lock` escape hatch (#44)

The field shape (2026-09-29): the runner and its children are gone, yet a fresh
`LOCK_EX|LOCK_NB` on `<run>/runner.lock` returns Errno 11 forever while a new file in
the same dir locks fine — the holder is a kernel-side orphan / inherited-fd survivor
beyond our `/proc` view. Left alone, `wait`-resume is permanently impossible.

Three laws keep recovery safe (`wfcommon.py`, pinned by `tests/test_lock_wedge_44b.py`):
- **Child-probe**: every read-path flock probe runs in a short-lived child whose death
  IS the release; the door never opens `runner.lock`, so a SIGKILLed door cannot strand
  an fd it never opened. The probe never creates the lock file.
- **Tri-state read**: the lock truth of a run dir is `free | busy | eacces | wedged`,
  never a bool. EACCES on an existing lock is its OWN fail-closed state (never free —
  a permission failure proves nothing about holders); `busy` is resolved against the
  kernel ledger (`/proc/locks`, seam `WF_PROC_LOCKS_PATH`) and the admission lease
  (`runner.lease {pid,boottime,at}`, heartbeated by the live holder). `wedged` requires
  probe EAGAIN AND zero ledger rows for the inode AND a proven-dead lease.
- **Safe heal**: `release_lock` (door verb) / `wf.py release-lock <run_id>` renames the
  stranded inode aside (never unlinks — evidence kept) and hands the lane a fresh lock
  path, ONLY under the admission heal-barrier (`runner.lock.heal`), and re-verifies
  probe + ledger + lease immediately before the rename: a holder that wakes between
  check and commit shows its row and the heal refuses — the holder wins. Read verbs
  (`status`/`list`) never heal; `wait` heals only the automatic `wedged` shape; a
  legacy lease-absent dir refuses automatic healing and needs the explicit operator
  verb. A heal never steals from a live holder and never heals on EACCES.

## Library provenance

`save` stamps provenance on EVERY entry: `{owner, version, source, saved_at, source_digest}` — `owner` defaults to the launcher profile (`save owner:<name>` ≤64 overrides), `version` is the plugin release that wrote the entry and is always present, `source` is the optional (≤512 chars) origin note. This DEFAULT-ON law (#126, owner ruling 2026-10-15) retires the 1.1 RATIFY F5 opt-in: pre-existing entries — bare or carrying the old four-key stamp — keep loading and listing verbatim (golden-solo bytes unchanged; no migration). `library` rows surface `owner`/`source`/`source_digest` when present; `run from:<name>` copies the stamp into run.json as `graph_source`. Provenance is attribution, never permission: no veto, no ACL. `library check:true` adds the drift verb (est-dv8q4): for every echoed row the door recomputes `source_digest` over the entry's own canonical nodes and compares it against the stored stamp, and when `provenance.source` resolves to a readable local graph file, recomputes from that file's nodes too — `check: {checked, ok, drifted:[{id, stored, recomputed, source_digest_match}], unstamped, unresolvable_source}`, with `source_digest_match` null wherever no source-side measurement was possible (no source, or an unresolvable one). A drifted row is a shelf that no longer matches the bytes its author source carries; the check is read-only, never mutates, and the listing response is byte-identical when the flag is absent.

### Adopting an external pack

Recipe for importing an external graph pack — a bundle of published `.workflow.json` files plus a manifest (publish side: [portable.md](portable.md)). There is no import verb: `save` IS the import, and `library name:<name>` is the inspect (it prints required refs and the exact instantiate command) — the surfaced provenance row is the import receipt.

- Verify the manifest against the file's sha256 (`sha256sum <file>`) BEFORE you save. A pack travels as files + a per-file sha256 manifest, and the manifest pins FILE bytes while `provenance.source_digest` is sha256 over the canonical `nodes` JSON, so the two never agree — a shelf row whose `source_digest` matches no manifest number is not a broken import; comparing them is the trap. (A row saved from a run-id carries the run-dir digest instead — law #10 — so match manifests against files, never against shelf rows.)
- Always pass `source=` (plus `description` and `tags`) on the importing save. The door writes `source` only when passed explicitly — omitting it is a bare save with a null-source row, `provenance.source` stays null, and library listings lose the origin. `source` carries the attribution line, repo path, or URL (≤512 chars); attribution, never permission.
- After the save the entry's identity is `source_digest` — never a manifest number; `run from=<name>` re-states it in `run.json.graph_source`.
- `graph_path` must be absolute: it names a caller-authorized local regular UTF-8 JSON file (≤1 MiB, no final symlink) and nothing else — a relative path dies with `graph_path must be an absolute local file path` and a remote path is not a `graph_path`.
- A graph with baked estate entrypoints — argv residency: machine-absolute argv[0]s, per-machine store and profile paths — validates only on the OWNING machine; the door's residency scan refuses it elsewhere (a `~/...` script operand is refused as unrooted; a `~/...` argv[0] passes the door and dies at exec), and gate `wait` entrypoints are stat-checked at submit (`until_argv`, probe paths), so an adopter off-estate must expect refusals or generic-ize the argv. Unbake entrypoints before publishing (portable.md rule 5), or accept that the pack runs where its entrypoints live.

Census, one real external pack (14 shipped graphs) through the shipped v1.4.7 submit door: 6 of the 14 files REFUSE at submit, and each reason is a law above restated at the byte level — `attended-window`, `owner-decision-intake` and `rd-spike` on the gate-window law (`hold_timeout` longer than the graph's max lane wall; #475, documented in grammar.md §Gates and branches — the Hold-vs-wall paragraph); `incident-response` on an unrooted script operand (a `<repo>` scrub placeholder where an absolute resident path must be — the sanitization itself broke the machine-argv bytes); `ue-bead` on a `~`-prefixed script operand (same unrooted law); `bead-to-prod` on a machine-local `until_argv` entrypoint that is not resident on the adopting box. The pack's own advertised flow (validate, save, run) surfaces all of it at step 1 — proof the door works, and the reason this recipe exists.

### The `run_context` binding contract

A graph may declare, as its top-level `run_context` key, the launch bindings it needs: `{"required": ["target"], "defaults": {"target": "main"}}` — `required` an optional list of {run.KEY} identifiers (each must be referenced in the graph's operative text), `defaults` an optional map of non-empty strings applied where the launch is silent (a launch binding overrides them). Shape is validated at save/submit under the run_context key grammar. Enforced at run launch BEFORE any run write: missing required keys reject with `error_type:"missing_run_context_keys"` and `missing_run_context_keys:[...]`; a seed (string) binding cannot satisfy a contract (`run_context_contract_seed`). Bound values reach prompts — never bind secrets.

## Shelf census: husks and the canonical counters line

`python3 scripts/shelf-census.py` (source-only estate tool, stdlib-only) buckets HUSKS — the one run-dir class a dirs census otherwise hides: a run dir older than `--husk-grace` (default 86400 s = 24 h) whose `runner_exit.json` is absent and which the live-runner batch probe does not claim. The probe is the ONE liveness law: batch `runner_lock_states` folded through `runner_alive` (chunked below the argv cap); without the plugin tree the weaker `wf.pid`-alive fallback applies and can only ADD liveness, never subtract it. Husk dirs are reported verbatim under `husk_dirs`. One census run also emits the canonical counters block `{total, by_status, live_runners, husks, gate_held, husk_grace_s, husk_dirs}` — every run dir lands in exactly one bucket and the fleet line reads by pure subtraction, each number defined by its exact query so no report ever swaps measures: `live_runners` is the probe-claimed dir count; `gate_held` is the marker shape (`gates/<id>.held.json` with no `gates/<id>.json` answer — a released hold keeps its marker, so the answer file is the law; the read model re-derives holds from the graph bytes and remains the authority). Report-only law preserved: the census prints and writes its `--out` artifact and mutates nothing else.

## Global agent-seat admission (pool-level)

Admission arbitrates against the POOL, not the inheriting process: the first
admission into a seats dir records its resolved cap in `<seats>/.cap` (first
writer wins, serialized by the pool's `.lock` flock — the recording and the
count-then-admit are one cross-process atomic step) and every admission after
it — nested child runners included, whose inherited env may carry a stale,
missing or default `WORKFLOW_MAX_SEATS` — counts tickets against that RECORDED
value, never its own environment. Env/.env files (read fresh, est-gxjh6) seed
the first acquirer only. A run never negotiates the pool: the old per-run
`max_seats` ceiling key duplicated the first-writer-wins law and was deleted
(A6) — a run that wants fewer seats simply spawns fewer.
`WORKFLOW_MAX_SEATS=0` stays a LOCAL disable of the semaphore and never touches
pool state. Operators change a live pool's cap by removing `<seats>/.cap` while
the pool is idle (the next first acquirer re-seeds it). A corrupt `.cap` is
re-seeded, never trusted, never fatal; an unwritable pool degrades to each
caller arbitrating its own seed.

A seat wait is a FIFO queue, not a flock lottery. A waiter that finds the
pool full writes a queue marker under `<seats>/queue/`; admission requires
live < cap AND no strictly-older live marker (order key `(enqueued, uuid)`).
Marker liveness: own heartbeat refreshed every 0.5 s, live while pid lives
and heartbeat is < 8 s fresh, prune candidate after 20 s of failed liveness
— a wedged waiter cannot wedge the queue forever; an unreadable marker
BLOCKS admission (uncertain fairness claim) until it ages past prune, never
a silent drop; an ancestor-owned marker is lent, never blocks. Markers gate
fairness only, never capacity; the bounded wait + typed `seat_wait` stay the
outer bound. Every external prune appends a row to `<seats>/.pruned.jsonl`
(a silent prune was undebuggable in the field report).

## The admission door: create-RATE admission (est-ilnvx)

The seat pool bounds CONCURRENT children; the door bounds the CREATE RATE —
tonight's convoy deaths (2026-11-30 fleet night, ~300 at <=40/48 live seats)
happened INSIDE the seat limits, so neither substitutes for the other. Shared
file state, no daemon, no lock: one append-only ledger, `<seats>/door.jsonl`,
one fixed-format line (<=256 B, one O_APPEND write below PIPE_BUF) per spawn
that reached judgment — `accepted` (the gateway absorbed the create),
`convoy` (the create died: silent past the first-call window, or a fast rc!=0
that NO child turn owned — the `crashed` shape; a typed child-side death is
the child's verdict, not the gateway's, and a death past 60 s proves the
create lived), `other`. A PURE estimator over the <=128 KB
tail (never a whole-file read) yields the signal: `red` = >=3 convoy events in
the last 180 s (thin data can never arm red); `amber` = >=1; else `green`.
Future-stamped lines (clock rollback) are ignored, torn lines skipped, and an
unreadable ledger reads `unknown` — fail-open, blind spawn like today.

At the ONE gate point (before the seat, before Popen — a park never holds a
global seat): `red` parks wall-clamped (`min(remaining wall x 0.5, 120 s)`,
one `door.park` event, the ratelimit-park law) and re-reads; still red, or a
wall that cannot afford the park, dies typed `door_wait` — the spawn never
happened, outside both retry ladders, and a re-drive re-gates. `amber` is ONE
bounded 15 s pause then spawn-anyway. A parked broker records nothing new, so
red ages out at the storm window by itself: no self-starvation by construction.

Self-cleaning is load-bearing: age (1200 s) / count (2000) / size (128 KB)
caps — any one trips a rename-only trim by the stamping writer itself (never
truncate-in-place: that strands concurrent appenders on a dying inode and
grows a sparse hole forever). A failed trim DEGRADES that writer: appends
skipped (the file can only shrink or stay), reads `unknown`, and two skipped
stamps in a row re-attempt the trim ONCE; success clears. There is no state
where the broker grows the file while unable to bound it. The read surface is
`status` with `seats:true`:
`door:{signal, ewma_per_min, convoy_recent, ledger_path}` — one canonical
answer to "is the door open?", retiring the per-minute errors.log greps.
The watchdog consumes the same signal: a red tick DEFERS every respawn to the
next tick (`watchdog.respawn_deferred`) instead of re-doing the fleet-night
shape wholesale — the structural fix for the synchronized-respawn class.
Escape hatch `WORKFLOW_DOOR=off` is exact fail-open: the ledger is neither
read nor written and the spawn path is byte-identical to the pre-door one.

## RunBudget: tokens-only run caps (est-3acn)

The cap is a meter, never the governor's opinion — the dispatch caps doctrine
("guards mechanical, judgment only in graph seats") is in `operator-playbook.md`.

`budget: {"tokens": N}` caps provider-metered tokens — at the graph root (whole run;
door-baked into run.json `meta.budget` at submit, does not ride amends) and/or per node.
USD is deliberately NOT a key: an author who writes `budget.usd` is REFUSED at admission,
never ignored (the repo cost-trust law, issue #124 — estimated dollars are not a cap
surface). Enforcement is PRE-DISPATCH at the run_child seam beside the route-substitution
hold: spend comes from the same `child_metrics` join the read model shows (in+out+
cache_read+reasoning, summed per lane across attempts), NEVER estimated post-hoc. The law
is `spent + est_next >= cap` refuses, where est_next is the measured per-attempt mean
(node lanes first, run mean as fallback, floor 0 with no history — a cap never blocks the
first attempt). A refusal emits `dispatch.refused {node, index?, scope, cap, spent,
needed, error_class: budget_exhausted}` and bills ZERO attempts (the seat is never
touched); the class is terminal — outside every retry/fallback whitelist. A capped fan-out
commits `partial` WITH its surviving harvest (or `failed` on zero harvest, same class). A capped fan-out that DID harvest is a committing record: it rides the boundary gates (est-ps8i9); a
gate-demote's `node.failed` names the cap (`budget_cause=budget_exhausted`, est-6ig3s).
At the wave boundary the runner writes `budget_ledger.json` (`exhausted_nodes`,
`never_launched`), finalizes `run.partial`, and exits verdict `budget_exhausted`;
`run_state`/`status` then read `status: partial` with the derived `budget` view
(`cap_tokens`, `spent_tokens`, `per_node`, ledger fields) — terminal, `next: []`.
Raising a cap is an amend: `budget` is policy, excluded from the node efp (same law as
`run_budget`), so committed nodes stay frozen and replay-skip holds.

## Per-node call/token ceilings (`ceiling_exceeded`)

`max_api_calls` / `max_input_tokens` (non-negative ints) bound one agent node's own
API calls and prompt tokens WHILE IT RUNS — the mid-run sibling of RunBudget's
pre-dispatch refusal. The enforcement reader is the telemetry sidecar the ledger
already produces (`node_telemetry.py`, rewritten atomically per child event): the
runner samples it read-only at the poll seam it already keeps (the same cadence as
the process-tree watch), so enforcement adds no new timer and no new channel. It
samples once more at child exit — a ceiling blown just before exit cannot commit
`done`. Ceilings are PER ATTEMPT: a re-driven attempt rewrites the sidecar, so a
retry gets a fresh ceiling and worst-case node exposure is attempts x ceiling (both
bounded). When
an observed counter EXCEEDS the declared ceiling (observed > declared; a ceiling of
0 makes any recorded event fatal) the runner SIGKILLs the child's process group like
the wall-kill, proves the tree dead (`tree_proof` on the record) and commits the node
`failed` with `error_class: ceiling_exceeded` — the error names WHICH ceiling, the
declared value, and the observed value. The class is terminal: the spawn already
happened (so it is not a preflight refusal), and it sits outside both retry ladders
and every fallback whitelist, like `budget_exhausted`. `attempts` is never re-driven.
A node that declared ceilings reports its declared shape in the accounting
(`accounting.task_total_ceiling` and the node clock), where the ledger-only world
said `"not_enforced"`; undeclared nodes read `"not_enforced"` verbatim. The
sidecar is still folded and consumed at settle, so the death record carries the full
`telemetry` aggregate and the run dir stays bounded.
