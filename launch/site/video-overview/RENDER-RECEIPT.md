# launch-video-overview render + inspection receipt

Bead: bd_2026-11-13-s20-launch-video-overview (kind:proof, P1).
Branch: ship20/closecrew5/s20-launch-video-overview, base candidate 93701e6,
carrying the closed-launch-remotion comp (cherry-pick of 430803e).
Rendered on the estate seat container 2026-11-29, executed from
`launch/remotion-source/` at this branch's tree.

## Toolchain (pinned)

- Remotion 4.0.538 (`remotion` + `@remotion/cli` + `@remotion/renderer` 4.0.538;
  `remotion versions` exit 0, "All packages have the correct version"),
  React/React-DOM 19.3.1, node v26.12.1, browser `remotion-headless-shell`
  (estate workspace `~/.hermes/remotion`, install-receipt status ok).
- ffprobe/ffmpeg n9.0.1.
- Media inputs sha256-verified against `fixtures-manifest.json` before render:
  `public/plate-endcard.png` 9660ef54…c79e5, `public/plate-terminal.png`
  2d0b2d74…c8c06d — both match (pins are the contract; media change ⇒ re-render).

## Commands and results (exact argv)

```sh
node_modules/.bin/remotion compositions overview/index.jsx
#   -> OverviewCut  30 fps  1440x810  1350 frames (45.00 sec)   exit 0
node_modules/.bin/remotion render overview/index.jsx OverviewCut out/overview-full.mp4
#   -> Rendered 1350/1350, Encoded 1350/1350, 551.1 kB          exit 0
node_modules/.bin/remotion render overview/index.jsx OverviewCut out/overview-repro.mp4
#   -> full re-render, independent invocation                    exit 0
```

**Reproducibility: byte-exact.** Both renders sha256
`ba576f29e2e462a709714ace14676e213e02142fd49893409ed615caa6b1ad7f`.

## ffprobe (see ffprobe.json)

- duration 45.000000 s, 1350 frames @ 30 fps, h264, 1440×810,
  size 551,078 B, bitrate 97,969 bps.
- Audio: **no audio stream** — silent cut by design at this stage; the
  voiceover text is the transcript (`transcript.txt`), VO audio is an open
  question for the final cut.

## Decoded keyframes reviewed

All five overview beats decoded from the finished MP4 (mid-beat frames) and
visually reviewed: `keyframes/OV-01-kf120.png` (S01 terminal),
`OV-02-kf390` (S02 gate UI), `OV-03-kf660` (S03 fanstrip UI),
`OV-04-kf900` (S04 census UI), `OV-05-kf1185` (S10 endcard + L12 box).
Every beat draws its scene id, class chip and the
`PLACEHOLDER — FIXTURE/MOCK, NOT FINAL CAPTURE` watermark; captions render
byte-identical to `shared/captions.json`.

## License and privacy check

- Every asset is self-generated in-lane (plate grounds + caption draw); no
  third-party media, no music. Rendered text uses the headless-shell bundled
  Linux font stack (DejaVu family, FOSS); re-check font license on the native
  capture host at final render.
- Privacy scan across all five decoded keyframes: no hostnames, no LAN IPs,
  no personal paths beyond the public repo URL on the endcard
  (`github.com/jacobhausler/hermes-workflows` — the intended call-to-action),
  no secrets/tokens/IDs.

## Scope note — what this is and is not

This is the full overview cut rendered from the **closed launch-remotion comp
with its pinned placeholder grounds**. It is NOT the publication master: the
slice input names "exact footage/stills" (launch-images, itself downstream of
launch-capture on native hardware). When capture replaces the grounds the
caption/scene contract does not move, and closing this bead is a replay of the
three commands above plus this same ffprobe + keyframe + privacy battery on the
replaced media, hashes updated in `SHA256SUMS`.
