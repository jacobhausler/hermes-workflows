bump: minor
* Removed the unused `gc` retention verb (the `wf.py gc` CLI and the `gc` door action with its schema keys, docs and test): the scheduled workflow-reaper owns run retention, and the sanitation audit found zero callers for `gc` in cron, jobs or scripts.
