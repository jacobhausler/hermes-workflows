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

Death captures classify the gateway disconnect sentences off the TRAILING DEATH BLOCK only: the
last `Error:` line onward, or the last line when the capture printed no `Error:` line at all
(est-sy342.111 N1). A reply that merely quotes the core sentence no longer stamps a terminal class
on an unrelated crash underneath it. And a death line printed AFTER a machine marker outranks that
marker (est-sy342.111 N4): a child that recovered `Error code: 503` and then lost its viewer dies
terminal (`viewer_disconnect`), not transient, so the ladder stops re-driving a turn the gateway
still holds. The settlement leg (title join → session-level cancel → bounded wait for the row to
read terminal) now runs on EVERY face that commits the class, the harvest-adopted partial included
— the shape where the answer survived and the turn did not, which previously committed terminal
with no cancel dial and no `gateway_settlement` fact for a re-drive to read (est-sy342.111 N2; the
empty-log harvest twin carries none by construction, an empty capture cannot type the class).

Two edges from the same review's hold close out here (est-sy342.111 F2/F4). The control-socket
fallback no longer reads a fixture-only env name: the channel comes from the seat's
`HERMES_WF_GATEWAY_SOCK` or core's own `home/gateway.sock`, and the dialled envelope carries no key
outside `{protocol, verb, id, params}` — the gateway's private-verb gate refuses anything else, so
the previous fixture-shaped `cmd` key was a dial the real socket would refuse the day it grows the
verb. And the phase that the readback earns is now `settled_after_dial`: the leg proves the row
ended after the dial, not that the dial ended it (the ack is record only, so a session that
finished on its own under a refused ack must not read as our cancel). The leg's worst-case wall is
named in the docstring and the death table (~47 s, on a death with no ladder).
