# launch-site assembly + browser test receipt (bd_2026-11-13-s20-launch-site)

Bead: `bd_2026-11-13-s20-launch-site` (kind:proof, P1).
Branch: `ship20/closecrew5/s20-launch-site`, base candidate `93701e6`.
Assembled 2026-11-30 on the estate seat container.

## What was assembled

`launch/site/index.html` — the single demo page: hero + three-step first screen
(pinned wording `1. write the goal / 2. workflows start / 3. workflows status <run_id>`),
both sealed cuts with posters, fallback transcripts, 11 scene stills, the verbatim
compat (L12) endcard copy, and the publication-status section. Assets are
byte-copies of the shipped renders:

- `video-overview/` — from `ship20/closecrew5/s20-launch-video-overview` @ 3fddead
  (`sha256sum -c SHA256SUMS` → 9/9 OK)
- `video-walk/` — from `ship20/closecrew5/s20-launch-video-walk` @ 16535ed
  (`sha256sum -c SHA256SUMS` → 10/10 OK)

Fixture honesty per the remotion README law: both cuts carry
`fixture cut — final capture pends launch-capture` chips; the endcard pointer is
restricted to the canonical repository path (no demo-host string ships), per
`proof/demo-destination.md` (bd_2026-11-13-s20-launch-destination).

## Browser test (real engine, not a DOM stub)

Engine: estate-pinned `chrome-headless-shell` (Chromium 157.0.8080.0-remotion-v3,
`~/.hermes/remotion/node_modules/.remotion/…`), driven over raw CDP by the
stdlib test `tests/test_ship20_launch_site.py`; the site served by
`http.server` on 127.0.0.1.

Exact argv:

```sh
python3 tests/test_ship20_launch_site.py
```

Result 2026-11-30 (rc=0, 17 PASS / 0 FAIL):

```
PASS site/index.html exists
PASS all local refs resolve refs=15 missing=[]
PASS SHA256SUMS verify video-overview bad=[]
PASS SHA256SUMS verify video-walk bad=[]
PASS video-overview sealed duration 45.000000
PASS video-overview sealed frame count 1350
PASS video-walk sealed duration 135.000000
PASS video-walk sealed frame count 4050
PASS external links inside frozen allow-list (hosted demo HOLD) offenders=[]
PASS both cuts carry fixture labeling chips=2
PASS final-capture pend disclosed
PASS 11 scene stills referenced imgs=11
PASS browser: 2 videos report sealed durations {"nVideos": 2, "durations": [45, 135]}
PASS browser: all 11 stills decode loaded=11/11
PASS browser: title rendered Hermes Workflows 2.0 — launch demo
PASS browser: zero console errors []
PASS browser: zero failed requests []
RESULT GREEN fails=0
```

Server-side log during the run: 13 asset GETs + 2 mp4 GETs, all HTTP 200, zero 404s
(index, 11 keyframes, 2 mp4s). `loadedmetadata` fired for both cuts with
`duration` exactly 45 s and 135 s — the H.264 build of the headless shell decodes
the shipped renders.

## Honest boundaries

- Cuts are fixture-labeled; final native footage pends `s20-launch-images` /
  `launch-capture` — the site labels this in-chip, it is not hidden.
- Hosted publication stays HOLD: the destination table names no static host yet;
  `s20-publish-demo` adds the host row before this page ships online.
- The browser leg prints `SKIP browser` (green) only where no headless shell is
  installed; on this machine it ran live.
