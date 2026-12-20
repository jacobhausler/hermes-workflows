bump: patch
* `tests/test_viewer_disconnect_orcj9129.py` pins `WORKFLOW_CHILD_MANAGED=0` locally: `_drive_run_child_shape` counts stub invocations, and the `chat --help` capability probe was a phantom second spawn on a solo run (84 pass / 11 fail before, 95 pass / 0 fail after); `_env` also force-unsets the knob per leg so a developer's shell cannot leak in. No shipped code changed.
