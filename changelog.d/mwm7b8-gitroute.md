bump: patch

- ci(forge): the fan-out plan now asks git, not the pulls API. This build's
  job tokens 404 on /pulls (and the lane's first workflow text had also
  dropped /api/v1 from the probe base), so the docs-only verdict reads the
  event payload's base sha and diffs it against the checkout, and the
  superseded verdict reads `git ls-remote refs/pull/<n>/head`. The REST
  probes remain as fail-open fallbacks: whatever cannot be proved simply
  pays the fan-out, like before this existed. (est-mwm7b.8)
