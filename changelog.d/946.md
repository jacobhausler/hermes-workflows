bump: patch
Spawn spacing charges one slot per dispatched item, not two: the dispatch gate's
parked admission now runs the no-reserve arm of the gate point, so it keeps every
door law (create hold, red/amber parks, probe spacing, typed refusals) but books no
titled-create slot and prints no `door.spacing` receipt for a spawn that happens
later, in the dispatched runner, as the one real booking. A parked dispatch no
longer pays up to the interval for a spawn the gate never made, and the pool stamp
no longer advances twice per item.
The spacing legs state their claim in the door's recorded numbers — the reservation
instant in the seats-dir stamp, the `door.spacing`/`door.park` receipts — instead of
the caller's return instants, so harness scheduling can no longer redden a correct
interval; `WORKFLOW_SPAWN_SPACING_S` is pinned off in the two test files whose shape
the ambient value could decide; the sched_29 scheduler-frame anchor stops the file on
a rename instead of reporting it and hanging the lane; and the timing manifest carries
measured weights for the scheduler, viewer-disconnect and resume-override cases.
