# bd_2026-11-13-jtf — W4 inspection receipt: panel/timeline truth + source-backed absence

Verified at candidate `93701e631ca00b84c73d89bec4f900504c2d320b` (2026-11-30, closecrew6 tail).

## Behavior tests (acceptance, green at candidate)

```
node --experimental-strip-types tests/test_node_panel.mjs
  ALL PASS: NodePanel — one node truth, closed facts, unknown-not-zero, tabs by status, one tail, no second assembler
node --experimental-strip-types tests/test_ship20_timeline_jtf.mjs
  ALL PASS: Timeline — recorded spine only, raw refusal/park, settled=recorded release, clocks named apart, selection exact
python3 tests/test_routing_routes.py
  ALL PASS
```

These cover the acceptance line: absent sentinels hide, cancelled loses red not
content, output/final from record, item selection not parent metrics, tail
containment/attempt/index bounds, timeline selection, separate run/child clocks.
Landed commits in candidate: `d55f108` (panel fact retention, parked/steer
distinct, recorded zeros real, opt/model badges kept), `1b5f8ab` (timeline
recorded-spine law), `0771edb` (CI discovery of both proof files — suite runner
sees `test_ship20_timeline_jtf.mjs`).

## Source-backed absence (no fake captures)

The third verification command in the bead,
`node scripts/ui2-proof/capture.mjs --case inspection`, cannot run at this
candidate and NO inspection screenshots are claimed:

- `scripts/ui2-proof/capture.mjs` does not exist in the candidate tree
  (`git ls-tree 93701e6 scripts/ui2-proof/` is empty). The harness lives at
  `tests/proof-harness/capture.mjs`.
- The harness has no `inspection` case: `tests/proof-harness/cases.json`
  implements exactly `baseline, gate, coverage, held-gate-snapshot-example,
  graph`. The only captured sets on record are
  `tests/proof-harness/captured/bd_2026-11-13-iqf/` and `.../bd_2026-11-13-qri/`
  (`git ls-tree -r --name-only 93701e6 tests/proof-harness/captured/`).

So the actual-app Log/Output/Prompt/Final, zero-spawn, refusal, partial, and
park/interrupted/healed frames are an ABSENCE recorded to source, per this
bead's own rule (real-app frames required; historical failed-lookbook records
not rewritten; delete no historical evidence). Registering an `inspection` case
in `tests/proof-harness/cases.json` is the follow-up to turn this absence into
captured truth; the behavior it would photograph is already pinned by the two
ALL-PASS suites above.

Full host Markdown is likewise NOT claimed: the safe-subset disclosure path is
what the NodePanel suite pins ("no second assembler", unknown-not-zero).
