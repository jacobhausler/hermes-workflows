bump: patch

Forgejo CI lanes now report their realized resources. Every shard lane runs its suite under `.forgejo/scripts/lane-time.py`, which prints `lane-resources: user_s= sys_s= cpu_s= wall_s= max_rss_mb=` into the task log and writes the same line into the shard ledger (`lane-resources.txt`). This is the measurement the fan-out sizing (est-mwm7b.6) needed: the suite is serial-subprocess spawning, and until the lanes reported actual CPU and peak RSS the per-job reservation on the estate runner was an unmeasured guess.
