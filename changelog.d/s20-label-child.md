bump: minor
feat(runner): s20-label-child — a display-only `display_title` label for agent nodes, carried to the child's fresh session row.

A node may now declare `display_title: "<human sentence>"`. The door admits
the key (agent nodes only) and refuses non-string, blank, or >100-char values
pre-spawn, so a label that would die at the gateway's title seam fails at the
door naming the node. At spawn the runner appends `--display-title <label>` to
the child argv only on the `--continue <skey>#a<attempt> --create-if-missing`
shape, verbatim after `--create-if-missing`, with no runner-side formatting:
the gateway owns the one label/time/fallback display law and sanitizes at its
own seam.

Display-only by construction. The label is creation metadata stamped once on
the FRESH session row beside the immutable machine title; a re-entry attempt
resolves the existing session and the label never re-stamps or mutates. The
machine session key stays the join for search, KPIs, spend accounting and Stop
attribution, and a node without the key (or a runner without this slice, or an
older gateway that never advertised the field) spawns byte-identical argv — no
shim renames storage.

The pair is gated on MEASURED CLI capability, never a version guess: before a
labelled spawn the runner probes `chat --help` on the configured child CLI
(argparse prints the flag table and exits before any connection or gateway
touch) and checks the exact `--display-title` token. One probe per runner,
cached. A clean help without the flag is a real pre-feature negative: the pair
is omitted, the argv is byte-identical to the pre-label shape, and a
`dispatch.warn kind=display_title_unsupported` names the spawn — an old core is
never handed an unknown flag. Any other probe outcome (non-zero help, timeout,
unreadable bin) is undecidable: the node fails typed `spawn` naming the probe
instead of guessing.
