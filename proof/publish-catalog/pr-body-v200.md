# plugin-catalog: repin `hermes-workflows` v1.4.13 -> v2.0.0

Submitted by the plugin repository owner (rule 5).

Repins to tag `v2.0.0` = commit `5bc96d8dbae391e7be69dd5337253c4b0ff74092`
in https://github.com/jacobhausler/hermes-workflows (candidate lineage: the
tag is 1 commit ahead of candidate 93701e631ca00b84c73d89bec4f900504c2d320b,
which is its ancestor).

| Rule | Evidence |
|---|---|
| 2 — exact pin | `sha:` is the 40-char commit of tag `v2.0.0` (`git ls-remote origin refs/tags/v2.0.0^{}` -> `5bc96d8dbae391e7be69dd5337253c4b0ff74092`); `image`/`screenshots` are raw URLs pinned to the same SHA |
| 3 — no self-updater | unchanged from #160024: no update checks; only outbound HTTP is the config-gated, default-OFF p1 webhook and the core-client liveness ping; zero `fetch(` in `desktop/plugin.js` |
| 6 — capabilities match | unchanged from #160024: `provides_tools: [workflow]`, 13 hooks declared (gated ones default-OFF as disclosed); no middleware; `requires_env: []` |
| 7 — install scanner | `hermes plugins validate .` at the tag -> `Validation passed.`, security scan `safe`, zero `caution` findings |
| 8 — desktop surface | unchanged: SDK surface only |
| 9 — dependencies | unchanged: stdlib-only Python |

Screenshots at the pin: 3/3 HTTP 200, sha256 byte-identical to the tag tree
(dag-review `535e38c2…`, branch-gate `910baddf…`, fanout `30280f5b…`).
Description/disclosure text is the merged #160024 text with `version`
bumped to `2.0.0` and the 5 SHA refs re-pinned; validated with
`scripts/validate_plugin_catalog.py` -> `OK: 1 file(s) valid`.

2.0.0 is the major release: ship-2.0 line (changelog folded at
https://github.com/jacobhausler/hermes-workflows/blob/v2.0.0/CHANGELOG.md).
