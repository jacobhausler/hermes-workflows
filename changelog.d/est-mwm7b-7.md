bump: patch

- ci(forge): Forgejo `haus/hermes-workflows` is trunk (est-mwm7b.7). This merge brings the forge-only CI line (preflight gate, git-routed plan verdict, lane resource meter) onto the GitHub line, so the two mains share one history and GitHub becomes a push mirror of the forge. The gates fan-in again demands the plugin-contract leg on every pass that ran the fan-out (`always()`), even when a lane is red; it still skips that demand on a lanes-skipped pass, where the leg has no result.
