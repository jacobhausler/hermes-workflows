# tray-accept — explicit browser proof (RC11 r5, REVISIONS item 14)

`r5-tray-accept14.mjs` is the acceptance witness the r5 tray-dock fix rests
on. It drives the capture fixture (`proof/capture/`) in real Chrome over CDP
and asserts, per scene, the item-14 laws: FLUSH (expanded tray border box ==
composer surface box), CONTAIN (pills/actions inside the column and viewport),
44px pill button and node targets, a 13px text floor inside the tray, YIELD at
640 (name ellipsises before status/Open), caption TRUTH (count == painted
pills, no 'need you' on a running term, no dangling dashes), and O-3 chain-chip
truth — across three widths plus same-page reflow legs in both directions,
plus a keyboard (Enter/Esc) leg and three fixture-server legs (encoded
escape and raw dot-dot refused, root resource served). Green: 71/71 checks.

Run it explicitly (there is no auto-discovery and no skip-to-green):

```sh
node proof/tray-accept/r5-tray-accept14.mjs --out /tmp/witness.json
CHROME=/path/to/chrome node proof/tray-accept/r5-tray-accept14.mjs
```

`CHROME` defaults to the estate tool-cache Chrome pinned in
`proof/capture/SHOOT.md`. The run uses an ephemeral CDP port, an ephemeral
fixture-server port on 127.0.0.1, and a fresh `mkdtemp` profile; on exit —
pass, fail, or throw — it disposes exactly its own child Chrome, its own
server socket, and its own profile.

Why it lives here, not in `tests/`: `scripts/suite.py` discovers every
`tests/test_*.mjs` and the Forge CI image (`.forgejo/image/Dockerfile`) ships
python + node with NO browser, so discovery here could only produce a red on
a missing binary or a skip-lie green. `scripts/pack.py` ships the same glob
into the release ZIP, and this witness imports `proof/capture/tray-geom.mjs`,
which the ZIP does not carry — the pack-boundary pin
`tests/test_package_source_only_756.py` was red for exactly that shape at
`0d2b0a27`. Out of the glob, CI never claims this proof: it counts only when
someone runs it on a browser-pinned seat and banks the evidence. It is kept
outside `proof/capture/` because that tree is byte-frozen against the verified
driver hash.

Provenance (r5-tray-accept publish lane): the relocated file measures green
71/71 at the moving head, and the identical file is RED 41/71 (30 fails, the
same five categories) at product/fixture pin `855ad55e` — the pre-dock
bytes — in the control run recorded by the lane receipt `PORTABLE.md`.
