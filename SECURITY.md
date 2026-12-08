# Security policy

## Reporting a vulnerability

Please report security problems privately, not in a public issue. Use GitHub's
private vulnerability reporting:
[Report a vulnerability](https://github.com/jacobhausler/hermes-workflows/security/advisories/new).
GitHub routes it privately to the maintainers.

Include the plugin version (`plugin.yaml` `version`), your Hermes version
(`hermes --version`), and the steps that show the problem.

## Supported versions

Only the latest release gets security fixes: the newest `vX.Y.Z` tag on
[Releases](https://github.com/jacobhausler/hermes-workflows/releases). Older tags are
not patched retroactively; update to the latest release.

## What to expect

You get an acknowledgement within 7 days. Within 30 days you get a fix or a
written assessment of the report. Fixes ship as a new patch release and are
credited to the reporter unless you ask otherwise.
## Reporting gates (hermes-workflows)

When reporting, also give the commit SHA you installed from, if not a tagged
release, and your OS; a minimal reproduction — the exact `wf` / graph invocation
that triggers the problem — is what unblocks the fix fastest. The initial
response to a private report is human and arrives within 3 business days; if
the report is confirmed, the maintainers aim to publish a patch release and a
security advisory within 30 days; each tag's CHANGELOG.md documents its cut.
The issue chooser (.github/ISSUE_TEMPLATE/config.yml) links security reports to
this document; public issues carry no security section.
## Child approval gates

Single-query (`-q`/`-Q`) children run under the host's core approval policy. A
deployment may refuse inline interpreter payloads (`python -c`, heredocs) and
`execute_code` in that mode because the payload cannot be scanned before
execution. That refusal is core's, configured by the operator via
`approvals.single_query_mode`; the plugin never instructs a child to
repackage a refused payload into a file to sidestep it.
