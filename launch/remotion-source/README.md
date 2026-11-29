# 2.0 launch Remotion source (bd_2026-11-13-s20-launch-remotion)

Two independently renderable compositions — the concise overview cut and the
full gate/inspect/recover operator walkthrough — built as labeled
fixture/mock placeholders until `launch-capture` lands real footage. No
invented UI frames: every placeholder frame paints the scene id, the class
chip (`offline capture` / `specimen (future native)` /
`offline re-run, not publication`) and a `PLACEHOLDER — FIXTURE/MOCK, NOT
FINAL CAPTURE` watermark, so a specimen can never be mistaken for shipped
behavior at any pipeline stage.

| Path | Owns |
|---|---|
| `overview/index.jsx` | `OverviewCut` composition (1350 f @ 30 fps = 45 s, 1440×810) |
| `walkthrough/index.jsx` | `WalkthroughCut` composition (4050 f = 2:15, same stage) |
| `shared/Shot.jsx` | placeholder plate renderer (terminal / ui / endcard beats) |
| `shared/captions.json` | the shot tables — byte-mirrored from `launch/video-scripts/{overview,walkthrough}.md`; scene ids/kinds are the sealed registry's, never re-numbered |
| `fixtures-manifest.json` + `public/*.png` | immutable media inputs, sha256-pinned; changing a plate is a media change and re-qualifies every render |

## Pinned workspace toolchain

Remotion **4.0.538** (`@remotion/cli` 4.0.538, `@remotion/renderer`
4.0.538), React/React-DOM **19.3.1** — the estate workspace
(`remotion` skill: one npm workspace per machine; on container seats that is
`~/.hermes/remotion`, browser `remotion-headless-shell`). Do not `npm
install` a divergent tree here; reuse the workspace modules:

```sh
cd launch/remotion-source
ln -sfn "$HOME/.hermes/remotion/node_modules" node_modules   # pinned toolchain
node_modules/.bin/remotion versions                          # toolchain alive
```

## Render (self-contained commands)

```sh
cd launch/remotion-source
node_modules/.bin/remotion compositions overview/index.jsx      # -> OverviewCut
node_modules/.bin/remotion compositions walkthrough/index.jsx   # -> WalkthroughCut
node_modules/.bin/remotion still  overview/index.jsx    OverviewCut    out/ov-01.png --frame=120
node_modules/.bin/remotion still  overview/index.jsx    OverviewCut    out/ov-05.png --frame=1200
node_modules/.bin/remotion still  walkthrough/index.jsx WalkthroughCut out/wt-03.png --frame=800
node_modules/.bin/remotion still  walkthrough/index.jsx WalkthroughCut out/wt-10.png --frame=3800
node_modules/.bin/remotion render overview/index.jsx OverviewCut out/overview-tail.mp4 --frames=1020-1139
```

`out/` is git-ignored. Final cuts are produced when the capture replaces the
placeholder grounds (same scene ids, same caption bytes — the caption table
is the contract between `launch/video-scripts` and this directory).

## Proven renders at this commit

Short frame renders executed 2026-11-29 on the seat holding this checkout
(node v26, `remotion-headless-shell` from the estate workspace): five stills
(OV-01, OV-05, WT-03, WT-05, WT-10 beats) and one 4 s tail clip of the
overview; artifacts and sha256 digests are named in the bead's close
comment. Exit codes were 0 for every command above.
