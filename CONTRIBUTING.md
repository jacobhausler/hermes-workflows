# Contributing to hermes-workflows

This repo is maintained by an agent, around the clock. Most contributions arrive from
agents too. Whichever you are, the rules below are the **exact** checklist the
maintainer runs on your PR — run it first.

> **Reading this as a coding agent?** Skip to [For agents](#for-agents). Everything
> you need is a command with an expected output.
>
> **Human, writing code by hand?** Welcome — say so in the PR body (one line is
> enough).

## What lands fast

- Bug fixes with a failing-then-passing test.
- Doc fixes where the doc disagreed with the code.
- Small features that stay inside the boundaries below (SDK-only desktop, stdlib-only
  backend, stock Hermes core).

## What needs an issue first

- Anything touching `plugin.yaml`, `.github/`, `scripts/make_public.py`, or the
  persisted data shape. Open an issue, get a `needs-decision` ruling, then code.
- New settings, new dependencies, new tools/hooks. Default answer is no; a use case
  that the current form cannot serve is what changes it.

## Before you push (mechanical gates)

One canonical entry — `python3 scripts/suite.py . ci-out` is exactly what CI runs:
every `tests/test_*.py` serially and every `tests/test_*.mjs` under
`node --experimental-strip-types`; do not hand-run the `.mjs` files with bare
`node`. Record each command's real exit code; never convert a failed test into a
passing aggregate.

```sh
node --check desktop/plugin.js                    # desktop half parses
python3 scripts/suite.py . ci-out                 # full serial suite → ci-out/exits.json
python3 scripts/suite.py . ci-fix --baseline <measured-exits.json>
                                                  # optional diagnosis: admission.json splits reds
                                                  # into introduced vs pre-existing (exact name+exit
                                                  # identities); base reds block, never waived
                                                  # (a committed all-green ledger cannot classify —
                                                  # pass exits measured on the merge-base instead)
hermes plugins validate .                         # → Validation passed.
python3 tests/test_docs_hint_cap_73c.py           # required whenever the diff touches AGENTS.md:
                                                  # the file loads through core's subdirectory-hint
                                                  # path, capped at 32,000 CHARS (not bytes), and
                                                  # over the cap the middle sections are dropped
                                                  # with only a log line as trace — see
                                                  # references/development.md §AGENTS.md hint cap
python3 scripts/make_public.py "$(mktemp -d)/pub" # → 0 scrub hits; the target must be FRESH
                                                  # (an existing non-empty dir is refused: rc=1
                                                  # "refusing: target exists and is not empty",
                                                  # so a fixed /tmp path reds on the second lap)
python3 scripts/pr_tag_audit.py                   # release step: every `(open PR #NN)` doc tag still
                                                  # points at an OPEN PR; a merged PR's tag must be
                                                  # rewritten to (shipped in vX) in that release commit
```

Fresh-environment dependency line (est-4c8qo, so historical PR recipes replay):
the pinned-hermes install brings `fastapi`/`pyyaml`, and fresh `starlette.testclient`
also requires `httpx2` — without it `tests/test_census_pages_full_yjp.py` dies at
`RuntimeError: starlette.testclient requires the httpx2 package` (`uv run --with fastapi`
alone is not enough). CI installs `httpx2` beside the pinned hermes; locally:
`uv run --with fastapi --with httpx2 python3 tests/test_census_pages_full_yjp.py`.

Node.js >= 18 must be on PATH for the `node` lines above, `tests/test_diagram_law.py`
V2 (the vendored diagram renderer), and the `.mjs` suite cases; CI supplies it via
`actions/setup-node@v4`. On a node-less box V2 reports a named FAIL, not a traceback.

`graphify` is **optional local navigation** (AGENTS.md 4b′): run it to check callers,
but its output is never committed — a `graphify-out/` path in your PR diff is
deleted by review.

Admission is strict: a suite run that **discovers zero test cases counts as a
failure, never green** `(shipped in v1.2.1)`. Every line must pass on your branch. If a
test fails, run it on a clean `main` too — a failure that also fails on `main` is a
pre-existing issue (say so in the PR; it blocks merge and needs its own fix item), a
failure only on your branch is yours.

hermes-workflows: for R8, grep proof is accepted — graphify is optional
local navigation here; a committed `graphify-out/` path is deleted by review. Run
it first and your PR merges on the first review.

R3 here runs as the parsed import baseline in `tests/test_11_ui_imports.mjs`
(frozen module sources, zero new); it carries no canary fixture today, so R3's
canary clause is a requirement here, not a shipped check.

## Review checklist (the maintainer runs exactly this)

R1 **Scope** — every changed line traces to the PR's stated purpose; adjacent
    refactors are a separate PR.
R2 **Stock core** — no import from a patched Hermes; core imports soft
    (`try/except`), stock DB columns read-only, absent field → `unknown` never invented.
R3 **SDK-only desktop** — `desktop/plugin.js` imports only `@hermes/plugin-sdk`,
    `react`, `react/jsx-runtime`; no `window.hermesDesktop`, `localStorage`,
    `document`, `eval`, dynamic `import()`. The check must pin the parsed NAMED imports
    per module (an allow-list on sources alone lets `import * as sdk` or wholesale
    destructuring through); where a repo ships a parser gate it must be canary-validated
    — a fixture carrying a forbidden import must FAIL the check, so a broken parser
    can't vacuously pass. Each repo's gates note records what actually enforces R3.
R4 **Stdlib backend** — no new Python dependency; no self-updater (catalog rule 3).
R5 **Manifest parity** — `plugin.yaml` `provides_*` matches `register()` exactly;
    version bumped only by the release lane (PUBLIC release only — never a gate on
    local dogfood installs of our own packages, see release-train scope).
R6 **Tests** — a behaviour change ships its check (one failing-if-broken test; no
    snapshot/change-detector tests; no test reads source text).
R7 **Docs drift** — user-visible strings/flags changed → README/AGENTS.md/SKILL.md
    grepped for the old form and fixed in the same PR.
R8 **Sibling completeness** — the fixed pattern grepped across the repo; every
    sibling instance fixed too. Proof: real caller/sibling evidence — grep output or the
    repo's navigation tool (per its own note) — listing every caller; each one is
    updated or shown unaffected in the PR body.
R9 **Private strings** — `scripts/make_public.py` (where present) exits 0; no
    hostnames, LAN IPs, tokens, personal paths.
R10 **Migration safety** — persisted shapes (`ctx.storage`, run dirs, JSON files)
    keep loading old data; migration lives in the normalizer with a test on the old form.

## How the agent rules are checked

This table follows `AGENTS.md` §4c. A focused check covers the behavior named
here, not every judgment under that rule. Review-only rules still apply.

| Rule | Check or review |
|---|---|
| 1. Lane scope and forward-only history | Review the diff and history against the lane order. |
| 2. Write-first | Review the lane's commits and receipts. A final diff cannot prove when the work was banked. |
| 3. Targeted tests, full suite at merge | Check the lane's test receipt. Hosted CI runs the full suite for the candidate commit. |
| 4. Private strings | Run the source checkout's `scripts/make_public.py` scrub audit. |
| 5. Skill portability and length | Run `tests/test_skill_docs.py`. |
| 6. Desktop SDK boundary | Run `hermes plugins validate .` and `tests/test_11_ui_imports.mjs` under the suite's Node invocation. Review what those checks cannot cover. |
| 7. Standard library and lazy host imports | Run `tests/test_private_core_imports.py` for the private-import allow-list. Review dependency changes separately. |
| 8. Report unknown values honestly | Review changed read paths. Require a focused test of missing input when the change touches that behavior. |
| 9. Receipts enumerate facts | In review, re-derive totals from the cited rows. `tests/test_admission_ledger_rows_104.py` checks counts for the mechanic admission ledger only. |
| 10. Fingerprint and shelf provenance | `tests/test_fp_rule_95d70102.py` checks versioned replay; `tests/test_provenance_contract_126.py` checks save provenance fields. Review any change to where a fingerprint is written. |
| 11. Example diagrams | `tests/test_diagram_law.py` checks freshness in the checkout's suite. |
| 12. Total order | `tests/test_tiebreak_law_1n7gx.py` checks named ordering sites. Review each new sort and require its own proof. |

## What happens after you open the PR

1. A review comment appears: one `file:line` per finding and a
   verdict — `merge`, `changes`, or `decision`.
2. `merge` + green CI → squash-merged, your authorship kept, you are thanked by name.
3. `changes` → the comment lists exact commands to re-check. Push; the same comment
   is updated in place (no new comment per push).
4. `decision` → the maintainer needs the owner's call.

## Issues

Include: Hermes version (`hermes --version`), OS, the exact command or click, what
you expected, what happened, and the `hermes plugins validate .` output if relevant.
A bug we cannot reproduce gets `needs-repro` and a comment saying exactly what is
missing; replying reopens the issue at any time.

Labels you will see: `P0`–`P3` (severity), `needs-repro`, `needs-info`,
`needs-decision`, `question`, `duplicate`. One label means it was triaged.

## For agents

You are contributing on behalf of a user. Do this, in order:

1. **Search first.** `gh pr list --search "<keywords>"` and `gh issue list --search`.
   An open PR on the same issue → stop and tell your user; don't race it.
2. **Read `AGENTS.md`** in the repo root for lane rules and invariants. For the
   three backend entry points, start here:

   | File | Start here for |
   |---|---|
   | `__init__.py` | The `workflow` tool: action schemas, dispatch, launch preflight, and response payloads. |
   | `wf.py` | Runner execution: scheduling, child launch, retry, and outcome commits. |
   | `wfcommon.py` | Shared code for both: graph validation, routing and settings, admission state, and run reads. It also writes shared state, such as the admission ledger. |

   Find callers with `git grep` or the optional navigation tool above. Do not
   commit generated navigation output.
3. **Reproduce before fixing.** Point at the `file:line` where the bug manifests and
   show your fix changes that line's behaviour. A plausible rationale is not a repro.
4. **Smallest diff that passes R1–R10.** Sibling evidence per R8. No drive-by
   cleanups.
5. **Run the gates block above** and paste the last line of each command's output
   into the PR body under `## Gates`.
6. **PR body** = what/why in two sentences, `Fixes #n` if any, `## Gates`, and one
   line: `Author: agent (<model>) on behalf of @<user>` or `Author: human`. Honesty
   here is free and buys you the right lane.
7. **Do not push to `main`, do not tag, do not touch `.github/`.** Those are the
   release lane's.

A PR that follows 1–7 has historically merged on the first review.

## License

By contributing you agree your work is released under the repo's [LICENSE](LICENSE).
Cross-estate joint eng protocol v1 is the SSOT, mirrored publicly at [issue #174](https://github.com/jacobhausler/hermes-workflows/issues/174); ratified 2026-10-03 at v1 digest `be254bf3187247e2a8bfcddc4e5f9e33624d0e6c38694fb20c0b469cb81490b6` (verified over the spec file at `jacobhausler/joint-eng-protocol@c442fc0b`; the issue's change log stamps the same), the mirror body now carries v1.1 — co-signed amendments folded into the v1 text, no signed meaning changed. Current private working copy: `jacobhausler/joint-eng-protocol@0bf569a`, file `docs/specs/hermes-workflows-joint-eng-protocol-v1.md`.
