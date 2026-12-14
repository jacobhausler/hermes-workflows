# What needs configuration?

Install the plugin and restart the service that hosts its API. The starter
graphs use the model already configured in your Hermes profile. You do not
need plugin-specific settings or a modified gateway.

## Plugin and host

The plugin runs the Hermes CLI as a child process. Install the CLI on the
backend host. The Desktop view is a separate file on the machine running
the app. Neither installing the plugin nor enabling the Desktop view modifies
Hermes source code.

## Optional site settings

The following keys belong under `plugins.entries.hermes-workflows.settings`
in your profile's `config.yaml`. The plugin looks up paths and limits when
it needs them. Changes do not move existing runs. Restart the serving process
to change registered hooks or reload the plugin.

| Key | Purpose | Default |
|---|---|---|
| `models` | Map tier names used in custom graphs to model IDs | No mappings |
| `runs_root` | Absolute directory for run records | `$HERMES_HOME/workflows` |
| `hermes_bin` | CLI path for a service with a different search path | Environment override, then CLI discovery |
| `profile` | Profile that launches delegated work | Active Hermes profile |
| `max_concurrency` / `max_item_concurrency` | Limit concurrent nodes and fan-out items | 4 / 8 |
| `enabled_hooks` | Restrict which hooks register | All supported hooks |
| `tray` | Enable the Desktop tray | Off |
| `orphan_watch` | Watch for runs that have lost their owner | On |
| `park_watch` | Set a timeout for parked runs or disable the watchdog | On |
| `notice_batch_window_s` | Set the notice batching interval | Plugin default |
| `confidence_substrate` | Select the confidence mode | Plugin default |

The watchdog schedule is separate. Set `workflows.tick_schedule` at the
**top level** of `config.yaml`, not under the plugin settings. The default is
`every 2m`. The environment variable `WF_TICK_SCHEDULE` overrides it.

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
