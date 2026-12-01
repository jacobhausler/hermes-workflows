# scripts/vendor/archify — KEEP, adjudicated (v202-campaign W7, lane wp-examples)

A vendored MIT renderer subset: archify 3.0.1, copied verbatim from
https://github.com/tt-a1i/archify skill-release (provenance and the one local
edit are stamped in `ARCHIFY_VERSION`; license in `LICENSE`). Workflow
renderer only — no `bin/`, no `references/`, no lifecycle/sequence/dataflow/
architecture renderers.

**Why it stays.** The PNGs under `examples/diagrams/` and `docs/pr-diagrams/`
are the human faces of derived candidate JSON, and this is the only oven the
repo owns: DIAGRAM LAW v1 promises every diagram is re-derivable and
re-renderable from a fresh clone on any machine with node >= 18. Deleting the
tree would strand every stamped png, break the render+shoot recipe in
`examples/diagrams/README.md`, and gut the V1/V2 contracts in
`tests/test_diagram_law.py` (oven exists; render byte-deterministic). The
keep cost is already quarantined: it ships in no release zip
(`scripts/pack.py` INCLUDE_FILES carries `graph_diagram.py` and
`diagram_readme.py`, never `vendor/`), no stdlib Python ever imports it (it is
node-only, render-time), and every byte is version- and license-stamped.

**Consumer census** (each verified live at this commit):

| Consumer | Uses |
|---|---|
| `scripts/graph_diagram.py` | emits the candidate JSON — the gate artifact; oven-independent (stdlib) |
| `examples/diagrams/README.md` preamble | the render+shoot recipe: `node renderers/workflow/render-workflow.mjs <candidate> <html>`, screenshot, QA receipt |
| `tests/test_diagram_law.py` V1/V2 | oven exists (`render-workflow.mjs`, `assets/template.html`, `ARCHIFY_VERSION`); render of `smoke.candidate.json` twice is byte-identical |
| `scripts/diagram_readme.py` | rebuilds the derived table; gates column derives from `examples/diagrams/qa/*.qa.json`, which stamp the renderer version |
| `.github/workflows/ci.yml` | no separate diagram job: the freshness gate and V1/V2 ride the suite lanes; `setup-node@v4` is the oven runtime |
| `.github/PULL_REQUEST_TEMPLATE.md` + `pr-compliance.yml` C1 | the archify-PNG PR-explainer practice — consumes the tool's OUTPUT, not this tree |
| `docs/showcase.md` | re-render instruction; names upstream `bin/` (finalize) and defers to this tree's recipe for repo-owned pictures |

**Re-shoot loop** (after editing any example graph, diagram law #11):

```sh
python3 scripts/graph_diagram.py --all
node scripts/vendor/archify/renderers/workflow/render-workflow.mjs \
  examples/diagrams/<name>.candidate.json examples/diagrams/<name>.html
# strip viewer chrome, screenshot with any headless chromium, record the QA
# receipt at examples/diagrams/qa/<name>.qa.json, then:
python3 scripts/diagram_readme.py
python3 scripts/graph_diagram.py --check --all
```

It is a docs tool that travels in the repo, not a runtime dependency: the
plugin never imports or spawns it.
