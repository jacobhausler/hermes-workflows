# Workflow examples

**First run in three steps:**

1. **Write the goal.** One plain sentence naming the outcome you want — that
   text is the whole input; you never author a graph to get started.
2. **`workflow{action:"start", goal:"<goal>"}`.** The door validates, synthesizes
   the smallest graph that satisfies the goal, and dispatches it; the answer is a
   `run_id`. The launch verb is the `workflow` tool's `start` action — the pack
   ships no `workflows` CLI.
3. **`workflow{action:"status", run_id:"<run_id>"}`.** Watch the run; a held gate
   surfaces here with the `release` call that answers it.

Batteries-included [`wf/1`](../references/grammar.md) graphs you can run with the
seeds declared in their descriptions (`workflow run graph_path=...`), fork as a starting point, or shelve into your
library (`workflow save graph_path=... name=...`). Each file's top-level
`description` is the full contract — seeds it expects, arms it can take, and
what each node owns; this page is just the map.

Adopting graphs published elsewhere (someone else's pack)? The recipe — verify
manifest digests BEFORE save, always pass `source=`, absolute `graph_path`, and
expect machine-baked gate argv to refuse off the owning machine — is
[Adopting an external pack](../references/operations.md#adopting-an-external-pack).

Every example with a `receipts/<name>/author-run.json` directory at the repo
root has been **run for real** against a live target: the receipt pins the
graph digest and the run ids of the laps that proved each arm (including the
halt arms — a template whose failure path has never fired is a decoration).
The rows without a receipts dir are validated cold (structural tests +
`validate`, run on a seat with whatever capability classes the row pins
bound — on a clean seat those class-pinned rows refuse the launch BY NAME
until you bind them, as their descriptions state), not smoke-run — treat
them as blueprints, not proofs.

Every example ships with a derived diagram — table, queue, and the
DIAGRAM LAW v1 layout spec live in [diagrams/README.md](diagrams/README.md) — the
repo docs tree; the runtime zip ships maps and graphs, not art.

## Primitives first

The graph vocabulary is small: every example either teaches ONE primitive
minimally, or composes several. Start from the primitive you need — the
minimal teacher shows it alone; the compositions show it working against the
others.

| Primitive | Minimal teacher | Composed in |
|---|---|---|
| agent + schema + shape | [`smoke.json`](basics/smoke.json) | everything below |
| parent-output injection (`after` orders AND injects) | [`exchange-run.workflow.json`](basics/exchange-run.workflow.json) | [`incident-response.json`](ops/incident-response.json) (probe records into the verdict seat) |
| operator gate (holds until released) | [`operator-atom.json`](basics/operator-atom.json) | [`approve-publish.json`](basics/approve-publish.json), [`escalation-ladder.workflow.json`](review/escalation-ladder.workflow.json), [`submit-pr.workflow.json`](release/submit-pr.workflow.json) |
| complementary `when` + `on_skip: "prune"` pair | [`branch-on-verdict.json`](basics/branch-on-verdict.json) | [`triage-route.workflow.json`](build/triage-route.workflow.json), [`issue-to-pr.workflow.json`](release/issue-to-pr.workflow.json), [`incident-response.json`](ops/incident-response.json) |
| fan-out — explicit-`quorum` race (SIGKILL straggler) ‖ `quorum_mode:"all"` barrier | [`quorum-probe.workflow.json`](build/quorum-probe.workflow.json) | [`triage-route.workflow.json`](build/triage-route.workflow.json) (`batch-run`, no-quorum wave) |
| fan-out — wait-all barrier (`quorum_mode: "all"`, every lane answered or named missing) | [`census-fanout.workflow.json`](build/census-fanout.workflow.json) | [`crew-shape.workflow.json`](build/crew-shape.workflow.json), [`incident-response.json`](ops/incident-response.json) (per-member live probes via `items_from`) |
| machine gate — bare timer (`wait_s`) | [`incident-response.json`](ops/incident-response.json) (`confirm-live` debounce) | — |
| machine gate — polling probe (`until_argv`, zero tokens while parked) | [`machine-watch.workflow.json`](release/machine-watch.workflow.json) | [`incident-response.json`](ops/incident-response.json) (`recovery-probe`), [`release-lifecycle.workflow.json`](release/release-lifecycle.workflow.json) (`await-ci`) |
| typed launch seams (`params` pins/tune, `where`, `by`) | [`admission-lap.workflow.json`](build/admission-lap.workflow.json) | — |
| `after_partial` (a partially-dead producer must not darken the packet) | [`escalation-ladder.workflow.json`](review/escalation-ladder.workflow.json) (`land_gate`, `escalate`) | most join/barrier tails: [`census-fanout.workflow.json`](build/census-fanout.workflow.json), [`crew-shape.workflow.json`](build/crew-shape.workflow.json), [`council-shape.workflow.json`](review/council-shape.workflow.json), [`issue-to-pr.workflow.json`](release/issue-to-pr.workflow.json) |

**The flagship composition is [`incident-response.json`](ops/incident-response.json)**:
alert triage -> debounce timer -> fan-out live-probe barrier (one lane per
cluster member, wait-all so every silent probe is named) -> three-way verdict ->
complementary branch pair -> mitigation -> polling recovery probe -> merge-gated
close. Read it after the teachers: it is the catalog's pieces, assembled.

 — one idea each, read these first

| File | Shape | Teaches |
|---|---|---|
| [`smoke.json`](basics/smoke.json) | agent → 2-way fan-out → agent | The provider smoke test: the shortest legal path that proves a route answers before you trust a real graph with it. No seeds, no gates; the first two nodes carry minimal `{result}` schemas — a route that answers with garbage fails the smoke instead of passing it quietly. |
| [`approve-publish.json`](basics/approve-publish.json) | draft → operator gate → single arm | The two gate laws: an operator `gate` holds until released, and complementary `when` + `on_skip: "prune"` branches route exactly one arm. |
| [`branch-on-verdict.json`](basics/branch-on-verdict.json) | judge → verdict-branch pair | Routing on a *machine* answer instead of an operator one. |
| [`operator-atom.json`](basics/operator-atom.json) | brief echo → operator hold → join | The decision-park starter: an operator hold is a park, not a wall — no `hold_timeout`, so no timer ever answers in the owner's place. Run it as-is from a fresh clone. |
| [`exchange-run.workflow.json`](basics/exchange-run.workflow.json) | echo → courier → leaf | Byte portability: a graph travels save → library → re-run and the hand-off is proven by re-reading committed records, never chat memory. |

## build/ — fan-out, barriers, ledgers

| File | Shape | Teaches |
|---|---|---|
| [`triage-route.workflow.json`](build/triage-route.workflow.json) | intake → classifier → when-guarded arm heads | Queue triage: a boolean the grammar *can* see (`has_urgent`) routes either an operator escalation or a rule-driven batch; the complementary `when` rides on each arm head itself. |
| [`bulk-transform.workflow.json`](build/bulk-transform.workflow.json) | manifest → per-item lanes → audit | Barrier fan-out: the audit reconciles `all_results` against the declared manifest *and* re-checks the filesystem — evidence-without-command is a failed lane. |
| [`census-fanout.workflow.json`](build/census-fanout.workflow.json) | roster → pinned wait-all barrier → tally | Deterministic tally over N machines: every item answered or *named missing*, counts computed from the record, a dead gauge prints as a loud red row, never silent loss. |
| [`quorum-probe.workflow.json`](build/quorum-probe.workflow.json) | raced probe ‖ reconciled barrier | The speed/coverage contrast in one run: an explicit-`quorum` race SIGKILLs the straggler at the quorum moment and the report states the cancelled set honestly; the `quorum_mode:"all"` barrier reconciles survivors against a master catalog. |
| [`rubric-repair.workflow.json`](build/rubric-repair.workflow.json) | author → blind rubric → one repair → re-score → stop rule | The smallest honest admission pipeline: the rubric seat re-reads the record AS COMMITTED, exactly one repair round exists, a second disagreement is the stop rule (never another loop), and the disposition node fires on its one live dependency whichever path the gates took. |
| [`admission-lap.workflow.json`](build/admission-lap.workflow.json) | typed params + door-time seams | The worked launch contract: `pin`/`tune` slots, a `where` depth-ladder that keeps the audit lane out of the committed graph unless depth=full, a `by` verb-family patch on the work node's goal — and one refusal naming every missing/unknown/undomain binding before any write. |
| [`crew-shape.workflow.json`](build/crew-shape.workflow.json) | orders → crew barrier → re-run verify → closeout | The canonical crew shape: a barrier fan-out executes one stock command per order, and the verify seat re-runs every command ITSELF — evidence-without-command is a failed lane, an unreproducible `ok:true` outranks the lane's own claim, and every unsaid order is NAMED, never counted out. |

## review/ — independent judgment

| File | Shape | Teaches |
|---|---|---|
| [`blind-council.workflow.json`](review/blind-council.workflow.json) | blind seats → synthesis | Independent review: seats never see each other, synthesis must carry a verify-list; seats pin capability *classes*, not vendor models. |
| [`portable-review.workflow.json`](review/portable-review.workflow.json) | recon → 2-way fan-out → synth | A review that runs on any estate with no host vocabulary in its goals. Seeded run: `run_context` `target_dir` = the directory to review (every node spawns in an empty per-node work dir, so the target must be named). |
| [`escalation-ladder.workflow.json`](review/escalation-ladder.workflow.json) | builder → verifier → branch | Verify-then-branch: a fresh verifier outranks the builder's claim; verified lands behind an operator gate, failed escalates the *whole packet* to an operator hold. `after_partial` keeps a partially-dead verifier from darkening the packet. |
| [`council-shape.workflow.json`](review/council-shape.workflow.json) | docket → blind review barrier → adjudicate → report | The canonical council shape: seats are fan-out children that never see each other, the adjudicator counts voices FROM the record, and the pinned `quorum_mode:"all"` surfaces every silent seat in `missing[]` — a straggler dropped quietly is a broken council, not a unanimous one. |

## release/ — the SDLC back half

| File | Shape | Teaches |
|---|---|---|
| [`issue-to-pr.workflow.json`](release/issue-to-pr.workflow.json) | triage → halt ‖ work → verify → gate → publish | The distilled *→PR lifecycle: abort *before* investment on non-work, baseline-then-delta testing, and a publish arm that cannot run unless the verify arm said ok. |
| [`release-lifecycle.workflow.json`](release/release-lifecycle.workflow.json) | preflight → prep → **verify** → publish → **await-ci** ‖ channel checks → closeout | Fail-closed drift: an *independent* verify node catches a bump that touched one artifact but not another and structurally halts; await-ci is a **machine gate** parking on a fixed probe argv while CI finishes (zero tokens while parked). |
| [`submit-pr.workflow.json`](release/submit-pr.workflow.json) | preflight → validate → draft → gate → submit → **verify** | The reusable *→PR stub: whatever built the branch (issue-to-pr, a hand session, anything), this owns 'code done' → 'PR verified live' — secret-scan preflight, the repo's own validation re-run by the workflow itself, an operator submit gate, and an independent API read-back that never trusts the submitter's word. Plug it in wherever; never merges. |
| [`gated-publish.workflow.json`](release/gated-publish.workflow.json) | draft → owner gate → one arm | The template-of-templates for operator-authorized publishes. |
| [`machine-watch.workflow.json`](release/machine-watch.workflow.json) | zero-token poll → release on exit 0 | Scheduled watching: `until_argv` machine gate, `lane_key` dedup for cron double-fire. Parallel lanes must never share one global scratch — path-bind `MW_STATE_ROOT` per lane at the shelf launch ([state roots](../references/example-tour.md#state-roots--the-handoff-file-law-for-machine-gates)). |

## ops/ — incident & fleet

| File | Shape | Teaches |
|---|---|---|
| [`incident-response.json`](ops/incident-response.json) | alert → debounce → fan-out probe barrier → verdict-branch → recovery probe → close | The flagship: every primitive class in one lifecycle — verdict-branch gate pair, wait-all live-probe fan-out (`items_from` the triage cluster), machine recovery probe with sticky-zero flapping law, merge-gated close. Adapt the lanes to your stack; one state root per incident — path-bind `IR_STATE_ROOT`, never a shared global scratch. |
| [`bead-to-prod.json`](ops/bead-to-prod.json) | intake → plan → lane → verify → arm pair → owner gate → publish | The carrier-scale reference: the first bead-to-shipped lifecycle at carrier size — suite proof gates publication, a when-guarded pair lands a red verify on a halt arm, and the operator sits between green and ship. |

## Running one

For portable-review, choose an existing directory containing at least two
readable files. Pass its absolute path explicitly: every agent starts in its
own work directory, not the directory containing the graph.

```jsonc
workflow { "action": "run",
           "graph_path": "/abs/path/to/clone/examples/review/portable-review.workflow.json",
           "run_context": { "target_dir": "/abs/path/to/files-to-review" } }
```

Then `wait` on the returned `run_id`. Without a target this is not a useful
review; an empty target cannot supply the review fan-out.

For issue-to-pr:

```jsonc
workflow { "action": "run",
           "graph_path": "/abs/path/to/clone/examples/release/issue-to-pr.workflow.json",
           "run_context": { "project_dir": "/abs/path/to/clone", "issue_source": "/abs/ISSUE.md", ... } }
```

`graph_path` is resolved by the door on the machine running it — pass the
absolute path, not a repo-relative one. Seeds for each graph are listed in its
`description`. Author settings resolve through your plugin settings block — the
templates pin no vendor model id, though a few pin a capability class
(`council_a`/`council_b`), an effort level (`reasoning`), or a `tier` that your
`settings.models` binds. Then `wait` on the returned `run_id` until the
terminal status; held gates surface in the same call.
