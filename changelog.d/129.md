bump: patch

* Docs: a stopped run is resumed only by `python3 wf.py run <run_id>`. Five places said that `wait` re-drives it; `wait`, `amend` and `redrive` leave it stopped, finished nodes are kept (est-orcj9.80).
