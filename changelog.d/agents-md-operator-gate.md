docs(agents): operator gate wording and three AGENTS.md corrections

bump: patch

AGENTS.md now says "An operator gate holds until `release`" (the last front-door
use of the old gate word; its allow-row in `tests/test_operator_vocabulary.py` is
retired), lists `after_partial` among the graph-level `defaults`, says the run
metrics ride the `status`/`wait` metrics block when the run has metrics (with
`api_calls` absent, never zero, when a child fold lacks the evidence), and
describes `steer` as it ships since #862: delivered to a verified live child
through `session.steer`, queued for the inbox otherwise.
