# 2.0 launch site (bd_2026-11-13-s20-launch-site)

The assembled demo page: both sealed cuts, 11 scene stills, transcripts, and the
compat endcard copy — public-ready and reviewable in-tree. Hosted publication is
HOLD until the destination table names a static host (`s20-publish-demo`); no
demo-host string ships here.

## Serve + view locally

```sh
cd launch/site
python3 -m http.server 8088
# open http://127.0.0.1:8088/index.html
```

No build step, no external assets: the page is one HTML file plus the vendored
renders. The two mp4s and every still byte-verify against the `SHA256SUMS`
shipped beside each cut (copies of the renders produced by
`launch/remotion-source` — see each cut's `RENDER-RECEIPT.md`).

## Verify

```sh
python3 tests/test_ship20_launch_site.py   # structural + live browser leg
```

The browser leg serves the site, drives the estate `chrome-headless-shell` over
CDP, and asserts: both videos emit `loadedmetadata` at 45 s / 135 s, all 11
stills decode, zero console errors, zero failed requests. `SITE-RECEIPT.md`
carries the measured run.

| Path | Owns |
|---|---|
| `index.html` | The demo page (hero, cuts, stills, compat box, HOLD notice) |
| `video-overview/`, `video-walk/` | Vendored sealed renders + receipts + transcripts |
| `SITE-RECEIPT.md` | Assembly + browser-test evidence at this branch |

Changing a cut is a media change: re-render from `launch/remotion-source`,
replace the directory, re-verify `SHA256SUMS`, re-run the test.
