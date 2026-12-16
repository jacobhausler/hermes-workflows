# Disclosure verification — clause-by-clause evidence

Verification of the catalog submission disclosure for `hermes-workflows`
(fix for NousResearch/hermes-agent#122099). Every clause below is checked
against the source at this commit; `file:line` cites are exact at audit
time; the cites below were re-pinned and re-read against the v2.8.0 tree
(the 2.8.0 release adds starter graphs and documentation only; core code lines are
unchanged from v2.7.3), and the last full re-pin before that was the v2.1.1
cut. The 2.8.1 patch release adds bug fixes, optional core patch files and
documentation; its line cites were not re-pinned, so trust the clause, not the
line number (AGENTS.md 4d requires re-pinning at every release cut).

**Verdict: verified — with one correction.** An earlier draft disclosure said
the plugin makes "no network calls of its own". Unqualified, that is
misleading: the run/amend submit path issues one provider liveness ping per
distinct explicitly-pinned route through Hermes' core auxiliary client, and
child agents make provider calls with the inherited environment. The
corrected disclosure text (below) is what the catalog PR body must quote.
No other clause needed correction.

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
  the skill, the tool, the `/wf` command and ADVISORY hooks — none of them a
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
  `workflow stop`: the door writes `stop.request` (`__init__.py:7457-7481`,
  write at 7477), the runner's stop watcher consumes it and killpgs every
  registered child group (`wf.py:16382-16430`, killpg at 16419-16423), and
  the stop Event is re-checked at every boundary and before every spawn
  (`wf.py:10178`, `wf.py:11386-11405`).
- Qualification kept honest: host shutdown or a process supervisor can still
  kill the detached runner; interrupted runs resume via an explicit `wait`
  (respawn), not an external scheduler.

## 2. Agent-child argv and environment

> "Each agent node launches an operator-configured `hermes chat --query-file
> … --oneshot -Q …` child, with optional routing/budget flags and a copy of
> the runner environment plus workflow IPC variables."

- Verified: base argv `[…, "chat", "--query-file", <prompt>, "--oneshot",
  "-Q", "--source", "workflow"]` at `wf.py:11111` (with a leading `-p <profile>`
  when the node names a teammate); conditional
  `--continue/--create-if-missing` at `wf.py:11117`, `--display-title` at
  `wf.py:11141`, `-m`/`--provider` at `wf.py:11149-11150`. Since the est-2fdpl
  port (v2.1.1) the creation pairs are NEVER stripped on the resume shape;
  `--max-turns`/`--reasoning` are never built (runner-side caps, SLIM-30 WP-10);
  the retired `run_budget`/`toolsets` keys have no argv face at all.
- Environment: `dict(os.environ, HERMES_HOME=…, HERMES_QUIET_TURN_REPORT_FILE=…,
  HERMES_WF_STEER_* IPC, HERMES_WF_RUN_ID)` at `wf.py:11288-11321`; optional
  `HERMES_WRITE_SAFE_ROOT` extension at `wf.py:11326-11337`; spawn with
  `env=env, cwd=<child work dir>, start_new_session=True` at `wf.py:11683-11687`.
- The launcher comes ONLY from operator-controlled sources — owner setting
  `hermes_bin`, env `HERMES_WF_HERMES_BIN`, PATH resolution and
  install-location candidates (`wfcommon.py:1014-1053`) — never from tool
  arguments: the tool schema has no
  `hermes_bin`, and a caller that still passes it is dropped in silence as one of
  the retired-and-inert keys (`__init__.py` `_ACTION_INERT_KEYS`) exactly as 2.7.x
  dropped it — the value is unreachable from the launch path, covered by
  `tests/test_launcher_config.py`.

## 3. Machine gate `wait.until_argv`

> "A graph-authored gate `wait.until_argv` executes a fixed argv command
> without a shell directly in the runner, outside Hermes tool approval."

- Verified: validation requires a non-empty argv LIST, never a shell string
  (`wfcommon.py:7251-7286` `wait_spec_ok`); execution is
  `_aux_run(w["until_argv"], timeout=budget, cwd=str(run), env=<probe env>)`
  in-process at `wf.py:15819-15822` — a `subprocess.run`-shaped helper that
  opens no shell and runs the probe in its own group (`wf.py:8552-8570`). It
  does not pass through Hermes tool approval; the graph author
  is the trust boundary — flagged explicitly for reviewers.

## 4. State location

> "Run state is stored under `$HERMES_HOME/workflows/`."

- Verified: `runs_root()` resolves owner `settings.runs_root` > `WF_RUNS_ROOT`
  > `$HERMES_HOME/workflows` (`wfcommon.py:1303-1309`; the same resolver serves
  the runner and the dashboard read model, `dashboard/plugin_api.py:37-40`);
  the clause names the default location.

## 5. Network, cron, credentials — the corrected clause

> "The plugin arms exactly one self-terminating core cron watchdog
> (`hermes-workflows-tick`, `no_agent` — armed idempotently by every accepted
> launch, deleted by the tick itself once no run stays active) and opens no
> sockets or credential store reads of its own beyond a wake POST to core's
> configured api_server (loopback by default); however,
> run/amend may issue one provider liveness request per distinct explicitly
> routed model through Hermes' core auxiliary client, child agents may make
> provider/tool calls with inherited environment, Desktop uses the Hermes
> plugin REST API, and gate commands inherit the runner environment."

- No provider sockets of its own: the only DIRECT outbound request is the
  wake POST to core's own api_server at its configured host — loopback is
  the default, not a destination restriction: `wfcommon.py:908-937`
  (`wake_http_endpoint`) reads `platforms.api_server.host` / `API_SERVER_HOST`
  and only normalizes wildcard binds (`urllib.request` imports `wf.py:30-31`,
  no-redirect opener `wf_notice.py:415-421` used at `wf.py:1444`, POST
  `wf.py:1437-1444`). It fires when native wake admission is unavailable and
  for owner platforms that never enter
  native admission (`wf.py:1428-1430`); provider traffic rides the
  core auxiliary client (next bullet). Zero `fetch(` in
  `desktop/plugin.js`/`dashboard/plugin_api.py`, zero `requests` imports —
  verified by grep at audit time.
- Auxiliary liveness ping: soft-imported `agent.auxiliary_client.call_llm`
  (`__init__.py:1529-1533` `_import_call_llm`) with `max_tokens=1` per distinct
  explicit (provider, model) route (`__init__.py:1801-1812` dedupes by route,
  `__init__.py:1724-1736` is the one call), invoked from the shared
  run/amend submit tail (`__init__.py:1795-1812`, call sites `__init__.py:1808`
  and `__init__.py:1984`). This uses the core client,
  i.e. core's network path and seat configuration — the qualification the
  original draft omitted.
- Watchdog tick cron: ONE core cron job keyed by name (`cron_bridge.py:49`
  `TICK_NAME`), `no_agent=True`, `prompt=None` — the job's stdout is its result;
  it wakes no agent. Arming is find-then-create at the accepted-launch tail
  (`__init__.py:4462` `_arm_from_launch`, called at `4883-4890` →
  `runner_watchdog.py:106-110` → `cron_bridge.py:164-179` `ensure_tick`),
  idempotent by name. The job runs an
  argument-free bash shim under `$HERMES_HOME/scripts/` that execs
  `wf.py tick` (`cron_bridge.py:129` `write_shim`, `wf.py:18212`). Cadence
  `every 2m` by default (`cron_bridge.py:50`), overridable by
  `WF_TICK_SCHEDULE` env or config `workflows.tick_schedule`
  (`cron_bridge.py:81-119`). The tick body revives dead-runner runs, re-arms
  while any run stays active, and deletes the job itself at drain — deletion,
  never disable (`runner_watchdog.py:498`, `cron_bridge.py:183-193`
  `teardown_tick`). Between runs there is no job row to fire: zero idle wakes
  is structural, not a polling promise. A host without core cron degrades
  silently (`cron_bridge.py:56-71`).
- No credential-store access: the plugin never reads a secret store or
  credential file; children merely inherit the runner's environment
  (`wf.py:11288`), and ping error notes are key-redacted
  (`__init__.py:1564`, `__init__.py:1714`).
- Desktop talks only to the plugin's own dashboard API through the SDK
  (`desktop/plugin.js:8654` — `ctx.rest`); no direct HTTP.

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
  `querySelectorAll` outside the component's own `el` subtree
  (`desktop/plugin.js:914,925` at audit time), zero `window.dispatchEvent`,
  zero `hermes:composer-submit`, zero `localStorage` writes, in the gate
  path.
- Behavior test (current): `tests/test_composer_owner.mjs` — the host spy
  proves zero composer submit/insert/openSession calls across held,
  no-options, pending, saved, and ok:false-as-error flows; same-run
  exact-gate View identity and focus restoration included. API-door leg:
  `tests/test_gate_answer_flows_00e46adb.py` (invalidate-before-read,
  `_ui:true` read-back, duplicate/stale refusal, zero resume events).
