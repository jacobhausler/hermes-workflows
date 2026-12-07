# Quickstart: your first workflow, end to end

One tool — `workflow` — and one page for the records. You submit a graph, a
detached runner executes it off the chat loop, and every state change is
answerable from the read model and the run directory. This page walks one run
through its five moments — started, held, answered, resumed, completed — and
names, for each, the exact payload and the exact on-disk artifact you can
point at. The run-dir map and read-model reference follow the walkthrough.

## Before you start: a fresh, isolated home

`$HERMES_HOME` is the root; a run's whole world is
`$HERMES_HOME/workflows/<run_id>/`. The ONE resolver is `wfcommon.runs_root`:
an owner `runs_root` setting beats `WF_RUNS_ROOT`, which beats the default
`<hermes home>/workflows` (install is AGENTS.md §2). For a first try, point
`HERMES_HOME` at a scratch directory so the run cannot touch your real
profile's state:

```text
export HERMES_HOME="$PWD/first-home"
```

Visible result: `$HERMES_HOME/workflows` does not exist yet — a listing there
fails with "No such file or directory" until the first submit.

## The graph

Three nodes: one draft agent, one operator gate with two options, one publish
agent that only runs if the answer was `ship`. The branch lives in the graph,
not in hope: the publish node carries a `when` predicate that reads the gate's
answer, so `hold` settles that arm with zero spawns (grammar:
[Gates and branches](../../references/grammar.md#gates-and-branches)). Submit
it with `workflow {action:"run", graph:{...}}`:

```json
{
  "name": "first-run",
  "nodes": [
    {"id": "draft", "type": "agent",
     "goal": "Draft one poem about gates. Return one fenced JSON object with a poem field."},
    {"id": "approve", "type": "gate", "after": ["draft"],
     "question": "Publish the poem? Answer 'ship' to publish, 'hold' to stop.",
     "options": ["ship", "hold"]},
    {"id": "publish", "type": "agent", "after": ["approve"],
     "when": "out.approve.answer == 'ship'",
     "goal": "Publish the approved poem. Return one fenced JSON object with published true."}
  ]
}
```

## 1. Started

The submit response carries `run_id` (the `<date>-<time>-<name>` slug),
`routes` (grouped by the route the run OBEYS: one row per distinct
resolved provider+model+liveness, listing its `nodes`. Authored spellings are
never lost: a field the row's nodes disagree on rides `requested_variants`-style
`<field>_variants` — `[{value, nodes}]` — and a "ping skipped" note an earlier
row already stated is pointed at with `note_ref`. Nodes with no explicit
provider+model ride the seat default), `models`, `card`, `hint`, and a
`lifecycle_notice`.

Visible results, immediately:

- The run directory exists — `graph.json` (the frozen plan), `run.json`
  (meta: hermes_bin, name, launch-frozen bake), `events.jsonl`, `wf.pid`,
  plus `logs/`, `nodes/`, `gates/`, `work/`, `steer/`, `runner.lock`,
  `runner.lease`, `runner.log` and `spawn-ledger.jsonl` as the runner starts.
- `events.jsonl` opens with `run.started`, then `node.started` for the draft
  cell (the row carries the child's session key `skey`).
- `workflow {action:"status", run_id:"<run>"}` reads `running` with
  `runner_live` true while the first node works — a quick first node can
  already read `held` by the time you ask.
- The chat reply renders the `::workflow` card (the read model ships it in
  `card`).

## 2. Held

The runner finishes draft, reaches the gate, and parks — the runner exits, so
a held run costs zero tokens. Visible results:

- Status reads `held` and shows the gate: a `gate` block with the gate's
  `id`, `question` and `options`, and
  `next: [{action:"release", gate_id:"approve", options:["ship","hold"]}]`.
  The `explain` line names the blockage and the `blocked_by` field on every
  downstream cell reads `approve: held at gate`.
- The gate's clock block reads `phase: "held"` with a `hold` entry
  (`elapsed_s`, `remaining_s`, and `ceiling` — the literal `"configured"`
  when the gate sets `hold_timeout`, the literal `"unbounded"` when it does
  not; `expired` flips once `remaining_s` hits zero and `expiry_action`
  says whether the `default_option` fires or the gate keeps holding).
- On disk: `gates/approve.held.json` (the efp-stamped hold marker) and the
  `gate.held` event row in `events.jsonl`.
- The runner records its exit verdict for the hold — `runner_exit.json`
  with reason `held at approve` (stamped as the runner process exits, a
  heartbeat after `gate.held`; the status payload then mirrors it under
  `runner_exit`).
- The app shows the held run with the question and the requester; each
  option is its own button, labelled verbatim from `options`.

The handoff is exact: `next` names the gate and lists the permitted answer
words. The engine records any answer string verbatim — gate options are answer
data, and the graph's `when` predicates decide what each word does: the
release commit carries the answer under its `answer` key, and every downstream
predicate routes on that one field. Answering with one of the listed options
exactly is therefore the contract between you and the branch — an unknown word
would commit fine and silently take no arm. An answer NEVER lands on a stopped
or stopping run (refused: "run is
stopped/stop pending — answer refused; amend or re-run to continue"), and a
second answer on the same graph is refused ("gate already answered (current
graph)").

## 3. Answered — the answer records, nothing restarts

There are two doors onto ONE writer (`_release_core`), and their effects
differ on purpose:

- **The app card** (POST `runs/<id>/gate` route). Clicking `ship` answers
  through the UI door. The response is `{"ok": true, "at": "<server ts>"}`;
  the visible confirmation is a toast ("◇ Answer saved · …") plus a receipt
  in the gate panel: "Answer saved · nothing will be sent on this path.",
  "Answered · <at>" and "Nothing restarted." On disk, exactly one new file:
  `gates/approve.json` — the answer, the graph fingerprint (`_def`) it was
  answered under, and an `_ui` provenance mark.
- **The chat tool** — `workflow {action:"release", run_id:"<run>",
  gate_id:"approve", answer:"ship"}`. Same file written; plus, because the
  runner is dead, this door also bridges: the response comes back with
  `auto_resumed` and a hint. On the tool path the answer and a resume travel
  together.

After the app-card answer and before any resume, status reads
**`interrupted`** — the shipped word for *answer on record, work not
running* — and `next` becomes `[{action:"wait"}]`. No answer has resumed
anything: the UI answer path records only. The one event of this moment is
the answer file itself; `gate.released` and the committed gate record arrive
with the resume, not the answer.

## 4. Resumed

Read-only verbs (`status`, `list`) never spawn; the owning agent resumes
unfinished work with the explicit verb:

`workflow {action:"wait", run_id:"<run>"}`

respawns the runner when it is not live (the app path never auto-resumes:
resume moves only through an explicit verb — this `wait`, §3's tool-path
`release` (which bridges the resume into the answer itself), or `amend`)
and then blocks, streaming the run to its next boundary. Visible results
on both arms: `gate.released` in `events.jsonl`, and the now-committed
gate record `nodes/approve.json`
carrying the answer.
The arms then part, at the same boundary:

- Answered `ship` — the predicate is true, so publish spawns: `node.started`
  for it follows, with its own `logs/publish.a0.prompt.md` and transcript.
- Answered `hold` — the predicate is false, so publish is decided WITHOUT any
  spawn: an `agent.skipped` event names it (default `on_skip: "prune"` commits
  the terminal skip), and no publish file ever appears under `logs/`.

If the run was submitted from a chat whose session stamp is on
`run.json`, the resume pushes an owner wake and ledger-records it in
`wake.jsonl` (tri-state `delivered`); a headless run has no wake target and
writes no rows — honest absence.

## 5. Completed

Both arms reach the same terminal verdict — a `hold` is a decision, not a
dropout, and the run finishes deliberately. Status reads `done` with `next`
empty; on the hold arm the counters show the skip (`skipped` reads 1 of 3).
Visible results on both arms: `run.done` in the event log,
`runner_exit.json` now reads reason `done`, every node record committed under
`nodes/`, and `summary.md` written by the terminal path. The arms differ only
in publish's receipt: the ship arm adds the child's transcript under
`logs/publish.a0.log`; on the hold arm publish's committed record reads
`skipped` and its total absence from `logs/` is the proof the answer was
never paid a spawn. The run answers `status` forever after — the directory is
the receipt.

## The five moments, and what points at each

| Moment | Read model says | On disk you can point at |
|---|---|---|
| started | `running`, `runner_live` true | run dir with `graph.json`, `run.json`, `wf.pid`; `run.started` |
| held | `held`; `gate` block; `next` names the gate + options | `gates/approve.held.json`; `gate.held`; `runner_exit.json` reason `held at approve` |
| answered | `interrupted`; `next: [{action:"wait"}]` | `gates/approve.json` (answer, `_def`, `_ui`) |
| resumed | `running` again | `gate.released`; `nodes/approve.json` committed; `wake.jsonl` (only when a chat owns the run) |
| completed | `done`; `next` empty (hold arm: `skipped` 1 of 3) | `run.done`; `runner_exit.json` reason `done`; `summary.md`; hold arm: publish record terminal-skipped, no publish logs |

## Watching from the app: the card, the rail, and the separate opt-in tray

Three surfaces, distinct effects:

- **The chat card is inspection.** The `::workflow` card collapses to one
  line; its expander opens the view in place (an in-memory toggle — a reload
  never resurrects it, and expanding answers nothing and resumes nothing).
  The jump action "View exact gate" only selects that run and gate on the
  records page; viewing writes nothing anywhere.
- **The rail is always on, per chat.** The `PillRail` shows the focused
  chat's owned runs: held (needs-you) pills render uncapped, explicit
  failures ride next, the running bucket previews at three with the
  remainder counted as `+N` opening the full index in place; each pill
  carries the run's name, state tone, and `${nodes_done}/${nodes_total}`
  progress; clicking the open pill closes it, clicking another opens that
  one.
- **The tray is opt-in and separate.** The collapsible live-run tray in the
  composer area is hidden by default until the owner setting answers —
  `plugins.entries.hermes-workflows.settings.tray` through the door's
  settings read — and it stays optional while the native tray area lands
  upstream. The rail is untouched by that gate.

The records page shows the fleet through the 2.1 bucket model — four
sections (Held, Interrupted, Running, Finished) in held-first order, each
bucket sorted by `updated` DESC, plus an `All` pill that filters to the
union of the four and is not a fifth section. The index fetch is bounded
(30 pages of 100 rows; a clipped walk renders as a disclosed partial —
`loaded N of M`, or `first N loaded — more unknown (page cap)`), and
rendering the loaded buckets adds no further row cap; pending husks —
dead runner, no events.jsonl — never render. Every row is a read-model row;
nothing on that page resumes a run.

For a council or census that must hear from every lane, the waiting policy is
the default: leave numeric `quorum` unset on that fan-out:
For a council, census, or crew sweep that must hear from every lane, pin the
opt-out on that fan-out — from n>=3 items the unkeyed wave now DEFAULTS to a
race at the implicit majority: at the quorum moment UN-STARTED lanes are
cancelled (zero tokens spent) while a lane already RUNNING always gets to land
its answer — the default drops zero completed answers, and `quorum_drain_s`
authors the bounded kill on top (waves of 1–2 items still wait for all):

```json
{"id":"review","type":"agent","fanout":{"items":["a","b","c"],"goal":"Review {item}"}}
```

This waits for each item to settle; it does not require each item to succeed.
`quorum_mode:"all"` is the authored restoration of the pre-2.0 wait-all
default. Numeric `quorum` is a separate, explicit race, with `quorum_drain_s`
setting the drain window (0 = immediate full cancel at the quorum moment; on
the default race, unset = never auto-cancel a running lane). Do not combine
`quorum` or `quorum_drain_s` with `quorum_mode:"all"`. Check
the per-item records below for missing or failed lanes rather than inferring
full coverage from the parent verdict. See the [fan-out grammar](../../references/grammar.md#fan-out).

## The run directory

Root: `$HERMES_HOME/workflows/<run_id>/` (the resolved runs root; `WF_RUNS_ROOT`
overrides). The layout below is the shipped surface — every path here exists on
a run that saw the event it names (the layout block at the top of `wf.py`
names this same surface).

| Path | What writes it | When |
|---|---|---|
| `graph.json` | door at submit; door on amend (the scheduler re-reads it on the `restart.request` hot reload; the launch-instant staleness guard reads it before every spawn, so a queued spawn never launches old work) | frozen plan — the committed definitions whose efp decides staleness |
| `run.json` | door | meta: hermes_bin, name, launch-frozen knob bake (concurrency, retry ladder) |
| `amends.jsonl` | door | one row per admitted amendment; the physical line ordinal IS the amendment revision |
| `events.jsonl` | runner + door | the append-only event log: `node.*`, `steer.*`, `budget_cue.drained`, `runner.reaped`, `graph.amended`/`graph.reloaded`, `gate.held`/`gate.released` … |
| `nodes/<id>.json` | runner | committed node records (efp-guarded). A gate's commit carries the answer. Failed/partial records carry `node_facts` (`error_class`, `final`, `log_path`, `prompt_path`, attempts) and, on a wall death, the `wall_account` ([03-incidents.md](03-incidents.md)) |
| `nodes/<id>.<i>.json` | runner | fan-out item records; finalized records carry `disposition` and, once quarantined, `quarantine: {rows_path, rows}` ([02-disposition.md](02-disposition.md), [03-incidents.md](03-incidents.md)) |
| `nodes/<id>/amendment-applied.json` + `logs/boundary.log` | runner | amendment APPLICATION evidence — the per-node efp movement and one boundary row per amends revision ([04-amendments.md](04-amendments.md)); shipped in 1.4.12, layout final |
| `inbox.jsonl` | owner (via `steer`) | steering lines dropped by the owner — the ONE steer channel; a lane kill is a separate artifact (`kill/<node>.json`, written by `kill`/`steer cmd=kill`, consumed by the runner), and bake skips stale kill-shaped inbox lines ([05-steering.md](05-steering.md)) |
| `steer/<node>[.<i>].a<n>.jsonl` + `.cursor` | runner at spawn | the per-spawn bake of addressed steering lines + its read cursor |
| `quarantine/<node>[.<i>].jsonl` | runner | durable #61 tree-quarantine rows, one per kill/reap/fail-closed instant; shipped in 1.4.12, layout final |
| `gates/<id>.held.json` | runner at the hold | the efp-stamped hold marker — the fact the gate is parked, before any answer |
| `gates/<id>.json` | door on `release` (tool or UI answer) | operator-gate answers |
| `wake.jsonl` | runner | every owner-wake attempt with its tri-state `delivered` field; no rows when the run carries no chat owner |
| `logs/<id>.a<n>.log` | runner | per-attempt child stdout (the `log_path` the records name); attempt numbering starts at 0 |
| `nodes/<id>[.<i>].corpus/` | runner | the banked corpse of a wall-killed lane (`work/`, `stdout_tail.txt`, `manifest.json`) — death-table row `timeout` |
| `stop.request`, `restart.request`, `wf.pid`, `runner_exit.json` | door / runner | control markers, live pid, the recorded exit verdict — written at every boundary, including the hold (reason `held at <gate>`) |
| `summary.md` | runner | written on the terminal path; the one-page account of the finished run |
| `side_effects.jsonl` | runner | the committed side-effect journal; `wf.py recover <run_id>` reads it back as `{applied, torn, unprovable, safe_redrive}` (shipped in 1.4.12) |

One level up, the door's other roots: `library/` (shelved graphs),
`inbox/` (study submissions quarantined by `workflow submit` — a different
quarantine, see [03-incidents.md](03-incidents.md) §"three quarantines"), and
`.seats/` (the seat-pool ledger, [06-seats.md](06-seats.md)).

## Reading a run

`status` returns the derived read model: run `status`, per-node `status` +
`disposition` (never guess from the raw state —
[02-disposition.md](02-disposition.md)), `next`, `failed_nodes`
(`[{id, error, error_class}]`). A blocked finish lands the `run.blocked`
event in `events.jsonl` carrying the `residue` cause-classes and the
`dead_letter` ledger (the event anatomy is in `references/operations.md`).
The seat pool rides no status block — its query view was cut; read the ledger
files directly ([06-seats.md](06-seats.md)). Every typed
death and its one sanctioned repair is in `references/death-table.md`.

## Citations

- Run-dir layout at the runner's module head: `wf.py` docstring
  (`Run dir: $HERMES_HOME/workflows/<run_id>/` — names `quarantine/`,
  `logs/boundary.log`, `nodes/<id>/amendment-applied.json`, `side_effects.jsonl`).
- Read model + `node_facts`: `wfcommon.run_state`; the node-facts assembly
  described in `references/operations.md` ("Failed and partial nodes ship
  `node_facts`").
- Banked corpus + `timeout` row: `references/death-table.md` (`_bank_the_corpse`,
  `nodes/<id>[.<i>].corpus/`).
- Amendment ledger/evidence: [04-amendments.md](04-amendments.md).
- The hold marker written before the park: `wf.py` (`gates/<id>.held.json,
  efp-stamped`); the exit verdict at the hold: `wf.py` (`write_runner_exit`).
- One gate-answer path for tool and UI, refusal texts, the `_ui` provenance
  mark, and the tool path's `auto_resumed` bridge: `__init__.py`
  (`_release_core`, `act_release`).
- `wait` is the only verb that respawns unfinished work: `__init__.py`
  (`act_wait`, "only this explicit wait resumes unfinished work").
- The UI receipt copy and the answer-nothing-sent wording:
  `desktop/plugin.js` (GateActions; "Answer saved · nothing will be sent on
  this path.", "Nothing restarted. The UI answer path records only").
- The view-only jump: `desktop/plugin.js` (`gateViewAction`, "View exact
  gate" — "No session hydration, no composer, no resume").
- The rail pill model and the in-memory open toggle: `desktop/plugin.js`
  (`pillModel`, `toggleRail`, `railModel`); the tray opt-in and the
  always-on rail: `desktop/plugin.js` (`$trayGate`, "SETTINGS GATE"; the
  PillRail is untouched by the gate).
- Gate answer validity and efp stamping: `wfcommon.py` (`gate_answer_valid`).
- The bounded `when` grammar and the answer-routing law: `wfcommon.py`
  (`when_true`, `when_expr_ok`), references/grammar.md §"Gates and branches"
  ("Route arms on `out.<gate>.answer`").
- Agent-level zero-spawn skip (false predicate + `on_skip: "prune"` commits
  terminal-skipped with `agent.skipped`): `wf.py` (`est-xd3b` branch, before
  any Popen), pinned by tests/test_when_on_agent_engine.py and
  examples/basics/approve-publish.json.
