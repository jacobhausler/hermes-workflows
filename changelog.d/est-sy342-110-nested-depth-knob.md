bump: minor

#447 (est-sy342.110): workflow nodes may launch their own workflows, bounded
by one settable knob — `WORKFLOW_MAX_DEPTH` (env, int >= 1, default 3: node
calls node calls node). The DOOR counts nesting, because it is the only run
launcher and every launch path passes through it: `run` (and its `dry_run`
preview), `start` (which forwards the caller's session to the same gate), and
`dispatch` (measured once for the batch, refused WHOLE past the cap before
the gate probe; every admitted item re-pays the gate with its own fresh
read). Levels count RUNS, not calls: a launch from a caller that is not a
workflow child starts at depth 1, a node of a depth-N run launches at N+1.
The caller's depth resolves first from its SESSION row — the same read-only
`wf:<run>:…` title join as the delete fence — then from env pins the runner
exports (`WF_RUN_DEPTH`/`WF_RUN_ID`, deliberately non-`HERMES_` names so
`terminal.client_env_passthrough` can carry them, since core's client-env
filter drops every `HERMES_*` name before a session's tool env), else the
caller is no child. The session id itself arrives as the registry kwarg OR,
for a caller with no kwarg to pass — a CLI verb (`wf.py dispatch`) or a direct
`act_*` call in a gateway-SERVED node's shell, which carries `HERMES_SESSION_ID`
and none of the pins — from the turn/process env, the same read the launcher
stamp uses; a served node is therefore bounded with no seat configuration at
all, and the pin pair is belt-braces for a caller no session can name. A launch past the cap answers ONE typed error
(`error_type: workflow_depth_exceeded`) naming the knob, the would-be depth
and the cap, and creates NOTHING — no run dir, no lane entry, no runner; a
proven workflow child whose own run record cannot be read FAILS CLOSED
rather than buying free nesting. The runner stamps `depth` on every run and
`parent_run_id` on nested launches into `run.json` (honest absence like
`binding`), echoes both on the launch answer past level 1, and reports them
in `status` derived from the stamp. An invalid knob value falls back to the
default and SAYS SO — the family's stderr `WORKFLOW_KNOB_WARN` line plus an
`{source: default, ignored: <raw>}` entry in the `knobs` block of
`doctor_version` (always) and `status` (ONLY when the value is invalid, so a
legal override leaves the status wire byte-identical to the pre-knob answer).
