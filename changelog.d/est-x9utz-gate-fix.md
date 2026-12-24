bump: patch

Fix the pr-compliance `edited` skip gate so a failed diagram-check cannot turn
green on a title-only edit: a skip now requires an earlier run on the same head
sha whose status is `success` AND whose decision step actually ran and passed
(not skipped or failed). API errors while checking fail closed to re-deciding.
