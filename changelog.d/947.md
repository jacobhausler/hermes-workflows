bump: patch

The run.done skip ledger has no partial bypass anymore. A RunBudget-capped
close that ends with an unpaid skip debt (a pruned arm under a green
consumer, neither `alternate_validation` nor `skip_ok`) no longer buys grace
by exhausting the token budget: the partial close refuses, a
`run.blocked` line of class `skip_unvalidated` carries the rows AND the cap
facts verbatim (`exhausted_nodes`/`never_launched`) with no `run.partial`
line behind it, and the run closes FAILED exactly like the done-close arm
the #927 law shipped. A paid debt keeps the grace, and the `run.partial`
line now carries the rows and the true total like `run.done` does. The read
model shows the ledger on every partial read and cold-reads retained
pre-law graceful partials — and debt-refused capped closes — as FAILED,
the same direction the ledger already flips retained `done` runs.
`skip_ledger_census.py --graph` now also reports rework-reachable
when-guards as AT_RISK: a guard whose arm cascade-dies on the first pass
but whose re-entry a `rework` loop below it re-enters owes the debt on the
re-pass, where the runtime law closes FAILED. Two new engine-driven test
files (`test_skip_ledger_examples_light_sy342_123.py`,
`test_skip_ledger_examples_heavy_sy342_123.py`) drive every shipped example
on every arm and mutate each appearing arm to a wrong cross-name, so a
wrong `alternate_validation` on any of them goes red — not just submit-pr's
happy path. `references/operations.md` documents the cold-read
`done`->`failed` flip of retained runs, and the fan-items-derived test
keeps its fake sessions in a per-run temp scratch instead of `tests/home42/`
inside the tree (est-sy342.123 FU-A, F1, FU2, F2, F4).
