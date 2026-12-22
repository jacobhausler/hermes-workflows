bump: patch

The shipped guides fit the 2,000-character line cap of Hermes's `read_file` (est-fguif): 19 lines over the cap in `references/grammar.md`, `references/operations.md` and `references/death-table.md` are wrapped at sentence ends with the words unchanged, the death-table row's detail moves below the table, and `tests/test_skill_docs.py` now fails on any guide line over 2,000 characters.
