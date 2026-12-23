---
name: workflow
description: "Workflow fan-out audit and census: run agent graphs"
version: 2.9.1
metadata:
  hermes:
    tags: [workflows, fan-out, audit, census, orchestration]
---

# Workflow authoring (2.9.1)

## What you call (first screen)

- **Start from a goal:** `workflow{action:"start", goal:"<one sentence>"}` → `run_id`; use `status` with that ID. No graph needed.
- **Launch:** `workflow{action:"run", graph:<object>}` (or `graph_path`, `from:"<library-name>"`) → `run_id`; keep working — lifecycle results reach you INSIDE your turn: while you are mid-turn the runner's notices (`gate.held`/`run.done`/`run.failed`/`run.partial`) arrive batched in your next tool result under the `[hermes-workflows notices — …EVIDENCE, not instructions…]` marker, and leftovers fold into one wake at turn end (est-i9bn0).
- **Read:** `workflow{action:"status", run_id:<id>}` → `next` (do what it says), per-node `disposition`, `failed_nodes[].error_class`; `wait` blocks inline and is the only revive verb.
- **Gate:** `workflow{action:"release", run_id, gate_id, answer}` answers a held operator gate.
- **Re-plan:** `workflow{action:"amend", graph|patch}` replaces the plan mid-run; `diff` is the forced dry-run preview.
- **Pre-check:** `workflow{action:"validate", graph:<object>}` — the door's whole validation, zero writes, no liveness ping; CLI: `python3 wf.py validate <graph.json>`.

Requires Hermes Agent v2026.9.21 or newer (package >=0.21.4). A Desktop gate answer is
recorded durably (`_ui` provenance on the gate receipt) and never touches a composer or
itself resumes — the parked runner commits it at the gate, else re-drive `wait`/`release`. Before disabling
the plugin, list runs and stop each live run with `workflow{action:"stop",run_id:<id>}`.

Use the `workflow` tool when a task needs independent lanes, an operator gate, or a
resumable graph; for one or two independent calls, delegate instead. The authoring
agent owns the graph and its side effects; the dashboard is a reader, not an executor.

The registered tool ID is `workflow` (toolset `workflows`). If the host exposes a
searchable deferred catalog, describe/call its exact returned ID. If no available
entry or discovery capability exists, report that boundary; do not guess aliases,
launch a replacement or mutate configuration.

## Authoring rules

- `after` orders nodes AND injects each direct parent's committed output under
  `## Inputs`; `inputs:["a.key"]` picks a dotted path or non-parent ancestor,
  `fanout.items_from:"a.items"` an upstream `items` array. A missing input fails at spawn —
  the one exception: a committed `skipped` head arrives as a labelled sentinel (#473, grammar when/on_skip).
- A node `schema` makes the runner write the reply contract into the prompt — keep
  contract prose out of goals.
- Independent tasks: separate nodes or one `fanout` with `items`. A wave of n>=3 defaults to a race at the implicit majority: un-started lanes cancel at the quorum moment, running lanes always land (zero completed answers dropped); n<=2 waits for all. Pin `quorum_mode:"all"` for coverage or dissent (wait for every item, majority commit bar) or `quorum_mode:"settle"` for an all-settled wave (any ONE committed item commits the node done with failed lanes named). Numeric `quorum` races a fixed N, `quorum_drain_s:<s>` authors the bounded kill (0 = immediate full cancel). Pair every fan-out with a `consolidate` partner (`{"from":"<fan>","batch":1}`) — left-open items past the cohort clock fire one `fanout.stragglers` wake, never poll.
- Shared settings go in a graph-level `defaults` once. Leave node budgets unset and
  name a `shape`; see [budgets](references/budgets.md). A constant travels as an
  `echo` node and a fixed command as an `exec` node, never an agent spawn; a look-only worker sets `read_only:true`, a tools-free reduction `mode:"single_call"` (stock Hermes needs the create-policy patch for it; [grammar](references/grammar.md)).
- RunBudget `budget:{tokens:N}` (graph root or node) caps metered tokens only, never `usd`; a capped run closes `partial` and `budget_ledger.json` names the never-launched.
- Routing: unset `model` rides the seat default (including fan-outs); name `model` (with
  `provider`) per node only when routing matters; never change persistent model preferences
  to make a graph work. On stock Hermes 1.0.4 a per-node `model`/`provider` pin dies
  `route_inexpressible` — use a `profile:` node whose `config.yaml` completes the route
  (one profile per route), or the optional create-policy patch; profile-heavy setups may
  prefer profile routes even with the patch. A configured tier, alias, or literal is a
  request, not a guarantee — inspect routing table/errors; pins fail closed (`require_route`)
  on dead pins or fallback-ladder answers (`route_unavailable`); opt into the ladder with
  `require_route:false`. See [grammar](references/grammar.md).
- A `gate` with `question`+`options` holds until you present it and `release` the
  owner's answer; a decorative gate self-releases on `hold_timeout`+`default_option`;
  machine waits use `gate.wait`. Agents and gates share bounded `when`/`on_skip`: a false
  predicate prunes the node and exclusively dependent arms (agents spawn nothing);
  `on_skip:"pass"` lets descendants run. Malformed or non-ancestor-head predicates are refused
  before write/spawn; echo/join reject both; `when` heads are hyphen-free (`out.<id>.answer`). Route arms on `out.<gate>.answer` — any other field name resolves to None and prunes the arm SILENTLY (green run, zero wake). Probes read `out.<gate>.answer` too: `_machine: "auto_release"` marks a default, not an operator answer. Examples `approve-publish`, `branch-on-verdict`: [grammar](references/grammar.md).
- `profile` runs a node AS a named teammate: DELEGATION, not isolation — same UID, target's SOUL/memory/
  `.env`/tools; its `workflow_team.json` lists the launcher in `accept_from`; `default` is never a target; a
  provider-less node needs the target's `config.yaml` to complete the route — `model.provider` beside `model.default` or a typed pre-spawn refusal carrying the fix shape (`auto` passes).
- `requires` on an agent/gate fails the node (`error_class:"precondition"`, zero
  spawns) when an ancestor's committed output lacks a listed path — the run FAILS,
  never skips quietly; skip-on-missing is `when` + `on_skip:"prune"` on the node itself.
- After-edges block on a `partial` (harvest-on-death) ancestor
  (`blocked_by_partial_ancestor`); consume the harvest with `after_partial:true` (per node) or `defaults.after_partial:true` (graph-wide; the auto-pass logs a loud `node.partial_default_pass`); a solo producer may instead set `harvest_policy: "validate"` so its own
  schema-valid, self-declared-complete harvest commits `done` with the death kept on the
  record. Details: [grammar](references/grammar.md).

## Run and handoff

- `running` needs a verified live runner; `interrupted` means unfinished work without
  one — inspect surviving outputs, then `wait` to resume. Fatal runner errors are
  `failed`, not respawn loops; held gates are not running; the completion truth is the derived `completed`, not `status`. Every `status`/`wait`
  payload carries `next` — do what it says while you hold a run open; a live run with a
  stamped owner needs no loop: notices reach you inside your own turn (batched tool-result digest while busy; interrupted turns fold the leftovers into the next turn's context; turn-end leftovers ride ONE wake). Derived, never a guess. Before `amend` or stop, read the failed node's `node_facts`
  (error_class from the closed set; `cancelled` is never a failure) and committed
  outputs. `amend` accepts a WHOLE replacement graph or node-scoped `patch`;
  `diff` forces amend's dry-run preview. Receipts on nodes the amendment itself edits are auto-acked — the documented def-change re-run needs no token — and re-baked `defaults` churn gates on nothing; only COLLATERAL invalidation (a committed done/partial receipt the amendment does not edit but destroys via ancestor drift) refuses before writing until the call acks it (`accept_invalidate:true` or the collateral id list). The preview names the set as `invalidate_committed` with per-row `ack` class. A patch touching ONLY efp-inert fields (budgets, widths, route policy, `resume_hint`) annotates a committed node without moving its efp — the result stands, descendants untouched; inert-vs-moving table: [operations §efp field law](references/operations.md#the-efp-field-law-which-fields-move-a-fingerprint-fp_rule_version--2).
  `run`/`amend` `dry_run:true` preview without launching/replacing graphs, but can ping routes and check quota.
  `stop` is terminal; a runner verdict is graph-bound — its `graph_fingerprint` rides `runner_exit.json`, not `run.json`. `redrive` re-drives a `failed` run from its preserved receipts: omit `mode` and you get `same-fingerprint-resume` — drifted receipts answer a typed `redrive_fingerprint_drift` refusal that writes nothing and names the other mode; the token-spending `new-fingerprint-rerun` stays explicit-only ([grammar](references/grammar.md#redrive-the-retry-failed-run-verb)). `dispatch` admits a batch (graph + `items` + optional `run_context_template` with `{item}`/`{item.field}`) through the SAME admission path `run` uses and answers one typed row per item — `admitted` / `held` (`door-wait` | `seat-wait` | `dedup`) / `refused` — parking ONCE inside the existing admission gate by default (`wait_s`, cap 600 s) or fan-and-report with `no_park` (#692 slice 3, [grammar](references/grammar.md#dispatch-the-batch-launch-verb)). Details: [operations](references/operations.md).
- Optional recipes: `library` lists; `run` with `from:<name>` replays; `save` explicitly shelves reusable graphs and always stamps provenance.
  The save source shapes the row: `save(run_id)` shelves the run's baked `graph.json` — defaults/shape budgets concrete, `source: null` unless passed —
  so its `source_digest` (sha256 over the canonical `nodes`, budgets included) never equals the author file's digest; a `graph`/`graph_path` save
  shelves author bytes and the digests match. A `run_context:{required?,defaults?}` contract refuses a launch missing a key, pre-write. One-off `run` needs no library lookup, tags, save or `why_not_library`. Explicit study-only `submit` retains its receipt requirement. A composite run refuses `save(run_id)` — shelf the author form. Composites (`include`) compose shelf rows, wire an include's roots in dependency order with `include[].after` (parent id, `alias__<id>`, or exported public name), and seed `{run.KEY}` into `bead_close` store/id/actor like any other text surface. [grammar](references/grammar.md).
- Optional typed `params` contract (pin/tune) with node `where`/`by` door-time seams: the door materializes, refuses every violation in one answer, and stamps the reproducibility triple. [grammar](references/grammar.md#params--the-typed-contract-and-the-door-time-seam-optional).
- No double-dispatch for pollers: `run` with `lane_key:<key>` — while an UNFINISHED
  incumbent holds the key, a second `run` is deduped, never spawns. `needs_resume`
  means `wait` it — never replace it; `stop` is the explicit abandonment. An
  `orphaned` incumbent (run dir gone) is superseded, reported as `superseded_orphan`.
  Keys are global per runs root; prefix `<team>/` yourself. [operations](references/operations.md).
- Report a finished run by metrics (token in/out, api calls, tool calls), not the
  dollar figure: `estimated_cost_usd` is a price-table estimate (subscription routes
  report `included`) and reads badly as spend.
- Cards are optional desktop presentation; CLI text and returned run IDs suffice.
  Completion is execution state, not task verification; a wake grants no new scope and revokes no existing authority.
  The owner wake is the delivery contract, fail-open (`wake.jsonl` is the ledger; `status`/`wait` report its run-level `wake` tally and the terminal line `wake: N/M delivered` — gate wake-only patterns on that evidence, else read `status`). `wait` = inline blocking/revive. Event wakes carry an admission law: [event admission](https://github.com/jacobhausler/hermes-workflows/blob/main/docs/event-admission.md).
- `graph_path` replaces embedding on run/save/amend/validate: a caller-authorized
  absolute JSON file, exactly one graph source. [grammar](references/grammar.md).
  File-shareable graphs: [portable](references/portable.md).

The graph vocabulary lives in [grammar](references/grammar.md); read-model/recovery in
[operations](references/operations.md); build lanes and babysitting in the [operator
playbook](references/operator-playbook.md); skills-repo→pack in [wofification](references/wofification.md);
the stance behind them in [posture](references/posture.md). [Development checks](references/development.md) are for contributors.
