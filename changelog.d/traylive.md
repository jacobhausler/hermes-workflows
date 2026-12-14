bump: patch
* The chat composer now shows only the work in play: the pill rail carries running, pending and held runs, and the tray below it keeps the runs that still need a person — held, partial, failed and interrupted. Clean history (done, stopped, cancelled) stays in Workflows. The tray caption reads "1 of 2 runs need you", agreeing with its own plural.
* The sidebar's four status counts (Running, Held, Interrupted, Done) are independent toggles: clicking one hides that group while its count stays visible, and running work sorts first.
* A fan wider than six arms is no longer one mini card with a per-arm status bar: every arm is its own card, expanded inline under its parent with the same status, model and selection behaviour as any other worker card.
* Finished fan workers stay inside the collapsible group they launched from, so the canvas carries authored nodes only, and wires route around the open group instead of through its workers.
* Graph node cards are more compact — smaller insets, status and model on the name line — and a card's activity metrics are bounded to its plate instead of stretching it.
* Timeline labels read in whole seconds ("<1s", "29m 45s") and the axis keeps the true endpoint instead of a neighbouring tick with the same rounded label.
* Model chips keep their provenance word in every compact view — "serving", "served" or "configured"/"cfg" leads the model name, so a configured pin never reads like an observed model.
* Clicking a fan card opens its facts again, like every other node card; the fan count badge and "Group details →" remain the expansion controls.
* At the narrow rail the list no longer paints empty "Held · 0" bands, hiding every status pill says "No categories shown — turn a status pill back on.", and the scope line names the categories that are hidden instead of a bare "3/4 categories".
