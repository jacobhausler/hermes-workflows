# Desktop overhaul: R0-9 keep/delete ruling

Status: **ruling recorded, code half verified**. Written 2026-12-19 by the
deletion-wave crew under the standing ruling of 2026-12-01 (the reviewed
overhaul ships as the default desktop surface; superseded surfaces are deleted
in the same wave; no coexistence shims). This file is the receipt the W5 lock
("candidate-vs-branch ruling recorded in receipt") required and that had never
been written. Measurements are stamped against
`verified_against: 0aadf1c0b1dccd8e0891fcc65e25cf5732a742d8` (trunk, in the
v2.8.1 line).

## The ruling in one paragraph

The reviewed visual overhaul is the desktop half's default surface. The old
surface tree is deleted with no shim, in the same wave, and every screen class
of the reviewed set is either present in the shipped single-file plugin or
ruled deleted here. What ships is `desktop/plugin.js` alone.

## Reviewed screen set (the thing reconciled against)

The reviewer's reviewed artifact is the UI phase-2 synthesis FINAL RC pack
(FINALPACK, 27 screens) with its companion packs and the provenance spec
(37 surfaces / 17 required states) named in the 2026-12-01 ruling record:

fleet dark / light · gate held → answering → receipt · toast · retry ·
fan-strip 24 · steer-queued · budget-death · stale-runner · skeleton ·
sparse canvas @2560 · tray and in-chat expanded · lifecycle gallery · ladder ·
motion budget · reduced motion · fleet @640 / 720 / 792.

Those design-campaign files are not carried in this repository, so the rows
below are keyed by the screen classes as recorded in the ruling, each one
pinned to the shipped symbol that implements it. Pixel-by-pixel acceptance on
a running app against the FINALPACK frames is a reviewer-side check and is
**not** claimed by this receipt.

## State at trunk — measured

| Ref | `desktop/plugin.js` | Lines | sha256 |
|---|---|---:|---|
| v1.4.13 | pre-overhaul | 3224 | (not quoted) |
| v2.0.1 | pre-overhaul | 3795 | `b64a3dba…` |
| v2.0.2 | pre-overhaul + Timeline/NodePanel tone/vitals/tail tuning (+111/−40) | 3866 | `6209a108…` |
| v2.1.0 | **identical to v2.0.1** (v2.0.2 delta absent) | 3795 | `b64a3dba…` |
| v2.1.1 | overhaul merged (`95fee7d8`), v2.0.2 an ancestor | 4689 | `2f88a20b…` |
| v2.2.0 | identical to v2.1.1 | 4689 | `2f88a20b…` |
| trunk `0aadf1c0` | post RC11 reskin (`d0897eb6`), 131 export lines | 9049 | `a2a26d3d…` |

Deltas measured with `git diff --numstat <a> <b> -- desktop/plugin.js`:
v2.0.1→v2.0.2 `+111 −40`; v2.0.2→v2.1.1 `+1359 −536`; v2.0.2→trunk
`+6419 −1236`; v1.4.13→v2.0.2 `+951 −309`.

`95fee7d8` (merge `feat/desktop-2.1-overhaul`) is an ancestor of v2.1.1,
v2.2.0, v2.6.0, v2.8.1 and trunk. `d0897eb6` (RC11 reskin, complete) is an
ancestor of v2.8.1.

## Keep / delete ruling

### Shipped screen classes — KEEP (reconciled at trunk)

| Reviewed screen class | Shipped symbol at trunk (first line in `desktop/plugin.js`) |
|---|---|
| fleet dark / light | `WF_STATE_TOKENS` L553, `WF_STATE_TOKENS_LIGHT` L661 |
| gate held → answering → receipt | `GateDoor` L3599, `GateActions` L3139, `GateModal` L3563 |
| toast | `HeldToast` L3498 |
| retry | `RETRY_EVENTS` L1436, `retryAvailability` L1437 |
| fan-strip · 24 items | `FanStrip` L1694, `FanGrid` L1786 |
| steer-queued | `STEER_WORD` L7453 |
| budget-death | `budget_exhausted` readout L6841, L6963 |
| stale-runner | `staleLabel` L479 |
| skeleton | `SkeletonRows` L7859 |
| sparse canvas @2560 | `GraphView` L5868 |
| tray and in-chat expanded | `RunTray` L2771, `TrayChain` L2738, `ConversationPane` L7056 |
| lifecycle gallery | shared lifecycle + numeric view model L446; `RUN_STATUS` L45; `statusLabel` L174 |
| ladder | `fanThreshold` L378, L384; `FanStrip` threshold tick L1696, L1721-1734 |
| motion budget | `MotionLedger` L880, `motionBridge` L725 |
| reduced motion | `prefers-reduced-motion` L739, L4193, L4934; `useMotionRelease` L831 |
| fleet @640 / 720 / 792 | `RC11_FIXED_GEOMETRY` L546 |

### Superseded surfaces — DELETE (ruled, verified gone)

| Surface | Ruling | Verification at trunk |
|---|---|---|
| `desktop/src/` tree (separate component modules, incl. `desktop/src/components/runtray.mjs`, 444 lines) | delete, no shim | deleted at `1ff89c3d` ("desktop 2.1 wave 3: the collection reshape, ONE atomic change") and `95fee7d8`; `git ls-files desktop/` returns `desktop/plugin.js` only |
| Pre-overhaul component symbols absent from trunk | delete | `Labeled` (v2.0.2 L64) and the `WINDOW_*` census stubs (v2.0.2 L3363-L3378) have no code at trunk; `BREATHE` (v2.0.2 L2088) is gone as code and survives only in the trunk deletion note at L4096 |
| Coexistence shims / old-surface switch | none permitted | one file; no legacy surface toggle — the only `legacy*` identifiers left (L236, L1927) are payload-shape fallbacks for old run records, not surfaces |

Symbols that survived by name (`Timeline`, `NodePanel`, `RailPanel`,
`TrayPanel`, `ItemCard`, `ItemDetail`, `ItemChips`, `Edges`) were rewritten in
place by `95fee7d8` and `d0897eb6`; they are the overhaul, not the old
surface — the keep verdict is on the shipped render, not the identifier.

## v2.1.x carried the v2.0.2 desktop half

The frozen candidate-vs-branch question: v2.1.0 shipped the v2.0.1 desktop
file (sha256 equal, `+40 −111` reverse of the v2.0.2 delta), so the v2.0.2
tuning was momentarily lost in the 2.1.0 cut. It was settled before v2.1.1:
`git merge-base --is-ancestor v2.0.2 v2.1.1` is true, v2.1.1's plugin.js is
`2f88a20b…` and is byte-identical at v2.2.0. Every release from v2.1.1 on
carries it.

## Re-derive

```sh
git show v2.0.2:desktop/plugin.js | sha256sum
git show v2.1.0:desktop/plugin.js | sha256sum   # equals v2.0.1
git show v2.1.1:desktop/plugin.js | sha256sum   # equals v2.2.0
git diff --numstat v2.0.1 v2.0.2 -- desktop/plugin.js
git merge-base --is-ancestor v2.0.2 v2.1.1
git merge-base --is-ancestor 95fee7d8 v2.8.1
git ls-files desktop/
```

## Not established by this receipt

Live-app side-by-side against the FINALPACK frames (reviewer's eyes); the
design-campaign artifact files themselves; per-pixel claims of any kind.
