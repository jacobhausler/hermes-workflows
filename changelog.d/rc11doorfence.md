bump: patch

- desktop: the graph card's answer door is fenced to the gate and graph revision
  it opened at. The request now carries the revision the card DREW ('Answer in
  detail' sends {runId, gate, revision}) and `graphDoorRun` refuses to graft the
  latest read's revision onto those frozen bytes — the pair compared the current
  revision to itself, so a same-run refresh passed the door's own check and a
  real pointer click POSTed the old prompt's answer to an amended gate under the
  same gate id (close-52 review: 'Sign off the batch instead?' offered the old
  Request changes / Defer and answered with approve).
- The door re-checks that fence on every refresh: a changed gate definition
  signature, a moved graph revision, a removed hold or a gate answered elsewhere
  retires every option and renders a 'Gate changed' notice with a single Close
  (focus moves there, so a modal never leaves focus on the body); keyboard 1–9
  and pointer clicks have nothing to submit, and nothing auto-approves or
  silently re-targets the refreshed question. Read models without a revision
  bind on the gate signature (question / options / context), the same three
  fields the fleet receipt key falls back to.
- Re-opening the gate from the refreshed card binds the amended definition, so
  the operator answers the question the card shows; a hold answered while the
  door stood keeps its receipt and offers no second answer, and an unchanged
  poll leaves the door answerable with exactly one POST per answer.
- tests: test_graph_card_answer_door.mjs grows the fence cases (unchanged poll,
  same-id amendment, revision move, removed hold, settled elsewhere, fleet-row
  path, re-open of the amended gate) and test_node_click_expand.mjs pins the
  revision on the card's request.
