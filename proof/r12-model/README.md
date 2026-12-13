# R12 O-3 lane evidence

`source-bound.mjs` accepts an explicit checkout root and output path. It checks the live fixture projection for `demo-model/tune`, then checks every agent definition, node record, and fan item in `demo-hold`; it does not infer model identity from pixels or depend on a captured manifest.

`test_api_summary.py` exercises the dashboard list projection with the real `attempt_route` selector and a skey-bounded child-metrics seam. `test-pane-row.mjs` mounts the shipped plugin source against SDK/React stubs and checks visible served, configured-only, and unknown outcomes.

`capture-frames.mjs` is a lane-owned CDP driver for the two declared fixture inputs and 1440×1000 dark scenes. The fixture itself projects its summary; the driver does not mutate the fixture backend. It records DOM geometry and PNG hashes for frames 04 and 21 without changing or invoking the shared capture driver. The result remains synthetic fixture evidence, not Electron or installed-host proof.

Run only after committing the lane changes. Supply absolute paths explicitly; the output directory must be empty, and the temporary directory must already exist:

`node proof/r12-model/capture-frames.mjs --repo-root ABSOLUTE_CHECKOUT --out-root EMPTY_OUTPUT_DIR --chrome ABSOLUTE_CHROME_BINARY --python ABSOLUTE_PYTHON3 --tmpdir PRIVATE_TEMP_DIR`

The source-only probe has the same explicit checkout and output contract:

`node proof/r12-model/source-bound.mjs --repo-root ABSOLUTE_CHECKOUT --out ABSOLUTE_OUTPUT_FILE`
