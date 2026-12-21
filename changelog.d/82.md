bump: patch

Release folds now write and read back the chosen version heading before consuming changelog fragments. A cut works without an Unreleased section and can retry interrupted fragment cleanup without duplicating entries.
