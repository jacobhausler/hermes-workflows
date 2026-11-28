pack provenance is derived from a clean pack surface, not asserted (w2N-05):
`scripts/pack.py build()` now refuses before writing any byte unless
`git status --porcelain` over the declared pack surface (every INCLUDE_FILES
path and INCLUDE_PATTERNS glob, including untracked files the globs would
swallow) is empty — so the `source_commit` stamped into `install.json` is the
commit whose tree was actually packed. Dirt elsewhere cannot change a ZIP
byte and does not gate. `HERMES_WF_PACK_ALLOW_DIRTY=1` (any value but `0`)
waives the gate and the stamp is then ASSERTED, said so in the refusal text
and the header law; byte-identical repeated builds are determinism evidence,
never provenance — two identically dirtied clones build identical, equally
mis-stamped zips, which is why the twice-built inventory claim no longer
counts as a cleanliness record. Pinned by
tests/test_pack_provenance_w2n05.py.
