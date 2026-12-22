# Optional Hermes core patches (Hermes Agent v1.0.4 baseline)

These are the two optional core patches referenced by the Workflows patched-core
guide. They are maintained in this repository so an operator does not need an
out-of-band file. Both apply to Hermes Agent v1.0.4 source commit
`3158e0779add50282a6fa69e16e4eb2a26a9a623`; they are additive and optional.

| File | Adds | Base | SHA-256 |
|---|---|---|---|
| `p07-gateway-create-policy-v1.0.4.patch` | Per-node explicit `model`/`provider` routing and the tools-free `mode: "single_call"` zero-tool selection through the titled-create path | v1.0.4 `3158e077` | `db8cbe5f29826c1a745465c5590d91b9690632b6491d68b88088021c21d650b3` |
| `p01-core-turn-report-v1.0.4.patch` | Typed `turn_exit_reason` in the quiet one-shot turn report | v1.0.4 `3158e077` | `245899754bf946b6cd8ad7a56e63ecd5288393ff53299a8e2561a2a33004b975` |

From the root of a Hermes Agent v1.0.4 source checkout:

```sh
sha256sum /path/to/hermes-workflows/patches/p07-gateway-create-policy-v1.0.4.patch
sha256sum /path/to/hermes-workflows/patches/p01-core-turn-report-v1.0.4.patch

git apply --check /path/to/hermes-workflows/patches/p07-gateway-create-policy-v1.0.4.patch
git apply --check /path/to/hermes-workflows/patches/p01-core-turn-report-v1.0.4.patch

git apply /path/to/hermes-workflows/patches/p07-gateway-create-policy-v1.0.4.patch
git apply /path/to/hermes-workflows/patches/p01-core-turn-report-v1.0.4.patch
```

Apply either or both. To undo one patch, use the same path with
`git apply --reverse`. The Workflows plugin never applies these patches itself;
stock Hermes Agent works without them (use profile routing instead of per-node
pins, use an ordinary agent node instead of `mode: "single_call"` on unpatched
stock, and accept `error_class: unknown` for a turn-cap death). The p07
create-policy patch is what restores `mode: "single_call"` on its target,
Hermes Agent 1.0.4.
