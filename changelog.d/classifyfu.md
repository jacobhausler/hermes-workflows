bump: patch

fix(wf): the resume-policy refusal is a typed death, and disconnect typing reads only the trailing death block

A child that dies on the core's resume-policy refusal (`Error: Resume retains gateway session
policy; creation overrides are unsupported on resume`, rc=2) now fails typed `route_inexpressible`
instead of `unknown`: the session already froze its route, so the authored pin cannot ride this
argv — the same fact the #483 create-face door names — and the class sits outside every retry
ladder, so the death costs ONE attempt instead of the cap (est-sy342.101). Whenever the resume-face
strip drops a node's creation pair, the spawn record carries
`resume_strip {evidence, title, dropped}` (`row-exists` for a proven re-entry, `probe-unavailable`
for the fail-closed face) and the same dict folds into that attempt's `attempts_log` entry, so the
reason a node lost its pin is readable on the node and not only in events.jsonl (est-sy342.101).
Upgrade edge, by design: a run whose ledger was written before this release has no `attempt` on
its spawn rows, so a re-dispatch under an unreadable state.db takes the OPEN face and the pair
rides into that now-typed refusal — one attempt, a legible death naming the frozen route — instead
of the fail-closed drop.
