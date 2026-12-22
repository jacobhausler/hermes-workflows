bump: patch

* Fix: a rework re-review that was killed together with its runner is started again on resume. Before, the leftover `running` marker held the node forever and the run closed `graph stuck` (est-klztj).
