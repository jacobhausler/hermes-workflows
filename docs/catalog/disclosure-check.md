# Disclosure verification — clause-by-clause evidence

Verification of the catalog submission disclosure for `hermes-workflows`
(fix for NousResearch/hermes-agent#122099). Every clause below is checked
against the source at this commit. Every `file:line` cite below was re-read and
re-pinned at the 2.9.7 release cut (after main's #169, #170, #171, #172 and #173); AGENTS.md
4d requires that at each release cut.

**Verdict: verified — with three corrections to earlier text.**

1. An early draft said the plugin makes "no network calls of its own". That is
   misleading: the run/amend submit path pings each distinct explicitly pinned
   route through Hermes' core auxiliary client, and child agents make provider
   calls (section 5).
2. The text up to 2.8.3 said the plugin does no credential-store reads. That
   was wrong for 2.7.3 through 2.9.1: when a seat named providers, the submit
   path read core's credential pool, OAuth state and two vendor CLI logins to
   learn which providers were signed in. That reader is removed;
   the submit path now asks Hermes's own `list_authenticated_providers` call
   from a killable child process (time-bounded to 5 s, killed and reaped on
   timeout, at most once per launch) and keeps provider names and model-id
   shapes only. The plugin itself opens no credential file, credential pool or
   auth state (section 5).
3. 2.9.0 added the `exec` node type; 2.9.2 routes every exec command through
   Hermes' approval gate at launch and restricts its environment (section 3).
   Under `approvals.mode: off` Hermes does not prompt: the door records a policy
   approval (`decision: approved`) with no person asked, and the row has no
   provenance field that distinguishes a person's answer from a policy approval.

The catalog PR body must quote the corrected text below.

## 1. Detached runner

> "each `workflow run` starts a detached `wf.py run <id>` process, independent
> of the originating session and gateway; disabling the plugin does not stop an
> already-running process."

- Verified (#8, caller-tree escape): the door spawns the runner DAEMONIZED
  through a transient double-fork hop — `Popen([sys.executable, "-c", <hop>,
  wf.py, "run", <run_id>, <ready_fd>], stdin=DEVNULL, start_new_session=True)`;
  the hop forks the real `wf.py run` in its own session (`setsid`) and exits at
  once, so the runner leaves the caller's process tree before the tool call
  returns (`_spawn_runner`, `_DAEMON_INTERMEDIATE`). The admitted runner stamps
  its own `wf.pid` at flock admission (`wf.py ready_stamp`) and announces it on
  the door's ready pipe; the door never writes `wf.pid` (it may return the
  observed pid). No plugin-disable kill hook exists: `register()` registers
  the skill, the tool, the `/wf` command and hooks — advisory, except
  `pre_tool_call`, which can refuse a workflow child's tool call — none of them a
  plugin-disable kill hook; `plugin.yaml` `provides_tools` lists only
  `workflow`.
- Claim boundary (verified limitation): double-fork + `setsid` changes parenting
  and session, NOT cgroup membership. A cleanup that kills by process-tree
  membership (the process_registry completion sweep; a service's process-tree
  SIGTERM) no longer reaches the runner; a cleanup that kills by unit-cgroup
  membership (e.g. an ExecStopPost SIGKILL over the gateway unit's cgroup on
  restart) still reaches caller, runner and children alike. Surviving an
  enclosing service/cgroup cleanup is out of scope for this claim.
- A run ends at a graph boundary (`held`/`done`/`failed`/`stopped`) or on
  `workflow stop`: the door writes `stop.request` (`act_stop`,
  `__init__.py:8487-8534`, write at 8506), the runner's stop watcher sees it and
  killpgs every registered child group (`wf.py:17677-17723`, killpg at
  17709), and the stop Event is re-checked at every boundary
  (`wf.py:17762-17892`, stop branch at `17804-17869`, killpg at 17837) and at the launch instant of every agent spawn
  (`wf.py:12542-12546`, `wf.py:12593-12600`). An `exec` command already running
  is not in that child registry: it ends on its own or at its `timeout`
  (300 s at most).
  For canonical turns the gateway owns (worker processes), the door also dials
  the gateway's canonical cancel after the OS cleanup and names every turn it
  could not end (`_gateway_cancel_suffix`, `__init__.py:7274-7371`, called from
  `act_stop` at `8517`; since 2.9.7 that suffix dials the RUN's seat home —
  run.json `launch_home`, else this door's own home — taken once at
  `__init__.py:7288` from `_run_seat_home`, `__init__.py:7177-7189`, so a door
  serving a shared runs root cancels the gateway the run belongs to); a turn with no durable session link is reported
  unresolved, never claimed stopped. A turn the cancel pass left running is
  followed by the two-minute watchdog tick (`_follow_turn_cancels`,
  `runner_watchdog.py:459-583`; record `wfcommon.record_turn_cancel_follow`,
  `wfcommon.py:14410-14484`), fenced to the generation the stop saw, until the
  turn has ended or 15 minutes pass (`wfcommon.py:14272`). Each outcome the
  follow-up proves over is written back to that cancel report
  (`wfcommon.turn_cancel_settle`, `wfcommon.py:14221-14265`, called at
  `runner_watchdog.py:539` from the state.db read and `561` after a gateway
  dial), so `status` stops naming a turn once it has
  ended; the list is otherwise read from the last saved report
  (`__init__.py:6117-6119`).
- Qualification kept honest: host shutdown or a process supervisor can still
  kill the detached runner. Where core cron is available, the accepted-launch
  watchdog (`hermes-workflows-tick`) is armed best-effort and idempotently and
  can automatically revive eligible interrupted runners (unfinished runs with
  no verified live runner); explicit `wait` remains the fallback, not an
  external scheduler.

## 2. Agent-child argv and environment

> "Each agent node launches an operator-configured `hermes chat --query-file
> … --oneshot -Q …` child, with optional routing/budget flags and a copy of
> the runner environment plus workflow IPC variables."

- Verified: base argv `[…, "chat", "--query-file", <prompt>, "--oneshot",
  "-Q", "--source", "workflow"]` at `wf.py:12019` (with a leading `-p <profile>`
  when the node names a teammate); conditional
  `--continue/--create-if-missing` at `wf.py:12032-12033` and `-m`/`--provider` at
  `wf.py:12084-12085`. A `mode: "single_call"` node adds `-t ,`, the CLI's empty
  toolset selection (`wf.py:12024-12025`, `wfcommon.py:2642`).
- Four flags ride only when the child CLI's `chat --help` probe succeeds and
  its exact help table lists them: `--display-title` (`wf.py:12057`),
  `--max-provider-requests` (`wf.py:12063-12081`), `--managed`
  (`wf.py:12206-12207`, the probe-gated decision `_managed =
  _child_managed_requested(meta)` at `wf.py:11934`, made before the prompt is
  assembled) and `--in <node work dir>` (`wf.py:12221-12223`).
  `--managed` and `--in` are the default when the CLI advertises them;
  `WORKFLOW_CHILD_MANAGED=0` is the only off value (that off-switch skips the
  probe and keeps the pre-managed argv byte-identical), and probe death fails
  open to the in-process argv. A managed child's first order (the prompt) also
  states the steer order and carries the per-spawn steer token (`_steer_token`,
  `wf.py:11935-11937`, appended at `wf.py:11971-11972`; `wfcommon.steer_order_note`,
  `wfcommon.py:10277`), which the steer hook reads back (section 5); the token is
  written only into that spawn's prompt file and never enters events, the spawn
  log, status or the inbox.
- The creation flags `-m`, `--provider` and `-t` are dropped from the argv when
  this spawn resumes a titled session the runner already created, because that
  session has already fixed them (`wf.py:12130-12173`, `wf.py:5244-5245`).
- `--max-turns`/`--reasoning` are never built. An authored `max_turns` is an
  advisory cue: the runner sends the child one "budget left" line shortly before
  the cap (`_budget_cue_inject`, `wf.py:4524`, called at `12858-12860`); the core
  session policy owns its own turn cap. `timeout` bounds the runner's wait on the
  child, not gateway-side requests. The retired `run_budget`/`toolsets` graph keys
  have no argv face at all.
- Environment: `dict(os.environ, HERMES_HOME=…, HERMES_QUIET_TURN_REPORT_FILE=…,
  HERMES_WF_STEER_* IPC, HERMES_WF_RUN_ID, …)` at `wf.py:12247-12280`; optional
  `HERMES_WRITE_SAFE_ROOT` extension at `wf.py:12291-12301`; spawn with
  `env=env, cwd=<child work dir>, start_new_session=True` at `wf.py:12649-12652`.
  A node that names a `profile` gets a short allow-list instead of the full
  copy, so the launcher's provider keys are not forwarded (`wf.py:12335-12345`).
- The launcher comes ONLY from operator-controlled sources — owner setting
  `hermes_bin`, env `HERMES_WF_HERMES_BIN`, PATH resolution and
  install-location candidates (`wfcommon.py:1369-1407`) — never from tool
  arguments: the tool schema has no
  `hermes_bin`, and a caller that still passes it is dropped in silence as one of
  the retired-and-inert keys (`__init__.py` `_ACTION_INERT_KEYS`) exactly as 2.7.x
  dropped it — the value is unreachable from the launch path, covered by
  `tests/test_launcher_config.py`.

## 3. Machine gate `wait.until_argv` and `exec` nodes

> "A graph-authored gate `wait.until_argv` executes a fixed argv command
> without a shell directly in the runner, outside Hermes tool approval. A
> graph-authored `exec` node runs a fixed argv command without a shell only
> after an approval gate answer bound to that exact argv, cwd, environment
> variable names and stdin; the runner re-verifies the approval record and
> fails the node closed otherwise. Under `approvals.mode: off` Hermes does not
> prompt: the door records a policy approval (`decision: approved`) with no
> person asked, and the row carries no provenance field that distinguishes a
> person's answer from a policy approval. The approval is bound to the command
> text, not to the program's bytes: a program file that is replaced after the
> approval runs with its new content, and a process of the same user could
> forge the approval record, as with Hermes' own terminal approval."

- Gate, verified: validation requires a non-empty argv LIST, never a shell string
  (`wfcommon.py:9308-9354` `wait_spec_ok`); execution is
  `_aux_run(w["until_argv"], timeout=budget, cwd=str(run), env=<probe env>)`
  in-process at `wf.py:17047-17049` — a `subprocess.run`-shaped helper that
  opens no shell and runs the probe in its own group (`wf.py:9120-9167`).
- `exec` node, verified (new in 2.9.0; approval added in 2.9.2): the same
  argv-list rule and the same check that the program lives under a stable
  install root (`wfcommon.py:3953-3962`, `argv_residency` at
  `wfcommon.py:9085`); `cwd` and `read_file` must stay inside the run directory
  (`wfcommon.py:9148`, validated at `wfcommon.py:3945-3995`, re-checked at run
  time at `wf.py:16190-16195` and `wf.py:16243-16252`). The command is a plain
  `Popen(argv, …)` in its own process group with `env=child_env`
  (`wf.py:16202-16205`), bounded by `timeout` (default 60 s, at most 300 s,
  `wfcommon.py:2273-2274`).
- Exec approval, verified (new in 2.9.2): the door gate `_gate_exec_approvals`
  (`__init__.py:5234-5331`) builds a descriptor per exec node (kind, exact
  argv, cwd, sorted env NAMES, stdin sha256 — `wfcommon.py:9178-9200`) and asks
  once per distinct hash through `approval.gate.request_tool_approval`
  (fallback `tools.approval`, both lazily guarded at
  `__init__.py:5167-5212`; an unavailable/raising gate fails closed). The
  reason text shows argv, cwd, env NAMES and the approval hash — never env
  values; no `check_dangerous_command` call is used (that entry point
  auto-approves a plain non-interactive process: `tests/test_exec_approval_core_contract.py`
  pins manual-no-context blocked vs. check-dangerous approved). Approved rows
  land in `<run>/approvals.json` before `graph.json`
  (`__init__.py:5730`; atomic helper `wfcommon.py:9262-9267`, fsynced in the
  durability proof at `__init__.py:5586-5589`); `act_run` calls the gate
  (`__init__.py:5471`), `act_amend` asks only the delta before its write
  lock (`__init__.py:8279-8284`, rows written before `graph.json` at
  `__init__.py:8309`), and `dispatch` shares one approval across its items
  (`__init__.py:9185`).
- Runner enforcement: `_exec_run` (`wf.py:16148`) calls
  `wfcommon.exec_approval_ok` before any Popen (`wf.py:16166-16202`); a missing
  or non-matching row commits `failed` `precondition` naming the command and
  the amend/relaunch path, with no spawn and no side effects. That covers a run
  admitted before this gate existed, a resumed run whose rows are gone, and a
  `graph.json` edited on disk after approval (`tests/test_exec_approval_runner.py`).
- Child environment, verified (new in 2.9.2): `exec_child_env`
  (`wfcommon.py:9217-9239`) returns ONLY the fixed list `PATH, HOME, TMPDIR,
  LANG, LC_ALL, TZ, HERMES_HOME, HERMES_WF_RUN_DIR, HERMES_WF_RUN_ID`
  (`wfcommon.py:2264-2265`, the two run pins always set to this run) plus the
  node's declared `env` names (`exec.env` nested floor `2.9.2`,
  `wfcommon.py:4484`; validated at `wfcommon.py:3987-3995`). A declared name
  absent at the door refuses launch (`exec_env_missing`); absent at the runner
  fails the node `precondition`. Runner-environment secrets never reach the
  command (pinned by the `/usr/bin/env` leg in `tests/test_exec_approval_runner.py`).
  This is a variable policy plus an approval gate over the sanctioned door
  paths, not a sandbox. What the approval cannot do, stated plainly (what the
  review found): it is bound to the command text (argv, cwd, declared env names
  and stdin hash), not to the program's bytes — a program file that is swapped
  after the approval runs with its new content (a bare PATH name under the
  writable stable root: the runner looks it up again at run time); a process of
  the same user could forge the `<run>/approvals.json` record, the same limit
  as Hermes' own terminal approval; and `approvals.mode: off` bypasses the
  prompt — the door records `decision: approved` with no person asked, and the
  row (`node_id`, `hash`, `argv`, `cwd`, `env`, `stdin_sha256`, `approved_at`,
  `rule_key`, `decision`) has no provenance field that tells a person's answer
  from a policy approval.
- `wait.until_argv` is NOT gated in 2.9.2: the descriptor helper is
  kind-generic, but enforcing until_argv needs a migration of live run graphs,
  direct-run tests and the external re-executors (deferred; section 5 caveat).
- Neither gate nor exec passes through the terminal tool's command guard; exec
  passes Hermes' approval gate as described above, while the graph author
  remains the trust boundary for `until_argv` — flagged explicitly for reviewers.

## 4. State location

> "Run state is stored under `$HERMES_HOME/workflows/`."

- Verified: `runs_root()` resolves owner `settings.runs_root` > `WF_RUNS_ROOT`
  > `$HERMES_HOME/workflows` (`wfcommon.py:1683-1688`; the same resolver serves
  the runner and the dashboard read model, `dashboard/plugin_api.py:37-40`);
  the clause names the default location.

## 5. Network, cron, credentials — the corrected clause

> "The plugin arms exactly one self-terminating core cron watchdog
> (`hermes-workflows-tick`, `no_agent` — armed best-effort and idempotently on
> accepted launches where core cron is available, deleted by the tick itself
> once no run stays active). It can automatically revive eligible interrupted
> runners, with explicit `wait` as the fallback. Wakes, steers and stops use the
> native local gateway paths (core's gateway client or the gateway's local
> control socket); if native admission is unavailable, the one outbound HTTP
> request the plugin builds itself is a wake fallback POST to core's configured
> api_server (loopback by default). Provider liveness pings and catalog reads go
> through Hermes' core auxiliary client's own network path, not a plugin-built
> request. The plugin opens no other network connection of its own. Submitting a
> graph may ping each explicitly routed model through Hermes' core auxiliary
> client, and may ask Hermes's `list_authenticated_providers` call which
> providers are signed in; that call runs in a killable child process bounded to
> 5 s and at most once per launch, is killed and reaped on timeout so no probe
> work continues after the read returns, an answer that is slow or unavailable
> is treated as unknown and never refuses a launch, and the plugin keeps
> provider names and model-id shapes only without reading any credential file,
> credential pool or auth state itself. Child agents may make provider/tool calls with
> the inherited environment, Desktop uses the Hermes plugin REST API, gate
> commands inherit the runner environment (until_argv), and `exec` commands
> receive only a fixed short environment list plus names the node declares,
> after an approval gate answer."

- Wakes, steers and stops: the native local gateway path is core's own client,
  `hermes_cli.gateway_client.connect_gateway` (`wake_native.py:96-102`).
  Since 2.9.7 the door's run-scoped verbs (the stop/kill cancel dial, the steer
  push and its state.db session fence) resolve the RUN's seat home
  (`_run_seat_home`, `__init__.py:7177-7189`) instead of the calling process's
  home, so a shared runs root keeps them on the gateway the run belongs to.
  A steer
  the gateway refuses for a worker process (`unsupported_control`) travels as
  one addressed line in the run's `inbox.jsonl` (`__init__.py:7577-7591`) and
  the plugin's own `transform_tool_result` hook (registered at
  `__init__.py:10863`) appends it at the worker's next tool call
  (`_steer_tool_boundary`, `__init__.py:9940-9978`, called at `10006`): it
  presents a line only under the token-bearing `[WORKFLOW STEER ...]` marker
  minted for that spawn's own first order (section 2), quotes marker lookalikes
  in the tool payload, and fails closed without the token — a run-directory
  file, no network connection; a line for an ended spawn is logged
  `steer.not_delivered` (`__init__.py:9908`). Ending a
  finished run's leftover child turn may also use the gateway's local control
  socket (`wf.py:10592-10626`). The only HTTP request the plugin builds itself —
  distinct from the provider ping/catalog reads that ride the core auxiliary
  client's network path below — is the fallback wake POST to core's
  api_server at its configured host — loopback is the default, not a destination
  restriction: `wfcommon.py:1263-1292` (`wake_http_endpoint`) reads
  `platforms.api_server.host` / `API_SERVER_HOST` and its key, and only
  normalizes wildcard binds. The runner sends it at `wf.py:1442-1457` with a
  no-redirect opener (`wf_notice.py:415-420`); the busy-owner notice spool sends
  the same POST at `notice_spool.py:697-713`. It fires when native admission is
  unavailable and for owner platforms that never enter native admission
  (`wf.py:1401-1441`). Zero `fetch(` in
  `desktop/plugin.js`/`dashboard/plugin_api.py`, zero `requests` imports —
  verified by grep at audit time.
- Auxiliary liveness ping: soft-imported `agent.auxiliary_client.call_llm`
  (`__init__.py:1568-1572` `_import_call_llm`) with `max_tokens=1`
  (`__init__.py:1771-1775` is the one in-process call; `__init__.py:1666-1693`
  and `1718-1761` are the same call in the Hermes venv's Python when the serving
  process has no core). `_route_liveness_ping` (`__init__.py:1823-1856`) sends
  one per distinct explicit (provider, model) route and runs on the shared
  run/amend submit tail (`__init__.py:5428`, `__init__.py:8168`). A ping that
  answers also reads that provider's model list through core
  (`__init__.py:1626-1646`). Two more cases ping: checking whether a model marked
  out of quota has recovered (`__init__.py:2196-2197`) and trying the operator's
  configured substitute routes when a pinned route is dead
  (`__init__.py:2020-2041`). All of it uses the core client, i.e. core's network
  path and seat configuration.
- Credential evidence: when the seat's config names providers, the submit path
  checks an author's `provider` claim against the providers core can use
  (`_provider_unrouted_claims`, `__init__.py:2475-2569`). It gets that list from
  Hermes's names-only `list_authenticated_providers` call, imported only inside
  the killable probe child (`cred_probe_child.py:23-40`) launched by
  `_probe_hermes_provider_rows` (`__init__.py:2311-2370`) and bounded by
  `_CRED_CATALOG_TIMEOUT_S` (5 s), at most once per launch
  (`_credential_catalog_launch`, `__init__.py:2285-2299`). The child writes only
  provider slugs and model-id lists, exits immediately after the answer, and on
  timeout is killed as a process group and reaped before the read returns, so no
  Hermes work, credential-file open or HERMES_HOME write outlives the call.
  Timeout or failure yields `_CRED_CATALOG_UNAVAILABLE` provenance
  (`_credentialed_provider_catalog`, `__init__.py:2373-2434`) and the launch is
  not refused. Only provider slugs and each row's model-id shape leave that
  function; no key or token is read, returned, logged, or written, and no
  credential file, credential pool or auth state is opened by the plugin. Children inherit the runner's environment
  (`wf.py:12247`; the shorter list for `profile` nodes is in section 2), and ping
  error notes are key-redacted (`_PING_KEYISH`, `__init__.py:1566`; `_ping_note` at `1595-1604`, used at `1797`; subprocess note redaction at `1753`).
  `exec` commands do NOT inherit it: 2.9.2 passes only the fixed env list plus
  node-declared names (`wfcommon.py:9217-9239`), and env values never enter
  `graph.json`, the approval row or the prompt (section 3).
- Watchdog tick cron: ONE core cron job keyed by name (`cron_bridge.py:49`
  `TICK_NAME`), `no_agent=True`, `prompt=None` — the job's stdout is its result;
  it wakes no agent. Arming is best-effort and idempotent, find-then-create at
  the accepted-launch tail (`__init__.py:4897-4918` `_arm_from_launch`, called
  at `5509` and `5517` → `runner_watchdog.py:110-117` →
  `cron_bridge.py:185-204` `ensure_tick`), and runs only where core cron is
  importable: a failed arm never fails a launch, and a core-less host degrades
  to `armed:false` so explicit `wait` remains the revival fallback. The job runs an
  argument-free bash shim under `$HERMES_HOME/scripts/` that execs
  `wf.py tick` (`cron_bridge.py:147` `write_shim`, `wf.py:20485-20490`). Cadence
  `every 2m` by default (`cron_bridge.py:50`), overridable by
  `WF_TICK_SCHEDULE` env or config `workflows.tick_schedule`
  (`cron_bridge.py:100-137`). The tick body automatically revives eligible
  interrupted runs (pending or interrupted with no verified live runner; a red
  admission door defers the respawn to the next tick), re-arms while any run
  stays active or a cancel follow-up is pending, and deletes the job itself at drain — deletion, never disable
  (`runner_watchdog.py:660-661`, `cron_bridge.py:207-218` `teardown_tick`). Between
  runs there is no job row to fire: zero idle wakes is structural, not a polling
  promise. A host without core cron degrades to `armed:false`
  (`cron_bridge.py:76-90`) and explicit `wait` remains the fallback.
- Desktop talks only to the plugin's own dashboard API through the SDK
  (`desktop/plugin.js:9536` — `ctx.rest`); no direct HTTP.

## 6. Desktop gate answer (maintainer ask #122099, teknium1)

> Session-addressed visible SDK submit; `insertText` draft fallback; fail
> closed with an informational toast; no document composer lookup and no
> private composer event.

- RETIRED (bd_2026-11-13-qri, owner doctrine "never nudgeOwner"): the
  composer submit/insertText chain and its five toast variants were deleted
  with no compat shim. The gate answer is now recorded through the same
  `_release_core(ui=True)` path and the surface becomes a durable receipt
  with a `View exact gate` toast/receipt action that only selects the run's
  record (no hydration, no submit, no resume). The audit above stands as the
  historical record of the shipped-then-retired contract.
- Grep-verified at audit time (historical): zero `document.`, zero
  `querySelectorAll` outside the component's own `el` subtree, zero
  `window.dispatchEvent`,
  zero `hermes:composer-submit`, zero `localStorage` writes, in the gate
  path.
- Behavior test (current): `tests/test_composer_owner.mjs` — the host spy
  proves zero composer submit/insert/openSession calls across held,
  no-options, pending, saved, and ok:false-as-error flows; same-run
  exact-gate View identity and focus restoration included. API-door leg:
  `tests/test_gate_answer_flows_00e46adb.py` (invalidate-before-read,
  `_ui:true` read-back, duplicate/stale refusal, zero resume events).
