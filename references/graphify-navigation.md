# Navigating the repo with the knowledge graph (optional)

This guide applies to a source checkout. You do not need a knowledge graph
to install, use, or validate workflows.

[`graphify`](https://github.com/Graphify-Labs/graphify) builds a code-navigation
graph locally (`uv tool install graphifyy` → `graphify update .`; query/path/
affected/god-nodes). Exploration aid, not a gate: never
committed, CI never builds it, a `graphify-out/` in your PR diff is deleted by
review. Source and tests are the spec. (`scripts/graph_diagram.py` +
`diagram_readme.py` are unrelated — they draw the `examples/README.md` diagrams.)
