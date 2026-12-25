# plugin-catalog: `hermes-workflows` (community, automation)

Submitted by the plugin repository owner (rule 5).

## What it is

`workflow` tool for Hermes Agent: the calling agent owns a JSON graph of agent
nodes, fan-outs and gates; a background runner executes it with fingerprint
replay-skip resume, per-node retries, cooperative steer, fan-out resolution
policies (default majority race, wait-all, or explicit quorum), and typed
failure events (`error_class` + `attempts` on every `node.failed` — the
parent never infers from exit code + prose). Ships a desktop DAG view (SDK
surface only), an inline `::workflow{id}` transcript card, and the authoring
skill with measured budget recipes. Children are spawned through the stock quiet
one-shot CLI (`hermes chat --query-file … --oneshot -Q --source workflow`).
`timeout` bounds the runner's wait on a child, not gateway-side requests; an
authored `max_turns` is an advisory cue, while the core session policy owns its
own turn cap.

Repo: https://github.com/jacobhausler/hermes-workflows — README with
screenshots, [`docs/press-kit.md`](https://github.com/jacobhausler/hermes-workflows/blob/main/docs/press-kit.md)
for boilerplate and media, `AGENTS.md` (agent front door: install / operate /
contribute), `INSTALL.md`.

## Screenshots (2.9.5)

The catalog `image` and three `screenshots` are raw URLs pinned to the same
commit as `sha`:

- `assets/workflows-list.png` — Workflows run list: one held gate, five
  completed runs, status filters, and search.
- `assets/fanout.png` — completed `design-review` run with `review ×3` expanded:
  three lanes with wall time, tokens, calls, tools, and served model.
- `assets/branch-gate.png` — held `release-gate` run: `brief → approve → publish`
  with the gate question and options on the graph.
- `assets/dag-review.png` — 2:1 catalog cover from the expanded graph.

All four are real Hermes Desktop captures on stock Hermes Agent 1.0.4, cropped
to the Workflows pane; no mock computer UI.

## Catalog rules, checked at the pinned SHA

| Rule | Evidence |
|---|---|
| 2 — exact pin | at the next catalog re-pin, `sha` is the 40-char commit of the target `v2.9.5` release tag (the tag is not cut yet); `image`/`screenshots` are raw URLs pinned to the same SHA |
| 3 — no self-updater | No update checks. The plugin's own outbound HTTP is only the fallback wake POST to core's configured api_server, loopback by default (`wf.py:1429-1444`, `notice_spool.py:697-713`), used when native local gateway admission is unavailable; provider liveness pings and catalog reads go through Hermes' core auxiliary client's own network path, and wake/steer/stop otherwise use the native local gateway paths (core gateway client / local control socket). The P1 outbound bridge (`hooks_outbound.py`) shipped OFF and was DELETED in the SLIM-30 shrink; zero `fetch(` in `desktop/plugin.js`; the plugin never loads code it did not ship |
  | 6 — capabilities match | `provides_tools: [workflow]`; 11 hooks declared. Two are spawn-env-gated: `post_api_request` and `post_tool_call` register only inside runner-spawned workflow children, where the runner pins the `HERMES_WF_TELEMETRY` join key in the child spawn environment — anywhere else, zero registrations. The other nine are the shipped surface. `pre_tool_call` is the ONE VETO (workflow children only: refuses delete-verb targets outside the node's own writable root; refuses every tool off the read/search list on a `read_only: true` node — only while `pre_tool_call` is registered and the workflow session, node and its graph can be resolved; an unresolvable session or unreadable graph fails open, so no veto fires; and, report-only, appends one `fence` row — target class only — to the node's meter file when `write_file`/`patch` names an absolute target outside the node work directory; it never refuses those calls, covers no relative targets and no terminal/execute_code writes, and is a guard, not a sandbox). The remaining hooks are advisory observers: the est-i9bn0 notice-batch surface (`transform_tool_result`, `pre_llm_call`, `post_llm_call`, `post_compaction` + the `on_session_finalize` lineage pair) and the orphan-watch quartet. They register behind the operator's `enabled_hooks` allow-list (unset = shipped surface; a malformed list registers NOTHING — fail-closed; omitting `pre_tool_call` disables the veto and its report-only meter row); all except the veto are fail-open advisory, and the orphan-watch quartet is default-ON advisory, disabled with `orphan_watch: false`. No opt-in hook groups remain: the P3 subagent ledger (P3) and the P5 approval bridge were both retired in the SLIM-30 shrink. The P1 outbound bridge (`hooks_outbound.py`) was retired in the SLIM-30 shrink; it never rode the hook surface. No middleware; `requires_env: []` — the runner's `HERMES_WF_STEER_*` vars are plugin-internal IPC set by the runner for its own children, never user-provided (`docs/manifest-decisions.md`) |
| 7 — install scanner | `hermes plugins validate .` → `Validation passed.` (exit 0), **not** a clean `safe` scan: `security scan — caution` plus private-core-import warnings, left visible here for the maintainer review rule 7 requires. Scanner findings: `destructive_home_rm` (`tests/test_lane_delete_fence_sy342_74.py:244`), `destructive_root_rm` (`tests/test_lane_delete_fence_sy342_74.py:168`, `:233`, `tests/test_s3_write_fence.py:215`), `proc_access` (`wf.py:8911`, `:8916`), `python_os_environ` (`pr-compliance.yml:122`, `:66`, `:67`, `:68`, `report-and-verify.json:43`), `python_os_popen` (`bench_census_latency.py:122`), `sudo_usage` (`ci-image.yml:66`). Also: 17 private-core-import warnings (`__init__.py:1164` … `wake_native.py:100`, the 10 the validate output lists plus "and 7 more", including the two guarded exec-approval gate imports at `__init__.py:5163` `approval.gate.request_tool_approval` and its `tools.approval` fallback at `__init__.py:5170`; full list in the validate output) and one `provides_hooks declares post_api_request, post_tool_call but register() did not register them` warning (spawn-env-gated by design, rule 6) |
| 8 — desktop surface | `desktop/plugin.js` imports only `@hermes/plugin-sdk` / `react`; gate answers are recorded through the plugin's own REST API via the SDK (`ctx.rest`, `desktop/plugin.js:8771`) and surface as a durable receipt with a View-exact-gate action; no composer submit/insertText (retired, #716), no app DOM reach, no private composer events |
| 9 — dependencies | None. Stdlib-only Python; no `python_dependencies`, no `pyproject.toml` |
| 11 — no stored sign-in reads | The plugin never reads `auth.json`, the credential pool, OAuth state or a vendor CLI login itself. Provider claims are checked from Hermes's names-only `list_authenticated_providers` call run in a killable child process, time-bounded to 5 s (killed and reaped on timeout) and at most once per launch; an unknown answer never refuses a launch |

## Disclosure (what the plugin actually does at runtime)

Each `workflow run` starts a detached `wf.py run <id>` process, independent of
the originating session and gateway; disabling the plugin does not stop an
already-running process. It continues until a graph boundary or `workflow stop`
(subject to host process shutdown); interrupted runs can be revived
automatically by the watchdog where core cron is available, or with an explicit
`wait` resume. Each agent node launches an operator-configured `hermes chat
--query-file … --oneshot -Q …` child (the launcher comes only from plugin
settings / `HERMES_WF_HERMES_BIN`, never from tool arguments), with optional
routing/budget flags and a copy of the runner environment plus workflow IPC
variables. A graph-authored gate `wait.until_argv` executes a fixed argv
command without a shell directly in the runner, outside Hermes tool approval.
A graph-authored `exec` node runs a fixed argv command without a shell only
after an approval gate answer bound to that exact argv, cwd, environment
variable names and stdin; the runner re-verifies the approval record and fails
the node closed otherwise. Under `approvals.mode: off` Hermes does not prompt:
the door records a policy approval (`decision: approved`) with no person asked,
and the row carries no provenance field that distinguishes a person's answer from a
policy approval. The approval is bound to the command text, not to the
program's bytes: a program file that is replaced after the approval runs with
its new content, and a process of the same user could forge the approval
record, as with Hermes' own terminal approval.
Run state is stored under `$HERMES_HOME/workflows/`. The plugin arms exactly one
self-terminating core cron watchdog (`hermes-workflows-tick`, `no_agent` — zero agent
wakes; armed best-effort and idempotently on accepted launches where core cron is
available, deleted by the tick itself once no run stays active; default cadence
`every 2m`, tunable via `WF_TICK_SCHEDULE` or config `workflows.tick_schedule`); it
can automatically revive eligible interrupted runners, with explicit `wait` as the
fallback. Wakes, steers and stops use the native local gateway paths (core's gateway
client or the gateway's local control socket); if native admission is unavailable,
the one outbound HTTP request the plugin builds itself is a wake fallback POST to
core's configured api_server (loopback by default). Provider liveness pings and
catalog reads go through Hermes' core auxiliary client's own network path, not a
plugin-built request. The plugin opens no other
network connection of its own. Submitting a graph may ping each explicitly routed
model through Hermes' core auxiliary client, and may ask Hermes'
`list_authenticated_providers` call which providers are signed in; that call
runs in a killable child process bounded to 5 s, is killed and reaped on
timeout so no probe work continues after the read returns, runs at most once per
launch, and an unknown answer never refuses a launch. The plugin reads no
credential file, credential pool or auth state itself and keeps provider names
and model-id shapes only. Child agents may
make provider/tool calls with the inherited environment, the Desktop half uses the
Hermes plugin REST API, gate commands inherit the runner environment (until_argv), and
`exec` commands receive only a fixed short environment list plus names the node
declares, after an approval gate answer.
Stop live runs before disabling. Clause-by-clause `file:line` evidence:
[`docs/catalog/disclosure-check.md`](disclosure-check.md).

## `requires_hermes: ">=0.21.4"` — measured, not guessed

The floor was measured against the flags the spawn passed at that pin
(`--query-file -Q --source --create-if-missing --max-turns --run-budget
--provider --reasoning --toolsets`) in `hermes_cli/_parser.py` and the
`HERMES_QUIET_TURN_REPORT_FILE` turn-report contract in
`hermes_cli/quiet_single_query.py`. That walk measures the HISTORICAL argv.
Today's spawn argv is a different set and neither set is a subset of the
other: `--oneshot` always rides, a `mode: "single_call"` node adds `-t ,`, and
`--display-title`, `--max-provider-requests`, `--managed` and `--in` are optional.
Each is sent only when the runner's one `chat --help` probe succeeds and its
exact help table lists the token (`_cli_help_probe`); `--managed` and `--in`
are the default when the configured CLI advertises them, and `--managed` is
turned off only by `WORKFLOW_CHILD_MANAGED=0` (that off-switch also skips the
probe and keeps pre-managed argv byte-identical; probe death fails open to
in-process). `--max-turns`/`--run-budget`/
`--reasoning` are no longer built (docs/catalog/disclosure-check.md §2). At the
CI pin below (`hermes-agent` `v1.0.4`) the CLI lists `--in` and not the other
three. There `--max-provider-requests` is omitted, so a capped node runs to its
end but its `max_api_calls` limit is not enforced on stock Hermes (gateway-run
stock writes no telemetry sidecar); an undecidable read refuses a capped spawn,
typed (`references/operations.md`, per-node ceilings). This floor ships as
historical CLI-floor evidence measured over older tags, not as a new
CLI-floor qualification of the 2.9.5 ZIP. Walking published
tags newest → older: `v2026.9.24` PASS, `v2026.9.21` PASS, `v2026.9.14` FAIL
(flags present, turn report absent). `v2026.9.21` is `pyproject.toml` version
`0.21.4`.

## Test evidence (re-run on the published pin before submitting)

- Serial suite, desktop syntax, manifest validation and scrub audit must all pass on the exact tagged tree before re-pinning.
- CI in the repo runs the same four gates (ESM parse, suite, private-string
  scrub audit, `hermes plugins validate`) against a clone of `hermes-agent`
  pinned by `HERMES_PIN` (tag `v1.0.4`); the measured runtime floor stays
  `v2026.9.21`. The required run is `.forgejo/workflows/ci.yml`.
- Private core imports are the ones the validator lists (rule 7); each is a
  reviewed row in `tests/test_private_core_imports.py`. The state.db metrics join
  reads stock columns only, `mode=ro`.

## Relationship to a patched core

The plugin runs on stock Hermes. Stock graphs can route nodes through the active
profile's default or through a node `profile:`; that covers ordinary role-heavy
setups. A per-node explicit `model`/`provider` pin needs a core that carries
the gateway create-policy fix (`workflow-create-policy`, P07): stock Hermes
1.0.4 refuses `-m`/`--provider` when the child resumes its titled session and
records `route_inexpressible`. Without the patch, give each route a profile and
select it with `profile:`; a node carrying both `profile` and a pin still fails.
A `mode: "single_call"` node needs the same patch, because stock refuses its
empty `-t` in the same way.

Stock Hermes also records a child that dies on its turn cap as
`error_class: unknown` (partial output and log preserved). Upstream PR #121041
(CLOSED unmerged as of 2026-12-07) would add `turn_exit_reason` to the quiet
turn report; with the optional turn-report patch the same death is typed
`cap_exhausted`. The plugin reads the field if present and says `unknown` if not
— if an upstream release ever writes it natively, the distinction disappears.
Nothing auto-patches anyone's core, and `status` reports which tier a failed
child ran under (`turn_report: typed|untyped`). Patch details and the decision
table live in `docs/patched-core.md`.
