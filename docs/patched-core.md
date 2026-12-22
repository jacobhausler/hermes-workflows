# Patched core: optional patches and how to choose

The plugin runs on stock Hermes Agent. Graphs, fan-outs, gates, steer, resume,
the desktop view, and routing through the active profile or a node's `profile:`
all work unpatched. Two optional Hermes core patches add capabilities the
plugin can use; this plugin never applies either patch itself. Both patch files
ship in this repository under [`patches/`](../patches/README.md), pinned to
Hermes Agent v1.0.4.

| What you need | Stock Hermes 1.0.4 | Core with the corresponding patch |
|---|---|---|
| Graphs, fan-outs, gates, steer, resume, desktop view, cards | Works | Works |
| Per-node explicit `model`/`provider` pin | Refused at child resume (`route_inexpressible`); use `profile:` routes | Works with the gateway create-policy patch |
| `mode: "single_call"` node (sent as an empty `-t`) | Refused at child resume (`route_inexpressible`), 1.0.8 included; use an ordinary agent node | Works with the gateway create-policy patch |
| Typed `cap_exhausted` for a child that dies on `max_turns` | `error_class: unknown`, with partial output and the child log preserved | Works with the quiet turn-report patch |
| What to do | Nothing; choose a profile route or the profile default | Apply only what you need; the plugin never patches your core |

## Patch 1: per-node explicit model/provider routing

Stock Hermes 1.0.4 creates the titled session for a child with an empty launch
policy, then refuses `-m`/`--provider` when the child resumes that title. A
node that pins `model` or `provider` dies rc=2 with the resume-policy error and
is recorded as `route_inexpressible`. A fresh untitled CLI call with the same
flags succeeds, but Workflows spawns every node through `--continue <title>
--create-if-missing`, so the stock titled-create path is always the one in
play.

The gateway create-policy fix (P07, `workflow-create-policy`, PR #32 in
`hermes-agent`) freezes the creation policy at `session.create` and passes the
node's launch policy into the titled session. With that fix, a
node's authored `model` and `provider` ride the spawn argv and serve the
requested route. The delta is small: two files, +23/-11 against 1.0.4
(`hermes_cli/gateway_session_store.py`, `hermes_cli/main.py`).

### The patch

The pinned patch ships at
[`patches/p07-gateway-create-policy-v1.0.4.patch`](../patches/p07-gateway-create-policy-v1.0.4.patch),
base Hermes Agent v1.0.4 (`3158e0779add50282a6fa69e16e4eb2a26a9a623`).

- sha256: `db8cbe5f29826c1a745465c5590d91b9690632b6491d68b88088021c21d650b3`
- two files, +23/-11 (`hermes_cli/gateway_session_store.py`, `hermes_cli/main.py`)

From the root of a Hermes Agent v1.0.4 source checkout:

```sh
sha256sum /path/to/hermes-workflows/patches/p07-gateway-create-policy-v1.0.4.patch
git apply --check /path/to/hermes-workflows/patches/p07-gateway-create-policy-v1.0.4.patch
git apply /path/to/hermes-workflows/patches/p07-gateway-create-policy-v1.0.4.patch
```

### Without the patch: choose a profile route

Give each distinct model/provider route its own Hermes profile, then put the
profile name on the node instead of `model`/`provider`:

```yaml
# <profile home>/config.yaml
model:
  provider: my-provider
  default: my-model
```

```json
// <profile home>/workflow_team.json
{"accept_from": ["default"]}
```

```json
{"id": "review", "type": "agent", "profile": "reviewer-heavy",
 "goal": "Review the change. Return one fenced JSON object."}
```

Workflows spawns `hermes -p reviewer-heavy chat ... --continue <title>
--create-if-missing` with no `-m`/`--provider`. The target profile's
`config.yaml` is the route source; the door validates that the route is complete
(`model.provider` beside `model.default`, or an explicit `auto`) and that
`workflow_team.json` accepts the launcher before any spawn.

One profile per distinct route. If you already run profile-heavy Hermes — a
planner, a reviewer, a cheap worker, each its own profile with its own config
and session history — this is often the preferred shape even with a patched
core: the model travels with the role. A node that declares both `profile` and
`model`/`provider` still sends the pin and hits the stock refusal.

## Patch 2: typed turn-cap deaths

> **Delete this section when a stock hermes release writes `turn_exit_reason`
> natively.** (Upstream PR #121041 closed UNMERGED 2026-10-19 — the patch
> remains the only typed channel; re-file or adopt upstream if that changes.)
> After such a release, stock hermes writes the field natively, the patch is a
> no-op, and the two install branches collapse into one.

Workflow children are spawned as `hermes chat --query-file … --oneshot -Q
--source workflow` (turn caps enforced runner-side) and report through the
quiet turn report (`HERMES_QUIET_TURN_REPORT_FILE`). Stock hermes writes
`{pid, exit_code, error, reply}` there — enough to know a child died, not
*how*. The CLI's machine-readable turn outcome (`turn_exit_reason`) is exported
only by the `-z` usage-file path, which this spawn contract does not use.

The patch threads the loop's typed outcome into the quiet report as
`turn_exit_reason` (e.g. `max_iterations_reached(60/60)`), touching
`hermes_cli/quiet_single_query.py` and `hermes_cli/cli_single_query.py`.
A writer that never heard of the field still produces a valid record; a failed
turn still exits 1 — the field is additive.

### What the plugin gains

`_typed_error_class()` in `wf.py` reads the child's turn report and returns
`("cap_exhausted", reason)` **only** when `turn_exit_reason` is the loop's own
budget-depletion stamp. With the patch: `node.failed` carries typed
`error_class="cap_exhausted"` plus the reason, and the retry gate stops treating
a budget death as maybe-transient. Without it: the field is absent, the
function returns honest nothing, and the death keeps the prose-free `unknown`
class. Nothing on stdout can prove a turn-cap death — the runner will not grep
prose for it, which is exactly why the typed channel matters.

### The patch

The pinned patch ships at
[`patches/p01-core-turn-report-v1.0.4.patch`](../patches/p01-core-turn-report-v1.0.4.patch),
base Hermes Agent v1.0.4 (`3158e0779add50282a6fa69e16e4eb2a26a9a623`).

- sha256: `245899754bf946b6cd8ad7a56e63ecd5288393ff53299a8e2561a2a33004b975`
- two files, +12/-5 (`hermes_cli/cli_single_query.py`,
  `hermes_cli/quiet_single_query.py`)

Check your copy before applying:

```sh
sha256sum /path/to/hermes-workflows/patches/p01-core-turn-report-v1.0.4.patch
```

### Apply (source install only)

From the root of a Hermes Agent v1.0.4 **source** checkout (a `pip install -e` /
built-from-source install — a packaged binary has nothing to patch):

```sh
git apply --check /path/to/hermes-workflows/patches/p01-core-turn-report-v1.0.4.patch
git apply /path/to/hermes-workflows/patches/p01-core-turn-report-v1.0.4.patch
```

The stock v1.0.4 test tree does not carry a quiet-report test for this field; use
the round-trip verification below.

### Verify

One-liner proving the patched writer/reader round-trips the typed reason:

```sh
python3 - <<'EOF'
import os, tempfile
from hermes_cli.quiet_single_query import write_turn_report, read_turn_report
p = os.path.join(tempfile.mkdtemp(), "turn.json")
write_turn_report(p, exit_code=1, error="boom", reply="",
                  turn_exit_reason="max_iterations_reached(60/60)")
assert read_turn_report(p, os.getpid())["turn_exit_reason"] == "max_iterations_reached(60/60)"
print("patched OK")
EOF
```

Or the grep check: `grep -c turn_exit_reason hermes_cli/quiet_single_query.py` → `>= 3`.

After patching, a workflow node that exhausts `max_turns` should arrive as
`node.failed` with `error_class="cap_exhausted"` on the next run — the read model's
`turn_report` tier note flips from `untyped` (the patch is absent) to `typed`
(the note carries the bare tier value; see AGENTS.md §2d).

### Choosing between stock, profiles, and patches

- **Stock default:** run graphs on stock Hermes and let nodes use the profile
  default. No patch, no plugin-specific route setup.
- **Profiles:** when different nodes need different routes on stock, give each
  route a profile and use the node's `profile:` key. This is the unpatched
  alternative to per-node pins and is a natural fit for profile-heavy setups.
- **Create-policy patch:** use it when graph authors need explicit per-node
  `model`/`provider` pins on stock 1.0.4, or when a mapped tier resolves to a
  per-node model pin.
- **Turn-report patch:** use it only when you want `cap_exhausted` typed instead
  of `unknown`.
- The plugin never patches your core. The stock/patched boundary is enumerated
  and re-checked by [docs/stock-seams.md](stock-seams.md) and
  `tests/test_stock_seams_compat.py`.
