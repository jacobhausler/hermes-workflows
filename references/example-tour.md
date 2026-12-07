# Fan-out, gates, branches — the tested tour

The operating rules live in [../references/grammar.md](../references/grammar.md); this file is
the fold of AGENTS.md §3c (bead hw-73c): the snippet, the gate/fan-out laws, and what
each shipped TEMPLATE guarantees beside its author-run receipt. AGENTS.md stays under
core's 32,000-char subdirectory-hint cap so a mid-run load drops no middle.

```json
{ "id": "lanes", "type": "agent",
  "fanout": { "items": ["alpha", "beta"], "goal": "Audit {item}. Write <path>/{item}.md first.", "quorum": 1 } }

{ "id": "approve", "type": "gate", "after": ["lanes"],
  "question": "Ship the report? Answer 'ship' to publish, 'hold' to stop.", "options": ["ship", "hold"] }

{ "id": "go",   "type": "gate", "after": ["judge"], "when": "out.judge.verdict == 'ship'", "on_skip": "prune" }
{ "id": "hold", "type": "gate", "after": ["judge"], "when": "out.judge.verdict != 'ship'", "on_skip": "prune" }
```

An operator gate holds until `release`; the desktop view shows the question and hands
the answer back to the owning session. `hold_timeout` + `default_option` makes a
decorative gate release itself (`gate.auto_released`); `hold_timeout` alone logs
`gate.expired` once and keeps holding, bounded by the park-watchdog floor (a
persisted time-box, default 6 h, event `gate.watchdog_settled`). Fan-out `quorum` (optional) races: once N
succeed, the rest are cancelled; an unkeyed wave of n>=3 takes the 2.0 default
race at the implicit majority — at the quorum moment un-started lanes cancel
and a running lane always lands its answer (the bounded kill is authored:
`quorum_drain_s`); `quorum_mode:"all"` (or n<=2) waits for every item;
`goal` is optional when items carry their own. Machine gates: `wait:{"wait_s":N}` or
`wait:{"until_argv":[…],"every_s":60,"timeout_s":3600}`. Tested examples:
[examples/basics/approve-publish.json](../examples/basics/approve-publish.json),
[examples/basics/branch-on-verdict.json](../examples/basics/branch-on-verdict.json).
[examples/release/gated-publish.workflow.json](../examples/release/gated-publish.workflow.json) is a
operator-gated publish TEMPLATE built from the approve-publish seed (draft -> owner
gate -> complementary `when`+`on_skip:"prune"` pair on the answer -> exactly one
arm; no node names a vendor model — role vocabulary lives in prose, routing is the
seat default). Launch seeds `run_context:{"artifact":"<name>"}`. Validate + author
run tested (receipts/gated-publish/).
[examples/release/machine-watch.workflow.json](../examples/release/machine-watch.workflow.json) is a
scheduled-watcher TEMPLATE (zero-token machine-gate poll, releases on exit 0;
launch with `lane_key` so cron double-fire dedupes; timeout fails loudly for
the next deduped dispatch). Validate + smoke-run tested.
[examples/ops/incident-response.json](../examples/ops/incident-response.json) is a full
lifecycle TEMPLATE (alert-triggered incident: verdict-branch gate pair, machine
recovery probe with operator escalation, merge-gated close) meant to be adapted —
its `run_context` seeds and the sweep-adapter contract are the swap points; it
validates but is not smoke-run (real lanes need your stack).

### State roots — the handoff-file law for machine gates

Both watcher templates hand state between nodes through files under ONE state
root: `MW_STATE_ROOT` (machine-watch) and `IR_STATE_ROOT` (incident-response),
each defaulting to a single `$HERMES_HOME/<example>` scratch. The law those
blobs encode: deterministic **per-key state roots** — parallel lanes must never
share one **global scratch**, because two lanes writing the same `probe_broken`
/ `transition.claim` file cross-ack each other's probes (the six-false-clears
field receipt: one stale handoff clears six failing checks). **Path-binding
belongs on the shelf launch**: bind the root per key at launch — a distinct
`MW_STATE_ROOT`/`IR_STATE_ROOT` per dispatch (or a lane-scoped path derived
from `lane_key`) — not in graph prose. One shelf, many lanes, one root =
the lanes are sharing a scratch, and only the receipt proves it too late.

[examples/review/blind-council.workflow.json](../examples/review/blind-council.workflow.json) is
a review-council TEMPLATE (blind independent seats -> synthesis with mandatory
verify-list). Its seats pin CAPABILITY CLASSES (`council_a`, `council_b`) bound
through `settings.models` — no vendor model id appears in the file; an unbound
class fails the launch closed. Author-run receipt:
[receipts/blind-council/author-run.json](../receipts/blind-council/author-run.json).
[examples/build/triage-route.workflow.json](../examples/build/triage-route.workflow.json) is a
queue-triage TEMPLATE (intake -> classifier -> complementary `when` +
`on_skip: prune` carried by the arm heads themselves: operator escalation gate with
the answer consumed as data, or a rule-driven batch fan-out). The classifier emits
a `has_urgent` boolean because the when grammar cannot see array length; each arm
head hangs on the classifier and carries its own predicate (prune law: a cascade
skip needs ALL `after` deps skipped, so only what hangs BEHIND a dead head
cascade-prunes — the head's own `when` decides its fate); the fan-out head is an
arm-scoped `batch-prep` forwarding the routine set, not the classifier itself.
Author-run receipt:
[receipts/triage-route/author-run.json](../receipts/triage-route/author-run.json).
[examples/build/quorum-probe.workflow.json](../examples/build/quorum-probe.workflow.json) folds
the speed/coverage contrast into one file: a `quorum`-raced probe fan-out whose
report must state the cancelled straggler set honestly, beside a pinned
`quorum_mode:"all"` barrier
that reconciles survivors against an explicit master catalog so a dead lane prints
as a loud coverage gap, never silent loss. The two fan-outs are sibling nodes with no
branch gates, so every author/peer lap walks both folded modes in a single launch;
laps exist per-engine-side, not per-mode.
[examples/build/bulk-transform.workflow.json](../examples/build/bulk-transform.workflow.json) is a barrier-fan-out TEMPLATE (declared manifest -> per-file transform lanes -> audit that reconciles all_results against the manifest via an ancestor `inputs:` ref and re-checks the filesystem itself; evidence-without-command is a failed lane). Smoke-run on the author's deployment: [receipts/bulk-transform/author-run.json](../receipts/bulk-transform/author-run.json).
[examples/build/census-fanout.workflow.json](../examples/build/census-fanout.workflow.json) is a
census TEMPLATE (fan-out auditing N generic machine items with a DETERMINISTIC
TALLY): an echo roster node carries the master item list, a `quorum_mode:"all"` barrier
audits every item against `{item, observed, ok}`, and the tally synth READS
`audit.all_results` against the roster — every item answered or NAMED missing,
counts computed from the record, never prose. One item (battery-gauge) is a
designed dead gauge so the tally's loud-row law is exercised on every run; the
report node consumes the tally via `after_partial`. Two author laps — honest
(dead gauge as a loud red row) and severed (a child cut from the record becomes
a NAMED missing row): [receipts/census-fanout/author-run.json](../receipts/census-fanout/author-run.json).
[examples/build/rubric-repair.workflow.json](../examples/build/rubric-repair.workflow.json) is a
bounded-admission TEMPLATE (author -> blind rubric scoring of the committed artifact ->
exactly one repair of the named findings -> frontier re-score -> second-disagreement STOP
RULE -> exactly one disposition, echoed at zero tokens). The core ships no
general loop engine — only the bounded `rework` loop-back edge (grammar.md:87)
— so the loop here is structural: the re-score hangs behind the repair and a clean first pass
cascade-prunes the whole repair arm; the STOP is a machine `when` on the re-score's
`disagreements` count (>= 2 halts, < 2 admits), and blindness is carried by `inputs` —
each scoring seat receives the artifact path only, never the author's or the repairer's
claims. The re-score pins the capability class `council_a` (bind it in `settings.models`;
an unbound class refuses the launch by name). Validated + pin-tested
(`tests/test_examples_hw_gft.py`), not smoke-run.
[examples/review/escalation-ladder.workflow.json](../examples/review/escalation-ladder.workflow.json) is a verify-then-branch TEMPLATE (builder -> fresh independent verifier -> when-pair carried by the two operator arm gates themselves: verified lands behind the land gate, failed escalates to an operator hold with the whole packet; the core's only loop idiom is the bounded `rework` edge (grammar.md:87) - retry ownership is spelled out, not implied). Both arms smoke-run: [receipts/escalation-ladder/author-run.json](../receipts/escalation-ladder/author-run.json).
[examples/basics/exchange-run.workflow.json](../examples/basics/exchange-run.workflow.json) is the
byte-portability TEACHING PAIR — the file itself is the artifact that travels the
save → library → re-run loop (the loop's verbs, told in the description; the proof
laps live in the author receipt, never in node prose). An echo commits the token at
zero tokens, a courier copies it as pure data from its declared input, and the leaf
proves the hand-off only by re-reading both committed records from its `## Inputs` —
never from chat memory. No node names a model; children ride seat defaults.
Author-run receipt: [receipts/exchange-run/author-run.json](../receipts/exchange-run/author-run.json).

[examples/build/rubric-repair.workflow.json](../examples/build/rubric-repair.workflow.json) is the smallest honest admission pipeline TEMPLATE: author -> blind rubric -> one repair -> re-score -> stop rule -> one disposition, on existing grammar only. THE LAWS IT TEACHES: the rubric seat re-reads the record AS COMMITTED (never the author's narrative — an author that grades its own homework was not reviewed); exactly one repair round exists because a second disagreement is the STOP RULE routed to the operator with the open question named, not another loop (the core's only loop idiom is the bounded `rework` edge, grammar.md:87 — the round count lives in the bytes); and the disposition node fires on BOTH paths because it keeps one live dependency — the repair arm prunes on agreement, and a terminal-skipped sibling does not cascade-kill a node with a surviving dep. Validates cold.
[examples/build/admission-lap.workflow.json](../examples/build/admission-lap.workflow.json) is the worked TYPED-LAUNCH-CONTRACT template: a top-level `params` block (pins carry content, a tune knob carries presence and patch), a `where` depth-ladder that keeps the audit lane OUT of the committed graph unless depth=full (the ladder's removed rung cascade-prunes), and a `by` verb-family patch that swaps the work node's goal per effective value. Its description walks the dispatcher flow: a zero-LLM guard prints one LAUNCH brief, the session launches with a run_context binding map, and the door refuses every missing/unknown binding in one answer BEFORE any write — while `library name:`/`/wf show` surface the contract (pins unfilled, tune defaults pre-filled) to dispatchers. Validates cold; the seams are door-time, so the run record shows the concrete graph either way.
Library templates: `workflow {"action":"library","name":"<name>"}` or
`/wf show <name>` lists required `{run.KEY}` inputs and an instantiate command.
Supply explicit nonempty string values with `run from:<name>`; the door binds
all shared text fields and refuses any surviving ref before writing or spawning.
Optional `save params:{KEY:{desc,default}}` describes those refs in `meta.params`;
missing/dead declarations on an envelope save warn (non-fatal `s12`; bare saves
derive the contract from refs and never warn s12), omission retains prior params,
and `{}` clears them. Defaults are suggestions, never automatic launch inputs.
Inline unbound machine argv remains refused; ordinary inline text keeps its
existing verbatim leniency.

## Moved from AGENTS.md §3c (verbatim fold)

## The 1.0.1 settings variant (folded from AGENTS.md §3b)

Or, the 1.0.1 way — settings once, nodes carry only their work:

```json
{ "name": "check",
  "defaults": { "model": "<model-id>", "provider": "<provider-name>", "reasoning": "medium",
                "schema": { "type": "object", "required": ["ok"] } },
  "nodes": [
    { "id": "inspect", "type": "agent", "shape": "recon", "goal": "Inspect <target>." },
    { "id": "verdict", "type": "agent", "after": ["inspect"], "goal": "Judge the inspection." }
  ] }
```

## 5. Where things live at runtime

| What | Where |
|---|---|
| Run directories | `<runs_root>/<run_id>/` (`settings.runs_root`, else `$WF_RUNS_ROOT`, else `<resolved home>/workflows` — core's `get_hermes_home()`, which on a profile-scoped host is the profile's home, not the launch-root `$HERMES_HOME`) — `graph.json`, `run.json`, `events.jsonl`, `nodes/<id>.json`, `logs/<id>.a<n>.log`, `steer/`, `gates/` |
| Library | `<runs_root>/library/` |
| Child turn report | `HERMES_QUIET_TURN_REPORT_FILE` (per spawn, read then unlinked) |
| Tier stamp | `<run>/turn_report.tier` (`typed` / `untyped`, write-once) |
| Dashboard API | `/api/plugins/hermes-workflows/runs`, `/runs/{id}`, `POST /runs/{id}/gate` |
| Desktop plugin | `~/.hermes/desktop-plugins/hermes-workflows/plugin.js` on the **app** machine |

## Lane hygiene (folded from AGENTS.md §3d for the hint cap)

Every build-shape spawn (`shape: "build"` or a declared `repo:` lane) is
prefixed with a machine preamble — prompt-side only, like the resume preamble,
so it never touches graph.json, node records or the def hash. It bans
producing a RED run by checking a base ref out over a dirty tree (that
overwrites uncommitted work in place), prescribes commit-tests-first + a
throwaway detached worktree (or a named stash) for the RED state, and orders
a WIP commit before the turn cap. A lane that still dies unbanked is not
lost: its tool calls are journaled in the profile's state.db, and
`python3 scripts/lane_recover.py --run <id> --node <node> [--out <dir>]`
(or `--profile <name> --skey <key>`) replays the write_file/patch calls into
a restore dir — triage list by default, files + an unmatched-patch report
with `--out`; exit 2 no session, 3 nothing journaled. The db is opened
read-only.

**Retry after a dead attempt.** The preamble's
`git worktree add -b lane/<wp> <path>` dies before a revival's first move when
the dead attempt left its branch behind (`fatal: a branch named 'lane/<wp>'
already exists`). The three exits (no-`-b` checkout, `worktree prune`,
`branch -f`) with their measured refusal texts — and the fact that an
uncommitted tree stays recoverable while the worktree path is free — live on
the one recovery page:
[../scripts/lane-recovery.md](../scripts/lane-recovery.md).

## Class notes: left_live_descendants (folded from AGENTS.md §3d for the hint cap)

`left_live_descendants` (#61): the runner is process-tree aware — an exit-0 spawn is believed only when its own process group is empty (the /proc walk behind liveness). A child that BACKGROUNDED the real work (detached suite) and printed progress chatter is `failed` with the verdict law in the error, a fenced answer over a live tree commits `partial` with the tree killed and proven dead, and a retry never re-spawns while the prior attempt's tree lives: the ladder kills it and proves death by /proc re-walk, or fails closed. The walk is recursive and the tracked pid-set persists across retries (#61b): double-fork/setsid descendants that reparent before exit are still found, counted, and re-adopted by every later judgment — never under-counted. An unreadable /proc is UNSAFE, never empty: judgment and quarantine probes fail closed typed when the process table cannot be read (machines without procfs keep the honest-empty degradation). An adopted orphan whose tree outlives it never commits a clean `done` — the completeness error rides WITH the answer (`partial` + this class). The class is terminal — never re-driven by either retry ladder. #448 closes the reaping-race false-red: zombie, vanished-row-with-ESRCH and drained-during-check all count as REAPED (a bounded settle precedes every stuck verdict; the commit-edge quiesce's dead-or-empty result returns the record untouched, so a banked-complete node commits instead of dead-lettering); fail-closed stands only for a tree still non-zombie live after the settle.
