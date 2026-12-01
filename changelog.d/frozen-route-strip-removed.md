bump: major
- est-yq2xq frozen-route funnel strip REMOVED (est-2fdpl): the spawn funnel no longer drops
  `--max-turns`, `--run-budget`, `--reasoning`, `-t`, `-m`, `--provider` — every authored pair
  rides the child argv (flag transit). The strip existed only because the gateway refused creation
  overrides on the `--continue <skey> --create-if-missing` shape; core now freezes the launch policy
  at `session.create`, so a same-route resume accepts the flags and a changed-route resume dies the
  typed `resume_policy` class. The #483 spawn-time door (`route_inexpressible`) is RETAINED and now
  judges the true final argv: a pin with no `-p` profile face and no carried `-m`/`--provider` pair
  still refuses before the child starts. Dead with it: `dispatch.warn kind=frozen_route_strip`,
  the `frozen_strip` status/read-model key, the run_explain stripped clause, and the
  `WF_OMIT_POLICY_FLAGS`/marker prose. Pins are plain everywhere: profiles or creation flags, never
  a silent rewrite of what the author asked the child to ride.
