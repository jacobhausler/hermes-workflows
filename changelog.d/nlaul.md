bump: patch

`AGENTS.md`: says what the `wake` tally in `status` means, and what `amend` does to finished work: editing a done node re-runs it without an acknowledgement, while an amend that would also discard finished work it does not edit is refused until `accept_invalidate`.
