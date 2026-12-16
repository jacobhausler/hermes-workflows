# Getting started with Hermes Workflows

This page takes you from an uninstalled plugin to one finished workflow. You
will install the plugin, confirm the serving process loaded it, start a run,
answer a gate, and read the result.

Hermes Workflows 2.8.1 requires Hermes Agent 0.21.4 or newer, which is release
v2026.9.21. It runs on stock Hermes. You do not need a patched core for graphs,
gates, or profile/default routing. Per-node explicit `model`/`provider` pins
need the optional create-policy patch; on stock 1.0.4 use a `profile:` node per
route instead.

## Know which surface you are on

The plugin code is the same across install methods at a given version. The files
around it differ.

| Surface | What it is | How to recognize it |
|---|---|---|
| Checkout | A clone of the source repository at a commit. | `.git` exists, `tests/` and `scripts/` are populated, and `docs/` holds the full documentation tree. Some example catalog rows name graphs that exist only in the checkout. |
| ZIP | The release package, extracted. | `install.json` and `SHA256SUMS` sit at the root, there is no `.git`, and `library/general/` contains the bundled starters. |
| Config | Your settings in `$HERMES_HOME/config.yaml`. | Settings under `plugins.entries.hermes-workflows.settings`, plus the top-level `workflows.tick_schedule` key. |
| Optional patch | A change to the Hermes core source. | Two optional patches: per-node `model`/`provider` pins and typed turn-cap deaths. Described in `docs/patched-core.md`; the plugin never applies them. |

A ZIP or catalog install is the normal path for a user. A checkout is for
running the source tests or changing the plugin. Config changes routing and
paths. The optional patches add per-node model/provider pins and a typed
turn-cap failure field; see the end.

## Step 1: install the plugin

### From the catalog

```sh
hermes plugins install hermes-workflows
```

The catalog installs the version its entry pins, and that pin can lag a release.
Check it first:

```sh
hermes plugins info hermes-workflows
```

When the pin is older than 2.8.1, use the ZIP in the next section or pass a
release commit with `--ref`.

### From Git

```sh
hermes plugins install jacobhausler/hermes-workflows
```

This installs the default branch. It is not a release pin. `hermes plugins
install --help` lists `--ref`, which accepts a 40-character commit SHA.

### From the release ZIP

Follow [the ZIP install instructions](../INSTALL.md) through the fresh backend
install. Verify the ZIP before extraction, then verify the extracted files and
`install.json`. Use `unzip` so the test launchers remain executable. If the
plugin already exists, use the upgrade procedure instead of copying over it.

If you use Desktop on another machine, follow the Desktop steps there too.

## Step 2: enable and restart

```sh
hermes plugins enable hermes-workflows
```

Then restart the process that runs `hermes serve`. The tool and the dashboard
routes mount only at startup. On hosts with separate gateway and dashboard
units, restart the unit that serves the plugin API. `hermes plugins enable`
prints "Restart that backend to load the plugin" when it cannot reach that
backend, which is expected from a shell.

Confirm that the serving process mounted the routes. Look in
`$HERMES_HOME/logs/gui.log` for a line newer than the restart:

```
Mounted plugin API routes: /api/plugins/hermes-workflows/
```

A `401` response from `/api/plugins/hermes-workflows/runs` is not proof. The
auth layer returns 401 for any path, mounted or not.

## Step 3: check the install

List the plugin:

```sh
hermes plugins list --plain --no-bundled
```

Look for a row that names `hermes-workflows` and the version you installed. The
ZIP in this guide installs 2.8.1.

In a fresh Hermes session, ask for the tool:

```json
{"action": "doctor_version"}
```

`doctor_version` reports the version found on disk and the version the serving
process holds in memory. After a fresh install both should name the version you
installed. If the tool is missing, the serving process has not loaded the
plugin. Restart the right unit and check the mount line again.

Validate one graph without launching it:

```json
{"action": "validate", "graph": {
  "name": "check",
  "nodes": [{"id": "inspect", "type": "agent",
             "goal": "Inspect the target. Return one fenced JSON object."}]
}}
```

The reply should have `ok: true` and an empty `errors` list.

## Step 4: start your first workflow

Send these objects to the `workflow` tool. You do not need to author a graph.
Give the agent one goal:

```json
{"action": "start", "goal": "Return one fenced JSON object with the key ready set to true."}
```

`start` synthesizes a one-node graph, validates it, and launches it. The reply
contains `run_id`. Read the run:

```json
{"action": "status", "run_id": "<run_id>"}
```

`status` is read-only and never starts a runner. While the node works, status
reads `running`. When the node finishes, status reads `done` and the reply
contains the committed output.

Optional: block until the next boundary with `wait`. It revives an idle runner
when work is pending, and it yields early so it cannot hit your harness's own
deadline.

```json
{"action": "wait", "run_id": "<run_id>"}
```

## Bundled starter graphs

The release ZIP ships a starter set under `library/general/`. List it with
`workflow{action:"library"}` and launch any entry with `from:`:

```json
{"action": "run", "from": "general/report-and-verify"}
```

Each starter's description carries its `SEED CONTRACT` and node map. The set
covers review (pr-review-light, blind-council), verification
(test-first-feature-slice, rubric-repair, receipt-join-verdict), routing and
approval (approve-publish, branch-on-verdict, proof-gated-publish), fan-out
(fan-out-audit-census, streaming-consolidate, swarm-map-reduce,
bulk-transform), waiting (report-and-verify, sticky-zero-watch), and intake
(issue-triage). A source checkout also carries queue-executor and
decision-park. Every starter uses the seat default route and no starter
requires a core patch. Read [library/general/README.md](../library/general/README.md)
for the full map and which entries are checkout-only.

## Step 5: run a graph with a gate

This graph drafts a paragraph, holds for your answer, and returns a final copy only when
the answer is `ship`. Save it as `first-run.json`:

```json
{
  "name": "first-run",
  "nodes": [
    {"id": "draft", "type": "agent",
     "goal": "Draft one paragraph about gates. Return one fenced JSON object with a draft field."},
    {"id": "approve", "type": "gate", "after": ["draft"],
     "question": "Return a final copy? Choose ship or hold.",
     "options": ["ship", "hold"]},
    {"id": "finish", "type": "agent", "after": ["approve", "draft"],
     "when": "out.approve.answer == 'ship'",
     "goal": "Return the approved draft in one fenced JSON object. Do not publish it."}
  ]
}
```

Validate it from a checkout or extracted package:

```sh
python3 wf.py validate first-run.json
```

Launch it:

```json
{"action": "run", "graph_path": "/absolute/path/to/first-run.json"}
```

When the gate holds, `status` shows the gate ID, question and options, and a
`next` entry that names the release call. Answer it:

```json
{"action": "release", "run_id": "<run_id>", "gate_id": "approve", "answer": "ship"}
```

`release` writes the answer and resumes the idle runner. Answer `hold` instead
and the finish node is skipped without a spawn. Both answers finish the run.

A desktop gate answer only records the answer. It does not resume the run. The
owning agent resumes it with `wait` or with the tool-path `release` above.

## Step 6: read the result

Every run has a directory under the runs root. The default root is
`$HERMES_HOME/workflows/`. `settings.runs_root` moves it. The useful files are:

| Path | What it tells you |
|---|---|
| `summary.md` | The one-page account of the finished run. |
| `nodes/<id>.json` | The committed result for one node, including a gate's answer. |
| `events.jsonl` | Every state change, in order. |
| `logs/<id>.a0.log` | The child's output for that attempt. |
| `runner_exit.json` | Why the runner stopped: `done`, `held at <gate>`, or a failure. |

`status` reads the same records. Use it first, then open the files when you need
the raw evidence.

## Troubleshooting

**The `workflow` tool is missing.** The serving process has not loaded the
plugin. Run `hermes plugins list --plain --no-bundled`, restart the unit that
serves `hermes serve`, and check for the mount line in `gui.log`.

**An unknown model name.** The bundled starters use your profile default. If a
custom graph names a tier, check its mapping in `settings.models`. See
[settings and defaults](stock-seams.md).

**Every node dies with `error_class: spawn`.** The serving process cannot find
the `hermes` CLI. Set `settings.hermes_bin` to the absolute path of the CLI that
runs this profile. A supervised unit resolves `~` to the unit's home, not yours.

**A run stays `held`.** That is a gate waiting for an answer. Read `status` for
the gate ID and options, then call `release`.

**A run reads `interrupted`.** Work remains and no runner is live. Call `wait`
to resume it.

**Children fail with `provider_400` or `429`.** The model or provider route is
wrong or unavailable on this Hermes profile. Check the node's `model` and
`provider`, and the profile default for nodes that omit both.

**A pinned node dies with `route_inexpressible` on stock Hermes 1.0.4.** Stock
cannot carry a per-node `model`/`provider` pin through the titled child spawn.
Use a `profile:` node whose target `config.yaml` carries the route (one profile
per route), or apply the optional create-policy patch. A node carrying both
`profile` and `model`/`provider` still sends the pin and fails.

**The plugin looks enabled but every run reads `unknown`.** You restarted the
wrong process. Restart the unit that hosts `hermes serve`, not only the
gateway's command layer.

## The optional core patches

Stock Hermes 1.0.4 cannot carry an explicit per-node `model`/`provider` pin
through the titled child spawn: the node dies `route_inexpressible`. On stock,
use a `profile:` node whose target `config.yaml` completes the route, one profile
per distinct route. Profile-heavy setups may prefer this even with a patched
core. The create-policy patch adds per-node explicit pins.

Stock Hermes also records a child that dies on its `max_turns` cap as
`error_class: unknown`. It keeps the partial output and the child log. The
turn-report patch threads the loop's typed outcome into the quiet turn report,
so the same death reads `error_class: cap_exhausted` with its reason.

Apply only the patch you need. Both are described in
[docs/patched-core.md](https://github.com/jacobhausler/hermes-workflows/blob/main/docs/patched-core.md);
the pinned v1.0.4 patch files ship under [`patches/`](../patches/README.md)
and in the release ZIP, with the `git apply` commands in `patches/README.md`.
The plugin never patches your core.
