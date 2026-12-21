bump: patch

* The deferred-hold re-entry re-checks the pass's ONE staleness predicate at its serve point (est-oom0c): a sibling lane that retired inside the pass-head guard -> serve window left an unsettled `pending` read, letting a plain hold park pump-less and exit `held at H` before the now-ready sibling gate armed. The serve condition now falls through to the existing re-pass and re-derives on fresh states; a committed regression leg (`legO-seam`) pins the forced guard -> serve window over the SIB shape.
