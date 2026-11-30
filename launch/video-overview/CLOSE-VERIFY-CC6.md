# Close-verify addendum (closecrew6 re-verification at this branch tip)

Re-verified 2026-11-30 on branch `ship20/closecrew6/s20-launch-video-overview`
(cherry-picks of the closecrew5 pair onto candidate 93701e6; artifact commits
676b8f8 + 2f3b039). Banked `RENDER-RECEIPT.md` stands as the render record; this
file records the independent close evidence gathered now, at this tree:

1. **Hash integrity — 9/9 OK.** `sha256sum -c SHA256SUMS` in this directory:
   overview-full.mp4, ffprobe.json, transcript.txt, RENDER-RECEIPT.md and all
   five keyframes verify against the banked digests (mp4 =
   ba576f29e2e462a709714ace14676e213e02142fd49893409ed615caa6b1ad7f).

2. **Fresh ffprobe on the shipped mp4 matches ffprobe.json exactly:**
   h264, 1440x810, r_frame_rate 30/1, nb_frames 1350, duration 45.000000 s,
   size 551078 B, bit_rate 97969 bps. (No audio stream — silent cut by design
   at this stage; VO text ships as `transcript.txt`.)

3. **Keyframes are genuinely decoded from this mp4 — 5/5 pixel-exact.**
   Frames decoded fresh from `overview-full.mp4` at 0-based indices
   120/390/660/900/1185 via `ffmpeg -i overview-full.mp4 -vf select=eq(n,N)
   -f rawvideo -pix_fmt rgb24` produce md5s identical to the same decode of
   each committed keyframe PNG (OV-01 5fe2a89d…, OV-02 c3edf356…,
   OV-03 61191c46…, OV-04 06930aab…, OV-05 99c93c5c…).

4. **Visual inspection (start and end beats):** OV-01 shows scene id
   `S01 ttfw-three-step`, green `offline capture` chip, caption
   `1. write the goal 2. workflows start 3. workflows status <run_id>` +
   VO line, and the diagonal `PLACEHOLDER — FIXTURE/MOCK, NOT FINAL CAPTURE`
   watermark. OV-05 shows the endcard (`Hermes Workflows 2.0`,
   `github.com/jacobhausler/hermes-workflows`), the L12 compat box verbatim
   against transcript.txt, chip `offline re-run, not publication`, same
   watermark. Privacy scan: no hostnames, no LAN IPs, no personal paths in
   either frame.

Scope stands as the render receipt states: full overview cut on the pinned
fixture grounds, not the publication master; the publication replay swaps
grounds and re-runs this same battery with updated SHA256SUMS.
