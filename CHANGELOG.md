# Changelog

<!-- doc-refs: historical — a changelog entry cites the repository tree at the
release it describes. Paths named below (`tests/…`, `scripts/…`) are that tree's
addresses, not members of the current release ZIP; links are still resolved by
tests/test_docs_surface_drift.py. -->

## 2.9.8

- Five more `wfcommon` helpers carry direct contract pins in `tests/test_wfcommon_contract_pins_batch22.py`: `env_flag` (the one process-environment boolean read: an absent key answers the default, a string is stripped/lowercased and false only in `FLAG_FALSEY` — `0`/`false`/`no`/`off`/empty — any non-string is plain `bool()`, and an explicit `environ` mapping wins over `os.environ`), `hermes_root` (the canonical root for a home: `parent.parent` when the home is `<root>/profiles/<name>`, the home itself otherwise, always a `Path`; `None` reads `hermes_home()`), `norm_tags` (fail-closed list of 1..`TAGS_MAX` tokens — lowercase flat tokens or faceted `facet:value` with one `:` and an allowed facet — trimmed and lowered, duplicates collapsed in first-seen order, 48-char bound), `is_prune_skip` (True only for a `status=skipped` receipt in one of the three prune shapes — no output, gate `when`-false `gate: skipped`, cascade `skipped: all deps pruned` — and never an `on_fail: skip` catch) and `latest_stop_event` (the newest `run.stopped` row since the last `exec_boundary` row: trailing rows such as `steer.queued` or `run.done` do not erase it, `run.partial` is not a verdict_stop, garbled lines are skipped, and the `events_bytes` snapshot wins over the file read inside its last 64 KiB window). Test-only; no production line changed.

- Five more `wfcommon` helpers carry direct contract pins in `tests/test_wfcommon_contract_pins_batch23.py`: `admission_broker_tail` (reads at most the last `cap` bytes from EOF, default `ADMISSION_BROKER_SIZE_CAP` = 128 KiB: a whole file within the cap is read from the start with no line dropped, a mid-file read always drops its leading line, blank lines are filtered and newlines stripped, invalid UTF-8 decodes with replacement, and a missing path raises `OSError`), `amend_apply_delta` (the new graph a delta-v1 row names: top-level replace on `n` / remove on a dict without `n`, node replace on `n`, node remove on `o`-only, an `n`-only node unknown to the old graph appended, `order` places named ids first then appends unnamed kept+added nodes, no order keeps kept+added; unusable inputs or a non-dict change return `None`, the old graph is never mutated), `amend_row_graphs` (legacy `new` dict returns `(old-if-dict else None, new)`; non-dict row or non-delta without a dict `new` is `(None, None)`; delta-v1 applies to `prev_new` when it is a dict, else the row's embedded `old`, else `(None, None)`), `amend_timeline_graphs` (`[(at, old, new)]` in line order chaining each row's new graph into the next delta; a non-dict row yields `(None, None, None)` and breaks the chain; a missing `at` is `None`) and `amend_record_ownership_errors` (`[]` for `run_dir=None`, a missing/non-dict `graph.json` or a graph claiming no record path; otherwise for every existing `nodes/*.json` the new graph's claim must match the newest committing revision's identity — fan item vs aggregate in either direction refuses with ONE error dict naming the stale record, same owner and orphans land, the `amends.jsonl` timeline precedes the on-disk head and the newest revision wins). Test-only; no production line changed.

- New owner setting `plugins.entries.hermes-workflows.settings.end_command`: one command the runner starts when a run is over — done, failed, partial, stopped — after the verdict (`runner_exit.json`) is committed, with the run's facts as one JSON object on stdin: `engine` (the plugin's own major.minor), `run_id`, `name`, `lane_key`, `team`, `owner`, `state`, `root`, `at` (the verdict's own `at`; the optional four ride only when the run recorded them). A string is split like a shell line but never run through a shell, a list of strings is argv verbatim, absent or empty is off (no claim, no event, no child, and the run directory's bytes are unchanged), and a malformed value is reported on the runner's stderr with nothing run. The command runs in its own process and session under a time limit (10 s; `WF_END_COMMAND_TIMEOUT_S` overrides, clamped 0.1–60), its output is kept beside its claim (16 KiB cap), and its rc/error/ms/attempts land on the claim and `end_command.started`/`.finished`/`.failed` on the run's event log; nothing it does changes the run's verdict or exit code. One claim per end lives at `<run>/end_command/<epoch>-<state>.json` (written before the verdict record, first-writer-wins, pending → started → finished | failed), so a runner that died between the end and the call (or while the command was in flight) leaves it pending or started: every runner boot sweeps the runs roots and settles unsettled claims whose `(state, at)` still match the run's committed verdict — same facts bytes, under a per-run `flock` (`end_command/.lock`) — and the watchdog tick settles a terminal run's claims too; a claim whose verdict never landed is left alone and fires nothing. A run started again and ended again is a new `at` and a new claim; a command that failed is not retried. Documented in `README.md` and `references/operations.md`; pinned by `tests/test_end_command_settings.py` (47 checks: the four ends, hang, exit 3, missing program, pending-at-death settled by the next boot once, killed mid-call re-driven with the same bytes, redriven-and-ended-again, a claim whose verdict never landed left alone, two sweeps of one claim, and the unset setting).

## 2.9.7

- Five wfcommon helpers now carry direct contract pins in `tests/test_wfcommon_contract_pins_batch18.py`: `graph_content_sha_bytes` (the 16-hex digest of the PARSED graph.json document taken from bytes — whitespace and key order insensitive; None for non-bytes, invalid JSON, non-UTF8 or a non-dict document), `retry_window_generation` (a non-negative int in the run's `retry-window.gen`, and every other shape — missing, malformed, negative, float, bool, string, object — reads 0), `gate_when_ref_issue` (the one gate-head `when` ref lint row: `unknown_field` outside the closed per-kind committed-field set, `pass_skip_answer` advisory only for `answer` on a gate that can pass skip, None for a valid field, a non-gate head, an unknown kind or an empty segment), `work_outlived_answer` (True for error_class `left_live_descendants` or a review-shape node whose work was still live, never released or clamped to done) and `delivered_steer_ids` (the `steer.delivered` line ids from the run's events.jsonl: exactly 32 lowercase hex characters, an absent or unreadable events file answering the empty set). Test-only; no production line changed.

- admission door: each `door.jsonl` row now carries `gw`, the id of the Hermes
  home (gateway) the outcome came from, and the door counts only its own
  gateway's outcomes. A workflow started against another gateway in a shared
  runs root can no longer close the door for a healthy gateway (est-ouq67).
  - door verbs `stop`/`kill` (gateway cancel), `steer` and the dispatch probe now
  resolve the run's seat home from run.json `launch_home` instead of the
  caller's home, so runs on a shared runs folder are cancelled, steered and
  metered against the gateway they belong to.
  - a late second runner on a really broken graph no longer prints
  WORKFLOW_FAILED a second time; the durable verdict and the owner wake stay
  single as before.

- Five wfcommon helpers now carry direct contract pins in `tests/test_wfcommon_contract_pins_batch19.py`: `runs_root_overridden` (the one presence test for a process-level runs root — True only for a non-empty `WF_RUNS_ROOT`, False when unset or empty, a non-existent path still True), `run_launch_home` (the Hermes home that accepted the run, from run.json's `launch_home`: a non-empty string answers Path(home), anything absent/empty/non-string/malformed answers None and never raises), `admission_broker_ledger_path` (`WF_SEATS_DIR/<door.jsonl>` when the env names a seats dir, else `runs_root()/.seats/<door.jsonl>` — the same rule as the seat pool), `exec_approval_ok` (True only when an approvals.json row for the node id matches the recomputed exec descriptor hash with the same argv, cwd, env names and stdin digest and decision approved; a denied row, another command and a missing file answer False) and `turn_cancel_settle` (a later cancel pass's proved outcomes recorded into `turn_cancel.json`: only rows already in the report, only the settled outcome set, never added or removed, stamped `settled_by=follow`; an unchanged, missing or malformed report answers False). Test-only; no production line changed.

- Five wfcommon helpers now carry direct contract pins in `tests/test_wfcommon_contract_pins_batch20.py`: `wake_http_endpoint` (`WF_WAKE_SINK_PORT` sidecar rung, else the expanded `platforms.api_server` host/port/key with `0.0.0.0`/`::`/`*` mapped to loopback, IPv6 bracketed, `API_SERVER_*` env fallbacks; non-int port or missing key answers None), `read_only_profile_errors` (agent nodes with `read_only: true` and a well-formed existing profile config only; a target profile that does not enable the hermes-workflows plugin, disables it via `plugins.entries`, or fails to parse answers one `read_only` row with the `read_only_unsupported` reason), `held_since` (the since epoch of `gates/<id>.held.json` only when its `_def` matches the recomputed efp for the gate def, legacy records without `fp_rule_version` accepted, non-negative finite real; absent/malformed/stale/bad-since answer None), `sweep_undelivered_steer` (each qualifying addressed `inbox.jsonl` line reported once as `steer.not_delivered` when no delivered/reported event covers it; kill lines, non-str text, wrong run_id, missing attempt, malformed lids and already-covered lines skipped; node/spawn_title/index filters; second pass 0; never raises) and `session_turn_states` (read-only state.db turn truth: moved generation -> `moved`, ended_at or terminal admission/worker row at the followed generation -> `done`, live admission/worker row -> `live`, else `unknown`; malformed entries dropped; missing db or empty input `{}`). Test-only; no production line changed.

- Five more wfcommon helpers carry direct contract pins in `tests/test_wfcommon_contract_pins_batch21.py`: `workflow_session_family` (reads `state.db` sessions by both node-level prefixes — natural `wf:<run>:<node>:` and the budget alias `wf:<run>:~<digest16>:` — in the prefix window, so `index=None` excludes indexed rows and `index=N` selects only `N:` rows; delegated sessions follow `parent_session_id` recursively, siblings and other runs never match, and a `~`-prefixed node id reads its literal alias prefix only), `revive_prune_skips` (resets exactly the pending, stale-efp node records whose receipt is a prune-skip — cascade, gate when-false or agent when-false; current skips, `on_fail: skip` catches and non-skipped commits stay; revived receipt files are unlinked and ids come back in the caller's node order), `census_scan` (merges the explicit root with the env launch root deduped, scans name-DESC, dedupes by realpath, first row per key wins, summarizes the complete census with live from `runner_live`, and supplies `executed` only when `executed_fn` is given including a measured zero), `gate_wait_timeout_s` (explicit `timeout_s` verbatim including 0, else the 3600 s base, with `max(base, wait_s + 60)` for a plain timer) and `exec_approval_env_names` (sorted `EXEC_ENV_FIXED` plus the node's declared string env names, duplicates collapsed and non-strings ignored). Test-only; no production line changed.

## 2.9.6

- AGENTS.md: the steering paragraph names the ways a line reaches a worker today,
  when a line is refused or waits, and that `status` counts a line as followed only
  after the worker has named its id.

- watchdog: the turn-cancel follow-up reads the turn state from state.db first
  (finished turns settle without a slow gateway read each), writes each settled
  outcome into the persisted report as soon as it is known, marks a moved
  generation stale without dialling, and a tick running under another profile
  leaves the follow-up record to the home it names.

- runner: acquire runner.lock before boot validation, so a second runner that loses the flock ends quietly with WORKFLOW_BUSY and writes no runner_exit.json, sends no notice and changes nothing in the run folder; a lock holder with a broken graph still reports it, and an absent run dir keeps the no-graph refusal. The door records the accepting home in run.json `launch_home` and boot plus watchdog paths use only that recorded home, so a door-accepted graph boots under every profile of the seat (including a shared runs root) while a graph changed on disk outside that home is still refused.

## 2.9.5

- Steering: a message that fits more than one running worker no longer says the
  child will pull it at its next inbox call. The reply now says the line is
  queued, is addressed to none of the running children, and waits for the next
  start of that node.
  * Steering: two identical inbox rows carrying the same line id are handed to a
  child once and record one delivery.
  * Steering: a message to a done node that an open rework round will start again
  (the reviewer whose hold verdict opened the round, the round's target, a node
  of its chain) is kept for that next start instead of refused; the reply names
  the round.
  * Status: after a stop, `turns_running` stops naming a turn once the watchdog
  follow-up has settled it; the report `status` reads is kept current, with no
  gateway call per status.

- Dashboard read model: a diamond graph with running spawn records no longer
  walks its ancestor paths again for every record. The read's node table now
  carries its one shared fingerprint memo (a 388-node frozen run copy: one
  status read dropped from 418,721 to 388 definition hashes and 26.3 s to
  0.53 s; a warm overview re-hashes nothing).
  * Runner: the failed-node notice check shares that memo under graph.lock
  (41,704 to 110 hashes, 2.7 s to 0.007 s on the same copy), so a start or
  reload no longer holds amends off while a diamond graph's paths are walked.
  * Dashboard: one slow runs census scan no longer parks every worker thread. A
  warm cache answers its last snapshot at once and a cold cache lets at most 8
  readers wait for the scan (the rest answer a warming record), so /api/status
  answers while the runs page polls.

- fix(steer): a managed worker's own first order states that lines under the
  `[WORKFLOW STEER — ...]` marker carrying the token minted for that spawn count
  as part of the order; the marker carries the token and line id, the hook reads
  the token back from that spawn's prompt, quotes marker lookalikes (ours and any
  OUT-OF-BAND shape) and fails closed without it. The token never appears in
  events, the spawn log, status or the inbox. Status and the steer reply report a
  delivered line as delivered, not followed, until the worker names its line id
  in NOTES.md or its answer.

## 2.9.4

- Stop now ends the gateway turns of running workflow children even when a
  worker is inside a long tool call. The cancel pass asks every canonical
  session at the same time — each interrupt is recorded as sent the moment it is
  issued, and the pass then polls them all until idle or the 12 s bound — where
  before it awaited the first session's interrupt answer (the gateway answers
  only once the tool call in progress has ended) and never asked the rest. The
  cancel also works when the plugin door is called on the host's event loop
  (`stop` answered `transport_error:RuntimeError` there). A turn still running
  at the bound is followed by the two-minute watchdog tick, fenced to the exact
  generation the stop saw, until it is over or 15 minutes pass, with an event
  per result; a session that was started again for something else is never
  touched.

- Five wfcommon helpers now carry direct contract pins in `tests/test_wfcommon_contract_pins_batch17.py`: `command_approval_descriptor` and `command_approval_hash` (the exact command identity a person approves — five-key shape, str-coerced argv, sorted-set env names, stdin sha256, and the deterministic digest over `{"v":1,...}` sorted-key JSON), `exec_env_missing_names` (declared env names neither fixed nor present in the base environment), `approval_row_matches` (an approved row matching the descriptor: argv order included, env sorted, cwd and stdin digest exact) and `steer_line_is_addressed` (addressed = a non-None spawn_title, or run_id plus the attempt key; a plain queued row keeps the prompt channel). Test-only; no production line changed.

- Fix the pr-compliance `edited` skip gate so a failed diagram-check cannot turn
  green on a title-only edit: a skip now requires an earlier run on the same head
  sha whose status is `success` AND whose decision step actually ran and passed
  (not skipped or failed). API errors while checking fail closed to re-deciding.

## 2.9.3

- Judge five timing-sensitive CI legs by the engine's recorded order and time instead of wall windows: poll-storm C4 re-stamps fold demand after the slow release, C1-defaults gives its extend-not-kill child its own wider window and reads the recorded death, terminal-handoff R19 latches the runner pause with a release file, wallkill R3 drops the driver wall for the recorded proof window, and sched legK accepts the closed skip-cascade interleaving.

- fix(stop, steer): wake/cancel failures keep the real exception class instead of
  a bare `transport_error`; runner-exit cancels dial before interpreter shutdown
  and re-dial unresolved turns up to a bound; stop and status name the gateway
  turns still running; a live steer that Hermes core refuses (`unsupported_control`)
  queues in the run inbox instead of joining the running turn.

- Read side for large runs: `wfcommon._efp` keeps every un-tainted ancestor value in the memo, and one request shares one loaded graph, one set of graph states and their memos (`ReadCtx`/`read_scope`) across `run_state`, `node_facts`, `explain_stale` and the door's `act_status`; a bounded process cache keyed by the file stamps (size, mtime, ctime, inode, plus a content witness while a write can still share a clock tick) makes a refresh with nothing changed cost a stat per file, and the amend timeline behind stale reasons keeps each distinct node definition once, under one byte budget for the process, built once when several requests arrive together.
  * `amends.jsonl` rows after the first carry a `delta-v1` payload of what changed instead of two whole graphs; the reader resolves both row forms for snapshots, stale reasons, commit repair, revision tokens and application evidence, and old rows are never rewritten.
  * New read answers `runs/<id>/overview` (+ `?since=<revision>`), `runs/<id>/nodes/<nid>/detail` and `wfcommon.read_revision`; the full `runs/<id>` answer is unchanged. The revision token also moves on a runner liveness change (the lock probe's word when the kernel ledger names no holder).

- Large runs (>120 nodes) now open as a summary: counts of what runs, waits or is held, failed or finished; attention rows in a windowed list; finished parts folded by phase/prefix with counts and one-click open; node search by name; node detail fetched only when opened. A held gate marks its node held and shows its answer controls (inline options or the answer door). Small runs keep today's full answer and graph canvas.
  * The run page reads `runs/<id>/overview` first and refreshes with the revision token; unchanged answers touch nothing, unchanged nodes/defs/cards are reused so only changed nodes redraw, and a slow answer pushes the next request out (4x, 60 s cap). The route resolves a run dir without a full `run_state` derivation so an unchanged refresh is at most 50 ms of server work. An old gateway without `/overview` falls back to `/runs/<id>`, still renders the summary and opens nodes from that full answer.
  * The chat card's expanded view shows the same compact summary for large runs and never requests the full graph; the rail/tray mini graph shows the same summary instead of every node pill.

- Runner waiting cost: the scheduler pass reuses the graph table's own efp memo across passes and a stamp-keyed record, rework-face and inbox read cache; an idle pass where no record, running interruption claim, gate answer/mirror/held face, rework face or live lane changed returns from the stat comparison alone, while any change or due timer falls through to the full pass with the same order, stale set and timers. A ready gate the pick would act on (one without a phase entry behind a deferred hold) always gets its pick before an idle exit is recorded; a static failed board takes the idle exit too, with the pass-head failure observation change-gated on the failed record, graph bytes, amendment generation and cascade ledger while the cascade drain still runs every pass.

- fix(runner): the stop and steer repairs hold for every kind of worker, in
  process and out of process alike — reasons keep the exception class,
  runner-exit cancels are bounded and re-dialled, and stop and status name the
  turns still running.

- A run can no longer finish twice. When a slow runner start overlapped the
  moment the old runner took the run back and finished it, the late runner
  wrote a second `run.resumed` and `run.done`. A runner started by the door now
  leaves a finished run alone, unless a stop, an amend or a redrive is waiting.
  A check gate no longer reports a healthy check as killed. A last attempt that
  the gate's deadline cut short, with less than its own budget and less than one
  `every_s` left, does not count: the last finished attempt stays on record. If
  that short attempt succeeds, the gate still releases. A check that had already
  exited when the deadline landed keeps its own exit code. A first attempt, or
  one that had a full `every_s`, is still recorded as killed (-9).

- Steer reaches a running managed workflow child at its next tool boundary.
  Hermes core refuses `session.steer` for managed workers (`unsupported_control`)
  and drops runner `HERMES_WF_*` pins from served children, so a steer to a live
  managed child queued and waited for a next start that usually never came. The door now addresses one inbox line to that exact run/node/index/launch-attempt and
  launched spawn title (the title carries the per-spawn skey nonce, so a fresh-skey
  retry at attempt 0 is a different addressee; index normalized to int including
  single-live fan-out items; node/index resolved from the graph's legal node ids
  rather than a dotted-stem guess), and the plugin's
  `transform_tool_result` hook resolves the child from its session title, reads the
  run inbox (one stat per tool call after a cached session resolution that never
  caches a read fault or uncommitted identity), and appends the line once in a
  self-describing OUT-OF-BAND marker from the run's owner while quoting marker
  lookalikes from tool output. Placement is checked against core's live registrant
  snapshot: when another registrant is ordered ahead, the hook claims nothing and
  the line stays re-offerable. Delivery logs `steer.delivered` with its time and id;
  bake and prompt drain skip delivered ids and addressed lines; a line for an ended
  spawn/node/attempt or at run close logs `steer.not_delivered` via the worker hook,
  the retry ladder's spawn-end sweep before a fresh-skey retry starts, or the
  runner's commit/close sweep, and the door's reply says queued for the next tool
  boundary accordingly. A workflow child may not call the steer action (refused
  before any inbox write or steer event), and a session-scoped `pre_tool_call` fence
  refuses workflow-child writes to the run's `inbox.jsonl` and `events.jsonl` so
  children cannot forge owner-labeled steer lines.

- Skip duplicate CI runs for an unchanged pull-request head: ci.yml names its
  pull_request types explicitly and pr-compliance skips title-only edited events
  (no body or base-ref change), while ready_for_review and new heads still run.

## 2.9.2

- engine: graph_fingerprint documents and pins last-wins handling of malformed duplicate-id graphs (earlier duplicates ignored; such graphs are refused by admission validation).

- fix(engine): the owner-turn gate's absent-endpoint fossil check reads the lane rows after the cancel dial, so a row that keeps billing during a slow dial is not treated as stale and a second writer never enters the lane (est-vah8c).

- door: provider checks now ask Hermes's names-only `list_authenticated_providers` call instead of reading the credential pool, OAuth state or vendor CLI logins. The call runs in a killable child process bounded to 5 s — killed and reaped on timeout, so no probe work, credential-file open or HERMES_HOME write continues after the read returns — and runs at most once per launch; an unknown answer never refuses a launch, and the plugin keeps provider names and model-id shapes only.

- test: the concurrent timer-gate test runs each graph in its own fresh process on a controlled scheduler clock and judges releases by journal order and the engine's recorded deadline, so whole-second event timestamps, thread latency, and runner-daemon leaks cannot redden it.

- Exec nodes now require a per-run human approval bound to the exact argv, directory, environment variable names and stdin before the run is written (door approval prompt; `error_type: exec_approval_required` when refused or unanswerable), and the runner refuses an unapproved node as `precondition` with a message naming the command and how to allow it. The exec child environment is reduced to a fixed short list (`PATH`, `HOME`, `TMPDIR`, `LANG`, `LC_ALL`, `TZ`, `HERMES_HOME`, `HERMES_WF_RUN_DIR`, `HERMES_WF_RUN_ID`) plus the node's new `env` name list, so runner-environment secrets never reach the command; `amend` re-asks only changed command identities, `dispatch` asks once per batch, and `include` is expanded before approval.

- Check gates (`wait.until_argv`) now park concurrently, like timer gates: every
  parked check gate is polled at its own `every_s` until it releases, fails,
  times out or the run stops, even with many check gates, amend reloads, or a
  slow probe. Each probe runs in its own thread so a slow check (up to
  `check_timeout_s`) never delays sibling gates or ready agents. A probe still
  in flight is killed with its process group on stop, operator release, timeout,
  watchdog settlement, amend reload/removal and runner exit; the parked mirror
  keeps park_gate's shape and adds `probing_since` only while a probe is live
  (dropped on every exit that kills a probe). A probe killed while in flight
  leaves its own evidence — exit -9, budget, killed line — in the timeout record
  and the mirror, never an earlier attempt's exit.
  Status flags a parked check whose `next_at` is overdue by more than two
  periods, never while a probe is in flight.

- Added direct contract pins for `wfcommon.inbox_line`, `wfcommon.retry_window_entry`, `wfcommon.stamp_error_examples`, `wfcommon.park_mirror_ended` and `wfcommon.workflow_session_identity` — the steering-row size refusal, the retry-window generation reset, the rejection-envelope `example` default, the ended-park mirror predicate and the persisted session-title identity parser.

## 2.9.1

- An answered deferred hold is now consumed before an earlier-declared unanswered hold is parked (est-aszfy). The re-entry deferred pick prefers an answered deferred gate, so a later-declared released hold commits, its descendants run, and only then does the run settle `held at` the unanswered hold — declaration order holds within each class. The gate pick keeps main's declaration order and no longer pre-scans or predicts what the service would do; the real gate service decides. Every ready, unanswered hold is announced exactly once, on the pass that first picks it — live or quiescent — so an owner sees every waiting question at once and a hold's `hold_timeout` clock starts when it is asked; the park itself defers to the re-entry, which parks the hold only once the rest of the graph can no longer progress. The unchanged earlier hold is announced once per runner across a same-runner quiescent handoff.
  * The terminal-handoff fence no longer counts a signature or bounds a streak (est-aszfy): with the lock released it reads main's three action kinds — a pending gate node with a valid answer (identity: gate id plus a digest of the answer), `stop.request`, and `restart.request` (identity: marker name plus inode, mtime and size) — and reacquires to resume only for an action instance not already offered to a full `loop()` run. A new receipt, amended graph revision, stop or restart marker resumes; an action instance the run was already given and could not consume exits with the verdict instead of spinning. One typed `terminal_handoff.bounded` event names the offered gates that are still pending and answered, logged once per distinct list under the lock before the fence releases it. A receipt written while the lock is free is consumed by the next poll; a tool release, stop or amend that finds no live runner respawns a successor through the door's own paths, while a UI release — which never respawns — is revived by the runner watchdog's dead-runner candidate.
  * A retirement that lands after the re-entry's liveness read and during its deferred-answer receipt read is re-checked before the plain hold parks (est-aszfy, est-oom0c), so the pass re-derives instead of exiting held over a sibling's committed result.
  * The validator refuses a gate id that is another gate's face path (`X.held`, `X.parked` or `X.machine` beside gate `X`, both gates), the same one-path rule that already refuses a fan item `X.N` beside node `X`: a gate `X.held` owns `gates/X.held.json` as its answer while `X` writes its held face there, so the pair dies at the door instead of an announcement overwriting an accepted answer (est-aszfy). Gate names are compared with both the suffix and the stem folded to case on every host, so the rule also catches a pair such as gates `A.Held` and `A` that shares one file only on a case-ignoring filesystem (the estate Mac's APFS) and refuses a few suffix pairs that finish on main (a hold beside `X.machine`, a wait beside `X.held`), accepted because none of the 798 graphs scanned carries one.

- The deferred-hold re-entry now re-checks for a lane that retired during the pass before it decides whether to serve the hold, not only when it serves it (est-oom0c). Before, a ready check gate could be parked on the outdated sample without a pump: a successor of a lane that had just ended `partial` could not start while the gate waited for it, and the gate timed out. The second check inside the serve arm is removed because it can no longer fire.

- Removed the unused `gc` retention verb (the `wf.py gc` CLI and the `gc` door action with its schema keys, docs and test): the scheduled workflow-reaper owns run retention, and the sanitation audit found zero callers for `gc` in cron, jobs or scripts.

- A `shape: review` lane can no longer end while a command it started is still running (#829). A gateway-served turn runs its terminal commands under the gateway, so the runner's process checks never saw them: a review that hit its turn cap left a full test suite running for an hour and its verdict was committed without the result. The runner now finds those commands by core's `HERMES_SESSION_ID` stamp and the lane's own session rows, for every attempt and for subagents. An answer given over a running command commits `partial` / `left_live_descendants` and releases nothing; a retry or a resumed run starts only after the previous attempt's commands are dead; a lane that dies takes its commands with it. The child's prompt states the rule. An unreadable session store fails the review closed. Other shapes keep their behaviour, so a build lane may still leave a server or a long job running.

- fix(runner): A kill request for an old node definition no longer stops its replacement after an amendment. Cleanup still stops the original attempt and its helpers, and an unchanged definition stays stopped.

- A run rolled up to `failed` while its runner is still working now reads as running in the desktop app: the shared `wfcommon.failed_run_still_working` predicate replaces the three door copies and drives the API `terminal` stamp (false only while a verified runner still owns live workflow work — a running step, an armed machine gate whose parked mirror is live for the current execution, or an open global `seat.wait` of the current execution, with `stop.request`, the abort flag and a terminal close of that execution keeping their existing answers); a declaration-first human gate no longer hides an independent armed timer, a ready pending node the scheduler never launched is not treated as live work, and a retained park mirror in a terminal failure wake (a RunBudget skip-debt refusal retrying `run.failed` while its sibling timer stayed parked) no longer keeps the run live — the run stays Failed as on main until a new execution boundary; a lock-holding closing failure (terminal wake retries, on_exit after the exit receipt) or a doomed aborted/stopping timer graph stays Failed with its pending node detail as before; the global census counts a live failed rollup as running on the server so the total is independent of loaded pages. The desktop translates once at the API entry so tray, rail, fleet row, in-chat card, clock, timeline and retry line show the live run with its failed count beside it, while a failed node still shows failed inside the graph. A held run with running steps stays in Needs You with its gate question, shows its running-step count and keeps its clock and timeline advancing; a held run with a pending stop.request and a quiet held run are unchanged. The rail pill, narrow dock row and tray keep the status word, its count and the tray Open control legible together at compact widths: the live count and status word do not shrink, the dock prefix floors at the word plus count, and below 250 px the tray folds to two grid lines so nothing ellipsizes the word or overlaps the count; in the session pill both the status word and the live count are non-shrinking nowrap spans, so both paint whole at 220 px while the name and progress facts yield (est-ivag0).

- test(timing): make four timing-sensitive CI legs own their windows
  S7 delays the straggler by its own persisted window and holds one quick lane so a late booking cannot hand it the slot; the dispatch door park legs size their admission budgets to cover the red park plus the reserve floor and seed the carried probe slot for the spacing-verdict arm; the budget-cue walk latches its cap death on cue delivery; the retry-window restart leg draws its first rung inside [4, 8] s so the kill lands mid-sleep. Assertions unchanged; engine mutations of the protected lines still turn each leg red.

- engine: kill-marker identity now evaluates deep after chains without recursion failure, and a malformed after shape fails closed instead of retiring a live marker.

- The silent-death reaper fixture restores the fake child's hang mode before spawning the child it kills, so the status check no longer races a quick completion; setup checks now pin the live spawn and silently-dead preconditions.
  * `_write_gate_machine_answer` drops its graph-membership branch: when both nodes are gates, the validator already refuses `X.machine` beside gate `X`. Only the routing around an occupied leftover record stays, and the comments say so.
  * Admission-broker probe leg R3 sets its own 8.0 s spacing window, so a child launch delay of up to 7 s no longer turns the leg red; its 1.0 s threshold is unchanged.

- The shipped guides fit the 2,000-character line cap of Hermes's `read_file` (est-fguif): 19 lines over the cap in `references/grammar.md`, `references/operations.md` and `references/death-table.md` are wrapped at sentence ends with the words unchanged, the death-table row's detail moves below the table, and `tests/test_skill_docs.py` now fails on any guide line over 2,000 characters.

- Node ids that differ only in case (`Build` and `build`) are now refused by validate, submit, amend and runner boot with an error naming both ids, and the fan-item rule folds case too so `x.0` beside fan `X` is refused. A case-ignoring filesystem treats both pairs as one record file; one shared case-folding helper now serves the duplicate-id, fan-item and gate-face rules.

- engine: dead_set walks iteratively so deep consumer-first after chains work in status and act_kill, and graph_fingerprint visits nodes producers first so each node's definition is hashed once.

- Fix: `amend`, then `wait` resumes a stopped run again. Since 2.9.0 the run kept reading `stopped`, so `wait` started nothing and the amend reply said that no re-drive exists. `wait` alone still leaves a stopped run stopped (est-rmatq).
  * Docs: the `cancelled` rows now say what to do for a stopped run and for a fan-out straggler cancelled at quorum.

- Fix: a rework re-review that was killed together with its runner is started again on resume. Before, the leftover `running` marker held the node forever and the run closed `graph stuck` (est-klztj).

- fix(wait): a timer gate without `timeout_s` gets a default deadline never earlier than its `wait_s` (one shared `wfcommon.gate_wait_timeout_s` helper drives both park sites; `until_argv` checks keep the 3600 s default); an explicit `timeout_s` at or below `wait_s` is refused at validate, run and amend naming both numbers, while an already-admitted run's persisted graph resumes unchanged (est-5eutp).

- Fix: a run whose rework review committed a HOLD while its lane was still retiring can no longer end `graph stuck` before the rework round opens (est-x6v14). The guard-trip branch now marks the carrier and target running like the frozen cone, so the pass re-derives when the lane retires and the next pass opens the round face. `tests/test_rework_loop_459.py` leg6 now forces the commit->pop window deterministically, and leg7 pins the live-target variant.

- Release versions: the `bump:` label of a changelog fragment now decides between patch and minor, so a small feature or a new graph key can ship in a patch release. A fragment without a label is read as before, and a breaking claim is still major whatever the label says.

- Six timing-sensitive test files no longer bet on how fast a child starts or a runner finishes: `test_wait_receipt_gate.py`, `test_params_contract_bwv0h.py`, `test_ratelimit_park_walls_159c.py`, `test_amend_reload_observed_sy34250.py`, `test_admission_broker_red_probe_sy34259.py` and `test_machine_watch_94.py`. Their legs now follow a recorded order, a virtual clock or a time window of their own. No engine change.

## 2.9.0 — 2026-12-22

- The `U16`/`FU-B` test labels in `tests/test_persisted_retry_window_9ceqc.py` now state the bound `978.md` carries — a stranded `park_pending` marker is inert only while the entry reads closed; on a live ledger the boot's first spawn takes the pre-billed number and re-earns the raise, the next ladder-open save drops the marker while keeping that base (bounded at one marker per entry, under-billing at most one spawn) — instead of calling it inert to every reader. No assertion or behaviour change (est-sy342.169).
  * `tests/test_admission_broker_ilnvx.py` D4b compares the seats:true payload modulo the `door` opt-in key AND the wall-clock `observed_at` freshness stamp (whole seconds; two consecutive reads on a loaded runner can straddle a second), pinning `observed_at` presence and <=1 s drift instead of reddening on the boundary.

- The settle suite's `est-sy342.164` follow-ups (forge #19 review) land as test pins in `tests/test_terminal_session_settle_sy342113.py`: the `FU-1(b)` SKIP line now prints only outside a checkout — a checkout with `.git` and neither #951 home FAILs the `FU-R5` check without also claiming to be an unpacked release ZIP — and the module-top `socket.bind` wrap skips abstract-namespace (leading-NUL) AF_UNIX addresses, whose `Path(...).parent` is `.` and would fail the `FU-5` `/tmp` conjunct; both pinned (est-sy342.172).

- The `est-sy342.162` / HOLD 17 shelf-isolation follow-ups land as test pins in `tests/test_shelf_isolation_71.py` (est-sy342.176): the copy loop in `_env_carriers` gets two S6c fixtures (same-line and continuation-line copy-shaped keyword arguments, `foo(…, e=dict(env))` / `foo(1, e=env.copy())`) so deleting its bracket filter reddens the leg instead of leaving 131/ALL PASS; the ruled parameter-default boundary (`def spawn(env=dict(os.environ))` fed to the spawn via `env=env`) is pinned as NOT counted with the ruling recorded; the named `test_lane_kill_parked_orcj9161.py` pin now reads as a legitimate pay-off (delete the pin, the ledger row, and lower the cap) rather than `(row deleted?)`; and a new `S4e` leg reads YAML-parser presence a second way and requires `S4a`/`S4c` to have run whenever a parser is importable. No shipped code changed.

- A dynamic fan's spawn-time `running` marker now carries the same fixed-width dispatch digest the commit stamps, so an over-cap marker binds — on the initial spawn and on run_child's schema-correction re-drive, which now forwards the digest — and a replay-only cutoff re-drives it instead of cancelling it; the suite adds the 64 KB doc-cap face (slots fit, the image is refused) and the negative pins that a static fan's records and a capture-less adopted row carry no `idig`, and the digest shape check is `[0-9a-f]{64}`.

- The `est-sy342.156` (#24) follow-ups land as test hardening and wording in `tests/test_sched_live_before_record_sy342_29.py` and one comment in `wf.py`: leg AA now catches its red face (D3a's `park_gate` TypeError) and reports FAIL rows with the totals line instead of aborting the file, and its POP GAP check requires at least one scheduler pass inside the latch window (`window_passes`, counted from `_pass_no` via a `node_rec` seam) so a starved runner reads red rather than green with the arm unexercised; the leg Z header now names rework as the second re-pend route beside the reload and records the decision for a reworked round's hold; the FU-9 `_hht is None` guard in `wf.py` carries one rationale (a defensive type-guard, not a live case, as `CHANGELOG.md` states); and `drive_gap`'s dead `bail_answer` parameter is removed (est-sy342.180).

- The unpacked-root sweep follow-ups from forge #15 (est-sy342.171): a join that is only compared/resolve()d or a `.parents` membership test is no longer a dependency (FU-A), with a discarded pure `resolve()` classified non-reading without exempting later reads; names bound to `Path(__file__)` parent chains (`HERE`, `PLUGIN`, `.parents[n]` as an n+1 climb) resolve to repo bases and are followed like `ROOT`/`BUILD` (FU-B); an existence test exempts a read only when it dominates that read and names the file actually read, not merely an existing ancestor directory (FU-C); the single-segment top-level limit is stated beside the PASS line (FU-D); and `scalar_is_true` accepts only `true`/`True`/`TRUE` (FU-E). Nine shipped tests named by the widened sweep are excluded from the release ZIP with true reasons; two more were switched to the shipped `tests/fake` launcher with identical coverage and stay shipped (743 members, nine removals, zero adds).

- `tests/test_status_read_once_wsr.py` leg C9 no longer trips on the wall clock: the wait/status byte-identity check strips `observed_at` (w2-23), which is `int(time.time())` of the read itself and advances by design, so two reads that straddle a second boundary differed in that one stamp alone (the sanction `tests/11-golden-solo.py` and `tests/test_wait_payload_76.py` already take); every other byte is still compared.

- fan-out gains the authored all-settled commit policy `quorum_mode: "settle"` (est-d2gfl): it waits for the whole wave and requires one committed `done` or `partial` item for quorum (quorum 1, echoed bar 1), carrying `failed_items` / `all_results` with every failed lane named; zero qualifying items fail typed `quorum`, while stop, budget, policy and commit-gate outcomes still apply and failed items remain visible in `all_results`. `quorum_mode: "all"` also waits for the whole wave and keeps its majority commit bar, so a 2-item wave with one failed worker still died `quorum`; the flipped default race, explicit `quorum`, and n<=2 arithmetic are unchanged. Validation accepts `"all" | "settle"` and refuses `"settle"` combined with numeric `quorum` or `quorum_drain_s`. Worker swarms (the Promise.allSettled shape) no longer lose a batch to one failed lane; see `references/grammar.md` and `tests/test_quorum_settle_d2gfl.py`.

- Composite graphs (`include`) gain `include[].after`: an optional non-empty list of parent node refs (parent node id, another include's literal `alias__<id>`, or an exported public name) appended to every ROOT of the included subtree, so shelf rows compose in dependency order without an expand-then-wire shim. Non-list/empty/non-string entries, unknown refs, and refs into the include's own subtree refuse pre-write in the `include:<alias>` envelope; absent `after` expands byte-identically and the declared list rides `run.json.includes[]` provenance.
  * The include pass now rewrites `rework.to` in the same lockstep as `after`/`inputs`/`requires`/`items_from`/`ledger`/`when`, so a shelved row with a bonded rework loop (e.g. a verify/fix/close row) can be included at all.
  * `bead_close` store/id/actor join the `{run.KEY}` render surface: include `seeds` render them inside the subtree and `run_context` map mode renders them on direct `from=` launches, with the existing bead_close shape checks applied to the rendered value and the standard fail-closed refusal on an unbound key.
  * `INCLUDE_NODES_MAX` becomes a bounded knob: env `WORKFLOW_INCLUDE_NODES_MAX`, clamped to [64, 1024], default 256, effective value in the cap refusal text.

- Timer wait gates now park concurrently, each on its own `wait_s` deadline and `timeout_s` wall, instead of serialising behind whichever wait gate the scheduler picked first (est-m4ep3). A pump pass inside a parked gate arms sibling timers and keeps spawning ready agents — the pre-fix pump met the next pending wait gate and returned `"pass"` before the spawn stage, starving every spawn and every second park while one wait gate was parked; check wait gates are now looked past in pump scope and park on the outer pass. Mirror/answer bytes, `gate.parked`/`gate.released` rows and the re-park anchor are unchanged.

- Agent nodes gain `read_only: true` (est-o6h56): the node spawns under an enforced read/search tool surface (one frozen set, `wfcommon.READ_ONLY_TOOLS`: read_file, search_files, web_search, web_extract, skills_list, skill_view, session_search, vision_analyze and the lcm_* recall tools). Enforcement is at the tool layer, not an argv flag: the plugin's `pre_tool_call` hook must be registered and able to resolve the child's session (or the runner's CLI-spawn pins) to the run and node and read the node's committed definition from graph.json, then refuses every other tool name with a typed block message; operator hook settings (`enabled_hooks`) that omit `pre_tool_call` disable the veto, an unreadable graph fails open, and the prompt states the same surface. Ordinary nodes keep byte-identical argv and prompt. The door refuses a non-boolean or non-agent `read_only`, and a profile-delegated read_only node whose target profile does not enable this plugin fails closed pre-spawn with a typed `read_only_unsupported` row. references/grammar.md documents the key and its fail-open edges.

- Agent nodes gain an optional `mode: "single_call"` for the `/swarm` Stage 0 reducer and cheap structured extraction: the child is spawned with the CLI's explicit empty toolset selection (`-t ,` → `toolsets: []`), so its tool pin is `{"tools": []}` and one tools-free model response per attempt answers the node's schema reply contract — a schema miss can trigger one correction attempt (up to two spawns); there are no tools and no tool loop. The door admits the mode on agent nodes and refuses unknown modes, `max_turns > 2`, and the tool-needing combos (`fanout`, `repo`, `publishes`, `bead_close`, `shape`); `apply_graph_defaults` bakes the small preset (2 turns / 300 s) without inheriting wide graph defaults, and existing agent nodes stay byte-identical. Unpinned nodes use the seat default route. The mode needs a core that keeps `-t` on a titled create: unpatched stock Hermes 1.0.4 and 1.0.8 refuse the child and the node fails `route_inexpressible`, like a per-node model pin; the optional create-policy patch in `patches/` fixes both.

- New deterministic data node `type: "exec"` (est-c91ss): a fixed `argv` array execve'd raw at the scheduler pass head (no shell, no env expansion; the door applies the machine-gate argv-residency/stable-root law), with run-dir-confined `cwd`/`read_file`, bounded `timeout` (default 60 s, max 300 s), optional `stdin`, `expect_exit`, and `parse: "json"` so the parsed stdout (or a parsed file) commits as the node's `output` for downstream `inputs:` and fan-out `items_from`. Zero model spawn and zero child session; the record carries bounded `stdout`/`stderr` (head+tail with an explicit truncation marker), tails, `exit_code`, `duration_ms` and `truncated`. Unexpected exit / wall / invalid JSON / missing file each commit failed typed (`precondition` / `timeout` / `schema` / `inputs`); unknown keys refused; existing node types stay byte-identical.

- Added direct contract pins for `wfcommon.meter_owner`, `wfcommon.meter_stem` and `wfcommon.meter_path` — the shared per-node meter naming/ownership contract — covering fan index 0, the `.meter.jsonl` sibling path, and owner precedence/blank/session-stamp fallbacks.

- Amend re-runs now revive their prune-skipped descendants (est-6wulk): `amend_preview` reports the stale prune-skip receipts in `revive_skipped` (alongside `will_rerun`), and applying the amend (door apply or the runner's reload seam) resets them to pending by removing the receipt, logging one `node.revived` event per node before `restart.request` exists — so a stale `skipped: all deps pruned` / `when` false receipt can no longer outlive the amend that re-runs its cause, and later previews no longer list it as a changed committed receipt with empty fields. `on_fail: "skip"` catches are not prune-skips and are never revived.

- `tests/test_child_exit_prompt.py` B4 no longer bets that the 0.05 s child is still alive at the loop's first poll: the 0.1 s cadence is asserted over every wait the B and C integration legs actually observed (the live child always takes the wait path), the already-exited first-poll arm is pinned deterministically as B6, and A4 observes the child's exit with waitid WNOWAIT instead of a fixed 0.20 s sleep, so loaded runs stop flaking on interpreter startup time.

- `tests/test_gate_repark_after_timeout_sy34262.py` leg 4 no longer bets on a 0.2 s cadence-capped probe budget: the shared `WALL` check window carries an explicit `check_timeout_s` (2 s, 10x the cap that died on a loaded runner) with `every_s`/`timeout_s` matched to it so each window makes one full-budget probe attempt and the closing-deadline clamp cannot kill a slow probe into a `last probe exit -9` tail.

- A capped node (`max_api_calls`) no longer sends `--max-provider-requests` to a child CLI whose `chat --help` does not advertise it: the flag is capability-gated on the runner's shared help probe, omitted with a dispatch row on stock Hermes 1.0.4, and an undecidable probe refuses the spawn typed. The capped node now starts and finishes there, but the limit is not enforced: gateway-run stock Hermes 1.0.4 and 1.0.8 writes no telemetry sidecar, so the runner's ceiling has nothing to read (a local simulated no-flag test that supplies the sidecar exercises the runner ceiling; it is not gateway-run stock). Use `timeout` to bound how long the runner waits on a node — it does not cap provider requests. A stock-CLI end-to-end regression covers the launch, the omission, the runner-side ceiling and the probe death; with `HERMES_STOCK_CLI` pointing at a real stock binary, S5-S7 additionally pin its clean help table, the runner probe's not-capable answer, and its rc=2 argparse refusal of the unprobed flag.

- The runner states each child's launch directory to the CLI as `--in <wd>` (est-nay3w): a managed workflow child's shell started in the seat's `work/` directory, not in its node directory `<run>/work/<node>`, because the child CLI's own dotenv reload re-applies `config.yaml`'s `terminal.cwd` over the inherited `$TERMINAL_CWD` before `session.create`, so the gateway session carried the seat work dir. `--in DIR` is the CLI's documented launch-dir pin (it chdirs and re-pins `TERMINAL_CWD` after that reload); measured on a local seat 2026-12-21, a managed child's `pwd` read `<run>/work/<node>` with `--in` and the seat work dir without it. The flag rides the runner's ONE shared `chat --help` read (same exact-token law as `--managed`) and is sent only when that probe succeeds with the exact `--in` token and `WORKFLOW_CHILD_MANAGED` is not `0`; probe absence or death omits it, the `WORKFLOW_CHILD_MANAGED=0` off-switch keeps the pre-managed argv byte-identical, and `dispatch.plan` names the measured outcome with the pinned `work_dir`.

- `AGENTS.md`: says what the `wake` tally in `status` means, and what `amend` does to finished work: editing a done node re-runs it without an acknowledgement, while an amend that would also discard finished work it does not edit is refused until `accept_invalidate`.

- Added direct contract pins for `wfcommon.advisory_seconds`, `wfcommon.fanout_cell_wait_clause`, `wfcommon.fanout_inputs_path`, `wfcommon.seat_cap_error` and `wfcommon.depth_refusal` — the advisory seconds formatter, the uncelled-fan commit-bar clause, the dispatch-input artifact path, the seat-cap refusal text and the nesting-depth refusal payload.

## 2.8.3 — 2026-12-21

- Show the configured model, provider and safe endpoint for unpinned launcher-seat agents in workflow launch previews. The preview does not pin the agent, ping its inherited route, or claim a named profile uses the launcher configuration.

- Release folds now write and read back the chosen version heading before consuming changelog fragments. A cut works without an Unreleased section and can retry interrupted fragment cleanup without duplicating entries.

- The runner writes a per-node meter: `<run>/nodes/<id>[.<i>].meter.jsonl` JSON Lines (no existing `*.json` pattern matches the suffix, so node-record readers are unchanged) — an `admit` row once per spawn at the admission gate point (one `statvfs` read of the Hermes home, free = `f_bavail x f_frsize`), and a `record` row at the node's terminal write from one bounded walk of its work dir (2,000 entries / 2 s). An admission floor at `METER_FLOOR_BYTES = 80405428839` (74.88 GiB, S0b study 2026-12-20T19:16Z) starts **report-only**: a below-floor spawn logs `would_refuse` and is admitted; the mode and the floor are code constants (no flag, env var, config key or graph key). A failed read admits and logs `ReadFailed`; a failed row write never blocks a spawn. `enforced` (not shipped) returns a typed refusal so no child starts and the node stays pending, and a launch-level `enforced` refusal at the door creates no run dir and offers one notice to the existing notice spool (report-only writes nothing there).
  * The `pre_tool_call` hook gains a report-only canary write fence beside the delete fence: when `write_file` or `patch` names an absolute target outside the child's node directory, one `fence` row (target class only) is appended to the node's meter file and the call proceeds; a relative target records nothing (no base guess). No refusing fence, no narrowed write-safe root, no trim hook; nothing on the spawn path reads a meter file.

- Runner watch CPU at width 20 (est-40zxg.17): a hermes chat child carries 60-70 tids, so the per-tick targeted subtree walk opens one `children` file per tid per spawn; three changes cut the runner's watch CPU without changing a single verdict or read-model answer — (1) `_proc_read_text` reads each `/proc` row/children file with one raw open/read/close instead of `Path().read_text()` (same decode-replace and error propagation, ~4x cheaper per file), (2) the eager whole-`/proc` root listdir inside the targeted branch is gone (the targeted reads themselves answer None on any unreadable row/file and fall through to the snapshot walk, whose own `_proc_state()` probe + listing keep the #61b B2 fail-closed law; the capability-off fallback keeps its two-listing shape), and (3) concurrent `_tree_watch` walks serialize behind one runner-wide lock while every walk stays its own FRESH read — never a shared snapshot. Measured on a width-20 harness with 20 live 64-tid children (interleaved, same box): 87-126% of one core on 2.8.1 -> 14.9-15.1% on this candidate, read syscalls unchanged (~4.5k/s — the same fresh per-tid reads). Pinned by legs F4/I added to `tests/test_poll_storm_bound_40zxg17.py`. The est-g255 no-procfs seat simulation (`tests/fixtures/seat_acquire_driver.py`) now closes the same seam at `os.open`/`os.listdir` for `/proc` paths, so its simulated platform without procfs still fails the new raw reader.

## 2.8.2 — 2026-12-20

- Model-time path-existence check (est-oochu, BUGHUNT-v203 bucket-a item 3 / L-4): a model-authored brief (node `goal`/`context`/`question` or a fan-out `goal`) citing an absolute host path that does not exist at consumption time — the plan-time-fiction row (a `receipts/` file in a directory that never existed, a fixture that was a runtime-generated temp home, a doc absent from git history) — now rides the door's validate and launch warnings channel: `wfcommon.cited_path_warnings` reports an advisory `{node, field, msg}` row naming each missing absolute path (`/…`, `~/…`, `$HOME/…`) with the law "cite artifacts as generated (the producing node's output or a run-dir path), not by an intended absolute path"; an output path a child is told to create stays legal, env-rooted (`$HERMES_HOME/…`), templated (`{run.KEY}`, `<id>`, globs) and relative tokens are skipped as runtime/origin-unknown, and the check is warn-never-refuse. Documented in references/grammar.md and references/operator-playbook.md; pinned by tests/test_cited_path_warnings_oochu.py, including the `wf.py validate --json` channel; zero rows over all 148 shipped and test graphs.

- Admission-broker namespace (est-ud1cl, BUGHUNT-v203(a)6): the W0 admission door's Python surface no longer borrows the bare `door` noun that also names the tool entry point (`__init__.py`, `DOOR_ERROR_CLASSES`, `door_reload_note`) and the graph-key admission guard (`admission_ledger_errors`). The broker's shared read-model symbols are now `admission_broker_*` / `ADMISSION_BROKER_*` in `wfcommon.py` (`admission_broker_ledger_path`, `admission_broker_estimate`, `admission_broker_tail`, `admission_broker_view`, `admission_broker_stamp`, `_admission_broker_trim`, `_admission_broker_stamp_blob`, the caps/outcomes constants), and the runner's gate surface is `_admission_broker_gate_wait`, `_admission_broker_enabled`, `_admission_broker_abort_sleep`, `ADMISSION_BROKER_ENV` and the `_ADMISSION_BROKER_*` park/probe constants; `runner_watchdog._admission_broker_signal` is the watchdog's broker read. The broker's test files carry the reserved `test_admission_broker_*` prefix (`test_admission_broker_ilnvx.py`, `test_admission_broker_stamp_bytes_1t0j.py`, `test_admission_broker_red_probe_sy34259.py`) and `references/development.md` states the rule. The published WIRE names are unchanged on purpose — the on-disk ledger `door.jsonl`, the `WORKFLOW_DOOR` knob, the `door_wait` error class, the `door.park`/`door.probe`/`door.spacing` events and the `status seats:true` key `door`: treating a shared ledger filename or a published error class as a rename target would split a mixed-version fleet's ledger and break consumers for a grep convenience. Naming only; no behavior change (all admission-broker suites green before and after).

- Retire the estate-ci contract pin and observe wiring (est-bd0za, E16): `.github/workflows/estate-ci-observe.yml` pinned the estate-ci reusable workflow at `@v1` as P1 OBSERVE only — its `contract-call` job was `if: false` and the P2 cutover never landed — and GitHub Actions is disabled on the mirror, the Forgejo trunk lane (`.forgejo/workflows/ci.yml`) being the CI. The estate-ci repo folds into the ops repo as a design record, so the observe workflow and `scripts/ci_preflight_observe.py` (with its `pack.py` source-only row, `tests/test_packaging.py` ledger entry and the `.scrub-guards` handle guard) are deleted; no file in the repo names the retired contract repo any more.

- Forge CI token split (est-mwm7b.14, option (a)): the shard workflow (`.forgejo/workflows/ci.yml`) names only the ledger-only package token `FJ_LEDGER_TOKEN`, handed by env to the four steps that spend it — the shard ledger publish and the gates fetch, drop and sweep steps; it no longer names the org-wide packages token `FJ_PACKAGES_TOKEN`, which stays in `ci-image.yml` alone (hwci-publish, the one job that runs no suite code). PR code run by a suite therefore cannot write or delete any package but the ledger store. The forge lane contract test pins the split in both directions and refuses the old spelling.

- The one `graph.json` serializer (`wfcommon.graph_json_bytes` — behind the amend write, the runner's boot repair and the did-it-land content test) now carries a direct contract test: canonical `json.dumps(ensure_ascii=False, indent=2)` UTF-8 bytes with no trailing newline and a content round-trip, raw UTF-8 for unicode values and keys, insertion key order preserved, scalar/nested fidelity, `None` on unserializable or circular graphs, deterministic bytes, and `b"{}"` for an empty graph — so a change in the one encoding the amend and boot paths share goes red instead of silently reformatting `graph.json`.

- Added direct contract pins for `wfcommon.event_has_class` and `wfcommon.latest_gate_close_event`, covering event-class lookup, unknown classes, and gate-close history boundaries so the wake/notice callers cannot drift silently.

- Added direct contract pins for `wfcommon.open_rework_faces` and `wfcommon.rework_carrier_ids`, covering carrier scoping, amend-orphan faces, and sorted face paths so the runner and the status read model cannot disagree on open rework work.

- Forge CI: the ledger-token steps now hand the Authorization header to curl through a stdin config (`curl -K -`), never on argv; the CI contract pins refuse a `$FJ` on any command line, a variable-holding-expansion path root, any `||` after the pin comparison, a mid-line loop filter and a commented-out dirs line, and the test's temp dir is closed.

- Tests for the forge PR-compliance gate now pin the C8 lone-CR line-scope case and drive both remaining add/modify spellings (`changed`, `modified`) to C1/C8, so the landed claim that all three are covered is true.

- Forge helper scripts: a token carrying a non-latin-1 character now gets the Authorization-header rejection label (pinned by a U+2028 case) instead of a misleading "reply is not JSON" line, and the `ci_plan` redaction docstring matches what it actually scrubs.

- The forge timing generator (`scripts/timing_observe.py`) no longer crashes when `--source log` or `--source ledger` is given without a forge URL — it derives URL and repo together and refuses cleanly — and its default run selection now walks past cancelled or pull-request ledger versions to the newest completed push to main, naming every version it skipped.

- The PR-tag audit's docstring pin now requires the whole snapshot law to be stated inside the one docstring paragraph that names the committed snapshot, and the changelog assembler's NAMING note records that numeric fragment order stops tracking landing order across the 2026-12-08 trunk cutover.

- Record the desktop overhaul R0-9 keep/delete ruling receipt (est-qzw4q): the reviewed screen classes pinned to shipped symbols at trunk, the superseded surface tree ruled deleted and verified gone (`desktop/` is `desktop/plugin.js` only), and the v2.1.0/v2.1.1 desktop-half finding. The record is repository-only (pack denylist), so the release ZIP and its membership digest are unchanged.

- The adopted-child done gate no longer outranks a typed turn-budget verdict: a valid fenced answer printed under a `cap_exhausted` -Q turn report (no death print) now commits `partial cap_exhausted` with the answer harvested, the class the rc-observable face has always answered — the last surviving turn-budget face divergence is closed, with legs on both faces.
  * `tests/test_viewer_disconnect_orcj9129.py` pins `WORKFLOW_CHILD_MANAGED=0` locally: `_drive_run_child_shape` counts stub invocations, and the `chat --help` capability probe was a phantom second spawn on a solo run (84 pass / 11 fail before, 97 pass / 0 fail after); `_env` also force-unsets the knob per leg so a developer's shell cannot leak in.

- Fan-out advisories now match the runner's policy faces: the uncelled-fan cell row names the commit bar (a full explicit bar waits for every item; a lower bar or the default race commits at its quorum) without duplicating straggler claims, the implicit-race row states how running lanes are treated for the unset/0/drain-window cases, and drain seconds render without `%g` exponents or rounding a positive fraction to zero.

- `kill` on a failed-rollup run with a pending `stop.request` now answers `already: stopping` (with `stop_pending: true`) instead of predicting `failed`; no marker is written and the live runner still closes the run `stopped`. The kill test's F2 commit bound reads the record's own `committed_at` (else `started_ns` + `ms`) instead of the file mtime, and a real-runner leg pins the abort-flagged fanned-out-to-empty shape: a kill inside the abort window is accepted and the lane commits `failed`/`killed` inside the 8 s bound.

- Tick arm inside the host's plugin namespace (est-orcj9.43): the watchdog tick could never be armed where the gateway runs it — the host's plugin loader imports the plugin by path under a namespace package and never puts the plugin dir on `sys.path`, so cron_bridge's bare `from wfcommon import …` sibling lookups raised ModuleNotFoundError, the launch's arm swallowed it, and no `hermes-workflows-tick` job was ever created (a runner killed by a gateway/container SIGTERM wave then sat `interrupted` until a manual resume — est-6226's "runners never auto-resume" half). `runner_watchdog.bind(common)` now also binds the door's path-bound wfcommon into cron_bridge, which routes its three sibling lookups (home, tick schedule, entrypoint residency) through the bound common and falls back to the plain import only for the standalone script; pinned by tests/test_tick_arm_host_namespace_orcj9_43.py, which loads watchdog + bridge by path in a child process with the plugin dir off `sys.path` and no top-level `wfcommon` importable.

## 2.8.1 — 2026-12-16

- The one JSONL row iterator (`wfcommon.iter_jsonl_rows` — behind `events.jsonl` and the runner's spawn-ledger replay) now carries a direct contract test: dict rows in file order, malformed/blank/invalid-UTF-8/non-object lines skipped as corruption tolerance, no-trailing-newline tolerance, empty-file zero rows, and the lazy-generator OSError boundary, so a change in what the ledger readers skip goes red instead of silently dropping rows.

- `scripts/suite.py` now records per-case pass/skip/fail tallies in each lane ledger and carries them through sharded `--merge` output, making partial skips visible in suite rows. (PR #49)

- Build-lane prompts now name the spawn's attempt key (the exact `--continue` title the runner holds, `HERMES_WF_ATTEMPT` in the child env) beside the run-dir line: a re-drive spawns a new attempt under the next key while the dead attempt's worktree may still be live, so a cross-attempt edit can be attributed to the attempt that made it instead of an "unattributed mid-session writer"; the line rides the build shape only, leaving undeclared-node prompt bytes frozen.
  * `changelog_assemble.py check`/`plan`/`fold` refuse a regular file in `changelog.d/` with any extension other than `.md` (dotfiles excepted): the `*.md` glob used to skip a wrong-extension fragment silently, so a release cut clean with the note dropped.

- `tests/observe_outcome_cj2.mjs` (argv-taking harness driven by the cj2 suites) now prints its three-arg usage and exits 2 when invoked bare, instead of throwing a `TypeError` from `join(undefined, ...)` into a spurious lane red; `tests/test_observe_outcome_argv_guard_cj2.py` pins the guard.
  * The death-table lint (`tests/test_docs_hw-3c2.py`) now pins row-joinery explicitly: every table row must split (on unescaped pipes) into exactly 4 cells, so a missing newline at a merge seam names the joined rows instead of surfacing only as a missing-class drift; a self-check proves the joined-line shape fails the leg.

- Timing-manifest orphan-row gate (est-kccmn, BUGHUNT-v203 bucket-a [low] row 19, wp-w301): `tests/timing.json` carried elapsed rows for test files after they were deleted, with no check refusing the drift. New source-only pin `tests/test_timing_manifest_orphans_kccmn.py` refuses any committed timing row whose test file is missing under `tests/` (recursive discovery, same suffixes `scripts/suite.py` uses), pins unique keys and the exact `{case, wall_s, timeout_s}` row shape via mutation self-proof, and proves the refresh path (`scripts/timing_observe.py apply_law`) drops a case absent from the measured run. The source-only roster declares the new row; package membership is unchanged (734 members). No production code changed; the committed manifest is clean at this head (603 rows, 0 orphan).

- Fold the lane wp-w401 event-surface residues into the ONE writer (est-s3ly5, BUGHUNT-v203 bucket-a row 22): `wfcommon.append_event_lines` now takes an optional `sink=` path, and the amendment-application evidence in `logs/boundary.log` (`amendment.applied` / `amendment.row_torn`, wf.py `_evidence_amendments`) is emitted through it instead of a hand-rolled `json.dumps` append — the second sink carries the same row shape, the same line cap and the same raw-UTF-8 byte form as `events.jsonl` (readers json-parse every line, so payload values are unchanged; only the on-disk byte form of non-ASCII strings in a boundary row differs from the pre-fold escaping). `runner_watchdog.append_event` is now PUBLIC: the door's two watchdog ledger rows (`watchdog.redrive_consumed`, `watchdog.grant_ledger_reset`) call it by its public name, no cross-module private `_append_event` remains in any shipped module, and the diagnostics-only OSError swallow stays at that call site. The single UTC stamper is confirmed on the named surfaces: `wf.now()` delegates to `wfcommon.now_iso()` and runner_watchdog carries no private `_now_iso` twin. New pins: `tests/test_event_sink_one_writer_s3ly5.py`.

- test(cj2): pin the `_adopt_child` stub signatures in both cj2 probes (est-mu9xn)
  Bughunt-v203 bucket-a (wp-w102 row 16): `tests/ship20-cj2-faults-probes.py`
  and `tests/test_fanout_input_generation_cj2.py` wrap `wf._adopt_child` with
  position-mirroring stubs, and no gate caught a drifted stub — only a runtime
  TypeError on some leg, or nothing at all when a position moved with the same
  arity. Both stubs now declare exactly the shipped signature
  `(meta, node, index, child, schema, fo_cancel=None)` (the faults probe passes
  `fo_cancel` through instead of absorbing `**kw`), and
  `tests/test_adopt_child_stub_shape.py` compares each stub's AST-declared
  signature to `inspect.signature(wf._adopt_child)` parameter-for-parameter.
  No production bytes changed.

- Optional Hermes core patches now ship in the repository. `patches/` carries the pinned v1.0.4 create-policy and typed turn-report patches with a short apply guide, and `docs/patched-core.md` points at those files and hashes instead of an out-of-band carry. The patch files are included in the release zip.

- w601 low-severity fold (est-0jqhb, BUGHUNT-v203 bucket-a items 21 and 24): the `ps` fallback shape (`subprocess.run(["ps", ...], capture_output=True, text=True, timeout=2)`) now has ONE home, `wfcommon._ps_out`, and the five hand-written sites in `wfcommon._runner_pid_alive`, `wfcommon._spawn_rec_identity`, `wf._ppid_of` and `wf._proc_alive` route through it (argv/timeout/check semantics unchanged; the pgid-walk half of the finding is already single-homed at HEAD by `_proc_snapshot`, pinned in `tests/test_single_source.py::PsFallback`). The seat no-procfs driver fixture patches the shared `subprocess` module so its no-ps simulation still bites through the new home. `tests/ship20-cj2-faults.py` drops the drifting wf.py `@line` anchors from the relocated-ps shim docstring and names the seams symbolically.

- `tests/registry.json` is regenerated from the current tree (283 stale rows -> 556) and now carries a suite gate: `tests/test_registry_fresh_11zco.py` runs `scripts/registry_observe.py --check` and fails the PR that leaves the burn-token ledger stale, so it can no longer rot silently. The settlement keeps the ledger (a named NEXTGEN-CI (c) registry input) rather than deleting it; the gate and its ledger are both declared source-only in `scripts/pack.py`.

- Observation-only submit path (est-orcj9.204): route intent now mirrors the params `where` cascade-prune before measuring author route claims, so a mutation branch pruned by an observation-only binding (e.g. a remediation template with `params.mode=observe`) is never resolved, pinged or refused at submit; reachable nodes keep fail-closed #25 route checks unchanged. The remediation template exposes the `mode` tune (`observe` prunes `needs_fix` and its fix/verify descendants before route resolution; `remediate` default keeps the full mutation lane).

- Load-sensitivity hardening (est-p4eia, BUGHUNT-v203 bucket-a item 1): the load-sensitive suite class flips red/green purely on machine load — green solo, red under contention — and the suite had no way to prove a pass ran loaded. Timeouts are re-budgeted from measured floors, never guesses: `test_wall_truth_42t` W1's 4 s wall sat INSIDE the loaded child-interpreter start floor (the first state.db commit alone lands later on a busy box), now 12 s with the grant/declared chain re-derived from it, and W2's 30 s park window is 90 s so the clamp math still forces a sub-wall clamp while the fast-answering respawn wins the load race; the config-input window default (`WF_CONFIG_INPUT_WINDOW_MS`) moves 3500→8000 ms (loading at loadavg ~30 crossed 3.5 s and recorded a deterministic config death as unknown, firing a ladder respawn the class never runs; 8000 ms = 6.5 s observed floor + ~23% headroom, with jam8's 15000 override unaffected); `test_budget_cue_bbfy` kills its exit-124 at the root: the door passes no `--max-turns` on this launch path, so the budget_lane fake always walked its default 61 turns regardless of the tested node cap — a new `FAKE_BUDGET_MT` seam pins the fake's own hard cap to the tested cap (12, crossing both the soft-cap cue at turn 7 and the cap death), `node_timeout` 60→90 keeps cap death ahead of wall, and the loaded time drops from a measured 132–180 s to 43 s; `test_amended_roster_race_cj2` bounds (WAIT_S 20→90, p2.wait 30→120, observer 60→180) are condition ceilings, not budgets; `test_daemonize_8` fixes the RID-without-READY fixture race (READY printed UNCONDITIONALLY after a 20 s bound, so loaded boxes swept an un-stamped runner — READY is now conditional with a loud NOTREADY death), its fixed 1.0/1.2 s loser-line reads become bounded polls, and T3a gets a 12 s cook so the flock loser cannot race the winner's natural completion under contention; `test_concurrency_retry_knobs_24` re-budgets the work-metered B2/B3 legs from a 4 s fare / 2 s resume floor to 12 s / 8 s (the resume leg measures ~5 s at loadavg 20–30) and B3's bound now names both wall deaths' reap lag. `scripts/suite.py` gains `--stress N`: N scrubbed-env busy workers spin for the whole pass, every worker is probed at EVERY case boundary, an early worker death fails the pass (a silently unloaded box cannot certify load-insensitivity), and the receipt lands in `stress.json` (mode, workers, min_live, per-case live+loadavg samples, verified); workers pin PR_SET_PDEATHSIG so even a SIGKILLed suite leaks no spinners. The g255 straggler stagger and jam8 env override already landed on main.

- Docs: fold the BUGHUNT-v203 bucket-(a) item 25 style-trap row from the wp-docs-worst lane (est-rkjfb). Doc lanes now match the file's own prose wrapping, recorded in `references/development.md`: `references/operations.md` is written as paragraph monoliths, and re-wrapping its long prose lines to ~90 columns adds 619 lines for byte-identical prose at this tip (353 → 972), which ate the lane's net-deletion win. The row's other half is already merged — the wake-visibility paragraph named the `wake.jsonl` probe and its tri-state `delivered` field twice in one paragraph, and the de-jargon pass left one mention.

## 2.8.0 — 2026-12-15

- Starter set expanded from five shipped graphs to fifteen. New generic starters under `library/general/`: `approve-publish`, `branch-on-verdict`, `blind-council`, `bulk-transform`, `swarm-map-reduce`, `rubric-repair`, `streaming-consolidate`, `proof-gated-publish`, `sticky-zero-watch`, and `receipt-join-verdict`. Every new starter declares its seeds in `meta.params` and a plain-text SEED CONTRACT, rides the seat default with no model/provider/tier pin, and names its read/write boundary. `library/general/README.md`, the root README, and the getting-started guide now explain the set by agent-operator task. No runtime code changes.

- Documentation-only correction: public summaries no longer imply fan-outs are strictly quorum-shaped. The README feature bullet and fan-out section, press-kit long boilerplate, catalog entry description, and catalog submission body now name the actual resolution policies: default majority race (waves of three or more; waves of one or two wait for every item), `quorum_mode: "all"` wait-all, and explicit `quorum: N`, with `quorum_drain_s` bounding a race drain. Runtime code is identical to 2.7.4.

## 2.7.4 — 2026-12-15

- The one plugin.yaml version reader (`wfcommon.manifest_version`) now carries a direct contract test: digits/dots value shape, honest-absence for quoted/lettered/suffixed/commented shapes, the line-anchored `^version:` rule, first-match-wins, whitespace tolerance, and live parity with `plugin_version()`, so a loosening of the reader goes red instead of changing which version a pack or the door reports.

- Documentation and media refresh: a press-kit page, new Hermes Desktop screenshots for the Workflows run list, expanded fan-out, and held gate, a 2:1 catalog cover, and a rewritten README opening that leads with the product, the graph, and the stock/patched boundary. The catalog entry and submission body now point at the new media. No runtime code changes.

## 2.7.3 — 2026-12-14

- The chat composer now shows only the work in play: the pill rail carries running, pending and held runs, and the tray below it keeps the runs that still need a person — held, partial, failed and interrupted. Clean history (done, stopped, cancelled) stays in Workflows. The tray caption reads "1 of 2 runs need you", agreeing with its own plural.
  * The sidebar's four status counts (Running, Held, Interrupted, Done) are independent toggles: clicking one hides that group while its count stays visible, and running work sorts first.
  * A fan wider than six arms is no longer one mini card with a per-arm status bar: every arm is its own card, expanded inline under its parent with the same status, model and selection behaviour as any other worker card.
  * Finished fan workers stay inside the collapsible group they launched from, so the canvas carries authored nodes only, and wires route around the open group instead of through its workers.
  * Graph node cards are more compact — smaller insets, status and model on the name line — and a card's activity metrics are bounded to its plate instead of stretching it.
  * Timeline labels read in whole seconds ("<1s", "29m 45s") and the axis keeps the true endpoint instead of a neighbouring tick with the same rounded label.
  * Model chips keep their provenance word in every compact view — "serving", "served" or "configured"/"cfg" leads the model name, so a configured pin never reads like an observed model.
  * Clicking a fan card opens its facts again, like every other node card; the fan count badge and "Group details →" remain the expansion controls.
  * At the narrow rail the list no longer paints empty "Held · 0" bands, hiding every status pill says "No categories shown. Turn a status pill back on.", and the scope line names the categories that are hidden instead of a bare "3/4 categories".
- A lane kill is bound to the definition it killed. The marker carries the node's fingerprint, so an amendment or redrive that gives the node a new definition retires it by itself and the amended lane relaunches normally instead of dying on arrival; a marker written before this rule keeps its old meaning, and the kill check now notices a changed definition from the graph's bytes rather than a file stamp that two rewrites can share.
- The submit path's provider catalog read stays on core's cache-only faces, so it opens no external route on a host without those caches. The swap of those faces is captured, installed and restored under one lock: a submit never reads the raw window, and a failed install can no longer leave the serving process reading cache-only catalogs for the life of the process.
- The one declared-terminal-status read law (`wfcommon.declared_status_is_done`) now carries a direct contract test: the four-word done set (done/ok/success/pass), stripped and lowercased membership, and the deliberate non-string refusal are pinned, so a widening or a coercion regression goes red instead of changing what counts as a finished child.
- Workflow test isolation installs at the point where its pin is live: the no-env profile-home contract, the concurrency knob leg, the wake-scratch and wall-meter doors, and the clean-env subprocess leg of the next-cut authoring test all install `wf_test_isolation` after `WF_RUNS_ROOT` exists (and restore any deliberately unset env), instead of failing at import on a strict empty-pin refusal. `test_run_artifacts.py` scrubs the caller identity it exercised in-process.
- The integration-claim crash injector now hooks the real atomic write path (`os.open`/`os.fdopen`/`os.replace`, including the `lanes/*.tmp` half-write) and exits `93` at the seam instead of matching `Path.write_text`; a phase that never reaches its seam fails loudly.
- Docs lint and the metrics-fold parity test follow the actual retry-grant generation law (`_advance_grant_generation`, `retry-window.gen`, `grant_epoch`) and match metric-fold surface tokens only — the changelog assembler's independent `_fold` is not a metrics fold.
- The cron tick bridge fails soft when the core cron-jobs surface changes shape: tick lookup, tick creation and tick teardown answer `None`/`False` instead of raising out of the watchdog's tick.
## 2.7.2 — 2026-12-13

- desktop: the WORKFLOWS view ships the RC11 reskin — a complete visual
  layer over the existing behaviour. One token registry now decides every
  surface, stroke, status colour, radius and type step in the plugin, in
  both dark and light contexts: a flat canvas ground, rails and chips
  that sit sunken below it, selection as a fill instead of an accent bar,
  one hairline family, 6-8 px corners everywhere except status pills,
  11 px micro-labels and 13 px row facts. Held gates read as a single
  decision surface; the fleet window, node panel, run ledger, timeline,
  trays and receipt sheets are re-cut to the same law, with reduced-motion
  variants bound to the record they animate. Behaviour is unchanged: what
  runs, blocks, wakes and reports is identical — only the presentation
  moved. A capture rig under proof/capture/ renders the 27 named frame
  states for design review, and the desktop test suite is re-pinned to
  the new styles (supersedes #805; est-iryzk, est-4nlxw).
  - Round 2 closes the gaps that rig found. The light context ships as one
  sheet block that also answers a class hook and the OS preference, so the
  plugin is no longer dark-only; the four registered type steps (11/13/15/22)
  replace the ten arbitrary sizes, with tabular numerals hung at the root and
  the three-tier radius system replacing nine loose numbers; a terminal run
  now reads as the class of its ending ('Budget exhausted', 'Runner stale ·
  last known Running', 'Cancelled') with every status word tinted by the one
  tone table, and bench vocabulary leaves the product copy. The capture
  driver reports what the sheet DECLARES next to what the page computes, so a
  dropped rule and a suppressed effect are separate facts, and
  21-motion-budget is a real frame (est-hw-rc11).
  - Rounds 3-4 finish the record and the edges of the view. Status words
  read the registered status inks while wires stay quiet; the fleet list
  keeps one content column, the rail reads as a recess, and scrollbars
  are the standard thin pair. The record page lays the graph and drawer
  out on one grid, orders the steer ledger, stops the clock only for a
  stale run, and states an empty graph plainly. A fan wider than six arms
  is one mini card with a per-arm status bar, opened as a 6x4 arm grid.
  The gate door leads with the question, folds the context, and keeps
  its receipt in place with humane times; a newly held gate raises one
  toast with Answer and Dismiss, and the tray caption counts what it
  shows. The in-chat card is flat, and a failed read is a neutral line
  with Retry read over the last good rows. The empty and loading landing
  each show one cluster. The motion budget line reports static, spilled
  and reduced counts, allocator memory is bounded, and the running pulse
  moves only the glyph (est-hw-rc11).
  - Round 5 shows the model that served each relevant node or fan-item
  attempt, and explicitly labels configured-only models. The steer
  ledger shows recorded receipt IDs and stages without message text.
  The selected-node panel and graph no longer overlap; active rows show
  one idle fact. Motion slots are released when their owners unmount,
  and opening a settled record no longer replays its entry effects.

- desktop: the graph card's answer door is fenced to the gate and graph revision
  it opened at. The request now carries the revision the card DREW ('Answer in
  detail' sends {runId, gate, revision}) and `graphDoorRun` refuses to graft the
  latest read's revision onto those frozen bytes — the pair compared the current
  revision to itself, so a same-run refresh passed the door's own check and a
  real pointer click POSTed the old prompt's answer to an amended gate under the
  same gate id (close-52 review: 'Sign off the batch instead?' offered the old
  Request changes / Defer and answered with approve).
  - The door re-checks that fence on every refresh: a changed gate definition
  signature, a moved graph revision, a removed hold or a gate answered elsewhere
  retires every option and renders a 'Gate changed' notice with a single Close
  (focus moves there, so a modal never leaves focus on the body); keyboard 1–9
  and pointer clicks have nothing to submit, and nothing auto-approves or
  silently re-targets the refreshed question. Read models without a revision
  bind on the gate signature (question / options / context), the same three
  fields the fleet receipt key falls back to.
  - Re-opening the gate from the refreshed card binds the amended definition, so
  the operator answers the question the card shows; a hold answered while the
  door stood keeps its receipt and offers no second answer, and an unchanged
  poll leaves the door answerable with exactly one POST per answer.
  - tests: test_graph_card_answer_door.mjs grows the fence cases (unchanged poll,
  same-id amendment, revision move, removed hold, settled elsewhere, fleet-row
  path, re-open of the amended gate) and test_node_click_expand.mjs pins the
  revision on the card's request.

- desktop: the held-arrival toast no longer sits over the composer dock. Its
  bottom now rides the band the session strip measures for itself (plus air),
  so a mounted toast clears every actionable dep pill at 640/720/792/1440/2560
  instead of covering the pill that names the newly held run — frame 06's
  308x30 overlap on 'Observed model retry…'. The strip publishes that band from
  its own top edge and re-publishes on tray expansion, pill wrap or container
  reflow; the band follows the strip's lifetime, so a strip that arrives after
  a cold mount (skeleton, then the census) arms the measurement on arrival and
  releases it when the strip detaches. With no strip mounted the toast keeps
  its measured 28 px inset. The
  age line stops repeating the workflow the requester heading already names and
  leads with the gate scope, so the 64-character budget clips a run title's
  tail rather than the scope itself; requester, question, age, '+N more held'
  and both controls stay on the surface (rc11 visual52 H1 + M2 at frame 06).
## 2.7.1 — 2026-12-13

- ci(forge): the forge CI lane now pays for a pass only when the pass can say
  something new. A one-alloc `preflight` runs the pack-provenance, scrub and
  PR-tag-audit legs and asks the forge whether the SHA is still the PR head /
  branch tip, already green, or changed only in prose; the shard matrix and
  plugin-contract are gated behind that verdict. The census behind this:
  this build's server-side supersession only reaches runs still IN FLIGHT,
  and every measured duplicate pass arrived minutes after its twin had
  already finished green, so no cancellation mechanism could have helped —
  the veto now happens before the fan-out instead. Docs-only pushes to
  `main` are filtered at the trigger. (est-mwm7b.8)

- ci(forge): the diagram/exemption gate runs on the forge again (est-mwm7b.16).
  When the trunk flipped to Forgejo on 2026-12-10 and Actions went dark on the
  GitHub mirror, `.github/workflows/pr-compliance.yml` lost its last runner, so
  the owner's 2026-10-09 law (an agent cannot opt out of compliance) was
  unenforced. `.forgejo/scripts/pr_compliance.py` is the port: the C2 two-claim
  exemption is honored before anything touches the network, C1 needs a
  `docs/pr-diagrams/*.png` with an add/modify status **in this PR's diff** —
  read from `GET /repos/{o}/{r}/pulls/{n}/files`, paged, not from the checked-out
  tree, because an inherited PNG must not satisfy the gate (est-2d1c9) — and C8
  needs a leading Problem / User-story / Story / Why / Context header when a PNG
  is present. Any HTTP, network or reply-shape failure exits 1 naming itself, and
  the log names the rule that decided. `.forgejo/workflows/pr-compliance.yml`
  fires on `opened, reopened, synchronize, edited, ready_for_review` on `hwci`
  with a 5-minute wall and no hosted action; it is a visible check, not yet a
  required one (branch protection is the operator's call). Tests drive it against
  a loopback fake forge that serves only the diff route and 404s the rest, cover
  the spellings this forge answers for a modified file — text `changed`, binary
  0/0 `unchanged` (a binary patch counts 0/0, so Forgejo's `ToChangedFile`
  spells it `unchanged`) — plus the API-docs `modified`, a PNG on page 2, and
  the fail-closed faces; thirteen single-predicate mutants each redden a named
  leg — including the binary-spelling and line-scope mutants from review
  verdict 8 (H1, F1, F3) — and
  both regexes plus both error strings are pinned against the GitHub workflow
  itself so the port cannot drift from the spec quietly.

- Six truth-and-consistency follow-ups from the #968 review and its merge note,
  all at the lane-kill site. A lane kill whose owner-side turn could not be
  proven ended now claims it on EVERY face: the no-channel face and a cancel
  report that came back empty say `owner-side turn not proven ended (no cancel
  receipt)` instead of borrowing the drain claim from a face whose report spoke,
  and only a report naming an unsettled session still says the turn is draining.
  The proven-absent claim moves to `turn_draining.endpoint_absent` — it names the
  absence the dial itself proved — so `gateway_absent` is the ONE name of the
  re-drive gate's stronger absence-plus-stale-row pass proof and a reader grepping
  either key finds exactly one meaning (the record key had no reader). The two
  `tree_kill` dials inside the process-tree completeness gate carry the same guard
  the lane-kill and wall-kill sites already had: a raising dial never changes a
  tree verdict. Leg K9 pins the empty-receipt width, leg K10 forces the guard at
  both faces with a control run proving the guarded sites still dial, and leg K6b
  self-tests the documentation locator's scoping on synthetic changelogs —
  sibling exclusion, banned-phrase exclusion, the miss detail instead of a
  whole-file fallback, and the documented blank-line split of a folded entry.

- Contract follow-ups from #973 (est-mwm7b.13 FU-1..FU-6, MERGE-2/3) and the
  forge-#8 follow-up on the fan-in wording (est-mwm7b.17 item 2). The ledger
  sweep helper now takes its forge token through the step env and never on
  argv (argv rides `/proc/<pid>/cmdline`, readable by every same-uid process
  while the helper runs; which secret is named there stays an owner call,
  unchanged), a non-list JSON page stops the sweep on that page with one
  visible stderr line instead of paging to the bound, and the package name is
  percent-encoded into the filter query. The forge contract tests now pin the
  shapes the review caught slipping past green: the merge loop's BODY (no
  continue/break/if/test filter, dirs from every `$i`), the baked-pin
  comparison (no `|| true` / `|| :` laundering; one pin step per job that runs
  tests), variable-rooted host paths, BOTH workflow file extensions on every
  per-file rule, and a publish SKIP keyed on the absent `.git` — a checkout
  missing a workflow file reddens instead of skipping silently (the
  #956/#965 guard class). The `gates` fan-in now demands the plugin-contract
  leg only on a pass whose preflight succeeded, so a failed preflight no
  longer prints the second misleading "plugin-contract leg did not pass
  (result=skipped)" line beside the real story. The sweep docstring's
  doubled word is fixed and pinned.

- # Engine: the lost park-raise revert bound stated honestly; U15c pins the hand-back settle (est-sy342.161, #978 follow-ups 1-3)
  - The #963/#978 fragments and the `_window_proven_respawns` revert-guard
  comment claimed a stranded `park_pending` marker is inert to every reader
  and "never re-bills anything" until the next save. The measured bound is
  narrower: on a LIVE ledger the boot's first spawn takes the pre-billed
  number and re-earns the raise, and the next ladder save drops the marker
  while keeping the raised base — a lost revert UNDER-BILLS at most one
  spawn (the over-grant side, at most one rung on a later boot), one marker
  per entry, and only behind an ENOSPC/EROFS/EACCES on the boot gate's
  write, which crashed the boot at main, so the fail-open stays right.
  - The #978 fragment's correction bullet now attributes the redrive/P40
  "clears a stranded `park_pending`" claim to PR #963's BODY, where it was
  made; the #963 fragment only ever said a parked run that later answers
  still clears the window.
  - Test pin, no behaviour change: `U15c` holds the HAND-BACK face
  (imminent=0) of the settle-before-restamp line in
  `_retry_window_rebase_park` — the U15 seed settles to {base: 1}
  marker-less there too (review mutant MH2d keeps base 2, and now reddens
  U15/U15b/U15c).

- test(pack): the release-packaging class guard now covers every repo path, not
  just `scripts/`. A shipped test that reads a tracked path the ZIP omits
  (.github/, .forgejo/, docs/, examples/, tests/fixtures/, receipts/, tools/)
  used to pass hosted gates and crash at an unpacked root — the shape B1 took
  at d2169724's re-review. The guard-aware sweep claims any literal ROOT/BUILD
  join, with two exemptions pinned both ways: a path the test itself creates,
  wipes or tests for existence is its own scratch or a tolerated read, and a
  copy destination is the test's while its source stays a dependency; an
  untracked path cannot be a packaging omission. 18 shipped tests that read
  such a path are now excluded from the ZIP with the read named in pack.py's
  exclusion map (the checkout suite still runs all of them). Two CI-pin fixes
  ride along: the shard-rerun `overwrite:` check accepts the YAML spellings of
  true the action itself accepts instead of false-reding a valid workflow, and
  the attempt-name leg reads the merge step's shell code, so a comment
  mentioning `run_attempt` no longer passes a step that never selects by
  attempt. (est-sy342.157 FU-3/FU-4/FU-6; FU-7 was a PR-body-only typo, no
  tree change)

- Fan-race advisory follow-ups (est-sy342.166, #981 review). The implicit-race
  row no longer stutters — it reads "fan-out: the 9-item wave races at the
  implicit majority (5 of 9 = n//2+1)" instead of "fan-out wave the 9-item
  wave …". A fan that authors only `quorum_drain_s` keeps the advisory (the
  drain is an authored bounded kill, not an opt-out) and the row now names
  what the zero-loss default omits: lanes still RUNNING are stopped when the
  drain window ends. The advisory composes on every graph-writing surface:
  `amend` sets `amend_warnings` on the dry_run preview and the applied echo,
  shelf `save` extends the existing `save_warnings` channel — the same rows
  validate and run/dry_run already carried, warn-never-refuse. One dry_run
  leg pins the warn direction against the review's surviving mutants. The
  race, the cancels, and every authored policy are unchanged.

- notices: the `blocked: …` face of the gate.held stale-render pin is no longer
  unpinned history. #979 proved that a `gate.held` re-render over a NON-terminal
  `runner_exit.json` is delivered live, but its battery seeded only `done`,
  `held at <gate>`, `interrupted: …` and an unparseable record, so a mutant that
  whitelists those two prefixes instead of asking `_terminal_status` — the exact
  shape that would silently drop a live hold re-notify over a `blocked: plugin
  version handshake`, `blocked: lane wreckage …` or `blocked: proctree boot
  sweep …` close stamp — survived the battery whole (9 PASS / 0 FAIL, rc 0,
  re-measured on main). A tenth leg now seeds `blocked: plugin version
  handshake` with no `run.*` line in the events tail, so the exit-doc arm is the
  sole decider: the mutant dies on that leg alone and the other nine keep their
  verdicts. No production bytes moved — the render point already routes the
  reason through `_terminal_status`, and the face is unreachable in ordinary use
  because a resume boot unlinks a non-terminal exit doc before any gate.held
  render. (est-sy342.165 FU-A)

- The CI shard-weight manifest `tests/timing.json` is refreshed from the forge
  lane's own measurement: the cited run is a green push of `main` read through
  the task-log source (the path that answers even when the green pass deleted
  the run's ledger version), and the manifest now covers every test file that
  run measured. `tests/test_shard_weights_3p1ax.py` gains contract leg I: every
  shipped row must satisfy the generator's TIERS law `timeout_s == ceil(wall_s
  * 3)`, so a hand-edited manifest reddens the focused file instead of riding
  green; a missing row stays a median-charge hint, never a failure. The #960
  release fragment states its 724 s as a summed-weights rise (about 712 s of
  true under-charge) rather than an under-charge headline.

- changelog: internal
  - The shipped settle suite (`tests/test_terminal_session_settle_sy342113.py`, est-sy342.164) closes #976's four untaken follow-ups. The #951 release-note leg now SKIPs with a printed reason in an unpacked release ZIP — which ships no `changelog.d/` and no folded entry yet (the measured single red of that face at forge/main 4970fcdb) — and still FAILs inside a checkout that can find neither home (FU-R5). `socket.socket.bind` is wrapped so the AF_UNIX path-length pin's directory registry is auto-collected and a forgetful bind cannot hide from it (FU-R3). A new leg (xx) dials core's OWN default `$HERMES_HOME/gateway.sock` with the seat knob unset: FU-5 (#966) named leg (xiv)'s endpoint explicitly and left that production candidate suite-invisible to deletion; the default endpoint has a positive test again (FU-R4). The (wiring) FU-γ label names the half-face the module note already corrected — an UNSET `WORKFLOW_CHILD_MANAGED` means managed-ON too (FU-R6).

- test: three follow-ups from the #975 merge review and one from the forge
  trunk reconcile, all inside the test surface. The env-carrier census in
  `tests/test_shelf_isolation_71.py` reads binders bracket-aware: a keyword
  `env=dict(os.environ)` inside any call or collection is an argument, not a
  binding (main's unanchored binder patterns, one tokenize pass per text to
  find the bracketed spans), so it no longer makes the name a whole-file
  carrier; the keyword shape, its continuation-line variant, and the
  chained/semicolon/compound bindings that a first line-anchor cure got wrong
  all ship as S6c fixtures. S6d re-derives to 131 files:
  `test_native_live_fanout.py` left the counted set (the false positive the
  follow-up names), `test_lane_kill_parked_orcj9161.py` stays through one
  explicit ledger row, and the per-spawn breakdown comment re-derives
  alongside (113/7/6/2/0/2 counted + 1 ledger). The cue-evictor production census in
  `tests/test_cue_evictor_sole_fold_sy34232.py` trusts `git ls-files` only
  when git speaks FOR the tree (the listing holds wf.py at an empty
  show-prefix), so extracting the tree untracked inside another git repo
  falls back to rglob instead of scanning zero files; five fake-answer legs
  pin the rule. The nested-depth S13 leg moves its observed status from the
  PASS label (where it read "not a self-completion 'stopped'") to the
  failure detail (est-sy342.162 F1/F2/FU-3, note 4). The two YAML-dependent
  S4 legs skip with a printed reason when no YAML parser is importable, so
  the file is green without PyYAML and still checks YAML when a parser is
  present (est-mwm7b.17 item 3).

- Lane fix(kill): act_kill defers to a live runner only for the FAILED
  rollup, and only while no stop is pending — it omits act_stop's abort
  clause ON PURPOSE, because an abort-flagged run with a live lane has
  no other verb: the flag dooms the verdict but wf.py never kills a
  lane for it, so deferring there stranded the lane to its wall (a
  fan-out whose `items_from` resolves to `[]` with no else-arm dies
  `fanout_empty` and flags the run while siblings run). Keeping the
  clause was a regression against the released behavior; the leg now
  pins the #977 live-lane guarantee for abort-flagged runs (accepted,
  marker written). The remaining carve-out still answers a kill
  landing after run.stopped but before the runner exits with
  `already: stopped` instead of a kill marker that would last the
  whole run against a verdict the stop already closed
  (est-sy342.160 F4/H1). Test legs pin act_stop's preservation clauses
  (a present stop.request / abort.json keep answering `already:
  failed`), the node arm's full committed vocabulary (partial and
  skipped answer from the NODE on a live-runner run), and the SIGKILL
  contract at the kill call — record commit within 8 s on both the
  direct and steer doors, replacing the loose node-start bound
  (est-sy342.160 F1–F3).
  operations.md states the stop-outranks-failure rollup law: a stop
  accepted on a live run whose rollup reads failed closes the run
  `stopped`, and the dead node's record keeps its own `failed`
  (est-sy342.160 F5).

- fix(fan-resume): a crash-resume keeps every committed fan leg, however big its input was. A dynamic (`items_from`) fan replays a leg only when the run's dispatch-input capture binds that record to the bytes it was launched on — and that capture is size-bounded (16 KB per item slot, 64 KB per document) precisely so a fan over giant items cannot grow an unbounded artifact. The cap was load-bearing in the wrong direction: a leg whose value passed it had no claimable evidence, so its committed `done` receipt was treated as work still owed and re-launched on every resume, spending tokens and replacing real answers with new ones (field incident 20990101-000084-fixturexxx: a 9-item fan over captured frames re-launched items 3–8 after a restart; a leg on a 28 KB input had done the work, committed `done`, and re-spawned twice). Item commit now also stamps `idig`, a SHA-256 of the dispatched value: fixed width, never the payload, so the frozen-record law holds and the capture caps stay exactly as shipped. A resume accepts a digest match when no slot was captured under that leg's own key family, a slot that exists and disagrees still unbinds (the drift law: no stale digest overrules the artifact), and a row copied in from another run or node cannot inherit its sibling's lineage. Under the caps nothing changes: the slot is the first thing consulted, byte for byte. A racing wave now also carries a dynamic roster's `running` markers into the recovery exemption it already gave a static roster, so a replay-only quorum cutoff may cancel only a never-started leg, and an interleaved-width crash re-drives both half-finished legs while the completed receipts keep their session ids.

- The adopted-child death gate stopped outranking the core's own budget
  verdict: a declined or coerced answer printed under a `cap_exhausted`
  -Q turn report now commits `cap_exhausted` on the adopt face too, the
  class the rc-observable face has always answered (its budget rung sits
  before every harvest rung; the adopt decline rung sat above the budget
  rung, so the same bytes split — reviewer probes X1/X6, and X7 shows the
  identical split on the `schema` bucket). Untyped turn reports keep the
  decline rung exactly as before, and the harvest-partial return order
  documented in the v2.7 fold notes (964 item 5) is unchanged — after
  this, it is the ONLY surviving turn-budget face divergence. Test-only
  otherwise: the decline gate's `(not _dead or _asi)` conjunct gained its
  U5 pin (prose + real print + later untyped marker commits `failed
  unknown` on BOTH faces — mutant M1, which survived at 87/0 on the prior
  main, now reddens exactly the adopt leg), and the #972 fixer's
  containment mutants (NOCONTAIN, I2CFIX) were re-run at this head and
  redden exactly the two fence counter-pins, as claimed. No new timed
  test; tests/timing.json untouched (the focused file's row is named for
  the timing lane in the PR body).

- # 24 — the #967 cure's arms get pins; the churn-only and defensive guards get labels (est-sy342.156)
  No shipped behaviour change. The scheduler's deferred-hold re-entry gains
  `_deferred_holds.discard` on EVERY exit path from its hold park —
  behaviour-neutral hygiene that kills the stale-member class before any future
  re-pend route can be swallowed by it (the pick skips deferred ids, so a stale
  member would park a re-pended hold with no announce, no dwell re-seed and no
  operator wake). What lands is PROOF: legs V–Z and AA of
  `tests/test_sched_live_before_record_sy342_29.py` (111 checks) pin the pump
  argument on the re-entry hold park (D1), the all-settled restriction on
  `_relax` (D2), the `_selfserve` protection around the commit→pop gap (D3 —
  the review's LITERAL single-site mutant is LIVE on the bare plain-hold shape:
  with no second gate there is no pickable sibling to shield the arm, the
  window parks the hold WITH the pump and park_gate's dwell test dies on
  `if _hs >= ht` (ht None) — leg AA; the `_pick_gate` shield holds only where
  a sibling gate is pickable in the window, so leg X, whose graph carries that
  sibling wait gate, reddens on the full two-site removal), the degraded-dwell-face keep-pumping ruling
  (FU-8, red under the mutmiss reversal) and the re-pended hold's re-announce
  (FU-4). The `(not pump_mode or _parked_gates)` guard is labelled CHURN-ONLY
  deleting it changes no outcome (FU-6), the `_hht is None` disjunct is labelled
  DEFENSIVE and unreachable on a pump pass (FU-9 — the 967 fragment reworded to
  match), and legs T and U state their wall-clock bounds: one park-loop tick
  (≤2 s) of unwind service latency (FU-7) and leg U's declared 6 s window as the
  green-side contract on a starved runner (FU-12).

- `tests/test_pr_tag_audit.py` regains its final newline and now pins its own EOF:
  the leg reads the file's bytes, so the terminator the #980 squash dropped needs
  a gate to go missing again. `scripts/pr_tag_audit.py`'s module docstring and the
  committed GitHub-era snapshot's note state the two-forge provenance law the code
  actually runs: the GitHub path never answers from the snapshot, while a
  malformed file or an unusable entry still fails closed on both paths (exit 2,
  naming the entry) — the old wording said the path never consults it, which was
  never quite true. The reworded claim ships pinned: one six-conjunct law list is
  applied to both prose surfaces (G9b, G9c), and two legs run the GitHub-path
  fail-closed faces against the fake gh (H8, H9). (est-mwm7b.15)

- CI scripts: a malformed (CR/LF-bearing) forge token no longer leaks its bytes into CI logs. `pr_compliance.py`, `ci_plan.py` and `ledger_sweep.py` redact the Authorization header VALUE in every error path — the message names the header, never the secret — and `tests/test_auth_redact_mwm7b22.py` pins it with a mutation-verified newline-token test.

- Forge CI wording (est-mwm7b.26): the `ci.yml` header and the preflight provenance step name no longer claim "no cancel API", an 18-job pass, or "a doomed tree dies at 1" — run 37 showed a failed preflight still dispatches all 17 gated rows, and the runbook measures the full pass at 19 jobs. Empirical counts now live only in `.forgejo/README.md` ("Pass shape"); the pinned step name is now `Release ZIP provenance (cheap doomed-tree check)`. No trigger, guard, command, or gate changed.

- Replace elapsed-time assertions for door refusal and amber pause behavior with structural checks of the shared pause seam and door events.

- A fan-out lane no longer spawns already lied to: `_steer_bake` drained a
  budget cue only when the baking lane's own prior-generation claim said so, so a
  cue stamped to item 0 was re-baked into items 1..N, telling a fresh lane with
  its full budget that it had "5 turns left — persist now". The bake filter now
  reads the cue's own index; a foreign (node,index) cue drains exactly like a
  prior-spawn cue, and the steer.baked receipt counts it (est-orcj9.606).

- The persisted retry window can no longer over-grant respawns across a hard kill. A SIGKILL landing between a transient rung's respawn (already launched) and the next pre-sleep save left the window file one spawn below the run's own log proof, and the resumed boot — honoring the file as an unfilled grant — fulfilled the phantom grant AND re-granted: a fourth spawn against a cap of three. The runner now takes the max of the persisted count and the run's spawn-log floor at both consumers of the count (the boot-side lifetime-cap gate and the transient ladder's entry seed), heals the window file to the proven count so every later reader agrees, and carries the persisted ledger through a zero-rung demote so the record-vs-ledger law survives the floor seed. That floor is a WINDOW bound, not a lifetime one: the entry stamps `base` — the spawn number of the attempt whose death opened that ladder — carried unchanged across the window's later saves, and the proven count is the highest spawn number minus it. Spawn logs outlive a `redrive` (est-hls8y) while the redrive drops the grant ledger (P40), so a lifetime-wide floor bills a re-driven drive for its predecessor's spawns and refuses its first spawn; with the base every re-driven drive gets its full fresh ladder, and the window it opens stamps a base of its own. An entry written before this change carries no base and gets no floor — the pre-fix behavior. The pre-kill attempt budget is unchanged; the surviving cap now actually bounds lifetime spawns across restarts (est-sy342.122, #927 FU-B).

- The terminal-run settle (est-sy342.113) closes its follow-ups (est-sy342.124). The home walk now falls through on DEFINITE ABSENCE — a first home answering `store_absent` or `store_unopenable` no longer stops the pass before the runner's own home, so a prior attempt spawned under the other home can no longer survive to revive at the next boot (phases that ARE answers — a lock, ambiguous custody — still stop it). The exit-time terminal-state gate reads the run state with `telemetry=False`: a SIGTERM'd runner with open rows no longer pays for the clock ledger and the per-node telemetry fold before its first child signal, for a field (`status`) the fold provably does not feed. Test teeth: the exit-revive leg now seeds the field's zombie shape (idle row holding the queued notice), and the cancel-raises face is pinned at BOTH layers (the settle leg's internal record and the per-title belt). operations.md records that a SIGTERM during sibling drain after a node failed reads `failed` (terminal) and settles the siblings' current attempts. (est-sy342.124)

- Adopted-child disconnect settlement is now pinned on every face and corrected
  on two: an adoption with no node schema no longer commits a
  `viewer_disconnect` capture as `done` (the prose coercion laundered the death;
  the capture's trailing block now outranks the empty coercion verdict, the
  record keeps the class, and the gateway turn is dialled and settled like
  every other face — est-sy342.119 F2); `_launched_title` answers the empty
  title for a truthy non-string `skey` instead of raising TypeError. The
  launched-title join (PR #934's `_launched_title`) is pinned on the raw-record
  (on_exit) face — launched `#a1` at `spawn_no=2`, where a bare-`skey` mutant
  and a counter re-derivation both join the wrong row (N2d); the harvest-adopted
  face now seeds a LIVE row and asserts the `session.interrupt` dial itself, not
  just an already-terminal readback (N2); the strict-id refusal that keeps `#`
  out of a join base — the fact the last-`#a` split's totality rides — is pinned
  through the validator (FU-2).

- notices: the mid-turn digest settle is now CONDITIONED on the
  `transform_tool_result` registrant set at the boundary. A single-registrant
  install (the default) keeps origin/main's settle-at-return and the exactly-
  once presentation: returning the digest IS placement when no other registrant
  can be adopted. The re-offerable path exists only where another registrant IS
  present — core adopts the FIRST string any registrant returns, so a
  differently-ordered registrant can swallow ours while a settle at the return
  would already have recorded delivered:true. There, offers stay claimed with a
  `digest_offered` marker and the NEXT seam decides: a further tool boundary
  re-places and settles them, turn_start folds them into the turn's context,
  turn_end carries them on the coalesced fold wake (a POST placement cannot be
  outvoted), and a crashed offer requeues under the stale-claim net like any
  other claim. An unreadable registrant set fails toward settle-at-return. On a
  competing install a notice can now only be lost if the other registrant wins
  two consecutive boundaries.
  - notices: the spool writes only under a root the door's hooks scan. A run dir
  outside the runs root and the launch root (relocated or re-driven run, a
  `WF_RUNS_ROOT` change after launch) used to get entries beside its own dir
  that the door never digested; those now land under the first scanned root
  while the settle row still rides the run's own `run_dir`.
  - notices: the drain-join bound `wf._NOTICE_DRAIN_JOIN_TIMEOUT_S` adds the
  5 s render margin its comment always claimed (253.5 s -> 258.5 s), and the
  test leg pinning it now reads wake_native's DISCOVER/ADMIT ceilings,
  `WAKE_NATIVE_ATTEMPTS_DEFAULT` and `WAKE_NATIVE_RETRY_DELAYS` live instead
  of restating them as literals — widening any knob without widening the bound
  turns the leg RED. A companion pin holds `CLAIM_STALE_S` strictly above one
  bounded fold's worst-case wall (DISCOVER + ADMIT + FOLD_WAKE_TIMEOUT_S), and
  a platform-precedence leg pins that a non-empty hook platform outranks the
  runner's stamp at turn_end (an empty one falls back to it).
  (est-sy342.117 #1,2,3,5,6,7 — #893 FU3 bullet 2, FU2, FU8; the FU5
  stamper/drain narrowing and the changelog 900 s fix verified already shipped.)

- fix(state-db): deterministic sqlite errors are final at the first read; the fence docs itself
  One message-based classifier (`_sqlite_error_is_final`, the est-sy342.113
  `_store_unopenable` law: the DECIDER is the message, not the subclass) now
  serves every retry ladder that reads the seat's `state.db`. A deterministic
  error — no such table, no such column, absent or unreadable file,
  not-a-database — degrades to the SAME verdict the exhausted ladder produced,
  at the first read; only real lock contention ("database is locked" /
  "database is busy", the shape a hot journal raises too) keeps the full
  12 x 50 ms ladder. A schema-mismatched or unreadable authority cost 24
  sleeps per refused re-drive prefix (`_redrive_front_gate` then
  `_owner_turn_gate`), 12 more on the runner-exit dial, and a 0.2 s re-probe
  per unreadable home on every pinned spawn (the resume-strip fold); a live
  lock still pays the ladder verbatim — a momentary lock is NOT the absence
  of the authority. The inner old-schema `no such column` fallback runs
  BEFORE the classifier and is pinned untouched. The `_turn_dial` stamp of
  the endpoint-absent proof onto `meta["_wake_native_endpoint"]` was a dead
  write (one write, zero reads repo-wide) and is deleted; the F7 kill mirror
  stays. #944's review first filed .120#5 as "premise wrong — mirror never
  consumed"; the LABEL is retracted (est-sy342.129 FU-1): source hold
  7560026941 F7 meant "consume the entry on read, or key it by attempt title",
  which the mirror never did — a stale label, not "never read". The mirror IS
  consumed exactly where it lands (proof `ended_at_kill`) and lacked only a
  dedicated pin, shipped here (S7 + row K5); the decision is unchanged: KEPT
  as-is.
  `references/operations.md` states the redrive-fence law at its runbook
  home: the fence on a re-driven node's FIRST spawn (`redrive_front_gate`)
  opens the seat's
  `state.db` only when run-local evidence proves a prior attempt: the
  committed node/item record, the redrive-history archive, a second
  `node.started` row (solo) or any `item.started` row (fan item). An
  events.jsonl read error other than a missing file counts as evidence,
  which fails closed. Without that evidence the spawn proceeds UNGATED,
  even beside an open billing row on the node's session family; that gap
  arises only when events.jsonl or nodes/ is lost or truncated. With that
  evidence, an unreadable state.db refuses fail-closed as `precondition` /
  `evidence_unreadable`, and a readable open row takes the owner-turn gate
  (`owner_turn_live` while it bills). Pinned by
  `tests/test_state_db_final_errors_sy342120.py`
  (S1-S9), including the carrier-over-readable-row `owner_turn_live` leg
  #931 FU-4 named as missing. est-sy342.119 item 1, est-sy342.120 items 1/3/4
  (+ item 5/7 dispositions: mirror kept, dead write deleted).

- The nesting-depth knob's follow-ups (est-sy342.118, on issue #447 / PR #916). The RUNNER now sheds an inherited HERMES_SESSION_ID: the runner is not an agent, and a non-agent child (a machine gate's until_argv probe, an on_exit or helper command) that carried the gateway's last-bound id joined an unrelated session in the depth gate, proved itself NOT a child, and slipped a past-cap level in. `wf.py run` pops the name at boot, the door's runner-spawn env drops it, and the park-gate probe env strips it at the seam; agent children rebind their own id as before and the door's trust order is unchanged. A depth-ONLY `WF_RUN_DEPTH` pin (no `WF_RUN_ID`, no run-dir record) is now IGNORED — a number that cannot name its run proves no child and buys top-level depth, not nesting credit. The invalid-knob `WORKFLOW_KNOB_WARN` line prints ONCE per process (every status read re-entered the reader and re-warned; the per-read truth is the `ignored` datum in the knobs block, which is unchanged). Door-launching focused tests now scrub the caller's nesting identity so they measure a fresh top-level family wherever they run — inside a workflow child's shell they had reddened via the fail-closed `caller-run-record-unreadable` path.

- Spawn spacing charges one slot per dispatched item, not two: the dispatch gate's
  parked admission now runs the no-reserve arm of the gate point, so it keeps every
  door law (create hold, red/amber parks, probe spacing, typed refusals) but books no
  titled-create slot and prints no `door.spacing` receipt for a spawn that happens
  later, in the dispatched runner, as the one real booking. A parked dispatch no
  longer pays up to the interval for a spawn the gate never made, and the pool stamp
  no longer advances twice per item.
  The spacing legs state their claim in the door's recorded numbers — the reservation
  instant in the seats-dir stamp, the `door.spacing`/`door.park` receipts — instead of
  the caller's return instants, so harness scheduling can no longer redden a correct
  interval; `WORKFLOW_SPAWN_SPACING_S` is pinned off in the two test files whose shape
  the ambient value could decide; the sched_29 scheduler-frame anchor stops the file on
  a rename instead of reporting it and hanging the lane; and the timing manifest carries
  measured weights for the scheduler, viewer-disconnect and resume-override cases.

- The run.done skip ledger has no partial bypass anymore. A RunBudget-capped
  close that ends with an unpaid skip debt (a pruned arm under a green
  consumer, neither `alternate_validation` nor `skip_ok`) no longer buys grace
  by exhausting the token budget: the partial close refuses, a
  `run.blocked` line of class `skip_unvalidated` carries the rows AND the cap
  facts verbatim (`exhausted_nodes`/`never_launched`) with no `run.partial`
  line behind it, and the run closes FAILED exactly like the done-close arm
  the #927 law shipped. A paid debt keeps the grace, and the `run.partial`
  line now carries the rows and the true total like `run.done` does. The read
  model shows the ledger on every partial read and cold-reads retained
  pre-law graceful partials — and debt-refused capped closes — as FAILED,
  the same direction the ledger already flips retained `done` runs.
  `skip_ledger_census.py --graph` now also reports rework-reachable
  when-guards as AT_RISK: a guard whose arm cascade-dies on the first pass
  but whose re-entry a `rework` loop below it re-enters owes the debt on the
  re-pass, where the runtime law closes FAILED. Two new engine-driven test
  files (`test_skip_ledger_examples_light_sy342_123.py`,
  `test_skip_ledger_examples_heavy_sy342_123.py`) drive every shipped example
  on every arm and mutate each appearing arm to a wrong cross-name, so a
  wrong `alternate_validation` on any of them goes red — not just submit-pr's
  happy path. `references/operations.md` documents the cold-read
  `done`->`failed` flip of retained runs, and the fan-items-derived test
  keeps its fake sessions in a per-run temp scratch instead of `tests/home42/`
  inside the tree (est-sy342.123 FU-A, F1, FU2, F2, F4).

- Child agents now run their turns out of process when the core CLI offers it. Spawn prep appends `--managed` to the child argv when, and only when, the configured `hermes_bin` advertises the option — measured once per runner process by a bounded `chat --help` probe and cached, so a spawn never re-pays the probe and a CLI without the option (which would refuse the flag at argparse) is never handed it. Any probe death — timeout, non-zero exit, missing token — means NO flag: the spawn fails open to the in-process argv and the probe can never refuse a child. `WORKFLOW_CHILD_MANAGED=0` turns the feature off outright without probing; unset or any other value leaves it automatic. The verdict is stamped `managed: true|false` on the spawn record (marker, finalize, and the committed record), so forensics can tell which execution a spawn asked for. A live `workflow steer` to a managed child is refused by the gateway (`unsupported_control`); the refusal is a delivery miss, so the line queues to the run's inbox and bakes into the node's next spawn instead of joining the running turn. Perf ladder M1 on gateway layer e: owner control latency p50 42-75 ms with up to 24 managed children against 431 ms-3.7 s in process, zero create failures (est-sy342.127).

- Test law tightened twice, no shipped behaviour moves: the wake-admission suite now pins the
  snapshot-only `session.resume` params over EVERY dialed resume call (every site, every
  scenario), not just the first client's `calls[0]`, so a second resume site in
  `wake_native._admit` cannot dodge it (est-sy342.115 item 2, PR #935 verdict follow-up); and
  the budget-cue fold's sole-evictor precondition — the poller fold is the only code allowed to
  remove `_CUE_FETCHERS` keys, and it must keep popping the published snapshot with them — is
  gated structurally by an AST scan of `wf.py` instead of resting on a docstring sentence
  (est-sy342.32, PR #810 followup 1). Hygiene: the inert `changelog.d/bd-2026-11-13-aryh.fixed`
  (a #750 leftover the fragment assembler never read — it globs `*.md`) is deleted.

- The adopted-child face of the viewer-disconnect line finished its typing law:
  on the adopt face, where rc is unobservable, the disconnect class may only
  come from core's REAL death print. The F2 done-demotion now requires an
  `Error: ` line (`err_i >= 0`, reusing the trailing-block rules) and the typed
  clause OUTSIDE the node's last fenced block, so a SUCCESS capture that merely
  quotes the disconnect sentence — as the reply's closing line, or inside its
  own fenced answer — keeps its `done` verdict instead of committing terminal
  `viewer_disconnect` and cancelling its own completed turn (the #942 review's
  S5/S6; FU-A). A capture that really prints the death keeps the class AND dials
  the settlement on EVERY adopted return that reaches a death: the
  harvest-partial returns — fenced and fresh-workdir twins — commit
  `partial viewer_disconnect` with the launched-title settlement leg, mirroring
  run_child's harvest face, where they used to commit `partial unknown` with no
  dial and the live turn stayed undialled behind the harvest (S2/S3; FU-B). A
  schema'd node whose adopted capture is a prose death transcript now types the
  death before the `{result: prose}` coercion: `viewer_disconnect` with the
  settlement, not `failed error_class: schema` — the schema'd twin of F2's
  no-schema laundering, in the shape most seen in the field (S4; FU-C). The
  launched-title join/stamp block moves verbatim into a shared
  `_stamp_adopt_settlement`; the adopted-death face is byte-identical, and
  declined-fence `answer_schema_invalid` typing is untouched. Six legs on
  `tests/test_viewer_disconnect_orcj9129.py` port the review's probe shapes;
  each shipped claim goes red under its reversal mutant (est-sy342.126 FU-A,
  FU-B, FU-C, FU-D).

- The settle-lane follow-ups from the #941 review (est-sy342.125) land. A runner exit with several unconfirmed rows now pays the readback wait ONCE for the pass: the settle pass computes one deadline and every row's socket-fallback wait is capped by it (the first row gets the window, late rows the remainder; every row is still dialled once), so the exit path no longer costs `_GATEWAY_SETTLE_WAIT_S` per row. The `session.settle` row gains `phases`: every home the walk tried is recorded in order, not only the final answer — a fall-through no longer erases the first home's absence fact, which is the evidence the two-base walk exists to produce. The unproven `SQLITE_READONLY_DBMOVED` citation is captured and corrected: the crash shape that really reaches the settle read is `OperationalError("attempt to write a readonly database")` (extended code 776, SQLITE_READONLY_ROLLBACK — the DBMOVED code 1032 is producible, by a long-lived rw connection that writes after its db file has been unlinked, but NOT on the settle's read path, which opens a fresh `mode=ro` connection per read and only SELECTs; the classification holds either way, because 776 and 1032 carry the identical message), it is NOT a named permanent absence, and the walk keeps its bounded retry ladder on it; the classification, the lock width of the walk (a locked first home is an answer and stops it), and the spawn-seam settle's before-Popen ordering are each pinned by tests — the last one behaviourally: the ORDER is read at the `Popen` seam itself (the prior row is already ended when `subprocess.Popen` is entered — an AFTERPOPEN move reddens exactly that check), while the child's own marker records separately that the settle ran and found the row ended before the child read it, which cannot order the settle against the spawn (measured: moving the call after `Popen` kept the marker green 5/5). (est-sy342.125; wording corrected by est-sy342.138 after the #951 MERGE review)

- The re-drive refusal is now a verdict that cannot be untyped by lost
  evidence: when a refused re-drive's `node.retry_refused` append itself
  raises (events.jsonl is a directory or unreadable), `_redrive_front_gate`
  still returns the typed `precondition` / `evidence_unreadable` record —
  the record is the verdict, the event is only evidence (legs S10/S11; the
  r2 review probe's C5a/C5b now report the typed refusal instead of an
  untyped `IsADirectoryError`/`PermissionError` escape). The pinned-spawn
  resume-strip fold classifies failure from its OWN read:
  `_titled_session_row_read` hands the read's exception to
  `_sqlite_error_is_final` and the second-connect proxy query
  (`select 1 from sessions limit 0`) is gone — it was blind to the shape
  the fold hits, so a `sessions` table without a `title` column passed the
  proxy and paid the 0.2 s re-probe on every pinned spawn (leg S6c: one
  sleep at the old tree, zero here; the tri-state
  probe contract (`_titled_session_row_read`, later stripped of its dead
  one-call wrapper by est-sy342.140 FU-3) and the fail-closed fold verdicts
  are unchanged). The two state.db ladder comments that claimed a ro
  reader over a writer's hot journal "raises INSTANTLY" (and
  lock-shaped) now state the measured law: a ro reader over a HOT rollback journal (header magic present) raises
  `attempt to write a readonly database` — SQLITE_READONLY_ROLLBACK,
  errorcode 776 — deterministic and
  final at the first read (the documented case the rescode exists for),
  while a journal whose
  header was never synced is not hot and reads normally (S12a/S12b pin the
  message and the zero-sleep ladder, S12c the real hot-journal fixture,
  S13 the comment law itself). `changelog.d/944.md` carries the
  dictated fence-law paragraph verbatim again — the `(`redrive_front_gate`)`
  name restored — and records the .120#5 label retraction (stale label,
  decision unchanged: mirror KEPT). A new docs pin
  (`tests/test_fence_law_docs_pin_sy342129.py`) pins all seven fence-law
  clauses in `references/operations.md` and refuses the retired reversed
  claim, so a later edit cannot reverse the line with the behaviour tests
  green. est-sy342.129 items 1-6 (carries of #944's MERGE 7573116717 and
  HOLD 7571768916).

- The spawn-spacing and dispatch-gate checks that flaked under runner load are
  re-based onto recorded numbers instead of arrival instants, so a correct
  interval can no longer read red on a busy machine. The knob-retiming check now
  future-seeds the seats-dir stamp and reads both lattice steps off that seeded
  base, so the paid `door.spacing` receipt it demands is a certainty rather than
  a second call's timely arrival; the no-reserve dispatch-gate check bounds its
  `waited_s` at < 0.5 instead of exact equality, since a 5 ms scheduler slice
  reads 0.01 while nothing was charged. A new check pins the cross-process wake
  itself (six starts spanning at least four intervals), covering the mutant that
  books the lattice and skips the park — the case where only the in-process
  same-pass-reservation half of that law had teeth before. The create-hold
  check's failure detail now leads with its lattice number, the
  conjunct-distinguishing figure the old parks list truncated away.
  `tests/timing.json` gains rows for the spacing and state-db checks and corrects
  the viewer and resume-override rows from measured runs, inside the ceil(wall*3)
  law the stale 61 s row had violated.

- The #945 depth follow-ups (est-sy342.133 FU-1/FU-2/FU-3/FU-5). The nesting-depth paragraph of references/operations.md now states that a depth-only `WF_RUN_DEPTH` pin (no `WF_RUN_ID`, no run-dir record) is IGNORED — a number that cannot name its run proves no child; the law previously lived only in the `__init__.py` comment and a changelog fragment. `gate_owner_routing` deleted its dead `HERMES_SESSION_ID` conflict leg: the only production caller is `park_gate`, which runs in the runner, and the runner's boot pops that name first, so the leg could never fire there; the ambient `HERMES_SESSION_ID` is simply not a conflict voter (the routing-pin legs for an ancestor-runner's inherited `HERMES_WF_OWNER`/`HERMES_WF_DISPATCHED_BY` are unchanged and still warn once). The invalid-knob `WORKFLOW_KNOB_WARN` once-flag moved from a `wfcommon` module global to an attribute on the shared `sys` module, so the line prints once per PROCESS even when the door's private `_hermes_workflows_wfcommon` copy and a direct `import wfcommon` are both loaded (`_reset_depth_warn()` is the re-arm). The 11-line caller-identity scrub six door-launching test files copied is now one shared helper, `tests/wf_caller_scrub.py`, called by each file at its top; `test_shelf_isolation_71` gained an S6 audit that flags a door-launching test file skipping the helper (helper, `# caller-scrub:` marker, or a frozen legacy ledger entry that may only shrink), so the next new file's exposure is a red check, not a poison census.

- Two-forge provenance for the doc-tag audit (est-mwm7b.9). The trunk moved to the estate forge on 2026-12-08 and the PR counter restarted at #1, so `(open PR #NN)` tags minted on GitHub answered HTTP 404 there and the audit failed the whole run closed on the closed/does-not-exist conflation. `scripts/pr_tag_audit.py` now resolves each tag against the forge that minted it: GitHub-era tags read a committed snapshot, `scripts/pr_tag_inventory.json` (GitHub state read at commit time by `gh pr view`; `mergeable` pinned, so a MERGED entry fails as an honest stale tag and a snapshot that cannot be parsed fails every tag closed — no GitHub credential needed in forge CI, no new secret), while forge-era tags keep the live forge read and a 404 from it names the remedy instead of asserting closure. An unresolvable tag still fails closed and names the tag. `--retire` is the one-command shrink: offline, it drops snapshot entries whose tags the docs no longer carry, names each drop, and refuses to clobber a snapshot it could not parse. The shipped snapshot starts empty — both trunks carry zero GitHub-era tags after the v2.5.1 cleanup — and the re-pin one-liner is documented in the audit's own header.

- A node revived by the ratelimit park no longer spends its transient retry budget on
  that park's re-spawns: the window entry is re-based at the hand-back, so a later boot
  counts only the respawns the transient ladder actually granted. A node at the default
  cap of 2 that ratelimit-parked and then died once keeps its remaining rung — it is
  resumed and retried instead of being refused `lifetime_cap_spent`; at a cap of 1 the
  single grant was truly spent and the boot still refuses, but the refusal sentence now
  names the grant it actually made. An unreadable `attempts` field in a run's
  `retry-window.json` no longer buys a terminal `transport_exhausted` under
  `retry.transient: 0`: an unknown count bills zero re-spawns and falls through to the
  clock and the fallback ladder, while a readable count (including a legitimate 0) still
  spends a zero cap. Window entries written before the anchor existed stay floorless on
  both faces (no refusal at the gate, no guarantee of the remaining rungs at the ladder).
  The anchor a window carries across every boot is the one its first stamp wrote — the
  legs pinning that carry (and the cap+1 spawn bound it protects across the kill sites
  that could double-count it) are new proof over behaviour main already had.

- The read model's `budget_exhausted` verdict arm now computes the skip ledger
  itself instead of reusing the list the `run.partial` event branch fills. That
  branch only runs when `run.partial` is the LAST event in the log, so a capped
  close trailed by any later event (the runner logs `run.resumed` when a closed
  run gets re-driven) reached the arm over an empty list: an unpaid skip debt lost
  its flip and the run cold-read as a graceful `partial` with no ledger on the
  view at all. The arm now prices the debt from the committed records, as the
  `blocked by skip_unvalidated` arm already did, so every capped run answers
  `failed` WITH the rows whenever a pruned arm under a green consumer owes
  `alternate_validation`/`skip_ok`.
  Also coverage, from #947's merge review: the census's "rework loop ABOVE the
  guard" face, the `run.partial` event branch as a flip on its own (a run with no
  `runner_exit.json`), union coverage of the two example-driven test halves (a new
  declared example cannot go undriven), trailing newlines on the skip-ledger test
  files, and `test_fan_items_derived_42.py` removing its own `wf-fan42-*` scratch
  directory instead of leaving it in the temp root.

- A gate.held notice now carries the hold's own entry timestamp (`gate_held_at`,
  ISO UTC, from the run's park marker else its last notified hold row), and a
  gate.held that rides the mid-turn notice spool is re-checked where it is
  folded: a hold with an answer record is delivered marked `superseded_at_<iso>`,
  a terminal run marked `run_terminal_at_<iso>`, a live or unprovable hold keeps
  its live wording (fail open). The `transform_tool_result` digest re-offer now
  keys on registrant ORDER (a callback registered after ours can never swallow
  ours, so it no longer presents twice on that shape). The notice drain's join
  has a live probe across an in-flight spool fold, and the drain-ladder budget
  ruling is recorded at its constant. (est-sy342.11, est-sy342.132)

- The CI shard-weighting manifest `tests/timing.json` is regenerated by its own
  generator from one cited hosted run of a current `main` commit, so every row
  equals that run's measurement. The 17 test files that landed after the last
  refresh stop being charged the file median and carry their own weights; the two
  rows that had drifted outside the generator's `ceil(wall*3)` timeout law are back
  inside it; 431 rows rise against the citation (39 fall, 111 hold), so the summed
  weights rose 724 s. That figure is the rise, not the under-charge: 583.2 s of it
  is the 581 shared rows catching up, and the 17 new files entered at full weight
  where the split had charged each of them the 0.7 s file median (11.9 s in all) —
  the outdated file under-charged the tree by about 712 s. A CI pass now
  plans its eight lanes on one run's measured case-time instead of mixed-vintage
  numbers a loaded lane had already made untrue. The release note for the
  spawn-spacing rework describes its checks by what they pin instead of naming
  internal test leg ids.

- Follow-ups from #952's reviews (est-sy342.140). The front gate's PASS
  path now carries the same never-raises law as its refusal path: a fence
  that passed proceeds even when the `redrive_gated` evidence append
  raises (directory / chmod-000 events.jsonl no longer escapes as an
  untyped exception). The dead one-call wrapper
  `_titled_session_row_exists` is deleted (zero production callers;
  `_titled_session_row_read` is the live helper and the tests take [0]).
  Test-robustness: the S13 comment-law pin refuses the
  build-universality overclaims and survives comment wraps, a missing
  slice anchor is a FAIL row instead of a traceback that hides the
  remaining legs, the S12c real-fixture writer is reaped on every exit
  path with its wall reported rather than bet on, and the refusal-path
  guard's stated reason is pinned by a ValueError append (S14). Stale
  "RED at origin/main" labels name the base they were red on.

- Three follow-ups from the #948 merge review, all on the managed/label child path.
  The s20 fail-closed twin at the spawn seam read `meta["_dt_capable"]`, a key nothing
  has written since the capability answer moved into the runner's ONE shared help
  probe, so the guard was dead and the display-title fail-closed law rode only the
  plan site above it; it now reads the same shared probe result (`is False`, so an
  undecidable measurement still dies typed at the plan site rather than becoming a
  refusal here), which also keeps the argv-planning contract ("plan from the cached
  probe result, never re-probe") true at the twin. Pinned by
  `tests/test_dt_twin_guard_sy342_139.py`: a `--display-title` token arriving through
  a route the plan site does not own (a `model:` pin whose value is that literal)
  dies typed with an empty argv log and exactly one `chat --help`, while the capable
  face and an unlabelled node carrying the same literal are not over-refused. The
  ONE-probe-per-runner law got its pin on the display-title face too: legs G2/H2 of
  `tests/test_child_managed_sy342_127.py` replay the three-parallel-root and
  three-item fan-out shapes with a label set and a held-open probe, which is where
  the helper's own `_CLI_HELP_LOCK` shows (under a mutant that nulls only that lock,
  the managed-decision legs stay 1/1 because that decision owns a lock of its own,
  while the labelled shapes read 3/3); no production line moved. And a lane kill of a
  managed child now ends the managed TURN, not only the tree: `_lane_kill_endtree`
  reaches the runner's own descendants, but a managed worker is a child of the
  GATEWAY, so the kill site dials the canonical #874 cancel for the node's admitted
  session the way every other kill site already does (attributed by the dead
  attempt's own spawn record, bounded by `owner_turn_cancel_s`, verdict logged as
  `node.turn_cancel why=lane_kill` and carried on the killed record). A dial that did
  not prove settlement is typed `turn_draining` — the sessions it named, the verb's
  reason, and the viewer pid the runner did own — and only a face whose report named
  an unsettled session says the turn is still draining; a face with no session report
  claims the turn NOT PROVEN ENDED instead (naming the missing receipt, or a proven
  absent gateway endpoint with no staleness proof), so no face implies a live drain
  it did not prove; with no `state.db` there is no canonical authority, so the
  record keeps its exact pre-fix bytes. Whether the
  gateway ends the worker and its in-flight tool inside the kill contract is core's
  decision (an interrupt lands at a message seam, and the cancel receipt reports a
  generation rather than a pid), so that half ships as an XFAIL leg, not as silence:
  the leg fails today; the marker documents the core gap rather than tracking
  core — the test fakes the gateway, so no core landing flips the leg by itself,
  and removing the marker is a re-measure against a live gateway when core
  changes, not a green run here. (est-sy342.139)

- # Engine: a runner KILLED while parked no longer bills the park's respawn to the retry window (est-sy342.143, #957 review FU-A)
  - `_transient_retry`'s transient ladder re-bases the persisted retry window's
  spawn-floor `base` when `_ratelimit_park` hands back (PR #957), so a respawn
  the PARK made stops counting against the node's transient cap. The hand-back
  runs only when the park RETURNS: a runner SIGKILLed while the parked
  respawn's child is still alive leaves the billable spawn stranded as
  proven-but-unbooked ({attempts:1, base:0} beside logs `a0..a2`), and the
  next boot's heal floors the window to two spent grants — refusing
  `lifetime_cap_spent` for a rung the ladder never consumed, where a runner
  that survived the park would have resumed on the remaining rung.
  - `_ratelimit_park` now stamps the park high-water BEFORE each of its own
  respawns opens its log (the same raise-only re-base, `imminent=1`), so a kill
  that lands after the log opened leaves the entry the return face would have
  written. The stamp is idempotent with the hand-back re-base and a no-op when
  no window is live. The #963 re-review narrowed it onto the under-grant side
  in two ways: the raise is computed against the HEALED grant count, so a spawn
  the ledger has not booked yet — the lost increment — stays a filled grant
  instead of being re-based into park currency (which bought the resumed boot a
  second transient rung, past the cap+1 bound), and it rides `park_pending`,
  binding only once the spawn it pre-billed has a log, so a kill between the
  stamp and the log open reverts the raise rather than manufacturing a rung.
  A marker whose durable revert loses to a disk fault, or that survives a
  generation boundary where the P40 zeroing leaves it behind, is bounded at
  one marker per entry: every reader returns early on the closed
  (`attempts <= 0`) ledger and the next ladder-open window save rebuilds the
  entry without it, but on a live ledger the boot's first spawn takes the
  pre-billed number and re-earns the raise, and that save then drops the
  marker while keeping the raised base — so a lost revert UNDER-BILLS at
  most one spawn (the over-grant side, at most one rung on a later boot).
  The fault needs an ENOSPC/EROFS/EACCES on the boot gate's write, which
  crashed the boot before #978, so the fail-open stays right. A parked run
  that later answers still clears the window, and outside that fault face
  the error direction stays under-grant.
  - The refusal text that over-bills now names the count honestly on both faces
  (cap 1 still refuses — the one grant was truly spent — but as
  `1 persisted re-spawn grant(s)`, not 2).

- The adopted-child death gate finished the exactness law the #950 review
  opened. On the adopt face, where rc is unobservable, a demotion may only fire
  on core's REAL death print — and the print now counts for EVERY class the
  trailing block types, not just `viewer_disconnect`: the NOT_SENT words commit
  `not_sent` (a valid workdir `answer.json` twin rides `partial not_sent`) and
  the core's resume-policy refusal commits `route_inexpressible`, neither owing
  a dial, exactly like the rc!=0 face (item 4). A schema-declined fenced answer
  over a real disconnect print falls through to the death path instead of
  committing `answer_schema_invalid` with no settlement: the same capture now
  lands the same class on both faces (item 3, path-invariance est-2ek.1.541 R8).
  The gate requires the typed line to BE the `Error: ` print, so an unrelated
  banner followed by a reply QUOTING the disconnect sentence keeps its `done`
  and its un-cancelled turn (item 1); and the fence rule locates paired blocks
  by opener/closer instead of toggling parity from the capture start, so a stray
  fence line can no longer flip parity and hide the real print that follows it,
  while a print inside a paired block stays the answer (item 2). Pairing has one
  edge the review's hold probe i2c names, and the claim is narrowed to it: a
  stray opener that acquires a closer further down still brackets a print inside
  a paired block, so the rc-unobservable face keeps its `done` where the rc face
  commits the death (the print is inside the answer's fence region, which is the
  same law item 2 protects). That residual ships pinned on both faces (`i2chide`
  legs, est-sy342.148 item 3), not cured: the pairing rule that would dissolve it
  is the rule that keeps a quoted log quoted. The review's item 5 is the harvest
  returns' class ORDER, not the workdir twin: where a machine-readable turn-budget
  verdict co-occurs with a real death print, the print names the record on both
  harvest-partial returns (a budget verdict may not launder a live turn — the
  stamp and the dial ride the class), while run_child's rc!=0 harvest arm keeps the
  REVERSE order there and outranks even the workdir twin one rung earlier. Both
  orders ship pinned by forced-`_typed_error_class` legs (`i5a`/`i5b`/`i5c` with
  their rc-face twins, est-sy342.148 item 1), not changed; the ordering is the one
  item 4 widened to `not_sent`/`route_inexpressible`. The workdir-twin shape is
  #950's own FU-B rung and ships as a regression pin (`s5wd`), green at fresh
  origin/main, not a change. No new timed test; no timing.json row.

- The terminal settle pass anchors its shared readback window at the FIRST dial
  now, not at the walk's entry, so the first superseded row is waited its full
  `_GATEWAY_SETTLE_WAIT_S` while the pass still pays that bound exactly once; both
  deadline shapes — an absolute caller-side float and the one-slot list the pass
  now carries — take the same floor against the row's own cap, and the new legs of
  `tests/test_terminal_session_settle_sy342113.py` hold that floor in place (the
  #951 hold measured a 1.2 s canonical cancel leaving the first row 0.8 s of a
  2.0 s window under the old anchor). The terminal-exit gate no longer spawns a
  lock-probe child to learn that this very process holds `runner.lock`: when the
  runner's own lock descriptor is open and its dev/ino match this run's
  `runner.lock`, it records the busy-family answer directly, and every other shape
  — unheld, released after a self-heal, a renamed path — still rides the real
  probe, so the `crashed:` -> `failed` flip is never fed a guessed word (one probe
  is ~49 ms of interpreter start on this seat and sat on every terminal close that
  owed a settle). The #951 note's wording is corrected to what the tests actually
  read: the spawn-seam ORDER is observed at the `Popen` seam, and the child's own
  marker records the settle's outcome, which cannot order the settle against the
  spawn. (est-sy342.138; est-sy342.125 item 5)

- The suite's guards over the workbench's own invariants get the teeth their review asked
  for. The sole-evictor audit no longer reads one file in one spelling: it walks every
  non-test module, treats `del`, `__delitem__`, `dict.pop`/`dict.clear` and a module-scope
  rebind as evictions alongside the call syntax it already knew, allows exactly one evictor
  for the whole surface, and confines the published-removal check to the fold loop's own
  body. The shelf-isolation launch audit covers three routes instead of one — in-process
  door verbs, `subprocess` argvs including `dispatch` under every env-inheriting spelling,
  and launches pulled in through a shared test harness — each with a recorded cap that may
  only shrink, so an adopted scrub or a new offender through a harness now reddens the
  audit that governs it rather than hiding. The depth-knob file gives the shared caller
  scrub something to do on its own: seeded with a session row an ambient id can name, a
  session-id-only poison is shown reaching the door and one helper call shown removing it,
  and the documented depth-only rule is pinned against the shipped operations text so
  editing the law out reddens a test. Six suite files that made scratch with `mkdtemp` and
  left it behind now remove their own scratch and check that they did, and the two example
  halves describe themselves correctly. A settle-path leg stops binding its control socket
  under the job's temp dir, where a deep scratch path can push the name past the `AF_UNIX`
  limit, and binds it under a short directory the leg owns instead. The spaced-gate file's
  S5b leg now fails and lets every later leg run when its second call's thread outlives
  the join, instead of raising past the check and costing S5c through S7.

- The deferred-hold vs machine-gate race (est-sy342.77, reopened after #933's
  pass-head service met a second hosted interleaving — main run 48499512346):
  `_drive` commits a lane's done record inside `run_agent_node` and pops its
  live-id only when that call returns, so a scheduler pass head landing in that
  commit→pop gap read the record settled while the ledger still said live. The
  pass-head re-entry demanded a fully quiescent ledger, skipped, and the pick
  parked the machine gate — and no pump pass serves a deferred hold — so the gate
  died at its deadline before the hold's dwell could auto-release it
  (`gate.parked < gate.wait_timeout < gate.auto_released < node.started
  publish`, run FAILED). A self-serve hold (`hold_timeout` + `default_option`)
  now leads the pick whenever every ledger-live lane reads settled at the pass
  head — those lanes are retiring, so the park binds nothing — and it parks WITH
  THE PUMP, so reap and newly-ready spawns keep flowing while its own dwell
  lands. A plain hold's sibling law is unchanged (oaro ruling 3). The same race
  survives one interleaving later: when a sibling is still live at that pass head
  the hold cannot be served yet, so the machine gate parks WITH THE PUMP, the
  sibling retires inside that park, and the only passes left refuse to serve the
  hold — the gate then waits to death on a publish that waits on the hold. A pump
  pass that finds the hold servable WITHOUT PARKING now hands the park back
  (`serve_hold`), the outer pass serves the hold in the same pass, and the gate
  re-parks on its FIRST-park clock, so the unwind costs elapsed time, never a
  fresh deadline (est-sy342.31's no-service-from-pump law is intact: the pump
  asks, the outer pass serves). Servable-without-parking is checked against the
  hold's own face before unwinding: the handback is returned only when a valid
  answer already exists, the `hold_timeout` is absent — a defensive type-guard,
  not a live case (FU-9 of HOLD 7583887816: on a pump pass `_pick_gate` counts
  the parked wait gate, so the arm only opens for a `_selfserve` hold, whose
  `hold_timeout` is truthy by construction; the disjunct is a TypeError guard
  against a future relaxation of that conjunct) — or the dwell has landed
  by park_gate's arithmetic (`int(now - since) >= hold_timeout`, read from the
  announce-seeded held marker). An unwinding park whose dwell is still running
  would hand the outer pass a SYNCHRONOUS hold park, and any machine gate that
  does not depend on the hold would lose its polls for the rest of the dwell
  while its anchored deadline keeps running — so while the dwell runs, or while
  the marker is missing or unreadable (park_gate re-clocks a since-less face as
  a fresh hold, whose whole dwell is that synchronous park), the pump keeps
  polling instead and the hold is served when the pumping park itself unwinds.
  Pinned by legs S–Z and AA of `tests/test_sched_live_before_record_sy342_29.py`
  (111 checks), which hold the windows open with event waits only: red at
  origin/main reproducing the hosted FAIL order verbatim, leg U red at the
  first B1 head (an independent parked gate timing out where main releases it
  by check), green at the fix, and reverting only the engine hunk reddens them
  again. Legs V–Z and AA (est-sy342.156) pin the arms this changelog leaves
  unguarded: the pump on the re-entry hold park (V), the all-settled
  restriction (W), the plain-hold exclusion (X, and AA — the bare no-sibling
  face, red under the review's literal single-site D3: without a pickable
  sibling gate the `_pick_gate is None` conjunct does not shield the arm), the
  degraded-face keep-pumping rule (Y, reversing
  the mutmiss mutant), and the deferred-id death on re-pend (Z, FU-4). The
  `(not pump_mode or _parked_gates)` guard is labelled CHURN-ONLY, not
  load-bearing (FU-6: deleting it changes no outcome).

- Three truth-and-consistency follow-ups from the #962 review, all at the
  lane-kill site. The shipped #962 text promised the K4 XFAIL leg would go red
  the instant core made it pass; the leg fakes the gateway in-process, so no
  core landing can flip it — the fragment and the leg's docstring now say the
  marker DOCUMENTS the core gap and is re-measured against a live gateway when
  core changes, pinned by leg K6 of `tests/test_lane_kill_managed_turn_sy342_139.py`
  (post-fold it reads the folded #962 entry alone, never the whole CHANGELOG,
  so no other entry can trip or satisfy the pin, and an unlocatable folded
  entry fails the leg rather than passing vacuously). An unproven dial under a
  PROVEN-ABSENT gateway (the cancel report's `endpoint: False` / `no_endpoint`
  shape) claimed
  "gateway turn still draining" exactly like a live turn; the killed record now
  stamps `turn_draining.endpoint_absent` and the error text claims the end NOT
  PROVEN (the open row may be a fossil the dead CLI left) — the same distinction
  the re-drive gate's F4 draws, pinned by leg K7. And the lane-kill site wraps its
  `_end_lane_turns` call in the same bare guard the wall-kill site carries, so a
  dial that dies never uncommits the kill (pinned by leg K8, which forces the
  seam to raise). (est-sy342.147)

- A crash -> wait -> resume no longer relaunches the committed DONE legs of an
  `items_from` fan: the replay claim for a dynamic leg is the run's own
  dispatch-input capture — the record's base execution key must name a capture
  slot at that canonical index whose value equals the roster value this wave
  would dispatch there. Done receipts and their whole owned byte surface survive
  byte-identical, no `item.started` re-fires, and the freed slots go to the
  interrupted and never-started legs. A producer whose output moved under a
  byte-identical efp still unbinds exactly its own leg (drift law); a roster
  that cannot be resolved from the committed records claims nothing (fail-closed).
  The `redrive` door enumeration and the wave now answer one claim set over the
  same bytes. (est-sy342.137, field incident rc11-p1)

- A gate.held wake is now dropped as a stale hold at the render point only when the run
  holds a committed TERMINAL verdict: the runner_exit.json `reason` must be terminal
  (done / stopped / crashed / blocked by failed / aborted by / graph stuck), so a
  `held at <gate>` park and an unparseable record read live instead of faking a
  close. The render point now keeps the same law the notice-spool fold adopted in
  #959, with a lockstep pin (an AST parity leg) holding the two helpers together
  when either learns a new terminal reason. Test battery additions only
  otherwise: the fold faces only the exit-reason helper can name, the
  not-in-snapshot registrant arm on a non-empty set, and the post-settle direct
  None read.

- `scripts/pr_tag_audit.py` answers provenance only where it can still be checked. The GitHub-era snapshot (`scripts/pr_tag_inventory.json`) is consulted only under `--forge`: on the GitHub path a live `gh pr view` outranks an as-of-date entry, so a snapshot `OPEN` can no longer launder a merge that happened after the read, and a snapshot `MERGED` can no longer age a live PR. Under `--forge` the snapshot answers only against the forge's affirmative 404, so a number that resolves on both forges — possible from the 2026-12-08 cutover, when the forge restarted its counter at #1 — now exits 2 as the ambiguous doc line it is, naming both readings and the two remedies. `--retire` repairs a non-numeric snapshot key instead of keeping it (one such key marks the whole snapshot malformed and blocks every tag, so the one command that could repair that state never could), and the audit's own unpacked-root test leg exercises the live fallback it claims instead of passing unconditionally (est-mwm7b.11).

- The adopted-child death gate stopped laundering the one capture shape where its
  own cross-check fired: core's real `Error: ` death print with a machine marker
  printed BELOW it. Position ranks the marker (N4 — the later line is the later
  fact), so `_classify_rc_output` answers the marker's class, and the gate used to
  read "the classes disagree" as "no death at all" and let the clean verdict
  commit `done`. That is the divergence the #964 review recorded as FU-5: the same
  capture exits `failed`/`partial transport` on the rc!=0 face, which can see rc,
  and `done` on the adopt face, which cannot. The cross-check now re-types instead
  of nulling — the demotion keeps the CLASSIFIER's class, so the print still
  forbids `done` and the later marker still wins the class, and — absent a
  turn-budget verdict, where the two faces' documented harvest orders differ —
  both faces commit the same class for the same bytes (`transport` for the
  reviewer's n4a/n4b captures). The stamp rule is unchanged: the settlement stays
  `viewer_disconnect`'s alone, so a marker-classed death owes no dial on either
  face, and the quote law is unchanged too — a capture that merely QUOTES the
  death sentence still keeps its `done` and its un-cancelled turn. No new timed
  test; no timing.json row (the existing leg file's measured seconds shift, named
  in the PR body for the timing lane).

- The forge CI lane's own contract test now has the teeth its headers promise.
  It skips (rc 0, with a SKIP line) in the publish tree instead of crashing on
  the `.forgejo/` directory the export excludes. Every mutation a review listed
  reddens a named check: a ledger written to any host path instead of the forge
  registry, a pin step that reads both values and compares nothing, a merge loop
  narrower than the fetch loop, `gates` or the demand step or the publish step
  losing `if: always()`, the green-run ledger drop, and each of the five
  once-per-run legs by its own step name. The secrets rule reads every
  `.forgejo/workflows/` file and matches `secrets['NAME']` as well as
  `secrets.NAME`, so a third workflow can no longer name a site-admin token in
  silence. The registry token moved out of the image job's env into the
  build-and-push step that spends it, so checking out PR code no longer holds a
  packages:write credential it cannot use. The ledger sweep pages the forge's
  version list until a page comes back empty — one page is the forge's page
  size, not the size of the store — instead of reading the first 50 and calling
  that everything. Both workflow headers now claim only that every job THAT RUNS
  TESTS asserts the image's baked pin, which is what `gates` does not do.
  (est-mwm7b.1, est-mwm7b.3)

- CI: shard-ledger and merged-ledger uploads set `overwrite: true`, so a
  "Re-run failed jobs" rerun replaces its own artifact slot instead of leaving
  the gates fan-in a stale first-attempt ledger to merge (the fan-in could
  report red on a green rerun because upload-artifact keeps one artifact per
  name by highest id and ids are not time-ordered). Pinned offline by
  tests/test_ci_shard_rerun_sy342152.py, which parses ci.yml and fails if a
  rerun can leave two same-name shard artifacts — or accepts attempt-named
  artifacts only when the fan-in selects by run_attempt. A duplicate upload is
  not refused — the rerun lands a second same-name artifact beside the first —
  so `overwrite: true` is what bounds each name to one slot.

- Three test-suite guards get the teeth their review asked for. The shelf-isolation
  launch audit now reads each door launch's OWN call when it decides whether that spawn
  inherits the caller's environment: an env carried in a variable built from os.environ
  (including copies one hop further and dotted names like `self.env`), and an argv list
  assembled in a variable and spawned without an env at all, are counted, while a counted
  env sitting on an unrelated subprocess no longer condemns the whole file — the frozen
  debt figure was re-measured under the sharper read, 115 files to 132 on the same tree,
  and the wording of the audit's own failure message now distinguishes "not counted" from
  "clean shape miscounted" instead of labelling both ways wrong. A decorative regex
  constant that the predicate never consulted was deleted; the behaviour it pretended to
  pin is pinned by the fixture instead. The sole-evictor audit over the cue fold now reads
  the git-tracked file list when git answers (an untracked stray copy of a shipped module
  in a dev checkout used to redden it locally while CI stayed green, with a directory walk
  as fallback on archive trees), its "no second module evicts" claim runs the real evictor
  walk over every production module instead of echoing the name-substring check, and
  evictions that reach the dict through an alias binding count while alias rebinds do
  not. The depth-knob file's session-poison relaunch now stops its own run and observes
  the stop, instead of leaving the teardown sweep to do the leg's housekeeping.

- The settle and front-gate follow-up lap closes its own evidence gaps. The
  terminal-settle test gains a stranded-corpse leg proving the terminal gate's
  self-held lock answer is inode-pinned — an open fd on a renamed-away lock no
  longer short-circuits the probe — and text-pins the FU-4 comment's reach: a
  `held at`, `blocked by`, `aborted by` or `graph stuck` close releases the
  lock at the terminal-handoff fence before atexit, so those exits still pay
  the real probe. The fold face now FAILS, not skips, when the checkout guard
  misfires — a tree whose `.git` and source-only assembler are both present may
  not take the skip — and the predicate keys on the assembler, not on a
  fragment the next release fold consumes; the file pins
  its own `WORKFLOW_CHILD_MANAGED=0` — the only off value, since an unset
  variable means managed ON — so neither a seat exporting 1 nor a bare run can
  redden the spawn-seam leg; and every unix socket binds a short, file-owned
  dir under /tmp, so a deep TMPDIR runs the whole file green (twelve legs died
  of `AF_UNIX path too long` before). The front-gate test gains S15b: a
  ValueError from the event append on the PASSED redrive path must not escape
  the gate — the bare-Exception guard's stated reason is now tested — and S15
  additionally asserts the fence actually dialled, so a prior-attempt bypass
  can no longer keep the pass path vacuously green.

- `workflow kill` and `steer cmd=kill` no longer no-op on a live lane once an
  unrelated node's failure has rolled the run status up to `failed`: `already`
  is answered from the TARGET NODE's own committed status, or from the run
  rollup only when no runner is live to honor the marker — so a hung sibling on
  a rolled-up run is killable again, the runner SIGKILLs it within the kill
  contract, and the lane commits `failed` / `error_class=killed` (issue #849).
  `stop` carves the same hole at its seam in the steer seam's verbatim
  `live_failure` shape: a `failed` rollup with a live runner and no
  `stop.request`/`abort.json` is not closed, and `stop.request` is exactly what
  that runner consumes. Every other terminal answer — done/partial/stopped, and
  a failed run whose runner is gone — is byte-identical to before, and a
  whole-run stop on a terminal run keeps its current answer.

- # Runner: the boot gate's retry-window writes fail open; a lost park-raise revert under-bills at most one spawn (est-sy342.150, #963 re-review FU-A..FU-F)
  - `_window_proven_respawns` is a READ path (the boot gate's grant floor) that
  wrote durably unguarded: the park-revert of an unearned `park_pending`
  raise, and the heal-save beside it in `_honor_retry_window`. Both writes now
  catch `OSError` and carry on (owner law: new durable writes fail open): an
  ENOSPC or EROFS leaves the disk entry stale — the marker is inert only
  while the ledger reads closed; on a live one the boot's first spawn takes
  the pre-billed number and re-earns the raise, and the next ladder-open
  save drops the marker while keeping that base — so it stays bounded at one
  marker per entry and under-bills at most one spawn (the over-grant side) —
  and the gate still answers on the proven in-memory count instead of dying.
  Pinned by `U16`/`U16b` (raise-both seams, red without the guards).
  - Test pins, no behaviour change: `U15`/`U15b` hold the settle-before-restamp
  branch of `_retry_window_rebase_park` (review mutant MH2d — an unearned
  raise kept, or a re-stamp compounding onto it — now reddens);
  `U17a`–`U17e` walk the composed chain — a park hand-back that raises the
  base, then a later boot whose dying first spawn is the lost increment and
  whose first rung is again the park — and pin that the chain grants exactly
  the cap and the next refusal names the grants actually made; `I2`'s label
  now says what it pins (the crash -> tick-revival interleave, not the
  over-bill counterfactual, which belongs to the U14 faces).
  - The claim carried in PR #963's BODY (the #963 fragment never made it — its
  only "clears" sentence is "A parked run that later answers still clears the
  window") that the redrive/P40 boundary *clears* a stranded `park_pending`
  is corrected in place in the #963 fragment: `_reset_grant_ledger` zeroes
  only `attempts`; the marker is inert until the next save, not erased there.

- The gate.held render point's terminal arm gains its missing regression pin. A `runner_exit.json` carrying a NON-terminal, non-held reason (`interrupted: runner killed`) beside a live hold with no run.* lifecycle line now reads LIVE at the render point, pinned by leg 8 of `tests/test_gate_hold_stale_render_sy342_11.py`. The arm (`_gate_hold_staleness`) already read the class correctly — the battery simply had no leg in that region, so mutant MD2 (arm rewritten to `not reason.startswith("held at")`, which re-reads `interrupted: …` and `blocked: …` as terminal and drops a live hold) survived all eight existing checks untouched; the new leg reddens under MD2 alone and passes on unchanged production bytes. The face is not reached in ordinary use (a resume boot deletes `runner_exit.json` before any gate.held render), so this is a pin, not a behaviour change (est-sy342.155 FU-1, follow-up to #970).

- `pr_tag_audit` follows-ups from #971 (est-mwm7b.12) — tests and docs, no
  behaviour change. `tests/test_pr_tag_audit.py` gains H6/H7, closing the
  un-pinned unread-forge arm of `state()`: a listed GitHub-era snapshot entry
  may answer only against the forge's affirmative HTTP 404, so a forge outage
  (HTTP 500) or an unresolved repo (`--forge` with no `--repo` and no git
  remote) now has legs demanding exit 2 that names the failure — the arm's
  `if False:` mutant reddens both. The committed snapshot's `note` in
  `scripts/pr_tag_inventory.json` is reworded to the post-#971 law (listed tags
  resolve only under `--forge`, only against the 404; a two-forge number
  collision is refused; the GitHub path never consults the snapshot), and a new
  G9b leg keeps the note honest against the module docstring.

- feat(validate): a fan-out that takes the 2.0 default RACE is now named before launch. A `fanout` declaring neither `quorum` nor `quorum_mode` races when the wave settles at n>=3: it commits at the implicit majority (n//2+1) and cancels its UN-STARTED items the moment that majority lands, so a sweep, census or ledger written without an authored policy silently loses its tail (measured: two 9-item crew sweeps, 4 un-started items each). The door now emits an advisory `fanout` row — the same non-fatal warnings channel that carries the dangling-placeholder and max_turns-below-p95 advisories — from `validate` (including `wf.py validate`, human and `--json`) and from the launch answer (`run`/`dry_run` `run_warnings`). The row names the node, the majority bar and the opt-out `quorum_mode:"all"`; a literal list states its concrete count, an `items_from` fan states the rule because the count is unknown at admission. Warn, never refuse: validation and launch still succeed, a literal n<=2 wave and any authored `quorum`/`quorum_mode` stay silent, and the default race and its cancel behaviour are unchanged.

- Forgejo CI lanes now report their realized resources. Every shard lane runs its suite under `.forgejo/scripts/lane-time.py`, which prints `lane-resources: user_s= sys_s= cpu_s= wall_s= max_rss_mb=` into the task log and writes the same line into the shard ledger (`lane-resources.txt`). This is the measurement the fan-out sizing (est-mwm7b.6) needed: the suite is serial-subprocess spawning, and until the lanes reported actual CPU and peak RSS the per-job reservation on the estate runner was an unmeasured guess.

- ci(forge): the Forgejo repo is trunk (est-mwm7b.7). This merge brings the forge-only CI line (preflight gate, git-routed plan verdict, lane resource meter) onto the GitHub line, so the two mains share one history and GitHub becomes a push mirror of the forge. The gates fan-in again demands the plugin-contract leg on every pass that ran the fan-out (`always()`), even when a lane is red; it still skips that demand on a lanes-skipped pass, where the leg has no result.

- ci(forge): the fan-out plan now asks git, not the pulls API. This build's
  job tokens 404 on /pulls (and the lane's first workflow text had also
  dropped /api/v1 from the probe base), so the docs-only verdict reads the
  event payload's base sha and diffs it against the checkout, and the
  superseded verdict reads `git ls-remote refs/pull/<n>/head`. The REST
  probes remain as fail-open fallbacks: whatever cannot be proved simply
  pays the fan-out, like before this existed. (est-mwm7b.8)
## 2.7.0 — 2026-12-09

- test(wf): storm-B1 flushes its probe atomically; tid-once legs measure law, not wall clock
  Poll-storm B1's hosted 3.0-4.0/s reds (five on unrelated heads, two on main,
  green on rerun) were the test's own probe, not the runner: the
  `sitecustomize` flush wrote its whole event buffer and cleared it only after,
  and the open/write syscalls release the GIL — on a slow CI host every
  concurrent flusher (8 monitor threads plus the poller) rewrote the same
  events, so state.db opens AND /proc probes were multiplied by the same
  integer (the hosted artifacts show opens 1.0/2.0/3.0/4.0 per s tracking
  probes 29/57/81/114 per s). The flush now snapshots and removes the buffer
  under a lock and writes outside it, so each event is written exactly once,
  and the original `<= 2/s` threshold is restored — the retry-ladder "law
  ceiling" the first pass shipped with defended a failure this leg never sees
  (the fan children run QSLEEP 8 and never write state.db, so the ladder
  cannot fire in this leg). Proof seams, inert by default:
  `PROBE_FLUSH_DELAY=SECONDS` sleeps inside the flush and `PROBE_ATOMIC=0`
  selects the pre-fix write-then-clear shape — the old flush goes RED below
  the restored bound, the fixed flush stays GREEN at strictly higher delays.
  The tid-once double-send pin stops riding a fixed join: legs 1 and 3 release
  the blocked first send on a park-or-finish Event — caller-b has provably
  reached the claim wait or completed its own send — so the RED on a
  guard-stripped tree no longer depends on caller-b finishing inside 5 idle
  seconds (witness knob `TID_CALLER_B_DELAY` re-runs the old false-green
  shape). Every leg now pins the per-tid claim table empty on exit (the claim
  is self-cleaning, bounded by in-flight sends), and a new fail-open leg
  shrinks `_NOTICE_DRAIN_JOIN_TIMEOUT_S` to witness the guard's own timeout
  path: the waiter POSTs while the first send is still blocked, the pair
  settles as two delivered rows under one idempotency key, and the shipped
  ceiling is restored. No production behaviour changed.

- ci: the shard-weight generator measures the forge — ledgers first, task logs second, GitHub demoted
  Post-cutover the trunk's CI is the forge lane, so
  `scripts/timing_observe.py` now defaults to the forge's own data: the run's
  shard ledgers in the generic package registry (`hw-ci-ledgers/<run id>`, whose
  rows carry the case's measured wall seconds — the exact quantity the join
  banner sums into `lane case-time`/`lane skew`, so plan and drift metric speak
  one unit), with the task-log API (`--source log`) as the after-green answer
  when a green pass has deleted its ledgers and the sweep aged the rest. The
  GitHub log parse stays as `--source github` fallback; auto mode says so
  out loud when it lands there. The default run is the NEWEST SURVIVING ledger
  version — a generator that measured a green run would be measuring a
  deletion.
  New law on top of the old one (decrease freely, raise only citing a run): a
  case that FAILED the measured run keeps its committed weight by default
  (`--keep-red`; `--allow-red` opts out). The failure's seconds are not a
  trustworthy weight, and under-charging a fat case is exactly the skew this
  manifest exists to kill.
  `tests/timing.json` is refreshed from forge run 715 (16-lane trunk pass):
  575/575 rows, TOTAL marker matches, weights sum 3352.7s -> 3020.7s (~10%
  over-charge gone); the 16-lane plan now balances at 189s/lane (planned
  1.00x) against run 715's realized 161-215s spread (1.33x). Deletion law,
  named: `test_stopped_process_notification.py` (gone from disk; stale row
  dropped).
  `tests/test_timing_observe_forge_mwm7b5.py` drives the generator against a
  loopback fake forge (the `test_pr_tag_audit.py` section-F pattern): ledger
  weights, keep-red/allow-red, cite-gated raises, newest-version selection with
  a forge citation, task-log completion-deltas after ledger deletion, named
  refusals for version-deleted / incomplete-marker / zero-discovery /
  TOTAL-mismatch / missing token, and the legacy `--log` fallback notice.

- Steer: a graph_revision_stale refusal that lands after a tried push now carries
  the push's bounded reason as a `push_reason` field, not only inside the note's
  prose. Tests force both note branches (timed-out hedge vs plain non-delivery,
  via a fake RPC that amends mid-push and then refuses with a named code) and pin
  the reply wordings: ack refusals must say "push tried, not delivered" with no
  "may have reached" hedge, and the timed-out reply must carry
  "push_reason: push timed out" (est-sy342.98, #901 follow-ups F1-F4).

- `workflow{action:"dispatch"}` pressure-read honesty: the dead-probe refusal no
  longer advises `WORKFLOW_DOOR=off` (the `wf.py dispatch-gate` probe spawns
  unconditionally — the knob changes what the child reports, never whether the
  read happens); `park.waited_s` now carries the gate child's own measurement
  instead of the door-side span that billed the child launch to the park (the
  span remains only under a `probe-failed` outcome, where it is the honest
  number); post-admission seat re-reads run on a bounded cadence
  (`DISPATCH_SEAT_REFRESH_S`, default 1.5 s = the gate's own probe spacing)
  instead of one probe child per admitted item. New legs pin the honesty
  mapping (a dead probe refuses the whole call and launches nothing; an absent
  `wf.py` fails open to the plain fan; the `waited_s` carry; the cadence both
  ways; a park-stage child death holds the whole batch under `probe-failed`
  with the real cause on every row; and legs at the real `subprocess.run`
  seam map garbage stdout, rc!=0, `OSError` and `TimeoutExpired` to the
  whole-call refusal, asserting the child bound
  `timeout == wait_s + DISPATCH_GATE_MARGIN_S` per call) and a direct
  `wf.py dispatch-gate` leg proves the carried-stamp
  future-clamp and the probe-spacing env read inside ONE child, launch-latency
  free.

- Hermetic fixture runs can no longer page live seats, and actionable-transition
  wakes are self-answering (#763, est-iftr3):
  `tests/test_unconditional_version_stamp.py` and
  `tests/test_plugin_asks_166_version_handshake.py` now opt their runs into the
  est-xfcps ephemeral-test declaration (`WF_TEST_SCRATCH=1` in the launch env and
  in the arming door's process env — the latter is what commits the stamp for runs
  armed in-process),
  so the door commits `ephemeral_test` and the runner suppresses the whole
  owner-wake class with reason `test_scratch` instead of relying on an ambient
  owner fence. `notify` extends the `run_dir` pointer to `node.action_required`,
  matching the #501 `run.failed`/`run.done`/`run.partial` twins: a woken seat
  answers foreign-run vs reaped-run in one read instead of hunting every
  reachable runs root.

- fix(route-hold): the commit-with-note challenge rides item records, the read model, and the docs
  est-sy342.104 (follow-ups from #907): `commit_item_record`'s key whitelist
  silently dropped `route_challenge`, so a fan-out item committed a clean done
  while the note only reached the aggregate's `output.all_results`. The key now
  rides the canonical per-item record, and a REAL-runner two-item fan-out leg
  pins both the ride and the item-index threading at the fan-out commit site
  (the old C5 leg threaded the index only by direct call). `route_challenge`
  does NOT join the served `meta.<node>.<key>` record keys: the note is stamped
  only when a challenge fires, so an explicit `inputs:` ref would sail through
  the door and hard-fail at spawn after the producer spent its turn — the door
  refuses it at authoring time like any unserved key. The challenge instead
  rides the read model: the `status` node row carries the verbatim note,
  summary.md names it on that node's status line, and the run.done digest lists
  the challenged ids under `route_challenged` — all three by honest absence, so
  an unchallenged run stays byte-identical. The hold's
  docstring first paragraph, its note's remedy clause, grammar.md's route-hold
  line and the death-table `route_unavailable` row now describe the
  est-orcj9.290 commit-with-note posture (a re-drive re-fires the note; the
  pre-spawn faces stay fail-closed) instead of the pre-#907 terminalization; the
  five route-family test files gain their final newlines.

- An exit-0 agent node no longer demotes a correct tool-free answer to `partial
  left_live_descendants` when its CLI's own exit helpers drain naturally inside
  the #61 hold window: a tree that empties without ever being signaled is judged
  `settled` (verdict stands, event records the drain), while genuinely live trees
  are still killed, proven dead, and demoted exactly as before. `node.tree_kill`
  now carries per-pid argv captured from `/proc` before quiesce, so the counted
  pids name what they were (the 20261206 door-canary seven ghosts).

- fence: the lane delete-fence now closes the bypass classes named in the #905
  follow-up row (est-sy342.103): `cd` moves the frame relative delete targets
  resolve against (untrackable frames fail OPEN on containment only), `find`
  `-exec`/`-execdir`/`-ok`/`-okdir` carrying `rm`/`rmdir`/`unlink` checks
  traversal roots and the exec'd verb's literal operands like `-delete`, except
  that find's `{}` placeholder is never resolved as a target (containment is
  the starting points'; an embedded `{}` keeps its shape check),
  `rsync --delete*` checks every positional operand, and `execute_code` calls
  are scanned by the same hook as `terminal` commands. Classes that cannot be
  closed soundly by text-matching (python-API deletes, os.system/subprocess
  payloads, verb-wrapping exec payloads, glued `;`, cross-call cd, the narrow
  node root, the shape-only fallback, the fail-open edges) are named in the
  fence's section comment and the refusal message, never papered over.
  `tests/test_card_backend_080.py` derives its registered-hook expectation from
  `_hook_surface()` names instead of an inline literal, with a mutation leg as
  teeth; the retired-hook legs stay asserted by name.

- test(notice): T6 pins the third pass-head drain seam; case 13 drives the real boot pass
  The #899 re-review's four test-pinning follow-ups, test-only. T6 gained a
  third pass-head leg: an OPEN cascade record at boot (seeded under the exact
  re-derived observation key, so the states-loop re-drive fold stays silent)
  with the first send blocked — the sibling may only spawn mid-block if the
  pass-head `_notice_drain_request` itself carries the drain, which the
  synchronous pair (mutation M8) cannot do; on the shipped tests the M8 tree
  passed every leg, so the seam was unpinned. The shipped-direction witness
  window widened 1.0 s -> 5.0 s: the pre direction needs only the block, the
  1.0 s was pure wall-bet margin that false-reddens on loaded runners.
  Case 13's restart leg stopped calling `_notice_drain_request` by hand and
  drives `wf.main` — the product's pass-head announce site must re-request
  the drain and the re-announce must POST under the original tid; mutating
  the product to stop re-announcing at the boot pass's re-notify seams now
  reddens five case-13 legs where the hand call stayed fully green. The
  `ENTERED13` gate became a named check (the bare assert crashed the file on
  a miss and silently skipped every later check), and the docstring says
  what the test actually replaces: the scheduler's CALLEES on the module —
  it is the product mutations that prove the call sites fire.

- feat(runner): the run.done skip ledger — a pruned arm under a green node now owes proof
  A `when` predicate that fires false and prunes can no longer hide under a
  green run. At `run.finalize` every node that committed its OWN false-`when`
  skip on the prune arm (never an all-deps-pruned cascade, never an `on_fail`
  catch — neither evaluated the predicate) and is an ancestor of any `done`
  node must declare one of two new node keys or the run closes FAILED with
  `run.blocked error_class=skip_unvalidated`, naming the pruned head and its
  green consumers — the false-green close over a skipped validation arm is now
  a typed refusal, not a `run.done`. The keys: `alternate_validation:
  "<node-id>"` names the node whose `done` commit in THIS run covers the
  skipped arm; `skip_ok: true` is the explicit opt-out. Both need `when`, are
  gate|agent-only, and the door refuses a non-bool `skip_ok`, an alternate with
  no `when`, and alternates naming nothing or the node itself. The PRUNE DEFAULT
  stands: an arm whose whole subtree died carries no debt and closes
  byte-identical to before. Enforcement is one function —
  `wfcommon.skip_ledger` — shared by the runner and the cold-read model
  (the `dead_end_forks` precedent), so a gap can never read green under two
  views. Self-cleaning by construction: the ledger is RECOMPUTED from committed
  node records, rides the event line capped (16 rows, 8 consumers per row, true
  totals alongside), and adds no file and no append at any graph size. New keys
  are floored at 2.7.0 in `GRAPH_KEY_MIN_VERSION` per AGENTS 4d;
  `branch-on-verdict.json` teaches the cross-named pair.

- test(gateway): the stop witness now sees the discovery timeout and the verb backstop.
  A whole-verb `act_stop` leg that pays its gateway dial as a blocking sleep cannot notice a
  hung async connect or a dropped finite discovery timeout: the dial ends because the sleep
  ended, and a coarse wall bound just reports a longer number. The witness adds an async dial
  that sleeps twice its own wall bound (4.5 s against a 9 s hang, sized on measurement — 2.9 s
  idle, 3.2 s under 7-way oversubscription on one core — so a red means a lost backstop, not a
  busy runner) and requires zero dials, no false `settled` and a wall landing at the backstop's
  moment, plus a leg that runs the shipped `discover` against a stubbed gateway runtime and
  requires a finite timeout: a removed `asyncio.wait_for` or a missing `timeout=` reddens a leg
  now. The contended state.db release is armed after the clock starts, so the sequence pin's
  lower bound no longer depends on thread-launch scheduling (a 1.0 s gap used to drop the
  measured wait by the whole 0.30 s hold and leave the leg green). The 874 wording pin checks
  every source that exists instead of preferring the fragment, so a re-added fragment beside a
  stale folded bullet reddens. est-sy342.105.

- fix(notice): a late fold admission settles once, and two budgets now count the fold
  An offer-seam fold that outlived `OFFER_FOLD_DEADLINE_S` requeued its entry and threw
  the verdict away, so the admission already paid for went on to land while the spool
  handed the same notice to the next seam: the owner read it twice and the settle ledger
  recorded neither. A fold past its deadline now holds the claim and learns the outcome
  from the landing's done-callback — settle on `delivered`, run the deferred legacy rung
  when the native leg says no, requeue only on a timeout or cancel that produced nothing
  — so a late admission delivers once and the following seam presents nothing again. The
  sweep still returns inside the deadline (no new thread, no polling), and the reaper
  still owns the case the callback cannot cover: `CLAIM_STALE_S` (120 s) outranks the
  transport ceiling (DISCOVER 2 s + ADMIT 60 s), so a worker that never reports back is
  reclaimed and re-presented, which is the one case where a re-presentation is correct.
  A timed-out native rung no longer chains the legacy rung concurrently either, so one
  input_id cannot have two admissions in flight.
  `_NOTICE_DRAIN_JOIN_TIMEOUT_S` priced the pre-fold world and join-timed-out a drain
  scan sitting inside a legitimate fold, fail-opening into an inline re-send of a notice
  whose fold may still land; the per-attempt ceiling now adds 2 x
  `OFFER_FOLD_DEADLINE_S` (native and deferred legacy legs) to the native bound, so the
  shipped bound is 253.5 s, not 193.5 s.
  An `enabled_hooks` allow-list that kept the notice stamper (`pre_llm_call`) but
  excluded every notice drain (`transform_tool_result`, `post_llm_call`) registered a
  stamper with no reader, so each notice for that owner waited out `MARKER_TTL_S`
  (900 s, `notice_spool.py:73`); the stamper is now dropped in that case and the spool
  degrades to today's wake path. Unset config registers the shipped surface byte-identically and a malformed
  value stays fail-closed.
  Test cost: the forced-offer interleave releases on a witnessed lock wait instead of
  waiting out its own 5 s timeout, and 12f polls for the landing it asserts instead of
  sleeping past it — the file runs 5.7 s instead of 11.6 s at one production head with 8
  more checks (77 -> 85).

- fix(runner): the wall-kill carry row closes — adopt-site dials, kill verdicts mirror, the exit dial ranges, the quiet window sees the heartbeat-only park
  est-sy342.102 (the carry list from hold 7542353791, opened when est-sy342.5
  merged) closes item by item, every leg red at origin/main first:
  - The boot/revive reaper's wall kill (F8) now dials the owner-side turn at
  its own site (`node.turn_cancel why=adopt_wall_kill`), like every other
  kill site: an adopted child that dies at its re-armed wall no longer
  bills until the runner leaves.
  - A kill site's settled dial (F7) mirrors into the re-drive gate's pass as
  proof `ended_at_kill`, so node.retry, the attempts_log entry and the
  merged record all carry WHY the second attempt was admissible — the
  verdict no longer lives only on the earlier turn_cancel event.
  - The transient ladder (F3) carries the gate's proof on the ledger entry
  and the record, not just the retrying event — the same three carriers
  the bounded ladder ships.
  - The runner-exit dial (F6) joins on an exact `>= / <` title prefix range,
  not `LIKE 'wf:<run>:%'`: LIKE's `_` matched any byte (run `aa_bb` dialled
  sibling `wf:aaXbb` rows) and ignored case. The same exact bound now
  serves the node-level FAMILY form: a skey ending in `:` spans every
  spawn key under that node prefix.
  - The quiet window (F1) refuses a turn parked inside ONE long tool call.
  On the installed core neither `api_call_count` nor `tool_call_count`
  moves during a tool call (both ride message inserts), so the third
  witness is the `sessions.last_activity_at` heartbeat, and the window is
  sized to see at least two beats: the unset default is
  `max(2 x core heartbeat cadence + 15, 135)` s, read from the installed
  core; an explicit `owner_turn_proof_s` knob is honoured un-floored.
  (Review hold 7560026941 H1: the first cut counted only the tool counter,
  which the core does not move mid-call either.)
  - The re-drive's FIRST spawn is gated too (F2, hold H2): boot, wait and
  amend re-drives enter the ladder chain at its head, where the gate now
  probes the node's session-row family — an open prior-attempt row takes
  the same fence as a ladder respawn, or the spawn refuses typed
  `precondition` / `owner_turn_live` with zero spawns and no budget drawn.
  The refusal at the front needs POSITIVE evidence of a prior attempt
  (hold 7562226810 B1): an unreadable state.db alone only refuses a drive
  the run already holds an attempt for (a committed record, its
  redrive-history, or a started event); a FRESH node or fan item over an
  unreadable authority spawns, as it does over an absent one. The check
  now gates the WHOLE front gate (hold 7563712027 B2): a drive without
  that evidence never opens state.db, so a first spawn pays no lock-retry
  ladder even when the authority deterministically raises — origin/main's
  first-spawn path is restored byte-for-byte in behaviour, and the
  carriers are pinned by legs that count calls, not elapsed time.
  - The absent-gateway skip (F4): a dial reporting wake_native's
  `endpoint: false` over a row older than the window the gate would pay is
  a fossil and passes instantly (`gateway_absent`) instead of paying the
  bound; absence alone does NOT skip — est-sy342.5's leg E bills its row
  with no discoverable endpoint, and that refusal survives.
  - The stop-break (F5) labels `stopped_before_bound` instead of claiming a
  completed observation, and the accrual pin in leg G (F9) rides the row's
  own end stamp (margin 2.0 s -> 0.5 s) instead of the second-floored bank
  stamp. F2's runner-exit check against a real gateway closed on a live
  probe (`endpoint: true`, gateway verdicts on the record); F10 is
  latency-only by the row's own words.

- fix(release): a bump header below line 1 is a refusal, not a folded bullet
  `split_bump` reads the class from line 1 only and never looked at the rest of the file,
  so a fragment that led with its title and put `bump: patch` on line 3 passed `check` and
  folded that literal line into the CHANGELOG bullet as prose — while its class silently
  fell back to patch, which is the worse half: a feature-carrying lane would have shipped
  inside a patch bump. `violations()` (shared by `check`, `plan` and `fold`) now refuses an
  exact header shape on any line below the first, naming the file and the line number and
  saying to move it to line 1; prose that merely mentions a bump (`the bump: patch default
  is fine here`) stays legal, because only a line that IS a header can miss its slot. The
  refusal fires at the gate and again at the fold, so neither one writes a leaked bullet.
  The leak shipped: the v2.6.0 release commit (e9e675ca) records nine `bump: patch` lines
  leaked into the v2.5.1 section, and four fragments (899, 905, 906,
  est-sy342-107-rework-hold-freeze) had to be hand-moved to line 1 before that fold could
  run — the fold toward #906 had already caught three more (880, 884, 891) mid-run. Nothing
  in the published file needs a repair today: every `bump:` line in `CHANGELOG.md` is prose
  inside the entry that describes this law, and the released sections carry no leaked
  header. `changelog.d/README.md` states the rule at the bullet where the mistake is made,
  and `tests/test_changelog_fragments_izi7.py` pins the refusal, the prose exemption, the
  fold-time refusal that consumes nothing, and the placement fix — the same fragment folds
  green at `minor` once the header is on line 1.

- The scheduler serves deferred gate holds at the pass head, ahead of the
  gate pick: a quiescent pass that carries a due hold no longer hands the
  pass to a machine gate whose pump-less synchronous park starves the hold
  past its deadline (the leg-G flake family), and a pass whose terminal
  read retired after the ready-sample re-derives instead of parking a hold
  over the stale state. Runs that exited `held at G` with an independently
  runnable successor pending now launch the successor first and then park.
  A deferred hold leads that pick only where leading is owed: a hold with
  no `hold_timeout`/`default_option` cannot resolve without the operator,
  so a quiescent pass now hands over to the pick when the pick can still
  act on a non-deferred gate — a sibling machine wait parks and releases, a
  sibling `when`-false gate skips and prunes its branch, and only then does
  the run go `held` (a gate holds its DESCENDANTS, never its siblings).
  Runs that exited `held` with an untouched sibling branch now drain the
  branch first.
  A rework round whose fixer has COMMITTED a `skipped` record settles
  `exhausted` whatever the face's anchor: the re-drive of a skipped lane
  re-commits the same byte-identical skip, so when the anchor is the skip no
  round ever advances and the pump never closes the run, and when the anchor
  sits on the fixer's earlier, superseded commit the face fell through to
  waiting and closed the run `graph stuck` without ever running its terminal
  chain (the hot-spin and the stuck close both red the leg that forces a HOLD
  branch at a pinned release instant, and they land the same way on
  origin/main's engine). The settle releases the frozen downstream cone, so
  the run reaches its terminal verdict instead of spinning or sticking.

- fix(wf): the resume-policy refusal is a typed death, and disconnect typing reads only the trailing death block
  A child that dies on the core's resume-policy refusal (`Error: Resume retains gateway session
  policy; creation overrides are unsupported on resume`, rc=2) now fails typed `route_inexpressible`
  instead of `unknown`: the session already froze its route, so the authored pin cannot ride this
  argv — the same fact the #483 create-face door names — and the class sits outside every retry
  ladder, so the death costs ONE attempt instead of the cap (est-sy342.101). Whenever the resume-face
  strip drops a node's creation pair, the spawn record carries
  `resume_strip {evidence, title, dropped}` (`row-exists` for a proven re-entry, `probe-unavailable`
  for the fail-closed face) and the same dict folds into that attempt's `attempts_log` entry, so the
  reason a node lost its pin is readable on the node and not only in events.jsonl (est-sy342.101).
  Upgrade edge, by design: a run whose ledger was written before this release has no `attempt` on
  its spawn rows, so a re-dispatch under an unreadable state.db takes the OPEN face and the pair
  rides into that now-typed refusal — one attempt, a legible death naming the frozen route — instead
  of the fail-closed drop.
  Death captures classify the gateway disconnect sentences off the TRAILING DEATH BLOCK only: the
  last `Error:` line onward, or the last line when the capture printed no `Error:` line at all
  (est-sy342.111 N1). A reply that merely quotes the core sentence no longer stamps a terminal class
  on an unrelated crash underneath it. And a death line printed AFTER a machine marker outranks that
  marker (est-sy342.111 N4): a child that recovered `Error code: 503` and then lost its viewer dies
  terminal (`viewer_disconnect`), not transient, so the ladder stops re-driving a turn the gateway
  still holds. The settlement leg (title join → session-level cancel → bounded wait for the row to
  read terminal) now runs on EVERY face that commits the class: the generic rc≠0 death, the
  harvest-adopted partial — the shape where the answer survived and the turn did not, which previously
  committed terminal with no cancel dial and no `gateway_settlement` fact for a re-drive to read — and
  the adopted-death record (an orphan re-adopted after a runner respawn, whose rc is unknowable; the
  settlement rides the child's own spawn title and profile home; est-sy342.111 N2 and the #934
  re-review's B1; the empty-log harvest twin carries none by construction, an empty capture cannot
  type the class).
  Two edges from the same review's hold close out here (est-sy342.111 F2/F4). The control-socket
  fallback no longer reads a fixture-only env name: the channel comes from the seat's
  `HERMES_WF_GATEWAY_SOCK` or core's own `home/gateway.sock`, and the dialled envelope carries no key
  outside `{protocol, verb, id, params}` — the gateway's private-verb gate refuses anything else, so
  the previous fixture-shaped `cmd` key was a dial the real socket would refuse the day it grows the
  verb. And the phase that the readback earns is now `settled_after_dial`: the leg proves the row
  ended after the dial, not that the dial ended it (the ack is record only, so a session that
  finished on its own under a refused ack must not read as our cancel). The leg's worst-case wall is
  named in the docstring and the death table (~47 s, on a death with no ladder).

- A gateway boot can no longer raise ownerless writers out of dead workflow attempts: the
  runner pushes every session-store row its exit dial did not prove settled through the full
  settle path (canonical #874 cancel, control-socket fallback, row-readback settlement) before
  leaving a run whose own records read terminal (a SIGTERM'd, revivable run's live turns are
  left alone), and every attempt spawn settles that same node/item's prior attempt titles the
  run's spawn-ledger vouches for, before the new writer enters the lane. A live run's CURRENT
  attempt is never named — the operator's post-restart `workflow wait` revive keeps depending
  on that session's pending notice. Settle outcomes (including failures) ride one
  session.settle event per pass; a settle that cannot prove itself never blocks a terminal
  transition or a spawn, and a missing or permanently unopenable session store answers at once
  while a momentary lock still gets the bounded retry. (est-sy342.113)

- #447 (est-sy342.110): workflow nodes may launch their own workflows, bounded
  by one settable knob — `WORKFLOW_MAX_DEPTH` (env, int >= 1, default 3: node
  calls node calls node). The DOOR counts nesting, because it is the only run
  launcher and every launch path passes through it: `run` (and its `dry_run`
  preview), `start` (which forwards the caller's session to the same gate), and
  `dispatch` (measured once for the batch, refused WHOLE past the cap before
  the gate probe; every admitted item re-pays the gate with its own fresh
  read). Levels count RUNS, not calls: a launch from a caller that is not a
  workflow child starts at depth 1, a node of a depth-N run launches at N+1.
  The caller's depth resolves first from its SESSION row — the same read-only
  `wf:<run>:…` title join as the delete fence — then from env pins the runner
  exports (`WF_RUN_DEPTH`/`WF_RUN_ID`, deliberately non-`HERMES_` names so
  `terminal.client_env_passthrough` can carry them, since core's client-env
  filter drops every `HERMES_*` name before a session's tool env), else the
  caller is no child. The session id itself arrives as the registry kwarg OR,
  for a caller with no kwarg to pass — a CLI verb (`wf.py dispatch`) or a direct
  `act_*` call in a gateway-SERVED node's shell, which carries `HERMES_SESSION_ID`
  and none of the pins — from the turn/process env, the same read the launcher
  stamp uses; a served node is therefore bounded with no seat configuration at
  all, and the pin pair is belt-braces for a caller no session can name.
  A launch past the cap answers ONE typed error
  (`error_type: workflow_depth_exceeded`) naming the knob, the would-be depth
  and the cap, and creates NOTHING — no run dir, no lane entry, no runner; a
  proven workflow child whose own run record cannot be read FAILS CLOSED
  rather than buying free nesting. The runner stamps `depth` on every run and
  `parent_run_id` on nested launches into `run.json` (honest absence like
  `binding`), echoes both on the launch answer past level 1, and reports them
  in `status` derived from the stamp. An invalid knob value falls back to the
  default and SAYS SO — the family's stderr `WORKFLOW_KNOB_WARN` line plus an
  `{source: default, ignored: <raw>}` entry in the `knobs` block of
  `doctor_version` (always) and `status` (ONLY when the value is invalid, so a
  legal override leaves the status wire byte-identical to the pre-knob answer).

- `suite.py` refuses a dash-token in the out-dir slot (est-sy342.116). A
  mis-invocation like `suite.py . --list` used to resolve the forgotten flag
  into a brand-new directory literally named `--list`, write `exits.json`
  there, and — once committed — ship the stray into every plugin install. The
  out-dir basename must not start with `-`; the invocation is refused as exit 2
  before any out-dir side effect, and the committed `--list/` artifact is
  deleted from the tree.

- Wake delivery and gateway stop/kill cancellation now ask `session.resume` for
  the snapshot only (`omit_messages`, an upstream resume field). They read only
  the identity, fence and queue fields, never the transcript. A full-history
  resume of a long owner session outlived the 30 s wake RPC timeout under load,
  and each retry stacked another abandoned lineage read on the gateway: 177 wake
  retries in 70 minutes on 2026-12-09 starved every other session RPC, and every
  stop-cancel's first read timed out at its 5 s cap, so no interrupt was sent. On
  a 318-message session the snapshot-only resume answered in ~3 s with 1.4 KB
  under that load, against ~14.5 s and 3.1 MB with the transcript. No other
  resume key is sent, so stock cores accept it. Pinned in
  tests/test_wake_native_admission.py and tests/test_gateway_stop_cancel_orcj9121.py.
## 2.6.0 — 2026-12-09

- examples: the operator atom is named for the operator, and decision-park retags
  The operator-vocabulary law (no human gates, only operator gates) now covers the
  last two artifacts that still spoke the old name. `examples/basics/human-atom.json`
  and its cards sidecar are `operator-atom.json` / `operator-atom.cards.json`, the
  starter's echo text says the gate waits for the operator rather than for a person,
  and every reference moved with it: the examples map (the `operator gate` primitive
  row and the `basics/` row), the starter's twin-pointer in
  `library/general/decision-park.json`, and the bundle test's path, gap-grep term and
  map leg. The diagram moved too, by the derived route: `graph_diagram.py --all`
  re-derived the candidate (only `meta.title`/`meta.output` change), the vendored
  archify renderer plus chrome-headless-shell 158.0.8127.107 re-shot the PNG — the
  raster's title follows the graph's `name`, so a rename-only png would have shipped
  a diagram labelled with the dead name — and `qa/operator-atom.qa.json` records the
  lap with the geometry measured on the committed bytes, which the derived table then
  re-hashes.
  `library/general/decision-park.json` retags `human-gate` -> `operator-gate` and
  `domain:human-loop` -> `domain:operator-loop`, and its ALLOW row in
  `tests/test_operator_vocabulary.py` retires in the same commit: that row existed
  only for those tokens, and the test refuses a stale row as loudly as a banned
  phrase (6 allow-listed tokens remain; the AGENTS.md row retired when its
  replacement line landed on main in #887, which this branch now carries).
  Published CHANGELOG entries and run-evidence receipts keep the
  old wording — history is never rewritten.
  Installed-shelf migration for the operator: the shelf carries no `human-gate` /
  `domain:human-loop` tag and no `general/decision-park` shadow, so nothing there is
  rewritten; the stale copy is the installed plugin dir, which refreshes on the next
  seat install and then needs its two orphaned old-name example files (and the old
  diagram pair plus its qa receipt) deleted so the dead starter name cannot launch
  from a stale deploy. No production code changes.

- door: a record file cannot change owner across amend revisions — the amend door refuses the colliding claim, one admission rule covering every ledger consumer
  Follow-up of the #835 close. #835 refuses node `X.3` beside fan `X` inside ONE revision;
  across revisions the pair never coexists, so the cross-revision shape reached the runner:
  revision 1 commits fan item `nodes/X.3.json`, an amend removes the fan, and a later revision
  admits node `X.3` (mirror direction: admits the fan over a committed aggregate) — the new
  claimant read or overwrote a record it did not write. The amend door now weighs every
  existing `nodes/*.json` claim against the identity the file's newest committing revision
  attributes it to (the run's own amends timeline, head last) and refuses a different owner
  with one clear error naming the stale record, before any write. Same-owner claims (a fan
  keeping its item ledger, a node re-running under its own def edit) and orphan files land
  unconditionally; run/submit/save pass no run dir and are never gated by a history they do
  not have; `validate` given a `run_id` reports the identical refusal. The claim follows the
  LEDGER NAME, not the roster: a fan claims every decimal index of `nodes/<id>.<n>.json`,
  static and dynamic rosters alike (verdict 7539021716 — a roster bound on static claims
  made a prior revision's record dead weight beside a short or shrunk roster, and every
  consuming door then needed its own patch: redrive got one, a rework round's
  whole-ledger unlink still ate the record). Amending a fan in beside any committed
  `map.<N>.json` therefore refuses, while a fan keeping its own ledger — including after
  its roster shrinks — is the same owner and still lands. Consumption shares the admission
  scope by construction: redrive archives-and-unlinks every failed row of a fan's ledger,
  including the fan's own out-of-roster leg left behind by a roster-shrink amend, and a
  rework round's unlink can only ever touch records the fan itself owns. (est-sy342.68)

- feat(routing): **the route door names its evidence and refuses a provider the seat
  cannot route.** A route-unavailable refusal now states its evidence source, the moment
  that evidence was taken — for a quota refusal the cached stamp's own observation time,
  or an explicit `unknown` for a legacy stamp that carries none — and the providers this
  seat configures, so a refusal is
  auditable without re-running the door; the `require_route` remedy copy and the quota
  horizon note it rides with are unchanged. A node whose model literal carries a
  `provider/` prefix the seat does not route, or whose explicit `provider:` field names a
  provider it neither holds a credential for nor configures, is refused at submit — before
  the ping, before the run dir, before the first child — with that provider catalog on
  stderr, instead of launching a child that dies on core's unknown-provider banner. The
  credential half is asked from the core picker at resolve time (lazy, guarded,
  non-blocking, never cached) rather than kept as a second list here. For a routing
  aggregator — an authenticated row whose whole catalog is `vendor/model` ids — its
  **own slug** is a credentialed provider, so the stock `provider: openrouter` pin keeps
  launching, while its vendor namespaces pass the door **unsplit** as model literals
  only, so a `vendor/model` id is still never treated as a provider claim; the converse
  also holds — a vendor namespace is
  a model-literal prefix only, never accepted as an explicit `provider:` pin, and the
  remedy lists provider names and vendor namespaces separately. Fail-open law holds: a
  seat that declares no provider surface, or a host where core cannot be asked, keeps the
  historical prefix-only
  rule and launches. A 429 / `Retry-After` is untouched and stays on the warn-and-launch
  branch, and a refused name is never pinged.

- test: the #890 drain gains its both-pins negative control and a restart-between-commit-and-announce exactly-once leg
  Two witness legs close the test-pin gaps the independent #890 review
  banked (est-sy342.90), with zero production hunks.
  `tests/test_notice_drain_sy34236.py` T6 drives the REAL scheduler
  (`wf.main`) on BOTH pass-head notice seams — the failure observation and
  the gate.held announce — with the first wake send held on a test-owned
  gate, and asserts pass progress while the transport is still blocked:
  the shipped scheduler spawns the ready sibling mid-block with
  wake.jsonl still empty; the pre-#890 pin, reached by monkeypatching the
  two scheduler seams on the wf module to the verbatim pre-squash
  call-site behaviour (`_notify_node_failure` synchronous with handoff
  ignored, the gate.held announce `notify` inline, the synchronous
  pass-head drain pair), stalls the product pass — no spawn, no row —
  until the gate releases, with the same delivery truth after. The
  one-tick witness uses the same bound for both and MEASURES its own
  teeth — red on the old scheduler, green on the new —
  `WF_SY34290_PIN=pre|post` forces both pins through one shape,
  inverting the witness red in each direction, and restoring the two
  scheduler call sites in `wf.py` to their pre-#890 shape reddens the
  shipped legs with no switch at all.
  `tests/test_notice_deferred_handoff_sy342.py` case 13 kills the runner
  after the durable `gates/<id>.held.json` face commits but before the
  queued announce reaches the wire, and pins the restart law: the boot
  re-request lands the announce under the SAME B3 instance id — exactly
  one POST, exactly one delivered:true row, and a third pass over the
  settled instance costs zero POSTs (the no-double law is the settled-id
  dedupe, not timing). `WF_SY34290_RESTART=lose|double` inverts the
  claim. Zero production hunks.

- A re-drive of a titled session drops the node's `-m`/`--provider` creation pair
  from the resume argv, because the resumed session already froze its route and a
  re-sent pair dies rc=2 deterministically. The strip's evidence gate used to read
  ONE state.db and fail OPEN when that read could not answer — a momentary lock of
  a multi-GB db therefore turned into a deterministic resume-policy wall that
  burned every attempt identically. The evidence now folds over every candidate
  home (profile, runner, root) with one bounded retry of an unreadable db. When no
  home can answer, the face fails CLOSED — the pair is dropped and the skipped
  gate is typed as `dispatch.warn`
  `kind=resume_override_strip_skipped reason=probe-unavailable` beside the drop —
  but ONLY where the runner's own spawn-ledger proves it already dispatched that
  EXACT title: the `child` row records the `attempt` and the gate matches `skey`
  AND `attempt`, because the dispatched title is `{skey}#a{attempt}` — a `#a0`
  row never vouches for the `#a1` a schema-correction re-drive creates, and a
  row without the field proves nothing; a re-drive, a runner restart, or the
  convoy of a titled create landing after the client gave up all leave a row for
  their own title.
  With no such row this is a first creation and the pair rides the authored argv
  byte-identical: an unreadable or missing db — definitive absence — never
  silently re-routes a create. Closes est-orcj9.596.

- Steer refusals and reasons reach the caller, not only the ledger (est-sy342.81).
  (1) When an amend moves the graph revision while a steer push is in flight, the
  `graph_revision_stale` refusal now carries a `note` naming the one inference the
  caller needs: a push was tried and the line was NOT queued, and a timed-out push
  MAY already have reached the live child (the CAS refusal itself is unchanged —
  nothing lands). (2) When a push is tried on a running child and does not deliver,
  the queued reply appends `push tried, not delivered; push_reason: <reason>` — the
  reason previously rode only `events.jsonl`. On a TIMED-OUT push the reply instead
  says `push timed out — it may have reached the live child (a repeated line is
  harmless)`: a timeout is the one outcome that may also have landed, so the reply
  must not claim the line vanished. (3) A gateway stale-generation refusal
  (`session_authority`'s named floor, allowlisted for the cancel pass by #874) is now
  pinned to arrive on the steer face as the named `stale_generation` reason instead
  of the generic `transport_error`, and an RPC refusal carrying an UNLISTED code is
  pinned to stay `transport_error` — membership, not shape. (4) The accepted-path
  test now asserts the outgoing steering text verbatim at the wire: the RPC carried
  method, target, generation and bound, but a push that dropped the text stayed green.

- The scheduler pass's terminal-verdict leg re-passes on the pass's staleness
  predicate ahead of EVERY terminal verdict (est-sy342.57). A worker that
  retired after the scheduler pass's ready/re-pass check but before the
  terminal liveness read left the pass holding a stale unsettled read of a
  lane whose final record was already durable, and any verdict drawn on it —
  abort, `blocked by failed`, the face pump, `done`, or the `graph stuck`
  fall-through — could close the run over a committed done; the
  complementary stale-window on the terminal-verdict side of the #827
  launch-window fix. The re-pass uses the pass's ONE staleness predicate: an
  id live at its own pass-head sample that is no longer live while its read
  stands unsettled. Re-passing on any absent id whose record re-reads
  settled would not do — the rework pass deliberately writes `running` over
  not-live settled ids while a face is open, and on an un-advanceable face
  that predicate hot-spun the pump past the #804 mf1 bound. A crash-retire
  that never committed re-passes once on the pass where it retires and falls
  through to the ordinary verdict on the next, and each retirement consumes
  at most one re-pass.

- test+docs: hardening batch 3 — the scripts-dependency gate knows guards, the dead-end pins pair exactly and retry once, the amend walk is told from its estimate, and the proctree fan-out has a real-process witness
  - `tests/test_package_source_only_756.py` replaces the SCRIPT_REF spelling
  scan with a dependency check that parses each shipped test and resolves a
  `scripts/` join only where the reference is reachable at runtime: a join
  inside a `.git`-checkout-only branch is no longer claimed as a dependency
  (the #884 false positive), while an unguarded reference to a missing
  script fails whatever the parentheses. The in-file pins carry the #884
  spelling verbatim — the inner wrap `(ROOT / "scripts") / "x"`, which the
  old scan cannot match — so reverting this check to the spelling scan turns
  the gate red on the case that discriminates, not only on one main already
  flagged. Both directions are pinned in-file.
  - The dead-end wake witness now pins the exact (pruned, decided_by) pairing
  on the `run.blocked` payload (`tests/test_fail_closed_f1w4u.py`), and
  `tests/test_dead_end_names_pruned_sy342_56.py` gained a
  first-miss/second-success leg: when the sink rejects the first POST, the
  terminal grace re-drives the SAME Idempotency-Key and the identical
  dead_end pointer, asserted on both recorded requests.
  - A new native Linux regression, `tests/test_proctree_nonleader_40zxg24.py`,
  walks a real process tree: a helper spawns its child from a NON-leader
  thread and the /proc subtree walk must find it — the fan-out over every
  tid that every one-tid fake walk test could silently drop. Hosts without
  `/proc/<pid>/task/<tid>/children` skip.
  - `docs/measurements/amend-journal-scan-latency.md` labels its pass counts
  as estimates derived from the measured median pass time (the watch checks
  its deadline only after a complete pass and can start one final pass
  after the poll sleep), keeping the recorded no-cursor decision; T14 now
  asserts the amended graph's committed RESULT (an amend-only node) instead
  of bare `WORKFLOW_DONE`, which would have closed green over a lost amend;
  and the standalone shelf-isolation audit names the missing YAML parser in
  its S4 failure detail when the positive control falls to the scratch root.
  Zero production hunks: wf.py, wfcommon.py, __init__.py, wake_native.py and
  notice_spool.py are byte-identical to origin/main on this branch.
  (est-sy342.87, est-sy342.88, est-sy342.91, est-40zxg.24, #903)

- Lane delete-fence: workflow children can no longer delete operator state with a relative path
  The plugin registers the core `pre_tool_call` hook and, for workflow-sourced
  sessions only, refuses a terminal command whose delete verb (`rm`, `git clean`,
  `find -delete`, `shutil.rmtree`) carries a `..` chain, a wildcard, a shell
  variable, or a home-relative target, or resolves outside the node's own writable
  root. The gate is the SESSION, not the process env: on the gateway-served route
  the hook runs inside the one gateway process, whose env carries no
  `HERMES_WF_*` pins, so it resolves the hook's `session_id` through the same
  title join the metrics path uses (the sessions row titled
  `wf:<run_id>:<node>[:<i>]:<tail>#a<attempt>`) to the run dir and the node's
  work dir; the runner's spawn pins (`HERMES_WF_RUN_DIR`,
  `HERMES_WRITE_SAFE_ROOT_EXTRA`) ride as a second source for CLI-spawned,
  non-gateway children. An unresolvable session rides, so the operator's own
  session is never fenced, and a `background: true` call is refused by the same
  law. The refusal names the writable root and the offending target so the child
  self-corrects. The gate is a text-matching guard over shell prose, not a
  sandbox: parse-ambiguous shapes fail open. Closes est-sy342.74.

- test(fanout): the quorum-slack leg forces its interleaving instead of racing for one
  `tests/test_papercuts_0922b.py`'s `quorum: 1` wave ran two fake children with
  the same model latency, so which lane settled first was a coin flip: crash-first
  books `failed_items=1` (the intent), success-first fires the explicit-quorum
  drain-0 SIGKILL and the not-yet-crashed child is by law a cancelled lane
  (sprint101 #7), so the same `done` node reads `failed_items=0` and the leg goes
  RED. That is the twice-recorded hosted flake — forge ledger 708/shard-13 on this
  file, and forge run 686/shard-12 on `tests/test_fanout_ui.mjs`, which
  regenerates this producer with `stdio: 'inherit'` and normalises the cancelled
  row away from `failed`. The leg now forces each interleaving — crash-first by
  serial admission (`item_concurrency: 1`, structural, no clock involved),
  success-first by a crash dwell bounded 17x beyond the worst success-leg wall
  measured under a 9-to-1-core rig — plus a negative control that authors
  `quorum_drain_s` so the in-flight crash LANDS as a failure and the cancel arm
  cannot pass for the wrong reason, and a census stating the schedule-invariant law
  the single bet was aiming at: a quorum-slack wave commits `done`, keeps every
  row, and books exactly one loss. Production is untouched: forcing the
  intent-shaped schedule on the unmodified assertion turns `main` green, so the
  scheduler is coherent under both interleavings and the timing bet was the test's
  own. (est-sy342.93, #906)

- A pinned route that contradicts its own alive-proof AFTER the node completed
  no longer throws the work away: the `done`/`partial` record rides on with the
  challenge stamped verbatim as `route_challenge`. The void is PER RECORD, the
  note: the def's `route_verified` proof stays (a fan-out commits every item
  through one shared def), so a re-drive re-fires the same note and every
  contradicted item gets its own `node.route_challenge` event, fan-out items
  each tagged with their `index`, carrying `error_class=route_unavailable` so
  the stale-receipt sweep still sees the route family. `billed_models` still
  lands on a challenged record. The pre-spawn face — a dead pin or
  fallback-ladder answer refused at submit, the post-admission substitution
  refusal, the expressibility refusal — stays fail-closed and byte-identical,
  and `require_route: false` is untouched. (est-orcj9.290, #907)

- The notice spool's offer check->write (busy scan, dedupe read, cap count,
  entry write) is now one critical section, so a drain worker and a forced
  inline drain offering the same tid can no longer leave two spool entries
  for one instance. The offer-time sweep's fold wake is hard-bounded
  (OFFER_FOLD_DEADLINE_S, default 10 s): a fold that outruns the bound stays
  pending and re-drives at the next door seam instead of pinning the drain
  worker past its join bound, and the deterministic fold Idempotency-Key
  collapses the late landing with the re-drive into one owner turn. A grouped
  digest line (2+ notices from one run) now carries the newest terminal
  notice's text, so dead_end/failed_delta pointers survive grouping. The
  batch suite gains the composition legs the #893 re-review demanded (drain
  settles a spooled cascade record, hold-entry strike ignores `spooled`,
  terminal ladder exempts the spooled carried tid — mutations M1/M2/M3 die
  on exactly these legs), a forced worker/forced-drain interleave proving
  one entry per tid, and a bounded-fold leg proving the aged entry re-drives
  fail-open and settles exactly once. (est-sy342.92)

- docs(changelog): carry the corrected pre-Popen stop/kill wording into the folded 2.5.1 entry
  The v2.5.1 fold (#904) consumed `changelog.d/874.md` before this PR's pre-Popen
  wording correction (est-sy342.89 item 2) landed, so the folded `## 2.5.1` entry
  still lumped that lane into the refusal list that reports "dial nothing and say
  so". The shipped reply for a pre-Popen marker is the byte-identical no-child
  note: no dial and no added explanation. This PR merges main forward, accepts
  the fold's deletion of the fragment, corrects those two phrases in the folded
  entry — a factual docs fix to the shipped note, no other CHANGELOG hunks — and
  re-pins the DOCS witness to read `changelog.d/874.md` when it exists and that
  one folded bullet otherwise, so a release fold can never silently lose the
  wording again. Test and docs only; zero production hunks.

- Workflow spawns are now preventively spaced and the transient retry ladder
  jitters (est-40zxg.22). At the ONE gate point (`_door_gate_wait`, before
  Popen and before the seat acquire), every spawn that carries a titled
  create reserves its start through one monotonic stamp file in the existing
  seats dir, flock'd and shared across runner processes: no two titled-create
  spawns START closer than `WORKFLOW_SPAWN_SPACING_S` (default 1.0 s, sized
  from the measured healthy create; 0 or negative restores the blind pass
  verbatim; `WORKFLOW_DOOR=off` bypasses with the rest of the broker). The
  reservation is taken as the LAST act before admit — every pass route of the
  gate (the green/unknown blind pass included) pays it, so a park on the
  run-wide create hold cannot re-converge spawns spacing separated and a
  spawn the door refuses never books the pool a slot.
  The gate never holds a seat and fail-opens on any error — corrupt, missing,
  far-future or unlockable stamp costs a blind pass, never a blocked spawn —
  and a wait the node wall cannot afford (same 15 % respawn reserve as every
  other door park, counted from what is left when the parks are done) spawns
  blind. The paid wait rides the run ledger as one
  `door.spacing` event with `spacing_ms`, so the knob retunes on data.
  A quorum cancel that lands while a lane is parked at the door now carries
  the same quorum-moment evidence a killed running child carries (the door
  relabel records the never-launched snapshot rather than cancelling silently).
  In `_retry_sleep`, both transient (non-rate-limited) branches — the default
  exponential policy and an explicit fixed schedule — now draw uniform around
  their rung with band half-width at least one titled-create duration (floor
  4.0 s; measured create p90 4.5 s), so same-attempt-number sibling retries
  never share a delay and cannot re-converge on the gateway's create lock;
  every draw stays inside the schedule's own bound, so the persisted
  retry-window deadline (est-9ceqc) keeps its promise. The rate-limited
  jitter is untouched. One knob, one new file in the seats dir, no second
  gate point (910).

- A wall-killed attempt no longer leaves its OWNER-SIDE turn running. The
  runner's kill sites — the wall-timeout branch (at the bank), the tree-kill
  legs of the #61 audit and the term-kill pass that fires before the first
  signal — now dial the merged `wake_native.cancel_attempts` for the dead
  attempt's canonical session (attribution by the spawn record's own `skey`,
  and every open row of the run on the term leg), so a gateway turn cannot
  outlive the CLI that delivered it or the runner that spawned it. Both retry
  ladders gate the next attempt's spawn on PROOF the turn ended — an idle
  readback from the dial (the dial's `stale` verdict is about the fence, not
  this row, and never buys the gate), or no `api_call_count` delta across the
  bound (default 60 s, run knob `owner_turn_proof_s`) — and the proof rides
  the retry's spawn record (`node.retry` event, the `attempts_log` entry, and
  the merged record). A
  turn whose end cannot be proven REFUSES the re-drive typed
  (`retry_refused: owner_turn_live` / `evidence_unreadable`, the
  lane_wreckage shape): the original death class rides, the retry budget
  stays unspent, and no second writer ever enters the lane. Honest absence
  (no state.db, no open row) re-drives exactly as before, stamping no
  claim. Regression: `tests/test_wallkill_owner_turn_sy3425.py` — eleven
  in-process rows plus three subprocess rows whose fake child holds the turn
  open past its CLI's death behind a double-forked holder (G runs the
  no-re-drive wall death against a cancel-honouring fake gateway).

- #692 slice 3: the engine gains its batch launch as a door verb — `dispatch`
  sits beside run/kill/steer/redrive and admits an `items` list through the
  SAME admission path `run` uses (validation, params contract, route
  enforcement, lane dedup under the lane flock, durability proof, detached
  spawn): a consumed admission is an ordinary run in every read surface, and
  the batch layer adds only template materialization and one bounded wait.
  Each item materializes its run_context from `run_context_template`
  (`{item}`/`{item.field}` placeholders; an impossible ask refuses THAT item
  typed, never the batch) and answers one typed row —
  `admitted` / `held` (`door-wait` vs `seat-wait` vs `dedup`, with the
  incumbent) / `refused` — so pressure is data, never a doomed batch. By
  default a red door parks ONCE inside the existing admission gate
  (`_door_gate_wait`, bounded by `wait_s`, default 120 s, capped 600 s — its
  own park/re-read/probe laws, never a second scheduler; the park and the
  pressure reads run in a short-lived `wf.py dispatch-gate` child, so the door
  never imports the runner and a dead probe is a typed refusal, never an
  invented `admitted`); `no_park:true` is the fan-and-report shape for external
  schedulers. Per-item lane keys derive
  as `<team>/dispatch-<graph-slug>-<sha12-of-item-key>` so a re-dispatch of
  unfinished work dedupes to the incumbent; `lane_key_template` overrides and
  the empty string opts out. Parked batches leave a one-day-TTL events dir
  under `<runs_root>/dispatch/`, swept by every call. CLI:
  `wf.py dispatch <spec.json>`.

- A gateway disconnect on the death of a workflow child is now a typed
  lifecycle fact instead of `unknown`. The core's two markers split into two
  classes: `not_sent` ("nothing was sent" — the refusal preceded the socket,
  so the transient ladder may re-drive it under the unchanged affirmative
  `api_calls == 0` join) and `viewer_disconnect` ("do not resend the work" —
  a turn is in flight AT the gateway while the viewer died, so the death is
  terminal at the first attempt and sits outside both retry ladders). Before
  a `viewer_disconnect` death commits, the runner settles that exact session:
  it resolves the gateway row through the spawn-title join, dials #874's
  canonical session-cancel (`wake_native.cancel_attempts`; its receipt pair
  is terminal settlement), falls back to a control-socket session interrupt
  when the endpoint died with its viewer, and waits a bounded readback for
  the row to read terminal. The outcome rides the node record as
  `gateway_settlement` (`session_id`, `phase`, `settled`, bounded reason),
  so a re-drive reads the settlement truth the word "unknown" used to erase.
  Both classes type off the sentence itself, wherever it sits in the merged
  capture — including the installed core's real death print, the
  `Error: <message>` line its oneshot failure path writes (an `Error:` line is
  never a machine marker line, and the `hermes -z: agent failed:` prefix it
  would have to ride does not exist in the shipped core). (est-orcj9.129).

- Adds tests/test_agent_goal_placeholder_warnings.py — direct behavioral pins
  (R6) for `agent_goal_placeholder_warnings`, the non-fan-out goal lint that at
  tip `21c21a16` had zero direct references under `tests/` and coverage only
  end-to-end through the door (`tests/test_goal_placeholder_door_warn.py`). The
  scan now answers for its own contract: one advisory `{node, field, msg}` row
  per offending plain-agent goal (untyped nodes included, the implicit-agent
  default) with the token run deduped in first-seen order, the engine handles
  `{item}`/`{index}` flagged because `fanout=False` has no `fmt_goal` pass in
  front of the text, prose braces and the `{run.KEY}` binder surface kept
  silent, fan-out and non-spawning nodes skipped, graph-object and node-list
  inputs agreeing, and a never-raises tolerance over non-list, non-dict and
  non-str-goal inputs. Stdlib-only, serial, auto-discovered by the suite; zero
  production lines touched (est-7o1pw).
  Tests: tests/test_agent_goal_placeholder_warnings.py (12 checks, exit 0).

- Rework loop: a downstream node no longer escapes the freeze while the carrier's HOLD commit sits unstamped (est-sy342.107)
  `_rework_pass` opened the loop face — and with it the cone freeze — only once the
  carrier's lane had left the live ledger (`not live_ids.get(nid)`). `_drive` commits
  the record and pops the ledger after, so a scheduler pass whose liveness sample
  lands in that gap reads the review DONE-with-HOLD while its lane still reads live:
  no face, no freeze, and the same pass's ready pick releases the target's cone onto
  the provisional verdict (main CI 48269812388 red exactly this way: a downstream
  spawned once during the loop and again at settle). The freeze now applies at the
  guard trip, before the face exists. It is self-healing by construction: `states`
  re-derives every pass, the face opens when the pop lands, and a standing HOLD
  (exhausted stamp) never freezes. `test_rework_loop_459` gains leg 6, which parks
  the review lane inside the gap past three scheduler polls — red on the window,
  green with the freeze — and legs 1/5 now read the engine's own `node.started`
  ledger, so an early release attributes itself on any runner. Closes est-sy342.107.
## 2.5.1 — 2026-12-09

- ci(speed): CI lanes split by measured cost; the join job stops re-running the shards
  Measured over 23 completed CI runs (20 with full step data: 160 shard lanes,
  20 joins) and per-case timings from two full passes (546 and 545 cases): the
  required check ran 17 min median / 25 min max on ~73 runner-minutes per pass.
  `suite.py --shard I/N` now weighs lanes with the repo's own per-case timing
  manifest (`tests/timing.json`, whose generator is `scripts/timing_observe.py`)
  using greedy longest-processing-time, so no lane inherits two fat tails — on the
  measured pass the worst lane drops from 659 s of case time to 391 s with the
  union and serial-within-lane laws untouched. A missing, unparseable or
  under-covered (60 % floor) manifest falls back to the historical position slice
  and names the reason on the banner; an unmeasured case is charged the manifest
  median, so a new test is never free. Ledger rows grow `s` (case wall seconds;
  `test`/`exit`/`log` keep their meaning) and the merge reports each lane's
  measured case-time and skew, so drift in the split is a number on the join log
  rather than a mystery; refreshing the manifest stays the generator's job because
  that is where its raise-citation law lives. The join job's `Lane trio`
  (153 s median) and `Runtime docs dead-reference lint` (24 s) are deleted as
  duplicates of in-lane coverage — the trio is what
  `tests/test_11_integration_{crash_resume,lane_supervisor,golden}.py` already
  execute, and the docs lint bites inside `tests/test_docs_lint.py` leg (1) — and
  with them went the join's pinned-core clone and install, which nothing left
  needs. `hermes plugins validate` (47 s) left the lanes for its own
  `plugin-contract` job beside them: eight lanes were paying 47 s each for one
  verdict that is a pure function of the checkout. The fan-in demands that leg's
  conclusion by name, so the required check still goes red when it fails. The
  pinned-core clone and install STAY per lane — measured the hard way: the first
  fold cut them too and red exactly the 16 of 552 cases that need the core or the
  `hermes` executable it installs (pass 47982248943), so the core is the suite's dep
  floor rather than a convenience, and a shallow clone is no substitute (depth-1 by
  tag and by SHA measured slower than blob:none, 67.1 s and 76.3 s against 59.6 s,
  the fetch being network-bound). The per-file
  hang backstop moves 180 s to 240 s (1.5x the observed worst case, from the same
  retime law est-jggzt applied when it set 180), because the cap had drifted to
  88 % of a case that passes. Balancing the lanes also put eight fat integration
  lanes under the runner at once, which caught a race the reload-observation case
  had been hiding: its fake runner slept a fixed 0.15 s before reading the
  `restart.request` its amend wrote, so a loaded pass could wake it after the door
  had already written the NEXT amend's marker (wrong identity) or before this one
  landed (ENOENT in a daemon thread, one red case, no named reason). It performs
  the consume at the door's own `_resume_after_action` seam — after `graph.json`
  and `restart.request` are committed, before the journal is scanned — so no leg
  sleeps and no leg bets on the scheduler. The balanced lanes also surfaced a
  second race: `test_fan_create_retry_scf34.py` lapsed its storm in the seats
  ledger but not in the run's own `retry-window.json`, whose live deadline makes
  the boot wait it out before its first spawn, so the phase-B drive paid a backoff
  wait the leg's premise said was over (measured live at +40 s; aged on the one
  premise, the drive costs 1.3 s).

- docs(release): the cut-lap checklist gains the **fold-merge gate** — every
  merge a cut issues (the release PR and every train PR folded into the cut)
  rides `scripts/release_merge_gate.py`, never a hand-written merge PUT or
  `gh pr merge`. The gate's marker read refuses zero-comment folds at the
  exact head, and its PUT keeps the source branch, making the repo's
  no-delete convention the API default instead of a remembered flag. Bought
  2026-12-08 on the v2.5.0 train: `#855` and `#856` folded ten seconds
  apart with no peer marker and `--delete-branch` on both (the pf#67 class,
  recurrence on the fold legs after est-clrlx gated the release-PR leg).

- Steer delivery: `workflow steer` on a node with a verified live child now pushes the
  text through the gateway's `session.steer` RPC — the gateway accepts it into that
  session's running turn and the text joins the turn at its next tool-result boundary,
  instead of waiting for an inbox pull the child may never make (a child parked in a long
  tool call, or one that never calls the inbox, previously saw steering text only at its
  next spawn). "Verified live child" is the identity law's process-proven result: a pid,
  alive, carrying the launched title in its argv — the runner's pre-Popen launch marker
  proves no process and takes the queue path. The push fires only when that title
  resolves to exactly one open session row in the seat's state.db, carrying a
  `runtime_generation` to steer against; it runs outside the graph lock, bounded at
  15 s, and never raises. Delivery is the gateway's own answer, nothing more:
  `status: queued` with the sent generation echoed back (`redirected` belongs to
  `session.redirect` and is never accepted); every other reply — rejected, a voice-stop
  reply, a malformed or generation-mismatched ack — queues. A delivered line logs
  `steer.delivered` (node, chars, session id, `ack: queued`) and is NOT also written to
  the inbox — one mechanism per line, so it can never bake into a later spawn as well.
  Anything the push does not deliver queues exactly as before (`steer.queued`, same row
  shape, same lock, same revision check) and now names why: `push_reason`, plus
  `push_timed_out` when the push may have landed anyway (a repeated steer line is
  harmless, a lost one is not). Every refusal — unknown cmd, no such node, gate,
  terminal run, settled node, stale graph revision — still runs before any delivery.
  The `steer` action-verb help and the `node` param help now tell this story instead of
  the old inbox-pull claim.
  Pinned by tests/test_steer_push_sy3426.py (transport rows run the real
  `wake_native.steer_push` against a fake gateway client below it); live-proofed by
  steering the lane's own fix session mid-tool-call (est-sy342.6).

- Hardened witnesses ship as regression locks: the parked-lane-kill witness (PR #848's) now calls the re-drive storm within seconds instead of sitting out its wall, and reaps every process it started from a `finally` path on success, failure and timeout — custody rides a test-minted exec-time identity (an env token the witness scans the process table for), so a child launched before its ledger record cannot hide from the cleanup, and the kill observation anchors before the request so a row committed mid-call cannot fall in a discarded gap. The amend wave (PR #845's) gains a goal-only stale-lane leg (timeout rides unchanged, the amended goal answers at once, the stale log stays hot to the wall), a leg proving an ADOPTED child still earns its one `node.extended` (`adopted: true`) after its definition is amended — the no-extension rule belongs to the normal spawn pump only — and runbook pins that quote the full shipped clauses instead of one keyword each (the folded release note is prose and deliberately not word-pinned). The compact-clock fold (PR #842's) gains equality legs at the fold function itself: nested int `1` vs boolean `true` never folds; object member order always folds, losslessly. Test-only; no shipped behaviour changes. (est-sy342.78, est-sy342.75, est-sy342.72)

- fix(engine): a spawn record is verified against the session title the child was
  LAUNCHED with, never one re-derived from the record's cumulative `attempt`
  (est-sy342.60). The runner launches `--continue <skey>#a<N>` where `N` is
  `run_child`'s attempt parameter, and a re-drive that mints a fresh session key
  (the transient ladder, the bounded re-drive, an amend re-fire) restarts that
  parameter at 0 — while the record's `attempt` counts every spawn and never
  resets. The live-child half of the verification law rebuilt the title from
  `attempt`, so a re-fired lane was searched for as `<skey>#a2` in the argv of a
  process launched `<skey>#a0`: the skey-in-cmdline PID-reuse guard found nothing,
  a genuinely live child read dead, `status` showed the node pending, a pure-append
  amend listed it under `will_reset_running`, `steer` promised the line for a
  future spawn instead of the running child, and the fan-out ADOPT-NOT-RESPAWN seam
  would re-launch the live child instead of adopting it — a second writer on the
  same work. The title is now read out of the record's own `spawn_cmd` (the exact
  argv handed Popen, in list or string form), with the old rebuild kept as the
  fallback for records from run directories that carry no `spawn_cmd`; the
  zombie check and the argv-membership guard are untouched, so a record naming a
  title the live process does not carry is still no identity, and `_active_spawns`
  still publishes the stored key beside the verified title rather than in its
  place. A live runner's own hot reload was never the exposure — the scheduler's
  anti-relaunch rule is its per-process `_live_ids` lane ledger, not the spawn
  record — and a runner-subprocess row states that either way: a re-fired lane
  rides a mid-flight reload on exactly one spawn per re-drive and commits its
  answer. Witnessed by tests/test_spawn_identity_title_sy34260.py.

- The admission door's red branch no longer launders its own stale arm into a terminal death
  (est-sy342.59): the red park is shorter than the storm window and the outcomes that armed the
  red are the parked spawn's own, seconds old, so the once-re-read door was red BY CONSTRUCTION
  and every retried create died `door_wait` whatever the retry budget (field 2026-12-07: two
  burndown runs, three nodes each, one real create each). The re-read now decides by whether a
  NEW storm outcome landed DURING the park — `door_view` gains one datum PAIR,
  `storm_newest_ts` + `storm_newest_count` (the newest in-window convoy|create_failed stamp
  and how many rows carry it; honest nulls when none), compared against the gate's own pre-park
  read, so whole-second ledger stamps are never cut against a fractional clock.
  A still-live storm keeps the typed refusal verbatim; a red armed only by the old outcomes
  aging passes the spawn as a PROBE (one `door.probe` event beside the `door.park` fields).
  Consecutive probe passes of one runner process are spaced >= 1.5 s so a run's retried creates
  never share a start second, and the spacing wait rides the ratelimit-park law with the same
  15 % respawn reserve — cut against the wall ELAPSED since the gate call began, and only a
  committed pass moves the shared slot (a probe refused for lack of wall never makes the next
  one wait behind a pass that never happened). A probe that can no longer fit the node wall
  gets the honest typed refusal now, never an open-ended pause. The create-failure hold
  (est-sy342.34), the amber pause, the zero-park refusal, the cancelled returns, the fail-open rule and WORKFLOW_DOOR=off
  are untouched. Pinned by tests/test_door_red_probe_sy34259.py (red on main, including the
  three-simultaneous-deaths end-to-end shape against the fake child).

- ci(timing): refresh the case-time manifest from the first weighted pass
  `tests/timing.json` regenerated by its own generator against a cited run —
  `python3 scripts/timing_observe.py --run-id 47996905710 --cite-run 47996905710`
  (pass 47996905710, `TOTAL 555 FAIL 0 (merged)`, the first green pass on the
  cost-weighted split #854). Rows 545 -> 555, coverage of the discovered case list
  0.977 -> **0.995**: the 13 cases that landed with v2.5.0 are now weighed instead
  of charged the median, and every raise is against the named run, which is the law
  `timing_observe.py` carries (a weight may rise only against a cited run, so one
  loaded lap cannot inflate every later plan). The plan the split now derives is
  402 s per lane against the pass's measured 341-437 s (skew 1.28x reported on the
  join log — drift in the split is now a number rather than a mystery, and this
  refresh is that number being driven back down).
  Also corrects #854's own changelog fragment, which still described the first
  cure for the reload-observation race (a bounded wait on the marker) rather than
  what shipped in the same PR (the fake runner performs its consume at the door's
  own `_resume_after_action` seam, so no leg sleeps) and the second race the
  balanced lanes caught (`test_fan_create_retry_scf34.py` phase B lapsed the storm
  in the seats ledger but not in the run's own `retry-window.json`, so the drive
  paid a backoff wait its premise said was over — measured live at +40 s, aged to
  a 1.3 s drive).

- feat(door): bound the terminal status/wait payload; point the largest node outputs over WORKFLOW_STATUS_BUDGET
  A terminal `status`/`wait` answer used to ship every committed node output
  inline, and the harness that carries the tool result to the calling agent
  replaces any result over 100,000 characters with a 1,500-character preview
  (hermes-agent core `tools/results.py`, `DEFAULT_RESULT_SIZE_CHARS`) — so on
  a run with a large harvest the caller lost the whole answer, the small
  verdict outputs it branches on included. Measured on this estate (302
  finished runs): the answer is under 60 KB for 95% of runs, but 10 exceed
  100 KB and the largest were 254 KB, 744 KB and 844 KB, of which all but
  ~5 KB is node outputs.
  The caller now sees a bounded terminal answer. A terminal answer at or under
  `WORKFLOW_STATUS_BUDGET` (int chars, default 80,000 — the 100,000-char
  harness ceiling less 20% headroom for whatever the door wraps around the
  returned dict; one env knob read fresh on each call, a missing,
  non-positive or invalid value failing closed to the default the same way
  `WORKFLOW_AMEND_RELOAD_WAIT_S` parses its bound) is unchanged on the wire.
  Over it the largest node outputs are replaced by the same pointer the
  non-terminal slice already uses — biggest first, ties by node id ascending,
  the `result` echo's node only last when the rest cannot fit, and only
  outputs bigger than their own pointers, which the caller could never lose —
  and a top-level `output_budget` receipt names `limit`, `payload_bytes` (the
  size of the default answer before any output was pointed; the full-detail
  answer is not compacted, so it can be larger) and `pointed`. The answer you
  receive, receipt included, fits whenever pointing can get it there, so an
  answer may go over the budget only once every shrink pointing offers has
  been pointed; an over-budget answer with nothing pointable carries no
  receipt. Nothing is ever silently truncated — an output ships whole or
  pointed whole — and `detail="full"` ships the bytes inline with no receipt.
  The budget is measured on the default answer as the door returns it, after
  the compacted-clocks fold at its historic place, with the receipt's own
  bytes reserved. A declared result node's output stays inline against a
  large sibling; when the result node itself is pointed its `result` echo
  carries the same pointer dict as the node entry's `output`, so one reader
  path handles both, never `output: null`. `done`, `partial` and `failed`
  outputs are treated alike.

- A redriven run now recovers a gate that had timed out, and the timeout says why. The door's
  re-park anchor (bd_2026-11-13-oaro) exists so a still-LIVE park stays honest — a pump pass or a
  restarted runner must never buy a fresh window — but the parked mirror was consulted
  unconditionally, so re-entry over a park the timeout arm had already ENDED inherited an expired
  wall: every redrive re-committed `gate.wait_timeout` in the same second with zero probes and no
  `gate.parked`, and the fresh empty probe face overwrote the only stderr tail the node record
  held. Four research rooms on 2026-12-06 died that way and stayed unredrivable until the gate was
  edited. The mirror's own `state: "timeout"` stamp now marks an ended park (its watchdog clock
  too), so re-entry starts a fresh window, takes `attempt` back to 0, logs `gate.parked` as for any
  first park, and probes again. Re-entry over a live park keeps its window, its attempt count and
  its watchdog clock, and now also seeds that pass from the mirror's probe evidence, so a park
  whose later pass dispatches nothing still names its own probe at the wall — and nothing is
  carried across a redrive. A check gate that dies on its wall now names its probe's complaint in
  the operator's face: the node error ends with the last probe's exit code and ONE bounded line of
  its stderr (the last non-empty line, with every invisible character — control, format,
  surrogate, private-use, unassigned, line and paragraph separators — folded to one space BEFORE
  the cut, so the 160 characters count what the operator actually reads), so status's
  `failed_nodes` row
  reads `wait: timed out after 12s (check, attempt 3); last probe exit 1: seeded-research phase
  failed: NotFoundError provider=research-fast`. A gate that ran no probe and a timer (`wait_s`)
  gate keep today's text; the `gate.wait_timeout` event stays a small counter row, because the
  event read model tails `events.jsonl` at 64 KiB and a fat tail there evicts lifecycle history.
  (est-sy342.62, est-sy342.63)

- fix(engine): the notice ledgers are atomic and the seen-id ledger is capped
  (est-sy342.64). `docs/notice-ledger.md` already stated the law the code did
  not meet — every notice file is written tmp + `os.replace`, and the seen-id
  ledger holds `NOTICE_SEEN_CAP` = 200 ids. Five sites wrote a notice final
  path with a direct `write_text` instead: the four `notice_drop.json`
  read-modify-writes (the miss append, the settle flip, the ledger reconcile,
  the terminal abandonment) and the `notice_route.json` admission stamp. A
  reader could therefore see a half-written marker, and the runner already has
  several writers of those files inside ONE process — every `_sched_ex` lane
  thread commits a failed node through `save_node` → `_notify_node_failure` →
  `notify` while the scheduler pass head runs the drains — so two threads could
  clobber one tmp file before either replaced it, or lose the row the other had
  just appended mid-fold. All five writes now go through the existing
  `_notice_write` helper, whose tmp name is per thread as well as per process
  and whose encoding is explicit utf-8 (a C-locale runner cannot lose a marker
  to a `UnicodeEncodeError` that its own fail-open net would hide); the four
  `notice_drop.json` transactions hold ONE narrow module lock over the file
  transaction alone — no transport, no stdout emit and no events.jsonl append
  runs inside it, so a stuck report channel cannot queue another writer behind
  it — and every write stays fail-open: a marker that never landed names
  nothing, as before, and a faulted write cannot strand the lock. The seen-id
  off-by-one is fixed: the old expression sliced the tail to the cap and
  prepended the new id outside the slice, so the steady state was 201; the
  whole list is capped now, newest first, so 300 distinct identities leave
  exactly the newest 200. Witnessed by tests/test_notice_ledger_sy34264.py.

- The two spawn-identity CI witnesses no longer share process ownership with a reader thread
  (est-sy342.80, est-sy342.79). `tests/test_lane_kill_parked_orcj9161.py` MINTS its custody token
  instead of adopting one from the environment, so a wrapper that presets the variable survives its
  own witness (under adoption the witness SIGKILLed its own host, rc -9); the launch-before-record
  interleave is now proven structurally — the ledger path is a directory, so the append can only
  fail and the runner's OWN role-filtered `spawn.ledger.error` (`role == "child"`) is the evidence —
  behind a launcher hook that carries ONE deadline for the gated append — a missing latch is an
  explicit failed witness and the child row is never attempted — with the parent waiting, under a
  bound, for the runner's own child-role error before it freezes the runner, and the frozen-runner
  leg reports the real `TimeoutExpired` it caught and asserts the wait consumed its bound.
  `tests/test_spawn_identity_title_sy34260.py` holds its
  cross-namespace flock with one owned, childless `fcntl` child behind a bounded ready gate (the
  `flock <lock> sleep 120` wrapper forks on this seat, and the sleeper outlived the wrapper still
  holding a lock whose run dir was already deleted), drives each real runner from ONE owner that
  writes its output to a named file inside the private fixture root — no reader thread, no
  `communicate()` waiter, no group lookup or group signal on a historical pid — and its cleanup
  claim is handle-based plus OBSERVED, with no whole-table token census left in the file: the
  driver walks the kernel child lists of exactly the handles it still owns and has not reaped,
  validates candidates by exec token while that authority is live, waits under a bound for the
  observed pids, and proves each holder's ORIGINAL lock immediately acquirable again. Holders
  carry a bounded private lifetime: a stdin pipe that EOFs when the fixture dies (even under
  SIGKILL) plus a self-alarm, so a death without atexit still leaves nothing behind. It gains
  the second re-drive trigger: a failed node amended with
  `act_amend` through the door, where `graph.reloaded` must name the revision THIS reply returned
  before the fresh `#a0` is read LIVE at `attempt: 1` with no extra runner launch (the optional
  `door_wait` case stays out by the earlier closing ruling), and its metrics row now seeds two
  distinct `sessions` activities so the join proves WHICH title won instead of that something was
  live. The historical-PID control re-executes the file as a child that fabricates handles and
  drives the REAL teardown with `os.kill`/`os.getpgid`/`os.killpg` and the children-walk recorded:
  the finished holder's pid and a reaped entry's recycled foreign pid are neither walked nor
  signalled, and every delivered signal targets a registered handle. Test-only — no production byte changes.

- `wfcommon.config_lite_lookup` (the YAML-lite scalar scan behind
  `workflows.max_seats` and cron_bridge's tick schedule) is now pinned by a
  hermetic unit test, `tests/test_config_lite_lookup.py` (est-ckvki). The six
  pins: quoted scalars return bare for both quote forms; an inline ` #`
  comment is stripped before parse; an indent-0 line sets the section and
  only indent-2 keys are candidates; an empty scalar does not return, so the
  first non-empty match wins; a missing or unreadable `config.yaml` reads as
  `None` and never raises; blank lines and full-line comments are skipped
  without resetting the section. The test isolates `hermes_constants` in
  `sys.modules` and re-points `HERMES_HOME` into its own tmp tree, so it is
  green under CI's importable core and under the suite's forced
  `tests/.suite-home` alike.

- The asks166 version-handshake fixture is now repeat-safe (est-sy342.86).
  `tests/test_plugin_asks_166_version_handshake.py` kept its mutable state at the
  shared path `tests/home_166`, and `act_run` daemonizes its runner out of the
  caller's tree, so an armed run could still be writing when the fixture's process
  exited: the next invocation wiped the shared root at import, the old writer
  recreated `workflows/<its run>` inside the window before the first glob, and a
  fresh run reddened `refused before any run dir was created` — a verdict about a
  writer it never armed. The state root is now a fresh `mkdtemp` per invocation
  (honouring `WF_TEST_SANDBOX_ROOT`, falling back to the system temp dir since the
  merge gate runs these files as plain subprocesses), the fake logs moved inside
  it, and a new leg (8) waits under a bound for every run the fixture armed to
  reach its runner's terminal verdict before tearing the root down, with an
  `atexit` backstop that SIGTERMs live armed pids on a crash path. Leg (2) names
  #843's fence instead of relying on it: an armed fixture run must carry null
  `owner.session_id`/`ui_session_id`/platform, so "zero live wakes" is asserted in
  the file. `tests/test_asks166_fixture_isolation_sy34286.py` is the witness: it
  stages the contamination with an explicitly delayed detached prior writer (the
  cleanup check goes GREEN while the writer sleeps, then the writer lands — the
  reason the red needed load to appear), proves a per-invocation root cannot be
  reached that way, then drives the real fixture twice back to back asserting
  distinct state roots and zero outliving writers. Measured on one host under a
  6-hog CPU oversubscription, 10 serial back-to-back invocations per tree: pre-fix
  `09dbbf87` 7 reds / 10 (all on the named assertion), this head 0 reds / 10; the
  witness is red at the pre-fix tree (6 FAILs) and green here (12 PASS).
  Test-only — no production byte changes.

- fix(door): stop/kill stop the canonical gateway turns, not just the child PID
  `action=stop` and `action=kill` reported success when the child processes
  died, but the gateway owned the conversation and could keep running the
  turn (2026-12-08 field shape: CLI died, gateway turn ran on past the stop;
  the repro revived on a queued automation prompt). The two verbs now also
  dial the canonical control path for every process-proven live child of the
  run. Custody is captured and the session PINNED at the verb seam, before the
  marker: the exact session resolved once from the ONE open state.db row
  under the title the live child ACTUALLY carries (never guessed, never
  re-derived from the recycled attempt counter). A reaped CLI's stamped pid
  and argv title are launch evidence, not session custody: with no durable
  attempt-to-canonical-session-ID link on main, a CLI that exited and was
  reaped keeps the OS handoff, reports that gateway turn unresolved, and
  dials nothing, while a pre-Popen marker still proves no process: the stop
  reply for that lane is today's byte-identical no-child note — no dial and
  no added explanation. A
  same-title replacement opened inside the handoff window is a different
  session and is refused as a custody change, never interrupted. The
  generation comes from the gateway's own resume snapshot; observed queued
  admissions are explicitly cancelled and accounted by BOTH fields of the
  receipt the installed gateway returns (the real cancellation is the pair
  `status: terminal` + `outcome: cancelled`; terminal with any other outcome
  is reported as already terminal; a claim race or a missing status is not
  success); settled requires AFFIRMATIVE readback — running explicitly false,
  pending explicitly present — AND a drained post-action queue AND every
  refused or unverified cancel surviving into the reply, and post-action reads
  are readback only: an admission first seen after the interrupt is never
  cancelled and never grants re-interruption authority (revival attribution
  rides the pre-interrupt admission snapshot alone), under one total bounded
  budget. The reply reports what actually settled,
  went stale, revived (attributable to the same attempt only) or remained
  unresolved, and claims nothing about future arrivals; absent, ambiguous or
  changed custody or an undiscoverable gateway dial nothing and say so; a
  pre-Popen marker dials nothing and adds no explanation to the plain
  no-child reply. Unrelated sessions — an operator seat turn, a detached
  native rollback guardian — are never dialled. No new settings, no new
  reply fields, no transport change; the OS-side kill, marker/event
  ordering and the run_child watch loop are untouched.

- ci(timing): refresh the manifest after the create-storm split
  `tests/timing.json` regenerated by its own generator against a cited run —
  `python3 scripts/timing_observe.py --run-id 48103387593 --cite-run 48103387593`
  (the first green pass on #875's head). Rows 566 -> 567, coverage of the
  discovered case list -> **1.00**: the 158 s row for the file #875 deleted is
  gone, and the three cases that replaced it enter at their CI-measured walls
  (50.6 / 52.9 / 54.0 s, summing to 157.4 s against the monolith's 158.0 s — the
  split moved a boundary, not a cost). Zero stale rows, zero missing: every row
  maps to a file on disk and every file on disk carries a row.
  What the plan gains is shape, not speed: the heaviest single file falls from
  158 s to 73.2 s (66% of the 240 s per-file deadline to 31%), and LPT now has two
  cut points where it previously had to place an indivisible block and idle seven
  lane-mates at the drain. Measured on the cited run: 3313 case-seconds over 8
  lanes, lane test-seconds 5.6-7.6 min, lane wall 7 m 50 s - 9 m 45 s (1.24x),
  join 14 s. The join's banner re-prints planned-vs-realized skew at every run, so
  drift in this file stays a number rather than a mystery, and
  `test_shard_weights_3p1ax.py` re-grounds the cap ratio on each refresh.
  Weights may only rise against a cited run — the law `timing_observe.py` carries,
  so one loaded lap cannot inflate every later plan.

- Rework-face hygiene (est-sy342.16, PR #803's successor). The runner's private
  `_rework_ancestors` duplicate of `wfcommon._after_closure` is deleted and BOTH
  round-chain intersections — `_rework_pass` and the pass-end re-assert in
  `_rework_freeze_ids` (the #808 second call site) — now call the ONE ancestor
  walk the validator already ships; a bare port of #803 rewiring only the first
  would NameError every scheduler pass with an open rework round. The rework
  face stops carrying five write-only fields: top-level `carrier` (the filename
  stem IS the carrier), `fp_rule_version`, `opened_at`, and
  `snapshot.output` / `snapshot.round`; the snapshot's one payload is now
  `status`, the typed-abort proof the scheduler reads for the MF5
  typed abort — faces written before the trim load unchanged (superset
  bytes: no reader requires any retired field and `status` is the only
  consumed snapshot key), and a resumed runner sheds the retired top-level
  trio at its next face save. `references/grammar.md` and the layout
  block re-teach the same truth: an open round carries the superseded
  carrier's committed STATUS in the face's `snapshot` (the typed-abort proof),
  not its commit. Cleanup only: no behaviour change on the suites that pin the
  loop, and the `#804`/`#808` paragraph sentences (per-carrier bound,
  same-fixer freeze exemption, different-target rule, sibling-settle rule) are
  byte-identical. Pinned by `tests/test_rework_face_hygiene_sy34216.py`.

- A redriven run now recovers a gate that the park watchdog had settled, not just one that
  timed out (est-sy342.83). The ended-park refusal added for the timeout stamp (est-sy342.62)
  read only `state: "timeout"`, so a check park ended by `gate.watchdog_settled` left an
  efp-valid, state-less mirror: the next same-fingerprint redrive inherited the dead park's
  elapsed window AND its elapsed watchdog clock, and the entry tick settled the fresh park
  failed before its first probe — the same no-dispatch no-op the timeout stamp had closed,
  through the watchdog door. The settlement now stamps its own ended state,
  `state: "watchdog_settled"`, on the one park mirror already stored (no duplicate record, no
  new reply field, knob or event), and the anchor and watchdog-clock guards refuse every
  ended stamp alike — including the terminal evidence the build shipped BEFORE any stamp
  existed already leaves in that same mirror: `watch.settled` inside its persisted watchdog
  clock. The first redrive after an upgrade therefore re-parks fresh over mirrors written by
  the shipped build too, with no record migration and no second record. A redrive after a
  watchdog settlement starts a fresh park window exactly like a redrive after a timeout: new
  window, attempt back to 0, fresh watchdog clock, one `gate.parked` row, probe dispatched
  before any settle. Live re-entry of a still-open park keeps its exact window and logs no
  duplicate park, unchanged. The #868-review follow-up also hardens the witnesses
  (est-sy342.84, tests only): legs 4/E of the repark file now decode the public status answer
  itself and pin that `failed_nodes[].error` carries the same bounded sanitized stderr line
  and the same window's exit code as the node record — mutation-proved by suppressing the
  field at the reply seam, which reddens exactly the new assertions.

- Notice-area test hardening: the sibling-settlement race, the entry-counting fake, and the replacement-synchronized ledger reader
  Three notice tests got the teeth their fixtures always claimed. The deferred-handoff suite relabels the suppressed-rung leg to what the fixture actually proves (no transport call on the suppressed rung), and a new leg injects a sibling writer that settles the previously carried id in the sleep between ladder rungs — pinning that the settled-ledger fast path returns delivered with zero new POSTs, zero new ledger rows, and a marker that agrees with the ledger via the dedupe read's own reconcile. The scripted native fake now counts every POST at entry, before dequeuing a scripted result, so a POST made against an empty script is still counted ("unscripted") instead of vanishing behind the tripwire; the raised-rung leg migrated to the stronger form (the guard script itself must stay untouched). The notice-ledger suite now wakes its independent reader on every tmp-to-final replacement of a notice ledger and asserts every notice_route.json replacement was followed by a covering read — reader synchronization keyed to the route-marker replacement, not wall-clock luck — names the exact missed ids instead of a count, and seeds each A5 update path (settle, reconcile, abandon) with a live row before fault injection so the fail-open legs exercise real read-modify-writes and assert the faulted-write sequence. No production bytes changed.

- fix(door): the library door answers the same way on both sides of one rule, and
  stops lying about why a shelf file is dead (est-orcj9.592). (1) A qualified
  `general/<name>` lookup now consults the launch-root twin before the packaged
  starter set, so a legacy `<launch>/library/general/foo.json` on a profile seat
  launches with the exact `run from=general/<name>` command the listing printed —
  it used to answer `library_not_found` for its own listed name. (2) A shelf file
  the walk cannot READ is quarantined as `invalid: unreadable: <error>: <absolute
  path>` instead of `invalid: not a JSON object`, so an unreadable override names
  the file to fix and the reason it failed, on both the listing and the lookup
  reply. Bad JSON and wrong-shape entries keep their existing reason unchanged.
  (3) On Python <=3.13, where `pathlib` re-raises EACCES from `Path.exists()` and
  `Path.is_file()`, a packaged root or a `library/general/` directory the process
  may list but not enter — the launch-root twin probe of (1) included, so a denied
  twin never sinks a packaged hit main baked — no longer escapes the door as a bare
  `PermissionError`:
  the lookup still answers the typed `library_not_found` nudge (the estate seat's
  3.14 suppresses those errors, so this face was only visible to public users).
  (4) The reply arm that names the probed path when a directory stands on the
  resolved path is now pinned by a test — deleting it used to leave the suite green.

- perf(proctree): the live-spawn tree watch walks the spawn's own subtree, not the whole /proc table
  The width-driven half of the est-40zxg.17 field storm closes. Every live spawn
  re-read the process table each PROCREE_POLL_S, and one read meant a whole-table
  snapshot: two root listdirs plus a stat row for every live pid on the host, so
  watch cost was width x host-pid-count and the width-20 fan saw ~9k read
  syscalls/s and ~200% of a core from the walk alone. The fresh-read-every-tick law
  (#61b B1; the shared-snapshot ride was removed in review #777 round 2 rather
  than trade false-clean verdicts for read counts) stays, but the read source now
  walks the spawn's OWN descendants through /proc/<pid>/task/<tid>/children,
  summed over every tid of each frontier pid: cost scales with the subtree.
  Verdicts are unchanged by construction — zombie = dead, a vanished row is honest
  absence, and anything the targeted read cannot answer falls back to the
  untouched snapshot walk, so #61b B2 still fails closed. A one-shot per-process
  probe keeps macOS/BSD and CONFIG_PROC_CHILDREN=n kernels on the snapshot path.
  Measured on a 67-pid host: 130.56 -> 7.01 read syscalls per walk of one live
  spawn; in the width-8 end-to-end leg, runner syscr 5,180/s -> 2,233/s. Pinned by
  new legs F/G of tests/test_poll_storm_bound_40zxg17.py (red at 98974e00:
  32,216 and 81,260 reads per tick batch at width 8/20 against a 4,000-pid host
  table; green here: 82 and 200, and constant across host sizes).

- Publish audit reads each listed file once; six id-ref surfaces and the true fan-out doc law
  - scripts/make_public.py reads every listed file's bytes exactly once: the
  NUL sniff runs against those bytes (no re-open) and an unreadable listed
  file is skipped before the audit AND the copy — the behaviour its
  docstring already claimed, now pinned by a focused fixture leg in
  tests/test_packaging.py. The public tree no longer carries the two stray
  root scratch scripts (.ci-job-2754082.sh, .diag7.sh).
  - references/grammar.md and the release-lifecycle check rationale now
  teach the shipped fmt_goal law: a fan-out goal renders BARE {FIELD} and
  dotted {item.FIELD} tokens in ONE pass off the item dict; a dotted token
  the item lacks ships to the child verbatim and takes the loud
  item.goal_dangling warning at spawn (warn, never fail).
  - wfcommon.py's include-pass comments cite the six-surface id-ref law
  (grammar.md §Composite graphs), matching the fanout.ledger surface that
  shipped in #85. Comment bytes only — no executable line moved.

- fix(engine): a dead_end close names the pruned nodes and their deciding owners
  A run that settles with every router dead (all review verdicts held, all
  merge arms pruned) keeps failing closed per the WF-GRAFT-4 law, but the
  report no longer blames a routing survivor: the terminal `run.failed` owner
  wake carries the cause rows as a structured `dead_end` pointer, the wake
  line, the runner_exit reason and `status.next` name the pruned nodes and,
  for each, the node whose committed output decided the prune (the
  when-operand owner, read from the parsed predicate — a quoted string
  literal that looks like a ref is a value, never an owner, and a
  whole-output `out.<node>` comparison names its node), and never a done node
  the prunes merely listed as an `order_only` predecessor; the
  failed set stays empty and the `next` row carries
  `error_class: "dead_end"` with a `decided_by` list instead of the
  `error_class: "unknown"` fall-through (est-sy342.56).

- fix(engine): the owner-notice transport no longer blocks the scheduler pass
  (est-sy342.36). The pass-head trailing refire, the pass-head cascade drain,
  the pass-head leading-failure notify, and the gate.held announce (the one
  notice call whose verdict main discarded) persist the durable pending fact
  first — an open cascade record, an armed exact-key marker, or the committed
  held face — and hand the send to ONE bounded daemon drain worker that runs
  the existing drain functions; reload and spawn proceed while an admission
  costs 50–94 s (the m812 stall class). No queue entry or thread per send, no
  new ledger, knob, or verdict string; the cascade record now opens
  `notified:False` (a kill before the first POST can no longer lose a
  committed failure) and, while it is open, retains its obligation under the
  exact key it opened with — an ordinary `amend` landing before a refused
  notice's retry makes that re-drive silent instead of re-keying the record,
  so the original tid is still retried and settled across the revision and
  the final failed-close drain (no stranded deferral), cascade
  read-modify-writes serialize under one narrow
  ledger lock, and every close boundary — `finalize`, each failed-close arm,
  and the synchronous `park_gate` hold-entry wake — joins the worker bounded
  before its forced drains, keeping main's terminal-wake / last-boundary-drain
  / `WORKFLOW_FAILED` order byte-identical (no terminal-last claim). A
  `gate.held` wake rendered after its gate was answered or its run went
  terminal is dropped as stale history (est-sy342.11): the render point
  re-reads the gate and the run state from the run's committed bytes and
  books one audit row naming the supersession and the release time instead of
  posting a live-hold sentence hours late; unprovable stays live, every
  unreadable store fails open. The `notify` docstring states the
  settled-replay truth (est-sy342.73 item 1): a settled replay can repair the
  notice marker, and `delivered:false` is the re-drivable case.

- test+docs: door follow-ups from the #840/#865 verdicts — the scan cost is measured, the no-journal real-runner case is committed
  The applied-amend reload watch scans `events.jsonl` from byte zero (the
  12-07 operator ruling's identity-bound shape). `docs/measurements/
  amend-journal-scan-latency.md` now carries the figures that make that
  acceptance auditable: ~50 MB/s linear, 0.37 ms per pass at the field
  incident's own journal size, 9.49 ms at the largest journal the estate has
  produced (0.63% of the 1.5 s bound), and at most ~3 full passes for one
  worst-case not-observed watch even on a 26.8 MB synthetic. A committed leg
  of `tests/test_amend_reload_observed_sy34250.py` (T14) now runs the real
  producer and the real door together from a run dir with NO journal at
  entry and expects the reply to report the reload observed — the
  combination T11 and T13 each missed and only the closing review replayed.
  In the create-storm family, the ACCEPT(4c) leg no longer assumes its first
  read of the node record is terminal: it polls with a bounded deadline (the
  spawn-ledger witness shape) and asserts once on what settled, curing the
  loaded-host red the #865 review carried. `references/operations.md` states
  where the admission-door probe-spacing decision ends — inside
  `_DOOR_PROBE_LOCK`; late sleep starts, overshoot, and the gate-to-spawn
  gap are deliberately outside the gate — and the storm file header records
  the amber leg's measured wall so no lane caps it short and reports a false
  red. Zero production hunks.

- ci(timing): second periodic manifest refresh
  `tests/timing.json` regenerated by its own generator against a cited run —
  `python3 scripts/timing_observe.py --run-id 48133784527 --cite-run 48133784527`.
  Rows 567 -> 568, coverage of the discovered case list holds at **1.00**: zero
  missing, zero stale, and the one file that landed since #877
  (`test_rework_face_hygiene_sy34216.py`) now carries its own 3.2 s weight instead
  of the file median.
  This refresh was pulled forward by the join's own number, not by a schedule:
  realized lane skew moved 1.10x -> 1.14x across runs 48121679611, 48130695604 and
  48133784527. The rises concentrate in the multi-process integration family
  (`test_11_integration_crash_resume.py` 29.2 -> 45.5 s,
  `test_11_integration_lane_supervisor.py` 38.3 -> 43.0,
  `test_fan_redrive_preserve_sy342_40.py` 63.7 -> 68.4,
  `test_exit0_is_not_success_imp1z.py` 22.2 -> 26.8) — the cases the cost-weighted
  split deliberately co-resides on one runner. That is the documented price of the
  shape, not a regression: LPT lanes finish together, so fat cases overlap the
  whole window, while a count split's stragglers used to catch quiet-machine
  periods. Under-charging them is what makes a lane overrun.
  Records one correction to a prediction made when this convoy filed its follow-up:
  #883's bounded-deadline rewrite of `test_wait_payload_76.py` did not reduce its
  CI wall (19.4 -> 21.0 s). It bought robustness under load, not speed, and the
  manifest is the place that fact stays visible.
  Weights may only rise against a cited run — the law `timing_observe.py` carries.

- Runner notices reach a BUSY owner mid-turn, batched as evidence (est-i9bn0 H). One seam in the runner: `_wake_deliver` offers every instance to the new durable notice spool (`notice_spool.py`, a dot-dir under the runs root) before touching the wake queue — a live busy marker (gateway pid + boot epoch; stale = idle) holds the instance and the verdict becomes the new `spooled` class (a DEFERRAL whose retry handle is the instance tid; the settle lands under the SAME tid, so the ledger dedupe keeps its authority). The door registers the batching surface: `transform_tool_result` appends a digest (marker: EVIDENCE, not instructions — never the OUT-OF-BAND user wrapper) at most once per owner-set window with urgent events (`run.failed` / `node.action_required` / `gate.held`) riding the next boundary and `+N more` capping one-line-per-run rendering; `pre_llm_call` stamps the marker and folds an interrupted turn's leftovers into that turn's context; `post_llm_call` clears the marker and folds everything still spooled into ONE wake; `post_compaction` + the `on_session_finalize` /new pair carry the session-lineage aliases so a compressed owner still matches its spool. Claim is an atomic rename (at-most-one winner); unclaimed entries whose marker died fail open to today's wake after a bounded wait; age/cap force out folded, never dropped; every persisted text is bearer-redacted (F4). The worst case of the whole machine is main's behaviour: module absent, owner idle, marker stale, window disabled (`notice_batch_window_s <= 0`), any fault — byte-identical fallback. H8 subtract: the never-fired `pre_process_notification` hook, `_common.stopped_process_notification`, its `plugin.yaml` line and its pin-tests are deleted (zero core call sites, no in-flight core PR). H7: README/SKILL/operations drop the end-your-turn law — results arrive inside your turn.

- ci(forgejo): `scripts/pr_tag_audit.py --forge SERVER_URL` reads each `(open PR #NN)` tag's state from a Forgejo/Gitea server's pulls API (authenticated with `FORGE_TOKEN` when set) instead of `gh`; an unreadable PR stays an unverifiable tag (exit 2) and names the HTTP status. The forge CI job audits its own repository's PRs with its job token, so forge CI holds no GitHub credential. The default `gh` path is unchanged. (est-mwm7b)
  - tests: `tests/test_pr_tag_audit.py` answers OPEN for every open-PR tag the copied docs actually carry, so a real live tag (any number) no longer turns C1/C2/D/F1 red as "unverifiable"; C2 accepts the tag in any scanned file, not only README. (est-mwm7b)

- A committed node failure now wakes the owner exactly ONCE per transition:
  inside the runner, the settled-check -> send -> attempt-row step is guarded
  per (run, transition id), so a drain-worker re-drive that overtakes an
  in-flight synchronous send waits, re-reads the ledger, and answers the
  settled verdict (or re-sends when the first attempt ended undelivered, the
  tri-state retry line unchanged). The wait is bounded by the existing
  per-send join ceiling and fails open to the prior behaviour; callers for
  different ids never wait on each other. (est-sy342.94, #898)

- docs(agents): operator gate wording and three AGENTS.md corrections
  AGENTS.md now says "An operator gate holds until `release`" (the last front-door
  use of the old gate word; its allow-row in `tests/test_operator_vocabulary.py` is
  retired), lists `after_partial` among the graph-level `defaults`, says the run
  metrics ride the `status`/`wait` metrics block when the run has metrics (with
  `api_calls` absent, never zero, when a child fold lacks the evidence), and
  describes `steer` as it ships since #862: delivered to a verified live child
  through `session.steer`, queued for the inbox otherwise.

- test(spawn): `test_stale_queued_spawn_byft8` leg E1 no longer races its own
  setup. The leg needs the victim spawn to queue on a fully held seat pool
  before the amend lands, but it gated on the first ledger row, which is
  written after tickets are taken one by one, so the victim was sometimes
  admitted without queueing and the leg failed with the old prompt launched
  (measured 4 of 37 runs on main under load). The setup now waits for all
  four tickets and the blocker holds them for 15 s. No assertion changed.

- perf(wf): the runner notices a finished child in the KERNEL, not after a
  fixed 0.1 s sleep (child-exit lane, wfperf speed campaign). run_child's
  watch loop polled with `proc.poll()` + `time.sleep(0.1)`, so every node
  and every fan-out item paid up to 100 ms of pure waiting between the
  child's exit and its commit — bench-harness medians on the measurement
  host: child-exit→committed 124 ms (chain10, zero child delay), 147 ms
  (mixed40 d=0), 150 ms (single d=0), and a 10-node chain at zero child
  delay ran 1.74 s total where the work itself is instant. The loop now
  blocks in the kernel on the child's EXIT, bounded by the SAME 0.1 s: a
  pidfd on Linux, a kqueue EVFILT_PROC/NOTE_EXIT registration on macOS/BSD,
  and the unchanged fixed sleep wherever neither exists or the process
  object is a test stand-in. The wait only OBSERVES the exit — Popen stays
  the ONE reap owner (the adopted-zombie law: waitpid'ing a Popen child out
  from under its polling thread reports returncode 0, a false green), the
  status is never lost or doubled, a concurrent poll() from the fan-out
  cancel scan still works, and a kill by the stop watcher, the lane sweep,
  the quorum cancel or an external SIGKILL wakes the wait exactly like an
  ordinary exit. Every periodic duty the loop services (tree watch,
  heartbeat, ceiling sample, budget cue, silence law, deadline) keeps its
  cadence and order; no new threads, settings or dependencies. Measured
  after (same harness, 5 reps): child-exit→committed 3 ms (chain10 d=0),
  4 ms (mixed40 d=0), 31 ms (single d=0); total wall 0.43 s (chain10 d=0),
  1.46 s (mixed40 d=0), 0.21 s (single d=0); runner CPU flat or lower
  everywhere (chain10 d=0: 0.27→0.20 s). Equivalence: 54/54 masked
  artifact comparisons equal (node records, per-node event groups, ledger
  groups, exit reasons) across the five bench graphs at delays 0 and
  200 ms, plus stop-kill, deadline, non-zero-exit and external-SIGKILL
  scenario runs. Witnessed by tests/test_child_exit_prompt.py (fails on
  the base tree, passes here).

- perf(wf): the runner no longer re-walks the graph for every fingerprint read.
  The runner's graph table now carries one efp memo for its whole life (an
  amend or reload builds a new table and a new memo, so a memo can never be
  consulted against a different graph), the scheduler pass shares one
  stack-local memo per pass, and the per-spawn sites — spawn-record stamps,
  the staleness comparison's queued side, spawn-key minting, node and item
  commits, adoption checks, the effects-journal stamp — share the table's
  memo. Every memo site checks the def identity first (wfcommon.own_table_memo):
  a queued drive holding a pre-reload def walks unmemoized, so the memo can
  never be filled by a def that is not the table's own either. The staleness
  comparison's freshly re-read graph keeps its own memo scope, so a mid-wait
  amend is still caught (est-byft8). Fingerprints are byte-identical memoized
  or not: a 400-node chain's pass-head sweep drops ~34x (hundreds of ms to
  ~10 ms) and an 8-layer diamond's warm fingerprint reads go from ~10 ms to
  0.000 ms. Witnesses: tests/test_efp_memo_tables.py and
  tests/test_efp_memo_stale_gen.py (the amend-mid-queue livelock), plus a
  17-case baseline-vs-branch differential with identical records, refusals and
  verdicts.

- test(payload76): every load bet in the wait-payload case is now a bounded deadline
  `tests/test_wait_payload_76.py` reddened once on main (run at head 85efde5b,
  leg (d4)) and its measured CI wall rose 5.6 -> 19.4 s on est-3p1ax's
  cost-weighted lanes — the signature of a case whose bounds assume a quiet
  runner, now that eight fat integration cases share one CI runner. The row is
  est-etxzb; the premise was verified live at 09dbbf87 before touching anything.
  Two bets, two fixes — no assertion relaxed:
  - **Handoff waits.** Six fixed-iteration poll budgets (80-160 iterations of
  sleep(.25/.5)) across the setup/terminal legs were bets on the next actor's
  latency; the done-receipt wait inside the overlap snapshot bet 20 s on a
  quiet finalize lap. All are now bounded-deadline waits on the STATE via one
  `wait_status` helper, with the receipt bound widened 20 -> 60 s (the wait
  shape was already right; only the price of failure moved). Success-path wall
  is unchanged or cheaper: every loop returns on the first read that sees the
  state.
  - **(d4) exact fit.** The receipt-inclusive equality loop assumes the answer's
  non-blob bytes repeat between attempts. Measured on a 12-way oversubscribed
  rig: the clocks ledger stamps are ISO-seconds, so a child straddling a
  second boundary flips `observed_s: 0` -> `1.0` and toggles the est-sy342.20
  clock fold from the shared template to per-node clocks — +37 bytes between
  two attempts of the identical graph (the CI red missed by 39, the same
  shape). The loop's algebra is per-attempt exact, so the cure removes the
  cross-attempt noise where it is born: a d4 run's committed load-history
  (spawn-ledger stamps, attempt `ms`) is canonicalized AFTER it is terminal
  and BEFORE any byte is measured. The pointer and receipt costs still ride
  the live answer bytes — the +1 double-charge this equality was born to
  catch still reddens it.
  Verified: 6/6 attempts byte-identical at 12-way oversubscription (was 5/6
  with one +37 B drift) and the full case green quiet and under load.

- test(storm): split the 158 s create-storm monolith into its three laws
  `tests/test_fan_create_retry_scf34.py` was one case, and a case is indivisible:
  no shard split can move it, no faster runner shrinks it, and it is the unit the
  suite's per-file hang deadline guards. est-3p1ax measured it at 157-158 s on CI
  runners, and est-qz107's rigs took it to 182 s under 2x CPU oversubscription
  (8 reps) and 200 s at 3x (6 reps) — so the case sat at 66% of the 240 s deadline,
  one slow runner away from red-exiting a green suite (the est-jggzt/#592 failure
  mode the deadline comment already documents), while carrying 40% of a 402 s lane
  and idling its seven lane-mates at the drain.
  It is now three cases cut along the law-seams its own docstring named, with the
  shared harness and the incident + law map in `tests/fan_door_lib.py`:
  | case | laws | wall |
  |---|---|---|
  | `test_fan_create_retry_scf34.py` | (0) estimator fixtures, (1) same-item retry, (1b) ledger shape | 52.4 s |
  | `test_fan_refill_hold_scf34.py` | (2) refill hold, (2b) hold without the ladder | 53.9 s |
  | `test_fan_storm_recovery_scf34.py` | (3) amber pause at the gate, (4) bounded recovery | 55.5 s |
  Worst-case exposure to the deadline: 66% -> 23%. Total suite wall +3.5 s (three
  sandbox homes, three interpreter boots), which buys a movable weight per law and
  one deadline unit per law instead of three laws glued into one.
  **No assertion was relaxed.** All 14 checks survive verbatim — the PASS label
  sets were extracted from a clean monolith run and from the three new cases and
  diffed: identical. Per-drive walls are unchanged within noise (retry 14.0 ->
  14.5 s, ledger 37.2 -> 37.4, hold 34.3 -> 34.4, hold0 19.0 -> 19.0, door 15.7 ->
  15.8, two-phase 37.6+0.5 -> 37.5+0.5). Each case names a distinct
  `HERMES_HOME` (`tests/home*/`, already ignored), so two cases of the family
  cannot poison each other's door ledger in either order, in any lane — the
  per-leg seats split, lifted to the case.
  est-qz107's named brittleness (legs 4a, 1/1b, 2, 2b park-count) did **not**
  reproduce after est-3p1ax aged the run's `retry-window.json` alongside the seats
  ledger: 14/14 green at 2x and 3x oversubscription. What the rig did expose is
  the wall above, and the leg's jitter arithmetic is now written down where a
  future red can be read: `park_s` is the hold's remaining time straight through
  (child wall 90 s never binds), so the 1.5 s floor on a 6 s second rung permits a
  refill to arrive 4.5 s late — and the cure for a red is to widen the base (the
  window), never the floor (the claim).
  The suite's 240 s cap stays. Its comment records that this witness is
  superseded at the source, and `test_shard_weights_3p1ax.py` re-grounds the cap
  ratio on each `tests/timing.json` refresh, so the knob cannot drift again. The
  refresh for these three rows follows on the pattern #866 established (regenerate
  against a cited run, never hand-edit weights).
  `scripts/pack.py` gains one line: `tests/fan_door_lib.py` is shipped because the
  release ZIP's test glob is `tests/test_*.py` and cannot match a helper — the same
  miss `pack.py`'s own comments record at est-jue3 and est-4vnq finding-4 (an
  unlisted shared helper ships a package whose suite dies at import).
## 2.5.0 — 2026-12-07

- fix(wake): a delivery miss is named by the retry obligation actually held
  over it, not by the transport verdict (est-sy342.22). A `delivered:false`
  miss with a re-drive armed — a remaining terminal-ladder rung, an open
  cascade record, an armed trailing re-check — says `notice.deferred` with
  the `retry_handle`; any other miss reports the loss as before
  (`notice.drop`). A deferral resolves in the marker: `delivered` when the
  re-drive lands, `dropped` when the last attempt dies, and never later than
  the runner: every failed-close exit (blocked, aborted, dead end, effect
  receipt, graph stuck) settles its open deferrals and prints the same
  `wake: N/M delivered` tally and `notice_drop=<class>` suffix beside
  `WORKFLOW_FAILED` that `WORKFLOW_DONE` carries — except when the recheck
  consumed an accepted stop: a stop accepted during a failed close reports
  STOPPED only (`WORKFLOW_STOPPED` stays the last lifecycle line; no stale
  failure line follows the true verdict). A dead exit ladder
  now stamps a settle row (`delivered:null`, `error_class:retry_exhausted`)
  under the id that was ATTEMPTED, so `wake.jsonl` shows the final observed
  outcome and an amend landing mid-send cannot suppress the new
  generation's wake. Witnessed by
  tests/test_notice_deferred_handoff_sy342.py and the ledger pins in
  tests/test_wake_exit_502_orcj157.py.

- fix(engine): the #804 review's two HOLD items on the shared-fixer freeze
  exemption, and the r808 re-review's cross-open item. (1) A settle no longer
  closes over a live sibling round: the settle-side and abort-unfreeze
  re-derives skip a carrier whose face is open (its on-disk commit is
  provisional round work, its pass state belongs to its own branch), and a
  quiescent scheduler pass emits no terminal verdict — neither `run.done` nor
  `graph stuck` — while any rework face is open; it pumps the round to its next
  durable transition instead (bounded at three terminal passes, so an
  un-advanceable face still falls through to the ordinary verdict). The
  incident: one carrier settling inside a sibling's commit/retire window read
  the sibling's provisional `done` as terminal and closed the run under its
  open face. (2) The freeze exemption is SAME-FIXER only: a carrier whose own
  `rework.to` names the open round's target is exempt, a carrier on a different
  target stays frozen — letting it re-drive mid-round committed approvals
  against superseded siblings. (3) The freeze is re-asserted at the pass's
  CONSUME edge (`_rework_freeze_ids`, applied to the finished states dict the
  ready pick reads): a carrier whose face opened BEFORE the sibling's could
  restore its own pass state to pending from inside its face branch — after
  the sibling's in-branch freeze had run — launch its re-review mid-round, and
  settle an approval certifying the generation the sibling's loop was
  replacing (r808 cross-open: certified v2 while the run closed over v3). One
  predicate, one boundary; no new knob. New legs `bnd_crosstarget` (version
  discipline: the committed approval of the frozen carrier certifies the
  fixer's FINAL generation, pinned overlap, per-carrier round bounds),
  `bnd_settlelive` (the settle-over-live-sibling race, entered by construction:
  the re-review child is pinned to land and RETIRE inside the settling pass,
  acknowledged through the run_child executor seam's lane future instead of a
  timed sleep), `bnd_crossopen` + `bnd_crossopen_swapped` (the r808 cross-open
  window in both declaration orders), and a test-only port of #806's
  `bnd_livelock` (both shared-fixer round-0 reviews DURABLY COMMITTED before
  the first face, asserted through the scheduler's own face-open predicate —
  #806's production open-face exemption is not adopted) in
  `tests/test_rework_bounded_790.py`; `bnd_crosstarget` and `bnd_settlelive`
  red at 50e99d74, `bnd_crossopen` red at 2ab262ee, green with the fix.

- fix(status): `status`/`wait` on a run **held** at a human gate or **interrupted**
  now returns output POINTERS (keys + bytes + how to get the bytes) for committed
  nodes instead of shipping every output; `detail="full"` returns the bytes, and
  terminal payloads stay full as before (est-sy342.41, PR #819). The field
  failure: a default `status` on a held run shipped 736 KB of committed node
  outputs — 98.7% of a 746 KB payload — and the `gate.held` wake tells the owner
  "Status contains the question and options", so that flood was the read every
  owner made at a gate. The #76 compaction had listed two status names
  (`running`, `pending`) and every other non-terminal status fell through to the
  branch meant for terminal runs; the rule is now the read model's ONE terminal
  truth (`wfcommon.run_is_terminal`). The gate block (question, options,
  context) rides the compact held payload unchanged. On the regression test's
  run the held default payload went 159,595 B → 1,980 B against a 157,717 B
  committed output.

- ### Fixed
  - **Fan node records now store each item output once** (est-sy342.42). The
  committed fan aggregate kept a verbatim second copy of every done item's
  output beside the certified `all_results` rows — fan node records (and
  every status/wait payload carrying them) shipped those bytes twice. The
  row IS the record; the `<fan>.items` read path (inputs and `requires` refs,
  `fanout.items_from`, ledger source refs, and the `when` reader, which rides
  `resolve_ref` rather than a raw-key twin) now materializes at read time
  through the same `resolve_ref` law, in dispatch order, failures skipped. The
  derivation is keyed to the node's `fanout` declaration, never to payload
  shape, and only at the head segment — a solo output carrying its own
  `all_results` member gains no view. Legacy records that stored `items`
  answer from their stored bytes (`output` is not a served `meta` key, so no
  `meta.*` path is involved).
  Measured on a six-item fan: record 282,514 B -> 174,185 B (-38.4%).

- fix(wake): a drop that later delivers RESOLVES in the marker (est-sy342.48).
  The r807d handoff replay left the same instance id marked `dropped` after
  delivery: a boundary-drain miss reports `notice.drop` on a `delivered:false`
  wake row — which the dedupe law leaves re-drivable across a restart — but
  `_notice_settle` resolved only `deferred` rows, so the marker ended every
  top-to-bottom read with a loss the fact of delivery contradicts and a stale
  `notice_drop=<class>` rode the next verdict line beside a tally counting the
  instance delivered. A delivery under an id now resolves EVERY row under that
  id, reported drops included: the marker carries the settled state,
  `events.jsonl` keeps the append-time drop as history. Pass 2 (r807d verdict
  at `89d6920e`): the replay path got the same law. The settled-id dedupe
  returns `delivered` BEFORE any settle leg, so a `delivered:true` row already
  on disk — written by a pre-upgrade runner, or by a runner killed between
  `_wake_append` and the settle — left its reported drop unresolved forever.
  The ledger read that feeds the dedupe now reconciles marker rows against the
  EXPLICIT `delivered:true` rows it already carries (`_notice_reconcile_ledger`
  — the same flip `_notice_settle` performs, driven by the ledger fact instead
  of the POST; no second scan); a `delivered:null` (nowhere-ever) row flips
  nothing: its drop is the dead-ladder loss. The dead-ladder drop
  (settle row `delivered:null`, dedupe closed) is untouched — no re-drive can
  contradict it. Pinned by tests/test_notice_deferred_handoff_sy342.py
  case 10 (in-process re-drive) and §11 (persisted-state replay, plus the
  null-row counter-pin).

- fix(wake): the dead terminal exit ladder now CARRIES the attempted instance
  id into its settle row instead of scanning `wake.jsonl` for it
  (est-sy342.46, PR #807 r807d carried follow-up). A failed attempt-row append
  (`WORKFLOW_WAKE_RECORD_FAILED`) erased exactly the row the scan needed, and
  the settle then closed an OLDER open row: the wrong instance settled, its
  retry path died, and the instance the send actually attempted left no trace
  in the probe. `notify()` hands the id to the ladder AT THE DELIVERY-RESULT
  BOUNDARY (the moment `_wake_deliver` returns a disposition, before the append
  that records it; an attempt that raises in preparation — corrupt stamp,
  endpoint expansion, the native seam — POSTs nothing and never rides the
  carry, so an unsent instance keeps its first-wake eligibility); the exhausted
  seam stamps that id and
  the reverse scan is gone. Witnessed by
  tests/test_notice_deferred_handoff_sy342.py §3b (dead-append fixture:
  settle rides the POSTed id, the older row keeps its retry path, the settled
  attempt dedupes with zero POSTs), §3c (notify-prep fault: a corrupt
  wake_protocol stamp settles nothing and the repaired instance POSTs exactly
  once) and §3d (in-adapter fault: a raise inside the send seam settles
  nothing; first-wake eligibility intact) and §3e (mixed rungs: a try-later
  rung whose append died plus an id-less final rung — the settle closes the
  stranded deferral as `dropped` alongside the settle row, per the
  never-later-than-the-runner rule, and NAMES the loss on events.jsonl and
  stdout like any other drop) and §3f (a dead RECORD_FAILED report can no
  longer relabel an accepted delivery: _wake_append's never-raises law is now
  airtight, so an accepted wake is neither re-driven by the ladder nor
  tombstoned as a miss). §3g closes the two fault faces r5 named: a CLOSED
  report stream (ValueError, no OSError relation) can no longer relabel an
  accepted wake, and abandonment naming is isolated per row and channel —
  one stdout fault forfeits its own line only, every flipped row's
  `notice.drop` event is still attempted. The exhausted seam gained the marker-side
  companion (`_notice_abandon`): the settle flips every deferral the ladder
  carried at a delivery-RESULT boundary — the earlier tids a mid-ladder amend
  recomputed included — to `dropped` alongside the settle row, so no marker
  can promise a re-drive the dedupe law already forbade (r6: an amend that
  recomputed the tid mid-ladder stranded the OLD tid's rows, no later boundary
  able to name them; deferrals other arms hold stay the last-boundary drain's;
  witnessed by §3h). §3i pins the last face of the same law: the append guard
  swallows ANY fault — a non-UTF-8 locale raises UnicodeEncodeError (a
  ValueError, no OSError relation) from the ledger write itself — so no
  append fault, whatever its class, can change a delivery disposition the
  caller already earned; an accepted wake under such a fault stays delivered
  with exactly one POST and no tombstone. §3j extends the r6 stranding cure
  to EVERY terminal exit (r7 B1): a delivered or nowhere-ever exit closes the
  superseded ids the same way the exhausted one does — and the exhausted
  settle now stamps a row per carried id (r7 B2), so the marker and the
  ledger views never disagree and `wake_tally` reports no unsettled instance
  after the runner has no boundary left. The closing leg picked its exempt
  instance by POSITION (`_ids[:-1]`), which assumes the id the exit settled
  rides last in carry order; r9 closes that by IDENTITY instead. A
  revert-amend whose `events.jsonl` read fails open (the documented
  `_wake_rev` degradation) recomputes the id BACKWARD, so the delivered
  generation rides first: the slice stamped `retry_exhausted` over an
  ACCEPTED delivery — the read model reported a wake that landed as a miss —
  and left the genuinely superseded id deferred (§3k). A `skipped` exit (the
  `[SILENT]` marker, a wake tier, the funnel) returns before the
  delivery-RESULT boundary, so it settled nothing and had no right to an
  exemption: the id its own rung armed stayed `deferred` with `unsettled=1`
  and no runner left to settle it (§3l, which also pins that the
  last-boundary drain's own deferral still stands). The rule now: one settle
  row per carried id; the exempt id is `carried["tid"]`, and only when the
  exit itself is a delivery result.

- fix(wake): the coalescer's retry promise binds to the EXACT wake key, not to
  the event class (est-sy342.45, r807d follow-up on #807). The debounce marker
  is one slot per event carrying the latest suppressed key, so an overlapping
  fan-out wave could arm the trailing re-check under ITS key while a different
  wave's delivery miss read `pending:true` and named itself
  `notice.deferred`/`retry_handle` — a re-drive the machinery would never run
  for that instance, and a loss the terminal line stopped reporting. A keyed
  miss now defers only on a marker bound to its own key; any other miss keeps
  reporting the loss as `notice.drop`. The promise still stands when the armed
  re-check carries this key (a same-key duplicate inside the open window
  defers, lands on the drain, and resolves to `delivered`). Witnessed by
  tests/test_notice_deferred_handoff_sy342.py cases 9/9b.

- fix(vocab): gates are OPERATOR gates — you launched the run, you answer the
  gate. A `gate.held` wake now reads "The workflow is HELD at an operator
  gate: you launched this run, so the gate is yours to answer" and the door,
  the run hint, the schema, the validation and watchdog messages, SKILL.md,
  references, README and the shipped examples/docs no longer tell an agent
  that a gate, release, answer or decision belongs to a human or comes from
  `clarify`; a machine wait-gate keeps its name. Watchdog settles now stamp
  `kind=operator-hold`. The operator is the agent session that launched the
  run (references/grammar.md §Gates).
  tests/test_operator_vocabulary.py pins the ban across every shipped file so
  the word does not come back (est-sy342.44, owner law 2026-12-06).

- fix(sched): the scheduler pass samples lane liveness BEFORE reading records, so a lane
  that commits and retires mid-pass is never launched a second time (est-sy342.29,
  PR #827). The states loop read `node_rec` first and the live-lane ledger after, and the
  ready filter combined an old `pending` with a fresh `not live` — but `_drive` commits the
  record and only then pops its live-id, so a retirement landing between the two reads made
  a finished lane look never-launched and it started twice: the
  `test_rework_bounded_790` / `test_rework_loop_459` leg-5 CI flake, shipped since v2.2.0.
  The pass now samples liveness first (not-live at the sample makes the record read after
  it final), pins provisional records from that sample, remembers the ids it saw live,
  never re-launches those ids on this pass, re-passes the tick before any launch or
  terminal verdict when one of them retired under an unsettled read (at most one re-pass
  per real retirement), and excludes them from the RunBudget `never_launched` attribution.
  No pass-head snapshot: gate picks, parks, pumps, hold order and the rework pass are
  unchanged, and every forced retire interval runs event-identical to before.
  The lap-6 review closed the law's second half: a pin outlives its reason, so the
  provisional-record pin re-samples liveness and, when the lane has retired, re-reads
  the record and uses it as-is — a harvested final partial served its after_partial
  hold again instead of parking a receipt wait without its pump — and the RunBudget
  close refuses to write the ledger on a pass whose view holds a retired-after-its-
  sample lane, so every committed refusal is named in `exhausted_nodes`.

- test(retry): the persisted-retry-window pin U5 now walks the backoff wait on
  a fake clock — virtual time advances only through the engine's own sleep() —
  and pins the persisted deadline to exactly one scheduled delay with the
  respawn at-or-after it. The old two-sided wall-clock bound (-0.15..0.08 s)
  reddened on loaded runners after the deadline was correctly honored; every
  retained guarantee (durable window, cleared-on-settle, cap seed, honoring
  wait, stop awareness, sibling liveness, SIGKILL integration) is unchanged
  (est-mwxun, #611).

- feat(refs): a `meta.<node-id>.<key>` ref atom now resolves in `when` and `inputs`
  against the committed node RECORD, served closed (`status`, `served_model`,
  `served_billing_provider`, `billed_models`, `error_class`, `attempts`, `ms`,
  `metrics`, plus dotted continuations inside a served key). Model-family divergence —
  a lane pinned to one family but served another — is machine-checkable in-run instead
  of a prose audit of run-dir records. Unknown node ids and non-record keys (including
  `output`, which stays on the `out` surface) refuse loudly as typed
  `validate_graph_errors` rows at the door, the runtime re-enforces the served set, and
  missing records ride today's missing-ancestor paths. One shared definition
  (`parse_meta_ref`/`_ref_walk`/`meta_read`) serves the door validator, both include
  rewrites, `build_inputs`, the runner `when` sites and the run-state read model.
  (WOF board #459 slice G6, est-xgop6, PR #831)

- fix(wake): the ordinary miss writer `_notice_miss` reports its event and
  stdout channels under SEPARATE guards, mirroring the per-channel law #824
  introduced for `_notice_abandon` (r5). One `try/except` over marker write +
  `notice.deferred`/`notice.drop` event + `WORKFLOW_NOTICE_*` line let a
  faulted `log()` — `events.jsonl` unwritable — skip the stdout naming for a
  row already durably marked dropped/deferred: the loss became silent exactly
  where a healthy stdout could still name it. The marker write stays first
  (durable-before-named); one report fault now forfeits its own line only,
  and a marker that never became durable names nothing. Red-first witness:
  tests/test_notice_miss_channels_qcoa9.py (est-qcoa9).

- fix(wake): the ledger trio names its codec — `wake.jsonl` appends, `events.jsonl` raw
  reads, and the `notice_drop.json`/`notice_route.json` marker writes now pass
  `encoding="utf-8"` explicitly, and `jload` decodes UTF-8 instead of the locale
  (est-7hp3f). The wake ledger is written with `ensure_ascii=False`, so under
  `LC_ALL=C PYTHONUTF8=0 PYTHONCOERCECLOCALE=0` an em-dash in the wake text raised
  UnicodeEncodeError inside `_wake_append`: #824's guard keeps the delivery
  DISPOSITION honest, but the evidence row itself was silently lost (record-failed,
  no delivery proof). Read side, the same file either fail-opened to zero rows (a
  lying `_wake_ledger_read` / `_wake_rev` / crash_gen scan — the run looks never-
  nudged) or mojibaked under `errors="replace"`. Probe: `test_locale_ledger_est7hp3f`
  drives every ledger seam under the C-locale env and the UTF-8 env; RED at base on
  both locales, GREEN on both after.

- docs(changelog)+test(digest): the folded #802 entry now states the
  dt-cache guarantee as measured — a COMPLETED verdict (capable,
  not-capable, or unknown, unknown still fail-closed at the caller) is
  cached and re-read for the life of the runner process, overlapping
  first calls can each probe, and a fresh runner process remeasures —
  replacing "at most one probe runs per runner whatever the verdict"
  (est-sy342.26). scripts/admission_ledger.py keeps its stricter
  lowercase-only digest check and now carries a because-comment at the
  regex naming the surface split from the door's uppercase-admitting
  _SHA_OK law: machine-written receipts are hashlib lowercase by the
  writer's format, so converging would weaken the boundary (est-sy342.27).
  tests/test_digest_spelling_sy342_13.py pins the leading-whitespace
  refusal at both consumers and witnesses the left anchor at the rule
  level through the .match -> re.search flip: deleting \A from _SHA_OK
  reds exactly the search leg, since .match masks the anchor (mutation
  runs banked in the PR receipt; est-sy342.28). No behavior change.

- **Fan-out redrive preserves committed legs (est-sy342.40).** A same-fingerprint
  redrive of a failed run preserves a fan's committed item legs where the roster
  is static (the graph names `fanout.items`) and each standing receipt still
  carries the fingerprint the current graph produces: a six-item fan with
  noncontiguous failures resumes its failed items alone, and the standing items'
  records survive byte-identical — same state key, same bytes — even when a
  re-driven create fails again mid-wave. An item that ended `failed` is never
  preserved, whatever the roster shape: its record is archived to the fan's
  redrive history and unlinked before the re-drive, and the item is retried
  subject to the fan's quorum — a wave that reaches quorum first cancels the
  rest before launch. A dynamic `items_from`
  roster regenerates instead of being preserved — its values ride an upstream
  record's output, which no fingerprint pins — so the wave re-commits each leg
  it launches, no item receipt of that fan is preserved, and the wave's launches
  are subject to the fan's quorum (a wave that reaches quorum first cancels the
  rest before launch), and for such a fan the reply's `preserved` list and the
  durable `run.redriven` event name no item of that fan at all: the fan itself
  rides `re_drive`, and the standing producer node is preserved as its own
  receipt row. Where an item is named, the key is the FULL fan id plus the
  decimal item index (a dotted fan id keeps its full id in the key, and an
  independent node whose name merely starts with the fan id plus a non-decimal
  tail stays out of the fan's ledger). A runner killed at the item-finalize
  boundary resumes the same way only over admitted graphs with a static
  roster: the member whose `done` was committed is never re-launched and its
  record stays byte-frozen across the restart. The one predicate for
  item-record names lives in the shared core (`fan_item_record_id`); the door's
  reply, the redrive archive, the rework round's fan-out invalidation and the
  adoption face all consult it, so the same claim is never derived twice. The
  discarding mode is named `new-fingerprint-rerun`: it discards the static
  item receipts that the default mode would have preserved (each archived to
  the fan's redrive history before the re-drive) and re-drives drifted work.
  The two shipped names are `same-fingerprint-resume` (the default when `mode`
  is omitted) and `new-fingerprint-rerun`; any other value, `rerun` among them,
  is refused.
  **Node ids may not shadow a fan's item ledger (est-sy342.40).** A fan records item N at
  `nodes/<fan id>.<N>.json`, so a node literally named `<another node id>.<decimal digits>`
  (`fan.7` beside the fan `fan`) would write its aggregate to the same path — two facts, one
  file, and the filename carries no word about which it is. The door refuses such a graph:
  validate, run and amend all answer one error naming both ids and the shared record path, and
  the item-ledger enumeration stays a shape scan.

- fix(door): an unknown name given to `run from=` or `workflow library
  name=` now answers a `library_not_found` reply that states only what this
  call did. A `searched roots:` section lists the library roots the call
  consulted — the resolved runs_root library, its launch-root twin as a
  second line only when that is a distinct directory (the closest-name walk
  stats both roots on every call), and the packaged general root only when
  the lookup probed inside it; when that fallback never applied, a
  `not searched:` section names it. A malformed private file that stops the
  lookup is reported by path and by the discovery walk's own quarantine
  reason. The failure this cures: the door said the library was empty while
  the recipe sat on disk under another root, and a reader with no root list
  had nothing to pin. The reply path performs no stat of the packaged
  fallback, and the error gives no advice about what to run next: no re-run
  command is named, no other spelling is predicted to resolve.
  (est-orcj9.65, PR #836)

- fix(doctor): `doctor_version` reports PROCESS truth beside FILE truth, in the
  same single read (est-sy342.43). The verb read only `plugin.yaml` and
  `install.json` from disk, so a seat install that swapped the files before the
  serving process restarted answered `live_version` of the NEW code while the
  door still ran the OLD code. The reply now also carries `door_version` — the
  `CODE_VERSION` constant the running door holds in memory (release tests pin
  it equal to plugin.yaml at each release) — `reload_note`, derived from the
  SAME manifest read that produced `live_version` (the #509 boundary sentence
  when the two known versions split; silent when either side is unknown, never
  a second read of the serving install's manifest), and `door_matches_disk` —
  `live_version == door_version`, true/false ONLY when both versions are known
  and `null` when the selected manifest carries no version (an unknown is
  never answered by borrowing the serving install's version). The verb states
  its own limit: equal version strings do not prove equal code — main between
  releases keeps one version across many commits and a dev tree carries no
  `install.json`, so a same-version dev-tree edit is INVISIBLE to this verb.
  (Round-3 operator ruling: the round-2 executed-bytes digest chased a P3
  diagnostic verb into patching the standard library's source loader for every
  import in the door process, and the review found four defects in that
  mechanism; the mechanism is deleted and the verb's claims narrowed to what
  it can prove. Round-4 review pass: the same narrowing applied to the ADVICE
  — when `plugin_dir` names a directory other than this install's, the note
  names that directory and the restart advice applies only if it serves the
  plugin (an uninstalled dir must not order a healthy serving process to
  restart); a version component past the integer-string conversion cap orders
  as `divergent` instead of raising and erasing the whole reply — folded in the
  note itself, so the shared version parser and the version handshake behave
  exactly as before this PR for every input; the selected directory is
  refused AS GIVEN (the same manifest stat main performs first), then resolved
  once, strictly, before any read, so the reply and its advice describe one
  walked target and an unwalkable path — a missing, dangling, or
  non-directory `..` component, the last of which 3.11/3.12 resolve only
  after the collapse — answers `no plugin.yaml under …` exactly as before this
  PR; and the
  INSTALL rollback step conditions `door_matches_disk` on the RESTORED door
  carrying the process channel — a restore of published v2.4.1 answers with
  the file-truth fields only, and the missing field is the restored door's
  own version, not a failed check.) Stdlib only, no new knob, no
  import-machinery patch. The
  schema clause, README row and INSTALL text name which fields are file truth
  and which are process truth and state the string-equality limit. Witnessed
  by tests/test_doctor_process_truth_sy342_43.py (one read carries both
  channels, COUNTED at one manifest open and never a serving-manifest read; a
  version split flips the boolean and fires the note, conditionally on
  serving-ness; an unversioned selected manifest answers an explicit JSON
  `null` — present, not omitted — and stays silent instead of borrowing the
  serving version; the warm-restart fixture is asserted actually warm; the
  rollback instructions and the README channel distinction are pinned
  separately; an unorderable version keeps the whole reply; the shipped door
  source patches no import machinery).

- fix(door): the `run`/`validate` routes echo GROUPS by RESOLVED route — one row
  per distinct (provider, model, liveness) listing its `nodes`, and the
  seat-default "ping skipped" note stated ONCE across the reply (est-sy342.20). A
  field 17-node run echoed ~7.5 KB at launch because the `routes` table repeated
  the same ~190-byte object for each of 13 seat-default nodes and `validate`
  echoed the same per-node table. The echo now scales with distinct routes, not
  node count, and two authored spellings of one route (a bare
  model id and the same id carrying its redundant `provider/` prefix — the pair
  the submit ping already bills once) share one row. It is lossless: a field the
  row's nodes disagree on, or that only some carry, rides `<field>_variants`
  (`[{value, nodes}]`); a note an earlier statement already carries rides
  `note_ref`; the per-node dict rebuilds byte-identically from the rows. The
  per-node dict stays the gate-internal truth (ping, quota and enforcement still
  annotate it in place). `liveness` is part of the ROW KEY, not a detail taken
  from the first node: one resolved route observed dead by a warn-only node and
  alive by a node the declared confidence substrate substituted onto echoes as
  TWO rows, and the substituted node is never rewritten as dead. A REFUSED launch
  echoes the same rows and its error keeps the recovery instruction on both
  branches (repoint, or `require_route: false` ON THAT NODE); `amend` keeps the
  per-node echo shape. `wf.py validate` prints the grouped route and, underneath,
  each differing authored spelling as LABELED fields (`provider=` / `model=`) —
  re-joining the two bytes reported an author of `provider: openai, model:
  openai/m-1` as writing the route `openai/openai/m-1`, which resolves to a third,
  unroutable pair; an authored spelling a whole group wrote keeps naming the whole
  group (a mutation narrowing that list to one id dies in the lane's test).
  Witnessed by tests/test_routes_echo_grouping_sy34220.py, whose guards kill the
  regressions the re-reviews named by mutation (validate pinging a copy of the
  pinned routes; liveness erased from the key; a partial field discarded; a
  refusal without its knob; the CLI authored line removed; a node id dropped
  from a row).

- fix(wake): a discovery failure now rides CORE's reason code instead of the
  collapsed `discovery_refused`. `wake_native.discover` mapped every
  `inaccessible` GatewayDiscovery verdict to one reason with retry=False, so a
  2 s control-socket timeout (`control_timeout`) — the gateway mid-stall, not
  mid-refusal — was recorded as a permanent refusal and the wake died
  (est-sy342.58: 18 native-refused rows in one run, 13 across a 25 s window
  ~2.2 s apart, while the same gateway answered identify in 40–70 ms mean on a
  probe minutes later). Now: a bounded `reason_code` from core reaches the wake
  row verbatim (`native retry: control_timeout`); outcome `refused` requires a
  boundary-PROVING code (`authorization`, `profile_mismatch`, `profile_parked`,
  `profile_runs_elsewhere`, `foreign_stale_lock`, `unsafe_control_*`); every
  other coded verdict — timeout-class and not-ready alike, plus the
  draining/incompatible vocabulary — becomes `retry` and rides the existing
  in-call ladder under the same tid. Uncoded/unbounded verdicts keep the
  conservative legacy shape; core's `detail` prose never becomes a reason
  (secret-leak law, pinned). No new knob. Red-first: the 8 new checks in
  `tests/test_wake_native_admission.py` fail at base naming the collapse and
  pass here, incl. the inaccessible/control_timeout → ready ladder delivery.

- fix(amend): the applied-amend reply OBSERVES the hot reload it causes (est-sy342.50).
  The runner consumes `restart.request` at its scheduler pass head and logs
  `graph.reloaded` — measured ≤1 s after `graph.amended`, six of six amends on one
  live run — yet every reply answered "live-runner consume NOT observed inside the
  handoff window": the door's only observation was a runner DEATH watch, and a hot
  reload never kills the runner. The observation is bound to the AMEND'S OWN
  IDENTITY: the door writes the applied amend's new graph revision
  `"<amends_seq>:<sha16>"` into `restart.request` (atomic replace — the runner
  reads the content), and the runner echoes that content into `graph.reloaded` as
  `amend` beside the sha256[:16] of the graph.json bytes its load actually read as
  `sha`. The door credits only a row naming BOTH: the sha proves the bytes, the
  per-amend seq proves WHICH request — content identifies bytes, not an amend, so
  the delayed A→B→A→B event (a prior cycle's reload of identical bytes, logged
  after the new amend began) names the same sha and is rejected, while the
  legitimate fast reload credits. Because a row naming this request cannot predate
  it, no file-order boundary is sampled any more: the journal is scanned from byte
  zero and one that did not exist when the amend began (its first row is this
  apply's own `graph.amended`) never disables the observation. A row that does not
  decode cleanly is SKIPPED, never repaired-and-credited: the scan reads bytes and
  decodes each row strictly (round 2 caught `UnicodeDecodeError` escaping the
  stream read and killing the durable reply AFTER the write committed; round 3
  caught a replacement-decoded row riding the reply with a U+FFFD timestamp), and
  a later valid row still credits. The wait is bounded by one scheduler tick plus
  margin (`WORKFLOW_AMEND_RELOAD_WAIT_S` retimes it; a non-finite value such as
  `inf` is parser-rejected to the shipped default, so the deadline stays finite),
  the reply answers OBSERVED carrying the event's own timestamp, and the honest
  not-observed copy stays exactly for the leg where the bound really passed —
  including the consumed handoff (reload, then the runner exits inside the grace),
  which carries the recorded timestamp instead of discarding it. Tests:
  `test_amend_reload_observed_sy34250` (live fake runner, paused leg, stale-sha
  leg, reload-then-exit leg, finite-bound leg, gap-order leg, sha-less-event leg,
  corrupt-then-valid leg, the delayed-identical-bytes leg, the journal-created-by-
  this-apply leg, and the direct identity contract — an older amend's row, a
  same-sha row naming another request, and a row without the echo are each
  rejected). PRODUCER PIN: a real `wf.py run` subprocess amended through the real
  door asserts the committed row carries the identity recomputed from artifacts
  alone — deleting `sha=rs.sha` or `amend=_amend_id` from the restart branch, or
  hardcoding either, reddens a committed leg.
  - fix(amend): the default amend/diff preview stays small (est-sy342.51). A 3-node
  append printed ~60 KB: the unified `graph_diff` quoted each added node's baked
  `defaults.context` once per node and the routes table echoed every unchanged
  sibling in the graph. The default reply now carries the lists plus
  `changed_fields` — per changed node, the changed FIELD names with value sizes, no
  text — and models/routes rows for changed or added nodes ONLY; `detail:"full"`
  returns the payload as it was (unified diff + every-node tables). The rows are
  EFFECTIVE-first: where the fingerprint moves a field, the sizes named are the
  bytes the runner loads (`_fp_visible`), so a `defaults.context`-only edit
  explains the rerun it causes, and a local tail edit alongside a simultaneous
  defaults re-bake no longer reports the tail while the runner-visible bytes move
  (review round 2 killed the author-first precedence, which suppressed the
  effective row for the same field); the author projection only adds fields the
  fingerprint cannot see. The compare uses the SAME canonical JSON the fingerprint
  hashes (`json.dumps(sort_keys=True, ensure_ascii=False)`), not native equality:
  `1 == True` in Python collapsed a structurally nested `value: 1 -> true` edit
  into `fields: []` while the def hash and the full diff both saw the move (round
  3); row sizes are the len of the JSON dump, key-order independent. The focused
  test pins both sizes exactly, that dry_run overwrites nothing (graph bytes,
  marker, events), that full mode keeps every-node rows in BOTH tables, that every
  row is sizes-only by key-set (no field's text can leak), the defaults + local
  combined case, and the nested number-vs-boolean edit naming `fanout` with exact
  sizes and nothing else. Acceptance
  pinned: a graph with a 5 KB `defaults.context` and one appended node previews
  under 4 KB without ever repeating the defaults text
  (`test_amend_preview_compact_sy34251`).

- docs: the DOC-01 re-sweep of thirteen documentation surfaces lands the
  verified doc-kind findings as one draft PR (est-bb2x5) — stale claims
  corrected against the code at main f8910446: the fanout closed set names
  `quorum_mode` (grammar.md); echo accepts `effects`/`bead_close` while
  join rejects them; the residency audit no longer claims a post-exit hook
  leg that SLIM-30 WP-46 deleted; the provenance owner override and the
  flat-tag 32-char cap state what the door enforces; `route_inexpressible`
  on both the death table and the operator playbook describes the
  create-face argv law (#483) with the titled-resume override strip, since
  the est-yq2xq/#709 funnel strip was deleted; the
  playbook's quorum bullet carries the flipped WAIT default
  (bd_2026-11-13-eh1) and its internal death-table copy is whole again at
  44/44 (door_wait, session_create_failed, submit_outcome_unknown added);
  operations.md drops the retired runner-side un-consume leg, the deleted
  card-ledger machinery, the stale b79fa21 cite (1f82f482), and the
  retired `run_budget` comparison; the runtime docs describe the PillRail
  and 2.1 bucket models, door-only graph.json writers, the documented-domain
  disposition pin, and the process-tree quarantine law; the catalog docs
  (pr-body, disclosure-check, patched-core) carry the current spawn argv
  face, the configured-host wake POST disclosure, the v2.4.1 pin, HERMES_PIN
  v0.23.6, and PR #121041's closed-unmerged state; README/INSTALL/SECURITY
  re-pin versions, state the 50-row list cap and the sharded CI suite, and
  state the INSTALL version-literal rule (a hand-maintained guide; the ZIP's
  `install.json.version` is the machine truth); the examples map and tour teach
  the explicit-quorum race, the admission-lap audit/work seams, and the
  bounded `rework` edge instead of "no loop engine"; vocabulary law holds
  (operator wording in event-admission, bead-to-prod, and the library
  README). Code-kind findings (notice-ledger atomic writes and the 201-cap,
  make_public.py's suffix-gated audit, the wfcommon.py "five id-ref
  surfaces" comments) and the three AGENTS.md lines are deferred to the
  operator, listed in the PR body. No code file, no AGENTS.md, no released
  changelog entry, and no example graph was touched; diagram freshness
  verified with `graph_diagram.py --check --all`.

- The COMPACT `wait`/`status` payload FOLDS RUN-CONSTANT CLOCKS (est-sy342.20
  ADD). A `clocks` block is mostly the same sentence per node, so every path ALL
  clocked nodes share now rides ONE run-level `clocks_template` and each node
  keeps only what differs: a done node on an uncapped run reads `"clocks": {}`
  (the field evidence was 10 done nodes spending 3,060 B of clocks — 430 B
  folded, and the 17-node run's ~7.5 KB reply carrying it). Reconstruction is
  mechanical — node clocks = the template deep-merged over the node's block — and
  the pinned contract is SERIALIZED: the merged clocks equal the pre-fold block as
  JSON text with keys sorted (equal JSON values, number representation included,
  so `90` and `90.0` never share a lifted path; object member order is not part
  of it), which is why a path lifts only on equal canonical JSON text, nested
  list contents included — the fold hides no number. The rule is UNIFORMITY, never
  a field list: one node-authored `max_api_calls` pins that path inline for every
  node, and a node with extra evidence (`exhaustion_reason`) keeps exactly that
  evidence inline.
  `detail:"full"` is the no-compaction verb and never folds; the read model
  (`wfcommon.execution_clocks`), the dashboard and the run record are untouched,
  and a run with fewer than two clocked nodes grows no key. The golden
  comparison carries `clocks_template` as a SANCTIONED DELTA (like `accounting`
  and `runner_live`): the frozen v1.0.15 baseline predates the fold, and the
  fold's shape, its losslessness and its no-fold cases are proven by
  tests/test_status_clock_fold_sy34220.py, not by the golden.

- test(wf): the PR #791 review-round tail tests fold into ONE shipped file
  (est-sy342.35). `tests/test_review_pr791_round2.py` and
  `tests/test_review_pr791_round3.py` become `tests/test_tail_events_window.py`:
  every behavioural check survives (the hook's 64 KiB byte budget, the returned
  ids, the torn-tail edge at the window cut, the racing-appender snapshot law,
  the sub-window growth law) and the only dropped check is round-3 c2's harness
  self-check — "one racing append landed before each ladder read" tested the
  harness, not the product. Two further cases write INSIDE the sample-to-read
  window (their write is injected at the reader's `open()`, which `tail_events`
  reaches only after its `stat()`): a 131,093-byte journal truncated to one
  21-byte complete row makes that call return `[]` without raising, and a
  21-byte journal that gains one complete row makes that SAME call return both
  ids. Net: one fewer file in the release ZIP, 477 shipped test lines for 477.
  The `tail_events` docstring now also names the sub-window caveat:
  when the sampled size is at most the window the offset is 0, so a complete row
  appended after the sample CAN still land in this call. The two sibling
  tail readers (the `_progress_for` artifact tail, the dashboard `_node_log_tail`)
  carry a one-line statement of why read-to-EOF is right there: post-sample
  appends are the artifact's own newer tail and neither caller enforces a byte
  budget. No behaviour change in any reader.
  - fix(desktop): the GateActions doc comment says `held operator gate`, not
  `held human gate` (est-sy342.53). One comment line; the vocabulary pin's
  exemption for `desktop/plugin.js` stays until the RC11 reskin retires it.

- A wall-extension grant now requires the definition to stand: on the normal spawn pump, when an amend moves a running node's effective fingerprint, the live lane runs to its own end or its wall with no `node.extended` grace, and the node re-drives under the current definition by the existing replay-skip path (budget-only amends still extend; an unreadable graph fails open; a child adopted after a runner restart still receives its extension — `adopted: true` — that path is unchanged). The amend reply's live-runner reset note says exactly this instead of promising a next-pass re-drive.

- test(gates): the gate owner-routing suite grew a real-child witness and lost
  the stub assertions it made redundant (est-sy342.18, PR #794 review
  followup). park_gate runs its until_argv through the UNPATCHED _aux_run: a
  python3 probe materialized under the run dir reports the env it actually
  received, so the pin bake (HERMES_WF_OWNER/HERMES_WF_DISPATCHED_BY from
  run.json), the HERMES_HOME pass-through, the KEEPER_INTERNAL absence, and
  the routing faces are asserted from inside the child, not from a captured
  stub dict. `via` belongs to the committed ANSWER only — it records how the
  answer was delivered — and the mirror is written before any answer exists,
  so the suite pins the mirror's face as owner + dispatched_by with NO via.
  The stub layer keeps only what a real probe cannot script: exit-code
  sequences, exhaustion, timeout bounds, and the conflicted re-park mirror's
  exact owner. Teeth: deleting the bake from the callback env turns the
  child's own report red.

- The PUBLISH SCRUB AUDIT COVERS EVERY COPIED TEXT FILE (est-sy342.65).
  `scripts/make_public.py` skipped any file whose suffix sat outside
  `AUDIT_SUFFIXES`, so the `.sh`
  scripts it copies from the repo root, `ci/` and `ue/` (ten of them) and
  one each of `.css`, `.html`, `.jsonl` and `.fixed` — 14 tracked text files
  on this repo — shipped unaudited while `docs/PUBLISH-SCRUB.md` promised
  all text files: an estate token in a shipped shell script exported with
  `0 scrub hits`. Extensionless text was already audited — all 12 tracked
  extensionless files here are text and were covered — and the old rule's
  remaining skips were the 57 `.png` binaries, correctly ungrepped before
  and after. The skip is now CONTENT-based — a known suffix is still audited
  whatever its first bytes say (a prepended NUL buys it no immunity), and
  every other file, suffix or none, is audited unless the NUL sniff says
  binary; binary blobs are still copied
  ungrepped, byte-identically. The consequence for authors:
  `python3 scripts/make_public.py <dir>` now refuses lines it used to miss,
  and the cure is a reword or a reasoned `scripts/.scrub-guards` row exactly
  as before.
  `is_text_file()` is the sniff the loop calls, so a suffix can no longer
  hide a text file from the gate.

- fix(runner): a node-targeted lane kill (`action=kill`) landing while the lane is
  parked BEFORE its spawn now ends the lane terminal `error_class=killed`. The
  three pre-spawn abort return sites in `run_child` — the refusal received from the
  admission-door gate, `cancelled while waiting for an agent seat`, and
  `cancelled at launch instant` — branched their message and class on the run's
  `_stop` event alone, while the shared abort predicate also folds in the kill
  marker and the fan-straggler flag. A killed parked lane therefore committed
  `cancelled`, and the resume law (failed+cancelled is re-driven, #7) re-admitted
  it on every scheduler pass while the run-lifetime marker kept refusing
  admission: the witnessed incident spent 481 zero-millisecond attempts in 6 s and
  stamped `(quorum already met)` on a graph holding no quorum node at all. Those
  sites now branch the kill marker first and return the shape the spawn guard
  already returns (`killed by lane kill before spawn`, `error_class: "killed"`,
  no quorum prose); `killed` is terminal, so the marker ends the lane. A real
  quorum cancel, a run stop and a fan-straggler cancel keep `cancelled` and
  today's wording verbatim, and the admission-door function's own bytes, park
  mechanics and refusal texts are unchanged (the relabelling sits at the site that
  consumes its refusal, replaces only the message and class, and keeps the door's
  real park time in `ms`). Corrected acceptance (operator ruling 2026-12-07):
  after a kill of a parked lane ZERO children are launched; with no amendment
  between park and kill there are ZERO post-kill `node.started` rows for the
  target; after a field-patch amend there is exactly one bounded replay per
  definition revision, it launches no child, and the record under the current
  definition is `killed` (the first `killed` was written under the pre-amend
  definition and does not settle the amended one; the scheduler's one start row
  under the new key is the stale-record law, not a spawn). Witnessed by
  `tests/test_lane_kill_parked_orcj9161.py` in three legs (four blockers holding
  every seat of a capped pool, the target parked at seat admission): the
  amend-then-kill incident leg, the kill-without-amend exact-zero leg (red on
  fresh main with 171 post-kill starts), and the door-park leg driving the real
  door on its documented input; a fixed ceiling bounds the target's event surface
  (7,901 target rows on the pre-fix bytes) and no `(quorum already met)` appears
  anywhere in the run dir.

- perf(door): the run/preview answers collapse the resolved `{node: model}`
  table to ONE summarising row when every row is the seat-default row —
  `models: {"*": "(seat default)"}` instead of N identical rows (~26 B/node;
  measured on 25edf80c: 1,040 B of a 2,116 B run answer at 40 nodes, 10,400 B at 400).
  `*` can never collide with a node id (ids validate alnum-start
  `[A-Za-z0-9_.-]`), node membership stays recoverable from the same
  answer's grouped `routes` echo, and ANY differing node keeps the full
  per-node table verbatim. The resolved table behind the wire (route
  enforcement, billing, the committed graph) is untouched — a wire-only
  collapse at the two RUN answer sites (run, run dry_run), following the
  grouped-echo precedent (est-sy342.20). The amend/diff surfaces are
  deliberately NOT folded: est-sy342.51 (#840) already scales the default
  preview with the amendment (touched nodes only) and `detail:"full"` is
  the no-compaction verb. Measured run answer: 10 nodes 1,096→859 B,
  40 nodes 2,116→1,099 B, 400 nodes 14,359→3,982 B. Witnessed by
  tests/test_models_collapse_agentbytes.py (RED on 25edf80c, 11/11 GREEN).
  - feat(wake): the three terminal wakes (`run.done`/`run.partial`/`run.failed`)
  carry one runner-computed inert `digest` pointer in the #501/est-mnd
  position — counts by node disposition over the current graph (the ONE
  validity rule `node_rec`: stale or absent records read pending, never as
  facts) plus the failed/partial node ids with their `error_class` — so a
  woken agent can report or triage WITHOUT the follow-up `status` call the
  bare wake forced (an 18.8 KB status on 40 nodes, a whole extra turn on the
  most common journey). Bounded whatever the graph size: ≤5 listed entries,
  `failed_more` keeps the total exact, the serialised digest under 640 B;
  unresolvable graph => field absent, never fabricated. `run_dir` now rides
  `run.partial` too (its body points at the budget ledger under the run
  dir). Template bodies stay verbatim (the table is still the only prose
  author); identity/dedupe/ledger-row semantics untouched — the digest is
  computed AFTER the discriminant. Measured wake text (lane harness, 40-node
  fixture): run.done 576→608 B, run.failed 884→1,047 B, keyed run.partial
  382→541 B — all three still under 1.1 KB; the follow-up status they no longer
  force is 6.1 KB on the same 40-node fixture after #842's clocks_template
  fold (18.8 KB before it). Review pass (M1/M2): the counts ride the read
  model's OWN derivation through its shared helpers (`workflow_nodes`,
  `node_rec`, `prune_states`, graph from disk) so the digest never
  disagrees with `status` for the same final state — an `on_exit` agent is
  never verdict math and pruned-but-uncommitted nodes read skipped on both
  sides — and the digest is computed ONCE PER WAKE INSTANCE (memo on the
  instance identity), not once per retry-ladder attempt. The run.partial
  render pin in
  tests/test_wake_payload_pointers_501.py is a sanctioned delta (same
  accommodation E13 made for gate.held); contract witnessed by
  tests/test_wake_digest_agentbytes.py (RED on 25edf80c, 17/17 GREEN). Note:
  the UNKEYED finalize run.partial shape is identity-skipped on 25edf80c and
  here alike (pre-existing, reported not fixed).

- perf(metrics): a node or fan-out-item settle reads the ONE child it just
  committed through a title-range index seek, not a scan of the whole shared
  session database. `_stamp_served` passed `child_metrics` the run-wide
  `title LIKE 'wf:<run>:%'` fold at EVERY settle — a full-table SCAN linear in
  EVERY run's rows on the estate db that all runs on a home share (recon D4:
  up to 128.5 ms at 100k rows; a width-8 fan-out paid it 8x per fan-out node).
  The settle now passes the exiting child's skey, narrowing the query to a
  case-SENSITIVE title range `[skey, skey#b)` that SEEKS the core's existing
  `idx_sessions_title_unique` — flat ~0.17 ms regardless of table size
  (measured on a synthetic 100k-row db: 16.6 ms -> 0.17 ms per settle, 98x;
  8-item fan-out 133 ms -> 1.4 ms). Provably identical for the settle read: the
  fold keys a row by `title.split("#a")[0]`, and `#a < #b` puts EVERY attempt
  suffix of the skey inside the range and every other key outside, so a
  case-variant or wildcard title — which folds under a DIFFERENT key the
  settle's `.get(skey)` never reads — cannot change the committed metrics,
  served_model, or route verdict. The run-prefix LIKE is kept as a guard (an
  skey from another run still reads {} as the run-wide fold would), and the
  run-wide path (skey=None) keeps the case-insensitive LIKE untouched for its
  iterating consumers (`_budget_refusal`, `run_child_metrics`). The deliberate
  uncached budget-gate read (wf.py:234-237) and the bd_2026-12-25-cj2
  lock-retry loop are unchanged. Witnessed by tests/test_settle_skey_seek.py
  and a base-vs-branch fold differential (1k/10k/100k rows, case variants,
  `%`/`_` titles, prefix run ids).

- perf(status): the `status`/`wait` read path derives each run file ONCE per
  call instead of several times. The read resolver takes the winner's `run_state`
  from the pick law's own view check (`wfcommon.find_run_state` — the same winner
  in every intact/torn/twin case, and a single-root resolution answers from a
  direct `(root/run_id)` probe instead of enumerating the whole runs root, which
  scaled linearly with the estate's thousands of run dirs); the graph the state
  publishes rides the exit-verdict check and the child-metrics fold
  (`runner_exit_read(graph=)`, `run_child_metrics(graph=, records=)` — the
  bd_2026-11-25-cj2 one-revision law, so a response can no longer ship a fold
  read from a different record era than its loop); every node record is read
  once into a response-level map instead of six times; `inbox.jsonl` is read
  AND parsed once per call instead of per node (an absent inbox is probed once
  per call by sentinel, not once per node); `events.jsonl` is read whole
  exactly once per call instead of twice (the double derivation is gone — the
  read stays the base strict whole-file read; a bounded tail was tried and
  dropped: it answered verdicts from byte shapes no writer emits); and
  `wait`'s terminal status rides the tick's own derivation instead of
  re-resolving. Measured on this host under concurrent lane load (median of
  7, 40-node finished run): 311 opens, 4,332 json parses, 2 lock-probe spawns
  and a runs-root scandir per status became 98 opens, 245 parses, 1 spawn and
  no enumeration — wall 40.8ms to 18.5ms; 400 nodes: 114.8ms to 42.6ms; an
  unknown id at a 3,000-dir root: 12.4ms to 0.04ms; wait on a finished run:
  86.9ms to 34.4ms with 5 derivations becoming 2. Payloads byte-identical
  across the differential corpus (finished / mid-flight / held / failed /
  fan-out / steered / twin / torn / 3,000-dir root, plus two corrupt-event
  fixtures: one line over the tail window and invalid UTF-8 before it).
  Witnessed by tests/test_status_read_once_wsr.py.

- perf(wake): one notify() parses events.jsonl ONCE, and the fan-out straggler
  wake fires AT the grace-floor crossing instead of up to one poll late. The
  durable amendment generation (rev) had two consumers inside a single notify()
  — _wake_identity (the rN suffix of the transition discriminant) and
  _wake_subject_fields (the rev field of the persisted trio row) — and each ran
  its own FULL read of the ledger. The value is a whole-file count of
  graph.amended lines (an amended line can sit anywhere, so no bounded tail can
  prove it); notify() now reads it once and hands the parsed value to both. The
  fan-out straggler watchdog slept a FIXED poll_s between evaluations, so a
  crossing (verdict trips the instant oldest_open_age > floor_s, a pure function
  of time and cohort) could sit up to poll_s unnoticed — production default
  grace 180 > poll 30, the fat-tail census shape. It now waits until the
  computed crossing, min over launched open items of max(t0, launch) + floor_s,
  capped at poll_s so a clock problem can never strand the thread longer than
  the poll it replaces; post-fire cadence, the once-per-wave latch, the coalescer
  window and every ledger row stay exactly as the base writes them. Measured:
  notify() events.jsonl reads 2 -> 1 (run.failed 3 -> 2, the remainder being the
  funnel's own out-of-scope read); at 20,000 ledger lines median 28.1ms -> 14.3ms;
  straggler wake lateness (oldest_open_age_s - floor_s) on a grace-10/poll-8
  fat-tail fan-out 5.80s (base, fires at the t=16 poll) -> ~0.2s (branch, fires
  at the crossing). Rows byte-identical across a 18-case x 3-ledger-size
  differential (gate.held / node.action_required / run.done / fanout.stragglers /
  unmapped / run.failed at 10, 2,000 and 20,000 lines). Witnessed by
  tests/test_wake_single_events_read.py and
  tests/test_straggler_fires_at_crossing.py (both RED at base).

- perf(wait): `wait` notices a finished run within a fraction of a second
  instead of at the next fixed 2 s poll, and a quiet long wait derives the
  read model exactly as often as the base loop did. The blocking loop was
  `run_state` + `time.sleep(2)`: a completed short run cost the waiting agent
  a measured median 1.96 s / worst 2.19 s of dead air after `runner_exit.json`
  landed, and every 2 s tick re-derived the whole read model inside the
  gateway (~17 ms + one lock-probe child, up to the 330 s self-yield). Each
  tick now costs ONE stat of the run's exit receipt — the runner's one
  terminal write per process (first verdict wins; a resumed runner unlinks
  it) — and a full derivation happens when the receipt moved (a finished run
  is noticed within the next sub-second tick at ANY point in the wait) or
  when the 2 s backstop, the base loop's own cadence, is due; so anything a
  stat cannot see (a silently dead runner releases its flock without writing
  a byte) is still caught within the base 2 s, and `events.jsonl` is
  deliberately NOT watched: a trigger on it would make the derivation rate
  track run chattiness. The decision block is byte-identical and still
  stands on ONE full `run_state` read (the A2 one-read law): the gate can
  only make that read happen sooner, never skip one the backstop owes, and
  never feeds a decision itself. Measured (n=5/scenario, real runner + fake
  child, base 25edf80c): completion notice median 1.52-2.02 s -> 0.27-0.41 s
  (worst 2.18 -> 0.48) across 0/300 ms/2.5 s children; wait wall 2.24 s ->
  0.98 s at 300 ms; full derivations per wait identical (4-5); timeout path
  unchanged (4.46 s wall, 5 derivations both sides); masked wait payloads
  identical across all four scenarios. Witnessed by
  tests/test_wait_receipt_gate.py (red at base: 1.86 s / 2.25 s; green at
  branch: 0.13 s / 0.63 s; quiet 8 s wait: 7 derivations <= the 9 bound).

- docs(examples): re-render the ten examples/diagrams rasters whose candidate
  JSON the operator-vocab change updated (est-sy342.54 followup to #826). The
  rasters still carried the pre-vocab human-hold wording in sublabels and card
  text while the candidate digests had moved; every affected png was re-shot
  through the vendored archify oven with a local chrome-headless-shell CDP
  capture, the QA receipts and the derived table are restamped, and the old
  png shas no longer appear in the table.
## 2.4.1 — 2026-12-06

- fix(door): a dirty-lane verdict now rides `amend`/`wait`/`status` instead of
  hiding in `events.jsonl` (est-sy342.21). `workflow amend` on an interrupted
  run with a dirty lane now answers with `lane_wreckage:[{node,lane,dirty,
  bank_patch,bank_cmd}]` — the boot refusal's shape — `applies` names the
  BLOCKED re-drive, and the hint leads with the bank command instead of
  promising that continuation is automatic; the lifecycle is unchanged (respawn
  still attempted, graph swap still durable). The boot's wreckage scan moved to
  the shared `wfcommon.lane_wreckage_scan` and is scoped to will-rerun lanes
  (`skip_committed=True`, filtered by the ONE `node_rec` validity rule): a
  replay-skipped node's post-commit dirt no longer holds the run hostage, while
  a def-drifted verdict reads pending and stays scanned; the retry seam keeps
  the unscoped scan because there the node IS about to re-run. A dead
  interrupted run refuses fresh: `status` gains a `lane_wreckage` key,
  `explain` names the blocker, and the `next` row carries `blocked_by` plus the
  exact `git stash push` command (or the `wip/<node>.patch` path) — bank the
  WIP and the same read returns a bare `wait`. Door and boot call the SAME
  function; scan-free and fail-open laws hold at every call site. Witnessed by
  tests/test_lane_verdict_door_sy34221.py (17/17, boot scope in-process through
  `wf.main`).

- refactor(wf): the cue publish path lost its membership guard and the
  synthetic A10 test leg (est-sy342.23). The poller thread is the ONLY
  fetcher-map eviction owner, so the `_cue_fold_due` publish-membership guard
  was an unreachable branch: publish is now unconditional, and the docstring
  describes eviction honestly — expiry is dropped when the NEXT cycle observes
  it, not at the expiry instant, and a long in-flight fold may publish just
  before the following scan. No behavior change for any caller (net -6 lines);
  A5 still pins the real eviction contract in
  tests/test_poll_storm_bound_40zxg17.py.

- fix(wf): the session-close hook's tail read is now explicit against concurrent appends
  (est-sy342.30, #791 round-3 follow-up). `wfcommon.tail_events` sampled the
  size once, sought to `size - window`, then read to EOF, so a racing appender
  inflated the hook's one 64 KiB budget (1,114,163 bytes measured at base for a
  65,536 contract) and moved what "the tail" resolved to mid-read. Every read
  now takes at most `window` bytes at the anchored offset: the caller budget is
  a hard per-read cap and post-sample appends land in the next call's
  snapshot. Quiescent-file behavior is byte-identical; tests/
  test_review_pr791_round3.py pins the hook path, the uncapped ladder's
  per-read window schedule, and per-call liveness (RED at base). No new knobs.

- A parked machine gate (`wait`) no longer freezes the rest of the run's spawning. The
  pump pass re-picked the still-pending parked gate and returned before the spawn stage,
  so a ready wait gate stopped EVERY new launch until it settled (field-proven 2026-12-06,
  run 20990101-000073-fixtu: zero `node.started` for 184 s after `gate.parked`): the pump
  now looks past the gate its own park parked and falls through to the spawn stage; a hold
  announced inside a pump pass defers exactly like the outer-path rule; and a pump pass
  never takes a quiescent verdict around a live park (no finalize, no `graph stuck` from
  inside the pass). The gate still commits at its own deadline mid-run, its own descendants
  still wait, and the re-park still anchors to the first park — the documented continuous-
  scheduling law (grammar.md, `park_gate`) is now what the code does. No new knob. Pinned
  by tests/test_parked_gate_pump_sy34231.py (red-first at d148d05c, per-hunk mutation
  matrix in the PR).

- A fan item whose child dies `session_create_failed` now rides the node's
  transient retry ladder instead of dead-lettering the roster at attempt 1, and a
  fresh create failure is VISIBLE to the admission door. Field-proven 2026-12-06
  (live 2.3.1, runs 20990101-000075-fixturexxxxxxxxxxxx et al.): at a full gateway,
  titled creates fail in bursts that clear minutes later — 13 failed creates in 8
  minutes across three runs — every fan burned its queue one item per ~34 s at
  attempts=1, and `status seats:true` stayed green the whole storm because the
  ledger stamped create deaths `other`. This reverses #787's terminal contract on
  fresh evidence: the trailer death is STRUCTURAL zero tool calls, so a missing
  state.db row is the shape of the death, not replay risk (`_STRUCTURAL_ZERO_CLASSES`
  excuses the lookup miss for this class ONLY); positive billed-row evidence
  (api_calls > 0) still keeps the death terminal, `retry {"transient": 0}` still
  opts the author out, and #778's deleted rung/classifier/knob stay deleted — the
  re-drive is the EXISTING ladder. Every create death now stamps the door ledger
  `create_failed` — the two-sided pin on a FAST (<=60 s, the convoy wall) rc!=0
  capture; a slow death proves the create was alive (door signal: >=1 amber, >=3
  red, convoy semantics unmoved, `door_view` gains `create_recent` additively) —
  and sets the RUN's refill hold: the one gate point (`_door_gate_wait`, every
  spawn path) starts no new spawn of the run inside the backoff window — the
  instant fan refill that fed the burst is now paced by the run's own schedule,
  deterministically (no rate-limit jitter dice; a hold park also debits the
  visit's red-park budget, and the door's park helper moved to the monotonic
  clock like every other park owner). No new knob. Pinned by
  tests/test_fan_create_retry_scf34.py (red-on-main at 3c1a352d) and the reworked
  tests/test_session_create_terminal_scf.py; death-table, door docs, and the
  runtime incidents class table updated.

- fix(amend): the pure-append answer on live lanes is now CERTAIN, not hedged
  (est-sy342.38, PR #809 review follow-up). `will_reset_running` had named every
  RUNNING spawn record at admission ("Recovery with a fresh runner MAY reset
  live work") — wrong in both directions: a live runner consumes an append at
  node-fire and its own live lanes ride the hot reload (the `_live_ids`
  anti-relaunch law never re-launches a running node), while a dead runner's
  recovery re-drives each record for certain (first pass re-spawns, the respawn
  seam reaps prior-generation survivors with proof; the solo branch never
  adopts). The preview now splits the class: `will_reset_running` names only
  real resets (moved def, dead spawn record, child parented outside the current
  runner, or any live record under a dead runner), a new `will_keep_running`
  names the lanes the live runner keeps, and `runner_live` rides whenever a
  live record was observed so the pair is self-describing. `_spawn_rec_identity`
  gained `ppid` (procfs/ps, absent never guessed) — unknown parentage counts as
  reset, so every real reset stays visible and survival is promised only where
  the engine proves it. #366's naming holds byte-shape for the dead-runner
  class its fixtures used. New tests/test_amend_reset_semantics_sy34238.py
  pins all seven classes plus the door note wording (17/17, RED at base: the
  key split and the certainties); the original live run was never amended.

- known issue (unchanged since 2.4.0): rework loops — a run can settle while a
  sibling rework round is still live, and a reviewer whose fixer differs can
  certify a fixer version that a later round supersedes. Fix in review: #808.

- known issue (unchanged since 2.4.0): the continuous scheduler can launch a
  node a second time when its lane commits and retires in the middle of a
  scheduling pass (est-sy342.29). Seen under CI load with instant fake
  children; no duplicate launch was found in a 188-run field scan. Present
  since v2.2.0. Fix in review: #811.
## 2.4.0 — 2026-12-06

- feat(wf,validate): `wait.check_timeout_s` — machine-gate probe budget
  decoupled from polling cadence (est-orcj9.214). The park loop ran each
  `until_argv` attempt under `timeout=min(every_s,300)`, so the cadence was a
  hidden kill budget: a 10 s cadence SIGKILLed a slow CLI-writeback probe
  (last_exit -9) every tick while the park itself looked healthy, and the
  repo's own timing families had already been re-timed twice around the trap
  (#592, #699). An explicit `check_timeout_s` (0 < S <= 86400, requires
  `until_argv`) is now the per-attempt budget; absent it, the legacy cap
  stands, so existing graph bytes change no behaviour. Either way the ACTUAL
  cap is surfaced: `check_budget_s` rides the parked mirror, every failure
  record, and the released gate answer (added to the closed `GATE_OUT_CHECK`
  set), and the kill/timeout text names its source (`wait.check_timeout_s` vs
  `cadence cap min(every_s,300)`). A budget request clamps to the remaining
  park deadline, so one probe can no longer overshoot `timeout_s` by a whole
  budget. `validate` gains a fourth advisory class: a cadence-capped budget
  under the 30 s subprocess floor warns at authoring time — never fatal; an
  explicit budget below the floor is an informed choice and stays quiet.
  Witnessed by tests/test_gate_check_budget_fb214.py: validator refusals and
  advisory negative controls, a 0.6 s probe releasing under a 0.2 s cadence
  (red at base, where it burned the full park timeout), named-source budget
  kills, and the deadline clamp.

- fix(gates): residency refusals now name `WF_ARGV_STABLE_ROOTS` (est-orcj9.238).
  Both refusals — the `until_argv` machine-gate finding in `wfcommon.wait_spec_ok`
  and the cron-shim bake refusal in `cron_bridge.write_shim` — told the operator to
  "use a stable install root" without naming the knob that widens the root set, so
  the error was a dead end for anyone who had not read `references/grammar.md`.
  Both messages now end with `(WF_ARGV_STABLE_ROOTS declares additional roots,
  path-separated)`, matching the real pathset split in `stable_argv_roots`.
  Witnessed by tests/test_argv_residency_7ncu0.py: two checks pin the knob name
  into the `until_argv` finding and the bake `ValueError` (red at base 77004382,
  green at the PR head).

- fix(door): fanout quorum copy follows the flipped 2.0 default race (est-orcj9.515).
  The 2.0 flip (#744) moved the fan-out runner to a zero-loss default race at n>=3
  and left the registered graph description behind, still asserting "when unset
  there is NO default — the fan-out waits for every item": a seat reading the door
  at authoring time got the pre-flip race model. The quorum segment now describes
  the post-flip shape — an authored `quorum` is the race; unset is a zero-loss
  default race at n>=3 (majority `n//2+1`, UN-STARTED lanes cancel at the quorum
  moment, RUNNING lanes always land); n<=2 and the authored `quorum_mode:"all"`
  opt-out wait for every item; `quorum_drain_s` authors the bounded drain. Text and
  witness only — no runtime keys, validator rules, or event shapes change —
  re-pinned by tests/test_door_quorum_copy.py with a negative pin against the stale
  "there is NO default" sentence.

- fix(gates): residency re-validation of a parked machine gate informs, never
  kills (est-orcj9.233). The submit door validated `until_argv` with
  `argv_residency(allow_templates=True)` while the park's check branch
  re-validated STRICT (#570 guard): any finding — a `{run.*}` token the door
  had accepted, a probe materialized under the run's OWN volatile work_root,
  or a once-resident literal flipped by a repinned respawn env
  (`WF_ARGV_STABLE_ROOTS` is read at check time, and the nightly plugin bump
  respawns runners) — failed the gate `precondition` and killed an
  already-accepted park (field shape: an 18 h zero-token park plus its close
  arm lost to a plugin roll-forward; the #475 doc law already promised runner
  re-validation never strands a run). The strict call path is deleted, not
  branched: the check branch now calls the SAME lenient validator as the door,
  and a finding logs `gate.wait_residency_warned` once per park identity —
  findings, active stable roots, migration hint — with the
  `residency_warned` stamp riding the parked mirror across respawns; the
  probe's exit and the park's own deadline/watchdog own the verdict. Strict
  residency stays a submit-time law (the door refusals are unchanged).
  Witnessed by tests/test_gate_park_residency_lenient_orcj9233.py (red at
  base: template park refused on the first tick, work_root park refused and
  re-refused on respawn): submit parity, warn-once across a simulated respawn
  with the park released by a clean probe, no precondition record, and the
  dead-path shape keeping its probe cadence; the amended wake block in
  tests/test_argv_residency_7ncu0.py now pins warn-and-hold-to-deadline.

- feat(gc): the ONE bounded `gc` verb — terminal run-dir reaping plus lane
  worktree disposition (est-orcj9.305, folds est-cjdo4's reap law). The run
  lifecycle had no terminal reap-or-commit step: `finalize()` commits verdicts
  and reaps nothing, `scripts/retention.py` carried the size-cap law with
  ZERO call sites in the runtime, and the field answer was hand-rolled estate
  cron — which timed out 2026-12-03 and went silent 2026-12-02 while husks
  piled up (gateway ~2.1G in 143 terminal dirs, one peer laptop face 84.5 GiB
  and growing, census est-cjdo4). `python3 wf.py gc` / door action `gc` now
  owns the whole pass, default DRY RUN (`apply:true` cuts, the
  dry-then-apply cycle the census demanded). Deletion is gated three ways:
  only dirs matching the run-id shape `^\d{8}-\d{6}-` (the landmine law —
  `library/`, dot-state, and dash-date residue survive unlimited passes),
  only dirs whose `runner_exit.json` is PRESENT (terminality by presence;
  the reason is recorded, never matched, folding the stopped/blocked class
  into terminal — the first census's recommendation), and only past a grace
  window anchored on the NEWEST package file, never the dir mtime. Before any
  cut the metadata set (graph/run/exit records, nodes/, logs/, transcripts —
  minus `work/` and `*.corpus/` subtrees and >8 MiB singletons) is tarred to
  `<runs_root>/gc-archive` and its sha256 sidecar VERIFIED BY RE-READ; a
  failed tar or mismatch skips the cut (fail-closed toward keeping bytes).
  Work dirs go past `grace_days` (default 2), whole dirs past `age_days`
  (default 14), payload shapes past the folded size cap (default 4 GiB,
  retention.py rule A); `.owner-held`/`OWNER_HELD` markers and `protect`
  names skip a dir whole (the folded pin law). The lane pass audits worktrees
  DECLARED in terminal graphs (`repo:` lanes) and prunes ONLY
  MERGED-and-clean LINKED worktrees via `git worktree remove` — dirty,
  unmerged, detached, and main checkouts are typed and reported, never
  touched; the payload is bounded at every scale (report/cut caps with
  explicit omitted counts). `scripts/retention.py` and its suite are deleted
  as superseded (net −471 script lines; the drill-scratch/cache classes were
  estate-vocabulary and never wired — banked for redeployment at the retire
  root); `references/operations.md` states the gc contract where the
  "deployment janitor" escape hatch used to point a finger at nobody. The CLI
  rides the SAME door pipeline as `redrive` (spec-load, `handle()`, no
  second validator, no invented defaults). Witnessed by
  tests/test_gc_verb_orcj305.py (red at base e9f7b1b0): fold, gate, grace,
  tar-verify, cap, protect, lane, idempotency, window-refusal, and CLI laws.

- docs(door): name the on_skip default in the `workflow` tool description
  (est-orcj9.18, skipped-gate law doc half). The engine prunes on a false
  `when` — `get("on_skip", "prune")` on every skip path in wf.py — and
  references/grammar.md documents `A false predicate defaults to
  on_skip:"prune"`; the door's own graph-description line had been deleted
  after it was caught claiming the opposite, leaving the description silent
  so an author who never opens the reference cannot see the prune default.
  One sentence restored, converging the doc TO the engine (not the reverse):
  both estates' graph censuses (67/41/0 shelf and peer 17/25/0 + 15/22/0
  mirrors) show zero live graphs relying on the default, so direction costs
  nothing and honesty is free. tests/test_skill_docs.py now pins the
  description↔grammar↔engine parity line (RED at base). The run.done
  skip-ledger enforcement half of the adopted law is carved as a design
  child on the row so this PR stays doc-only.

- fix(door): launcher identity ranks the HERMES_PROFILE env before owner settings
  (est-orcj9.288). An env-carrying seat — a launcher that exports the seat profile
  into the seat process — on a ROOT-home gateway stamped `provenance.owner`
  `"default"`: `launcher_profile()` ranked only the profiles-path signal and
  `settings.profile`, so the door's own shelf re-save leaked the default identity
  onto rows the seat wrote (measured on a real peer-opinion re-save). The ranking
  gains a stage between the two: a safe name (the same `_PROFILE_NAME_BAD` rule
  node `profile:` keys use) whose profile home exists under the resolved root
  answers the seat name. The stage DEGRADES, never raises — unlike a ghost
  `settings.profile`, which fail-closes at the door (#46 R1), ambient env is not
  an owner declaration, so an unsafe name or a ghost home skips the stage and
  unrelated saves keep resolving exactly today's bytes. Witnessed by the resolver
  matrix `tests/test_tool_bridge_settings_9c41e2b7.py` case (i) plus reader
  parity: env-carrying root home stamps the seat (red at base — that is the
  leak), env beats `settings.profile`, a resolved profile home still outranks
  env, ghost/unsafe names fall through, and a pinned `act_save` carries the seat
  name in its shelf bytes across door/runner/dashboard. The suite strips ambient
  `HERMES_PROFILE` (a lane-identity key, same law as `HERMES_SESSION_*`) so a
  lane shell's seat env can never decide identity outcomes.

- fix(door): a tier/seat-alias target's provider beats an inherited `defaults.provider`,
  and an echo-only liveness ping can never report `alive` (est-sy342.3). A graph with
  `defaults.provider` bakes that provider into every node def before resolution, which
  silenced both the alias bake (gated on `not provider`) and the est-55z04 expansion
  (gated on `not tier`), so a foreign-provider chain (`topTier -> midAlias ->
  example-provider/example-model-1`) was sent verbatim to the inherited endpoint: the
  door reported the INHERITED provider with the bare alias and an endpoint that answers
  any model name pinged `alive` — silent wrong-model execution at the judge (field run
  20990101-000068-fixturexxxxxxxxxx).
  `_resolve_models` now takes the graph's inherited provider (`default_provider`) and
  lets the resolved chain (walked door-side over the ONE alias-vocabulary site) override
  it, baking the target provider and noting the override on the route entry
  (`provider_override: {from, to, named_by}`); an author-pinned provider keeps est-55z04
  law (matching target expands, foreign target untouched — no guessing). The ping law
  follows: the recorded-route echo proves nothing on its own, so `alive` now additionally
  requires the provider's model catalog (`hermes_cli.models.cached_provider_model_ids`,
  the picker's own primitive, in the ping child too) to admit the model; an omitted or
  unavailable catalog yields `liveness: unknown` with the reason — warn-and-surface
  (#152be7f7) intact: never `dead`, never a block. Witnessed by
  tests/test_alias_provider_inheritance.py (RED at e9f7b1b0); the liveness contract
  tests' fake endpoints now disclose their served catalog.

- fix(door): a non-fanout agent goal with a literal `{placeholder}` now gets a
  door WARNING (est-orcj9.44). The warn-only `_dangling_placeholders` scan had
  exactly one runtime caller — the fan-out goal render loop — so a plain agent
  goal carrying `{item}` or `{name}` passed the door silently and rode into a
  live prompt (witnessed by run 20990101-000032-fixturexxxx, V16). The scan
  moved to `wfcommon` (re-bound in `wf.py`, fan-out answers byte-identical) and
  the door calls it for non-fanout agent goals at validate and at run, after
  `run.*` binding substitution: advisory `{node, field:"goal", msg}` rows ride
  the existing `warnings`/`run_warnings` channel and NEVER refuse — intentional
  literal braces stay legal and the row names them. Fan-out keeps its per-item
  `item.goal_dangling` spawn event as the only fan-out channel; prose braces
  like `{ok, findings}` and bound `{run.KEY}` refs stay silent. Witnessed by
  tests/test_goal_placeholder_door_warn.py (red at base e9f7b1b0, green at the
  PR head).

- fix(door): amend asks for a token only for COLLATERAL damage (est-orcj9.141). The
  amend door computed the {added, removed, changed, will_rerun} preview and then WROTE,
  reporting the lists only in the response — a whole-graph resubmission with
  reconstructed defs silently invalidated committed done receipts (field incident: an
  append requeued two done nodes and the receipts survived only because the author
  stopped the run within 16 seconds). The first guard over-corrected: computed on
  post-bake bytes, it refused the door's own documented flows — the amended-roster case
  ("change a done node's def, it re-runs") needed a token, and any defaults-only amend
  was refused on churned bake alone. The guard is now COLLATERAL-scoped and compares
  AUTHOR bytes (baked defaults fill and `defaults.context` preamble stripped, efp-inert
  keys excluded): a def edit the amendment itself makes IS the expressed intent and
  auto-acks that node's receipt, landing with no token, and a defaults-only amend lands
  with nothing named at all. A real write still refuses typed
  `amend_invalidate_needs_ack`, before graph.json, `amends.jsonl`, or `restart.request`,
  when the re-run set would newly destroy a committed done/partial receipt the
  amendment does NOT edit — collateral — naming every one; `accept_invalidate` stays
  (bool acks the collateral set, or a node-id list naming every collateral id; an id
  missing from the list keeps the refusal and names it). Preview rows carry `ack`:
  `"def-edit"`, `"accept_invalidate"`, or `null` (collateral); the applied response
  echoes the classified set. The efp law still charges for defaults churn — def-bearing
  keys (`context`, `reasoning`, `model`, `provider`, `schema`, `retry`, `after_partial`)
  re-hash baked defs and the re-drive re-runs every affected receipt — but the guard
  reads `will_rerun`, which names them, without gating. Append-only amends never
  trigger the guard and `failed`/`skipped` records are never gated — it protects
  accepted work, not recovery. Attribution is against the on-disk graph head: records
  already stale under the current graph (the aftermath of an earlier acked amend) never
  re-gate a follow-up write, so the guard catches the moment of destruction, not its
  wake. A def-only edit of a committed node with no new nodes still re-runs its
  descendants: append-only does NOT ack collateral receipts belonging to nodes the
  amendment never edited. Witnessed by tests/test_amend_invalidate_ack_orcj141.py
  (32 checks: typed refusal with nothing-written byte pins, dry_run/diff naming, the
  no-token def-edit re-run, bool/list/auto-ack-only acks, append-only pass, the
  failed-record re-drive flowing free, defaults-churn and context-preamble lands with
  will_rerun informed, patch-form collateral, and the aftermath no-re-ack law).

- fix(wf): a `timeout` death no longer blind-retries a `repo:` node whose lane
  the dead attempt left dirty — the bounded rung is refused typed
  `lane_wreckage` BEFORE it is spent (est-orcj9.383). The clean-lane law already
  had two checkpoints (boot admission, commit review) and the retry seam was
  the gap between them: a wall death mid-write leaves tracked wreckage in the
  lane, and the one automatic re-drive executed straight onto it, dying the
  deterministic `lane dirty after commit-time review`
  (`incomplete_work`) death the runner could have predicted (field: run
  20990101-000019-fixturexxxxxxxxxxxx — implB a0 wall-died mid-write, a1 burned
  its single re-drive on the commit-time review). The retry seam now calls the
  SAME scanner the boot assert uses (`_boot_lane_assert`; no new git plumbing)
  for `eclass=timeout` on a node with a `repo:` declaration — dirty lane logs
  `node.retry_refused` and commits `failed`/`lane_wreckage` BEFORE the backoff
  wait, the budget draw and the Popen, naming the dirty files, both banking
  paths (`git stash push -m redrive:<run>:<node>`, `<run>/wip/<node>.patch`),
  the #131 corpse bank (`banked` rides the refusal; the attempts_log entry
  carries `retry_refused` and stays harvested-honest), and
  `scripts/lane_recover.py --run <run> --node <node>` for the dead attempt's
  journaled tool writes. A CLEAN lane (the dead attempt committed its work), an
  UNDECLARED lane (scan-free law), and git-unable lanes (fail open) resume
  byte-identically; the guard is scoped to `timeout` — every other bounded
  class re-drives exactly as before. Witnessed by
  tests/test_lane_wreckage_retry_orcj9_383.py: in-process refusal rows (respawn
  never called, budget untouched, banked/harvest ride, event pinned), a
  full-run row where the real wall kill produces one child, the typed
  `node.failed`, and a downstream that never executes onto the wreckage, and
  the clean-lane control run completing done.

- feat(seats): the validator supports an operator-set pool over 64 —
  `SEAT_CAP_CEILING` widens 64 -> 128 (est-40zxg.3). The band is a sanity
  bracket, not a capacity model, and the 100-session program measured the
  allocator beyond the old top: a probe of the real flock/ticket allocator
  held 100 synthetic tickets, queued the 101st, admitted it on a release, and
  drained clean. A knob naming 4..128 validates through the ONE validator
  (floor 4, default `SEATS_DEFAULT`, and the explicit `0` off-sentinel all
  unchanged); 129 and the malformed shapes keep the typed `seat_cap` refusal
  naming the band, and every band site — death table, operator playbook, seat
  admission, grammar, the runtime seats doc, AGENTS.md — re-pins to [4, 128].
  Mixed generations are pinned by law: a runner still on the old 64 ceiling
  reads an over-64 `.cap` loudly and PRESERVES the bytes (the read path never
  writes), so an old/new runner mix cannot corrupt the pool; a stock acquire
  still re-mints an out-of-band `.cap` down to its own seed, so raise a live
  pool only with every writer on the widened band and restore the cap before
  rollback. Production widths past 64 ride the live qualification ladder
  (est-40zxg.14/.15), not this constant. Witnessed by
  tests/test_seat_cap_override_856.py (100/128 accepted, 129 refused, the door
  admits a 100-seat env) and tests/test_seat_cap_provenance_w2n14.py R6
  (warn-and-preserve across the generation boundary).

- feat(wake): wake delivery truth on the door face (est-orcj9.27). The
  registration-time route check E11 shipped at admission (notice_route.json +
  the typed notice.route events line) had no door face and wake.jsonl had no
  run-level aggregation, so wake-first guidance stayed ungated on delivered
  evidence. `status`/`wait` now carry a `wake` payload — the
  `wfcommon.wake_tally` read over the probe: one count per transition instance
  (dedupe by instance id, last-row-wins; buckets delivered / missed
  (nowhere-ever) / unsettled (try-later) / suppressed (recorded decision not
  to push); id-less fail-open rows name no instance; an absent or unreadable
  ledger claims nothing) — plus `route:"unreachable"` and `route_error_class`
  when the run's admission stamp says no wake transport resolves; the live-row
  wake note then degrades to "watch with status/wait" instead of promising a
  dead push. `finalize` computes the SAME tally after the terminal wake, so the
  verdict line reports its own delivery: `WORKFLOW_DONE <run> wake: 3/6
  delivered` (E11's `notice_drop=<class>` tail keeps its place).
  Witnessed by tests/test_wake_delivery_truth_orcj27.py: red-first at base
  (route-on-status, note-degrade, tally, terminal line), driven through a real
  sink (delivered:true) plus hand-written timeout/nowhere-ever/suppressed/
  id-less ledger rows, pinning dedupe-by-id and the exact terminal ratio; the
  22-suite wake-matrix + door/docs neighborhood is green unmodified.

- fix(gates): machine-gate callbacks get validated owner routing from the run
  (est-orcj9.215). An `until_argv` probe acts in the run's name, but the gate
  spawn baked run-identity pins only (the #243 re-pin: `HERMES_WF_RUN_DIR`,
  `HERMES_WF_RUN_ID`) while the ambient env passed unfiltered — no owner
  routing ever reached the callback, so a consumer could not distinguish the
  run's native owner from inherited process residue (incident: a fresh-state
  probe whose consumer refused `Missing actual requester binding` before
  registration, leaving the queue empty). The probe env now ALWAYS bakes
  `HERMES_WF_OWNER` / `HERMES_WF_DISPATCHED_BY`, derived from the run's own
  `run.json` (the door's `owner`/`dispatched_by` stamps): run-derived, always
  override ambient, and the empty string means the run claims nobody — the
  consumer's refuse-unbound binding, never "inherit whatever the env says".
  Routing, not privileges: `HERMES_HOME` rides untouched and no authority
  flag is set. An ambient identity that DISAGREES with a run claim (an
  ambient session id, or a pin inherited from an ancestor runner) logs
  `gate.wait_owner_conflict` once per park identity naming both sides —
  disclosed, never silently trusted, and the park keeps its verdict (the
  probe's exit and the park's deadline own it, #779's warn shape; the
  `owner_warned` stamp rides the parked mirror across respawns). The
  `owner_routing` provenance echoes on every gate face: the parked mirror
  (so `status`/`wait` carry it under `nodes[<id>].parked`), every machine
  answer in `gates/<id>.json`, and the timeout/watchdog failure records —
  a reader can always tell WHOSE name a gate answered under. Witnessed by
  tests/test_gate_owner_routing_orcj215.py (red at base, seven scenarios
  ported from the incident-day consumer tests: native-owner forwarding,
  ambient conflict disclosed and ignored, unbound runs baking the empty
  pin, inherited pins overridden for owner and dispatcher, warn-once across
  a respawn, and the timeout record keeping its provenance). The review
  followup (est-sy342.17) completes the loop: the door's closed committed-
  answer set (`wfcommon.GATE_OUT_COMMON`) now lists `owner_routing`, so a
  `out.<gate>.owner_routing` ref lints live on every gate kind instead of
  drawing a false provably-dead advisory; and the committed routing record
  carries `via: callback|timer|auto_release` — the answer face has no `kind`
  key, so it names its own origin, keeping a real probe's provenance
  distinguishable from the run-owner metadata a timer ride or a hold expiry
  stamps with it. Witnessed at the same seam (eight scenarios, plus the
  field-law pin in tests/test_gate_skip_fields_1ek89.py).

- test(create): the storm leg of test_session_create_terminal_scf now asserts
  EXACTLY 3 door-ledger rows (the incident shape admits an exact count; the old
  >=1 pin passed at 1 and at 9), and passing cases print their labels per the
  suite stdout contract (est-sy342.8, review followup on #787).

- test(ci): de-flake the two load-sensitive runner pins (est-ewmsf). Main CI
  flaked red in two families on shared runners. (a) test_skey_title_budget:
  its two identity fan-outs (3-item items_from capture lane, 13-item
  boundary-mix lane) declared NO quorum key, so the un-keyed n>=3
  default-majority race cancelled un-started lanes whenever the fake children
  committed faster than the scheduler launched — "boundary identity: items
  10..12 alias" reds under load (CI run 47558872291 shard 7/8 at f4a50795;
  both W-wave PR reviews #789/#791 ruled test race, not product regression);
  both test fan-outs now AUTHOR the wait-all intent with
  `quorum_mode:"all"` — the production default race is untouched. (b) Both
  files' run fixtures carried node_timeout=30, a wall that shared-runner
  starvation regularly exceeds: a starved spawn dies `timeout` and takes the
  bounded ladder's ONE re-drive slot alongside the malformed-correction
  re-drive the assertions pin — spawn-count checks inflate (CI run
  47560216527 shard 6/8: "correction retry = 2 spawns" saw 4 while every
  malformed_turn law check passed; forced 4 s wall at base reproduced the
  exact family). Fixture wall re-timed to 150 s in both files: 5x the worst
  observed CI stall, inside the tests' own 180 s harness bound, so the wall
  stops participating in the outcome under load. Test-only diff; 15
  consecutive loaded laps per file green at head. No product change, no new
  knobs, no topology to draw.

- fix(wake): native admission gets a retry CADENCE — in-call re-drive for retry verdicts, an exit-cadence grace for the terminal wake, and refusal codes stop collapsing into transport_error (bd_2026-11-13-efps).
  Pre-fix the rail spent ONE admission attempt per notify() call: a first-try drop (busy mid-turn, a gateway takeover window, a receipt-read race) wrote a `delivered:false` row and waited to piggyback the NEXT event's re-notify. Mid-flight wakes have a next boundary; a TERMINAL wake does not — finalize() is the runner's last word. Field census (202 run ledgers, 2026-11-28..29): 259/601 first-try instances dropped, and 108 terminal wakes (run.done/run.failed) never settled at all — retry-on-next-event is not a recovery path for a last event. The same census collapsed every admission refusal the gateway actually NAMED into `transport_error` (421 rows): `wake_native._reason()` took the first token of `str(exc)`, so a bounded `session_busy` / `runtime_coordination_required` refusal read as a guessed dead transport, and prose exceptions yielded nonsense codes like `Gateway`.
  - `wake_native._reason()` is structured-first, source-gated AND membership-allowlisted (zap review B1 on #749, round 2): `str(exc)` counts as a reason code only on a `GatewayRPCError` (core's `rpc_error()` contract: only bounded codes, never raw remote diagnostics) AND only when it names a code in `RPC_REASON_CODES` — core bounds received text by shape only, so an alnum-shaped `error.message` (a PAT-shaped token) passes the shape and must still fail membership; a `reason_code` attribute only on a `GatewayUnavailableError` (locally minted by discovery, never wire text); and a code-shaped head only when it names a known refusal class — otherwise `""` and the caller keeps the honest `transport_error` bucket. Nothing unlisted is ever echoed into `wake.jsonl` (`ReasonBoundary` pins the credential canary on both a generic and the typed exception, and the allowlist legs pin the named codes).
  - `deliver()` ships a NAMED non-terminal code as the retry reason instead of the catch-all; the terminal class (`REFUSAL_REASONS`) still answers `refused`.
  - `wf._wake_deliver` re-drives a `retry` verdict IN-CALL under the same tid (core's Idempotency-Key collapses an in-window replay to one owner turn; the ledger's settled-row law makes a late re-notify cost zero rows), `WF_WAKE_NATIVE_ATTEMPTS` default 3 clamped [1,8] — `1` restores the old one-shot shape — with a 0.5/2/5 s backoff tail. `refused` never re-drives (fail-closed unchanged); `unavailable` falls to legacy unchanged. The landing row stamps `wake_attempts`.
  - The terminal wake goes through `_notify_terminal` at EVERY terminal close, not just finalize's done/partial (zap review B2 on #749): pre-start refusals, abort, blocked-by-failed, dead end, effect receipt, graph stuck, and the crash paths — all end the runner, and a one-shot notify() there re-created the exact dropped-terminal-wake hole. For crashes the `__main__` entry-point net is the SOLE ladder owner per crash generation (round 2: a bare `notify()` there one-shot a BOOT crash — 1 POST against a persistent 502 while ordinary closes rode the ladder; the crash-generation key is process-cached so the ladder re-drives the ONE instance, pinned by the L4 leg of tests/test_wake_exit_502_orcj157.py. Round 3: the inner scheduler net in main() had its OWN `_notify_terminal` before re-raising, so the outer net ran the full ladder a SECOND time for the same key — a persistent 502 spent 6 POSTs on a 3-attempt budget; the duplicate call path is deleted (no guard flag): main stamps the crash verdict early and re-raises, exactly one call site notifies, pinned by the L5 leg). verdict `undelivered` re-notifies at `WF_WAKE_TERMINAL_DELAYS` (default 1,3,10,30 s; `none`/`0` disables; call-site `key`/`graph` ride through so the instance identity is unchanged). Suppressed/skipped/nowhere-ever verdicts never re-drive. A wake that still fails the whole ladder stays an open try-later row — durable cross-process requeue remains the wake queue's domain (sibling scope), these ladders bound transient drops.
  - `runner_watchdog._wake_ids` aligns reap dedupe with the runner's own settle law: a `delivered:false` row no longer dedupes a re-drive, so a reap wake whose delivery failed re-notifies on the next tick instead of being pronounced deduped forever.
  Pinned by tests/test_wake_native_admission.py (6 new legs: in-call convergence under the stable input_id, refusal-code fidelity for both observed codes, prose stays transport_error, refused-never-redrives, terminal ladder land/skip/delivered/disabled legs; the pre-fix one-shot shape keeps its original pins under `WF_WAKE_NATIVE_ATTEMPTS=1`).
  Re-grounded for est-orcj9.157 (external-supervisor intake, run 20990101-000101-fixture): the estate symptom was a finalized run whose terminal wakes all died at HTTP 502, the runner pid slept on after `WORKFLOW_DONE`, and the supervisor census — which reads `<run>/runner_exit.json` and defaults to `running` when the marker is absent — pinned the run forever. The hang mechanism itself predates the v202 fold (measured absent at the current tip: a base-shape runner exits in ~0.9s, dead-dropping the wake at one attempt); the persistent-failure contract is now pinned end-to-end by tests/test_wake_exit_502_orcj157.py — one real runner against an always-502 sink proves bounded exit, a terminal `runner_exit.json` the supervisor's marker-read classifies (done/failed, never `running`), and every re-driven attempt rides the SAME Idempotency-Key while the ledger row stays `delivered:false` (`http_status`) — the failed notice is never laundered into success, and the exit verdict is never conflated with delivery truth.

- fix(wf): the fan-out budget cue reads the shared state.db child-metrics
  join OFF the child monitor path entirely (est-40zxg.17, review #777 round
  4). Every live item thread used to re-run the whole fold every
  BUDGET_CUE_POLL_S — GLOBAL truth multiplied by fan width, no shared
  reader, no backoff; that fold is what ground the field window's state.db
  under ~11 concurrent handles. Round 3's answer — single-flight with the
  peer WAIT bounded to one tree-watch tick — was overruled at round-4 review: ANY
  synchronous fold inside the monitor loop delays the next fresh #61 tree
  watch across a descendant-attach window, and the reviewer's cadence
  fixture answered false-clean `done` beside a live reparented survivor 3/3
  at c1270037 and at its merge tree (main and the no-wait ablation returned
  the correct partial verdict 3/3). Refining the wait was refused; the fold
  moved. The monitor thread now touches ZERO SQLite on the cue path:
  `_cue_metrics` stamps demand and rides the last value a runner-wide
  demand-gated daemon poller published (or honest absence — the cue is
  advisory, once per run, and re-earns itself next cycle; delivery is
  demand-window-scoped — a stalled fold can only delay the poller thread
  and starve the advisory cue, never the #61 watch, a stop/wall check or
  shutdown, and no hard one-period delivery bound is claimed). The poller
  folds each
  demanded key at most once per BUDGET_CUE_POLL_S, publishes without
  holding a lock across the fetch, folds its due list on the one poller
  thread so cycles cannot overlap, and DROPS a key — fetcher and published
  snapshot together — once its demand ages past two periods, so an idle
  poller scans an empty table and retains nothing — bounded and
  self-cleaning at every scale, with no eviction debt (est-sy342.10).
  Measured on this mechanism (leg B, width-8
  fixture state.db, aligned all-cooking window): state.db opens at bound
  <= 2/s (pre-fix ~8/s width-proportional) and read syscalls well under
  the 15k/s bound; the width-20 fixture legs of earlier laps (18–28/s →
  1.0/s opens, 142–154 → 9.4 MB/s, 43–46k → 10.7–11.2k syscalls/s, 228–230%
  → 198–201% CPU) measured the same one-fold-per-period contract the poller
  keeps — the DB win carries, and the runner CPU stays dominated by the
  #61 tree-watch /proc walk, which this patch does NOT coalesce: review
  #777 round 2 removed the first candidate's shared-snapshot ride because a
  descendant can attach at any later tick and a watch consuming an older
  snapshot loses that ancestry forever once the intermediary dies (#61b
  B1). Every watch tick reads the table FRESH. A walk-side coalescing that
  preserves while-attached attribution is the remaining half of
  est-40zxg.17; the bead's <20%-CPU-at-width-20 target stays OPEN.
  Witnessed by tests/test_poll_storm_bound_40zxg17.py: demand-only first
  polls, one fold per cycle per demanded key with object-identical rides,
  demand decay (an un-read key is EVICTED — fetcher and snapshot gone, no
  spin past completed cues), the real cue seam (two spawns' first polls
  open ZERO reads and
  share ONE fold, each still earns its own cue), a width-8 end-to-end leg
  driving the REAL daemon thread and pinning state.db opens <= 2/s and
  read syscalls <= 15k/s (both red at the old width-proportional rates), a
  real-DB exclusive-lock contention leg (monitor polls open ZERO
  connections under the lock; one fold cycle grinds exactly the bounded
  retries and ends honest-absence; the released lock's next cycle
  publishes and no cue is lost), late-attachment regressions at BOTH real
  watch seams (`_adopt_child` and `run_child`), and the held-sibling-fold
  leg (a fold held across the whole monitored run never parks the monitor:
  partial/left_live_descendants with the survivor reaped, every fold call
  on the sibling thread exactly once, aged demand never re-folds) — the
  last legs are red at the shared-snapshot, blocking-ride, and
  bounded-wait heads and green here.

- fix(runner): the display-title capability probe now caches its UNKNOWN
  verdict (est-sy342.12, followup found in the round-two review of #789).
  `_cli_display_title_capable` cached into `meta["_dt_capable"]` and read it
  back with `meta.get(...) is None`, so a cached unknown was
  indistinguishable from never-probed and every labelled spawn under an
  unmeasurable CLI re-ran the bounded 30 s `chat --help` subprocess — the
  refusal was per-call, not once, contradicting the function's own comment.
  The cache now distinguishes unset from cached-unknown by key membership,
  so a COMPLETED verdict — capable, not-capable, or unknown (unknown still
  fails closed; the caller refuses the spawn) — is re-read by every later
  spawn, not re-probed, for the life of the runner process. The scope,
  exactly: a completed-verdict-per-runner-process cache, not a once-ever
  cap — two overlapping first calls can each run the probe (measured on
  both the pre-fix main and the merged head), and a fresh runner process
  remeasures. Tests: tests/test_s20_label_child.py gains legs I (dead
  probe: two sequential labelled refusals share ONE `chat --help`
  invocation — red at base with `['probe', 'probe']`) and J (not-capable
  verdict caches identically).

- fix(engine): the shared-fixer mutual freeze inherited from the #790/#795
  rework rounds is fixed and the bounded-overlap leg is now deterministic.
  An open round froze every non-target, non-chain node in the target's
  after-cone — including a SIBLING CARRIER: on one shared fixer, carrier A's
  face branch flipped carrier B's just-committed re-review verdict to
  `running` so B's loop could never settle, while B's face branch flipped A's
  restored `pending` re-drive to `running` so A could never re-launch. The
  last branch of the pass always won and the run closed `graph stuck` —
  observed at every overlap ordering on main and at the #795 head, and the
  source of the CI flake on `tests/test_rework_bounded_790.py` leg A. The
  freeze now honors MF1's settle law on the state axis: a node that declares
  its own `rework` is exempt (its own face branch owns its pass state inside
  the same pass), one predicate, no new knob. `tests/test_rework_bounded_790.py`
  leg A no longer races wall-clock child timing: the second landing carrier's
  first child blocks at the `run_child` seam until the first carrier's face is
  durably open (the window that used to mutual-freeze is entered on every
  machine), and a second run swaps the node declaration order so both face
  branch orders are pinned. Red at base 33/41 with both overlap runs wedged;
  green 41/41 with the fix, repeatably.

- fix(engine): the post-merge HOLD on #790's bounded rework loop is fixed
  forward — five must-fix items, witnessed by tests/test_rework_bounded_790.py
  (six executable legs, 27 checks). (MF1) The `max_iters` bound is now honest
  for SHARED fixers: settle's invalidation pass never unlinks a node that
  declares its OWN `rework` — a second carrier's cap record (`rework_exhausted`)
  is that carrier's durable fact, so two reviewers bonded to one fixer each
  spend their own budget instead of refilling each other's rounds forever
  (the probe reopened A,B,A,B,A; it now settles both faces at the bound).
  (MF2) Face storage moved to its own namespace: `<run>/rework/<carrier>.json`
  (was `nodes/<carrier>.rework.json`). A node id is a filename stem, so a legal
  id like `review.rework` aliased `review`'s loop state and the two writers
  overwrote each other (65 reopen cycles at max_iters=1); no id can address a
  directory. Existing ids keep working — only the face path moved.
  (MF3) Terminal status honors the open face: a run with an open round is
  `interrupted`, never `done` (the wait-return read `done` over an open face and
  a resumed run replayed a version-1 check against a version-2 fix), and
  settlement INVALIDATES FIRST — superseded cone records are unlinked before
  the carrier's record is stamped and the face dropped, so no crash window
  leaves a stale downstream commit reading done under a settled record; the
  downstream chain re-drives exactly once against the final outputs.
  (MF4) The round re-drives its own prerequisite CHAIN: nodes between target
  and carrier (fan-outs included — the admitted fix->fan->review shape) are
  invalidated when the phase flips and run INSIDE the round before the
  re-review, instead of the reviewer waiting forever on a prerequisite the
  freeze had frozen (#459 G3's per-round fan-out requirement). A chain link
  that dies or skips ends the loop typed. In-loop commits of everything else
  downstream — fresh pendings included — stay frozen while the round is open.
  (MF5) A carrier whose own `when` prunes the re-drive ends the loop TYPED
  (`node.rework_aborted`, face dropped, run closes on the honest board) —
  previously the prune left the face open while the runner wrote `graph stuck`
  and the public status said `done`. Transitions carry staleness in the
  RECORDS (unlink), not in pass memory — a pass-state pending dies with its
  pass, an unlinked node reads pending from disk forever — and an open round
  keeps the superseded carrier commit in the face (`snapshot`) while its
  record is unlinked, so recovery re-derives the same law from bytes. The
  dead `REWORK_FACE_KEYS` declaration (followup) is deleted; `grammar.md`
  rework law rewritten to the shipped behavior. No knob changes:
  `max_iters` [1,8] default 1, validator door unchanged.

- feat(engine): `rework` runs as an in-run bounded loop — the #459 G3 spike's
  launch refusal is replaced by the scheduler hook (est-sy342.4).
  A `verdict:"hold"` on the carrier's committed output re-drives the named
  ANCESTOR agent with the review's committed output injected verbatim as
  engine-authored steering (the fixer's `must_fix` is whatever the review
  schema carried), then re-runs the review — ONE run, no amendment, no
  hand-authored successors. Loop state is one durable face per carrier
  (`nodes/<carrier>.rework.json`), re-derived from committed bytes at every
  scheduler pass (record-hash generation anchor; a definition move re-drives
  the loop's nodes and restarts the face — the efp law extended, not
  bypassed). While a round is open every commit inside the target's cone is
  provisional: the freeze releases nothing downstream; settle UNLINKS the
  cone's stale records so the whole downstream chain re-drives against the
  loop's final outputs. The loop settles `approved` when a re-review stops
  holding, or `exhausted` — the BOUNDED STOP — when a HOLD stands at
  `max_iters` ([1, 8], default 1): the standing-HOLD record closes the run
  done, the durable `rework_exhausted` stamp prevents reopening, and a
  downstream `when: out.review.verdict == "hold"` still branches. A failed
  fix or re-review aborts the loop (`node.rework_aborted`) and the ordinary
  failure law owns the run. The door's validator law got the matching teeth:
  carrier and target must be solo AGENT nodes, `to` must name an ANCESTOR of
  the carrier (the loop-back edge runs upstream, so the re-drive chain is
  target-then-carrier in dependency order), and neither end may fan out.
  Events `node.rework_open|rework_round|rework_settled|rework_exhausted`
  narrate each transition. Grammar and the death table updated; door-leg pins
  flipped in tests/test_rework_accept_459.py, executable end-to-end
  acceptance (five legs incl. bounded stop, crash-abort, cone freeze +
  re-drive) in tests/test_rework_loop_459.py.

- fix(retry,door,create): `session_create_failed` is typed and TERMINAL; no
  create re-drive ships (est-sy342.2, est-orcj9.110; supersedes this
  fragment's #778 first cut and the #787 round-1 corrections). The class
  (typed by #758) arrives from the CLI's two-sided identity line
  `No session found matching '<key>' and a new titled session could not be
  created.` — a trailer that is CAUSE-BLIND: the core prints it to stderr
  after ANY `GatewayClientError` and swallows the real cause into its
  logger, so the quiet child's capture carries no same-attempt cause signal
  at all. The review census of the field run this work cites
  (20990101-000067-fixturexxxxxxxxxxx: 60 of 104 items lost to a create
  burst under launch load on live v2.3.1 — the gateway answering
  `session.create` slower than the CLI's 30 s RPC budget) attributed 0 of
  the 60 real captures, and an attributed MIXED capture — generic timeout
  lines beside an explicit permission denial — bought a retry and a convoy
  stamp for a permanent refusal. A timed-out reply also cannot be told from
  a committed create whose reply was lost (the gateway commits binding and
  title before returning, through the shielded writer), so a re-drive gated
  on a session-store lookup MISS mints a second title for a create that
  already landed — demonstrated: a SQLite row committed during the backoff
  produced two distinct child titles. All of #778's self-heal is therefore
  DELETED UNRELEASED: the attribution classifier, the fresh-skey rung and
  its `create_retry` run arg, the run-local spawn-pacing seam, and the
  door's create convoy special-case. The death commits at attempt 1 with
  the class kept verbatim and `unknown` cause; it reads `other` in the door
  ledger by the general wall-clock rule, so permanent denials and create
  storms alike can never arm estate-wide red from this class alone. Honest
  terminal beats a nominal self-heal. The shared `_park_wait` additionally
  bounds its elapsed on `time.monotonic()`: a 60 s wall-clock rollback made
  a 2 s park take 62 s on the wall-clock bound (round-2 probe) — no new
  timer, no new knob. Gateway create contention under launch burst is the
  real disease and stays core-side (#782). Pinned by
  `tests/test_session_create_terminal_scf.py` (real field capture, timeout
  pair, explicit refusal, mixed fixture, and committed-row shapes all
  terminal at ONE spawn with ONE titled key ever requested; door ledger
  `other` for both create shapes; deletion pins for the rung, classifier,
  and knob; monotonic-park and stop/quorum-interrupt units).

- known issue (rework loops, new in this release): a run can settle while a sibling rework round is still live, and a reviewer whose fixer differs can certify a fixer version that a later round supersedes. Fix in review: #808.

- known issue: the continuous scheduler can launch a node a second time when its lane commits and retires in the middle of a scheduling pass (est-sy342.29). Seen under CI load with instant fake children; no duplicate launch was found in a 188-run field scan. Present since v2.2.0. Fix in review: #811.

- chore(wf): domain-mill wave 2 applied — an 86-row dead-code/merge/doc-slop sweep across
  the engine surface (`__init__.py`, `wf.py`, `wfcommon.py`, `runner_watchdog.py`,
  `scripts/suite.py`, `scripts/pack.py`, `tools/docs_lint.py` and friends); two rows
  dropped on suite reds (w2-010 fused-preflight signature, w2-101 pack-list pair), one
  superseded by main's #783 (w2-079, the `launcher_profile(home=)` param is live again).
  Net -35 lines across 23 files by `git diff --shortstat 351442f4 ed52d73c` — the
  landed squash's main parent and the landed commit, a pair a cold reader can re-derive
  from the merge record (re-measured after the #789 review: two rows reverted — the
  door's shelf unwrap and the `runner_exit` fp-rule stamp guard — and main's #787
  deletes the unreleased `create_retry` knob, so the wave's deletion is smaller than
  the -77 it first measured); every row is verified by its lane's targeted suites plus
  the merged 8-shard CI gate.

## 2.3.1 — 2026-12-05

- Pass per-node `max_api_calls` ceilings to native gateway turns before they can send to a provider. Require a compatible Hermes CLI and gateway for capped nodes, preserve typed refusals during settlement, and leave uncapped calls unchanged.

- fix(wf): a bare `HTTP <code>` mention in captured output is evidence, never a transient sentinel (est-orcj9.281)
  The line-scoped transient sentinels used to include the explicit
  `HTTP 429` / `HTTP 502-504` codes, so ANY capture line quoting an HTTP
  status — including verdict prose ("no HTTP 503") — committed
  `failure kind=transient` at rc=0 with all writes landed; two measured
  waves exhausted the retry budget and stopped on verified-good work.
  The transport family is now the anchored `API call failed after N
  retries` line the agent CLI prints (which carries the code anyway)
  plus the overloaded / usage-limit / connection-reset phrases: HTTP
  status codes count only inside that anchor, and a rc!=0 death quoting
  only a bare status line lands deterministic, exactly as the CLI's own
  exhausted-retry framing decides.

- Resolve workflow run roots once per census instead of once per entry.

- Share a fresh orphan-watch scan across overlapping session closes. Later closes still get a fresh scan.

- fix(wf): an amendment that rewrites the abort flag's carrier node clears abort.json (est-orcj9.364)
  WF-GRAFT-4's run-dir `abort.json` flag made runs fail closed — first flag
  wins, survives a runner restart — but the flag also outlived the DEFINITION
  that died. Field shape: a fan-out resolved to zero items (`fanout_empty` +
  flag, run FAILED), the amend fixed `fanout.items_from`, the respawned runner
  booted over the repaired graph and still refused the repaired spawn
  (`run.spawn_refused error_class=aborted`) until a human deleted abort.json.
  The sanctioned repair for a dead fan-out was therefore itself blocked by the
  death it repaired.
  The amendment-APPLICATION pass (the one that ships
  `nodes/<id>/amendment-applied.json` + `logs/boundary.log`, at boot and at
  node-fire) now unlinks `abort.json` and logs `abort.cleared
  {node, source:"graph.amended", rev, trigger, flag}` when the revision just
  applied names the flag's node in its APPLIED set (added + efp-moved — exactly
  the nodes that received amendment-applied.json). First-flag-wins stands for
  every other case: an amend leaving the flagged def standing (unchanged or
  removed) keeps the flag, and so does any flag re-set over an already-
  evidenced revision — the same def would die the same death. Fail-open like
  the evidence around it: an IO failure leaves the flag standing (the pre-fix
  status quo), never breaks the application.
  Tests: tests/test_amended_abort_clear_364.py (unit legs per classification
  bucket + a two-generation real-runner leg reproducing the incident).

- Preserve `submit_outcome_unknown` from the matching child's turn report. Do not retry or harvest an answer when Hermes cannot confirm which admission owns the submission, including when a replacement runner adopts the child. Give compatible quiet children a per-spawn submit cutoff with time to report before the runner's wall kill.

- Read the runner exit receipt before the node records. A runner that finishes during `status` can no longer mark an earlier node snapshot `done` before its last output appears. Already-recorded terminal verdicts still protect completed runs from being resumed.

## 2.3.0 — 2026-12-03

- feat(wake): ephemeral test-run marker — WF_TEST_SCRATCH suppresses
  test-child lifecycle wakes, WF_TEST_SUITE attributes them (est-xfcps,
  BUGHUNT-v203(a)9) (#746).
  A test suite that launches short-lived child graphs in tempdirs was paying
  a turn per run.done in the triggering session to attribute a notice whose
  named run dir fixture teardown had already destroyed — unsatisfiable by
  design, and every test-heavy campaign lane paid it (the wp-w301 finding).
  The marker is a declared-throwaway fact, not a heuristic: a launch env with
  WF_TEST_SCRATCH=1 makes the door commit `ephemeral_test` (with the emitting
  suite's name from WF_TEST_SUITE) into run.json, and the wake seam then
  suppresses EVERY owner notice of that run — run.done, run.failed,
  run.partial, gate.held — with reason `test_scratch`: zero POSTs, exactly
  one probe row (`suppressed:"test_scratch"`, `delivered:false`, `suite`
  field for attribution). Re-driving the same
  instance adds nothing. The env marker alone also grounds the suppression
  (old doors, crafted dirs); an unmarked run is byte-identical to today (no
  run.json key, no suppression — the golden key set stands). Only the exact
  value "1" marks: fail-open to the loud direction, the same law as the
  wake tiers. Placement: the marker is a per-test opt-in — writer suites
  that spawn real runners self-pin the pair beside their WF_RUNS_ROOT pin
  (precedent: tests/test_params_contract_bwv0h.py, the named tax-bearer),
  and scripts/suite.py STRIPS ambient WF_TEST_* so a launching lane's
  shell can never decide suite outcomes. Measured end-to-end: a live-sim
  (door env with lane identity + sink) invocation of the params-contract
  suite now bills ZERO lane wakes where the pre-fix path POSTed one per
  child run.done; the WF-GRAFT-1 delivery matrix and the session-wake
  matrix keep every ordinary wake untouched.

- fix(desktop): the list poll cadence answers from the census, not the loaded
  page — the changelog record the v2.2.0 fold never carried (bd_2026-11-13-oaro) (#748).
  The window-keyed cadence regressed with the desktop-2.1 plugin.js rewrite and
  `tests/test_poll_census_wide_w1.mjs` reproduced the cold pane on the overhaul
  base: a page of terminal rows over a census with live runs outside the walked
  slice idled at 30 s (the real assertion failed, 30000 !== 4000, in 82 ms
  quiet — a load-shape blind, never a load artifact). The cadence now answers
  from three honest tiers, hottest evidence first, two answers only: the
  server's measured liveness fact (`counts.live`, w2N-09 — a measured zero is a
  REAL zero, so dead husks whose runner is gone go cold instead of hot-polling
  forever, and the fact outranks the histogram); the census-wide status
  histogram for servers without it (it GOVERNS a stale slice — a loaded running
  row the full scan counts 0 is a mid-walk seam, not proof of life); and the
  loaded window ONLY where the census cannot answer (no counts key, or an
  empty one), so absence is never painted as a measured zero. The ladder
  shipped at ef84a247 on the authoritative plugin.js; the v2.2.0 fold consumed
  only the scheduler fragment, so this entry is the record that fold never
  carried. est-fj629 co-sizing (4000 ms under RUNS_CACHE_TTL 6.0 s) and the
  one-key / one-fetcher query shape are untouched, per the test's pins 6/7.
  This PR carries no plugin.js edit: it sweeps the last strings that named the
  wave boundary as a live mechanism (the operator-playbook stale_graph row, the
  bead-to-prod publisher narrative, the docs_lint fixture narrative — the live
  mechanism is the one-tick scheduler) and records the campaign receipt's
  census lap.

- chore(ci): roll HERMES_PIN v0.23.5 -> v0.23.6 (measured re-pin, est-6kwsn,
  nightly sweep(a)) (#754). Upstream stable moved (v0.23.6) while the pin sat on
  v0.23.5; the gates must ride the stable line. Measured at a full tag
  checkout of v0.23.6 (a6d60eda2a): hook contract name-for-name identical
  (VALID_HOOKS 81 at both pins, none added, none removed), every consumed
  symbol re-proved at the tag (load_config_readonly, process_birth,
  _ensure_direct_aliases, DIRECT_ALIASES, get_hermes_home, safe_load,
  discover_gateway_endpoint, connect_gateway), private-import probe 10/10
  exact at the ship20 tip, softguard ALL PASS (33 checks),
  test_validate_0923 57/57, Pillow override unchanged (browser-harness
  ==0.1.13 pins Pillow 12.x at both tags); pin_delta_check
  v0.23.5..v0.23.6 fail-closed-clean with all 252 findings allowlisted in
  docs/pin-delta-v0.23.6-allowlist.txt (core test/fixture strings,
  approval-detector pattern tables, path constants, and operator-verb
  systemd/launchd sites whose teardown legs ride in the same files —
  core-side annotated `detached-spawn: ok`). No plugin consumption changed;
  requires_hermes floor unchanged.

### Fixed

- tests (#755): `test_convoy_splice_ij0` / `test_blocked_legibility_100` carry a
  hermetic owner stamp (`WF_OWNER_SESSION=""`), so the runner's exact
  single-line stdout asserts no longer break on estate seats where the
  launcher's `HERMES_SESSION_ID` makes the #688 notice funnel add
  `WORKFLOW_NOTICE_*` lines. Env-sensitive reds invisible to GitHub CI;
  found by the 2026-12-02 nightly serial suite.

- feat(wf): after-partial graph default + synthesized gate question (FB-E1 est-orcj9.60) (#759).
  Two execution-friction papercuts from one supervised run (spool key
  c4902964aa380a7b), each closed with one mechanism:
  (1) GRAPH-LEVEL CONSUMPTION DEFAULT. A harvest-on-death `partial` ancestor
  blocked every plain after-edge until each descendant carried an explicit
  `after_partial: true` — the filed cost was a ~15 min mid-wave stall and a
  manual 8-node amend. `defaults.after_partial: true` now bakes the opt-in onto
  every agent and gate node through the ONE defaults machinery (per-node key
  wins; echo never baked; bool-only validated like its per-node twin). The
  auto-pass is loud, never silent: when the graph default (not an authored
  opt-in) releases a node over partial ancestors, the runner logs exactly one
  `node.partial_default_pass {node, ancestors, via:"defaults.after_partial"}`
  per node per runner.
  (2) SYNTHESIZED DEFAULT GATE QUESTION. A human gate authored without
  `question` rendered `question: null` in `gate.held` and the status held face,
  forcing the releaser to open graph.json to learn what the gate guards.
  `wfcommon.gate_question` now surfaces `Release <id>? downstream: <ids> to
  run` (direct dependents, sorted ascending — total order; `Release <id>?` for
  a terminal gate) across gate.held, the status held face, and the owner
  notice; an authored non-blank question passes through byte-identical.

- Door stamp byte cap (#752, bd_2026-11-13-1t0j): `door_stamp` sliced the ledger line by CHARACTERS *after* appending the newline — `(dump + "\n")[:255]`. `json.dumps` escapes non-ASCII to 6 bytes/char, so a 96-char non-ASCII runner pushed the dump past the slice, which then cut the record mid-JSON and ate the trailing newline: every later O_APPEND stamp concatenated onto the one torn line and the door went storm-deaf for exactly the long-named runners it should watch (40 convoy stamps read `signal=green, convoy_recent=0` — fail-quiet, not fail-open). The line is now built by `_door_stamp_blob`: the terminating newline is never cut; an over-budget record shrinks the runner field (parse-preserving, per-char progress on the escaped form) and only an absurd ts/ms falls back to a torn-but-separated slice. `_door_trim` no longer retains ts-less lines indefinitely — torn garbage is evicted at the next trim instead of squatting the tail window. Pinned by `tests/test_door_stamp_bytes_1t0j.py` (17 legs: CJK single-stamp, second-line, the 40-convoy deaf repro, ms worst case, trim eviction, a unicode/quote/control-char invariant sweep, the absurd-clock last resort); red-on-base 16/17 at the shipped blob.

- Redrive preserved-row stamp (#753, bd_2026-11-13-v6kx): `act_redrive` built each `preserved` row with `"at": rec.get("at")` / `irec.get("at")`, but a committed node record has no `at` key — the runner writes `started`/`started_ns` at spawn and `committed_at` at the commit site (`wf.commit_item_record`), which is exactly what redrive's OWN redrive-history writer reads. The response field was therefore null on every receipt (field-verified in the friction.2 drill: `preserved[].at = null` for seed/one while `one.json` carries a real `started`), and an always-null field teaches consumers to ignore the payload. Both branches now read through `_receipt_at`: `committed_at` else `started`, null only where a receipt genuinely has no wall-clock (a gate record, a skipped leg) — never an invented `now()`. Pinned by `tests/test_redrive_verb_692.py` legs R2b (single-record receipts, read back against the record bytes) and F (a fan-out run whose two DONE leg rows must carry each leg's `committed_at`); red-on-base: both legs FAIL at the shipped door, green on the fix.

- Docs fold (#757) of the v2.0.3 campaign's bucket-(a) doc-lie rows: the diagram
  shoot-loop now names its `unzip` precondition with the measured extract-step
  death and the `.shot.html`-is-also-ignored rule; the build-lane machine preamble
  and `scripts/lane-recovery.md` state the worktree-retry exits a revival needs
  when a dead attempt left `lane/<wp>` behind; `CONTRIBUTING.md` puts
  `tests/test_docs_hint_cap_73c.py` in the gate block and moves the
  `make_public.py` target behind `mktemp -d` (a non-empty target is refused, so a
  fixed `/tmp` path reds on the second lap); `references/development.md` records
  the 32,000-CHAR hint-cap trap (bytes are not chars) and the
  verified-tree-before-merge law, with the cut-lap item in
  `references/release-and-catalog.md`.

- feat(release) (#745): `plan --adjudication-ledger F` makes the freeze leg mechanical — the decider refuses the cut (before any tag name exists) while the design-adjudication ledger at F carries an undisposed row; open, empty, and missing ledgers each refuse, a disposed-only ledger is the control (the release-sequence ruling R4: freeze refuses to tag while the ledger is nonzero).

- runner (#750): resume drops the creation overrides (`--create-if-missing`
  identity flags) instead of dying rc=2 — a resumed child whose session row was
  already created no longer aborts the spawn; the ACTIVE resume-override
  spawn-death class that killed three lane nodes on 2026-12-02 is closed here
  (carrier bead est-d432v).

- test(residency) (#756): the symlink-chain roots are declared, fixing the
  runner host failures (oit0) — interpreter-resolution assertions no longer depend
  on a seat's venv layout.

- Type titled session creation failures (#758): a child that dies at session
  create now records the typed `session_create_failed` class with the create
  error tail, instead of the bare rc — the burst/stale-key wall is diagnosable
  from the run record alone.

- fix(ui2-proof) (#725): the graph-pane walk proves selection before measuring
  (bd_2026-11-13-33h) — a capture lap that silently measured an unselected pane
  now refuses its own frame instead of shipping a bogus measurement.
## 2.2.0 — 2026-12-02

- The wave is deleted as the scheduling unit: per-node firing, continuous ready-queue (bd_2026-11-13-oaro, owner ruling 2026-11-29 escalation + restatement 2026-12-01).
  Nodes now fire the instant their ancestors' records COMMIT — "nodes fire when their precedents are complete, that's it" — on a continuous scheduler pump instead of a wave loop. The wave was the batching artifact of the barrier that ended it: `ThreadPoolExecutor.map` over a spawnable batch joined on EVERY lane, so gate releases, machine-gate deadlines, and newly-ready descendants all collapsed onto the slowest sibling's drain boundary. The cost exhibits are the bead's own evidence: potwide2 (width-6 burst lost half its items, ~8M tokens re-driven) and closecrew-1129 (nine 60 s-spaced timers behind one long agent, 9x `gate.deferred` onto one boundary — `events.jsonl` cited in the bead). The replacement: one long-lived executor whose `max_workers` IS the `concurrency` budget (the budget arbitrates width), a deterministic ready-queue ranked `(pass first-seen-ready, node id)` (the est-1n7gx pick law generalized from gates to every node kind), and the admission broker untouched as the SOLE session-create gate at the Popen seam. `gate.deferred` has no producer left. Amendments consume at NODE-FIRE (the effective-fingerprint check at Popen — `stale_graph` — is unchanged; the marker `restart.request` is consumed at every pass head within one bounded poll slice), not at a wave-boundary commit; kill/steer doors key live children by SPAWN RECORD, not current graph membership, so a node removed by an amend while its child lives still has its kill handle (overwatch O-9 asymmetry closed). Gates keep their exact semantics — a hold gates its DESCENDANTS only, never siblings; plain holds announce-and-defer with no boundary drain, machine gates park WITH THE PUMP and commit at their deadline. Replay-skip/efp law, the #134 partial-rescue law (committed `nodes/*.json` is the sole recovery state — no rescue-snapshot file added), the typed `ERROR_CLASSES` set (nothing added), wake-first SCH-06/07, retry ladders, fan-out quorum/cancel semantics, and the seat semaphore all stand. Proof: `tests/test_continuous_sched_oaro.py` (closecrew-1129 timer-stagger shape, O-9 amend hot-swap kill-handle, ready-queue determinism) plus the re-pinned `test_actionable_transition_wake_610.py` latch lap (amend consumed at node-fire while a live sibling keeps its original spawn).
## 2.1.1 — 2026-12-01

- est-yq2xq frozen-route funnel strip REMOVED (est-2fdpl): the spawn funnel no longer drops or
  rewrites anything — authored `-m`/`--provider` pairs ride the child argv (flag transit). The
  other once-frozen flags (`--max-turns`, `--reasoning`) are author metadata the door validates;
  the runner enforces caps with its own wall/cap law and never builds those pairs (SLIM-30 WP-10).
  The strip existed only because the gateway refused creation
  overrides on the `--continue <skey> --create-if-missing` shape; core now freezes the launch policy
  at `session.create`, so a same-route resume accepts the flags and a changed-route resume dies the
  typed `resume_policy` class. The #483 spawn-time door (`route_inexpressible`) is RETAINED and now
  judges the true final argv: a pin with no `-p` profile face and no carried `-m`/`--provider` pair
  still refuses before the child starts. Dead with it: `dispatch.warn kind=frozen_route_strip`,
  the `frozen_strip` status/read-model key, the run_explain stripped clause, and the
  `WF_OMIT_POLICY_FLAGS`/marker prose. Pins are plain everywhere: profiles or creation flags, never
  a silent rewrite of what the author asked the child to ride.

- The W0 admission door (est-ilnvx): spawn create-rate admission beside the seat pool. One append-only ledger `<seats>/door.jsonl` (age/count/size caps, rename-only trim, fail-open on every failure), one PURE EWMA + storm-window estimator in the shared read model, ONE gate point before Popen: `red` parks the spawn wall-clamped (`door.park` event) and refuses typed `door_wait` if the convoy storm has not cleared, `amber` pauses once 15 s and spawns anyway, `green`/`unknown` pass blind. The runner_watchdog tick consumes the same signal and defers every revival while red (`watchdog.respawn_deferred`) — the structural fix for the synchronized-respawn class. `status` with `seats:true` answers "is the door open?" with `door:{signal, ewma_per_min, convoy_recent, ledger_path}`; the escape hatch `WORKFLOW_DOOR=off` is exact fail-open. The seat pool bounds concurrency; the door bounds create rate — tonight's convoy deaths (2026-11-30, ~300 at <=40/48 live seats) happened INSIDE the seat limits, so neither substitutes for the other.

- docs(readme): front page rewritten in plain language for the 2.0 line — the
  intro, capability table and tool-action table now state each feature without
  estate vocabulary, and the deep rules link to `references/` instead of
  paraphrasing inline. The version badge and the git-install fallback pin move to
  v2.0.2 (the release cut re-pinned plugin.yaml/SKILL/grammar/CODE_VERSION but
  missed the README, leaving a stale stamp on the front door), and the fan-out
  row now states the shipped zero-loss majority default rather than the pre-flip
  straggler-cancel law.

- refactor: dead-parameter harvest across the door, runner, and read model (W1.02).
  Sixteen function signatures lost never-read parameters, proven by an AST never-loaded
  sweep plus a repo-wide caller sweep: `model_preflight.tiers`,
  `_gw_restart_window_match.r`, `_wait_foreign.r`, `_respawn_effects_preamble.{run,byid}`,
  `_notice_failed_ancestors.run`, `_cascade_drain.force`, `_bead_close_gate.run`,
  `_retry_window_key.ev`, `_window_spent_record.{meta,node_id,index}`,
  `_tool_progress.out`, `_adopt_child.byid`, `_route_hold.meta`, `park_gate.run_id`,
  `arm_tick.async_boot`, `_verify_spawn_rec.r`, `heartbeat.now`. Call sites (production
  and tests) were re-pinned in the same commit; no assertion weakened; no behaviour, no
  tool-schema key, and no wire format moved.

- Consolidate duplicate workflow invariants around runner admission, watchdog lifecycle, wakes, and shared resolution helpers. No runtime behavior changes.

- W3 closed-set flip: the `toolsets` and `run_budget` agent keys are retired — the door now refuses them as unknown node keys instead of accepting values no engine could honor. Both lost their argv face at the #709 frozen-route strip (`-t`, `--run-budget` are stripped from every child launch), so a node carrying them already ran seat-default: the `toolsets` shape/empty validator arm (33 lines) drew a distinction with no observable side, and a per-node `run_budget` number was rendered as a cap chip on the desktop node panel while the runner never read it — worse than refusing it (a cap the author believes is on). The honored knobs are unchanged: `timeout` is the wall, `budget:{"tokens": N}` the cap. Historical ledgers keep the retired keys as opaque strings (receipt-reading contract); the estate shelf row carrying them (design-contest.json, 10 nodes) is migrated in the same wave, before any relaunch. Companion witnesses deleted: `tests/test_plugin_asks_toolsets_d.py`, `tests/test_toolsets_empty_427.py`; `test_validator_caps` re-pinned to pin the refusal, `test_run_budget_3acn` re-pinned to pin the hash consequence (a retired key JOINS the node fingerprint).

- refactor(w401): one events.jsonl writer (wfcommon.append_event / append_event_lines /
  now_iso); all seven ad-hoc emitters (door steer/amend/redrive/reaper, runner log,
  watchdog _append_event, wfcommon lock-heal) migrate to it. Event names and payload
  fields unchanged; line shape byte-compatible (json.dumps defaults, ensure_ascii=False
  now applies to the two sites that previously escaped, values round-trip identical).

- fix(desktop): the census page-cap clip is disclosed and a positive-counted, zero-loaded census wears an honest PENDING state — DESKTOP REVIEW F1/F4 on the merged full-census fetch (#717, 909ec7a), closing bd_2026-11-13-yjp. The fetcher records `truncated: true` when the hard page cap clips a not-yet-covered walk — a measured fact independent of any total, never fabricated on a natural short/empty-page stop. The pane census line renders the clip exactly when no `loaded N of M` shortfall already says it, with the landed wording `first N loaded — more unknown (page cap)`: the cap proves the scan STOPPED, not that an unread row EXISTS, so only a CONFIRMED total carries a shortfall claim (the two-worlds pin in `tests/test_census_full_fetch_yjp.mjs` mounts an exactly-3000 and a 3001-row unknown-total census and refuses any `more exist` claim). The empty costume shrinks to its honest owners: a census that measured zero (numeric total 0, or a legacy payload whose first page itself answered empty) says `No runs`; a positive counted census with zero loaded rows (`{runs: [], total: 237, loaded: 0}`) renders `Runs pending…` with counted-vs-loaded facts and a working re-walk button (invalidates `['hermes-workflows','runs']`), never the empty costume. Provenance: the behavior landed on this line through the ship20 carrier (b74c331c, wording refined from the PR's `more exist` after review) and the proof frames 09 cap-truncation / 10 pending / 11 pending-recovery were carried onto the fork/marker transport edge at 4ea3d187; this fragment is the changelog record the v2.0.2 fold never carried. Pinned by `tests/test_census_full_fetch_yjp.mjs` (fetcher + mounted pane, cap, lying-total, legacy-empty, two-worlds and pending-recovery arms).


## 2.0.2 — 2026-12-01

- fix(pack): `pack.py` refuses dirty-tree builds and verifies shipped bytes against the stamped rev.
  `collect_sources()` ships working-tree bytes while `install.json` stamped
  HEAD, with no clean-tree check and no ZIP-vs-blob comparison — the provenance
  sidecar could lie about its own archive. The builder now refuses when any
  tracked path deviates from HEAD or an include-pattern path is untracked
  (escape hatch `HERMES_WF_PACK_ALLOW_DIRTY=1` for non-git dist paths), stamps
  the sidecar from one resolved rev, and self-verifies the written ZIP: every
  member must match its `SHA256SUMS` row and its git blob at the stamped rev.
  A new `--verify` verb re-checks any existing archive and the CI `gates` job
  runs pack + verify on every PR, so a release artifact cannot ship with
  provenance that failed to check.

- fix(dashboard): co-size the runs-census cache TTL to the measured scan and
  the desktop's live refetch cadence (est-fj629, gauntlet-1 line 9).
  The shipped pair was intent, not a measured operating point: `RUNS_CACHE_TTL`
  (2.0 s) sat BELOW the 4000 ms live refetch, so every active-mode poll
  cache-missed and the snapshot collapse — which only ever helps CONCURRENT
  pollers — bought nothing at the tuned cadence. The est-ey31s capture behind
  it (~1.2 s over ~560 dirs) was an in-file comment with no artifact and had
  never been carried to the census bound the desktop defines for itself
  (`RUNS_MAX_PAGES` x `RUNS_PAGE_SIZE` = 3000 rows).
  This adds the missing measurement as a rerunnable bench
  (`scripts/bench_census_latency.py`, source-only) and its committed artifact
  (`docs/measurements/census-scan-latency.json`, schema
  `wf-census-scan-latency/v1`): linear ~0.5 ms/dir, warm median 1.50 s / max
  1.63 s at the 3000-dir bound, 3.36 s at 2x, measured on the loaded serve
  host. The TTL co-sizes to poll + measured bound max, rounded up: 6.0 s
  (live-mode scan duty <=27% of one worker thread at the bound), and the cache
  window now starts at the scan's START, not its end, so scan duration can
  never pad the freshness claim. New pins (S1)-(S4) in
  `tests/test_runs_offloop_ey31s.py` hold the pair and the start-stamp.

- chore(ci): roll HERMES_PIN v0.23.3 -> v0.23.5 (measured re-pin, est-425y5,
  nightly sweep(a)). Upstream stable moved (v0.23.4, v0.23.5) while the pin sat
  on v0.23.3; the gates must ride the stable line. Measured at a full tag
  checkout of v0.23.5 (a428f5344f): hook contract additive-only (VALID_HOOKS
  +on_session_prompt/on_session_prompt_settled, REMOVED none), private-import
  probe 12/12 exact, softguard ALL PASS, test_validate_0923 57/57, Pillow
  override unchanged; pin_delta_check v0.23.3..v0.23.5 fail-closed-clean with
  all 69 findings allowlisted in docs/pin-delta-v0.23.5-allowlist.txt (core
  test/fixture strings, scanner regexes, and the gateway backend-migration
  mechanism — explicit operator verbs with paired teardown legs). No plugin
  consumption changed; requires_hermes floor unchanged.

- ### Changed — fan-out quorum: the 2.0 default flips to a zero-loss majority race (bd_2026-11-13-eh1, owner ruling on bd_2026-11-13-3ia)
  An unkeyed fan-out used to wait for every item, and the moment a wave had an early majority the extra wall-time was pure loss: production shelf ledgers replayed counterfactually (bd_2026-11-13-8gx, W3, 16 waves / 81 items, independently re-emitted byte-identical by DESKTOP REVIEW) show the measured shape cancelling zero landed receipts, 6914 s saved, 6 waves faster (median 1166 s, max 2642 s) — and 6 late_done items the clamped-median drain window would still have dropped. The owner ruled FLIP AS RECOMMENDED on 3ia, then gated this bead on zero loss (2026-11-25): a default may not silently throw away answers already computed — "Keep eh1 open for the zero-loss default flip." The default now: waves of n>=3 RACE at the implicit majority (`n//2+1` — the commit bar that always decided the verdict, so the commit threshold is unchanged everywhere and a 1-of-6 death still commits with partial credit), and at the quorum moment the runner cancels the UN-STARTED lanes (work that never spawned: `error_class:cancelled`, zero tokens spent, excluded from failure math) while a lane already RUNNING always gets to land its answer — the default drops ZERO completed answers on the pinned history, and the wave never finishes slower than under wait-all (the race can only end it sooner). The bounded kill stays authored, never defaulted: `quorum_drain_s` on a racing wave arms one drain window at the quorum moment — anything still running at its deadline dies with the established quorum-moment evidence (the shape est-06xk shipped); `0` restores the full immediate cancel. Waves of n<=2 wait for every item (majority equals all at 1-of-1; a 2-item wave must not strand half its work for one early winner). The pre-flip default survives as the AUTHORED OPT-OUT, one key away — `quorum_mode:"all"` — so the flip strands no dissenting author (the 8gx caveat); council, census, crew and ledger archetypes in the examples now pin it explicitly, teaching both post-flip modes instead of the old silent default. An explicit numeric `quorum` keeps its exact pre-flip behavior (`test_quorum_drain_deadline_06xk.py` passes verbatim at this head). Validation refuses `quorum_drain_s` as dead config where nothing can cancel (`quorum_mode:"all"`, or a literal wave of n<=2 without `quorum`) and accepts it on `items_from` waves whose size the door cannot see — if the settled wave never races, the runner logs `fanout.drain_inert` naming the key rather than swallowing it. The straggler-wake copy, door schema copy, grammar, quickstart and the diagram cards all state the flipped law in the same breath; the replay's aggregate (with both cancel-after-landing definitions kept separately labeled, and the owner's gate as arithmetic) ships as `tests/fixtures/replay/eh1_quorum_flip.json`, and `tests/test_quorum_flip_replay_eh1.py` pins the shipped floor and the gate against the measured law while `tests/test_quorum_default_flip_eh1.py` pins the behavior both directions (A1 queued-lane cancel, A2 running lane never auto-cancelled, C/C2 the authored bounded kill, B the opt-out).

- feat(desktop): the NodePanel/Timeline enter the 2.0 state grammar — a
  cancelled death keeps every word and loses the red everywhere (panel identity
  reads its OWN neutral `cancelled` via the ONE tone table's alias, the error and
  Final pres ride the neutral FACT_TONE, and the Timeline renders both
  `node.failed{error_class:cancelled}` and `node.cancelled` spine rows neutral —
  the committed record outranks an event line that aged out of the tail); a fan
  pick now reads the ITEM's record end-to-end (dashboard `_view` merges
  per-child `nodes/<nid>.<i>.json` files as `item_metrics`-sibling
  `item_records[i]` over the same closed fact set, Output/Final/error never
  borrow the fan aggregate, and header vitals follow `item_metrics[i]` — no row,
  no line); the ONE 16 KiB tail grows bounds without gaining a path: a picked
  item fetches `?kind=…&tail=16384&index=N&attempt=N` and the server resolves
  the sibling log from the RECORD, contained to `<run>/logs`; FACTS gains the
  honest `attempts 0` of a zero-spawn death (sentinel sections keep hiding);
  opt/@profile/model badges are preserved and photographed; and the Timeline
  keeps its two named clocks (run wall on the axis, child wall per row) while
  row clicks carry the selection contract. The `ui2-proof` driver gains the
  `inspection` case (`--case inspection`, surfaces `nodepanel`+`timeline`,
  forwarder `scripts/ui2-proof/capture.mjs`): a live door-seeded run that holds
  a human gate and parks on a machine timer gate at once, plus isolated
  zero-spawn/refusal/cancelled/interrupted fixtures materialized through the
  repo's own read model (`seed_inspect.py`, real efp, real log bytes — a >16 KiB
  spawn log whose HEAD-MARKER ages out of the window while the TAIL-MARKER
  rides). (bd_2026-11-13-jtf)

- test(workflows): pin `derived_contract`'s reply-contract sentence.
  Sprint101 #9 made the runner state the JSON reply contract itself whenever a
  node carries a `schema`, but no test referenced the function. The new battery
  pins the guards (only a non-empty dict with at least one usable required key
  speaks; properties alone stay silent), the fixed opener, schema-order key
  listing, and type annotation that degrades to `any` for absent, non-dict, or
  type-less property entries without ever crashing on garbage schema input.
## 2.0.1 — 2026-12-01

Release line note: v2.0.0 was issued 2026-11-30T17:02Z at interim candidate 93701e6
(peeled 5bc96d8) on a changelog-fork of this line; its 12 folded fragments shipped the
major surface (omit-policy-flags-removed), the label-child graph key
(s20-label-child) and the cj2 display-authority series (bd-2026-11-13-cj2). This
line supersedes that candidate with the QUALIFIED composition (suite 523/523 at
5786948f, docs sweep merged at fd218c03) and re-adds nothing from that fold —
the eleven entries below are the delta the interim tag never carried.

- docs(sweep): library/ + scripts/ docstrings and the starter-set README rows made truthful (bd_2026-11-13-h8bl). Text-only drift: root README counted "Six" packaged starter graphs after decision-park landed (Seven is the census; the table now carries the decision-park row) and quoted "share your tuned graph back" against issue #50 when the phrase is the ask of #51 (#50 is the submit-for-study door action); decision-park.json's meta said "hold it a week" while the gate holds at the #475 day cap (hold_timeout=86400, capture.timeout=86400); scripts/pin_delta_check.py cited scripts/graph_path_ban.py, retired at #319 — now marked retired; scripts/graph_diagram.py's LAYOUT RULE spec omitted the join->"room" lane mapping its code implements (join is a first-class kind since jam-h25); scripts/changelog_assemble.py's NAMING grammar loosened "2-6 digits | letter + 1-40 [A-Za-z0-9._-]" into "digits"; scripts/retention.py's env list omitted WF_RETENTION_CACHE_PATTERNS and WF_JANITOR_RECEIPT and named a phantom WF_RECEIPT_DIR no code reads. All other library/README lines, graph claims and script docstrings verified against the shipped code (see the bead close note). No behavior change; no gate moved.

- docs(examples): the derived diagram table reproduces its own census, the smoke
  map row and card match the shipped bytes (bd_2026-11-13-q3s4, surface
  examples/**). scripts/diagram_readme.py lost the `| grep '^examples/'` scoping
  when a colliding docs-sweep rebuilt examples/diagrams/README.md from the
  unfixed generator (3f3d7a18 fixed the shipped file; 997d37f5 regenerated it
  back to the unscoped command, whose output is 83 paths, not the printed
  receipt's 24). The generator line is fixed and the table rebuilt through it,
  so the L5 byte-stable derived contract holds and the census command
  re-reproduces its receipt (examples/ 24 = 24 table + 0 queue). The map row and
  the smoke cards claimed "no schemas"; examples/basics/smoke.json has carried
  two minimal `{result}` schemas since #169, and the schemas are load-bearing
  for a provider smoke (a route that answers with garbage must FAIL, not pass
  quietly) — both texts now say so, and the smoke png was re-shot through the
  vendored archify renderer with local chrome-headless-shell (Google Chrome for
  Testing 158.0.8127.88, viewer chrome hidden by injected style) with the qa
  receipt restamped at the new bytes. The admission-lap map row said the `where`
  ladder removes "the peer seat" and the `by` patch rides "the report's
  context"; the shipped bytes put the `where` seam on the audit lane and the
  `by` verb-family patch on the work node's goal (no report node exists), and
  the row now matches them. Verified by running, not reading: all 24 example
  graphs pass `wf.py validate` (the two capability-class pins, blind-council and
  rubric-repair, refuse on a clean seat BY NAME with the valid list exactly as
  their descriptions and tests/test_examples_hw_gft.py declare, and validate
  ok:true once `settings.models` binds them — proven live); `graph_diagram.py
  --check --all` green; every diagrams/README sha256 (24 candidate + 21 png)
  and qa expected_nodes count recomputed and matching; the receipts digest-pin
  claim holds for all 14 author-run receipts (drift disclosed in receipt prose or
  attribution-only per portable law 10); tests/test_diagram_law.py (26),
  test_examples.py (6), test_door_examples_z79.py (30),
  test_examples_bundle_ypx.py (16), test_examples_hw_gft.py (29),
  test_example_blind_council.py (9) and the per-example pins all green;
  make_public audit: 0 scrub hits.
  A second lap on the same bead closed the two clean-seat wording lies this
  surfaced: the map's blueprint clause now says `validate` holds only on a seat
  with the pinned capability classes bound (rubric-repair has no receipts dir, so
  the old bare "+ `validate`" asserted a clean-seat pass that the tested
  refusal-by-name contract explicitly denies), the rubric-repair map row
  discloses its `council_a` pin the way blind-council's row already did, and
  human-atom's run-as-is sentence moved from "a fresh install" to "a fresh
  clone" — test_packaging pins the zip's examples set and human-atom is not in
  it, so a catalog-installed box never has the file. human-atom's description
  edit sits past the 110-char subtitle window, so no candidate, png, or table
  sha rotated (regenerated + `--check --all` exit 0; diagram table UNCHANGED;
  diagram_law, examples, hw_gft, bundle_ypx, packaging green).

- fix(seats): the pool .cap mint records its provenance in <seats>/.cap.src — the record is the audit surface — and a seed that cannot be recorded prints a WORKFLOW_SEAT_POOL_WARN instead of dissolving silently.
  The pool's estate-wide truth is minted first-writer-wins by whichever admission
  hits the door first, and the env > fresh-.env short-circuit means a
  VALID-but-wrong seed lives forever (owner incident 2026-11-27: a serve-proc
  env of 16 beat the .env 48; the documented delete-and-reseed repair re-minted
  the poison silently while the poisoning env lived). Every mint now records
  "<knob> <pid> <iso-ts>" — the knob that spoke (env/.env/config/default, or
  unknown for a bare seed) — beside the cap via atomic replacement; the record
  is read directly (the seats:true view was cut at SLIM-30 A6), and operations.md teaches the repair
  that follows from it: read the provenance before re-seeding, and an `env`
  source means the seeding serving process must be restarted or the knob moved,
  or the delete re-seeds the same value. The seed write's OSError branch (a
  transient FS failure that left the in-process cap forked from the pool's, to
  be re-minted differently by the next writer) is no longer silent: it warns
  once and still degrades honestly. Provenance is recorded at mint; a pool
  seeded before this change has no sidecar until its next re-seed. Re-seeding retires the
  previous writer before publishing the new cap, so a failed sidecar write also
  reads null rather than attributing the new cap to the previous writer.
  Pinned by tests/test_seat_cap_provenance_w2n14.py (knob-attribution through
  the real admission seam, first-writer-wins provenance stability, band-invalid
  re-seed refreshing attribution, the loud unrecordable branch, unknown and
  absent provenance). (The e2e lines this row first shipped in
  tests/test_seats_status_read_6og.py went with that surface's SLIM-30 A6
  deletion; the file-direct reads above carry those legs.)

- fix(launcher): the child-launcher resolution is ONE law for the door, the runner's boot re-resolve, and every tick/watchdog-driven door respawn; the candidate set gains /opt/homebrew/bin (stock Apple-Silicon location); both launcher spawn-failure texts name the launcher they tried; INSTALL.md states the serving-process PATH/HOME precondition.
  Pre-fix there were two laws: the door resolved owner setting > env > serving
  PATH > four curated candidates > bare 'hermes', and the runner, at boot,
  re-resolved a missing pin under a second, weaker law (PATH which + bare
  fallback only) that could not reach the operator knobs or any install
  location. On the default fresh macOS install the candidate set was blind to
  the brew CLI at /opt/homebrew/bin/hermes while launchd/Finder-launched
  backends carry a PATH that does not include it — a root-owned systemd unit on
  Linux with a user install is the same silent miss, since Path.home() consults
  the unit's HOME. Every node then died typed 'launcher spawn failed' naming
  neither the launcher nor the serving process, and the death-table's advice
  (per-run run.json surgery) re-derived the miss on the next run. Now: one
  resolver in wfcommon (the door seam and the runner boot both call it; the
  weaker law is collapsed, not extended), the Apple-Silicon location in the
  shipped candidates, the launcher named in the node-spawn death and the
  display-title probe refusal, an INSTALL.md Requirements bullet teaching that
  the serving process must resolve `hermes` on its own PATH — units and app
  launches carry their own — and a death-table fork that distinguishes fixing
  the BOOT (pin settings.hermes_bin / HERMES_WF_HERMES_BIN, or give the unit
  the PATH) from repairing a moved absolute pin. Pinned by
  tests/test_launcher_resolution_w2n15.py (knob order, candidate discovery,
  the shipped set's contents, door/runner law identity, and a real runner boot
  where a missing pin resolves through the operator env — the shape the weaker
  law died on), with tests/test_launcher_recovery_851.py's fails-closed leg
  pinned hermetically under the unified law.

- fix(door): gate heads now lint `when` refs against the runner's closed committed-answer field set (w1-10, landed pre-fold at c7dc3a4) — a typo'd field after `out.<gate>.` used to sail validate green because the class-(1) advisory only consulted the head's schema and a gate has none; `gate_committed_fields` mirrors the wf.py park kind law (human/timer/check kinds), the advisory row is phrased as provably dead, and a statically-unknown kind (malformed wait) stays silent. The after-ref error row also gained difflib near-miss candidates (n=2, cutoff=0.6, same shape as `unknown_graph_key_msg`) and a banked accepting example (`RULE_EXAMPLES[unknown_after_ref]`); no-near-miss keeps the legacy message byte-identical (w1-19). Pinned at the fix by `tests/test_door_typo_lints_w1_10_w1_19.py` (23 checks: per-kind warnings, shipped-example negative controls, advisory-not-fatal via the CLI envelope, candidate cap, table immutability).

- fix(desktop): the Runs list refetch cadence derives liveness from the WHOLE-CENSUS histogram, not the loaded window (w1-01, landed pre-fold at 65ea251 + 93701e6) — the pane previously decided hot/cold from `!TERMINAL` over the rows it had already fetched, so a visible page of terminal rows cold-pollled at 30 s while active runs lived outside the window. `listQuery()` now reads the `counts` every page carries (wfcommon.run_summary: counts cover the complete census) and goes hot on running|held|pending > 0; a payload with no counts key keeps the window predicate as the honest legacy-server fallback, and no data at all is cold, never hot. Pinned at the fix by `tests/test_poll_census_wide_w1.mjs`, which drives the real fetcher and the real `listQuery().refetchInterval` over paged worlds: hot-by-census, cold/stop, truncated, explicit unknown.

- feat(release): changelog_assemble.py is now the machine-checkable version law (gauntlet-2 w2N-01/-02/-03) — fragments may carry a first-line `bump: patch|minor|major` header (default patch; minor for any new feature or new top-level graph key, major for removal/rename of a published contract), a new `plan` verb decides each cut on three separate lines (plugin.yaml-vs-CODE_VERSION parity; tag uniqueness of both the declared version and the computed floor against refs/tags AND origin with annotated tags peeled to their target commit; the minimum next version computed from pending classes — highest class wins), and a non-empty `fold` refuses before writing when `v<floor>` already exists. The release number is a fold output, not an opinion: the candidate that re-issued the published v1.4.13 tag (ancestor 9d84714f) with six undocumented behavior commits and recovered the push refusal by `git tag -f` is now impossible to fold — the collision is caught at the gate, not at the optional push, and the owner gate (never self-grant a major) stays on the release ACT. Pinned by `tests/test_release_identity_crew2a.py`; `changelog.d/README.md` and AGENTS 4d teach the law at the same commit.

- chore(ci): ignore the `p01-home-*/` temp-home prefix at the repo root.
  `tests/test_agent_experience_p01.py` builds its fake HERMES_HOME with
  `tempfile.TemporaryDirectory(dir=ROOT)` so the runner path guard accepts it.
  The ignore family covered `tests/home*` and root `home-*/` but not this
  prefix, so any crash between create and cleanup leaves an unignored
  directory in an otherwise clean tree — enough to trip every porcelain-
  gated lane boot check and the publish scrub. One-line ignore rule; no
  runtime surface.

- pack provenance is derived from a clean pack surface, not asserted (w2N-05):
  `scripts/pack.py build()` now refuses before writing any byte unless
  `git status --porcelain` over the declared pack surface (every INCLUDE_FILES
  path and INCLUDE_PATTERNS glob, including untracked files the globs would
  swallow) is empty — so the `source_commit` stamped into `install.json` is the
  commit whose tree was actually packed. Dirt elsewhere cannot change a ZIP
  byte and does not gate. `HERMES_WF_PACK_ALLOW_DIRTY=1` (any value but `0`)
  waives the gate and the stamp is then ASSERTED, said so in the refusal text
  and the header law; byte-identical repeated builds are determinism evidence,
  never provenance — two identically dirtied clones build identical, equally
  mis-stamped zips, which is why the twice-built inventory claim no longer
  counts as a cleanliness record. Pinned by
  tests/test_pack_provenance_w2n05.py.

- docs(sweep): every relative link and #anchor in the tree now resolves at
  candidate 93701e6 (bd_2026-11-13-t1ae). The derived diagram table no longer
  links unshot pngs: scripts/diagram_readme.py emits an unlinked `render
  pending` marker when <name>.png is absent (crew-shape, bead-to-prod.workflow
  and council-shape rows carried a live link while their png sha256 column
  already said —), and examples/diagrams/README.md was rebuilt through the
  generator so the L5 byte-stable derived contract holds. The vendored archify
  schemas README linked two upstream files that are not in the vendored subset
  (../renderers/lifecycle/README.md and ../references/delivery-contract.md);
  both became plain-text pointers and the vendored-text deviation is recorded in
  ARCHIFY_VERSION. The remaining 186 links and 12 fragments across all 67 *.md
  files verified resolving; tests/test_diagram_law.py (26 contracts) and
  tests/test_skill_docs.py green.

- Doc-surface corrections (gauntlet-2 w2N-11/12/13): the examples/ first-run quickstart now teaches the REAL verb surface —
  `workflow{action:"start"}` / `workflow{action:"status"}` — instead of a `workflows start|status` CLI the pack never shipped
  (the shipped pin resolves step verbs against the door's ACTIONS table, not literal prose); the frozen-route flag-strip docs
  state the drop as UNCONDITIONAL (since #709) and no shipped doc teaches the retired env/marker arms as live anymore (the
  arms are dead, a leftover marker file is inert — delete on sight); and launch_runs_root's "legacy" docstring is retired
  honestly: on a shared host it is the PRIMARY estate root — the shared library shelf, the lane registry and the default
  seat's current runs live there and every profile-scoped seat reaches them through the dual-read paths, now pinned by a
  shipped test so a future dead-code deletion cannot strand the shelf.
## 1.4.13 — 2026-11-25

Patch release: 28 merged commits over v1.4.12 (oldest 927f67c2,
2026-11-22T16:16Z; the range `v1.4.12..v1.4.13` counts 29 with the release
commit #736 itself), assembled mechanically from `changelog.d/` fragments
— 26 fragments folded and consumed. Two shipped changes escaped that fold:
#709 (omit-policy-flags strip REMOVED — its fragment then carried the
non-`.md` name `kill-omit-policy-flags.removed`, invisible to the
assembler's `*.md` discovery; since renamed
`changelog.d/omit-policy-flags-removed.md` at f7a7d95a so the next fold
discovers it) and #735 (root `p01-home-*/` ignore rule — merged five
minutes before the release commit, after the fold's ledger was cut). Both
fragments survive in `changelog.d/` and publish at the next fold, so the
entries below name every folded fragment — not every commit in the range.
The driver to ship now: the v1.4.12 zip omitted
the telemetry and watchdog modules (#732/#731), so the fixes are on
`main` but absent from the published artifact — only the zip attached to
this tag carries them.

- feat(examples): ship council-shape + crew-shape graphs and a three-step TTFW README — examples/review/council-shape.workflow.json (docket -> blind review barrier -> adjudicate -> report) and examples/build/crew-shape.workflow.json (orders -> crew barrier -> re-run verify -> closeout) are seedless wf/1 graphs that validate through the door CLI and API on the shipped bytes (tests/test_examples.py); examples/README.md opens with exactly write-goal -> workflows start -> workflows status <run_id>. (bd_2026-11-13-3wz)

- feat(desktop): the gate answer surface is ONE decision surface — RC modal with durable Answer-saved receipt and a success toast whose View exact gate action re-selects the SAME run + EXACT gate; `nudgeOwner` and all five submit/draft/no-owner/no-sdk/unavailable toast variants are DELETED with no compat shim (zero composer submit/insert/hydrate/nudge/resume calls, spy-proven in `tests/test_composer_owner.mjs`). The full view gains a closed `gates` block (answer/at/_ui verbatim, `gate_answer_valid`-validated) so the receipt survives the invalidate-before-read refetch; an options-less hold names its reason instead of rendering nothing; pending disables every option; an `{ok:false}` door answer is an error (retryable options), never a successful mutation; the UI path keeps `_release_core(ui=True)` and never resumes — the nothing-restarted copy is scoped to the tested isolated runner. `ui2-proof` gains the `gate` case (held -> Fetch-intercepted REAL pending -> saved receipt -> toast -> route-away/route-back identity; frames 07-11). (bd_2026-11-13-qri)

- test(door): pin the #58 write-verb asymmetry at the release_lock door — a run living ONLY under a sibling profile root answers status with resolved_via + note, yet release_lock refuses it with the verbatim sibling-root error and mutates NOTHING (runner.lock inode byte-same, zero stranded renames), while the same fixture wedge heals under a direct wfcommon.heal_wedged_runner_lock: the door's sibling branch is the only guard on the foreign root. New tests/test_release_lock_sibling_root_58.py closes the census gap on the merged #216 write branch (est-37stb, nightly sweep-c test gain).

- test(proof-harness): the relocated driver carries bd_2026-11-13-yjp's coverage case — `--case coverage` seeds a 133-row census THROUGH the read model (`seed_fixture.py`, rows read `interrupted` so the pane's own 4 s poll loop drives the error frames) and lies only at the network edge via a CDP Fetch-domain transport mock, so all eight frames are the app's honest state: loading (every `/runs` page stalled), answered-empty (roots named), full census all-loaded, the deepest counted row past the 100-page ceiling plus its record page, refetch-failure with the cached census kept (clickable stale chip), retry re-walk on a census that grew to 134, and the honest `loaded 100 of 134` partial. The case keeps its CDP session across the activation reload (the armed mock must survive it) and re-arms on every reconnect, and the pane poll carries the field-proven #720 recoverances — Retry through the boot modal, re-wait the splash, re-arm rules across session churn. `tests/test_ui2_proof_driver.mjs` (manifest + eval-template laws) and `tests/test_proof_harness_repro.mjs` stay green at this head; the frames themselves are captured under the bead's PROOF_DIR with the receipt on the bead. (bd_2026-11-13-yjp)

- feat(desktop): shared MiniGraph/fan-strip graph grammar (RC ch4 port) — MiniGraph/FanStrip/ItemChips/ItemDetail/FanStack + Edges now speak the ported graph grammar once for every expansion mount: routes carry a static identity layer (six deterministic host-palette aliases cycling by dependency order, 0.8px dashed overlay on the incumbent routed curve, matching open-ring endpoint echoes, edge-state titles) on top of the untouched state/dash/marker laws; ghost rings are retired in favour of footer attempt ticks (3px squares, cap 3, numeric terminal/count badge unchanged); fan-out child RECORDS project as their own node identities carrying their RAW status (Council law: 10 identities, 14 projected dependencies, 28 echoes), guarded by run-keyed fan selectors so two runs sharing a node id never share an expansion; the fan-out strip labels its fraction `fanout aggregate` (MF1 fix), adds a threshold ladder row (exact `results/total` fill + threshold tick, `Enough results to continue` copy, implicit-majority law, unknown stays unknown), and `partial` joins the terminal census as its own bucket so a raw child PARTIAL is never smoothed into the parent's `done`. Historical shelf fixtures untouched byte-for-byte; the MF1 regression is a clearly synthetic row.

- fix(desktop): a running dynamic fan-out projects its live rows immediately — the GraphView fan strip previously sized actionable cards from static `fanout.items`, so an `items_from` fan-out with both spawn-time item records persisted and zero finished events rendered NO actionable cards until settle; rows now widen to the live `item.started` indices, each committed fan child projects once on the run canvas, and every item renders exactly once across collapsed and expanded states. Ported product/test delta (verified at product-repo `641de7cb` — a SHA in the pre-port product tree, not this repo): `desktop/plugin.js` with the targeted `test_fanout_ui.mjs`, `test_fanout_expand.mjs`, `test_edge_routing.mjs` harness slice and the new native `test_native_live_fanout.py` (real runner + dashboard `_view` mid-run capture replayed through the GraphView harness, `[0, 1]` actionable live and settled). Council capture-driver and UI2 proof-driver changes from the same board delta stay out of this port.

- fix(proof-harness): fail the bench-retention sweep CLOSED on every unproven leg (bd_2026-11-13-4fy, wave-B qualification of 5466268/eecc9c0) — the startup GC deleted on manifest EXISTENCE (a one-second-old run-incomplete tree with a corrupt, non-terminal manifest sailed past the ten-minute grace; the wave-B review's retention probe reproduced the selection), read a failed `git ls-files` as zero tracked bytes, swallowed incomplete tree scans as quiet, skipped supervisor liveness on sealed trees, and kept no reason when the committed-manifest reference set itself was unreadable. The law now demands PROOF before rm: gitTrackedFiles answers the tri-state unproven→kept ('git-unproven', a repoRoot that is not a git root included); manifestTerminality accepts only the driver's own terminal record (schema proof-harness/N + captures array) as sealed — corrupt falls to the unsealed evidence law (never bypasses grace, never freezes an otherwise proved-abandoned tree), unreadable keeps outright; treeScan reports `incomplete` on any stat/readdir/lstat error and the sweep keeps ('scan-incomplete'); committedManifestText returns {text, proven} and an unproven reference set keeps every tree it would touch; and supervisors.json liveness now gates EVERY tree, sealed included — an alive detached pid without its logs/<label>.exit record contradicts terminality whatever the manifest bytes say, while a reaped corpse answers ESRCH and dead sealed trees stay reclaimable (both legs pinned). The spec tests each premise separately and drives the REAL CLI entrypoint over synthetic temp trees only: the dead sibling reclaims, the probe-shape tree survives with a kept reason. Packaging: the spec ships without its import today (the wave-B review executed the staged package and died ERR_MODULE_NOT_FOUND on capture.mjs) — registered source-only in pack.py SOURCE_ONLY_TESTS and mirrored in the test_package_source_only_756.py equality pin. The real double-run reclamation witness stays owed to the live-app gate.
  fix(proof-harness): move the bench-retention ownership boundary to the detached PROCESS GROUP (bd_2026-11-13-4fy, recovery replay of the wave-D review receipt): the fail-closed law still proved only the WRAPPER dead — supervisors.json records a detached spawn (own pgid), so a leader that reaps to ESRCH, or even a written logs/<label>.exit, leaves reparented descendants serving inside the recorded group (the teardown window between wrapper exit and descendant exit), and the sweep selected exactly that living tree for reclaim (`run-still-owned-by-live-group` → `reclaimed:scratch`, reproduced at e19ba4af). supervisorsActive now demands group death too: after leader ESRCH or a recorded exit, kill(-pid,0) must answer ESRCH; 0 (alive), EPERM (alive, someone else's) or any unexpected error fails CLOSED and keeps the tree; recorded pid 1 keeps outright (kill(-1,·) is a broadcast). The spec pins the replay on real disposable child groups in both directions — ESRCH leader with live group kept with AND without the wrapper .exit; once the group drains, both legs reclaim, so the keep is evidence-bound and positive truly-dead reclaim stands; the sealed exit-record leg moved to an out-of-range pid so it stays deterministic under any launcher. Header law comment updated. Ordinary capture behavior, the sealed/ESRCH/zombie legs, and every wave-B protection are unchanged; the live receipt double-run passes (both legs observed kept:active-supervisor, dead control reclaimed:scratch).

- ci(docs-lint): add tools/docs_lint.py — a dead-reference gate over docs/runtime:
  extracts every shell command, door action, run-dir path, JSON field shape, env-var
  and Citations symbol from docs/runtime/**/*.md, executes the commands and binds the
  paths/fields against a fixture run in a temp state dir (tests/fake children and the
  isolated door in-process, built with the repo's own test idiom), and fails on dead
  verb, dead path, drifted field, dead env or dead symbol, each naming doc file:line.
  Ships with tests/test_docs_lint.py, which proves the real tree is green, the
  fixture really exercises the claims, every violation class bites under targeted
  mutation, and the lint is read-only and idempotent. docs/runtime itself was clean:
  zero violations at merge time.

- feat(door): a profile-carried route must be COMPLETE before its node spawns (bd_2026-11-13-7rm). Papercut 2026-11-23: a seat whose target profile config.yaml carried only `model: {default: ...}` (codex route) died at connection start — `Hermes couldn't start the model connection: invalid_params` — after the run was written and the child billed a death, because the door validated the profile's existence and consent but never read the route out of the file it had just required to exist. For a node without its own `provider`, the spawn argv carries no `--provider` (wf.py builds it from `node["provider"]` alone), so the profile file is the SOLE route source. `profile_errors` now refuses, pre-spawn and typed, a consent-clean target whose config claims a model (`default`, core's documented `model` alias key, or a bare model string) without naming `model.provider` — the rule site attaches the #708 fix-shape example (`RULE_EXAMPLES["profile_route_incomplete"]`: `{"model": {"default": "my-codex-model", "provider": "openai-codex"}}`, the estate's working profile-carried stanza, golden-tested as an accepting config), and an explicit `provider: auto` passes: the door refuses MISSING decisions, never express ones. Consent failures still yield exactly one row per node (the route check runs only after clean consent — test_11's consent fixtures gained a provider so they keep pinning consent alone). Docs (grammar.md, operations.md, SKILL.md first-screen) carry the rule; the upstream half — a field-naming error at profile resolution instead of a bare code at connection start — is filed with the measured repro as bd_2026-11-13-kwf.

- feat(desktop): one shared lifecycle + numeric view model (FINAL lifecycle table).
  The public-label and number laws from the shipped desktop view-model contract move into one marked
  block in desktop/plugin.js that every production surface reads: exact safe
  nonnegative integers for API/TOOL, attempt and membership counts (invalid or
  fractional reads a dash, never rounded); token volume at two significant figures
  (999999 -> 1.0M, 17739101 -> 18M) with actual zero staying 0 and absence a dash,
  never a fabricated 0; sub-cent cost floors to '<$0.0001'; zero cost reads
  `COST included` only with recorded activity; running statuses carry the table's
  activity words (`Running · fresh activity` <=5 s, `Running · quiet, alive` >5 s,
  `Running · activity unknown` for missing/invalid/future stamps — stored `running`
  alone never pulses); a cached directive reads `Disconnected · last known <status>`;
  successful done reads `Finished` while every other raw status keeps its exact word
  (cancelled neutrality law). Run clocks say `run`, child clocks do not. The
  runtray.mjs mirror takes the same Finished word (root-parity law). No palette
  fork: tones still answer the ONE NODE_TONE/EDGE_TONE table. Behaviour tests:
  tests/test_lifecycle_numeric_view_models.mjs renders the real Vitals,
  inlineHeader and pillModel extracted from source; consumer pins updated to the
  new law wording (test_inline_header, test_wf_qa_render_group,
  test_directive_card_error stale-flag wiring, test_metrics_missing_ui,
  test_card_frontend_contract honest-census).

- docs(skill): SKILL.md opens with a first screen — five one-liners for the dispatch verbs (launch/read/gate/re-plan/pre-check) plus the three-step start path; runtime docs 03-incidents, 01-quickstart and 02-disposition (the three hottest doc_heat targets from the wave-4B wish taxonomy, 34/21/17 wishes; the heat list's "02-reading-state" maps to the shipped 02-disposition + 01 quickstart's "Reading a run" section) each OPEN with the exact command or json-path that answers their title question (answer-first doctrine). Duplicate "Smallest working graph" and "Lint before launching" blocks fold into the first screen, keeping the skill under the 110-line cap (109 lines). Citation anchors unchanged (19 links + 25 Citations bullets); docs-lint green: claims 250 to 266, exercised 57 to 65, violations 0. Docs only — no code touched. (bd_2026-11-13-bn8)

- Fan-out authors can pin `quorum_mode:"all"` on council, census, and other coverage-sensitive waves. It waits for every item to settle without raising the success threshold. Omitted quorum still waits for all; authored numeric quorum and drain settings retain their existing behavior.

- test(proof-harness): slice A ships its own double-run proof — the driver moved to `tests/proof-harness/`, gained `--only directive,pane` and a structured `--plan`, and every capture writes an immutable set (PNG magic+size gates, per-file `sha256`, plus a volatile-masked `contents/` layer and a repro section whose combined hash recomputes from it). A committed, in-repo capture PAIR (`captured/bd_2026-11-13-iqf/set-1|set-2`, 4 captures each: pane runs, pane run-detail, directive card full+clip) is pinned against the merged head at candidate `b677dae…`; `tests/test_proof_harness_repro.mjs` is the e2e reproducibility proof — the two independent runs' repro sections are hash-equal (double-run hash diff empty), committed bytes match their manifest hashes, the mask law has positive+negative controls, and the driver's live `--plan` must agree with the committed pair. The sessions-row probe wedge that killed earlier pair runs is bounded with a reload recovery and the boot-modal dismiss (field-proven). (bd_2026-11-13-iqf)

- feat(desktop): instance-label-first display titles — pill/tray/fleet render the lane label, template demoted to metadata (bd_2026-11-13-l8i). ONE resolver (desktop/plugin.js displayTitle): title := last human segment of lane_key (after the final /; a door-synthesized start-<slug> segment is machine-derived and skipped), else the description's first clause (one line, clipped), else run.name. The template word renders ONLY as secondary metadata: hover/detail kind badge on the compact surfaces (directive pill, rail pill, tray row, record header, expanded card's second row); the fleet landing row has width and keeps a template COLUMN. Read model feeds it honestly: run_state publishes lane_key (run.json identity stamp — already persisted at launch) and description (graph root) only when present — unlabeled/legacy rows keep the exact pre-2.0 rendering — and the dashboard /runs projection passes both through on every row; a shelf envelope's meta.description rides the launched graph at the door. A shelf launch with NEITHER lane_key NOR description gains a run_warnings door note naming both missing data and the fix — warn, never block: the unlabeled launch still succeeds. Proof: tests/test_title_resolver_l8i.mjs (resolver arms + pill/tray/fleet proof-cases: 'ship20W2c' renders, 'estate-bead-crew' does not), tests/test_unlabeled_shelf_l8i.py (door warn-not-block + read-model keys end to end), proof-harness baseline seed now launches with lane_key=ship20W2c so the captured frames prove the law.

- feat(desktop): the gate answer receipt carries its WHEN (bd_2026-11-13-qri, review-2 Q1/Q2)
  Review-2 reproduced the same-mount shadowing bug: after a successful
  answer the local `recorded = {answer}` outranked the refetched read-model
  record forever, so `answered.at` never anchored the dwell — a 5-minute
  hold answered at 03:00 rendered `held 26h 33m` and kept ticking. The
  receipt also never showed WHEN the answer was written, and the success
  toast said `◇ Held · ...` without the answer or the time: an event
  notification, not the receipt it claims to be.
  - `_release_core`'s success return gains an additive `at` — the SAME
  server-stamped ISO time written into `gates/<id>.json`. Every existing
  caller reads `.get("ok")` (tool path ignores the dict on success), so
  this is a pure receipt-contract widening of the one answer path.
  - `GateActions` keeps `at` in its local record and MERGES the durable
  read: once the refetched `answered` carries an answer it OUTRANKS the
  optimistic local state (durable truth wins, dwell freezes at the
  server `at`), never the other way around.
  - The receipt renders `Answered · <time>` — the door-stamped time pre-
  refetch, the durable record's time after, and an honest
  `time not recorded` when a record has none (never a silent drop).
  - The success toast IS the receipt:
  `◇ Answer saved · <answer> · <requester> · <run> / <gate> · <time>`
  with the unchanged `View exact gate` same-run identity action. An
  older door without `at` honestly omits the time instead of inventing
  a client clock.
  The ui2-proof `gate` case now refuses the run unless the rendered
  receipt carries the door-stamped `Answered` line and the toast matches
  the receipt prefix — the frame is the contract, verified on the real
  renderer (SETUP.md updated; tests/test_composer_owner.mjs gains the
  same-mount refetch case the reviewer's reproduction demanded).
  Bench-home law (field-proven, this bead's capture attempts):
  `_hermes_root_of` forces the default hermes root to the native
  `~/.hermes` whenever `HERMES_HOME` lives under it, so a bench provisioned
  under the native home resolves `ui2bench` at the REAL profile registry.
  The app (hermes-agent >= the plugin-run-backend feature, which names the
  active profile on registry API requests) then 403s
  `profile_scope_mismatch` on every plugin call — the old exit-6
  "row never rendered" was that auth failure wearing a UI costume.
  The driver now dies at preflight (exit 4) with the law spelled out when
  `--out` lands under the native home; provision at the repo's
  `captured/` or a TMPDIR path and copy the finished set to the ledger.
  - proof-harness: the bench electron boot does NOT pass
  `HERMES_DESKTOP_HERMES` — field-proven on four bench homes that the override
  re-parents the app's ensure to the DEFAULT profile (root fork, orphan
  satellite, `bootstrap binding rejected` ticket storm, first-run modal wedge,
  exit 6). Instead it names the SOURCE-rung interpreter directly
  (`HERMES_DESKTOP_PYTHON` = the door python): a bare green-era app copy has
  no `.venv`, and without it the answer is `bootstrap-needed` -> the 'Set up
  Hermes Desktop' first-run modal wedge. The pin era (qri-proof18, b9b36c9
  app) booted a healthy gateway but churned ensure (exit 7, superseded-start
  storm); the source rung (qri-proof21) completed the full pane+gate walk.
  The gate case shots the success toast BEFORE the receipt and locates it by
  the `<run> / <gate>` ledger line the card never renders. The pane poll also
  dismisses the provider-less onboarding wizard and reloads once on a
  persistent CONNECTING splash; CDP attaches with `Page.bringToFront` so an
  occluded window can never mask paint truth with a black frame. SETUP.md
  documents the app-copy, app-generation and source-rung laws.
  - door: bench-only proof knobs on POST /runs/{id}/gate —
  UI2_PROOF_GATE_FAIL_ONCE (first armed answer is a typed ok:false before any
  write) and UI2_PROOF_GATE_POST_DELAY_MS (sleep AFTER the durable write,
  BEFORE the response). The current desktop's plugin REST rides the
  'hermes:api' IPC bridge — no renderer network request exists to intercept —
  so the gate capture's error/pending frames are real door behavior now.
  Pinned by behavior checks in test_gate_answer_flows (33 total).

- feat(desktop): the runs census fetches EVERY page, and the pane says what it has (bd_2026-11-13-yjp)
  `GET /runs` pages — one call answers the newest 100 rows plus the
  WHOLE-CENSUS summary (est-ey31s) — but the desktop transport never walked
  past that first window, so the pane's census line promised 250 counted runs
  while 100 were on screen: a full-index promise silently stopping at page 1.
  `listQuery` now mounts `runsIndexFetcher`: bounded pages of the route's own
  100-row window, deduped by id (a walk crossing the 2 s scan boundary may see
  a row twice), honouring the react-query AbortSignal between pages, hard-capped
  at 30 pages so a lying total slows the pane instead of hanging it. The
  summary stays GLOBAL and distinct from loaded rows: a short/empty page stops
  the walk and the census line renders `loaded N of M` rather than implying
  coverage.
  Pane honesty (same law as the directive card, data wins over error): a
  refetch failure keeps the last good census on screen behind a clickable
  `stale — retry` chip; the never-loaded error branch is a RETRY button naming
  the failure, never a false "No runs"; loading renders `Loading…`; and only a
  healthily-answered empty census may say "No runs" — with the roots it scanned.
  Retry invalidates the `['hermes-workflows','runs']` key, and the fetcher holds
  no client-side memo, so a retry re-walks from offset 0 for real.
  Server read side unchanged (sync/threadpool reads, 2 s scan cache,
  invalidate-before-read, hidden no-op dashboard registration, one tail route);
  the golden `/runs` key set is byte-identical (tests/test_census_pages_full_yjp.py
  walks a 137-row census end to end). Real-app frames — loading, empty, full
  census past row 100 + its record, error-with-cached-data, retry recovery on a
  grown census, and a page-2-flake partial — are captured by the ui2-proof
  driver's new `coverage` case (scripts/ui2-proof/capture.mjs, CDP Fetch-domain
  transport mock; the network edge lies, the app does not).

- changed(#709 review): the frozen-route strip is LOUD — dropping an author-declared field silently is the same landmine class the owner killed with the marker. The spawn funnel now collects every [flag, value] pair it removes and journals one dispatch.warn {node, spawn, kind: frozen_route_strip, stripped: [...]} per spawn that dropped anything; the status read model surfaces it per node (frozen_strip key, honest absence) and run_explain composes it into its one line — including on terminal runs, where a done run that ate the author's cap was previously silent. No new knobs; argv behavior unchanged.
  test(#709 golden portability): the workstation re-freeze had baked macOS's /private tmp prefix into the golden (10 prompt lines; main carried zero) because door resolves HERMES_HOME while tempfile hands back the symlinked /var/folders form — ubuntu CI would red that diff on sight. The solo normalizer now folds the RESOLVED temp root too, and the golden is recaptured clean (<TEMP> everywhere): Linux truth, macOS-truth, one byte.
  test(#709 red-to-truth): two CI-shard reds closed at the truth seam, not the assert seam. enum_clamp B3-fail: the gate-400 relay under the strip can no longer see -t on argv, so the fake keys the 400 on the ATTEMPT (FAKE_NOARGV_GATE/FAKE_ATTEMPT_DIR, the pattern the sibling scenarios already use) — the typed fail-closed quarantine path under test is byte-identical, only the relay's observation channel moves from argv to attempt. run_dry_run: wf.pid has exactly one writer, the admitted runner (#8 sole-owner stamp law), so observing it after the door returns is a bounded wait, not a synchronous assumption; the ready-pipe race under sharded load is the branch's timing truth and the check now measures what the contract promises.
  test(#709 no-core correction): the no-core toolsets check in enum_clamp was rewritten (f7efd50) to demand a dispatch.warn pair for '-t none' — a story never executed anywhere (CI seats CORE=True; the branch only runs on no-core hosts). Measured on Linux at the branch: the 'none' sentinel is consumed at the BUILDER (node.clamped kind=toolsets names the author's explicit no-selection), so -t never reaches the funnel and no dispatch.warn is owed. The check now asserts exactly that, and would have caught its own lie.
  test(#709): run_dry_run's authors opt into require_route:false — the sibling stamp-wait fixed WHEN the check looks, not WHY the runner left: pinned profile-less nodes are route_inexpressible under the strip and die at the door in <1s, so the runner exits (stamp unlinked) before any bounded wait could catch it. The test's subject is the launch path, not routing; the fallback-ladder opt-in is the honest author voice (measured green; the ubuntu rmtree race was the same ghost).
  test(#709): Q1's live-record window widened 30s->90s alongside the crew's pid-bearing observation fix — the old loop broke on the FIRST running face, which is the pre-exec pid=None write; a loaded ubuntu shard wins that race only by boot timing (green re-run 1, red re-run 2, same tree). The check now waits for the pid-bearing face itself; the window bounds WHEN it may appear, never any behavior.
  test(#709 routing_routes): the fake spawn passed the TEST's own pid as the child pid — darwin's tree-proof channel killpgs the child group at settle, so the fake SIGKILLed the process running the assertions (the whole lane died mid-ledger); Linux survived only by census-guard luck. The fake now carries a real, already-reaped, setsid'd pid — killable and census-invisible on both platforms — and is call-aware (darwin run_child rides aux probes through the same patched Popen; the child entry is picked by its file stdout, not capture order). ALL PASS on macOS and Linux, measured.

- test(side-effects): pin the `wf.side_effect_rows` reader contract — torn lines are never committed facts, an unreadable journal fails open to `[]`, rows filter to dicts carrying a `node` key, surviving rows keep file order (est-vy6j8, nightly sweep-c test gain).

- feat(start): one verb from prose to a dispatched run
  `workflow{action:"start", goal:<prose | five-line yaml>}` synthesizes the
  smallest graph that satisfies the input and dispatches it through the FULL
  existing run door — no second validator. The synthesizer lives in its own
  module (`wfstart.py`); the verb is thin (parse -> synthesize -> act_run).
  Smart defaults, all by reference to existing tables: model/provider stay
  unset so the node rides the seat's own route; a `shape` name bakes the
  measured-p95 census preset (wfcommon.SHAPE_PRESETS) for timeout and turn
  budgets; the lane key derives as `<team>/start-<slug>` (or `start-<slug>`),
  so a double-start of the same goal dedupes while the incumbent is unfinished.
  v1 scope is single-node plus fixed fan-out from a json path
  (`items_from` -> `fanout.items_from` verbatim); plural prose is NOT inferred.
  The response carries `run_id` and the one `watch` status command; both misuse
  paths (empty input, spec without content) refuse with the accepting example
  rendered by the same module — until the door-side example channel (z79)
  lands, that static string is the teach example.
  No door/validation file is touched. Tests: tests/test_start_verb.py (7
  behavior checks at the tool seam, spawn stubbed; the README action row is
  pinned by the existing docs-surface drift law). The registration makes
  wfstart.py part of the executed dispatch surface and a bind-time import, so
  every surface-pinning fixture copy set and the pack manifest learn the file:
  tests/test_docs_surface_drift.py, tests/test_pr_tag_audit.py,
  tests/test_terminal_handoff_boundary_r19.py, scripts/pack.py INCLUDE_FILES
  (one line each — the est-4vnq finding-4 law: an unshipped bind-time module
  dies at import on every install, and test_packaging stayed green while
  CI's copied-plugin test went red, so the manifest line is load-bearing).

- feat(door): every graph_invalid rejection row carries `example` — the rule's minimal accepting fragment. Graph rejections (error_class graph_invalid, every channel: run/amend/save/submit/validate, the include envelope, and the human output of `wf.py validate`) now speak errors:[{node, field, msg, example}], where `example` is DATA on the rule: `wfcommon.RULE_EXAMPLES` maps a rule slug to the smallest value that rule admits, the rule site attaches it via `E(..., example=...)`, and `stamp_error_examples()` at the door's composition points keeps the key universal — an unbanked rule rides `example: null` instead of a missing key, so a seat's parse never branches on the envelope. Banked at minimum the four classes wave-4B seats actually hit — unknown graph key, unresolvable `fanout.items_from` ref, bad fanout shape, gate cycle — plus the node-key sibling of the graph-key law; every banked fragment is itself door-validated golden (tests/test_door_examples_z79.py), since an example that would itself be refused is a worse trap than none. Bank another rule with one table row and one kwarg at its site — no envelope change per addition. (bd_2026-11-13-z79, wave-4B lesson: seats burned turns reverse-engineering refusals from grammar prose) Consumes #706's seam: the start verb's five-line teach example is now banked here (`RULE_EXAMPLES["start_spec"]`, byte-identical to the literal it replaces) and rendered lazily through `_door_example` — one bank, no second copy to drift.

- Docs-only: one-line phantom-wake triage law in references/operations.md — a wake
  naming a run_id with no run dir anywhere cannot be a kit stamp (door refusals
  return before any registration; notify() no-ops on a missing run dir), so
  status's `no run at <path>` is terminal truth and the notice was confabulated in
  the woken agent's context. Root-caused from incident 20990101-000043-fixturexxxxxxxxx
  (door-refused launch at 10:54:33; no wake turn in gateway log, no user message in
  state.db, no lane entry, no run-dir birth time in the minute).

- fix(packaging): `tests/test_proof_bench_env.mjs` is declared source-only — the #729
  bench-env spec shipped in the release ZIP while its only import, the source-only
  proof driver `tests/proof-harness/capture.mjs`, never travels, so the packaged
  `node --experimental-strip-types tests/test_proof_bench_env.mjs` died at
  `ERR_MODULE_NOT_FOUND` at an unpacked root (reproduced on a fresh 1.4.12 pack);
  the #756 invariant grew a derived shipped-`.mjs` import sweep, so a mapping
  removed from BOTH ledgers re-ships the hole red instead of passing vacuously.

- fix(packaging): `node_telemetry.py` and `runner_watchdog.py` join the release ZIP.
  Both are spec-loaded by FILE PATH from shipped runtime code — the observer-hook
  registration and the runner settle-seam fold load `node_telemetry.py`, and
  `wf.py tick` plus the door's arm load `runner_watchdog.py` — so the import-closure
  probe never saw them: packaged installs lost child telemetry silently and died on
  `TICK REFUSED runner_watchdog.py not present`, while the shipped
  `tests/test_wfcommon_contract_pins_batch4.py` died `ModuleNotFoundError` at an
  unpacked root. The pack-list gate now catches the class mechanically: every `.py`
  path literal inside shipped runtime modules (ZIP root-level + dashboard API) must
  itself be a ZIP member, derived from the archive's own bytes — no parallel
  package registry.

- feat(defaults): redrive mode becomes OPTIONAL — an omitted mode lands on same-fingerprint-resume, the safe side that re-drives only failed lanes and REFUSES drift (redrive_fingerprint_drift, nothing written); the token-spending new-fingerprint-rerun stays explicit-only; the response echoes the applied mode and stamps mode_defaulted when the key was absent; an unknown mode keeps the redrive_mode_required closed-set refusal; CLI usage is now wf.py redrive <id> [--mode=<mode>] — wake-consumer law #692 amended, not repealed (defaults audit 2026-11-23: 10/10 production redrives answered the mandatory mode question with same-fingerprint-resume; what stays mandatory is only the decision that SPENDS tokens, never the safe resume). Companion doc-truth (same audit): the door schema text and references/grammar.md + operations.md said "timeout default 900 s", but since sprint101 #11 the door bakes the measured shape presets into every unset agent node (no shape = DEFAULT_SHAPE=build -> 65 turns / 1500 s; probe: apply_graph_defaults on a bare node) — the docs now state the baked default and scope the 900 s floor honestly to hand-edited run dirs that skipped the door bake.

- feat(receipt): per-node metrics survive into the durable receipt — nodes/<id>[.<i>].json now commits a closed `metrics` block (tokens_in, tokens_out, api_calls, tool_calls, served_model, model_source) at EVERY commit site (normal, retry-resume, redrive, amend, fanout-item). A child that reported nothing writes explicit nulls, never an omitted key, so the dashboard's em-dash path is driven by the receipt itself; re-running a commit updates the block and never duplicates it. Counter precedence: child telemetry sidecar > state.db billing join > null. served_model->model_source attribution precedence (owner-chosen): node pin > run meta > billing. The #692 redrive verb archives each discarded record as one durable line (nodes/<stem>.redrive-history.jsonl) which the re-driven commit folds into attempts_log — the receipt shows the CURRENT attempt's metrics with the attempt history intact. node_facts appends the block like the est-wqml6 telemetry fact; the golden normalizer drops 'metrics' as a sanctioned delta (presence + closed set proven by tests/test_node_metrics_receipt_r4.py). (ui2 round4 mesh fix)

- fix(#709): the spawn-expressibility door honors its own docstring — a PROFILE-carried pin IS expressible. With the strip unconditional, -m/--provider can never ride argv, so judging the pin only on those faces made every profile+pinned node refuse before Popen (core_alias D2, the substrate suite, every estate profile lane). The builder rides -p whenever a node declares a profile and the pair survives the funnel byte-identically; the door now returns None on that evidence and leaves the served-route truth to the downstream billing hold (the est-yq2xq legacy posture, by design). E8 rewritten to the new law; E2b extended with the collector contract (E2b2) behind every dispatch.warn row; 18 branch-red tests rewritten to assert the stripped-argv truth with the journal as the observation channel.
## 1.4.12 — 2026-11-22

Patch release: 18 merged commits over v1.4.11 (oldest cf577a4,
2026-11-19; the release ledger drafted 17 — #702 landed 13 minutes before
the fold and is the range's 18th, its fragment `est-vy6j8.md` escaping
this fold to publish under 1.4.13), assembled mechanically from
`changelog.d/` fragments — the first fold by the release train itself
(#531 landed after v1.4.11 was hand-assembled). The ledger also carried 45
fragments for changes already shipped in v1.4.10/v1.4.11; those were
retired on this branch without re-claim, so the entries below name exactly
what v1.4.12 delivers.

- feat(changelog): `changelog.d/` fragments — one file per PR, assembled at release
  Contributors no longer edit `CHANGELOG.md`; a lane adds `changelog.d/<PR-number>.md`
  (or `changelog.d/<lane-token>.md` before a number exists) and the release commit folds
  the directory into `CHANGELOG.md` with `python3 scripts/changelog_assemble.py fold`
  (verbs: `list` preview, `check` validate, `fold` insert-and-consume; stdlib only, no
  state file — the fragments themselves are the state, and their deletion is what makes
  the fold non-repeatable). Why: `CHANGELOG.md` was one hunk every open lane edited, so
  concurrent PRs conflicted on prose alone — on 2026-10-22 the queue read 12 of 15 open
  PRs CONFLICTING, `CHANGELOG.md` among the conflicted files in 11 of those 12 and the
  sole conflict in 8, and one merge at 11:55Z flipped a clean sibling dirty by 11:59Z.
  Per-PR fragments make the
  write surface disjoint, which removes that class of conflict instead of mediating it.
  `CHANGELOG.md` is untouched by this PR, deliberately: it is the demonstration. Pinned
  by tests/test_changelog_fragments_izi7.py (ordering determinism, the refusals,
  region-scoped keep-both fold, and the double-post refusal with a mutation self-proof).

- ### Fixed
  - `tests/test_incident_response_93.py` no longer reds under fork-moment load in
  the serial nightly: the parked-gate probe wall (`min(every_s, 300)`) sat at
  0.3s, under the shipped `/usr/bin/python3` probe's cold-start tail on a busy
  shared host (~1-in-6 spawns were SIGKILLed at the wall, and one face read the
  incident diagnostic the killed probe left truncated-empty). `every_s` moves to
  1.2s (~6x the measured max-completed over 105 samples) and the two dependent
  deadlines scale by the same 4 factor (4.6s / 12s), preserving attempt counts
  and case shapes. Timing-only: every behavioral assertion intact.

- feat(wf,runner): disposition legibility, wake.jsonl first-class fields, honest error-class ladder
  ONE total state->disposition table (wfcommon.DISPOSITION_BY_STATUS, documented
  at the module head): done->SUCCEEDED, partial->PARTIAL, failed->FAILED,
  failed+cancelled->CANCELLED, skipped->SKIPPED, running/interrupted/registered
  ->UNKNOWN. Every run_state per-node view carries `disposition`; a torn
  interruption demotion stamps disposition=unknown explicitly — an absent field
  is never read as success, and no operator has to guess the state table again.
  wake.jsonl rows (attempt and suppressed alike) are wake-observe/v2: the
  dedupe law's own inputs — skey/rev/attempts — are first-class JSON fields,
  parsed from the caller's transition payload or from the node's own efp-valid
  record (a stale record contributes honest nulls). The legacy `|x:{...}`
  double-escaped payload still rides the text for one release, so pre-v2
  readers keep working; settled-instance dedupe is byte-identical.
  The error-class ladder tells the truth about deterministic deaths.
  `_classify_rc_output` classifies from the child's LAST `Error:` line: the
  update-wall shape (banner head, noise, `Resume retains gateway session
  policy; creation overrides are unsupported on resume.`) now types
  `resume_policy` — closed-set member, outside both ladders, one spawn, zero
  transient draws — and the record quotes the refusal, never the banner.
  Account-state 429s split from the credential window: quota phrases widen to
  the billing/quota-cap family and the class emits
  `quota_exhausted{identity, reset}` — `reset: null` when the provider names no
  horizon (the absence of a horizon is what proves it is an account state, not
  a window) — at attempt 1, parking the lane pending on a re-pin instead of
  legally burning the full attempt cap and 60 minutes of lane. The
  `ratelimit` banner keeps its bounded park; a bare throttle 429 stays
  transport, pinned. `fatal_quota` remains a closed-set member for historical
  records.
  Route-gate refusals are ONE conversation: `route_inexpressible` under an
  armed creation-override strip names the arm that fired (env var with its
  value; marker file with its full path and armed-at mtime), the exact `rm`
  that lifts the hold, and the amend snippet quoted verbatim ({"patch":
  {"nodes": {"<id>": {"require_route": false}}}}). `route_substitution_denied`
  names the holding receipt's absolute path, the row, the file's mtime, and
  surfaces the deletion escape — discard-the-run first, the estate's
  re-admission preference. No est-id lore in operator-facing prose.
  Schema rejections are universal: every `validate()` error carries the
  violating JSON path AND the rejected value (`_fmt_val`: scalars verbatim,
  containers as shape, long values truncated), so an error_class=schema
  node.failed and its typed-correction prompt are self-contained. The s36
  shape — an amend pointed at a stored {at, old, new} amends-ROW envelope —
  dies with a named-rule refusal quoting the violated shape rule and the fix
  (send the row's `new` half) instead of the bare `'NoneType' object is not
  iterable`, and the ref-scan seam survives a nodes-less input.
  Tests: tests/test_disposition_table_25t.py, test_wake_first_class_25t.py,
  test_resume_policy_25t.py, test_quota_horizonless_25t.py,
  test_route_gate_dialog_25t.py, test_schema_rejection_values_25t.py; equality
  pins retargeted in test_session_wake_matrix_101, test_fatal_quota_24,
  test_ratelimit_54, test_error_classes_exhaustive_vb65,
  test_plugin_asks_164_fallback, and the six validator-pin files.

- **Notice funnel, loud delivery misses, and gate-holds that carry their payload (E10/E11/E13, bd_2026-11-13-mnd)**. Fixed: `run.failed` wakes are now rendered as a DELTA
  of the committed failed set (ids + per-node efp + amendment rev + crash
  generation): an unchanged set re-notices zero times — each zero-delta
  re-try writes one typed `funnel:"suppressed"` audit row to
  `wake.jsonl` instead of an owner turn. `node.action_required` dedupes by
  state identity `sha256[skey, efp, attempts-set, rev]` — a genuine
  amendment re-arms (the #610 amendment-generation law stays whole under
  the funnel). Same-root cascades
  coalesce: the leading failure notifies immediately, dependent and
  same-`error_class` members (120 s window) fold into
  `notices/cascade.json` with one `cascade_of=<root>` audit row each
  (measured before: 33 re-notices / 16 zero-info / 9-notice 74 s fan).
  Loud delivery misses (E11): the admitted runner states the run's
  notice-route truth at accept (`notice_route.json`, `notice.route` event,
  `WORKFLOW_NOTICE_ROUTE ... drop_risk=...`); every non-delivered outcome
  appends a typed row to `notice_drop.json` (class from the closed
  `error_class` set, now stamped on every `_wake_deliver` branch); the
  terminal line carries it: `WORKFLOW_DONE <run> notice_drop=<class>`.
  The orphaned-from-outside shape (owner polling an unwoken finished run)
  is gone: the miss is named at accept and recorded at drop time.
  Gate holds carry their payload (E13): `gate.held` notices now render
  `gate_id`, a diff-first `gate_hold_diff` verdict over
  question/options/context (per-field `new_hold|changed|unchanged|added|
  removed` against the previous hold row), `gate_hold_dwell_s` from the
  hold marker, and the rendered question/options/context (clamped 2000
  chars) as inert JSON-quoted protocol fields read from the committed
  graph at the notify point; the ledger row carries `gate` + `gate_fields`
  digests for machine readers. Operators no longer poll status to learn
  what a hold asks (cold-seat reproduction: 28/28 missed question_found).
  Added: `docs/notice-ledger.md` — the named data shapes of the notice
  ledger (StateIdentity, FailedSetBaseline, StateIdentityLedger,
  CascadeRecord, NoticeDropRow, NoticeRouteStamp), the fail-open law, and
  the audit reason codes; plus `tests/test_notice_funnel_mnd.py`,
  `tests/test_notice_drop_mnd.py`, `tests/test_gate_hold_payload_mnd.py`.
  Changed: `test_session_wake_matrix_101` / `test_wake_payload_pointers_501`
  authority pins amended with the E13 ruling: graph prose may ride the
  notice ONLY inside the quoted pointer segment; the instruction body
  after the separator stays template-verbatim; bearer and validator-prose
  bans unchanged.

- ### Added
  - `status` gains an opt-in `seats:true` flag: an engine-wide seat-pool
  occupancy block — `{dir, cap, live, free?, holders:[{pid, name?, held_for_s,
  child_pid?}], queued:[{pid, name?, waited_s}]}` — derived read-only from
  the ledgers admission itself writes. Liveness authority becomes a query
  instead of pgrep + log-staleness heuristics: the pool cap (first-admission
  record), live holders verified by the occupant law (a recycled pid is a
  stranger), uncertain tickets counted, and the FIFO queue with per-waiter
  wait times, longest first. The read never prunes and never seeds, so it
  can only over-report, never void the cap; without the flag every status
  payload is byte-identical to previous builds.

- ### Fixed
  - The SIGTERM killer fields (#679) now capture via `sigwaitinfo` instead of signalfd: signalfd4(2) is refused (EBADF) under the
  kernel 7.0.0 seccomp posture fleet-wide, so the measured fields silently
  self-skipped on the very hosts the feature was filed for. Same record shape,
  working capture; the detach harness also stops racing its own fake (real
  QSLEEP hang, kill after handler install).

- **`redrive` — the engine retry-failed-run (#692 slice 1, est-637e1)**:
  `action:"redrive"` (beside run/kill/steer) and `wf.py redrive <run_id>
  --mode=<mode>` take `run_id` + a REQUIRED `mode` with **no silent
  default** (wake-consumer law): one transaction under the door lock drops
  the failed lanes' committed records (fan-out DONE items untouched) and
  the runner verdict, then relaunches detached through the door's ONE
  respawn bridge — reaper first, so a SIGKILL scene still gets its
  interruption receipts before the new generation boots.
  `same-fingerprint-resume` refuses, writing nothing, with
  `redrive_fingerprint_drift` naming the nodes when a committed
  done/partial/skipped receipt sits under an effective fingerprint the
  current graph no longer produces; `new-fingerprint-rerun` re-drives the
  drifted receipts under the efp override rule (stale == pending, amend's
  law). The response enumerates both sides of the transaction: `re_drive`
  and the preserved receipts (`{node, status, at, efp}`,
  fan-out items by `{node, item, ...}`). A scheduled watchdog
  `redrive.request` is CONSUMED here (the tick keeps scheduling, the verb
  consumes — no second scheduler) and the P40 retry-grant ledger zeroes at
  the generation boundary; `run.redriven` lands on the event record.
  - `tests/test_redrive_verb_692.py` — 22 checks over the real runner + a
  stub hermes: mode law, receipt-preservation (byte-identical completed
  record AND zero new spawns for done lanes), drift refusal/acceptance,
  continuation consumption, CLI no-default law.

- chore(ci): roll HERMES_PIN v0.23.1 -> v0.23.3 (current stable; two lint rows retired)
  CI pins the core for reproducible gates; v0.23.3 is current stable. The
  re-pin probe ran clean at the tag: hook contract PASS, validate 57/57,
  soft-guard variant green, and every consumed symbol intact. v0.23.3
  published agent.retry_utils:parse_retry_after_seconds and
  hermes_yaml:safe_load into the plugin API, so the private-import lint no
  longer reports them — the two matching allow-list rows retired (v0.22.6
  session_context precedent). The v0.23.1..v0.23.3 delta was scanned by
  scripts/pin_delta_check.py (fail-closed gate, first run under it): every
  finding allowlisted with per-class evidence in
  docs/pin-delta-v0.23.3-allowlist.txt. No behavioral delta for plugin
  runtimes beyond the tag bump; the measured requires_hermes floor is
  unchanged.

- test(runner): suite-concurrency-safe budgets for the canary/runner-spawning family (est-bwqq1)
  The nightly full-suite serial pass reds on five runner-spawning timing tests
  that are standalone-green; every red is a FLAT wall or fixed sleep that cannot
  tell tenant load from a hang (attribution + ledgers in #699). This PR makes the
  family suite-concurrency-safe without touching the contracts it pins:
  - the two 20-cycle harness hooks (crash_resume, lane_supervisor) get a
  progress-aware wall: re-arm 60s per streamed flush=True cycle line, hard cap
  600s — the harnesses already emit one line per cycle;
  - machine-watch drops its every_s=1.0 gate override (the per-attempt probe
  budget min(every,300) re-straddles the measured boot tail; the shipped
  example cadence every_s=3.0 never flakes) and raises the direct check()
  probe wall 5 -> 30;
  - the model-law fan budgets go node_timeout 20 -> 60 and outer wall 60 -> 120
  (the mixed_fake execv boot chain overran the fan wall under load and the
  node committed timeout-class WITHOUT failed_detail);
  - the terminal-handoff fence polls runner_exit.json to a 45s deadline instead
  of a fixed 0.2s sleep;
  - the wall-extension fixtures move to a survive band that admits observed boot
  lag: (1) timeout 8 -> 30 / pulse 10 -> 31, (2) timeout 2 -> 8,
  elapsed < 8 -> < 16.
  No shipped-code change: budgets, cadences and waits only.

- test(ci): suite-concurrency-safe poll budgets in the canary/runner harnesses (est-lg94s)
  Follow-up to #700 on the same class (#699). The six re-timed hooks still spawn
  the standalone 20-cycle harnesses, and those harnesses carried their own fixed
  polling walls: until(pred, 5) against runner liveness and completion, and
  act_wait(timeout=1). The 2026-11-21 concurrent storm arm measured runner cold
  boots up to 8.7 s, so a 5 s "runner never live" wall is the same load-critical
  seam #700 removed everywhere else. Every budget below is an upper bound on a
  POLL (returns the moment the predicate holds), so widening costs nothing on a
  quiet machine:
  - tests/11-canary.py, tests/11-lane-supervisor.py: until() default 5 -> 20
  (>2x the measured worst boot), act_wait timeout 1 -> 8, done-poll 5 -> 20;
  - the wall-extension frozen-witness leg's outer bound elapsed < 16 -> < 20:
  the wall+50% discrimination is owned by the deterministic no-extension event
  check, so this number is only a runaway guard, and boot (worst 8.8 s) + the
  8 s wall + kill/settle legitimately crosses 16 under storm.
  No shipped-code change: fixture budgets only. The rest of the original fold
  (hook-helper rework, per-file comment rewrites) is superseded by the #700
  merge and dropped in this rebase.

- docs(runtime): close the wave-3 map — six shipped runtime surfaces get a home
  The runtime doc map promised amendment-applied.json before E18 shipped it and
  never mapped the disposition table, the wall account, the quarantine layout,
  the live steer mechanism, or the seats readout (wave-3 s21/s25/s36 doc-gap
  lines). All six are shipped behavior now — this closes the map, not the code.
  New docs/runtime/ tree, numbered, cold-seat legible: 00-map answers the six
  questions up front with citations; 01-quickstart carries the full run-dir
  layout (including quarantine/, logs/boundary.log,
  nodes/<id>/amendment-applied.json, side_effects.jsonl); 02-disposition pins
  the ONE total table and where the field surfaces; 03-incidents accounts wall
  deaths (wall_account fields, prose twin, adopt path), maps durable
  quarantine rows (stage/proof vocabularies, item-record stamps, the three
  quarantines named apart), and the recover readout; 04-amendments separates
  admission (amends.jsonl, revision = line ordinal = graph_revision) from
  application evidence (per-node amendment-applied.json, boundary.log,
  row_torn, idempotent per revision, fail-open); 05-steering states the live
  mechanism (bake-at-spawn receipts, opt-in pull proven only by
  steer.consumed + cursor advance, cues drained not re-baked, delivery
  receipts); 06-seats documents the seats:true read block and the ledger files
  it derives from. Every claim resolves through a Citations block; pending
  surfaces carry a ships-in-PR tag rather than a silent promise.

- Runner death is loud and clean through the watchdog tick (bd_2026-11-13-3qo, E23)
  The tick now REAPs as loudly as it revives: a dead-runner run with a death
  scene (dead `wf.pid` and/or node records claiming `running`) wakes the OWNER
  SESSION in the same tick, naming the dead pid, the lost lanes and the
  re-drive plan, with the row on `wake.jsonl` deduped by the scene tid (one
  wake per death, never a re-notice). SIGKILLed runners used to record nothing
  while `act_wait` quietly replaced them.
  A re-drive the tick cannot perform (wedged-lock heal refusal) is SCHEDULED as
  a one-shot `redrive.request` continuation carrying its own expiry; the
  consumer enforces it — past-due is dropped with `watchdog.redrive_expired`
  and never re-fired from an old receipt (the launchd-treadmill law: a one-shot
  maintenance continuation without an expiry becomes a perpetual boot tax).
  Holders-dead pruning: a terminal run over a dead runner loses its `wf.pid`
  corpse and its `lanes/<stem>.json` claim (under the entry's own lock, so a
  concurrent relaunch is never clobbered); an unfinished run keeps its claim.
  Behavior test: tests/test_death_loud_3qo.py (fake cron + wake_native stub in
  a stable-root copy; asserts observable outcomes only). Idempotent by
  construction: a rerun converges, refreshes count tries without extending the
  expiry, and settled scenes deliver once.

- Respawn grant ledger resets per runner generation (bd_2026-11-13-3qo, P40)
  The transient ladder persists its spend to `retry-window.json` so a killed
  boot cannot amplify attempts past the node cap — but the same persistence
  made those grants a LIFETIME debt: the estate's pre-heal boot saved 2 grants,
  the post-update boot read `attempts >= cap`, refused every spawn as
  `lifetime_cap_spent`, and genuinely new transient deaths under fixed code were
  capped by a dead boot's spend (the same ghost-debt shape the 18-day launchd
  treadmill wore out).
  The watchdog's revival path is the runner-generation boundary, so it now
  zeroes `attempts` on every respawn it performs, before the fresh boot can
  read the file: the new generation grants retries from its own ledger. The
  deadline (the backoff pacer) and the attempt log survive byte-exact — reset
  per generation stays paced and evidence-preserving. The boundary is on the
  event record (`watchdog.grant_ledger_reset`, naming the spent grants) exactly
  once per boundary that actually spent anything; a rerun converges, an absent
  or corrupt ledger is never clobbered.
  Behavior test: tests/test_grant_ledger_generation_3qo.py.

- Steer delivery truth and wall truth (bd_2026-11-13-42t, E14+E24)
  E14 — the steer.baked receipt now states the ONE guaranteed mechanism
  (`mechanism: bake-at-spawn`) and COUNTS the budget cues drained for that spawn
  (`drained_cues: N`). A budget cue is the dying generation's fact: the claim
  file stamps which spawn earned it, and every LATER spawn DRAINS the inbox line
  instead of re-baking it into the steer file or re-feeding it into the runner's
  prompt injection — a stale 'budget left: N' can never lie against a fresh
  budget. The drain is an event fact (`budget_cue.drained`), never a silent
  swallow. The live pull stays an OPT-IN child seam: it happened exactly when a
  `steer.consumed` event and the per-spawn cursor advance exist, never otherwise.
  The fake seat's child interpreter is now the runner's own (`HERMES_WF_PYTHON`,
  stamped at the spawn seam) so the pull seam survives on a seat whose
  `/usr/bin/python3` predates the door's syntax — the reason s38 pull_count
  scored zero on mac seats while every cursor stayed 0.
  E24 — the declared node timeout is honored or clamped LOUDLY at bake time. An
  effective wall below the author's number is a `node.timeout_clamped` event
  naming declared-vs-effective and every reason that moved it (park_cap /
  resume_wall / bake), never a silent min(). A death on the wall carries the same
  account as prose AND structure: the failure text reads `timeout after Xs
  (declared Ds, clamped at bake to Bs (park_cap), +Es extension grant (basis
  S), died at effective Xs)` and the record gains a `wall_account` dict. The
  adopted-child wall death names the same account (the one adopted grant, if it
  moved the wall). The owner never sees a wall the author didn't write.
  Behavior tests: tests/test_steer_delivery_truth_42t.py (S1 stale-cue drain on
  the respawn bake + prompt channel, S2 live pull + cursor + spawn-env stamp) and
  tests/test_wall_truth_42t.py (W1 grant-moved-the-wall death names
  declared-vs-effective, W2 parked-respawn clamp event at the bake, W3 the
  1500+750=2250 evidence phrase) — assert observable outcomes only. Golden
  sanctioned deltas: `HERMES_WF_PYTHON` env key and the two new `steer.baked`
  receipt fields are excluded both sides; presence is proven by the behavior
  test, not the frozen capture. Idempotent: the budget-cue claim is O_EXCL per
  (node,index) for the life of the run; the drain consumes the line exactly once.

- feat(wf): recovery-state readout, fan item-level ledger, amendment application evidence (E16/E17/E18, bd_2026-11-13-4hc)
  RECOVERY-STATE READOUT. No command rendered "what effects are durable,
  which record is torn, what re-drive order is idempotent" on a post-kill
  run — every SIGKILL/torn-import family scored 0 on applied_set_exact.
  `wf.py recover <run_id>` answers it in one JSON line, computed from the
  side-effect journal + node records + graph.json alone (never memory):
  {applied[], torn[], unprovable[], safe_redrive[]}. applied = journal rows
  valid under the current graph; torn = physical lines that never fully
  landed (UNPROVEN, not absent, named by line/bytes/head); unprovable =
  parsed rows orphaned by node-gone / amended-efp / not-a-row; safe_redrive
  = unfinished nodes in after-edge topological order with per-node
  reconcile/fresh modes against the durable effects.
  FAN ITEM-LEVEL LEDGER. Deferred item addressing became observed demand:
  #61 tree quarantine now writes durable rows to
  <run>/quarantine/<node>[.<index>].jsonl ({ts,node,index,stage,pids,proof})
  at every kill/reap/fail-closed instant, and every finalized item record
  carries `disposition` (the ONE total table), a `quarantine` target with a
  path that EXISTS whenever the (node, item) was quarantined, and
  `receipt_vs_parent` {claim_status, output_matches, problem, at} — each
  item's receipt adjudicated against the parent aggregate claim, per
  certification pass, idempotently.
  AMENDMENT APPLICATION EVIDENCE. The runtime docs promised
  runs/<run>/nodes/<name>/amendment-applied.json + logs/boundary.log and
  the plugin wrote none of that. The runner now ships both AT APPLICATION
  TIME (boot and wave boundary), keyed by the amends.jsonl revision, each
  naming the from_efp/to_efp movement and the graph.amended/graph.reloaded
  pair; an unparseable amends line lands an amendment.row_torn boundary row
  instead of silence. Evidence writes are idempotent per revision and
  fail-open: an evidence bug can suppress evidence, never an application.

- docs(efp): state the fingerprint field law in prose + name the annotate verb
  bd_2026-11-13-5su (E22). Engine B died on an undocumented boundary: runtime docs
  never stated the graph-amendment fingerprint rule, so "which field moves an efp"
  had to be reverse-engineered from the amends.jsonl base_revision hash chain, and
  the only change-the-record-keep-the-result path (patch efp-inert fields on a DONE
  node) existed in code with no named door.
  operations.md gains "The efp field law" section: the efp construction, where each
  fingerprint lives (graph.json / node-record _def+fp_rule_version / graph_fingerprint
  on runner_exit.json / amends.jsonl base_revision rows), when fp_rule_version
  rotates (membership change only; v1->v2 at b79fa21, budgets excluded), and a table
  listing every efp-inert field (max_turns, timeout, run_budget, shape, budget,
  concurrency, item_concurrency, require_route, route_verified,
  substrate_substituted, resume_hint) vs efp-moving fields, rule fp_rule_version=2.
  The annotate procedure: `amend` with a node-scoped `patch` over inert fields only —
  `diff` shows `changed` non-empty with `will_rerun` empty; the commit replays, the
  ledger row lands, descendants keep their efp. Boundary cases pinned:
  `max_api_calls`/`max_input_tokens`/node `retry` MOVE; the graph-level knob family
  is launch-frozen and never reaches def_hash.
  Membership table verified against wfcommon.def_hash: 11 inert fields no-op under
  both add- and modify-pass, 29 moving fields all shift def_hash, a 2-node chain
  keeps the descendant's efp under an inert ancestor annotate and shifts it under a
  provider re-route, and rule 1 still hashes a pre-b79fa21 record. SKILL.md routes
  to the section from the amend bullet.

- docs(lanes): anchor the lane-wreckage retrieval surface — bank_patch, worktree paths, corpus harvest
  bd_2026-11-13-5su (E27). A lane_wreckage hold did its job — the cost was the hold,
  not confusion — only because the operator already knew where the machinery lives.
  The refusal row names `bank_patch` and `bank_cmd` verbatim, but no doc said where
  to read that row, who creates `wip/` (nobody — mkdir it), where a timeout corpse
  banks, or how the journal replay names its paths. That surface is now written down.
  operator-playbook.md gains the lane-wreckage bullet naming the bank_patch retrieval
  path `<run>/wip/<node>.patch` and the playbook route to the new one-page anchor,
  scripts/lane-recovery.md: named shapes for the offender row
  ({node, lane, dirty[], bank_patch, bank_cmd}), the lane_recover report
  ({written, applied, unmatched, skipped, unconfirmed}), and the timeout corpus
  (work/, stdout_tail.txt, manifest.json with last_written first), then the exact
  five commands — read the events.jsonl row, bank via patch or the row's own
  bank_cmd, replay journaled writes with scripts/lane_recover.py, harvest
  nodes/<id>[.<i>].corpus/, re-drive through the boot rescan — plus the worktree
  path map (work/<node>[.<i>]/, log_path/prompt_path, stash reflog). All paths
  verified against wf.py _boot_lane_assert / _bank_the_corpse / child_work_dir and
  scripts/lane_recover.py's shipped CLI.

- **Reconcile churn: passes are cheap, notices are transitions (bd_2026-11-13-az9)**
  Problem: a quorum fan-out storm left 4,343 events.jsonl rows and 16
  provably zero-info owner re-notices on one run. Every re-notice traced to
  a RECONCILE PASS — the respawn boot scan, the settled-failed re-entry, or
  a straggler-watchdog re-eval — re-firing on states that had not moved: an
  unchanged settled run re-logged its block and re-armed the straggler
  latch because a retry had merely overwritten a launch stamp. The shipped
  disposition table (#684, total with an explicit UNKNOWN) already says
  when a run's answer moved; the notify channel ignored it.
  Change:
  * wf.py gains the reconcile-pass stamp law at `RECONCILE_STAMP_FILE`:
  one pass = re-read the run's TOTAL disposition vector + amendment
  generation, compare against `<run>/reconcile.stamp.json`, write exactly
  one `run.reconcile` audit row. An unchanged pass (the pass that finds
  explicit-unknowns is exactly this case) only updates the stamp's
  touched fields — 0 notices. The first pass after a node transition or
  an amendment writes exactly ONE `run.reconciled` notice whose identity
  key carries the diff naming what changed (node old->new / the rev
  step). A pass with no stamp SEEDS silently; a broken stamp re-seeds,
  never re-notices. Two consecutive passes converge (idempotent).
  * The respawn boot scan (`run.respawn_reconcile` site) and the
  settled-failed boundary are now reconcile passes: an unchanged settled
  re-entry still EMITS the lifecycle line (spawner contract) but logs no
  second run.blocked and wakes nobody.
  * The straggler census splits its latch: the audit identity (full disc,
  launch stamps included) still writes one `fanout.stragglers` row per
  cohort state (now with an explicit `noticed` field); the NOTICE
  identity is the cohort's disposition shape — the first trip alarms, an
  open set merely SHRINKING (stragglers landing) or a retry re-stamp
  refreshes silently, and only a GROWN/RE-SHAPED open set or a
  rolled-back done count re-alarms. The s34 storm geometry now costs
  <= 2 owner notices.
  * New registered wake event `run.reconciled` (template table stays the
  only author of owner prose; the diff rides the transition pointer like
  #501's pointers).
  Test: tests/test_reconcile_pass_az9.py — seed, unchanged-settled (0
  notices / one audit row), convergence, transition notice, amendment
  notice, UNKNOWN re-paint honesty, and the s34 storm fixture re-run (<= 2
  owner notices, zero new notices on re-drive).

- fix(tick): the tick launcher is interpreter-pinned and survives install/update
  The watchdog tick's baked shim now execs the absolute bundled python
  (override: `WF_TICK_PYTHON`) with `wf.py` as an argument, so a plugin
  install/update can no longer silently revert the tick: `wf.py`'s exec
  bit is irrelevant (the interpreter reads it) and its
  `#!/usr/bin/env python3` shebang is never resolved (macOS ships 3.9.6
  there; the plugin is >=3.10 syntax — P41's tick rc=1). `wf.py` also
  ships with its exec bit (`EXECUTABLE_FILES`, so the ZIP lands it 0755
  and git checkouts keep it). A re-arm over a running tick, and the new
  post-update self-check (`python3 cron_bridge.py selfcheck` → `TICK
  SELFCHECK rc=0 …`), re-bake the launcher only on drift — a rerun
  converges and never clobbers a settled one. docs/registered-jobs.md
  ships beside the code with the one-line operator rule-out for
  "Gateway draining".
  Tests: tests/test_tick_pinned_launcher_p41.py.
## 1.4.11 — 2026-11-19

Patch release from 33 merged pull requests since v1.4.10, dominated by
runner honesty around death: answer-first harvesting adopts
`<work_dir>/answer.json` at seven death sites (#541), a died-but-harvested
node now refuses run-level green (#654), gate decisions drain at the wave
boundary instead of waiting out the agent wave (#661), a lane kill ends the
whole attributed child tree and proves it on the record (#648), a
SIGTERM'd runner records its killer (pid/cmd/uid) instead of just its
death (#679), and re-drive attempts start seeded with the dead attempt's
artifact inventory (#678). New capability: per-node `max_api_calls` /
`max_input_tokens` ceilings enforced mid-run with a terminal
`ceiling_exceeded` class (#657).

- Fix: hybrid human-question + machine-wait gates refuse at submit with
  the max_seats remedy (#521); the re-drive route guard speaks the door's
  alias vocabulary (#659); orphaned lane incumbents admit the fresh run
  instead of deduping forever (#655); the seat-pool read path enforces
  the admission band (#656); unstamped-owner wakes route through native
  gateway admission (#646).
- CI: the ci-parity container ships its job body in-repo and mirrors the
  gates env end to end (#660, #662, #677); child prompts state the run
  dir for gateway-served seats (#663); residency fixtures became
  host-independent, retiring the #649-#652 red family (#658); the
  graph.lock probe rides through sibling transients (#647); both
  20-cycle harnesses lost the kill-vs-finish race (#653).
- Docs/examples wave: one indexed death table (#665), the
  stall-signature + steer pair (#667), the genericized posture appendix
  (#668), the state-root handoff law (#666), the honest-partial recipe
  (#670), dispatch-caps doctrine (#671), the pin-docstring scrub cure
  (#669), the admission-lap and rubric-repair worked examples (#674,
  #675), and the human-atom / bead-to-prod starters (#676).
- Shelf: husk bucket + canonical counters fleet line (hw-0y7, #672), and
  `library` `check: true` recomputes shelf-row digests against the live
  shelf (hw-2mb, #673).
- Tests: direct contract pins batch 7 (`workflow_nodes`,
  `suite_proof_token_path`, the four #642 residual edges — #645,
  est-82bzb) and batch 8 (the five `_when_*` parser-family functions,
  #664, est-4v1fi).


## 1.4.10 — 2026-11-15

Patch release from four merged pull requests since v1.4.9. The lifecycle
wake clause turns bidirectional: a failure notice told the woken owner only
what it did NOT authorize ("does not authorize repair, resume or a new
launch"), which an agent-user read as a stop order mid-task — but the
launch-time mandate already covers assess, repair and relaunch. Every wake
body now closes with "This notice grants no new scope and revokes no
existing authority", and the failure bodies name the expected action
affirmatively. AUTHORITY LAW r5 (finite runner-authored table, zero caller
text) is untouched. Three test batches closed the zero-reference census on
the remaining `wfcommon` callables.

- Fix: bidirectional wake clause across the five `_WAKE_TEMPLATES` bodies,
  the catch-all, and the doc family in SKILL.md / AGENTS.md /
  references/operations.md; four template pins updated (owner ruling
  2026-11-15, PR#643).
- Tests: direct contract pins for five zero-reference wfcommon callables,
  batches 4-6 (`on_exit`-era census closure, PRs #639, #640, #641).

## 1.4.9 — 2026-11-13

Patch release from eleven merged pull requests since v1.4.8. The manifest now
declares the spawn-env-gated `post_api_request` telemetry hook (the upstream
catalog review at NousResearch/hermes-agent#154476 caught the declaration gap
— validation only sees what `provides_hooks` lists), and the catalog
disclosure and README tell the truth about the self-terminating watchdog tick
cron the runner arms at launch. A docs wave shipped the grammar gate-output
shape, the wake-route admission law, the posture layer, the operator playbook,
the worked-example set and four field-scarred operations laws; the door gained
a shelf-drift `library check` verb with a census husks bucket,
`defaults.schema` content passes the ONE schema law at the door, batch-3
direct contract pins cover five more zero-reference `wfcommon` validators,
and the dashboard /runs census left the event loop.

- Fix: `plugin.yaml` declares `post_api_request`, marked gated on the
  `HERMES_WF_TELEMETRY` spawn env; `node_telemetry.py` registers it only in
  runner-spawned workflow children (upstream review #154476, PR#638).
- Docs: pr-body / disclosure-check / README disclose the watchdog tick cron;
  the catalog draft entry mirrors the full 13-hook declared surface (PR#638).
- Docs: grammar gate-output shape and hyphen/bare-path law (PR#626);
  wake-route admission law (PR#627); posture layer (PR#628); operations:
  self-wake guard, wake-lane reply contract, pack-adoption, FIFO seat-queue
  fairness (PR#629); operator playbook (PR#630); worked-example wave
  (PR#631).
- Door: `library check:true` digest re-check verb + shelf-census husks bucket
  (est-dv8q4, PR#632).
- Fix: `defaults.schema` content passes the ONE schema law — boot-refused
  shapes never reach spawn (est-j14j3, PR#633).
- Tests: batch-3 direct contract pins for five zero-reference validators
  (est-ckxqk, PR#635).
- Perf: the /runs census leaves the event loop — threadpool dispatch + TTL
  snapshot; /health p95 during scans 666ms -> 74ms (est-ey31s, PR#636).

## 1.4.8 — 2026-11-11

Patch release from ten merged pull requests since v1.4.7. The door no longer
re-shelves launch concurrency widths it cannot honor, typed error classification
for completed-seat deaths got two fixes, the seat-cap operator band was
corrected to [4, 64], merge proof moved from stamps to ancestry, the CI core pin
rolled to v0.23.1, and ten zero-reference `wfcommon` validators/predicates
acquired direct contract pins in two batches.

- Fix: `wf` types rc=1 completed-seat deaths with a missing answer schema as
  `answer_schema_invalid` and strips dead-session noise (PR#616).
- Fix: `wf` strips+types `malformed_turn` and adopted schema-miss verdicts (PR#617).
- Tests: lock the inputs suppression direction — dotted-only picks remove the
  parent's whole-output block (est-4neu8, PR#615).
- Seat cap: widen the operator band to [4, 64] — typo bracket, not capacity
  model (hw-e65, PR#618).
- Gate: `release_merge_gate` proves merges by ancestry, not stamps (est-xihc8, PR#619).
- chore(ci): drop the `pr-feed.yml` observer workflow — never green at
  workflow-load (PR#622).
- Tests: direct contract pins for five more wfcommon validators/predicates
  (on_exit, params totality, quote-JSON error window, model-names, budget token
  sum) — zero direct references at tip cb1fd1e; production untouched.
  tests/test_wfcommon_validator_contracts_batch2_vq9.py.
- Door: `save(run_id)` no longer shelves arg-channel concurrency widths (est-yka3m,
  PR#500 shelf-leak residual). #498 merged launch-time `concurrency`/`item_concurrency`
  args into the graph channel before the run-dir write, so a re-shelve silently froze
  widths the author never wrote onto the shelf entry and the forged key made every
  later `from=<entry>` + width-arg launch refuse as co-declaration. The door now
  stamps the injected keys into `run.json` (`knob_arg_keys`); `save(run_id)` strips
  exactly those keys and echoes `knobs_stripped`; author-written widths stay, an
  unstamped (pre-fix) run dir keeps its bytes verbatim, and an amend drops the stamp
  with the bytes it described. Pinned by `tests/test_save_knob_strip_yka3m.py` (T1-T5).
- Tests: direct contract pins for five `wfcommon` validators (grammar, budget shape,
  model policy, fingerprint rule-matching, dead-end forks) — zero direct references at
  tip `b5988cd`; production untouched. `tests/test_wfcommon_validator_contracts_par_c9k.py`.
- chore(ci): roll HERMES_PIN v0.23.0 -> v0.23.1 (current stable). Re-pin probe
  2026-11-10: every consumed symbol exists at the tag and the contract suites
  pass at it (private-imports 14/14 exact, hook contract, validate 57/57);
  VALID_HOOKS gained only additive entries.

### PR authors

- #615 — @jacobhausler.
- #616 — @atbrace.
- #617 — @jacobhausler.
- #618 — @atbrace-hermes.
- #619 — @jacobhausler.
- #620 — @jacobhausler.
- #621 — @jacobhausler.
- #622 — @jacobhausler.
- #623 — @jacobhausler.
- #624 — @jacobhausler.

## 1.4.7 — 2026-11-07

Patch release from four merged pull requests since v1.4.6. A failure wake
now fires while healthy siblings still run, the store-clip helper finally has
direct branch coverage, and the catalog rule-6 row is recounted for the
post-#599 hook surface. The CI core pin rolls to the
v0.23.0 contract release.

- Notify actionable node failures before sibling drain: committed unhandled
  failures emit `node.action_required` through the existing wake transport and
  identity ledger instead of waiting for the whole wave to drain; healthy
  sibling execution, handled-failure suppression, replay identity and final
  run notifications are preserved, and cooperative steering plus durable
  amendments stay admitted during a live wave. Deterministic
  failure-before-drain and concurrent-initialization regressions added.
  Fixes #610 (#612).
- Direct coverage for `wf.clip_head_tail` (`tests/test_clip_head_tail_par_qx7.py`).
  The store-clip helper had zero direct test references; the new serial test pins every
  branch at tip `026edf0` — boundary pass-through, retention marker and ceiling hold,
  the tiny-ceiling truncation, the tail=0 odd-budget leg (guards the `text[-0:]`
  whole-string leak), and re-clip idempotence. Production untouched (#609, est-tscez).
- Recount the catalog rule-6 row for the post-#599 hook surface
  (`docs/catalog/pr-body.md`) (#607, est-gl6a4).
- CI core pin raised v0.22.6 -> v0.23.0 (`2bd378ed1b`, peeled; current stable).
  Re-pin probe 2026-11-07: all consumed symbols present at the tag;
  `test_upstream_hook_contract`, `test_private_core_imports` (14/14),
  `test_validate_0923` (57/57) and the soft-guard variant pass with the core
  resolved at the tag. `hermes_cli/plugins.py` and `sdk/areas.ts` are
  byte-identical pin->tag; the `model_switch.py` and SDK deltas are additive
  or symbol-preserved. `requires_hermes` floor unchanged (>=0.21.4).
- CI: core pin rolled v0.22.6 -> v0.23.0 (`2bd378ed`, peeled). Nightly re-pin probe
  2026-11-07: consumed core/SDK symbols verified at the tag (contract suites green at
  it: hook contract, private-imports 14/14, validate_0923 57/57); `plugins.py` and
  `areas.ts` byte-identical pin->tag; SDK delta additive; `model_switch.py` deltas
  preserve `_ensure_direct_aliases`/`DIRECT_ALIASES` (consumption already guarded).

### PR authors

- #607 — @jacobhausler.
- #609 — @jacobhausler.
- #612 — @jacobhausler.
- #613 — @jacobhausler.

## 1.4.6 — 2026-11-05

Patch release from five merged pull requests since v1.4.5. Session-delete
orphan release, a measured classifier retime, and size-cap-first retention
ship together with two CI core-pin raises that track the adopted contract.

- Subscribe `orphan_watch` to the core `on_session_delete` observer: owner
  sessions removed through single, bulk, retention-prune, or ghost-prune
  paths now release held gates instead of parking forever; fail-open like
  its sibling hooks, one `mark_session` scan for `deleted_ids` sets
  (#599, est-afeea).
- Retime the config-input classifier window to the estate-derived 3500 ms:
  the ~1 s window let the estate spawn floor push arg-parse-class deaths
  outside it — the harvest-on-death path claimed the capture first and
  fenced config deaths landed `partial/unknown`. Three consecutive nightly
  ledgers of deterministic reds, a 36-sample corpus, measured cure
  (#602, est-f6a4i).
- Size-cap-first run-dir retention plus assurance-drill scratch:
  `scripts/retention.py` prunes with the per-run SIZE CAP as the first-class
  criterion (age-only cleanup cannot bound a seat disk), a never-delete law
  for run dirs referenced by unfinished work, and a per-class rule table in
  `docs/retention.md`; first apply returned 71.1 GiB and cleared the
  forecast disk alert within one 15 s eval window (#605, est-fxpsl).
- CI core pin raised v0.22.0 -> v0.22.5 (`bf0203a794`, peeled): the plugin
  adopted the v0.22.5 `on_session_delete` observer, so CI now tests against
  the contract release we actually rely on. Re-pin probe 2026-11-02: all
  consumed symbols present at the tag; `test_upstream_hook_contract`,
  `test_private_core_imports` (15/15) and `test_validate_0923` (57/57) pass
  with the core resolved at the tag. `requires_hermes` floor unchanged
  (>=0.21.4). CI installs the pinned core with
  `uv pip install --system --override` (`Pillow==13.0.0`) at both install
  points: core v0.22.5 requires Pillow 13 on py>=3.14 while browser-harness
  0.1.13 pins pillow==12.3.0, and plain pip — blind to core's
  `[tool.uv] override-dependencies` — died at `ResolutionImpossible` in all
  8 shards (run 41441923619). The mirror drops when browser-harness allows
  Pillow 13 (#601).
- CI core pin raised v0.22.5 -> v0.22.6 (`f0d94882e8`, peeled; current
  stable). Re-pin probe 2026-11-03: all consumed symbols present at the
  tag; `test_upstream_hook_contract`, `test_private_core_imports` (14/14)
  and `test_validate_0923` (57/57) pass with the core resolved at the tag.
  The allow-list shed one row: v0.22.6 promoted
  `gateway.session_context:get_session_env` to the public surface, so the
  private-import lint no longer reports our import. Pillow/browser-harness
  pins unchanged at the tag, so the CI uv-override mirror stays.
  `requires_hermes` floor unchanged (>=0.21.4) (#604).

### PR authors

- #599 — @jacobhausler.
- #602 — @jacobhausler.
- #605 — @jacobhausler.
- #601 — @jacobhausler.
- #604 — @jacobhausler.

## 1.4.5 — 2026-10-31

Patch release from seven merged pull requests since v1.4.4:

- Fix producer-declared partial results releasing plain after-edges, and record
  zero attempts for precondition refusals (#522).
- Keep killed runs from being reported as done: terminal records or completed
  work are required by the read model (#504).
- Express pinned routes at spawn time and refuse `route_inexpressible` before
  a child starts when the requested route cannot be honored (#590).
- Align the operations guide and armed-strip tests with effective `require_route`
  policy, including the route-refusal branch (#591).
- Raise the suite's per-file wall from 90 s to a measured 180 s hang backstop
  with a `--per-file-timeout` override and anti-truncation test legs, and cure
  the machine-watch load-window flake at its probe-kill root — the gate-wait
  `timeout=min(every,300)` bound SIGKILLed the probe at `every_s=.15` estate
  latency; budgets raised, assertions unchanged (#592).
- Deliver local-owner wake transitions through the native gateway: discovery
  without starting a daemon, one stable input id, session verification —
  completion notices reach the owner's exact session even when the legacy
  API-server wake endpoint is unconfigured (#594).
- One sidecar schema: install.json grows source_repo so an installed seat
  answers "what am I pinned to" cold; the door accepts the legacy 3-key and
  current 4-key generations without rewriting old archives, and pack/door
  sanitize the origin pin exactly as they sanitize the commit pin (#597).

### PR authors

- #522 — @atbrace.
- #504 — @atbrace.
- #590 — @jacobhausler.
- #591 — @jacobhausler.
- #592 — @jacobhausler.
- #594 — @jacobhausler.
- #597 — @jacobhausler.

## 1.4.4 — 2026-10-29

Patch release: 40 commits on main since v1.4.3. Retry discipline hardened end to
end: every spawn gates on the persisted lifetime attempt ledger (#579), the spent-cap
refusal bypasses the `fallback_models` ladder and now rides `node_facts`/door status
and the desktop fact sheet (#583, #584, #587), with a work-metered retry ladder and
validated concurrency knobs (#582) and a persisted, restart-honored transient-retry
window (#539). The parked-hold watchdog ships: persisted `park_watch` strikes +
time-box (#566), pack fix so it rides the ZIP (#576), self-tearing singleton tick
(#571). Runner/door truth: amend re-binds from the persisted launch binding
(88379dc, est-qohvi), handoff promises only observed effect (43b80cf, est-2fwge),
release/stop handoff truth (#548), capture-boundary clips and assembled-inputs
budget (#568, #574), always-settle spawn laws (#567), capped fan-out partial-commit
gate (#529), bead-close edges on skip/on_exit (#525, #517, @atbrace), wake
tri-state sender + at-most-once markers (#565) with trailing re-check (#564),
hold-vs-wall admission refusal (#481), `wf.py validate [--json]` (#479, #474),
door advisory semantic lints (#559, @atbrace takeover of #520), consent/dissent
ledger rows + old-form normalizer (#556), per-node telemetry sidecar (#569),
persisted-argv residency guard (#570), QA wave WF-02..09 (#586), and the
`_CardText.__reduce__` deepcopy fix after post-tool compression (#588, @atbrace).
Infra/pack: `tests/conftest.py` ships in the release ZIP (#562), pr-compliance C1
scopes to the diff and honors C2 first (#561), lane parity mirrors derive
HERMES_PIN/python-version at run time (#572), core repinned v0.22.0 with the
private-import contract test running in CI (7777102, est-i3pro), private-core
imports pinned as a reasoned allow-list that degrades, never raises (#557, #558),
squash-dropped watchdog entry restored (#578), hint-cap net-zero trim (#560),
canary walls retimed (#581), amend re-bind law narrowed in docs (#575).

### Carried ship fragments


Ops/chore:
- fix(read model) est-t7yod (the #583 peer-review residual): the est-mqp1f
  machine-readable `refusal` stamp now reaches the read model. The producer
  (#583, merged as 60722b1) commits `refusal: lifetime_cap_spent` on a spent-cap
  boot, but `wfcommon.FACT_KEYS` and the door's `node_facts` passthrough
  whitelist didn't carry the key — `workflow status` surfaced the
  `transport_exhausted` class and the "spawn refused" prose but not WHICH
  exhaustion verdict is final, so an operator still had to grep the message.
  `refusal` joins the FACT_KEYS core rows (rendered `unknown` on every
  non-refusal death, the rule-8 law, not an append-only key) and the door's
  failed/partial `node_facts` whitelist beside `error_class`, extending the
  A2 closed-key-set pin in `tests/test_status_next.py` (whose new leg reads
  `refusal=unknown` on the child_exit death); the operations doc names the
  stamp. Pins: `tests/test_refusal_facts_t7yod.py` S1-S4 — FACT_KEYS row,
  verbatim `node_facts` surface, door `act_status` leg on a refusal-stamped
  record (`node_facts shows refusal=lifetime_cap_spent on a spent-cap boot`),
  unknown law + row preservation — RED at 60722b1 (S1-S3 fail: no row, no
  surface, no door key), GREEN over the two whitelist rows. Golden re-baked
  for the one sanctioned delta: the `retry-partial` door payload's
  `node_facts` gains `refusal: unknown`.
- fix(retry) est-mqp1f (the #579 review residual): the #164 `fallback_models`
  ladder no longer walks rungs over a spent-cap boot, and a rung death can no
  longer re-break the est-ja41 record-vs-ledger agreement. The est-9qhpf
  lifetime-bound refusal commits `transport_exhausted` BEFORE the boot spawns
  anything — the same class #164 enters on — so a node declaring
  `fallback_models` billed rung spawns past a bound that exists to stop
  billing, and the rung-death `attempts` recompute (boot-local `spawn`+1
  against the MERGED ledger) could stamp fewer attempts than the record's own
  ledger carries. Cures: the refusal record now carries a machine-readable
  `refusal: lifetime_cap_spent` stamp and the ladder bypasses on it (refusal
  is final); the rung-death merge may only RAISE `attempts`, never drop below
  the ledger it carries. AGENTS.md §3d hint states the spent-cap refusal
  explicitly. Pins: `tests/test_plugin_asks_164_fallback.py` (7)(8A)(8B)(8C)
  — RED at 36c14b4 (`spawned ['m1','m2']`, record `attempts=2` vs 3-entry
  ledger), GREEN over the cures.
- feat(knobs): #580 take-over (from atbrace) lands the knob family with three
  cures on the banked rebase, per keep-both LAW v2 (both sides' CHANGELOG rows
  stand; the diff vs 9bc5bcc is additions-only, asserted at commit). B2 — the
  top-level `retry` ladder knob joins the SHARED `STRUCTURAL_GRAPH_KEYS` table
  with `GRAPH_KEY_MIN_VERSION` floor `1.4.4`: the shelf refused a shelved
  library entry carrying `retry` (`fails to validate standalone: graph:
  unknown graph key`) while direct submission accepted it — the door-only
  `extra_keys=("retry",)` was second-class membership. B3 —
  `retry.resume_floor_s` is a FINITE positive law: `1e309` (valid JSON that
  round-trips to +inf) and `NaN` are refused at admission naming the field, and
  a persisted non-finite floor normalizes to the default 30 s at the runner's
  own read — an inf floor can no longer mint an infinite spawn wall. B1 — the
  knob family is LAUNCH-FROZEN: `amend` never re-bakes (grammar.md line 7's
  promise made code; the stale re-bake comment and `_old_meta` removed), and an
  amend on a run whose launch baked knobs answers `knobs_frozen` naming the
  values that stay in effect. Tests: `tests/test_concurrency_retry_knobs_24.py`
  amend leg rewritten to the frozen law (the stale leg FAILED at the takeover
  merge with `knobs_provenance concurrency=author` — proof the cure is live),
  `plugin_version` appended to the LEGACY exact-keys set (the est-2ek.1.166 run
  stamp is sanctioned metadata, not a knob), wall-budget legs retimed to the
  measured floor +3 s (fares [4,2] exact, ~4 s host reap overhead; worst
  observed 15.7 s), plus new legs for non-finite refusal, `knobs_frozen`,
  shelf-parity and overflow-floor normalization (RED at 2856aff, GREEN over the
  cures), and `tests/test_scrub_nul_readme_580.py` pinning the adversary-R9
  NUL-prefixed-README class (GREEN-ON-ARRIVAL — main's `make_public.py:143-148`
  cure predates the take-over; the pin exists so the class cannot silently
  re-open). Suite cures riding the same commit: the dead `.graphifyignore` row
  in `scripts/pack.py` (file retired by M02 `394d7ef`), a feature-token regex
  GUARD row for the pr-feed.yml channel routing id (`.github/` untouched), and
  `cron_bridge.py` now ships in the ZIP (its shipped test died ModuleNotFound
  at the unpacked root — the #105 dead-package shape, red at main 9bc5bcc
  itself; sibling of `8763ea1` shipping `park_watch.py`). The two new scrub
  pins join `SOURCE_ONLY_TESTS` in `tests/test_package_source_only_756.py`:
  they execute the source-only `make_public.py`, the `test_scrub_yml_166b`
  shape, so the ZIP's derived sweep keeps every shipped test runnable. The
  knobs suite carries the `#762` launch-env pin token for the spawn legs
  (audit-level; children still resolve under the pinned `HERMES_HOME`, so
  the golden-solo zero-key leg is untouched).

- fix(knobs): width receipts fail OPEN, never crash — the #24 tracker keys
  (`meta["_width"]` / `meta["_width_flush"]`) are runner-private installs from
  `main()`; in-process drivers that hand bare meta dicts to `run_agent_node`
  / fan-out legs (`test_error_classes_exhaustive_vb65.py`,
  `test_budget_fanout_gates_ps8i9.py` G1-G3) crashed `KeyError: '_width'`
  over the take-over. Consumer sites now go through `_width_track(meta)` /
  `_width_flush(meta, run)` with no-op fallbacks: observation-only, exactly
  the base-9bc5bcc behavior for un-installed metas; a runner that installed
  the tracker receipts byte-identically. RED over the take-over (lane), GREEN
  at 9bc5bcc and over this cure.

- chore(graphify): M02 (sys-h36sko) — retired the committed knowledge graph and
  its whole governance stack: `graphify-out/` (5.2 MB generated),
  `scripts/graph_check.py`/`graph_path_ban.py`/`graph_regen.py`, the graph CI job
  + graphifyy install, the single-writer path ban, and the tests whose only
  subject was those artifacts. `graphify` stays a local-only convenience.
  `scripts/graph_diagram.py` + `examples/diagrams/` untouched (different job).

- feat(wake): the wake sender is TRI-STATE. `_wake_deliver()` returns
  True/False/None = delivered / try-later / nowhere-ever (no reachable API
  server configured, e.g. a headless host), the `wake.jsonl` row mirrors the
  outcome (`delivered: true/false/null`), and the at-most-once marker rule
  settles a transition instance only on True-or-None. A nowhere-ever
  transition stops re-driving one ledger row per respawn instead of re-POSTing
  a delivery that can never land; a headless no-op never stamps delivered, so
  a later redrive with an endpoint still fires. Ledger parse settles only on
  an explicit `delivered` key — legacy rows without one stay open. New test:
  tests/test_wake_tristate_7rudf.py (hermetic — tmp run dirs + empty HERMES_HOME,
  the live cron store and runs root are never touched; red at ddc30ec, green
  after; includes the restart-redrive not-double-noticing case).

- feat(park-watch): parked work gets a persisted blocked-since clock and a
  system floor. Every human-gate hold (with or without `hold_timeout`) and
  every machine-probe park now ticks a watchdog whose state lives in the
  gate's own persisted mirror (`held.json` / `parked.json`), so a runner
  restart replays the elapsed window instead of buying a fresh park. N
  consecutive dispatcher-failure strikes (a probe that cannot launch; an
  owner wake that comes back undelivered) or the time-box (default 6 h)
  settle the park failed loudly: event `gate.watchdog_settled`, plus the
  run's one-shot `run.failed` wake, instead of polling forever. A probe that ran
  and honestly reported not-ready never strikes; a clean wake clears the
  clock. Tunable via owner setting `park_watch` (`{timeout_s, strikes}`;
  `false` disables). Tests: tests/test_park_watchdog.py.
  (est-hf4wq, peer atbrace:hw-36y)

- feat(watchdog): the watchdog tick body lands on PR-1's lifecycle and the
  door starts using it (est-ip975 PR-2, riding #534). Every accepted launch arms
  the singleton at the door's post-flock tail via `cron_bridge.ensure_tick`
  (find-by-name, create-once;
  a core-less host or a partial-tree copy degrades to a fail-open
  `armed: false` and never fails the launch); the tick (`wf.py tick`, reached
  by PR-1's shim) re-drives every dead-runner run in the resolved root
  through the door's ONE respawn bridge (`_respawn_runner`, flock admission
  makes a raced spawn a harmless loser), stays armed while any run is active,
  and the tick body ITSELF removes the job when the active set drains - idle
  cost is exactly zero wakes. Revival scope mirrors `act_wait`
  (pending/interrupted; verdicts are never revived).
  Tests: tests/test_runner_watchdog_ip975.py (arm, revive-in-one-tick,
  drain-self-delete, double-arm idempotence, core-less fail-open; fake
  `cron.jobs` injected at cron_bridge's seam, the live store never touched).

- feat(audit): persisted launch locations are checked at submit and before each
  machine-gate probe. PATH targets, interpreter script operands, and symlink
  targets must exist under stable install roots. Cron shim creation and the
  source-only post-exit hook refuse nonresident scripts before writing launch
  orders. `scripts/argv_residency.py` audits home scripts, cron stores, workflow
  gates, and post-exit registrations without executing or changing them.
  `--guard` uses the same exit code and stays silent when clean. Dynamic shell
  paths report unresolved. `WF_ARGV_STABLE_ROOTS` declares custom install roots.
  Provenance atbrace:hw-cxk. Regression tests use temporary fixtures only.
- fix(runner): fan-out item records clipped at the capture boundary + certify
  parity (est-rucmf, residual of wf#568). `commit_item_record` persisted the
  canonical per-item record through a raw merge + tmp/replace, bypassing the
  est-x92v7 persist choke — oversized fan-out item outputs reached disk
  UNCLIPPED while the aggregate record was clipped. The commit now runs the
  record through `_clip_record` (bearer redaction first, then head/tail clip
  at `WORKFLOW_OUTPUT_CLIP`, same marker, knob read fresh: identical to the
  `save_node` edge). Naive clip-parity would have broken the 765 certification
  law (a raw >clip aggregate claim can never be byte-equal to a clipped
  record), so `item_records_certified` normalizes the claim through the
  identical transform before the byte-for-byte compare: idempotent on clipped
  records, identity under the ceiling — under-clip equality stays byte-for-byte
  and forged divergences are still refused. Tests:
  tests/test_item_record_clip_rucmf.py (C1 oversized commit at the default and
  an overridden ceiling, C2 certify round-trip over the clip boundary,
  C2b forged >clip claim still refused, C3 redaction upstream of the clip).

- fix(amend): the amend response's continuation promise is gated on observed
  effect, not the raw handoff mode string (est-gexk5 restart leg — same law
  that hardened release/stop in #548). `consumed` is believed only when
  restart.request is observed gone; a live handoff is named as expected-but-
  unobserved with a re-drive pointer; a run that terminalized without
  consuming the marker is reported inert, residue named. The old else-branch
  promised hot-reload for live AND terminal-inert runs alike. New probe:
  tests/test_amend_handoff_truth_83v.py (T2 red at base, green after).

- fix(consolidate): the bead close-effect gate now rides the partner-consolidation
  edge in `wf.py` — an unreadable bead store refuses the consolidate-partner step
  (typed failed, ledger holds) instead of a silent pass, and the case is pinned by
  tests/test_consolidate_effect_gate_5e1.py. Grammar path list names the partner.

- feat(validate): three advisory semantic lints ride the `validate`
  action's existing never-fatal `warnings` channel. (1) a `when` operand
  `out.<head>.<field>` whose head declares an object schema that does not
  declare that field — the validator is forgiving and the runner commits
  agent output raw, so the branch is dead unless the child emits the
  undeclared key against its own schema; the door flags the suspect read
  while the graph is still text; (2) a machine-gate probe whose
  `wait.until_argv[0]` is missing on the validating host (a path with `/`
  is existence-checked, not exec-bit — false-negative only) — the park
  would re-run it every tick and FileNotFoundError-loop until `timeout_s`,
  and a host check is explicitly
  host-dependent, hence advisory never fatal; (3) `fanout.quorum` below the
  literal item count — the stragglers cancel at the quorum moment, possibly
  mid-flight (a race wants this, a coverage fan-out does not). Rows share the
  pinned `{node, field, msg}` shape beside the s12/max_turns advisories; `ok`
  is untouched — every graph that validated green before still does.
  New tests/test_validate_semantic_warnings_udg.py.

- test(contract): pin private core imports as a reasoned allow-list
  (#456 item 1, est-i3d1b). New `tests/test_private_core_imports.py` runs
  upstream's own `private_import_findings()` (hermes-agent >= v0.22.0
  admission lint) against this repo and compares the result against a
  13-row `(file, target)` allow-list — one row per surviving private
  core import, each citing the soft guard + observed fallback at its
  call site. New or vanished couplings go RED; empty/unparseable findings
  are RED, never a silent pass; cores without the lint (today's CI pin)
  SKIP with a reason and exit 0. Live drift finding: 13 sites at main,
  not the issue table's 12 — `cron_bridge.py`'s `cron.jobs` landed via
  #534 after the issue snapshot, exactly the silent growth this probe
  exists to catch. #456's AGENTS.md 4c rule-7 pointer line is carried in
  the test docstring instead: AGENTS.md has 44 chars of headroom under
  its own 32,000-char hint-cap gate (`test_docs_hint_cap_73c`) and the
  line broke it — collision stated in the PR body.

- test(contract): #456 item2 (est-v367p) — `tests/test_private_core_imports_softguard.py`
  re-runs the issue's R2 probe on every suite pass. Each allow-listed private-core
  import site is exercised in a FRESH subprocess in both block shapes the probe used
  (absent: `sys.modules[m] = None`; renamed: module present, symbol gone — dotted
  fake parents installed in both modes so the block itself is what raises,
  host-independent) and each asserts the table's exact fallback: `_route_efforts` and
  `_resolve_child_reasoning` degrade onto the `wfcommon.reasoning_levels()` table,
  `_nearest_effort` and `_ping_retry_after` to `None`, `_alias_provider_pair` to
  `(None, None)`, `_session_env` to the `os.environ` value, `_filter_child_toolsets`
  to verbatim name pass-through, `_yaml_load` to the ruamel/PyYAML chain (honest
  raise where the host has neither — documented leg), and the `_import_call_llm`
  callers to liveness `unknown` / `False` (`_ping_subprocess` is stubbed before the
  call, so no leg can touch the network). The `_PING_SUBPROCESS` string-exec site —
  invisible to the lint, inside the same coupling family — is pinned twice: source
  (import present, inner guard intact) and runtime (prints
  `{"unavailable": true}`, exit 0). Twelve source pins assert every table import
  still sits inside its guarded function — function names are keys, line numbers
  are not (the issue's cites already drifted once). Engine edits: none, per the
  issue's plan; the test stands alone even before item1's lint-side allow-list
  (`tests/test_private_core_imports.py`) lands. 40 checks ALL PASS.

- fix(door): release/stop handoff truth — the sibling sweep of the #518 amend fix
  (est-gexk5, found on the #518 R8 adversary review). `_resume_after_action` answers
  `"consumed"` for a terminal run though nothing was consumed (the est-3acn branch);
  `act_release` and `act_stop` trusted the mode string and printed
  "the live runner commits/consumes it at its boundary" over runs with no live
  runner at all (the est-3acn partial keeps held gates uncommitted). Both verbs now
  recheck their own consumed predicate after the call — response truth equals
  observed effect, the exact law #518 applied at the amend site — and split the
  copy four ways: respawned / committed (predicate observed true) / expected-but-
  NOT-observed (`live`: the dying runner lands interrupted, so the
  resubmit-on-interrupted re-drive is named — it is satisfiable there) / terminal
  false-consume (durable but inert: NO live-runner promise and NO re-drive promise,
  because a terminal run never reads interrupted and `wait` respawns only
  running/pending/interrupted). The wake-delivery-optional law (test P01) is
  carried on every copy that can wake; the terminal copy says outright that no wake
  arrives. Tests: `tests/test_handoff_truth_release_stop_gexk5.py` — red-first at
  base like #518's T2-T4 (R2/S2 lie legs + R4/S4 missing-hedge legs + R3/S3
  wording legs RED at `b9fc0b2`; respawn/refusal/already pins GREEN at base),
  30 checks ALL PASS at head; `test_agent_experience_p01` re-pinned through the
  new live copy unchanged.



- feat(cli): `wf.py validate [--json] <graph.json>` — the documented graph-lint
  entrypoint now exists on argv (issue #474: three fix crews reached for it and found
  no subcommand, falling back to importing `act_validate` or the tool). It is argv for
  `action=validate`, NOT a second validator: the runner spec-loads the sibling door and
  calls `act_validate` verbatim, so defaults fill, defect collection, model/route policy
  and the advisory warnings channel are the same code path, byte-for-byte (pinned by
  deep-equality in `tests/test_validate_argv_474.py`). No run dir, no liveness ping, no
  writes. Exit 0 on `ok:true`, 1 on a red verdict (the `errors[]` rows print), 2 on a
  usage/IO fault — a CI lane can gate on the number alone. No `--plugin-dir` flag: the
  runner already binds its own siblings by path.

- feat(validate): hold-vs-wall admission law (#475, est-xtopx). A `hold_timeout`
  longer than every lane the graph can build is a structurally guaranteed
  mid-collection death (a long-hold lane shepherding gates that hold
  to the 86400 ceiling). The door now resolves every lane's wall statically
  (node timeout > shape preset > graph defaults > DEFAULT_SHAPE preset — the
  same precedence `apply_graph_defaults` bakes) and REFUSES a gate that can out
  its graph's max lane wall while it has after-consumers (admission-only, R10:
  persisted graphs and respawns are never stranded). The softer relation — a
  gate that can hold past ONE consumer's own wall while the graph survives the
  max-wall law — rides the save/validate/run warnings channel naming both
  numbers (dict rows, s12-union law #421). Graph-level `defaults` now reach the
  shared validator through a new `defaults=` kwarg on `validate_graph_errors`.
  Grammar in `references/grammar.md` (Gates); pins in
  `tests/test_wall_invariant_475.py`.

- chore(bead_close): per-item `close-pending` escape folded into TOKEN-FREE
  fan-out decls (est-nbe2y, pre-existing from est-13z1; found reviewing #486).
  The node-scoped whole-blob search let ONE lane's honest `close-pending` —
  or the phrase appearing in any non-committing row — exempt the whole
  aggregate from store read-back while sibling done/partial lanes served the
  very claim the gate exists to verify: the 13z1 false-green shape at fan-out
  scale. The escape is now per item: any committing item without its own
  pending token forces the (still single, node-scoped) probe, and only an
  ALL-pending aggregate commits pristine with zero probes. The single-probe
  shape is kept (singular receipt key, item rows untouched, one probe) —
  `test_f` stands; pins in `tests/test_bead_close_fanout_485.py` (j, k) and
  `references/grammar.md` (bead_close).

- fix(runner): the RunBudget-capped fan-out `partial` (the est-3acn harvest
  path) is a commit edge — the lane, effect and bead-close gates now run over
  its record before save (est-13z1/#56 law; est-ps8i9, adversarial R8 sweep of
  PR #525 @8fd158ca — the census row the #525 entry's edge list missed). The
  budget elif committed `{status: partial, output:{items, all_results}}`
  straight to `save_node` inside its own branch (`merged_rec` is assigned only
  in the else), so a fan-out declaring `{effects}` or `{bead_close id:{item}}`
  that the cap cuts mid-run banked harvested item outputs with ZERO store
  read-back and ZERO receipt proof: the est-13z1 lying-done class at the THIRD
  commit edge, PRE-EXISTING on main (est-3acn era), not introduced by #525.
  The record now runs the same boundary chain as the aggregate edge —
  `_lane_gate`, then `_effect_gate`, then `_bead_close_gate` (per-item
  read-back included) — and an unproven claim DEMOTES it to the gate's own
  typed `failed` (the harvest still rides the demoted record's output — the
  demote kills the claim, never the work). That demote line NAMES THE CAP TOO
  (est-6ig3s, review of this entry's own branch): `node.failed` keeps the
  gate's verdict in `error_class` and adds `harvested`,
  `budget_cause: budget_exhausted` and `harvested_items`, because the demote
  otherwise swallowed the one event that named the node-level budget cause and
  an event-only reader read `effect_receipt` where the truth was "an unproven
  claim on a capped fan-out that banked N items" (the legibility est-60ca
  closed on the solo path). The honest commit keeps `node.finished
  harvested=True error_class=budget_exhausted` and mints none of the cause kv
  — the golden pins that key set. The zero-harvest commit stays `failed` and
  ungated: nothing is asserted there. A
  demoted budget commit also forfeits est-3acn's graceful closure — a capped
  run whose capped commit cannot be proven must not close gracefully over the
  lie (the demote classes are proven-fails, outside both ladders). Honest
  degradation is asserted as the golden control: no gate key = today's
  byte-identical record and events, ZERO probe argv (exact pre-fix error
  string and key set pinned). Run-the-gates over reject-at-door: refusing
  `budget` + `effects`/`bead_close` on fan-outs at the door would price
  cap-protection out of the close-the-queue lanes — the exact lanes the
  read-back gates exist for — to paper over a gate the runner simply never
  ran. New test: tests/test_budget_fanout_gates_ps8i9.py (red at 8fd158ca on
  legs A/C/G — one failing-if-broken leg per gate key on that branch, lane
  gate included; honest legs B/D/E/F green BEFORE and AFTER). Its event-shape
  asserts A5/C6/G3 + the golden key-set pin E4 carry the est-6ig3s contract:
  red at 103284a on A5/C6/G3 (the demote line carried no cause), green after,
  E4 green across the whole sitting — the honest event never grows a key.

- fix(runner): `budget_ledger.json` is now MERGE-ON-WRITE (est-y938s, P3 from
  the PR #529 review — the second row on that same review, est-6ig3s above).
  The loop's terminal hook rewrote the ledger whole at every budget closure,
  so the persisted cause was always the LAST occurrence: a run capped first at
  a fan-out and re-expressed at a downstream node lost the first cause from
  the ledger. The re-expression is reachable, not hypothetical — a capped
  fan-out whose boundary-gate demote (est-ps8i9) forfeits the graceful closure
  leaves a record classed by the GATE, so the hook's re-scan arrives with a
  narrower set than an earlier closure wrote. The write moves out of the hook
  into `wf.close_budget_ledger`, the ONE writer: top-level `cause`/`at` now
  name the FIRST closure (the run's first budget death),
  `exhausted_nodes`/`never_launched` are first-seen-order unions, and
  `occurrences[]` is the cause chain in close order — one row per DISTINCT
  closure, so a benign resume re-passing the hook (the est-3acn resume law: a
  later pass sees the same file) mints no duplicate row. A pre-fix legacy
  ledger (no occurrences[]) is absorbed as the chain's first occurrence; the
  run_state read view is untouched (same top-level keys, now first-cause
  semantics). Test: tests/test_run_budget_3acn.py grows leg E (two cap
  occurrences with the real stub meter — a capped fan-out, then a downstream
  run-scope refusal after a demote narrows the re-scan — asserting ledger
  CONTENT, not existence; red at 80e4004 on E0, green after).

- fix(runner): the `bead_close` gate now rides the two remaining done-commit
  edges — the `on_skip:"pass"` skip-pass commit and the `on_exit` terminal
  postmortem commit (est-13z1 law; est-ikeon, the R8 sibling sweep of PR #523).
  The commit-edge census applies BOTH boundary gates (`_effect_gate`, then
  `_bead_close_gate`) on the agent-solo, fan-out aggregate and echo paths; these
  two rode the effect gate alone. The door admits the combo (`on_skip` validates
  as enum + `when`-presence, `bead_close` by shape only), so an agent
  `{bead_close, when: false, on_skip: "pass"}` with NO effects booked
  `done {agent:"skipped"}` with ZERO store read-back — the 13z1 lying-done at
  the skip edge — and the terminal postmortem booked its `done` on the child's
  prose. PRE-EXISTING on main, not introduced by #523, which stays
  owner-scoped to the #56 axis and certified at head 47879ee: this lands as a
  stacked follow-up, forward-only. Each edge now reads the estate store itself
  and an unproven close DEMOTES the commit to typed `failed`
  (`error_class:"bead_close"`, `error: bead_close_unproven: ...`, the measured
  row rides the record, never retried). The skip edge reuses the gate-agnostic
  demote branch #523 landed; the `on_exit` demote moves the node record and
  `on_exit_receipt.md`, never the run verdict — `write_runner_exit` stamps that
  before `_run_on_exit` runs (#129), asserted not assumed. Honest degradation
  holds: no `bead_close` key = today's behavior byte-identical, not one probe
  argv spent. Join/consolidate/gate commit edges stay exempt — their closed key
  sets carry neither gate key, so the door refuses the declaration before a
  runner must honour one. New test: tests/test_skip_pass_bead_close_ikeon.py
  (red at 47879ee on the four close-claim cases a/b/d/e, green on the two
  honest-degradation controls c/f; 6/6 green after).

## 1.4.3 — 2026-10-26

Patch release: 6 merged PRs since v1.4.2 — the grammar-doc seat-cap trap named where authors read it, with the direction-biting mutation test (#527, @atbrace), the `[SILENT]` verdict honored plus per-node wake tiers (WF-GRAFT-1, #533), the autouse test-sandbox conftest with env floor, resolver wrap and merge-gate subprocess items (WF-GRAFT-6, #538), held gates presented via core's public injection route with flag-gated hooks declared upstream-compatible (#141665 points 2–3, #546), the lint gate requiring option strings to appear verbatim in doc text (#477, #552), and the per-item `precheck_argv` custody probe before fan-out spawn (#453, #554). The seat-cap sentence in `references/grammar.md` now states the engine's ceiling law — `max_seats` lowers within range from the host ceiling (`WORKFLOW_MAX_SEATS` / `.env` / config), never raises it — and `tests/test_grammar_hw-bgb.py` (10 checks) refuses a mutation probe carrying the backwards sentence.

### Merged PRs

- docs(grammar): name the fan-out seat-cap trap and the max_seats remedy (#527)
- feat(wake): honor the [SILENT] verdict + per-node wake tiers (WF-GRAFT-1, est-1f7cn) (#533)
- test(sandbox): autouse test-sandbox conftest — env floor, resolver wrap, merge-gate subprocess items (WF-GRAFT-6) (#538)
- fix(p5): present held gates via core's public injection route; declare flag-gated hooks (#141665 points 2-3) (#546)
- feat(lint): gate option strings must appear verbatim in doc text (#477) (#552)
- feat(fanout): per-item precheck_argv custody probe before spawn (#453) (#554)

### Contributors by PR

- #554 — @jacobhausler.
- #552 — @jacobhausler.
- #546 — @jacobhausler.
- #538 — @jacobhausler.
- #533 — @jacobhausler.
- #527 — @atbrace.

## 1.4.2 — 2026-10-26

Patch release: 4 merged PRs since v1.4.1 — the release merge step now ships a machine gate (est-clrlx, #547): the release lane issues its squash-merge only through `scripts/release_merge_gate.py`, which refuses (exit 1, zero writes) unless the newest review marker carries `verdict=merge` at the exact current head from a non-author peer; CI-green alone is no longer merge authority. Plus the lane-declaration invariant for worktree verbs (#549), the W1/B3 wall-pin retiming against the v0.22.5 cold config-import floor (#550), and the §3b front-door skipped-head sentinel exception docs (#551).

### Merged PRs

- docs(agents): name the #473 skipped-head sentinel exception in the §3b front-door law (est-1tlcg) (#551)
- test(159c): retime W1/B3 wall pins against the v0.22.5 cold config-import floor (drift fix) (#550)
- test(h951x): lane-declaration invariant for worktree verbs (#549)
- feat(release): gate the release merge step on an exact-head peer receipt (est-clrlx) (#547)

### Contributors by PR

- #551 — @jacobhausler.
- #550 — @jacobhausler.
- #549 — @jacobhausler.
- #547 — @jacobhausler.

## 1.4.1 — 2026-10-25

Patch release: 37 merged PRs since v1.4.0 — the door-UX version handshake (name the door + grammar-layer/nearest-key refusal hints, #511), outcome truth beyond exit-0 (output classifier + `node_outcome` self-report, #537), exhaustive fail-closed resolution (#536) and the `on_skip:pass` effect gate (#523), per-item `bead_close` receipts (#486) and `{run.X}` admission validation (#484), the name-keyed cron tick lifecycle (#534), 8-lane sharded `gates` CI fan-out (#502), author-tunable retry caps (#497), `run.failed`/`run.done` wake payload pointers (#507), the queue-executor starter (#514), quota stamps by route identity (#505), the skip-sentinel and truncated-inputs fixes (#480 #482), `maxItems` joining the admitted schema subset (#478), and the observe instruments + hint-cap doc folds. (The `## 1.4.0` section below is restored verbatim from the tag: its bump commit landed off `main`, so this file never recorded it.)

### Merged PRs

- docs(runner): state the turn/accounting contract; pin it with a test (#387 option (b)) (#543)
- docs(agents): fold §4b′ and the §4d pointers out — back under the 32,000-char hint cap (unblocks CI) (#542)
- fix(1n7gx): collapse-to-one law — name a total order at every pick-one-row site (#540)
- feat(outcome): exit-0-is-not-success — pure output classifier + node_outcome self-report token (WF-GRAFT-2, est-imp1z) (#537)
- fix(wf): exhaustive fail-closed resolution — dead-end fails run, abort outranks (est-f1w4u) (#536)
- test(px11): anchor the RLIMIT_AS ceiling on the live set, not allocator residue (#535)
- feat(cron): name-keyed singleton tick job lifecycle (est-ip975 PR-1 of 3) (#534)
- fix(watchdog): straggler disc formats a missing launch stamp as 'q', never :.3f (est-waf8y D1) (#532)
- test(fixtures): shared fake-runner helper for door-scan fixtures (#530)
- docs(agents): fold AGENTS.md under the 32k hint cap via references/example-tour.md (#528)
- ci-P1 observe instruments: budget, timing, registry, md_inputs, observe preflight, run_attempt ledger fields (#526)
- chore(hygiene): gitignore agent scratch dirs (.routing-test/, .wf-rerun/) (#524)
- fix(runner): gate the on_skip:pass done-commit through _effect_gate (#523)
- fix(door): retired from:<name> pin in the graph slot names the from argument instead of a JSON parse error (#519)
- docs(changelog): record the shelf-save doc law entry (#516)
- test(door): move the quota-gate regression to its door-prefixed name (#515)
- feat(library): general/queue-executor — sixth starter (execute-the-queue verb) (#514)
- chore(ue): mill CI-parity assets (cluster gate script + in-lane template + design record) (#513)
- chore(retry): hw-23c fallout — law comments say tunable; _retry_bake at door parity (est-mcwq6) (#512)
- feat(door): name the door version + grammar-layer + nearest-key hints on graph refusals (#509) (#511)
- docs(readme): concurrency blurb names the launch-time run-arg channel (est-1awgu) (#510)
- feat(runner): run.failed/run.done wake payloads carry run_dir + failed_node_logs pointers (#507)
- feat(door): launch-time concurrency override args on the run verb (#498) (#506)
- fix(door,runner): quota cost gate and stamps obey the route-identity contract (#499) (#505)
- ci: fan the serial suite out to 8 matrix lanes behind the same gates check (#502)
- feat(retry): author-tunable per-node retry caps + door-wired run-level retry knobs (#497)
- fix(engine): derive the completeness truth in the status read (#496)
- chore(bead_close): single-source _RE_BC_ITEM_TOKEN in wfcommon; wf.py binds off the private instance (#493)
- chore(bead_close): pin per-item receipts empty-array asymmetry + say per-item probe cost in grammar (est-fxh6v) (#492)
- chore(tests): behavior pins in test_i — drop SOURCE-text def-name greps (est-luk28) (#490)
- docs(grammar): scope bead_close unrenderable clause to .id (actor not enforced in code) (#489)
- fix(contract): between-turns wake is the delivery default — stop teaching the wait loop (#487)
- feat(bead_close): per-item {FIELD} interpolation on fan-out nodes with per-item close receipts (#486)
- validate: refuse malformed {run.X} refs at admission (estate-2026-10-19 class) (#484)
- fix(inputs): #476 truncated input blocks carry a standard read-the-full-record advisement (#482)
- fix(inputs): #473 explicit ref to a skipped head resolves to a labelled skip-sentinel block (#480)
- feat(door): maxItems joins the admitted schema subset; enum widens to boolean/integer (#472, est-v2fr6) (#478)

### Contributors by PR

- #543 — @jacobhausler.
- #542 — @jacobhausler.
- #540 — @jacobhausler.
- #537 — @jacobhausler.
- #536 — @jacobhausler.
- #535 — @jacobhausler.
- #534 — @jacobhausler.
- #532 — @jacobhausler.
- #530 — @atbrace.
- #528 — @atbrace.
- #526 — @jacobhausler.
- #524 — @jacobhausler.
- #523 — @jacobhausler.
- #519 — @atbrace.
- #516 — @atbrace.
- #515 — @atbrace.
- #514 — @jacobhausler.
- #513 — @atbrace.
- #512 — @jacobhausler.
- #511 — @jacobhausler.
- #510 — @jacobhausler.
- #507 — @jacobhausler.
- #506 — @atbrace.
- #505 — @atbrace.
- #502 — @jacobhausler.
- #497 — @atbrace.
- #496 — @atbrace.
- #493 — @jacobhausler.
- #492 — @jacobhausler.
- #490 — @jacobhausler.
- #489 — @jacobhausler.
- #487 — @jacobhausler.
- #486 — @jacobhausler.
- #484 — @jacobhausler.
- #482 — @jacobhausler.
- #480 — @jacobhausler.
- #478 — @jacobhausler.

### Notes


- feat(cron): `cron_bridge.py` — the self-terminating watchdog tick's lifecycle
  (est-ip975, PR-1 of 3; dormant module, no caller yet). One core cron job
  keyed BY NAME (`hermes-workflows-tick`, `no_agent=True`, prompt None):
  `ensure_tick()` is find-then-create (double-arm idempotent — re-arming can
  never accumulate rows), `teardown_tick()` DELETES (never disables; jobs never
  accumulate), `tick_schedule()` resolves WF_TICK_SCHEDULE env > config
  `workflows.tick_schedule` > `every 2m`, and `write_shim()` mints the
  executable bash shim under `<HERMES_HOME>/scripts/` the core scheduler
  requires (it runs job scripts argument-free and only inside that dir). Host
  imports ride the guarded `_jobs()` seam: no core cron degrades to a silent
  no-op, never a raise. New test: tests/test_tick_bridge.py (hermetic — fake
  jobs module at the seam + tmp HERMES_HOME, the live cron store is never
  touched; red before the module, green after).
- fix(door): a `from:<name>` string handed to the `graph` slot — the retired
  library pin — is no longer fed to `json.loads` and refused as
  "graph is not valid JSON: Expecting value...", which names the wrong
  offender and no remedy. The refusal now names the pin as such and carries a
  `hint` pointing at the live seam: `run` with `from="<name>"` (the name is
  quoted back). Malformed-JSON refusals are unchanged.
  Tests: tests/test_graph_legacy_pin_hw_sl0.py.
- docs(runner): turn/accounting contract (issue #387,
  option-(b) ruling 2026-10-11; est-lw1eh). `references/budgets.md` now says
  plainly that `max_turns` is billed per API call — `api_calls == turns`, ONE
  counter, no reserve-final-turns seam and no reset knob (the knob variants
  were declined by the ruling, behavior unchanged) — that a cap death is typed
  (`error_class: cap_exhausted`, run clock `exhaustion_reason: turn_cap`,
  door `stop_reason.class`) and re-drivable on `retry.bounded`, and what an
  author does instead of reserving: size caps with the answer calls counted in,
  split the node, write-first. Pinned in `references/grammar.md` beside the
  `retry` law with a pointer to budgets.md as the single source.
  Tests: tests/test_turn_accounting_contract_lw1eh.py (engine-driven with the
  fake budget_lane: argv `--max-turns <cap>` on every spawn, typed death with
  the cap named, recorded `api_calls` reaching the cap, `turn_cap` on the run
  clock, exactly one `node.retry` bounded re-drive, and the below-cap `done`
  twin carrying no cap evidence anywhere).

- feat(runner): capture-boundary output clip + oversized-input budget
  (est-x92v7, peer row atbrace:hw-s53 #6). `save_node` is the persist choke:
  every string a node record persists passes bearer redaction FIRST, then a
  head/tail clip at `WORKFLOW_OUTPUT_CLIP` chars (default 100000); the
  retention marker names the dropped count, the total, and the ceiling, and
  re-persisting a clipped record is a no-op. `build_inputs` caps the assembled
  `## Inputs` section at `WORKFLOW_INPUTS_BUDGET` chars (default 200000) and
  refuses loudly through the typed `inputs` spawn failure past it - never a
  silent truncate. An invalid knob value warns on stderr and the default
  stands. Tests: tests/test_output_clip_x92v7.py (O1 oversized capture, O2
  marker round-trip, O3 config override, I1 budget refusal, R1 redaction
  upstream of the clip).

- fix(wf): exhaustive fail-closed resolution (WF-GRAFT-4, est-f1w4u). A
  settled router no longer closes the run done: a fork (done/partial, >=2
  direct consumers) whose EVERY direct consumer sits terminal-skipped on an
  UNTAKEN edge (when-false, prune cascade, gate skip) commits the run FAILED
  naming the fork (`run.blocked error_class=dead_end` + WORKFLOW_FAILED),
  never a silent idle; a consumer skipped via the on_fail catch is a TAKEN
  edge (author-tolerated) and never counts. A persisted run-dir `abort.json`
  {node, source, reason, at} (atomic, first flag wins, survives a runner
  restart) forces the failed verdict and outranks every done branch: sources
  are the new `on_fail:"abort"` keyword (handled before the fallback-agent
  lookup; the failed status STANDS — never converted to skipped) and a
  zero-item fan-out with no `on_fail:"<agent-id>"` else-arm (flag set
  alongside `fanout_empty`, even under `on_fail:"skip"`). The flag is checked
  first at every quiescent boundary — before the on_fail-catch opportunity
  and before finalize-done — and a flagged run spawns nothing new (in-flight
  waves drain, never killed). Tests: tests/test_fail_closed_f1w4u.py.
- feat(telemetry): CLI-spawned children now report their own per-node counters.
  The runner pins `HERMES_WF_TELEMETRY` (the join key: the session-key prefix)
  into every agent spawn; inside a child carrying that pin and `HERMES_WF_RUN_DIR`,
  the plugin registers `post_api_request` + `post_tool_call` and rewrites one
  small JSON sidecar atomically per event (`<run>/telemetry/<key>.json`:
  api_calls, tool_calls, input/output/total tokens). The runner folds and
  consumes the sidecar at the settle seam (`_stamp_served`), the fact rides the
  committed node record (solo and per fan-out item) and surfaces through
  `node_facts`; absent, corrupt, or un-writable telemetry never blocks a settle
  and reads absent, never a zero. Processes without the pins (gateway, door,
  interactive) register nothing and pay nothing. Closes the documented P3 blind
  spot (CLI children never fire `subagent_stop`). Tests:
  tests/test_node_telemetry_sidecar_wqml6.py (gate, atomic write, corrupt and
  missing sidecars, settle join, read model, end-to-end via the fake child).

- feat(runner,door): WF-GRAFT-1 — wake-noise control: honor the Hermes `[SILENT]`
  verdict, and a `wake_tier` ladder over every node (est-1f7cn, PR #533; adapted from
  itechmeat/hermes-workflows `notifications.py:29-45`, `engine.py:934-936`,
  `schema/nodes.ts:100-112`, audit est-ll0nn rank 1). The failure prevented: a
  scheduled graph whose lap finds NOTHING still cost the owner a full agent turn,
  because the run-result wake always pushes and the only typed suppression in the
  grammar was `fanout.stragglers` — the honest way to be quiet was to delete the
  watcher. Now a `run.done` whose DECLARED verdict (the graph's top-level `result:`
  node, read from the run's committed `graph.json`, efp-valid via `node_rec`) carries
  `[SILENT]` POSTs nothing and records exactly ONE probe row
  (`suppressed:"silent_marker"`, `delivered:false`) that no re-drive re-writes and
  nothing retries; and `wake_tier` (`full`|`quiet`|`silent`; graph top level as the
  default, per-node on agent/gate, door-validated by value with the set named) quiets
  the notices whose SUBJECT is that node — `quiet` its fan-out straggler observation,
  `silent` also its own gate hold, which the author then owns polling. The floor is
  law, not a default: no tier governs `run.done`/`run.failed`/`run.partial`, a
  malformed tier reads as `full` (over-wake, never swallow), the operator outbound
  mirror never consults either reason, and a marker in ANY other node's output
  changes nothing — binding `[SILENT]` to the declared verdict is what keeps a lane's
  prose from speaking for the run. Suppressed notices print
  `WORKFLOW_WAKE_SUPPRESSED` and stay legible in `wake.jsonl`: a suppression, not a
  hole. Pin: tests/test_wake_silent_tiers_1f7cn.py (33 checks, incl. an in-test
  mutation proof and an external probe severing the `notify()` seam: 8 FAILs / rc=1).
  A graph carrying neither key wakes byte-identically.

- feat(wake): wake-burst coalescer with a trailing re-check on the
  fanout.stragglers wake class (est-zmizd, ported peer shape). A burst inside one 2 s window
  advances exactly twice: the leading wake plus one trailing re-check that
  names the LAST suppressed key, never once (the audited peer flaw DROPS the
  suppressed tail) and never N. A suppressed wake records a pending re-check
  in `wake-debounce/<event>.json` under the run dir (cross-process, durable);
  the runner drains due re-checks at the wave boundary and finalize() force-
  flushes every pending tail before the terminal wake, so the final event of
  any burst always lands. The re-check re-enters notify(): a delivered
  instance costs zero POSTs via ledger dedupe. Fail-open law adopted: any
  marker-store error fires the wake: a double wake is harmless, a lost
  transition is not. Terminal and gate wakes are outside the coalescer.
  Tests: tests/test_wake_debounce_trailing_zmizd.py (29 checks: burst
  collapse, trailing-key, quiet path, fail-open, end-to-end POST count).

- feat(retry): the transient ladder's backoff window and attempt count persist
  per node (est-9ceqc, grafted from the converged atbrace:hw-r0a mechanism).
  SHIPPED SCOPE (corrected by est-9qhpf — the merged PR#539 squash subject and
  body describe a DEFERRED design whose machinery — `retry_state.json`, a
  `retry_policy` run arg, `wave_boundary_defers`, `_retry_drain` — exists
  nowhere in this codebase and never shipped): the runner writes
  `{deadline, attempts, log}` to `retry-window.json` in the run dir before
  each backoff sleep and clears the key once the node settles anything but
  the transient death; a runner killed mid-backoff resumes IN THE NODE'S OWN
  THREAD by waiting the deadline out (polled, stop-aware — never serializing
  a sibling) before its first spawn for that node, and the in-boot ladder
  seeds its attempt counter from the persisted count. The default transient
  schedule is exponential (base 2 s, ceiling 30 s); an explicit two-element
  `retry_backoff: [a, b]` keeps the fixed schedule. The seed alone did NOT
  gate the first spawn of a re-drive against a spent cap — that bound is the
  fix below, not this feature.
  Tests: tests/test_persisted_retry_window_9ceqc.py. Law: full text in
  references/transient-retry-window.md (AGENTS.md carries the one-line
  hint-surface form; the 32k hint cap forced the fold).

- fix(retry): the persisted lifetime attempts gate EVERY spawn, including the
  first spawn of a re-drive (est-9qhpf, B1 of the PR#539 deep re-review at
  head 3e5c40f2). The window seed only ever bounded the IN-BOOT ladder: a
  runner SIGKILLed while the lifetime-Nth spawn (the grant that spent the
  cap) was in flight resumed past the deadline and spawned N+1 against the
  bound, and that settled death committed the mislabeled error_class=transport
  attempts=1 attempts_log=[] — the est-ja41 record-vs-ledger agreement broken
  across the restart seam. Now `_honor_retry_window` consults the node's
  transient cap at the same read: a first spawn for a key with persisted
  attempts >= cap NEVER spawns (once per boot per key, so a single fresh boot
  still runs the full 1 + cap ladder and ADOPT-NOT-RESPAWN still attaches to
  live work), and the boot commits transport_exhausted with the SEEDED
  lifetime count and the persisted ledger — the pre-sleep save now carries
  the attempts_log entries (`log`) alongside `{deadline, attempts}`. A legacy
  window without the ledger still refuses at the count and commits the true
  class and count. New test: tests/test_lifetime_bound_redrive_9qhpf.py
  (SIGKILL exactly at the kill-during-third-spawn seam — the shipped
  SIGKILL test pinned only mid-first-sleep — plus refusal-record and
  persistence units; RED at 31dbf6a as TOTAL_SPAWNS=4 / transport@1 / log
  empty, GREEN after).

- fix(watchdog): the fanout.stragglers disc formats a missing launch stamp as
  the `'q'` literal, never through `:.3f` (est-waf8y, est-c0jo1 passport D1).
  An open item queued behind a saturated fan-out cap has no launch stamp; the
  disc line formatted the string default with a float spec — `ValueError`
  inside the straggler watchdog on every poll after the verdict, so the wake
  NEVER fired for a mixed cohort (>=1 launched straggler + >=1 queued-behind
  open item) while the ledger filled with fake `item.commit.error` rows. Only
  stamped items are formatted now (the same launched rule as
  `straggler_verdict`: `get() is not None`); the latch law is untouched —
  same cohort state -> same disc, a launch-stamp overwrite (retry, or a
  queued item finally launching) flips it -> re-arm.
  tests/test_fanout_stragglers_nxr.py gains case C (saturated lane cap via
  `item_concurrency=2`; the first wake's payload must name the mixed cohort)
  and pins its launch-all precondition against the GLOBAL seat semaphore via
  the door's per-run `max_seats:0` opt-out — the passport's run1 EXACTLY-ONE
  flake was seat contention splitting the wave and the latch re-arming
  honestly on the second launch wave (est-waf8y D2); the run2 boundary flake
  was already superseded by the >= floor_s assertion of #469.

- test(fixtures): shared fake-runner helper (tests/fake_runner.py) for door-scan fixtures — the argv guard tail, absolute-path rule, and live seat child now live once; test_wfpid_owner_8/test_daemonize_8 refactored onto it; helper ships in the pack list.
- docs(agents): AGENTS.md folded under core's 32,000-char subdirectory-hint cap — the §3c template catalog, the §3b 1.0.1 settings variant, and the §5 runtime map are relocated to references/example-tour.md (deduplicated, one copy per paragraph, per-fold headings); tests/test_docs_hint_cap_73c.py pins the cap, fold pointers, fence parity, and fold-not-clone (the over-cap file silently dropped §3e/§4 on every mid-run hint load).
- feat(ci): P1 observe instruments for the estate-ci contract (NEXTGEN-CI
  (b)/(c)/(d)/(e) P1; spec ledger estate run 20990101-000102-fixture). OBSERVE mode
  only — zero behavior change on the merge path. Adds: `tests/budget.json`
  at the interim (b) hw numbers (330 / 44 / 3650, basis field says recut at
  observe week); `scripts/timing_observe.py`, a manifest generator that
  parses THIS workflow's own `gh run view --log` (per-case `NAME: rc`
  completion deltas per lane) and writes `tests/timing.json` with EXACTLY
  {case, wall_s, timeout_s} — the generator may only decrease weights, a
  raise requires `--cite-run` (S3 addendum); first run at green main run
  39696694242: 344/344 cases parsed (merged-TOTAL validated), sum wall
  1876.7 s -> 13 lanes at lane_cap 150, committed. `scripts/registry_observe.py`
  + `tests/registry.json`: burn-token-keyed census (path or header token,
  grep law in the script), rows {case, tier:1, burn, order_group, after};
  bootstrap guard-last `after:["ALL_OTHERS_IN_LANE"]` on
  test_suite_runs_root_762 + test_fakeb1_gitpin_954r (S1).
  `scripts/md_inputs_observe.py` + `tests/md_inputs.txt`: .md inputs
  referenced by test sources (admission deny-consumer, S4b).
  `.github/workflows/estate-ci-observe.yml` + `scripts/ci_preflight_observe.py`:
  `# ci-contract: estate-ci@v1` pin line and an OBSERVE preflight job that
  fetches the contract's own preflight script at the pinned tag and runs it
  verbatim against this checkout — never required, never reds, writes no
  status; the honest P1 observation is `PREFLIGHT FAIL
  ci.yml:DUPLICATE-EMITTER` until the P2 cutover renames the legacy `gates`
  job (one-emitter law). Ledger attempt fields: `scripts/suite.py` stamps
  `run_attempt` additively into done.json when the runner exports
  GITHUB_RUN_ATTEMPT (marker shape unchanged otherwise; --merge untouched —
  test_shard_merge_speed's exact-key assert widened to the additive law;
  pack.py SOURCE_ONLY_SCRIPTS declares the four new estate-CI scripts).
  `contract-call` carries job-level `permissions` mirroring the contract's
  declared block (contents read; actions/pull-requests/statuses write) —
  GitHub startup-fails an under-permissioned reusable-call job, and
  `if: false` guarantees the grant rides a job that never runs.
- fix(runner): the `on_skip:"pass"` done-commit on agent nodes now rides the
  `_effect_gate` boundary (#56 law, est-0lxnh). The skip site committed
  `done` with `{agent:"skipped"}` UNGATED, so an agent declaring `effects`
  with a false `when` booked a zero-receipt done and the ledger ended
  `run.done` over a postcondition that was never written — the fifth bypass
  of the receipt law, PRE-EXISTING on main, found by adversarial probe P2
  (replayed live at ac5c11ad: rc=0, status=done, `effect_receipts` absent).
  The commit now runs through the same `_effect_gate` as the echo boundary:
  unproven rows DEMOTE it to typed `failed` (`error_class:"effect_receipt"`,
  `error: effect_receipt_unproven: ...`, measured rows ride the record,
  never retried) and the run never reaches `run.done` over them. Honest
  degradation holds: a node declaring no `effects` passes through untouched —
  every existing `on_skip:"pass"` graph is byte-identical. Not folded into
  #517 (the probe read it; the defect pre-dates it). New test:
  tests/test_skip_pass_effects_0lxnh.py (red at base, green after).
- feat(door): #509 — door UX on unknown-key refusals. Every `graph_invalid`
  refusal banner now names the door's own version (`[door X.Y.Z]`, plus the
  machine field `door_version`), a refused top-level key that belongs to a
  KNOWN GRAMMAR LAYER is named with its floor (e.g. `params` requires plugin
  >=1.4.0, this door 1.3.9 → see the requires_plugin handshake), when the
  plugin.yaml on disk and the loaded code diverge the banner carries an
  explicit RELOAD BOUNDARY note (the wave-9 shelf audit's three round-trips
  were spent rediscovering exactly that split), and a near-miss key gets
  difflib's nearest accepted key(s) as a possible typo. The legacy refusal
  prefix stays byte-identical; hints append. New release law (AGENTS 4d): a
  new top-level graph key must add its row to `GRAPH_KEY_MIN_VERSION`, and a
  release must re-pin `CODE_VERSION` beside plugin.yaml — both enforced by
  tests/test_door_ux_509.py. No semantics change: refusals refuse exactly as
  before, only the text and an extra field are richer.
- feat(runner): run.failed/run.done wake payloads carry run-dir/log pointers
  (#501). The wake text for those two events additionally rides `run_dir="<path>"`
  and, on run.failed, `failed_node_logs=["<log_path>", ...]` — the efp-valid
  committed failed-node records' recorded `log_path` fields, resolved at the
  notify point under the same validity law the wake identity already uses
  (`node_rec`; graph falls back to the run's own `graph.json`). A pointer that
  cannot be resolved is ABSENT, never fabricated: pre-spawn refusals carry no
  log, a stale record is not a fact, and an unreadable graph omits the field
  whole. The fixed template bodies stay verbatim — the pointers ride as inert,
  runner-computed, JSON-quoted, redacted protocol fields beside `run_id`/`event`,
  so authority law (no caller-authored owner text) is untouched and
  delivery/identity/dedupe behavior is unchanged (the discriminant never reads
  them). Other events' text is byte-identical.
- chore(ci): the `gates` check is now a fan-in over 8 matrix lanes instead of
  one 30-minute serial job. Measured wall census over the last full passes:
  serial suite 28.7-32.0 min (97% of CI time; median case 1.1 s, top-25 cases
  54% of the wall). `suite.py --shard I/8` slices the SAME sorted case list by
  position — serial-within-lane is untouched — and `suite.py --merge` fuses the
  lane ledgers back into the identical `exits.json`/`admission.json` contract,
  refusing any lane that is missing, interrupted (new `done.json` completion
  marker), empty, or overlapping: #112's zero-discovery law extended from the
  suite to its lanes. `concurrency.cancel-in-progress` joins the workflow, so a
  re-push replaces the stale pass instead of queueing a second one. Expected
  PR wall: ~7-9 min from ~31 at unchanged coverage.
- feat(retry): author-tunable retry. A node (or graph `defaults`) may now carry
  `retry: {transient: N, bounded: K}` — integer caps 0..8 on the two auto-retry
  ladders (defaults 2/1 = the previous hardcoded law; 0 disables that ladder
  for the node). Every pass re-enters the existing guards whole (class, tool
  progress, stop, per-run budget draw, #61 quarantine, #102). Alongside it the
  door finally wires the knobs the runner has always read from run.json meta:
  the run verb accepts `retry_backoff [a, b]` and `retry_budget N` and bakes
  them (absent args => run.json byte-identical). Motivation (estate ledger):
  council seats dying once on transport failed whole fan-outs where one bounded
  re-drive would have healed the seat.
- feat(door): optional `concurrency` / `item_concurrency` launch-time args on
  the `run` verb (#498). A caller that must not edit the graph (`from=` library
  launch, re-run under a different seat budget) could not set run width at all:
  the keys were graph-only, a run arg of that name was silently dropped, and a
  co-declared graph key won without a word. The door now injects the args into
  the graph channel before validation — same shape law, owner clamp and
  submit-time bake as graph keys, same fingerprint exemption — and refuses arg+
  graph co-declaration at submit naming the key (one channel per key). Absent
  args leave `run.json` byte-identical (no-cap stability law).
- docs(skill): SKILL.md now states the shelf-save semantics the code already
  implements: `save(run_id)` shelves the run's door-baked `graph.json`
  (defaults and shape budgets concrete, provenance `source: null` unless
  passed), so its `source_digest` — sha256 over the canonical `nodes`, budgets
  included — never equals the author file's digest; a `graph`/`graph_path`
  save shelves author bytes and the digests match, and a composite run refuses
  `save(run_id)`. Also names where the graph-bound runner verdict lives:
  `graph_fingerprint` rides `runner_exit.json`, not `run.json`. Pinned by
  `tests/test_skill_shelf_save_4ut.py`.

- fix(engine): the status payload now carries the completeness truth as a
  derived field. `completed` (bool) rides every `status` read, derived in the
  same fold as `status` and `failed_nodes` — true only for a terminal
  done-verdict with zero failed nodes — so a green-looking ledger line can
  never hide a failed or unfinished node: the
  `completed:true`-with-failed-triage shape measured on the estate ledger
  reads false through the read model. `status` itself is untouched (the
  sys-1603 leaf-fail law keeps its meaning: done = no work left, not
  finished-green), the on-disk `runner_exit.json` key set is unchanged, and
  no second stored copy of the fact can drift from its law.

- fix(contract): between-turns wake is the delivery DEFAULT; the wait loop was
  demoted to what it always mechanically was — optional blocking observation and
  the revive verb. Operator-facing truth audit (host ledger, ~40 runs): the
  owner-session wake self-post lands (verified injected as a user turn in the
  owner session dump), yet SKILL.md ordered agents to sit in the `wait` loop
  ("ending your turn right after run is how runs stall") and every door hint
  called wake "optional" — so agents blocked the originating session while
  delegate_task's children re-entered. Changes: `run` hint states the wake
  contract and says END YOUR TURN; `release`/`amend` hints stop pointing at
  blocking first; the action schema marks `wait` OPTIONAL; derived `next` rows
  for a live run carry a `wake` note when (and only when) run.json stamps an
  owner.session_id; SKILL.md Smallest-working-graph, next-law and delivery
  bullets rewritten async-first (fail-open honesty kept: `wake.jsonl` ledger,
  status-on-resume after a host restart). Follow-up issue: wake retry + silent
  `interrupted` class.

- feat(bead_close): per-item `{FIELD}` interpolation on fan-out nodes (#485,
  estate excavation E-9/E-11). A fan-out bead-worker lane — one item = one
  estate bead — can now declare `bead_close.id` (and `.actor`) as ITEM
  TEMPLATES: bare `{FIELD}` tokens (the exact law fan-out goals pay; `{item}`
  and `{index}` resolve too) render per item at the commit edge and EVERY
  committing item is read back from the store at its own rendered id. The
  measured row rides each item's record inside `all_results` as
  `bead_close_receipt`; the full indexed enumeration rides the node record
  under the plural `bead_close_receipts`. The `close-pending` honest escape
  is per item; unrenderable templates (empty / whitespace / surviving braces)
  fail that item typed and are never probed. The door refuses the tokens on
  any non-fan-out node, and a token-free declaration keeps the node-scoped
  single-probe shape byte-identical. Tests: `tests/test_bead_close_fanout_485.py`.

- feat(door): `maxItems` joins the admitted schema subset as `minItems`' mirror
  and `enum` widens onto `boolean`/`integer` (#472, est-v2fr6). Fan-out rosters
  (arena candidates 2-6, swarm items 2-8) and bug-fix gate-keys
  (`reproduced: enum[true,false]`) can now self-enforce instead of degrading to
  prose. `wf.validate()` enforces the cap (`"{path}: expected at most N
  item(s)"`) and typed membership — bool never satisfies an integer enum, an
  integral float may hit its integer rung; an unsatisfiable `minItems >
  maxItems` pair is refused at the door; the unsupported-keyword refusal names
  the supported set AND the `description`-prose fallback for still-unenforceable
  constraints (integer bounds, patterns). Tests:
  `tests/test_schema_max_472.py` (+ re-pinned #96/#107 canaries).

- docs(v1.4.0): revitalization pass — README drift fixes (`/wf <name>` returns
  a run instruction, `/wf gates` behind `admission_gates`, `library name:` /
  `amend patch` forms documented), four spec-backed showcase diagrams under
  `docs/pr-diagrams/` with `docs/showcase.md` glosses; removed
  `docs/event-driven-wake.md` (unreferenced pattern essay; history in git).
  (est-7m6wv)
- feat(spawn): marker-gated creation-override flag strip (est-yq2xq). On seats
  whose gateway freezes the session route at create, `--continue <skey>
  --create-if-missing` + any creation override is refused (child dies rc=2,
  whole waves die). The runner now strips the frozen-route flag pairs
  (`--max-turns`, `--run-budget`, `--reasoning`, `-t`, `-m`, `--provider`)
  when `WF_OMIT_POLICY_FLAGS=1` or the marker
  `<hermes_home>/workflows/omit-policy-flags.on` exists — children ride seat
  defaults and per-node pinning is unavailable while on; delete the marker /
  unset the env to return byte-identical stock argv. This replaces the
  estate-side monkey-patch that every plugin update wiped. Contract in
  `references/operations.md`.
- `tests/test_mechanic_admission_gate_104.py`: the issue-#104 admission gate as
  an executable check — L1 drives a mechanic-shaped probe graph through the
  real runner with the recording fake door and asserts deny-default
  auto-release on `hold_timeout`, arm self-no-op, and audit-shape gate skips
  with zero arm spawns; L2 pins the blind-holdout ledger (run.json.status
  blinded, sealed-key digests, battery counts as measured ints); L3 becomes
  binding on any vendoring PR via `WF_MECHANIC_CANDIDATE` (engine validation
  in admission mode, deny-named defaults, single-gate arm dependencies).
  Battle cards in `references/mechanic-battle-cards.md`; ledger in
  a recorded admission ledger (est-t3m6).

- `scripts/wofify.py`: the WOFification authoring-time seam — `inventory`
  (path-shape census of a way-of-working repo), `scaffold` (never-clobber pack
  skeleton), `validate` (pack graphs compiled and measured by the door's own
  validator; card sidecars skipped; zero graphs is never green), `shelf`
  (adoption script with sha256 drift refusal). Not a door action, like the
  vaporized `wf_dialect.py` it mirrors; contract in `references/wofification.md`
  (est-h0huv).

## [1.4.0] - 2026-10-19

- docs(v1.4.0): revitalization pass — README drift fixes (`/wf <name>` returns
  a run instruction, `/wf gates` behind `admission_gates`, `library name:` /
  `amend patch` forms documented), four spec-backed showcase diagrams under
  `docs/pr-diagrams/` with `docs/showcase.md` glosses; removed
  `docs/event-driven-wake.md` (unreferenced pattern essay; history in git).
  (est-7m6wv)
- feat(spawn): marker-gated creation-override flag strip (est-yq2xq). On seats
  whose gateway freezes the session route at create, `--continue <skey>
  --create-if-missing` + any creation override is refused (child dies rc=2,
  whole waves die). The runner now strips the frozen-route flag pairs
  (`--max-turns`, `--run-budget`, `--reasoning`, `-t`, `-m`, `--provider`)
  when `WF_OMIT_POLICY_FLAGS=1` or the marker
  `<hermes_home>/workflows/omit-policy-flags.on` exists — children ride seat
  defaults and per-node pinning is unavailable while on; delete the marker /
  unset the env to return byte-identical stock argv. This replaces the
  estate-side monkey-patch that every plugin update wiped. Contract in
  `references/operations.md`.
- `tests/test_mechanic_admission_gate_104.py`: the issue-#104 admission gate as
  an executable check — L1 drives a mechanic-shaped probe graph through the
  real runner with the recording fake door and asserts deny-default
  auto-release on `hold_timeout`, arm self-no-op, and audit-shape gate skips
  with zero arm spawns; L2 pins the blind-holdout ledger (run.json.status
  blinded, sealed-key digests, battery counts as measured ints); L3 becomes
  binding on any vendoring PR via `WF_MECHANIC_CANDIDATE` (engine validation
  in admission mode, deny-named defaults, single-gate arm dependencies).
  Battle cards in `references/mechanic-battle-cards.md`; ledger in
  a recorded admission ledger (est-t3m6).

- `scripts/wofify.py`: the WOFification authoring-time seam — `inventory`
  (path-shape census of a way-of-working repo), `scaffold` (never-clobber pack
  skeleton), `validate` (pack graphs compiled and measured by the door's own
  validator; card sidecars skipped; zero graphs is never green), `shelf`
  (adoption script with sha256 drift refusal). Not a door action, like the
  vaporized `wf_dialect.py` it mirrors; contract in `references/wofification.md`
  (est-h0huv).


## 1.3.9 — 2026-10-17

Patch release: 43 merged PRs since v1.3.8 — runner hardening (zombie-reap
settle, attempt history, launcher pins, workdir grant), seat admission
(FIFO queue, pool-recorded cap), wake catch-all, node-targeted kill, token
run-budget cap, the session workflow tray and the public starter library.

### Merged PRs (all via the maintainer account)

- fix(door): no placeholder mints a phantom run_context; s12 warn rows on validate; library show (est-kg3y) (#421)
- test(ratelimit): spawn-proportional W1 wall bound + per-pid fixture (est-qp8dj) (#420)
- fix(process-tree): report unreadable quiescence as unknown (est-cbbc) (#384)
- docs: harden amend, read-model and lane rules from estate operation history (#426)
- fix(post-exit): write launching receipt before first launch attempt (est-fdulo b) (#434)
- feat(gates): zero-turn gate answers on the admission lane (+dispatch witness observer) (#429)
- feat(library): continuous discovery-time structural admission (est-2ek.1.828) (#415)
- fix(wf): harvested max_turns partial reaches the bounded layer-2 re-drive; per-node harvest_policy clamp (est-ggqs, #256 claim 1) (#422)
- feat(library): curated public library/general/ starter set + door packaged fallback (#51) (#423)
- feat(validate): warn on below-shape turn budgets and document lane exits (#256) (#381)
- feat(door): s12 advisory nudge for single-char/vowel-only node ids (est-6ihr6) (#405)
- feat(seats): FIFO queue admission + validated operator cap knobs (est-2ek.1.856/857) (#324)
- fix(#44): child-probe tri-state runner.lock liveness + safe heal of the wedged runner.lock (N30 re-port; supersedes #271) (#439)
- feat(runner): declared bead_close read-back gate at the commit edge (est-13z1) (#360)
- feat(cards): hook-led card ledger replaces the per-turn runs-root scan (lane 2, est-w86l0) (#440)
- fix(scrub): re-anchor stale est-13z1/est-q2nwx guards by feature token (main red at ee5018d) (#442)
- feat(orphan-held): session-lifecycle observers name runs whose owner died at a gate (lane 4, est-w86l0) (#441)
- fix: distinguish external signal death from quorum cancellation (#380)
- feat(hooks): p1 / outbound (config-gated, default-off) (#432)
- test(833): seat_wait pass-through assertion is wall-clock-tick immune (est-b9dtf) (#444)
- fix(toolsets): refuse declared-empty selection at graph load; warned fail-closed at the seam (#427) (#446)
- feat(seats): pool-recorded cap arbitrates admission; two-runner combined cap (est-mg5o2) (#425)
- feat(desktop): session workflow tray above the composer (#233)
- fix(door): explicit-provider seat alias pings the alias target id (est-55z04) (#437)
- fix(read-model): supersede stale fan-out spawn facts after aggregate done (est-zvc7u) (#376)
- feat(validator): admit agent when/on_skip through the bounded grammar (#132 slice 2) (#383)
- perf(fingerprint): memoize the efp DAG walk — one def_hash per node, not per path (#433)
- fix(runner): timed-out attempt's corpus+log survive verbatim into next attempt (est-hls8y) (#436)
- feat(workflow): node-targeted lane kill — action=kill (est-cl7t) (#438)
- fix(runner): run_child grants the child workdir on HERMES_WRITE_SAFE_ROOT_EXTRA, a channel core cannot replace (est-2mhl) (#445)
- feat(wake): class-coverage registry + catch-all waker (est-jbcrw) (#449)
- fix(seats): seat cap authoritative at spawn — stale inherited WORKFLOW_MAX_SEATS loses to the fresh .env read (est-mg5o2) (#451)
- fix(read-model): live runner's foreign-pid-namespace child reads running, not pending (est-2ek.1.818) (#297)
- feat(pin-delta): fail-closed host-effects gate for the vendor/catalog re-pin lane (est-zee7e) (#329)
- fix(runner): park's attempts history survives the transport ladder (est-ja41) (#353)
- fix(pack): the release ZIP runs the tests it ships — ship fake-b1, git-free fallback for the 954r pin (est-1nkx) (#358)
- fix(policy): forbid equivalent Anthropic route spellings (est-e0yqy) (#375)
- scripts: horde_gen.py — wave-generator successor, W19 defect fixes 2-5 (est-a5obt) (#414)
- fix(runner): zombie/empty-tree counts as reaped before the #61 fail-close; drained-during-check never dead-letters (#448) (#450)
- fix(runner): recover missing installation launcher pins (#379)
- fix(amend): name every RUNNING node an amend resets (#366) (#390)
- feat(drift): offline checkout probe (#125 item 3, est-b994) (#382)
- feat(run-budget): tokens-only pre-dispatch cap + graceful budget_exhausted partial (est-3acn) (#435)

### Notes

- **Wake-router class coverage + catch-all (est-jbcrw, dead-landing census
  verdict 4):** `notify()` can no longer return silently for an event outside
  `_WAKE_TEMPLATES`. A closed registry `_WAKE_EVENTS` names every event a call
  site may pass; an unmapped class wakes on a fixed runner-authored catch-all
  body (AUTHORITY LAW r5 unchanged — the text table is still the only author,
  the key rides only as the Idempotency-Key), the probe row is typed
  `catchall`, and the runner prints `WORKFLOW_WAKE_UNMAPPED_EVENT` on stdout so
  a class gap is loud in the field. The old fail-silent rule let scripted wakes
  for unmapped classes rot (5 dead rows attributed in the census). Pinned by
  `tests/test_wake_catchall_jbcrw.py`.

- **Zombie-reap settle at the #61 gate (#448):** a spawn caught mid-reap no
  longer reads as a live descendant. The commit-edge quiesce honors its own
  dead-or-empty contract (`proof == ""` returns the record untouched — a
  banked-complete node commits through harvest-on-death instead of dead-lettering
  under a manufactured `left_live_descendants`; the nightly #427 lane lost a
  complete answer to exactly this race, where the guard quoted the live tree as
  `[]`). Every stuck verdict now rides a bounded settle (2 re-checks x 0.5 s,
  waitpid first): a /proc row that vanishes with an ESRCH re-ask, or an empty
  `ps` row, is reaped-class death; fail-closed stands only for pids still
  non-zombie live after the settle, and the g255 unknown-state law is untouched.
- **Operator scar-laws port (docs-only):** fifteen generalizable lessons from a
  retiring usage skill fold into the docs they belong to, one hardened line
  each — twelve authoring and recovery laws in `references/operator-playbook.md`
  (machine-gate probe polarity, error-but-launched dedupe, amend re-queue
  fingerprint law, cold-start re-runs, index-not-proof premises, no
  maker-authored green, seat-wait disposition, census-never-quorum, closed
  verdict enums, decorative-gate ban, control-plane credential containment,
  parser-first recount diagnosis), two run-lifecycle laws in
  `references/operations.md` (frozen launch meta, ephemeral run dirs), and the
  launch-agnostic reusable-graph law in `references/grammar.md`. No engine
  change.

Desktop:
- feat(desktop): est-z717 — the live-run TRAY is an opt-in surface: it
  renders ONLY when `plugins.entries.hermes-workflows.settings.tray` is
  literal `true` (GET /settings, `wfcommon.owner_setting` — fail-closed
  default OFF while the native tray SDK area hermes-agent#133724 is
  unlanded; when it lands, default-on rides that mount). The PillRail stays
  the always-on surface, untouched by the gate. Door side: `_owner_stamp()`
  honors the estate-shape law — an estate/dispatcher launcher sets
  `WF_OWNER_SESSION=''` to stamp a NULL owner (pane-only, blank-owner honest
  absent — a lane never impersonates the dispatcher's chat); a non-empty
  override stamps that session with ui/platform null; unset keeps interactive
  chats byte-identical. Zero-directive capture pinned end-to-end: a door
  run-create under `HERMES_SESSION_ID` joins that chat's rail with NO
  `::workflow` output. Tests: `tests/test_settings_route_z717.py`,
  `tests/test_owner_session_override_z717.py`,
  `tests/test_z717_zero_directive_capture.mjs`, gate pins in
  `test_run_tray`/`test_session_tray`.

- feat(desktop): session workflow tray above the composer (#230) — the
  running-only accumulator stacks beside the pill rail on the
  feature-detected composer mount (tray ?? underside ?? top). Collapsed
  default is ONE slim row `[chevron] N running workflows` (pictured density,
  inline styles over the CSS-var tone table, in-memory `$trayOpen` atom);
  expand-in-place renders one THICK row per live run (name, status dot,
  nodes done/total + mini progress bar, current node, gate-question snippet
  while held, wall-clock elapsed); a row click accordion-opens the SHARED
  MiniGraph for THAT run and `open ↗` escalates to the pane. Terminal runs
  leave the tray at once — no ack ledger, no 60 s recap. The pill rail stays
  mounted with `suppressGates` (exactly ONE GateActions per held run). When
  neither focused-chat atom answers, the tray derives its sid from the first
  live run's own owner stamp (honest absence preserved). Mirror
  `desktop/src/components/runtray.mjs` grew real bodies; the parity test is
  the leash. Spec: `tests/test_session_tray.mjs` (red-on-base, green-on-head).

## 1.3.8 — 2026-10-14

Patch release for P01/P02 (#418), preserving the v1.3.7 runner, patch/diff,
card-hook safety and retired baseline/navigation behavior.

- **Factual workflow guidance:** launch, wait and completion messages describe
  observed state without granting new authority. Cards and curation are optional;
  waiting can resume interrupted work. Static validation remains distinct from
  route-probing launch dry runs.
- **Read-only execution clocks:** a shared snapshot and bounded ledger index
  project observed timing into status and dashboard responses using existing
  spawn/item records. Missing evidence and dynamic totals stay explicitly unknown.
- **Best-effort boundary:** equal-timestamp PID reuse is not complete attempt
  provenance. No new scheduling, cancellation, authorization or persisted producer
  contract is introduced.
- Regression coverage includes malformed/missing evidence, stale identity,
  fractional timestamps, retries and fan-out joins. S01 is not included.

## 1.3.7 — 2026-10-14

Patch line, sixteen merged PRs since v1.3.6 — the runner's deepest hardening
wave yet (zombie hygiene, typed silent-death receipts, fail-safe wall events),
a door amend/diff surface, effect-gated publication, and two audit-mandated
regimes retired. Every `git log v1.3.6..HEAD` row re-derives from the merge
commits; authorship of record is listed under **Attribution** below.

**Runner and engine**

- Continuous zombie hygiene for the subreaper pool (#283, @atbrace)
- External jobs are registered and silent deaths reap typed receipts (#394)
- Once-only graph `on_exit` postmortem (#129 → #391)
- `resume_hint`: dead-attempt artifact inventory on every re-run path (#130 → #284)
- Read model: fail-safe wall events and one snapshot per poll (#385)
- Null-quorum fan-out death now names the real cause (#410)
- Publication nodes gate `run.done` on external-effect receipts (#56 → #403)

**Door and graph**

- Patch surface for amend plus `action=diff` confirm surface (est-2del → #412)
- PR-owned source deletions permitted without graph rewrites (est-i24i → #378)
- Regen normalizes `.graphify_root` to contract `'.'` (est-0an45 → #409)

**Hardening and tests**

- Card-hook abandon-safety and cheap `register()` for the upstream v0.21.5
  plugin contract (#304)
- Behavioral error-class coverage and dead-fixture cleanup (est-pbwn → #377)

**Retirements (audit)**

- The mandatory all-green `ci-baseline` registry is retired (audit M01 → #351);
  admission now compares against exits measured on the merge-base
- The committed code-navigation regime is retired (audit M02 → #319, @atbrace)

Routine graph refreshes ride along (#408, #404).

Attribution — all sixteen merges are `Author: agent` trailers on the squash
commits; the GitHub actor of record for every one is the org owner account,
with @atbrace co-authoring the two peer-estate PRs (#283, #319).

- #283 — @atbrace.
- #319 — @atbrace.

## 1.3.6 — 2026-10-11

Patch line, four merged PRs since v1.3.5 — #396 (the ponytail truth pass over
the docs and the comments), #399 (the child-prompt line the upstream catalog
review asked for), #354 (the stale-graph spawn guard), #395 (the compliance
standard's C8 teeth). The docs are the contract agents code against, and
every rotted pointer is an agent lap burned on a wrong map:

- **Node-type count corrected** — README and `references/grammar.md` said three
  (`agent|gate|echo`); `join` is the shipped fourth since the 1.3.0 wave (#396).
- **`reasoning` runtime-subset law updated to est-flah** — a relay's own enum-400
  list triggers ONE logged clamp to the nearest supported level (never escalates)
  and a re-drive; `provider_400` stands only when nothing clamps (#396).
- **Grammar made complete** — `defaults` and the agent-field lists gain
  `fallback_models` and `tier`; the `when` literal set gains `None`; the door's
  run/amend description matches `DEFAULTS_KEYS` (#396).
- **Dead pointers swept** — five line cites into core re-pointed (runtime_provider,
  api_error_summary, main.py marker, GRAPH_MAX_BYTES, steer-var bake/reader sites),
  the GRAPH_REPORT census pointer aimed at its `## Summary` block, four rot-prone
  line cites replaced by symbol names, a dead doc anchor and a duplicated
  `{runs,total,counts}` removed (#396).
- **Child prompt carries no repackaging instruction** (#399, upstream catalog
  ask 2) — `WORK_DIR_NOTE` no longer tells `-q` children to write refused
  inline-interpreter payloads into script files; the refusal is core's
  (`approvals.single_query_mode`), now documented in SECURITY.md as the
  operator's choice. Guard test inverted to assert ABSENCE; golden re-captured,
  prompts differ ONLY by the deleted sentence.
- **A queued spawn never launches a stale definition** (#354, est-byft8) — a
  spawn that queued on the global agent seat and reaches the Popen instant
  AFTER an amend moved its effective fingerprint is refused typed
  `stale_graph`; the comparison is the replay-skip efp law itself (a
  timeout/max_turns-only amend never refuses), the refusal releases its seat
  ticket, and the wave boundary re-drives the node under the CURRENT
  definition — the replay-skip promise held across a queueing window.
- **pr-compliance v0.3 C8** (#395) — a PR carrying a diagram must now lead its
  body with a prose `## Problem` (or User story/Why/Context) section, RED
  without it; the exemplar carrier `docs/pr-diagrams/est-g43qp` draws the
  broken lane above the fixed lane so the picture alone reviews 90/90.
- **Comments that lied, told true** — `_typed_error_class` returns `cap_exhausted`
  (the docstring predated the rename); the rate-limit cap quadruples, it never
  "doubles-ish"; the settings-cache shape comment matches the stored tuple;
  `post_exit_hook` docstrings now say the runner stopped dispatching it at the
  est-xwvu9 strip — tests exercise it, the shipped build never does (#396).
- **Prompt honesty** — `WORK_DIR_NOTE` drops the single-query repackaging
  instruction that the engine never honored (catalog review 2, #399).

## 1.3.5 — 2026-10-11

Patch line, sixteen merged PRs since v1.3.3 (supersedes the untagged 1.3.4 prep
#364 — everything below ships in this single cut):

- **Heartbeat verdict per running node** — the read model now reports each live
  node's verdict, plus a one-line `run explain` (est-zsws) (#352).
- **CI diagram-check diff-scoped** — the check now fires only when a PR ADDS the
  carrier PNG, so body-only PRs stop burning red compliance cycles (#373).
- **Core-contract drift probe** — a test asserts plugin-registered hooks against
  core `VALID_HOOKS` (nightly drift probe) (#365).
- **Chore:** dropped the stale lowercase `.github/pull_request_template.md`
  shadowing the real template (#368).

- **Unconditional `plugin_version` stamp** — every new `run.json` reports the arming
  door's own truth (plugin.yaml via `wfcommon.plugin_version()`), not only runs that
  declared `requires_plugin`; old dirs without the key still load (derive-only, honest
  absence) (#356).
- **Agent nodes honor `when` + `on_skip`** — #132 slice 1: a node whose `when` predicate
  is false skips with its declared `on_skip` outcome instead of running (#355).
- **Declared effect receipts gate publication-node `run.done`** — a publication node
  cannot report done without its declared receipts (#346).
- **Opt-in graph-revision CAS** on door `amend`/`release`/`steer` — stale revisions
  refuse instead of clobbering (#344).
- **Security:** the `post_exit_hook` mechanism is stripped from the shipped build
  (upstream NousResearch/hermes-agent#133387 accepted ask) (#334).
- **`graph_regen` fix:** shared `\0`-separated `--name-status` parser for the regen
  diff (est-h3yi) (#314).
- **Rate-limit-park wall pins** — M2/M3 fanout-respawn wall assertions plus mutation
  proofs (est-xodi) (#339).
- **Docs:** portable pre-share validation must pass with `admission=True` (closes
  est-73vk) (#341); pack card-toolresult-hook ship card + truthful result-contract
  doc (est-k75i) (#359).
- **Suite:** the golden seat never wears the launching agent's session identity
  (#325); graph refresh at 7ae1f6f (#350).

## 1.3.3 — 2026-10-09

Patch line: a child that dies rc=130 carrying the CLI's session-lease notice
(`Stopped waiting for another Hermes process on this session. Your message was
not processed.`) is now typed `lease_busy` instead of falling to `unknown` and
failing the node: the class joins the closed `ERROR_CLASSES` set and
`_BOUNDED_RETRY_CLASSES`, so the node gets exactly ONE bounded re-drive as a
FRESH session under the next attempt key (never `--continue` of the still-busy
session) after `node.retrying error_class=lease_busy`. The Oct-3 field shape:
two runs where a freshly spawned review child printed the CLI's lease notice
after ~1800 s of lease waiting and exited 130 — the runner knew only SIGKILL
deaths, so the collision read as an untyped terminal failure. The tool-progress
gate is bypassed for this class alone (the notice proves the attempt never
ran); a rc=130 death without the notice keeps its existing classification,
and a harvestable fenced answer still outranks the class (#4 law). Pin:
`tests/test_lease_busy_retry.py`.

## 1.3.2 — 2026-10-09

Patch line, 37 commits since v1.3.1 (merge order #274 → #272 → #275 → #285
→ #300 → #289 → #294 → #293 → #299 → #290 → #292 → #303 → #280 → #301 → #286
→ #309 → #311 → #318 → #313 → #315 → #305 → #235 → #281 → #253 → #282 → #307
→ #296 → #298 → #287 → #312 → #248 → #306 → #327 → #328 → #322 → #291 → #295): the
wall-meter/read-model wave (per-running-node wall seconds, artifact-mtime
progress channel, failed_nodes[] surfacing, bank-the-corpse on wall-kill),
the provider/route-identity fixes (seat-routed provider/model literals,
alias-pinned ping, billed-model ledger), the door admission hardenings
(schema minItems/minLength, baked-empty fanout refusal, fsync+verify run
dir, surviving-template refusal at amend), the shelf-to-launch contract,
and the graph-level `result:` verdict node. No new tool surface.

Merges since the tag, in brief:

- 851174d #274 — docs(runs): keep find_run docstring to the operative contract
- 4647aec #272 — test(proctree): parseable-content pid/record waits in sibling fixtures
- 0a44455 #275 — fix(ci): graph_path_ban sees renames + quoted paths — -z name-status
- d9a53dc #285 — ci(baseline): ledger row for test_library_tag_read_qeul.py — heals main admission guard
- b172aab #300 — fix(runner): disclose single-query tool approval limits
- 10c56d9 #289 — fix(runner): pin child TERMINAL_CWD to its work dir
- a884eb9 #294 — docs(tool): workflow tool description carries the use/avoid sentence and names delegate_task
- 7f04d95 #293 — fix(door): refuse a surviving {run.KEY} in gate wait.until_argv at run/amend
- 6d181fd #299 — fix(suite): isolate inherited workflow identity
- cde1530 #290 — fix(runner): node record lists every billed model; route hold names final vs mid-session
- 8073d93 #292 — feat(grammar): optional graph-level result: <node id> — status/wait name the verdict node
- 8152edb #303 — docs(grammar): scope the result: contract
- 0d91f80 #280 — wfcommon: reject baked-empty fanout.items:[] at the door
- aca313d #301 — fix(dashboard): loadable hidden API entry
- 869c401 #286 — feat(runner): bank-the-corpse on wall-kill — deterministic <node>.corpus/ + node.banked event
- a11a427 #309 @atbrace — fix(suite): refused invocation invalidates stale green receipts on the --baseline fail path (audit M11)
- 5801d11 #311 @atbrace — test: drop the self-proving stray-file check from the partial-rescue law test (audit M08)
- f3801c9 #318 — docs: one owner per check truth — contributor guide halves, skill sheds its second copy (M05/M06)
- 2f63070 #313 — fix(runner): truthful corpse sizes, protected opens, measured provenance
- 1d6a66f #315 — docs(wfcommon): cut the dead injectable-hook claim from the tag READ fold
- 0abd168 #305 — fix: status/next expose global seat back-pressure
- 8bc661c #235 — feat(#733): dead-on-arrival finalize for stuck running node records
- bb7e163 #281 — test(parity): dual-surface fold parity contract test, test-only
- f45b79a #253 — feat(door): est-kg3y — shelf-to-launch contract: library run_context validation + meta.params surfacing + s12
- dfc388e #282 — read model: artifact-mtime progress channel — run_state publishes {artifact, size, mtime_age_s, last_line} for running nodes
- f549709 #307 — fix(runner): summary.md lists every node's status + output
- e48a3e8 #296 — fix: provider-aware route-identity contract
- 703ccb0 #298 — fix(pack): exclude checkout-only tests from release ZIP
- 19b43d6 #287 — fix(door): alias-pinned nodes ping and report the alias target id, not the bare alias
- 3b45625 #312 — fix(door,harvest): admit + enforce schema minItems/minLength, fail closed on blank lists
- 69ed113 #248 — fix(door): est-2ek.1.199 — fsync+verify the run dir before run_id returns; orphaned-run lane status
- 7d8e6bb #306 — fix: defaults.context bake is idempotent across a run_context-bound amend
- 96ee587 #327 — fix(amend): preview flags def drift on RUNNING never-committed nodes (issue #18)
- 94fd074 #328 — feat(read-model,door,desktop): #133 wall meter — per-running-node wall seconds
- 92b8f67 #322 @atbrace-hermes — feat(read model): populate failed_nodes[] in run_state + status/wait (sys-5lnm17)
- 8632839 #291 — fix(door): bake the provider of a seat-routed provider/model literal at submit
- aeb89ff #295 — fix(runner): wall extension accepts the child's own session row as proof of life (est-2ek.1.595)

## 1.3.1 — 2026-10-07

Patch line, 46 commits since v1.3.0 (merge order #214 → #215 → #218 → #217 → #219
→ #220 → #223 → #221 → #216 → #213 → #226 → #225 → #228 → #229 → #79 → #166 → #177
→ #180 → #232 → #236 → #240 → #242 → #247 → #165 → #234 → #244 → #246 → #250 → #249
→ #237 → #254 → #255 → #251 → #260 → #243 → #258 → #252 → #261 → #262 → #263 → #259
→ #264 → #267 → #265 → #266 → #269): the respawn/SIGTERM-wave hardening batch (runner spawn detach,
liveness past buffered child, crashed-no-exit watchdog), the DIAGRAM LAW wave
(diagrams derive from shipped graph bytes), the hermetic-suite contract sweep
(isolated WF_RUNS_ROOT everywhere), asks 164–166, the partial-rescue law, and the
relay-only gate.held wake (upstream 133387 ask 2).
No new tool surface.

Earlier merges since the tag, in brief:
- 4e39f23 #214 — fix(runner,door): gw-restart-window reap reason + runner-owned spawn ledger (#8 half, WF bugq b2)
- 98e209b #215 — docs(contributing): R5 PUBLIC-release-only carve-out (skills house 58ff35f)
- 399d9ea #218 @atbrace — test(gates): fail closed on missing declared test deps — no silent graph-gate skips
- 91f4f48 #217 — triage(runner-lifecycle): docs name the serve unit that must restart after enable (est-2ek.1.279)
- b35f26e #219 — triage(docs-ux-misc): list surfaces name their scanned roots on empty (est-2ek.1.280)
- 4712d4f #220 — triage(suite-contract): save warns on stale launch-literals in unbound library graphs (est-2ek.1.245 wave-2)
- 39d50d8 #223 — feat(desktop): collapsible live-run tray above the chat window (#22, est-8ppm)
- fabcedf #221 — fix(door,runner): artifact-admission guard enforces 1:1 ledger-to-source mapping (#85, est-mmx0)
- 836bd1e #216 — fix(door): sibling-root scan for status/wait with resolved_version (#58, est-fwdx)
- 4cbcad3 #213 — fix(door,runner): gate answer never consumed by an un-honored resume + provenance-keyed duplicate-consumer gate (#152, est-pzuz)
- 4d6233b #226 — chore(graph): refresh at 4cbcad3362d (est-t4w5, closes #224)
- b161274 #225 — docs(events): event-driven wake pattern — push spine replaces cron polls
- 141b555 #228 — test(dialect-33): courtesy node gate never holds the refuse verdict — tolerant across node minors (#227, est-exmo)
- ac9bbb7 #229 — chore(graph): refresh at 141b5555d96 (est-t4w5, closes #224)
- c648bfe #79 — fix(door): status/wait fold child metrics through the routed channel (est-6b65)
- 0f17cf6 #166 — fix(runner,scrub): adopted-child malformed_turn class
- d36760b #177 — docs: close conformance gaps — SECURITY.md + issue templates (est-rdjq)
- d4e68b4 #180 — docs: point at ratified joint-eng-protocol SSOT (1-line pointer) (est-nztk)
- 66857e8 #232 — DIAGRAM LAW v1: example diagrams derive from shipped graph bytes (diagrams half of owner split)
- 8f6a92b #236 — DIAGRAM LAW PR-3: vendored archify + spelled-numeral ban (A3 closes) + QA receipts derive the gates column
- fa9e900 #240 @atbrace — docs(diagrams): AUSTIN half — cards + derived candidates + receipted shots for 9 examples (PR-2 of owner split)
- a1a1eec #242 — fix(diagrams): one shared walker — qa receipts can no longer pose as graphs
- 2d024da #247 — chore(graph): refresh at a1a1eec
- e68b3d5 #165 — fix(guards): actual-dispatch docs pin, inverse PR-tag audit, packaging pins
- 045cf62 #234 — chore(receipts): drop stale peer-clean-run receipts
- d41f004 #244 — fix: amend-preview def drift + b2b exit contract + bounded harvest scan
- 63b37bc #246 — fix(est-6226): gateway SIGTERM wave — runner spawn detach pin, honest kill attribution
- 8d42313 #250 @atbrace — test(wake): make wake_101 hermetic against inherited WF_RUNS_ROOT
- 743afd2 #249 — chore(cleanup): zap-verified dead-code cut, complete (est-2ek.1.730)
- 14bc40c #237 — fix(respawn): live-plugin resolution + crashed-no-exit watchdog respawn (est-ujtf, est-2ek.1.718, est-c481)
- 3c0b401 #254 — docs: codify the partial-rescue law — done-set against the CURRENT graph is the only saved state (#134)
- 6f1f0b9 #255 — fix(runner): heartbeat liveness past buffered child + global seat cap (est-g2xx)
- 29eb0a6 #251 — fix(library): est-bvg0 — filtered query on empty/tagless shelf returns the promised tag_match_counts diagnosis
- d3fd5f7 #260 — test(seat): scrub WF_* from child spawn env — test_seat_live hermetic (est-aywd)
- d0a0017 #243 — fix(133387): machine-gate probes bind to the run that owns the gate; import hygiene (est-vuqr)
- 8502536 #258 — fix(runner): fanout aggregate derives from committed per-item records with status-compatibility certification (est-2ek.1.765)
- 66142b7 #252 — fix(library): est-yzoy — corrupt-prev retain protection + empty-result cause naming + erase-path pins (#146)
- a4dbd51 #261 — feat(plugin-asks): asks 164-166 + toolsets slice — est-rqmn nightly landing
- 0497444 #262 — fix(asks166): padded version handshake compare + amend-time enforcement (#261 follow-ups)
- a690c04 #263 — test(integration_080): hermetic runs-root pin — passes cold, not just in serial order (est-hk0z)
- b413983 #259 — test(suite): pin every spawned-runner test to an isolated WF_RUNS_ROOT (est-2ek.1.762)
- f2df20a #264 — test(7ps8): realpath dedupe, executed landing-rows accounting, suite temp cleanup
- d58e9b2 #267 — test(proctree): wait for parseable pid markers, not mere existence (est-gzmm)
- db26151 #265 — fix(runs): find_run resolves the listed VALID twin, not the torn first-root dir (est-t1kk)
- 9fc82fe #266 — docs(test): trim routing narration from measured-zero docstring, fix provenance (est-2ek.1.797)
- f0e6935 #269 — fix(runner): gate.held wake is relay-only — agent relays the human gate, never answers it (upstream 133387 ask 2)

Fixes:
- fix(runner,door): #44 — the stranded `runner.lock` wedge (Errno 11 forever with the
  kernel ledger knowing zero holders) no longer makes `wait`-resume permanently
  impossible. The door's liveness read is now a TRI-STATE CHILD-PROBE
  (`runner_lock_state` → `free|busy|eacces|wedged`): every flock probe runs in a
  short-lived child whose death is the release (the door never opens `runner.lock`,
  so a SIGKILLed prober can never strand the fd — issue ask 1); `busy` is resolved
  against `/proc/locks` (seam `WF_PROC_LOCKS_PATH`) and the new heartbeated admission
  lease (`runner.lease {pid,boottime,at}`, written/beat by `wf.py acquire_lock`);
  EACCES on an existing lock is its own fail-closed state, NEVER free (PR #47 block
  B1); a lease-less legacy dir stays fail-closed busy (91b9a3de law verbatim).
  `wedged` = probe EAGAIN + zero ledger rows + proven-dead lease — the exact field
  shape — and is the ONLY shape `wait` auto-heals. The heal
  (`wfcommon.heal_wedged_runner_lock`, single safety authority) renames the stranded
  inode aside under the admission heal-barrier (`runner.lock.heal`, which
  `acquire_lock` honors before opening the path) and RE-VERIFIES probe+ledger+lease
  immediately before the rename, so a holder that wakes between check and commit
  wins (PR #47 block B2); the stranded-replace race closes atomically at admission
  via an fstat-vs-path inode compare with bounded retry, never by displacing a
  holder. New escape hatch (issue ask 2): door action `release_lock` +
  `wf.py release-lock <run_id>` — refuses unless zero live holders are proven.
  `list`/dashboard census batch the probe into ONE child per call (PR #47 C2 law).
  Read-model surfaces `runner_lock`/`runner_lock_detail` only on non-ordinary states
  (golden key sets byte-unchanged for busy/free).
  Test: `tests/test_lock_wedge_44b.py` (35 contracts: child-probe + kill-the-probe
  mid-flight, B1 EACCES-never-free + heal-refuses, B2 waking-holder-wins, wedge
  classification + heal re-acquire + idempotence, door + CLI verbs);
  `tests/test_cross_container_liveness_91b9a3de.py` re-pinned to the tri-state shape
  (19 contracts, cross-container law byte-preserved).

Discipline / docs:
- docs: #134 partial-rescue law (jam-g1, epic #40) — AGENTS.md 3d states the
  recovery discipline explicitly: the committed `nodes/*.json` done-set parsed
  against the CURRENT graph is the ONLY saved recovery state (efp re-validation
  makes amend-via-efp the sanctioned path; a rerun follows the edited graph,
  contrasting DAGMan's rescue-DAG pattern), and the plugin carries no
  rescue-snapshot file BY DESIGN — none may be added. No behavior change to
  wf.py/wfcommon.py. Test: `tests/test_partial_rescue_law_134.py` (4 contracts;
  pins amended-ancestor demotion of untouched descendants + by-design absence
  of any graph-snapshot file by name).

Read-model / DX:
- feat(door,dashboard): est-2ek.1.280 — an EMPTY `list`/`_list_runs` scan now
  emits `roots:` the resolved runs_root first, then the legacy launch root when
  different. The multi-profile papercut was a profile-scoped tool writing
  `profiles/<p>/workflows/` while the API globbed the canonical dir: BOTH
  answered a silent `[]` and a peer lost ~10h chasing auth instead of the
  stale root. Non-empty payloads keep the golden-solo key set
  `{runs, total, counts(, provenance)}` byte-identical (F1 identity law).
  Test: `tests/test_list_root_280.py` (6 contracts, RED first).
- #58 door sibling-root scan (status/wait): a run dispatched under one home (profile
  seat) and read from a consumer whose env resolves another (estate shared root,
  sibling profile) answered `unknown run_id` while its runner and events were alive
  next door — find_run covers only resolved-root + legacy launch root. The READ verbs
  now scan the sibling known roots (estate + every profile under it, both directions
  from the resolved and launch homes) before answering unknown, and the answer from a
  hit carries a `resolved_via` warning naming the foreign dir. Read-only convenience:
  foreign-root `wait` never spawns a runner (the owning root does; the root-compare in
  `_runner_pid_alive` would reject a foreign spawn anyway), and write verbs
  (amend/release/steer/stop/save) stay fail-closed on the resolved root. Same-root
  behavior is byte-identical (no `resolved_via` field on a resolved-root read).
  Test: `tests/test_door_sibling_root_58.py` (5 red at base → all green at head;
  hermetic two-root sandbox, fake launcher).
- #est-tmuu — deterministic provider/alias config deaths are never respawned. A
  node pinning a provider the seat does not define made the CLI exit rc!=0 in
  ~0.1s (`Unknown provider 'x'. Check 'hermes model' …`); the runner surfaced
  that death as the transient classes and the Q4 ladder respawned the WHOLE
  recovery sequence on a deterministic input error, landing
  `transport_exhausted` with the budget burned (operator-verified report,
  2026-10-02). The runner now types it `config_input`: a child that dies rc!=0
  within ~1 s of spawn AND whose capture carries the config-error marker line
  fails on the FIRST attempt — the class sits outside both retry ladders (the
  #24 fatal_quota law), the respawn budget is never decremented, and the error
  names the fix (the node's provider pin or the seat config). The window is the
  precision guard: the same capture dying late keeps its existing
  classification; `unknown model` stays `unresolved_model` territory. Pin:
  `tests/test_config_input_tmuu.py` (fake mode `cfgtypos`).
- Docs-surface guard hardening (PR #155 follow-up) — four adversary-confirmed
  blind spots closed, test-first. The drift pin now executes the door and
  compares ACTUAL `ACTIONS` dispatch keys against the README action table
  (regex-scanning source stayed green while an unlisted callable lived in the
  dispatch dict; mutation self-proofs 7a-7d run every pass). `pr_tag_audit.py`
  gained the INVERSE assertion — an `(open PR #NN)` tag on a row whose action
  is dispatched fails even while the PR is open — and missing `gh` now exits 2
  with file:line diagnostics instead of an uncaught traceback. The audit helper
  joins the pack list beside `graph_path_ban.py`/`graph_regen.py`
  (`scripts/pack.py`), and `test_packaging.py` pins the
  exact packed `scripts/` set plus a packed-or-declared-source-only contract,
  so a helper can never again sit outside the ZIP while its test ships green.
  Stale doc tags aged in the same commit (red-on-base rule): the #121 tags in
  CONTRIBUTING.md + references/development.md → `(shipped in v1.2.1)`, the #84
  tags in README + references/portable.md → `(shipped in v1.3.0)`, and the
  three #47 tag sites in README rewritten to current truth — #47 closed
  unmerged, so the `release_lock` row and the `liveness-unknown` run state are
  removed and wedged-lock recovery describes the shipped kernel-flock
  admission. `pr_tag_audit.py --repo <owner>/hermes-workflows` exits 0.

## 1.3.0 — 2026-10-05

Minor line, 29 commits since v1.2.1: the join/on_fail wave (deterministic merged
join objects at the wave boundary, caught agent death becomes join-tolerant), the
read-model honesty batch (honest status, `stale_because`), and the contributor-DX
sweep. Merge order #168 → #178 → #184 → #185 → #188 → #179 → #193 → #195 → #197 →
#198 → #199 → #200 → #202 → #203 → #204 → #205 → #206 → #207 → #208 → #209 → #210
(+ composite include #84; graph refreshes in between).

Runner features — join / on_fail / join-object semantics:
- 4f5f359 #209 — feat(runner): join nodes — deterministic merged object of named
  parent outputs at the wave boundary.
- f8a5956 #207 — feat(runner): on_fail — a caught agent death becomes join-tolerant
  skipped or a fallback agent.
- e13a347 #208 — refactor(runner,door): NODE_TYPES is the ONE node-kind table —
  schedule + validation consult kind(n).
- 16e705f #206 — feat(runner): full-jitter retry sleeps for rate-limited transport
  deaths.
- acc5bc0 #202 — feat(runner): pre-cap persist/finish budget cue + stop_reason
  kind=budget.
- 5d89502 #178 — feat(runner): convoy splice (order_only) + run.blocked residue
  classes + dead-letter ledger.
- 7bec849 #184 — feat(runner): boot-time clean-lane assert for re-drives.
- ca456f6 #185 — feat(runner): attempt-N preamble + reconcile-don't-redo on
  crash-respawn.
- 9bf28de #168 — feat(plugin): card enforcement — transform_llm_output ships the
  ::workflow card unasked.

Registry & read-model:
- 27b2ec4 #210 — feat(read-model): stale_because — the read model says WHY a
  committed node will rerun.
- 87306e4 #203 — feat(read-model): honest status — harvest-proven records read
  done; runner_exit verdict outranks pid-liveness.
- 967b486 #205 — feat(door): validate action — dry-run the door's whole validation
  with zero writes and no liveness ping.
- afcba7f #198 — fix(pack,door): install.json provenance in the ZIP +
  doctor_version drift check.

DX & fixes:
- c01b4a0 #204 — fix(dx): error-polish + grammar-pointer — errors name their
  offender; one-pass defect reporting; when-grammar quoted.
- d93eef0 #195 — fix(runner): never orphan the agent child; never bill a
  substituted route.
- e7f416f #200 — fix(schema): validate() names the fuzzy sibling-key rename on
  missing-required.
- 3ed07ed #199 — fix(door): status/wait surface a structured stop_reason for
  budget deaths.
- 50234d8 #197 — fix(lane-hygiene): the ONE verified reload form per deployment
  joins LANE_HYGIENE_LINES.
- e14f85e #193 — fix(include): malformed parent node id + graph-level include ->
  named errors[] envelope (issue #192).
- e7cf7e3 #84 — feat(include): composite graphs — expand shelved library graphs
  into a run at materialize time.
- 45e1228 #188 — feat(runner): publisher capability gate — typed refusal until
  verified suite proof.
- 1c8ddad #179 — fix(door): lane children cannot publish run graphs onto the
  shared shelf.

Graph refresh: graphify-out rebuilt at each merge; current refresh at 4f5f359 (#211),
settled GREEN at tip e1c16ae.

## 1.2.1 — 2026-10-04

Patch line, 26 commits since v1.2.0 (merge order #136 → #147 → #97 → #148 → #149 →
#135 → #118 → #140 → #120 → #150 → #155 → #151 → #158 → #161 → #164 → #160 → #121 →
#167 → #122 → #162 → #170 → #156 → #159 → #169 → #163 → #176): the P1 runner-error
batch (typed classes + credential-window park + resolve-time clamps), door/desktop
legibility fixes, the examples rework, and the CI single-writer gate for the
knowledge graph. No new tool surface.

Earlier merges since the tag, in brief:
- af2c2f5 #136 @atbrace — feat(door): faceted library tags (`facet:value` save +
  filter), `tag_vocab` echo, self-diagnosing empty results.
- 60a4318 #147 @atbrace — docs(grammar): `risk:` seed values + co-occurrence-keyed
  vocab trigger.
- 7c7f0d9 #97 @atbrace — wake the owning session on lifecycle transitions
  (`gate.held` / `run.done` / `run.failed`).
- 8c1231b #148 — test(door): #146 item 2 — multi-term empty-result diagnosis
  regression.
- 87826ef #149 @atbrace — fix(door): erase-by-file-edit is a state — retain keys on
  presence, garbage fails closed.
- ce47f63 #135 — fix(validate): split integer/number — reject booleans and
  fractional values as integer.
- 07a6786 #140 — feat(desktop): pane rework — RUNNING on top, husks unrendered,
  RECENTLY FINISHED.
- e1281e7 #120 — fix(runner): typed tool-call-as-text classifier blocks
  prose-coercion false green.
- e253f9a #150 — fix(desktop): directive card keeps the last good pill through
  refetch errors; error branch retries.
- 4c5a3a3 #155 @atbrace — docs: refresh against 1.2.0 live surface — stale claims
  fixed, jargon sweep, docs-surface drift guard.
- f83e5d0 #151 @atbrace — feat(examples): release-lifecycle + issue-to-pr distilled
  lifecycle templates.
- e14978d #158 — fix(tests): est-954r — fake-b1 copy never mutates tracked files on
  raw runs.
- 36cb02d #161 — feat(door): run-result `lifecycle_notice` — card delivery as tool
  RESULT, not just hint.
- e18eca5 #164 — fix(runner): ERROR_CLASSES gains `forbidden_model` +
  `precondition` — closed set is now provably exhaustive.
- ab78114 #160 — fix(runner): malformed turn-shape gets typed `malformed_turn`
  class + bounded re-drive (#541).
- 6c67789 #121 — fix(suite): zero-discovery is a failed admission, never green.
- e75a72e #167 — feat(ci): knowledge graph single-writer — path-ban + regen scripts
  + `.gitattributes` (closes #153).
- 3fdff85 #122 — fix(wf): prose-JSON fallback uses `json` raw_decode; no silent
  nested promotion at 200 items.
- ae2e8b7 #170 — ci: knowledge-graph single-writer gate swap (2/2 of #153).
- 6311602 #156 — feat(desktop): agent-first pane — index by originator, no
  ownership framing.
- d6dfa27 #163 — fix(runner): resolve-time clamps — an unknown reasoning effort or
  toolset at resolve time is clamped to the nearest valid value with a
  `node.clamped` notice, never a hard child death (est-flah).
- 28aed8e #176 @- — fix(examples): portable-review runs as README documents (#172).

Detailed entries (Unreleased work folded in):

- #157 — card enforcement: the `::workflow` card ships unasked. A new
  `transform_llm_output` hook (`card_enforcement.py`, registered by `register()`)
  is the last-resort shipper behind the model's paste: when the turn's final
  text carries NO unfenced `::workflow{id="<run_id>"}` directive (fences and
  `inline code` are dead text to the directive renderer and do not count), the
  cards for runs THIS session launched inside the recency window (default
  30 min, owner-setting `card_window_minutes`) are appended as new lines before
  the assistant row persists. Ledger is the run's own `events.jsonl`: a
  `card.echoed` marker (appended after the text is computed — a failed write
  costs a re-ship, never a lost turn) keeps shipping one-shot across turns
  without touching `run.json`; an in-turn `(turn_id, run_id)` table dedupes
  retries. Rails: ≤3 cards/turn (newest first; the ledger ships the rest next
  turn), terminal-stale runs (run.done > 10 min) never spam, falsy `platform`
  (unknown surface) never guesses, discovery runs ONLY through the existing
  wfcommon resolvers (runs root, per-profile roots, legacy launch root), and
  every path is fail-open — any exception returns None, the user's reply is
  never eaten. The model's paste stays the primary path; `desktop/plugin.js`
  is untouched (no tool-result render slot exists in the plugin SDK — the
  render-from-record half of #157-A is desktop/core work).
  Discovery half superseded: the runs-root scan, the dedupe census and the `card_window_minutes`
  knob are replaced by the hook-led pending ledger (`card_ledger.py`; see references/operations.md).

- #166c — the scrub audit's suffix set covers every shipped text shape: .yml and
  .txt joined AUDIT_SUFFIXES (the shipped ci.yml exported forbidden lines with
  '0 scrub hits' under the old set, NUL or not). New text types join the set,
  never the skip path.
- est-n58i — the adopted-child death path shares the malformed-turn law: an
  adopted orphan whose reply IS serialized tool-call markup now classifies
  `malformed_turn` (verbatim diagnostic carried), not generic `unknown` — the
  class no longer varies by which path (fresh vs adopted) reached the same
  death; the bounded ladder still may not re-drive the adopted path (its spend
  is committed). Pin: `tests/test_malformed_turn_adopted_541.py` drives the
  REAL runner on both paths and asserts `item.adopted` actually happened.
  The scrub audit's text-ness is content-based (null-byte sniff, the git
  heuristic): the shipped `.sig` and extensionless text (`tests/fake-b1`) are
  audited too — a file name can no longer hide text from the gate; the
  LICENSE copyright hit is guarded by an anchored exemption.
- #116 — confidence_substrate: engine-stamped fallback when a pinned confidence
  route is quota-dead. The owner declares a sanctioned fallback substrate once
  (`plugins.entries.hermes-workflows.settings.confidence_substrate`, top-level
  `workflows: confidence_substrate:` config, or `WF_CONFIDENCE_SUBSTRATE` env —
  a `"provider/model"`, comma list, or ladder list; ORDER is the ladder). The
  door consults it ONLY on the #25 dead/fallback-ladder-surprise branch: the
  first rung whose own submit ping proves alive serves, the node def is
  re-routed and engine-stamped `substrate_substituted` {from, to, reason,
  source}, `route_verified` re-bakes to the served rung, and the node's result
  schema machine-gains the required `substrate_disclosure` clause — the runner
  stamps the honest label into `nodes/<n>.json` at commit; a child can neither
  author it away nor be killed for omitting it. Author-written stamps are
  stripped at the door; the runner re-verifies the stamp against the estate
  config at commit and fails closed (`route_unavailable`) on a forged one.
  Absent config = today's fail-closed refusal byte-identical (golden-solo +
  no-config EMPTY-diff gate); `require_route: false` stays a pure opt-out and
  an explicit live pin always beats the config. Rides the existing #25
  route-hold path (R6), no parallel gate.

- #est-tmuu — deterministic provider/alias config deaths are never respawned. A
  node pinning a provider the seat does not define made the CLI exit rc!=0 in
  ~0.1s (`Unknown provider 'x'. Check 'hermes model' …`); the runner surfaced
  that death as the transient classes and the Q4 ladder respawned the WHOLE
  recovery sequence on a deterministic input error, landing
  `transport_exhausted` with the budget burned (operator-verified report,
  2026-10-02). The runner now types it `config_input`: a child that dies rc!=0
  within ~1 s of spawn AND whose capture carries the config-error marker line
  fails on the FIRST attempt — the class sits outside both retry ladders (the
  #24 fatal_quota law), the respawn budget is never decremented, and the error
  names the fix (the node's provider pin or the seat config). The window is the
  precision guard: the same capture dying late keeps its existing
  classification; `unknown model` stays `unresolved_model` territory. Pin:
  `tests/test_config_input_tmuu.py` (fake mode `cfgtypos`).
- examples/ reorganized into role subdirectories (`basics/`, `build/`,
  `review/`, `release/`, `ops/`) with a map README describing each template,
  what it teaches, and the receipts proving its arms; packaging and structural
  tests follow the new paths.
- #54 — credential-window 429s get their own `ratelimit` error class and a bounded
  park. The child CLI's `Anthropic credentials are rate-limited for <model>` banner
  (hermes_cli/runtime_provider.py) used to classify as transport/unknown and burn
  the 5 s/20 s ladder in ~10 s against a 36+ minute provider window; the runner now
  parks ~5 minutes (jittered; `run.json` `ratelimit_interval`/`ratelimit_jitter`,
  meta-only like `retry_backoff`) and re-spawns while the node's wall budget still
  fits a park, emitting `node.retrying error_class=ratelimit backoff_s=…` per park.
  On give-up — budget full, stop set, or the shared per-run retry budget exhausted —
  the node fails with the verbatim `credential rate-limited for <model>` as its
  error text so the dispatcher can switch model instead of requeue. Plain 429s stay
  transport, quota-horizon 429s stay `fatal_quota` (banner wins when both match);
  every existing classification pin is green.
- wf159c — the ratelimit WALL is a REAL bound + late banners reach the park +
  the park sees the quorum cancel. A park may fire only when the worst-case
  jittered wait plus a real respawn window (>=15% wall, floor 0.25 s) fit the
  wall; the deadline is rechecked after the wait and the parked respawn runs
  CLAMPED to the remaining wall (a park can never buy a fresh full timeout).
  A banner discovered after a ladder respawn is handed to the same park by
  the transient ladder (dispatcher contract identical for late deaths). The
  park's wait observes the fan-out quorum cancel — a satisfied quorum never
  waits out a parked straggler (the 300 s default was the last held minute).
  Pin: `tests/test_ratelimit_park_walls_159c.py` (mutation-proved on all three
  defects; test_ratelimit_54 pins undrifted).

- #163c — gate-400 quarantine FAIL path commits its typed record. The fail-closed
  branch of the gate-400 re-drive read a local the transient ladder owns
  (UnboundLocalError: no record, no stamp); the dead attempt's evidence now rides
  in via the dict handed to _isolate_prior, and both quarantine record builders
  carry attempts_log forward like the log paths.
- #116 — confidence_substrate: engine-stamped fallback when a pinned confidence
  route is quota-dead. The owner declares a sanctioned fallback substrate once
  (`plugins.entries.hermes-workflows.settings.confidence_substrate`, top-level
  `workflows: confidence_substrate:` config, or `WF_CONFIDENCE_SUBSTRATE` env —
  a `"provider/model"`, comma list, or ladder list; ORDER is the ladder). The
  door consults it ONLY on the #25 dead/fallback-ladder-surprise branch: the
  first rung whose own submit ping proves alive serves, the node def is
  re-routed and engine-stamped `substrate_substituted` {from, to, reason,
  source}, `route_verified` re-bakes to the served rung, and the node's result
  schema machine-gains the required `substrate_disclosure` clause — the runner
  stamps the honest label into `nodes/<n>.json` at commit; a child can neither
  author it away nor be killed for omitting it. Author-written stamps are
  stripped at the door; the runner re-verifies the stamp against the estate
  config at commit and fails closed (`route_unavailable`) on a forged one.
  Absent config = today's fail-closed refusal byte-identical (golden-solo +
  no-config EMPTY-diff gate); `require_route: false` stays a pure opt-out and
  an explicit live pin always beats the config. Rides the existing #25
  route-hold path (R6), no parallel gate.
- door: composite graphs — a top-level `include:[{as, use, seeds?, exports?}]` annotation
  expands shelved library DAGs into the parent graph at MATERIALIZE time
  (`wfcommon.expand_includes` core + door wiring; design 2026-09-30). Composition happens
  before validation, before `defaults` baking and before `{run.KEY}` binding on run,
  amend and save: the runner, read model, gates and desktop never learn includes
  exist, so every load-bearing invariant holds by construction (efp replay-skip,
  `on_skip:prune` priceability, closed-set node validator — zero new node kinds —
  and static arm-drawing). Deterministic `alias__<inner-id>` namespacing rewrites
  all five id-ref surfaces in one pass (`after`, `inputs` heads, `requires` keys,
  `fanout.items_from` head + its `after` entry in lockstep, `when` `out.<id>.`
  paths whose heads validate never existence-checks); seeds are a closed map that
  renders `{run.KEY}` inside the included subtree only; the parent reaches an
  include only through an exported public name or a literal `alias__id` — a bare
  inner id is refused. Every guard (unknown library entry, standalone-invalid
  child, alias/id collision, cross-include cycle, depth-4 cap, merged node/byte
  caps, unbound seed, dot/overflow id) refuses with the existing
  `errors:[{node:'include:<alias>',field,msg}]` envelope before any write or spawn;
  non-fatal resolver warnings (shared fixed scratch paths — detect-and-warn, never
  rewrite) echo as `include_notes` on run/status and land in run.json.
  Strip-on-expand is the storage contract: the committed `graph.json` is the
  expanded, include-stripped truth (amend edits the expanded form; amending an
  already-expanded run is an identity no-op), while library `save` keeps the
  AUTHOR form so a shelved composite tracks shelf updates — resolution stays at
  run time — and save runs the resolver once purely to validate guards.
  `run.json` gains `includes:[{alias,name,source_digest}]` provenance (empty
  omitted; a plain run's key set is byte-unchanged, golden-solo stays an empty
  diff). `GRAPH_KEYS` admits `include` (grammar/provenance precedent); the
  WORKFLOW_PARAMS graph description documents the surface.
  Hardening pass (blind-review findings, 2026-09-30): an included graph's
  `model_policy.forbidden_models` UNIONS into the parent's policy (deterministic
  sorted order, `include_note` names the alias — a shelved safety floor survives
  composition; no other child top-level key is carried); the alias grammar is
  tightened to `[A-Za-z0-9_]` (no hyphen — a hyphenated alias + a child `when`
  gate fell through the when-token grammar as a confusing when-syntax error, now
  a named include-guard refusal at declaration); an explicit `include: null` (or
  any present-but-not-non-empty-list) refuses instead of retaining the key past
  the include-stripped contract; the door memoizes its library reader so the
  expansion and the provenance digests are stamped from ONE view of the shelf
  bytes (no torn read between the two passes); an author-form amend restamps
  run.json's `includes`/`include_notes` (provenance never describes the previous
  graph); `save(run_id=…)` REFUSES for composite runs (their graph.json is the
  expanded form — save the author graph inline); and the merged node/byte caps
  re-check the FINAL fused graph after the parent-ref rewrite, not just the
  pre-rewrite candidate.
  Round-2 P1 follow-up: gate `options[]` and `wait.until_argv[]` joined the
  shared `_include_text_fields` traversal — an included gate's option labels
  (verbatim on the human release card) and fixed argv (exec'd by the wait pass)
  are now seed-rendered AND survivor-swept like every other text surface; the
  nested write-back was generalized to a copy-on-write path setter (the old one
  assumed every nested field was `fanout`, so a seeded value could not land in
  options/argv at all). Unseeded placeholders refuse through the errors
  envelope; include-free gate bytes keep their verbatim leniency.
  Tests: `tests/test_include_door.py` (100 door contracts — expand-before-validate,
  refusal envelopes with zero run dirs, dry_run side-effect-free lint,
  amend identity-stability, save author-form, from= replay, provenance + notes
  round-trip) and `tests/test_include_expansion_core.py` (core-resolver contracts).
- #59 validator: string-typed keys are TYPE-checked at submit, never discovered at the
  wall (fb-fix ledger 97e90c2205f17fb0 — run `20990101-000014-fixturexxxxxxxxxxxx`
  authored an agent `context` as a LIST; it passed the truthy-only checks and died at
  FIRST spawn in `run_child`'s prompt concat, `node crashed: TypeError: can only
  concatenate str`, `error_class:'crashed'`, burning an already-answered gate release).
  `validate_graph_errors` now rejects, with named-node `{node, field, msg}` errors
  mirroring the fan-out item-goal law: agent `goal` — a PRESENT non-str (`[]`, `{}`,
  `0`, `False`, `null` included; truthiness-independent, #59 review finding 1) — and
  plain-agent whitespace-only str; agent AND gate `context` and gate `question` —
  present-key-must-be-str, so explicit null is rejected like a list/dict (string-when-
  present contract, #59 review finding 2; absent and `''` stay legal optional keys);
  `fanout.goal` template present-non-str (same first-spawn crash class — `fmt_goal`
  re.sub + node-goal concat); and echo `output` non-JSON-serialisable (the door's own
  `graph.json`/node commit write is where a set or custom object used to explode;
  dict/list/str/num/bool/null stay the documented verbatim-commit shapes — the echo
  JSON-verbatim contract is RETAINED, per the #59 compatibility clarification).
  Absent/`''` goals keep the exact legacy "agent node has no goal" message. NO coercion
  at resolve — strict-at-submit is the engine law (closed grammar: an un-validatable
  graph must never be accepted). Additive validation: well-typed graphs validate
  identically, golden-solo stays EMPTY, zero run-dir writes and zero spawns on a
  rejected submit.
  Test: `tests/test_string_type_validation_59.py` (issue repro, every key × good/bad
  shape incl. falsy/null rows and the review's exact case set, legacy-message pin,
  door-level zero-writes/zero-spawns rows per rejected case, valid-graph zero-errors
  control).
- door: `run_context` transport guards in `_bind_run_context` (string branch). Two silent
  routes to a launched run full of unsubstituted `{run.KEY}` refs, both now rejecting
  before any run write, same fail-closed style as the #7 brace guard: (1) a JSON object
  handed over as a STRING (a caller that meant the map form — tool transports routinely
  stringify objects) was routed to SEED mode and bound nothing; it now raises and names
  the mistake. (2) a seed string against a graph holding `{run.KEY}` refs appended to
  context and launched anyway, leaving the refs literal in the persisted graph; it now
  raises naming the offending node id and key. The map branch is untouched; prose and
  `k=v` seeds behave exactly as before. The `run_context` schema entry declares
  `["string","object"]` and states both rejections.
  Test: `tests/test_run_context_seed_guard.py` (encoded-map rejects atomically — no run
  written, no spawn; seed-with-refs rejects naming node+key; dict binding still
  substitutes; prose seeds still launch).
- runner: pre-cap persist/finish budget cue (est-bbfy — residual half of
  est-2ek.1.95). When a capped agent lane's consumed turns (the same
  `wfcommon.child_metrics` state.db join that already proves liveness) reach
  `max_turns - margin` — margin from run.json meta `budget_cue_margin`, the door's
  channel (same law as `retry_backoff`), default 5 — the runner injects ONE steer
  line on the existing steer channel: appended to the run's `inbox.jsonl` (the next
  spawn's bake) AND to the live spawn's bake file with `i=-1` (pullable at its next
  inbox seam), reading `turn budget: N turns left — persist your work now
  (commit/push per checkpoint law) and prepare your final fenced-json answer`. An
  `O_EXCL` marker under `<run>/budget_cue/<node>` is the claim — one cue per
  (node,index) for the life of the run, surviving respawn/re-drive. Zero behavior
  change under the cap: no cap, unknown counter, or turns still above the soft-cap
  => no file, no line, no event (honest absence). `act_status` `stop_reason` gains
  `kind: "budget"` — derive-ONLY off the marker file, and only when #199's tier
  note already produced a `stop_reason` (plain cap deaths stay class-only,
  successes stay key-free). Wall kills (`node_timeout`) are an independent clock;
  `budget_cue_margin` is the lever for turn-cap deaths.
  Test: `tests/test_budget_cue_bbfy.py` (22 contracts — cue fires inside the 1 s
  liveness loop for both spawn generations, O_EXCL respawn-idempotence, honest
  absence under the cap, `kind=budget` derivation; fake modes `budget_lane` /
  `typed_maxturns`).

## 1.2.0 — 2026-10-03

Minor line, 12 commits since v1.1.4 (enumerated below in merge order
#80 → #108 → #89 → #119 → #137 → #90 → #139 → #138 → #142 → #141 → #143 → #144):
seven teaching templates (Core-10 #2/#3/#6/#7/#8/#9/#10) with dual receipts under
`receipts/` — author run + independent peer clean-run, digests recomputable from
shipped bytes — forged across two estates (the Core-10 mill), plus the #61b
process-tree runner close and one door fix.

- a4a5266 #80 — feat(runner): process-tree accounting closes the false-green-suite
  hole (#61b). An exit-0 spawn is believed only when its own process group is
  provably empty (recursive /proc walk, pid-set persists across retries); an
  adopted orphan whose tree outlives it commits `partial`, never a clean `done`.
- 94fadf4 #108 — feat(examples): quorum-probe — folded speed/coverage contrast
  (#8): quorum-raced probe fan-out beside a no-quorum barrier reconciling against
  a master catalog; dead lanes print as loud coverage gaps.
- 712b7bc #89 — feat(examples): blind-council review template (#2): isolated seats
  bound to capability classes via settings.models; synthesis with mandatory
  verify-list; unbound class fails launch closed.
- cccec53 #119 — fix(door): run hint forbids code-blocking the card line.
- 4656098 #137 — feat(examples): bulk-transform barrier-audit template (#9):
  manifest fan-out, audit reconciles all_results against the manifest and
  re-checks the filesystem itself.
- 282a5c1 #90 — feat(examples): triage-route queue template (#3): classifier +
  complementary when-gate pair, exactly one arm, empty queue closes not fails.
- 7c89a1a #139 — docs(AGENTS): quorum-probe lap law — both folded modes walk
  every launch; laps exist per-engine-side, not per-mode.
- 425ac7c #138 — feat(examples): escalation-ladder verify-then-branch (#10):
  builder → fresh verifier → verified lands behind a human gate, failed escalates
  to a human hold; both arms smoke-run.
- 6e96af1 #142 — feat(examples): census-fanout (#7): deterministic tally — every
  item answered or NAMED missing, counts read from the record, never prose;
  designed dead gauge exercises the loud-row law every run.
- 33aac84 #141 — feat(examples): exchange-run (#6): byte-portability teaching
  pair — the file itself travels save → library → re-run; leaf proves hand-off
  only from committed records.
- 6f6ecd4 #143 — receipts(exchange-run): peer clean-run signature — four laps at
  the peer door on the shipped bytes; completes the dual-receipt dir.
- fde3e23 #144 — docs(AGENTS): receipt arithmetic + fingerprint/shelf-provenance
  laws (rules 9–10): totals are pointers into the enumeration, never
  hand-maintained headlines; fingerprint lives in runner_exit.json.

## 1.1.3 — 2026-10-01

Three merged PRs since the previous tag, in merge order (#91 → #62 → #82).
#88's 61c content is not on `main`: it stack-merged onto `fix/proc-tree-61b`
and rides #80. The later CI-only workflow_dispatch commit (#99) and the examples-only
incident-response fix (#93) change no plugin code.

- #70 faceted library tags, ported onto #62's discovery-first library: `tags` tokens
  are now legacy-flat OR `facet:value` with a CLOSED facet set
  (`use_case|repo|domain|risk|note`; hard namespace, soft values — the k8s
  well-known-labels split), validated on every save path with case-normalization and
  dup collapse; `library` gains an ALL-match `tags` filter (normalized queries),
  a whole-library `tag_vocab` echo once the library carries tags (the anti-drift
  loop: reuse what you see), and `tag_match_counts` so an empty filtered result
  diagnoses itself (spelling vs sparse co-occurrence). RETAIN-ON-OVERWRITE: a resave
  that omits tags/description carries the previous envelope's values; library writes
  are atomic (tmp+os.replace). `/wf` lists tags inline. Council/ponytail/folksonomy
  adjudicated cuts with named triggers: did-you-mean (observed bad save), aliases /
  OR grammar / facet-grouped vocab (100+ entries), desktop view (separate feature).

- #91 — @jacobhausler.
  fix(runner,validator): a partial ancestor no longer releases plain after-edges (#87).
  A harvest-on-death `partial` no longer silently satisfies a plain after-edge.
  A child that dies mid-work (cap/rc≠0 with a valid fenced answer) still commits
  `partial` with its harvest (#4 law untouched), but releasing `verify`/`suite`
  onto the incomplete candidate was the false-green class. Now: `dep_satisfied`
  is STRICT for after-edges (partial satisfies only via the per-node opt-in
  `after_partial: true`, agent/gate keys, bool only, echo rejected by name);
  a pending agent/gate with a plain partial ancestor FAILS TYPED at the wave
  boundary — `error_class:"precondition"`, `error: blocked_by_partial_ancestor:
  <nid>`, ZERO spawns, never a hang (`deps_res` keeps partial RESOLVED so the
  verdict always lands); `requires` gains provenance — a ref resolving from an
  ancestor whose committed record carries `harvest` is UNMET
  (`precondition unmet: <ancestor>.harvested`) without the opt-in, satisfied
  with it. PRESERVED deliberately (#4): a node's OWN fanout partial-credit
  merge still commits done; a LEAF partial still closes the run green with its
  harvested output in the summary; golden-solo bytes unchanged. Read model
  (`blocked_by`, `run_state.deps_ok`) mirrors the runner law.
  Test: `tests/test_partial_block_87.py` (C1–C7: typed block + spawn-control,
  opt-in release, leaf green, fanout merge regression guard, requires
  provenance, validator grammar, gate same-law). Law-tightening update:
  `tests/test_sprint101w2_B2-retry.py` #4a/#4-read-model rows encoded
  partial-satisfies-downstream for an after-edge; they now pin the opt-in
  (same ledger row e68544a37be37657).

- #62 — @jacobhausler.
  feat(door): discovery-first library — rich list, submit-for-study inbox, fuzzy from= nudge (#50).
  `list` rows carry rich metadata (description/triggers/tags/roles) so an agent
  picks a proven graph instead of hand-rolling; the new `submit` action quarantines
  hand-rolled graphs for the quartermaster's study loop (`why_not_library` ≥ 80
  chars required, never joins the library), and `inbox` lists submissions newest-first.
  The discovery-first law is stated in SKILL.md alongside the `after_partial` law.
  Test: `tests/test_door_lib_50.py`, `tests/test_library.py`.

- #82 — @atbrace.
  fix(door): reap the silent runner death loudly before the respawn (#8 item 2).
  Crash-visibility for silent runner deaths: when a door RESPAWN path finds `wf.pid` dead with no valid
  `runner_exit.json` verdict, it appends `runner.reaped` + one `node.interrupted`
  per falsely-claimed running child (live children are adopted, never interrupted)
  BEFORE replacing the runner, so a SIGKILLed run is never mistaken for liveness.
  Read paths stay pure observers; node records are append-only; fresh launches and
  clean parked/held exits write nothing.
  Test: `tests/test_silent_death_reaper_8.py`.

## 1.1.2 — 2026-10-01

Includes all 12 merged PRs after v1.1.1, in merge order. Author handles are verified from the merged PR records.

- #39 — @jacobhausler.
  Add build-lane hygiene prompts that forbid testing a base revision over a dirty worktree, plus read-only journal replay with `scripts/lane_recover.py` to recover unfinished lane edits.
- #36 — @jacobhausler.
  Add the standalone `wf_dialect.py` JavaScript workflow exporter and constrained-subset importer; unsupported constructs are refused by name and lossy exports disclose dropped semantics.
- #45 — @jacobhausler.
  Make the knowledge graph canonical: one node per ID and one edge per source/target/relation, deterministic clean regeneration, and idempotent repair instead of duplicate accumulation.
- #60 — @jacobhausler.
  Add `list` provenance counters by folding the run records already being read; unstamped installations retain the prior payload shape.
- #46 — @jacobhausler.
  Resolve owner-configured `runs_root` consistently across the tool, runner and dashboard, and support a validated owner-configured profile fallback when the launch environment has no profile identity.
- #69 — @atbrace. Reject JSON-encoded `run_context` maps and seed strings that would leave `{run.KEY}` placeholders unbound, before creating a run or spawning a runner.
- #67 — @jacobhausler.
  Validate string-typed goals, contexts, gate questions and fan-out goal templates at submission, including falsy and explicit-null values; reject non-JSON echo output without coercing valid values.
- #72 — @atbrace. Honor `run` with `dry_run:true` as a write-free static graph preflight returning resolved models and routes; it does not ping providers, inspect quota or prove route liveness.
- #65 — @jacobhausler.
  Polish desktop node tones, edge flow and run headers through shared presentation models, with terminal animations stopped and per-instance SVG markers isolated.
- #86 — @atbrace. Add a validated incident-response lifecycle template combining verdict branches, a machine recovery probe and human escalation; infrastructure-specific lanes require adaptation and are not smoke-run.
- #64 — Hermes Agent; @jacobhausler.
  Daemonize POSIX runner admission so caller-tree cleanup sweeps cannot reap the run, and make the admitted runner the sole writer of `wf.pid`. This addresses only the caller-tree portion of #8; enclosing service/cgroup survival, crash visibility and idempotence remain open. Release validation also repairs the claim fixture's teardown race: wait for the killed detached runner to release ownership before deleting its files; keep all claim assertions unchanged.
- #68 — @atbrace. Validate gate `when` reference heads against the gate's direct/transitive `after` ancestry, matching the existing `inputs` and `fanout.items_from` rules. Sibling, ghost and self references are rejected at submission instead of silently skipping or holding a gate at fire time; valid ancestor references and parse-error reporting remain unchanged.

## 1.1.1 — 2026-09-29 — runner correctness (cross-container liveness, ancestor gate answers), profile-home fix, lane-clean gate, portable files, pill rail

Patch release: every merged PR since v1.1.0, in merge order. Solo default-profile runs stay byte-identical to 1.0.15 (golden-solo EMPTY diff re-run on this tree). Stdlib-only backend; desktop imports frozen to `@hermes/plugin-sdk`, `react`, `react/jsx-runtime`.

- #16 docs(skill) — Hermes Agent: the operator playbook is restored as `references/operator-playbook.md` (17 measured lessons: one-runner-per-worktree, wall-vs-turns sizing, dependency-ordered merges with per-merge suite, stall detection, 420 s host deadline / 330 s wait segments, alias-vs-literal route law, quorum-has-no-default, …); INSTALL.md links the bundled skill by symlink instead of forking a copy (the copy-freeze hazard behind issue #15).
- #20 test: exercise the crash net for real — contribution by @atbrace (#12, cherry-picked with authorship preserved; landed by Hermes Agent): `tests/test_systemexit_stamp.py` drives a genuine BaseException through the crash net (`concurrency:'abc'` → TypeError inside the executor) and asserts `crashed: TypeError`, closing #11's demand for an anti-false-green test. Code diff byte-identical to the contribution; `graphify-out/` regenerated under the CI-pinned extractor.
- #21 fix(suite): pass-gate admission (#17) — Hermes Agent: `scripts/suite.py --baseline <prior exits.json>` writes `admission.json` with exact red identities (test name + exit code) split `introduced` / `pre_existing` / `fixed`; exit 0 requires ZERO reds base or fix; a base red is never auto-waived (`blocking_base_reds` needs its own linked fix); a deleted base red reports `missing` and blocks (rm can't launder a red); malformed baseline = hard exit 2. Without `--baseline` the exit contract is byte-compatible. `tests/test_suite_admission_17.py` (21 checks, 8 red against the old suite.py).
- #26 → #24 fatal_quota — Hermes Agent; from a partner estate's report): a 429 whose own text carries a
  reset horizon (`resets in ~109h`) is classed `fatal_quota` — the node fails on the
  FIRST attempt (the bounded retry ladder can never beat a multi-day reset; the
  field case burned 3 spawns in 60s), and the model + horizon land in the seat quota
  cache (`$HERMES_HOME/cache/workflow-quota-cache.json`). The door refuses a launch
  whose node pins a cache-marked model — one recovery ping first, so a stale stamp
  can't wedge a model that recovered early. Minute-granularity horizons
  (`resets in 30 minutes`) are honored as minutes, not folded into the 6h default;
  a provider-less (seat-default) stamp recovers on any answered ping, an
  explicit-provider stamp only on a same-route alive ping (attribution law).
- #26 → #25 fail-closed pinned routes — Hermes Agent; field report fb-fix-9c575645): a node that pins an
  explicit model now gets `require_route` default TRUE — if the door's submit ping
  AFFIRMATIVELY proves the pinned route dead, or answered from the fallback ladder
  (recorded route != pinned route), the launch is REFUSED with
  `error_class=route_unavailable` instead of silently billing the seat's fallback.
  `require_route: false` (node or `defaults`) opts into the ladder explicitly;
  infra-absence (ping impossible) stays unknown = warn-only, never a false block.
  A ping that PROVES the route alive bakes `route_verified` (door-only proof — the
  validator carries the key for the runner; `_resolve_models` drops any author or
  stale value) and the runner's commit hold fails a node whose committed
  served_model contradicts the proof. Deep-review pass 2 hardened: policy keys
  (`require_route`/`route_verified`) are fingerprint-ignored like budgets, frozen
  replay comparisons exclude the proof annotation, quota refusal skips replay-skip
  nodes on amend, and a profile-routed hold reads the TARGET's aliases, never the
  runner seat's. Tests: `test_fatal_quota_24` / `test_require_route_25` (+ runner
  validator + forged-proof + def_hash + un-bake regression rows), golden-solo EMPTY
  diff holds (solo graphs pin no models → no new bytes).
- #29 runner lane-clean gate — Hermes Agent; feedback digest 29d, ledger 64c6772b): an agent node may declare `repo: <path>` — the git lane it owns. At commit the runner runs `git status --porcelain --untracked-files=no` on the lane; a done/partial over a lane with uncommitted TRACKED changes commits `failed` `error_class:"incomplete_work"` carrying `lane_dirty` (the porcelain), instead of the dad50be0 false-green where the fix died uncommitted in a capped child and downstream verified a HEAD equal to the mutant. Refusal, never auto-commit (no runner author identity); untracked never dirties; git-unable fails open; default-off keeps every existing graph byte-identical (golden-solo EMPTY). Door description, AGENTS closed set, and grammar.md document the field; `tests/test_lane_gate_64c6772b.py` covers clean/dirty/untracked/fail-open/mutation.
- #29 door schema legibility — Hermes Agent; feedback digest 29d, ledger 0b680871): the registered `graph` param description is built from adjacent short string literals (each < 400 chars) instead of one 3.4k-char line — the runtime string is byte-identical (pinned by `test_validator_caps` ROW 1 + a segment-boundary test); the "schema is truncated" report was core `search_files`' 500-char per-match clamp on that single line, not a core defect. Comment at `tests/test_validator_caps.py` fixed to stop blaming the schema validator.
- #28 desktop — pill rail for the session's live runs + expansion — Hermes Agent; #22 rail half; the
  auto-card half stays backlog): `railModel(ownedRuns)` (exported pure) folds the live
  set into pills — held first, then running by `started` desc, capped at 3 + overflow
  (same policy as `splitRuns`, which stays for the pane); `PillRail` renders one
  horizontal row of compact pills `[Dot][short name][done/total]` and gate-held pills
  keep `GateActions`; progress is `${nodes_done}/${nodes_total}` and `?` when either
  count is absent — never fabricated. Clicking a pill expands the run's existing
  `MiniGraph` (via `runQuery`) in a mini node-strip ABOVE the rail; clicking the open
  pill, Esc, a click outside the rail, or switching the focused chat collapses it.
  Open state is the in-memory `$railOpen` atom (`{sid, runId}`, never localStorage);
  `toggleRail` is the exported pure transition core. Theme via
  `var(--ui-sidebar-surface-background, var(--card))` + `--ui-stroke-secondary`, inline
  style only. Tests: `tests/test_pill_rail.mjs`, `tests/test_pill_rail_expand.mjs`.
- #28 desktop — the session strip mounts in `composer.underside` when the SDK offers it
  (#22): `register()` uses `COMPOSER_AREAS.underside ?? COMPOSER_AREAS.top`. On core
  >= v2026.7.30 the strip is the floating strip BELOW the composer dock —
  bottom-anchored, grows upward over the thread, and does not dim on scroll-up
  (composer/index.tsx:1558-1560). `COMPOSER_AREAS` is an SDK const map, so a missing
  key means the core doesn't mount the area at all; `??` then keeps today's
  `composer.top` slot on older shells. One mount, never both.
  `tests/test_register_surface.mjs` loads the module against both stub SDK shapes
  (area-set assertions per shape) and asserts hook-order safety: `SessionStrip` calls
  `useValue`/`useQuery` before its null return.
- #28 fix #23 (desktop): `SessionStrip` and the pane's `this chat` pill read the focused-chat
  atoms from `host.state.focusedSessionId` / `host.state.focusedStoredSessionId` — the SDK
  exposes them ONLY under `host.state` (sdk/index.ts:665-697). Reading `host.focusedSessionId`
  left `focusAtom(undefined)` → null sid → the strip never rendered and `owned` stayed empty.
  The test stubs previously placed the atoms at the SDK `host` top level — the stub encoded
  the bug; they now live under `host.state` with a red-on-base render assertion.
- #14 fix(door): resolve profile home through core; spawn runner with the OWNER's home — @atbrace: on a profile-scoped host `os.environ["HERMES_HOME"]` is the LAUNCH root, while core serves the actual profile through its context-local override (`hermes_constants.set_hermes_home_override`, installed per turn by the gateway's profile runtime scope). Door, runner and children silently used the wrong profile — seat config invisible, custom providers dead (`Unknown provider` on every node), run dirs under the wrong home. The plugin now resolves its home through core's documented contract and stamps the OWNER's home onto the spawned runner. Measured on both host shapes (`gateway run` under a systemd unit pinning the base root; `dashboard --open-profile <profile>`).
- #34 grammar-dialect-1 (#31) — Hermes Agent; review nits N1–N3 in b661496): `references/dialect.md` maps Anthropic's Claude Code dynamic-workflow JS grammar (agent/parallel/pipeline/phase/args/plain-JS glue/caps/worktrees) to our JSON graph with a filled DEVIATION JUSTIFICATION column per row, and `tests/fixtures/dialect/` (13 `.js` scripts + `.expected.json` verdicts) pins the constrained-subset import contract that #33 implements. Docs + fixtures only; no importer/exporter code.
- #35 publish-as-file (#32) — Hermes Agent: top-level `grammar: "wf/1"` accepted (absent = wf/1; unknown value refused listing the supported values), def_hash-neutral like `provenance`; `references/portable.md` convention + `examples/portable-review.workflow.json` walk-in with its digests pinned in the doc (`tests/test_portable_32.py`).
- #30 fix(runner,door): cross-container runner liveness + ancestor gate answers flow downstream — Hermes Agent. Runner correctness pair from feedback digest 20260929e (rows 91b9a3de, 00e46adb); both runner-internal, no desktop change, golden-solo EMPTY by construction. Companion door law (the probe-window admission retry): `run_state` publishes THE ONE liveness read (`runner_live`) and `act_wait` consumes it — two probes microseconds apart flip across a dying runner's kernel-released flock, which is what made `status` and `alive` disagree; the wait loop now re-attempts the respawn exactly for that shape (top said alive, now interrupted; 3 tries, 1 s throttle — the runner's own flock admission makes a double-spawn harmless). Rows:
  - 91b9a3de cross-container runner liveness (feedback digest 20260929e, recurrence
    of baa0088f19452326): our fleet runs runners in a sibling container on the SHARED
    `~/.hermes` volume with a separate pid namespace, so `os.kill(pid, 0)` in
    `runner_alive` reads a LIVE runner as dead and `status` reports `interrupted` /
    `next:[wait]` → the next `wait` spawns a SECOND runner over live children
    (the fb-squad false-interrupted incident, 20990101-000103-fixture). The kernel-enforced
    flock the runner already holds on `<run>/runner.lock` for its whole life is the
    ownership proof that survives pid namespaces: `runner_alive` is now
    `runner_lock_held(r) or _runner_pid_alive(r, pid_path)` — HELD ⇒ live, at every
    one of the door's call sites at once (status/next, the wait/stop/amend respawn
    guards, `list`), and the ORIGINAL pid-identity law (argv `wf.py run <id>` +
    effective-root match) is preserved verbatim as the fallback so a free lock or a
    foreign/crashed pid reads dead exactly as before. The probe takes the lock
    non-blocking and closes the fd (kernel releases), deliberately WITHOUT `O_CREAT`
    so a read sweep never litters historical run dirs. The fan-out ADOPTION path
    (`_verify_spawn_rec`, the sibling of the same pid-only pattern) is intentionally
    NOT relaxed: adoption runs inside the spawning runner's own namespace where the
    pid+skey-in-cmdline proof is verifiable — relaxing it would gut the PID-reuse
    guard. Tests: `test_cross_container_liveness_91b9a3de` (real peer-process holder,
    real-runner lifecycle end-to-end, mutation-controlled).
  - 00e46adb ancestor gate answers flow downstream (feedback digest 20260929e,
    spool 5ff2806f359c16a1): a go-gate's committed answer reached only the gate's
    DIRECT child (via the auto parent-injection loop), so a fresh verify two hops
    down graded a deliberate owner override as `C1 NOT met / authority UNVERIFIED`
    (fb-fix-030744bc). `build_inputs` now walks the node's transitive `after`
    closure and injects every ANSWERED ancestor gate's committed answer record
    (`gate_answer_valid` efp law, capped like any auto input, labelled
    `<id> (ancestor gate answer)`), so no downstream agent has to be told to read
    it. Fail-closed: a skipped / `on_skip:pass` gate has no `"answer"` key and
    injects NOTHING; ids already covered by an explicit `inputs:` ref or a
    direct-parent block are never duplicated. A solo graph with no released gate
    gains ZERO bytes here (golden-solo EMPTY holds by construction). Tests:
    `test_gate_answer_flows_00e46adb` (chain verify, no-duplication, skipped-gate
    fail-closed, explicit-coverage suppression, mutation-controlled).

## 1.1.0 — 2026-09-28 — bot-team features: optional `profile` / `requires` / `lane_key` / runs-root / provenance

Every feature is OPTIONAL: a no-team run (default profile, no `WF_RUNS_ROOT`) is byte-identical to 1.0.15 — proven by the frozen 1.0.15 suite pass-set plus a golden solo diff (`tests/golden_solo/v1.0.15.json`, EMPTY diff across six fake_hermes graphs) re-run after every lane merge. Stdlib-only backend; desktop imports frozen to `@hermes/plugin-sdk`, `react`, `react/jsx-runtime`. Sprint contract: F1–F5; F6 cut, F7 skill-side. Integrator Hermes Agent; lanes A–F built by agent children (git author `Hermes Agent`), one writer per file.

- F1 runs root + run identity (scaffold 0e8b1e8, Hermes Agent): ONE resolver `wfcommon.runs_root()` (`WF_RUNS_ROOT` if set, else `$HERMES_HOME/workflows`) replaces the four inline computations in door, runner, read model and dashboard; `runner_alive` compares the runner's EFFECTIVE root from `/proc` environ (legacy env reduces to the 1.0.15 `HERMES_HOME == r.parent.parent` check verbatim). `run.json` gains `dispatched_by`, `launch_root`, `team`, `lane_key`, `targets[]`, `graph_source` ONLY when derivable; solo default-profile key set == 1.0.15. Children receive `HERMES_WF_RUN_DIR` so `inbox` resolves without guessing the root. `source_digest(graph)` = sha256 over canonical nodes JSON (`graph_fingerprint` untouched).
- F2 profile-routed agent nodes — lane C read model (e43639c, Hermes Agent / lane C) + lane A runner (4a2f15b, Hermes Agent / lane A): `profile` on an agent node (node-level only, `{run.KEY}` rendered BEFORE validation) runs the child AS a named teammate profile — delegation, not isolation. Validation before any write/spawn: non-empty profile DIRECTORY with `config.yaml`, never `default`, and the TARGET-owned `<profile_home>/workflow_team.json` lists the launcher in `accept_from` (launcher identity from the door's own HERMES_HOME, never a graph arg). Runner spawns with `-p <profile>` under an env whitelist + `HERMES_HOME=<root>`, re-checks the target before Popen (deleted target → typed `error_class:"spawn"` `profile gone: <name>`, never a launcher fallback), records `profile_home` on node records and reads child metrics from the target's state.db. `node_facts` render the routed profile.
- F4 `requires` output preconditions — lane C validation + lane A schedule-time check: `requires:{"<ancestor>":["field","dotted.path"]}` on agent OR gate nodes; every key must be in the `after` closure, every path a non-empty string. At wave scheduling a missing OR null value commits the node `failed` with `error_class:"precondition"` (`output.missing` lists the paths) with ZERO spawns; the run fails on the existing failed/blocked path. Retry ladders never see it; a resume re-evaluates (supply the field via `amend`). 1.0.x `skipped` semantics untouched.
- F3 `lane_key` in-flight registry — lane B door (097b717, Hermes Agent / lane B): `run` gains optional `lane_key` (≤128) and `team` (≤64); `status` accepts `lane_key` as an alternative to `run_id` (never spawns). Registry `<runs_root>/lanes/<sha16>.json` written tmp+`os.replace` under a per-key `fcntl.flock`; while an UNFINISHED incumbent holds the key a second `run` is deduped (`{deduped:true, run_id, state, runner_live, needs_resume, last_event_ts, hint}`) — the incumbent is resumed via `wait`, never replaced; terminal `stopped` releases the key. Stored key must EQUAL the supplied key (mismatch → `lane_key hash collision`, never a cross-key dedupe). Entries append-only; keys global per runs root. `list` rows carry `lane_key`/`team` when present.
- F5 library provenance (opt-in) — lane B door: `save` gains optional `source` (≤200). `{owner, source, saved_at, source_digest}` is written into the library entry ONLY when `source` is supplied or the saving door runs under a named profile; a default-profile save without `source` writes the 1.0.15 bytes exactly. Top-level graph key `provenance` (closed key set). `library` rows show the fields only when present; `run from:<name>` stamps `run.json.graph_source`. Attribution only — nothing reads it to allow or deny.
- Desktop — lane D (3a4aa70, Hermes Agent / lane D): node card and panel show `as @<profile>` for routed nodes; solo trees render structurally IDENTICAL to the 1.0.15 baseline (`tests/test_11_ui_imports.mjs` snapshot + frozen import baseline).
- Fixtures — lane E (0a505ba, Hermes Agent / lane E; integrator fixes 4805b0e, 79ae59d): `tests/test_11_integration_*.py`, `tests/fixtures/11-*`, `tests/11-golden-solo.py` capture/compare, `tests/11-*` kill/resume harness (20 cycles), claim-crash wrapper, env-leak probe, throwaway consent profile. Counted matrix on the merged tree: liveness 8/8, cross-profile wait 3/3, validation negatives 4/4, env 2/2, spawn-race 1/1, SOUL 3/3, harvest-DB 2/2, kill/resume cycles 20/20, dedupe 3/3, boundary kills 3/3, concurrent claim 1/1, precondition 5/5, provenance 6/6+1+1.
- Docs — lane F (5a7e631, Hermes Agent / lane F): SKILL.md team paragraph; `references/grammar.md` (`profile`, `requires`, gate `requires`, top-level `provenance`); `references/operations.md` (lanes/dedupe, runs root + identity + TRUST BOUNDARY: a shared `WF_RUNS_ROOT` is common trust, same UID; team fields are provenance, never an ACL).

## 1.0.17 — 2026-09-28

- Landed via #5 (repo owner) — `release 1.0.17 — catalog sync + F5/F6 replay & run_context fixes`: public tree synced with the PR #4-reviewed catalog fixes (visible `composer.submit` gate answers, launcher-only `hermes_bin`, disclosure docs), the 1.0.16 guarded per-route reasoning validation, and the two review fixes below (F5 replay, F6 brace guard). Review round R8 flipped the `f0f154d5`/`v4_fixes` regression tests to any-rule-match and refreshed `graphify-out`.
- R10 replay fix (review of #4, F5): an unstamped (pre-1.0.12) node record whose hash matches BOTH historical fingerprint rules now loads as committed (`done`), not `pending`. Two rules agreeing on the same hash prove the definition is unchanged; the old unique-match rule re-spawned every pre-1.0.12 no-budget node (measured: 25 nodes, 8 runs flipped to `interrupted` over 166 real run dirs). Fail-closed is now zero matches — a real definition change and a budget amendment against an old-rule stamp both still invalidate. Old run dirs stop re-running after upgrade.
- run_context brace guard (review of #4, F6): a `{run.KEY}` value containing `{`/`}` bound into a fan-out goal or `items[].goal` is rejected at the door before any run write. The runner re-renders fan-out goals per item (`fmt_goal`), which would have interpolated the bound value a second time against item fields — contradicting the documented no-interpolation-of-substituted-values contract. Non-fan-out goals are unaffected (rendered once at launch).

## 1.0.16 — 2026-09-28

- fb b3c98b2a0518a8f0: the 1.0.15 rewrite dropped per-route reasoning validation for non-Codex routes, falling back to global levels and accepting anthropic `ultra`; it also crashed coreless hosts on Codex nodes. Restore `route_supported_efforts` with a guarded `codex_supported_efforts` fallback for older cores and guard every host import.
- 1.0.15: a served forbidden model now fails the fan-out parent and its `node.failed` event with `forbidden_model` even when quorum otherwise succeeds; per-item evidence remains typed and downstream is blocked. Reasoning validation uses the installed core's Codex effort function for Codex routes; non-Codex routes fall back to global levels (corrected above). Added credential-free A-door validation and historical fingerprint-run regression tests (dad50be002da89d5, f0f154d5dd80220c).
- Regression pin for f0f154d5dd80220c: budget-bearing, unstamped historical runs report done under the cross-rule reader already shipped in 1.0.12 (7deffc3); an era-A reader reproduces stale/pending. Separate run-shape locks keep both-rule ambiguity, unknown hashes, and genuine budget-bearing amendments fail-closed. Test-only coverage of the earlier fix; no runtime change for this row.
- 1.0.14: model law enforced. Every node commit (solo and per fan-out item) stamps the ACTUAL served model + billing provider from the child metrics onto nodes/<id>.json (`served_model`, `served_billing_provider`); an absent sessions row stays null (unknown, never forbidden). If the served model hits the forbidden set (graph `model_policy.forbidden_models` ∪ seat `workflows_forbidden_models`), the node/item commits `failed` with `error_class='forbidden_model'` and blocks downstream. Seat-floor submit rejection runs BEFORE model resolution so a seat-forbidden name reports field=model instead of being swallowed as unknown-model (fb dad50be002da89d5).
- 1.0.12: fingerprint rule provenance on new run, node, spawn, gate, and runner-exit records. Readers verify each stamped record against the current graph using its own known rule; unknown versions and ambiguous unstamped hashes fail closed. Historical no-budget unstamped commits may replay instead of skip; restart old in-memory readers after deployment (95d7010295d70102).
- 1.0.13: `workflow run from=<name>` accepts optional `run_context`: a non-empty string
  delivered to every first-wave agent (including gate-first/parallel roots), or a
  string map that resolves only explicit `{run.KEY}` in node goals, contexts,
  fan-out goals/item goals, and gate questions. Invalid/missing bindings fail
  before run creation. Resolution follows defaults, precedes persistence and
  fingerprinting; the shelved graph is unchanged. `/wf <name> [note]` now sends
  its note atomically as a string seed rather than a post-launch steer. A seed
  does not replace baked target literals: reusable graphs must contain explicit
  `{run.key}`, `{run.branch}`, `{run.argv}` binding points. Bound values persist
  in prompts and must not contain secrets (fb 4052d57719653b1a).

## 1.0.11 — 2026-09-27 — false when-gate defaults to prune (decorative-gate footgun closed)


- A false `gate.when` with omitted `on_skip` now prunes the gate and exclusively dependent descendants in both human and wait-gate paths; `gate.skipped` reports `prune` to match the saved status. Explicit `pass` still permits the arm, and explicit `prune` is unchanged (fb e4c98f6e550e3a90). This does not change explicit `on_skip:"pass"` in existing graphs, including `library/fb-fix.json` before publish.

- Desktop gate answers now resume the run's owner session through the public
  composer SDK as a visible turn; on older Desktop builds, the resume text is
  inserted for the user to send, or the UI asks for manual resume. No app DOM
  query or private composer event (per maintainer review on
  NousResearch/hermes-agent#122099, teknium1).
- The workflow tool no longer accepts `hermes_bin`; only operator plugin settings
  or `HERMES_WF_HERMES_BIN` may select the child launcher. Tool-arg attempts
  fail closed (per maintainer review on NousResearch/hermes-agent#122099).
- Document the detached runner's lifecycle and the stop-before-disable rule;
  align the documented Hermes floor and catalog metadata.


## 1.0.10 — 2026-09-27 — child work dir is writable under HERMES_WRITE_SAFE_ROOT

- A child's advertised durable work dir (`<run>/work/<node>[.<i>]`) is now
  writable when the runner's env carries a non-empty `HERMES_WRITE_SAFE_ROOT`:
  the runner appends the child's OWN work dir (nothing wider — never the run dir,
  `run/work`, or `$HERMES_HOME/workflows`). Unset/empty is left exactly as
  inherited (unrestricted). Previously children silently lost artifact writes
  (fb 625a3241cfcc9dee). Moots 2c639b96 (fb-fix children could not write
  findings). The TMPDIR half of ea743553 is untouched.

## 1.0.9 — 2026-09-27 — amend keeps committed routes only where they replay

- amend keeps committed nodes' baked routes only where the node replay-skips;
  edited/re-running nodes re-route on the current seat; a node's own tier target
  is a known model (fb 034849a23af94418)

## 1.0.8 — 2026-09-27 — quorum cancels never fire blind

- A fan-out straggler cancelled at an explicit `quorum` now states its output
  state AT THE KILL INSTANT: `cancelled: quorum already met — no output on disk
  at quorum moment` vs `— had output at quorum moment (log N bytes, workdir M
  files)` (snapshot dict `cancel_evidence` rides the record). The kill itself
  is unchanged (A5 opt-in intact); the SIGKILL freezes the capture, so the
  snapshot is faithful (fb a2d7f66443910813).
- Harvest-at-cancel: a cancelled straggler whose frozen capture carries a
  valid fenced answer keeps it (`harvest` + `item.harvested_at_cancel` event).
  Classification and quorum math untouched — error_class stays `cancelled`.

## 1.0.7 — 2026-09-27 — door quorum blurb matches the runner

- The `workflow` tool's graph-param description told authors fanout `quorum`
  "defaults to majority ... stragglers are cancelled" — the runner cancels
  stragglers ONLY when quorum is EXPLICIT; unset quorum waits for every item
  (grammar.md always agreed with the runner; the door did not). Door copy now
  states: quorum OPTIONAL positive int; with it set, once N items commit the
  still-running stragglers get `error_class: cancelled` and are excluded from
  the failure math; without it the fan-out waits for all. Pin test
  `tests/test_door_quorum_copy.py` (red-first) pins the registered string.
  fb 2f9653b1; lane 89d86c9 (red-first pin) + a874255 (copy) + 0c5c05e (graphify).

## 1.0.6 — 2026-09-26 — suite ledger resets; fanout grammar named

- `scripts/suite.py` no longer seeds `exits.json` from disk: each run resets the
  ledger (atomic `[]` seed via tmp+os.replace) so a re-run into a non-empty ci-out
  reports the CURRENT pass only — no more `TOTAL 120` citing the previous run's
  stale red rows. fb 3d2175e9.
- `references/grammar.md` now names the fanout closed set exactly
  `{items | items_from, goal, schema, quorum}` (matching the validator at
  wfcommon.py:68) and documents `fanout.schema` (per-item reply contract, same
  rules as node `schema`) — previously undocumented, authors had to guess.
  fb aa9a65e0.

## 1.0.5 — 2026-09-26 — preflight LIVENESS ping (warn-and-surface)

- A graph pinned to a live-but-quota-dead seat used to launch happily and die hours
  later at the FIRST child spawn (terminal transport failure after the fixed 5s/20s retry
  ladder); `model_preflight` proves resolution, not liveness, and the provider's
  `Retry-After` header never survived to the door. Now: one `wf-preflight-ping`
  auxiliary request (max_tokens=1, ~10s timeout, explicit provider+model, one
  attempt) per DISTINCT resolved route at run AND amend submit annotates the existing
  `routes` entries with `liveness=alive|dead|unknown` + `retry_after_s` (never
  fabricated) + scrubbed note, and dead routes append a repoint hint. STRICTLY
  fail-open: every exception path (timeout, non-core host, transient 5xx, fallback
  answered cross-route) maps to `unknown` and the run LAUNCHES — warn-and-surface,
  no blocking, no new door schema keys. Ledger 152be7f7; lane de228d5+b28254f;
  targeted 34/34, mutation-checked (revert -> 30 FAIL), suite 61/61.

## 1.0.4 — 2026-09-26 — manifest floor matches the fleet

- `requires_hermes` reverted `>=0.21.4` -> `>=0.21`: the CI-pin (09-25) raised the
  floor above the fleet image (0.21.3), so the plugin was silently SKIPPED at boot
  (`Plugin 'hermes-workflows' skipped: requires hermes >=0.21.4, running 0.21.3`)
  and the workflow tool vanished after the next serve restart. The CI pin stays in
  the workflow file; the manifest must only state the floor the stock `-Q`
  contract actually needs. Deploy lesson: after restart, prove
  `Mounted plugin API routes: /api/plugins/hermes-workflows/` in gui.log —
  `/api/health` 200 does NOT prove the plugin loaded.

## 1.0.3 — 2026-09-26 — the feedback fleet's four lane fixes

Merged from the feedback-triage commander's verified lanes (each:
adversarial-check ruling, mutation-checked targeted test, full suite green):

- **Deleted-cwd runner resilience (5c37b19)**: the runner degrades instead of
  dying ENOENT when a written-to dir is gone (deleted cwd, wiped `gates/`);
  spawn garnish and when-skip writes survive, respawn clean.
- **Live-orphan adoption (790c6ad)**: a respawned runner ADOPTS verified live
  fan-out children (pid alive + skey-title-in-argv) instead of re-spawning from
  zero — no duplicate item.started, deadline re-armed from adoption.
- **Fan-out own-goal drift guard (fb12da4)**: when `fo.goal` declares
  `{item.FIELD}` and an item bakes a sibling's value, a loud `item.goal_drift`
  event fires and the template render wins (warn-and-prefer-template ONLY,
  never fail-closed); dangling `{item.X}` placeholders warn at spawn.
- **Validator honesty (validator-duo)**: numeric-bound rejections name the
  offending value AND the cap (`max_turns 240 exceeds cap 200 (must be a
  number in (0, 200])`); the wait tool's 1800s clamp echoes a `timeout_note`
  instead of swallowing it. Pin-test guards the registered graph description.

## 1.0.2 — 2026-09-26 — the run watches itself

Designed by a 4-seat blind counsel (four anonymized seats), critic-voted, and built in 8
write-set lanes. Four overhauls, six additions — every one paid for by a deletion, zero new
verbs, zero new graph keys.

### Launching is showing (no agent control)
- A session-owned strip above the composer shows every run the focused chat launched,
  live, from the dashboard API — no hooks, no TTL, no transcript. Cron launches (no owner)
  show only in the pane. The `transform_llm_output`/`on_session_end` auto-card machine
  (~90 LOC + 2 hooks) is deleted; `provides_hooks` is gone from the manifest.
- The `::workflow{}` directive is now an agent-authored evidence PILL: one line, click to
  expand in place. The tool hands you the exact `card` line; paste it alone in the reply
  that launches or reports a run.
- KEY PAIRING (measured): `owner.session_id` is the runtime id (pairs with
  `host.state.focusedSessionId`); `owner.ui_session_id` is the desktop stored id (pairs with
  `host.state.focusedStoredSessionId`). The SDK exposes both atoms only under `host.state`
  (sdk/index.ts:665-697); reading them at the top level was the #23 render bug, fixed in
  the follow-up below.

### Explorer V2: one node truth, two readers
- `wfcommon.node_facts` is the closed record the panel AND `status` read: `error_class,
  attempts_log, final` (the child's last words), `log_path, prompt_path, efp, steer`.
- NodePanel replaces the Drawer: FACTS column + Log/Output/Prompt/Final tabs, default by
  status; live log tail (4 s, only while open); `unknown` for absent, never zero.
- New read-only route `GET /runs/{id}/nodes/{nid}/log` (contained tail-seek). The
  partial-output drop in `_view` is fixed.

### WORKFLOWS beside SESSIONS | BOTS
- Top-level pane tab (the hermes-bots dock pattern), grouped NEEDS YOU / RUNNING / DONE
  with the one act-on fact per row; `WORKFLOWS · n` title is the sole live count.
- Deleted: the sidebar nav row, the status-bar LiveChip, the hand-rolled runs column.

### Archify: no (verdict + evidence), SMIL for candy
- Edges leaving a running node animate; one fan-stack implementation.

### Additions
- The prompt as sent is durable at `logs/<id>.a<n>.prompt.md` — "what did my child get?"
  is one file read; the `<prompt>` redaction and tempfile dance are gone.
- Failed/partial nodes ship their facts (last words, attempts, paths) in `status`; no
  detail:full + tail dance.
- Every `status`/`wait` ends with `next`: release/wait/amend rows derived from state, or [].
- Children start in a durable `<run>/work/<node>/` cwd — the deleted-cwd crash class dies;
  the write-first law moves from three doc homes into the spawn CONTRACT.
- Fan-out without `quorum` waits for ALL items (stragglers cancel only on an explicit
  `quorum`); the commit threshold is unchanged — partial credit survives.
- budgets.md shrinks to the `shape` presets the door already bakes; a test locks doc==code.


## 1.0.1 — 2026-09-25

Measured against 80 runs / 64 postmortems: 30.6 % of failures died at 0 s on a route or
grammar mistake, 50.8 % were untyped deaths, and authors wrote the same boilerplate in half
of all graphs. Every item below is a fix for something the census counted.

### The door validates from lists
- `(model, provider, reasoning)` validated against the seat catalog at `run`/`amend`;
  `provider` inherited from a provider-qualified alias; `reasoning` validated per route with
  the supported list and nearest level in the error; near-miss model suggestions.
- Full-graph submit validation: unknown keys per node type, `when` syntax, gate vocabulary.

### Deaths become outcomes
- `error_class` on every `node.failed` from a closed set: typed turn-cap deaths
  replace the old `max_turns` classification, `schema` replaces `no_json`; new
  `early_death`, `unresolved_model`, terminal transport failures, `incomplete_work`
  and `graph_invalid` classifications. Exact error-class names: [operations](references/operations.md).
- Harvest-on-death: a child that dies after printing a valid fenced answer is committed as
  `status: partial`; downstream runs on it; the death cause stays as `error_class`.
- Bounded auto-retry: transport, early-death, turn-cap and timeout failures with tool progress
  get exactly one re-drive with a machine resume preamble (`node.retry`); permfails never.
- Stop ≠ failure: `cancelled` is excluded from quorum and failure math; a stopped run reads
  `stopped` and `wait` re-drives the cancelled work.
- Child liveness: no output within 120 s of spawn → `early_death`; `last_tool_at`/`idle_s`
  surfaced for live nodes. Extend-not-kill: a child still writing at the wall gets one 50 %
  extension (`node.extended`).

### The graph carries less
- Graph-level `defaults:{schema, timeout, max_turns, reasoning, provider, model, context}`.
- `shape: recon|build|review|publish` fills budgets from measured p95 presets.
- Schema-derived reply contract written by the runner; last-balanced-object extraction on
  noisy stdout. Authors stop writing contract prose.
- Direct parents' outputs auto-injected under `## Inputs` (8 KB cap per parent).
- `fanout.goal` optional; quorum defaults to a majority; stragglers cancelled at quorum.
- `echo` node type commits a constant with no spawn.
- Gate `default_option` + `hold_timeout`: parks at zero tokens, auto-releases or logs
  `gate.expired` once and keeps holding.

### Operator surface
- The inline card is registered by `run`, `wait` and `status`; `card_rule` prose is gone.
- Steer honesty: `steer.queued/baked/consumed` events; per-node counts in `status`.
- Budget keys (`max_turns`, `timeout`, `run_budget`, `shape`) leave the node fingerprint:
  raising a wall no longer invalidates committed work.

## 0.9.0 — 2026-09-24

### Added
- Boolean is accepted as an output schema type, so a node can contractually return a
  simple yes/no verdict (pre-validation whitelist plus runner-side validation).
- Submit-time model/provider preflight: a graph whose node routes to a dead or unknown
  seat alias is rejected at submit, after the route table and before the first wave
  spawns anything.
- Per-shape budget recipes reference (`references/budgets.md`) with an authoring-skill
  pointer, distilled from measured runs (42 completions vs 9 timeout deaths).
- Every `node.failed` event now carries typed fields — `error_class` and `attempts` —
  so a parent agent reads failure facts instead of inferring them from an exit code
  and prose.
- B1 cooperative steer: a running child can pull late steering itself via the
  `workflow` tool's `action="inbox"`. Steering text is baked per-spawn with a
  high-water mark and a delivery cursor; the read model exposes the evidence.
- Transcript card delivery is kept honest across held-launch replays: the auto card
  survives past blank or interrupted final turns instead of being dropped.
- Fan-out stacks can expand: the stack badge toggles the stack open into per-item
  cards on the canvas.

### Changed
- `status` and `wait` are compact by default: mid-run payloads carry output pointers
  instead of full bodies, `detail: "full"` opts in, and terminal (finished) payloads
  are always full.
- Canvas wrap law: depth columns fold into width-fitted bands, and backwards
  band-to-band edges route through an orthogonal gutter instead of slicing cards.
- Steer is truthful about liveness: steering a finished (terminal) run or node is
  refused honestly rather than quietly accepted.

### Fixed
- Metrics guards: torn metric objects can no longer crash the desktop views
  (item chips, item detail, mini-graph, timeline, run header), and a missing
  `api_calls` count renders as `unknown` rather than `0`.
