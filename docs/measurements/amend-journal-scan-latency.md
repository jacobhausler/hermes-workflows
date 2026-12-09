# Amend reload watch: scan-from-zero cost on long journals

est-sy342.70 item 1 — the bytes-scanned and reply-latency figures for
`_await_graph_reloaded` (the applied-amend reload watch in `__init__.py`),
measured on synthetic long journals, and the recorded accept decision.

## Provenance

- Measured: 2026-12-08 (UTC), twice independently; the two full-bench runs
  agreed within ~15% on every size (single-digit ms at small journals,
  same-tenth s at large). Figures below are the second run.
- Code: `origin/main` `9bfc49b1fdc70654985d6f57c3c3875c7b3f595d`, the real
  `__init__.py::_await_graph_reloaded` called directly (not a re-implementation).
- Machine: Linux x86_64, 72 cores, Python 3.14.9, multi-session host at
  ambient load (`/proc/loadavg` 1m ≈ 9.6 during the bench).
- Harness: small and hermetic — synthetic journals built in a scratch dir
  under the lane's work root, one reader process, five warm reps per size,
  no load placed on the host. The harness is not committed; the exact method
  is: append ~105-byte JSON event rows (`node.extended` / `item.retrying`
  shapes); for the OBSERVED leg the matching `graph.reloaded` row naming the
  watched `amend` token and `sha` sits at EOF, so one from-byte-zero pass
  must reach it — the worst-case reply latency for the observed path; for
  the not-observed leg no row matches and `wait_s=0.0` yields exactly one
  full pass (the shipped per-poll work unit). Bytes scanned per pass is the
  full journal size by construction (the scan is `for raw in f:` from 0).

## Figures

| rows | journal bytes | pass_ms (median, warm) | not-observed pass_ms | scan MB/s | passes est. in a shipped 1.5 s bound | total bytes scanned per watch |
|---:|---:|---:|---:|---:|---:|---:|
| 170 | 17,658 | 0.37 | 0.37 | 48 | 31 | 0.5 MB |
| 1,000 | 104,406 | 2.18 | 2.08 | 48 | 30 | 3.1 MB |
| 4,600 | 484,205 | 9.49 | 9.48 | 51 | 27 | 13.1 MB |
| 10,000 | 1,053,905 | 20.61 | 20.73 | 51 | 22 | 23.2 MB |
| 100,000 | 10,638,904 | 210.42 | 218.80 | 51 | 6 | 63.8 MB |
| 250,000 | 26,763,903 | 538.56 | 528.53 | 50 | 3 | 80.3 MB |

`passes est. in a shipped 1.5 s bound` (the sixth column) ESTIMATES the pass
count from the measured median warm pass_ms — it is an estimate, not an
executed count. The shipped loop checks its deadline only AFTER a complete
pass (`AMEND_RELOAD_POLL_S` 0.05 s between passes), so a watch may start —
and pay for — one final pass after the poll sleep; the honest reading is the
estimate ±1 pass, worst case still the not-observed answer at the shipped
`AMEND_RELOAD_WAIT_S = 1.5`. The scan is linear in journal size at ~50 MB/s;
reply overshoot past the bound is at most one pass (the per-pass deadline law
the watch already documents).

Field context, read live from the estate runs root the same day: the largest
`events.jsonl` present is 485,662 bytes (`20261205-133327-hw-night-1205-wo2b`),
and the journal of the field incident whose six consumes wrote the bound
(`20261206-170731-lap-6`) is 17,748 bytes. The 26.8 MB row is ~55x the
largest journal the estate has produced.

## Decision (already made by the operator, recorded here per the bead)

The scan-from-zero cost is ACCEPTED — no read cursor. This is the operator
ruling of 2026-12-07 (est-sy342.50 review round 3), which shipped in #840
(squash `2ac8653e52930cabc46b0ed0e3315c9312396622`) and is carried verbatim
in `_await_graph_reloaded`'s docstring:

> Content identifies bytes, not an amend, so the delayed event of an older
> amend is rejected by the identity — and because a row naming this request
> cannot predate it, no byte offset or EOF sample is needed: the journal is
> scanned from byte zero, and one that did not exist when the amend began
> (its first rows are this apply's own) never disables the watch.

The bound comment shipped beside it records the field measurement that sized
the wait: "the six measured consumes all landed ≤1 s after their
graph.amended. One tick plus margin is the bound."

The figure that supports the acceptance: the largest journal the estate has
ever produced (486 KB) scans from byte zero in 9.49 ms — 0.63% of the
1.5 s bound, i.e. two orders of magnitude below the one scheduler tick the
watch is already willing to wait — and even a 55x synthetic (26.8 MB)
completes a full pass in 538.6 ms, inside the bound, so the observed reply
still lands on its first pass and the not-observed reply is ESTIMATED at at
most ~3 passes (~80.3 MB, derived from the measured median pass time — the
loop checks its deadline only after a complete pass and can start a final
pass after the poll sleep, so the executed count reads ±1; see Figures) of
pure sequential reads. A read cursor would trade this
noise-cost for exactly the entry-offset dependency the 12-07 ruling removed
(position carries no weight under identity binding), so it is declined.
