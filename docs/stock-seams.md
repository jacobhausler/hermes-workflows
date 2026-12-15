# What needs configuration?

Install the plugin and restart the service that hosts its API. The bundled
library starters (`library/general/`) use the model already configured in your
Hermes profile; they need no plugin-specific settings and no modified gateway.
One shipped example graph is not zero-config:
`examples/review/blind-council.workflow.json` pins the capability classes
`council_a` and `council_b`, which are not model ids of their own — bind them
under `settings.models` (see `examples/README.md`), or validation refuses that
graph by name.

## Plugin and host

The plugin runs the Hermes CLI as a child process. Install the CLI on the
backend host. The Desktop view is a separate file on the machine running
the app. Neither installing the plugin nor enabling the Desktop view modifies
Hermes source code.

## Optional site settings

The following keys belong under `plugins.entries.hermes-workflows.settings`
in your profile's `config.yaml`. The **Read** column says when the value is
taken, as the code path that reads it does: `call` means the key is resolved
each time the feature runs, so an edit applies to the next run or tick without
a restart; `mount` means the value is captured when the plugin registers, so
restart the serving process to change it. Changing a key never moves an
existing run.

| Key | Purpose | Default | Read |
|---|---|---|---|
| `models` | Map tier names used in custom graphs to model IDs | No mappings | call (each door action resolves the table) |
| `runs_root` | Absolute directory for run records | `$HERMES_HOME/workflows` | call (`wfcommon.runs_root()` at each use) |
| `hermes_bin` | CLI path for a service with a different search path | Environment override, then CLI discovery | call (each spawn resolves the launcher) |
| `profile` | Profile that launches delegated work | Active Hermes profile | call (resolved at each use) |
| `max_concurrency` / `max_item_concurrency` | Limit concurrent nodes and fan-out items | 4 / 8 | call (read once at submit and baked into the run) |
| `enabled_hooks` | Restrict which hooks register | All supported hooks | mount (hook registration at plugin load) |
| `tray` | Enable the Desktop tray | Off | call (dashboard settings route, each request) |
| `orphan_watch` | Watch for runs that have lost their owner | On | call (each watchdog tick) |
| `park_watch` | Set a timeout for parked runs or disable the watchdog | On | call (each watchdog tick) |
| `notice_batch_window_s` | Set the notice batching interval | Plugin default | call (each batching decision) |
| `confidence_substrate` | Select the confidence mode | Plugin default | call (each confidence read) |

The watchdog schedule is separate. Set `workflows.tick_schedule` at the
**top level** of `config.yaml`, not under the plugin settings. The default is
`every 2m`. The environment variable `WF_TICK_SCHEDULE` overrides it. The value
is read when the watchdog job is armed (`mount`); a change takes effect on the
next serving-process restart.

## Model and provider routing

Stock Hermes 1.0.4 cannot carry a per-node `model`/`provider` pin through the
titled child spawn Workflows uses: the child dies `route_inexpressible` with the
resume-policy error. On stock, choose a route with a `profile:` node instead.
Give each distinct route a Hermes profile whose `config.yaml` completes the
route (`model.provider` beside `model.default`), add `workflow_team.json` with
the launcher in `accept_from`, and put `"profile": "<name>"` on the node with no
`model` or `provider` fields. One profile per distinct route. Profile-heavy
setups may prefer this shape even with a patch; a node carrying both `profile`
and `model`/`provider` still sends the pin and hits the stock refusal. The
optional create-policy patch adds explicit per-node pins; see
[patched-core.md](https://github.com/jacobhausler/hermes-workflows/blob/main/docs/patched-core.md)
for the decision table and patch details.

## Optional turn reports

A stock quiet turn report contains `{pid, exit_code, error, reply}`. It can
show that a child failed without saying whether it exhausted its turn budget.
The plugin preserves the child log and any partial output. Without a typed
reason it reports an unclassified failure as `unknown`.

When the host also supplies `turn_exit_reason`, a turn-limit failure can be
classified as `cap_exhausted`. The plugin reads that optional field; it does
not apply the [source checkout patch](https://github.com/jacobhausler/hermes-workflows/blob/main/docs/patched-core.md).

Run `python3 tests/test_stock_seams_compat.py` from the package root to check
configuration defaults and report handling. The test exercises sample reports
and checks the installed writer when available. It does not launch a live run.
