# launch-video-walk render + inspection receipt

Bead: bd_2026-11-13-s20-launch-video-walk (kind:proof, P1).
Branch: ship20/closecrew5/s20-launch-video-walk, base candidate 93701e6
(tip-parent exact via b9c42f6, the closed-launch-remotion comp commit).
Rendered on the estate seat container 2026-11-29, executed from
`launch/remotion-source/` at this branch's tree.

**Scope note:** this is the fixture-ground battery for `WalkthroughCut`.
The FINAL operator walkthrough additionally pends
bd_2026-11-13-s20-launch-images / -launch-capture (real native macOS
recordings of gate answer, item select, recovery, Stop); every shot here
carries the `PLACEHOLDER - FIXTURE/MOCK, NOT FINAL CAPTURE` watermark, so
no frame here can pose as shipped behavior.

## Toolchain (pinned)

- Remotion 4.0.538 (`remotion` + `@remotion/cli` 4.0.538 - the estate
  workspace `~/.hermes/remotion`), React/React-DOM 19.3.1, node v26.12.1.
- Browser: `remotion/node_modules/.remotion/chrome-headless-shell/
  linux64/chrome-headless-shell-linux64/chrome-headless-shell`, passed via
  `--browser-executable ... --timeout 120000` (seat load avg ~40 at run
  time; the default 25 s browser-connect window was exceeded by load, not
  by the toolchain - explicit executable + longer launch timeout renders
  clean).
- ffprobe/ffmpeg n9.0.1.
- Media inputs sha256-verified against `fixtures-manifest.json` before
  render: `public/plate-endcard.png`
  `9660ef5469309df2db88bf69a2ac084fa7a93a10a3e631aae1ea03aec7fc79e5`,
  `public/plate-terminal.png`
  `2d0b2d74656696ac2d757f7391fec2af004d3cf3bf2ff6fc47c434786ca8c06d` -
  both match (pins are the contract; media change => re-render).

## Commands and results (exact argv)

```sh
node_modules/.bin/remotion compositions walkthrough/index.jsx \
  --browser-executable <chrome-headless-shell> --timeout 120000
#   -> WalkthroughCut  30 fps  1440x810  4050 frames (135.00 sec)  exit 0
node_modules/.bin/remotion render walkthrough/index.jsx WalkthroughCut out/walkthrough-full.mp4 ...
#   -> Rendered 4050/4050, Encoded 4050/4050   exit 0  (23:30:51Z -> 23:32:49Z, ~118 s)
node_modules/.bin/remotion render walkthrough/index.jsx WalkthroughCut out/walkthrough-repro.mp4 ...
#   -> full re-render, independent invocation  exit 0  (23:32:49Z -> 23:34:29Z, ~100 s)
```

**Reproducibility: byte-exact.** Both renders sha256
`38232aeb2fbbb29df8f07d477dc4acb4df290b7f5678a066d58e538c71b3be5a`.

## ffprobe (see ffprobe.json)

- duration 135.000000 s, 4050 frames @ 30 fps, h264, 1440x810,
  size 1,411,119 B, bitrate 83,621 bps.
- Audio: **no audio stream** (0 audio streams) - silent cut by design at
  this stage; the voiceover text is the transcript (`transcript.txt`);
  VO audio is an open question for the final cut.

## Decoded keyframes reviewed

All ten beats exist on the sealed table; six decoded from the finished MP4
at mid-beat frames and inspected: `WT-01-kf120` (S01 terminal),
`WT-03-kf870` (S02 gate UI), `WT-05-kf1650` (S03 fanstrip UI),
`WT-07-kf2580` (S05 card-states UI), `WT-08-kf3000` (S10 recovery
terminal), `WT-10-kf3795` (S10 endcard + L12 box).
Vision inspection of kf870/kf3000/kf3795 confirmed: scene id header,
per-shot chip (`specimen (future native)` / `offline capture` /
`offline re-run, not publication`) matching `shared/captions.json`,
caption headline and body byte-identical to the table (incl. the L12
compat box verbatim), and the PLACEHOLDER watermark on every shot.
Local integrity across all six: distinct file md5s (6 unique), decoded
gray means 10.5-24.8 with full 0-251 luminance range (no blank frames).

## Sync review

Silent cut: audio/video cross-sync is vacuous at this stage; frame->time
sync is exact by construction - ffprobe duration 135.000000 s =
4050 f / 30 fps sealed in the comp, and each decoded keyframe's beat
content matches the caption table's window
(shot = floor(frame/30) mapped against start/dur for all six samples).
Native audio sync re-qualifies when the capture replaces the grounds.

## License and privacy check

- Every asset is self-generated in-lane (plate grounds + caption draw);
  no third-party media, no music. Rendered text uses the headless-shell
  bundled Linux font stack (DejaVu family, FOSS); re-check font license on
  the native capture host at final render.
- Privacy scan across the inspected keyframes: no hostnames, no LAN IPs,
  no personal paths beyond the public repo URL on the endcard
  (`github.com/jacobhausler/hermes-workflows` - the intended
  call-to-action).

## Verdict

partial-by-design: fixture render battery COMPLETE (reproducible, probed,
decoded, inspected); final cut PENDING launch-images / launch-capture
native footage. Bead stays OPEN; no board closure from this lap.
