bump: patch

* Dashboard read model: a diamond graph with running spawn records no longer
  walks its ancestor paths again for every record. The read's node table now
  carries its one shared fingerprint memo (a 388-node frozen run copy: one
  status read dropped from 418,721 to 388 definition hashes and 26.3 s to
  0.53 s; a warm overview re-hashes nothing).
* Runner: the failed-node notice check shares that memo under graph.lock
  (41,704 to 110 hashes, 2.7 s to 0.007 s on the same copy), so a start or
  reload no longer holds amends off while a diamond graph's paths are walked.
* Dashboard: one slow runs census scan no longer parks every worker thread. A
  warm cache answers its last snapshot at once and a cold cache lets at most 8
  readers wait for the scan (the rest answer a warming record), so /api/status
  answers while the runs page polls.
