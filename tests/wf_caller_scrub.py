"""Shared caller-identity scrub for door-launching test files (est-sy342.133 FU-5).

A gateway-SERVED test shell carries HERMES_SESSION_ID, and a workflow CHILD's
shell carries the nesting pins (WF_RUN_ID / WF_RUN_DEPTH, plus the runner's
HERMES_WF_RUN_DIR). A test that launches the door in-process without clearing
those has the door's depth gate join the TEST's own session/level: a proven
wf: child whose run record lives outside the sandbox WF_RUNS_ROOT FAILS CLOSED
(caller-run-record-unreadable on every run verb) — the B1 exposure class of
PR #945. A test launch is a FRESH top-level family, never a continuation of
the shell that runs the test. The suite strips the same family for every case
(scripts/suite.py `_NO_SESSION_IDENTITY` and the nesting-pin set); a solo run
of a test file must see the same law, so each door-launching file calls
`scrub_caller_identity()` at its top, before spec-loading the door.

Call sites (the six copies this helper replaces): test_params_contract_bwv0h,
test_plugin_asks_166_version_handshake, test_provenance_contract_126,
test_unconditional_version_stamp, test_wake_test_scratch_xfcps,
test_nested_depth_knob_sy342110. tests/test_shelf_isolation_71.py S6 keeps new
door-launching files honest about this law (helper, marker, or ledger entry).
"""
import os

CALLER_IDENTITY_ENV = ("HERMES_SESSION_ID", "HERMES_UI_SESSION_ID", "HERMES_WF_RUN_ID",
                       "HERMES_WF_RUN_DIR", "WF_RUN_ID", "WF_RUN_DEPTH")


def scrub_caller_identity(environ=None):
    """Pop the caller's session identity and nesting pins (the six names in
    CALLER_IDENTITY_ENV) from os.environ — or from any mapping passed in —
    and return the tuple of names, so a caller can assert what it cleared."""
    env = os.environ if environ is None else environ
    for key in CALLER_IDENTITY_ENV:
        env.pop(key, None)
    return CALLER_IDENTITY_ENV
