"""w2-036 pin (est-r50jx, wf nightly 2026-12-14): direct contract test for
`wfcommon.declared_status_is_done` — the ONE read law for a child's declared
terminal status. Measured zero direct test references in the 180-public-callable
census of wfcommon.py vs tests/; house shape per the batch-5 pins. Stdlib, serial.
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)) + "/..")
import wfcommon as W

fails = 0


def check(label, cond):
    global fails
    print(("PASS " if cond else "FAIL ") + label)
    fails += 0 if cond else 1


check(
    "declared_status_is_done: the declared done set is exactly done/ok/success/pass (a widening shows up here)",
    tuple(W.DECLARED_DONE_STATUSES) == ("done", "ok", "success", "pass"),
)
check(
    "declared_status_is_done: membership is stripped and lowercased — every spelling of the four words is done, mixed case and surrounding whitespace included",
    all(W.declared_status_is_done(s) for s in ("done", "DONE", " Done ", "ok", "OK", "success", "Success\n", "pass", " PASS\t")),
)
check(
    "declared_status_is_done: a non-str is NOT done — absent/None, int, bytes, list, dict and bool all refuse (call sites keep their own isinstance guard; this must never coerce)",
    all(W.declared_status_is_done(v) is False for v in (None, 5, 0, True, b"done", ["done"], {"status": "done"})),
)
check(
    "declared_status_is_done: any other string is NOT done — empty, whitespace-only, pending/running/failed/stopped/partial/skipped and an unknown word each refuse",
    all(W.declared_status_is_done(s) is False
        for s in ("", "   ", "pending", "running", "failed", "stopped", "partial", "skipped", "done!", "not done", "okay")),
)
check(
    "declared_status_is_done: the return is a real bool, never a truthy membership object",
    W.declared_status_is_done("done") is True and W.declared_status_is_done("nope") is False,
)

print(f"{'FAILED' if fails else 'OK'}: {fails} failure(s)")
sys.exit(1 if fails else 0)
