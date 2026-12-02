feat(wake): ephemeral test-run marker — WF_TEST_SCRATCH suppresses
test-child lifecycle wakes, WF_TEST_SUITE attributes them (est-xfcps,
BUGHUNT-v203(a)9).

A test suite that launches short-lived child graphs in tempdirs was paying
a turn per run.done in the triggering session to attribute a notice whose
named run dir fixture teardown had already destroyed — unsatisfiable by
design, and every test-heavy campaign lane paid it (the wp-w301 finding).

The marker is a declared-throwaway fact, not a heuristic: a launch env with
WF_TEST_SCRATCH=1 makes the door commit `ephemeral_test` (with the emitting
suite's name from WF_TEST_SUITE) into run.json, and the wake seam then
suppresses EVERY owner notice of that run — run.done, run.failed,
run.partial, gate.held — with reason `test_scratch`: zero POSTs, exactly
one probe row (`suppressed:"test_scratch"`, `delivered:false`, `suite`
field for attribution). Re-driving the same
instance adds nothing. The env marker alone also grounds the suppression
(old doors, crafted dirs); an unmarked run is byte-identical to today (no
run.json key, no suppression — the golden key set stands). Only the exact
value "1" marks: fail-open to the loud direction, the same law as the
wake tiers. Placement: the marker is a per-test opt-in — writer suites
that spawn real runners self-pin the pair beside their WF_RUNS_ROOT pin
(precedent: tests/test_params_contract_bwv0h.py, the named tax-bearer),
and scripts/suite.py STRIPS ambient WF_TEST_* so a launching lane's
shell can never decide suite outcomes. Measured end-to-end: a live-sim
(door env with lane identity + sink) invocation of the params-contract
suite now bills ZERO lane wakes where the pre-fix path POSTed one per
child run.done; the WF-GRAFT-1 delivery matrix and the session-wake
matrix keep every ordinary wake untouched.
