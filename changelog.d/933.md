bump: patch

The scheduler serves deferred gate holds at the pass head, ahead of the
gate pick: a quiescent pass that carries a due hold no longer hands the
pass to a machine gate whose pump-less synchronous park starves the hold
past its deadline (the leg-G flake family), and a pass whose terminal
read retired after the ready-sample re-derives instead of parking a hold
over the stale state. Runs that exited `held at G` with an independently
runnable successor pending now launch the successor first and then park.
