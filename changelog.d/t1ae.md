docs(sweep): every relative link and #anchor in the tree now resolves at
candidate 93701e6 (bd_2026-11-13-t1ae). The derived diagram table no longer
links unshot pngs: scripts/diagram_readme.py emits an unlinked `render
pending` marker when <name>.png is absent (crew-shape, bead-to-prod.workflow
and council-shape rows carried a live link while their png sha256 column
already said —), and examples/diagrams/README.md was rebuilt through the
generator so the L5 byte-stable derived contract holds. The vendored archify
schemas README linked two upstream files that are not in the vendored subset
(../renderers/lifecycle/README.md and ../references/delivery-contract.md);
both became plain-text pointers and the vendored-text deviation is recorded in
ARCHIFY_VERSION. The remaining 186 links and 12 fragments across all 67 *.md
files verified resolving; tests/test_diagram_law.py (26 contracts) and
tests/test_skill_docs.py green.
