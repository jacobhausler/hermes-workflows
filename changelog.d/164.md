bump: patch

fix(steer): a managed worker's own first order states that lines under the
`[WORKFLOW STEER — ...]` marker carrying the token minted for that spawn count
as part of the order; the marker carries the token and line id, the hook reads
the token back from that spawn's prompt, quotes marker lookalikes (ours and any
OUT-OF-BAND shape) and fails closed without it. The token never appears in
events, the spawn log, status or the inbox. Status and the steer reply report a
delivered line as delivered, not followed, until the worker names its line id
in NOTES.md or its answer.
