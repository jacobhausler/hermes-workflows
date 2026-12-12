# tray-accept — explicit browser proof (RC11 r5, REVISIONS item 14)

`r5-tray-accept14.mjs` is the acceptance witness the r5 tray-dock fix rests
on. It drives the capture fixture (`proof/capture/`) in real Chrome over CDP
and asserts, per scene, the item-14 laws: FLUSH (expanded tray border box ==
composer surface box), CONTAIN (pills, chips and Open inside the column and
viewport), HANDOFF (exactly one Open per expanded row, no inline gate-answer
controls), 44px pill button and node targets, a 13px text floor inside the tray, YIELD at
640 (name ellipsises before status/Open), caption TRUTH (the count names the
active-pill scope, categories sum exactly, and the four expanded rows do not
misread as three pills), no 'need you' on a running term, no dangling dashes,
and O-3 chain-chip truth — across three widths plus same-page reflow legs in
both directions. Its fresh 1440→640 access leg asserts the finished `demo-steer`
Open is visible when the short fixture list fits, or uses real CDP wheel input
when it is clipped; native Tab traversal still checks the visible focus outline.
Enter/Esc and fixture-server
escape/root legs remain covered. The joined-tree rerun with the focused HANDOFF
assertion passes 74/74 checks.

Before browser scenes start, the witness runs the shared `proof/capture/fresh-demo-steer.mjs`
generator/verifier, then serves the verified payload at the same no-store route used by
`shoot-frames.mjs`. It records the proof, event-log, payload paths and hashes in its
JSON evidence. This keeps the finished row engine-generated in the 720/640 scenes and
never falls back to `mock/payloads.mjs` for `demo-steer`.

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

Historical r5 provenance (before this scope/reachability extension): the
relocated witness measured 71/71 at its moving head, and the identical original
file is RED 41/71 (30 fails, the same five categories) at product/fixture pin
`855ad55e` — the pre-dock bytes — in the control run recorded by the lane
receipt `PORTABLE.md`. The upstream 68/68 receipt predates the focused HANDOFF
assertion; the joined-tree receipt has the updated count. Do not compare them as
if they ran identical assertions.
