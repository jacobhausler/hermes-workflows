bump: patch

Wake delivery and gateway stop/kill cancellation now ask `session.resume` for
the snapshot only (`omit_messages`, `banner: false`). They read only the
identity, fence and queue fields, never the transcript. A full-history resume
of a long owner session outlived the 30 s wake RPC timeout under load, and each
retry stacked another abandoned lineage read on the gateway: 177 wake retries in
70 minutes on 2026-12-09 starved every other session RPC. On a 318-message
session the snapshot-only resume answered in ~3 s with 1.4 KB, against ~14.5 s
and 3.1 MB with the transcript. Pinned in tests/test_wake_native_admission.py and
tests/test_gateway_stop_cancel_orcj9121.py.
