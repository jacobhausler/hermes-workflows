# Hermes Workflows

**Agent-owned workflow graphs for Hermes.** One `workflow` tool lets your agent
run a job as a JSON DAG — agent nodes, fan-outs, operator gates, and joins — in a
background runner outside the chat turn. Every node writes durable state; a
failed branch can be re-run, a held gate spends no tokens, and Hermes Desktop
draws the graph while it runs.

Stock Hermes Agent 1.0.4 · Desktop + CLI · No core patch required · MIT

![Workflows run list in Hermes Desktop](https://raw.githubusercontent.com/jacobhausler/hermes-workflows/v2.9.8/assets/workflows-list.png)

*Hermes Desktop, Workflows 2.7 on stock Hermes Agent 1.0.4. Held gates stay at
the top; completed runs keep wall-clock and token accounting.*

## What you get

- **A graph, not a prompt chain.** `after` edges order nodes and pass parent
  outputs as inputs. Schemas, budgets, retries, and per-node limits live in the
  graph, not in a wrapper script.
- **Fan-out with accounting.** One node runs over many items, with a choice of
  majority race, wait-all, or explicit quorum. Expand the group to see each
  lane's wall time, tokens, calls, tools, and served model.
- **Gates that actually park.** An operator gate waits at zero token cost until
  someone answers in Desktop, from the transcript card, or with `release`.
- **Recovery is the normal path.** Fingerprint replay-skip resumes finished
  nodes; `amend` reuses unaffected results; `steer` delivers to a live child;
  failures carry a typed `error_class`.

## Fan-out, and the details behind it

![Expanded fan-out in a finished workflow](https://raw.githubusercontent.com/jacobhausler/hermes-workflows/v2.9.8/assets/fanout.png)

*The `design-review` run: `scope → review ×3 → summary`, with three parallel
lanes expanded. The run is 58k input tokens, 2.8k output, 16 API calls, and 23
tool calls in 23s wall.*

Fan-out resolution is a policy, not only quorum. Waves of three or more default
to an implicit majority race: un-started lanes cancel at quorum, while running
lanes finish; waves of one or two wait for every item. Set `quorum_mode: "all"`
to wait for every item and need a majority, `quorum_mode: "settle"` to wait for
the whole wave and need one committed `done` or `partial` item for quorum (zero
qualifying items fails quorum; stop, budget, policy and commit-gate outcomes
still apply; failed items remain in `all_results`), or `quorum: N` to race
at an explicit threshold;
`quorum_drain_s` bounds a race's drain.

## Gates hold the run; nothing spends while it waits

![A held release gate in a workflow graph](https://raw.githubusercontent.com/jacobhausler/hermes-workflows/v2.9.8/assets/branch-gate.png)

*`release-gate` stops at `approve` with the question and options in the graph.
The answer is durable, one-shot, and recorded on the run.*

Version 2.9.8. The plugin runs on stock Hermes Agent. No patched core is required
for graphs, fan-out, gates, or routing through the active profile or a node's
`profile:`. Two optional core patches add per-node explicit `model`/`provider`
pins and typed turn-cap deaths; see
[docs/patched-core.md](https://github.com/jacobhausler/hermes-workflows/blob/main/docs/patched-core.md).
Media and boilerplate: [docs/press-kit.md](docs/press-kit.md).

A single agent turn has one context and one timeout. A graph splits a job into
nodes with explicit dependencies, so a failure re-runs the affected node instead
of the whole job, and a gate can park the run at zero token cost until someone
answers.

## Install

### Catalog or Git

If the catalog lists `hermes-workflows`:

```sh
hermes plugins install hermes-workflows
hermes plugins enable hermes-workflows
```

The catalog installs the version its entry pins, and that pin can lag a release.
Check it before you install:

```sh
hermes plugins info hermes-workflows
```

When the pin is older than 2.9.8, use the release ZIP or a Git commit.

From a Git address:

```sh
hermes plugins install jacobhausler/hermes-workflows
hermes plugins enable hermes-workflows
```

This installs the repository's default branch. It is not a release pin. The
install command also accepts `--ref`, which takes an immutable 40-character
commit SHA such as the commit named in the release notes.

Restart the process that runs `hermes serve`. Tools and dashboard routes mount
only at startup. On a host with separate gateway and dashboard units, restart
the unit that serves the plugin API.

Check the serving process's log for this line:

```
Mounted plugin API routes: /api/plugins/hermes-workflows/
```

A `401` from `/api/plugins/hermes-workflows/runs` does not prove the plugin
loaded. The auth layer answers 401 for any path, mounted or not.

### Release ZIP

Follow [INSTALL.md](INSTALL.md) to verify and unpack the ZIP, install the backend
and copy the Desktop plugin to the machine that runs the app. Check the archive
before extracting it. Check the files and the installation record afterwards.

## First run

Send these objects to the `workflow` tool. Ask the agent to start a run:

```json
{"action": "start", "goal": "Return one fenced JSON object with the key ready set to true."}
```

`start` builds a one-node graph from the goal and launches it. The reply
contains a `run_id`. Read the run with `status`:

```json
{"action": "status", "run_id": "<run_id>"}
```

`status` is read-only. When the run reaches a gate, `status` names the gate and
its options. Answer it with `release`:

```json
{"action": "release", "run_id": "<run_id>", "gate_id": "approve", "answer": "ship"}
```

`release` writes the answer and resumes an idle runner. `wait` blocks to the
next boundary when you want to watch a run in one call.

Ask for the inputs to a packaged example before launching it:

```json
{"action": "library", "name": "general/pr-review-light"}
```

Supply the repository directory and both Git refs in `run_context` when you
call `run` with `from: "general/pr-review-light"`. The starters use your
Hermes profile's default model. They need no tier mapping.

A minimal authored graph:

```json
{
  "name": "check",
  "nodes": [
    {"id": "inspect", "type": "agent",
     "goal": "Inspect the target. Return one fenced JSON object."}
  ]
}
```

Pass it as `graph`, as `graph_path` for a local file, or use `from` for a
library graph. `dry_run: true` validates the graph and writes nothing. The full
grammar is in [references/grammar.md](references/grammar.md). The bundled
`workflow` skill carries a working summary.

## What a run leaves on disk

Each run gets a directory under `$HERMES_HOME/workflows/<run-id>/`:

| Path | Contents |
|---|---|
| `graph.json` | The graph the run obeys, frozen at launch and updated only by `amend`. |
| `run.json` | Run metadata: name, launcher, and launch-time settings. |
| `events.jsonl` | Append-only event log: node starts, gate holds, answers, failures, the terminal verdict. |
| `nodes/<id>.json` | One committed record per node. Fan-out items add `<id>.<n>.json`. |
| `gates/` | Gate hold markers and answers. |
| `logs/` | One log per child attempt. |
| `summary.md` | The one-page account of a finished run. |
| `runner_exit.json` | The runner's recorded exit reason. |

Run states are `pending`, `running`, `held`, `interrupted`, `partial`, `done`,
`failed` and `stopped`. A held run has no live runner, so it spends no tokens
while it waits. An `interrupted` run has work left and no live runner. `wait`
resumes it. Failure records carry an `error_class` and an attempts log. The
per-class repair table is [references/death-table.md](references/death-table.md).

## The `workflow` tool

| Action | What it does |
|---|---|
| `start` | Launch one goal or a short specification. |
| `validate` | Check the graph without starting work. |
| `run` | Launch an inline graph, a file or a library entry. |
| `dispatch` | Start a batch and report the outcome for each item. |
| `list` | List runs and their states. |
| `status` | Read progress, results and the next action. |
| `wait` | Block until the next boundary or resume an interrupted run. |
| `release` | Answer a gate. |
| `steer` | Send a correction to a worker or queue it for the next attempt. |
| `inbox` | Read queued messages or submitted graphs. |
| `diff` | Preview a change to a run. |
| `amend` | Apply the change and reuse unaffected results. |
| `redrive` | Retry a failed run from its saved results. |
| `kill` | Terminate a single node's children. |
| `stop` | Stop a run without rolling back its effects. |
| `release_lock` | Clear a stranded lock only after verifying it has no live holder. |
| `library` | Find reusable graphs and check their inputs. |
| `save` | Add a graph to your library. |
| `submit` | Send a graph to the study inbox, not the library. |
| `doctor_version` | Compare FILE truth (the installed manifest) with PROCESS truth (the loaded plugin). `door_matches_disk` compares versions. Matching versions do not prove equal code. |

Plus a `/wf` shortcut for browsing the library. You can keep working after
launch. While you work, notices are batched in your next tool result. See
[the action reference](references/grammar.md) for options and limits.

## Configuration

Settings live under `plugins.entries.hermes-workflows.settings` in
`$HERMES_HOME/config.yaml`. These settings are optional. The plugin reads
paths and limits when it needs them. Restart the serving process after
installation or when changing registered hooks. See [configuration and compatibility](docs/stock-seams.md).

```yaml
plugins:
  entries:
    hermes-workflows:
      settings:
        models:
          worker: your-fast-model-id
          manager: your-strong-model-id
        runs_root: /absolute/path/to/workflows
        hermes_bin: /absolute/path/to/hermes
        end_command: /absolute/path/to/on-run-end
        tray: true

workflows:
  tick_schedule: every 2m
```

- `models` maps names in your own graphs to model IDs. It is optional: the
  bundled starters name no tier and need no mapping, so an empty table is a
  valid configuration. A node with no `model` uses the default route configured
  for this Hermes profile; a node that names an unmapped tier is refused by
  name. A mapped tier becomes a per-node model pin, so on stock Hermes 1.0.4 it
  needs the optional create-policy patch; use profile-routed nodes instead, or
  apply the patch.
- `runs_root` must be an absolute path. The default is
  `$HERMES_HOME/workflows`.
- `hermes_bin` is the absolute path to the `hermes` CLI. Set it when the
  serving process runs under a supervisor or app launch that cannot see your
  shell's `PATH`.
- `end_command` is a command started once when a run is over (done, failed,
  partial, stopped), after the verdict is written, with one JSON object of run
  facts on stdin. It runs in its own process under a time limit; its errors
  never change the run's verdict. Off when unset. Facts, the claim files and
  recovery: [operations](references/operations.md#run-end-command-end_command).
- `tray` controls the desktop live-run tray. It is off by default. The
  under-composer run strip is always on.
- `workflows.tick_schedule` sets the watchdog cadence. `WF_TICK_SCHEDULE` in
  the serving process's environment wins over the config value.

## Stock Hermes, profiles, and the optional core patches

The graph engine runs on stock Hermes. These node settings behave differently
without the optional patches:

| | Stock Hermes 1.0.4 | With the optional core patch |
|---|---|---|
| Graphs, fan-outs, gates, steer, resume, desktop view, cards | Works | Works |
| A node that names its own `model` and `provider` | Refused at child resume (`route_inexpressible`); use a `profile:` node per route | Works with the create-policy patch |
| `mode: "single_call"` (one tools-free model response per attempt, with one possible schema correction) | Refused at child resume (`route_inexpressible`); use an ordinary agent node | Works with the create-policy patch |
| `max_api_calls` on a node | The node runs, but the limit is not enforced; `timeout` bounds the runner's wait on the node, not provider requests | Same; neither patch adds the limit |
| A child that dies on its core session turn cap | `error_class: unknown`, with partial output and the child log preserved | `error_class: cap_exhausted`, with the loop's reason |

An authored `max_turns` is an advisory cue; the core session policy owns the actual turn cap.

**Per-node model/provider pins** need a core that carries the gateway
create-policy fix (`workflow-create-policy`, P07). Without it, choose a route by
profile: give each distinct model/provider route a Hermes profile whose
`config.yaml` sets `model.provider` and `model.default`, consent it in
`workflow_team.json`, and put `"profile": "<name>"` on the node — with no
`model` or `provider` fields. One profile per route; profile-heavy setups
(planner, reviewer, cheap worker, each already its own profile) may prefer this
shape even with a patched core. See
[docs/patched-core.md](https://github.com/jacobhausler/hermes-workflows/blob/main/docs/patched-core.md)
for the patch decision, the stock failure, and the profile route.

After a failed child, `status` reports `turn_report: typed` or `untyped` for the
turn-cap patch. Patch details and checksums are in
[docs/patched-core.md](https://github.com/jacobhausler/hermes-workflows/blob/main/docs/patched-core.md);
the pinned v1.0.4 patch files themselves ship in this repository and in the
release ZIP under [`patches/`](patches/README.md) with the exact `git apply`
commands. The plugin never patches your Hermes install.

## Requirements

- Hermes Agent 0.21.4 or newer (release v2026.9.21). `plugin.yaml` declares this
  floor. Older versions can skip plugin admission.
- Python 3 for the backend. The plugin uses the standard library.
- The `hermes` CLI resolvable by the process that serves the plugin API, or
  `settings.hermes_bin`.
- `unzip` and `sha256sum`, or `shasum -a 256`, for a ZIP install.
- Node.js only to run the desktop syntax check and the test suite.

## Starter graphs

The ZIP includes these starters under `library/general/`:

| Address | Use it when |
|---|---|
| `general/pr-review-light` | An open pull request needs an advisory second read. |
| `general/blind-council` | A decision needs independent review seats and a synthesis that carries dissent. |
| `general/test-first-feature-slice` | One behavior needs a red, green and proof slice. |
| `general/rubric-repair` | An artifact must clear a written rubric with at most one repair pass. |
| `general/receipt-join-verdict` | Several producer receipts must become one independent verdict. |
| `general/fan-out-audit-census` | A tree needs a per-file audit with an honest tally. |
| `general/issue-triage` | A queue needs a standing rule applied unattended. |
| `general/streaming-consolidate` | Parallel workers finish at different times and batches should reach the reducer as they land. |
| `general/swarm-map-reduce` | A goal should be framed into independent slices and reduced to one table. |
| `general/bulk-transform` | One mechanical transform must land across a declared file roster. |
| `general/sticky-zero-watch` | A marker must stay clear for consecutive polls before releasing. |
| `general/approve-publish` | A drafted artifact needs explicit approval before an effect arm runs. |
| `general/branch-on-verdict` | A typed judge answer should route work between ship and hold arms. |
| `general/proof-gated-publish` | A publish must be impossible without a fresh verification proof. |
| `general/report-and-verify` | A producer will drop a report later and you want zero tokens while waiting. |

A source checkout at the same commit also carries `general/queue-executor` and
`general/decision-park` as checkout examples. Check what your install has:

```sh
ls "$HERMES_HOME/plugins/hermes-workflows/library/general"
```

Resolution order for `from: "general/<name>"` is your library under the runs
root first, the legacy launch root second, and the packaged set last. A saved
copy at the same address shadows the packaged graph. See
[library/general/README.md](library/general/README.md) for seed contracts,
node maps, and which starters are read-only; `save`, `library` and `submit`
cover customizing and sharing a graph.

## Learn more

| Document | Surface |
|---|---|
| [INSTALL.md](INSTALL.md) | ZIP install, upgrade, verification and rollback. Ships in the package. |
| [SKILL.md](SKILL.md) | The `workflow` skill: grammar, verbs and budget presets. Ships in the package. |
| [references/grammar.md](references/grammar.md) | The complete graph and action reference. Ships in the package. |
| [references/operations.md](references/operations.md) | Run states, gate operations and recovery. Ships in the package. |
| [examples/README.md](examples/README.md) | The example map. The ZIP carries 18 example graphs. Some catalog rows name graphs that live only in the source repository. |
| [Getting started](docs/getting-started.md) | Install, verify, first run, gate and troubleshooting, in one page. |
| [Patched core](https://github.com/jacobhausler/hermes-workflows/blob/main/docs/patched-core.md) | The optional core patches and how to choose between stock profiles and per-node pins. Source repository. |
| [Showcase](https://github.com/jacobhausler/hermes-workflows/blob/main/docs/showcase.md) | Production diagrams with notes. Source repository. |
| [AGENTS.md](https://github.com/jacobhausler/hermes-workflows/blob/main/AGENTS.md) | Repository map and contributor rules. Source repository. |
| [Repository layout](docs/repo-layout.md) | Why root files stay flat and which trees own what. Source repository. |
| [CONTRIBUTING.md](https://github.com/jacobhausler/hermes-workflows/blob/main/CONTRIBUTING.md) | How to contribute. Source repository. |

## License

MIT. See [LICENSE](LICENSE).