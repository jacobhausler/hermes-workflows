bump: patch
Skip duplicate CI runs for an unchanged pull-request head: ci.yml names its
pull_request types explicitly and pr-compliance skips title-only edited events
(no body or base-ref change), while ready_for_review and new heads still run.
