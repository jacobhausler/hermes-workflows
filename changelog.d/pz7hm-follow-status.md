bump: patch

* watchdog: the turn-cancel follow-up reads the turn state from state.db first
  (finished turns settle without a slow gateway read each), writes each settled
  outcome into the persisted report as soon as it is known, marks a moved
  generation stale without dialling, and a tick running under another profile
  leaves the follow-up record to the home it names.
