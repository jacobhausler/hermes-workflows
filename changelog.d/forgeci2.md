bump: patch

The forge CI lane's own contract test now has the teeth its headers promise.
It skips (rc 0, with a SKIP line) in the publish tree instead of crashing on
the `.forgejo/` directory the export excludes. Every mutation a review listed
reddens a named check: a ledger written to any host path instead of the forge
registry, a pin step that reads both values and compares nothing, a merge loop
narrower than the fetch loop, `gates` or the demand step or the publish step
losing `if: always()`, the green-run ledger drop, and each of the five
once-per-run legs by its own step name. The secrets rule reads every
`.forgejo/workflows/` file and matches `secrets['NAME']` as well as
`secrets.NAME`, so a third workflow can no longer name a site-admin token in
silence. The registry token moved out of the image job's env into the
build-and-push step that spends it, so checking out PR code no longer holds a
packages:write credential it cannot use. The ledger sweep pages the forge's
version list until a page comes back empty — one page is the forge's page
size, not the size of the store — instead of reading the first 50 and calling
that everything. Both workflow headers now claim only that every job THAT RUNS
TESTS asserts the image's baked pin, which is what `gates` does not do.
(est-mwm7b.1, est-mwm7b.3)
