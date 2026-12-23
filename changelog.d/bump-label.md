bump: patch

* Release versions: the `bump:` label of a changelog fragment now decides between patch and minor, so a small feature or a new graph key can ship in a patch release. A fragment without a label is read as before, and a breaking claim is still major whatever the label says.
