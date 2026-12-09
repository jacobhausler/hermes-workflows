# Hermes Workflows

![Version](https://img.shields.io/badge/version-2.6.0-blue)

**Agent-owned workflow graphs for [Hermes Agent](https://github.com/NousResearch/hermes-agent).**
Your agent describes a job as a small JSON graph — tasks for agent sessions, what
runs after what, and where the operator decides — and a background process executes
it and hands results back through the same `workflow` tool the job was launched
from. Hermes Desktop draws the graph live while it runs.

![Graph lifecycle: the launch check admits and validates the graph, the runner starts one guarded process, the agent tasks fan out, a gate holds at zero cost, amend swaps the rest — every failure lands in the ledger beside the report](docs/pr-diagrams/showcase-dag-lifecycle.png)

Four production diagrams, each glossed in a short paragraph:
[docs/showcase.md](docs/showcase.md).

## Why this exists

A single agent turn is one long, fragile thread of work: one context, one
timeout, no resumable checkpoints. A **graph** splits the job into nodes with
explicit dependencies — parallel recon tasks, a synthesis join, an adversarial
review gate — and each node becomes its own child session with its own model,
budget, and typed failure. When something dies, or you change your mind
mid-flight, only the affected nodes re-run: completed work is reused, not
re-paid.

## What you get

| Capability | In one line |
|---|---|
| **Graph runs** | Agent nodes with `goal`, `after` edges, per-node `model`/`provider`/`reasoning`, and `max_turns`/`timeout` caps; graph-level `concurrency`/`item_concurrency` are set once at launch (`amend` never changes them) and clamped to owner caps |
| **Fan-out** | One node → N live children from `fanout.items` or `items_from:"<node>.items"`. From three items up the default is a zero-loss race: the node is decided once a majority answers, lanes that never started are cancelled, and a running lane always gets to finish; `quorum` names your own threshold, `quorum_mode:"all"` waits for every item |
| **Operator + machine gates** | A `gate` holds on a question until you `release` it, at zero token cost; a machine gate holds on a timer or a probe command; `when` conditions branch on an upstream answer and `on_skip:"prune"` retires the losing arm |
| **Resume, not restart** | Crash, restart, or edit the graph mid-flight: nodes whose definitions still match keep their results and only what actually changed re-runs. `run`/`amend` accept `dry_run:true` for a preview that writes nothing |
| **Cooperative steer** | `steer` queues a message for a running node; the child picks it up at its next natural break — a prompt is never rewritten mid-flight |
| **Profile delegation** | A node can run *as* another local Hermes profile (its instructions, memory, tools) when that profile has consented in its own file — multi-personality graphs on one machine, no isolation claimed |
| **Typed failures** | Every `node.failed` carries `error_class` + `attempts` from a closed set (`timeout`, `cap_exhausted`, `provider_400`, `schema`, `precondition`, `cancelled`, `route_unavailable`, …) — you never infer a cause from prose; failed nodes ship their facts: class, attempts log, final words, log path |
| **Route integrity** | A node that pins a `model` is fail-closed (`require_route`, on by default): a proven-dead pin refuses to launch rather than quietly bill another model, and any substitution from an owner-configured fallback ladder is stamped and disclosed in the result — never silent |
| **Process-tree honesty** | An exit-0 child is believed only when its whole process tree is dead; a worker it left running in the background is typed, never mistaken for done |
| **Compact status** | Mid-run `status`/`wait` return output pointers and per-node metrics; missing evidence reads `unknown`, never a false zero; `detail:"full"` opts into everything |
| **Wedged-lock recovery** | One runner process per run, admitted by an OS file lock held for the process's whole life — the kernel itself releases a dead holder's lock, and a lock stranded with no live holder is healed by one action (`release_lock`) that refuses unless zero live holders are proven |
| **Desktop DAG view** | Live graph, fan-out rows, timeline, and a `::workflow{id="…"}` card in any reply; a strip under the composer lists this chat's runs (core ≥ v2026.7.30; older shells get the fallback slot) |
| **Library** | `save` a proven graph with a description and tags (flat or `facet:value`), `library` lists and filters it, `run from:"<name>"` replays it; `submit` quarantines a hand-rolled graph for study with a required `why_not_library` reason; ordinary one-off runs never touch the shelf |
| **Composite graphs** | A graph-level `include` expands shelved graphs into a run at launch — namespaced ids, cycle/depth/size guards, and model policies that union inward, never looser |
| **Authoring skill** | A bundled `workflow` skill: the grammar, the operating loop, and measured per-shape budget presets (`recon`/`build`/`review`/`publish`) |

<table><tr>
<td width="50%"><img src="assets/fanout.png" alt="A fan-out node at 3/3 terminal with its three item rows (host-a, host-b, host-c) expanded, feeding a join node"><br><sub><b>Fan-out.</b> One node, N live children; expanded items each carry their own status and duration, and the join releases when the quorum is terminal.</sub></td>
<td width="50%"><img src="assets/branch-gate.png" alt="A held operator gate in the middle of the run graph: question 'Ship v1.4.0?' with its two answer options pending, the completed upstream node green, the downstream node pending"><br><sub><b>Operator gates.</b> A held gate parks the run at zero token cost; the answer (tool or desktop card) releases the waiting arm.</sub></td>
</tr></table>

## The `workflow` tool

One tool, routed by `action` — the complete surface, with the options that
matter:

| Action | What it does |
|---|---|
| `run` | Launch a graph from `graph` (inline), `graph_path` (a local file, max 1 MiB), or `from` (a library name). `dry_run:true` validates fully and writes nothing. `lane_key` dedupes: a second run on an unfinished key returns the existing run instead of spawning (a key whose run directory is gone is reported `superseded_orphan` and replaced). `run_context` fills the graph's `{run.KEY}` placeholders at launch — values land in prompts, so put no secrets in them. `team` is a display label for `list`. |
| `start` | One plain sentence in, a launched run out: a `goal` synthesizes a single agent node, or a small spec `{name?, goal \| nodes:[{id, goal, items_from?, after?, shape?}], shape?}` synthesizes a fixed fan-out. Model unset means the seat's own route; a `shape` sets the measured time/turn budgets; a second `start` on the same lane dedupes like `run`. It goes through the same validation as `run`, and a misuse refusal carries an example of the accepted shape. |
| `status` | Read-only view: per-node state, metrics, the held gate, failure facts, and suggested `next` steps — never starts a runner. Pass `lane_key` instead of `run_id` to read a lane; a lane whose run directory is gone reports `orphaned`. |
| `wait` | The resume-and-watch verb: the only read action that restarts an idle runner. Blocks to the next boundary (default 600 s, capped 1800 s), yielding early with a "call wait again" note so it can never hit your harness's own deadline. |
| `release` | Answer a held gate (`gate_id`, `answer`); restarts the runner when idle. An operator answer pre-empts a machine gate's timer. |
| `release_lock` | Operator escape hatch for a wedged runner lock: moves the stranded file aside and gives the lane a fresh lock. REFUSES unless zero live holders are proven — never heals over a live holder. |
| `steer` | Queue steering text for a running node (refused on gates and finished nodes; the child pulls it via `inbox` — never injected mid-prompt). `cmd:"kill"` with `node` is shorthand for `kill`. The runner also queues its own pre-cap budget warning on this channel, so a steer count of one does not mean the owner steered — a runner-written line is flagged `budget_cue: true` ([references/budgets.md](references/budgets.md)). |
| `inbox` | A running child pulls the steering lines addressed to it — once per spawn. From the parent side, `kind:"submissions"` lists `submit` items, newest first. |
| `amend` | Replace the graph mid-run with the whole new graph, or edit a few node fields with a `patch`; nodes whose fingerprint still matches keep their results. `dry_run:true` previews which nodes would re-run, writing nothing. |
| `diff` | Preview an `amend` before applying it: same door with the preview forced, returning a unified `graph_diff`. Touches nothing. |
| `stop` | Stop at the next boundary; in-flight children are killed. Stop is not failure: cancelled work re-drives on resume and the lane key frees for the next dispatch. |
| `kill` | Kill one lane (`run_id` + `node`): SIGKILLs that node's children and finishes the node `failed` (`error_class=killed`) while siblings and the run keep going. The kill is permanent for that lane. |
| `redrive` | Retry a failed run without redoing finished work: drops the failed lanes' records, relaunches the runner, and reuses the committed results. Omitting `mode` resumes lanes whose definitions are unchanged; `mode:"new-fingerprint-rerun"` re-drives lanes whose definitions moved, and a drifted receipt under the default mode refuses with the node names instead of spending tokens. CLI: `wf.py redrive <run_id> [--mode=<mode>]`. |
| `dispatch` | The engine's batch launch (#692 slice 3): the same graph `run` takes plus an `items` list (admitted IN LIST ORDER) and an optional `run_context_template` whose `{item}`/`{item.field}` placeholders materialize each item's run_context — every item admitted through the SAME admission path `run` uses (door ledger, seat pool, lane dedup, durability proof, detached spawn), so a consumed admission is indistinguishable from a run-created one in every read surface. Answers one typed row per item `{item, run_id?, state: admitted\|held\|refused, reason?}`; held names `door-wait` vs `seat-wait` vs `dedup` (with the incumbent), so pressure is data, never a doomed batch. By default parks ONCE inside the existing admission gate (`wait_s`, default 120 s, capped 600 s — the gate's own park/re-read/probe laws, never a second scheduler); `no_park:true` is the fan-and-report shape for external schedulers. The per-item lane key derives as `<team>/dispatch-<graph-slug>-<sha12-of-item-key>` (a re-dispatch of an unfinished item dedupes); `lane_key_template` overrides, `""` disables dedup. CLI: `wf.py dispatch <spec.json>`. |
| `list` | Full counts and totals across every run, with up to 50 run rows (resolved root first, then the legacy root; run-dir names descending within each) and, when any run carries the dispatch stamp, a top-level `provenance:{dispatched_by_set, total}` tally. |
| `save` | Shelve a graph in the library under a name (overwriting = making it the current best). `description` and 1–10 `tags` (flat or `facet:value`; reuse `library`'s live vocabulary) make it findable; optional `source` attribution records provenance, never access control. |
| `submit` | Quarantine a hand-rolled graph that the library didn't cover, for operator-gated study — requires a `why_not_library` reason of at least 80 characters; it never joins the library. |
| `library` | List shelved graphs (nodes, gates, fan-outs, description, tags, provenance), filtered by ALL-match tags — an empty filtered result names which tag starved. `name:"<name>"` returns the graph's required inputs and a ready launch command. |
| `validate` | Run the door's validation without pinging providers or writing anything: `{ok, errors:[{node,field,msg}], resolved_routes}`. The same pipeline from the shell — for CI, pre-commit, or any caller without the tool: `python3 wf.py validate [--json] <graph.json>` (exit 0 ok, 1 refused, 2 usage/IO). |
| `gc` | The ONE bounded reap-or-commit pass over sealed runs (est-orcj9.305; supersedes the unwired `scripts/retention.py`). Default DRY RUN reports the plan; `apply:true` cuts. Deletion is gated three ways: only dirs matching the run-id shape `^\d{8}-\d{6}-`, only dirs whose `runner_exit.json` is PRESENT (terminality by presence — the reason is recorded, never matched, so the stopped/blocked class folds into terminal), only past `grace_days` (default 2). Metadata (graph/nodes/logs/transcripts, minus `work/` and `*.corpus/`) is tarred to `<runs_root>/gc-archive` with a verified sha256 sidecar BEFORE any cut; past `age_days` (default 14) the whole dir goes, in between the depth-2 `work/` subtree is cut, and a dir still over `cap_bytes` (default 4 GiB) additionally loses payload shapes. The lane pass audits worktrees DECLARED in terminal graphs (`repo:` lanes) and prunes only MERGED-and-clean linked worktrees — dirty, unmerged, detached and main checkouts are reported, never touched; `protect` names and `.owner-held`/`OWNER_HELD` markers skip a dir whole. Everything unmatched is reported. CLI: `python3 wf.py gc [--apply] [--grace-days=N] [--age-days=N] [--cap-bytes=N] [--cold-store=PATH] [--runs-root=PATH]... [--protect=NAME]... [--json]` — the same door pipeline, no second janitor. |
| `doctor_version` | Read-only version truth for THIS install in ONE read, no network. FILE truth (read from `plugin_dir` at call time, default this install's dir): `{live_version, newest_packaged, source_commit, source_repo, drift}` — plugin.yaml compared against the `install.json` sidecar the packer stamped at build time; a sidecar older than the `source_repo` field reports it null rather than inventing an origin. PROCESS truth (what THIS serving process holds in memory): `door_version` (the `CODE_VERSION` constant the running door carries — release tests pin it equal to plugin.yaml at each release), `reload_note` (the #509 boundary note derived from the SAME manifest read that produced `live_version` — fires only when the two versions are known and split, silent when either is unknown; when `plugin_dir` names a directory other than this install's, the note names that directory and the restart advice applies only if that directory is the serving install, and a version past the integer-string cap orders as `divergent` — the note never erases the reply; never a second read of another install's manifest), and `door_matches_disk` (`live_version == door_version`: true/false only when BOTH versions are known, `null` when the selected manifest carries no version — never answered by borrowing the serving install's version; est-sy342.43). The limit, stated honestly: equal version strings do not prove equal code — main between releases keeps one version across many commits, so a same-version dev-tree edit is invisible to this verb. |

Plus a `/wf` slash command: bare `/wf` lists the library; `/wf <name> [note]`
returns the exact run instruction for that graph, carrying the note as its
`run_context` seed (the command never launches — the agent's `run` call does).
`/wf show <name>` (same as `workflow {"action":"library","name":"<name>"}`)
returns required inputs and an instantiate command; `/wf orphans` lists runs
whose owner session died while they held at a gate. A library-sourced launch
requires a nonempty string binding for every `{run.KEY}` in its text — gate
options and machine argv included — and unbound refs refuse before anything is
written; inline graphs keep their existing behavior.

A shelved graph can also declare its launch contract: a top-level `params`
block (`pin`/`tune` kinds) with `where`/`by` seams checks the bindings and
patches the goals at launch — every violation reported in one refusal — and the
run records what was bound. The lighter `save params:{KEY:{desc,default}}`
envelope is display hints only: `/wf show` renders them, required keys always
derive from the graph's own refs, and defaults are suggestions, never automatic
bindings. See [references/grammar.md](references/grammar.md).

## Graph grammar in 30 seconds

Four node types — `agent`, `gate`, `echo`, `join` — and a closed key set per
type: a key outside the set is refused at submit with a list of every defect,
never silently ignored. The smallest useful graph:

```json
{ "name": "check",
  "nodes": [{ "id": "inspect", "type": "agent",
              "goal": "Inspect the target. Return one fenced JSON object." }] }
```

```
workflow { "action": "run",  "graph": <the object above> }   → run_id — keep working
workflow { "action": "wait", "run_id": "<run_id>" }          → optional, not the loop
```

`run` does not need a poll loop and no longer costs a turn per notice: while
your session is mid-turn the lifecycle transitions (`gate.held`, `run.done`,
`run.failed`, `run.partial`) arrive batched in your next tool result under the
`[hermes-workflows notices …]` evidence marker; leftovers fold into the next
turn's context after an interrupt, or ride ONE coalesced wake when your turn
ends (est-i9bn0). `wait` remains the verb that revives an idle runner with
work pending and blocks to the next boundary.

Fan-out with `quorum`, gates with `when`/`on_skip`/`wait`, output
preconditions (`requires`), input selection (`inputs`), answer-schema bounds,
graph-level `defaults` (precedence: explicit node key > `shape` preset >
`defaults`), and `model_policy` — the authoritative vocabulary is
[references/grammar.md](references/grammar.md); the bundled authoring skill
keeps a compressed working copy in [SKILL.md](SKILL.md). Runnable templates
live in [examples/](examples/), grouped by role — `basics/` (one idea each),
`build/` (fan-out and ledgers), `review/` (independent judgment), `release/`
(issue→PR, release lifecycle, gates and watchers), `ops/` (incidents).
[examples/README.md](examples/README.md) is the map: one line per template,
what it teaches, and which arm its receipts proved. Every example whose render
has landed carries a diagram derived from its graph bytes under
[examples/diagrams/](examples/diagrams/); the two pending renders are named
`(render pending)` in that directory's README.

## What a run leaves behind

Each run is a directory (`~/.hermes/workflows/<run-id>/` by default): the
committed `graph.json`, an append-only `events.jsonl` event log, per-node
results under `nodes/`, prompts and logs under `logs/`, gate answers under
`gates/`, and a `summary.md`. Resume, `amend`, and the desktop all read the
same shared state — there is no hidden control plane and no daemon: exactly one
runner process per run, admitted by an OS file lock, started outside the
caller's process tree. Run states (`pending`, `running`, `held`, `interrupted`,
`partial`, `done`, `failed`, `stopped`) and recovery procedures:
[references/operations.md](references/operations.md).

## Install

```sh
hermes plugins install hermes-workflows      # from the catalog (pinned SHA)
hermes plugins install <git-url>@v2.6.0      # fallback until the catalog entry merges (see INSTALL.md for the zip)
hermes plugins enable hermes-workflows
```

Restart the process that serves the plugin API (`hermes serve`) — the tool and
dashboard routes mount only at startup. Every accepted launch arms one
self-terminating core cron watchdog, `hermes-workflows-tick` (it wakes no
agent; default cadence `every 2m`, tunable via `WF_TICK_SCHEDULE` or config
`workflows.tick_schedule`): it restarts runners whose process died mid-run and
deletes itself once no run stays active — between runs there is no job and
nothing fires. Before disabling or removing the plugin, stop live runs:
`workflow {"action":"list"}` to find them, then `workflow {"action":"stop","run_id":"<id>"}`
for each — detached runners outlive a session or a plugin disable until a
boundary. Desktop gate answers POST the same answer path the tool uses: the
answer is recorded with its provenance, touches no composer, and sends no chat
turn. If Hermes Desktop runs on a **different machine** than the backend, copy
`desktop/plugin.js` to that machine's `~/.hermes/desktop-plugins/hermes-workflows/plugin.js`
— the app hot-loads it. Manual/zip install and removal: [INSTALL.md](INSTALL.md).

### Checking an offline checkout for drift

`python3 scripts/drift_check.py --repo <checkout>` (default: this checkout), on
demand only: it fetches nothing, starts no daemon, and reads just plugin.yaml,
CHANGELOG.md, and git describe/rev-list/log. The final stdout line reports
`installed_version`, `upstream_latest` (the nearest *local* release tag, not the
remote's newest), `local_only_commits`, `trailers_missing`, and `verdict`.
Exit 0 is `clean`; exit 1 is drift — a version mismatch, or commits after the
tag without `(est-…)` or `#NN` references in their messages; exit 2 means the
probe itself could not read the checkout.

## Two builds, one codebase

The plugin needs **no patched Hermes**. Every child spawn rides the stock quiet
one-shot CLI contract, and every install runs the same code. Exactly one field
differs, and it is optional:

|  | stock Hermes (catalog install) | with the optional core patch |
|---|---|---|
| graphs, fan-out, gates, steer, resume, desktop view, cards | ✓ | ✓ |
| a child that dies on its `max_turns` cap | `error_class: unknown` + preserved partial/log | typed `error_class: cap_exhausted` + reason |
| how | nothing to do | one sha-stamped patch — [docs/patched-core.md](docs/patched-core.md) |

The build tells on itself: after a failed child, `status` shows
`turn_report: typed` or `untyped`. When upstream
[PR #121041](https://github.com/NousResearch/hermes-agent/pull/121041) lands,
the branch collapses and that doc deletes itself.

## Requirements

- Hermes Agent **≥ v2026.9.21 (package version 0.21.4)** — measured stock `-Q`
  CLI and quiet turn-report contract; see [docs/catalog/pr-body.md](docs/catalog/pr-body.md).
  Deployments on 0.21.3 fall below this declared floor and are skipped at plugin
  admission.
- Python 3 (stdlib only — the plugin imports nothing outside Hermes)
- Node for the desktop half's tests only; the app loads `plugin.js` uncompiled

## Starter set: run something today (`general/`)

You don't have to author a graph first. Seven starter graphs ship *with the
plugin* under `library/general/`, scrubbed of machine-specific detail, so a
fresh install can run a real DAG out of the box:

```jsonc
{ "action": "run", "from": "general/report-and-verify" }
```

| Address | Reach for it when |
|---|---|
| `general/pr-review-light` | an open PR needs an advisory second read before a human looks |
| `general/issue-triage` | a queue needs a standing rule applied unattended (the `{run.KEY}` seed-contract exemplar) |
| `general/test-first-feature-slice` | one behavior is worth a red-green-proof slice |
| `general/fan-out-audit-census` | a tree needs a per-file audit with an honest tally (the 8 KB per-parent input cap, taught by example) |
| `general/report-and-verify` | a producer will drop a report later and you want zero tokens while waiting (machine `wait` gate exemplar) |
| `general/queue-executor` | a tracker/file queue has open items to execute in parallel with receipts, not vibes (resume-from-disk + re-run verify exemplar) |
| `general/decision-park` | one parked decision waits on the operator and you want a bounded, self-releasing operator atom with zero authoring (the `hold_timeout` + default-option exemplar) |

Resolution order for `from: general/<name>`: your **runs-root library first**
(`<runs_root>/library/general/<name>.json`), legacy launch root second, the
**packaged set last**. Every graph routes agents through model *tiers*
(`worker`/`manager`) — none names a vendor model — and every graph that takes
launch inputs declares them in `meta.params`.

**Customize:** copy a packaged JSON to your own shelf (or tune it and
`save name=general/<name>`); your copy shadows the packaged one at the same
address, and the door never writes the packaged files. **Share back:** tuned
graphs are welcome upstream — send one through `workflow submit` (the
receipt-required quarantine is how this set grows), or fork, drop the graph
under `library/general/`, run the scrub gate, and open a PR. Per-graph author
notes live in [`library/general/README.md`](library/general/README.md).

## For agents and contributors

[AGENTS.md](AGENTS.md) is the front door: repo map, operate/contribute
procedures, and the rules that keep the tree publishable. Changes are gated by
the serial suite (`python3 scripts/suite.py . ci-out`) and
`hermes plugins validate .` — both run in [CI](.github/workflows/ci.yml).
`graphify` (a separate tool) can query the code graph locally; it is never
required and never gates.

## License

MIT — see [LICENSE](LICENSE).
